"""DEPTH-OWN-CURVE-1: a lake's own dated images as its dry-area-to-depth curve, tested at levels and in years the curve never saw (offline research only).

Attempt 3 on the depth error. DEPTH-DATED-IMAGE-2 converted dry area to feet with the operator's area table and missed by 1.13 ft. Here the conversion
comes from Sentinel-2 images of the same lake on days with a known level: pool, 1.5, 6 and 12 ft down. The counted images are at 3, 4.5, 8 and 10 ft.
Everything that decides the result is in the frozen protocol JSON. Download, byte count, ledger and image rules are those of dated_image.py.

`measure_lake` never receives the level of a counted image: they reach it with the level removed. Its output is hashed into the ledger before `join`.

  check-selection | anchor-text | fetch --approval-comment ID --images DIR | evaluate --images DIR --out DIR
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import random
import subprocess
from pathlib import Path

from depth_research import dated_image as D
from depth_research import satellite_share as SS
from depth_research.satellite_share import lake_mean, load_curves, median, polygons, read_levels

PROTOCOL_PATH = os.path.join(D.HERE, "records", "DEPTH-OWN-CURVE-1.protocol.json")
WAYS = ("primary", "wideRamp", "greenSwir", "producerMap")
SHARES_ONLY = ("greenSwir", "producerMap")                                     # checks judged on the share marks, as every check was in DEPTH-DATED-IMAGE-2
KEY = "primary"


def protocol() -> dict:
    with open(PROTOCOL_PATH, encoding="utf-8") as fh:
        return json.load(fh)


# ---- which images (levels and names only) ---------------------------------------------------------------------------------------
def step_days(levels: dict, pool: float, p: dict) -> dict:
    """{step: [steady days inside it]}"""
    out = {float(x): [] for x in [0] + p["calibrateFt"] + p["testFt"]}
    for d, (x, _) in D.wanted(levels, pool, p["calibrateFt"] + p["testFt"], p).items():
        out[float(x)].append(d)
    return out


def best_months(want: dict, rule: dict) -> dict:
    """Per step and calendar year only the months with the most steady days, and only the years with the most: fewer lists to ask the bucket for."""
    n = collections.Counter((q[0], d[:7]) for d, q in want.items())
    keep = set()
    for step in {s for s, _ in n}:
        year = collections.defaultdict(list)
        for (s, m), k in n.items():
            if s == step:
                year[m[:4]].append((-k, m))
        top = {y: sorted(v)[:rule["monthsPerYear"]] for y, v in year.items()}
        for y in sorted(top, key=lambda y: (sum(k for k, _ in top[y]), y))[:rule["yearsPerStep"]]:
            keep |= {(step, m) for _, m in top[y]}
    return {d: q for d, q in want.items() if (q[0], d[:7]) in keep}


def spread(order: list) -> list:
    """Within a step: the least cloudy image of every year first, then every year's second, and so on. A curve then rests on several years."""
    seen, out = collections.Counter(), []
    for c in order:                                                             # already sorted: step, cloud, date, id
        out.append((c[0], seen[c[0], c[2][:4]], c))
        seen[c[0], c[2][:4]] += 1
    return [c for *_, c in sorted(out, key=lambda t: t[:2])]


def usable_steps(days: dict, p: dict) -> tuple[list, list]:
    """(calibration steps, counted steps) with enough steady days in enough years; a counted step needs a calibration step on both sides."""
    rule = p["selection"]
    ok = {x for x, v in days.items() if len(v) >= rule["minStepDays"] and len({d[:4] for d in v}) >= rule["minStepYears"]}
    line = sorted([0.0, *map(float, p["calibrateFt"])])
    test = [x for x in map(float, p["testFt"]) if x in ok and {max(c for c in line if c < x), min(c for c in line if c > x), 0.0} <= ok]
    return [c for c in line[1:] if c in ok and test and c <= min(z for z in line if z > max(test))], test


def pool_reference(curve: dict | None, outline_km2: float) -> dict:
    """The area a lake's satellite pool surface is held against: the operator's table where there is one (as in DEPTH-DATED-IMAGE-2), else the outline.
    A table under half or over twice the outline has wrong units and is not used."""
    table = D.rated_km2(curve) if curve else 0
    return {"km2": round(table, 1), "from": "table"} if 0.5 <= table / outline_km2 <= 2 else {"km2": round(outline_km2, 1), "from": "outline"}


def select(p: dict, root: str) -> dict:
    """The counted lakes, from outlines and stored levels only (no image): every lake that can be read at all four counted steps, then lakes with fewer,
    in the order of the sha256 of their names, up to `lakes`. The rest are held back."""
    rule = p["selection"]
    with open(D.CANDIDATES, encoding="utf-8") as fh:
        cand = {c["lakeId"]: c for c in json.load(fh)["candidates"]}
    geo, curves = polygons(os.path.join(root, p["shared"]["polygons"]["path"]), list(rule["levelFiles"])), load_curves()
    fit = {}
    for k, path in rule["levelFiles"].items():
        c, (km2, edge) = cand[k], D.outline_size(geo[k])
        if c["datum"]["status"] not in rule["datumStatus"] or edge > rule["maxEdgePixelShare"] or km2 > rule["maxKm2"]:
            continue
        pool = c["reference"]["poolFt"]
        days = step_days(read_levels(os.path.join(root, path), *p["window"]), pool, p)
        cal, test = usable_steps(days, p)
        if test:
            fit[k] = {"path": path, "poolFt": pool, "poolArea": pool_reference(curves.get(k), km2), "calibrateFt": cal, "testFt": test, "steadyDays": {f"{x:g}": len(v) for x, v in days.items()},
                      **D.tiles_for(geo[k], max([p["growPadM"], *p["variantPadsM"]]))}
    first = sorted(fit, key=lambda k: (len(fit[k]["testFt"]) < len(p["testFt"]), hashlib.sha256(k.encode()).hexdigest()))
    return {k: fit[k] for k in sorted(first[:rule["lakes"]])}


# ---- measurement (never sees a counted image's level) ---------------------------------------------------------------------------
def shrink(a):
    """Pixels whose 8 neighbours are all in `a` too."""
    import numpy as np
    b = np.zeros((a.shape[0] + 2, a.shape[1] + 2), bool)
    b[1:-1, 1:-1] = a
    out = b.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            out &= np.roll(b, (dy, dx), (0, 1))
    return out[1:-1, 1:-1]


def measure_lake(outline, images: list, m: dict, pad: int) -> dict:
    """images: [{id, date, step, green, swir, scl, level only if it calibrates}]. For every counted image and water rule: its dry share, the depth read from
    the lake's own images, and its curve. The curve uses only images of other calendar years."""
    import numpy as np
    cal, test = [i for i in images if "level" in i], [i for i in images if "level" not in i]
    refs, drop = [i for i in cal if i["step"] == 0], []
    out = {"measured": False, "images": {w: [] for w in WAYS}, "dropped": drop}
    if len(refs) < m["minPoolImages"]:
        return dict(out, why=f"{len(refs)} at-pool images")
    ok, wet = {i["id"]: D.usable(i) for i in images}, {i["id"]: D.water(i, "mndwi") for i in images}
    seen, hits = (sum(a.astype("int32") for a in g) for g in ([ok[i["id"]] for i in refs], [ok[i["id"]] & wet[i["id"]] for i in refs]))
    pool = D.grow((seen >= 2) & (hits * 2 > seen) & D.within_pad(outline, pad), outline)
    n = int(pool.sum())
    seen_wet = {i["id"]: (wet[i["id"]] & ok[i["id"]] & pool).sum() / max(1, (ok[i["id"]] & pool).sum()) for i in images}
    drop += [[i["id"], "almost no water seen (cloud or smoke marked clear)"] for i in images if seen_wet[i["id"]] < m["minWetSeen"]]
    cal, test = ([i for i in v if seen_wet[i["id"]] >= m["minWetSeen"]] for v in (cal, test))
    core = pool.copy()                                                          # open water: wet in every clear calibration image, the lowest included, and off the shore
    for i in cal:
        core &= wet[i["id"]] | ~ok[i["id"]]
    core = shrink(core)
    if core.sum() < m["minCoreShare"] * max(1, n):
        return dict(out, why="too little always-wet water")
    good = {}
    for i in cal + test:
        v = ok[i["id"]] & pool
        k = v & core
        if v.sum() < m["minClearShare"] * n:
            drop.append([i["id"], "too little of the pool surface seen"])
            continue
        w = i["swir"][k].astype("float32")
        lo, mid, hi = (float(np.quantile(w, q)) for q in (0.1, 0.5, 0.9)) if w.size else (0, 0, 0)
        if (wet[i["id"]] & k).sum() < m["minCoreWet"] * max(1, k.sum()):
            drop.append([i["id"], "open water not seen as water"])
        elif hi - lo > m["maxWaterSpread"]:
            drop.append([i["id"], "open water uneven (haze, glint or thin cloud)"])
        else:
            over = i["swir"][pool].astype("float32") - mid
            ramp = lambda lo, hi: np.clip((over - lo) / (hi - lo), 0, 1)        # noqa: E731, B023  how dry a pixel is, 0 to 1
            good[i["id"]] = {"i": i, "ok": v[pool], "primary": over > m["dryAbove"], "wideRamp": over > sum(m["wideRamp"]) / 2, "greenSwir": ~wet[i["id"]][pool],
                             "producerMap": (i["scl"][pool] != D.WATER_CLASS), "part": {"primary": ramp(*m["partDry"]), "wideRamp": ramp(*m["wideRamp"])}}

    def gap(way, a, b):
        both = a["ok"] & b["ok"]
        return float((a[way] & both).sum() - (b[way] & both).sum()) / max(1, int(both.sum()))
    gcal = [good[i["id"]] for i in cal if i["id"] in good]
    out.update(poolKm2=n * D.PX ** 2 / 1e6, goodImages={f"{s:g}": sum(g["i"]["step"] == s for g in good.values()) for s in sorted({i["step"] for i in images})})
    steep = set()
    for way in WAYS:                                                            # KEY comes first: its curve decides which images get no claim
        between = {(a["i"]["id"], b["i"]["id"]): gap(way, a, b) for a in gcal for b in gcal if b["i"]["step"] == 0}
        for t in (good[i["id"]] for i in test if i["id"] in good):
            by = collections.defaultdict(list)
            for g in gcal:
                if g["i"]["date"][:4] != t["i"]["date"][:4]:
                    by[g["i"]["step"]].append(g)
            by = {s: v for s, v in by.items() if len(v) >= (m["minPoolImages"] if s == 0 else m["minStepImages"])}
            if 0 not in by or len(by) < m["minSteps"]:                          # the bend of a curve cannot be found from two steps
                continue
            steps = sorted(by)
            curve = [[median([g["i"]["down"] for g in by[s]]), median([between[g["i"]["id"], r["i"]["id"]] for g in by[s] for r in by[0]])] for s in steps]
            if way == KEY and curve[-1][1] - curve[0][1] < m["minRisePerFt"] * (curve[-1][0] - curve[0][0]):
                steep.add(t["i"]["id"])
                drop.append([t["i"]["id"], "shore too steep: too little dries per foot to read a depth"])
            if t["i"]["id"] in steep:                                           # no claim, for any water rule; decided from calibration images alone
                continue
            rel = [median([gap(way, t, g) for g in by[s]]) for s in steps]
            depth = strip_ft(t, [by[s] for s in steps], [c[0] for c in curve], way, m["minStripPixels"])
            out["images"][way].append({"id": t["i"]["id"], "date": t["i"]["date"], "step": t["i"]["step"], "steps": steps, "curve": curve, "rel": rel, "dry": rel[0], "readFt": depth})
    wide = {i["id"]: i["readFt"] for i in out["images"]["wideRamp"]}
    apart = {i["id"] for i in out["images"]["primary"] if abs(i["readFt"] - wide[i["id"]]) > m["maxRampGapFt"]}
    drop += [[i, "the two dryness scales read different depths (haze)"] for i in sorted(apart)]
    out["rampGap"] = {w: [i for i in v if i["id"] in apart] for w, v in out["images"].items()}      # kept, so that the cost of this rule can be reported
    out["images"] = {w: [i for i in v if i["id"] not in apart] for w, v in out["images"].items()}  # no claim, for any water rule; no level is used
    out["measured"] = bool(out["images"]["primary"])
    return out if out["measured"] else dict(out, why="no counted image with a curve from other years")


def bend(xs: list, ys: list) -> tuple[float, float]:
    """(a, b), neither below 0, of the least-squares curve share = c + a*x + b*x*x: how much faster the lake dries as it falls."""
    import numpy as np
    x, y = np.asarray(xs, float), np.asarray(ys, float)
    fit = lambda *cols: np.linalg.lstsq(np.column_stack([np.ones_like(x), *cols]), y, rcond=None)[0][1:]
    a, b = map(float, fit(x, x * x))
    if b < 0:
        a, b = float(fit(x)[0]), 0.0
    elif a < 0:
        a, b = 0.0, float(fit(x * x)[0])
    return max(a, 0.0), max(b, 0.0)


def along(x0: float, x1: float, gone: float, a: float, b: float) -> float:
    """The depth between x0 and x1 at which the share `gone` of what dries between them has dried, on the curve a*x + b*x*x."""
    f = lambda x: a * x + b * x * x  # noqa: E731
    if b <= 1e-9:                                                               # a straight curve
        return x0 + gone * (x1 - x0)
    want = f(x0) + gone * (f(x1) - f(x0))
    return min(x1, max(x0, (-a + max(a * a + 4 * b * want, 0.0) ** 0.5) / (2 * b)))


def bracket(rel: list) -> int:
    """The last calibrated step the image is drier than; the next one closes the bracket."""
    return max(0, min(sum(r > 0 for r in rel) - 1, len(rel) - 2))


def strip_ft(t: dict, groups: list, xs: list, way: str, few: int) -> float:
    """Depth below pool of image `t`. Inside its bracket only the strip that dries between those two steps is read: how far that strip has gone from its
    look at the upper step to its look at the lower one, turned into feet along the lake's bend."""
    import warnings

    import numpy as np
    val = lambda g: np.where(g["ok"], g["part"].get(way, g[way]).astype("float32"), np.nan)  # noqa: E731
    now, seen = val(t), [[val(g) for g in v] for v in groups]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")                                         # pixels that no image of a step saw
        look = [np.nanmedian(np.stack(v), axis=0) for v in seen]
    drier = [[float(np.nanmean(now - g)) for g in v] for v in seen]
    j = bracket([median(v) for v in drier])
    lo, hi = look[j], look[j + 1]
    strip = (hi - lo > 0.5) & ~np.isnan(now)
    if strip.sum() < few:
        return (xs[j] + xs[j + 1]) / 2                                          # nothing to read: no better than the middle guess
    gone = min(1.0, max(0.0, float((now - lo)[strip].sum() / (hi - lo)[strip].sum())))
    return along(xs[j], xs[j + 1], gone, *bend([g["i"]["down"] for v in groups for g in v], [-d for v in drier for d in v]))


# ---- scoring --------------------------------------------------------------------------------------------------------------------
def on_curve(curve: list, x: float) -> float:
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return curve[-1][1]


def join(measures: dict, levels: dict, pools: dict, way: str) -> list:
    """One row per lake and counted step: medians over its images. The first place a counted level is used."""
    rows = []
    for lake, m in sorted(measures.items()):
        by = collections.defaultdict(list)
        for i in m["images"][way] if m["measured"] else []:
            x, xs = pools[lake] - levels[lake][i["date"]], [c[0] for c in i["curve"]]
            if not (max(s for s in i["steps"] if s < i["step"]) >= 0 and any(s > i["step"] for s in i["steps"]) and xs[0] < x < xs[-1]):
                continue                                                        # the curve does not reach past this step: no claim is made
            j = next(j for j, b in enumerate(xs[1:]) if x <= b)
            near = min(range(len(xs)), key=lambda k: abs(i["rel"][k]))
            by[i["step"]].append([x, on_curve(i["curve"], x), i["dry"], i["readFt"], xs[near], (xs[j] + xs[j + 1]) / 2])
        for step, v in sorted(by.items()):
            x, pred, dry, ft, near, mid = (median([q[c] for q in v]) for c in range(6))
            rows.append({"lake": lake, "edgeFt": step, "x": x, "predicted": pred, "observed": dry, "generic": D.typical(lake, round(x, 2)), "equivalentFt": ft,
                         "nearestFt": near, "middleFt": mid, "images": len(v)})
    return rows


FEET = {"ft": lambda r: abs(r["equivalentFt"] - r["x"]), "nearest": lambda r: abs(r["nearestFt"] - r["x"]), "middle": lambda r: abs(r["middleFt"] - r["x"])}


def feet(rows: list, n: int, seed: int = 1) -> dict:
    """Mean depth error (lakes weigh the same) beside the two guesses, its 95% range, and the share of lake resamples in which it beats both."""
    by = collections.defaultdict(list)
    for r in rows:
        by[r["lake"]].append([f(r) for f in FEET.values()])
    one = [[sum(q[c] for q in v) / len(v) for c in range(3)] for _, v in sorted(by.items())]
    rng, boot = random.Random(seed), []
    for _ in range(n):
        s = rng.choices(one, k=len(one))
        boot.append([sum(q[c] for q in s) / len(s) for c in range(3)])
    own = sorted(b[0] for b in boot)
    return {**{k: lake_mean(rows, f) for k, f in FEET.items()}, "range95": [own[int(n * 0.025)], own[int(n * 0.975)]], "wins": sum(b[0] < min(b[1:]) for b in boot) / n,
            "lean": lake_mean(rows, lambda r: r["equivalentFt"] - r["x"])}


def decide(rows: list, checks: dict, flagged, crit: dict) -> dict:
    """D.decide with its marks unchanged, plus C4 (beats the nearest-step and middle guesses). The SHARES_ONLY checks are judged on the share marks;
    every other check run must reach the same verdict in full. FAIL is final; checks can only take a PASS away."""
    out = D.assess(rows, crit)
    if out["verdict"] == "INCONCLUSIVE":
        return out
    f = feet(rows, crit["resamples"])
    out = dict(out, feet=f)
    out["criteria"]["C4"] = f["ft"] < min(f["nearest"], f["middle"])
    if out["verdict"] == "FAIL" or not (out["criteria"]["C3"] and out["criteria"]["C4"]):
        return dict(out, verdict="FAIL")                                        # this attempt is about feet: right shares alone are not a pass
    got = {k: D.assess(v, crit) for k, v in {**checks, "withoutFlaggedLakes": [r for r in rows if r["lake"] not in flagged]}.items()}
    why = [f"{k}: {v['verdict']}" for k, v in got.items() if v["verdict"] not in (D.PASSES if k in SHARES_ONLY else ("PASS_ALL",))]
    if out["criteria"]["C1b"] is None:
        why.append("too few pairs where a miss is possible")
    lakes = {r["lake"] for r in rows}
    if len(lakes & set(flagged)) > crit["maxFlaggedLakeShare"] * len(lakes):
        why.append("pool surface uncertain at too many lakes")
    win = D.beats_guesses(rows, crit["resamples"])
    if min(win, f["wins"]) < crit["minResampleWins"]:
        why.append(f"beats the share guesses in {win:.0%} and the depth guesses in {f['wins']:.0%} of lake resamples")
    return dict(out, verdict="INCONCLUSIVE" if why else "PASS", why=why, resampleWins=win, checks={k: {q: v.get(q) for q in ("verdict", "shareWithinTolerance", "bigWithin", "maeFt")} for k, v in got.items()})


def enough(measures: dict, crit: dict) -> list:
    """The blind gate: too little to score, decided from image counts alone. As in `join`, a step only counts if the curve has a step beyond it."""
    ok = {k: {i["step"] for i in v["images"]["primary"] if max(i["steps"]) > i["step"]} for k, v in measures.items() if v["measured"]}
    ok = {k: v for k, v in ok.items() if v}
    n = sum(map(len, ok.values()))
    return ([f"{n} pairs, {crit['minPairs']} needed"] if n < crit["minPairs"] else []) + ([f"{len(ok)} lakes, {crit['minLakes']} needed"] if len(ok) < crit["minLakes"] else [])


# ---- steps ----------------------------------------------------------------------------------------------------------------------
def blind(images: list, p: dict, pool: float) -> list:
    """Counted images lose their level; calibration images keep it, also as feet below pool."""
    cal = [0, *p["calibrateFt"]]
    return [dict(i, down=pool - i["level"]) if i["step"] in cal else {k: v for k, v in i.items() if k != "level"} for i in images]


def measure_all(p: dict, top: str, notes: dict, pools: dict) -> dict:
    """{growth limit: {lake: measurement}}"""
    out = {}
    for k, note in notes.items():
        outline, imgs = D.load_images(top, note)
        for pad in [p["growPadM"], *p["variantPadsM"]]:
            out.setdefault(str(pad), {})[k] = measure_lake(outline, blind(imgs, p, pools[k]), p["measure"], pad // D.PX) if imgs else {"measured": False, "why": "no images", "images": {w: [] for w in WAYS}, "dropped": []}
    return out


def compare(p: dict, measures: dict, levels: dict, pools: dict, areas: dict) -> dict:
    """`areas`: {lake: pool_reference}. Before any level is used, a doubtful pool surface at a lake with only an outline takes the lake out (no claim).
    At a lake with an operator's table it flags the lake, as in DEPTH-DATED-IMAGE-2."""
    crit, main = p["marks"], measures[str(p["growPadM"])]
    size = {k: {"satelliteKm2": v["poolKm2"], "referenceKm2": areas[k]["km2"], "from": areas[k]["from"]} for k, v in main.items() if v["measured"]}
    doubtful = sorted(k for k, a in size.items() if abs(a["satelliteKm2"] / a["referenceKm2"] - 1) > crit["flagAreaDiff"])
    flagged, out = ([k for k in doubtful if size[k]["from"] == w] for w in ("table", "outline"))
    measures = {pad: {k: v for k, v in m.items() if k not in out} for pad, m in measures.items()}
    main = measures[str(p["growPadM"])]
    rows = join(main, levels, pools, "primary")
    checks = {**{w: join(main, levels, pools, w) for w in WAYS[1:]}, **{f"pad{d}m": join(measures[str(d)], levels, pools, "primary") for d in p["variantPadsM"]}}
    why = enough(main, crit)
    every = {k: dict(v, measured=any(v["images"][KEY]) or any(v.get("rampGap", {}).get(KEY, [])), images={w: q + v.get("rampGap", {}).get(w, []) for w, q in v["images"].items()}) for k, v in main.items()}
    told = {}                                                                   # beside the verdict, never part of it: the scores had the ramp-gap rule not been there
    for w in ("primary", "wideRamp"):
        q = join(every, levels, pools, w)
        told[w] = {"pairs": len(q), "lakes": len({z["lake"] for z in q}), "maeFt": feet(q, 1)["ft"] if q else None}
    return {"protocol": p["protocolId"], "rows": rows, "rowsCheckRuns": checks, "poolArea": size, "flaggedLakes": flagged, "noClaimLakes": out, "withoutRampGapRule": told, "validationStatusChange": "none",
            "primary": {"verdict": "INCONCLUSIVE", "why": why} if why else decide(rows, checks, flagged, crit)}


def open_ledger(out: str | None = None):
    from protocol_run_ledger import Ledger, sha256_file
    return Ledger.for_brain("depth", protocol()["protocolId"], sha256_file(PROTOCOL_PATH), repo=D.REPO, forbid_under=[out] if out else [], result_steps=frozenset({"evaluate"}))


def verified_inputs(p: dict) -> dict:
    from protocol_run_ledger import sha256_file
    root = SS.lake_data_root()
    f = {"levels:" + k: (os.path.join(root, v["path"]), v["sha256"]) for k, v in p["lakes"].items()}
    f["polygons"] = (os.path.join(root, p["shared"]["polygons"]["path"]), p["shared"]["polygons"]["sha256"])
    f["curves"] = (os.path.join(D.REPO, p["curves"]["path"]), p["curves"]["sha256"])
    bad = [k for k, (path, want) in f.items() if sha256_file(path) != want]
    if bad:
        raise SystemExit(f"input hash differs from the protocol: {bad}")
    return {k: path for k, (path, _) in f.items()}


def code_files() -> dict:
    import protocol_run_ledger
    from depth_brain import rating                                              # the "typical other lake" guess comes from here
    mods = {"own_curve.py": __file__, "dated_image.py": D.__file__, "satellite_share.py": SS.__file__, "rating.py": rating.__file__, "protocol_run_ledger.py": protocol_run_ledger.__file__}
    return {k: os.path.abspath(v) for k, v in mods.items()}


def check_code(p: dict) -> None:
    """The reviewed code and no other downloads or scores."""
    from protocol_run_ledger import sha256_file
    bad = [k for k, f in code_files().items() if sha256_file(f) != p["code"][k]]
    if bad:
        raise SystemExit(f"code differs from the protocol: {bad}. A new protocol id and review are needed")


def require_approval(p: dict, comment_id: str, api=None) -> None:
    """The one approval comment this protocol names, still headed as the owner's and still naming the host. A person must have read it."""
    api = api or (lambda path: subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout)
    c = json.loads(api(f"repos/Sector-Bowfishing/Sector_Ops/issues/comments/{int(comment_id)}"))
    if int(comment_id) != p["source"]["approvalComment"] or not (c["issue_url"].endswith("/51") and c["body"].lstrip().startswith("## Owner approval (Michael")
                                                                 and all(h in c["body"] for h in p["source"]["hosts"])):
        raise SystemExit("not the owner approval this protocol names: nothing is downloaded")
    with open(D.REGISTRY, encoding="utf-8") as fh:
        known = {h for s in json.load(fh)["sources"] if s.get("status") == "ACTIVE" for h in s["hosts"]}
    if set(p["source"]["hosts"]) - known:
        raise SystemExit("a host is not in tools/research/sources.json: nothing is downloaded")


def fetch(images: str, comment_id: str) -> None:
    p = protocol()
    require_approval(p, comment_id)
    check_code(p)
    led = open_ledger(images)
    led.require_external_anchor()
    files = verified_inputs(p)
    # one byte count for everything under this approval, development and earlier attempts included
    web = D.Web(p, D.Meter(os.path.join(led.dir, p["source"]["byteCount"]), int(p["source"]["ceilingGB"] * 1e9)))
    geo, top = polygons(files["polygons"], p["lakes"]), os.path.join(images, "counted")
    D.claim(led, "counted", top)
    done = {}
    for k, v in p["lakes"].items():
        lake = dict(v, edgesFt=sorted(v["calibrateFt"] + v["testFt"]))
        done[k] = D.fetch_lake(k, geo[k], read_levels(files["levels:" + k], *p["window"]), v["poolFt"], lake, max([p["growPadM"], *p["variantPadsM"]]), p, web,
                               os.path.join(top, D.slug(k)), months=best_months, arrange=spread)
        print(k, {s: sum(i["step"] == s for i in done[k]["images"]) for s in [0] + lake["edgesFt"]}, f"{web.meter.used / 1e9:.2f} GB", flush=True)
    path = os.path.join(top, "manifest.json")
    D.save_json(path, {"protocol": p["protocolId"], "approvalComment": int(comment_id), "collection": p["source"]["collection"], "licence": p["source"]["licence"],
                       "credit": p["source"]["credit"], "completedAt": D.now(), "lakes": done})
    D.close(led, "counted", path)


def evaluate(images: str, out: str) -> None:
    from protocol_run_ledger import sha256_file
    p, top = protocol(), os.path.join(images, "counted")
    check_code(p)
    files, mpath = verified_inputs(p), os.path.join(top, "manifest.json")
    if os.path.realpath(out).startswith(os.path.realpath(D.REPO) + os.sep):
        raise SystemExit("--out must be outside the repository")
    if subprocess.run(["git", "status", "--porcelain"], cwd=D.REPO, capture_output=True, text=True, check=True).stdout.strip():
        raise SystemExit("the working tree is not clean: commit first")
    led = open_ledger(out)
    if D.fetched(led, "counted") != sha256_file(mpath):
        raise SystemExit("these are not the images this protocol downloaded: the ledger has another manifest or none")
    with open(mpath, encoding="utf-8") as fh:
        notes = json.load(fh)["lakes"]
    pools, areas = {k: v["poolFt"] for k, v in p["lakes"].items()}, {k: v["poolArea"] for k, v in p["lakes"].items()}
    bound = {k: Path(v) for k, v in {**files, **code_files(), "protocol": PROTOCOL_PATH, "images": mpath}.items()}
    os.makedirs(out)                                                            # refuses an existing folder
    led.bind_inputs("evaluate", KEY, bound)
    led.begin("evaluate", KEY, args={"key": KEY}, inputs=bound)
    try:
        try:
            SS.post(led.start_text("evaluate", KEY), p["publicTrail"])
        except subprocess.SubprocessError as e:
            print(f"start comment: gh failed ({e}); checking #51")
        SS.listed(lambda: led.confirm_started("evaluate", KEY))
        measures = measure_all(p, top, notes, pools)
    except BaseException as e:                                                  # nothing was shown or stored: an abort is honest
        led.abort_before_result("evaluate", KEY, f"{type(e).__name__}: {e}"[:300])
        raise
    m, r = os.path.join(out, "measurements.json"), os.path.join(out, "result.json")
    with open(m, "x", encoding="utf-8") as fh:
        json.dump(measures, fh, indent=1, sort_keys=True)
    SS.persist(lambda: led.record_outputs("evaluate", KEY, {"measurements": Path(m)}))      # from here on the run can't be withdrawn
    levels = {k: read_levels(files["levels:" + k], *p["window"]) for k in p["lakes"]}
    res = compare(p, measures, levels, pools, areas)
    with open(r, "x", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    short = {"verdict": res["primary"]["verdict"]}
    SS.persist(lambda: led.record_outputs("evaluate", KEY, {"result": Path(r)}))
    SS.persist(lambda: led.complete("evaluate", KEY, outputs={"result": Path(r)}, result=short))
    print(json.dumps(short))
    SS.post(led.result_text("evaluate", KEY), p["publicTrail"])
    SS.listed(lambda: led.confirm_result("evaluate", KEY))
    print(json.dumps(led.audit(check_external=True), indent=1, default=str))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-selection")
    sub.add_parser("anchor-text")
    f = sub.add_parser("fetch")
    f.add_argument("--approval-comment", required=True)
    f.add_argument("--images", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--images", required=True)
    e.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "anchor-text":
        print(open_ledger().post_anchor_text())
    elif a.cmd == "fetch":
        fetch(os.path.abspath(a.images), a.approval_comment)
    elif a.cmd == "evaluate":
        evaluate(os.path.abspath(a.images), os.path.abspath(a.out))
    else:
        p = protocol()
        verified_inputs(p)
        check_code(p)
        got = select(p, SS.lake_data_root())
        want = {k: {x: y for x, y in v.items() if x != "sha256"} for k, v in p["lakes"].items()}
        if got != want:
            raise SystemExit("the rules do not reproduce the registered lakes")
        print(len(want), "counted lakes and", sum(len(v["testFt"]) for v in want.values()), "pairs reproduced; all hashes match")


if __name__ == "__main__":
    load_curves()
    main()
