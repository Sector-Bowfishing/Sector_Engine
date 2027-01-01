"""DEPTH-DATED-IMAGE-2: Depth's dry share against dated Sentinel-2 images and same-day lake levels (offline research only).

Depth says: with the level s ft below pool, the share of the pool surface that is dry is S(s) = (A(P) - A(P-s)) / A(P) (zones.py `dry`, from the
operator's elevation-area rating). A dated image shows which part of the pool surface is dry on a day whose level is known, so no wetness
summary and no long level history is needed. Everything that decides the result is in the frozen protocol JSON.
DEPTH-DATED-IMAGE-1 (Landsat, two Microsoft hosts) was a draft: it was never anchored and never run.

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
import xml.etree.ElementTree as ET
from pathlib import Path

from depth_research import satellite_share as SS
from depth_research.satellite_share import generic_share, lake_mean, load_curves, median, polygons, read_levels, share_bounds

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = SS.REPO
PROTOCOL_PATH = os.path.join(HERE, "records", "DEPTH-DATED-IMAGE-2.protocol.json")
FIRST_RESULT = os.path.join(HERE, "records", "DEPTH-SAT-SHARE-1.result.json")
CANDIDATES = os.path.join(REPO, "brains", "depth", "runtime", "knowledge", "candidates.json")
REGISTRY = os.path.join(REPO, "tools", "research", "sources.json")
RESULT_STEPS = frozenset({"seen-lakes", "evaluate"})
FETCH = {"seen": "fetch-seen", "counted": "fetch-counted"}                       # ledger steps that give no result: which folder, which manifest
KEY = "primary"
PASSES = ("PASS_ALL", "PASS_SHARE_ONLY")
PX = 20                                  # metres: the image grid of the short-wave infrared and scene-class bands
TILE = 109800                            # metres: side of one Sentinel-2 tile
FLOOR = 1                                # stored band values: 0 is no data, 1 stands for everything too dark to measure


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


def rings(geometry: dict) -> list:
    """Every outer shoreline ring."""
    return [poly[0] for poly in (geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]])]


def utm(lon: float, lat: float, zone: int) -> tuple[float, float]:
    """WGS 84 longitude and latitude to northern UTM metres (Krueger series, good to well under a millimetre inside a zone)."""
    n = 1 / (2 * 298.257223563 - 1)
    big = 6378137.0 / (1 + n) * (1 + n * n / 4 + n ** 4 / 64)
    a = (n / 2 - 2 * n * n / 3 + 5 * n ** 3 / 16, 13 * n * n / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240)
    e, p, w = 2 * math.sqrt(n) / (1 + n), math.sin(math.radians(lat)), math.radians(lon - (zone * 6 - 183))
    t = math.sinh(math.atanh(p) - e * math.atanh(e * p))
    x, y = math.atan2(t, math.cos(w)), math.atanh(math.sin(w) / math.sqrt(1 + t * t))
    return (500000 + 0.9996 * big * (y + sum(c * math.cos(2 * i * x) * math.sinh(2 * i * y) for i, c in enumerate(a, 1))),
            0.9996 * big * (x + sum(c * math.sin(2 * i * x) * math.cosh(2 * i * y) for i, c in enumerate(a, 1))))


def frame_of(geometry: dict, zone: int, pad_m: float) -> tuple[dict, list]:
    """(the lake's fixed 20 m grid with pad_m metres on every side, the shoreline points in map metres)."""
    pts = [utm(x, y, zone) for ring in rings(geometry) for x, y, *_ in ring]
    west, east = math.floor((min(q[0] for q in pts) - pad_m) / PX) * PX, math.ceil((max(q[0] for q in pts) + pad_m) / PX) * PX
    south, north = math.floor((min(q[1] for q in pts) - pad_m) / PX) * PX, math.ceil((max(q[1] for q in pts) + pad_m) / PX) * PX
    return {"epsg": 32600 + zone, "west": west, "north": north, "cols": (east - west) // PX, "rows": (north - south) // PX}, pts


def tile_name(zone: int, e: int, k: int) -> list:
    """The names a grid square can have. A square on the line between two latitude bands may carry either band's letter."""
    square = ("ABCDEFGH", "JKLMNPQR", "STUVWXYZ")[(zone - 1) % 3][e - 1] + "ABCDEFGHJKLMNPQRSTUV"[(k + (5 if zone % 2 == 0 else 0)) % 20]
    mid = zone * 6 - 183
    return [f"{zone}{b}{square}" for i, b in enumerate("CDEFGHJKLMNPQRSTUVWX") if 9 < i < 19
            and utm(mid, i * 8 - 80, zone)[1] < (k + 1) * 1e5 and utm(mid + 3.5, i * 8 - 72, zone)[1] > k * 1e5]


def tiles_for(geometry: dict, pad_m: float) -> dict:
    """{zone, tiles, marginM}: the tiles the shoreline itself needs, and no more, so that no date is lost to the growth margin. The fewest columns and
    rows that hold the shoreline; of equal choices the one that holds most of the margin too, then the western or southern one; then, from the last
    tile back, a tile is left out if the others already hold every shoreline point. marginM: how far past the shoreline box the tiles reach on their
    shortest side, at most pad_m. Each entry lists the names one place can have. A pixel in the overlap of two tiles is taken from the first in this order."""
    lon = [q[0] for ring in rings(geometry) for q in ring]
    zone = int(((min(lon) + max(lon)) / 2 + 180) // 6) + 1
    pts = [utm(x, y, zone) for ring in rings(geometry) for x, y, *_ in ring]
    left, low = (lambda e: math.floor(e * 100000 / 60) * 60), (lambda k: math.ceil((k + 1) * 100000 / 60) * 60 - TILE)

    def line(values, start, numbers):
        a, b = min(values), max(values)
        for n in range(1, 9):
            fits = [i for i in numbers if start(i) <= a and start(i + n - 1) + TILE >= b]
            if fits:
                held = lambda i: min(b + pad_m, start(i + n - 1) + TILE) - max(a - pad_m, start(i))  # noqa: E731
                i = max(fits, key=lambda i: (held(i), -i))
                return list(range(i, i + n)), min(pad_m, a - start(i), start(i + n - 1) + TILE - b)
        raise ValueError("outline too large")
    cols, side = line([q[0] for q in pts], left, range(1, 9))
    rows, end = line([q[1] for q in pts], low, range(100))
    holds = {(k, e): {i for i, (x, y) in enumerate(pts) if left(e) <= x <= left(e) + TILE and low(k) <= y <= low(k) + TILE} for k in reversed(rows) for e in cols}
    for t in reversed(list(holds)):
        rest = [v for u, v in holds.items() if u != t]
        if rest and holds[t] <= set().union(*rest):
            del holds[t]
    return {"zone": zone, "tiles": [tile_name(zone, e, k) for k, e in holds], "marginM": int(min(side, end))}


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


def widest(s: dict) -> int:
    return max([s["growPadM"], *s["variantPadsM"]])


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
            out[k] = {"path": f, "edgesFt": edges, "steadyDays": {str(x): d for x, d in days.items()}, **tiles_for(geo[k], widest(p["sets"]["counted"]))}
    return out


# ---- measurement (never sees a rating) ----------------------------------------------------------------------------------------
NOT_CLEAR = (0, 1, 3, 8, 9, 10, 11)        # scene classes: no data, defective, cloud shadow, cloud (medium, high), cirrus, snow
WATER_CLASS, LAND_CLASSES = 6, (4, 5)


def clear(scl):
    import numpy as np
    return ~np.isin(scl, NOT_CLEAR)


def water(img: dict, how: str):
    """MNDWI > 0 is green > short-wave infrared, on the stored numbers. That takes both bands of a scene to carry the same offset, which is assumed, not
    checked. Water is often too dark for the short-wave infrared band and is then stored at the floor, so floor with green above it is water."""
    return img["green"] > img["swir"] if how == "mndwi" else img["scl"] == WATER_CLASS


def usable(img: dict):
    """Clear, and at least one of the two bands above the floor. With both at the floor or below, 1 is compared with 1 and says nothing about water:
    that pixel counts as not seen."""
    return clear(img["scl"]) & ((img["green"] > FLOOR) | (img["swir"] > FLOOR))


def no_swir(img: dict, limit: float) -> bool:
    """Is the short-wave infrared missing rather than dark? Missing is stored as 0, dark as 1. Judged on clear land, where the band always has a value."""
    import numpy as np
    land = np.isin(img["scl"], LAND_CLASSES)
    return not land.any() or float((img["swir"][land] == 0).mean()) > limit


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
    """images: [{id, date, level, step, green, swir, scl}], step 0 = at pool. Returns the observed dry share per step and what was dropped.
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
    good, zero = [], np.zeros(4, "int64")
    for i in images:
        v = ok[i["id"]] & pool
        k = v & core
        if v.sum() < m["minClearShare"] * n:
            drop.append([i["id"], "too little of the pool surface seen (cloud, or both bands at the floor)"])
        elif not k.any() or (wet[i["id"]] & k).sum() < m["minCoreWet"] * k.sum():
            drop.append([i["id"], "always-wet core not seen as water (glint, haze or missed cloud)"])
        else:
            good.append((i["step"], i["level"], float((wet[i["id"]] & v).sum() / v.sum()), i["date"]))
            sky = outline & clear(i["scl"])
            zero += [int((v & (i["swir"] <= FLOOR)).sum()), int(v.sum()), int((sky & ~ok[i["id"]]).sum()), int(sky.sum())]
    ref = [g for g in good if g[0] == 0]
    out = {"measured": False, "poolKm2": n * PX * PX / 1e6, "poolImages": len(ref), "steps": {}, "dropped": drop,
           "swirFloorShare": float(zero[0] / max(1, zero[1])), "bothFloorShare": float(zero[2] / max(1, zero[3]))}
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
    """The download needs a comment on Sector_Ops #51 headed `## Owner approval (Michael` that names this protocol and every host, and every host in the registry.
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
    """The image itself does not fit the lake's grid: it will never be usable, so it is refused for good."""


class Meter:
    """Bytes of reply bodies so far. The count is kept beside the ledger, so a restart, the second set or another --images folder goes on from it.
    A request is counted at the most it may bring before it is sent, and corrected only when its reply arrived whole. A crash or a broken
    reply stays counted in full, so a broken transfer can only make the count too high. Reply headers and network overhead are not counted."""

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
            raise SystemExit(f"download ceiling: {self.used / 1e9:.2f} GB used, {self.ceiling / 1e9:g} GB approved. Stop: nothing is scored. A higher limit needs Michael's yes and a new protocol id")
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
    """The registered host only; robots.txt first (RFC 9309, the lake census rules); one request a second.
    All traffic, image pieces included, goes through `_send`, which never follows a redirect: it stops the run."""

    def __init__(self, p: dict, meter):
        sys.path[:0] = [os.path.join(REPO, "tools", "research")]
        from lake_gauge_census import RobotsRules, _NoRedirect
        self.p, self.meter, self.rules, self.last = p["source"], meter, {}, {}
        self._parse, self.open = RobotsRules, urllib.request.build_opener(_NoRedirect).open

    def _body(self, r, most: int) -> bytes:
        """The reply's body. The reservation is corrected only here, and only for a reply known to be whole."""
        got = r.read(most + 1)
        length = r.headers.get("Content-Length")
        if len(got) > most:
            self.meter.add(len(got) - most)
            raise SystemExit(f"{host(r.url)} sent more than was asked for: stop")
        if len(got) != int(length) if length is not None else not getattr(r, "chunked", False):     # http.client itself checks a chunked reply's end
            raise OSError("the reply was cut off")
        self.meter.add(len(got) - most)
        return got

    def _send(self, url: str, span=None, robots: bool = False):
        """The reply's bytes, or for span=(start, length) the piece and the whole file's size. SystemExit = stop now, nothing is held against an image;
        OSError = a fault that may be the image's."""
        h = host(url)
        most = span[1] if span else self.p["replyLimitBytes"]
        head = {"User-Agent": self.p["userAgent"], **({"Range": f"bytes={span[0]}-{span[0] + span[1] - 1}"} if span else {})}
        self.meter.take(most)
        time.sleep(max(0.0, self.last.get(h, 0) + 1 - time.monotonic()))
        self.last[h] = time.monotonic()
        try:
            with self.open(urllib.request.Request(url, headers=head), timeout=60) as r:
                if span and r.status != 206:
                    raise SystemExit(f"{h} does not serve parts of a file: stop")
                got = self._body(r, most)
                first, size = map(int, re.fullmatch(r"bytes (\d+)-\d+/(\d+)", r.headers["Content-Range"]).groups()) if span else (0, len(got))
        except urllib.error.HTTPError as e:
            try:
                self._body(e, most)
            except (OSError, http.client.HTTPException, ValueError):
                pass                                                            # stays counted in full
            e.close()
            if 300 <= e.code < 400:
                raise SystemExit(f"{h} answered with a redirect: it is not followed. Stop") from None
            if e.code in (401, 403, 429) and not robots:
                raise SystemExit(f"{h} refused ({e.code}): stop. No other host is tried") from None
            raise
        except (http.client.HTTPException, KeyError, TypeError, ValueError, AttributeError) as e:
            raise OSError(f"broken reply from {h} ({type(e).__name__})") from None
        if span and (first != span[0] or len(got) != min(span[1], size - span[0])):
            raise OSError(f"short or wrong piece from {h}")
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

    def address(self, tile: str, date: str, tail: str = "") -> str:
        """Every address is built here from the registered host and a tile name. No address is ever taken from a reply."""
        return f"https://{self.p['hosts'][0]}/{self.p['prefix']}/{int(tile[:-3])}/{tile[-3]}/{tile[-2:]}/{date[:4]}/{int(date[5:7])}/{tail}"

    def scenes(self, tile: str, month: str) -> list:
        """Names of the tile's scene folders in one month (yyyy-mm), from the bucket's own list."""
        prefix = urllib.parse.urlsplit(self.address(tile, month)).path[1:]
        url = f"https://{self.p['hosts'][0]}/?list-type=2&delimiter=/&max-keys={self.p['pageLimit']}&prefix={prefix}"
        self.check(url)
        try:
            page, ns = ET.fromstring(self._send(url)), "{http://s3.amazonaws.com/doc/2006-03-01/}"
            if page.tag != ns + "ListBucketResult" or page.findtext(ns + "Prefix") != prefix:
                raise ValueError("not a list of this folder")
            got = [e.findtext(ns + "Prefix")[len(prefix):].strip("/") for e in page.findall(ns + "CommonPrefixes")]
        except (OSError, ET.ParseError, ValueError, TypeError) as e:
            raise SystemExit(f"{tile} {month}: no usable scene list ({type(e).__name__}); nothing was skipped. Run the same command again later") from None
        if page.findtext(ns + "IsTruncated") != "false" or len(got) >= self.p["pageLimit"]:
            raise SystemExit(f"{tile} {month}: the scene list is not complete: stop")
        return got

    def info(self, tile: str, date: str, name: str):
        """[scene cloud %, processing baseline, was the offset applied (null = not said)] from the scene's own description file, or None if it has none or lacks the cloud figure."""
        url = self.address(tile, date, f"{name}/{name}.json")
        self.check(url)
        try:
            q = json.loads(self._send(url))["properties"]
            cloud = q.get("eo:cloud_cover")
            return None if cloud is None else [float(cloud), str(q.get("s2:processing_baseline") or q.get("sentinel:processing_baseline") or "0"),
                                               q.get("earthsearch:boa_offset_applied", q.get("sentinel:boa_offset_applied"))]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise SystemExit(f"{name}: no description ({e.code}); nothing was skipped. Run the same command again later") from None
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            raise SystemExit(f"{name}: no usable description ({type(e).__name__}); nothing was skipped. Run the same command again later") from None

    def read(self, url: str, band: str, frame: dict):
        """One band of one tile, cut to the lake's frame at 20 m (zeros outside the tile). GDAL gets the bytes from Pieces and opens no connection:
        only its GeoTIFF reader is allowed, because other formats (VRT) can name files on other hosts."""
        self.check(url)
        remote = Pieces(self, url)
        import numpy as np
        import rasterio
        from rasterio.errors import RasterioError
        from rasterio.windows import Window
        out, half = np.zeros((frame["rows"], frame["cols"]), "uint16"), {"overview_level": 0} if band == "B03" else {}
        tif = functools.partial(rasterio.open, "scene.tif", driver="GTiff", opener=remote.opener)   # `opener` reads pieces; a file object would load all of it
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
                if half:                                                        # green is stored at 10 m; its own half-size copy is on the 20 m grid
                    with tif() as src:
                        if src.overviews(1)[:1] != [2]:
                            raise remote.fault or SystemExit("the green file has no half-size copy: stop. Reading it at 10 m needs a new protocol id")
                with tif(**half) as src:
                    col, row = (frame["west"] - src.transform.c) / PX, (src.transform.f - frame["north"]) / PX
                    if src.crs is None or src.crs.to_epsg() != frame["epsg"] or src.res != (PX, PX) or col != round(col) or row != round(row):
                        raise SceneMismatch("scene grid does not line up with the lake frame")
                    c0, c1, r0, r1 = max(0, int(col)), min(src.width, int(col) + frame["cols"]), max(0, int(row)), min(src.height, int(row) + frame["rows"])
                    if c0 < c1 and r0 < r1:
                        out[r0 - int(row):r1 - int(row), c0 - int(col):c1 - int(col)] = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0))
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


SCENE = re.compile(r"S2([A-Z])_([0-9]{1,2}[A-Z]{3})_([0-9]{8})_([0-9]+)_L2A")


def wanted(levels: dict, pool: float, steps, p: dict) -> dict:
    """{date: [step, level]} for every steady day inside a depth step."""
    day = steady(levels, p["levels"]["maxDailyStepFt"])
    at = {d: step_of(pool, z, [0] + list(steps), p["levels"]["halfWidthFt"]) for d, z in day.items()}
    return {d: [at[d], day[d]] for d in sorted(day) if at[d] is not None}


def ranked(listed: dict, want: dict, tiles: list, rule: dict) -> tuple[list, list]:
    """(candidate images [step, mean scene cloud, date, id, level, scenes] in the registered order, dropped dates [date, id, reason]), from names,
    descriptions and levels only. listed: {tile: {scene name: [cloud %, baseline, offset applied]}}. An image is one satellite on one date with a scene
    for every place the lake needs. For each place only the highest processing baseline is used. Several scenes of that baseline (a repeat, or one pass
    delivered in two parts) are all kept, highest number first: joining fills from the first that has data, so parts add up and repeats change nothing."""
    found = {}
    for spot, names in enumerate(tiles):
        for tile in names:
            for name, (cloud, base, offset) in listed.get(tile, {}).items():
                sat, _, d, n = SCENE.fullmatch(name).groups()
                found.setdefault((f"{d[:4]}-{d[4:6]}-{d[6:]}", sat), {}).setdefault(spot, []).append(
                    ([int(x) for x in re.findall(r"\d+", base)], int(n), name, tile, cloud, base, offset))
    out, dropped = [], []
    for (date, sat), have in sorted(found.items()):
        sid = f"S2{sat}_{date.replace('-', '')}"
        lack = ["/".join(names) for spot, names in enumerate(tiles) if spot not in have]
        if lack:
            dropped.append([date, sid, "no usable scene for tile " + ", ".join(lack)])
            continue
        use = [sorted((v for v in have[i] if v[0] == max(x[0] for x in have[i])), key=lambda v: (-v[1], v[2])) for i in range(len(tiles))]
        cloud = sum(sum(v[4] for v in g) / len(g) for g in use) / len(use)
        if cloud > rule["maxSceneCloudPct"]:
            dropped.append([date, sid, f"scene cloud {cloud:.1f}%"])
            continue
        out.append([want[date][0], round(cloud, 4), date, sid, want[date][1], [[v[3], v[2], v[5], v[6]] for g in use for v in g]])
    return sorted(out, key=lambda c: c[:4]), dropped


def outline_mask(geometry: dict, frame: dict):
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    shape = {"type": "MultiPolygon", "coordinates": [[[utm(q[0], q[1], frame["epsg"] - 32600) for q in ring] for ring in poly] for poly in polys]}
    return ~geometry_mask([shape], (frame["rows"], frame["cols"]), from_origin(frame["west"], frame["north"], PX, PX))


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


def fetch_lake(name: str, geometry: dict, levels: dict, pool: float, lake: dict, pad_m: int, p: dict, web, folder: str, months=None, arrange=None) -> dict:
    """Download the registered number of clear images per depth step. The scene classes are read first; the two water bands only for images that pass.
    A later protocol may narrow the days (`months`) or re-order the images (`arrange`); without them nothing changes.
    progress.json keeps the scene lists, every decision and every fault, so a restart goes on where it stopped and reads no image twice."""
    from protocol_run_ledger import sha256_file
    rule = p["images"]
    os.makedirs(folder, exist_ok=True)
    state, g = os.path.join(folder, "progress.json"), {"listedAt": now(), "listed": {}, "unusable": [], "order": None, "dropped": [], "faults": {}, "done": {}}
    if os.path.exists(state):
        with open(state, encoding="utf-8") as fh:
            g = json.load(fh)
    if g["order"] is None:
        want = wanted(levels, pool, lake["edgesFt"], p)
        want = months(want, rule) if months else want
        for tile in (t for names in lake["tiles"] for t in names):
            lists = g["listed"].setdefault(tile, {})
            for month in sorted({d[:7] for d in want} - set(lists)):
                found, odd = {}, []
                for sid in web.scenes(tile, month):
                    m = SCENE.fullmatch(sid)
                    date = f"{m[3][:4]}-{m[3][4:6]}-{m[3][6:]}" if m else ""
                    if not m or m[2] != tile or date[:7] != month:
                        odd.append(sid)
                    elif date in want:
                        note = web.info(tile, date, sid)
                        found.update({sid: note} if note else {})
                        odd += [] if note else [sid]
                lists[month] = found
                g["unusable"] += odd
                save_json(state, g)
        g["order"], g["dropped"] = ranked({t: {s: v for m in lists.values() for s, v in m.items()} for t, lists in g["listed"].items()}, want, lake["tiles"], rule)
        g["order"] = arrange(g["order"]) if arrange else g["order"]
        save_json(state, g)
    frame = frame_of(geometry, lake["zone"], pad_m)[0]
    out = {"lake": name, "images": [], "refused": [], "candidates": len(g["order"]), "unusable": g["unusable"], "droppedDates": g["dropped"], "listedAt": g["listedAt"], "frame": frame, "sha256": {}}
    if not g["order"]:
        return out
    outline = outline_mask(geometry, frame)
    out["sha256"]["outline.npz"] = save_npz(os.path.join(folder, "outline.npz"), outline=outline)
    for step in [0] + list(lake["edgesFt"]):
        quota = rule["quota"]["pool" if step == 0 else "step"]
        days, tries = set(), 0
        for _, cloud, date, sid, level, parts in (c for c in g["order"] if c[0] == step):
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
                        got = one_image(web, date, parts, frame, outline, rule, path)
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
            out["images"].append({"id": sid, "date": date, "level": level, "step": step, "cloud": cloud, "retrievedAt": got["retrievedAt"],
                                  "scenes": [{"folder": web.address(t, date, s), "baseline": b, "offsetApplied": o, "used": s in got["used"]} for t, s, b, o in parts]})
    return out


def one_image(web, date: str, parts: list, frame: dict, outline, rule: dict, path: str) -> dict:
    """Join the image's scenes: every pixel takes all three bands from the first scene that has data there. A scene that adds no pixel is not read further."""
    import numpy as np
    img, pick, left = {}, [], np.ones(outline.shape, bool)
    for short, band in (("scl", "SCL"), ("swir", "B11"), ("green", "B03")):
        total = np.zeros(outline.shape, "uint16")
        for n, (tile, name, *_) in enumerate(parts):
            if band != "SCL" and not pick[n].any():
                continue
            a = web.read(web.address(tile, date, f"{name}/{band}.tif"), band, frame)
            if band == "SCL":
                pick.append(left & (a != 0))
                left = left & (a == 0)
            total[pick[n]] = a[pick[n]]
        img[short] = total
        if band == "SCL":
            share = float(clear(total)[outline].mean())
            if share < rule["minClearOutline"]:
                return {"refused": round(share, 3)}
        if band == "B11" and no_swir(img, rule["maxLandSwirZero"]):
            return {"refused": "short-wave infrared missing"}
    return {"sha256": save_npz(path, **img), "retrievedAt": now(), "used": [q[1] for q, w in zip(parts, pick) if w.any()]}


def slug(lake: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", lake).strip("_")


def cleared(led) -> dict:
    """The development run, which must exist and have found no registered fault."""
    seen = led.require("seen-lakes", KEY)
    if seen["result"].get("countedRun") != "GO":
        raise SystemExit("the development run recorded a fault: this protocol is withdrawn and a new id is needed")
    return seen


def fetched(led, which: str) -> str | None:
    """The sha256 of the set's manifest as the ledger has it, or None while the set is not complete."""
    return next((e["outputs"]["manifest"] for e in led.entries() if (e["step"], e["key"], e["status"]) == (FETCH[which], KEY, "COMPLETED")), None)


def claim(led, which: str, top: str) -> None:
    """One download per set and protocol, in one folder. The ledger remembers the folder from the first request on: a second folder, or the first one
    emptied and started again, is refused, because either could give a second choice of images. A stopped download goes on in its own folder."""
    from protocol_run_ledger import sha256_bytes
    if fetched(led, which):
        raise SystemExit("this set is already complete under this protocol: it is never fetched twice")
    begun = [e["inputs"]["folder"] for e in led.entries() if e["step"] == FETCH[which] and e["status"] == "INPUTS_BOUND"]
    here = sha256_bytes(os.path.realpath(top).encode())
    if begun and (begun != [here] or not os.path.exists(os.path.join(top, "started.json"))):
        raise SystemExit("this set's download began in another folder, or its folder was emptied: it goes on there or not at all")
    if not begun:
        if os.path.exists(top):
            raise SystemExit("the image folder must be new")
        os.makedirs(top)
        save_json(os.path.join(top, "started.json"), {"at": now()})
        led.bind_inputs(FETCH[which], KEY, {"folder": here})


def close(led, which: str, manifest: str) -> None:
    led.begin(FETCH[which], KEY)
    led.complete(FETCH[which], KEY, outputs={"manifest": Path(manifest)})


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
    claim(led, which, top)
    done = {}
    for k, v in sets["lakes"].items():
        folder = os.path.join(top, slug(k))
        done[k] = fetch_lake(k, geo[k], read_levels(files["levels:" + k], *sets["window"]), curves[k]["poolFt"], v, widest(sets), p, web, folder)
        print(k, {s: sum(i["step"] == s for i in done[k]["images"]) for s in [0] + v["edgesFt"]}, flush=True)
    save_json(os.path.join(top, "manifest.json"), {"protocol": p["protocolId"], "set": which, "approvalComment": int(comment_id), "collection": p["source"]["collection"],
                                                   "licence": p["source"]["licence"], "credit": p["source"]["credit"], "completedAt": now(), "lakes": done})
    close(led, which, os.path.join(top, "manifest.json"))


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
            out.append(dict(i, green=z["green"], swir=z["swir"], scl=z["scl"]))
    return outline, out


def measure_all(p: dict, which: str, top: str, manifest: dict) -> dict:
    """{variant: {lake: measurement}}. No rating, pool area or first-test value is in scope here."""
    s, names = p["sets"][which], {}
    ways = {"primary": ("mndwi", s["growPadM"]), "sceneWater": ("scl", s["growPadM"]), **{f"pad{d}m": ("mndwi", d) for d in s["variantPadsM"]}}
    for k in s["lakes"]:
        outline, imgs = load_images(top, manifest["lakes"][k])
        for name, (how, pad) in ways.items():
            names.setdefault(name, {})[k] = (measure_lake(outline, imgs, p["measure"], how, pad // PX) if imgs else {"measured": False, "why": "no images", "steps": {}, "dropped": []})
    return names


def rated_km2(curve: dict) -> float:
    return SS._interp(curve["elevFt"], curve["areaAc"], curve["poolFt"]) * 0.00404686


def faults(measures: dict, p: dict) -> list:
    """The one fault the tool can see in the development run (protocol `conduct.fault`, 1). No rating or gap is looked at."""
    need, limits = p["sets"]["seen"]["minMeasuredLakes"], ("primary", f"pad{p['sets']['counted']['growPadM']}m")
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
    from protocol_run_ledger import sha256_file
    if fetched(led, which) != sha256_file(os.path.join(top, "manifest.json")):
        raise SystemExit("these are not the images this protocol downloaded: the ledger has another manifest or none")
    import depth_brain.rating as rating
    code = {"runner": os.path.abspath(__file__), "satellite_share.py": SS.__file__, "rating.py": rating.__file__}
    bound = {k: Path(v) for k, v in {**files, **code, "protocol": PROTOCOL_PATH, "images": os.path.join(top, "manifest.json")}.items()}
    if step == "evaluate":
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
        want = {k: {x: v[x] for x in ("path", "edgesFt", "steadyDays", "zone", "tiles", "marginM")} for k, v in p["sets"]["counted"]["lakes"].items()}
        if got != want:
            raise SystemExit(f"the rules do not reproduce the registered lakes: {sorted(set(got) ^ set(want)) or 'same lakes, different steps, days, tiles or files'}")
        geo = polygons(os.path.join(SS.lake_data_root(), p["shared"]["polygons"]["path"]), p["sets"]["seen"]["lakes"])
        if any(tiles_for(geo[k], widest(p["sets"]["seen"])) != {x: v[x] for x in ("zone", "tiles", "marginM")} for k, v in p["sets"]["seen"]["lakes"].items()):
            raise SystemExit("the rules do not reproduce the development lakes' tiles")
        print("counted lakes", len(got), "pairs", sum(len(v["edgesFt"]) for v in got.values()), "reproduced; all input hashes match")


if __name__ == "__main__":
    main()
