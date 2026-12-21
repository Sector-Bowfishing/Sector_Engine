#!/usr/bin/env python3
"""Build the DRAFT Lake Brain batch 3 table: lakes that passed the 2026-12-19 Mac mini re-check.

    python3 jobs/lake-brain/bindings/build_batch3_table.py [--check]

Writes (deterministically; no network): jobs/lake-brain/data/proposed/bindings.batch3.draft.v1.json, one MACHINE_VERIFIED record per
passing lake in the record shape of bindings.batch2.v1.json, with the check evidence in verification.batch3Check.

DRAFT: scripts/generate-lake-bindings.py does not read data/proposed/, there is no accepted_batch3.json, and nothing here is REVIEWED.
Source: jobs/lake-brain/data/batch3/checks_2026-12-19.csv (21 lakes, PASS / PASS_DRAWDOWN / HOLD). HOLD lakes get no record.
Same method and research inputs as build_batch2_table.py; lakes without an October research row get one from SERIES below.
`awaitingOwner`: Michael has not yet said whether the lake may be in batch 3. He said yes to all eight on 2026-12-21 (Sector_Ops #51
comment 7904478184), so every row is now False. That puts a lake in the batch; it accepts none of them.
`ownerAccepted`: a flag Michael accepted for that lake in the same comment (the 15 ft `series` flag, Folsom and Oroville). The rule keeps its FLAG.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_bindings_table as B  # noqa: E402

OUT = os.path.join(B.OUT_DIR, "proposed", "bindings.batch3.draft.v1.json")
CHECKS = os.path.join(B.OUT_DIR, "batch3", "checks_2026-12-19.csv")
SOURCE = "2026-12-19 batch 3 re-check (Sector_Ops #51 comment 7866415789)"
APPROVAL = "sector-ops-51-7787510262 (drafts only)"
FLAG_APPROVAL = "sector-ops-51-7904478184 (flag accepted; the lake is not)"
RULES = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "b", "c", "d", "series", "h", "offset", "R7conv", "D1", "D2"]


def _usgs(site: str, param: str, years: int, first: int) -> dict:
    return {"live": {"provider": "usgs", "station": site, "series": param, "cadenceMin": 60, "lagMin": 60, "note": f"USGS {site} {param}"},
            "history": {"kind": "usgsDaily", "site": site, "param": param, "stat": "dv", "offsetFt": 0.0}, "years": years, "firstYear": first}


# Lakes with no usable October research row: the series that was checked.
SERIES = {
    "Belton Lake|TX": _usgs("08102000", "62614", 25, 2001),
    "Lewisville Lake|TX": _usgs("08052800", "62614", 27, 1998),
    "Lavon Lake|TX": _usgs("08060500", "62614", 25, 2001),
    "Ray Hubbard Lake|TX": _usgs("08061550", "62614", 24, 2001),
    "Lake Somerville|TX": _usgs("08109900", "62614", 24, 2001),
    "Great Salt Lake|UT": _usgs("10010000", "62614", 36, 1990),
    "Upper Klamath Lake|OR": _usgs("11507001", "62615", 9, 2017),
    "Lake Lillinonah|CT": {
        "live": {"provider": "nwps", "station": "LLIC3", "series": "HPIRZ", "cadenceMin": 1440, "lagMin": 120,
                 "note": "NWS NWPS gauge LLIC3 observed HPIRZ (one reading a day)"},
        "history": {"kind": "hadsDaily", "lid": "LLIC3", "pe": "HP", "offsetFt": 0.0}, "years": 9, "firstYear": 2011},
}

# Directory rows (LakeDirectory, 2026-12-16 snapshot) of lakes added after the October research directory. They have no NID, plan or context research.
DIRECTORY = {k: {"state": "TX", "lat": a, "lon": b, "fullPoolFt": f} for k, a, b, f in (
    ("Belton Lake|TX", 31.11, -97.47, 594.0), ("Lewisville Lake|TX", 33.07, -96.96, 522.0), ("Lavon Lake|TX", 33.04, -96.47, 492.0),
    ("Ray Hubbard Lake|TX", 32.8, -96.5, 435.5), ("Lake Somerville|TX", 30.33, -96.53, 238.0))}

# Corrections to the record build_record gives from the October rows.
DARLING = "LakeDarling_Dam.Elev.Inst.~15Minutes.0.best-NGVD29"
FOLSOM = "Folsom Lake.Elev.Inst.{}.0.Rev-USBR-Combined"
FIXES = {
    "Lake Darling|ND": {
        "dropLive": ("nwps", "DARN8"), "history": [{"kind": "cwmsDaily", "office": "MVP", "series": DARLING}], "years": 8, "firstYear": 2018,
        "note": f"NWS DARN8 fallback dropped (+1.06 ft, another datum); history was USGS 05115500, which stopped in 2022, now the live dam series [{SOURCE}]"},
    # firstYear 2013 is the first year of record, as in the October rows; the 12 complete years are 2014-2025 (2013 has 323 days, under 329).
    "Folsom|CA": {
        "liveSeries": FOLSOM.format("1Hour"), "history": [{"kind": "cwmsDaily", "office": "SPK", "series": FOLSOM.format("~1Day")}], "years": 12, "firstYear": 2013,
        "note": f"live and history are the public Rev-USBR-Combined series that were checked; the October row's live series is labelled confidential by its owner and is not used [{SOURCE}]"},
    "Tygart Lake|WV": {"years": 7, "firstYear": 2019, "note": f"7 complete years (2018 has 324 days, under 329); the October row said 8 [{SOURCE}]"},
}

# Corps lakes whose October row reads Access2Water. The check read the same series from CWMS and never contacted Access2Water, so the record
# reads CWMS and carries no a2w source. Values are the CWMS office, as in each lake's checked history. Lucky Peak's differs from its a2w district.
CWMS_CHECKED = {"Isabella|CA": "SPK", "Lucky Peak Lake|ID": "NWDP", "Tygart Lake|WV": "LRP", "Lake Darling|ND": "MVP"}


def use_checked_series(rec: dict, series: str) -> None:
    """Read `series` live, and drop every October reading of the series it replaces. R1-R5 stay: they describe the gauge location, which is the same."""
    assert len(rec["live"]) == 1 and rec["provider"] == "cwms", rec["lakeId"]
    rec["live"][0]["series"] = rec["series"] = series
    v = rec["verification"]
    v.update(researchStatus="BATCH3_CHECK", wave="batch3", checksPassed=[c for c in v["checksPassed"] if c in ("R1", "R2", "R3", "R4", "R5")],
             probedAt="2026-12-19", probe=None, deltaFullPoolFt=None)


def read_from_cwms(rec: dict) -> None:
    """Replace the a2w live source of a CWMS_CHECKED lake with the CWMS series that was checked. Other lakes are untouched."""
    office = CWMS_CHECKED.get(rec["lakeId"])
    if not office:
        return
    old, rest = rec["live"][0], rec["live"][1:]
    assert old["provider"] == "a2w" and all(r["provider"] != "a2w" for r in rest), rec["lakeId"]
    daily = old["cadenceMin"] >= 1440
    rec["live"] = [{**old, "provider": "cwms", "station": office, "lagMin": 1440 if daily else 120,
                    "note": f"USACE CWMS {office} (unit=EN); was Access2Water {old['station']}, which the check did not read [{SOURCE}]"}] + rest
    rec.update(provider="cwms", station=office)


def synthetic(inp: B.Inputs, lake: str) -> dict:
    """A MACHINE_VERIFIED record for a lake the October builder cannot express; dam, plan and context from the same research inputs."""
    s, d = SERIES[lake], inp.directory.get(lake) or DIRECTORY[lake]
    live = {"provider": s["live"]["provider"], "capability": "DIRECT_LAKE_GAUGE", **{k: s["live"][k] for k in ("station", "series", "cadenceMin", "lagMin")},
            "datumOffsetFt": 0.0, "note": f"{s['live']['note']} [{SOURCE}]"}
    tz, rule = B.timezone_for(d["state"], d["lat"], d["lon"])
    row = {"lake_id": lake, "station": live["station"], "nid_id": ""}
    return {
        "lakeId": lake, "status": B.STATUS, "capability": "DIRECT_LAKE_GAUGE", "provider": live["provider"], "researchProvider": live["provider"],
        "station": live["station"], "series": live["series"], "live": [live], "history": [s["history"]], "historyCompleteYears": s["years"],
        "historyClass": "SUFFICIENT" if s["years"] >= 5 else "LIMITED", "historyFirstYear": s["firstYear"], "historyBasis": "batch3", "historyNotes": [],
        "plan": B.build_plan(inp, lake, row), "timeZone": tz, "timeZoneRule": rule, "dam": B.build_facts(inp, lake, row), "context": B.build_context(inp, lake),
        "verification": {"criteriaVersion": B.CRITERIA_VERSION, "researchStatus": "BATCH3_CHECK", "wave": "batch3", "checksPassed": [], "corroboratedBy": None,
                         "probedAt": "2026-12-19", "probe": None, "directoryFullPoolFt": B.num(d.get("fullPoolFt")), "deltaFullPoolFt": None,
                         "coordinateFlag": inp.geom.get(lake, {}).get("point_flag") or "no polygon"},
    }


def load_checks() -> dict[str, dict]:
    rows = {}
    for r in csv.DictReader(open(CHECKS, newline="")):
        assert r["outcome"] in ("PASS", "PASS_DRAWDOWN", "HOLD") and r["lakeId"] not in rows, r["lakeId"]
        rows[r["lakeId"]] = r
    return rows


def evidence(c: dict) -> dict:
    accepted = {"ownerAccepted": c["ownerAccepted"].split(";"), "ownerAcceptedRef": FLAG_APPROVAL} if c["ownerAccepted"] else {}
    return {"checkedAt": "2026-12-19", "outcome": c["outcome"], "awaitingOwner": c["awaitingOwner"] == "True", **accepted,
            "value": B.num(c["value"], 2), "observedAt": c["observedAt"], "median30": B.num(c["median30"], 2),
            "rules": {k: f"{c[k]}: {c[k + '_detail']}" for k in RULES if c.get(k)}, "approvalRef": APPROVAL}


def build() -> dict:
    inp, checks, records = B.Inputs(), load_checks(), []
    rows = {r["lake_id"]: r for r in inp.v2}
    for lake in sorted(checks):
        c = checks[lake]
        if c["outcome"] == "HOLD":
            continue
        if lake in SERIES:
            rec = synthetic(inp, lake)
        else:
            rec, why = B.build_record(inp, rows[lake])
            assert rec is not None, why
        fix = FIXES.get(lake)
        if fix:
            rec["live"] = [r for r in rec["live"] if (r["provider"], r["station"]) != fix.get("dropLive")]
            rec.update(history=fix.get("history", rec["history"]), historyCompleteYears=fix["years"], historyFirstYear=fix["firstYear"], historyNotes=rec["historyNotes"] + [fix["note"]])
            if "liveSeries" in fix:
                use_checked_series(rec, fix["liveSeries"])
        read_from_cwms(rec)
        assert not any("confidential" in json.dumps(x).lower() for x in [rec["series"]] + rec["live"] + rec["history"]), lake
        rec["verification"]["batch3Check"] = evidence(c)
        records.append(rec)
    held = {k: c["reasons"].split(";") for k, c in sorted(checks.items()) if c["outcome"] == "HOLD"}
    return {
        "schema": B.SCHEMA, "bindingStatus": B.STATUS, "criteriaVersion": B.CRITERIA_VERSION, "batch": 3, "draft": True,
        "note": "DRAFT, NOT REVIEWED, NOT ACCEPTED. Generated by jobs/lake-brain/bindings/build_batch3_table.py; read by no generator, release or runtime.",
        "researchDate": "2026-10-13", "checkDate": "2026-12-19",
        "inputs": {k: {"sha256": B.sha256(p)} for k, p in sorted(inp.files.items())} | {"checks_2026-12-19.csv": {"sha256": B.sha256(CHECKS)}},
        "counts": {"records": len(records), "awaitingOwner": sum(r["verification"]["batch3Check"]["awaitingOwner"] for r in records), "held": held},
        "bindings": records,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="build in memory and fail if the committed file differs")
    args = ap.parse_args(argv)
    doc = build()
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        ok = os.path.exists(OUT) and open(OUT).read() == text
        print("batch 3 draft up to date" if ok else "batch 3 draft differs from a fresh build")
        return 0 if ok else 1
    with open(OUT, "w") as f:
        f.write(text)
    print(f"batch 3 draft: {doc['counts']['records']} records -> {os.path.relpath(OUT, B.REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
