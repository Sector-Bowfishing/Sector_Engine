#!/usr/bin/env python3
"""CWMS-LATENESS-2026-12-30: how old is the newest Army Corps dam-release value at 8 PM? (research only; nothing is written to Firebase)

Implements docs/brains/lake/cwms-lateness-2026-12-30/PLAN.md.
  python3 tools/research/cwms_lateness.py fetch --store <folder>                  # network: CWMS timeseries only; resumable
  python3 tools/research/cwms_lateness.py live --store <folder> --round 1..4      # network: one live round
  python3 tools/research/cwms_lateness.py score --store <folder> --out results.json   # offline
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dam_release_retro as drr  # noqa: E402
import lake_gauge_census as lgc  # noqa: E402

UTC = dt.timezone.utc
FIRST, LAST = dt.date(2026, 12, 2), dt.date(2026, 12, 28)
LIVE_H, DAILY_H, EVENINGS, CLASS_PASS = 3.0, 48.0, 0.90, 0.80
SLACK_MS, EARLY_SHARE, NO_ENTRY_SHARE = 5 * 60_000, 0.10, 0.05
MIN_HOURLY, MIN_DAILY, CHECK_MIN, CHECK_PASS = 10, 5, 20, 0.90
ROUNDS, ROUND_GAP_MIN, LIVE_DAYS = 4, 40, 4
RULES = {"hosts": {"cwms-data.usace.army.mil": {"terms": "US Government work"}}, "notBefore": "2026-12-30T00:00:00Z", "notBeforeReason": "plan written 2026-12-30",
         "fetch": {"userAgent": "dam-release-research/1.0 (read-only public data)", "minSecondsBetweenRequestsPerHost": 1.0, "maxRequests": 200,
                   "timeoutSeconds": 90, "neverHosts": ["tva.com", "data.usbr.gov", "api.waterdata.usgs.gov", "api.water.usgs.gov"]}}


def records() -> list[dict]:
    """One row per operator record, with every lake it serves."""
    out: dict[str, dict] = {}
    for t in json.load(open(drr.TARGETS)):
        if t["operatorSeries"]:
            r = out.setdefault(t["operatorSeries"], {"series": t["operatorSeries"], "office": t["office"], "offset": drr.offset_hours(t["lon"]), "lakes": [],
                                                     "daily": "Day" in t["operatorSeries"].split(".")[3]})
            r["lakes"].append(t["lakeId"])
    return list(out.values())


def key(series: str) -> str:
    return hashlib.sha256(series.encode()).hexdigest()[:12]


def to_ms(x) -> int | None:
    """An entry time as epoch milliseconds; the API may send a number or ISO text."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return int(x)
    t = dt.datetime.fromisoformat(str(x).split("[")[0].replace("Z", "+00:00"))
    return int((t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp() * 1000)


def parse(body: bytes) -> dict:
    """{units, values: [[stamp ms, value, entry ms or None]]}. Columns are found by name, never guessed."""
    d = json.loads(body)
    if d.get("next-page"):
        raise RuntimeError("more than one page")
    names = [c["name"] for c in sorted(d.get("value-columns") or [], key=lambda c: c["ordinal"])]
    entry = next((i for i, n in enumerate(names) if "entry" in n.lower()), None)
    return {"units": d["units"], "columns": names,
            "values": [[int(v[0]), v[1], to_ms(v[entry]) if entry is not None and len(v) > entry else None] for v in d["values"]]}


def evening_ms(day: dt.date, off: int) -> int:
    return int((dt.datetime.combine(day, dt.time(20), UTC) - dt.timedelta(hours=off)).timestamp() * 1000)


def evenings() -> list[dt.date]:
    return [FIRST + dt.timedelta(days=i) for i in range((LAST - FIRST).days + 1)]


def age_at(values: list, now: int) -> float | None:
    """Hours since the newest stamp that was both due and entered by `now`."""
    s = [t for t, v, e in values if v is not None and e is not None and t <= now and e <= now]
    return (now - max(s)) / 3_600_000 if s else None


def pct(xs: list, q: float) -> float | None:
    return round(sorted(xs)[max(0, math.ceil(q * len(xs)) - 1)], 2) if xs else None


def score_record(r: dict, values: list, live_ages: list) -> dict:
    lo, hi = evening_ms(FIRST, r["offset"]) - 20 * 3_600_000, evening_ms(LAST, r["offset"])
    w = [x for x in values if x[1] is not None and lo <= x[0] <= hi]
    out = {"lakes": r["lakes"], "series": r["series"], "daily": r["daily"], "values": len(w), "liveAgesHours": live_ages, "scorable": True}
    if not w:
        return {**out, "pass": False, "why": "NO_VALUES"}
    if sum(e is None for *_, e in w) / len(w) > NO_ENTRY_SHARE:
        return {**out, "scorable": False, "pass": None, "why": "NO_ENTRY_TIMES"}
    ages = [age_at(values, evening_ms(d, r["offset"])) for d in evenings()]
    limit = DAILY_H if r["daily"] else LIVE_H
    share = lambda h: sum(a is not None and a <= h for a in ages) / len(ages)
    delays = [(e - t) / 3_600_000 for t, _, e in w if e is not None]
    early = sum(d * 3_600_000 < -SLACK_MS for d in delays) / len(delays)
    out.update(eveningsInTime=sum(a is not None and a <= limit for a in ages), evenings=len(ages), shareInTime=round(share(limit), 4), shareWithin24h=round(share(24), 4),
               medianAgeHours=pct([a for a in ages if a is not None], 0.5), worstAgeHours=pct([a for a in ages if a is not None], 1.0),
               medianDelayHours=round(st.median(delays), 2), p90DelayHours=pct(delays, 0.9), enteredEarlyShare=round(early, 4))
    if early > EARLY_SHARE:
        return {**out, "pass": False, "why": "SCHEDULED"}
    ok = share(limit) >= EVENINGS
    steady = not r["daily"] and len(live_ages) == ROUNDS and all(a is not None and a <= LIVE_H for a in live_ages)
    return {**out, "pass": ok, "why": ("DAY_OLD" if r["daily"] else "LIVE") if ok else "UNCLEAR" if steady else "LATE"}


def verdict(rows: list, minimum: int) -> dict:
    s = [r for r in rows if r["scorable"]]
    k = sum(r["pass"] for r in s)
    return {"verdict": "INSUFFICIENT" if len(s) < minimum else "SUPPORTED" if k / len(s) >= CLASS_PASS else "NOT_SUPPORTED",
            "records": len(rows), "scorable": len(s), "passed": k, "lakesPassed": sum(len(r["lakes"]) for r in s if r["pass"])}


def entry_check(rounds: list[dict]) -> dict:
    """rounds: [{series: {"at": read time ms, "values": [...]}}]. A value first seen in a round must have been entered since the round before."""
    n = good = 0
    for a, b in zip(rounds, rounds[1:]):
        for s in a.keys() & b.keys():
            had = {t for t, v, _ in a[s]["values"] if v is not None}
            if not had:
                continue
            for t, v, e in b[s]["values"]:
                if v is not None and t not in had and t > min(had):
                    n += 1
                    good += e is not None and a[s]["at"] - SLACK_MS <= e <= b[s]["at"] + SLACK_MS
    return {"newValues": n, "enteredBetweenReads": good, "share": round(good / n, 4) if n else None, "pass": n >= CHECK_MIN and good / n >= CHECK_PASS}


# ------------------------------------------------------------------------------------------------------------------ fetch and score
def _read(store: str, prefix: str, begin: dt.datetime, end: dt.datetime) -> int:
    os.makedirs(store, exist_ok=True)
    f, errors, streak = lgc.Fetcher(RULES, transport=drr._transport), [], 0
    for r in records():
        p = os.path.join(store, f"{prefix}-{key(r['series'])}.json.gz")
        if os.path.exists(p):
            continue
        if streak >= drr.MAX_CONSECUTIVE_ERRORS:
            errors.append({"series": r["series"], "error": "not requested: the host kept failing"})
            continue
        try:
            status, body = f.get(drr.CWMS, {"name": r["series"], "office": r["office"], "unit": "EN", "begin": f"{begin:%Y-%m-%dT%H:%M:%SZ}", "end": f"{end:%Y-%m-%dT%H:%M:%SZ}",
                                            "page-size": 50000, "include-entry-date": "true"}, accept=drr.CWMS_ACCEPT)
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            drr._save(p, {"series": r["series"], "url": f.log[-1]["url"], "fetchedAt": f.last_fetched_at.isoformat(), "sha256": lgc.sha256_bytes(body), "data": parse(body)})
            streak = 0
        except Exception as e:  # noqa: BLE001 - recorded, and retried by the next run
            streak += 1
            errors.append({"series": r["series"], "error": str(e)[:300]})
    drr._save(os.path.join(store, f"{prefix}-report.json.gz"), {"robots": f.robots_report(), "requests": f.count, "errors": errors})
    print(json.dumps({"step": prefix, "requests": f.count, "errors": errors[:3], "errorCount": len(errors), "at": dt.datetime.now(UTC).isoformat(timespec="seconds")}))
    return 1 if errors else 0


def _load(store: str, name: str) -> dict | None:
    p = os.path.join(store, name + ".json.gz")
    return json.load(gzip.open(p, "rt")) if os.path.exists(p) else None


def score(store: str) -> dict:
    rounds = []
    for i in range(1, ROUNDS + 1):
        got = {r["series"]: _load(store, f"live{i}-{key(r['series'])}") for r in records()}
        rounds.append({s: {"at": to_ms(x["fetchedAt"]), "values": x["data"]["values"]} for s, x in got.items() if x})
    rows, missing = [], []
    for r in records():
        x = _load(store, f"past-{key(r['series'])}")
        if x is None:
            missing.append(r["series"])
            continue
        assert x["data"]["units"] == "cfs", (r["series"], x["data"]["units"])
        ages = [age_at(q[r["series"]]["values"], q[r["series"]]["at"]) if r["series"] in q else None for q in rounds]
        rows.append(score_record(r, x["data"]["values"], [None if a is None else round(a, 2) for a in ages]))
    if missing:
        raise SystemExit(f"not fetched, so not scored: {missing}")
    chk = entry_check(rounds)
    v = {k: verdict([r for r in rows if r["daily"] is d], m) for k, d, m in (("hourly", False, MIN_HOURLY), ("daily", True, MIN_DAILY))}
    if not chk["pass"]:
        for x in v.values():
            x["verdict"] = "INVALID"
    return {"id": "CWMS-LATENESS-2026-12-30", "entryTimeCheck": chk, **v, "records": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("fetch", "live", "score"))
    ap.add_argument("--store", required=True)
    ap.add_argument("--round", type=int, choices=range(1, ROUNDS + 1))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    now = dt.datetime.now(UTC)
    if a.step == "fetch":
        return _read(a.store, "past", dt.datetime(2026, 11, 28, tzinfo=UTC), dt.datetime(2026, 12, 29, 12, tzinfo=UTC))
    if a.step == "live":
        prev = _load(a.store, f"live{a.round - 1}-report") if a.round > 1 else {}
        if prev is None:
            raise SystemExit("the round before this one has not run")
        if a.round > 1:
            last = max(to_ms(x["fetchedAt"]) for r in records() if (x := _load(a.store, f"live{a.round - 1}-{key(r['series'])}")))
            if now.timestamp() * 1000 - last < ROUND_GAP_MIN * 60_000:
                raise SystemExit(f"rounds must be {ROUND_GAP_MIN} minutes apart")
        return _read(a.store, f"live{a.round}", now - dt.timedelta(days=LIVE_DAYS), now + dt.timedelta(days=1))
    r = score(a.store)
    with open(a.out, "w") as fh:
        json.dump(r, fh, indent=1)
        fh.write("\n")
    print(json.dumps({k: v for k, v in r.items() if k != "records"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
