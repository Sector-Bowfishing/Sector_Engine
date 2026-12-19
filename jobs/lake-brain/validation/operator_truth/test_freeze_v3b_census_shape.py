"""The freeze script reads what the census tool really writes: the census's own synthetic world, through its own by-state run. No network."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import freeze_v3b as F  # noqa: E402

sys.path.insert(0, os.path.join(F.REPO, "tools", "research", "tests"))
import test_lake_gauge_census as T  # noqa: E402
import test_lake_gauge_census_by_state as B  # noqa: E402


def test_real_census_output_is_judged_without_a_missing_field(tmp_path):
    doc = B.go(tmp_path, T.World())
    out = tmp_path / "out"
    (out / "combined.summary.json").write_text(json.dumps({"rulesId": B.rules()["rulesId"], "statesDone": sorted(doc["states"])}))
    frame = B.two_states()
    for t in frame["lakes"]:
        t.update(reviewed=bool(t["bound"]), contractDatum=None, corroboratedBy=None, secondSource=None)
    census = F.load_census(str(out), B.rules()["rulesId"], frame["lakes"])
    assert census["notDone"] == [] and len(census["lakes"]) == len(frame["lakes"])
    rules, _ = F.CBS.load_rules_file(F.CENSUS_RULES)
    meta = {"gauges": {}, "stations": {}, "unlocated": []}
    judge = F.Judge(rules, frame, census, meta, T.NOW, assume_known=True)
    rows = [(t, c) for t in frame["lakes"] if t["bound"] for c in judge.candidates(t)]
    assert rows and {c["provider"] for _, c in rows} >= {"usgs", "cwms"}
    assert not any("ROW_TOO_OLD" in judge.blocks(t, c)[0] for t, c in rows)          # fetchedAt is there and readable
    d = F.build_freeze(rules, frame, census, meta, T.NOW, set(), {})
    assert d["verdictSet"]["lakes"] == 0 and d["goNoGo"] == "INCONCLUSIVE_IN_ADVANCE"   # no bound gauge was located: nothing can pass
    F.build_worklists(rules, frame, census, meta, T.NOW)
