"""dam_release_retro.py on synthetic data: no network."""
import datetime as dt
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dam_release_retro as R  # noqa: E402

UTC = dt.timezone.utc


def ms(*a):
    return int(dt.datetime(*a, tzinfo=UTC).timestamp() * 1000)


def days(year):
    d = year[0]
    while d <= year[1]:
        yield d
        d += dt.timedelta(days=1)


def flows(scale=1.0, shift=0):
    base = {d: 500 + 400 * (i % 9) for i, d in enumerate([*days(R.Y1), *days(R.Y2)])}
    return {d + dt.timedelta(days=shift): v * scale for d, v in base.items()}


def test_targets_match_the_plan():
    t = json.load(open(R.TARGETS))
    assert len(t) == 401 and sum(bool(x["gauge"]) for x in t) == 204 and len({x["gauge"] for x in t if x["gauge"]}) == 198
    assert sum(bool(x["operatorSeries"]) for x in t) == 30 and sum(bool(x["gauge"] and x["operatorSeries"]) for x in t) == 14
    assert not [x for x in t if x["operatorSeries"] and any(w in x["operatorSeries"].lower() for w in ("forecast", "qpf", "computed"))]


def test_a_matching_gauge_passes_and_a_biased_one_fails():
    good = R.score_pair(flows(1.05), flows(), daily=False)
    assert good["pass"] is True and good["scorable"] and good["sameNumbers"] is False
    assert R.score_pair(flows(1.5), flows(), daily=False)["pass"] is False
    assert R.score_pair(flows(), flows(), daily=False)["sameNumbers"] is True


def test_a_daily_series_label_shift_is_chosen_on_year_1_only_and_hourly_gets_none():
    r = R.score_pair(flows(), flows(shift=1), daily=True)
    assert r["lagDays"] == 1 and r["hitRate"] == 1.0
    assert R.score_pair(flows(), flows(shift=1), daily=False)["lagDays"] == 0
    # year 1 says 0; a shift that appears only in year 2 is not corrected
    op = {**{d: v for d, v in flows().items() if d <= R.Y1[1]}, **{d: v for d, v in flows(shift=1).items() if d > R.Y1[1]}}
    assert R.score_pair(flows(), op, daily=True)["lagDays"] == 0


def test_a_flat_river_does_not_beat_the_constant_guess():
    flat = {d: 1000.0 for d in [*days(R.Y1), *days(R.Y2)]}
    assert R.score_pair(flat, flat, daily=False)["pass"] is False


def test_the_week_already_seen_is_left_out_and_short_records_are_not_scorable():
    assert R.score_pair(flows(), flows(), daily=False)["daysYear2"] == 365 - 8
    few = {d: v for d, v in flows().items() if d < R.Y2[0] + dt.timedelta(days=150)}
    assert R.score_pair(flows(), few, daily=False)["scorable"] is False


def test_hourly_averages_end_at_their_stamp_and_need_18_hours():
    v = [[ms(2026, 1, 1, h), 100.0] for h in range(7, 24)] + [[ms(2026, 1, 2, h), 100.0] for h in range(0, 6)] + [[ms(2026, 1, 2, 6), 900.0]]
    d, daily = R.operator_daily("X.Flow-Res Out.Ave.1Hour.1Hour.R", v, -6)                      # local 01:00 .. 24:00 on Jan 1
    assert not daily and list(d) == [dt.date(2026, 1, 1)] and d[dt.date(2026, 1, 1)] == pytest.approx((23 * 100 + 900) / 24)
    assert R.operator_daily("X.Flow-Out.Inst.1Hour.0.R", v[:17], -6)[0] == {}
    assert R.operator_daily("X.Flow-Out.Ave.~1Day.1Day.R", [[ms(2026, 1, 2, 6), 5.0], [ms(2026, 1, 3, 6), None]], -6) == ({dt.date(2026, 1, 2): 5.0}, True)


def test_verdict_rules():
    p = lambda ok, km=1.0: {"scorable": True, "pass": ok, "gaugeKm": km}
    assert R.verdict([p(True)] * 8 + [p(False)] * 2)["verdict"] == "SUPPORTED"
    assert R.verdict([p(True)] * 8 + [p(False, 9.0)] * 3)["verdict"] == "SUPPORTED_NEAR_DAM_ONLY"
    assert R.verdict([p(True)] * 7 + [p(False)] * 3)["verdict"] == "NOT_SUPPORTED"
    assert R.verdict([p(True)] * 7)["verdict"] == "INSUFFICIENT"


def test_a_night_needs_a_fresh_evening_reading_and_a_jump_is_seen():
    day, off = dt.date(2026, 1, 8), -6
    at = lambda h: dt.datetime(2026, 1, 8, tzinfo=UTC) + dt.timedelta(hours=h + 6)
    steady = [(at(19.5), 1000.0)] + [(at(h), 1100.0) for h in (21, 23, 25, 27)]
    assert R.night(steady, day, off) == {"evening": 1000.0, "mean": 1100.0, "holds": True, "jump": False}
    assert R.night(steady[1:], day, off) is None and R.night([(at(17), 1000.0)] + steady[1:], day, off) is None
    assert R.night(steady[:3], day, off) is None
    assert R.night(steady[:-1] + [(at(26), 9000.0)], day, off)["jump"] is True


def test_usgs_non_readings_are_dropped_and_two_series_never_merge():
    v = lambda x, q: {"value": x, "qualifiers": q, "dateTime": "2026-01-08T00:00:00.000Z"}
    s = {"sourceInfo": {"siteCode": [{"value": "1"}]}, "variable": {"noDataValue": -999999.0},
         "values": [{"value": [v("5", ["P"]), v("-999999", ["P", "Ice"]), v("7", ["P", "Eqp"])]}, {"value": [v("8", ["A"]), v("9", ["A"])]}]}
    assert [x[1] for x in R.parse_usgs(json.dumps({"value": {"timeSeries": [s]}}).encode())["1"]] == [8.0, 9.0]


def test_forbidden_hosts_are_refused_before_any_request():
    f = R.lgc.Fetcher(R.RULES, transport=lambda *a: pytest.fail("a request was made"))
    for u in ("https://www.tva.com/RestApi/x", "https://data.usbr.gov/rise/api/result", "https://api.waterdata.usgs.gov/ogcapi/v1/x"):
        with pytest.raises(R.lgc.Refused):
            f.get(u)


def test_a_robots_disallow_stops_the_read():
    calls = []

    def t(url, headers):
        calls.append(url)
        return 200, b"User-agent: *\nDisallow: /cwms-data/timeseries"
    with pytest.raises(R.lgc.Refused, match="ROBOTS_DISALLOWED"):
        R.lgc.Fetcher(R.RULES, transport=t, sleep=lambda s: None).get(R.CWMS, {"name": "x"})
    assert calls == ["https://cwms-data.usace.army.mil/robots.txt"]


def test_old_instantaneous_values_come_from_the_archive_host():
    today = dt.date(2026, 12, 28)
    assert R.iv_url(dt.date(2026, 9, 8), today) == R.IV and R.iv_url(dt.date(2026, 8, 8), today) == R.IV_ARCHIVE


def test_a_failing_host_is_left_alone_after_four_errors(tmp_path, monkeypatch):
    asked = []

    def t(url, headers):
        asked.append(url)
        return (200, b"User-agent: *\nAllow: /") if url.endswith("robots.txt") else (406, b"")
    monkeypatch.setattr(R, "_transport", t)
    monkeypatch.setitem(R.RULES["fetch"], "minSecondsBetweenRequestsPerHost", 0.0)
    assert R.fetch(str(tmp_path)) == 1
    for host in ("cwms-data.usace.army.mil", "nwis.waterservices.usgs.gov"):
        assert len([u for u in asked if host in u and "robots" not in u]) == 4
