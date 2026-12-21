#!/usr/bin/env python3
"""Outlook wind: tomorrow-night range check and the "could get windy" note (research only, saved W1/W1b files, no network).

Plan: docs/brains/wind/outlook-nights-2026-12-20/PLAN.md.   python3 tools/research/wind_outlook_nights.py RESEARCH_DIR OUT.json
"""
from __future__ import annotations

import datetime as dt, json, os, random, sys
from concurrent.futures import ProcessPoolExecutor

LEADS, EDGES, WINDY, SEED = ("d1", "d3", "d4", "d5", "d6", "d7"), (4, 7, 11, 15, 20), 15.0, 20261220


def band(v): return sum(v > e for e in EDGES)


def nights(series, lon):
    out = {}
    for t, v in series.items():
        s = t + dt.timedelta(hours=lon / 15)
        if s.hour >= 18 or s.hour <= 6: out.setdefault((s - dt.timedelta(hours=12)).date(), {})[t] = v
    return out


def rows(bm, nbm, ob, lon):
    """Per night: band hit for each source, and whether each source and the station had a windy hour."""
    out = []
    for hrs in nights(bm, lon).values():
        o = [ob[t] for t in hrs if t in ob]
        if len(hrs) < 10 or len(o) < 10: continue
        n = {t: nbm.get(t, v) for t, v in hrs.items()}; mean = lambda x: sum(x) / len(x); b = band(mean(o))
        out.append((band(mean(hrs.values())) == b, band(mean(n.values())) == b, max(hrs.values()) >= WINDY, max(n.values()) >= WINDY, max(o) >= WINDY))
    return out


def station(a):
    root, sid, lon = a
    sys.path.insert(0, os.path.join(root, "w1b-app-leads-2026-11-02", "tools")); import w1b
    ob = {t: v[0] for t, v in w1b.w1.obs_hourly(sid).items()}; res = {}
    for lead in LEADS:
        f = (lambda m: {t: v[0] for t, v in w1b.w1.fc_hourly(m, sid).items()}) if lead == "d1" else (lambda m: w1b.fc(m, sid, w1b.BASE_LEADS[lead]))
        res[lead] = rows(f("best_match"), f("ncep_nbm_conus"), ob, lon)
    return sid, res


def count(R):
    """Sums over nights: n, best_match hits, NBM hits, then nights and windy nights for neither / note / NBM only / both."""
    c = [0] * 11
    for h0, h1, b, n, o in R:
        g = 3 + 2 * (b and not n) + 4 * (n and not b) + 6 * (n and b); c[0] += 1; c[1] += h0; c[2] += h1; c[g] += 1; c[g + 1] += o
    return c


def summary(c):
    d = lambda a, b: a / b if b else None
    return {"nights": c[0], "rightRangeToday": d(c[1], c[0]), "rightRangeNbm": d(c[2], c[0]), "gain": d(c[2] - c[1], c[0]), "windyNights": c[4] + c[6] + c[8] + c[10],
            "caughtToday": d(c[6] + c[10], c[4] + c[6] + c[8] + c[10]), "caughtNbm": d(c[8] + c[10], c[4] + c[6] + c[8] + c[10]), "caughtNbmOrNote": d(c[6] + c[8] + c[10], c[4] + c[6] + c[8] + c[10]),
            "noteCatchesOfMissed": d(c[6], c[4] + c[6]), "noteShare": d(c[5], c[0]), "windyWhenNeither": d(c[4], c[3]), "windyWhenNote": d(c[6], c[5]), "windyWhenNbmOnly": d(c[8], c[7]), "windyWhenBoth": d(c[10], c[9])}


def main(root, out):
    if os.path.exists(out): sys.exit("already run: refusing to overwrite " + out)
    sys.path.insert(0, os.path.join(root, "w1b-app-leads-2026-11-02", "tools")); import w1b
    sel, st = w1b.stations()
    with ProcessPoolExecutor(4) as ex: S = dict(ex.map(station, [(root, s, lon) for s, (lon, lat) in sorted(st.items())]))
    ids, rng, res = sorted(S), random.Random(SEED), {}
    for lead in LEADS:
        C = {s: count(S[s][lead]) for s in ids}; tot = [sum(x) for x in zip(*C.values())]; r = summary(tot); boot = []
        for _ in range(1000):
            b = [sum(x) for x in zip(*(C[rng.choice(ids)] for _ in ids))]; boot.append(summary(b))
        q = lambda k: [sorted(x[k] for x in boot)[i] for i in (25, 974)]
        r["range95"] = {k: q(k) for k in ("gain", "noteCatchesOfMissed", "windyWhenNote")}
        r["notePass"] = r["noteCatchesOfMissed"] >= .30 and r["windyWhenNote"] >= 3 * r["windyWhenNeither"] and r["noteShare"] <= .20; res[lead] = r
    a = res["d1"]; doc = {"stations": len(ids), "checkA": "PASS" if a["gain"] >= 0 and a["range95"]["gain"][0] > -.01 else "FAIL", "checkB": "PASS" if all(r["notePass"] for r in res.values()) else "FAIL", "leads": res}
    json.dump(doc, open(out, "w"), indent=1); print(doc["checkA"], doc["checkB"])
    for l, r in res.items(): print(l, {k: round(v, 3) if isinstance(v, float) else v for k, v in r.items() if k != "range95"}, {k: [round(x, 3) for x in v] for k, v in r["range95"].items()})


if __name__ == "__main__":
    main(*sys.argv[1:3])
