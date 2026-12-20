"""Wind real-water check: synthetic data only, no network. Each test plants a known answer and expects the tool to find it."""
import math
import os
import struct
import sys

import pytest

np = pytest.importorskip("numpy")  # the foundation CI job installs only pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wind_real_water as R  # noqa: E402

BOX = [(-76.6, 38.0), (-76.6, 39.0), (-76.2, 39.0), (-76.2, 38.0), (-76.6, 38.0)]


def lake_shore():
    """Land everywhere except one rectangular lake, with a small island in it."""
    land = np.array([(-90, 30), (-90, 45), (-70, 45), (-70, 30), (-90, 30)], float)
    island = np.array([(-76.41, 38.50), (-76.41, 38.51), (-76.40, 38.51), (-76.40, 38.50), (-76.41, 38.50)], float)
    return R.Shore([land, np.array(BOX, float), island])


def station(sid, lat, lon, N, wd, ws, hs, step=.01, body="Chesapeake Bay"):
    f = lambda x: np.full(R.NH, np.nan) if x is None else np.broadcast_to(np.asarray(x, float), (R.NH,)).copy()
    return R.Station(sid, lat, lon, body, N, f(wd), f(ws), f(hs), f(step))


def west_open(a, b):
    """Fetch `a` for winds from the western half, `b` from the eastern half."""
    d = np.arange(R.W.NB) * 3.0
    return np.where((d > 180) & (d < 360), float(a), float(b))


def winds(seed=3):
    g = np.random.default_rng(seed); n = R.NH // 24 + 1
    return np.repeat(g.uniform(0, 360, n), 24)[:R.NH], np.repeat(g.uniform(4, 9, n), 24)[:R.NH]


def test_window_cannot_reach_h2():
    assert R.T1.year == 2026 and R.T1.month == 1 and max(R.BUOY_YEARS) == max(R.FIXED_YEARS) == 2025
    with pytest.raises(ValueError):
        R.parse("", 2026, 1)
    assert R.HOSTS == {"www.ndbc.noaa.gov", "www.soest.hawaii.edu"}
    for u in ("https://waterservices.usgs.gov/nwis/iv", "http://www.ndbc.noaa.gov/x"):
        with pytest.raises(PermissionError):
            R.get(u)
        with pytest.raises(PermissionError):                          # and never by way of a redirect
            R.SameHosts().redirect_request(None, None, 302, "", {}, u)
    R.allowed("https://www.ncei.noaa.gov/x", redirected=True)
    for u in ("https://www.ncei.noaa.gov/x", "https://noaa.gov.example.com/x"):
        with pytest.raises(PermissionError):
            R.allowed(u, redirected="example" in u)


def test_parse_takes_nearest_wind_and_wave_and_drops_missing():
    h = "#YY  MM DD hh mm WDIR WSPD GST  WVHT   DPD\n#yr  mo dy hr mn degT m/s  m/s     m   sec\n"
    rows = ["2020 01 01 00 50 270 5.0 6.0 99.00 99.00", "2020 01 01 01 06 280 6.0 7.0 0.30 3.0", "2020 01 01 02 00 999 99.0 99.0 0.10 2.0",
            "2020 01 01 03 25 100 4.0 5.0 0.20 2.0", "2020 01 01 04 00 100 4.0 5.0 7.00 2.0", "2019 12 31 23 59 10 4.0 5.0 0.50 2.0"]
    wd, ws, hs, step = R.parse(h + "\n".join(rows), 2020, 1.19)
    k = int((R.datetime(2020, 1, 1, tzinfo=R.timezone.utc) - R.T0).total_seconds() // 3600)
    assert wd[k + 1] == 280 and ws[k + 1] == pytest.approx(7.14) and hs[k + 1] == .30
    assert np.isnan(wd[k + 2]) and hs[k + 2] == .10
    assert np.isnan(wd[k + 3]) and hs[k + 3] == .20                   # wind 25 min off the hour is refused, waves within 30 min are kept
    assert np.isnan(hs[k + 4]) and np.isnan(hs[k]) and step[k + 1] == .1 and np.isnan(step[k - 1]) and np.isnan(step[k + 24 * 31])


def test_reading_step_ignores_a_few_odd_values():
    assert R.reading_step([.1, .2, .3] * 300 + [.31]) == .1 and R.reading_step([.11, .23, .3] * 50) == .01 and R.reading_step([.05, .1] * 50) == .05


def test_shapefile_water_and_fetch():
    ring = np.array(BOX, float); body = struct.pack("<i4d2i", 5, -76.6, 38, -76.2, 39, 1, len(ring)) + struct.pack("<i", 0) + ring.astype("<f8").tobytes()
    raw = b"\0" * 100 + struct.pack(">2i", 1, len(body) // 2) + body
    assert np.array_equal(R.shapes(raw, (-77, 37, -76, 40))[0], ring) and R.shapes(raw, (-70, 37, -69, 40)) == []
    s = lake_shore(); assert s.water(38.3, -76.4) and not s.water(38.505, -76.405) and not s.water(38.3, -77)
    lat, lon = 38.3, -76.59; N = s.effective_fetch(R.W.clib(), lat, lon); sx = 111320 * math.cos(math.radians(lat))
    west = np.mean([.01 * sx / math.cos(math.radians(3 * k)) for k in range(-4, 5)])
    assert N[90] == pytest.approx(west, rel=.01) and N[30] == R.W.CAP      # 870 m of water to the west, capped 30 km to the east
    q = s.to_water(38.3, -76.603); assert s.water(*q) and R.km(38.3, -76.603, *q) < 1 and s.to_water(38.3, -77) is None


def test_water_bodies():
    t = "# c\n44062|o|t|h|Gooses Reef|p|38.556 N 76.415 W (x)|\n44064|o|t|h|First Landing|p|36.998 N 76.087 W|\nkwnw3|o|t|h|K|p|44.465 N 87.496 W|\n45014|o|t|h|GB|p|44.794 N 87.758 W|\npec|o|t|h|Peconic|p|40.94 N 72.45 W|\n44039|o|t|h|LIS|p|41.138 N 72.655 W|\n41001|o|t|h|Sea|p|34.7 N 72.7 W|"
    assert {k: v[2] for k, v in R.stations(t).items()} == {"44062": "Chesapeake Bay", "45014": "Green Bay", "44039": "Long Island Sound"}


def two_sites(right=True, constant=False, tie=False):
    """Two spots on opposite shores: A open to the west, B open to the east; waves follow fetch (or the opposite)."""
    d, v = winds(); Na, Nb = west_open(8000, 800), west_open(800, 8000)
    if constant: Na, Nb = np.full(120, 8000.), np.full(120, 800.)
    k = R.bins(d); ha, hb = (R.small_lake(v, n[k]) for n in (Na, Nb))
    if not right: ha, hb = hb, ha
    if tie: ha = hb = np.full(R.NH, .2)
    return [station("90001", 38.5, -76.4, Na, d, v, ha), station("90002", 38.6, -76.4, Nb, d, v, hb)]


def test_hardest_hit_finds_a_true_rule_and_rejects_a_false_one():
    r = R.evaluate(two_sites())["hardestHit"]
    assert r["rightAtLeast"] > .99 and r["badlyWrong"] == 0 and .4 < r["baseline"] < .6 and r["units"] == 8 and r["quadrants"] == 4
    assert r["outcome"] == "INCONCLUSIVE"                              # one water body and 8 units are not enough data
    bad = R.evaluate(two_sites(False))["hardestHit"]; assert bad["rightAtMost"] < .01 and bad["badlyWrong"] > .5
    t = R.evaluate(two_sites(tie=True))["hardestHit"]; assert (t["rightAtLeast"], t["rightAtMost"], t["badlyWrong"]) == (0, 1, 0)
    c = R.evaluate(two_sites(constant=True))["hardestHit"]; assert c["rightAtLeast"] > .99 and c["baseline"] > .99
    assert R.evaluate(two_sites())["hardestHitReported"]["directionDecides"]["rightAtLeast"] > .99


def many(f, n=6):
    S = []
    for i in range(n):
        for s in f(): S.append(R.Station(f"{i}{s.id}", s.lat + i, s.lon, "ABCDEF"[i // 2] + str(i), s.N, s.wd, s.ws, s.hs, s.step))
    return S


def test_outcomes_need_every_mark():
    assert R.evaluate(many(two_sites))["hardestHit"]["outcome"] == "PASS"
    assert R.evaluate(many(lambda: two_sites(constant=True)))["hardestHit"]["outcome"] == "RIGHT, BUT DIRECTION NOT SHOWN"
    assert R.evaluate(many(lambda: two_sites(False)))["hardestHit"]["outcome"] == "FAIL"


def test_coarse_readings_alone_never_fail_a_true_rule():
    def coarse():
        S = two_sites()
        for s in S: s.hs, s.step = np.round(s.hs, 1), np.full(R.NH, .1)
        return S
    r = R.evaluate(many(coarse))["hardestHit"]; assert r["rightAtMost"] == 1 and r["badlyWrong"] == 0 and r["outcome"] in ("PASS", "CAN'T TELL")


def test_verdict_labels():
    s = {"enoughData": True, "rightAtLeast": .8, "rightAtMost": .82, "badlyWrong": .02, "sharePairsAtLeast80": .5, "sharePairsAtMost80": .6, "baseline": .6, "range95": [.7, .9]}
    v = lambda **k: R.verdict1({**s, **k}); assert v() == "BELOW BAR, BUT SUPPORTED" and v(baseline=.8) == v(range95=[.6, .9]) == v(badlyWrong=.06) == "FAIL" and v(enoughData=False) == "INCONCLUSIVE"


def test_no_data_and_a_full_run_on_files(tmp_path, monkeypatch):
    assert set(R.summary(R.report([], {"missing": []}, {}, "", "")).values()) == {"INCONCLUSIVE"}
    import gzip, hashlib, json, zipfile
    g = np.random.default_rng(1); ring = lambda q: np.array(q, float); land = ring([(-90, 30), (-90, 45), (-70, 45), (-70, 30), (-90, 30)])

    def shp(x): b = struct.pack("<i4d2i", 5, *x.min(0), *x.max(0), 1, len(x)) + struct.pack("<i", 0) + x.astype("<f8").tobytes(); return b"\0" * 100 + struct.pack(">2i", 1, len(b) // 2) + b
    with zipfile.ZipFile(tmp_path / "gshhg-shp-2.3.7.zip", "w") as z: z.writestr("GSHHS_shp/f/GSHHS_f_L1.shp", shp(land)); z.writestr("GSHHS_shp/f/GSHHS_f_L2.shp", shp(ring(BOX)))
    (tmp_path / "station_table.txt").write_text("90001|o|t|h|A|p|38.500 N 76.590 W|\n90002|o|t|h|B|p|38.500 N 76.210 W|\n")
    for sid in ("90001", "90002"):
        t = ["#YY  MM DD hh mm WDIR WSPD GST  WVHT"] + [f"2016 {m:02d} {d:02d} {h:02d} 50 {g.integers(0, 360)} {g.uniform(3, 9):.1f} 9.0 {g.uniform(0, 1):.2f}" for m in (6, 7) for d in range(1, 31) for h in range(24)]
        (tmp_path / f"{sid}h2016.txt.gz").write_bytes(gzip.compress("\n".join(t).encode()))
    (tmp_path / "90001h2017.txt.gz").write_bytes(gzip.compress(b"x" * 500)[:-20] + b"\xff" * 12)      # a damaged file is listed, not fatal
    man = {"missing": [], "files": {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in tmp_path.iterdir()}}; (tmp_path / "MANIFEST.json").write_text(json.dumps(man))
    S, m, notes = R.load(tmp_path); assert len(S) == 2 and len(notes["unreadable"]) == 1 and S[0].N[90] < 1200 and S[0].N[30] == R.W.CAP and np.isfinite(S[0].hs).sum() == 1440 and np.nanmax(S[0].step) == .01
    assert set(R.rehearse(S)) == {"hardestHit", "outOfTheWind", "shoreWind"}; json.dumps(R.report(S, m, notes, "", ""))
    (tmp_path / "station_table.txt").write_text("changed")
    with pytest.raises(SystemExit):
        R.load(tmp_path)


def test_an_outage_is_not_a_missing_file(tmp_path, monkeypatch):
    class Down:
        def open(self, *a, **k): raise OSError("down")
    monkeypatch.setattr(R.urllib.request, "build_opener", lambda *a: Down()); monkeypatch.setattr(R.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        R.download(tmp_path)
    assert not (tmp_path / "MANIFEST.json").exists()


def test_station_years_seen_before_never_count():
    S = two_sites(); S[0].used[:] = True; r = R.evaluate(S)
    assert r["hardestHit"]["units"] == 0 and r["hardestHitReported"]["stationYearsSeenBefore"]["units"] == 8
    S[1].wd[:] = np.nan; assert np.isnan(R.borrowed_wind(S[1], S)[0]).all()      # nor lend their wind
    s = station("45165", 41.7, -83.2, west_open(1, 1), 0, 5, .1); y = lambda i: (R.T0 + R.timedelta(hours=int(i))).year
    assert {y(i) for i in np.where(s.used)[0]} == {2020, 2021, 2022, 2023, 2024}


def test_disagreeing_winds_are_dropped_and_counted():
    S = two_sites(); S[1].wd[:] = (S[0].wd + 90) % 360; r = R.evaluate(S)
    assert r["hardestHit"]["units"] == 0 and r["hoursDroppedWindDisagrees"] > 1000


def calm(hs, step):
    g = np.full(120, 300.0); return [station(f"9000{i}", 38 + i, -76.4, g, 90, 4.0, hs, step, "AB"[i % 2]) for i in range(6)]


def test_out_of_the_wind_handles_coarse_readings():
    o = lambda h, s: R.t2(calm(h, s), R.small_lake)
    assert o(.05, .01)["outcome"] == "PASS" and o(0, .1)["outcome"] == "PASS"
    c = o(.1, .1); assert c["outcome"] == "CAN'T TELL" and c["rightAtLeast"] == 0 and c["rightAtMost"] == 1 and c["cantTell"] == 1
    f = o(.2, .1); assert f["outcome"] == "FAIL" and f["rightAtMost"] == 0 and f["badlyWrong"] == 0
    assert o(.3, .1)["badlyWrong"] == 1
    assert R.t2(calm(.05, .01)[:2], R.small_lake)["outcome"] == "INCONCLUSIVE"


def test_out_of_the_wind_uses_the_whole_guard_band():
    N = np.full(120, 300.0); N[36] = 20000                             # open water 18 degrees off the wind (from 90): no call
    assert R.t2([station("90001", 38, -76.4, N, 90, 4.0, .05)], R.small_lake)["sites"] == 0
    N = np.full(120, 300.0); N[40] = 20000                             # 30 degrees off: the call stands
    assert R.t2([station("90001", 38, -76.4, N, 90, 4.0, .05)], R.small_lake)["sites"] == 1


def test_shore_wind():
    d, v = winds(); k = R.bins(d); S = []
    for i in range(12):
        N = west_open(9000, 100); S.append(station(f"sh{i:03d}", 38.5 + i, -76.4, N, d, v * np.where(N[k] > 1000, .9, .5), None, body=f"B{i}"))
        S.append(station(f"9{i:04d}", 38.6 + i, -76.4, np.full(120, 2e4), d, v, None, body=f"B{i}"))
    r = R.t3(S); assert r["stations"] == 12 and r["shareAgree"] == 1 and r["outcome"] == "PASS" and r["medianShelteredOverOpen"] == pytest.approx(.556, abs=.01)
    for s in S[::2]: s.ws = v * .9
    assert R.t3(S)["outcome"] == "FAIL"


def test_shore_wind_reference_is_never_a_station_seen_before():
    d, v = winds(); N = west_open(9000, 100); s = station("shor1", 38.5, -76.4, N, d, v, None); far = np.full(120, 2e4)
    good, seen = station("90001", 38.6, -76.4, far * .9, d, v, None), station("90002", 38.6, -76.4, far, d, v, None); seen.used[:] = True
    assert [x["reference"] for x in R.t3([s, good, seen])["perStation"] if x["station"] == "shor1"] == ["90001"]


def test_same_site_and_wanted():
    r = R.same_site(two_sites()); assert r["sites"] == 2 and r["right"] > .6 and r["badlyWrong"] < .05
    idx = 'href="44062h2014.txt.gz" href="44062h2015.txt.gz" href="44062h2025.txt.gz" href="tplm2h2020.txt.gz" href="tplm2h2021.txt.gz"'
    assert R.wanted(idx, {"44062": 0, "tplm2": 0}) == ["44062h2015", "44062h2025", "tplm2h2021"]


def test_rounding_never_helps_a_mark():
    s = {"enoughData": True, "rightAtLeast": .9, "rightAtMost": .9, "baseline": .5, "badlyWrong": .00504, "sharePairsAtLeast80": 1.0, "sharePairsAtMost80": 1.0, "range95": [.8, .95]}
    assert R.verdict1(s) == "BELOW BAR, BUT SUPPORTED" and R.verdict1({**s, "badlyWrong": .005}) == "PASS"
    assert R.rounded({"a": [{"b": .123456}], "c": 3, "d": True, "e": None}) == {"a": [{"b": .1235}], "c": 3, "d": True, "e": None}


def test_stuck_sensor_is_left_out_not_counted_as_shelter():
    wd = np.where(np.arange(R.NH) % 2 == 0, 270.0, 90.0); ref = np.full(R.NH, 6.0); nan = np.full(R.NH, np.nan)
    near = R.Station("near1", 38.0, -76.5, "Chesapeake Bay", west_open(5000, 100), wd, ref * 0, nan, nan)
    good = R.Station("good1", 38.0, -76.4, "Chesapeake Bay", west_open(5000, 100), wd, np.where(wd == 270, 6.0, 3.0), nan, nan)
    far = R.Station("open1", 38.05, -76.45, "Chesapeake Bay", west_open(20000, 20000), wd, ref, nan, nan)
    r = R.t3([near, good, far])
    assert r["stuckSensors"] == ["near1"] and [x["station"] for x in r["perStation"]] == ["good1"] and r["perStation"][0]["agrees"]


def test_calm_speed_is_kept_and_step_follows_the_readings_month():
    h = "#YY  MM DD hh mm WDIR WSPD GST  WVHT   DPD\n#yr  mo dy hr mn degT m/s  m/s     m   sec\n"
    wd, ws, hs, st = R.parse(h + "2020 01 31 22 00 999 0.0 0.0 0.20 2.0\n2020 01 31 20 00 999 1.0 0.0 0.20 2.0\n2020 01 31 20 08 90 2.0 0.0 0.20 2.0\n2020 01 31 23 50 100 4.0 5.0 0.30 2.0", 2020, 1.0)
    k = int((R.datetime(2020, 2, 1, tzinfo=R.timezone.utc) - R.T0).total_seconds() // 3600)
    assert ws[k - 4] == 2 and wd[k - 4] == 90 and ws[k - 2] == 0 and np.isnan(wd[k - 2]) and hs[k] == .3 and st[k] == .1
