#!/usr/bin/env python3
"""Operator-truth v3b, design aid: the most lakes that could EVER qualify, from committed files only (no network, no level value).

For every reviewed lake it asks the gauge census's own `independence()` about an IDEAL second gauge (a USGS and a CWMS pool gauge, 5 km from
every bound gauge; case E leaves the CWMS one out). RISE is off throughout, as in the registered census rules. Real gauges can only do worse under the same rules, so each
count is an upper bound, not a forecast, except the two `noExceptionProven` rows: rules 4.5 and 4.6 with no exception proven. It decides nothing and writes nothing.

usage: v3b_reachability.py        (prints one JSON object)
"""
from __future__ import annotations

import collections
import copy
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "research"))
import build_sample_v2 as BS  # noqa: E402
import lake_gauge_census as LGC  # noqa: E402

RULES = os.path.join(REPO, "docs", "brains", "lake-gauge-census", "LGC-2026-12-01.1.rules.json")
REVIEWS = tuple(os.path.join(REPO, "jobs", "lake-brain", "data", f) for f in ("bindings.proposed.v1.json", "bindings.batch2.v1.json"))
INPUTS = (RULES, BS.GENERATED, BS.REVIEWED, LGC.REVIEWED) + REVIEWS
LOCATABLE = ("usgs", "cwms", "a2w", "rise")      # TVA, NWPS and HADS gauges have no coordinates in the census
EVALUABLE = ("usgs", "cwms", "a2w")              # draft section 3: TVA, NWPS and RISE primaries are out
NOT_USACE = ("apco", "sfwmd", "tva", "lcra", "scl")   # version labels naming another owner: evidence may only say USACE
TIERS = ("INDEPENDENT_AGENCY", "INDEPENDENT_SITE")
V1_MIN_SCORED, V1_MIN_STRATA, V1_STRATUM_N = 45, 3, 5      # v2 section 7, unchanged


def inputs_sha256() -> str:
    """One hash over the committed inputs; the draft records it, so its table is checked only against the inputs it was made from."""
    h = hashlib.sha256()
    for p in INPUTS:
        with open(p, "rb") as f:
            h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def primary(t: dict) -> dict:
    return next(b for b in t["bound"] if b["role"] == "primary")


def a1_ok(t: dict) -> bool:
    """v2 section 3.1 (A1): an a2w value series needs its CWMS office evidenced by a cwms entry of the same lake with the same tsid."""
    p = primary(t)
    return p["provider"] != "a2w" or any(b["provider"] == "cwms" and b["series"] == p["series"] for b in t["bound"])


def compared_agencies() -> dict[str, str]:
    """lakeId -> the candidate provider a binding review already compared by value (`corroboratedBy` names the agency only, so draft rule
    4.6 bars that whole agency on that lake). A `secondSource` names one gauge and bars that gauge, which an ideal gauge is not."""
    provider = {"usgs": "usgs", "usace": "cwms"}
    out = {}
    for p in REVIEWS:
        with open(p, encoding="utf-8") as f:
            out.update({r["lakeId"]: provider.get(r["verification"].get("corroboratedBy")) for r in json.load(f)["bindings"]})
    return out


def datum_nameable(t: dict) -> bool:
    """Draft rule 4.5, at best: a USGS value series must use a parameter that names its datum; every CWMS location is assumed to name one.
    A USGS site record may still name a datum for 00062; that is not assumed. (The reviewed contract names a datum for too few lakes to change the count.)"""
    p = primary(t)
    return p["provider"] != "usgs" or p["series"] in ("62614", "62615")


def fallback_locatable(t: dict) -> bool:
    """Draft rule 4.6: a fallback with no known location (TVA, NWPS, HADS) might be the candidate itself, so the lake is report-only
    unless a public record shows otherwise (not assumed here)."""
    return all(b["provider"] in LOCATABLE for b in t["bound"] if b["role"] == "fallback")


def ideal(provider: str) -> dict:
    at = {"lat": 40.05, "lon": -100.0}
    if provider == "usgs":
        return dict(at, provider="usgs", station="99999999", series="62614", origin="USGS")
    return dict(at, provider="cwms", station="XXX", series="Hypothetical.Elev.Inst.1Hour.0.OBS", origin="USACE_UNLABELLED")


def evidence_for(rules: dict, bound: list[dict], candidate: dict) -> dict:
    """Origin evidence for every unlabelled CWMS series that could honestly be shown to be USACE's."""
    refs = [b for b in bound if b["provider"] in ("cwms", "a2w") and LGC.bound_origin(rules, b) == "USACE_UNLABELLED"
            and not any(w in LGC.cwms_parts(b["series"])["version"].lower() for w in NOT_USACE)]
    if candidate["provider"] == "cwms":
        refs = refs + [candidate]
    return {LGC.series_key(b["provider"], b.get("station"), b.get("series")): "hypothetical" for b in refs}


def _v1(strata: collections.Counter) -> bool:
    return sum(strata.values()) >= V1_MIN_SCORED and sum(v >= V1_STRATUM_N for v in strata.values()) >= V1_MIN_STRATA


def ceiling(rules: dict, lakes: list[dict], value_only: bool, evidence: bool, candidates: tuple = ("usgs", "cwms"),
            located: tuple = LOCATABLE) -> dict:
    """`candidates`: the providers a second gauge may come from. `located`: the providers whose bound gauges have known coordinates."""
    strata = {t: collections.Counter() for t in TIERS}
    compared = compared_agencies()
    for t in lakes:
        bound = [primary(t)] if value_only else t["bound"]
        coords = {(b["provider"], b.get("station"), b.get("series")): (40.0, -100.0) for b in bound if b["provider"] in located}
        got = {LGC.independence(rules, c, bound, coords, evidence_for(rules, bound, c) if evidence else {}, {})["tier"]
               for c in map(ideal, candidates) if c["provider"] != compared.get(t["lakeId"])}
        best = next((x for x in TIERS if x in got), None)
        if best:
            strata[best][primary(t)["provider"]] += 1
    both = strata[TIERS[0]] + strata[TIERS[1]]
    return {"lakes": sum(both.values()), "independentAgency": sum(strata[TIERS[0]].values()), "byPrimaryProvider": dict(sorted(both.items())),
            "v1Possible": _v1(both) and _v1(strata[TIERS[0]])}


def report() -> dict:
    with open(RULES, encoding="utf-8") as f:
        rules = json.load(f)
    reviewed = [t for t in LGC.load_targets()["lakes"] if t["reviewed"] and t["bound"]]
    lakes = [t for t in reviewed if primary(t)["provider"] in EVALUABLE and a1_ok(t)]
    rev_ok = copy.deepcopy(rules)
    rev_ok["classification"]["derivedVersionWords"] = [w for w in rules["classification"]["derivedVersionWords"] if w != "rev"]
    strict = [t for t in lakes if datum_nameable(t) and fallback_locatable(t)]
    return {
        "inputsSha256": inputs_sha256(),
        "reviewedLakes": len(reviewed),
        "evaluableLakes": len(lakes),
        "A_censusTiers": ceiling(rules, lakes, value_only=False, evidence=False),
        "B_valueSeriesOnly": ceiling(rules, lakes, value_only=True, evidence=False),
        "C_valueSeriesOnlyPlusOriginEvidence": ceiling(rules, lakes, value_only=True, evidence=True),
        "C_noExceptionProven": ceiling(rules, strict, value_only=True, evidence=True),
        "D_asCAndRevResolvedByEvidence": ceiling(rev_ok, lakes, value_only=True, evidence=True),
        "D_noExceptionProven": ceiling(rev_ok, strict, value_only=True, evidence=True),
        # cwms-data.usace.army.mil's robots.txt disallows /cwms-data/catalog/, where both the CWMS candidates and the bound CWMS gauges' coordinates come from
        "E_usgsCandidatesOnly": ceiling(rules, lakes, value_only=True, evidence=True, candidates=("usgs",)),
        "E_noCwmsCatalogAtAll": ceiling(rules, lakes, value_only=True, evidence=True, candidates=("usgs",), located=("usgs",)),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=1))
