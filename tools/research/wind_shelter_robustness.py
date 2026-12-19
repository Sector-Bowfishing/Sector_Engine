#!/usr/bin/env python3
"""Wind shelter robustness (research only; reads two committed files, no network, no database).

Plan and pass marks: docs/brains/wind/shelter-robustness-2026-12-19/PLAN.md (sha256 checked before anything is computed).
  python3 tools/research/wind_shelter_robustness.py --plan-sha256 <sha> --out results.json
"""
from __future__ import annotations

import argparse, base64, ctypes, gzip, hashlib, json, math, os, subprocess, sys, tempfile
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "brains/wind/runtime"))
from sector_wind import bowfishing as BF                                   # frozen physics, imported unchanged

PLAN = os.path.join(ROOT, "docs/brains/wind/shelter-robustness-2026-12-19/PLAN.md")
POLY = os.path.join(ROOT, "jobs/lake-surface/polygons.geojson.gz")
FIXTURE = os.path.join(ROOT, "brains/wind/tests/fixtures/guntersville_fetch_subset.json.gz")
SPACING, MAXB, STANDOFF, CAP, NB = 170.0, 400, 30.0, 30000.0, 120
DIRS16 = np.arange(16) * 22.5
SPEEDS = (10, 12, 15)
GRID_G, GRID_S = (0, 12, 21, 30, 45), (0, 2, 4)
BOUNDS = np.array(BF.CHOP_BOUNDS_M)


def clib():
    so = os.path.join(tempfile.mkdtemp(), "f.so")
    subprocess.run(["gcc", "-O3", "-march=native", "-shared", "-fPIC", "-o", so, os.path.join(ROOT, "tools/research/wind_shelter_fetch.c"), "-lm"], check=True)
    L = ctypes.CDLL(so); dp = ctypes.POINTER(ctypes.c_double); fp = ctypes.POINTER(ctypes.c_float)
    L.inside.argtypes = [dp, ctypes.c_long, ctypes.c_double, ctypes.c_double]
    L.fetch.argtypes = [dp, ctypes.c_long, dp, ctypes.c_long, ctypes.c_double, fp]
    return L


def rings(ge):
    t = ge["type"]
    if t == "Polygon": return list(ge["coordinates"])
    if t == "MultiPolygon": return [r for p in ge["coordinates"] for r in p]
    if t == "GeometryCollection": return [r for x in ge["geometries"] for r in rings(x)]
    return []


def local(ge):
    R = [np.array(r, float)[:, :2] for r in rings(ge)]
    lat0 = float(np.mean(np.concatenate(R)[:, 1])); lon0 = float(np.mean(np.concatenate(R)[:, 0]))
    sx, sy = 111320.0 * math.cos(math.radians(lat0)), 110950.0
    f = lambda a: np.column_stack(((a[:, 0] - lon0) * sx, (a[:, 1] - lat0) * sy))
    return [f(r) for r in R], f


def edges(R):
    return np.ascontiguousarray(np.concatenate([np.column_stack((r[:-1], r[1:])) for r in R]))


def ptr(a, t=ctypes.c_double): return a.ctypes.data_as(ctypes.POINTER(t))


def fetch(lib, E, P):
    P = np.ascontiguousarray(P, float); out = np.zeros((len(P), NB), np.float32)
    lib.fetch(ptr(E), len(E), ptr(P), len(P), CAP, ptr(out, ctypes.c_float))
    return out.astype(float)


def banks(lib, R, E):
    """Standoff points every SPACING m along every ring; returns (points, unknown count)."""
    pts = []
    for r in R:
        d = np.diff(r, axis=0); L = np.hypot(*d.T); s = np.concatenate(([0], np.cumsum(L)))
        if s[-1] <= 0: continue
        for q in np.arange(min(SPACING, s[-1]) / 2, s[-1], SPACING):
            i = min(int(np.searchsorted(s, q, "right")) - 1, len(L) - 1)
            if L[i] == 0: continue
            u = d[i] / L[i]; pts.append((*(r[i] + u * (q - s[i])), -u[1], u[0]))
    if len(pts) > MAXB: pts = [pts[int(k)] for k in np.linspace(0, len(pts) - 1, MAXB)]
    ok, unk = [], 0
    for x, y, nx, ny in pts:
        for g in (1, -1):
            p = (x + g * nx * STANDOFF, y + g * ny * STANDOFF)
            if lib.inside(ptr(E), len(E), *p): ok.append(p); break
        else: unk += 1
    return np.array(ok).reshape(-1, 2), unk


def nine(T):
    """Mean of 9 rays for every bearing bin: same as BF.nine_ray."""
    return sum(np.roll(T, -k, axis=1) for k in range(-4, 5)) / 9.0


def cem(u, x, t=BF.STEADY_H * 3600):
    """Vectorised BF.cem; equality is asserted in self_check."""
    u, x = np.broadcast_arrays(np.asarray(u, float), np.asarray(x, float))
    v = np.maximum(u, 1e-6); us = v * np.sqrt(0.001 * (1.1 + 0.035 * v))
    xd = np.minimum(x, 5.23e-3 * (BF.G * t / us) ** 1.5 * us * us / BF.G)
    h = np.minimum(4.13e-2 * np.sqrt(BF.G * xd / (us * us)) * us * us / BF.G, 2.115e2 * us * us / BF.G)
    return np.where((u <= 0) | (x <= 0), 0.0, h)


def cls(h): return 1 + (np.asarray(h)[..., None] >= BOUNDS).sum(-1)


def self_check(rng):
    for u, x in zip(rng.uniform(-1, 15, 4000), rng.uniform(0, 30000, 4000)):
        assert abs(float(cem(u, x)) - BF.cem(u, x, BF.STEADY_H * 3600)) < 1e-12
        assert int(cls(cem(u, x))) == BF.chop_class(BF.cem(u, x, BF.STEADY_H * 3600))
    row = rng.uniform(0, 9000, NB); N = nine(row[None])[0]
    assert all(abs(N[b] - BF.nine_ray(row, b * 3.0)) < 1e-9 for b in range(NB))


def dir_mixture():
    """Two-normal mixture whose |error| is within 22.5 deg 0.878 and within 45 deg 0.979 (sd2 fixed at 45 deg, the one free choice)."""
    Phi = lambda z: math.erf(z / math.sqrt(2)); s2 = 45.0; best = None
    for s1 in np.arange(5, 25, .05):
        a, b = Phi(22.5 / s1), Phi(22.5 / s2); w = (0.878 - b) / (a - b) if a != b else 2
        if 0 <= w <= 1:
            e = abs(w * Phi(45 / s1) + (1 - w) * Phi(45 / s2) - 0.979)
            if best is None or e < best[0]: best = (e, float(s1), s2, float(w))
    return best


def quad(sd_speed, bias=-0.04):
    """Deterministic error grid: direction errors (deg -> 3 deg bins) and speed errors (m/s) with weights."""
    e, s1, s2, w = dir_mixture(); k = np.arange(-40, 41); x = k * 3.0
    pd = lambda s: np.exp(-.5 * (x / s) ** 2) / s
    wd = w * pd(s1) / pd(s1).sum() + (1 - w) * pd(s2) / pd(s2).sum()
    z = np.linspace(-3, 3, 25); ws = np.exp(-.5 * z * z); ws /= ws.sum()
    return k, wd, bias + z * sd_speed, ws     # forecast-minus-observed bias is negligible; applied as published


def lake_eval(N, rules, K, wd, es, ws):
    """Per speed and rule: called, right and badly-wrong weights over banks x 16 directions x error grid."""
    bins = np.round(DIRS16 / 3.0).astype(int) % NB; out = {}
    for mph in SPEEDS:
        F = mph * BF.MPH
        C = np.stack([cls(cem(max(F + e, 0.0), N)) for e in es])            # speed error x bank x bearing
        good = np.tensordot(ws, C <= 2, 1); bad = np.tensordot(ws, C >= 4, 1)
        g = sum(p * np.roll(good, -int(k), 1) for k, p in zip(K, wd))[:, bins]
        b = sum(p * np.roll(bad, -int(k), 1) for k, p in zip(K, wd))[:, bins]
        for G, S in rules:
            sh = cls(cem(F + S * BF.MPH, N)) <= 2; m = int(round(G / 3)); ok = sh.copy()
            for j in range(1, m + 1): ok &= np.roll(sh, j, 1) & np.roll(sh, -j, 1)
            ok = ok[:, bins]; base = (cls(cem(F, N)) <= 2)[:, bins]
            out[(mph, G, S)] = (ok.sum(), g[ok].sum(), b[ok].sum(), base.sum(), ok.any(0).mean(), ok.size)
    return out


def summarise(res, lakes, rule, speeds=SPEEDS):
    R, Bd, keep, anyb = [], [], [], []
    for L in lakes:
        a = np.array([res[L][(s, *rule)] for s in speeds], float)
        n = a[:, 0].sum()
        keep.append(n / max(a[:, 3].sum(), 1)); anyb.append(a[:, 4].mean())
        if n > 0: R.append(a[:, 1].sum() / n); Bd.append(a[:, 2].sum() / n)
    R, Bd = np.array(R), np.array(Bd)
    return {"lakes": len(lakes), "lakesWithASheltCall": len(R), "right": round(float(R.mean()), 4), "badlyWrong": round(float(Bd.mean()), 5),
            "shareLakesRight90": round(float((R >= .90).mean()), 4), "worstLakeRight": round(float(R.min()), 4), "worstLakeBadlyWrong": round(float(Bd.max()), 4),
            "shelteredBanksKept": round(float(np.mean(keep)), 4), "shareOfWindsWithAShelteredBank": round(float(np.mean(anyb)), 4)}


def meets(s): return s["right"] >= .95 and s["badlyWrong"] <= .005 and s["shareLakesRight90"] >= .90


def g0(lib, feats):
    d = json.loads(gzip.open(FIXTURE).read()); ge = feats["Guntersville|AL"]["geometry"]; R, f = local(ge); E = edges(R)
    T = np.frombuffer(base64.b64decode(d["tableBase64"]), "<u2").reshape(len(d["banks"]), NB).astype(float) * 10
    ix = [i for i, b in enumerate(d["banks"]) if not b["belowResolution"]]
    P = f(np.array([[d["banks"][i]["standoff"][1], d["banks"][i]["standoff"][0]] for i in ix]))
    ins = np.array([bool(lib.inside(ptr(E), len(E), *p)) for p in P]); mine, froz = nine(fetch(lib, E, P)), nine(T[ix]); bins = (np.arange(8) * 15)
    def score(m):
        eq = w1 = n = 0
        for mph in (10, 15):
            a, b = cls(cem(mph * BF.MPH, mine[m][:, bins])), cls(cem(mph * BF.MPH, froz[m][:, bins]))
            eq += (a == b).sum(); w1 += (abs(a - b) <= 1).sum(); n += a.size
        return {"banks": int(m.sum()), "sameClass": round(float(eq / n), 4), "withinOne": round(float(w1 / n), 4)}
    s = score(np.ones(len(ix), bool)); rat = mine[:, bins] / np.maximum(froz[:, bins], 1)
    return {**s, "pass": s["sameClass"] >= .8 and s["withinOne"] >= .95, "standoffInsideMyOutline": round(float(ins.mean()), 4),
            "context_insideOnly": score(ins), "medianFetchRatio": round(float(np.median(rat)), 3)}


def addendum(lib, feats, out_path, sha):
    """ADDENDUM.md: score G21/S0 and the current rule once on the held-out lakes; development lakes are not evaluated."""
    path = os.path.join(os.path.dirname(PLAN), "ADDENDUM.md"); got = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if got != sha: sys.exit(f"addendum sha256 mismatch: {got}")
    if os.path.exists(out_path): sys.exit("addendum already scored once: refusing to run again")
    rules = [(0, 0), (21, 0)]; r1, r2 = {}, {}
    for lid, f in sorted(feats.items()):
        if hashlib.sha256(("WSR-2026-12-19|" + lid).encode()).digest()[-1] % 2 == 0 or not (f["properties"].get("areaKm2") or 0) >= .5: continue
        R, _ = local(f["geometry"]); E = edges(R); P, _ = banks(lib, R, E)
        if len(P) < 20: continue
        N = nine(fetch(lib, E, P)); r1[lid] = lake_eval(N, rules, *quad(.84 * math.sqrt(math.pi / 2))); r2[lid] = lake_eval(N, rules, *quad(1.96 * math.sqrt(math.pi / 2)))
    S = {n: {k: {**summarise(r, list(r), q), "meetsBar": meets(summarise(r, list(r), q))} for k, q in (("current", (0, 0)), ("guard21", (21, 0)))}
         for n, r in (("normalNightError", r1), ("windyHourError", r2))}
    gain = S["normalNightError"]["guard21"]["right"] - S["normalNightError"]["current"]["right"]
    out = {"schema": "wind-shelter-robustness-addendum-v1", "researchOnly": True, "addendumSha256": got, "heldOutLakes": len(r1), **S, "gainRight": round(gain, 4),
           "bySpeedGuard21": {m: summarise(r1, list(r1), (21, 0), (m,)) for m in SPEEDS},
           "supported": bool(S["normalNightError"]["guard21"]["meetsBar"] and S["windyHourError"]["guard21"]["meetsBar"] and gain >= .02)}
    json.dump(out, open(out_path, "w"), indent=1); print(json.dumps(out, indent=1))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--plan-sha256", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--addendum-sha256"); a = ap.parse_args()
    got = hashlib.sha256(open(PLAN, "rb").read()).hexdigest()
    if got != a.plan_sha256: sys.exit(f"plan sha256 mismatch: {got}")
    self_check(np.random.default_rng(1)); lib = clib()
    feats = {f["properties"]["id"]: f for f in json.load(gzip.open(POLY))["features"]}
    if a.addendum_sha256: return addendum(lib, feats, a.out, a.addendum_sha256)
    out = {"schema": "wind-shelter-robustness-v1", "researchOnly": True, "planSha256": got, "polygonsSha256": hashlib.sha256(open(POLY, "rb").read()).hexdigest(),
           "G0": g0(lib, feats)}
    print("G0", out["G0"], flush=True)
    dm = dir_mixture(); out["directionErrorModel"] = dict(zip(("quantileMisfit", "sd1", "sd2", "weight1"), [round(float(v), 4) for v in dm]))
    rules = [(g, s) for g in GRID_G for s in GRID_S]; q1, q2 = quad(.84 * math.sqrt(math.pi / 2)), quad(1.96 * math.sqrt(math.pi / 2))
    res, sens, W3, unknown, skipped = {}, {}, {}, {}, []
    b16 = np.round(DIRS16 / 3).astype(int) % NB
    for i, (lid, f) in enumerate(sorted(feats.items())):
        if not (f["properties"].get("areaKm2") or 0) >= .5: skipped.append(lid); continue
        R, _ = local(f["geometry"]); E = edges(R); P, u = banks(lib, R, E)
        if len(P) < 20: skipped.append(lid); continue
        N = nine(fetch(lib, E, P)); unknown[lid] = u / (u + len(P)); sh = round(22.5 / 3 + 1e-9)
        W3[lid] = {m: float((lambda C: ((C == np.roll(C, -sh, 1)) & (C == np.roll(C, sh, 1)))[:, b16].mean())(cls(cem(m * BF.MPH, N)))) for m in SPEEDS}
        res[lid] = lake_eval(N, rules, *q1); sens[lid] = lake_eval(N, rules, *q2)
        if i % 100 == 0: print(i, lid, len(P), flush=True)
    half = lambda L: hashlib.sha256(("WSR-2026-12-19|" + L).encode()).digest()[-1] % 2
    dev, held = [L for L in res if half(L) == 0], [L for L in res if half(L) == 1]
    allw = np.array([[W3[L][m] for m in SPEEDS] for L in res])
    out["lakes"] = {"scored": len(res), "development": len(dev), "heldOut": len(held), "skipped": len(skipped), "meanUnknownBankShare": round(float(np.mean(list(unknown.values()))), 4)}
    out["A_W3"] = {"keptClass": round(float(allw.mean()), 4), "bySpeed": {m: round(float(allw[:, k].mean()), 4) for k, m in enumerate(SPEEDS)},
                   "shareLakesAtLeast80": round(float((allw.mean(1) >= .8).mean()), 4), "pass": bool(allw.mean() >= .8)}
    D = {r: summarise(res, dev, r) for r in rules}; okr = [r for r in rules if meets(D[r])]
    best = max(okr, key=lambda r: D[r]["shelteredBanksKept"]) if okr else None
    out["development"] = {f"G{g}_S{s}": {**D[(g, s)], "meetsBar": meets(D[(g, s)])} for g, s in rules}; out["chosenRule"] = best and {"guardDeg": best[0], "speedMarginMph": best[1]}
    out["heldOut"] = {"current": {**summarise(res, held, (0, 0)), "meetsBar": meets(summarise(res, held, (0, 0)))}}
    out["bySpeedHeldOut"] = {m: {"current": summarise(res, held, (0, 0), (m,))} for m in SPEEDS}
    out["sensitivityHeldOut_speedMAE1.96"] = {"current": summarise(sens, held, (0, 0))}
    if best:
        s = summarise(res, held, best); out["heldOut"]["guarded"] = {**s, "meetsBar": meets(s)}; out["sensitivityHeldOut_speedMAE1.96"]["guarded"] = summarise(sens, held, best)
        for m in SPEEDS: out["bySpeedHeldOut"][m]["guarded"] = summarise(res, held, best, (m,))
    for t in ("Guntersville|AL", "Wheeler|AL", "Wilson|AL", "Pickwick Lake|TN"):
        out.setdefault("homeLakes", {})[t] = {"half": "development" if half(t) == 0 else "heldOut", "W3": round(float(np.mean(list(W3[t].values()))), 4),
                                              "current": summarise(res, [t], (0, 0)), **({"guarded": summarise(res, [t], best)} if best else {})}
    json.dump(out, open(a.out, "w"), indent=1); print(json.dumps({k: v for k, v in out.items() if k != "development"}, indent=1))


if __name__ == "__main__":
    main()
