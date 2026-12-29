"""VEG-AWAY-1 (amendment A11) on made-up lakes only: both answers to both owner questions, the selection rule, the truth reader and the single run."""
import copy
import datetime as dt
import json
import os
import sqlite3
import struct
import subprocess
import sys

import numpy as np
import pytest

from vegetation_brain import observer as O
from vegetation_research import away_test as T
from vegetation_research import holdout as H
from vegetation_research import validation as V

P = T.protocol()
VERSIONS = {(a, b): T.version(T.with_answers(P, a, b)) for a in (False, True) for b in (False, True)}
STRICT, POOLED, STRICT_WATER, POOLED_WATER = (VERSIONS[k] for k in ((False, False), (True, False), (False, True), (True, True)))


# ---- the frozen protocol
def test_every_existing_mark_is_unchanged():
    m = P["marks"]
    assert (m["minPrecision"], m["minRecall"], m["judgedLakeMinPositives"]) == (V.PARTIAL_MIN_PRECISION, V.PARTIAL_MIN_RECALL, V.PARTIAL_MIN_POSITIVE_CELLS_PER_LAKE)
    assert (m["maxOpenWaterFalseShare"], m["minF1LowerBound"]) == (V.PARTIAL_MAX_FPR, V.PARTIAL_MIN_F1_LOWER)
    assert P["sample"]["minJudgedLakes"] >= V.PARTIAL_MIN_TRUTH_LAKES
    assert (P["looks"]["windowDays"], P["looks"]["max"]) == (O.C.PERSISTENCE_WINDOW_DAYS, 5)


def test_the_plan_text_carries_the_hash_of_these_rules():
    with open(os.path.join(T.HERE, "records", "VEGETATION_VALIDATION_PREREGISTRATION.md"), encoding="utf-8") as fh:
        assert T.rules_sha256(P) in fh.read()


def test_the_rules_hash_ignores_the_answers_and_nothing_else():
    assert T.rules_sha256(T.with_answers(P, True, False)) == T.rules_sha256(P)
    q = copy.deepcopy(P)
    q["marks"]["minRecall"] = 0.6
    assert T.rules_sha256(q) != T.rules_sha256(P)


@pytest.mark.parametrize("answers", [(None, None, "x"), (True, None, "x"), (None, False, "x"), ("yes", True, "x"), (1, 0, "x"), (True, True, None), (True, True, "")])
def test_a_missing_or_unclear_answer_is_never_read_as_yes_or_no(answers):
    q = copy.deepcopy(P)
    q["ownerAnswers"] = dict(zip(P["ownerAnswers"], answers))
    with pytest.raises(T.NotReady):
        T.version(q)


def test_no_twice_is_the_existing_stricter_version_and_each_claim_says_what_it_covers():
    assert STRICT == {"together": False, "plants": "floating"}
    assert len({T.claim(v) for v in VERSIONS.values()}) == 4
    assert "floating plants" in T.claim(STRICT) and "on each lake" in T.claim(STRICT) and "water plants" in T.claim(POOLED_WATER) and "together" in T.claim(POOLED_WATER)


# ---- the verdict
def lake(name="a", floating=(40, 36), standing=(0, 0), false=1, none=2000, flagged_extra=0, kind="plants"):
    """floating / standing: (spots that can be scored, spots found)."""
    def cls(pos, found):
        return {"all": pos * 3, "awayFromShore": pos + 1, "scorable": pos, "found": found, "byShore": [0, 0, pos, 0, 0, 0, 0, 0]}
    marked = floating[1] + standing[1] + false + flagged_extra
    return {"lake": name, "kind": kind, "counts": {
        "known": none + floating[0] + standing[0], "flagged": marked, "detectorCells": marked, "none": none, "falseMarks": false, "faintMarks": 0, "looks": 4,
        "noneByShore": [0, 0, none, 0, 0, 0, 0, 0], "falseByShore": [0, 0, false, 0, 0, 0, 0, 0], T.FLOATING: cls(*floating),
        T.WATER_PLANTS: cls(floating[0] + standing[0], floating[1] + standing[1]), "standing": standing[0], "standingMarked": standing[1]}}


def fleet(*special, n=30):
    return [*special, *(lake(f"l{i}") for i in range(n - len(special)))]


def verdicts(rows):
    return {k: T.verdict(rows, P, v)["verdict"] for k, v in VERSIONS.items()}


def test_good_lakes_pass_every_version():
    assert set(verdicts(fleet()).values()) == {"PASS"}


def test_question_1_only_moves_the_found_mark():
    r = verdicts(fleet(lake("missed", floating=(40, 24))))            # found 60 % on one lake, about 90 % overall
    assert r == {(False, False): "FAIL", (False, True): "FAIL", (True, False): "PASS", (True, True): "PASS"}
    r = verdicts(fleet(lake("wrong", false=20)))                      # right 64 % on one lake: fails whatever the answers
    assert set(r.values()) == {"FAIL"}
    assert set(verdicts([lake(f"l{i}", floating=(40, 27)) for i in range(30)]).values()) == {"FAIL"}   # 67.5 % overall


def test_question_2_counts_standing_plants_in_what_must_be_found():
    rows = [lake(f"l{i}", standing=(40, 10)) for i in range(30)]      # floating found 90 %, standing 25 %
    r = verdicts(rows)
    assert r == {(False, False): "PASS", (True, False): "PASS", (False, True): "FAIL", (True, True): "FAIL"}
    assert T.verdict(rows, P, POOLED_WATER)["marks"]["found, all lakes"] == "MISSED"


def test_the_overall_right_mark_can_be_the_only_one_missed():
    """Every judged lake is right 98 % of the time; the false marks sit on lakes too small to be judged alone."""
    rows = [*(lake(f"l{i}", floating=(40, 40)) for i in range(30)), *(lake(f"low{i}", floating=(0, 0), false=59, none=10000, kind="low") for i in range(10))]
    for v in VERSIONS.values():
        res = T.verdict(rows, P, v)
        assert res["pooled"]["precision"] == pytest.approx(0.66, abs=0.005) and res["verdict"] == "FAIL"
        assert [k for k, s in res["marks"].items() if s != "MET"] == ["right, all lakes"]


def test_the_marks_are_met_exactly_at_their_limits_and_missed_just_past_them():
    def marks(**kw):
        return T.verdict([lake(f"l{i}", **kw) for i in range(30)], P, STRICT)["marks"]
    at = marks(floating=(40, 28), false=7, none=350)                  # right 28 of 35, found 28 of 40, open water 7 of 350
    assert {k: s for k, s in at.items() if k != "F1 lower bound"} == dict.fromkeys(["right, all lakes", "found, all lakes", "right, each judged lake", "open water", "found, each judged lake"], "MET")
    assert marks(floating=(40, 28), false=8)["right, all lakes"] == "MISSED" and marks(floating=(1000, 699))["found, all lakes"] == "MISSED"
    assert marks(floating=(40, 28), false=7, none=349)["open water"] == "MISSED"


def test_a_lake_is_judged_from_exactly_30_spots():
    for n, judged in ((29, 0), (30, 1), (31, 1)):
        assert len(T.verdict([lake(floating=(n, n))], P, STRICT)["judgedLakes"]) == judged


def test_open_water_mark():
    rows = [lake(f"l{i}", false=8, none=390) for i in range(40)]      # right 82 %, open water 2.05 %
    assert T.verdict(rows, P, POOLED)["marks"]["open water"] == "MISSED" and T.verdict(rows, P, POOLED)["verdict"] == "FAIL"


def test_a_judged_lake_with_nothing_marked_misses_and_is_not_skipped():
    res = T.verdict(fleet(lake("blank", floating=(40, 0), false=0)), P, POOLED)
    assert res["marks"]["right, each judged lake"] == "MISSED" and res["verdict"] == "FAIL"
    assert res["judgedLakes"][0]["precision"] is None


def test_lakes_under_30_spots_are_not_judged_alone_but_still_count():
    res = T.verdict(fleet(lake("small", floating=(29, 0))), P, STRICT)
    assert res["verdict"] == "PASS" and res["pooled"]["positives"] == 29 + 29 * 40


def test_a_small_sample_never_passes_and_never_hides_a_miss():
    assert T.verdict(fleet(n=7), P, STRICT)["verdict"] == "INCONCLUSIVE"
    assert T.verdict(fleet(lake("missed", floating=(40, 24)), n=7), P, STRICT)["verdict"] == "FAIL"
    few = T.verdict([*(lake(f"l{i}") for i in range(7)), *(lake(f"s{i}", floating=(5, 5), false=0) for i in range(20))], P, STRICT)
    assert few["verdict"] == "INCONCLUSIVE" and not few["sample"]["judgedLakes"]["ok"] and few["sample"]["lakesRead"]["ok"]
    assert T.verdict([], P, STRICT)["verdict"] == "INCONCLUSIVE"
    assert T.verdict([{"lake": "x", "kind": "plants", "counts": None}], P, STRICT)["verdict"] == "INCONCLUSIVE"


def test_a_low_f1_bound_on_a_small_sample_is_not_called_a_miss(monkeypatch):
    monkeypatch.setattr(T, "f1_lower_bound", lambda *a: 0.5)
    assert T.verdict(fleet(n=7), P, STRICT)["verdict"] == "INCONCLUSIVE" and T.verdict(fleet(), P, STRICT)["verdict"] == "FAIL"


def test_f1_bound_matches_the_a10_way_of_computing_it():
    counts = [r["counts"] for r in [lake(floating=(40, 20 + i % 20), false=i % 7) for i in range(25)] + [lake(floating=(0, 0), false=0)]]
    rng = np.random.default_rng(5)
    slow = [T.rates([counts[i] for i in rng.integers(0, len(counts), len(counts))], T.FLOATING)["f1"] for _ in range(300)]
    assert T.f1_lower_bound(counts, T.FLOATING, 300, 5) == pytest.approx(float(np.quantile(slow, .025)), abs=1e-12)


def test_the_report_shows_the_shoreline_the_trees_and_the_existing_gates_beside_the_verdict():
    rows = fleet(lake("missed", floating=(40, 24)), lake("low", floating=(0, 0), false=100, none=1000, kind="low"), {"lake": "unread", "kind": "plants", "counts": None})
    rep = T.report(rows, P, POOLED)
    b = rep["besideTheVerdict"]
    assert b["wholeLakeFoundShare"] == pytest.approx(rep["pooled"]["recall"] / 3) and b["plantCellsNotScorable"] == pytest.approx(2 / 3)
    assert b["plantCellsAwayFromShoreButUnreadable"] == 29 and b["lakesNotRead"] == ["unread"] and b["lowPlantLakesOver2pct"] == ["low"]
    assert rep["existingSection5Gates"]["a_cell_pr"] == "FAIL"        # the looser found mark never turns into a pass of the existing gate
    assert rep["existingSection5Gates"]["c_nla"] == "NOT_TESTABLE"
    assert any("tree" in d for d in rep["disclosures"]) and any("shore" in d for d in rep["disclosures"])
    assert "verdict" not in rep["otherWordingNumbersOnlyNoVerdict"]
    json.dumps(rep)


def test_the_other_wording_is_labelled_with_its_own_name_and_numbers():
    rows = [lake(f"l{i}", standing=(40, 10)) for i in range(30)]      # floating 40 spots a lake, water plants 80
    for v, name, spots in ((STRICT, "water plants", 80), (POOLED, "water plants", 80), (STRICT_WATER, "floating plants", 40), (POOLED_WATER, "floating plants", 40)):
        other = T.report(rows, P, v)["otherWordingNumbersOnlyNoVerdict"]
        assert (other["wording"], other["positives"]) == (name, spots * 30)


def test_shore_matched_share_weights_open_water_by_where_the_plants_are():
    r = lake()
    r["counts"].update(noneByShore=[0, 0, 100, 0, 0, 0, 0, 900], falseByShore=[0, 0, 10, 0, 0, 0, 0, 0], none=1000, falseMarks=10)
    assert T.report([r], P, POOLED)["besideTheVerdict"]["openWaterFalseShareShoreMatched"] == pytest.approx(0.1)


def test_pass_chance_uses_the_real_verdict():
    out = T.pass_chance(fleet(), P, STRICT, 30, 0, draws=20)
    assert out["PASS"] == 1.0 and out["INCONCLUSIVE"] == 0.0
    assert T.pass_chance(fleet(), P, STRICT, 7, 0, draws=20)["INCONCLUSIVE"] == 1.0


# ---- counting cells
def observation(state, interior=None):
    state = np.asarray(state, "int8")
    interior = np.ones(state.shape, bool) if interior is None else interior
    cells = O.CellScene(np.zeros(state.shape, "float32"), state, np.zeros(state.shape, "int8"), np.ones(state.shape, bool), interior, state.shape)
    return O._finish("SATELLITE_PERSISTENCE", "MEDIAN_OF_ACCEPTED", ["a"], dt.date(2020, 8, 1), cells, state, cells.reason, 3)


def shares(shape, **set_):
    out = {k: np.zeros(shape, "float32") for k in ("FLO", "EME", "SURFACE", "ANY")}
    for k, v in set_.items():
        out[k][:] = v
    return out


def test_cells_are_sorted_into_the_right_groups():
    state = [[2, 2, 2, 2, 1, 0]]                                      # 2 = plants, 1 = none seen, 0 = unknown
    s = shares((1, 6), FLO=[.9, 0, 0, 0, .6, .9], EME=[0, .7, 0, 0, 0, 0], SURFACE=[.9, .7, .1, 0, .6, .9], ANY=[.9, .7, .1, 0, .6, .9])
    c = T.count_cells(observation(state), s, np.full((1, 6), 100.0), P)
    assert c[T.FLOATING] == {"all": 3, "awayFromShore": 3, "scorable": 2, "found": 1, "byShore": [0, 0, 0, 0, 0, 2, 0, 0]}
    assert (c[T.WATER_PLANTS]["scorable"], c[T.WATER_PLANTS]["found"]) == (3, 2)
    assert (c["flagged"], c["none"], c["falseMarks"], c["faintMarks"], c["standing"], c["standingMarked"]) == (4, 1, 1, 1, 1, 1)


def test_spots_touching_the_shore_are_counted_but_never_scored():
    interior = np.array([[False, True, True, True]])
    c = T.count_cells(observation([[0, 2, 2, 2]], interior), shares((1, 4), FLO=1, SURFACE=1, ANY=1), np.full((1, 4), 40.0), P)
    assert (c[T.FLOATING]["all"], c[T.FLOATING]["awayFromShore"], c[T.FLOATING]["scorable"]) == (4, 3, 3)


def test_a_spot_touching_the_shore_is_never_scored_even_when_the_detector_has_an_answer_there():
    interior = np.array([[False, False, True, True, True, True]])
    s = shares((1, 6), FLO=[1, 0, 1, 1, 1, 0], SURFACE=[1, 0, 1, 1, 1, 0], ANY=[1, 0, 1, 1, 1, 0])
    c = T.count_cells(observation([[2, 2, 2, 2, 2, 2]], interior), s, np.full((1, 6), 40.0), P)
    assert (c["known"], c["flagged"], c["none"], c["falseMarks"]) == (4, 4, 1, 1)
    assert (c[T.FLOATING]["all"], c[T.FLOATING]["awayFromShore"], c[T.FLOATING]["scorable"], c[T.FLOATING]["found"]) == (4, 3, 3, 3)


def test_a_plant_spot_starts_at_exactly_half_and_open_water_ends_at_exactly_5_percent():
    v = [.499, .5, .501, .049, .05, .051]
    c = T.count_cells(observation([[2] * 6]), shares((1, 6), FLO=v, SURFACE=v, ANY=v), np.full((1, 6), 100.0), P)
    assert (c[T.FLOATING]["scorable"], c[T.WATER_PLANTS]["scorable"], c["none"], c["falseMarks"]) == (2, 2, 1, 1)
    e = T.count_cells(observation([[2] * 6]), shares((1, 6), EME=v, SURFACE=v, ANY=v), np.full((1, 6), 100.0), P)
    assert (e["standing"], e[T.FLOATING]["scorable"], e[T.WATER_PLANTS]["scorable"]) == (2, 0, 2)


def test_the_smaller_version_hides_a_lake_with_too_few_spots_and_that_counts_as_missed():
    obs, s = observation([[2, 2, 1, 1]]), shares((1, 4), FLO=1, SURFACE=1, ANY=1)
    seen, raw = (T.count_cells(obs, s, np.zeros((1, 4)), P, use_view=u) for u in (True, False))
    assert (seen[T.FLOATING]["found"], raw[T.FLOATING]["found"], seen[T.FLOATING]["scorable"]) == (0, 2, 4)
    assert seen["detectorCells"] == 2 and seen["flagged"] == 0


@pytest.mark.parametrize("scene_class", range(12))
def test_only_these_scene_classes_count_as_clear(tmp_path, scene_class):
    """2 dark, 4 plants, 5 bare, 6 water and 7 unclassified are clear; no data, saturated, shadow, clouds, cirrus (10) and snow are not."""
    np.savez(tmp_path / "a_2020-08-01.npz", scl=np.full((4, 4), scene_class, "uint8"))
    args = str(tmp_path), {"dow": "a", "ref": "2020-08-01"}, np.ones((4, 4), bool), P
    if scene_class in (2, 4, 5, 6, 7):
        assert len(T.checked_looks(*args)) == 1
    else:
        with pytest.raises(T.NotReady, match="0.00000 clear"):
            T.checked_looks(*args)


# ---- made-up survey, outlines and looks
shapely = pytest.importorskip("shapely")
pyproj = pytest.importorskip("pyproj")
pytest.importorskip("rasterio")
pytest.importorskip("scipy")
X0, Y0 = 400000.0, 5150000.0                                          # UTM 15N metres, inside Minnesota


def blob(g, srs=26915):
    return b"GP\x00\x01" + struct.pack("<i", srs) + shapely.to_wkb(g)


def survey(path, lakes):
    """lakes: dicts with dow, name, year, acres, floating, total, center, stands=[(kind, polygon)] and optional date, scope, method."""
    con = sqlite3.connect(path)
    con.execute("create table lake_plant_stands (dowlknum text, communitytype text, year real, survey_date text, Shape blob)")
    con.execute("create table flem_summary (dowlknum text, lake_name text, year int, float_acres real, total_acres real, lake_acres real, method text, "
                "survey_scope text, center_utm_x real, center_utm_y real)")
    for k in lakes:
        day = k.get("date", f"{k['year']}-08-01T00:00:00")
        con.executemany("insert into lake_plant_stands values (?,?,?,?,?)", [(k["dow"], t, k["year"], day, blob(g)) for t, g in k.get("stands", [("FLO", shapely.box(0, 0, 1, 1))])])
        con.execute("insert into flem_summary values (?,?,?,?,?,?,?,?,?,?)", (k["dow"], k["name"], k["year"], k["floating"], k["total"], k["acres"],
                    k.get("method", "EWR/Fisheries protocol"), k.get("scope", "Whole lake, all present communities"), *k.get("center", (X0, Y0))))
    con.commit()
    con.close()
    return str(path)


def rec(dow, **kw):
    return {"dow": dow, "name": f"Lake {dow}", "year": 2020, "acres": 300, "floating": 25, "total": 30, **kw}


def test_only_unopened_lakes_that_meet_the_fixed_rule_are_picked(tmp_path):
    rows = [rec("in"), rec("low", floating=0, total=1), rec("used"), rec("small", acres=124), rec("middling", floating=19), rec("old", year=2016),
            rec("early", date="2020-06-14T00:00:00"), rec("late", date="2020-10-01T00:00:00"), rec("gull", name="Upper GULL"), rec("partial", scope="Partial"),
            rec("other", method="Other"), rec("again", year=2019), rec("again", year=2021, floating=1), rec("apart", year=2017), rec("apart", year=2021),
            rec("wrongdate", date="2019-08-01T00:00:00"), rec("edge17", year=2017, acres=125, floating=20)]
    got = T.pick_lakes(survey(tmp_path / "s.gpkg", rows), {"used"}, P)
    assert {r["dow"]: r["kind"] for r in got} == {"in": "plants", "low": "low", "apart": "plants", "edge17": "plants"}
    assert next(r for r in got if r["dow"] == "apart")["year"] == 2021
    assert all(set(r) == {"dow", "name", "year", "ref", "center", "kind", "dnrAcres"} for r in got)     # no plant figure leaves the function
    assert [r["dow"] for r in got] == [r["dow"] for r in T.pick_lakes(str(tmp_path / "s.gpkg"), {"used"}, P)]


def test_a_lake_surveyed_again_within_three_years_is_left_out_for_that_reason_alone(tmp_path):
    rows = []
    for gap in (1, 3, 4):                                             # both surveys qualify on their own, so only the gap can exclude the lake
        rows += [rec(f"gap{gap}", year=2022 - gap), rec(f"gap{gap}", year=2022)]
    rows += [rec("before", year=2015), rec("before", year=2018), rec("after", year=2019), rec("after", year=2022, scope="Partial")]
    assert {r["dow"] for r in T.pick_lakes(survey(tmp_path / "s.gpkg", rows), set(), P)} == {"gap4"}


def test_a_low_plant_lake_has_little_of_any_plant_not_only_of_floating_plants(tmp_path):
    rows = [rec("under", floating=0, total=2.9), rec("limit", floating=0, total=3), rec("reeds", floating=0, total=100)]                # 1 % of 300 acres is 3
    assert {r["dow"]: r["kind"] for r in T.pick_lakes(survey(tmp_path / "s.gpkg", rows), set(), P)} == {"under": "low"}


def test_a_sister_basin_of_a_used_lake_is_not_fresh(tmp_path):
    g = survey(tmp_path / "s.gpkg", [rec("99000101"), rec("99000102"), rec("99000201"), rec("99100102")])
    assert {r["dow"] for r in T.pick_lakes(g, {"99000102"}, P)} == {"99000201", "99100102"}
    assert len(T.pick_lakes(g, set(), P)) == 4                        # two basins of one unused lake are both fresh


def test_stand_shares_overlap_kind_and_year(tmp_path):
    b = (X0, Y0, X0 + 200, Y0 + 100)                                  # 4 x 2 cells
    here = shapely.box(X0, Y0 + 50, X0 + 50, Y0 + 100)
    g = survey(tmp_path / "s.gpkg", [rec("a", stands=[("FLO", here), ("FLO", here), ("EME", shapely.box(X0 + 25, Y0 + 50, X0 + 75, Y0 + 100)),
                                                    ("SUB", shapely.box(X0 + 100, Y0, X0 + 150, Y0 + 50))]), rec("a", year=2012, stands=[("FLO", shapely.box(*b))])])
    s = T.survey_shares(g, {"dow": "a", "year": 2020}, b, "EPSG:26915", (2, 4))
    assert s["FLO"][0].tolist() == pytest.approx([1, 0, 0, 0]) and s["EME"][0].tolist() == pytest.approx([.5, .5, 0, 0], abs=.05)
    assert s["SURFACE"][0].tolist() == pytest.approx([1, .5, 0, 0], abs=.05)                 # overlapping stands are not added up
    assert s["SURFACE"][1, 2] == 0 and s["ANY"][1, 2] == pytest.approx(1)                    # submerged plants are never "surface" nor "no plants"


def outlines(path, boxes):
    """Like the real NHD file: longitude and latitude (EPSG:4269), with an R-tree."""
    tf = pyproj.Transformer.from_crs(26915, 4269, always_xy=True)
    boxes = [(shapely.transform(shapely.segmentize(g, 100), lambda a: np.column_stack(tf.transform(a[:, 0], a[:, 1]))), ft) for g, ft in boxes]
    con = sqlite3.connect(path)
    con.execute("create table NHDWaterbody (fid integer primary key, SHAPE blob, FType int)")
    con.execute("create table gpkg_geometry_columns (table_name text, column_name text, srs_id int)")
    con.execute("insert into gpkg_geometry_columns values ('NHDWaterbody','SHAPE',4269)")
    con.execute("create virtual table rtree_NHDWaterbody_SHAPE using rtree(id, minx, maxx, miny, maxy)")
    for i, (g, ft) in enumerate(boxes, 1):
        con.execute("insert into NHDWaterbody values (?,?,?)", (i, blob(g, 4269), ft))
        con.execute("insert into rtree_NHDWaterbody_SHAPE values (?,?,?,?,?)", (i, g.bounds[0], g.bounds[2], g.bounds[1], g.bounds[3]))
    con.commit()
    con.close()
    return str(path)


def acres(g):
    return g.area / 4046.86


def test_outlines_by_centre_then_by_stands_and_misfits_are_dropped_not_replaced(tmp_path):
    sq = [shapely.box(X0 + i * 5000, Y0, X0 + i * 5000 + 1200, Y0 + 1200) for i in range(4)]
    rows = [rec("centre", acres=acres(sq[0]), center=(X0 + 600, Y0 + 600)), rec("stands", acres=acres(sq[1]), center=(X0 + 4000, Y0), stands=[("FLO", shapely.box(X0 + 5100, Y0 + 100, X0 + 5200, Y0 + 200))]),
            rec("misfit", acres=acres(sq[2]) * 2, center=(X0 + 10600, Y0 + 600)), rec("river", acres=acres(sq[3]), center=(X0 + 15600, Y0 + 600), stands=[("FLO", sq[3])])]
    g = survey(tmp_path / "s.gpkg", rows)
    done = T.add_outlines(T.pick_lakes(g, set(), P), g, outlines(tmp_path / "n.gpkg", [(sq[0], 390), (sq[1], 436), (sq[2], 390), (sq[3], 460)]), str(tmp_path), .3)
    assert {r["dow"]: r.get("dropped") for r in done} == {"centre": None, "stands": None, "misfit": "area differs", "river": "no outline"}
    m = np.load(tmp_path / "centre_mask.npz")
    assert abs(m["mask"].sum() - 120 * 120) <= 240 and str(m["crs"]) == "EPSG:32615"
    assert {r["dow"] for r in T.lake_list(str(tmp_path))} == {"centre", "stands"}


def plant_block(x, y):
    return shapely.box(x + 300, y + 300, x + 600, y + 600)             # 36 cells, 300 m from any shore


def looks(folder, dow, plants, days=("2020-07-25", "2020-08-01", "2020-08-08"), water_nir=100):
    z = np.load(f"{folder}/{dow}_mask.npz")
    from rasterio.features import rasterize
    from rasterio.transform import from_origin
    b = z["bounds"]
    m = rasterize([(plants, 1)], out_shape=z["mask"].shape, transform=from_origin(b[0], b[3], 10, 10), dtype="uint8").astype(bool) if plants else np.zeros(z["mask"].shape, bool)
    for d in days:
        np.savez(f"{folder}/{dow}_{d}.npz", scl=np.where(m, 4, 6).astype("uint8"), red=np.where(m, 300, 200).astype("uint16"), nir=np.where(m, 3000, water_nir).astype("uint16"),
                 swir=np.where(m, 1200, 50).astype("uint16"), boa=[True], baseline=["04.00"])
    with open(f"{folder}/bytes_{dow}.json", "w") as fh:
        json.dump({"bytes": 1e9}, fh)


class Issue:
    """Stands in for Sector_Ops #51."""
    def __init__(self):
        self.comments = []

    def post(self, text, _p=None):
        t = dt.datetime.now(dt.timezone.utc).isoformat()
        self.comments.append({"id": len(self.comments) + 1, "body": text, "created_at": t, "updated_at": t, "html_url": "x"})

    def gh(self, _path):
        return json.dumps(self.comments)


@pytest.fixture
def ready(tmp_path, monkeypatch):
    """A whole made-up research home: five lakes, one already used; answers given; anchor posted; lakes selected; looks in place."""
    root = tmp_path / "home"
    (root / "analysis").mkdir(parents=True)
    sq = {f"l{i}": (X0 + i * 5000, Y0) for i in range(5)}
    box = {k: shapely.box(x, y, x + 1500, y + 1500) for k, (x, y) in sq.items()}
    survey(root / "s.gpkg", [rec(k, acres=acres(box[k]), center=(x + 700, y + 700), stands=[("FLO", plant_block(x, y))]) for k, (x, y) in sq.items()])
    outlines(tmp_path / "n.gpkg", [(g, 390) for g in box.values()])
    import zipfile
    with zipfile.ZipFile(root / "n.zip", "w") as z:
        z.write(tmp_path / "n.gpkg", "n.gpkg")
    (root / "used.json").write_text(json.dumps([{"dow": "l4"}]))
    p = T.with_answers(P, True, False)
    p.update(protocolId="VEG-AWAY-TEST", usedLakeLists={"used.json": H.sha256_file(str(root / "used.json"))}, fetchScripts={}, sealDir="validation/x")
    p["scorerSha256"] = H.sha256_file(T.__file__)                      # these tests are about the steps; the real pins have their own tests
    p["candidate"].update(observerFingerprint=H.observer_fingerprint(), viewSha256=H.sha256_file(T.view_module.__file__))
    p["truth"].update(id="made-up", path="s.gpkg", sha256=H.sha256_file(str(root / "s.gpkg")))
    p["outlines"].update(path="n.zip", member="n.gpkg", sha256=H.sha256_file(str(root / "n.zip")))
    p["sample"] = {"minLakesRead": 4, "minJudgedLakes": 4, "minPositiveCells": 100, "minNoPlantCells": 1000}
    monkeypatch.setattr(T, "PROTOCOL_PATH", str(tmp_path / "p.json"))
    (tmp_path / "p.json").write_text(json.dumps(p))
    issue = Issue()
    monkeypatch.setattr(T, "trail", issue.post)
    monkeypatch.setattr(T, "clean_tree", lambda: True)
    monkeypatch.delenv("SECTOR_RESEARCH_ROOT", raising=False)
    monkeypatch.syspath_prepend(os.path.join(T.REPO, "tools", "research"))
    from protocol_run_ledger import Ledger
    led = Ledger(root, "VEG-AWAY-TEST", H.sha256_file(T.PROTOCOL_PATH), result_steps=T.RESULT_STEPS, gh=issue.gh, repo=T.REPO)
    return p, str(root), led, issue, sq, str(tmp_path / "out")


def prepare(ready, monkeypatch, plants=True):
    p, root, led, issue, sq, _ = ready
    issue.post(led.post_anchor_text())
    T.select(p, root, led)
    for r in T.lake_list(T.work_folder(root, p)):
        looks(T.work_folder(root, p), r["dow"], plant_block(*sq[r["dow"]]) if plants else None)


def test_the_single_run_end_to_end(ready, monkeypatch, capsys):
    p, root, led, issue, _, out = ready
    prepare(ready, monkeypatch)
    assert "picked 4, kept 4" in capsys.readouterr().out               # the used lake is not picked
    res = T.score(p, root, out, led)
    assert res["verdict"] == "PASS" and res["pooled"]["positives"] == 4 * 36 and res["pooled"]["falseMarks"] == 0 and res["pooled"]["recall"] == 1
    assert json.load(open(os.path.join(out, "result.json")))["verdict"] == "PASS"
    seal = json.load(open(os.path.join(root, "validation", "x", "made-up.seal.json")))
    assert seal["status"] == "COMPLETED" and seal["params"]["answers"]["Q1_foundMarkOnAllLakesTogether"] is True
    assert [c["body"].split()[1] for c in issue.comments] == ["anchor:", "start:", "result:"] and led.first("score", "primary")["result"] == {"verdict": "PASS"}
    with pytest.raises(T.NotReady, match="runs once"):
        T.score(p, root, out + "2", led)


def test_a_start_comment_that_was_taken_despite_an_error_is_not_posted_twice(ready, monkeypatch):
    p, root, led, issue, _, out = ready
    prepare(ready, monkeypatch)

    def flaky(text, _p):
        issue.post(text)
        if text.startswith("Run start:"):
            raise subprocess.CalledProcessError(1, "gh")
    monkeypatch.setattr(T, "trail", flaky)
    assert T.score(p, root, out, led)["verdict"] == "PASS"
    assert sum(c["body"].startswith("Run start:") for c in issue.comments) == 1 and led.counts("score", "primary")


def test_missed_plants_fail(ready, monkeypatch):
    p, root, led, _, _, out = ready
    prepare(ready, monkeypatch, plants=False)
    assert T.score(p, root, out, led)["verdict"] == "FAIL"


def test_too_few_readable_lakes_stops_before_the_survey_or_the_public_start(ready, monkeypatch):
    p, root, led, issue, _, out = ready
    prepare(ready, monkeypatch)
    p["sample"]["minLakesRead"] = 5
    monkeypatch.setattr(T, "run_sealed", lambda *a: pytest.fail("the survey was opened"))
    with pytest.raises(T.NotReady, match="survey stays closed"):
        T.score(p, root, out, led)
    assert not os.path.exists(os.path.join(root, "validation")) and len(issue.comments) == 1 and not os.path.exists(out)


def test_the_seal_is_written_before_the_survey_is_read_and_a_crash_after_it_spends_the_test(ready, monkeypatch):
    p, root, led, _, _, out = ready
    prepare(ready, monkeypatch)
    seal = os.path.join(root, "validation", "x", "made-up.seal.json")

    def crash(*a, **k):
        assert json.load(open(seal))["status"] == "STARTED"
        raise RuntimeError("stopped")
    monkeypatch.setattr(T, "score_lakes", crash)
    with pytest.raises(RuntimeError, match="stopped"):
        T.score(p, root, out, led)
    assert led.entries()[-1]["status"] != "ABORTED_BEFORE_RESULT"
    with pytest.raises(T.NotReady, match="runs once"):
        T.score(p, root, out + "2", led)


def refused(ready, monkeypatch, match):
    """The run refuses with this reason, before the public start, the seal or the output folder."""
    p, root, led, issue, _, out = ready
    with monkeypatch.context() as m:
        m.setattr(T, "run_sealed", lambda *a: pytest.fail("the survey was opened"))
        with pytest.raises(T.NotReady, match=match):
            T.score(p, root, out, led)
    assert not os.path.exists(os.path.join(root, "validation")) and len(issue.comments) == 1 and not os.path.exists(out)


def test_images_outside_the_protocol_are_refused_not_used(ready, monkeypatch):
    p, root, led, _, sq, out = ready
    prepare(ready, monkeypatch)
    folder, block = T.work_folder(root, p), plant_block(*sq["l1"])
    five = ("2020-07-11", "2020-07-25", "2020-08-01", "2020-08-08", "2020-08-22")          # 21 days before and after the survey are both allowed
    looks(folder, "l1", block, five)
    looks(folder, "l1", block, ("2020-08-15",))
    refused(ready, monkeypatch, "l1: 6 images, the protocol allows 5")
    os.remove(f"{folder}/l1_2020-08-15.npz")

    os.rename(f"{folder}/l1_2020-08-22.npz", f"{folder}/l1_2020-08-23.npz")
    refused(ready, monkeypatch, "l1_2020-08-23.npz: 22 days")
    os.rename(f"{folder}/l1_2020-08-23.npz", f"{folder}/l1_2020-08-22.npz")

    f, mask = f"{folder}/l1_2020-08-01.npz", np.load(f"{folder}/l1_mask.npz")["mask"]
    was, inside = dict(np.load(f)), np.argwhere(mask)
    for cloudy, ok in ((len(inside) // 2 + 1, False), (len(inside) // 2, True)):
        scl = was["scl"].copy()
        scl[tuple(inside[:cloudy].T)] = 9
        np.savez(f, **{**was, "scl": scl, "clear": 1.0})             # the stored figure is not trusted
        if ok:
            assert len(T.checked_looks(folder, {"dow": "l1", "ref": "2020-08-01"}, mask, p)) == 5
        else:
            refused(ready, monkeypatch, r"l1_2020-08-01.npz: 0 days from the survey and 0\.4999\d clear")
    np.savez(f, **was)
    assert T.score(p, root, out, led)["verdict"] == "PASS"


def test_a_download_over_the_cap_or_without_a_record_is_refused(ready, monkeypatch):
    p, root, led, _, _, out = ready
    prepare(ready, monkeypatch)
    folder = T.work_folder(root, p)
    records = [os.path.join(folder, f) for f in os.listdir(folder) if f.startswith("bytes_")]
    with open(records[0], "w") as fh:
        json.dump({"bytes": 3e9 + 1}, fh)                             # with 3 x 1 GB beside it: one byte over 6 GB
    refused(ready, monkeypatch, "the protocol allows 6")
    for f in records:
        os.remove(f)
    refused(ready, monkeypatch, "no download record")
    with open(records[0], "w") as fh:
        json.dump({"bytes": 6e9}, fh)
    assert T.score(p, root, out, led)["verdict"] == "PASS"


def test_uncommitted_changes_or_an_output_folder_in_the_repository_stop_the_run(ready, monkeypatch, tmp_path):
    p, root, led, issue, sq, out = ready
    prepare(ready, monkeypatch)
    monkeypatch.setattr(T, "clean_tree", lambda: False)
    refused(ready, monkeypatch, "working tree is not clean")
    monkeypatch.setattr(T, "clean_tree", lambda: True)
    (tmp_path / "repo").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "repo")
    monkeypatch.setattr(T, "REPO", str(tmp_path / "repo"))
    for inside in ("repo", "link"):
        refused((p, root, led, issue, sq, str(tmp_path / inside / "out")), monkeypatch, "outside the repository")


def test_clean_tree_sees_edits_and_new_files(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init")
    (tmp_path / "a").write_text("1")
    git("add", "a")
    git("commit", "-m", "x", "--no-gpg-sign")
    monkeypatch.setattr(T, "REPO", str(tmp_path))
    assert T.clean_tree()
    (tmp_path / "a").write_text("2")
    assert not T.clean_tree()
    (tmp_path / "a").write_text("1")
    (tmp_path / "b").write_text("new")
    assert not T.clean_tree()


def test_the_sealed_run_counts_what_the_smaller_version_shows_not_the_raw_detector(ready, monkeypatch):
    p, root, led, _, sq, out = ready
    prepare(ready, monkeypatch)
    x, y = sq["l1"]
    looks(T.work_folder(root, p), "l1", shapely.box(x + 300, y + 300, x + 400, y + 350))     # the detector sees 2 plant cells: under 3, the smaller version shows none
    res = T.score(p, root, out, led)
    c = next(r["counts"] for r in res["lakes"] if "(l1)" in r["lake"])
    assert (c["detectorCells"], c["flagged"], c[T.FLOATING]["found"]) == (2, 0, 0)
    assert res["besideTheVerdict"]["detectorCellsHiddenByTheView"] == 2 and res["pooled"]["found"] == 3 * 36


def test_the_plan_pins_this_exact_scorer():
    """Edit away_test.py and this fails until the pin, and so the rules hash in A11, is renewed. After anchoring neither may move."""
    assert P["scorerSha256"] == H.sha256_file(T.__file__)


@pytest.mark.parametrize("part, reason", [("scorer", "scorer"), ("detector", "detector or its"), ("view", "detector or its"), ("used", "used.json")])
def test_a_changed_scorer_detector_view_or_used_list_is_refused(ready, monkeypatch, part, reason):
    p, root, led, issue, *_ = ready
    assert T.problems(p, root) == []
    if part == "scorer":
        copy_ = os.path.join(root, "away_test.py")
        with open(T.__file__, encoding="utf-8") as src, open(copy_, "w", encoding="utf-8") as dst:
            dst.write(src.read() + "# edited after the anchor\n")
        monkeypatch.setattr(T, "__file__", copy_)
    elif part == "detector":
        monkeypatch.setattr(H, "observer_fingerprint", lambda: "0" * 64)
    elif part == "view":
        p["candidate"]["viewSha256"] = "0" * 64
    else:
        with open(os.path.join(root, "used.json"), "a") as fh:
            fh.write(" ")
        with pytest.raises(SystemExit, match="used.json differs"):
            T.used_lakes(root, p)
    found = T.problems(p, root)
    assert len(found) == 1 and reason in found[0]
    issue.post(led.post_anchor_text())
    with pytest.raises(T.NotReady, match=reason):
        T.select(p, root, led)
    with pytest.raises(T.NotReady, match=reason):
        T.score(p, root, ready[-1], led)


def test_no_step_runs_without_answers_the_anchor_or_the_selected_list(ready, monkeypatch):
    p, root, led, issue, _, out = ready
    from protocol_run_ledger import LedgerRefusal
    with pytest.raises(LedgerRefusal, match="anchor"):
        T.select(p, root, led)
    with pytest.raises(T.NotReady, match="answers"):
        T.select({**p, "ownerAnswers": dict.fromkeys(P["ownerAnswers"])}, root, led)
    issue.post(led.post_anchor_text())
    T.select(p, root, led)
    path = os.path.join(T.work_folder(root, p), "lakes.json")
    with open(path, "a") as fh:
        fh.write(" ")
    with pytest.raises(T.NotReady, match="lake list"):
        T.score(p, root, out, led)


def test_changed_inputs_are_named(ready):
    p, root, *_ = ready
    with open(os.path.join(root, "s.gpkg"), "ab") as fh:
        fh.write(b"x")
    assert "differs from the protocol: s.gpkg" in T.problems(p, root)
    os.rename(os.path.join(root, "n.zip"), os.path.join(root, "gone.zip"))
    assert "missing: n.zip" in T.problems(p, root)


def test_a_look_whose_offset_cannot_be_settled_is_refused(tmp_path):
    m = np.ones((50, 50), bool)
    base = dict(red=np.full((50, 50), 200, "uint16"), nir=np.full((50, 50), 100, "uint16"), swir=np.full((50, 50), 1100, "uint16"), boa=[False], baseline=["04.00"])
    np.savez(tmp_path / "a_2020-08-01.npz", scl=np.full((50, 50), 6, "uint8"), **base)
    np.savez(tmp_path / "b_2020-08-01.npz", scl=np.full((50, 50), 4, "uint8"), **base)
    with pytest.raises(ValueError, match="offset"):
        T.read_look(str(tmp_path / "a_2020-08-01.npz"), m)
    with pytest.raises(ValueError, match="cannot be checked"):
        T.read_look(str(tmp_path / "b_2020-08-01.npz"), m)


def test_status_and_refusals_from_the_command_line(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(T, "research_root", lambda: str(tmp_path))
    assert T.main(["status"]) == 0
    assert json.loads(capsys.readouterr().out)["ready"] is False
    for cmd in (["anchor-text"], ["select"], ["score", "--out", str(tmp_path / "o")]):
        with pytest.raises(T.NotReady):
            T.main(cmd)
    assert "protocol_run_ledger" not in sys.modules or not (tmp_path / "_ledgers").exists()
