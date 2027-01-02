"""The builder of Depth's new candidate release (DEPTH-OWN-CURVE-1 curves), on synthetic lakes. No real image is used; nothing leaves this machine."""
import copy
import json
import os
import sys

import pytest

from depth_research import dated_image as D
from depth_research import own_curve as O
from depth_research import own_curve_release as B
from test_own_curve import bowl, disc, shots

P = O.protocol()
M = P["measure"]


def cal(np, **kw):
    return [i for i in shots(np, **kw) if "level" in i]


def test_the_release_curve_is_the_one_the_passed_test_builds_from_every_year():
    np = pytest.importorskip("numpy")
    s = shots(np, ((3.2, "2030"),))                                                              # a counted image of a year no calibration image has
    want = O.measure_lake(disc(np), O.blind(s, P, 100.0), M, 20)["images"]["primary"][0]["curve"]     # as the counted run called it
    got = B.lake_curve(disc(np), cal(np), 100.0, P, 20)
    assert got["curve"] == [[float(x), float(y)] for x, y in want] and got["stepsFt"] == [0.0, 1.5, 6.0, 12.0]
    assert got["imagesPerLevel"] == {"0": 4, "1.5": 2, "6": 2, "12": 2} and got["imageYears"] == ["2018", "2019", "2020", "2021"]


def test_counted_steps_never_calibrate_and_the_probe_is_not_an_image():
    np = pytest.importorskip("numpy")
    base = B.lake_curve(disc(np), cal(np), 100.0, P, 20)
    extra = [dict(bowl(3.0, np, seed=70), id="x3", date="2022-05-01", step=3.0, level=97.0)]      # a counted step, even with its level
    assert B.lake_curve(disc(np), cal(np) + extra, 100.0, P, 20) == base


def test_the_first_pool_image_dropped_by_the_image_rules_does_not_lose_the_lake():
    np = pytest.importorskip("numpy")
    s = cal(np)
    s[0].update(swir=np.full((161, 161), 2200, "uint16"), green=np.full((161, 161), 1400, "uint16"), scl=np.full((161, 161), 5, "uint16"))   # smoke marked clear
    got = B.lake_curve(disc(np), s, 100.0, P, 20)
    assert "curve" in got and got["imagesPerLevel"]["0"] == 3


def test_too_few_good_pool_images_is_named_as_such_not_as_too_few_levels():
    np = pytest.importorskip("numpy")
    s = cal(np)
    pools = [i for i in s if i["step"] == 0]
    for i in pools[:2]:                                                                          # 4 at pool, 2 of them cloud: only 2 good, 3 needed
        i.update(scl=np.full((161, 161), 9, "uint16"))
    got = B.lake_curve(disc(np), s, 100.0, P, 20)
    assert got["noAnswer"] == "OWN_CURVE_TOO_FEW_POOL_IMAGES"
    assert B.lake_curve(disc(np), [i for i in cal(np) if i["step"] in (0, 6)], 100.0, P, 20)["noAnswer"] == "OWN_CURVE_TOO_FEW_KNOWN_LEVELS"


@pytest.mark.parametrize("make,why", [
    (lambda np: cal(np), "OWN_CURVE_SHORE_TOO_STEEP"),                                           # with the rule at 3% per foot (this bowl dries 2%)
    (lambda np: [i for i in cal(np) if i["step"] in (0, 6)], "OWN_CURVE_TOO_FEW_KNOWN_LEVELS"),
    (lambda np: cal(np)[2:], "OWN_CURVE_TOO_FEW_POOL_IMAGES"),
])
def test_a_lake_the_test_would_not_read_gets_no_answer(make, why):
    np = pytest.importorskip("numpy")
    p = copy.deepcopy(P)
    if why == "OWN_CURVE_SHORE_TOO_STEEP":
        p["measure"]["minRisePerFt"] = 0.03
    assert B.lake_curve(disc(np), make(np), 100.0, p, 20)["noAnswer"] == why


def test_the_locked_steepness_rule_reads_this_bowl():
    np = pytest.importorskip("numpy")
    assert "curve" in B.lake_curve(disc(np), cal(np), 100.0, P, 20)                             # 2% per foot against 0.5%


def test_a_doubtful_pool_area_drops_an_outline_lake_and_flags_a_table_lake():
    e = {"curve": [[0, 0], [1.5, 0.03], [6, 0.12]], "poolKm2": 13.0}
    assert B.pool_area_rule(e, {"km2": 10.0, "from": "outline"}, P)["noAnswer"] == "OWN_CURVE_POOL_AREA_DOUBTFUL"
    assert B.pool_area_rule(e, {"km2": 10.0, "from": "table"}, P)["flagged"]
    assert "flagged" not in B.pool_area_rule(e, {"km2": 12.0, "from": "outline"}, P)


def test_the_release_holds_only_lakes_with_a_curve_and_verifies(tmp_path):
    np = pytest.importorskip("numpy")
    good = B.pool_area_rule(B.lake_curve(disc(np), cal(np), 100.0, P, 20), {"km2": 1.1, "from": "table"}, P)
    rec = {"lakeId": "A|XX", "shiftPossible": True, "reference": {"poolFt": 100.0, "basis": "fullPool"}, "datum": {"status": "SAME_SOURCE"}, "evidence": {"tier": "D"}}
    base = {"candidates": [rec, dict(rec, lakeId="B|XX"), dict(rec, lakeId="C|XX", reference={"poolFt": 100.0, "basis": "seriesMedian"})]}
    cands, curves = B.release_docs({"A|XX": good, "B|XX": {"noAnswer": "OWN_CURVE_SHORE_TOO_STEEP"}, "C|XX": good, "D|XX": good}, base, P, "t.1")
    assert [c["lakeId"] for c in cands["candidates"]] == ["A|XX"] and cands["candidates"][0]["referenceZones"]["kind"] == "own-image-curve"
    assert curves["noAnswer"] == {"B|XX": "OWN_CURVE_SHORE_TOO_STEEP", "C|XX": "CANDIDATE_REFERENCE_NOT_A_VERIFIED_FULL_POOL", "D|XX": "NOT_IN_CANDIDATE_MANIFEST"}
    assert curves["credit"] == "Contains modified Copernicus Sentinel data" and base["candidates"][0].get("referenceZones") is None      # the base is not touched
    (tmp_path / "rel").mkdir()
    B.write_release(str(tmp_path / "rel"), cands, curves, "depth-knowledge-own-curve-candidate-test.1")
    K = B._runtime().__name__ and __import__("depth_brain.knowledge", fromlist=["x"])
    k = K.load_own_curve(str(tmp_path / "rel"))
    assert not k.approved and list(K.own_curves(k)) == ["A|XX"]


def test_a_curve_that_dips_is_listed_without_an_answer():
    dip = {"curve": [[0.0, 0.0], [1.5, -0.005], [6.0, 0.05]], "poolKm2": 1.0}
    rec = {"lakeId": "A|XX", "shiftPossible": True, "reference": {"poolFt": 100.0, "basis": "fullPool"}, "datum": {"status": "SAME_SOURCE"}}
    cands, curves = B.release_docs({"A|XX": dip}, {"candidates": [rec]}, P, "t.1")
    assert curves["noAnswer"] == {"A|XX": "OWN_CURVE_DIPS"} and not curves["lakes"] and not cands["candidates"]
    assert list(curves["rulesAddedAfterTheTest"]) == ["OWN_CURVE_DIPS"] and "OWN_CURVE_DIPS" not in curves["rules"]      # the file itself says so


def test_the_builder_never_writes_into_the_repository(tmp_path):
    with pytest.raises(SystemExit, match="outside the repository"):
        B.build(str(tmp_path), "depth-knowledge-own-curve-candidate-test.1", os.path.join(B.RUNTIME, "knowledge"))


def test_the_builder_never_touches_the_pinned_measuring_code():
    src = open(B.__file__, encoding="utf-8").read()
    assert "def measure_lake" not in src and "O.measure_lake(" in src
    O.check_code(P)                                                                              # own_curve.py and its helpers still hash as registered
