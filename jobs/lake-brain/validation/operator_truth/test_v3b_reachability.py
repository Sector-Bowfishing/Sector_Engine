"""Offline tests: the v3b draft's table matches its script, and the draft cannot be mistaken for a registered protocol."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v3b_reachability as V  # noqa: E402

DRAFT = os.path.join(HERE, "PREREGISTRATION_v3b.DRAFT.md")
ROWS = {"A.": "A_censusTiers", "B.": "B_valueSeriesOnly", "C.": "C_valueSeriesOnlyPlusOriginEvidence", "D.": "D_asCAndRevResolvedByEvidence",
        "C, if no": "C_noExceptionProven", "D, if no": "D_noExceptionProven",
        "E.": "E_usgsCandidatesOnly", "E, and no": "E_noCwmsCatalogAtAll"}


def draft():
    with open(DRAFT, encoding="utf-8") as f:
        return f.read()


def test_the_draft_matches_the_script_on_the_inputs_it_was_made_from():
    text = draft()
    if V.inputs_sha256() not in text:      # a later binding batch must not break CI through a frozen document
        pytest.skip("the committed bindings changed since the draft; re-run v3b_reachability.py before registering")
    rep, flat = V.report(), " ".join(text.split())
    assert f"{rep['evaluableLakes']} of the {rep['reviewedLakes']} reviewed lakes" in flat
    for letter, key in ROWS.items():
        row = re.search(rf"^\| (?:\*\*)?{re.escape(letter)} .*$", text, re.M).group(0)
        cells = [c.strip(" *") for c in row.strip("|").split("|")]
        got = rep[key]
        assert (int(cells[1]), int(cells[2])) == (got["lakes"], got["independentAgency"]), key
        assert {p: int(n) for p, n in re.findall(r"(\w+) (\d+)", cells[3])} == got["byPrimaryProvider"], key
        assert cells[4].startswith("Yes") == got["v1Possible"], key
    c, d = rep[ROWS["C, if no"]], rep[ROWS["D, if no"]]
    assert f"Case C allows {c['independentAgency']} if" in flat and f"at most {rep[ROWS['C.']]['independentAgency']} if all can" in flat and f"from {c['lakes']} lakes to {d['lakes']}" in flat
    e, none = rep[ROWS["E."]], rep[ROWS["E, and no"]]
    assert f"at most {e['independentAgency']} lakes can have cross-agency truth ({none['independentAgency']} if" in flat
    assert e["independentAgency"] < V.V1_MIN_SCORED and f"against the {V.V1_MIN_SCORED} that V1 needs" in flat
    reviewed = {t["lakeId"] for t in V.LGC.load_targets()["lakes"] if t["reviewed"]}
    assert f"({sum(v is not None and k in reviewed for k, v in corroborated().items())} reviewed lakes)" in flat


def corroborated():
    import json
    out = {}
    for p in V.REVIEWS:
        with open(p, encoding="utf-8") as f:
            out.update({r["lakeId"]: r["verification"].get("corroboratedBy") for r in json.load(f)["bindings"]})
    return out


def test_evidence_is_never_assumed_for_another_owners_series():
    rules = {"classification": V.json.load(open(V.RULES, encoding="utf-8"))["classification"]}
    bound = [{"provider": "a2w", "station": "SAM:X", "series": f"X.Elev.Inst.1Hour.0.{v}"} for v in ("Raw-APCO", "OBS")]
    got = V.evidence_for(rules, bound, V.ideal("usgs"))
    assert list(got) == [("cwms", "X.Elev.Inst.1Hour.0.OBS")]


def test_it_is_a_draft_with_no_lock():
    assert "DRAFT, NOT REGISTERED" in draft().splitlines()[0]
    assert not os.path.exists(os.path.join(HERE, "PREREGISTRATION_v3b.sha256"))
    assert "pins:begin" not in draft()


def test_the_evidence_procedure_is_locked_and_named_by_the_draft():
    import hashlib
    name = "ORIGIN_EVIDENCE_PROCEDURE_v3b"
    with open(os.path.join(HERE, name + ".md"), "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(HERE, name + ".sha256"), encoding="utf-8") as f:
        assert f.read().split() == [digest, name + ".md"]
    assert f"({name}.md)" in draft()
