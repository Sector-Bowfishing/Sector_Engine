#!/usr/bin/env python3
"""Hardest-hit banks, direction only (research only). Plan: docs/brains/wind/pounded-banks-2026-12-19/ADDENDUM.md.
  python3 tools/research/wind_hardest_hit.py --addendum-sha256 <sha> --out results-addendum.json"""
import argparse, gzip, hashlib, json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wind_shelter_robustness as W
A = os.path.join(W.ROOT, "docs/brains/wind/pounded-banks-2026-12-19/ADDENDUM.md"); GS = (0, 12, 21); B16 = np.round(W.DIRS16 / 3).astype(int) % W.NB


def rank(x): return np.argsort(np.argsort(x, axis=0, kind="stable"), axis=0, kind="stable") / len(x)


def weights(scale):
    e, s1, s2, w = W.dir_mixture(); k = np.arange(-59, 60); p = lambda s: np.exp(-.5 * (k * 3 / s) ** 2) / np.exp(-.5 * (k * 3 / s) ** 2).sum()
    return k, w * p(s1 * scale) + (1 - w) * p(s2 * scale)


def lake(N, scale):
    k, w = weights(scale); r = rank(N); hi = (r >= 2 / 3).astype(float); lo = (r < 1 / 3).astype(float)
    ph = sum(q * np.roll(hi, -int(j), 1) for j, q in zip(k, w)); pl = sum(q * np.roll(lo, -int(j), 1) for j, q in zip(k, w)); out = {}
    for g in GS:
        m = int(g / 3); c = rank(sum(np.roll(N, j, 1) for j in range(-m, m + 1))) >= .75
        out[g] = (float(ph[:, B16][c[:, B16]].mean()), float(pl[:, B16][c[:, B16]].mean()))
    return out


def summ(r, g):
    x = np.array([v[g] for v in r]); s = {"lakes": len(x), "right": round(float(x[:, 0].mean()), 4), "badlyWrong": round(float(x[:, 1].mean()), 5), "shareLakesRight80": round(float((x[:, 0] >= .8).mean()), 4), "worstLakeRight": round(float(x[:, 0].min()), 4)}
    return {**s, "meetsBar": s["right"] >= .85 and s["badlyWrong"] <= .005 and s["shareLakesRight80"] >= .9}


ap = argparse.ArgumentParser(); ap.add_argument("--addendum-sha256", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
sha = hashlib.sha256(open(A, "rb").read()).hexdigest()
if sha != a.addendum_sha256: sys.exit("addendum sha256 mismatch " + sha)
if os.path.exists(a.out): sys.exit("already scored once: refusing to run again")
lib = W.clib(); dev, held, stress = [], [], []
for lid, f in sorted((f["properties"]["id"], f) for f in json.load(gzip.open(W.POLY))["features"]):
    if not (f["properties"].get("areaKm2") or 0) >= .5: continue
    R, _ = W.local(f["geometry"]); E = W.edges(R); P, _ = W.banks(lib, R, E)
    if len(P) < 20: continue
    N = W.nine(W.fetch(lib, E, P))
    if hashlib.sha256(("WPB-2026-12-19|" + lid).encode()).digest()[-1] % 2: held.append(lake(N, 1)); stress.append(lake(N, 2))
    else: dev.append(lake(N, 1))
d = {g: summ(dev, g) for g in GS}; G = max(GS, key=lambda g: d[g]["right"])
out = {"schema": "wind-hardest-hit-v1", "researchOnly": True, "addendumSha256": sha, "development": d, "chosenDeg": G, "heldOut": summ(held, G), "stressDoubledDirectionErrorHeldOut": summ(stress, G)}
json.dump(out, open(a.out, "w"), indent=1); print(json.dumps(out, indent=1))
