#!/usr/bin/env python3
"""Operator-truth v3, design aid: the most lakes that could EVER qualify, from committed files only (no network, no level value).

For every reviewed lake it asks the gauge census's own `independence()` about an IDEAL second gauge (a pool gauge 5 km from every bound
gauge). Real gauges can only do worse, so each count is an upper bound, not a forecast. It decides nothing and writes nothing.

usage: v3_reachability.py        (prints one JSON object)
"""
from __future__ import annotations

import collections
import copy
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "research"))
import lake_gauge_census as LGC  # noqa: E402

RULES = os.path.join(REPO, "docs", "brains", "lake-gauge-census", "LGC-2026-12-01.1.rules.json")
LOCATABLE = ("usgs", "cwms", "a2w", "rise")      # TVA, NWPS and HADS gauges have no coordinates in the census
TIERS = ("INDEPENDENT_AGENCY", "INDEPENDENT_SITE")
V1_MIN_SCORED, V1_MIN_STRATA, V1_STRATUM_N = 45, 3, 5      # v2 section 7, unchanged


def ideal(provider: str) -> dict:
    at = {"lat": 40.05, "lon": -100.0}
    if provider == "usgs":
        return dict(at, provider="usgs", station="99999999", series="62614", origin="USGS")
    return dict(at, provider="cwms", station="XXX", series="Hypothetical.Elev.Inst.1Hour.0.OBS", origin="USACE_UNLABELLED")


def evidence_for(rules: dict, bound: list[dict], candidate: dict) -> dict:
    """Origin evidence for every series that may have it (an agency-labelled copy never may)."""
    refs = [b for b in bound if b["provider"] == "rise"
            or (b["provider"] in ("cwms", "a2w") and LGC.bound_origin(rules, b) == "USACE_UNLABELLED")]
    if candidate["provider"] == "cwms":
        refs = refs + [candidate]
    return {LGC.series_key(b["provider"], b.get("station"), b.get("series")): "hypothetical" for b in refs}


def ceiling(rules: dict, lakes: list[dict], value_only: bool, evidence: bool) -> dict:
    tiers, strata = collections.Counter(), collections.Counter()
    for t in lakes:
        bound = [b for b in t["bound"] if b["role"] == "primary"] if value_only else t["bound"]
        coords = {(b["provider"], b.get("station"), b.get("series")): (40.0, -100.0) for b in bound if b["provider"] in LOCATABLE}
        got = {LGC.independence(rules, c, bound, coords, evidence_for(rules, bound, c) if evidence else {}, {})["tier"]
               for c in (ideal("usgs"), ideal("cwms"))}
        best = next((x for x in TIERS if x in got), None)
        if best:
            tiers[best] += 1
            strata[next(b["provider"] for b in t["bound"] if b["role"] == "primary")] += 1
    n = sum(tiers.values())
    return {"lakes": n, "independentAgency": tiers["INDEPENDENT_AGENCY"], "byPrimaryProvider": dict(sorted(strata.items())),
            "v1Possible": n >= V1_MIN_SCORED and sum(v >= V1_STRATUM_N for v in strata.values()) >= V1_MIN_STRATA}


def report() -> dict:
    with open(RULES, encoding="utf-8") as f:
        rules = json.load(f)
    lakes = [t for t in LGC.load_targets()["lakes"] if t["reviewed"] and t["bound"]]
    rev_ok = copy.deepcopy(rules)
    rev_ok["classification"]["derivedVersionWords"] = [w for w in rules["classification"]["derivedVersionWords"] if w != "rev"]
    return {
        "reviewedLakes": len(lakes),
        "A_currentRules": ceiling(rules, lakes, value_only=False, evidence=False),
        "B_plusOriginEvidence": ceiling(rules, lakes, value_only=False, evidence=True),
        "C_valueSeriesOnly": ceiling(rules, lakes, value_only=True, evidence=False),
        "D_valueSeriesOnlyPlusOriginEvidence": ceiling(rules, lakes, value_only=True, evidence=True),
        "E_asDAndRevResolvedByEvidence": ceiling(rev_ok, lakes, value_only=True, evidence=True),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=1))
