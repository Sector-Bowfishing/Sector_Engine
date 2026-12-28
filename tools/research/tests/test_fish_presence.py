"""FISH-PRESENCE-LIST-1 draw and scorer. Every record here is made up."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fish_presence as fp  # noqa: E402

LAKES = fp.draw(json.load(open(fp.DIRECTORY, encoding="utf-8"))["lakes"])


def claim(lake, sp="common_carp", **k):
    return {"lakeId": lake, "species": sp, "year": 2015, "source": "https://a.example/x", "title": "Survey A", "observation": "2015 survey", "quote": "q"} | k


def checks(over=()):
    rows = {(x["lakeId"], s): {"lakeId": x["lakeId"], "species": s, "finding": "NOT_FOUND"} for x in LAKES for s in fp.SPECIES}
    for r in over:
        rows[(r["lakeId"], r["species"])] = r
    return list(rows.values())


def found(lake, sp="common_carp", **k):
    return claim(lake, sp, source="https://b.example/y", title="Survey B", observation="2020 survey", year=2020, finding="PRESENT") | k


def score(lakes, claims, check, mark="DIFFERENT"):
    """Score with every pair judged `mark` (broken lists are refused before any pair is made)."""
    fp.checked(lakes, claims, check)
    return fp.score(lakes, claims, check, [dict(r, mark=mark) for r in fp.pairs(claims, check)])


def test_draw_is_fixed_and_meets_the_quotas():
    assert LAKES == fp.draw(json.load(open(fp.DIRECTORY, encoding="utf-8"))["lakes"]) and len(LAKES) == 40
    assert len({x["lakeId"] for x in LAKES}) == 40 and not {x["lakeId"] for x in LAKES} & fp.PILOTS
    for r, (q, _) in fp.REGIONS.items():
        assert sum(x["region"] == r for x in LAKES) == q
    assert not any(fp.same_water(a, b) for i, a in enumerate(LAKES) for b in LAKES[:i])


def test_border_lake_listed_twice_is_one_lake():
    a = {"name": "Kentucky Lake", "lat": 36.6, "lon": -88.1}
    assert fp.same_water(a, a | {"lat": 36.3}) and not fp.same_water(a, a | {"name": "Lake Barkley"}) and not fp.same_water(a, a | {"lat": 39.0})


def test_pass_needs_ninety_percent_confirmed():
    ids = [x["lakeId"] for x in LAKES]
    cl = [claim(i) for i in ids]
    assert score(LAKES, cl, checks([found(i) for i in ids[:36]]))["verdict"] == "PASS"
    r = score(LAKES, cl, checks([found(i) for i in ids[:35]]))
    assert r["verdict"] == "FAIL" and r["tally"] == {"CONFIRMED": 35, "SAME_SOURCE": 0, "NOT_FOUND": 5, "CONTRADICTED": 0}


@pytest.mark.parametrize("same", [{"source": "http://www.a.example/x/"}, {"title": "survey a"}, {"observation": "2015 Survey"}])
def test_the_same_source_is_not_a_confirmation(same):
    i = LAKES[0]["lakeId"]
    r = score(LAKES, [claim(i)], checks([found(i, **same)]))
    assert r["tally"]["SAME_SOURCE"] == 1 and r["strictShare"] == 0 and r["shareCountingSameSource"] == 1


def test_a_second_different_source_confirms_and_a_fourth_is_refused():
    i = LAKES[0]["lakeId"]
    same = found(i, source="https://a.example/x")
    other = {k: v for k, v in found(i).items() if k in ("source", "title", "observation", "quote", "year")}
    assert score(LAKES, [claim(i)], checks([same | {"also": [other]}]))["tally"]["CONFIRMED"] == 1
    for bad in ([other] * 3, [other | {"year": 1990}], [other | {"quote": ""}]):
        with pytest.raises(SystemExit):
            score(LAKES, [claim(i)], checks([same | {"also": bad}]))


def test_the_checker_must_bring_a_source_the_claim_does_not_have():
    i = LAKES[0]["lakeId"]
    second = {k: v for k, v in found(i).items() if k in ("source", "title", "observation", "quote", "year")}
    r = score(LAKES, [claim(i, also=[second])], checks([claim(i, finding="PRESENT")]))
    assert r["tally"]["SAME_SOURCE"] == 1 and r["tally"]["CONFIRMED"] == 0


def test_a_pair_judged_the_same_survey_is_not_a_confirmation():
    i = LAKES[0]["lakeId"]
    assert score(LAKES, [claim(i)], checks([found(i)]), mark="SAME")["tally"]["SAME_SOURCE"] == 1


def test_every_pair_must_be_judged_once():
    i = LAKES[0]["lakeId"]
    cl, ch = [claim(i)], checks([found(i)])
    good = [dict(r, mark="SAME") for r in fp.pairs(cl, ch)]
    assert len(good) == 1
    for bad in ([], good * 2, [dict(good[0], mark="MAYBE")], [dict(good[0], checkSource=2)]):
        with pytest.raises(SystemExit):
            fp.score(LAKES, cl, ch, bad)


@pytest.mark.parametrize("bad", [{"also": "x"}, {"also": ["x"]}, {"quote": "w " * 15}])
def test_malformed_sources_are_refused(bad):
    with pytest.raises(SystemExit):
        score(LAKES, [claim(LAKES[0]["lakeId"]) | bad], checks())


def test_absent_contradicts_and_too_few_lakes_is_insufficient():
    i = LAKES[0]["lakeId"]
    r = score(LAKES, [claim(i)], checks([found(i, finding="ABSENT", year=None)]))
    assert r["tally"]["CONTRADICTED"] == 1 and r["verdict"] == "INSUFFICIENT"


def test_no_claims_is_insufficient():
    assert score(LAKES, [], checks())["verdict"] == "INSUFFICIENT"


@pytest.mark.parametrize("bad", [{"species": "carp"}, {"lakeId": "Nowhere|XX"}, {"year": 1999}, {"year": None}, {"quote": ""}, {"observation": " "}])
def test_bad_claims_are_refused(bad):
    with pytest.raises(SystemExit):
        score(LAKES, [claim(LAKES[0]["lakeId"]) | bad], checks())


def test_repeated_claim_and_incomplete_check_are_refused():
    i = LAKES[0]["lakeId"]
    with pytest.raises(SystemExit):
        score(LAKES, [claim(i), claim(i)], checks())
    with pytest.raises(SystemExit):
        score(LAKES, [claim(i)], checks()[1:])


def test_result_names_no_lake():
    ids = [x["lakeId"] for x in LAKES]
    text = json.dumps(score(LAKES, [claim(i) for i in ids], checks([found(i) for i in ids])))
    assert not any(i in text for i in ids)
