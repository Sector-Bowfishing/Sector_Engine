"""WT-SCORE-V2-DRYRUN-1 runner: offline tests on a synthetic T1-shaped cache (fake lakes, fake sites, synthetic readings; no real sensor value)."""
import datetime as dt
import gzip
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import water_temp_score_v2_dryrun as R  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DRAFTS = os.path.join(ROOT, "docs", "brains", "scoring", "drafts")
RUBRIC = os.path.join(ROOT, "docs", "brains", "scoring", "water-temp-score-v2.json")
EXCL = os.path.join(DRAFTS, "WT-SCORE-V2-DRYRUN-1.exclusions.json")


def _cached(path, body):
    with gzip.open(path, "wt") as fh:
        json.dump({"body": body}, fh)


def _forcing(days, start="2025-09-01"):
    d0 = dt.date.fromisoformat(start)
    t = [(d0 + dt.timedelta(days=i)).isoformat() for i in range(days)]
    return json.dumps({"daily": {"time": t, "temperature_2m_mean": [15.0] * days, "shortwave_radiation_sum": [10.0] * days,
                                 "wind_speed_10m_mean": [5.0] * days, "relative_humidity_2m_mean": [60.0] * days}})


def _iv(site, nights, offset_c, start="2025-11-01", per_night=4, depth_desc="Temperature, water, 0.5 m below surface"):
    """Synthetic USGS IV body: per_night readings at 00:15, 01:15, 02:15, 03:15 local (-06:00) for `nights` nights, value = model-ish + offset."""
    d0 = dt.date.fromisoformat(start)
    vals = []
    for i in range(nights):
        d = d0 + dt.timedelta(days=i)
        for h in range(per_night):
            vals.append({"value": f"{16.0 + offset_c:.2f}", "dateTime": f"{d.isoformat()}T0{h}:15:00.000-06:00", "qualifiers": ["P"]})
        vals.append({"value": "-999999", "dateTime": f"{d.isoformat()}T02:45:00.000-06:00", "qualifiers": ["P"]})   # no-data marker dropped
        vals.append({"value": "25.0", "dateTime": f"{d.isoformat()}T13:15:00.000-06:00", "qualifiers": ["P"]})       # daytime, not a night reading
    return json.dumps({"value": {"timeSeries": [{"values": [{"method": [{"methodDescription": depth_desc}], "value": vals}]}]}})


@pytest.fixture
def t1(tmp_path):
    """12 held-back lakes (one site each), 1 in-sample lake, 1 WT-SAT-1 scored lake (whose files must never be opened), 1 lake below the minimum."""
    root = tmp_path / "t1"
    (root / "cache").mkdir(parents=True)
    (root / "out").mkdir()
    sel = {}
    for i in range(12):
        lid = f"Fake Lake {i}|ZZ"
        sel[lid] = [{"site": f"9900{i:02d}", "name": "FAKE", "lat": 40.0, "lon": -90.0}]
        _cached(root / "cache" / f"forc-{R.safe_name(lid)}.json.gz", _forcing(430))
        _cached(root / "cache" / f"iv-9900{i:02d}.json.gz", _iv(f"9900{i:02d}", 90, offset_c=0.5 * (i % 4)))
    sel["Cal Lake|ZZ"] = [{"site": "02193900", "name": "CAL", "lat": 33.8, "lon": -82.3}]       # a calibration site -> IN_SAMPLE
    _cached(root / "cache" / f"forc-{R.safe_name('Cal Lake|ZZ')}.json.gz", _forcing(430))
    _cached(root / "cache" / "iv-02193900.json.gz", _iv("02193900", 90, offset_c=0.0))
    sel["Cheney Reservoir|KS"] = [{"site": "07144790", "name": "SEALED", "lat": 37.7, "lon": -97.8}]   # WT-SAT-1 scored: never opened
    (root / "cache" / f"forc-{R.safe_name('Cheney Reservoir|KS')}.json.gz").write_bytes(b"NOT GZIP, NOT TO BE OPENED")
    (root / "cache" / "iv-07144790.json.gz").write_bytes(b"NOT GZIP, NOT TO BE OPENED")
    sel["Thin Lake|ZZ"] = [{"site": "991111", "name": "THIN", "lat": 40.0, "lon": -90.0}]
    _cached(root / "cache" / f"forc-{R.safe_name('Thin Lake|ZZ')}.json.gz", _forcing(430))
    _cached(root / "cache" / "iv-991111.json.gz", _iv("991111", 20, offset_c=0.0))
    (root / "out" / "selection.json").write_text(json.dumps({"lakes": sel, "sitesFound": 0, "excluded": {}}))
    return str(root)


@pytest.fixture
def facts():
    return {"directoryLakeCount": 648, "ownSensorLakesWithFreshObservedValue": 16, "lakesWithFreshRealValue": None,
            "observedCoverageEvidence": "test", "freshValueCoverageEvidence": "test"}


def _rubric():
    return json.load(open(RUBRIC, encoding="utf-8"))


def test_night_rule_median_of_at_least_three_local_readings_drops_markers_and_daytime():
    nights, desc, dropped = R.site_nights(_iv("x", 3, offset_c=1.0))
    assert dropped == 0
    assert len(nights) == 3 and all(abs(v - 17.0) < 1e-9 for v in nights.values())
    assert "0.5 m" in desc
    few, _, _ = R.site_nights(_iv("x", 2, offset_c=0.0, per_night=2))          # 2 readings a night: below the minimum
    assert few == {}


def test_shallowest_series_is_chosen():
    deep = json.loads(_iv("x", 2, offset_c=5.0, depth_desc="Temperature, water, 10 m below surface"))["value"]["timeSeries"][0]
    shallow = json.loads(_iv("x", 2, offset_c=0.0, depth_desc="Temperature, water, 1 ft below surface"))["value"]["timeSeries"][0]
    body = json.dumps({"value": {"timeSeries": [deep, shallow]}})
    nights, desc, _ = R.site_nights(body)
    assert "1 ft" in desc and all(abs(v - 16.0) < 1e-9 for v in nights.values())


def test_sealed_lakes_are_left_out_without_opening_their_files_and_thin_lakes_are_listed(t1, facts):
    res = R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2026-10-25"))
    reasons = {x["lake"]: x for x in res["leftOut"]}
    assert reasons["Cheney Reservoir|KS"]["reason"] == "wtSat1Scored" and reasons["Cheney Reservoir|KS"]["filesOpened"] is False
    assert not any(k.startswith("cache/iv-07144790") or "Cheney" in k for k in res["inputs"])
    assert reasons["Thin Lake|ZZ"]["reason"].startswith("BELOW_MINIMUM (20 < 60")
    assert res["lakes"]["Cal Lake|ZZ"]["set"] == "IN_SAMPLE" and res["inSample"]["lakes"] == 1
    assert res["heldBack"]["lakes"] == 12 and "Cal Lake|ZZ" not in [k for k, v in res["lakes"].items() if v["set"] == "HELD_BACK"]


def test_dimensions_follow_the_rubric_and_unknowns_leave_completeness(t1, facts):
    res = R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2026-10-25"))
    dims = {d["id"]: d for d in res["dimensions"]}
    assert dims["validationBreadth"]["value"] == 4.0                     # 12 lakes -> >= 10 step
    assert dims["bandCalibration"]["status"] == "UNKNOWN" and dims["satelliteCoverage"]["status"] == "UNKNOWN"
    assert dims["freshValueCoverage"]["status"] == "UNKNOWN"
    assert dims["observedCoverage"]["status"] == "SCORED" and dims["observedCoverage"]["value"] == 1.0   # 16/648 > 0, < 5 %
    assert dims["observedCoverage"]["derivation"] == "RECORDED"
    assert res["score"]["completenessPct"] == 30 + 15 + 10 + 10 + 10        # three UNKNOWN dimensions (10 + 10 + 5) excluded
    assert not res["score"]["gatesFired"]
    assert 0 <= res["score"]["value"] <= 10


def test_breadth_gate_caps_at_five_when_fewer_than_ten_lakes(t1, facts):
    excl = json.load(open(EXCL))
    excl["wtSat1Scored"] = excl["wtSat1Scored"] + [f"Fake Lake {i}|ZZ" for i in range(5)]       # leaves 7 held-back lakes
    res = R.evaluate(t1, _rubric(), excl, facts, ("2025-11-01", "2026-10-25"))
    assert res["heldBack"]["lakes"] == 7
    assert [g["gate"] for g in res["score"]["gatesFired"]] == ["breadth"] and res["score"]["value"] <= 5.0


def test_step_and_coverage_ladders():
    steps = _rubric()["dimensions"][0]["scale"]["steps"]
    assert R.step_ladder(1.2, steps) == 10 and R.step_ladder(2.0, steps) == 8 and R.step_ladder(2.4, steps) == 6
    assert R.step_ladder(3.5, steps) == 2 and R.step_ladder(6.0, steps) == 0 and R.step_ladder(None, steps) is None
    assert R.coverage_ladder(0.0) == 0 and R.coverage_ladder(0.01) == 1 and R.coverage_ladder(0.05) == 2 and R.coverage_ladder(0.95) == 10
    assert R.coverage_ladder(None) is None


def test_main_is_write_once_and_refuses_another_rubric(t1, facts, tmp_path):
    out = tmp_path / "out"
    f = tmp_path / "facts.json"
    f.write_text(json.dumps(facts))
    proto = tmp_path / "proto.md"
    proto.write_text("protocol text")
    args = ["--t1", t1, "--rubric", RUBRIC, "--exclusions", EXCL, "--facts", str(f), "--protocol", str(proto), "--out", str(out)]
    assert R.main(args) == 0
    res = json.load(open(out / "result.json"))
    assert res["protocol"]["sha256"] == R.sha256(str(proto)) and res["rubric"]["scoreVersion"] == "water-temp-score-v2"
    assert res["rubric"]["status"] == "ADOPTED" and res["rubric"]["revision"] == 2 and res["authoritative"] is False
    assert res["score"]["basis"] == "CANDIDATE_DRY_RUN"
    assert (out / "lakes.csv").exists() and (out / "pairs.csv.gz").exists()
    assert "Cheney Reservoir|KS" in [x["lake"] for x in res["leftOut"]]
    assert R.main(args) == 3                                                   # write-once
    other = tmp_path / "other.json"
    rub = _rubric()
    rub["scoreVersion"] = "wind-score-v9"
    other.write_text(json.dumps(rub))
    assert R.main(["--t1", t1, "--rubric", str(other), "--exclusions", EXCL, "--facts", str(f), "--protocol", str(proto), "--out", str(tmp_path / "out2")]) == 4


def test_adopted_rubric_is_well_formed_recorded_and_not_published():
    rub = _rubric()
    assert rub["status"] == "ADOPTED" and rub["adopted"] is True and rub["adoption"]["approvedBy"] == "Michael Cather (owner)"
    assert "7860639501" in rub["adoption"]["approval"] and rub["adoption"]["revision"] == 2
    assert rub["publication"]["status"] == "NOT_PUBLISHED"
    assert os.path.exists(os.path.join(ROOT, rub["adoption"]["approvalRecord"]))
    assert sum(d["weight"] for d in rub["dimensions"]) == 100
    assert all(d.get("why") and d.get("class") in ("PRED", "VAL", "COV") for d in rub["dimensions"])
    assert rub["rules"]["seasonMinimumNightsPerLake"] == 20 and rub["rules"]["seasonMinimumLakes"] == 5 and "seasonMinimumLakeNights" not in rub["rules"]
    assert not os.path.exists(os.path.join(DRAFTS, "water-temp-score-v2.json"))                 # one copy only
    frozen = json.load(open(os.path.join(ROOT, "docs", "brains", "scoring", "frozen-scores.json")))
    assert frozen["water-temp"]["scoreVersion"] == "water-temp-level-ladder-v1" and frozen["water-temp"]["value"] == 3.0
    for p in ("jobs/brain-scores/score_brains.py", "jobs/brain_platform/sector_brain_platform/scoring.py"):
        assert "water-temp-score-v2" not in open(os.path.join(ROOT, p), encoding="utf-8").read()


def test_seasonal_bias_is_the_median_over_lakes_not_the_pooled_bias(t1, facts):
    """Revision 2: one lake with a +10 C bias cannot zero the dimension; the pooled bias is reported beside it."""
    cache = os.path.join(t1, "cache")
    _cached(os.path.join(cache, "iv-990000.json.gz"), _iv("990000", 90, offset_c=-10.0))      # obs 10 C colder -> model - obs = +10
    res = R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2026-10-25"))
    by_lake = res["heldBack"]["seasonBiasByLakeC"]
    pooled = res["heldBack"]["seasonBiasModelMinusObsC"]
    odd, med = by_lake["DJF"]["perLakeBiasC"]["Fake Lake 0|ZZ"], by_lake["DJF"]["medianLakeBiasC"]
    assert by_lake["DJF"]["lakes"] == 12 and odd - med > 8.0                                     # the odd lake sits ~10 C above the rest
    assert abs(pooled["DJF"]["biasC"] - med) > 0.5 and pooled["DJF"]["biasC"] > med                # the pooled bias is pulled toward it; the median is not
    dims = {d["id"]: d for d in res["dimensions"]}
    assert dims["seasonalBias"]["status"] == "SCORED" and "revision 2" in dims["seasonalBias"]["evidence"]
    steps = _rubric()["dimensions"][2]["scale"]["steps"]
    graded = [abs(v["medianLakeBiasC"]) for v in by_lake.values() if v["lakes"] >= 5]
    assert dims["seasonalBias"]["value"] == float(R.step_ladder(max(graded), steps))              # scored from the median over lakes
    assert dims["seasonalBias"]["value"] > R.step_ladder(max(abs(pooled[s]["biasC"]) for s in ("DJF", "SON")), steps)   # pooled would score lower
    assert "MAM" not in [s for s, v in by_lake.items() if v["lakes"] >= 5]                       # no spring nights in the fixture


def test_out_of_range_night_is_dropped_and_counted():
    nights, _, dropped = R.site_nights(_iv("x", 3, offset_c=30.0))          # 46 C medians: outside -1..40 C
    assert nights == {} and dropped == 3


def test_lake_night_is_the_median_across_sites_and_bias_is_model_minus_obs():
    a, _, _ = R.site_nights(_iv("a", 2, offset_c=0.0))                       # 16.0
    b, _, _ = R.site_nights(_iv("b", 2, offset_c=2.0))                       # 18.0
    c, _, _ = R.site_nights(_iv("c", 1, offset_c=10.0))                      # 26.0 on the first night only
    ln = R.lake_nights([a, b, c])
    d0, d1 = sorted(ln)
    assert abs(ln[d0] - 18.0) < 1e-9 and abs(ln[d1] - 17.0) < 1e-9           # median of 3, then of 2
    m = R.metrics([("2026-01-01", 10.0, 12.0), ("2026-01-02", 10.0, 12.0)])  # (date, obs, model)
    assert m["biasC"] == 2.0 and m["rmseC"] == 2.0 and m["maeC"] == 2.0 and m["n"] == 2


def test_publication_gate_fires_only_on_a_measured_zero(t1, facts):
    none_known = dict(facts, lakesWithFreshRealValue=None)
    res = R.evaluate(t1, _rubric(), json.load(open(EXCL)), none_known, ("2025-11-01", "2026-10-25"))
    assert "publication" not in [g["gate"] for g in res["score"]["gatesFired"]]
    zero = dict(facts, lakesWithFreshRealValue=0)
    res = R.evaluate(t1, _rubric(), json.load(open(EXCL)), zero, ("2025-11-01", "2026-10-25"))
    assert [g["gate"] for g in res["score"]["gatesFired"]] == ["publication"] and res["score"]["value"] <= 3.0
    dims = {d["id"]: d for d in res["dimensions"]}
    assert dims["freshValueCoverage"]["status"] == "SCORED" and dims["freshValueCoverage"]["value"] == 0.0 and dims["freshValueCoverage"]["derivation"] == "RECORDED"


def test_window_filter_limits_the_paired_nights(t1, facts):
    full = R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2026-10-25"))
    narrow = R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2025-12-31"))
    assert full["lakes"]["Fake Lake 0|ZZ"]["n"] == 90
    assert narrow["lakes"]["Fake Lake 0|ZZ"]["n"] == 61 and narrow["lakes"]["Fake Lake 0|ZZ"]["last"] == "2025-12-31"
    assert full["lakes"]["Fake Lake 0|ZZ"]["droppedOutOfRangeNights"] == 0


def test_a_variant_spelling_of_a_sealed_lake_refuses_to_run(t1, facts):
    sel_path = os.path.join(t1, "out", "selection.json")
    sel = json.load(open(sel_path))
    sel["lakes"]["Cheney  Reservoir |KS"] = sel["lakes"].pop("Cheney Reservoir|KS")          # same lake, different spelling
    json.dump(sel, open(sel_path, "w"))
    with pytest.raises(SystemExit, match="REFUSED"):
        R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2026-10-25"))
    assert R.normalise_lake_id("Lake Murray (SC)|SC") == "lakemurraysc"
    sel["lakes"]["Guntersville Lake|AL"] = sel["lakes"].pop("Cheney  Reservoir |KS")          # base name contains a sealed one
    json.dump(sel, open(sel_path, "w"))
    with pytest.raises(SystemExit, match="Guntersville"):
        R.evaluate(t1, _rubric(), json.load(open(EXCL)), facts, ("2025-11-01", "2026-10-25"))
    assert R.name_tokens("Lake Russell (R.B. Russell)|GA") >= R.name_tokens("Lake Russell|GA")
    assert not (R.name_tokens("Fake Lake 10|ZZ") <= R.name_tokens("Fake Lake 1|ZZ"))                 # digits differ: distinct
    excl = json.load(open(EXCL))
    excl["knownDistinct"] = ["Guntersville Lake|AL"]                                                  # admitted only by exact id
    sel["lakes"].pop("Guntersville Lake|AL")
    sel["lakes"]["Storm Lake|ZZ"] = [{"site": "990000", "name": "X", "lat": 40.0, "lon": -90.0}]      # same words as a sealed lake
    json.dump(sel, open(sel_path, "w"))
    with pytest.raises(SystemExit, match="Storm Lake"):
        R.evaluate(t1, _rubric(), excl, facts, ("2025-11-01", "2026-10-25"))
    excl["knownDistinct"] = ["Storm Lake|ZZ"]
    res = R.evaluate(t1, _rubric(), excl, facts, ("2025-11-01", "2026-10-25"))
    assert "Storm Lake|ZZ" in res["lakes"] or any(x["lake"] == "Storm Lake|ZZ" for x in res["leftOut"])
