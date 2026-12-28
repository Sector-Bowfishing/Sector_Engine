#!/usr/bin/env python3
"""WIND-NS2-2026-12-27: do W1's passing lakes still pass on night wind speed in an earlier year? (research only, offline)

Implements docs/brains/wind/night-speed-second-year-2026-12-27/PLAN.md. Reads the saved W-NOW-3 archive, never the network. Valid times 2024-07-01..2025-10-31 only:
later forecast files are skipped by file name and later observations by date, so Wind's sealed window (NBM runs from 2026-10-07) is never opened.

  python3 tools/research/wind_night_speed_second_year.py --archive <w-now-3 folder> --points brains/wind/runtime/points.json --out results.json
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import gzip
import hashlib
import json
import math
import os
import re
from collections import defaultdict

UTC = dt.timezone.utc
START, END = dt.datetime(2024, 7, 1, tzinfo=UTC), dt.datetime(2025, 11, 1, tzinfo=UTC)      # valid times, END exclusive
KT_MPH, MS_MPH = 1.15078, 1 / 0.44704
MAE_MAX, BIAS_MAX = 3.5, 2.0
N_ALL, N_SUB = 200, 100
MARKS = {"P1": 0.90, "P2": 0.85, "P3": 0.85, "P4_gain": 0.15, "P4_share": 0.90, "P5_stations": 100}
LONG, COOL = (12, 18), (11, 12, 1, 2, 3)


def sun_elev(lat: float, lon: float, t: dt.datetime) -> float:
    """Degrees above the horizon (NOAA solar position, the formula W1 used)."""
    jc = (t.timestamp() / 86400 + 2440587.5 - 2451545) / 36525
    l0 = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    m = math.radians(357.52911 + jc * (35999.05029 - 0.0001537 * jc))
    e = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    c = (math.sin(m) * (1.914602 - jc * (0.004817 + 0.000014 * jc)) + math.sin(2 * m) * (0.019993 - 0.000101 * jc) + math.sin(3 * m) * 0.000289)
    om = math.radians(125.04 - 1934.136 * jc)
    lam = math.radians(l0 + c - 0.00569 - 0.00478 * math.sin(om))
    eps = math.radians(23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60 + 0.00256 * math.cos(om))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    y, l2 = math.tan(eps / 2) ** 2, 2 * math.radians(l0)
    eq = 4 * math.degrees(y * math.sin(l2) - 2 * e * math.sin(m) + 4 * e * y * math.sin(m) * math.cos(l2) - 0.5 * y * y * math.sin(2 * l2) - 1.25 * e * e * math.sin(2 * m))
    ha = math.radians(((t.hour * 60 + t.minute + t.second / 60 + eq + 4 * lon) % 1440) / 4 - 180)
    p = math.radians(lat)
    return math.degrees(math.asin(max(-1.0, min(1.0, math.sin(p) * math.sin(dec) + math.cos(p) * math.cos(dec) * math.cos(ha)))))


def load_obs(path: str) -> dict:
    """{top of hour: mph} for one station file: the report nearest the hour, within 10 min; an earlier file row wins a tie."""
    best = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            v = r.get("sknt")
            if v in (None, "", "M"):
                continue
            t = dt.datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
            if not START - dt.timedelta(days=1, hours=1) <= t < END:                          # one extra day for persistence
                continue
            top = (t + dt.timedelta(minutes=30)).replace(minute=0)
            off = abs((t - top).total_seconds())
            if off <= 600 and (top not in best or off < best[top][0]):
                best[top] = (off, float(v) * KT_MPH)
    return {k: v[1] for k, v in best.items()}


def load_rows(archive: str, stations: dict) -> tuple[list, dict]:
    """[(station, lead, valid, forecast, observed, persistence or None)] for night hours in the window."""
    obs = {s: load_obs(os.path.join(archive, "cache", "metar", f"{s}.csv")) for s in stations}
    rows, count, night = [], defaultdict(int), {}
    for f in sorted(glob.glob(os.path.join(archive, "cache", "armA", "nbm", "*.json.gz"))):
        init = dt.datetime.strptime(re.match(r"(\d{10})\.json\.gz$", os.path.basename(f)).group(1), "%Y%m%d%H").replace(tzinfo=UTC)
        if not START <= init < END:
            count["filesOutsideWindow"] += 1
            continue
        count["files"] += 1
        with gzip.open(f, "rt") as fh:
            doc = json.load(fh)
        for step in doc["steps"]:
            valid = dt.datetime.strptime(step["valid"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            if valid != init + dt.timedelta(hours=step["lead"]):
                raise ValueError(f"{f}: valid time does not match run + lead")
            if valid >= END:
                continue
            for sid, x in step["st"].items():
                if sid not in stations:
                    continue
                k = (sid, valid)
                if k not in night:
                    night[k] = sun_elev(*stations[sid], valid) < -0.833
                if not night[k]:
                    continue
                o = obs[sid].get(valid)
                if o is None or x.get("nbmS") is None:
                    count["nightNoPair"] += 1
                    continue
                rows.append((sid, step["lead"], valid, x["nbmS"] * MS_MPH, o, obs[sid].get(valid - dt.timedelta(days=1))))
    return rows, dict(count)


def err(rows) -> dict:
    n = len(rows)
    return {"n": n, "mae": sum(abs(r[3] - r[4]) for r in rows) / n if n else None, "bias": sum(r[3] - r[4] for r in rows) / n if n else None}


def cut(by: dict, keep, need: int) -> dict:
    per = {}
    for s, rs in by.items():
        e = err([r for r in rs if keep(r)])
        e["status"] = "INSUFFICIENT" if e["n"] < need else ("PASS" if e["mae"] <= MAE_MAX and abs(e["bias"]) <= BIAS_MAX else "FAIL")
        per[s] = e
    suff = [e for e in per.values() if e["status"] != "INSUFFICIENT"]
    ok = sum(e["status"] == "PASS" for e in suff)
    return {"stations": len(suff), "passed": ok, "share": ok / len(suff) if suff else None, "per": per}


def score(rows, stations, lakes) -> dict:
    by = {s: [] for s in stations}
    for r in rows:
        by[r[0]].append(r)
    c = {"P1": cut(by, lambda r: True, N_ALL), "P2": cut(by, lambda r: r[1] in LONG, N_SUB), "P3": cut(by, lambda r: r[2].month in COOL, N_SUB)}
    pr = [r for r in rows if r[5] is not None]
    fc, pe = sum(abs(r[3] - r[4]) for r in pr), sum(abs(r[5] - r[4]) for r in pr)
    better = tested = 0
    for s, rs in by.items():
        q = [r for r in rs if r[5] is not None]
        if len(q) >= N_ALL:
            tested += 1
            better += sum(abs(r[3] - r[4]) for r in q) < sum(abs(r[5] - r[4]) for r in q)
    gain, share = (1 - fc / pe if pe else None), (better / tested if tested else None)
    checks = {k: bool(c[k]["share"] is not None and c[k]["share"] >= MARKS[k]) for k in ("P1", "P2", "P3")}
    checks["P4"] = bool(gain is not None and share is not None and gain >= MARKS["P4_gain"] and share >= MARKS["P4_share"])
    checks["P5"] = all(c[k]["stations"] >= MARKS["P5_stations"] for k in ("P1", "P2", "P3"))
    good = {s for s in stations if all(c[k]["per"][s]["status"] == "PASS" for k in ("P1", "P2", "P3"))}
    n = len(rows)
    ev, fl = [r for r in rows if r[4] >= 15], [r for r in rows if r[3] >= 15]
    lo = [r for r in rows if r[3] < 10]
    hit = sum(r[3] >= 15 for r in ev)
    return {
        "outcome": "INCONCLUSIVE" if not checks["P5"] else ("PASS" if all(checks.values()) else "FAIL"), "checks": checks,
        "cuts": {k: {x: v[x] for x in ("stations", "passed", "share")} for k, v in c.items()},
        "persistence": {"n": len(pr), "forecastMae": fc / len(pr) if pr else None, "persistenceMae": pe / len(pr) if pr else None, "gain": gain,
                        "stationsTested": tested, "stationsBetter": better, "shareBetter": share},
        "pooled": err(rows), "byLead": {str(k): err([r for r in rows if r[1] == k]) for k in (1, 3, 6, 12, 18)},
        "coolSeason": err([r for r in rows if r[2].month in COOL]),
        "within3mph": sum(abs(r[3] - r[4]) <= 3 for r in rows) / n if n else None, "within5mph": sum(abs(r[3] - r[4]) <= 5 for r in rows) / n if n else None,
        "windyWhenForecastUnder10": {"n": len(lo), "share": sum(r[4] >= 15 for r in lo) / len(lo) if lo else None},
        "event15": {"observedHours": len(ev), "caught": hit / len(ev) if ev else None, "falseAlarms": 1 - hit / len(fl) if fl else None},
        "showList": sorted(k for k, s in lakes.items() if s in good), "notShown": sorted(k for k, s in lakes.items() if s not in good),
        "perStation": {s: {k: c[k]["per"][s] for k in ("P1", "P2", "P3")} for s in sorted(stations)}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archive", required=True)
    ap.add_argument("--points", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if os.path.exists(a.out):
        ap.error(f"{a.out} exists: this plan is scored once")
    pts = json.load(open(a.points))["points"]
    with open(os.path.join(a.archive, "out", "stations.csv"), newline="") as fh:
        stations = {r["station"]: (float(r["lat"]), float(r["lon"])) for r in csv.DictReader(fh)}
    lakes = {k: v["station"] for k, v in pts.items()}
    if set(lakes.values()) != set(stations):
        ap.error("points.json and stations.csv name different stations")
    rows, count = load_rows(a.archive, stations)
    res = {"protocol": "WIND-NS2-2026-12-27", "toolSha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(), "marks": MARKS, "lakes": len(lakes),
           "counts": count, **score(rows, stations, lakes)}
    with open(a.out, "x") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps({k: v for k, v in res.items() if k not in ("perStation", "showList")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
