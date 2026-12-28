#!/usr/bin/env python3
"""DAM-RELEASE-RETRO-2026-12-28: can permitted sources tell Lake what a dam is releasing? (research only; nothing is written to Firebase)

Implements docs/brains/lake/dam-release-retro-2026-12-28/PLAN.md.
  python3 tools/research/dam_release_retro.py fetch --store <folder>              # network: USGS WaterServices and CWMS timeseries only; resumable
  python3 tools/research/dam_release_retro.py score --store <folder> --out results.json   # offline
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import hashlib
import json
import os
import statistics as st
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lake_gauge_census as lgc  # noqa: E402

UTC = dt.timezone.utc
HERE = os.path.join(lgc.REPO, "docs", "brains", "lake", "dam-release-retro-2026-12-28")
TARGETS = os.path.join(HERE, "targets.json")
Y1, Y2 = (dt.date(2024, 12, 1), dt.date(2025, 11, 30)), (dt.date(2025, 12, 1), dt.date(2026, 11, 30))
SEEN = (dt.date(2026, 10, 25), dt.date(2026, 11, 1))
REL, ABS_CFS, HIT, RATIO = 0.25, 50.0, 0.80, (0.85, 1.15)
MIN_Y2, MIN_Y1_DAILY, MIN_HOURS = 200, 100, 18
MIN_ALL, MIN_NEAR, NEAR_KM, CLASS_PASS = 10, 8, 5.0, 0.80
NIGHT_PASS, RECORD_PASS = 0.90, 0.90
CWMS, IV, DV = ("https://cwms-data.usace.army.mil/cwms-data/timeseries", "https://waterservices.usgs.gov/nwis/iv/",
                "https://waterservices.usgs.gov/nwis/dv/")
CWMS_ACCEPT = "application/json;version=2"                                     # CWMS answers 406 without a version it knows
IV_ARCHIVE, IV_RECENT_DAYS = "https://nwis.waterservices.usgs.gov/nwis/iv/", 115   # WaterServices redirects older instantaneous values here
MAX_CONSECUTIVE_ERRORS = 4
RULES = {"hosts": {"waterservices.usgs.gov": {"terms": "US Government public domain"},
                   "nwis.waterservices.usgs.gov": {"terms": "US Government public domain (WaterServices archive host)"},
                   "cwms-data.usace.army.mil": {"terms": "US Government work"}},
         "notBefore": "2026-12-28T00:00:00Z", "notBeforeReason": "plan written 2026-12-28",
         "fetch": {"userAgent": "dam-release-research/1.0 (read-only public data)", "minSecondsBetweenRequestsPerHost": 1.0, "maxRequests": 600,
                   "timeoutSeconds": 90, "neverHosts": ["tva.com", "data.usbr.gov", "api.waterdata.usgs.gov", "api.water.usgs.gov"]}}


def _transport(url: str, headers: dict):
    """The census transport, asking for gzip (answers are large). Redirects are never followed."""
    req = urllib.request.Request(url, headers={**headers, "Accept-Encoding": "gzip"}, method="GET")
    try:
        with urllib.request.build_opener(lgc._NoRedirect).open(req, timeout=RULES["fetch"]["timeoutSeconds"]) as r:
            b = r.read()
            return r.status, gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""


# ------------------------------------------------------------------------------------------------------------------ pure helpers
def offset_hours(lon: float) -> int:
    return round(lon / 15)


def hit(g: float, o: float) -> bool:
    return abs(g - o) <= max(REL * abs(o), ABS_CFS)


def in_year(d: dt.date, y) -> bool:
    return y[0] <= d <= y[1]


def seen(d: dt.date) -> bool:
    return SEEN[0] <= d <= SEEN[1]


def usable(qualifiers) -> bool:
    """USGS marks a non-reading with a code of its own (Ice, Eqp, Mnt, ...) next to P or A: only P, A, e, < and > carry a number."""
    return all(q in ("P", "A", "A:e", "P:e", "e", "<", ">", "[91]", "[92]", "[93]") for q in qualifiers)


def parse_usgs(body: bytes) -> dict:
    """site -> [(iso time, cfs)]. A site with more than one 00060 series keeps the one with the most values (never merged)."""
    out: dict[str, list] = {}
    for ts in json.loads(body)["value"]["timeSeries"]:
        site = ts["sourceInfo"]["siteCode"][0]["value"]
        nd = float(ts["variable"].get("noDataValue", -999999))
        for block in ts["values"]:
            v = [(x["dateTime"], float(x["value"])) for x in block["value"] if float(x["value"]) != nd and usable(x.get("qualifiers", []))]
            if len(v) > len(out.get(site, [])):
                out[site] = v
    return out


def operator_daily(series: str, values: list, off: int) -> tuple[dict, bool]:
    """({date: cfs}, is the series itself daily). `values`: [[ms, cfs, quality], ...] as CWMS returns them."""
    part = series.split(".")
    daily, ave = "Day" in part[3], part[2] == "Ave"
    if daily:
        out = {}
        for ms, v, *_ in values:
            if v is not None:
                out[(dt.datetime.fromtimestamp(ms / 1000, UTC) + dt.timedelta(hours=off)).date()] = float(v)
        return out, True
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for ms, v, *_ in values:
        if v is None:
            continue
        t = dt.datetime.fromtimestamp(ms / 1000, UTC) + dt.timedelta(hours=off)
        if ave:
            t -= dt.timedelta(seconds=1)
        by[t.date()][t.hour].append(float(v))
    return {d: st.fmean(st.fmean(x) for x in h.values()) for d, h in by.items() if len(h) >= MIN_HOURS}, False


def score_pair(gauge: dict, op: dict, daily: bool) -> dict:
    def rows(year, lag):
        return [(gauge[d], op[d + dt.timedelta(days=lag)]) for d in sorted(gauge)
                if in_year(d, year) and not seen(d) and (d + dt.timedelta(days=lag)) in op]

    def rate(r):
        return sum(hit(g, o) for g, o in r) / len(r) if r else 0.0
    lag, y1 = 0, rows(Y1, 0)
    if daily:
        lag = max((0, -1, 1), key=lambda k: rate(rows(Y1, k)))                 # ties keep 0
        y1 = rows(Y1, lag)
    r = rows(Y2, lag)
    out = {"daysYear1": len(y1), "daysYear2": len(r), "lagDays": lag, "scorable": len(r) >= MIN_Y2 and (not daily or len(y1) >= MIN_Y1_DAILY)}
    if not r:
        return out
    ratios = [g / o for g, o in r if o >= 50]
    base = st.median(o for _, o in y1) if y1 else None
    out.update(hitRate=round(rate(r), 4), hitRateYear1=round(rate(y1), 4), medianRatio=round(st.median(ratios), 3) if ratios else None,
               constantHitRate=round(sum(hit(base, o) for _, o in r) / len(r), 4) if base is not None else None,
               within1pct=round(sum(abs(g - o) <= 0.01 * abs(o) for g, o in r) / len(r), 4), medianOperatorCfs=round(st.median(o for _, o in r), 1))
    out["sameNumbers"] = out["within1pct"] >= 0.90
    out["pass"] = bool(out["scorable"] and rate(r) >= HIT and ratios and RATIO[0] <= st.median(ratios) <= RATIO[1]
                       and base is not None and out["hitRate"] > out["constantHitRate"]) if out["scorable"] else None
    return out


def verdict(pairs: list[dict]) -> dict:
    s = [p for p in pairs if p.get("scorable")]
    near = [p for p in s if p["gaugeKm"] <= NEAR_KM]
    n, k, nn, nk = len(s), sum(p["pass"] for p in s), len(near), sum(p["pass"] for p in near)
    if n >= MIN_ALL and k / n >= CLASS_PASS:
        v = "SUPPORTED"
    elif nn >= MIN_NEAR and nk / nn >= CLASS_PASS:
        v = "SUPPORTED_NEAR_DAM_ONLY"
    elif n < MIN_ALL and nn < MIN_NEAR:
        v = "INSUFFICIENT"
    else:
        v = "NOT_SUPPORTED"
    return {"verdict": v, "scorable": n, "passed": k, "scorableNear": nn, "passedNear": nk}


def night(values: list, day: dt.date, off: int) -> dict | None:
    """One sampled night for one gauge. `values`: [(utc datetime, cfs)] sorted. None when the night is not usable."""
    at = lambda h: dt.datetime.combine(day, dt.time(), UTC) + dt.timedelta(hours=h - off)
    before = [(t, v) for t, v in values if at(18) <= t <= at(20)]
    dark = [v for t, v in values if at(21) <= t <= at(27)]
    if not before or len(dark) < 3:
        return None
    e, m = before[-1][1], st.fmean(dark)
    lo, hi = min(dark), max(dark)
    jump = (hi >= 2 * e and hi - e > 200) or (lo <= e / 2 and e - lo > 200)
    return {"evening": e, "mean": round(m, 2), "holds": hit(e, m), "jump": bool(jump)}


def iv_url(first: dt.date, today: dt.date) -> str:
    return IV if (today - first).days <= IV_RECENT_DAYS else IV_ARCHIVE


def sample_days():
    y, m = 2024, 12
    for _ in range(24):
        yield [dt.date(y, m, d) for d in range(8, 15)]
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


# ------------------------------------------------------------------------------------------------------------------ fetch and score
def _save(path, obj):
    with gzip.open(path + ".tmp", "wt") as fh:
        json.dump(obj, fh)
    os.replace(path + ".tmp", path)


def fetch(store: str) -> int:
    os.makedirs(store, exist_ok=True)
    T = json.load(open(TARGETS))
    f = lgc.Fetcher(RULES, transport=_transport)
    off = {t["gauge"]: offset_hours(t["lon"]) for t in T if t["gauge"]}
    sites, errors, streak = sorted(off), [], collections.Counter()

    def once(name, url, params, reduce, accept=None):
        host = url.split("/")[2]
        p = os.path.join(store, name + ".json.gz")
        if os.path.exists(p):
            return
        if streak[host] >= MAX_CONSECUTIVE_ERRORS:                               # a host that keeps failing is left alone until the next run
            errors.append({"name": name, "error": f"not requested: {host} failed {MAX_CONSECUTIVE_ERRORS} times in a row"})
            return
        try:
            status, body = f.get(url, params, accept=accept)
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            _save(p, {"url": f.log[-1]["url"], "fetchedAt": f.last_fetched_at.isoformat(timespec="seconds"), "sha256": lgc.sha256_bytes(body),
                      "bytes": len(body), "data": reduce(body)})
            streak[host] = 0
        except Exception as e:  # noqa: BLE001 - recorded, and retried by the next fetch
            streak[host] += 1
            errors.append({"name": name, "error": str(e)[:300]})
            print("ERROR", name, str(e)[:200], file=sys.stderr)

    pairs = sorted({t["gauge"] for t in T if t["gauge"] and t["operatorSeries"]})
    once("dv-pairs", DV, {"format": "json", "sites": ",".join(pairs), "startDT": str(Y1[0]), "endDT": str(Y2[1]), "parameterCd": "00060", "statCd": "00003",
                          "siteStatus": "all"}, parse_usgs)

    def cwms(body):
        d = json.loads(body)
        if d.get("next-page"):
            raise RuntimeError("more than one page")
        return {"units": d["units"], "values": [v[:2] for v in d["values"]]}
    for t in {t["operatorSeries"]: t for t in T if t["operatorSeries"]}.values():
        years = [(Y1[0], Y1[1]), (Y2[0], Y2[1])]
        for i, (a, b) in enumerate(years, 1):
            once(f"cwms-y{i}-" + hashlib.sha256(t["operatorSeries"].encode()).hexdigest()[:12], CWMS,
                 {"name": t["operatorSeries"], "office": t["office"], "unit": "EN", "begin": f"{a}T00:00:00Z", "end": f"{b + dt.timedelta(days=2)}T00:00:00Z",
                  "page-size": 50000}, cwms, CWMS_ACCEPT)
    for days in sample_days():
        for c in range(0, len(sites), 50):
            chunk = sites[c:c + 50]

            def nights(body, days=days, chunk=chunk):
                got = parse_usgs(body)
                out = {}
                for s in chunk:
                    v = sorted((dt.datetime.fromisoformat(a).astimezone(UTC), b) for a, b in got.get(s, []))
                    out[s] = {str(d): night(v, d, off[s]) for d in days}
                return out
            once(f"iv-{days[0]:%Y%m}-{c:03d}", iv_url(days[0], dt.datetime.now(UTC).date()), {"format": "json", "sites": ",".join(chunk), "startDT": f"{days[0]}T00:00Z",
                                                    "endDT": f"{days[-1] + dt.timedelta(days=2)}T00:00Z", "parameterCd": "00060", "siteStatus": "all"}, nights)
    _save(os.path.join(store, "fetch-report.json.gz"), {"robots": f.robots_report(), "requests": f.count, "errors": errors})
    print(json.dumps({"requests": f.count, "errors": len(errors), "robots": {h: r["state"] for h, r in f.robots_report().items()}}))
    return 1 if errors else 0


def score(store: str) -> dict:
    load = lambda n: json.load(gzip.open(os.path.join(store, n + ".json.gz"), "rt"))["data"]
    T = json.load(open(TARGETS))
    dv = {s: {dt.date.fromisoformat(t[:10]): v for t, v in vals} for s, vals in load("dv-pairs").items()}
    pairs, records = [], []
    for t in T:
        s = t["operatorSeries"]
        if not s:
            continue
        key, vals, unit = hashlib.sha256(s.encode()).hexdigest()[:12], {}, None
        missing = []
        for i in (1, 2):
            try:
                d = load(f"cwms-y{i}-{key}")
                unit = d["units"]
                assert unit == "cfs", f"{s}: {unit}"
                vals.update({v[0]: v[1] for v in d["values"]})
            except FileNotFoundError:
                missing.append(i)
        op, daily = operator_daily(s, sorted([k, v] for k, v in vals.items()), offset_hours(t["lon"]))
        n2 = sum(in_year(d, Y2) for d in op)
        records.append({"lakeId": t["lakeId"], "series": s, "daysYear2": n2, "share": round(n2 / 365, 4), "pass": n2 / 365 >= RECORD_PASS, "notFetchedYears": missing})
        if t["gauge"]:
            pairs.append({"lakeId": t["lakeId"], "series": s, "gauge": t["gauge"], "gaugeKm": t["gaugeKm"], **score_pair(dv.get(t["gauge"], {}), op, daily)})
    nights = collections.defaultdict(dict)
    for days in sample_days():
        for c in range(0, 1000, 50):
            if os.path.exists(os.path.join(store, f"iv-{days[0]:%Y%m}-{c:03d}.json.gz")):
                for s, v in load(f"iv-{days[0]:%Y%m}-{c:03d}").items():
                    nights[s].update(v)
    gauges = {}
    for s, v in nights.items():
        y = [[v[d] for d in v if in_year(dt.date.fromisoformat(d), q)] for q in (Y1, Y2)]
        ok = [x for z in y for x in z if x]
        gauges[s] = {"nights": [len(z) for z in y], "usable": [round(sum(bool(x) for x in z) / 84, 4) for z in y],
                     "holds": round(sum(x["holds"] for x in ok) / len(ok), 4) if ok else None, "jumps": round(sum(x["jump"] for x in ok) / len(ok), 4) if ok else None}
        gauges[s]["pass"] = min(gauges[s]["usable"]) >= NIGHT_PASS
    G = [t for t in T if t["gauge"]]
    lakes_ok = [t for t in G if gauges.get(t["gauge"], {}).get("pass")]
    every = [x for v in nights.values() for x in v.values() if x]
    return {"id": "DAM-RELEASE-RETRO-2026-12-28",
            "A": {**verdict(pairs), "withoutSameNumbers": verdict([p for p in pairs if not p.get("sameNumbers")]), "pairs": pairs},
            "B": {"gauges": len(gauges), "gaugesPassed": sum(g["pass"] for g in gauges.values()), "lakes": len(G), "lakesPassed": len(lakes_ok),
                  "lakesPassedWithin5km": sum(t["gaugeKm"] <= NEAR_KM for t in lakes_ok), "lakesWithin5km": sum(t["gaugeKm"] <= NEAR_KM for t in G)},
            "C": {"series": len(records), "passed": sum(r["pass"] for r in records), "records": records},
            "D": {"usableNights": len(every), "holds": round(sum(x["holds"] for x in every) / len(every), 4) if every else None,
                  "jumps": round(sum(x["jump"] for x in every) / len(every), 4) if every else None,
                  "gaugesWithJumpsOver10pct": sum((g["jumps"] or 0) > 0.10 for g in gauges.values())},
            "gauges": gauges}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("fetch", "score"))
    ap.add_argument("--store", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.step == "fetch":
        return fetch(a.store)
    r = score(a.store)
    with open(a.out, "w") as fh:
        json.dump(r, fh, indent=1)
        fh.write("\n")
    print(json.dumps({k: {x: y for x, y in v.items() if x not in ("pairs", "records")} for k, v in r.items() if isinstance(v, dict) and k != "gauges"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
