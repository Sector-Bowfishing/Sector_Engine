"""FISH-SPAWN-LIST-2 scorer on synthetic records (no real Fish window appears here)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fish_spawn"))
import score_spawn_list2 as s  # noqa: E402


def rows(n, month, window, region=None, used=False, start=0):
    return [{"id": f"X{start + i}", "region": region or ("A" if i % 2 else "B"), "dateStart": f"2001-{month:02d}-10", "dateEnd": f"2001-{month:02d}-10",
             "source": f"s{i}", "title": "A made up study", "usedByFish": used, "months": window} for i in range(n)]


def test_region_edges_and_the_registered_area():
    assert [s.engine_region(x, -90) for x in (33.9, 34.0, 38.9)] == ["south", "lowerMid", "lowerMid"]
    for lat, lon in ((39.0, -90), (35, -104.0), (35, 90), (True, -90)):
        with pytest.raises(ValueError):
            s.engine_region(lat, lon)


def test_each_record_is_compared_with_its_own_window():
    v = s.verdict(rows(12, 3, [3]) + rows(12, 9, [9]))
    assert (v["inside"], v["verdict"]) == (24, "PASS")
    assert s.verdict(rows(12, 3, [9]) + rows(12, 9, [3]))["verdict"] == "FAIL"


def test_uncovered_records_are_reported_but_never_help_reach_the_minimum():
    v = s.verdict(rows(19, 3, [3]) + rows(20, 3, None) + rows(10, 3, []))
    assert (v["covered"], v["noRule"], v["ruleWithoutMonths"], v["verdict"]) == (19, 20, 10, "INSUFFICIENT")
    assert s.verdict(rows(30, 3, []))["verdict"] == "NO_WINDOW"


def test_threshold_region_and_independence_rules_match_the_first_scorer():
    assert s.verdict(rows(20, 3, [3]) + rows(5, 9, [3]))["verdict"] == "PASS"
    assert s.verdict(rows(19, 3, [3]) + rows(6, 9, [3]))["verdict"] == "FAIL"
    assert s.verdict(rows(25, 3, [3], region="A"))["verdict"] == "INSUFFICIENT"
    assert s.verdict(rows(25, 3, [3], used=True))["verdict"] == "PASS_NOT_INDEPENDENT"
    assert s.verdict(rows(80, 3, [3], used=True) + rows(12, 3, [3]) + rows(8, 9, [3]))["verdict"] == "FAIL"


def test_shifted_windows_wrap_the_year():
    assert s.verdict(rows(24, 1, [12, 1]))["equalWidth"] == {"runsAtLeastAsGood": 2, "bestRun": 24, "of": 12}


def test_v1_records_enter_only_from_inside_the_area():
    recs = [{"id": "FSL1-005", "lat": None, "lon": None}, {"id": "FSL1-053", "lat": None, "lon": None}, {"id": "a", "lat": 38.4, "lon": -94},
            {"id": "b", "lat": 41.3, "lon": -83}]
    assert [r["id"] for r in s.in_area_v1(recs)] == ["FSL1-005", "a"]


def test_a_source_counts_as_used_by_doi_or_by_title():
    corpus = "smith 1990, spawning of the example fish in rivers. doi 10.1/abc"
    p = s.plain(corpus)
    assert s.used({"source": "https://doi.org/10.1/ABC"}, corpus, p)
    assert s.used({"source": "https://x.org/1", "title": "Spawning of the Example Fish, in Rivers"}, corpus, p)
    assert not s.used({"source": "https://x.org/1", "title": "Example fish"}, corpus, p) and not s.used({"source": "https://x.org/1"}, corpus, p)


def test_a_release_that_differs_from_its_manifest_is_refused(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    man = {"files": [{"path": "a.json", "sha256": s.s1.sha(str(tmp_path / "a.json"))}]}
    s.check_release(str(tmp_path), man)
    (tmp_path / "a.json").write_text("{ }")
    with pytest.raises(SystemExit):
        s.check_release(str(tmp_path), man)


def test_a_record_without_a_title_is_never_independent():
    v = s.verdict([dict(r, title=None) for r in rows(25, 3, [3])])
    assert (v["verdict"], v["noTitle"], v["independentN"]) == ("PASS_NOT_INDEPENDENT", 25, 0)
