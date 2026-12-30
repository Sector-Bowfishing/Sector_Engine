"""cwms_lateness.py on synthetic data: no network."""
import datetime as dt
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import cwms_lateness as C  # noqa: E402

H = 3_600_000
REC = {"series": "X.Flow-Out.Inst.1Hour.0.Raw", "lakes": ["X|AL"], "offset": -6, "daily": False}
DAY = {**REC, "series": "X.Flow-Out.Inst.1Day.0.Manual", "daily": True}


def hourly(delay_h, step=1):
    start, end = C.evening_ms(C.FIRST, -6) - 48 * H, C.evening_ms(C.LAST, -6) + 12 * H
    return [[t, 100.0, int(t + delay_h * H)] for t in range(start, end, step * H)]


def test_records_match_the_plan():
    r = C.records()
    assert len(r) == 29 and sum(len(x["lakes"]) for x in r) == 30 and sum(x["daily"] for x in r) == 10
    assert len(C.evenings()) == 27 and C.RULES["hosts"].keys() == {"cwms-data.usace.army.mil"}


def test_prompt_values_pass_and_late_ones_fail():
    assert C.score_record(REC, hourly(1), [])["why"] == "LIVE"
    late = C.score_record(REC, hourly(5), [])
    assert late["pass"] is False and late["why"] == "LATE" and late["medianAgeHours"] == 5.0


def test_25_of_27_evenings_is_the_mark():
    def gap(n):
        bad = [(C.evening_ms(d, -6) - 5 * H, C.evening_ms(d, -6)) for d in C.evenings()[:n]]
        return [[t, None if any(a < t <= b for a, b in bad) else v, e] for t, v, e in hourly(0)]
    assert C.score_record(REC, gap(2), [])["eveningsInTime"] == 25 and C.score_record(REC, gap(2), [])["pass"] is True
    assert C.score_record(REC, gap(3), [])["pass"] is False


def test_a_late_record_that_is_fresh_live_is_unclear_and_still_fails():
    r = C.score_record(REC, hourly(20), [1.0, 1.0, 2.0, 1.0])
    assert r["why"] == "UNCLEAR" and r["pass"] is False
    assert C.score_record(REC, hourly(20), [1.0, 1.0, 2.0])["why"] == "LATE"
    assert C.score_record(REC, hourly(20), [1.0, 1.0, 4.0, 1.0])["why"] == "LATE"


def test_values_entered_ahead_of_time_are_not_readings():
    assert C.score_record(REC, hourly(-6), [])["why"] == "SCHEDULED"


def test_no_values_fails_and_no_entry_times_is_not_scorable():
    assert C.score_record(REC, [], [])["pass"] is False
    r = C.score_record(REC, [[t, v, None] for t, v, _ in hourly(1)], [])
    assert r["scorable"] is False and r["pass"] is None


def test_daily_records_use_48_hours():
    assert C.score_record(DAY, hourly(14, 24), [])["why"] == "DAY_OLD"
    assert C.score_record(DAY, hourly(60, 24), [])["pass"] is False


def test_verdicts():
    rows = lambda ok, n: [{"scorable": True, "pass": i < ok, "lakes": ["a"]} for i in range(n)]
    assert C.verdict(rows(16, 19), 10)["verdict"] == "SUPPORTED" and C.verdict(rows(15, 19), 10)["verdict"] == "NOT_SUPPORTED"
    assert C.verdict(rows(9, 9), 10)["verdict"] == "INSUFFICIENT"


def test_entry_check_wants_entries_between_the_two_reads():
    base = C.evening_ms(C.LAST, -6)
    old = [[base - i * H, 1.0, base - i * H] for i in range(1, 40)]
    a = {"s": {"at": base, "values": old}}
    good = {"s": {"at": base + H, "values": old + [[base + i, 1.0, base + H // 2] for i in range(25)]}}
    bad = {"s": {"at": base + H, "values": old + [[base + i, 1.0, base - 5 * H] for i in range(25)]}}
    assert C.entry_check([a, good])["pass"] is True and C.entry_check([a, bad])["pass"] is False
    assert C.entry_check([a, a])["pass"] is False


@pytest.mark.parametrize("entry", [1767052800000, "2025-12-30T00:00:00Z", "2025-12-30T00:00:00+00:00"])
def test_parse_finds_the_entry_column_by_name(entry):
    cols = [{"name": n, "ordinal": i + 1} for i, n in enumerate(("date-time", "value", "quality-code", "data-entry-date"))]
    d = C.parse(json.dumps({"units": "cfs", "value-columns": cols, "values": [[1767049200000, 5.0, 0, entry]]}).encode())
    assert d["values"] == [[1767049200000, 5.0, 1767052800000]]
    assert C.parse(json.dumps({"units": "cfs", "value-columns": cols[:3], "values": [[1, 5.0, 0]]}).encode())["values"][0][2] is None


def test_evening_is_8pm_at_the_lake():
    assert C.evening_ms(dt.date(2026, 12, 2), -6) == int(dt.datetime(2026, 12, 3, 2, tzinfo=dt.timezone.utc).timestamp() * 1000)
