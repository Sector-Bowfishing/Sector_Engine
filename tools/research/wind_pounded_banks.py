#!/usr/bin/env python3
"""Which banks are getting pounded? (research only; committed files only, no network, no database)
Plan: docs/brains/wind/pounded-banks-2026-12-19/PLAN.md. Geometry and error model reused from wind_shelter_robustness.
  python3 tools/research/wind_pounded_banks.py --plan-sha256 <sha> --out results.json --lakes-csv lakes.csv
"""
from __future__ import annotations

import argparse, csv, gzip, hashlib, json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wind_shelter_robustness as W
BF = W.BF
PLAN = os.path.join(W.ROOT, "docs/brains/wind/pounded-banks-2026-12-19/PLAN.md")
SPEEDS, GS, IN = (8, 10, 12, 15, 20), (0, 6, 12, 21), .0254
B16 = np.round(W.DIRS16 / 3).astype(int) % W.NB


def small_lake(u, x):
    u, x = np.broadcast_arrays(np.maximum(np.asarray(u, float), 0), np.asarray(x, float))
    a = .71 * np.maximum(u, 1e-6) ** 1.23
    return np.where((u <= 0) | (x <= 0), 0.0, .0025 * a * a / BF.G * (BF.G * np.maximum(x, 1e-6) / a / a) ** .44)


FORMULAS = {"brain": W.cem, "smallLake": small_lake}


def guard(ok, deg):
    out = ok.copy()
    for j in range(1, int(round(deg / 3)) + 1): out &= np.roll(ok, j, 1) & np.roll(ok, -j, 1)
    return out


def truth(N, F, q, formula):
    """P(wave >= 1, 3, 6 in | forecast speed F, forecast direction) for every bank and bearing."""
    K, wd, es, ws = q; h = np.stack([formula(max(F + e, 0.0), N) for e in es]) / IN; out = []
    for b in (1, 3, 6):
        p = np.tensordot(ws, h >= b, 1); out.append(sum(w * np.roll(p, -int(k), 1) for k, w in zip(K, wd))[:, B16])
    return out


def lake(N, qs):
    r = {}
    for mph in SPEEDS:
        F = mph * BF.MPH; hb, hs = W.cem(F, N) / IN, small_lake(F, N); hs = hs / IN
        both = (hb >= 3) & (hs >= 3); calls = {f"pounded{g}": guard(both, g)[:, B16] for g in GS}
        calls["calm"] = guard(hs < 3, 21)[:, B16]; calls["brainSheltered"] = guard(hb < 3, 21)[:, B16]
        r[mph, "now"] = (float((hb >= 3)[:, B16].mean()), float((hs >= 3)[:, B16].mean()), float((hs >= 3)[:, B16][calls["brainSheltered"]].mean()) if calls["brainSheltered"].any() else 0.0)
        for qn, q in qs.items():
            for fn, f in FORMULAS.items():
                p1, p3, p6 = truth(N, F, q, f)
                for c, m in calls.items():
                    pnd = c.startswith("pounded")
                    r[mph, qn, fn, c] = (m.sum(), (p3 if pnd else 1 - p3)[m].sum(), ((1 - p1) if pnd else p6)[m].sum(), (p3 if pnd else 1 - p3).sum())
    return r


def summ(res, ids, c, qn, speeds=SPEEDS):
    out = {}
    for fn in FORMULAS:
        A = np.array([[res[i][s, qn, fn, c] for s in speeds] for i in ids], float).sum(1); m = A[:, 0] > 0; A = A[m]
        if not len(A): return None
        R = A[:, 1] / A[:, 0]
        out[fn] = {"lakes": int(m.sum()), "right": round(float(R.mean()), 4), "badlyWrong": round(float((A[:, 2] / A[:, 0]).mean()), 5),
                   "shareLakesRight80": round(float((R >= .8).mean()), 4), "caught": round(float((A[:, 1] / A[:, 3]).mean()), 4)}
    return out


def ok(s): return all(v["right"] >= .9 and v["badlyWrong"] <= .005 and v["shareLakesRight80"] >= .9 for v in s.values())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--plan-sha256", required=True); ap.add_argument("--out", required=True); ap.add_argument("--lakes-csv", required=True); a = ap.parse_args()
    sha = hashlib.sha256(open(PLAN, "rb").read()).hexdigest()
    if sha != a.plan_sha256: sys.exit("plan sha256 mismatch " + sha)
    if os.path.exists(a.out): sys.exit("already scored once: refusing to run again")
    assert abs(float(small_lake(25, 405)) - .56) < .005
    W.self_check(np.random.default_rng(1)); lib = W.clib(); S = math.sqrt(math.pi / 2); qs = {"normalNight": W.quad(.84 * S), "windyHour": W.quad(1.96 * S)}
    res, rows = {}, []
    for lid, f in sorted((f["properties"]["id"], f) for f in json.load(gzip.open(W.POLY))["features"]):
        if not (f["properties"].get("areaKm2") or 0) >= .5: continue
        R, _ = W.local(f["geometry"]); E = W.edges(R); P, _ = W.banks(lib, R, E)
        if len(P) < 20: continue
        N = W.nine(W.fetch(lib, E, P)); res[lid] = lake(N, qs)
        for mph in SPEEDS:
            hs = small_lake(mph * BF.MPH, N) / IN; hb = W.cem(mph * BF.MPH, N) / IN; p = guard((hs >= 3) & (hb >= 3), 0)[:, np.arange(8) * 15]; c = guard(hs < 3, 21)[:, np.arange(8) * 15]
            rows.append([lid, f["properties"]["areaKm2"], len(P), mph, *[round(100 * float(v)) for v in p.mean(0)], *[round(100 * float(v)) for v in c.mean(0)]])
    odd = lambda l: hashlib.sha256(("WPB-2026-12-19|" + l).encode()).digest()[-1] % 2
    dev, held = [l for l in res if not odd(l)], [l for l in res if odd(l)]
    both = lambda ids, c: {q: summ(res, ids, c, q) for q in qs}; passes = lambda t: all(v and ok(v) for v in t.values())
    d = {g: both(dev, f"pounded{g}") for g in GS}; G = next((g for g in GS if passes(d[g])), None)
    now = np.array([[res[l][m, "now"] for m in SPEEDS] for l in res]).mean(0)
    out = {"schema": "wind-pounded-banks-v1", "researchOnly": True, "planSha256": sha, "lakes": {"development": len(dev), "heldOut": len(held)},
           "developmentPounded": {g: {**d[g], "meetsBar": passes(d[g])} for g in GS}, "chosenGuardDeg": G, "heldOut": {}, "heldOutBySpeed": {},
           "averageLake": {m: dict(zip(("poundedShareBrainFormula", "poundedShareSmallLakeFormula", "brainShelteredCallsAtOrOver3in"), [round(float(v), 4) for v in now[i]])) for i, m in enumerate(SPEEDS)}}
    for c in ([f"pounded{G}"] if G is not None else ["pounded0"]) + ["calm", "brainSheltered"]:
        t = both(held, c); out["heldOut"][c] = {**t, "meetsBar": passes(t)}; out["heldOutBySpeed"][c] = {m: summ(res, held, c, "normalNight", (m,)) for m in SPEEDS}
    json.dump(out, open(a.out, "w"), indent=1); print(json.dumps(out))
    with open(a.lakes_csv, "w", newline="") as h:
        w = csv.writer(h); dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        w.writerow(["lakeId", "areaKm2", "banksSampled", "windMph", *[f"poundedPct_from{x}" for x in dirs], *[f"calmEnoughPct_from{x}" for x in dirs]]); w.writerows(rows)


if __name__ == "__main__":
    main()
