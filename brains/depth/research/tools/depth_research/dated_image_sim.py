"""Would DEPTH-DATED-IMAGE-2 pass a right Depth and fail a wrong one? Synthetic only: no image and no observed area is read.

Each run draws, for the registered lakes, a TRUE lake (the rating bent by `depth`), clear images from the counted days per depth step, and satellite
errors, then scores the result with the real `decide`. The error sizes are assumptions, set wide on purpose (protocol `simulation`).

  python dated_image_sim.py [--runs 500]      prints the table stored in records/DEPTH-DATED-IMAGE-2.simulation.json
"""
from __future__ import annotations

import argparse
import json
import math
import random

from depth_research import dated_image as D
from depth_research.satellite_share import load_curves, median, share_bounds


def bent(kind, rng, lakes, curves):
    """{lake: S_true(x)} for one kind of Depth. The rating Depth uses is always the published one; the lake is what differs."""
    def times(f):
        return lambda k: (lambda x, c=curves[k], f=f(k): min(0.95, f * share_bounds(c, c["poolFt"], x)[0]))
    pick = {"factor": lambda k: kind["by"], "scatter": lambda k: math.exp(rng.gauss(0, kind["by"])),
            "some": lambda k: kind["by"] if rng.random() < kind["share"] else 1.0}
    if kind["how"] == "swap":                                                   # the rating belongs to some other lake
        other = {k: rng.choice([j for j in lakes if j != k]) for k in lakes}
        return {k: (lambda x, c=curves[other[k]]: share_bounds(c, c["poolFt"], x)[0]) for k in lakes}
    f = times(pick[kind["how"]])
    return {k: f(k) for k in lakes}


def one_run(p: dict, kind: dict, err: dict, rng, curves: dict) -> dict:
    lakes, m = p["sets"]["counted"]["lakes"], p["measure"]
    true, half = bent(kind, rng, list(lakes), curves), p["levels"]["halfWidthFt"]
    made = {name: {} for name in ("primary", "sceneWater", "pad1500m", "pad4500m")}
    flagged = set()
    for k, v in lakes.items():
        pool, S = curves[k]["poolFt"], true[k]
        hide, stay = rng.uniform(0, err["hiddenShallow"]), rng.uniform(0, err["stillWet"])
        draw = {}
        for x in [0] + v["edgesFt"]:
            lam = v["steadyDays"][str(x)] / 8 * p["simulation"]["passesPer8Days"] * err["clear"]
            n = min(p["images"]["quota"]["pool" if x == 0 else "step"], poisson(lam, rng))
            draw[x] = [(rng.uniform(-half, half), rng.gauss(0, err["levelFt"])) for _ in range(n)]
        for name in made:
            w = 1.0 if name == "primary" else rng.uniform(0.7, 1.3)             # a second water rule or outline limit errs a little differently
            a = {x: [seen_area(S, x - dz + e, hide * w, stay * w) * (1 + rng.gauss(0, err["image"])) for dz, e in im] for x, im in draw.items()}
            z = {x: [pool - x + dz for dz, _ in im] for x, im in draw.items()}
            steps = {str(x): {"levelFt": median(z[x]), "dry": 1 - median(a[x]) / median(a[0]), "images": len(a[x])} for x in v["edgesFt"]
                     if len(a[x]) >= m["minStepImages"]} if len(a[0]) >= m["minPoolImages"] else {}
            made[name][k] = {"measured": bool(steps), "steps": steps, "poolLevelFt": median(z[0]) if z[0] else None}
        if abs(math.exp(rng.gauss(math.log(v["outlineOverRated"]), 0.08)) - 1) > p["marks"]["flagAreaDiff"]:
            flagged.add(k)
    if D.enough(made["primary"], p["marks"]):
        return {"verdict": "INCONCLUSIVE", "blind": True}
    rows = {n: D.join(v, curves) for n, v in made.items()}
    return D.decide(rows.pop("primary"), rows, flagged, p["marks"])


def seen_area(S, down: float, hide: float, stay: float) -> float:
    """Water area the satellite would map (pool surface = 1). `hide`: share of the water shallower than 10 ft at pool that trees, plants or mixed
    pixels hide. `stay`: share of the exposed ground still mapped as water (ponds, wet mud)."""
    dry = S(down) if down >= 0 else -S(-down)
    return (1 - dry) - hide * max(0.0, S(10.0) - max(dry, 0.0)) + stay * max(0.0, dry)


def poisson(lam: float, rng) -> int:
    n, t = 0, math.exp(-lam)
    u = rng.random()
    while u > t:
        u *= rng.random()
        n += 1
    return n


def table(p: dict, runs: int, seed: int = 20261229) -> dict:
    curves, s = load_curves(), p["simulation"]
    out = {}
    for name, kind in s["depths"].items():
        for level, err in s["errors"].items():
            rng, n = random.Random(f"{seed}{name}{level}"), {"PASS_ALL": 0, "PASS_SHARE_ONLY": 0, "FAIL": 0, "INCONCLUSIVE": 0}
            pairs, ft = [], []
            for _ in range(runs):
                r = one_run(p, kind, err, rng, curves)
                n[r["verdict"]] += 1
                if "maeFt" in r:
                    pairs.append(r["pairs"])
                    ft.append(r["maeFt"])
            out.setdefault(name, {})[level] = dict({k: round(v / runs, 3) for k, v in n.items()}, medianPairs=median(pairs) if pairs else 0,
                                                   medianFt=round(median(ft), 2) if ft else None)
    return {"protocol": p["protocolId"], "runs": runs, "seed": seed, "table": out}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=500)
    print(json.dumps(table(D.protocol(), ap.parse_args(argv).runs), indent=1))


if __name__ == "__main__":
    main()
