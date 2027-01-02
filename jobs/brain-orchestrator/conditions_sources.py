"""Conditions sources projection for Sector Ops (Sector_Ops #53, CONDITIONS_CONSOLIDATION_SPEC_V1 §4 and §7).

Behind env CONDITIONS_SOURCES_PROJECTION=1 (default OFF: nothing is probed, read or written), once per orchestrator cycle and no more often than
every 15 minutes, the Orchestrator:

  1. probes the Engine's normal request path, GET {SECTOR_ENGINE_URL}/conditions?lat&lon, at the 17 fixed points in
     verification/fixtures/phone-contract/points-v1.json. Requests are sequential, share a ~120 s budget, and send
     `User-Agent: Sector-Orchestrator/<version>`;
  2. reads `tileSources` (spec §4) from each response. Today's Engine sends none: then class and source are derived from today's known paths
     (every tile class 2 `engine`, moon class 3 `app`) and the flag is "unknown";
     it also reads the Brain objects in FEEDS (`sectorIntelligence`, `fish`) from each response body, as entries beside the tiles;
  3. merges each Brain's brains/{id}/lastSuccessfulRun and its runner (the fresh runner lease holder, else the reviewed runner-policy primary);
  4. computes per-tile freshness (green/amber/red, §7), coverage over ELIGIBLE points {ok, fallback, unknown, total}, per tile and per point
     `lastUpdate` (the source's observation time, never a run time) and `fetchedAt` (Engine fetch or Brain copy publish time), the breaker state ("unknown" unless tileSources carries one) and `contractOk`
     from the phone-contract validator (tools/conditions_golden/capture.py);
  5. writes ONE document, control/conditionsSourcesV1 (schema sector-conditions-sources-v1).

A failed probe never fails the cycle: the document is written with what was collected, and every failure is listed under `errors`.
The last-run time is the written document's own `generatedAt` (the shadow lane's `runAt` pattern), so the throttle needs no other state.
Nothing here writes a Brain, customer or Engine path, and nothing here starts anything. Stdlib only.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import Counter

NODE = "control/conditionsSourcesV1"
SCHEMA = "sector-conditions-sources-v1"
ENV_SWITCH = "CONDITIONS_SOURCES_PROJECTION"
MIN_INTERVAL_MINUTES = 15
BUDGET_SECONDS = 120.0
REQUEST_TIMEOUT_SECONDS = 30.0                  # whole-request deadline per probe (a worker that overruns it is abandoned)
CONCURRENCY = 4                                 # Engine concurrency is 1 per instance: 4 parallel probes scale it to at most 4 instances
DEFAULT_ENGINE_URL = "https://sector-engine-e43utajroa-uc.a.run.app"     # the same default every Engine reader in this repository uses

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))                 # the repository, or /job in the staged image (deploy-job.sh)
POINTS_FILE = os.path.join(ROOT, "verification", "fixtures", "phone-contract", "points-v1.json")
VALIDATOR_FILE = os.path.join(ROOT, "tools", "conditions_golden", "capture.py")

STATUSES = ("AVAILABLE", "ESTIMATE", "FALLBACK", "UNKNOWN")
COVERED = ("AVAILABLE", "ESTIMATE", "FALLBACK")                          # a value was served (FALLBACK = the old path's value)
PATH_CLASS = {"brain": 1, "engine": 2, "app": 3}

# Spec §1: the 10 flag keys plus moon. `brainId` is the Brain whose lastSuccessfulRun and runner are merged in (None: no Brain behind the tile).
TILES = {
    "humidity":         {"brainId": None},
    "pressure":         {"brainId": None},
    "temperature":      {"brainId": None},
    "sky":              {"brainId": None},
    "wind":             {"brainId": None},
    "windOutlookModel": {"brainId": "wind"},
    "waterLevel":       {"brainId": "lake-brain"},
    "clarity":          {"brainId": "water-clarity"},
    "waterTemp":        {"brainId": "water-temp"},
    "generation":       {"brainId": "lake-brain"},
    "moon":             {"brainId": None},
}

# Brain objects on /conditions that are not tiles (no tileSources entry, no flag): each switch-gated on the Engine and read from the Publisher's
# customer copy, so a served object is a Brain-copy value (path "brain"). The probe records them beside the tiles so the readiness check can see
# whether the Engine serves the Brain's value (boxes 3 and 5, tools/ops/brain_readiness.py). An absent object (switch off, no copy) is UNKNOWN.
FEEDS = {
    "sectorIntelligence": {"brainId": "sector-intelligence", "source": "sector-intelligence-brain", "observed": "oldestInputAt",
                           "fetched": "evaluatedAt",
                           "available": lambda o: o.get("brainId") == "sector-intelligence" and o.get("status") == "AVAILABLE"
                                                  and o.get("validationStatus") == "NOT_VALIDATED"},
    # Fish: the confirmed-species list of the lake. Its only time is when the list was reviewed (the source's own time); there is no run time.
    "fish": {"brainId": "biological-state", "source": "fish-brain", "observed": "reviewedAt", "fetched": None,
             "available": lambda o: o.get("brainId") == "biological-state" and o.get("status") == "AVAILABLE"
                                    and o.get("validationStatus") == "NOT_VALIDATED" and isinstance(o.get("species"), list) and bool(o["species"])},
}
ENTRIES = {**TILES, **{k: {"brainId": v["brainId"]} for k, v in FEEDS.items()}}

# Source cadence in hours. Class 2 is green within 2x the cadence (§7); a source with no entry uses DEFAULT_CADENCE_HOURS.
CADENCE_HOURS = {
    "open-meteo": 1, "nws-nbm": 1, "nearest-gauge": 1, "generation-service": 1, "tva-restapi": 1,
    "visibility-model": 24, "water-temp-model": 24, "water-temp-measured": 6,
    "lake-brain": 1.5, "lake-brain-bindings": 24, "water-clarity-brain": 26, "water-temp-brain": 26, "wind-brain": 6,
    "sector-intelligence-brain": 12,          # the Engine serves a copy at most 24 h old (SectorIntelligenceOutputAPI.maxAgeHours): green within it
    "fish-brain": 365 * 24,                   # the Engine serves a list reviewed at most 730 days ago (LakeFishOutputAPI): green within it
}
DEFAULT_CADENCE_HOURS = 1


# --------------------------------------------------------------------------------------------------------------------------------- switches
def enabled(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get(ENV_SWITCH) == "1"


def engine_url(env=None) -> str:
    """SECTOR_ENGINE_URL; else ENGINE_URL (what the deployed Orchestrator and the Brain jobs already carry); else the production default."""
    env = os.environ if env is None else env
    return (env.get("SECTOR_ENGINE_URL") or env.get("ENGINE_URL") or DEFAULT_ENGINE_URL).rstrip("/")


def user_agent(deployment_version: str | None) -> str:
    """Sector-Orchestrator/<version>: the commit from DEPLOYMENT_VERSION (brain-orchestrator@<commit>), else 'dev'."""
    v = (deployment_version or "").rsplit("@", 1)[-1].strip() or "dev"
    return f"Sector-Orchestrator/{v}"


def _t(s):
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def due(prev_generated_at, now: dt.datetime, min_interval_minutes: float = MIN_INTERVAL_MINUTES) -> bool:
    """Due when nothing was written yet, the last generatedAt is unreadable, or it is at least `min_interval_minutes` old."""
    last = _t(prev_generated_at) if prev_generated_at else None
    return last is None or (now - last).total_seconds() >= min_interval_minutes * 60


# --------------------------------------------------------------------------------------------------------------------------------- inputs
def load_points(path: str = POINTS_FILE) -> list[dict]:
    return list(json.load(open(path, encoding="utf-8"))["points"])


def load_validator(path: str = VALIDATOR_FILE):
    """The phone-contract validator as a function doc -> [violations], or None when the validator or contract is not present (contractOk then unknown)."""
    try:
        spec = importlib.util.spec_from_file_location("conditions_golden_capture", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fields = mod.load_contract()
    except Exception:                                                      # noqa: BLE001 - absent or unreadable: unknown, never a failed cycle
        return None
    return lambda doc: mod.validate(doc, fields)


def http_fetch(url: str, timeout: float, ua: str) -> tuple[int, bytes, dict]:
    """GET with the Orchestrator's User-Agent. -> (status, body, headers). Non-2xx raises urllib.error.HTTPError."""
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": ua})
    with urllib.request.urlopen(req, timeout=timeout) as r:               # noqa: S310 - https Engine URL from the job's environment
        return r.status, r.read(), dict(r.headers.items())


def lake_key(point: dict) -> str:
    return point.get("lakeId") or point["slug"]


def rotation(now: dt.datetime, n: int) -> int:
    """Start offset for this cycle: steps every MIN_INTERVAL_MINUTES, so a budget cut never starves the same points every cycle."""
    return int(now.timestamp() // (MIN_INTERVAL_MINUTES * 60)) % n if n else 0


def _one(p: dict, base_url: str, ua: str, fetch, limit: float) -> dict:
    url = f"{base_url}/conditions?lat={float(p['lat']):.5f}&lon={float(p['lon']):.5f}"
    try:
        status, body, headers = fetch(url, limit, ua)
        doc = json.loads(body)
        if not isinstance(doc, dict):
            raise ValueError("response is not a JSON object")
        return {"point": p, "ok": True, "status": status, "body": doc, "headers": headers or {}}
    except urllib.error.HTTPError as e:
        return {"point": p, "ok": False, "error": f"HTTP {e.code}"}
    except Exception as e:                                                 # noqa: BLE001 - one failed point never stops the others
        return {"point": p, "ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


def probe(points: list[dict], base_url: str, *, ua: str, fetch=http_fetch, budget_seconds: float = BUDGET_SECONDS,
          timeout_seconds: float = REQUEST_TIMEOUT_SECONDS, concurrency: int = CONCURRENCY, offset: int = 0,
          clock=time.monotonic, poll_seconds: float = 0.02) -> tuple[list[dict], float]:
    """GET /conditions per point, at most `concurrency` at once, within one total budget. Points start in rotated order (`offset`). Each request
    runs on its own daemon worker with a hard whole-request deadline (min(timeout, budget left at its start)); an overrunning worker is abandoned
    and its slot freed. -> (results in `points` order, seconds). Each result: {point, ok, body?, headers?, error?}."""
    n = len(points)
    order = [(offset + k) % n for k in range(n)] if n else []
    results: dict[int, dict] = {}
    active: dict[int, tuple[list, float, float]] = {}                     # index -> (box, started, limit)
    t0 = clock()
    while order or active:
        for i, (box, started, limit) in list(active.items()):
            if box:
                results[i] = box[0]
                del active[i]
            elif clock() - started >= limit:
                results[i] = {"point": points[i], "ok": False, "error": f"deadline exceeded ({limit:.0f} s)"}
                del active[i]
        while order and len(active) < concurrency:
            left = budget_seconds - (clock() - t0)
            if left <= 1:
                break
            i = order.pop(0)
            box: list = []
            limit = min(timeout_seconds, left)
            th = threading.Thread(target=lambda b=box, p=points[i], lim=limit: b.append(_one(p, base_url, ua, fetch, lim)), daemon=True)
            th.start()
            active[i] = (box, clock(), limit)
        if order and not active and budget_seconds - (clock() - t0) <= 1:
            for i in order:
                results[i] = {"point": points[i], "ok": False, "error": "not attempted: probe budget exhausted"}
            order = []
        if active:
            time.sleep(poll_seconds)
    return [results[i] for i in range(n)], round(clock() - t0, 1)


# --------------------------------------------------------------------------------------------------------------------------------- per-response tiles
def _today(resp: dict) -> dict:
    """Today's Engine (no tileSources): class and source from the known paths (spec §1 'Old path'); flag 'unknown'.
    `observedAt` is set only where the response carries the source's own observation time (generation); `fetchedAt` is the response's generatedAt
    (the Engine's fetch/compute time). A run time is never reported as an observation time (§7 Amendment 1)."""
    gen_at = resp.get("generatedAt")
    w = resp.get("weather") if isinstance(resp.get("weather"), dict) else {}

    def e(present, source, status="AVAILABLE", observed=None, path="engine"):
        out = {"flag": "unknown", "path": path, "source": source, "status": status if present else "UNKNOWN"}
        if present and observed:
            out["observedAt"] = observed
        if present and gen_at and path != "app":
            out["fetchedAt"] = gen_at
        return out

    wt_state = resp.get("waterTempState") if isinstance(resp.get("waterTempState"), dict) else {}
    measured = wt_state.get("kind") == "measured"
    gen = resp.get("generation") if isinstance(resp.get("generation"), dict) else None
    return {
        "humidity": e(w.get("humidity") is not None, "open-meteo"),
        "pressure": e(w.get("pressure") is not None, "open-meteo"),
        "temperature": e(w.get("temperature") is not None, "open-meteo"),
        "sky": e(w.get("cloudCover") is not None or w.get("weatherCode") is not None, "open-meteo"),
        "wind": e(w.get("windSpeed") is not None, "open-meteo"),
        "windOutlookModel": e(bool(resp.get("nights")), "open-meteo"),
        "waterLevel": e(isinstance(resp.get("water"), dict), "nearest-gauge"),
        "clarity": e(isinstance(resp.get("clarityVisibility"), dict), "visibility-model", status="ESTIMATE"),
        "waterTemp": e(bool(wt_state) or isinstance(resp.get("waterTemp"), dict), "water-temp-measured" if measured else "water-temp-model",
                       status="AVAILABLE" if measured else "ESTIMATE"),
        "generation": e(gen is not None, "generation-service", observed=(gen or {}).get("observedAt")),
        "moon": e(resp.get("moonIllumination") is not None, "app", path="app"),
    }


def feeds_of(resp: dict) -> dict:
    """{feed: entry} for the Brain objects in FEEDS. Present and well-formed: AVAILABLE on path brain, with `observedAt` from the feed's `observed`
    field (the source's own time, never a run time) and `fetchedAt` from its `fetched` field (the Brain's evaluation time, when it has one).
    Anything else: UNKNOWN."""
    out = {}
    for key, meta in FEEDS.items():
        o = resp.get(key)
        e = {"flag": "unknown", "path": "brain", "source": meta["source"], "status": "UNKNOWN"}
        if isinstance(o, dict) and meta["available"](o):
            e["status"] = "AVAILABLE"
            for field, name in ((meta["observed"], "observedAt"), (meta["fetched"], "fetchedAt")):
                if field and isinstance(o.get(field), str) and o[field]:
                    e[name] = o[field]
        out[key] = e
    return out


def tiles_of(resp: dict) -> tuple[dict, bool]:
    """-> ({tile: entry}, fromTileSources). An entry missing from a tileSources response is UNKNOWN (the spec promises all keys once shipped).
    `fetchedAt` comes from the entry (`fetchedAt`, else a Brain copy's `publishedAt`); eligibility from the entry's `eligible`, else its flag's `lakes`."""
    ts = resp.get("tileSources")
    if not isinstance(ts, dict):
        return _today(resp), False
    out = {}
    for tile in TILES:
        v = ts.get(tile)
        if not isinstance(v, dict):
            out[tile] = {"flag": "unknown", "status": "UNKNOWN"}
            continue
        st = v.get("status") if v.get("status") in STATUSES else "UNKNOWN"
        out[tile] = {k: v[k] for k in ("flag", "path", "source", "observedAt", "freshUntil", "runner", "publishId", "breaker", "eligible", "lakes")
                     if v.get(k) is not None}
        fetched = v.get("fetchedAt") or v.get("publishedAt")
        if fetched:
            out[tile]["fetchedAt"] = fetched
        out[tile]["status"] = st
        out[tile].setdefault("flag", "unknown")
    return out, True


def eligible(entry: dict | None, key: str) -> bool:
    """§7 Amendment 1: does the tile's flag apply at this point? An explicit `eligible` wins; a `lakes` list limits the flag to those lakes (an `off`
    flag never limits: the old path applies everywhere); otherwise every point is eligible. A failed probe is eligible (counted as unknown)."""
    if not entry:
        return True
    if isinstance(entry.get("eligible"), bool):
        return entry["eligible"]
    lakes = entry.get("lakes")
    if isinstance(lakes, list) and entry.get("flag") not in ("off", "unknown", None):
        return key in lakes
    return True


# --------------------------------------------------------------------------------------------------------------------------------- freshness
def freshness(entry: dict, now: dt.datetime) -> str:
    """§7: green within freshUntil (class 2 without one: within 2x the source cadence); amber within twice that window; red when stale or UNKNOWN.
    The age is taken from the source's observation time; when the response gives none (most of today's Engine tiles), from the Engine's fetch time.
    App tiles (class 3) are computed on the device: green whenever AVAILABLE."""
    if entry.get("status") not in COVERED:
        return "red"
    if entry.get("path") == "app":
        return "green"
    obs, until = _t(entry.get("observedAt") or entry.get("fetchedAt")), _t(entry.get("freshUntil"))
    if until is not None:
        window = (until - obs) if obs is not None and until > obs else dt.timedelta(hours=CADENCE_HOURS.get(entry.get("source"), DEFAULT_CADENCE_HOURS))
        return "green" if now <= until else ("amber" if now <= until + window else "red")
    if obs is None:
        return "red"
    w = dt.timedelta(hours=2 * CADENCE_HOURS.get(entry.get("source"), DEFAULT_CADENCE_HOURS))
    age = now - obs
    return "green" if age <= w else ("amber" if age <= 2 * w else "red")


_RANK = {"green": 0, "amber": 1, "red": 2}

# Phone-contract paths per tile (the response fields each tile is built from). A violation at, under or above one of them fails that tile.
CONTRACT_PATHS = {
    "humidity": ("weather.humidity",),
    "pressure": ("weather.pressure", "weather.pressureTrend", "weather.pressureChange"),
    "temperature": ("weather.temperature",),
    "sky": ("weather.cloudCover", "weather.weatherCode", "weather.conditionSymbol", "weather.conditionDescription"),
    "wind": ("weather.windSpeed", "weather.windDirection"),
    "windOutlookModel": ("nights",),
    "waterLevel": ("water",),
    "clarity": ("clarityVisibility", "clarityRain", "clarityGauges"),
    "waterTemp": ("waterTemp", "waterTempModel", "waterTempState"),
    "generation": ("generation", "discharge"),
    "moon": ("moonIllumination",),
    "sectorIntelligence": ("sectorIntelligence",),
    "fish": ("fish",),
}
_INDEX = re.compile(r"\[\d+\]")


def violated_tiles(violations) -> set:
    """Tiles whose own contract paths a validator violation touches ("weather.humidity: ...", "nights[3].rating: ...", "weather: required ...")."""
    hit = set()
    for v in violations:
        path = _INDEX.sub("", str(v).split(":", 1)[0].strip())
        for tile, prefixes in CONTRACT_PATHS.items():
            if any(path == q or path.startswith(q + ".") or q.startswith(path + ".") for q in prefixes):
                hit.add(tile)
    return hit


# --------------------------------------------------------------------------------------------------------------------------------- runners
def brain_runners(brain_ids, policy: dict | None, lease_holder=None) -> dict:
    """{brainId: {"runner", "basis"}}: the fresh runner-lease holder when one can be read, else the reviewed runner-policy primary, else unknown."""
    out = {}
    for b in sorted(set(brain_ids)):
        holder = None
        if lease_holder is not None:
            try:
                holder = lease_holder(b)
            except Exception:                                              # noqa: BLE001 - unreadable lease: fall back to the policy
                holder = None
        if holder:
            out[b] = {"runner": holder, "basis": "lease"}
        elif policy:
            out[b] = {"runner": (policy.get("primary") or {}).get(b, policy.get("defaultPrimary", "cloud")), "basis": "policy"}
        else:
            out[b] = {"runner": "unknown", "basis": "unknown"}
    return out


# --------------------------------------------------------------------------------------------------------------------------------- build
def _most_common(values, default):
    vals = [v for v in values if v is not None]
    return Counter(vals).most_common(1)[0][0] if vals else default


def _breaker(values) -> str:
    vals = {v for v in values if v}
    if "open" in vals:
        return "open"
    if "half-open" in vals or "half_open" in vals:
        return "half-open"
    if vals and vals <= {"closed"}:
        return "closed"
    return "unknown"


def build(results: list[dict], *, now: dt.datetime, brains: dict | None = None, runners: dict | None = None, validator=None,
          seconds: float | None = None, budget_seconds: float = BUDGET_SECONDS, extra_errors: list | None = None) -> dict:
    """The control/conditionsSourcesV1 document (spec §7) from probe results. Pure given its inputs."""
    brains = brains or {}
    runners = runners or {}
    errors = list(extra_errors or [])
    per_point = []                       # (key, {tile: entry}) for answered points; None entries for failed ones
    violations, checked, from_ts, revisions, bad_tiles = 0, 0, 0, [], set()
    for r in results:
        key = lake_key(r["point"])
        if not r.get("ok"):
            errors.append({"lake": key, "error": r.get("error", "probe failed")})
            per_point.append((key, None))
            continue
        body = r["body"]
        tiles, has_ts = tiles_of(body)
        tiles.update(feeds_of(body))                         # the Brain objects are read from the body whether or not tileSources is sent
        from_ts += int(has_ts)
        if validator is not None:
            checked += 1
            v = validator(body)
            if v:
                violations += 1
                bad_tiles |= violated_tiles(v)
                errors.append({"lake": key, "error": f"phone contract: {len(v)} violation(s), first: {str(v[0])[:120]}"})
        hdr = {k.lower(): v for k, v in (r.get("headers") or {}).items()}
        revisions.append(body.get("engineRevision") or hdr.get("x-engine-revision"))
        per_point.append((key, tiles))

    contract_ok = None if validator is None or checked == 0 else violations == 0
    total = len(results)
    doc_tiles = {}
    for tile, meta in ENTRIES.items():
        lakes, entries = {}, []
        for key, tiles in per_point:
            if tiles is None:
                lakes[key] = {"status": "UNKNOWN", "eligible": True}
                continue
            en = tiles[tile]
            el = eligible(en, key)
            entries.append((en, el))
            lk = {k: en[k] for k in ("status", "observedAt", "path", "source") if en.get(k) is not None}
            lk["eligible"] = el
            if en.get("observedAt"):
                lk["lastUpdate"] = en["observedAt"]
            if en.get("fetchedAt"):
                lk["fetchedAt"] = en["fetchedAt"]
            lakes[key] = lk
        failed = sum(1 for _, t in per_point if t is None)
        elig = [en for en, el in entries if el]
        ok = [en for en in elig if en.get("status") in ("AVAILABLE", "ESTIMATE")]
        fb = [en for en in elig if en.get("status") == "FALLBACK"]
        covered = ok + fb
        all_en = [en for en, _ in entries]
        path = _most_common([en.get("path") for en in all_en], "engine" if tile != "moon" else "app")
        source = _most_common([en.get("source") for en in all_en], "unknown")
        fresh = max((freshness(en, now) for en in covered), key=_RANK.get, default="red")    # the worst eligible covered point; nothing covered = red
        # a time ahead of the probe (an upstream's forecast-window stamp) is not an observation: it never becomes the tile's lastUpdate
        observed = [t for t in (_t(en.get("observedAt")) for en in covered) if t is not None and t <= now + dt.timedelta(minutes=5)]
        fetched = [t for t in (_t(en.get("fetchedAt")) for en in covered) if t is not None]
        bid = meta["brainId"]
        reported = _most_common([en.get("runner") for en in all_en], None)
        if path == "brain":                                 # only a fresh runner lease proves who runs the Brain; a policy primary is intent, not evidence
            rb = runners.get(bid) or {}
            runner = rb.get("runner", "unknown") if rb.get("basis") == "lease" else "unknown"
        elif path == "engine":
            runner = "engine"
        else:
            runner = "app"
        if path == "app":
            basis = "device"
        elif any(en.get("freshUntil") for en in covered):
            basis = "freshUntil"
        elif observed:
            basis = "observedAt"
        elif covered:
            basis = "fetchedAt (no source observation time: capped at amber)"
            fresh = "amber" if fresh == "green" else fresh
        else:
            basis = "none covered"
        t = {"class": PATH_CLASS.get(path, 2), "flag": _most_common([en.get("flag") for en in all_en], "unknown"),
             "sourcePath": f"{path}:{source}", "fresh": fresh, "freshBasis": basis, "runner": runner,
             "coverage": {"ok": len(ok), "fallback": len(fb), "unknown": len(elig) - len(covered) + failed, "total": len(elig) + failed},
             "breaker": _breaker([en.get("breaker") for en in all_en]), "lakes": lakes}
        if observed:
            t["lastUpdate"] = _iso(max(observed))          # the source's newest observation time, never a run time (Amendment 1)
        if fetched:
            t["fetchedAt"] = _iso(max(fetched))
        if reported and path == "brain":
            t["runnerReported"] = reported                  # what the Brain copy says produced it; not proof of the current runner
        if contract_ok is not None:
            t["contractOk"] = tile not in bad_tiles         # this tile's own contract paths; the document-level contractOk covers the whole response
        if bid:
            t["brainId"] = bid
        doc_tiles[tile] = t

    answered = sum(1 for _, t in per_point if t is not None)
    doc = {"schema": SCHEMA, "generatedAt": _iso(now), "engineRevision": _most_common(revisions, "unknown"), "tiles": doc_tiles,
           **({} if contract_ok is None else {"contractOk": contract_ok}),
           "brains": {bid: {k: v for k, v in {"lastSuccessfulRun": (brains.get(bid) or {}).get("lastSuccessfulRun") if isinstance(brains.get(bid), dict) else None,
                                               "runner": (runners.get(bid) or {}).get("runner", "unknown"),
                                               "runnerBasis": (runners.get(bid) or {}).get("basis", "unknown")}.items() if v is not None}
                      for bid in sorted({m["brainId"] for m in ENTRIES.values() if m["brainId"]})},
           "probe": {k: v for k, v in {"points": total, "answered": answered, "failed": total - answered, "withTileSources": from_ts,
                                        "contractChecked": checked, "contractViolations": violations, "seconds": seconds,
                                        "budgetSeconds": budget_seconds}.items() if v is not None}}
    if errors:
        doc["errors"] = errors[:40]
    return doc


# --------------------------------------------------------------------------------------------------------------------------------- the cycle stage
def stage(live, db, now: dt.datetime, *, write: bool, dry_run: bool = False, env=None, brains: dict | None = None, policy: dict | None = None,
          lease_holder=None, fetch=http_fetch, points_file: str = POINTS_FILE, validator_file: str = VALIDATOR_FILE, clock=time.monotonic,
          budget_seconds: float = BUDGET_SECONDS, timeout_seconds: float = REQUEST_TIMEOUT_SECONDS) -> dict:
    """One cycle's projection. OFF (the default) touches nothing. Never raises for a probe failure; returns a short summary for the cycle log.
    A degraded run (no probe points, or no point answered) writes nothing: the last good document stays, and the summary says why.
    `dry_run`: the update goes to the dry-run store (the orchestrator's in-memory _ReadThrough) and the state is DRY_RUN."""
    env = os.environ if env is None else env
    if not enabled(env):
        return {"state": "OFF"}
    try:
        prev_at = live.get(f"{NODE}/generatedAt")
    except Exception:                                                      # noqa: BLE001 - unreadable: treat as due
        prev_at = None
    if not due(prev_at, now):
        return {"state": "NOT_DUE", "lastGeneratedAt": prev_at}
    extra = []
    try:
        points = load_points(points_file)
    except Exception as e:                                                 # noqa: BLE001
        return {"state": "SKIPPED", "reason": f"probe points unreadable ({type(e).__name__}): nothing written, last good document kept"}
    if not points:
        return {"state": "SKIPPED", "reason": "no probe points: nothing written, last good document kept"}
    validator = load_validator(validator_file)
    if validator is None:
        extra.append({"lake": "*", "error": "phone-contract validator unavailable: contractOk unknown"})
    results, secs = probe(points, engine_url(env), ua=user_agent(env.get("DEPLOYMENT_VERSION")), fetch=fetch, clock=clock,
                          offset=rotation(now, len(points)), budget_seconds=budget_seconds, timeout_seconds=timeout_seconds)
    runners = brain_runners([m["brainId"] for m in ENTRIES.values() if m["brainId"]], policy, lease_holder)
    doc = build(results, now=now, brains=brains, runners=runners, validator=validator, seconds=secs, budget_seconds=budget_seconds, extra_errors=extra)
    summary = {"answered": doc["probe"]["answered"], "points": doc["probe"]["points"], "seconds": secs,
               "errors": len(doc.get("errors") or []), "contractViolations": doc["probe"]["contractViolations"]}
    if doc["probe"]["answered"] == 0:
        first = (doc.get("errors") or [{}])[0].get("error", "")
        return {"state": "SKIPPED", "reason": f"no point answered (first error: {first[:120]}): nothing written, last good document kept", **summary}
    if write or dry_run:
        db.update({NODE: doc})
    return {"state": "DRY_RUN" if dry_run else ("WRITTEN" if write else "COMPUTED"), **summary}
