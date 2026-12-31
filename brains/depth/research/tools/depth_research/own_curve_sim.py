"""Would DEPTH-OWN-CURVE-1 pass a method that works and stop one that does not? Synthetic only: no image is read.

Each run gives every registered lake the shape of a randomly drawn rated lake, draws images at the counted days' steps, adds reading errors, and scores
them with the real `join` and `decide`. Error sizes: protocol `simulation`, taken from the used lakes and then doubled for `large`.

  python own_curve_sim.py [--runs 400]      prints the table stored in records/DEPTH-OWN-CURVE-1.simulation.json
"""
from __future__ import annotations

import argparse
import json
import random

from depth_research import dated_image as D
from depth_research import own_curve as O
from depth_research.satellite_share import load_curves, median, share_bounds


def one_run(p: dict, kind: dict, err: dict, rng, curves: dict) -> dict:
    names = [k for k in curves if len(set(share_bounds(curves[k], curves[k]["poolFt"], 12.5))) == 1]
    measures, levels, pools = {w: {} for w in (*O.WAYS, "pad")}, {}, {}
    for lake, v in p["lakes"].items():
        pools[lake], levels[lake] = 100.0, {}
        if rng.random() < err["lost"]:                                          # ice, cloud or a poor pool surface: the whole lake drops out
            for w in measures:
                measures[w][lake] = {"measured": False}
            continue
        mine, other = rng.choice(names), rng.choice(names)
        share = lambda x, k=mine: share_bounds(curves[k], curves[k]["poolFt"], x)[0] if x >= 0 else -share_bounds(curves[k], curves[k]["poolFt"], -x)[0]  # noqa: E731
        wrong = lambda x, k=other: share_bounds(curves[k], curves[k]["poolFt"], max(0.0, x))[0]  # noqa: E731
        year = {y: rng.gauss(0, err["year"]) for y in range(6)}                 # the shore itself changes from year to year
        off = lambda x, y, e: share(x) * (1 + year[y]) + e  # noqa: E731
        shots = {}
        for x in [0.0, *v["calibrateFt"], *v["testFt"]]:
            n = min(p["images"]["quota"]["pool" if x == 0 else "step"], max(2, round(rng.gauss(3.2, 1))))
            shots[x] = [(x + rng.uniform(-0.5, 0.5), rng.randrange(6)) for _ in range(n)]
        for w in measures:
            e = err["image"] * (1 if w in ("primary", "wideRamp") else 2 if w == "producerMap" else 1.25)
            seen = {x: [off(d + rng.gauss(0, err["levelFt"]), y, rng.gauss(0, e)) for d, y in s] for x, s in shots.items()}
            steps, got = [0.0, *v["calibrateFt"]], []
            zero = median(seen[0.0])
            curve = [[median([d for d, _ in shots[x]]), median(seen[x]) - zero] for x in steps]
            for t in v["testFt"]:
                for n, ((d, _), a) in enumerate(zip(shots[t], seen[t])):
                    if kind["how"] == "blind":                                  # the image says nothing about its own level
                        a = share(rng.uniform(0.5, 11.5))
                    if kind["how"] == "swap":                                   # the curve belongs to another lake
                        curve = [[q[0], wrong(q[0])] for q in curve]
                    if kind["how"] == "scale":
                        a = a * kind["by"]
                    date = f"{t}-{n}"
                    levels[lake][date] = 100.0 - d
                    rel = [a - zero - q[1] for q in curve]
                    j = O.bracket(rel)
                    up, low = max(rel[j], 0.0), max(-rel[j + 1], 0.0)
                    read = O.along(curve[j][0], curve[j + 1][0], up / (up + low) if up + low else 0.5, *O.bend([q[0] for q in curve], [q[1] for q in curve]))
                    got.append({"date": date, "step": t, "steps": steps, "curve": curve, "rel": rel, "dry": rel[0], "readFt": read})
            measures[w][lake] = {"measured": True, "images": {k: got for k in O.WAYS}}
    if O.enough(measures["primary"], p["marks"]):
        return {"verdict": "INCONCLUSIVE"}
    rows = {w: O.join(m, levels, pools, "primary") for w, m in measures.items()}
    return O.decide(rows.pop("primary"), rows, set(), p["marks"])


def table(p: dict, runs: int, seed: int = 20261231) -> dict:
    curves, out = load_curves(), {}
    for name, kind in p["simulation"]["methods"].items():
        for size, err in p["simulation"]["errors"].items():
            rng, n, ft = random.Random(f"{seed}{name}{size}"), {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0}, []
            for _ in range(runs):
                r = one_run(p, kind, err, rng, curves)
                n[r["verdict"]] += 1
                ft += [r["feet"]["ft"]] if "feet" in r else []
            out.setdefault(name, {})[size] = dict({k: round(v / runs, 3) for k, v in n.items()}, medianFt=round(median(ft), 2) if ft else None)
    return {"protocol": p["protocolId"], "runs": runs, "seed": seed, "table": out}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=400)
    D.typical.cache_clear()
    print(json.dumps(table(O.protocol(), ap.parse_args(argv).runs), indent=1))


if __name__ == "__main__":
    main()
