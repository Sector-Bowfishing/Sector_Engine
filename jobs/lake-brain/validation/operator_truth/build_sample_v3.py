#!/usr/bin/env python3
"""Lake Brain operator-truth validation v3 (`lake-operator-truth-v3`): build the FROZEN set (PREREGISTRATION_v3.md sections 2-3). No values.

Inputs: committed metadata (the v2 frame and bound-candidate rules, unchanged) and the admitted discovery tables, each mapped by its adapter onto
the normalized row below and committed as `discovered_<key>.json` (key t1 or t2) BEFORE any value of its series is fetched. This module only
applies the protocol's screens D1-D6 and the truth choice of section 3.3; it never re-judges a session's marks.

Normalized discovered row (fields a table does not carry are null, and fail the criterion that needs them):
  lakeId, table ("t1"|"t2"), ref {kind, key, ...: a series the runner can read, or kind "other" with a publisher name},
  sessionOnLake ("ON_LAKE"|"NOT_ON_LAKE"|null), sessionIndependence ("independent"|"unclear"|"not independent"|null), sessionReason,
  censusClass ("POOL"|"TAILWATER"|"RIVER"|"RULE_CURVE"|"UNKNOWN"|null), censusTier ("INDEPENDENT_AGENCY"|"INDEPENDENT_SITE"|"UNCERTAIN"|
  "NOT_INDEPENDENT"|null), equalsBound (bool), datum (str|null), datumConstantFt (float|null, agency-published), datumConstantLinks ([datum A, datum B]: the
  two datums the constant links; a constant passes D4 only for exactly the row's datum and the lake's value datum), datumConstantSource,
  cadence ("SUB_DAILY"|"DAILY"|null), historyCovers (bool|null), robotsOk (bool|null), readerAvailable (bool)

usage: build_sample_v3.py --census-dir DIR [--out sample_v3.json] [--check] | --preview [--census-dir DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_sample_v2 as BS2  # noqa: E402

PROTOCOL = "lake-operator-truth-v3"
SEED = "sector-lake-operator-truth-v3"
OUT = os.path.join(HERE, "sample_v3.json")
TABLE_KEYS = ("t1", "t2")
DISCOVERED = {k: os.path.join(HERE, f"discovered_{k}.json") for k in TABLE_KEYS}
V1_MIN_SCORED, V1_MIN_STRATA, V1_STRATUM_N = 45, 3, 5
# Bound kinds that can be a verdict truth: readable by the runner AND robots-permitted. Not rise/riseDaily (data.usbr.gov disallows /rise/api),
# not tva/tvaOperatingGuide (TVA disallows all; an operating guide is a rule curve, never truth, D1), not hadsDaily (NWS redistribution).
TRUTH_READABLE = {"a2w", "cwms", "cwmsDaily", "usgs", "usgsDaily"}
RUNNER_READABLE = TRUTH_READABLE      # discovered rows: kinds the runner has a committed reader for (a new reader adds its kind here)


def series_id(ref: dict) -> str:
    return f"{ref['kind']}:{':'.join(map(str, ref.get('key') or []))}"


def rank(lake_id: str, sid: str) -> str:
    return hashlib.sha256(f"{SEED}|{lake_id}|{sid}".encode("utf-8")).hexdigest()


def screen(row: dict, value_datum, value_readable: bool, value_family: str) -> tuple[str, list[str]]:
    """(status, reasons) of one discovered row: VERDICT_CANDIDATE, REPORT_ONLY, EXCLUDED or a NOT_EVALUABLE_* status (section 3.2)."""
    reasons = []
    # exclusions first
    if row.get("equalsBound"):
        return "EXCLUDED", ["D3 equals a bound series (it is that bound candidate)"]
    if row.get("sessionIndependence") == "not independent":
        return "EXCLUDED", ["D2a session: not independent"]
    if row.get("censusTier") == "NOT_INDEPENDENT":
        return "EXCLUDED", ["D2b census: NOT_INDEPENDENT"]
    not_lake_session = row.get("sessionOnLake") == "NOT_ON_LAKE"
    not_lake_census = row.get("censusClass") in ("TAILWATER", "RIVER", "RULE_CURVE")
    if not_lake_session and (not_lake_census or row.get("censusClass") is None):
        return "EXCLUDED", ["D1 not a lake/pool series"]
    if not_lake_census and row.get("sessionOnLake") is None:
        return "EXCLUDED", ["D1 census: not a lake/pool series"]
    # readability
    if row.get("robotsOk") is not True:
        return "NOT_EVALUABLE_ROBOTS", ["D5 access: " + ("robots.txt or the publisher's terms disallow automated reads" if row.get("robotsOk") is False
                                                         else "automated reads not confirmed (robots.txt or terms)")]
    if not row.get("readerAvailable") or (row.get("ref") or {}).get("kind") not in RUNNER_READABLE:
        return "NOT_EVALUABLE_READER", ["D5 no reader committed for this publisher"]
    if not value_readable:
        return "NOT_EVALUABLE_VALUE", ["D6 the lake's value series is not reconstructible or readable"]
    # verdict screens (anything failing is report-only)
    if row.get("sessionOnLake") != "ON_LAKE" or row.get("censusClass") != "POOL":
        reasons.append("D1 identity not confirmed by both the session and the census classification")
    if row.get("sessionIndependence") != "independent":
        reasons.append(f"D2a session independence {row.get('sessionIndependence')!r}")
    if row.get("censusTier") not in ("INDEPENDENT_AGENCY", "INDEPENDENT_SITE"):
        reasons.append(f"D2b census tier {row.get('censusTier')!r}")
    d = row.get("datum")
    if not d:
        reasons.append("D4 datum unknown")
    elif not value_datum:
        reasons.append("D4 the lake's value datum is unknown")
    elif d != value_datum and not (row.get("datumConstantFt") is not None and set(row.get("datumConstantLinks") or []) == {d, value_datum}):
        reasons.append(f"D4 datum {d} vs value {value_datum} without an agency-published constant")
    if row.get("historyCovers") is not True:
        reasons.append("D5 history coverage of the fetch range not shown")
    if row.get("cadence") not in ("SUB_DAILY", "DAILY"):
        reasons.append("D5 cadence unknown")
    if value_family == "NWS":
        reasons.append("NWPS-primary lake: report-only (section 2)")
    return ("REPORT_ONLY" if reasons else "VERDICT_CANDIDATE"), reasons


def build(generated: dict, accepted: list, reviewed: dict, discovered: dict, census_tier_of_bound=None) -> dict:
    """``discovered``: {table key: [normalized rows]}. ``census_tier_of_bound(lake_row, cand)`` gives the census independence result
    ({"tier": ..., "reasons": [...]}, adapt_tables_v3.bound_tier_lookup; recorded as the candidate's `boundCensus`) of a bound CROSS_AGENCY truth against the lake's other bound series
    (section 3.3 tier 2); a result whose tier is not INDEPENDENT_AGENCY, or no lookup (preview only), leaves the truth at tier 3."""
    frame = set(accepted)
    rows_by_lake: dict = {}
    not_in_frame = []
    for key in TABLE_KEYS:
        for r in discovered.get(key) or []:
            if r["lakeId"] not in frame:
                not_in_frame.append({"table": key, "lakeId": r["lakeId"], "series": series_id(r["ref"])})
                continue
            rows_by_lake.setdefault(r["lakeId"], []).append(dict(r, table=key))
    lakes = []
    for lake_id in accepted:
        a = BS2.assign(generated[lake_id], reviewed)
        p = a["primary"]
        readable = a["status"] not in ("EXCLUDED_BRAIN_VALUE_NOT_RECONSTRUCTIBLE", "EXCLUDED_A1_UNVERIFIED") and p["kind"] not in ("rise",)
        value_robots = "NOT_EVALUABLE_ROBOTS" if p["kind"] == "rise" else None   # data.usbr.gov disallows /rise/api (rechecked at fetch)
        cands = []
        for c in a["candidates"]:
            if c["independence"] == "SAME_SERIES":
                continue
            tier, census = None, None
            if (c["verdictBlock"] is None and c["kind"] in TRUTH_READABLE and readable and p["family"] != "NWS"):
                if c["independence"] == "CROSS_AGENCY" and census_tier_of_bound is not None:
                    census = census_tier_of_bound(a, c)
                tier = 2 if census and census.get("tier") == "INDEPENDENT_AGENCY" else 3
            cands.append({"source": "bound", "series": series_id(c), "ref": c, "class": c["independence"], "tier": tier, "boundCensus": census,
                          "status": "VERDICT_CANDIDATE" if tier else "REPORT_ONLY", "cadence": c["cadence"],
                          "reasons": [] if tier else [c["verdictBlock"] or ("not readable or robots-disallowed" if c["kind"] not in TRUTH_READABLE
                                                                            else "class")]})
        for r in rows_by_lake.get(lake_id, []):
            st, why = screen(r, a["valueDatum"], readable, p["family"])
            tier = (1 if r.get("censusTier") == "INDEPENDENT_AGENCY" else 3) if st == "VERDICT_CANDIDATE" else None
            cands.append({"source": r["table"], "series": series_id(r["ref"]), "ref": r["ref"], "class": r.get("censusTier"), "tier": tier,
                          "status": st, "cadence": r.get("cadence"), "reasons": why,
                          "session": {"onLake": r.get("sessionOnLake"), "independence": r.get("sessionIndependence"), "reason": r.get("sessionReason")},
                          "datum": r.get("datum"), "datumConstantFt": r.get("datumConstantFt"),
                          "datumConstantLinks": r.get("datumConstantLinks")})
        verdict = sorted((c for c in cands if c["tier"]), key=lambda c: (c["tier"], c["cadence"] == "DAILY", c["source"] != "bound",
                                                                         rank(lake_id, c["series"])))
        truth = verdict[0] if verdict else None
        if value_robots:
            status = "EXCLUDED_VALUE_ROBOTS"
        elif not readable:
            status = a["status"]
        elif truth:
            status = "VERDICT"
        elif any(c["status"] == "REPORT_ONLY" for c in cands):
            status = "REPORT_ONLY"
        else:
            status = "EXCLUDED_NO_CANDIDATE"
        lakes.append({"lakeId": lake_id, "timeZone": a["timeZone"], "primaryProvider": a["primaryProvider"], "valueDatum": a["valueDatum"],
                      "primary": p, "status": status, "truth": truth, "independent": bool(truth and truth["tier"] in (1, 2)),
                      "candidates": cands})
    verdict_lakes = [l for l in lakes if l["status"] == "VERDICT"]
    indep = [l for l in verdict_lakes if l["independent"]]

    def reach(ls):
        by = {}
        for l in ls:
            by[l["primaryProvider"]] = by.get(l["primaryProvider"], 0) + 1
        return {"lakes": len(ls), "byStratum": dict(sorted(by.items())),
                "v1Reachable": len(ls) >= V1_MIN_SCORED and sum(1 for n in by.values() if n >= V1_STRATUM_N) >= V1_MIN_STRATA}
    return {"protocol": PROTOCOL, "seed": SEED, "rule": "build_sample_v3.py (pre-registration v3 sections 2-3)",
            "censusRun": getattr(census_tier_of_bound, "census", None),
            "frameCount": len(lakes), "verdictSet": reach(verdict_lakes), "independentSubset": reach(indep),
            "verdictReachable": reach(verdict_lakes)["v1Reachable"] and reach(indep)["v1Reachable"],
            "statusCounts": {s: sum(1 for l in lakes if l["status"] == s) for s in sorted({l["status"] for l in lakes})},
            "notInFrame": not_in_frame, "lakes": lakes}


def load_discovered() -> dict:
    out = {}
    for k, p in DISCOVERED.items():
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                out[k] = json.load(fh)["rows"]
    return out


def dumps(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--preview", action="store_true", help="print counts only; never writes sample_v3.json")
    ap.add_argument("--census-dir", help="the LGC-2026-12-01.1 census folder; required except with --preview (section 3.3 tier 2)")
    a = ap.parse_args(argv)
    lookup = None
    if a.census_dir:
        import adapt_tables_v3 as A                   # imported here: the adapter imports this module
        lookup = A.bound_tier_lookup(a.census_dir)
    elif not a.preview:
        # Without the census tier of each bound CROSS_AGENCY truth, tier 2 would be silently dropped, so the freeze is refused.
        print("REFUSED: the freeze needs the census tier of bound truths (section 3.3 tier 2): pass --census-dir; or use --preview")
        return 2
    built = build(BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed(), load_discovered(), census_tier_of_bound=lookup)
    if a.preview:
        print(json.dumps({k: built[k] for k in ("frameCount", "verdictSet", "independentSubset", "verdictReachable", "statusCounts")},
                         indent=1, sort_keys=True))
        return 0
    text = dumps(built)
    if a.check:
        with open(a.out, encoding="utf-8") as fh:
            same = fh.read() == text
        print("sample matches the rule" if same else "SAMPLE DIFFERS from the rule's output")
        return 0 if same else 1
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(text)
    s = json.loads(text)
    print(f"wrote {a.out} sha256={hashlib.sha256(text.encode()).hexdigest()} verdict={s['verdictSet']} independent={s['independentSubset']} "
          f"reachable={s['verdictReachable']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
