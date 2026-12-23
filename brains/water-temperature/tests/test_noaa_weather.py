"""The switched-off NOAA weather feed: places, field reading, daily values, gaps, and refusal instead of guessing. No network."""
import datetime as dt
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
            raise OSError("drop")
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
    assert len(a["time"]) == 49 and a["time"][45] == "2026-07-14" and out["34.4000,-86.3000"]["timezone"] == "America/Chicago"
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
