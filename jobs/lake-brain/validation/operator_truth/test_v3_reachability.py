"""Offline tests: the v3 draft's table matches its script, and the draft cannot be mistaken for a registered protocol."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v3_reachability as V  # noqa: E402

DRAFT = os.path.join(HERE, "PREREGISTRATION_v3.DRAFT.md")
ROWS = {"A": "A_currentRules", "B": "B_plusOriginEvidence", "C": "C_valueSeriesOnly", "D": "D_valueSeriesOnlyPlusOriginEvidence",
        "E": "E_asDAndRevResolvedByEvidence"}


def draft():
    with open(DRAFT, encoding="utf-8") as f:
        return f.read()


def test_the_table_is_the_script_output():
    rep, text = V.report(), draft()
    assert f"the {rep['reviewedLakes']} reviewed lakes" in text.replace("\n", " ").replace("  ", " ")
    for letter, key in ROWS.items():
        row = re.search(rf"^\| (?:\*\*)?{letter}\. .*$", text, re.M).group(0)
        cells = [c.strip() for c in row.strip("|").split("|")]
        got = rep[key]
        assert (int(cells[1]), int(cells[2])) == (got["lakes"], got["independentAgency"]), key
        assert {p: int(n) for p, n in re.findall(r"(\w+) (\d+)", cells[3])} == got["byPrimaryProvider"], key
        assert cells[4].startswith("Yes") == got["v1Possible"], key


def test_rise_and_rev_figures_in_the_text():
    rep, text = V.report(), draft()
    d, e = rep[ROWS["D"]], rep[ROWS["E"]]
    flat = " ".join(text.split())
    assert f"D is at most {d['lakes'] - d['byPrimaryProvider']['rise']} and E at most {e['lakes'] - e['byPrimaryProvider']['rise']}" in flat
    assert f"up to {e['lakes'] - d['lakes']} lakes" in flat


def test_it_is_a_draft_with_no_lock():
    assert "DRAFT, NOT REGISTERED" in draft().splitlines()[0]
    assert not os.path.exists(os.path.join(HERE, "PREREGISTRATION_v3.sha256"))
    assert "pins:begin" not in draft()
