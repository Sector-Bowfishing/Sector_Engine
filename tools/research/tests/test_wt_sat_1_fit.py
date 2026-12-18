"""WT-SAT-1 offset/tau fit tool: synthetic data only (no network, no real sensor or satellite value). No numpy needed."""
import datetime as dt
import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import wt_sat_1_fit as F  # noqa: E402

UTC = dt.timezone.utc
TRAIN = ["T1|XX", "T2|XX", "T3|XX"]
SCORED = "S1|XX"


def d(*a):
    return dt.date(*a)


def u(*a):
    return dt.datetime(*a, tzinfo=UTC)


def write_list(tmp_path, rows):
    text = "".join(f"{i}\t{lake}\t{split}\t{sensors}\n" for i, (lake, split, sensors) in enumerate(rows))
    p = tmp_path / "lakes.canonical.tsv"
    p.write_text(text, encoding="utf-8")
    return str(p), hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------- frozen list
def test_list_is_verified_and_split(tmp_path):
    path, sha = write_list(tmp_path, [("T1|XX", "training", "USGS-1"), (SCORED, "scored", "USGS-2")])
    rows = F.load_list(path, sha)
    assert F.training_lakes(rows) == ["T1|XX"]
    with pytest.raises(SystemExit, match="is not the frozen"):
        F.load_list(path, "0" * 64)


# ---------------------------------------------------------------- civil night of a reading (DST)
def test_civil_night_west_grand_winter_goes_to_previous_date():
    # lon -67.85: civil - solar = -0.48 h in EST. Solar 00:18 on 2024-01-15 -> 23:49 EST on 01-14.
    assert F.reading_night(d(2024, 1, 15), 0.3, -67.85, "America/New_York") == d(2024, 1, 14)
    assert F.reading_night(d(2024, 1, 15), 0.6, -67.85, "America/New_York") == d(2024, 1, 15)


def test_civil_night_west_grand_summer_stays_on_date():
    # EDT: civil - solar = +0.52 h, so solar 00:18 is 00:49 EDT on the same date.
    t = F.reading_civil_time(d(2024, 7, 15), 0.3, -67.85, "America/New_York")
    assert t.date() == d(2024, 7, 15) and (t.hour, t.minute) == (0, 49)


def test_civil_night_across_spring_forward_and_no_view_time():
    # 2024-03-10 is the US spring-forward date; solar 01:30 at lon -86.13 = 07:14Z = 01:14 CST (before 02:00 local switch).
    t = F.reading_civil_time(d(2024, 3, 10), 1.5, -86.13, "America/Chicago")
    assert (t.date(), t.hour, t.minute) == (d(2024, 3, 10), 1, 14)
    t = F.reading_civil_time(d(2024, 3, 11), 1.5, -86.13, "America/Chicago")
    assert (t.hour, t.minute) == (2, 14)                                    # CDT the next night
    assert F.reading_night(d(2024, 3, 11), None, -86.13, "America/Chicago") == d(2024, 3, 11)


def test_local_night_window_excludes_0400():
    assert F.local_night(u(2024, 1, 10, 6, 0), "America/Chicago") == d(2024, 1, 10)     # 00:00 CST
    assert F.local_night(u(2024, 1, 10, 9, 59), "America/Chicago") == d(2024, 1, 10)    # 03:59
    assert F.local_night(u(2024, 1, 10, 10, 0), "America/Chicago") is None              # 04:00


# ---------------------------------------------------------------- truth
def _vals(night_utc_start, temps, step_min=15):
    return [(night_utc_start + dt.timedelta(minutes=step_min * i), t) for i, t in enumerate(temps)]


def test_truth_even_count_median_and_minimum_three_values():
    base = u(2020, 1, 10, 6, 0)                                             # 00:00 CST
    s = {"source": "usgs", "seriesId": "x", "tz": "America/Chicago", "values": _vals(base, [1.0, 2.0, 4.0, 10.0])}
    assert F.lake_truth([s]) == {d(2020, 1, 10): 3.0}                       # mean of the middle two
    s2 = {**s, "values": _vals(base, [1.0, 2.0])}
    assert F.lake_truth([s2]) == {}                                         # fewer than 3 values


def test_truth_revised_over_raw_and_median_across_series():
    base = u(2020, 1, 10, 6, 0)
    mk = lambda name, t: {"source": "cwms", "seriesId": f"LRL:{name}", "name": name, "tz": "America/Chicago",  # noqa: E731
                          "values": _vals(base, [t, t, t])}
    raw = mk("Finney.Temp-Water.Inst.15Minutes.0.USGS-raw", 100.0)
    rev1 = mk("Finney.Temp-Water.Inst.15Minutes.0.USGS-rev", 5.0)
    rev2 = mk("Finney.Temp-Water.Inst.15Minutes.0.LRGS-rev", 6.0)
    assert F.lake_truth([raw, rev1, rev2]) == {d(2020, 1, 10): 5.5}         # raw dropped, median of two revised
    assert F.lake_truth([raw]) == {d(2020, 1, 10): 100.0}                   # raw only: used
    assert F.is_revised({"source": "usgs", "seriesId": "abc"})


def test_truth_window_respects_dst():
    # 2020-07-10 00:00 CDT = 05:00Z; 05:00Z in January would be 23:00 CST the night before.
    s = {"source": "usgs", "seriesId": "x", "tz": "America/Chicago", "values": _vals(u(2020, 7, 10, 5, 0), [7.0, 7.0, 7.0])}
    assert F.lake_truth([s]) == {d(2020, 7, 10): 7.0}
    s = {**s, "values": _vals(u(2020, 1, 10, 5, 0), [7.0, 7.0, 7.0])}
    assert F.lake_truth([s]) == {}


# ---------------------------------------------------------------- pairing with the publication delay
def test_newest_published_uses_p_plus_10():
    nights = [d(2020, 1, 1), d(2020, 1, 5)]
    assert F.newest_published(nights, d(2020, 1, 10)) is None                # 01-01 is published from 01-11
    assert F.newest_published(nights, d(2020, 1, 11)) == d(2020, 1, 1)
    assert F.newest_published(nights, d(2020, 1, 14)) == d(2020, 1, 1)      # 01-05 not yet published
    assert F.newest_published(nights, d(2020, 1, 15)) == d(2020, 1, 5)      # published from P + 10
    assert F.newest_published([d(2017, 12, 30)], d(2018, 1, 20)) is None     # outside the fit period


def test_choose_reading_newest_and_ties():
    t1, t2 = u(2020, 1, 1, 7), u(2020, 1, 1, 8)
    assert F.choose_reading([(t1, 1.0), (t2, 3.0)]) == 3.0
    assert F.choose_reading([(t2, 2.0), (t2, 4.0), (t1, 9.0)]) == 3.0
    assert F.choose_reading([(None, 9.0), (t1, 1.0)]) == 1.0
    assert F.choose_reading([(None, 1.0), (None, 2.0)]) == 1.5


# ---------------------------------------------------------------- fit, minimums, fail rules
def _synthetic(offset=1.5, lakes=TRAIN, days=500, sat_every=3, wiggle=0.5):
    truth, m, sat = {}, {}, {}
    start = d(2019, 1, 1)
    for k, lake in enumerate(lakes):
        truth[lake], m[lake], sat[lake] = {}, {}, {}
        for i in range(days):
            n = start + dt.timedelta(days=i)
            truth[lake][n] = 10.0 + k + (i % 7) * wiggle
            m[lake][n] = truth[lake][n] + 2.0                    # the model runs warm
            if i % sat_every == 0:
                sat[lake][n] = truth[lake][n] + offset           # skin = water + offset
    return truth, m, sat


def test_fit_recovers_offset_and_reports_curve():
    truth, m, sat = _synthetic(wiggle=0.0)                                   # steady water: an old reading stays right
    rec = F.fit(truth, m, sat)
    assert rec["status"] == "OK" and rec["failedMinimums"] == []
    assert rec["offsetC"] == 1.5
    assert rec["tau"] == 60.0 and rec["tauAtGridEdge"] is True                # perfect satellite: the slowest decay wins
    assert len(rec["maeByTauC"]) == 120 and rec["maeByTauC"]["0.5"] > rec["maeByTauC"]["60.0"]
    assert rec["counts"]["passPairs"] == sum(len(v) for v in sat.values())
    assert all(v["tauPairs"] > 0 for v in rec["counts"]["perLake"].values())


def test_fit_tau_interior_when_old_readings_go_stale():
    truth, m, sat = _synthetic()                                             # water changes night to night
    rec = F.fit(truth, m, sat)
    assert rec["status"] == "OK" and rec["offsetC"] == 1.5
    assert 0.5 < rec["tau"] < 60.0 and rec["tauAtGridEdge"] is False
    assert rec["maeByTauC"][f"{rec['tau']:.1f}"] == min(rec["maeByTauC"].values())


def test_fit_tau_pairs_respect_the_delay():
    truth, m, sat = _synthetic(days=40, sat_every=1)
    rec = F.fit(truth, m, sat)
    assert rec["counts"]["perLake"]["T1|XX"]["tauPairs"] == 40 - 10          # the first 10 nights have nothing published


def test_fit_minimums_and_nothing_frozen():
    truth, m, sat = _synthetic(days=150, sat_every=3)                       # 150 pass pairs, 420 tau pairs
    rec = F.fit(truth, m, sat)
    assert rec["status"] == "MINIMUM_NOT_MET"
    assert rec["failedMinimums"] == ["PASS_PAIRS_BELOW_200", "TAU_PAIRS_BELOW_1000"]
    assert rec["offsetC"] is None and rec["tau"] is None and rec["maeByTauC"] is None
    truth, m, sat = _synthetic(lakes=TRAIN[:2], days=600, sat_every=2)      # 600 pass pairs but only 2 lakes
    rec = F.fit(truth, m, sat)
    assert rec["failedMinimums"] == ["FEWER_THAN_3_LAKES_WITH_20_PASS_PAIRS"]
    truth, m, sat = _synthetic(days=330, sat_every=1)                       # 3 x 320 = 960 tau pairs
    rec = F.fit(truth, m, sat)
    assert rec["failedMinimums"] == ["TAU_PAIRS_BELOW_1000"]


def test_fit_tie_takes_smaller_tau():
    truth, m, sat = _synthetic()
    for lake in m:                                                           # M equal to truth and satellite exact
        m[lake] = dict(truth[lake])
    rec = F.fit(truth, m, sat)
    assert rec["tau"] == 0.5                                                 # every tau gives MAE 0: the smallest wins


def test_s_value_is_never_below_zero_and_is_unchanged_above_it():
    assert F.S_FLOOR_C == 0.0
    assert F.s_value(0.5, -15.0, 0.0, 10, 10.0) == 0.0                       # unfloored: 0.5 + 0.5 * -15.5 = -7.25
    assert F.s_value(10.0, 6.0, 1.0, 10, 10.0) == 7.5                        # 10 + 0.5 * (6 - 1 - 10)
    assert F.s_value(4.0, -2.0, 0.0, 10, 10.0) == 1.0                        # a sub-zero reading still counts; only S is floored


def test_fit_uses_the_floor_but_leaves_the_offset_and_pairs_alone(monkeypatch):
    truth, m, sat = _synthetic()
    for lake in truth:
        for n in truth[lake]:
            truth[lake][n] = m[lake][n] = 0.0                                # ice-covered: water and model at 0 C
        sat[lake] = {n: (-20.0 if i % 3 == 0 else 0.0) for i, n in enumerate(sorted(sat[lake]))}
    rec = F.fit(truth, m, sat)
    assert rec["status"] == "OK" and rec["offsetC"] == 0.0                   # the median of the raw readings, not floored
    assert set(rec["maeByTauC"].values()) == {0.0} and rec["tau"] == 0.5     # floored, the ice readings do no harm
    monkeypatch.setattr(F, "S_FLOOR_C", float("-inf"))
    unfloored = F.fit(truth, m, sat)
    assert unfloored["maeByTauC"]["60.0"] > 1.0                              # without the floor they would
    assert unfloored["offsetC"] == rec["offsetC"] and unfloored["counts"] == rec["counts"]


# ---------------------------------------------------------------- archive refusals
def _archive(tmp_path, day="2020-01-10", min_pixels=1, readings=None, buffer_px=2, products=None,
             date_field=None, rules=None, complete=None):
    a = tmp_path / "archive" / day[:4]
    a.mkdir(parents=True, exist_ok=True)
    doc = {"date": date_field or day, "complete": True,
           "products": {p: {"complete": (complete or {}).get(p, True)} for p in (products or F.REQUIRED_PRODUCTS)},
           "readings": readings if readings is not None else
           [{"lakeId": "T1|XX", "status": "OK", "skinTempK": 283.15, "viewTimeLocalSolarH": 1.5, "product": "VNP21A1N"}],
           "rules": {**F.skin_temp_defaults()["rules"], "minPixels": min_pixels, "cloudBufferPx": buffer_px, **(rules or {})}}
    (a / f"{day}.json").write_text(json.dumps(doc))
    return str(tmp_path / "archive")


def test_archive_refuses_min_pixels_not_1(tmp_path):
    arch = _archive(tmp_path, min_pixels=3)
    with pytest.raises(SystemExit, match="minPixels"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_archive_refuses_a_non_default_cloud_buffer(tmp_path):
    arch = _archive(tmp_path, buffer_px=0)
    with pytest.raises(SystemExit, match="cloudBufferPx"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_archive_refuses_a_missing_product_and_a_wrong_date_field(tmp_path):
    args = ({"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})
    with pytest.raises(SystemExit, match="products are"):
        F.load_archive(_archive(tmp_path / "a", products=["VNP21A1N"]), *args)
    with pytest.raises(SystemExit, match="date field"):
        F.load_archive(_archive(tmp_path / "b", date_field="2020-01-11"), *args)
    src = open(os.path.join(HERE, "..", "..", "..", "jobs", "lake-skin-temp", "skin_temp.py"), encoding="utf-8").read()
    line = next(x for x in src.splitlines() if x.startswith("DEFAULT_PRODUCTS"))
    assert all(f'"{p}"' in line for p in F.REQUIRED_PRODUCTS) and line.count('"') == 2 * len(F.REQUIRED_PRODUCTS)


def test_archive_lists_lakes_without_any_record(tmp_path):
    arch = _archive(tmp_path, readings=[{"lakeId": "T1|XX", "status": "CLOUDY"}])
    lakes = {"T1|XX", "T2|XX"}
    _, cov = F.load_archive(arch, lakes, {x: -86.0 for x in lakes}, {x: "America/Chicago" for x in lakes})
    assert cov["lakesWithoutRecords"] == ["T2|XX"]               # a cloudy lake has a record; an unrequested one has none


def test_archive_reports_expected_present_and_missing_nights(tmp_path):
    _archive(tmp_path)
    arch = _archive(tmp_path, day="2020-01-12")
    _, cov = F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})
    assert (cov["nightsExpected"], cov["nightsPresent"], cov["nightsMissing"]) == (2922, 2, 2920)
    assert "2020-01-11" in cov["missingNights"] and "2020-01-12" not in cov["missingNights"]
    (tmp_path / "archive" / "copy").mkdir()
    (tmp_path / "archive" / "copy" / "2020-01-12.json").write_text((tmp_path / "archive" / "2020" / "2020-01-12.json").read_text())
    with pytest.raises(SystemExit, match="second archive file"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_skin_temp_defaults_read_from_source():
    want = F.skin_temp_defaults()
    assert want["rules"]["cloudBufferPx"] == F.REQUIRED_CLOUD_BUFFER_PX and want["rules"]["minPixels"] == 1
    assert want["rules"]["validRawMin"] == 7500
    assert set(want["rules"]) == {"qa", "validRawMin", "shore", "cloudBufferPx", "minPixels", "statistic"}
    assert set(want["products"]) == F.REQUIRED_PRODUCTS


@pytest.mark.parametrize("rules", [{"statistic": "mean"}, {"validRawMin": 7000}, {"qa": "x"}, {"extra": 1}])
def test_archive_refuses_rules_other_than_skin_temp_defaults(tmp_path, rules):
    arch = _archive(tmp_path, rules=rules)
    with pytest.raises(SystemExit, match="not skin_temp.py's defaults"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_archive_coverage_per_product_and_lake_and_backfill_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "FIT_FIRST", d(2020, 1, 10))
    monkeypatch.setattr(F, "FIT_LAST", d(2020, 1, 11))
    args = ({"T1|XX", "T2|XX"}, {"T1|XX": -86.0, "T2|XX": -86.0}, {"T1|XX": "America/Chicago", "T2|XX": "America/Chicago"})
    arch = _archive(tmp_path, day="2020-01-10", readings=[
        {"lakeId": "T1|XX", "status": "OK", "skinTempK": 283.15, "viewTimeLocalSolarH": 1.5, "product": "VNP21A1N"},
        {"lakeId": "T2|XX", "status": "CLOUDY"}])
    _, cov = F.load_archive(arch, *args)
    assert cov["backfillComplete"] is False
    assert cov["perProduct"]["VNP21A1N"] == {"datesComplete": 1, "datesArchivedNotComplete": 0, "datesMissing": 1}
    assert cov["perLake"] == {"T1|XX": {"datesWithAnyRecord": 1, "nightsWithChosenReading": 1},
                              "T2|XX": {"datesWithAnyRecord": 1, "nightsWithChosenReading": 0}}
    _archive(tmp_path, day="2020-01-11", readings=[], complete={"VJ221A1N": False})
    _, cov = F.load_archive(arch, *args)
    assert cov["backfillComplete"] is False and cov["perProduct"]["VJ221A1N"]["datesArchivedNotComplete"] == 1
    _archive(tmp_path, day="2020-01-11", readings=[])
    _, cov = F.load_archive(arch, *args)
    assert cov["backfillComplete"] is True and cov["perProduct"]["VJ221A1N"]["datesComplete"] == 2


def test_archive_refuses_a_reading_that_is_not_finite(tmp_path):
    arch = _archive(tmp_path, readings=[{"lakeId": "T1|XX", "status": "OK", "skinTempK": float("nan"),
                                         "viewTimeLocalSolarH": 1.5, "product": "VNP21A1N"}])
    with pytest.raises(SystemExit, match="not finite"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_archive_refuses_scored_lake_reading(tmp_path):
    arch = _archive(tmp_path, readings=[{"lakeId": SCORED, "status": "OK", "skinTempK": 280.0}])
    with pytest.raises(SystemExit, match="not a training lake"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_archive_refuses_dates_outside_window(tmp_path):
    arch = _archive(tmp_path, day="2026-01-02")
    with pytest.raises(SystemExit, match="outside"):
        F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})


def test_archive_reading_in_celsius_and_night(tmp_path):
    arch = _archive(tmp_path)
    sat, cov = F.load_archive(arch, {"T1|XX"}, {"T1|XX": -86.0}, {"T1|XX": "America/Chicago"})
    assert sat == {"T1|XX": {d(2020, 1, 10): pytest.approx(10.0)}} and cov["files"] == 1 and cov["readingsOk"] == 1


# ---------------------------------------------------------------- truth / forcing refusals
LSHA = "f" * 64


def _truth_dir(path, docs, list_sha=LSHA):
    """A finished fetch-truth folder: docs is [(file name, document)]."""
    path.mkdir(exist_ok=True)
    items = []
    for name, doc in docs:
        sha = F.write_json(str(path / name), doc)
        items.append({"file": name, "lakeId": doc["lakeId"], "seriesId": doc.get("seriesId"), "sha256": sha})
    F.write_json(str(path / "truth.provenance.json"),
                 {"schema": F.SCHEMA, "step": "fetch-truth", "listSha256": list_sha, "files": items})
    return str(path)


def _truth_doc(lake="T1|XX", values=(("2020-01-10T07:00:00Z", 5.0),), series="x"):
    return {"lakeId": lake, "source": "usgs", "seriesId": series, "tz": "America/Chicago", "unit": "C",
            "values": [list(v) for v in values]}


def test_truth_dir_refuses_scored_lake_and_out_of_window(tmp_path):
    with pytest.raises(SystemExit, match="not a training lake"):
        F.load_truth_dir(_truth_dir(tmp_path / "a", [("a.json", _truth_doc(SCORED))]), {"T1|XX"}, LSHA)
    late = _truth_doc(values=[("2026-01-10T07:00:00Z", 5.0)])
    with pytest.raises(SystemExit, match="outside the 2018-2025"):
        F.load_truth_dir(_truth_dir(tmp_path / "b", [("a.json", late)]), {"T1|XX"}, LSHA)


def test_truth_dir_refuses_a_value_that_is_not_a_number(tmp_path):
    bad = _truth_doc(values=[("2020-01-10T07:00:00Z", float("nan"))])
    with pytest.raises(SystemExit, match="not a number"):
        F.load_truth_dir(_truth_dir(tmp_path / "t", [("a.json", bad)]), {"T1|XX"}, LSHA)


def test_truth_dir_refuses_an_interrupted_fetch(tmp_path):
    t = _truth_dir(tmp_path / "t", [("a.json", _truth_doc())])
    os.remove(os.path.join(t, "truth.provenance.json"))
    with pytest.raises(SystemExit, match="did not finish"):
        F.load_truth_dir(t, {"T1|XX"}, LSHA)


def test_truth_dir_refuses_missing_extra_and_edited_files(tmp_path):
    docs = [("a.json", _truth_doc(series="rev")), ("b.json", _truth_doc(series="raw"))]
    t = _truth_dir(tmp_path / "gone", docs)
    os.remove(os.path.join(t, "a.json"))                         # without this check the lake would fall back to raw
    with pytest.raises(SystemExit, match="exactly the files"):
        F.load_truth_dir(t, {"T1|XX"}, LSHA)
    t = _truth_dir(tmp_path / "extra", docs)
    F.write_json(os.path.join(t, "c.json"), _truth_doc(series="c"))
    with pytest.raises(SystemExit, match="exactly the files"):
        F.load_truth_dir(t, {"T1|XX"}, LSHA)
    t = _truth_dir(tmp_path / "edited", docs)
    with open(os.path.join(t, "a.json"), "a") as fh:
        fh.write(" ")
    with pytest.raises(SystemExit, match="does not match its provenance"):
        F.load_truth_dir(t, {"T1|XX"}, LSHA)


def test_truth_dir_refuses_another_list_and_a_missing_lake_and_flags_empty_series(tmp_path):
    t = _truth_dir(tmp_path / "t", [("a.json", _truth_doc()), ("b.json", _truth_doc(values=(), series="none"))])
    with pytest.raises(SystemExit, match="not the frozen"):
        F.load_truth_dir(t, {"T1|XX"}, "0" * 64)
    with pytest.raises(SystemExit, match="no data file for training lakes"):
        F.load_truth_dir(t, {"T1|XX", "T2|XX"}, LSHA)
    _, tz, empty = F.load_truth_dir(t, {"T1|XX"}, LSHA)
    assert tz == {"T1|XX": "America/Chicago"} and empty == ["T1|XX: none"]


def _forcing_dir(path, items, list_sha=LSHA, body=b"{}"):
    path.mkdir(exist_ok=True)
    (path / "f.json").write_bytes(body)
    (path / "forcing.provenance.json").write_text(json.dumps(
        {"schema": F.SCHEMA, "step": "fetch-forcing", "listSha256": list_sha, "items": items}))
    return str(path)


def test_forcing_dir_refuses_scored_lake_tampering_and_another_list(tmp_path):
    sha = hashlib.sha256(b"{}").hexdigest()
    good = {"lakeId": "T1|XX", "file": "f.json", "sha256": sha}
    with pytest.raises(SystemExit, match="not a training lake"):
        F.load_forcing_dir(_forcing_dir(tmp_path / "a", [{**good, "lakeId": SCORED}]), {"T1|XX"}, LSHA)
    with pytest.raises(SystemExit, match="does not match"):
        F.load_forcing_dir(_forcing_dir(tmp_path / "b", [{**good, "sha256": "0"}]), {"T1|XX"}, LSHA)
    with pytest.raises(SystemExit, match="not the frozen"):
        F.load_forcing_dir(_forcing_dir(tmp_path / "c", [good], list_sha="0" * 64), {"T1|XX"}, LSHA)
    with pytest.raises(SystemExit, match="no data file for training lakes"):
        F.load_forcing_dir(_forcing_dir(tmp_path / "d", []), {"T1|XX"}, LSHA)
    with pytest.raises(SystemExit, match="every day"):
        F.load_forcing_dir(_forcing_dir(tmp_path / "e", [good]), {"T1|XX"}, LSHA)
    wrong_step = _forcing_dir(tmp_path / "g", [good])
    os.rename(os.path.join(wrong_step, "forcing.provenance.json"), os.path.join(wrong_step, "truth.provenance.json"))
    with pytest.raises(SystemExit, match="is not a"):
        F.load_truth_dir(wrong_step, {"T1|XX"}, LSHA)


def test_m0_hindcast_covers_fit_nights_only():
    days, start = [], F.FORCING_START
    while start <= F.FORCING_END:
        days.append(start.isoformat())
        start += dt.timedelta(days=1)
    n = len(days)
    doc = {"daily": {"time": days, "temperature_2m_mean": [10.0] * n, "shortwave_radiation_sum": [10.0] * n,
                     "wind_speed_10m_mean": [3.0] * n, "relative_humidity_2m_mean": [70.0] * n}}
    m = F.lake_m0(doc)
    assert min(m) == F.FIT_FIRST and max(m) == F.FIT_LAST and len(m) == (F.FIT_LAST - F.FIT_FIRST).days + 1


# ---------------------------------------------------------------- request limits
def test_requests_outside_the_fit_window_are_refused():
    with pytest.raises(SystemExit, match="one calendar year"):
        F.check_url(F.USGS_CONTINUOUS + "?datetime=2018-01-01T00:00:00Z/2026-12-31T00:00:00Z")
    with pytest.raises(SystemExit, match="one calendar year"):
        F.check_url(F.CWMS_TIMESERIES + "?begin=2018-01-01T00:00:00Z&end=2026-01-01T00:00:00Z")
    with pytest.raises(SystemExit, match="one calendar year"):               # 8 years at once: CWMS answers HTTP 408
        F.check_url(F.CWMS_TIMESERIES + f"?begin={F.READ_FROM_UTC}&end={F.READ_TO_UTC}")
    for a, b in F.YEAR_WINDOWS:
        F.check_url(F.CWMS_TIMESERIES + "?" + F.urllib.parse.urlencode({"begin": a, "end": b}))
    with pytest.raises(SystemExit, match="not allowlisted"):
        F.check_url("https://example.com/x")
    with pytest.raises(SystemExit, match="outside|one calendar year"):       # 8 years at once: the API allows 3
        F.check_url(F.USGS_CONTINUOUS + "?datetime=" + F.READ_FROM_UTC + "/" + F.READ_TO_UTC)
    for a, b in F.USGS_WINDOWS:
        F.check_url(F.USGS_CONTINUOUS + f"?datetime={a}/{b}")
        F.check_url(F.USGS_CONTINUOUS.replace("/v0/", "/v1/") + f"?datetime={a}/{b}")


def test_usgs_windows_cover_exactly_the_fit_period():
    assert F.USGS_WINDOWS[0][0] == F.READ_FROM_UTC and F.USGS_WINDOWS[-1][1] == F.READ_TO_UTC and len(F.USGS_WINDOWS) == 8
    for (_, end), (start, _) in zip(F.USGS_WINDOWS, F.USGS_WINDOWS[1:]):
        assert F.parse_utc(start) - F.parse_utc(end) == dt.timedelta(seconds=1)


def test_redirect_is_checked_before_it_is_followed():
    h = F._CheckedRedirect()
    q = "?datetime={}/{}".format(*F.USGS_WINDOWS[0])
    req = F.urllib.request.Request(F.USGS_CONTINUOUS + q)
    v1 = F.USGS_CONTINUOUS.replace("/v0/", "/v1/") + q
    assert h.redirect_request(req, None, 301, "", {}, v1).full_url == v1
    for bad in ("https://example.com/x", F.USGS_CONTINUOUS + "?datetime=2026-01-01T00:00:00Z/2026-12-31T23:59:59Z"):
        with pytest.raises(SystemExit, match="REFUSED"):
            h.redirect_request(req, None, 301, "", {}, bad)


def _by_year(pages):
    """A fake USGS: {year: page}, an empty page for the other years."""
    return lambda url: json.dumps(pages.get(F.urllib.parse.parse_qs(F.urllib.parse.urlparse(url).query)["datetime"][0][:4],
                                            {"features": []})).encode()


def test_usgs_values_parse_and_refuse():
    page = {"features": [{"properties": {"time": "2020-01-10T06:00:00Z", "value": "5.5", "approval_status": "Approved"}},
                         {"properties": {"time": "2020-01-10T06:15:00Z", "value": None, "approval_status": "Approved"}},
                         {"properties": {"time": "2020-01-10T06:20:00Z", "value": "NaN", "approval_status": "Approved"}},
                         {"properties": {"time": "2020-01-10T06:30:00Z", "value": "9", "approval_status": "Estimated"}}],
            "links": []}
    prov, windows = [], []
    assert F.usgs_values("s1", _by_year({"2020": page}), prov, windows) == [(u(2020, 1, 10, 6, 0), 5.5)]
    assert len(prov) == 8 and [w["valuesServed"] for w in windows] == [0, 0, 4, 0, 0, 0, 0, 0]
    assert windows[2]["valuesUsed"] == 1 and windows[2]["first"].startswith("2020-01-10T06:00")
    with pytest.raises(SystemExit, match="outside the requested"):           # a 2020 value in answer to the 2019 request
        F.usgs_values("s1", _by_year({"2019": page}), [])
    with pytest.raises(SystemExit, match="no features list"):
        F.usgs_values("s1", _by_year({"2020": {"code": "x"}}), [])
    page["features"][0]["properties"].pop("approval_status")
    with pytest.raises(SystemExit, match="approval_status"):
        F.usgs_values("s1", _by_year({"2020": page}), [])


def test_usgs_paging_is_followed_to_the_end():
    def page(minute, nxt=None):
        return {"features": [{"properties": {"time": f"2018-01-10T06:{minute:02d}:00Z", "value": "5", "approval_status": "Approved"}}]
                if minute is not None else [], "links": [{"rel": "next", "href": nxt}] if nxt else []}
    pages = {"p2": page(15, "p3"), "p3": page(None, "p4")}                  # an empty page ends the paging
    first = [page(0, "p2")]

    def fetch(url):
        return json.dumps(pages[url] if url in pages else first[0] if "2018-01-01" in url else page(None)).encode()
    assert [t.minute for t, _ in F.usgs_values("s1", fetch, [])] == [0, 15]
    pages["p3"] = page(30, "p2")
    with pytest.raises(SystemExit, match="repeats a page"):
        F.usgs_values("s1", fetch, [])


def test_http_get_retries_a_dropped_read_and_checks_redirects(monkeypatch):
    assert any(isinstance(h, F._CheckedRedirect) for h in F._OPENER.handlers)
    url = F.USGS_CONTINUOUS + "?datetime={}/{}".format(*F.USGS_WINDOWS[0])
    errors = [F.http.client.IncompleteRead(b""), ConnectionResetError()]

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return url

        def read(self):
            if errors:
                raise errors.pop()
            return b"ok"
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    monkeypatch.setattr(F._OPENER, "open", lambda req, timeout: Response())
    assert F.http_get(url) == b"ok" and errors == []


def test_http_get_retries_a_request_timeout_408(monkeypatch):
    url = F.CWMS_TIMESERIES + "?" + F.urllib.parse.urlencode(dict(zip(("begin", "end"), F.YEAR_WINDOWS[0])))
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return url

        def read(self):
            return b"ok"

    def open_(req, timeout):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise F.urllib.error.HTTPError(url, 408, "Request Timeout", {}, None)
        return Response()
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    monkeypatch.setattr(F._OPENER, "open", open_)
    assert F.http_get(url) == b"ok" and len(calls) == 2

    def always_404(req, timeout):
        raise F.urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    monkeypatch.setattr(F._OPENER, "open", always_404)
    with pytest.raises(F.urllib.error.HTTPError):                            # not every error is retried
        F.http_get(url)


def _cwms_by_year(by_year):
    """A CWMS stub that answers each one-year request with by_year[year] (default: no values) and checks every URL."""
    def fetch(url):
        F.check_url(url)
        year = int(F.urllib.parse.parse_qs(F.urllib.parse.urlparse(url).query)["begin"][0][:4])
        return json.dumps(by_year.get(year, {"units": "C", "values": []})).encode()
    return fetch


def test_cwms_values_units_and_quality():
    ms = int(u(2020, 1, 10, 6, 0).timestamp() * 1000)
    body = {"units": "C", "values": [[ms, 5.0, 0], [ms + 1, 6.0, 4], [ms + 2, 7.0, 16], [ms + 3, None, 0], [ms + 4, float("nan"), 0]]}
    assert F.cwms_values("LRL", "n", _cwms_by_year({2020: body}), []) == [(u(2020, 1, 10, 6, 0), 5.0)]
    late = {"units": "C", "values": [[int(u(2026, 1, 1).timestamp() * 1000), 5.0, 0]]}
    with pytest.raises(SystemExit, match="after 2025"):
        F.cwms_values("LRL", "n", _cwms_by_year({2025: late}), [])
    body["units"] = "F"
    with pytest.raises(SystemExit, match="units"):
        F.cwms_values("LRL", "n", _cwms_by_year({2020: body}), [])


def test_cwms_asks_one_calendar_year_at_a_time_and_keeps_year_boundaries():
    first = int(u(2019, 1, 1, 0, 0).timestamp() * 1000)                  # the first instant of a year window
    last = int(u(2018, 12, 31, 23, 45).timestamp() * 1000)
    years = {2018: {"units": "C", "values": [[last, 4.0, 0]]}, 2019: {"units": "C", "values": [[first, 4.5, 0]]}}
    prov = []
    got = F.cwms_values("LRL", "n", _cwms_by_year(years), prov)
    assert got == [(u(2018, 12, 31, 23, 45), 4.0), (u(2019, 1, 1, 0, 0), 4.5)]
    asked = [F.urllib.parse.parse_qs(F.urllib.parse.urlparse(p["url"]).query) for p in prov]
    assert [(q["begin"][0], q["end"][0]) for q in asked] == F.YEAR_WINDOWS
    assert F.YEAR_WINDOWS[0][0] == F.READ_FROM_UTC and F.YEAR_WINDOWS[-1][1] == F.READ_TO_UTC


def test_cwms_value_outside_the_requested_year_is_refused():
    stray = {"units": "C", "values": [[int(u(2019, 6, 1).timestamp() * 1000), 5.0, 0]]}   # served in answer to 2020
    with pytest.raises(SystemExit, match="outside the requested 2020"):
        F.cwms_values("LRL", "n", _cwms_by_year({2020: stray}), [])


def test_cwms_empty_page_with_a_next_page_is_followed():
    ms = int(u(2020, 1, 10, 6, 0).timestamp() * 1000)
    pages = {None: {"units": "C", "values": [], "next-page": "p2"}, "p2": {"units": "C", "values": [[ms, 5.0, 0]]}}

    def fetch(url):
        q = F.urllib.parse.parse_qs(F.urllib.parse.urlparse(url).query)
        if q["begin"][0][:4] != "2020":
            return b'{"units": "C", "values": []}'
        return json.dumps(pages[q.get("page", [None])[0]]).encode()
    assert F.cwms_values("LRL", "n", fetch, []) == [(u(2020, 1, 10, 6, 0), 5.0)]
    pages["p2"]["next-page"] = "p2"
    with pytest.raises(SystemExit, match="repeats page"):
        F.cwms_values("LRL", "n", fetch, [])
    with pytest.raises(SystemExit, match="no values list"):
        F.cwms_values("LRL", "n", lambda url: b'{"units": "C"}', [])


def test_fit_computes_on_any_backfill_and_lists_every_lake():
    truth, m, sat = _synthetic()                                             # one fit, final: no counts-only mode
    rec = F.fit(truth, m, sat, lakes=TRAIN + ["T4|XX"])
    assert rec["status"] == "OK" and rec["offsetC"] is not None and rec["tau"] is not None
    assert rec["counts"]["perLake"]["T4|XX"] == {"truthNights": 0, "mNights": 0, "satelliteNights": 0, "passPairs": 0,
                                                 "tauPairs": 0}


def test_fit_output_is_write_once(tmp_path):
    out = tmp_path / "fit.json"
    out.write_text("{}")
    with pytest.raises(SystemExit, match="write-once"):
        F.cmd_fit([], "x", "l", "fz", "t", "f", "a", str(out))


def _draft(tmp_path, sha):
    p = tmp_path / "draft.md"
    p.write_text(f"- `sha256: {sha}` (of `lakes.canonical.tsv`)\n" if sha else "`lakes: <to fill>`, `sha256: <to fill>`\n")
    return str(p)


def test_draft_list_sha_must_be_filled_and_match(tmp_path):
    with pytest.raises(SystemExit, match="no frozen list sha256"):
        F.require_draft_list_sha("a" * 64, _draft(tmp_path, None))
    good = _draft(tmp_path, "a" * 64)
    assert F.draft_list_sha256(good) == "a" * 64
    F.require_draft_list_sha("a" * 64, good)
    with pytest.raises(SystemExit, match="is not the draft's frozen list sha256"):
        F.require_draft_list_sha("b" * 64, good)


# ---------------------------------------------------------------- end to end on synthetic folders
REAL_T, REAL_S = "Lake Mattamuskeet|NC", "Falls Lake|NC"                    # LakeDirectory ids (lon needed); values synthetic


def _forcing_doc():
    days, x = [], F.FORCING_START
    while x <= F.FORCING_END:
        days.append(x.isoformat())
        x += dt.timedelta(days=1)
    n = len(days)
    return {"daily": {"time": days, "temperature_2m_mean": [10.0] * n, "shortwave_radiation_sum": [10.0] * n,
                      "wind_speed_10m_mean": [3.0] * n, "relative_humidity_2m_mean": [70.0] * n}}


def _freeze(tmp_path, lst):
    import wt_sat_1_alternatives as A
    fz = tmp_path / "water-temperature" / "wt-sat-1" / "freeze-list"
    fz.mkdir(parents=True)
    (fz / "lakes.canonical.tsv").write_bytes(open(lst, "rb").read())
    (fz / "alternatives.json").write_text(json.dumps({"seriesNearOrInsideLakes": []}))
    A.write_manifest(str(fz))
    return str(fz)


def _fit_inputs(tmp_path, sat_readings=None, extra_truth_nights=()):
    lst, sha = write_list(tmp_path, [(REAL_T, "training", "USGS-1"), (REAL_S, "scored", "USGS-2")])
    rows = F.load_list(lst, sha)
    fz = _freeze(tmp_path, lst)
    vals = [[f"{day}T0{h}:{m:02d}:00Z", 8.0] for day in ("2020-01-10", *extra_truth_nights)
            for h in (5, 6) for m in (0, 15, 30, 45)]                                            # 00:00-01:45 EST
    truth = _truth_dir(tmp_path / "truth", [("a.json", {"lakeId": REAL_T, "source": "usgs", "seriesId": "x", "sensor": "USGS-1",
                                                        "tz": "America/New_York", "unit": "C", "values": vals})], sha)
    body = json.dumps(_forcing_doc()).encode()
    forcing = _forcing_dir(tmp_path / "forcing", [{"lakeId": REAL_T, "file": "f.json",
                                                   "sha256": hashlib.sha256(body).hexdigest()}], sha, body)
    arch = _archive(tmp_path, readings=sat_readings if sat_readings is not None else
                    [{"lakeId": REAL_T, "status": "OK", "skinTempK": 283.15, "viewTimeLocalSolarH": 1.5, "product": "VNP21A1N"}])
    return rows, sha, lst, fz, truth, forcing, arch, _draft(tmp_path, sha)


def test_fit_end_to_end_on_synthetic_folders(tmp_path, monkeypatch):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    out = tmp_path / "fit.json"
    monkeypatch.setattr(F, "DRAFT", draft)
    args = ["fit", "--list", lst, "--list-sha256", sha, "--freeze-dir", fz, "--truth", truth, "--forcing", forcing,
            "--archive", arch]
    assert F.main(args + ["--out", str(out)]) == 3                               # a minimum is not met: final, exit 3
    doc = json.loads(out.read_text())
    assert doc["rules"]["sFloorC"] == 0.0
    assert doc["status"] == "MINIMUM_NOT_MET" and doc["offsetC"] is None and doc["oneFitFinal"]["finalStatus"] == "FIT_FAILED"
    assert doc["backfillComplete"] is False and doc["satelliteCoverage"]["nightsPresent"] == 1
    assert doc["satelliteCoverage"]["perLake"][REAL_T] == {"datesWithAnyRecord": 1, "nightsWithChosenReading": 1}
    assert doc["trainingLakes"] == [REAL_T] and REAL_S not in json.dumps(doc["counts"])
    assert doc["counts"]["perLake"][REAL_T]["passPairs"] == 1                     # 10.0 skin vs 8.0 truth, same night
    assert set(doc["hashes"]) >= {"list", "draft", "fitCode", "m0Source", "truthTree", "forcingTree", "archiveTree",
                                  "freeze", "alternativesCode", "eligibilityCode", "skinTempCode"}
    for key, name in (("alternativesJson", "alternatives.json"), ("manifest", "MANIFEST.sha256")):
        assert doc["hashes"]["freeze"][key] == hashlib.sha256(open(os.path.join(fz, name), "rb").read()).hexdigest()
    assert doc["hashes"]["list"]["sha256"] == sha
    final = json.loads((tmp_path / "water-temperature" / "wt-sat-1" / "fit" / "FIT_FINAL.json").read_text())
    assert final["status"] == "FIT_FAILED" and final["failedMinimums"] and final["backfillComplete"] is False
    assert final["outSha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    with pytest.raises(SystemExit, match="write-once"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(out), draft=draft)


def test_one_fit_final(tmp_path):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    reg = tmp_path / "water-temperature" / "wt-sat-1" / "fit"
    assert F.fit_dir(fz) == str(reg) and F.fit_dir(fz + "/") == str(reg)
    doc = F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "fit-a.json"), draft=draft)
    assert sorted(os.listdir(reg)) == ["FIT_FINAL.json", "FIT_STARTED.json", "fit.json"]
    assert (reg / "fit.json").read_text() == (tmp_path / "fit-a.json").read_text()
    started = json.loads((reg / "FIT_STARTED.json").read_text())
    assert started["out"] == str(tmp_path / "fit-a.json") and doc["oneFitFinal"]["startedAt"] == started["startedAt"]
    with pytest.raises(SystemExit, match="one fit, final"):                  # a failed fit is final too
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "fit-b.json"), draft=draft)
    assert not (tmp_path / "fit-b.json").exists()
    for f in ("fit.json", "FIT_FINAL.json"):
        os.chmod(reg / f, 0o644)
        (reg / f).unlink()                                                   # even a started-only fit blocks a second one
    with pytest.raises(SystemExit, match="one fit, final"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "fit-c.json"), draft=draft)


def test_claim_is_exclusive(tmp_path):
    reg = tmp_path / "fit"
    F.claim_fit(str(reg), {"x": 1})
    with pytest.raises(SystemExit, match="one fit, final"):
        F.claim_fit(str(reg), {"x": 2})
    with pytest.raises(SystemExit, match="one fit, final"):
        F.write_exclusive(str(reg / "FIT_STARTED.json"), {"x": 3})


def test_fit_refuses_before_claiming(tmp_path):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    with pytest.raises(SystemExit, match="no frozen list sha256"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "o1.json"), draft=_draft(tmp_path, None))
    with pytest.raises(SystemExit, match="is not the draft's frozen"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "o2.json"), draft=_draft(tmp_path, "c" * 64))
    draft = _draft(tmp_path, sha)
    empty = _archive(tmp_path / "other", readings=[])
    with pytest.raises(SystemExit, match="no record at all"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, empty, str(tmp_path / "o3.json"), draft=draft)
    with open(os.path.join(fz, "lakes.canonical.tsv"), "ab") as fh:
        fh.write(b"\n")
    with pytest.raises(SystemExit, match="byte-for-byte"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "o4.json"), draft=draft)
    assert not os.path.exists(F.fit_dir(fz))


def test_training_series_from_freeze_folder(tmp_path):
    import wt_sat_1_alternatives as A
    lst, sha = write_list(tmp_path, [(REAL_T, "training", "USGS-1"), (REAL_S, "scored", "USGS-2")])
    base = {"source": "usgs", "surface": True, "tz": "America/New_York", "nights": 151, "nearCells": 5, "strictCells": 5}
    series = [{**base, "sensor": "USGS-1", "seriesId": "s1", "near": REAL_T, "strict": REAL_T},
              {**base, "sensor": "USGS-2", "seriesId": "s2", "near": REAL_S, "strict": REAL_S}]
    (tmp_path / "alternatives.json").write_text(json.dumps({"seriesNearOrInsideLakes": series}))
    A.write_manifest(str(tmp_path))
    got = F.training_series(str(tmp_path), F.load_list(lst, sha), sha)
    assert list(got) == [REAL_T] and got[REAL_T][0]["seriesId"] == "s1"
    with pytest.raises(SystemExit, match="not the frozen list"):
        F.training_series(str(tmp_path), F.load_list(lst, sha), "0" * 64)
    (tmp_path / "alternatives.json").write_text(json.dumps({"seriesNearOrInsideLakes": series[1:]}))
    with pytest.raises(SystemExit, match="MANIFEST"):
        F.training_series(str(tmp_path), F.load_list(lst, sha), sha)


def test_fetch_truth_folder_is_accepted_by_fit_loader(tmp_path):
    import wt_sat_1_alternatives as A
    lst, sha = write_list(tmp_path, [(REAL_T, "training", "USGS-1")])
    series = [{"source": "usgs", "surface": True, "tz": "America/New_York", "nights": 151, "nearCells": 5, "strictCells": 5,
               "sensor": "USGS-1", "seriesId": "s1", "near": REAL_T, "strict": REAL_T}]
    (tmp_path / "alternatives.json").write_text(json.dumps({"seriesNearOrInsideLakes": series}))
    A.write_manifest(str(tmp_path))
    page = {"features": [{"properties": {"time": f"2020-01-10T05:{m:02d}:00Z", "value": "8", "approval_status": "Approved"}}
                         for m in (0, 15, 30)]}
    out = str(tmp_path / "truth")
    res = F.cmd_fetch_truth(F.load_list(lst, sha), sha, str(tmp_path), out, fetch=_by_year({"2020": page}))
    assert res == {"series": 1, "requests": 8, "seriesWithoutValues": [],
                   "usgsYearsWithoutValues": [f"s1: {y}" for y in (2018, 2019, 2021, 2022, 2023, 2024, 2025)]}
    truth, tz, empty = F.load_truth_dir(out, {REAL_T}, sha)
    assert truth == {REAL_T: {d(2020, 1, 10): 8.0}} and tz == {REAL_T: "America/New_York"} and empty == []


def test_fetch_truth_checks_freeze_list_and_reports_failure(tmp_path, capsys):
    import wt_sat_1_alternatives as A
    lst, sha = write_list(tmp_path, [(REAL_T, "training", "USGS-1")])
    rows = F.load_list(lst, sha)
    other = tmp_path / "other.tsv"
    other.write_text("0\tX|XX\ttraining\tUSGS-9\n")
    fz = _freeze(tmp_path, str(other))
    with pytest.raises(SystemExit, match="byte-for-byte"):
        F.cmd_fetch_truth(rows, sha, fz, str(tmp_path / "t0"), fetch=lambda u: b"", list_path=lst)
    series = [{"source": "usgs", "surface": True, "tz": "America/New_York", "nights": 151, "nearCells": 5, "strictCells": 5,
               "sensor": "USGS-1", "seriesId": "s1", "near": REAL_T, "strict": REAL_T}]
    fz2 = tmp_path / "fz2"
    fz2.mkdir()
    (fz2 / "lakes.canonical.tsv").write_bytes(open(lst, "rb").read())
    (fz2 / "alternatives.json").write_text(json.dumps({"seriesNearOrInsideLakes": series}))
    A.write_manifest(str(fz2))

    def boom(url):
        raise OSError("network down")
    out = tmp_path / "t1"
    with pytest.raises(OSError):
        F.cmd_fetch_truth(rows, sha, str(fz2), str(out), fetch=boom, list_path=lst)
    err = capsys.readouterr().err
    assert "fetch-truth FAILED" in err and "NEW --out" in err and "Nothing was deleted" in err and str(out) in err


# ---------------------------------------------------------------- one fit, final: review fixes (crash, paths, inputs, race)
def _small_minimums(monkeypatch):
    for name in ("MIN_PASS_PAIRS", "MIN_PASS_LAKES", "MIN_PASS_PER_LAKE", "MIN_TAU_PAIRS"):
        monkeypatch.setattr(F, name, 1)


def _fit_args(sha, lst, fz, truth, forcing, arch, out):
    return ["fit", "--list", lst, "--list-sha256", sha, "--freeze-dir", fz, "--truth", truth, "--forcing", forcing,
            "--archive", arch, "--out", str(out)]


def test_cmd_fit_happy_path_is_fitted_exit_0(tmp_path, monkeypatch):
    _small_minimums(monkeypatch)                                             # 1 pass pair (01-10), 1 tau pair (01-25, P = 01-10)
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path, extra_truth_nights=("2020-01-25",))
    monkeypatch.setattr(F, "DRAFT", draft)
    out = tmp_path / "fit.json"
    assert F.main(_fit_args(sha, lst, fz, truth, forcing, arch, out)) == 0
    doc = json.loads(out.read_text())
    assert doc["status"] == "OK" and doc["oneFitFinal"]["finalStatus"] == "FITTED"
    assert doc["offsetC"] == 2.0 and doc["tau"] is not None
    reg = tmp_path / "water-temperature" / "wt-sat-1" / "fit"
    final = json.loads((reg / "FIT_FINAL.json").read_text())
    assert final["status"] == "FITTED" and final["failedMinimums"] == []
    assert final["fitSha256"] == final["outSha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert (reg / "fit.json").read_bytes() == out.read_bytes()
    assert doc["hashes"]["archiveTree"] == F.LEDGER.sha256_tree(arch)


@pytest.mark.parametrize("exc", [RuntimeError("boom"), KeyboardInterrupt()])
def test_crash_after_claim_is_final(tmp_path, monkeypatch, exc):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)

    def crash(*a, **k):
        raise exc
    monkeypatch.setattr(F, "fit", crash)
    with pytest.raises(type(exc)):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "a.json"), draft=draft)
    reg = tmp_path / "water-temperature" / "wt-sat-1" / "fit"
    final = json.loads((reg / "FIT_FINAL.json").read_text())
    assert final["status"] == "FIT_CRASHED" and final["exceptionType"] == type(exc).__name__
    assert len(final["tracebackSha256"]) == 64 and final["fitJsonWritten"] is False
    assert sorted(os.listdir(reg)) == ["FIT_FINAL.json", "FIT_STARTED.json"] and not (tmp_path / "a.json").exists()
    monkeypatch.undo()
    with pytest.raises(SystemExit, match="one fit, final"):                  # the crashed attempt is terminal
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "b.json"), draft=draft)


def test_input_folder_changed_during_the_fit_is_crashed(tmp_path, monkeypatch):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    real_fit = F.fit

    def fit_and_touch(*a, **k):
        with open(os.path.join(arch, "late.json"), "w") as fh:
            fh.write("{}")
        return real_fit(*a, **k)
    monkeypatch.setattr(F, "fit", fit_and_touch)
    with pytest.raises(F.InputsChanged, match="archiveTree"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "a.json"), draft=draft)
    final = json.loads((tmp_path / "water-temperature" / "wt-sat-1" / "fit" / "FIT_FINAL.json").read_text())
    assert final["status"] == "FIT_CRASHED" and final["exceptionType"] == "InputsChanged"
    assert not (tmp_path / "a.json").exists()


def test_freeze_folder_location_is_resolved_and_checked(tmp_path):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    reg = os.path.realpath(tmp_path / "water-temperature" / "wt-sat-1" / "fit")
    link = tmp_path / "elsewhere"
    link.mkdir()
    os.symlink(fz, link / "freeze-list")
    assert F.fit_dir(str(link / "freeze-list")) == reg                      # a symlink resolves to the one fit folder
    with pytest.raises(SystemExit, match="must sit in"):
        F.fit_dir(str(tmp_path / "other" / "wt-sat-1" / "freeze-list"))
    fake = tmp_path / "x" / "water-temperature" / "wt-sat-1"
    fake.mkdir(parents=True)
    copy = tmp_path / "copy" / "freeze-list"
    copy.mkdir(parents=True)
    os.symlink(copy, fake / "freeze-list")                                 # named right, resolves elsewhere
    with pytest.raises(SystemExit, match="must sit in"):
        F.fit_dir(str(fake / "freeze-list"))


def test_out_inside_the_fit_folder_is_refused_before_claiming(tmp_path):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    reg = tmp_path / "water-temperature" / "wt-sat-1" / "fit"
    for out in (reg / "fit-out.json", reg, reg / "sub" / "o.json"):
        with pytest.raises(SystemExit, match="inside the fit folder"):
            F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(out), draft=draft)
    assert not reg.exists()


def test_write_json_is_exclusive(tmp_path):
    F.write_json(str(tmp_path / "a.json"), {"x": 1})
    with pytest.raises(SystemExit, match="write-once"):
        F.write_json(str(tmp_path / "a.json"), {"x": 2})


def _race(args, barrier, q):
    barrier.wait()
    try:
        q.put(("exit", F.main(args)))
    except SystemExit as e:
        q.put(("refused", str(e)))


def test_two_processes_race_and_exactly_one_fits(tmp_path, monkeypatch):
    import multiprocessing as mp
    if "fork" not in mp.get_all_start_methods():
        pytest.skip("needs fork")
    _small_minimums(monkeypatch)
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path, extra_truth_nights=("2020-01-25",))
    monkeypatch.setattr(F, "DRAFT", draft)
    ctx = mp.get_context("fork")
    barrier, q = ctx.Barrier(2), ctx.Queue()
    procs = [ctx.Process(target=_race, args=(_fit_args(sha, lst, fz, truth, forcing, arch, tmp_path / f"o{i}.json"), barrier, q))
             for i in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
    results = sorted(q.get(timeout=5) for _ in procs)
    assert [r[0] for r in results] == ["exit", "refused"], results
    assert results[0][1] == 0 and "one fit, final" in results[1][1]
    assert sum((tmp_path / f"o{i}.json").exists() for i in range(2)) == 1
    final = json.loads((tmp_path / "water-temperature" / "wt-sat-1" / "fit" / "FIT_FINAL.json").read_text())
    assert final["status"] == "FITTED"


def test_tool_regex_reads_the_real_draft():
    """The real draft at HEAD: its frozen-list line must match DRAFT_LIST_SHA exactly once (passes once #302's freeze is on
    the same branch; skips while the draft still says `sha256: <to fill>`)."""
    text = open(F.DRAFT, encoding="utf-8").read()
    found = F.DRAFT_LIST_SHA.findall(text)
    if not found and "sha256: <to fill>" in text:
        pytest.skip("the draft's frozen list sha256 is not filled in on this branch yet (#302)")
    assert len(found) == 1 and F.draft_list_sha256() == found[0]


def test_out_parent_must_exist_and_freeze_dir_is_recorded_resolved(tmp_path):
    rows, sha, lst, fz, truth, forcing, arch, draft = _fit_inputs(tmp_path)
    with pytest.raises(SystemExit, match="does not exist"):
        F.cmd_fit(rows, sha, lst, fz, truth, forcing, arch, str(tmp_path / "missing" / "o.json"), draft=draft)
    assert not os.path.exists(F.fit_dir(fz))                                 # refused before the claim
    link = tmp_path / "elsewhere"
    link.mkdir()
    os.symlink(fz, link / "freeze-list")
    doc = F.cmd_fit(rows, sha, lst, str(link / "freeze-list"), truth, forcing, arch, str(tmp_path / "o.json"), draft=draft)
    assert doc["hashes"]["freeze"]["freezeDir"] == os.path.realpath(fz)


# ---------------------------------------------------------------- snapshot of the backfill job's archive
def _job_archive(tmp_path):
    src = _archive(tmp_path / "job", day="2020-01-10")
    _archive(tmp_path / "job", day="2021-03-04")
    (tmp_path / "job" / "archive" / "2020" / ".2020-01-11.json.part").write_text("{")    # an interrupted run's leftover
    lst, sha = write_list(tmp_path, [(t, "training", "USGS-1") for t in TRAIN] + [(SCORED, "scored", "USGS-2")])
    return src, F.load_list(lst, sha), sha


def test_snapshot_copies_night_files_read_only_with_a_manifest(tmp_path):
    src, rows, sha = _job_archive(tmp_path)
    out = tmp_path / "research" / "skin-archive"
    res = F.cmd_snapshot_archive(rows, sha, src, str(out))
    assert res["files"] == 2 and res["skippedSourceFiles"] == 1
    for rel in ("2020/2020-01-10.json", "2021/2021-03-04.json"):
        assert (out / rel).read_bytes() == open(os.path.join(src, rel), "rb").read()
        assert not os.stat(out / rel).st_mode & 0o222
    lines = (out / "MANIFEST.sha256").read_text().splitlines()
    assert lines == [f"{hashlib.sha256((out / r).read_bytes()).hexdigest()}  {r}" for r in
                     ("2020/2020-01-10.json", "2021/2021-03-04.json")]
    prov = json.loads((out / "PROVENANCE").read_text())
    assert prov["skippedSourceFiles"] == ["2020/.2020-01-11.json.part"] and prov["source"] == os.path.realpath(src)
    assert res["archiveTree"] == F.LEDGER.sha256_tree(str(out))
    sat, cov = F.load_archive(str(out), set(TRAIN), {t: -80.0 for t in TRAIN}, {t: "America/New_York" for t in TRAIN})
    assert cov["files"] == 2                                                  # MANIFEST/PROVENANCE are not read as nights
    with pytest.raises(SystemExit, match="write-once"):
        F.cmd_snapshot_archive(rows, sha, src, str(out))


def test_snapshot_refuses_a_scored_lake_and_a_night_outside_the_window(tmp_path):
    src, rows, sha = _job_archive(tmp_path)
    _archive(tmp_path / "job", day="2022-05-05", readings=[{"lakeId": SCORED, "status": "OK", "product": "VNP21A1N"}])
    with pytest.raises(SystemExit, match="S1"):
        F.cmd_snapshot_archive(rows, sha, src, str(tmp_path / "o1"))
    os.remove(os.path.join(src, "2022", "2022-05-05.json"))
    _archive(tmp_path / "job", day="2026-01-02")
    with pytest.raises(SystemExit, match="outside 2018-01-01"):
        F.cmd_snapshot_archive(rows, sha, src, str(tmp_path / "o2"))


def test_snapshot_refuses_a_source_that_changes_during_the_copy(tmp_path, monkeypatch):
    src, rows, sha = _job_archive(tmp_path)
    real = F.archive_files
    calls = []

    def changes_after_first(path):
        calls.append(path)
        if len(calls) == 2:                                                   # a backfill run wrote a night meanwhile
            _archive(tmp_path / "job", day="2023-07-07")
        return real(path)
    monkeypatch.setattr(F, "archive_files", changes_after_first)
    with pytest.raises(SystemExit, match="changed during the snapshot"):
        F.cmd_snapshot_archive(rows, sha, src, str(tmp_path / "o"))


def test_snapshot_refuses_overlapping_folders_and_an_empty_source(tmp_path):
    src, rows, sha = _job_archive(tmp_path)
    with pytest.raises(SystemExit, match="contain each other"):
        F.cmd_snapshot_archive(rows, sha, src, os.path.join(src, "snap"))
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit, match="no night files"):
        F.cmd_snapshot_archive(rows, sha, str(tmp_path / "empty"), str(tmp_path / "o"))


def test_snapshot_cli(tmp_path, capsys):
    src, rows, sha = _job_archive(tmp_path)
    assert F.main(["snapshot-archive", "--list", str(tmp_path / "lakes.canonical.tsv"), "--list-sha256", sha, "--from", src,
                   "--out", str(tmp_path / "snap")]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == 2



def test_snapshot_folders_and_records_are_read_only_and_synced(tmp_path, monkeypatch):
    src, rows, sha = _job_archive(tmp_path)
    synced = []
    real = F.full_fsync
    monkeypatch.setattr(F, "full_fsync", lambda fd: (synced.append(fd), real(fd)))
    out = tmp_path / "snap"
    F.cmd_snapshot_archive(rows, sha, src, str(out))
    assert len(synced) == 2 + 3                                              # 2 night files, then 3 folders
    for d in (out, out / "2020", out / "2021"):
        assert not os.stat(d).st_mode & 0o222
    for f in ("MANIFEST.sha256", "PROVENANCE"):
        assert not os.stat(out / f).st_mode & 0o222
    with pytest.raises(PermissionError):
        (out / "2020" / "2020-01-12.json").write_text("{}")
    for d in (out, out / "2020", out / "2021"):                              # let pytest clean up
        os.chmod(d, 0o755)
