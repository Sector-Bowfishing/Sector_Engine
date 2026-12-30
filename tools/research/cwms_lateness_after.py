#!/usr/bin/env python3
"""CWMS-LATENESS-2026-12-30, after scoring: were entry times rewritten? Exploratory, offline, and it cannot change the registered verdict.

  python3 tools/research/cwms_lateness_after.py --store <folder> --out after-scoring.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cwms_lateness as cl  # noqa: E402


def reentered(before: list, after: list) -> dict:
    """Of the values present in both reads, how many carry a later entry time in the second, and how many of those changed value."""
    a = {t: (v, e) for t, v, e in before if v is not None and e is not None}
    b = {t: (v, e) for t, v, e in after if v is not None and e is not None}
    both = a.keys() & b.keys()
    late = [t for t in both if b[t][1] > a[t][1]]
    return {"shared": len(both), "reentered": len(late), "valueChanged": sum(a[t][0] != b[t][0] for t in late)}


def newest(values: list) -> dict:
    """The newest value's age when it was entered, in hours: how promptly the live read shows it arriving."""
    t, _, e = max((x for x in values if x[1] is not None and x[2] is not None), key=lambda x: x[0])
    return {"stampMs": t, "entryDelayHours": round((e - t) / 3_600_000, 2)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = []
    for r in cl.records():
        past, first, last = (cl._load(a.store, f"{n}-{cl.key(r['series'])}")["data"]["values"] for n in ("past", "live1", f"live{cl.ROUNDS}"))
        rows.append({"lakes": r["lakes"], "daily": r["daily"], "liveRounds1to4": reentered(first, last), "newestLive": newest(last),
                     "agesAt8pmHours": [None if (x := cl.age_at(past, cl.evening_ms(d, r["offset"]))) is None else round(x, 1) for d in cl.evenings()]})
    with open(a.out, "w") as fh:
        json.dump({"id": "CWMS-LATENESS-2026-12-30", "status": "exploratory, after scoring", "records": rows}, fh, indent=1)
        fh.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
