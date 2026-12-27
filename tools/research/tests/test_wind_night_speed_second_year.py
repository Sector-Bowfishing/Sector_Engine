import csv, datetime as dt, gzip, json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wind_night_speed_second_year as W

U = dt.timezone.utc
ST = {"AAA": (34.0, -90.0), "BBB": (45.0, -110.0)}


def test_sun_elevation_known_cases():
    assert W.sun_elev(0.0, 0.0, dt.datetime(2025, 3, 20, 12, 7, tzinfo=U)) > 89          # equinox, solar noon on the equator
    assert W.sun_elev(34.0, -90.0, dt.datetime(2025, 1, 1, 6, tzinfo=U)) < -70           # local midnight in winter
    assert abs(W.sun_elev(40.0, -105.0, dt.datetime(2025, 6, 21, 19, 2, tzinfo=U)) - 73.4) < 0.3


def write_obs(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["station", "valid", "sknt", "gust"]); w.writerows(rows)


def test_obs_nearest_within_ten_minutes_and_dates(tmp_path):
    p = tmp_path / "AAA.csv"
    write_obs(p, [["AAA", "2025-01-01 02:52", "10", "M"], ["AAA", "2025-01-01 03:01", "5", "M"], ["AAA", "2025-01-01 04:15", "9", "M"], ["AAA", "2025-01-01 05:00", "M", "M"],
                  ["AAA", "2025-11-01 00:00", "9", "M"], ["AAA", "2026-10-07 03:00", "9", "M"]])
    o = W.load_obs(str(p))
    assert o == {dt.datetime(2025, 1, 1, 3, tzinfo=U): pytest.approx(5 * 1.15078)}       # W1 and later dates, and the sealed window, are never kept


def archive(tmp_path, broken_name="2026100700"):
    nbm, met = tmp_path / "cache/armA/nbm", tmp_path / "cache/metar"
    nbm.mkdir(parents=True); met.mkdir(parents=True)
    with gzip.open(nbm / "2025010100.json.gz", "wt") as fh:
        json.dump({"steps": [{"lead": 6, "valid": "2025-01-01T06:00:00Z", "st": {"AAA": {"nbmS": 4.4704}, "BBB": {"nbmS": None}}},
                             {"lead": 18, "valid": "2025-01-01T18:00:00Z", "st": {"AAA": {"nbmS": 4.4704}}}]}, fh)
    (nbm / f"{broken_name}.json.gz").write_bytes(b"not gzip: opening this file would raise")
    write_obs(met / "AAA.csv", [["AAA", "2025-01-01 06:00", "10", "M"], ["AAA", "2024-12-31 06:00", "0", "M"], ["AAA", "2025-01-01 18:00", "10", "M"]])
    write_obs(met / "BBB.csv", [])
    return str(tmp_path)


def test_rows_night_only_and_sealed_files_never_opened(tmp_path):
    rows, count = W.load_rows(archive(tmp_path), ST)
    assert len(rows) == 1 and rows[0][:2] == ("AAA", 6)                                    # 18Z is daylight
    assert rows[0][3] == pytest.approx(10.0) and rows[0][4] == pytest.approx(11.5078) and rows[0][5] == 0.0
    assert count == {"files": 1, "filesOutsideWindow": 1, "nightNoPair": 1}


def test_lead_must_match_valid_time(tmp_path):
    a = archive(tmp_path)
    with gzip.open(os.path.join(a, "cache/armA/nbm/2025010200.json.gz"), "wt") as fh:
        json.dump({"steps": [{"lead": 6, "valid": "2025-01-02T07:00:00Z", "st": {}}]}, fh)
    with pytest.raises(ValueError):
        W.load_rows(a, ST)


def many(stations, e, n=250, pers=20.0):
    t = dt.datetime(2025, 1, 1, tzinfo=U)
    return [(s, (12, 18)[i % 2], t + dt.timedelta(hours=i % 700), 5.0 + e, 5.0, pers) for s in stations for i in range(n)]


def run(rows, st):
    return W.score(rows, {s: (0, 0) for s in st}, {f"Lake {s}": s for s in st})


def test_pass_fail_and_show_list():
    st = [f"S{i:03}" for i in range(110)]
    r = run(many(st[:100], 1.0) + many(st[100:], 2.5), st)                                 # ten stations biased beyond 2 mph
    assert r["cuts"]["P1"]["share"] == pytest.approx(100 / 110) and r["outcome"] == "PASS"
    assert len(r["showList"]) == 100 and "Lake S105" in r["notShown"]
    r = run(many(st[:98], 1.0) + many(st[98:], 2.5), st)                                   # 98 of 110 is under 90%
    assert not r["checks"]["P1"] and r["outcome"] == "FAIL"


def test_too_few_stations_is_inconclusive_and_persistence_can_fail_it():
    st = [f"S{i:03}" for i in range(110)]
    assert run(many(st[:99], 1.0), st)["outcome"] == "INCONCLUSIVE"
    r = run(many(st, 1.0, pers=6.0), st)                                                   # persistence is exactly as good
    assert not r["checks"]["P4"] and r["outcome"] == "FAIL"


def test_marks_match_the_plan():
    plan = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../docs/brains/wind/night-speed-second-year-2026-12-27/PLAN.md"), encoding="utf-8").read()
    assert "at least 90%" in plan and "at least 15% lower" in plan and "at most 3.5 mph" in plan and "within 2.0 mph" in plan
    assert (W.MAE_MAX, W.BIAS_MAX, W.N_ALL, W.N_SUB) == (3.5, 2.0, 200, 100)
    assert W.MARKS == {"P1": 0.90, "P2": 0.85, "P3": 0.85, "P4_gain": 0.15, "P4_share": 0.90, "P5_stations": 100}
