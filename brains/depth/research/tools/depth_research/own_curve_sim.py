"""Would DEPTH-OWN-CURVE-1 pass a method that works and stop one that does not? Synthetic only: no image is read.

Each run gives every registered lake the shape of a randomly drawn rated lake at a steepness drawn from those measured on used lakes, draws images at the
counted days' steps, adds reading errors, and scores them with the real `join` and `decide`. Lakes too steep to read get no claim, as in the tool. Error sizes: protocol `simulation`, taken from the used lakes and then doubled for `large`.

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
    deep = max(p["calibrateFt"]) + 0.5
    names = [k for k in curves if len(set(share_bounds(curves[k], curves[k]["poolFt"], deep))) == 1]
    measures, levels, pools, flagged = {w: {} for w in (*O.WAYS, "pad")}, {}, {}, set()
    for lake, v in p["lakes"].items():
        pools[lake], levels[lake] = 100.0, {}
        table = v["poolArea"]["from"] == "table"
        doubtful = rng.random() < err["flagTable" if table else "flagOutline"]  # satellite pool area too far from its reference
        flagged |= {lake} if doubtful and table else set()
        if rng.random() < err["lost"] or (doubtful and not table):              # ice, cloud, a poor or doubtful pool surface: the whole lake drops out
            for w in measures:
                measures[w][lake] = {"measured": False}
            continue
        odd = {t: rng.choice((-1, 1)) * rng.uniform(0.5, p["measure"]["maxRampGapFt"]) for t in v["testFt"] if rng.random() < err["wideOdd"]}  # haze moves the wide ramp, up to the limit where no claim is made
        gone = {t for t in v["testFt"] if rng.random() < err["lostStep"]}
        area = lambda k, x: share_bounds(curves[k], curves[k]["poolFt"], x)[0]  # noqa: E731
        mine, other = ((k, rng.choice(p["simulation"]["risePerFt"]) * 12 / area(k, 12.0)) for k in (rng.choice(names), rng.choice(names)))
        share = lambda x, k=mine: k[1] * (area(k[0], x) if x >= 0 else -area(k[0], -x))  # noqa: E731
        wrong = lambda x, k=other: k[1] * area(k[0], max(0.0, x))  # noqa: E731
        year = {y: rng.gauss(0, err["year"]) for y in range(6)}                 # the shore itself changes from year to year
        off = lambda x, y, e: share(x) * (1 + year[y]) + e  # noqa: E731
        shots = {}
        for x in [0.0, *v["calibrateFt"], *v["testFt"]]:
            n = min(p["images"]["quota"]["pool" if x == 0 else "step"], max(1, round(rng.gauss(3.2, 1.3))))
            shots[x] = [(x + rng.uniform(-0.5, 0.5), rng.randrange(6)) for _ in range(n)]
        base = {x: [(rng.gauss(0, err["levelFt"]), rng.gauss(0, err["image"]), rng.gauss(0, err["strip"])) for _ in s] for x, s in shots.items()}
        for w in measures:
            own = err["image"] * {"primary": 0.0, "wideRamp": 0.15, "pad": 0.15}.get(w, 1.0)  # what a check adds to the errors it shares: it reads the same images
            seen = {x: [off(d + a[0], y, a[1] + rng.gauss(0, own)) for (d, y), a in zip(s, base[x])] for x, s in shots.items()}
            strip = {x: [off(d + a[0], y, a[2] + rng.gauss(0, own * err["strip"] / err["image"])) for (d, y), a in zip(s, base[x])] for x, s in shots.items()}
            steps, got = [0.0, *v["calibrateFt"]], []
            zero, floor = median(seen[0.0]), median(strip[0.0])
            curve = [[median([d for d, _ in shots[x]]), median(seen[x]) - zero] for x in steps]
            fine = [[c[0], median(strip[x]) - floor] for c, x in zip(curve, steps)]  # what the depth is read from: only the strip that dries, so less noise
            readable = curve[-1][1] - curve[0][1] >= p["measure"]["minRisePerFt"] * (curve[-1][0] - curve[0][0])
            for t in v["testFt"] if readable else []:
                if t in gone:                                                   # no good image at this one level
                    continue
                for n, ((d, _), a, z) in enumerate(zip(shots[t], seen[t], strip[t])):
                    if kind["how"] == "blind":                                  # the image says nothing about its own level
                        a = z = share(rng.uniform(0.5, steps[-1] - 0.5))
                    if kind["how"] == "swap":                                   # the curve belongs to another lake
                        curve = fine = [[q[0], wrong(q[0])] for q in curve]
                    if kind["how"] == "scale":
                        a, z = a * kind["by"], z * kind["by"]
                    date = f"{t}-{n}"
                    levels[lake][date] = 100.0 - d
                    rel, near = [a - zero - q[1] for q in curve], [z - floor - q[1] for q in fine]
                    j = O.bracket(near)
                    up, low = max(near[j], 0.0), max(-near[j + 1], 0.0)
                    read = O.along(fine[j][0], fine[j + 1][0], up / (up + low) if up + low else 0.5, *O.bend([q[0] for q in fine], [q[1] for q in fine]))
                    if w == "wideRamp":
                        read = min(steps[-1], max(0.0, read + odd.get(t, 0.0)))
                    got.append({"date": date, "step": t, "steps": steps, "curve": curve, "rel": rel, "dry": rel[0], "readFt": read})
            measures[w][lake] = {"measured": bool(got), "images": {k: got for k in O.WAYS}}
    if O.enough(measures["primary"], p["marks"]):
        return {"verdict": "INCONCLUSIVE"}
    rows = {w: O.join(m, levels, pools, "primary") for w, m in measures.items()}
    return O.decide(rows.pop("primary"), rows, flagged, p["marks"])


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
