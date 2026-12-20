#!/usr/bin/env python3
"""Can the Tahoe "hardest hit" plan give an answer? (research only; map outline, wave formulas and random numbers; no reading, no network)

Supports docs/brains/wind/tahoe-2026-12-19/PLAN.md. The six points are rough place-name positions, NOT the real station positions.
  python3 tools/research/wind_tahoe_feasibility.py
"""
from __future__ import annotations

import gzip, itertools, json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wind_shelter_robustness as W
import wind_real_water as R

PLACES = {"Dollar Point": (39.185, -120.095), "Homewood": (39.087, -120.155), "Rubicon": (39.0, -120.107), "Sand Harbor": (39.198, -119.932),
          "Glenbrook": (39.088, -119.945), "Timber Cove": (38.946, -119.967)}
LAND = np.array([[-121, 38], [-119, 38], [-119, 40], [-121, 40], [-121, 38]], float)      # Shore counts rings from land inwards, so the lake needs land round it
MARGIN, VISIBLE, MPH, G = .02, .03, R.MPH, 9.81


def felt_share(depth, period):
    """Share of a wave's height that a pressure sensor on the bottom feels (linear wave theory)."""
    def one(t):
        w = 2 * math.pi / t; k = w * w / G
        for _ in range(200): k = (k + w * w / (G * math.tanh(k * depth))) / 2
        return 1 / math.cosh(min(k * depth, 50))
    t = np.linspace(.3, 9, 400)
    return np.interp(period, t, [one(x) for x in t])


def wave(u, x):
    """Brain's own wave height (m) and the matching fetch-limited period (s)."""
    us = u * np.sqrt(.001 * (1.1 + .035 * u))
    return W.cem(u, x), np.minimum(.651 * (G * np.maximum(x, 1) / us ** 2) ** (1 / 3), 239.8) * us / G


def felt(u, x, depth=2.0):
    h, t = wave(u, x)
    return h * felt_share(depth, t)


def outline():
    f = next(f for f in json.load(gzip.open(W.POLY))["features"] if f["properties"].get("id") == "Lake Tahoe|NV")
    return R.Shore([LAND] + [np.array(r, float)[:, :2] for r in W.rings(f["geometry"])])


def trial(N, rng, world, sd_speed, sd_dir, noise, southwest=False, n=20000):
    """Random winds; each spot's own wind differs from the lake wind. Worlds: "rule" (waves follow open water upwind), "none" (they ignore it),
    "sameHeight" (same height everywhere at the surface, only the period follows open water: what the sensor alone can fake)."""
    D, U = rng.uniform(0, 360, n), rng.uniform(8, 25, n) * MPH; M, F = {}, {}
    if southwest: D, U = np.where(rng.random(n) < .7, rng.normal(225, 35, n), D) % 360, (8 + rng.exponential(5, n)).clip(8, 30) * MPH
    for s, f in N.items():
        d, u = (D + rng.normal(0, sd_dir, n)) % 360, U * np.exp(rng.normal(0, sd_speed, n))
        x = np.full(n, 8000.0) if world == "none" else np.maximum(f[R.bins(d)], 50)
        h = wave(u, np.full(n, 8000.0))[0] * felt_share(2.0, wave(u, x)[1]) if world == "sameHeight" else felt(u, x)
        M[s] = np.maximum(h + rng.normal(0, noise, n), 0); F[s] = np.maximum(f[R.bins(D)], 50)
    o = np.floor((D + 22.5) / 45).astype(int) % 8; out = []
    for a, b in itertools.combinations(N, 2):
        A = F[a] > F[b]; hi, lo = np.maximum(F[a], F[b]), np.minimum(F[a], F[b]); ok = (hi >= 2 * lo) & (felt(U, hi) >= VISIBLE)
        gap = np.where(A, M[a] - M[b], M[b] - M[a]); base = (M[a] - M[b]) * (1 if N[a].mean() > N[b].mean() else -1); top, low = np.where(A, M[a], M[b]), np.where(A, M[b], M[a])
        for q in range(8):
            m = ok & (o == q)
            if m.sum() >= 20: out.append(((gap[m] >= MARGIN).mean(), (gap[m] > -MARGIN).mean(), ((base[m] >= MARGIN).mean() + (base[m] > -MARGIN).mean()) / 2, ((low - top >= .05) & (low >= 1.5 * top))[m].mean()))
    return len(out), np.array(out).mean(0)


def main():
    shore, lib, N = outline(), W.clib(), {}
    assert shore.water(39.1, -120.03) and not shore.water(39.1, -119.8)      # mid-lake is water, the hills are not
    for s, p in PLACES.items(): N[s] = shore.effective_fetch(lib, *shore.to_water(*p))
    both = lambda a, b, q: np.mean([max(N[a][j], N[b][j], 50) >= 2 * max(min(N[a][j], N[b][j]), 50) for j in range(W.NB) if int((3 * j + 22.5) // 45) % 8 == q]) > .5
    print("pair-directions with a call:", sum(both(a, b, q) for a, b in itertools.combinations(N, 2) for q in range(8)), "of 120")
    for km in (5, 10, 20): print(f"{km} km open water: lightest wind a 2 m deep sensor sees:", next((m for m in range(5, 40) if felt(m * MPH, 1000.0 * km) >= VISIBLE), None), "mph")
    rng = np.random.default_rng(R.SEED)
    for name, a in (("true rule, little local wind scatter", ("rule", .15, 10, .005)), ("true rule, ordinary scatter", ("rule", .25, 20, .01)), ("true rule, heavy scatter", ("rule", .35, 30, .01)),
                    ("true rule, ordinary scatter, mostly southwest and lighter wind", ("rule", .25, 20, .01, True)), ("false rule", ("none", .25, 20, .01)), ("same height everywhere, period follows open water", ("sameHeight", .25, 20, .01))):
        n, r = trial(N, rng, *a); print(f"{name}: {n} units, right {r[0]:.3f} to {r[1]:.3f}, baseline {r[2]:.3f}, badly wrong {r[3]:.4f}")


if __name__ == "__main__":
    main()
