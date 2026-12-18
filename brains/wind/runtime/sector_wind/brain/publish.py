"""WindBrain publisher: Candidate archive -> Sector Brain RTDB (additive adapter; research/shadow data only).

Write order (BRAIN_INTEGRATION_REQUIREMENTS §0.9): per lake `states/wind` + `snapshots/{k}/latest` (one atomic update)
-> `lakeFleet` -> registry `brains/wind` (+ validation, sources) -> `health` -> `activity`.
WindBrain writes ONLY wind-owned paths. Shared nodes are touched field-by-field (`lakeFleet/{k}/readiness/wind`,
`snapshots/{k}/latest/wind`), never overwritten whole. It never writes /schemaVersion, /health/engine, /access or
another brain's slot. `publish()` never raises: a Brain RTDB failure cannot affect the hourly archive job."""
from __future__ import annotations

import json
import os
import subprocess
import time
import traceback
from datetime import datetime, timedelta, timezone

from .. import DECODER_VERSION
from ..sample import parse_iso
from . import contract as C
from .lakes import ENGINE_URL, WIND_LAKE_IDS, check_keys, fetch_directory, national_profiled, verify_wind_lakes
from .writer import PLATFORM
from . import lake_batches as LB
from sector_brain_platform import event_id as _event_id, is_promotion as _is_promotion, prune_activity as _prune_own
from .profile import build_profile, geometry_facts
from .state import build_state

EVIDENCE = os.path.join(os.path.dirname(__file__), "validation_evidence.json")
ACTIVITY_MAX, ACTIVITY_DAYS = 500, 30


def deployment_version() -> str | None:
    v = os.environ.get("SECTOR_WIND_BUILD")          # set at deploy time (git SHA / image tag)
    if v:
        return v
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5, cwd=os.path.dirname(__file__))
        return f"local-{r.stdout.strip()}" if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


def _newest_run(store, now):
    keys = []
    for d in (now, now - timedelta(days=1)):
        keys += store.list(f"runs/{d:%Y%m%d}/")
    keys.sort()
    runs = [(k, store.get_json(k)) for k in keys[-30:]]
    runs = [(k, r) for k, r in runs if r]
    last = runs[-1][1] if runs else None
    ok = [r for _, r in runs if not r.get("errors")]
    return last, (ok[-1] if ok else None)


def _read_ledger_lines(store, now):
    """Ledger runs are JSONL objects; read only the last 24 h of files."""
    cutoff = now - timedelta(hours=24); rows = []
    days = {f"{d:%Y%m%d}" for d in (now, now - timedelta(days=1))}
    keys = [k for k in store.list("ledger/runs/") if k.rsplit("/", 1)[-1][:8] in days]   # LocalStore.list walks dirs only
    for k in sorted(set(keys)):
        try:
            if datetime.strptime(k.rsplit("/", 1)[-1][:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) < cutoff:
                continue
        except ValueError:
            continue
        try:
            if hasattr(store, "bucket"):
                txt = store.bucket.blob(store._k(k)).download_as_text()
            else:
                txt = open(os.path.join(store.root, k)).read()
            rows += [json.loads(l) for l in txt.splitlines() if l.strip()]
        except Exception:
            continue
    return rows


def _health_status(errors: list, stale_lakes: int, live_lakes: int) -> str:
    if errors and live_lakes == 0:
        return "FAILED"
    if errors or stale_lakes:
        return "DEGRADED" if stale_lakes == live_lakes and live_lakes else "WARNING"
    return "HEALTHY"


def legacy_score_copy(ev: dict) -> dict | None:
    """The frozen validation-evidence scores, labelled so no reader can take them for the current score (FD-09): the values are unchanged; the
    authoritative, current Wind score is /scores/wind (platform scorer). None once the copy is retired (C.PUBLISH_LEGACY_SCORE_COPY)."""
    if not C.PUBLISH_LEGACY_SCORE_COPY:
        return None
    return {**ev["scores"], "measurement": "FROZEN_VALIDATION_EVIDENCE", "measuredAt": ev["frozenAt"], "authoritative": False,
            "authoritativeScorePath": C.AUTHORITATIVE_SCORE_PATH, "status": "LEGACY_COMPATIBILITY"}


def _validation_payloads(ev: dict, now_iso: str) -> tuple[dict, dict]:
    units = {"speedMaeMph": "mph", "speedBiasMph": "mph", "nightSpeedMaeMph": "mph", "nightSpeedBiasMph": "mph", "windyHourSpeedMaeMph": "mph",
             "directionMaeDeg": "deg", "directionWithin22_5Pct": "%", "gustMaeMph": "mph", "gustConditionalBiasMph": "mph",
             "event15mphPod": "ratio", "event15mphFar": "ratio"}
    shell = {"brainId": C.BRAIN_ID, "modelVersion": ev["candidateModel"], "validationVersion": f"wind-validation-evidence (frozen {ev['frozenAt']})",
             "status": "PARTIAL", "lastRunAt": ev["frozenAt"], "holdoutType": ev["holdoutType"], "failedGates": ev["failedGates"],
             "metricUnits": units, "artifactRef": ev["artifactRefs"][0], "window": ev["window"], "truth": ev["truth"]}
    fleet = {**shell, "sampleCount": ev["sampleCount"], "lakeCount": ev["lakeCount"], "metrics": ev["metrics"], "byClass": ev["byClass"],
             "problemLakes": sorted([{"lakeId": lid, "metric": "speedMaeMph", "value": v["metrics"]["speedMaeMph"]} for lid, v in ev["perLake"].items()
                                     if v["metrics"]["speedMaeMph"] > ev["metrics"]["speedMaeMph"]], key=lambda x: -x["value"]),
             "modelHistory": [{"version": C.PRODUCTION_MODEL["modelId"], "date": None, "status": "ACTIVE_PRODUCTION"},
                              {"version": ev["candidateModel"], "date": "2026-10-06", "status": "RESEARCH_CANDIDATE (not promoted)"}],
             "productionProxy": ev["productionProxy"], "surfacePhysics": ev["surfacePhysics"], "scores": legacy_score_copy(ev),
             "liveValidation": ev["liveValidation"], "artifactRefs": ev["artifactRefs"], "publishedAt": now_iso,
             "separation": "MODEL/SCIENCE validation only. Lake readiness lives in /lakeFleet and profiles; runtime health in /health."}
    per_lake = {lid: {**shell, "lakeId": lid, "sampleCount": v["sampleCount"], "lakeCount": 1, "metrics": v["metrics"],
                      "stations": v["stations"], "publishedAt": now_iso} for lid, v in ev["perLake"].items()}
    return fleet, per_lake


def prune_activity(writer, now):
    """Delete only THIS brain's old activity, decided by `at` (Brain Platform contract §7). Best effort."""
    dels = _prune_own(writer.get("activity") or {}, C.BRAIN_ID, now)
    if dels:
        writer.patch(dels)


def publish(store, cfg, writer, now: datetime | None = None, run_summary: dict | None = None,
            directory: list[dict] | None = None, engine_url: str = ENGINE_URL, mode: str = "scheduled", previous=None,
            point_batches: list[str] | None = None) -> dict:
    """mode: 'scheduled' (inside the wind-hourly Cloud Run Job) or 'manual' (an operator run; data will not refresh on its own).

    previous: None (default, unchanged) reads Wind's own bookkeeping brain/wind/last_publish.json from the store. A callable
    previous(keys, national) -> dict replaces it with the previous state derived from what is LIVE (W-H2, Sector_Ops #51 D2): in artifact
    mode only a hand-off the Publisher accepted ever reaches the database, so "previous" means "accepted". A raise from it fails the run.

    point_batches: the enabled lake batches (lake_batches.py); None reads the single setting WIND_POINT_BATCHES (default empty). With none enabled
    (the default) the write set is byte-for-byte what it was. A refused batch or a failing point lake never blocks the live lakes: it is reported in
    rep["pointErrors"] and the registry's breakdowns.pointState, not in rep["errors"]. Wind's health, staleLakeCount and source health describe the
    live lakes only; a stale point lake shows in breakdowns.pointState, its own fleet slot and its own state."""
    t0 = time.time(); now = (now or datetime.now(timezone.utc)).replace(microsecond=0); now_iso = C.iso(now)
    rep = {"ok": False, "errors": [], "lakes": {}, "writes": 0}
    dep = deployment_version(); proc = f"{DECODER_VERSION} + {C.BRAIN_VERSION} @ {dep}"
    try:
        directory = directory or fetch_directory(engine_url)
        keys = check_keys(directory)
        wind_dir = verify_wind_lakes(directory, cfg)
    except Exception as e:
        rep["errors"].append(f"directory: {e!r}")
        try:
            writer.patch({f"health/brains/{C.BRAIN_ID}/status": "FAILED", f"health/brains/{C.BRAIN_ID}/lastRun": now_iso,
                          f"health/brains/{C.BRAIN_ID}/latestError": f"canonical lake directory unavailable or invalid: {e!r}"[:300]})
        except Exception as e2:
            rep["errors"].append(f"health write: {e2!r}")
        return rep

    manifest = store.get_json("fetch/national/MANIFEST.json")
    national = national_profiled(manifest, directory)
    last = (previous(keys, national) if previous is not None else store.get_json("brain/wind/last_publish.json")) or {}

    # ── 1. per-lake state + snapshot (one atomic update each) ─────────────────────────────────
    readiness: dict[str, str] = {}; kinds = {"analysis": 0, "forecast": 0, "unavailable": 0}; stale_lakes = 0
    ev = json.load(open(EVIDENCE))
    val_fleet, val_lakes = _validation_payloads(ev, now_iso)
    for wl, lid in WIND_LAKE_IDS.items():
        k = keys[lid]
        try:
            fetch_obj = store.get_json(f"fetch/dev/{wl}.windfetch.json.gz")
            state, rows, meta = build_state(store, cfg, wl, lid, wind_dir[wl], now, fetch_obj, proc)
            geom = None; gflags = []
            if fetch_obj:
                geom = geometry_facts(fetch_obj)
            else:
                gflags.append("fetchTablesNotInStorage")
            stations = [{"station": s, "network": v.get("network")} for s, v in cfg["stations"].items() if v.get("lake") == wl]
            forcing = {"forecast": "NOAA NBM v5.0 hourly cycles (direct NODD, Candidate decoder)", "analysis": "NOAA RTMA-RU 2.5 km, 15 min",
                       "observations": stations, "cutoutBox": cfg["lakes"][wl]["bbox"], "archive": "gs://sector-wind-candidate/wind/v1"}
            profile = build_profile(lid, now_iso, meta["readiness"], geom,
                                    {"source": "USGS NHD-HR (frozen app asset)", "researchKey": wl}, forcing, {"status": "PASS", "basis": "Stage 1/2 six-case + exact Shapely check"}, gflags)
            writer.patch({f"lakes/{k}/states/{C.SLOT}": state, f"lakes/{k}/profiles/{C.SLOT}": profile,
                          f"lakes/{k}/validation/{C.BRAIN_ID}": val_lakes.get(lid),
                          f"snapshots/{k}/latest/{C.SNAPSHOT_FIELD}": state, f"snapshots/{k}/latest/lakeId": lid,
                          f"snapshots/{k}/latest/brainVersions/{C.BRAIN_ID}": C.BRAIN_VERSION})
            rep["writes"] += 1
            if rows:
                try:
                    store.put_json(f"brain/wind/latest/{k}.json.gz", {"lakeId": lid, "generatedAt": now_iso, "model": C.CANDIDATE_MODEL,
                                                                       "wind": {kk: state[kk] for kk in ("kind", "sustainedMph", "directionDeg")},
                                                                       "note": "physical per-bank surface for the current wind; not a recommendation", "banks": rows})
                except Exception as e:
                    rep["errors"].append(f"bank detail {lid}: {e!r}")
            readiness[lid] = meta["readiness"]; kinds[meta["kind"]] += 1; stale_lakes += meta["stale"] or meta["kind"] == "unavailable"
            rep["lakes"][lid] = meta
        except Exception as e:
            readiness[lid] = "DEGRADED"; kinds["unavailable"] += 1; stale_lakes += 1
            rep["errors"].append(f"lake {lid}: {e!r} {traceback.format_exc()[-300:]}")

    # National fetch-only lakes: profile (no state — no forcing is archived for them).
    prof_updates = {}
    for lid, m in national.items():
        k = keys[lid]
        try:
            sha = m["tableSha256"]
            geom = store.get_json(f"brain/wind/profile_cache/{sha}.json")
            if geom is None:
                obj = store.get_json(f"fetch/national/{m['slug']}.windfetch.json.gz")
                if obj is None:
                    continue
                geom = geometry_facts(obj); store.put_json(f"brain/wind/profile_cache/{sha}.json", geom)
            flags = [] if m["status"] == "PASS" else [f"fetchQaFlagged:{m.get('reason')}"]
            if last.get("profileShas", {}).get(lid) != sha:
                prof_updates[f"lakes/{k}/profiles/{C.SLOT}"] = build_profile(
                    lid, now_iso, "PROFILED", geom, {"source": (m.get("geometry") or {}).get("source"), "gnis": (m.get("geometry") or {}).get("gnis"),
                                                     "reachcodes": (m.get("geometry") or {}).get("reachcodes")},
                    None, {"status": m["status"], "reason": m.get("reason"), "spotCheck": (m.get("qa") or {}).get("spotCheck")}, flags)
            readiness[lid] = "PROFILED"
        except Exception as e:
            rep["errors"].append(f"profile {lid}: {e!r}")
    if prof_updates:
        writer.patch(prof_updates); rep["writes"] += 1

    # Lake batches (lake_batches.py): a POINT state for each lake of an ENABLED batch, from the same archive the live lakes use. OFF by default:
    # with no batch enabled `points` is {} and nothing below changes.
    point_meta: dict[str, dict] = {}; point_errors: list[str] = []; point_written: set[str] = set()
    try:
        points = LB.active_lakes(point_batches)
    except Exception as e:
        points = {}; point_errors.append(f"point batches: {e!r}")
    dir_by_id = {l["id"]: l for l in directory} if points else {}
    budget = LB.point_budget()                                           # capped on Cloud Run only: sections 2 to 5 (fleet, registry, health) must always get their turn
    with budget:
        for n, (k, p) in enumerate(sorted(points.items())):
            if budget.exhausted():
                point_errors.append(f"point lakes: time budget used up, {len(points) - n} lakes left out"); break
            lid = p["lakeId"]
            why = LB.check_directory(p, dir_by_id.get(lid)) or (None if keys.get(lid) == k else "lake key mismatch")
            if why:
                point_errors.append(f"point {lid}: {why}"); continue
            try:
                m = national.get(lid)
                fetch_obj = store.get_json(f"fetch/national/{m['slug']}.windfetch.json.gz") if m else None
                state, rows, meta = build_state(store, cfg, k, lid, dir_by_id[lid], now, fetch_obj, proc, withhold_short_history=True)
                LB.mark_point_state(state, p, m)
                writer.patch({f"lakes/{k}/states/{C.SLOT}": state, f"snapshots/{k}/latest/{C.SNAPSHOT_FIELD}": state,
                              f"snapshots/{k}/latest/lakeId": lid, f"snapshots/{k}/latest/brainVersions/{C.BRAIN_ID}": C.BRAIN_VERSION})
                point_written.add(k); rep["writes"] += 1
                if rows:
                    try:
                        store.put_json(f"brain/wind/latest/{k}.json.gz", {"lakeId": lid, "generatedAt": now_iso, "model": C.CANDIDATE_MODEL,
                                                                           "wind": {kk: state[kk] for kk in ("kind", "sustainedMph", "directionDeg")},
                                                                           "note": "physical per-bank surface for the current wind; not a recommendation", "banks": rows})
                    except Exception as e:
                        point_errors.append(f"bank detail {lid}: {e!r}")
                readiness[lid] = LB.READINESS; kinds[meta["kind"]] += 1        # staleness: breakdowns.pointState only, never Wind's health
                point_meta[lid] = {**meta, "batch": p["batch"]}
            except Exception as e:
                point_errors.append(f"point {lid}: {e!r}")

    # A point state that nothing refreshes is removed, never left looking current: every lake whose point state was live (remembered by lake key, so it
    # does not matter why it stopped: batch off, batch refused, lake moved to another batch) and every lake of an enabled batch, when it got no state
    # this run. rep["pointRemovals"] carries the typed deletes for the sealed artifact (artifact.build_artifacts).
    point_live = set(point_written)                                      # remembered for the next run
    remembered = LB.clean_keys(last.get("pointLakeKeys")) - {C.lake_key(lid) for lid in WIND_LAKE_IDS.values()}
    gone = sorted((remembered | set(points)) - point_written)
    if gone:
        dir_keys = set(keys.values())
        typed = [{"path": f"/{path}", "reason": "EVIDENCE_REMOVED" if k in points else "LAKE_LEFT_FLEET"} for k in gone for path in LB.point_paths(k, k in dir_keys)]
        try:
            writer.patch({**{r["path"][1:]: None for r in typed},
                          **{f"snapshots/{k}/latest/{f}": None for k in gone for f in (C.SNAPSHOT_FIELD, f"brainVersions/{C.BRAIN_ID}")}})
            rep["writes"] += 1; rep["pointRemovals"] = typed; rep["pointRemoved"] = gone
        except Exception as e:
            point_live |= set(gone); point_errors.append(f"point removal: {e!r}")       # tried again next run
    if points or point_errors:
        rep["points"] = {lid: {kk: v.get(kk) for kk in ("batch", "kind", "stale")} for lid, v in point_meta.items()}
        rep["pointErrors"] = point_errors

    # ── 2. fleet: wind readiness for every canonical lake (field-level, never the whole row) ──
    for l in directory:
        readiness.setdefault(l["id"], "DISCOVERED")
    fleet = {}
    for lid, r in readiness.items():
        k = keys[lid]
        fleet[f"lakeFleet/{k}/lakeId"] = lid
        fleet[f"lakeFleet/{k}/readiness/{C.SLOT}"] = r
        if lid in point_meta:
            m = point_meta[lid]
            fleet[f"lakeFleet/{k}/modelVersions/{C.SLOT}"] = C.CANDIDATE_MODEL
            fleet[f"lakeFleet/{k}/slots/{C.SLOT}"] = {"readiness": r, "stale": bool(m["stale"]), "stateType": m["kind"], "kind": m["kind"],
                                                       "spatialBasis": LB.SPATIAL_BASIS, "issueCount": int(bool(m["stale"]) or m["kind"] == "unavailable"),
                                                       "lastUpdatedAt": now_iso}
        if lid in WIND_LAKE_IDS.values():
            fleet[f"lakeFleet/{k}/modelVersions/{C.SLOT}"] = C.CANDIDATE_MODEL
            m = rep["lakes"].get(lid) or {}
            # Per-brain fleet record (same shape the Water Clarity brain writes): wind staleness without touching lake aggregates.
            fleet[f"lakeFleet/{k}/slots/{C.SLOT}"] = {"readiness": r, "stale": bool(m.get("stale", True)), "stateType": m.get("kind", "unavailable"), "kind": m.get("kind", "unavailable"),
                                                       "issueCount": 0 if r == "CALIBRATION" else 1, "lastUpdatedAt": now_iso}
    writer.patch(fleet); rep["writes"] += 1

    # ── 3. registry + validation + sources ────────────────────────────────────────────────────
    counts: dict[str, int] = {}
    for r in readiness.values():
        counts[r] = counts.get(r, 0) + 1
    n_live = len(WIND_LAKE_IDS); live = n_live + len(point_meta)          # lakes with a state this run (point lakes only when a batch is on)
    run_last, run_ok = (run_summary, run_summary if run_summary and not run_summary.get("errors") else None) if run_summary else _newest_run(store, now)
    ledger = _read_ledger_lines(store, now)
    done = {(e.get("product"), e.get("cycle"), e.get("lake")) for e in ledger if e.get("status") == "complete"}
    def _miss(prod, recovered):
        if not any(e.get("product") == prod for e in ledger):
            return None                                  # no ledger evidence: never a fake 0
        return sum(1 for e in ledger if e.get("product") == prod and e.get("status") != "complete"
                   and ((e.get("product"), e.get("cycle"), e.get("lake")) in done) == recovered)
    fails = lambda prod: _miss(prod, False)              # never completed within the window
    recovered = lambda prod: _miss(prod, True)           # partial / failed first attempt, completed by catch-up
    newest = lambda prod: max((e.get("cycle") for e in ledger if e.get("product") == prod and e.get("status") == "complete"), default=None)
    errors_now = list(rep["errors"]) + list((run_last or {}).get("errors") or [])
    health = _health_status(errors_now, stale_lakes, n_live)             # the live lakes alone decide Wind's health
    registry = {
        "brainId": C.BRAIN_ID, "displayName": C.DISPLAY_NAME, "domain": C.DOMAIN, "question": C.QUESTION,
        "platform": PLATFORM,
        "stalenessModel": "TIME", "dependsOn": [],
        "schedule": {"cadence": C.JOB_SCHEDULE, "jobId": C.JOB_ID, "running": False},
        "descriptor": {"components": {"windState": {"status": "ACTIVE (candidate; production wind is Open-Meteo in /conditions)",
                                                   "inputs": ["NOAA NBM (hourly cycles)", "RTMA-RU (15 min)", "METAR (8 frozen stations)", "gs://sector-wind-candidate/wind/v1"],
                                                   "staleness": f"time-based: newest NBM cycle > {C.STALE_FORECAST_CYCLE_H} h or state > {C.STALE_AFTER_HOURS} h",
                                                   "recomputeWhen": ["every hour (wind-hourly)", "a newer NBM cycle is available"]}}},
        "version": C.BRAIN_VERSION, "schemaVersion": C.SCHEMA_VERSION, "enabled": True, "health": health,
        "status": "CALIBRATION", "supportedLakeCount": live, "profiledLakeCount": n_live + len(national),
        "readinessCounts": counts, "staleLakeCount": stale_lakes, "staleAfterHours": C.STALE_AFTER_HOURS,
        "staleRule": f"stale when the newest NBM cycle is > {C.STALE_FORECAST_CYCLE_H:g} h old, no current value exists, or generatedAt is > {C.STALE_GENERATED_MIN} min old",
        "lastSuccessfulRun": now_iso if not rep["errors"] else last.get("lastSuccessfulRun"),
        "lastError": {"at": now_iso, "message": errors_now[0][:300]} if errors_now else None,
        "deploymentVersion": dep,
        "breakdowns": {"readiness": counts, "stateKind": kinds,
                       "fetchQa": {"PASS (dev lakes)": n_live, **{s: sum(1 for m in national.values() if m["status"] == s) for s in ("PASS", "FLAGGED")}},
                       **({"pointState": {"batches": {b: sum(1 for v in point_meta.values() if v["batch"] == b) for b in sorted({p["batch"] for p in points.values()})},
                                          "lakes": len(point_meta), "stale": sum(1 for v in point_meta.values() if v["stale"] or v["kind"] == "unavailable"),
                                          "errors": len(point_errors), "latestError": point_errors[0][:300] if point_errors else None,
                                          "lakeKeys": sorted(point_live)}}
                          if (points or point_errors) else {})},
        "versions": [{"version": C.PRODUCTION_MODEL["modelId"], "date": None, "note": "Active production wind in Engine /conditions (Open-Meteo Best Match = HRRR then GFS)", "status": "CURRENT"},
                     {"version": C.CANDIDATE_MODEL, "date": "2026-10-06", "note": "Research candidate: NBM v5.0 + RTMA-RU + frozen CEM. Shadow only; NOT promoted", "status": "SHADOW"}],
        "activeProductionModel": C.PRODUCTION_MODEL, "researchCandidate": C.RESEARCH_CANDIDATE,
        "scores": legacy_score_copy(ev),
        "readinessDefinitions": {**C.READINESS_DEFINITIONS, LB.READINESS: LB.READINESS_DEFINITION} if point_meta else C.READINESS_DEFINITIONS,
        "stateKinds": C.STATE_KINDS,
        "runsPerMinute": round(1 / 60, 4), "updatedAt": now_iso,
        "publishMode": mode if mode == "scheduled" else "manual operator run: no scheduled publisher is deployed yet, so this data does not refresh on its own",
    }
    srcs = {
        "noaa-nbm-v5": {"provider": "NOAA/NWS (NODD s3://noaa-nbm-grib2-pds)", "type": "forecast", "provides": "10 m wind speed, direction, gust; qmd percentiles",
                        "staleThresholdHours": C.STALE_FORECAST_CYCLE_H, "latestObservationAt": None, "latestIssuedAt": newest("NBM"), "failures24h": fails("NBM"), "recoveredRetries24h": recovered("NBM")},
        "noaa-rtma-ru": {"provider": "NOAA/NWS (NODD s3://noaa-rtma-pds)", "type": "analysis", "provides": "15-min 2.5 km 10 m wind analysis",
                         "staleThresholdHours": C.ANALYSIS_MAX_AGE_H, "latestObservationAt": newest("RTMA-RU"), "failures24h": fails("RTMA-RU"), "recoveredRetries24h": recovered("RTMA-RU")},
        "iem-metar-wind": {"provider": "Iowa Environmental Mesonet ASOS/AWOS archive", "type": "observation", "provides": "airport 10 m wind (8 frozen stations)",
                           "staleThresholdHours": C.OBSERVATION_MAX_AGE_H, "latestObservationAt": max((m.get("observationAt") or "" for m in rep["lakes"].values()), default=None) or None,
                           "failures24h": fails("METAR"), "recoveredRetries24h": recovered("METAR")},
    }
    src_updates = {}
    for sid, s in srcs.items():
        f24 = s["failures24h"]
        st = "UNKNOWN" if f24 is None else ("HEALTHY" if f24 == 0 else ("WARNING" if f24 < 6 else "DEGRADED"))
        src_updates[f"sources/{sid}"] = {"sourceId": sid, **s, "ownerBrainId": C.BRAIN_ID, "brains": {C.BRAIN_ID: True}, "lakeCount": live, "health": st,
                                         "lastFetchAt": (run_last or {}).get("runAt"), "latencyMs": None,
                                         "notes": "wind-hourly ledger, last 24 h: failures24h = never completed; recoveredRetries24h = completed by catch-up"}
        src_updates[f"health/sources/{sid}"] = {"status": st, "lastFetchAt": (run_last or {}).get("runAt"), "failures24h": s["failures24h"],
                                                "recoveredRetries24h": s["recoveredRetries24h"]}
    writer.patch({f"brains/{C.BRAIN_ID}": registry, f"validation/{C.BRAIN_ID}": val_fleet, **src_updates}); rep["writes"] += 1

    # ── 4. health ─────────────────────────────────────────────────────────────────────────────
    dur = int((time.time() - t0) * 1000)
    job_err = ((run_last or {}).get("errors") or [None])[0]
    writer.patch({
        f"health/brains/{C.BRAIN_ID}": {"status": health, "lastRun": now_iso, "lastSuccess": registry["lastSuccessfulRun"], "durationMs": dur,
                                        "staleLakeCount": stale_lakes, "errorCount": len(errors_now), "latestError": errors_now[0][:300] if errors_now else None,
                                        "deployedVersion": dep, "publishMode": registry["publishMode"]},
        f"health/jobs/{C.JOB_ID}": {"displayName": "Wind hourly (NBM / RTMA-RU / METAR archive)" + (" + WindBrain publish" if mode == "scheduled" else ""),
                                    "kind": "Cloud Run Job", "brainPublishInJob": mode == "scheduled",
                                    "schedule": C.JOB_SCHEDULE, "status": "FAILED" if job_err else ("HEALTHY" if run_last else "UNKNOWN"),
                                    "lastRun": (run_last or {}).get("runAt"), "lastSuccess": (run_ok or {}).get("runAt"),
                                    "durationMs": int(1000 * run_last["seconds"]) if run_last and run_last.get("seconds") is not None else None,
                                    "latestError": job_err[:300] if job_err else None, "running": False},
    }); rep["writes"] += 1

    # ── 5. activity (only on change) ──────────────────────────────────────────────────────────
    events = []
    if last.get("version") != C.BRAIN_VERSION:
        events.append(("brain.version" if last.get("version") else "brain.registered", "success",
                       f"WindBrain {C.BRAIN_VERSION} publishing ({live} lakes live, {len(national)} profiled)", None))
    for lid in WIND_LAKE_IDS.values():
        before = (last.get("readiness") or {}).get(lid)
        if before and before != readiness.get(lid):
            sev = "warning" if readiness.get(lid) == "DEGRADED" else "success"
            events.append(("readiness.promoted" if _is_promotion(before, readiness.get(lid)) else "readiness.changed", sev,
                           f"Wind readiness {before} -> {readiness.get(lid)}", lid))
    if errors_now and not last.get("errors"):
        events.append(("run.failed", "critical", f"WindBrain run error: {errors_now[0][:120]}", None))
    if events:
        writer.patch({f"activity/{_event_id(now, C.BRAIN_ID, i)}": {"id": _event_id(now, C.BRAIN_ID, i), "at": now_iso, "kind": kind, "title": title,
                                                       "brainId": C.BRAIN_ID, **({"lakeId": lid} if lid else {}), "severity": sev}
                      for i, (kind, sev, title, lid) in enumerate(events)})
        try:
            prune_activity(writer, now)
        except Exception as e:
            rep["errors"].append(f"activity prune: {e!r}")
    rep["events"] = len(events)

    try:
        store.put_json("brain/wind/last_publish.json", {"at": now_iso, "version": C.BRAIN_VERSION,
                                                        "readiness": {l: readiness[l] for l in WIND_LAKE_IDS.values()},
                                                        "profileShas": {**last.get("profileShas", {}), **{lid: m["tableSha256"] for lid, m in national.items()}},
                                                        "lastSuccessfulRun": registry["lastSuccessfulRun"], "errors": errors_now[:3],
                                                        **({"pointLakeKeys": sorted(point_live)} if point_live else {})})
    except Exception as e:
        rep["errors"].append(f"last_publish: {e!r}")
    rep.update({"ok": not rep["errors"], "health": health, "readinessCounts": counts, "durationMs": dur, "national": len(national)})
    return rep


def safe_publish(*args, **kwargs) -> dict:
    """Entry point for the hourly job: absolutely never raises."""
    try:
        return publish(*args, **kwargs)
    except Exception as e:
        return {"ok": False, "errors": [f"publish crashed: {e!r}", traceback.format_exc()[-500:]]}
