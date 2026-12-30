"""The station (METAR) request is optional input: a server that does not answer must never use up the run. No network, no real waiting."""
import json
from datetime import datetime, timezone

import pytest

from sector_wind import grib, ingest, live
from sector_wind.store import LocalStore

CFG = {"lakes": {}, "stations": {"HSV": {"network": "ASOS", "sensorHeightM": 10}}}
DAY = datetime(2026, 12, 30, tzinfo=timezone.utc)
CSV = b"station,valid,sknt,drct,gust\nHSV,2026-12-30 00:53,10,180,M\n"
PULSE_WIND_CENTRAL_TIMEOUT_S = 1500          # Sector-Pulse jobs/catalog.json, wind-central timeoutSeconds


class _Reply:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return CSV


def _server(monkeypatch, dead: int):
    """A server whose first `dead` connections time out. Returns the clock: seconds the run would have waited, and the number of tries."""
    clock = {"s": 0.0, "tries": 0}

    def urlopen(req, timeout):
        clock["tries"] += 1
        if clock["tries"] <= dead:
            clock["s"] += timeout
            raise TimeoutError("timed out")
        return _Reply()

    monkeypatch.setattr(grib.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(grib.time, "sleep", lambda s: clock.__setitem__("s", clock["s"] + s))
    return clock


def test_one_dead_connection_costs_about_half_a_minute(tmp_path, monkeypatch):
    clock = _server(monkeypatch, dead=1)
    assert ingest.ingest_metar_day(LocalStore(str(tmp_path)), CFG, DAY) == 1
    assert clock["tries"] == 2 and clock["s"] < 35


def test_the_limit_is_above_every_normal_reply():
    assert ingest.METAR_TIMEOUT_S >= 3 * 8, "182 of the 183 replies without a dead connection took up to 8 s"


def test_five_dead_connections_in_a_row_still_get_the_readings(tmp_path, monkeypatch):
    clock = _server(monkeypatch, dead=5)
    store = LocalStore(str(tmp_path))
    assert ingest.ingest_metar_day(store, CFG, DAY) == 1
    obs = store.get_json("metar/20261230.json.gz")["observations"]
    assert [(o["station"], o["speedMS"], o["dirFromDeg"]) for o in obs] == [("HSV", 5.14, 180.0)]
    assert clock["tries"] == 6


def test_a_server_that_never_answers_leaves_most_of_the_run(tmp_path, monkeypatch):
    clock = _server(monkeypatch, dead=10 ** 6)
    store = LocalStore(str(tmp_path))
    store.put_json("metar/20261230.json.gz", {"observations": ["earlier"]})
    with pytest.raises(grib.FetchError):
        ingest.ingest_metar_day(store, CFG, DAY)
    assert store.get_json("metar/20261230.json.gz") == {"observations": ["earlier"]}, "a failed request keeps what is archived"
    assert 2 * clock["s"] < PULSE_WIND_CENTRAL_TIMEOUT_S / 3, "two days (just after 00Z) stay well inside the job's time limit"


def test_the_run_reports_the_failed_request_and_goes_on(tmp_path, monkeypatch):
    clock = _server(monkeypatch, dead=10 ** 6)
    monkeypatch.setattr(live, "latest_nbm_cycle", lambda now=None, max_back_h=4: None)
    s = live.run_hourly(LocalStore(str(tmp_path)), CFG, datetime(2026, 12, 30, 1, 5, tzinfo=timezone.utc))
    metar = [e for e in s["errors"] if e.startswith("METAR")]
    assert [e[:16] for e in metar] == ["METAR 2026-12-29", "METAR 2026-12-30"] and s["metar"] == {}
    assert clock["tries"] == 2 * ingest.METAR_TRIES and json.dumps(s)
