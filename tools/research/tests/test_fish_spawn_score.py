"""FISH-SPAWN-SCORE-1 scorer on synthetic records (no real Fish window appears here)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fish_spawn"))
import score_spawn_windows as s  # noqa: E402


def rec(i, day, region="A", used=False, end=None):
    return {"id": f"R{i}", "region": region, "dateStart": day, "dateEnd": end or day, "source": f"s{i}", "usedByFish": used}


def many(n_in, n_out, used=False):
    return [rec(i, "2001-03-10", "A" if i % 2 else "B", used) for i in range(n_in)] + [rec(100 + i, "2001-09-10", "A", used) for i in range(n_out)]


def test_midpoint_crosses_the_month_and_rejects_a_reversed_span():
    assert s.midpoint(rec(1, "2001-03-28", end="2001-04-10")).month == 4
    with pytest.raises(ValueError):
        s.midpoint(rec(1, "2001-04-10", end="2001-03-28"))


def test_exactly_80_percent_passes_and_below_fails():
    assert s.verdict(many(20, 5), [3])["verdict"] == "PASS"
    assert s.verdict(many(19, 6), [3])["verdict"] == "FAIL"


def test_too_few_records_or_one_region_is_insufficient_not_a_pass():
    assert s.verdict(many(19, 0), [3])["verdict"] == "INSUFFICIENT"
    assert s.verdict([dict(r, region="A") for r in many(25, 0)], [3])["verdict"] == "INSUFFICIENT"


def test_a_rule_without_months_never_passes():
    assert s.verdict(many(25, 0), [])["verdict"] == "NO_WINDOW"


def test_records_fish_already_used_do_not_make_an_independent_pass():
    assert s.verdict(many(25, 0, used=True), [3])["verdict"] == "PASS_NOT_INDEPENDENT"


def test_an_independent_failure_is_not_hidden_by_used_records():
    mixed = many(80, 0, used=True) + many(12, 8)
    assert s.share(mixed, [3])[0] / len(mixed) >= 0.8
    assert s.verdict(mixed, [3])["verdict"] == "FAIL"


def test_equal_width_runs_wrap_the_year():
    assert s.equal_width_runs(many(20, 5), [3])["runsAtLeastAsGood"] == 1
    assert s.equal_width_runs(many(20, 5), list(range(1, 13)))["runsAtLeastAsGood"] == 12


def test_source_key_ignores_the_doi_prefix():
    assert s.source_key("https://doi.org/10.1/ABC/") == s.source_key("doi:10.1/abc")
