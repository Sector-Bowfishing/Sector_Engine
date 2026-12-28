#!/usr/bin/env python3
"""WIND-SH-C3B-2026-12-28: the shadow's skill check with each METAR matched to the analysis's own time (read-only, offline).

Implements docs/brains/wind/pulse-shadow-2026-12-28/PLAN.md. It does not change protocol wind-pulse-shadow-v1 or its verdict.

  python tools/research/wind_shadow_own_time_skill.py --artifacts DIR --store DIR --out results.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
for p in (os.path.join(ROOT, "tools", "ops"), os.path.join(ROOT, "brains", "wind", "runtime"), os.path.join(ROOT, "jobs", "brain_platform")):
    if p not in sys.path:
        sys.path.insert(0, p)
import wind_pulse_shadow as WPS                                                     # noqa: E402

UTC = dt.timezone.utc
START, DAYS, TOLERANCE_S = dt.datetime(2026, 12, 21, 9, tzinfo=UTC), 7, 600


def sealed(arts: list[dict], lake_of: dict) -> dict:
    """{(lakeId, analysis time): sustained mph} from the window's sealed analysis states."""
    out = {}
    for a in arts:
        if not START <= WPS._parse(a["lineage"]["generatedAt"]) < START + dt.timedelta(days=DAYS):
            continue
        for m in WPS.mutations(a):
            st = m.get("value")
            if m["op"] != "SET" or not m["path"].endswith("/states/wind") or not isinstance(st, dict) or st.get("kind") != "analysis":
                continue
            at = (st.get("analysis") or {}).get("analysisTime")
            if st.get("lakeId") in lake_of and at and st.get("sustainedMph") is not None:
                out[(st["lakeId"], WPS._parse(at))] = float(st["sustainedMph"])
    return out


def nearest(reports: list[tuple], t: dt.datetime):
    """Speed (m/s) of the report nearest t within 10 min; a tie takes the earlier report. None when there is none."""
    near = [(abs((q - t).total_seconds()), q, v) for q, v in reports if abs((q - t).total_seconds()) <= TOLERANCE_S]
    return min(near)[2] if near else None


def score(states: dict, reports: dict, stations: dict, lake_of: dict, evidence_mae: float) -> dict:
    errs, by_lake, by_station = [], {}, {}
    for (lid, t), f in sorted(states.items()):
        for sid, s in sorted(stations.items()):
            o = nearest(reports.get(sid, []), t) if s.get("lake") == lake_of[lid] else None
            if o is None:
                continue
            e = f - o * WPS.MPH_PER_MS
            errs.append(e); by_lake.setdefault(lid, []).append(e); by_station.setdefault(sid, []).append(e)

    def m(v):
        return {"pairs": len(v), "maeMph": sum(map(abs, v)) / len(v), "biasMph": sum(v) / len(v)}
    bar = round(evidence_mae * WPS.THRESHOLDS["skillMaeRatioMax"], 3)
    out = {"protocol": "WIND-SH-C3B-2026-12-28", "barMph": bar, "analyses": len(states), "pairs": len(errs)}
    if len(errs) < WPS.THRESHOLDS["skillMinPairs"]:
        return {**out, "outcome": "NOT_EVALUATED"}
    p = m(errs)
    return {**out, **p, "outcome": "PASS" if p["maeMph"] <= bar else "FAIL",
            "perLake": {k: m(v) for k, v in sorted(by_lake.items())}, "perStation": {k: m(v) for k, v in sorted(by_station.items())}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--artifacts", required=True); ap.add_argument("--store", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from sector_wind.brain.lakes import WIND_LAKE_IDS
    from sector_wind.ingest import load_config
    from sector_wind.store import LocalStore
    from sector_wind.validate import parse_iso
    store, reports, d = LocalStore(a.store), {}, START - dt.timedelta(days=1)
    while d <= START + dt.timedelta(days=DAYS + 1):
        for o in (store.get_json(f"metar/{d:%Y%m%d}.json.gz") or {}).get("observations", []):
            if o.get("speedMS") is not None:
                reports.setdefault(o["station"], []).append((parse_iso(o["validTime"]), float(o["speedMS"])))
        d += dt.timedelta(days=1)
    lake_of = {lid: wl for wl, lid in WIND_LAKE_IDS.items()}
    out = score(sealed(WPS.load_artifacts(a.artifacts), lake_of), reports, load_config()["stations"], lake_of,
                WPS._load(WPS.EVIDENCE)["metrics"]["speedMaeMph"])
    out["toolSha256"] = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()
    with open(a.out, "x", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True); fh.write("\n")
    print(json.dumps({k: out.get(k) for k in ("outcome", "pairs", "maeMph", "biasMph", "barMph")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
