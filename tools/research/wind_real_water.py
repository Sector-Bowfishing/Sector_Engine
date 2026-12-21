#!/usr/bin/env python3
"""Do "hardest hit" and "out of the wind" hold on real water? (research only; public NDBC files and the GSHHG shoreline, no key, no database)

Plan and pass marks: docs/brains/wind/real-water-2026-12-19/PLAN-2.md (protocol WIND-RW2-2026-12-19; its sha256 is checked first).
Geometry and formulas come unchanged from wind_shelter_robustness and wind_pounded_banks.
  python3 tools/research/wind_real_water.py anchor --plan-sha256 S              # opens the run ledger, prints the text for Sector_Ops #51
  python3 tools/research/wind_real_water.py fetch  --plan-sha256 S --data DIR   # downloads only; computes nothing
  python3 tools/research/wind_real_water.py score  --plan-sha256 S --data DIR --out results.json --start-file F
"""
from __future__ import annotations

import argparse, gzip, hashlib, http.client, io, json, math, os, re, struct, sys, time, urllib.error, urllib.parse, urllib.request, zipfile, zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wind_shelter_robustness as W
from wind_pounded_banks import small_lake                                  # Ozeren and Wren 2009, the approved small-lake formula

PROTOCOL, RESULT_STEPS = "WIND-RW2-2026-12-19", frozenset({"score"})
PLAN = os.path.join(W.ROOT, "docs/brains/wind/real-water-2026-12-19/PLAN-2.md")
NDBC, SHORE = "https://www.ndbc.noaa.gov", "https://www.soest.hawaii.edu/pwessel/gshhg/gshhg-shp-2.3.7.zip"
HOSTS, CAP_BYTES, GAP_S = {"www.ndbc.noaa.gov", "www.soest.hawaii.edu"}, 1_500_000_000, 0.5
BUOY_YEARS, FIXED_YEARS = range(2015, 2026), range(2021, 2026)
T0, T1 = datetime(2015, 1, 1, tzinfo=timezone.utc), datetime(2026, 1, 1, tzinfo=timezone.utc)   # H2 starts 2026-10-07: unreachable
NH = int((T1 - T0).total_seconds() // 3600)
BODIES = {"Chesapeake Bay": (36.9, 39.7, -77.4, -75.8), "Long Island Sound": (40.8, 41.35, -73.85, -72.2), "Lake Champlain": (43.5, 45.1, -73.6, -73.0),
          "western Lake Erie": (41.3, 42.1, -83.6, -82.4), "Lake St. Clair": (42.2, 42.75, -83.0, -82.3), "Green Bay": (44.4, 45.9, -88.1, -86.6),
          "Saginaw Bay": (43.55, 44.1, -84.0, -83.2), "Lake Pontchartrain": (30.0, 30.4, -90.5, -89.75)}
MOUTHS = ((36.95, -76.0), (41.23, -72.06))
USED = {"45166": {2017, 2018, 2019}, "45178": {2020, 2023, 2024}, "45014": {2020, 2021, 2023, 2024, 2025}, "45163": {2019, 2020, 2021, 2022, 2023, 2024},
        "45175": {2020, 2021, 2022, 2023, 2024, 2025}, "45202": {2022, 2023, 2024, 2025}, "45165": {2020, 2021, 2022, 2023, 2024},
        "45020": {2017, 2018}, "45173": {2019, 2020}, "45013": {2023}}
MPH, IN3, IN6, SEED = 0.44704, 0.0762, 0.1524, 20261219
HOURS = np.arange(NH)


# ── stations and geometry ────────────────────────────────────────────────────────────────────

def km(a, b, c, d):
    p, q = math.radians(a), math.radians(c)
    return 12742 * math.asin(math.sqrt(math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(d - b) / 2) ** 2))


def body_of(lat, lon):
    for n, (a, b, c, d) in BODIES.items():
        if a <= lat <= b and c <= lon <= d:
            if n == "Green Bay" and lon >= -87.9 + (lat - 44.5) * 0.95 / 0.8: return None
            if n == "Long Island Sound" and lon > -72.7 and lat < 41.1: return None      # Peconic Bay, not the Sound
            return None if any(km(lat, lon, *m) < 40 for m in MOUTHS) else n
    return None


def stations(text):
    """NDBC station_table.txt -> {id: (lat, lon, body)} for stations in the plan's water bodies."""
    out = {}
    for l in text.splitlines():
        if l.startswith("#"): continue
        m = re.search(r"([\d.]+)\s+([NS])\s+([\d.]+)\s+([EW])", l)
        if not m: continue
        lat, lon = float(m[1]) * (1 if m[2] == "N" else -1), float(m[3]) * (1 if m[4] == "E" else -1); b = body_of(lat, lon)
        if b: out[l.split("|")[0].strip().lower()] = (lat, lon, b)
    return out


def shapes(raw, box):
    """Polygon rings of one .shp whose bounding box meets `box` (west, south, east, north)."""
    p, out = 100, []
    while p + 8 <= len(raw):
        n = struct.unpack(">i", raw[p + 4:p + 8])[0] * 2; r = memoryview(raw)[p + 8:p + 8 + n]; p += 8 + n
        if len(r) < 44 or struct.unpack("<i", r[:4])[0] != 5: continue
        w, s, e, t = struct.unpack("<4d", r[4:36])
        if e < box[0] or w > box[2] or t < box[1] or s > box[3]: continue
        k, m = struct.unpack("<2i", r[36:44]); parts = list(struct.unpack(f"<{k}i", r[44:44 + 4 * k])) + [m]
        xy = np.frombuffer(r, "<f8", 2 * m, 44 + 4 * k).reshape(-1, 2)
        out += [xy[a:b].copy() for a, b in zip(parts[:-1], parts[1:])]
    return out


class Shore:
    """Shoreline edges. A point is water when it is inside an even number of rings (land 1, lake 2, island in a lake 3)."""

    def __init__(self, rings): self.e = np.concatenate([np.column_stack((r[:-1], r[1:])) for r in rings])

    def water(self, lat, lon):
        x1, y1, x2, y2 = self.e.T; m = (y1 > lat) != (y2 > lat); x1, y1, x2, y2 = (v[m] for v in (x1, y1, x2, y2))
        return int((lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1).sum()) % 2 == 0

    def to_water(self, lat, lon):
        if self.water(lat, lon): return lat, lon
        for r in range(50, 1001, 50):
            for b in range(0, 360, 15):
                q = lat + r * math.cos(math.radians(b)) / 110950, lon + r * math.sin(math.radians(b)) / (111320 * math.cos(math.radians(lat)))
                if self.water(*q): return q
        return None

    def effective_fetch(self, lib, lat, lon):
        sx = 111320 * math.cos(math.radians(lat)); e = self.e; dy, dx = 0.36, 40000 / sx
        near = ~((np.maximum(e[:, 0], e[:, 2]) < lon - dx) | (np.minimum(e[:, 0], e[:, 2]) > lon + dx) | (np.maximum(e[:, 1], e[:, 3]) < lat - dy) | (np.minimum(e[:, 1], e[:, 3]) > lat + dy))
        E = np.ascontiguousarray((e[near] - [lon, lat, lon, lat]) * [sx, 110950.0, sx, 110950.0])
        return W.nine(W.fetch(lib, E, np.zeros((1, 2))))[0] if len(E) else np.full(W.NB, W.CAP)


# ── hourly records ───────────────────────────────────────────────────────────────────────────

def reading_step(x):
    """Coarsest step that at least 99% of the month's readings are multiples of (a few odd values do not make a file look finer)."""
    x = np.asarray(x, float)
    return next((g for g in (.1, .05, .02) if (np.abs(x / g - np.round(x / g)) * g < 1e-6).mean() >= .99), .01)


def parse(text, year, factor):
    """One yearly NDBC file -> wind dir, wind speed at ~10 m, wave height and wave reading step, each on the NH hourly grid."""
    if not 2015 <= year <= 2025: raise ValueError("year outside the plan")
    wd, ws, hs, st = (np.full(NH, np.nan) for _ in range(4)); gw, gh, gm = np.full(NH, 1e9), np.full(NH, 1e9), np.zeros(NH, int); L = text.splitlines(); vals = {}
    if not L: return wd, ws, hs, st
    c = {n: i for i, n in enumerate(L[0].lstrip("#").split())}; y, mo = c.get("YY", c.get("YYYY", 0)), c["MM"]; mi = c.get("mm")
    for l in L[1:]:
        if l.startswith("#"): continue
        v = l.split()
        try:
            t = datetime(int(v[y]), int(v[mo]), int(v[c["DD"]]), int(v[c["hh"]]), int(v[mi]) if mi is not None else 0, tzinfo=timezone.utc)
            d, s, h = float(v[c["WDIR"]]), float(v[c["WSPD"]]), float(v[c["WVHT"]])
        except (ValueError, IndexError): continue
        if t.year != year: continue
        m = (t - T0).total_seconds() / 60; k = int(math.floor(m / 60 + .5)); off = abs(m - 60 * k)
        if not 0 <= k < NH: continue
        o = off + 100 * (d > 360)                                         # a reading with a direction wins over one without
        if s < 90 and off <= 10 and o < gw[k]: gw[k], wd[k], ws[k] = o, d % 360 if d <= 360 else np.nan, s * factor
        if h <= 4 and off <= 30:
            vals.setdefault(t.month, []).append(h)
            if off < gh[k]: gh[k], hs[k], gm[k] = off, h, t.month
    for mth, x in vals.items(): st[gm == mth] = reading_step(x)          # the month the reading was taken in, also when it rounds into the next
    return wd, ws, hs, st


def angle(a, b): return np.abs((a - b + 180) % 360 - 180)


def bins(d): return np.round(np.nan_to_num(d) / 3).astype(int) % W.NB


def spread(N, deg=21, f=np.maximum):
    out = N.copy()
    for j in range(1, int(deg / 3) + 1): out = f(out, f(np.roll(N, j), np.roll(N, -j)))
    return out


def day(h): return h // 24


# ── tests ────────────────────────────────────────────────────────────────────────────────────

class Station:
    def __init__(s, sid, lat, lon, body, N, wd, ws, hs, step):
        s.id, s.lat, s.lon, s.body, s.N, s.wd, s.ws, s.hs, s.step = sid, lat, lon, body, N, wd, ws, hs, step      # step: reading step per hour
        yr = np.array([(T0 + timedelta(days=int(d))).year for d in range(NH // 24)]).repeat(24); s.used = np.isin(yr, sorted(USED.get(sid, ())))

    def dist(s, o): return km(s.lat, s.lon, o.lat, o.lon)


def borrowed_wind(s, S):
    """Own wind, else the nearest station in the same water body within 40 km (never from a station-year seen before)."""
    d, v = s.wd.copy(), s.ws.copy()
    for o in sorted((o for o in S if o is not s and o.body == s.body and s.dist(o) <= 40), key=s.dist):
        m = (np.isnan(d) | np.isnan(v)) & ~o.used; d[m], v[m] = o.wd[m], o.ws[m]
    return d, v


def pair_wind(a, b, S):
    """Mean of the two sites' winds (each its own, else borrowed), and the hours where they differ by more than 45 degrees."""
    (da, va), (db, vb) = borrowed_wind(a, S), borrowed_wind(b, S); ra, rb = np.radians(da), np.radians(db)
    return np.degrees(np.arctan2(np.sin(ra) + np.sin(rb), np.cos(ra) + np.cos(rb))) % 360, (va + vb) / 2, angle(da, db) > 45


def steady(d, v):
    ok = np.ones(NH, bool)
    for k in (1, 2, 3): ok &= (angle(np.roll(d, k), d) <= 30) & (np.abs(np.roll(v, k) - v) <= .3 * v)
    ok[:3] = False
    return ok


def night(lon):
    l = (HOURS % 24 + lon / 15) % 24
    return (l >= 20) | (l < 5)


def boot(per, rng, n=2000):
    """95% range of the mean over units when whole stations are resampled (pairs share stations, so pairs are not independent)."""
    ids = sorted({x for p in per for x in p["pair"].split("-")}); ix = {x: i for i, x in enumerate(ids)}; ab = np.array([[ix[x] for x in p["pair"].split("-")] for p in per])
    tot, cnt = np.array([sum(p["_u"]) for p in per]), np.array([len(p["_u"]) for p in per], float); out = []
    for _ in range(n):
        c = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids)); w = c[ab[:, 0]] * c[ab[:, 1]]
        if (w * cnt).sum() > 0: out.append((w * tot).sum() / (w * cnt).sum())
    return [float(q) for q in np.percentile(out, (2.5, 97.5))]


def pair_rows(S):
    """Every pair of wave sites within 60 km on one water body: per-hour fetch, wind, sure/possible right, baseline, badly wrong."""
    out = []; w = sorted((s for s in S if np.isfinite(s.hs).any()), key=lambda s: s.id)
    for i, a in enumerate(w):
        for b in w[i + 1:]:
            if a.body != b.body or a.dist(b) > 60: continue
            d, v, dis = pair_wind(a, b, S); base = np.isfinite(a.hs) & np.isfinite(b.hs) & np.isfinite(d) & np.isfinite(v) & (np.fmax(a.hs, b.hs) > 0) & (v >= 8 * MPH)
            if not base.any(): continue
            h = HOURS[base & ~dis]; k = bins(d[h]); fa, fb = np.maximum(a.N[k], 50), np.maximum(b.N[k], 50); A = fa > fb; ratio = np.maximum(fa, fb) / np.minimum(fa, fb)
            gap, half = a.hs[h] - b.hs[h], (a.step[h] + b.step[h]) / 2; e = 1e-9; sure = lambda g: (g >= half - e) * 1.0; can = lambda g: 1 - (-g >= half - e) * 1.0
            g, st = np.where(A, gap, -gap), (gap if a.N.mean() > b.N.mean() else -gap)
            top, low = np.where(A, a.hs[h] + a.step[h] / 2, b.hs[h] + b.step[h] / 2), np.where(A, b.hs[h] - b.step[h] / 2, a.hs[h] - a.step[h] / 2)
            out.append({"a": a, "b": b, "h": h, "oct": (np.floor((d[h] + 22.5) / 45).astype(int) % 8), "ratio": ratio, "least": sure(g), "most": can(g), "base": (sure(st) + can(st)) / 2,
                        "bad": (low >= top + .1 - e) & (low >= 1.5 * top - e), "lowFetch": np.minimum(fa, fb), "openIsA": A, "differs": A != (a.N.mean() > b.N.mean()), "used": (a.used | b.used)[h],
                        "night": night(a.lon)[h], "steady": steady(d, v)[h], "disagree": int((base & dis).sum())})
    return out


def rounded(x):
    if isinstance(x, float): return round(x, 4)
    return {k: rounded(v) for k, v in x.items()} if isinstance(x, dict) else [rounded(v) for v in x] if isinstance(x, list) else x


def verdict1(s):
    if not s["enoughData"]: return "INCONCLUSIVE"
    mid = (s["rightAtLeast"] + s["rightAtMost"]) / 2; gain = mid - s["baseline"] >= .05
    if s["rightAtLeast"] >= .85 and s["badlyWrong"] <= .005 and s["sharePairsAtLeast80"] >= .9: return "PASS" if gain else "RIGHT, BUT DIRECTION NOT SHOWN"
    if s["rightAtMost"] >= .85 and s["badlyWrong"] <= .005 and s["sharePairsAtMost80"] >= .9: return "CAN'T TELL"
    return "BELOW BAR, BUT SUPPORTED" if s["range95"][0] > .65 and gain and s["badlyWrong"] <= .05 else "FAIL"


def t1(P, keep, rng):
    """Test 1 over the hours selected by keep(pair) -> mask."""
    units, per = [], []
    for p in P:
        m = keep(p); u = []
        for o in range(8):
            q = m & (p["oct"] == o)
            if q.sum() >= 20 and len(np.unique(day(p["h"][q]))) >= 5: u.append((*(float(p[k][q].mean()) for k in ("least", "most", "base", "bad")), int(q.sum()), o))
        if u:
            units += [(p["a"].body, *x) for x in u]; x = np.array([x[:4] for x in u]).mean(0)
            per.append({"pair": f"{p['a'].id}-{p['b'].id}", "body": p["a"].body, "km": round(p["a"].dist(p["b"]), 1), "units": len(u), "hours": sum(y[4] for y in u), "rightAtLeast": float(x[0]),
                        "rightAtMost": float(x[1]), "baseline": float(x[2]), "badlyWrong": float(x[3]), "_u": [(y[0] + y[1]) / 2 for y in u]})
    if not units: return {"units": 0, "pairs": 0, "enoughData": False, "outcome": "INCONCLUSIVE"}
    R = np.array([x[1:5] for x in units], float).mean(0); share = lambda k: float(np.mean([p[k] >= .8 - 1e-9 for p in per]))
    s = {"units": len(units), "pairs": len(per), "hours": sum(x[5] for x in units), "bodies": sorted({x[0] for x in units}), "quadrants": len({((x[6] + 1) % 8) // 2 for x in units}),
         "rightAtLeast": float(R[0]), "rightAtMost": float(R[1]), "range95": boot(per, rng), "baseline": float(R[2]), "badlyWrong": float(R[3]),
         "sharePairsAtLeast80": share("rightAtLeast"), "sharePairsAtMost80": share("rightAtMost")}
    for p in per: p.pop("_u")
    s["enoughData"] = s["units"] >= 40 and len(s["bodies"]) >= 2 and s["quadrants"] >= 3
    return rounded({**s, "outcome": verdict1(s), "perPair": per})           # the marks are judged before rounding


def t2(S, formula, extra=0.0, used=False, cond=None):
    rows = []; dates = set()
    for s in S:
        if not np.isfinite(s.hs).any(): continue
        d, v = borrowed_wind(s, S); far = spread(s.N) + extra
        m = np.isfinite(s.hs) & np.isfinite(d) & np.isfinite(v) & (v >= 8 * MPH) & (v <= 22.5 * MPH) & (s.used == used)
        if cond is not None: m &= cond(s, d, v)
        h = HOURS[m]; h = h[formula(v[h], far[bins(d[h])]) < IN3]
        if len(h) < 50: continue
        lo, up = s.hs[h] - s.step[h] / 2, s.hs[h] + s.step[h] / 2; dates |= set(day(h).tolist()); e = 1e-9
        rows.append({"site": s.id, "body": s.body, "callHours": len(h), "right": float((up <= IN3 + e).mean()), "wrong": float((lo >= IN3 - e).mean()),
                     "badlyWrong": float((lo >= IN6 - e).mean()), "medianWaveM": round(float(np.median(s.hs[h])), 3), "readingStepM": round(float(np.median(s.step[h])), 3)})
    if not rows: return {"sites": 0, "enoughData": False, "outcome": "INCONCLUSIVE"}
    r, w, b = (float(np.mean([x[k] for x in rows])) for k in ("right", "wrong", "badlyWrong")); n = sum(x["callHours"] for x in rows); bodies = sorted({x["body"] for x in rows})
    enough = len(rows) >= 5 and len(bodies) >= 2 and n >= 500 and len(dates) >= 50; share = float(np.mean([x["right"] >= .9 for x in rows])); most = float(np.mean([1 - x["wrong"] >= .9 for x in rows]))
    return rounded({"sites": len(rows), "bodies": bodies, "callHours": n, "dates": len(dates), "rightAtLeast": round(r, 4), "rightAtMost": round(1 - w, 4), "cantTell": round(1 - w - r, 4), "badlyWrong": round(b, 4),
            "shareSitesAtLeast90": round(share, 4), "shareSitesAtMost90": round(most, 4), "enoughData": enough, "perSite": rows,
            "outcome": "INCONCLUSIVE" if not enough else "PASS" if r >= .95 and b <= .005 and share >= .9 else "FAIL" if 1 - w < .95 or b > .005 or most < .9 else "CAN'T TELL"})


def t3(S):
    rows, dead = [], []
    for s in S:
        o = [r for r in S if r is not s and r.body == s.body and s.dist(r) <= 40 and (np.isfinite(r.ws) & np.isfinite(r.wd) & np.isfinite(s.ws) & ~r.used & ~s.used).sum() >= 1000]
        if not o or not np.isfinite(s.ws).any(): continue
        r = max(o, key=lambda r: (r.N.mean(), r.id)); m = np.isfinite(s.ws) & np.isfinite(r.ws) & np.isfinite(r.wd) & (r.ws >= 8 * MPH) & ~s.used & ~r.used; k = bins(r.wd)
        m &= r.N[k] >= 3000; sh, op = m & (spread(s.N)[k] < 500), m & (spread(s.N, f=np.minimum)[k] >= 3000)
        if sh.sum() < 50 or op.sum() < 50: continue
        q = lambda x: float(np.median(s.ws[x] / r.ws[x]))
        if q(op) < .05: dead.append(s.id); continue                       # reads about zero in open wind: a stuck sensor, not shelter
        rows.append({"station": s.id, "reference": r.id, "body": s.body, "shelteredHours": int(sh.sum()), "openHours": int(op.sum()), "ratioSheltered": q(sh), "ratioOpen": q(op), "agrees": q(sh) <= .9 * q(op)})
    if not rows: return {"stations": 0, "stuckSensors": dead, "enoughData": False, "outcome": "INCONCLUSIVE"}
    a = float(np.mean([x["agrees"] for x in rows])); enough = len(rows) >= 10 and len({x["body"] for x in rows}) >= 2
    return rounded({"stations": len(rows), "stuckSensors": dead, "bodies": sorted({x["body"] for x in rows}), "shareAgree": a, "medianShelteredOverOpen": round(float(np.median([x["ratioSheltered"] / x["ratioOpen"] for x in rows])), 3),
            "enoughData": enough, "outcome": "INCONCLUSIVE" if not enough else "PASS" if a >= .8 else "FAIL", "perStation": rows})


def same_site(S):
    """Wind from the site's most open quarter: are its waves in the top third for that 2 mph wind band?"""
    rows = []
    for s in S:
        if not np.isfinite(s.hs).any(): continue
        d, v = borrowed_wind(s, S); m = np.isfinite(s.hs) & np.isfinite(d) & np.isfinite(v) & (v >= 8 * MPH) & (v < 20 * MPH) & ~s.used; h = HOURS[m]
        if len(h) < 200 or s.N.max() < 1.25 * s.N.min(): continue
        r = np.full(len(h), np.nan); band = np.floor(v[h] / MPH / 2).astype(int)
        for b in np.unique(band):
            i = np.where(band == b)[0]
            if len(i) >= 30: x = s.hs[h][i]; o = np.sort(x); r[i] = (np.searchsorted(o, x) + np.searchsorted(o, x, "right") - 1) / 2 / (len(x) - 1)
        c = (s.N[bins(d[h])] >= np.quantile(s.N, .75)) & np.isfinite(r)
        if c.sum() >= 50: rows.append({"site": s.id, "body": s.body, "callHours": int(c.sum()), "right": round(float((r[c] >= 2 / 3).mean()), 4), "badlyWrong": round(float((r[c] < 1 / 3).mean()), 4)})
    return {"sites": len(rows), "right": round(float(np.mean([x["right"] for x in rows])), 4) if rows else None, "badlyWrong": round(float(np.mean([x["badlyWrong"] for x in rows])), 4) if rows else None, "perSite": rows}


def evaluate(S):
    P = pair_rows(S); rng = lambda: np.random.default_rng(SEED); ok = lambda p: ~p["used"] & (p["ratio"] >= 2)

    def flips(p):
        x = p["openIsA"][ok(p)]
        return ok(p) if len(x) and min(x.mean(), 1 - x.mean()) >= .1 else np.zeros(len(p["h"]), bool)
    extra = {"ratio1.25to2": lambda p: ~p["used"] & (p["ratio"] >= 1.25) & (p["ratio"] < 2), "ratio4plus": lambda p: ~p["used"] & (p["ratio"] >= 4), "flippingPairs": flips, "directionDecides": lambda p: ok(p) & p["differs"], "night": lambda p: ok(p) & p["night"],
             "steadyWind": lambda p: ok(p) & p["steady"], "withoutChesapeake": lambda p: ok(p) & (p["a"].body != "Chesapeake Bay"), "shelteredFetchUnder5km": lambda p: ok(p) & (p["lowFetch"] < 5000), "stationYearsSeenBefore": lambda p: p["used"] & (p["ratio"] >= 2)}
    return {"hardestHit": t1(P, ok, rng()), "hardestHitReported": {k: t1(P, f, rng()) for k, f in extra.items()}, "hoursDroppedWindDisagrees": sum(p["disagree"] for p in P), "sameSite": same_site(S),
            "outOfTheWind": t2(S, small_lake), "outOfTheWindReported": {"brainFormula": t2(S, W.cem), "fetchPlus200m": t2(S, small_lake, 200.0), "night": t2(S, small_lake, cond=lambda s, d, v: night(s.lon)),
            "steadyWind": t2(S, small_lake, cond=lambda s, d, v: steady(d, v)), "stationYearsSeenBefore": t2(S, small_lake, used=True)}, "shoreWind": t3(S)}


# ── running ──────────────────────────────────────────────────────────────────────────────────

class SameHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        allowed(newurl, redirected=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def allowed(url, redirected=False):
    """The plan's two hosts; a redirect may also land on another noaa.gov host."""
    u = urllib.parse.urlparse(url); h = u.hostname or ""
    if u.scheme != "https" or not (h in HOSTS or (redirected and h.endswith(".noaa.gov"))): raise PermissionError("host not in the plan: " + url)


def get(url):
    """Bytes, or None for a 404. Any other failure raises after three tries, so an outage never looks like a missing file."""
    allowed(url); err = None
    for k in range(3):
        try:
            with urllib.request.build_opener(SameHosts).open(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=300) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            err = e
        except PermissionError: raise
        except (OSError, EOFError, http.client.HTTPException) as e: err = e
        time.sleep(15 * (k + 1))
    raise RuntimeError(f"{url}: {err}")


def wanted(index, st):
    have = set(re.findall(r'href="(\w{5}h\d{4})\.txt\.gz"', index))
    return [f"{s}h{y}" for s in sorted(st) for y in (BUOY_YEARS if s.isdigit() else FIXED_YEARS) if f"{s}h{y}" in have]


def download(D):
    """Fetch into D (never over an existing file). Returns the manifest; looks at no value."""
    D.mkdir(parents=True, exist_ok=True); man, total, miss = {}, 0, []

    def put(name, url):
        nonlocal total
        p = D / name
        if not p.exists():
            b = get(url); time.sleep(GAP_S)
            if b is None: miss.append(name); return None
            p.with_suffix(p.suffix + ".part").write_bytes(b); os.replace(p.with_suffix(p.suffix + ".part"), p)
        b = p.read_bytes(); total += len(b); man[name] = {"url": url, "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}
        if total > CAP_BYTES: raise RuntimeError("over the plan's download cap")
        return b
    tab, idx = put("station_table.txt", NDBC + "/data/stations/station_table.txt"), put("stdmet_index.html", NDBC + "/data/historical/stdmet/")
    if tab is None or idx is None or put("gshhg-shp-2.3.7.zip", SHORE) is None: raise RuntimeError("a required file is missing: " + ", ".join(miss))
    st = stations(tab.decode("latin1"))
    for n in wanted(idx.decode("latin1"), st): put(n + ".txt.gz", f"{NDBC}/data/historical/stdmet/{n}.txt.gz")
    doc = {"protocol": PROTOCOL, "retrieved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "bytes": total, "missing": miss, "files": man}
    (D / "MANIFEST.json").write_text(json.dumps(doc, indent=1, sort_keys=True))
    return doc


def load(D):
    man = json.loads((D / "MANIFEST.json").read_text()); raw = lambda n: (D / n).read_bytes()
    for n, m in man["files"].items():
        if hashlib.sha256(raw(n)).hexdigest() != m["sha256"]: raise SystemExit("file changed since it was fetched: " + n)
    st = stations(raw("station_table.txt").decode("latin1")); rings = []; z = zipfile.ZipFile(io.BytesIO(raw("gshhg-shp-2.3.7.zip")))
    for n in z.namelist():
        if re.search(r"GSHHS_shp/f/GSHHS_f_L[123]\.shp$", n): rings += shapes(z.read(n), (-91.5, 29.0, -71.0, 46.5))
    if not rings: raise RuntimeError("no shoreline layer found in the zip")
    shore, lib, S, notes = Shore(rings), W.clib(), [], {"offMap": [], "unreadable": [], "movedToWaterM": {}}
    for sid, (lat, lon, body) in sorted(st.items()):
        names = [n for n in man["files"] if n.startswith(sid + "h")]
        if not names: continue
        q = shore.to_water(lat, lon)
        if q is None: notes["offMap"].append(sid); continue
        if q != (lat, lon): notes["movedToWaterM"][sid] = round(1000 * km(lat, lon, *q))
        wd, ws, hs, step = (np.full(NH, np.nan) for _ in range(4))
        for n in names:
            y = int(n[6:10])
            try: a, b, c, g = parse(gzip.decompress(raw(n)).decode("latin1"), y, 1.19 if sid.isdigit() else 1.0)
            except (OSError, EOFError, KeyError, zlib.error) as e: notes["unreadable"].append(f"{n}: {type(e).__name__}"); continue
            for dst, src in ((wd, a), (ws, b), (hs, c), (step, g)): m = np.isfinite(src); dst[m] = src[m]
        S.append(Station(sid, lat, lon, body, shore.effective_fetch(lib, *q), wd, ws, hs, step))
    return S, man, notes


def rehearse(S):
    """Run the whole scoring on the real gaps with random values in place of every reading, so a crash shows before the one counted run. Prints nothing."""
    g = np.random.default_rng(0); R = []
    for s in S:
        z = lambda x, v: np.where(np.isfinite(x), v, np.nan)
        R.append(Station(s.id, s.lat, s.lon, s.body, s.N, z(s.wd, g.uniform(0, 360, NH)), z(s.ws, g.uniform(0, 12, NH)), z(s.hs, np.round(g.uniform(0, 1, NH), 1)), s.step))
    return summary(report(R, {"missing": []}, {}, "", ""))


def report(S, man, notes, sha, msha):
    return {"schema": "wind-real-water-v1", "researchOnly": True, "protocol": PROTOCOL, "planSha256": sha, "manifestSha256": msha, "missingFiles": man["missing"], **notes,
            "stations": [{"id": s.id, "body": s.body, "waveHours": int(np.isfinite(s.hs).sum()), "windHours": int(np.isfinite(s.ws).sum()), "meanFetchM": round(float(s.N.mean())), "minFetchM": round(float(s.N.min())), "maxFetchM": round(float(s.N.max()))} for s in S], **evaluate(S)}


def summary(doc): return {k: doc[k]["outcome"] for k in ("hardestHit", "outOfTheWind", "shoreWind")}


def main():
    import protocol_run_ledger as L
    ap = argparse.ArgumentParser(); ap.add_argument("step", choices=("anchor", "fetch", "score")); ap.add_argument("--plan-sha256", required=True); ap.add_argument("--data"); ap.add_argument("--out"); ap.add_argument("--start-file"); a = ap.parse_args()
    sha = hashlib.sha256(open(PLAN, "rb").read()).hexdigest(); here = Path(__file__).resolve().parent
    if sha != a.plan_sha256: sys.exit("plan sha256 mismatch " + sha)
    led = L.Ledger.for_brain("wind", PROTOCOL, sha, repo=W.ROOT, result_steps=RESULT_STEPS); me = {n: here / n for n in ("wind_real_water.py", "wind_shelter_robustness.py", "wind_pounded_banks.py", "wind_shelter_fetch.c")}
    if a.step == "anchor": print(led.post_anchor_text()); return
    if not a.data: sys.exit("--data is required")
    D = Path(a.data)
    if a.step == "fetch":
        led.begin("fetch", "fetch:all", inputs=me)
        try: doc = download(D)
        except BaseException as e: led.abort_before_result("fetch", "fetch:all", f"download stopped, files kept, may resume: {type(e).__name__}: {e}"[:300]); raise
        led.complete("fetch", "fetch:all", outputs={"manifest": D / "MANIFEST.json"}); print(json.dumps({"files": len(doc["files"]), "bytes": doc["bytes"], "missing": doc["missing"]})); return
    if not a.out or not a.start_file or not Path(a.out).parent.is_dir() or not Path(a.start_file).parent.is_dir(): sys.exit("--out and --start-file need existing folders")
    if os.path.exists(a.out): sys.exit("already scored once: refusing to run again")
    if not any(e["step"] == "fetch" and e["status"] == L.COMPLETED and e["outputs"].get("manifest") == L.sha256_file(D / "MANIFEST.json") for e in led.entries()): sys.exit("no completed fetch with this manifest")
    W.self_check(np.random.default_rng(1)); S, man, notes = load(D); rehearse(S); print("loaded", len(S), "stations; rehearsal on random values ran through", flush=True)
    led.begin("score", "score:all", inputs={**me, "manifest": D / "MANIFEST.json"}); Path(a.start_file).write_text(led.start_text("score", "score:all")); print("post", a.start_file, "on Sector_Ops #51 once; waiting", flush=True)

    def patiently(f, tries):
        for k in range(tries):
            try: return f()
            except L.RepeatDetected: raise
            except L.LedgerRefusal as e: print("waiting:", str(e)[:160], flush=True); time.sleep(10)
        sys.exit("gave up waiting for Sector_Ops #51")
    time.sleep(5); patiently(lambda: led.confirm_started("score", "score:all"), 180)
    doc = report(S, man, notes, sha, L.sha256_file(D / "MANIFEST.json")); Path(a.out).write_text(json.dumps(doc, indent=1)); led.record_outputs("score", "score:all", {"results": Path(a.out)})
    patiently(lambda: led.complete("score", "score:all", result=summary(doc)), 180); Path(a.start_file + ".result").write_text(led.result_text("score", "score:all")); print(json.dumps(summary(doc)))


if __name__ == "__main__":
    main()
