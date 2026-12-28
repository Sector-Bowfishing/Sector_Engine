"""Synthetic tests for WIND-SH-C3B-2026-12-28. No shadow data is read."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wind_shadow_own_time_skill as T  # noqa: E402

T0 = dt.datetime(2026, 12, 22, 3, 45, tzinfo=dt.timezone.utc)
MIN = dt.timedelta(minutes=1)
LAKE, ST = {"Wilson|AL": "wilson"}, {"MSL": {"lake": "wilson"}, "HSV": {"lake": "wheeler"}}


def art(gen, at, mph, kind="analysis"):
    return {"lineage": {"generatedAt": gen}, "writeset": {"mutations": [
        {"op": "SET", "path": "/lakes/Wilson_AL/states/wind", "value": {"kind": kind, "lakeId": "Wilson|AL", "sustainedMph": mph, "analysis": {"analysisTime": at}}}]}}


def test_nearest_uses_the_analysis_time_ten_minutes_and_the_earlier_tie():
    assert T.nearest([(T0 + 8 * MIN, 3.0), (T0 - 9 * MIN, 5.0)], T0) == 3.0
    assert T.nearest([(T0 + 5 * MIN, 3.0), (T0 - 5 * MIN, 5.0)], T0) == 5.0
    assert T.nearest([(T0 + 10 * MIN, 3.0)], T0) == 3.0
    assert T.nearest([(T0 + 11 * MIN, 3.0)], T0) is None


def test_window_edges_kind_and_duplicates(monkeypatch):
    monkeypatch.setattr(T.WPS, "mutations", lambda a: a["writeset"]["mutations"])
    arts = [art("2026-12-21T09:00:00Z", "2026-12-21T08:45:00Z", 4), art("2026-12-28T09:00:00Z", "2026-12-28T08:45:00Z", 4),
            art("2026-12-22T04:06:00Z", "2026-12-22T03:45:00Z", 5), art("2026-12-22T04:30:00Z", "2026-12-22T03:45:00Z", 5),
            art("2026-12-22T05:06:00Z", "2026-12-22T04:45:00Z", 5, kind="forecast")]
    assert sorted(t.isoformat() for _, t in T.sealed(arts, LAKE)) == ["2026-12-21T08:45:00+00:00", "2026-12-22T03:45:00+00:00"]


def test_pass_fail_too_few_and_only_the_lakes_own_station():
    states = {("Wilson|AL", T0 + 60 * i * MIN): 10.0 for i in range(200)}
    def rep(mph): return {"MSL": [(t, mph / T.WPS.MPH_PER_MS) for _, t in states], "HSV": [(t, 99.0) for _, t in states]}
    ok = T.score(states, rep(8.0), ST, LAKE, 2.189)
    assert (ok["outcome"], ok["pairs"], ok["barMph"], round(ok["biasMph"], 6)) == ("PASS", 200, 2.408, 2.0)
    assert T.score(states, rep(7.5), ST, LAKE, 2.189)["outcome"] == "FAIL"
    few = dict(list(states.items())[:199])
    assert T.score(few, rep(8.0), ST, LAKE, 2.189)["outcome"] == "NOT_EVALUATED"
