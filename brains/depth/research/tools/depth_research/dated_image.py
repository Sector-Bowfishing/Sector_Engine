"""DEPTH-DATED-IMAGE-1: Depth's dry share against dated Landsat images and same-day lake levels (offline research only).

Depth says: with the level s ft below pool, the share of the pool surface that is dry is S(s) = (A(P) - A(P-s)) / A(P) (zones.py `dry`, from the
operator's elevation-area rating). A dated image shows which part of the pool surface is dry on a day whose level is known, so no wetness
summary and no long level history is needed. Everything that decides the result is in the frozen protocol JSON.

Order: `fetch --set seen`, `seen` (development, 7 lakes already used), `fetch --set counted`, `evaluate` (the one counted run).
`measure_*` never receives a rating. Its output is hashed into the ledger before any rating is joined.

  check-selection                 lakes, levels and depth steps, recomputed from files already on the mini (no image, no network)
  anchor-text                     the text the owner session posts on Sector_Ops #51
  fetch --set seen|counted --approval-comment ID --images DIR
  seen --images DIR --out DIR
  evaluate --images DIR --out DIR
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import functools
import gzip
import http.client
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from depth_research import satellite_share as SS
from depth_research.satellite_share import generic_share, lake_mean, load_curves, median, polygons, read_levels, share_bounds

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = SS.REPO
PROTOCOL_PATH = os.path.join(HERE, "records", "DEPTH-DATED-IMAGE-1.protocol.json")
FIRST_RESULT = os.path.join(HERE, "records", "DEPTH-SAT-SHARE-1.result.json")
CANDIDATES = os.path.join(REPO, "brains", "depth", "runtime", "knowledge", "candidates.json")
REGISTRY = os.path.join(REPO, "tools", "research", "sources.json")
RESULT_STEPS = frozenset({"seen-lakes", "evaluate"})
KEY = "primary"
PASSES = ("PASS_ALL", "PASS_SHARE_ONLY")


def protocol() -> dict:
    with open(PROTOCOL_PATH, encoding="utf-8") as fh:
        return json.load(fh)


# ---- levels and selection (no image) ------------------------------------------------------------------------------------------
def steady(levels: dict, max_step: float) -> dict:
    """Days whose level differs by at most max_step ft from the day before AND the day after: a daily value is then good to about that much
    at the satellite's mid-morning pass, whatever hour or day label the operator used."""
    out = {}
    for d, z in levels.items():
        day = dt.date.fromisoformat(d)
        near = [levels.get((day + dt.timedelta(i)).isoformat()) for i in (-1, 1)]
        if None not in near and max(abs(n - z) for n in near) <= max_step + 1e-9:
            out[d] = z
    return out


def step_of(pool: float, level: float, steps, half: float) -> float | None:
    """The depth step (0 = pool) this level belongs to, or None. Steps are at least 1 ft apart and half <= 0.5, ties go to the shallower."""
    hit = [x for x in steps if abs(pool - x - level) <= half + 1e-9]
    return min(hit, key=lambda x: (round(abs(pool - x - level), 6), x)) if hit else None


def step_days(levels: dict, pool: float, p: dict) -> dict:
    s = steady(levels, p["levels"]["maxDailyStepFt"])
    return {x: sum(abs(pool - x - z) <= p["levels"]["halfWidthFt"] + 1e-9 for z in s.values()) for x in [0] + p["edgesFt"]}


def outline_size(geometry: dict) -> tuple[float, float]:
    """(km2, share of the outline's area that lies in edge pixels = shoreline length x 30 m / area)."""
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    area = shore = 0.0
    for poly in polys:
        for i, ring in enumerate(poly):
            c = math.cos(math.radians(sum(q[1] for q in ring) / len(ring)))
            s = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:]))
            shore += sum(math.hypot((b[0] - a[0]) * c, b[1] - a[1]) for a, b in zip(ring, ring[1:])) * 111.195
            area += (1 if i == 0 else -1) * abs(s) / 2 * 111.195 ** 2 * c
    return area, shore * 0.03 / area


def series_files(root: str, curve: dict, rule: dict) -> list[str]:
    """Stored observed level files of the rating's own dam (same Corps office and location); rule curves, forecasts and tests are out."""
    want = {str(curve["seriesLocation"]).replace("_", " "), curve["ratingId"].split(".")[0].replace("_", " ")}
    bad, out = re.compile(rule["excludeVersions"], re.I), []
    for folder in rule["folders"]:
        for f in sorted(os.listdir(os.path.join(root, folder))):
            m = re.match(r"cwms_([A-Z]+)_(.+?)\.Elev\.(.+)\.csv\.gz$", f)
            if m and m[1] == curve["office"] and m[2].replace("_", " ") in want and not bad.search(m[3]):
                out.append(f"{folder}/{f}")
    return out


def select(p: dict, root: str, curves: dict) -> dict:
    """The counted lakes, from ratings, outlines and stored levels only. Must reproduce the registered list."""
    rule, first = p["selection"], SS.protocol()["lakes"]
    with open(CANDIDATES, encoding="utf-8") as fh:
        published = {c["lakeId"] for c in json.load(fh)["candidates"] if (c.get("referenceZones") or {}).get("kind") == "stage-area-rating"}
    past = set(first) | set(rule["earlierSatelliteComparison"]["lakes"])
    names = [k for k in sorted(curves) if k in published and k not in past and curves[k]["office"] not in rule["excludeOffices"]]
    geo = polygons(os.path.join(root, p["shared"]["polygons"]["path"]), names)
    out = {}
    for k in names:
        c, pool = curves[k], curves[k]["poolFt"]
        got = [(len(lv), f, lv) for f in series_files(root, c, rule) for lv in [read_levels(os.path.join(root, f), *p["sets"]["counted"]["window"])]]
        if not got:
            continue
        n, f, lv = max(got, key=lambda g: (g[0], g[1]))
        if n < rule["minLevelDays"] or outline_size(geo[k])[1] > rule["maxEdgePixelShare"]:
            continue
        days = step_days(lv, pool, p)
        edges = [x for x in p["edgesFt"] if days[x] >= rule["minEdgeDays"] and len(set(share_bounds(c, pool, x))) == 1]
        if days[0] >= rule["minPoolDays"] and edges:
            out[k] = {"path": f, "edgesFt": edges, "steadyDays": {str(x): d for x, d in days.items()}}
    return out


# ---- measurement (never sees a rating) ----------------------------------------------------------------------------------------
QA_BAD = 0b111111                        # QA_PIXEL bits 0-5: fill, dilated cloud, cirrus, cloud, cloud shadow, snow


def clear(qa):
    return (qa & QA_BAD) == 0


def water(img: dict, how: str):
    """MNDWI > 0 is green > SWIR1; Collection 2 uses one scale and offset for both bands, so the stored numbers compare directly."""
    return img["green"] > img["swir"] if how == "mndwi" else (img["qa"] >> 7) & 1 == 1


def usable(img: dict):
    return clear(img["qa"]) & (img["green"] > 0) & (img["swir"] > 0)


def grow(open_, seed):
    """Pixels of `open_` 8-connected to `seed & open_`."""
    import numpy as np
    rows, cols = open_.shape
    o = np.zeros((rows + 2, cols + 2), bool)
    o[1:-1, 1:-1] = open_
    s = np.zeros_like(o)
    s[1:-1, 1:-1] = seed & open_
    w, todo, stack, keep = cols + 2, bytearray((o & ~s).tobytes()), np.flatnonzero(s).tolist(), s.copy().ravel()
    near = (-w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1)
    while stack:
        i = stack.pop()
        for d in near:
            if todo[i + d]:
                todo[i + d] = 0
                keep[i + d] = True
                stack.append(i + d)
    return keep.reshape(o.shape)[1:-1, 1:-1]


def within_pad(outline, pad: int):
    import numpy as np
    r, c = np.flatnonzero(outline.any(1)), np.flatnonzero(outline.any(0))
    box = np.zeros_like(outline)
    box[max(0, r[0] - pad):r[-1] + pad + 1, max(0, c[0] - pad):c[-1] + pad + 1] = True
    return box


def measure_lake(outline, images: list, m: dict, how: str, pad: int) -> dict:
    """images: [{id, date, level, step, green, swir, qa}], step 0 = at pool. Returns the observed dry share per step and what was dropped.
    The pool surface is the water seen in most clear at-pool images, grown from the outline. Every share is over that surface's clear pixels."""
    import numpy as np
    drop = []
    refs = [i for i in images if i["step"] == 0]
    if len(refs) < m["minPoolImages"]:
        return {"measured": False, "why": f"{len(refs)} at-pool images", "steps": {}, "dropped": drop}
    ok, wet = {i["id"]: usable(i) for i in images}, {i["id"]: water(i, how) for i in images}
    seen = sum(ok[i["id"]].astype("int32") for i in refs)
    hits = sum((ok[i["id"]] & wet[i["id"]]).astype("int32") for i in refs)
    pool = grow((seen >= 2) & (hits * 2 > seen) & within_pad(outline, pad), outline)
    n = int(pool.sum())
    if not n:
        return {"measured": False, "why": "no pool surface", "steps": {}, "dropped": drop}
    core = pool.copy()                                                          # wet in at least half the clear images of EVERY step, the lowest included
    for step in {i["step"] for i in images}:
        s = [i["id"] for i in images if i["step"] == step]
        n_ok, n_wet = sum(ok[j].astype("int32") for j in s), sum((ok[j] & wet[j]).astype("int32") for j in s)
        core &= (n_ok > 0) & (n_wet >= m["coreWetShare"] * n_ok)
    good = []
    for i in images:
        v = ok[i["id"]] & pool
        k = v & core
        if v.sum() < m["minClearShare"] * n:
            drop.append([i["id"], "cloud over the pool surface"])
        elif not k.any() or (wet[i["id"]] & k).sum() < m["minCoreWet"] * k.sum():
            drop.append([i["id"], "always-wet core not seen as water (glint, haze or missed cloud)"])
        else:
            good.append((i["step"], i["level"], float((wet[i["id"]] & v).sum() / v.sum()), i["date"]))
    ref = [g for g in good if g[0] == 0]
    out = {"measured": False, "poolKm2": n * 0.0009, "poolImages": len(ref), "steps": {}, "dropped": drop}
    if len(ref) < m["minPoolImages"]:
        return dict(out, why=f"{len(ref)} good at-pool images")
    f = [g[2] for g in ref]
    if max(f) - min(f) > m["maxPoolSpread"]:
        return dict(out, why=f"at-pool images disagree by {max(f) - min(f):.3f} of the surface")
    out.update(poolLevelFt=median([g[1] for g in ref]), poolSpread=max(f) - min(f))
    for x in sorted({g[0] for g in good} - {0}):
        s = [g for g in good if g[0] == x]
        if len(s) >= m["minStepImages"]:
            out["steps"][str(x)] = {"levelFt": median([g[1] for g in s]), "dry": 1 - median([g[2] for g in s]) / median(f), "images": len(s),
                                    "leafOffImages": sum(int(g[3][5:7]) in (11, 12, 1, 2, 3) for g in s)}
    out["measured"] = bool(out["steps"])
    return out if out["measured"] else dict(out, why="no depth step with enough images")


def enough(measures: dict, crit: dict) -> list:
    """The blind gate: reasons the test cannot be scored. Decided from measurements alone."""
    ok = [v for v in measures.values() if v["measured"]]
    pairs = sum(len(v["steps"]) for v in ok)
    return ([f"{pairs} pairs, {crit['minPairs']} needed"] if pairs < crit["minPairs"] else []) + (
        [f"{len(ok)} lakes, {crit['minLakes']} needed"] if len(ok) < crit["minLakes"] else [])


# ---- scoring ------------------------------------------------------------------------------------------------------------------
def equivalent_ft(curve: dict, pool: float, share: float) -> float:
    """satellite_share.equivalent_depth by bisection (ratings are monotone): smallest x on a 0.01 ft grid with S(x) >= share, else the floor."""
    lo, hi = 0, int(math.floor((pool - curve["elevFt"][0]) * 100 + 1e-6))
    if share_bounds(curve, pool, hi / 100)[0] < share - 1e-12:
        return hi / 100
    while lo < hi:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if share_bounds(curve, pool, mid / 100)[0] >= share - 1e-12 else (mid + 1, hi)
    return lo / 100


@functools.lru_cache(maxsize=None)
def typical(lake: str, x: float) -> float:
    return generic_share(load_curves(), lake, x)


def join(measures: dict, curves: dict) -> list:
    """One row per lake and step. The rating is read at the levels the images really had, so level mismatch is not charged to Depth."""
    rows = []
    for lake in sorted(measures):
        m = measures[lake]
        for step, s in sorted(m["steps"].items(), key=lambda t: float(t[0])) if m["measured"] else []:
            c, z0 = curves[lake], m["poolLevelFt"]
            down = z0 - s["levelFt"]
            lo, hi = share_bounds(c, z0, down)
            if hi - lo > 1e-9:
                continue                                                        # below the rating's floor: Depth makes no point claim
            rows.append({"lake": lake, "edgeFt": float(step), "x": down, "predicted": lo, "observed": s["dry"], "generic": typical(lake, round(down, 2)),
                         "equivalentFt": equivalent_ft(c, z0, s["dry"])})
    return rows


ERR = {"rating": lambda r: abs(r["predicted"] - r["observed"]), "zero": lambda r: abs(r["observed"]), "generic": lambda r: abs(r["generic"] - r["observed"]),
       "ft": lambda r: abs(r["equivalentFt"] - r["x"])}


def assess(rows: list, crit: dict) -> dict:
    """C1-C3 exactly as DEPTH-SAT-SHARE-1 scored them, plus C1b: C1 again on the pairs where a miss is possible at all."""
    tol, lakes = crit["toleranceAbs"], {r["lake"] for r in rows}
    if len(rows) < crit["minPairs"] or len(lakes) < crit["minLakes"]:
        return {"verdict": "INCONCLUSIVE", "why": ["too few pairs or lakes"], "pairs": len(rows), "lakes": len(lakes)}
    mae = {k: lake_mean(rows, f) for k, f in ERR.items()}
    within = sum(ERR["rating"](r) <= tol for r in rows) / len(rows)
    big = [r for r in rows if max(r["predicted"], r["observed"]) > tol]
    big_ok = sum(ERR["rating"](r) <= tol for r in big) / len(big) if big else None
    judged = len(big) >= crit["minBigPairs"] and len({r["lake"] for r in big}) >= crit["minBigLakes"]
    c = {"C1": within >= crit["minShareWithin"], "C1b": big_ok >= crit["minShareWithin"] if judged else None,
         "C2": mae["rating"] < min(mae["zero"], mae["generic"]), "C3": mae["ft"] <= crit["maxMaeFt"]}
    v = "FAIL" if not (c["C1"] and c["C2"]) or c["C1b"] is False else "PASS_ALL" if c["C3"] else "PASS_SHARE_ONLY"
    return {"verdict": v, "criteria": c, "pairs": len(rows), "lakes": len(lakes), "shareWithinTolerance": within, "bigPairs": len(big), "bigWithin": big_ok,
            "maeShare": {k: mae[k] for k in ("rating", "zero", "generic")}, "maeFt": mae["ft"],
            "biasShare": lake_mean(rows, lambda r: r["predicted"] - r["observed"])}


def beats_guesses(rows: list, n: int, seed: int = 1) -> float:
    """Share of n lake resamples in which the rating's mean error is below both guesses'."""
    by = {}
    for r in rows:
        by.setdefault(r["lake"], []).append(r)
    one = [[sum(map(ERR[k], v)) / len(v) for k in ("rating", "zero", "generic")] for _, v in sorted(by.items())]
    rng, win = random.Random(seed), 0
    for _ in range(n):
        s = rng.choices(one, k=len(one))
        a, z, g = (sum(q[i] for q in s) for i in range(3))
        win += a < min(z, g)
    return win / n


def decide(rows: list, variants: dict, flagged, crit: dict) -> dict:
    """FAIL is final. Only a PASS can be downgraded, so INCONCLUSIVE can never rescue Depth. `variants`: {name: rows} of the registered re-measurements;
    `flagged`: lakes whose satellite and rated pool areas differ by more than the registered share."""
    out = assess(rows, crit)
    if out["verdict"] not in PASSES:
        return out
    lakes = {r["lake"] for r in rows}
    checks = dict(variants, withoutFlaggedLakes=[r for r in rows if r["lake"] not in flagged])
    got = {k: assess(v, crit)["verdict"] for k, v in checks.items()}
    why = [f"{k}: {v}" for k, v in got.items() if v not in PASSES]
    if out["criteria"]["C1b"] is None:
        why.append("too few pairs where a miss is possible")
    if len(lakes & set(flagged)) > crit["maxFlaggedLakeShare"] * len(lakes):
        why.append("pool surface uncertain at too many lakes")
    win = beats_guesses(rows, crit["resamples"])
    if win < crit["minResampleWins"]:
        why.append(f"beats both guesses in only {win:.0%} of lake resamples")
    v = "INCONCLUSIVE" if why else "PASS_ALL" if {out["verdict"], *got.values()} == {"PASS_ALL"} else "PASS_SHARE_ONLY"
    return dict(out, verdict=v, why=why, variants=got, resampleWins=win)


def attribute(rows: list, points: list, tol: float) -> dict:
    """The five points the first test missed, looked at again. Development only: it changes no verdict, old or new."""
    by, got = {(r["lake"], r["edgeFt"]): r for r in rows}, []
    for q in points:
        r = by.get((q["lake"], float(q["edgeFt"])))
        gap = None if r is None else ERR["rating"](r)
        got.append(dict(q, datedGap=gap, reading="NOT_MEASURED" if r is None else "STILL_MISSES" if gap > tol else "MISS_GONE" if gap <= q["oldGap"] / 2 else "UNCLEAR"))
    lake = {}
    for g in got:
        lake.setdefault(g["lake"], set()).add(g["reading"])
    one = {k: next(iter(v - {"NOT_MEASURED"})) if len(v - {"NOT_MEASURED"}) == 1 else "UNCLEAR" for k, v in lake.items()}
    n = {k: list(one.values()).count(k) for k in ("MISS_GONE", "STILL_MISSES")}
    ans = ("MOSTLY_THE_METHOD" if n["MISS_GONE"] >= 2 and not n["STILL_MISSES"] else "NOT_THE_METHOD" if n["STILL_MISSES"] >= 2 and not n["MISS_GONE"] else "UNCLEAR")
    return {"answer": ans, "lakes": one, "points": got}


# ---- images (network: only after Michael's recorded yes) ----------------------------------------------------------------------
def host(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def require_approval(p: dict, comment_id: str, api=None) -> None:
    """The download needs a comment on Sector_Ops #51 headed `## Owner approval (Michael` that names this protocol and both hosts, and both hosts in the registry.
    It finds names, not meaning: a person must first read the comment and confirm that it really approves."""
    api = api or (lambda path: subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout)
    c = json.loads(api(f"repos/Sector-Bowfishing/Sector_Ops/issues/comments/{int(comment_id)}"))
    if not (c["issue_url"].endswith("/51") and c["body"].lstrip().startswith("## Owner approval (Michael")
            and all(t in c["body"] for t in [p["protocolId"], *p["source"]["hosts"]])):
        raise SystemExit(f"comment {comment_id} is not an owner approval of {p['protocolId']} on Sector_Ops #51: nothing is downloaded")
    with open(REGISTRY, encoding="utf-8") as fh:
        known = {h for s in json.load(fh)["sources"] if s.get("status") == "ACTIVE" for h in s["hosts"]}
    missing = sorted(set(p["source"]["hosts"]) - known)
    if missing:
        raise SystemExit(f"not in tools/research/sources.json: {missing}. Register them first; nothing is downloaded")


class SceneMismatch(Exception):
    """The scene itself does not fit the lake's grid: it will never be usable, so it is refused for good."""


class Meter:
    """Bytes received so far. The count is kept beside the ledger, so a restart, the second set or another --images folder goes on from it.
    A request is counted in full before it is sent and corrected afterwards: a crash can only make the count too high."""

    def __init__(self, path: str, ceiling: int):
        self.path, self.ceiling, self.used = path, ceiling, 0
        self.lock = open(path + ".lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("another download for this protocol is running") from None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                self.used = int(json.load(fh)["bytes"])

    def take(self, n: int) -> None:
        if self.used + n > self.ceiling:
            raise SystemExit(f"download ceiling: {self.used / 1e9:.2f} GB used, {self.ceiling / 1e9:g} GB approved. Stop; more needs a new yes from Michael")
        self.add(n)

    def add(self, n: int) -> None:
        self.used += n
        save_json(self.path, {"bytes": self.used, "ceiling": self.ceiling})


def save_json(path: str, value) -> None:
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(path + ".tmp", path)


class Web:
    """The registered hosts only; robots.txt first (RFC 9309, the lake census rules); one request a second per host; every byte metered.
    All traffic, image pieces included, goes through `_send`, which never follows a redirect: it stops the run."""

    def __init__(self, p: dict, meter):
        sys.path[:0] = [os.path.join(REPO, "tools", "research")]
        from lake_gauge_census import RobotsRules, _NoRedirect
        self.p, self.meter, self.rules, self.last, self.token = p["source"], meter, {}, {}, (0.0, "")
        self._parse, self.open = RobotsRules, urllib.request.build_opener(_NoRedirect).open

    def _send(self, url: str, body=None, span=None, robots: bool = False):
        """The reply's bytes, or for span=(start, length) the piece and the whole file's size. SystemExit = stop now, nothing is held against a scene;
        OSError = a fault that may be the scene's."""
        h = host(url)
        most = span[1] if span else self.p["replyLimitBytes"]
        head = {"User-Agent": self.p["userAgent"], **({"Content-Type": "application/json"} if body else {}),
                **({"Range": f"bytes={span[0]}-{span[0] + span[1] - 1}"} if span else {})}
        self.meter.take(most)
        got = b""
        time.sleep(max(0.0, self.last.get(h, 0) + 1 - time.monotonic()))
        self.last[h] = time.monotonic()
        try:
            with self.open(urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=head), timeout=60) as r:
                if span and r.status != 206:
                    raise SystemExit(f"{h} does not serve parts of a file: stop")
                got = r.read(most + 1)
                size = int(r.headers["Content-Range"].rsplit("/", 1)[1]) if span else len(got)
        except urllib.error.HTTPError as e:
            e.close()
            if 300 <= e.code < 400:
                raise SystemExit(f"{h} answered with a redirect: it is not followed. Stop") from None
            if e.code in (401, 403, 429) and not robots:
                raise SystemExit(f"{h} refused ({e.code}): stop. No other host is tried") from None
            raise
        except (http.client.HTTPException, KeyError, TypeError, ValueError, AttributeError) as e:
            raise OSError(f"broken reply from {h} ({type(e).__name__})") from None
        finally:
            self.meter.add(len(got) - most)
        if len(got) > most:
            raise SystemExit(f"{h} sent more than was asked for: stop")
        if span and len(got) != min(span[1], size - span[0]):
            raise OSError(f"short reply from {h}")
        return (got, size) if span else got

    def check(self, url: str) -> None:
        h = host(url)
        if not url.startswith("https://") or h not in self.p["hosts"]:
            raise SystemExit(f"{h} is not a registered host")
        if h not in self.rules:
            try:
                self.rules[h] = self._parse(self._send(f"https://{h}/robots.txt", robots=True).decode("utf-8", "replace"), self.p["userAgent"])
            except urllib.error.HTTPError as e:
                self.rules[h] = self._parse("" if 400 <= e.code < 500 and e.code not in (401, 403, 429) else "User-agent: *\nDisallow: /", self.p["userAgent"])
            except OSError:
                self.rules[h] = self._parse("User-agent: *\nDisallow: /", self.p["userAgent"])
        if not self.rules[h].allows(url):
            raise SystemExit(f"robots.txt of {h} does not allow this path (or did not answer): stop, NOT_RUN. No other host is tried")

    def _json(self, url: str, key: str, body=None):
        """A search or token reply. A failure here is never the fault of the scene being read, so it stops the run and counts against nothing."""
        self.check(url)
        try:
            return json.loads(self._send(url, body))[key]
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise SystemExit(f"{host(url)} gave no usable {key} reply ({type(e).__name__}); nothing was skipped. Run the same command again later") from None

    def search(self, box, start: str, end: str) -> list:
        got = self._json(self.p["search"], "features", {"collections": [self.p["collection"]], "bbox": box, "limit": self.p["pageLimit"],
                                                       "fields": {"include": self.p["fields"]}, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z"})
        if len(got) >= self.p["pageLimit"]:
            raise SystemExit("a search page is full: the scene list may be incomplete")
        return got

    def signed(self, href: str) -> str:
        self.check(href)
        if time.monotonic() - self.token[0] > 1500 or not self.token[1]:
            self.token = (time.monotonic(), str(self._json(self.p["token"], "token")))
        return f"{href}?{self.token[1]}"

    def read(self, href: str, band: str, frame: dict):
        """One band of one scene, cut to the lake's frame (zeros outside the scene). GDAL gets the bytes from Pieces and opens no connection."""
        remote = Pieces(self, self.signed(href))
        import rasterio
        from rasterio.errors import RasterioError
        from rasterio.windows import Window
        try:                                                                    # `opener` reads pieces; handing over a file object would load all of it first
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open("scene.tif", opener=remote.opener) as src:
                col, row = (frame["west"] - src.transform.c) / 30, (src.transform.f - frame["north"]) / 30
                if src.crs is None or src.crs.to_epsg() != frame["epsg"] or src.res != (30.0, 30.0) or abs(col - round(col)) + abs(row - round(row)) > 1e-6:
                    raise SceneMismatch("scene grid does not line up with the lake frame")
                out = src.read(1, window=Window(round(col), round(row), frame["cols"], frame["rows"]), boundless=True, fill_value=1 if band == "qa_pixel" else 0)
        except RasterioError as e:
            raise remote.fault or OSError(type(e).__name__) from None
        if remote.fault:                                                        # GDAL can hide a failed read: never return what it filled in
            raise remote.fault
        return out


class Pieces:
    """A remote file read in 64 KB steps through Web, each step at most once. A failure is kept in `fault`, because GDAL would swallow it."""
    STEP = 1 << 16

    def __init__(self, web, url: str):
        self.web, self.url, self.fault = web, url, None
        first, self.size = web._send(url, span=(0, self.STEP))
        self.have = {0: first}

    def opener(self, path: str, mode: str = "rb"):
        if path != "scene.tif" or "r" not in mode:                              # GDAL also looks for side files
            raise FileNotFoundError(path)
        return Cursor(self)

    def get(self, start: int, end: int) -> bytes:
        if self.fault or end <= start:
            return b""
        first, last = start // self.STEP, (end - 1) // self.STEP
        try:
            need = [i for i in range(first, last + 1) if i not in self.have]
            while need:                                                         # one request per unbroken run of missing steps
                run = next((k for k in range(1, len(need)) if need[k] != need[0] + k), len(need))
                got, _ = self.web._send(self.url, span=(need[0] * self.STEP, run * self.STEP))
                self.have.update({need[0] + k: got[k * self.STEP:(k + 1) * self.STEP] for k in range(run)})
                need = need[run:]
        except (Exception, SystemExit) as e:
            self.fault = e
            return b""
        return b"".join(self.have[i] for i in range(first, last + 1))[start - first * self.STEP:end - first * self.STEP]


class Cursor(io.RawIOBase):
    """One open handle on a Pieces file."""

    def __init__(self, file: Pieces):
        super().__init__()
        self.file, self.pos = file, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, to: int, how: int = 0) -> int:
        self.pos = to + (0, self.pos, self.file.size)[how]
        return self.pos

    def read(self, n: int = -1) -> bytes:
        got = self.file.get(self.pos, self.file.size if n is None or n < 0 else min(self.pos + n, self.file.size))
        self.pos += len(got)
        return got


def epsg_of(item: dict) -> int:
    q = item["properties"]
    return int(q.get("proj:epsg") or str(q["proj:code"]).split(":")[1])


def quarters(start: str, end: str) -> list:
    y, m, out = int(start[:4]), (int(start[5:7]) - 1) // 3 * 3 + 1, []
    while f"{y}-{m:02d}-01" <= end:
        ny, nm = (y, m + 3) if m < 10 else (y + 1, 1)
        last = (dt.date(ny, nm, 1) - dt.timedelta(1)).isoformat()
        out.append((max(start, f"{y}-{m:02d}-01"), min(end, last)))
        y, m = ny, nm
    return out


def ranked(items: list, geometry: dict, levels: dict, pool: float, steps, p: dict) -> tuple[list, int | None]:
    """Candidate scenes [(step, cloud, date, id, level, item)] in the registered order, from metadata and levels only: Landsat 8/9 tier 1, whole outline
    inside the scene, scene cloud at or under the limit, a steady level inside a depth step, and the lake's most common map zone."""
    sys.path[:0] = [os.path.join(REPO, "tools", "research")]
    from lake_gauge_census import point_in, polygons_of
    shore = [q for poly in polygons_of(geometry) for q in poly[0]]
    west, east, south, north = min(q[0] for q in shore), max(q[0] for q in shore), min(q[1] for q in shore), max(q[1] for q in shore)
    day, rule, out = steady(levels, p["levels"]["maxDailyStepFt"]), p["images"], []
    for it in {i["id"]: i for i in items}.values():
        q = it["properties"]
        date = q["datetime"][:10]
        step = step_of(pool, day[date], [0] + list(steps), p["levels"]["halfWidthFt"]) if date in day else None
        foot = polygons_of(it["geometry"])
        if (step is not None and q["platform"] in rule["platforms"] and q["landsat:collection_category"] == "T1" and q["eo:cloud_cover"] <= rule["maxSceneCloudPct"]
                and all(point_in(foot, x, y) for x in (west, east) for y in (south, north))):
            out.append((step, q["eo:cloud_cover"], date, it["id"], day[date], it))
    if not out:
        return [], None
    zones = [epsg_of(c[5]) for c in out]
    zone = min(set(zones), key=lambda z: (-zones.count(z), z))
    return sorted((c for c in out if epsg_of(c[5]) == zone), key=lambda c: c[:4]), zone


def frame_of(geometry: dict, epsg: int, pad: int) -> tuple[dict, object]:
    """(the lake's fixed 30 m grid, outline mask). Landsat scene corners sit on odd multiples of 15 m."""
    import rasterio.warp
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin
    g = rasterio.warp.transform_geom("EPSG:4326", f"EPSG:{epsg}", geometry)
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    xs, ys = [q[0] for poly in polys for q in poly[0]], [q[1] for poly in polys for q in poly[0]]
    west = math.floor((min(xs) - 15) / 30) * 30 + 15 - 30 * pad
    north = math.ceil((max(ys) - 15) / 30) * 30 + 15 + 30 * pad
    f = {"epsg": epsg, "west": west, "north": north, "cols": math.ceil((max(xs) - west) / 30) + pad, "rows": math.ceil((north - min(ys)) / 30) + pad}
    return f, ~geometry_mask([g], (f["rows"], f["cols"]), from_origin(west, north, 30, 30))


def save_npz(path: str, **arrays) -> str:
    """Written whole or not at all; returns the sha256."""
    import numpy as np
    from protocol_run_ledger import sha256_file
    with open(path + ".tmp", "wb") as fh:
        np.savez_compressed(fh, **arrays)
    os.replace(path + ".tmp", path)
    return sha256_file(path)


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_lake(name: str, geometry: dict, levels: dict, pool: float, lake: dict, pad: int, span, p: dict, web, folder: str) -> dict:
    """Download the registered number of clear images per depth step. The cloud band is read first; the two water bands only for images that pass.
    progress.json keeps the scene list, every decision and every fault, so a restart goes on where it stopped and reads no scene twice."""
    from protocol_run_ledger import sha256_file
    rule, bands = p["images"], p["source"]["bands"]
    os.makedirs(folder, exist_ok=True)
    state = os.path.join(folder, "progress.json")
    if os.path.exists(state):
        with open(state, encoding="utf-8") as fh:
            g = json.load(fh)
    else:
        shore = [q for poly in (geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]) for q in poly[0]]
        box = [min(q[0] for q in shore), min(q[1] for q in shore), max(q[0] for q in shore), max(q[1] for q in shore)]
        order, zone = ranked([i for a, b in quarters(*span) for i in web.search(box, a, b)], geometry, levels, pool, lake["edgesFt"], p)
        g = {"listedAt": now(), "zone": zone, "faults": {}, "done": {},
             "order": [[*c[:5], {b: c[5]["assets"].get(b, {}).get("href", "").split("?")[0] for b in bands}] for c in order]}
        save_json(state, g)
    out = {"lake": name, "images": [], "refused": [], "scenes": len(g["order"]), "listedAt": g["listedAt"], "frame": None, "sha256": {}}
    if not g["order"]:
        return out
    frame, outline = frame_of(geometry, g["zone"], pad)
    out["frame"], out["sha256"]["outline.npz"] = frame, save_npz(os.path.join(folder, "outline.npz"), outline=outline)
    for step in [0] + list(lake["edgesFt"]):
        quota = rule["quota"]["pool" if step == 0 else "step"]
        days, tries = set(), 0
        for _, cloud, date, sid, level, urls in (c for c in g["order"] if c[0] == step):
            if len(days) >= quota or tries >= quota * rule["triesPerImage"]:
                break
            if date in days:
                continue
            tries += 1
            path, got = os.path.join(folder, sid + ".npz"), g["done"].get(sid)
            if got is None:
                if g["faults"].get(sid, 0) >= rule["readFailuresBeforeSkip"]:
                    got = {"refused": "unreadable in three separate runs"}
                else:
                    try:
                        got = one_scene(web, urls, frame, outline, rule, path)
                    except SceneMismatch as e:
                        got = {"refused": str(e)}
                    except OSError as e:                                        # a network fault must not quietly change which images are used
                        g["faults"][sid] = g["faults"].get(sid, 0) + 1
                        save_json(state, g)
                        raise SystemExit(f"{name}: {sid} could not be read ({type(e).__name__}); nothing was skipped. Run the same command again later")
                g["done"][sid] = got
                save_json(state, g)
            elif "sha256" in got and sha256_file(path) != got["sha256"]:
                raise SystemExit(f"{name}: {sid} changed since download")
            if "refused" in got:
                out["refused"].append([sid, step, got["refused"]])
                continue
            days.add(date)
            out["sha256"][sid + ".npz"] = got["sha256"]
            out["images"].append({"id": sid, "date": date, "level": level, "step": step, "cloud": cloud, "urls": urls, "retrievedAt": got["retrievedAt"]})
    return out


def one_scene(web, urls: dict, frame: dict, outline, rule: dict, path: str) -> dict:
    if not all(urls.values()):
        raise SceneMismatch("a band is missing")
    qa = web.read(urls["qa_pixel"], "qa_pixel", frame)
    share = float(clear(qa)[outline].mean())
    if share < rule["minClearOutline"]:
        return {"refused": round(share, 3)}
    green, swir = web.read(urls["green"], "green", frame), web.read(urls["swir16"], "swir16", frame)
    return {"sha256": save_npz(path, green=green.astype("uint16"), swir=swir.astype("uint16"), qa=qa.astype("uint16")), "retrievedAt": now()}


def slug(lake: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", lake).strip("_")


def cleared(led) -> dict:
    """The development run, which must exist and have found no registered fault."""
    seen = led.require("seen-lakes", KEY)
    if seen["result"].get("countedRun") != "GO":
        raise SystemExit("the development run recorded a fault: this protocol is withdrawn and a new id is needed")
    return seen


def fetch(which: str, images: str, comment_id: str) -> None:
    p = protocol()
    require_approval(p, comment_id)
    led = open_ledger(images)
    led.require_external_anchor()
    if which == "counted":
        cleared(led)
    files, curves, sets = verified_inputs(p, which), load_curves(), p["sets"][which]
    web = Web(p, Meter(os.path.join(led.dir, p["protocolId"] + ".bytes.json"), int(p["source"]["ceilingGB"] * 1e9)))
    geo, top = polygons(files["polygons"], sets["lakes"]), os.path.join(images, which)
    if os.path.exists(os.path.join(top, "manifest.json")):
        raise SystemExit("this set is already complete; it is never fetched twice")
    done = {}
    for k, v in sets["lakes"].items():
        folder = os.path.join(top, slug(k))
        done[k] = fetch_lake(k, geo[k], read_levels(files["levels:" + k], *sets["window"]), curves[k]["poolFt"], v, max([sets["growPadPx"], *sets["variantPadsPx"]]),
                             sets["window"], p, web, folder)
        print(k, {s: sum(i["step"] == s for i in done[k]["images"]) for s in [0] + v["edgesFt"]}, flush=True)
    save_json(os.path.join(top, "manifest.json"), {"protocol": p["protocolId"], "set": which, "approvalComment": int(comment_id), "collection": p["source"]["collection"],
                                                   "licence": p["source"]["licence"], "search": p["source"]["search"], "completedAt": now(), "lakes": done})


# ---- the two scored steps -----------------------------------------------------------------------------------------------------
def open_ledger(out: str | None = None):
    from protocol_run_ledger import Ledger, sha256_file
    return Ledger.for_brain("depth", protocol()["protocolId"], sha256_file(PROTOCOL_PATH), repo=REPO, forbid_under=[out] if out else [], result_steps=RESULT_STEPS)


def input_files(p: dict, which: str) -> dict:
    """{name: (path, registered sha256)}"""
    root = SS.lake_data_root()
    f = {"levels:" + k: (os.path.join(root, v["path"]), v["sha256"]) for k, v in p["sets"][which]["lakes"].items()}
    f["polygons"] = (os.path.join(root, p["shared"]["polygons"]["path"]), p["shared"]["polygons"]["sha256"])
    f.update({k: (os.path.join(REPO, p[k]["path"]), p[k]["sha256"]) for k in ("curves", "firstResult")})
    return f


def verified_inputs(p: dict, which: str) -> dict:
    from protocol_run_ledger import sha256_file
    f = input_files(p, which)
    bad = [k for k, (path, want) in f.items() if sha256_file(path) != want]
    if bad:
        raise SystemExit(f"input hash differs from the protocol: {bad}")
    return {k: path for k, (path, _) in f.items()}


def load_images(top: str, note: dict):
    import numpy as np
    from protocol_run_ledger import sha256_file
    base = os.path.join(top, slug(note["lake"]))
    bad = [f for f, want in note["sha256"].items() if sha256_file(os.path.join(base, f)) != want]
    if bad:
        raise SystemExit(f"{note['lake']}: image files changed since download: {bad}")
    if not note["images"]:
        return None, []
    with np.load(os.path.join(base, "outline.npz")) as z:
        outline = z["outline"]
    out = []
    for i in note["images"]:
        with np.load(os.path.join(base, i["id"] + ".npz")) as z:
            out.append(dict(i, green=z["green"], swir=z["swir"], qa=z["qa"]))
    return outline, out


def measure_all(p: dict, which: str, top: str, manifest: dict) -> dict:
    """{variant: {lake: measurement}}. No rating, pool area or first-test value is in scope here."""
    s, names = p["sets"][which], {}
    ways = {"primary": ("mndwi", s["growPadPx"]), "qaWater": ("qa", s["growPadPx"]), **{f"pad{d}px": ("mndwi", d) for d in s["variantPadsPx"]}}
    for k in s["lakes"]:
        outline, imgs = load_images(top, manifest["lakes"][k])
        for name, (how, pad) in ways.items():
            names.setdefault(name, {})[k] = (measure_lake(outline, imgs, p["measure"], how, pad) if imgs else {"measured": False, "why": "no images", "steps": {}, "dropped": []})
    return names


def rated_km2(curve: dict) -> float:
    return SS._interp(curve["elevFt"], curve["areaAc"], curve["poolFt"]) * 0.00404686


def faults(measures: dict, p: dict) -> list:
    """The one fault the tool can see in the development run (protocol `conduct.fault`, 1). No rating or gap is looked at."""
    need, limits = p["sets"]["seen"]["minMeasuredLakes"], ("primary", f"pad{p['sets']['counted']['growPadPx']}px")
    n = {k: sum(v["measured"] for v in measures[k].values()) for k in limits}
    return [f"{k}: {v} lakes measured, {need} needed" for k, v in n.items() if v < need]


def compare(p: dict, which: str, measures: dict, curves: dict) -> dict:
    """Everything after the measurements are on record. This is the first place a rating is used."""
    m, crit = measures["primary"], p["marks"]
    area = {k: {"satelliteKm2": v["poolKm2"], "ratedKm2": rated_km2(curves[k])} for k, v in m.items() if v["measured"]}
    flagged = sorted(k for k, a in area.items() if abs(a["satelliteKm2"] / a["ratedKm2"] - 1) > crit["flagAreaDiff"])
    rows = {name: join(v, curves) for name, v in measures.items()}
    out = {"protocol": p["protocolId"], "set": which, "poolArea": area, "flaggedLakes": flagged, "rows": rows["primary"], "validationStatusChange": "none"}
    if which == "seen":
        bad = faults(measures, p)
        ask = {k: attribute(v, p["sets"]["seen"]["missedPoints"], crit["toleranceAbs"]) for k, v in rows.items()}
        return dict(out, countedRun="STOP" if bad else "GO", faults=bad, attribution=ask.pop("primary"), attributionCheckRuns=ask,
                    rowsCheckRuns={k: v for k, v in rows.items() if k != "primary"})
    why = enough(m, crit)
    return dict(out, primary={"verdict": "INCONCLUSIVE", "why": why} if why else decide(rows["primary"], {k: v for k, v in rows.items() if k != "primary"}, flagged, crit))


def run_step(step: str, which: str, images: str, out: str) -> None:
    p, curves, top = protocol(), load_curves(), os.path.join(images, which)
    files = verified_inputs(p, which)
    if os.path.realpath(out).startswith(os.path.realpath(REPO) + os.sep):
        raise SystemExit("--out must be outside the repository")
    if subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip():
        raise SystemExit("the working tree is not clean: commit first")
    with open(os.path.join(top, "manifest.json"), encoding="utf-8") as fh:
        manifest = json.load(fh)
    led = open_ledger(out)
    import depth_brain.rating as rating
    code = {"runner": os.path.abspath(__file__), "satellite_share.py": SS.__file__, "rating.py": rating.__file__}
    bound = {k: Path(v) for k, v in {**files, **code, "protocol": PROTOCOL_PATH, "images": os.path.join(top, "manifest.json")}.items()}
    if step == "evaluate":
        from protocol_run_ledger import sha256_file
        run = cleared(led)["run"]
        used = next(e["inputs"] for e in led.entries() if e["status"] == "STARTED" and e["step"] == "seen-lakes" and e["run"] == run)
        if any(used[k] != sha256_file(v) for k, v in code.items()):
            raise SystemExit("the code changed after the seen-lakes step: the counted run needs a new protocol id and a new review")
    os.makedirs(out)                                                            # refuses an existing folder
    led.bind_inputs(step, KEY, bound)
    led.begin(step, KEY, args={"key": KEY}, inputs=bound)
    try:
        try:
            SS.post(led.start_text(step, KEY), p["publicTrail"])
        except subprocess.SubprocessError as e:
            print(f"start comment: gh failed ({e}); checking #51")
        SS.listed(lambda: led.confirm_started(step, KEY))
        measures = measure_all(p, which, top, manifest)
    except BaseException as e:                                                  # nothing was shown or stored: an abort is honest
        led.abort_before_result(step, KEY, f"{type(e).__name__}: {e}"[:300])
        raise
    mpath, rpath = os.path.join(out, "measurements.json"), os.path.join(out, "result.json")
    with open(mpath, "x", encoding="utf-8") as fh:
        json.dump(measures, fh, indent=1, sort_keys=True)
    SS.persist(lambda: led.record_outputs(step, KEY, {"measurements": Path(mpath)}))        # from here on the run can't be withdrawn
    res = compare(p, which, measures, curves)
    with open(rpath, "x", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    short = {"attribution": res["attribution"]["answer"], "countedRun": res["countedRun"]} if which == "seen" else {"verdict": res["primary"]["verdict"]}
    SS.persist(lambda: led.record_outputs(step, KEY, {"result": Path(rpath)}))
    SS.persist(lambda: led.complete(step, KEY, outputs={"result": Path(rpath)}, result=short))
    print(json.dumps(short))
    SS.post(led.result_text(step, KEY), p["publicTrail"])
    SS.listed(lambda: led.confirm_result(step, KEY))
    print(json.dumps(led.audit(check_external=True), indent=1, default=str))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-selection")
    sub.add_parser("anchor-text")
    f = sub.add_parser("fetch")
    f.add_argument("--set", choices=["seen", "counted"], required=True)
    f.add_argument("--approval-comment", required=True)
    f.add_argument("--images", required=True)
    for name in ("seen", "evaluate"):
        s = sub.add_parser(name)
        s.add_argument("--images", required=True)
        s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "anchor-text":
        print(open_ledger().post_anchor_text())
    elif a.cmd == "fetch":
        fetch(a.set, os.path.abspath(a.images), a.approval_comment)
    elif a.cmd == "seen":
        run_step("seen-lakes", "seen", os.path.abspath(a.images), os.path.abspath(a.out))
    elif a.cmd == "evaluate":
        run_step("evaluate", "counted", os.path.abspath(a.images), os.path.abspath(a.out))
    else:
        p, curves = protocol(), load_curves()
        for which in p["sets"]:
            verified_inputs(p, which)
        got = select(p, SS.lake_data_root(), curves)
        want = {k: {x: v[x] for x in ("path", "edgesFt", "steadyDays")} for k, v in p["sets"]["counted"]["lakes"].items()}
        if got != want:
            raise SystemExit(f"the rules do not reproduce the registered lakes: {sorted(set(got) ^ set(want)) or 'same lakes, different steps, days or files'}")
        print("counted lakes", len(got), "pairs", sum(len(v["edgesFt"]) for v in got.values()), "reproduced; all input hashes match")


if __name__ == "__main__":
    main()
