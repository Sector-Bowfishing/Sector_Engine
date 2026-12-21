import datetime as dt, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wind_outlook_nights as N

T = dt.datetime(2026, 3, 1, 12, tzinfo=dt.timezone.utc)
def s(v, peak=None): return {T + dt.timedelta(hours=h): (peak if peak and h == 12 else v) for h in range(24)}


def test_one_night_ranges_and_windy_hours():
    r = N.rows(s(9, 16), s(5), s(5, 15), 0.0)                # today: breezy with a 16 mph hour; NBM: light; really light with a 15 mph hour
    assert r == [(False, True, True, False, True)]


def test_short_nights_and_missing_readings_are_left_out():
    few = dict(list(s(5).items())[:8])
    assert N.rows(few, s(5), s(5), 0.0) == [] and N.rows(s(5), s(5), few, 0.0) == []


def test_missing_nbm_hours_keep_todays_source():
    assert N.rows(s(9), {}, s(9), 0.0) == [(True, True, False, False, False)]


def test_counts_and_rates():
    # (today hit, NBM hit, today windy, NBM windy, really windy)
    c = N.count([(1, 1, False, False, False)] * 8 + [(0, 1, True, False, True)] * 1 + [(0, 1, True, False, False)] * 1 + [(1, 1, True, True, True)] * 1 + [(1, 0, False, False, True)] * 1 + [(1, 0, False, True, True)])
    r = N.summary(c)
    assert r["nights"] == 13 and r["windyNights"] == 4 and r["noteCatchesOfMissed"] == .5 and r["windyWhenNote"] == .5
    assert r["caughtToday"] == .5 and r["caughtNbm"] == .5 and r["caughtNbmOrNote"] == .75 and abs(r["noteShare"] - 2 / 13) < 1e-12 and r["windyWhenNeither"] == 1 / 9
