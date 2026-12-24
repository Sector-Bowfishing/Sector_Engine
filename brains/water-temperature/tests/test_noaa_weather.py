"""The switched-off NOAA weather feed: places, field reading, daily values, gaps, and refusal instead of guessing. No network."""
import datetime as dt
import http.client
import io
import json
import math
import struct
import urllib.error

import pytest

np = pytest.importorskip("numpy")
import noaa_weather as nw  # noqa: E402

H = dt.timedelta(hours=1)
NOW = dt.datetime(2026, 7, 15, 3, 0)


def lake(id_="A|AL", lat=34.4, lon=-86.3, **k):
    return {"id": id_, "lat": lat, "lon": lon, "state": id_[-2:], "states": [id_[-2:]], "fullPoolFt": None, "poolBasis": "naturalSurface", **k}


def test_grid_origin_and_central_meridian():
    x, y = nw.grid_xy(nw.LAT0, nw.LON0)
    assert abs(x) < 1e-6 and abs(y) < 1e-6
    # 95 W is the central meridian: x does not depend on latitude there
    a, _ = nw.grid_xy(30.0, -95.0)
    b, _ = nw.grid_xy(45.0, -95.0)
    assert abs(a - b) < 1e-6
    x, y = nw.grid_xy(np.array([34.4, 47.9]), np.array([-86.3, -116.5]))
    assert ((x > 0) & (x < nw.NX - 1) & (y > 0) & (y < nw.NY - 1)).all()


def test_bilinear_reproduces_a_plane():
    f = np.add.outer(np.arange(6.) * 10, np.arange(8.))
    assert np.allclose(nw.bilinear(f, np.array([2.25, 3.0]), np.array([1.5, 4.0])), [17.25, 43.0])


def test_zone_only_when_certain():
    assert nw.zone_of(lake()) == "America/Chicago"
    assert nw.zone_of(lake("B|TX", 30, -97)) == "America/Chicago"
    assert nw.zone_of(lake("B|TX", 31.2, -105.3)) is None
    assert nw.zone_of(lake("C|AL", states=["AL", "GA"])) is None
    assert nw.zone_of(lake("D|FL", 30.7, -84.9)) is None
    assert nw.zone_of(lake("Eufaula / W.F. George|AL", 31.9, -85.1)) is None          # on the Alabama-Georgia line
    assert nw.zone_of(lake("E|MI", 44.0, -85.0)) == "America/Detroit"
    ids = [k["id"] for k in nw.usable_lakes([lake("Z|AL"), lake("AK|AK", 59.3, -158.6), lake("A|AL", poolBasis="fullPool", fullPoolFt=595.0)])]
    assert ids == ["A|AL", "Z|AL"]


def test_index_span_picks_the_deterministic_field_only():
    i = ("1:0:d:TMP:2 m above ground:3 hour fcst:\n2:100:d:TMP:2 m above ground:3 hour fcst:ens std dev\n"
         "3:250:d:RH:2 m above ground:3 hour fcst:")
    assert nw.idx_span(i, "TMP", "2 m above ground", "3 hour fcst") == (0, 99)
    assert nw.idx_span(i, "RH", "2 m above ground", "3 hour fcst") == (250, "")
    with pytest.raises(nw.Refused):
        nw.idx_span(i, "TMP", "2 m above ground", "6 hour fcst")


def test_alternate_rows_are_undone_and_a_good_field_is_refused():
    v = np.add.outer(np.arange(50.), np.arange(80.))
    z = v.copy()
    z[1::2] = z[1::2, ::-1].copy()
    assert (nw.unrow(z) == v).all()
    with pytest.raises(nw.Refused):
        nw.unrow(v)


def test_urma_field_is_found_by_its_header_when_it_moved():
    def msg(what, size):
        sec1 = struct.pack(">IB", 21, 1) + bytes(16)
        s4 = bytearray(34)
        s4[0:5] = struct.pack(">IB", 34, 4)
        s4[9], s4[10], s4[22], s4[23] = what[:4]
        s4[24:28] = struct.pack(">I", what[4])
        body = sec1 + bytes(s4)
        return b"GRIB\0\0\0\2" + struct.pack(">Q", size) + body + bytes(size - 16 - len(body))
    blob = msg(nw.HGT_SFC, 900) + msg(nw.TMP_2M, 800)

    class N:
        def get(self, url, rng):
            return blob[rng[0]:rng[1] + 1]
    assert nw.urma_span(N(), "u", nw.TMP_2M, 40) == (900, 1699)
    assert nw.urma_span(N(), "u", nw.HGT_SFC, 0) == (0, 899)
    with pytest.raises(nw.Refused):
        nw.urma_span(N(), "u", (9, 9, 9, 9, 9), 0)


def test_download_limit_counts_failed_reads_and_a_missing_file_is_told_apart(monkeypatch):
    monkeypatch.setattr(nw.time, "sleep", lambda s: None)
    calls = []

    def opener(q, timeout):
        calls.append(q.full_url)
        if q.full_url == "gone:":
            raise urllib.error.HTTPError(q.full_url, 404, "x", {}, None)
        if len(calls) == 1:
            raise http.client.IncompleteRead(b"")                          # a dropped connection is not an OSError
        return io.BytesIO(b"x" * 10)
    n = nw.Net(25, opener)
    assert n.get("http://a", (0, 9)) == b"x" * 10 and n.used == 20
    with pytest.raises(FileNotFoundError):
        n.get("gone:")
    n.get("http://a", (0, 9))
    with pytest.raises(nw.LimitReached):
        n.get("http://a", (0, 9))


def weather(lon, start=dt.datetime(2026, 5, 20), days=70, n=1):
    """Air with a daily cycle, sunlight as a half sine from 06 to 18 solar time, wind 10.8 km/h, humidity 60 %."""
    def solar(t):
        return (t.hour + t.minute / 60 + lon / 15) % 24
    air = {start + 3 * q * H: np.full(n, 20 + 5 * math.cos(2 * math.pi * (solar(start + 3 * q * H) - 15) / 24)) for q in range(days * 8)}
    gfs = {}
    for q in range(days * 4):
        t = start + 6 * q * H
        s = [solar(t + dt.timedelta(minutes=3 * m)) for m in range(120)]
        sun = np.mean([800 * math.sin(math.pi * (x - 6) / 12) if 6 < x < 18 else 0 for x in s])
        gfs[t] = np.array([[60.], [60.], [10.8], [10.8], [sun]]) * np.ones((5, n))
    return air, gfs


@pytest.mark.parametrize("lon", [-75.0, -90.0, -105.0, -120.0])
def test_daily_values_of_a_known_day(lon):
    air, gfs = weather(lon)
    a, sun, w, r = nw.solar_day(dt.date(2026, 6, 10), -round(lon / 15), air, gfs)
    assert abs(a[0] - 20) < 1e-9 and abs(w[0] - 10.8) < 1e-9 and abs(r[0] - 60) < 1e-9
    assert abs(sun[0] - 800 * 24 / math.pi * 3600 / 1e6) < 0.3


def test_output_shape_elevation_and_gaps():
    air, gfs = weather(-90.0, n=2)
    lakes = nw.usable_lakes([lake("A|AL", 34.4, -86.3, poolBasis="fullPool", fullPoolFt=1000 / 0.3048), lake("B|AL", 33.0, -87.0)])
    ground = np.array([1200.0, 50.0])
    out = nw.build(lakes, ground, air, gfs, lambda z: dt.date(2026, 7, 14))
    assert set(out) == {"34.4000,-86.3000", "33.0000,-87.0000"}
    a, b = out["34.4000,-86.3000"]["daily"], out["33.0000,-87.0000"]["daily"]
    assert len(a["time"]) == 50 and a["time"][45] == "2026-07-14" and out["34.4000,-86.3000"]["timezone"] == "America/Chicago"
    assert abs(a["temperature_2m_mean"][0] - b["temperature_2m_mean"][0] - 1.3 * 9 / 5) < 0.01       # ground 200 m above the lake reads cold
    one = dict(gfs)
    one[dt.datetime(2026, 6, 10, 18)] = None
    assert np.allclose(nw.build(lakes, ground, air, one, lambda z: dt.date(2026, 7, 14))["34.4000,-86.3000"]["daily"]["shortwave_radiation_sum"],
                       a["shortwave_radiation_sum"], atol=.01)
    two = dict(one)
    two[dt.datetime(2026, 6, 11, 18)] = None
    assert nw.build(lakes, ground, air, two, lambda z: dt.date(2026, 7, 14)) == {}


class FakeStore:
    """Every piece exists except those listed; remembers what was asked."""
    def __init__(self, missing=()):
        self.missing, self.asked = set(missing), []

    def _get(self, kind, t, lead, value):
        self.asked.append((kind, t, lead))
        if (kind, t, lead) in self.missing or (kind, t) in self.missing:
            raise FileNotFoundError(kind)
        return value

    def urma(self, t): return self._get("urma", t, 0, np.array([1.]))
    def nbm(self, t, f): return self._get("nbm", t, f, np.array([2.]))
    def gfs(self, t, o=0): return self._get("gfs", t, o, np.full((5, 1), 10. + (o > 0)))
    def ground(self, t): return np.array([0.])


def test_issue_choice_and_splice():
    issue, air, gfs, _ = nw.gather(FakeStore(), NOW)
    assert issue == dt.datetime(2026, 7, 15, 0)
    issue, air, gfs, _ = nw.gather(FakeStore([("nbm", dt.datetime(2026, 7, 15, 0), 126), ("urma", dt.datetime(2026, 6, 20, 3))]), NOW)
    assert issue == dt.datetime(2026, 7, 14, 12)
    assert air[issue][0] == 1 and air[issue + 3 * H][0] == 2 and max(air) == issue + 126 * H       # analysis up to the issue, then only its forecast
    assert gfs[issue - 6 * H][0, 0] == 10 and gfs[issue][0, 0] == 10 and gfs[issue + 6 * H][0, 0] == 11 and max(gfs) == issue + 126 * H
    assert air[dt.datetime(2026, 6, 20, 3)] is None

    class Broken(FakeStore):                                                 # a broken newest issue is passed over; a broken old hour is a gap
        def nbm(self, t, f):
            if t == dt.datetime(2026, 7, 15, 0):
                raise nw.Refused("bad")
            return super().nbm(t, f)

        def urma(self, t):
            if t == dt.datetime(2026, 6, 20, 3):
                raise nw.Refused("bad")
            return super().urma(t)
    issue, air, _, _ = nw.gather(Broken(), NOW)
    assert issue == dt.datetime(2026, 7, 14, 12) and air[dt.datetime(2026, 6, 20, 3)] is None
    with pytest.raises(nw.Refused):
        nw.gather(FakeStore([("urma", dt.datetime(2026, 7, d, h)) for d in range(12, 16) for h in (0, 12)]), NOW)


def test_the_span_covers_the_past_and_the_days_ahead_everywhere():
    for hour in range(0, 24, 3):
        now = dt.datetime(2026, 7, 15, hour)
        _, air, gfs, _ = nw.gather(FakeStore(), now)
        for lon, zone, hours in ((-67.0, "America/New_York", -4), (-124.0, "America/Los_Angeles", -7)):
            k = [dict(id="x", lat=40.0, lon=lon, zone=zone, poolM=None)]
            assert len(nw.build(k, np.array([0.]), air, gfs, lambda z: (now + hours * H).date())) == 1, (hour, lon)


def test_a_failed_run_keeps_the_old_file(tmp_path, monkeypatch, capsys):
    (tmp_path / "lakes.json").write_text(json.dumps({"lakes": [lake()]}))
    out = tmp_path / "weather.json"
    out.write_text("old")

    def none(self, url, rng=None, tries=4):
        raise FileNotFoundError(url)
    monkeypatch.setattr(nw.Net, "get", none)
    assert nw.main(["--lakes", str(tmp_path / "lakes.json"), "--state", str(tmp_path / "s"), "--out", str(out)], now=NOW) == 2
    assert out.read_text() == "old" and "nothing written" in capsys.readouterr().err


def test_store_keeps_positions_apart_and_prunes_only_its_own_old_pieces(tmp_path):
    a = nw.Store(tmp_path, nw.usable_lakes([lake()]), None)
    b = nw.Store(tmp_path, nw.usable_lakes([lake(lat=34.5)]), None)
    assert a.dir != b.dir
    old, new = a.path("urma", dt.datetime(2026, 5, 1)), a.path("urma", dt.datetime(2026, 7, 1))
    other = a.dir + "/notes_2026.txt"
    for p in (old, new, other):
        open(p, "w").close()
    a.prune(dt.datetime(2026, 6, 1))
    import os
    assert not os.path.exists(old) and os.path.exists(new) and os.path.exists(other)


def test_short_or_unreadable_noaa_files_are_refused_not_crashed_on():
    def gone(q, timeout):
        raise urllib.error.HTTPError(q.full_url, 416, "x", {}, None)
    with pytest.raises(nw.Refused):
        nw.Net(1e6, gone).get("http://a", (5, 9))
    for bad in ("", "<html>"):
        with pytest.raises(nw.Refused):
            nw.idx_span(bad, "TMP", "2 m above ground", "3 hour fcst")
    whole = b"GRIB\0\0\0\2" + struct.pack(">Q", 40) + bytes(20) + b"7777"
    for bad in (b"", b"GRIB\0\0\0\2broken", b"<html>" * 9, whole[:-1], whole[:-4] + b"0000"):     # ecCodes itself would crash on some of these
        with pytest.raises(nw.Refused, match="damaged"):
            nw.decode(bad, NOW, 0)


def test_decode_reads_a_real_message_even_with_padding_after_it():
    e = pytest.importorskip("eccodes")
    g = e.codes_grib_new_from_samples("regular_ll_sfc_grib2")
    for k, v in dict(Ni=1440, Nj=721, latitudeOfFirstGridPointInDegrees=90, longitudeOfFirstGridPointInDegrees=0, latitudeOfLastGridPointInDegrees=-90,
                     longitudeOfLastGridPointInDegrees=359.75, iDirectionIncrementInDegrees=.25, jDirectionIncrementInDegrees=.25, bitsPerValue=16,
                     dataDate=20260715, dataTime=0, stepRange="6").items():
        e.codes_set(g, k, v)
    f = np.add.outer(np.arange(721.), np.arange(1440.) / 10)
    e.codes_set_values(g, f.ravel())
    b = e.codes_get_message(g)
    e.codes_release(g)
    assert np.abs(nw.decode(b + bytes(7), dt.datetime(2026, 7, 15), 6) - f).max() < .02


def test_decode_checks_time_lead_and_grid():
    e = pytest.importorskip("eccodes")
    g = e.codes_grib_new_from_samples("regular_ll_sfc_grib2")
    e.codes_set(g, "dataDate", 20260715)
    e.codes_set(g, "dataTime", 0)
    e.codes_set(g, "stepRange", "6")
    b = e.codes_get_message(g)
    e.codes_release(g)
    with pytest.raises(nw.Refused, match="GFS grid"):
        nw.decode(b, dt.datetime(2026, 7, 15), 6)
    with pytest.raises(nw.Refused, match="expected"):
        nw.decode(b, dt.datetime(2026, 7, 15), 9)


def test_a_file_cut_off_inside_a_field_is_a_gap_and_a_dropped_connection_is_not(monkeypatch):
    monkeypatch.setattr(nw.time, "sleep", lambda s: None)
    with pytest.raises(nw.ShortRead):
        nw.Net(1e6, lambda q, timeout: io.BytesIO(b"x" * 4)).get("http://a", (0, 9))

    def dropped(q, timeout):
        raise http.client.IncompleteRead(b"xxxx")
    with pytest.raises(OSError):
        nw.Net(1e6, dropped).get("http://a", (0, 9))
    old = dt.datetime(2026, 6, 20, 3)

    class Cut(FakeStore):
        def urma(self, t):
            if t == old:
                raise nw.ShortRead("cut")
            return super().urma(t)
    assert nw.gather(Cut(), NOW)[1][old] is None


def test_a_short_urma_file_is_still_searched_from_its_start():
    class N:
        def get(self, url, rng):
            if rng[0]:
                raise nw.Refused("past the end")
            return b"nothing"
    with pytest.raises(nw.Refused, match="not found"):
        nw.urma_span(N(), "u", nw.TMP_2M, 14980236)


def test_damaged_or_wrong_sized_saved_pieces_are_fetched_again(tmp_path):
    s = nw.Store(tmp_path, nw.usable_lakes([lake()]), None)
    p = s.path("urma", NOW)
    open(p, "w").close()
    assert s._keep(p, lambda: [[7.0]], 1)[0, 0] == 7
    np.save(p, np.zeros((1, 9)))
    assert s._keep(p, lambda: [[8.0]], 1)[0, 0] == 8
    assert s._keep(p, lambda: pytest.fail("fetched again"), 1)[0, 0] == 8


def test_a_whole_run_writes_every_day_and_reuses_what_it_saved(tmp_path, monkeypatch):
    """The real store and splice on constant fields: air 10 C from URMA, 20 C from NBM, so each day shows which side of the issue it is on."""
    reads = []

    def get(self, url, rng=None, tries=4):
        reads.append(url)
        f = int(url.split(".f")[-1][:3]) if ".f" in url else 0
        w = f"{f} hour fcst"
        rows = [("TMP", "2 m above ground", w), ("RH", "2 m above ground", w), ("UGRD", "10 m above ground", w), ("VGRD", "10 m above ground", w),
                ("DSWRF", "surface", f"{f - 6}-{f} hour ave fcst")]
        return "\n".join(f"{n}:{n * 10}:d:{a}:{b}:{c}:" for n, (a, b, c) in enumerate(rows)).encode() if url.endswith(".idx") else url.encode()

    def decode(blob, when, lead):
        u = blob.decode()
        if "gfs" in u:
            return np.full((721, 1440), 3.0)
        return np.full((nw.NY, nw.NX), 273.15 + (20 if "blend" in u else 10), np.float32)
    monkeypatch.setattr(nw.Net, "get", get)
    monkeypatch.setattr(nw, "decode", decode)
    monkeypatch.setattr(nw, "urma_span", lambda net, u, what, guess: (0, 9))
    (tmp_path / "lakes.json").write_text(json.dumps({"lakes": [lake(), lake("B|CA", 38.9, -121.1)]}))
    args = ["--lakes", str(tmp_path / "lakes.json"), "--state", str(tmp_path / "s"), "--out", str(tmp_path / "w.json")]
    assert nw.main(args, now=NOW) == 0
    d = json.loads((tmp_path / "w.json").read_text())
    assert d["schema"] == nw.SCHEMA and d["issue"] == "2026-07-15T00:00:00Z" and set(d["lakes"]) == {"34.4000,-86.3000", "38.9000,-121.1000"}
    k = d["lakes"]["34.4000,-86.3000"]["daily"]
    assert len(k["time"]) == 50 and k["time"][45] == "2026-07-14" and {len(v) for v in k.values()} == {50}
    assert k["temperature_2m_mean"][44] == 50.0 and 50 < k["temperature_2m_mean"][45] < 68 and k["temperature_2m_mean"][46] == 68.0
    assert abs(k["wind_speed_10m_mean"][0] - 3.6 * math.hypot(3, 3)) < 1e-3 and k["relative_humidity_2m_mean"][0] == 3
    assert abs(k["shortwave_radiation_sum"][0] - 3 * 86400 / 1e6) < 1e-3
    reads.clear()
    assert nw.main(args, now=NOW) == 0 and reads == []
