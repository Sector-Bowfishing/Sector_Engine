"""Wind lake batches (sector_wind/brain/lake_batches.py, owner direction Sector_Ops #51 2026-12-17): every batch OFF; point states only for an
enabled batch. Local only: tmp stores, stubbed GRIB, no network, no database.

(a) with no batch enabled, the write set and the sealed artifact for the existing fixtures (4 live lakes; + national profiled lakes) are byte-for-byte
    those of main. GOLDEN was produced by wind_batch_fixture.digests() on main f913dfaf, before this change. Regenerate it only together with an
    INTENDED change to Wind's default output, and say so in that PR.
(b) enabling a batch (test batch file) produces point states only for that batch's lakes, inside Wind's owned paths and the watchdog list.
(c) the committed batch file covers every directory lake exactly once and never the 4 live lakes; it is what the generator builds."""
import copy
import json
import os
import sys
from datetime import timedelta

import numpy as np
import pytest

import test_brain as TB
import wind_batch_fixture as F
from sector_wind import grib, ingest, live
from sector_wind.brain import contract as C
from sector_wind.brain import lake_batches as LB
from sector_wind.brain.lakes import WIND_LAKE_IDS
from sector_wind.brain.state import build_state
from sector_wind.store import LocalStore

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
OPS = os.path.join(ROOT, "tools", "ops")
if os.path.isdir(OPS) and OPS not in sys.path:                                   # absent in the Wind package gate's clean copy: those tests skip
    sys.path.insert(0, OPS)
try:
    import wind_watchdog_lakes as WL                                             # the staged fragment's path comes from its own generator
    WATCHDOG = WL.STAGE
except ImportError:
    WATCHDOG = os.path.join(OPS, "missing")
LIVE_KEYS = {C.lake_key(lid) for lid in WIND_LAKE_IDS.values()}

GOLDEN = {   # main f913dfaf: wind_batch_fixture.digests(baseline_store(national=...), test_brain.DIRECTORY), SECTOR_WIND_BUILD=wind-batch-test
    False: {"patches": "50447d9ae806fd5b5f2d62f26b7adafc732ada9e1db1c6f06371785d75d430a8",
            "artifact": "e009cb8448c2c5012610c6b9061a2b42eddadcf35cf35c21d3f103a55d06a0ee"},
    True: {"patches": "ad110ee4c14797f8b3e99e4b1ba3e18b79afa45f5e541c525b39fc688a37e410",
           "artifact": "15c6e3216c27e66327047eb6e278f8567633161ef53c4db69f7814a9f30d88ec"},
}


@pytest.fixture(autouse=True)
def fixed_env(monkeypatch):
    monkeypatch.setenv("SECTOR_WIND_BUILD", F.BUILD)
    monkeypatch.delenv(LB.ENV, raising=False)


# ── (a) default OFF: byte-for-byte unchanged versus main ──────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("national", [False, True])
def test_default_off_write_set_and_artifact_are_main_byte_for_byte(tmp_path, national, monkeypatch):
    def no_read(*a, **k):
        raise AssertionError("with no batch enabled the batch file must not be read")
    monkeypatch.setattr(LB, "load", no_read)
    st = F.baseline_store(tmp_path / "a", national)
    assert F.digests(st, TB.DIRECTORY) == GOLDEN[national]
    monkeypatch.setenv(LB.ENV, " , ")                                     # an empty setting is still "all off"
    assert F.digests(F.baseline_store(tmp_path / "b", national), TB.DIRECTORY) == GOLDEN[national]
    rep, patches, built = F.seal(F.baseline_store(tmp_path / "c", national), TB.DIRECTORY, point_batches=[])
    assert rep["ok"] and "points" not in rep and "pointErrors" not in rep
    assert {"patches": F.sha(F._strip(patches)), "artifact": F.sha(built.artifact)} == GOLDEN[national]
    if national:
        flat = {k: v for p in patches for k, v in p.items()}
        assert flat["lakeFleet/Wilson_Lake_KS/readiness/wind"] == "PROFILED" and "lakes/Wilson_Lake_KS/profiles/wind" in flat


def test_hourly_ingest_unchanged_when_off(tmp_path, monkeypatch):
    seen = []
    _stub_live(monkeypatch, seen)
    monkeypatch.setattr(LB, "load", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    s = live.run_hourly(LocalStore(str(tmp_path)), {"lakes": {"guntersville": {"bbox": [-86.5, 34.3, -85.6, 34.9]}}}, TB.NOW)
    assert "pointLakes" not in s and "pointErrors" not in s
    assert [c for c in seen if c[0] != "bundle"] == [(["guntersville"], None)] * 17 and ("bundle", "guntersville") in seen   # main's calls: 5 NBM + 12 RTMA


# ── (c) the committed batch file ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _doc():
    return json.load(open(LB.FILE, encoding="utf-8"))


def test_every_batch_is_off_and_the_setting_defaults_empty():
    doc = _doc()
    LB.validate(doc)
    assert doc["batches"] and all(b["enabled"] is False for b in doc["batches"])
    assert LB.enable_list({}) == [] and LB.enable_list({LB.ENV: ""}) == []
    assert LB.enable_list({LB.ENV: "batch-01-national-pass, batch-03-northeast-1"}) == ["batch-01-national-pass", "batch-03-northeast-1"]
    assert LB.active_lakes([]) == {}
    with pytest.raises(LB.BatchError, match="not approved"):
        LB.active_lakes(["batch-01-national-pass"], doc=doc)       # listed in the setting, still "enabled": false in the reviewed file


def test_packaged_batch_file_is_refused_until_a_release_lists_it():
    rel = json.load(open(os.path.join(ROOT, "brains", "wind", "runtime", "knowledge-release.json")))
    assert LB.RELEASE_PATH not in [f["path"] for f in rel["files"]]             # this change does not touch the knowledge release
    with pytest.raises(LB.BatchError, match="knowledge release"):
        LB.load()


def test_batch_file_covers_every_directory_lake_exactly_once_and_never_a_live_lake():
    if not os.path.exists(WATCHDOG):
        pytest.skip("repo tools/ops is not in this copy")
    doc = _doc()
    keys = [l["key"] for b in doc["batches"] for l in b["lakes"]]
    watchdog = json.load(open(WATCHDOG))["watchdog"]["lakes"]
    assert len(keys) == len(set(keys)) == doc["lakeCount"] == len(watchdog) - 4
    assert set(keys) == set(watchdog) - LIVE_KEYS
    assert not set(keys) & LIVE_KEYS and sorted(doc["excludedLive"]) == sorted(LIVE_KEYS)
    assert all(b["lakeCount"] == len(b["lakes"]) <= 100 for b in doc["batches"])
    ids = [b["id"] for b in doc["batches"]]
    assert ids[0] == "batch-01-national-pass" and ids[1] == "batch-02-national-flagged" and ids[-1].endswith("outside-conus")
    assert {l["state"] for l in doc["batches"][-1]["lakes"]} == {"AK", "HI"} and doc["batches"][-1]["domain"] == LB.DOMAIN_OUTSIDE
    for b in doc["batches"][2:-1]:                                                 # regional batches keep states whole
        others = {l["state"] for o in doc["batches"][2:-1] if o is not b for l in o["lakes"]}
        assert not ({l["state"] for l in b["lakes"]} & others)


def test_batch_file_is_what_the_generator_builds():
    if not os.path.exists(WATCHDOG):
        pytest.skip("repo tools/ops is not in this copy")
    import wind_lake_batches as G
    assert G.main(["--check"]) == 0
    doc = G.build()
    nat = json.load(open(G.NATIONAL))
    passed = {m["lakeId"] for m in nat["lakes"] if m["status"] == "PASS" and m["tableSha256"]}
    flagged = {m["lakeId"] for m in nat["lakes"] if m["status"] == "FLAGGED" and m["tableSha256"]}
    b1, b2 = ({l["lakeId"] for l in b["lakes"]} for b in doc["batches"][:2])
    assert b1 == {x for x in passed if x.split("|")[1] not in ("AK", "HI")}
    assert b2 == {x for x in flagged if x.split("|")[1] not in ("AK", "HI")}


# ── (b) an enabled batch: point states for exactly its lakes ─────────────────────────────────────────────────────────────────────────────────────
EXTRA = [{"id": "Canyon Lake|TX", "name": "Canyon Lake", "state": "TX", "lat": 29.87, "lon": -98.22},
         {"id": "Lake Point|OK", "name": "Lake Point", "state": "OK", "lat": 35.5, "lon": -97.5}]
DIRECTORY_X = TB.DIRECTORY + EXTRA


def _entry(d):
    return {"key": C.lake_key(d["id"]), "lakeId": d["id"], "state": d["state"], "lat": d["lat"], "lon": d["lon"]}


def _test_doc():
    by = {d["id"]: d for d in DIRECTORY_X}
    batch = lambda bid, en, ids: {"id": bid, "enabled": en, "domain": LB.DOMAIN_CONUS, "why": "test", "lakes": [_entry(by[i]) for i in ids]}  # noqa: E731
    return {"schema": LB.SCHEMA, "batches": [batch("batch-a", True, ["Wilson Lake|KS", "Canyon Lake|TX"]),
                                             batch("batch-b", True, ["Lake Point|OK"]),
                                             batch("batch-c", False, ["Lake St. Clair|MI"])]}


def _point_archive(st, d, speed=7.0, direction=180.0):
    """The archive objects the ingest writes for one point lake (same shapes as test_brain.make_store, under the lake key)."""
    k = C.lake_key(d["id"])
    st.put_json(f"grids/nbm/{k}.json", TB._grid(d["lat"], d["lon"])); st.put_json(f"grids/rtma/{k}.json", TB._grid(d["lat"], d["lon"]))
    init = TB.NOW.replace(minute=0) - timedelta(hours=1)
    steps = [{"leadHours": L, "validTime": C.iso(init + timedelta(hours=L)), "speedMS": TB._arr(speed), "dirFromDeg": TB._arr(direction),
              "gustMS": TB._arr(speed + 3)} for L in range(1, 31)]
    st.put_json(f"nbm/{k}/{init:%Y%m%d%H}.json.gz", {"kind": "forecast", "model": "NBM", "modelVersion": "NBM v5.0", "initTime": C.iso(init),
                                                     "retrievedAt": C.iso(init + timedelta(minutes=62)), "status": "complete",
                                                     "grid": f"grids/nbm/{k}.json", "steps": steps})
    for q in range(0, 14 * 4):
        ts = TB.NOW.replace(minute=15) - timedelta(minutes=15 * q)
        st.put_json(f"rtma/{k}/{ts:%Y%m%d}/{ts:%H%M}.json.gz", {"kind": "analysis", "analysisTime": C.iso(ts), "retrievedAt": C.iso(ts + timedelta(minutes=20)),
                                                                 "grid": f"grids/rtma/{k}.json", "speedMS": TB._arr(speed), "dirFromDeg": TB._arr(direction),
                                                                 "gustMS": TB._arr(speed + 2)})


def _store_x(path):
    st = TB.make_store(path)
    F.add_national(st, [("Wilson Lake|KS", "PASS"), ("Lake St. Clair|MI", "FLAGGED")])
    for d in DIRECTORY_X[4:]:
        _point_archive(st, d)
    return st


def _flat(patches):
    return {k: v for p in patches for k, v in p.items()}


def test_enabled_batch_writes_point_states_for_exactly_its_lakes(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: (LB.validate(doc), doc)[1])
    rep0, p0, _ = F.seal(_store_x(tmp_path / "off"), DIRECTORY_X, point_batches=[])
    rep, patches, built = F.seal(_store_x(tmp_path / "on"), DIRECTORY_X, point_batches=["batch-a"])
    assert rep0["ok"] and rep["ok"], rep.get("errors")
    assert rep["pointErrors"] == [] and set(rep["points"]) == {"Wilson Lake|KS", "Canyon Lake|TX"}
    flat, flat0 = _flat(patches), _flat(p0)
    states = {k.split("/")[1] for k in flat if k.endswith("/states/wind")}
    assert states == LIVE_KEYS | {"Wilson_Lake_KS", "Canyon_Lake_TX"}               # not Lake_Point_OK (batch-b, not in the setting), not St. Clair
    for k in LIVE_KEYS:                                                            # the live lakes' states are unchanged by the batch
        assert flat[f"lakes/{k}/states/wind"] == flat0[f"lakes/{k}/states/wind"]
    for k in ("Wilson_Lake_KS", "Canyon_Lake_TX"):
        s = flat[f"lakes/{k}/states/wind"]
        assert s["stateSchema"] == C.STATE_SCHEMA and set(flat[f"lakes/Wheeler_AL/states/wind"]) <= set(s)   # the live contract, plus the marking
        assert set(s) - set(flat["lakes/Wheeler_AL/states/wind"]) == {"spatialBasis", "pointState"}
        assert s["spatialBasis"] == "POINT" and s["pointState"]["batchId"] == "batch-a"
        assert s["kind"] == "analysis" and s["analysis"]["product"].startswith("RTMA") and s["observation"] is None   # an analysis, never observed
        assert s["provenance"]["readiness"] == "POINT_STATE" and "pointStateNotLakeBox" in s["provenance"]["qualityFlags"]
        assert s["sustainedMph"] == pytest.approx(7.0 / 0.44704, abs=0.06)
        assert flat[f"snapshots/{k}/latest/wind"] == s
        assert flat[f"lakeFleet/{k}/readiness/wind"] == "POINT_STATE"
        assert flat[f"lakeFleet/{k}/slots/wind"]["spatialBasis"] == "POINT"
    kansas, texas = flat["lakes/Wilson_Lake_KS/states/wind"], flat["lakes/Canyon_Lake_TX/states/wind"]
    assert kansas["exposure"] and kansas["surfaceState"] and kansas["pointState"]["exposure"].startswith("frozen national fetch table")
    assert texas["exposure"] is None and texas["pointState"]["exposure"] is None and "fetchTablesUnavailable" in texas["provenance"]["qualityFlags"]
    assert flat["lakeFleet/Lake_Point_OK/readiness/wind"] == "DISCOVERED" and flat["lakeFleet/Lake_St_Clair_MI/readiness/wind"] == "PROFILED"
    reg = flat["brains/wind"]
    assert reg["readinessCounts"]["POINT_STATE"] == 2 and reg["supportedLakeCount"] == 6 and "POINT_STATE" in reg["readinessDefinitions"]
    assert reg["breakdowns"]["pointState"] == {"batches": {"batch-a": 2}, "lakes": 2, "stale": 0, "errors": 0, "latestError": None,
                                               "lakeKeys": ["Canyon_Lake_TX", "Wilson_Lake_KS"]}
    # Wind-owned paths only: the adapter's isolation rule, the Publisher's Wind schemas (nothing unsupported) and the staged watchdog bound.
    assert not [p for p in flat if not TB._allowed(p)]
    assert built.artifact and built.unsupported == []
    from sector_brain_platform.cycle_watchdog import LAKE_PATH
    written = {m.group(1) for s in built.artifact["sections"] for mu in s["mutations"] for m in [LAKE_PATH.match(mu["path"])] if m}
    assert written <= {C.lake_key(d["id"]) for d in DIRECTORY_X}
    if os.path.exists(WATCHDOG):
        real = set(json.load(open(WATCHDOG))["watchdog"]["lakes"])
        assert all(C.lake_key(l["lakeId"]) in real for b in _doc()["batches"] for l in b["lakes"])   # every real batch lake is on the watchdog list


@pytest.mark.parametrize("enabled, why", [(["batch-c"], "not approved"), (["nope"], "unknown batch")])
def test_refused_batch_never_blocks_the_live_lakes(tmp_path, monkeypatch, enabled, why):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    rep, patches, built = F.seal(_store_x(tmp_path), DIRECTORY_X, point_batches=enabled)
    assert rep["ok"] and rep["points"] == {} and why in rep["pointErrors"][0]
    flat = _flat(patches)
    assert {k.split("/")[1] for k in flat if k.endswith("/states/wind")} == LIVE_KEYS
    assert flat["brains/wind"]["breakdowns"]["pointState"]["errors"] == 1 and "POINT_STATE" not in flat["brains/wind"]["readinessDefinitions"]


def test_moved_directory_coordinate_is_refused(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    moved = [dict(d) for d in DIRECTORY_X]
    next(d for d in moved if d["id"] == "Canyon Lake|TX")["lat"] += 0.2
    rep, patches, _ = F.seal(_store_x(tmp_path), moved, point_batches=["batch-a"])
    assert rep["ok"] and set(rep["points"]) == {"Wilson Lake|KS"} and "moved" in rep["pointErrors"][0]
    assert _flat(patches)["lakes/Canyon_Lake_TX/states/wind"] is None                 # no state for a lake that moved; an old one is removed


# ── ingest: point cut-outs ride on the SAME GRIB reads ───────────────────────────────────────────────────────────────────────────────────────────
def _pts(kw):
    """What the hourly run passed for point lakes: None = no keyword at all (the call main makes)."""
    return list(kw["points"].lakes) if kw else None


def _stub_live(monkeypatch, seen):
    monkeypatch.setattr(live, "latest_nbm_cycle", lambda now=None, max_back_h=4: TB.NOW.replace(minute=0))
    monkeypatch.setattr(live, "ingest_nbm_cycle", lambda store, cfg, c, leads, q, **kw: seen.append((list(cfg["lakes"]), _pts(kw))) or {})
    monkeypatch.setattr(live, "ingest_rtma", lambda store, cfg, t, **kw: seen.append((list(cfg["lakes"]), _pts(kw))) or {})
    monkeypatch.setattr(live, "ingest_metar_day", lambda store, cfg, d: 0)
    monkeypatch.setattr(live, "write_latest_bundle", lambda store, lake, now: seen.append(("bundle", lake)) or {})


def test_hourly_run_adds_enabled_point_lakes_to_the_ingest_only(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    seen = []
    _stub_live(monkeypatch, seen)
    s = live.run_hourly(LocalStore(str(tmp_path)), {"lakes": {"guntersville": {"bbox": [-86.5, 34.3, -85.6, 34.9]}}}, TB.NOW, point_batches=["batch-a"])
    ingests = [c for c in seen if c[0] != "bundle"]
    assert ingests and all(c == (["guntersville"], ["Canyon_Lake_TX", "Wilson_Lake_KS"]) for c in ingests)   # the live config is never extended
    assert [c for c in seen if c[0] == "bundle"] == [("bundle", "guntersville")]                        # no inspector bundle for point lakes
    assert s["pointLakes"] == {"batches": ["batch-a"], "lakes": 2, "ingested": 2} and s["errors"] == []
    s2 = live.run_hourly(LocalStore(str(tmp_path / "x")), {"lakes": {"guntersville": {"bbox": [-86.5, 34.3, -85.6, 34.9]}}}, TB.NOW,
                         point_batches=["batch-c"])
    assert "not approved" in s2["pointErrors"][0] and s2["errors"] == []


KEY = "lambert:40x40:34.0:-87.0:2500"


class _Field:
    def __init__(self, values):
        self.values = np.asarray(values, float)
        self.missing = np.zeros(self.values.size, bool)
        self.grid_key = KEY


def test_ingest_cuts_point_lakes_from_the_same_fields_and_the_state_reads_them(tmp_path, monkeypatch):
    lat = np.repeat(np.linspace(34.0, 35.0, 40), 40)
    lon = np.tile(np.linspace(-87.0, -86.0, 40), 40)
    grib._GRIDS[KEY] = (lat, lon)
    reads = []

    def field(url, ent, var, tail="", step=None):
        reads.append((url, var, tail))
        return _Field(np.full(1600, {"WIND": 6.0, "WDIR": 200.0, "GUST": 9.0}[var]))
    monkeypatch.setattr(ingest, "read_idx", lambda url: [])
    monkeypatch.setattr(ingest, "_field", field)
    monkeypatch.setattr(ingest, "row_scramble_ratio", lambda v, c, nx: 1.0)
    base = {"lakes": {"guntersville": {"bbox": [-86.459, 34.235, -85.559, 35.088]}}, "stations": {}}
    pt = {"Point_Lake_AL": {"lakeId": "Point Lake|AL", "lat": 34.5, "lon": -86.5, "state": "AL", "batch": "batch-a", "domain": LB.DOMAIN_CONUS}}
    init = TB.NOW.replace(minute=0) - timedelta(hours=1)
    when = TB.NOW.replace(minute=0)

    def run(points, root):
        reads.clear(); st = LocalStore(str(root)); errs = []
        kw = lambda product: {"points": ingest.PointCutouts(st, product, LB.ingest_lakes(points, base), errs)} if points else {}   # noqa: E731
        ingest.ingest_nbm_cycle(st, base, init, leads=[1, 2, 3], with_qmd=False, **kw("nbm"))
        ingest.ingest_rtma(st, base, when, **kw("rtma"))
        assert errs == []
        return st, list(reads)
    _, reads_live = run({}, tmp_path / "live")
    st, reads_pts = run(pt, tmp_path / "pts")
    assert reads_pts == reads_live                                                  # zero extra GRIB byte-range reads for the point lake
    g = st.get_json("grids/nbm/Point_Lake_AL.json")
    assert 4 <= len(g["cells"]) <= 40                                               # a small cut-out around the point, not a lake box
    assert st.get_json(f"nbm/Point_Lake_AL/{init:%Y%m%d%H}.json.gz")["status"] == "complete"
    s, _, meta = build_state(st, base, "Point_Lake_AL", "Point Lake|AL", {"lat": 34.5, "lon": -86.5}, TB.NOW, None, "test")
    assert s["kind"] == "analysis" and s["sustainedMph"] == pytest.approx(6.0 / 0.44704, abs=0.06) and s["directionDeg"] == 200


def test_point_bbox_and_outside_conus_lakes_are_not_ingested():
    w, s, e, n = LB.point_bbox(45.0, -100.0)
    assert (n - s) == pytest.approx(0.1) and (e - w) == pytest.approx(0.1 / np.cos(np.radians(45.0)), abs=1e-4)
    pts = {"A_AK": {"lakeId": "A|AK", "lat": 61.0, "lon": -150.0, "batch": "b", "domain": LB.DOMAIN_OUTSIDE},
           "B_TX": {"lakeId": "B|TX", "lat": 30.0, "lon": -97.0, "batch": "b", "domain": LB.DOMAIN_CONUS}}
    assert list(LB.ingest_lakes(pts, {"lakes": {}})) == ["B_TX"]
    with pytest.raises(LB.BatchError):
        LB.ingest_lakes(pts, {"lakes": {"B_TX": {}}})
    bad = copy.deepcopy(_test_doc()); bad["batches"][0]["lakes"].append(_entry(TB.DIRECTORY[0]))     # a live lake in a batch
    with pytest.raises(LB.BatchError):
        LB.validate(bad)


# ── an enabled batch cannot cost the live lakes anything (review of PR #338) ─────────────────────────────────────────────────────────────────────
LIVE_CFG = {"lakes": {"guntersville": {"bbox": [-86.459, 34.235, -85.559, 35.088]}}, "stations": {}}
PT = {"key": "Point_Lake_AL", "lakeId": "Point Lake|AL", "state": "AL", "lat": 34.5, "lon": -86.5}


def _grib_world(monkeypatch, fail=lambda url: False):
    """The real ingest and hourly run over stubbed GRIB fields, one enabled batch with one point lake. Returns the list of fetched urls."""
    grib._GRIDS[KEY] = (np.repeat(np.linspace(34.0, 35.0, 40), 40), np.tile(np.linspace(-87.0, -86.0, 40), 40))
    reads = []

    def field(url, ent, var, tail="", step=None):
        if fail(url):
            raise grib.FetchError("transient")
        reads.append((url, var, tail))
        return _Field(np.full(1600, {"WIND": 6.0, "WDIR": 200.0, "GUST": 9.0}[var]))
    monkeypatch.setattr(ingest, "read_idx", lambda url: [])
    monkeypatch.setattr(ingest, "_field", field)
    monkeypatch.setattr(ingest, "row_scramble_ratio", lambda v, c, nx: 1.0)
    monkeypatch.setattr(live, "latest_nbm_cycle", lambda now=None, max_back_h=4: TB.NOW.replace(minute=0))
    monkeypatch.setattr(live, "ingest_metar_day", lambda store, cfg, d: 0)
    monkeypatch.setattr(live, "write_latest_bundle", lambda store, lake, now: {})
    doc = {"schema": LB.SCHEMA, "batches": [{"id": "batch-a", "enabled": True, "domain": LB.DOMAIN_CONUS, "why": "test", "lakes": [PT]}]}
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    return reads


def _live_objects(st):
    """Every live-lake archive object, without the wall-clock retrieval time."""
    out = {}
    for k in st.list("nbm/guntersville/") + st.list("rtma/guntersville/"):
        out[k] = {a: b for a, b in st.get_json(k).items() if a != "retrievedAt"}
    return out


def _hourly(st, batches):
    return live.run_hourly(st, LIVE_CFG, TB.NOW, leads=[1, 2], point_batches=batches)


def test_a_failing_point_lake_never_costs_the_live_lakes_a_cycle(tmp_path, monkeypatch):
    class Failing(LocalStore):
        def put_json(self, key, obj):
            if "Point_Lake_AL" in key:
                raise OSError("disk")
            return super().put_json(key, obj)
    _grib_world(monkeypatch)
    off, on = LocalStore(str(tmp_path / "off")), Failing(str(tmp_path / "on"))
    s0, s1 = _hourly(off, []), _hourly(on, ["batch-a"])
    assert _live_objects(on) == _live_objects(off) and len(_live_objects(off)) == 5 + 12
    assert s1["errors"] == s0["errors"] == [] and s1["nbm"] == s0["nbm"] and s1["rtma"] == s0["rtma"]
    assert s1["pointErrors"] and all("Point_Lake_AL" in e for e in s1["pointErrors"]) and "pointErrors" not in s0
    rows = [r for r in on.read_ledger() if r["product"] in ("NBM", "RTMA-RU")]
    assert {r["lake"] for r in rows} == {"guntersville"} and len(rows) == len(off.read_ledger())    # the live source health never counts point lakes


def test_enabling_a_batch_never_rewrites_a_complete_live_cycle(tmp_path, monkeypatch):
    st = LocalStore(str(tmp_path))
    reads = _grib_world(monkeypatch)
    _hourly(st, [])
    before = {k: st.get_json(k) for k in st.list("nbm/guntersville/") + st.list("rtma/guntersville/")}
    reads.clear()
    reads = _grib_world(monkeypatch, fail=lambda url: "f002" in url)                    # one transient lead failure on the first run with the batch on
    s = _hourly(st, ["batch-a"])
    assert {k: st.get_json(k) for k in before} == before and len(s["nbmSkipped"]) == 5 and s["errors"] == []
    assert {u.split("/")[3:5] == [f"blend.{TB.NOW:%Y%m%d}", f"{TB.NOW:%H}"] for u, _, _ in reads if "blend" in u} == {True}   # only the newest cycle is re-read
    assert [k.rsplit("/", 1)[1] for k in st.list("nbm/Point_Lake_AL/")] == [f"{TB.NOW:%Y%m%d%H}.json.gz"]    # the newest cycle only, no back-fill
    assert len(st.list("rtma/Point_Lake_AL/")) == 1
    _grib_world(monkeypatch)
    _hourly(st, ["batch-a"])                                                            # the next run finishes the partial point cycle
    assert st.get_json(f"nbm/Point_Lake_AL/{TB.NOW:%Y%m%d%H}.json.gz")["status"] == "complete"
    reads = _grib_world(monkeypatch)
    _hourly(st, ["batch-a"])
    assert reads == []                                                                  # everything held: nothing is fetched again
    assert {k: st.get_json(k) for k in before} == before


def test_a_point_lake_without_data_never_changes_live_health_or_freshness(tmp_path, monkeypatch):
    doc = _test_doc()
    doc["batches"][0]["lakes"].append(_entry({"id": "Cold Lake|AK", "state": "AK", "lat": 61.0, "lon": -150.0}))
    directory = DIRECTORY_X + [{"id": "Cold Lake|AK", "name": "Cold Lake", "state": "AK", "lat": 61.0, "lon": -150.0}]
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    _, p0, b0 = F.seal(_store_x(tmp_path / "off"), directory, point_batches=[])
    rep, p1, b1 = F.seal(_store_x(tmp_path / "on"), directory, point_batches=["batch-a"])
    off, on = _flat(p0), _flat(p1)
    s = on["lakes/Cold_Lake_AK/states/wind"]
    assert rep["points"]["Cold Lake|AK"]["kind"] == "unavailable" and s["pointState"]["exposure"] is None and s["pointState"]["basis"].startswith("no NBM")
    assert on["health/brains/wind"]["status"] == off["health/brains/wind"]["status"] and on["brains/wind"]["health"] == off["brains/wind"]["health"]
    assert on["brains/wind"]["staleLakeCount"] == off["brains/wind"]["staleLakeCount"]
    assert on["brains/wind"]["breakdowns"]["pointState"]["stale"] == 1                  # reported, in its own place
    fresh = lambda b: [x["freshness"] for x in b.artifact["sections"] if "freshness" in x]   # noqa: E731
    assert fresh(b0) and all(f == fresh(b0)[0] for f in fresh(b0) + fresh(b1))


def test_the_generator_turns_on_only_approved_batches():
    if not os.path.exists(WATCHDOG):
        pytest.skip("repo tools/ops is not in this copy")
    import wind_lake_batches as G
    assert G.APPROVED_BATCHES == ()
    assert [b["id"] for b in G.build(approved=["batch-02-national-flagged"])["batches"] if b["enabled"]] == ["batch-02-national-flagged"]
    with pytest.raises(SystemExit, match="do not exist"):
        G.build(approved=["batch-99"])


# ── turning a batch off, failing lakes, short wind history (needed before batch 1) ───────────────────────────────────────────────────────────────
POINT_NODES = ("lakes/{k}/states/wind", "lakeFleet/{k}/slots/wind", "lakeFleet/{k}/modelVersions/wind")


def _tree_after(patches, tree=None):
    tree = dict(tree or {})
    for p in patches:
        for k, v in p.items():
            tree.pop(k, None) if v is None else tree.__setitem__(k, v)
    return tree


def _deletes(built):
    return {m["path"]: m["reason"] for s in built.artifact["sections"] for m in s["mutations"] if m["op"] == "DELETE"}


def _prev(tree):
    """previous() for a run after `tree` was accepted, through the real live reader."""
    from sector_wind.brain.live_previous import live_previous

    class Db:
        def get(self, path, shallow=False):
            return tree.get(path)
    return live_previous(Db())


def test_turning_a_batch_off_removes_exactly_its_states_then_goes_quiet(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: (LB.validate(doc), doc)[1])
    _, p1, _ = F.seal(_store_x(tmp_path / "1"), DIRECTORY_X, point_batches=["batch-a", "batch-b"])
    tree = _tree_after(p1)
    doc["batches"][0]["enabled"] = False                                               # off in the file too: removal does not need it approved
    rep, p2, b2 = F.seal(_store_x(tmp_path / "2"), DIRECTORY_X, point_batches=["batch-b"], previous=_prev(tree))
    assert rep["ok"] and rep["pointErrors"] == [] and rep["pointRemoved"] == ["Canyon_Lake_TX", "Wilson_Lake_KS"]
    want = {"/" + n.format(k=k): "LAKE_LEFT_FLEET" for k in ("Canyon_Lake_TX", "Wilson_Lake_KS") for n in POINT_NODES}
    assert {k: v for k, v in _deletes(b2).items() if "lastError" not in k} == want
    after = _tree_after(p2, tree)
    left = {k for k in after if "/wind" in k and ("Canyon_Lake_TX" in k or "Wilson_Lake_KS" in k)}
    assert left == {"lakeFleet/Canyon_Lake_TX/readiness/wind", "lakeFleet/Wilson_Lake_KS/readiness/wind", "lakes/Wilson_Lake_KS/profiles/wind"}
    assert after["lakeFleet/Canyon_Lake_TX/readiness/wind"] == "DISCOVERED" and after["lakeFleet/Wilson_Lake_KS/readiness/wind"] == "PROFILED"
    assert after["snapshots/Canyon_Lake_TX/latest/lakeId"] == "Canyon Lake|TX"         # shared identity is not Wind's to remove
    assert "lakes/Lake_Point_OK/states/wind" in after and all(f"lakes/{k}/states/wind" in after for k in LIVE_KEYS)
    # the last batch off: removed once, and from the next run Wind's output is that of a run that never had a batch
    rep3, p3, _ = F.seal(_store_x(tmp_path / "3"), DIRECTORY_X, point_batches=[], previous=_prev(after))
    assert rep3["pointRemoved"] == ["Lake_Point_OK"] and "pointState" not in _flat(p3)["brains/wind"]["breakdowns"]
    final = _tree_after(p3, after)
    monkeypatch.setattr(LB, "load", lambda path=None: (_ for _ in ()).throw(AssertionError("read")))
    rep4, p4, _ = F.seal(_store_x(tmp_path / "4"), DIRECTORY_X, point_batches=[], previous=_prev(final))
    assert "pointRemoved" not in rep4 and not [k for k, v in _flat(p4).items() if v is None]


def test_the_runner_path_seals_the_removals(tmp_path, monkeypatch):
    """artifact_entry.build itself (F.seal without options), driven by the setting and the local bookkeeping."""
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    st = _store_x(tmp_path)
    monkeypatch.setenv(LB.ENV, "batch-a")
    F.seal(st, DIRECTORY_X)
    assert st.get_json("brain/wind/last_publish.json")["pointLakeKeys"] == ["Canyon_Lake_TX", "Wilson_Lake_KS"]
    monkeypatch.setenv(LB.ENV, "")
    _, _, built = F.seal(st, DIRECTORY_X)
    assert {k for k in _deletes(built) if "lastError" not in k} == {"/" + n.format(k=k) for k in ("Canyon_Lake_TX", "Wilson_Lake_KS") for n in POINT_NODES}
    assert "pointLakeKeys" not in st.get_json("brain/wind/last_publish.json")


def test_a_lake_that_leaves_a_batch_that_stays_on_is_removed_and_a_moved_one_is_kept(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    tree = _tree_after(F.seal(_store_x(tmp_path / "1"), DIRECTORY_X, point_batches=["batch-a", "batch-b"])[1])
    a, b, c = (x["lakes"] for x in doc["batches"])
    c.append(a.pop(1))                                                                 # Canyon Lake: to a batch that is off
    b.append(a.pop(0)); a.append(b.pop(0))                                             # Wilson Lake and Lake Point swap batches
    rep, patches, built = F.seal(_store_x(tmp_path / "2"), DIRECTORY_X, point_batches=["batch-b"], previous=_prev(tree))
    assert rep["ok"] and built.artifact and rep["pointRemoved"] == ["Canyon_Lake_TX", "Lake_Point_OK"]
    assert _flat(patches)["lakes/Wilson_Lake_KS/states/wind"]["pointState"]["batchId"] == "batch-b"   # its old batch is off, its new one on: never removed


def test_a_refused_setting_removes_the_point_states_and_never_the_live_lakes(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    tree = _tree_after(F.seal(_store_x(tmp_path / "1"), DIRECTORY_X, point_batches=["batch-a"])[1])
    tree["brains/wind"]["breakdowns"]["pointState"]["lakeKeys"].append("Guntersville_AL")     # even a wrong memory cannot name a live lake
    rep, patches, built = F.seal(_store_x(tmp_path / "2"), DIRECTORY_X, point_batches=["batch-a", "typo"], previous=_prev(tree))
    assert rep["ok"] and built.artifact and "unknown batch" in rep["pointErrors"][0] and rep["pointRemoved"] == ["Canyon_Lake_TX", "Wilson_Lake_KS"]
    assert all(_flat(patches)[f"lakes/{k}/states/wind"] for k in LIVE_KEYS)


def test_a_failed_removal_is_remembered_and_tried_again(tmp_path, monkeypatch):
    from sector_wind.brain.publish import safe_publish
    from sector_wind.brain.writer import DryRunWriter, WriteError
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    st = _store_x(tmp_path)

    class NoDelete(DryRunWriter):
        def patch(self, updates):
            if "lakes/Canyon_Lake_TX/states/wind" in updates and updates["lakes/Canyon_Lake_TX/states/wind"] is None:
                raise WriteError("503")
            super().patch(updates)

    def run(writer, batches):
        return safe_publish(st, TB.CFG, writer, now=TB.NOW, directory=DIRECTORY_X, point_batches=batches), writer
    run(DryRunWriter(), ["batch-a"])
    rep, w = run(NoDelete(), [])
    assert rep["ok"] and "503" in rep["pointErrors"][0] and "pointRemovals" not in rep
    assert _flat(w.patches)["brains/wind"]["breakdowns"]["pointState"]["lakeKeys"] == ["Canyon_Lake_TX", "Wilson_Lake_KS"]
    rep, _ = run(DryRunWriter(), [])
    assert rep["pointRemoved"] == ["Canyon_Lake_TX", "Wilson_Lake_KS"] and "pointLakeKeys" not in st.get_json("brain/wind/last_publish.json")


def test_a_failing_or_departed_point_lake_loses_its_old_state(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    gone = [d for d in DIRECTORY_X if d["id"] != "Canyon Lake|TX"]
    rep, patches, built = F.seal(_store_x(tmp_path), gone, point_batches=["batch-a"])
    assert rep["ok"] and rep["pointRemoved"] == ["Canyon_Lake_TX"] and set(rep["points"]) == {"Wilson Lake|KS"}
    got = {k: v for k, v in _deletes(built).items() if "lastError" not in k}
    assert got == {"/" + n.format(k="Canyon_Lake_TX"): "EVIDENCE_REMOVED" for n in POINT_NODES + ("lakeFleet/{k}/readiness/wind",)}   # left the directory


def test_the_publisher_accepts_the_removals_and_derives_the_snapshot_ones(tmp_path, monkeypatch):
    from sector_brain_platform.publisher import MemoryObjectStore, PublishHistory, ShadowPublisher, ShadowSink, default_registry
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    tree = _tree_after(F.seal(_store_x(tmp_path / "1"), DIRECTORY_X, point_batches=["batch-a"])[1])
    _, _, built = F.seal(_store_x(tmp_path / "2"), DIRECTORY_X, point_batches=[], previous=_prev(tree))
    pub = ShadowPublisher(default_registry(), PublishHistory(MemoryObjectStore()), ShadowSink(), clock=lambda: TB.NOW)
    res = pub.evaluate(built.artifact, producer="wind")
    assert res.result.value == "SHADOW_READY", res
    nulls = {k for k, v in res.plan.updates.items() if v is None}
    for k in ("Canyon_Lake_TX", "Wilson_Lake_KS"):
        assert {n.format(k=k) for n in POINT_NODES} | {f"snapshots/{k}/latest/wind", f"snapshots/{k}/latest/brainVersions/wind"} <= nulls
    assert all("Canyon_Lake_TX" in n or "Wilson_Lake_KS" in n or n == "brains/wind/lastError" for n in nulls)   # nothing else is removed


def test_short_wind_history_withholds_the_surface_instead_of_reading_low(tmp_path, monkeypatch):
    from sector_wind.brain.state import duration_cut_by_gap, frozen_duration_h
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: doc)
    st = _store_x(tmp_path)
    now = TB.NOW.replace(minute=15)
    for q in range(5 * 4, 14 * 4):                                                     # only the last ~5 h are archived (a batch just enabled)
        ts = now - timedelta(minutes=15 * q)
        p = os.path.join(st.root, f"rtma/Wilson_Lake_KS/{ts:%Y%m%d}/{ts:%H%M}.json.gz")
        if os.path.exists(p):
            os.remove(p)
    rep, patches, _ = F.seal(st, DIRECTORY_X, point_batches=["batch-a"])
    s = _flat(patches)["lakes/Wilson_Lake_KS/states/wind"]
    assert rep["ok"] and s["kind"] == "analysis" and s["sustainedMph"] is not None     # the wind itself is still published
    assert s["surfaceState"] is s["exposure"] is s["surfaceCondition"] is s["bankDetailRef"] is None and s["pointState"]["exposure"] is None
    assert C.SHORT_HISTORY_FLAG in s["provenance"]["qualityFlags"] and "surfaceModelNotFieldValidated" not in s["provenance"]["qualityFlags"]
    d = next(x for x in DIRECTORY_X if x["id"] == "Wilson Lake|KS")                    # without the option (the live lakes) the frozen rule is as it was
    table = st.get_json("fetch/national/wilson-lake-ks.windfetch.json.gz")
    plain, _, meta = build_state(st, TB.CFG, "Wilson_Lake_KS", d["id"], d, TB.NOW, table, "test")
    assert plain["surfaceState"] and meta["durationH"] < 12 and C.SHORT_HISTORY_FLAG not in plain["provenance"]["qualityFlags"]
    for k in st.list("rtma/Wilson_Lake_KS/"):                                          # no analysis: a forecast value has no duration to cut, so nothing is withheld
        os.remove(os.path.join(st.root, k))
    fc, _, meta = build_state(st, TB.CFG, "Wilson_Lake_KS", d["id"], d, TB.NOW, table, "test", withhold_short_history=True)
    assert meta["kind"] == "forecast" and fc["surfaceState"] and C.SHORT_HISTORY_FLAG not in fc["provenance"]["qualityFlags"]
    steady, gap = (5.0, 180.0), (None, None)
    assert duration_cut_by_gap([gap] * 8 + [steady] * 5) and frozen_duration_h([gap] * 8 + [steady] * 5) == 5.0
    assert not duration_cut_by_gap([gap] * 7 + [(5.0, 20.0)] + [steady] * 5)           # the wind turned: the duration is known
    assert not duration_cut_by_gap([gap] + [steady] * 12) and not duration_cut_by_gap([steady] * 13)
    assert not duration_cut_by_gap([gap] * 12 + [(0.4, None)]) and not duration_cut_by_gap([steady, gap]) and not duration_cut_by_gap([])


@pytest.mark.parametrize("bad", [True, 7, "Canyon_Lake_TX", [None, 3, {"a": 1}, "a-b", "a b", "a/b", "", "a.b", "Canyon_Lake_TX"], {"0": "Canyon_Lake_TX"}])
def test_a_damaged_memory_never_stops_the_run(tmp_path, bad):
    tree = {"brains/wind": {"version": C.BRAIN_VERSION, "breakdowns": {"pointState": {"lakeKeys": bad}}}}
    rep, patches, built = F.seal(_store_x(tmp_path), DIRECTORY_X, point_batches=[], previous=_prev(tree))
    assert rep["ok"] and built.artifact and all(_flat(patches)[f"lakes/{k}/states/wind"] for k in LIVE_KEYS)
    assert rep.get("pointRemoved") == (["Canyon_Lake_TX"] if isinstance(bad, (list, dict)) else None)


# ── Cloud Run time cap: point lakes can never use up the job's own time limit ─────────────────────────────────────────────────────────────────────
class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_point_budget_counts_only_its_own_time_and_nests():
    c = _Clock(); b = LB.PointBudget(10, clock=c)
    with b:
        with b:
            c.t += 4
        assert not b.exhausted()
        c.t += 5
    c.t += 1000                                                                         # the live lakes' time is not counted
    assert not b.exhausted()
    with b:
        c.t += 1
        assert b.exhausted()                                                            # seen while the block is still open
    assert b.exhausted()
    with pytest.raises(ValueError):
        with b:
            raise ValueError                                                            # never swallows an error
    free = LB.PointBudget(None, clock=c)
    with free:
        c.t += 1e9
    assert not free.exhausted()


def test_point_budget_applies_on_cloud_run_only():
    assert LB.point_budget({}).limit_s is None and LB.point_budget({"CLOUD_RUN_JOB": "wind-hourly"}).limit_s == LB.CLOUD_BUDGET_S


def _budget(monkeypatch, limit):
    c = _Clock()
    monkeypatch.setattr(LB, "point_budget", lambda env=None: LB.PointBudget(limit, clock=c))
    return c


def test_publish_stops_at_the_cap_and_still_writes_the_live_records(tmp_path, monkeypatch):
    doc = _test_doc()
    monkeypatch.setattr(LB, "load", lambda path=None: (LB.validate(doc), doc)[1])
    from sector_wind.brain import publish as P
    _, p0, _ = F.seal(_store_x(tmp_path / "before"), DIRECTORY_X, point_batches=["batch-a"])
    clock = _budget(monkeypatch, 100)

    def slow(store, cfg, key, *a, **k):
        if key in ("Canyon_Lake_TX", "Wilson_Lake_KS"):
            clock.t += 150                                                              # the first point lake alone uses up the cap
        return build_state(store, cfg, key, *a, **k)
    monkeypatch.setattr(P, "build_state", slow)
    rep, patches, built = F.seal(_store_x(tmp_path / "on"), DIRECTORY_X, point_batches=["batch-a"], previous=_prev(_tree_after(p0)))
    flat = _flat(patches)
    assert rep["ok"] and built.artifact and set(rep["points"]) == {"Canyon Lake|TX"}
    assert rep["pointErrors"] == ["point lakes: time budget used up, 1 lakes left out"]
    assert {f"lakes/{k}/states/wind" for k in LIVE_KEYS} <= set(flat) and flat["health/brains/wind"]["status"] == flat["brains/wind"]["health"] == "HEALTHY"
    assert rep["pointRemoved"] == ["Wilson_Lake_KS"] and flat["lakes/Wilson_Lake_KS/states/wind"] is None    # no old state is left looking current
    assert flat["lakeFleet/Wilson_Lake_KS/readiness/wind"] == "PROFILED"


def test_ingest_stops_point_work_at_the_cap_and_never_the_live_lakes(tmp_path, monkeypatch):
    clock = _Clock()

    class Slow(LocalStore):
        def put_json(self, key, obj):
            if "Point_Lake_AL" in key:
                clock.t += 150
            return super().put_json(key, obj)
    _grib_world(monkeypatch)
    off, on = LocalStore(str(tmp_path / "off")), Slow(str(tmp_path / "on"))
    s0 = _hourly(off, [])
    monkeypatch.setattr(LB, "point_budget", lambda env=None: LB.PointBudget(100, clock=clock))
    s1 = _hourly(on, ["batch-a"])
    assert _live_objects(on) == _live_objects(off) and s1["errors"] == [] and s1["nbm"] == s0["nbm"] and s1["rtma"] == s0["rtma"]
    assert s1["pointErrors"] and all("time budget used up" in e for e in s1["pointErrors"])
    assert on.list("nbm/Point_Lake_AL/") == [] and on.list("rtma/Point_Lake_AL/") == []


def test_the_point_only_re_read_stops_downloading_at_the_cap(tmp_path, monkeypatch):
    st, clock = LocalStore(str(tmp_path)), _Clock()
    _grib_world(monkeypatch)
    _hourly(st, [])
    before = _live_objects(st)
    reads = _grib_world(monkeypatch)
    field = ingest._field

    def slow(*a, **k):
        clock.t += 30                                                                   # only the downloads are slow: they must count against the cap
        return field(*a, **k)
    monkeypatch.setattr(ingest, "_field", slow)
    monkeypatch.setattr(LB, "point_budget", lambda env=None: LB.PointBudget(50, clock=clock))
    s = live.run_hourly(st, LIVE_CFG, TB.NOW, leads=list(range(1, 33)), point_batches=["batch-a"])
    files = {u.split("/")[-1] for u, _, _ in reads}
    assert files == {f"blend.t{TB.NOW:%H}z.{kind}.f001.co.grib2" for kind in ("core", "qmd")}      # the first lead only, and no RTMA read after it
    assert s["errors"] == [] and s["pointErrors"] and _live_objects(st) == before and st.list("nbm/Point_Lake_AL/") == []


def test_no_rtma_re_read_when_the_checks_use_up_the_cap(tmp_path, monkeypatch):
    clock = _Clock()

    class SlowCheck(LocalStore):
        def exists(self, key):
            if key.startswith("rtma/Point_Lake_AL"):
                clock.t += 150
            return super().exists(key)
    st = SlowCheck(str(tmp_path))
    _grib_world(monkeypatch)
    _hourly(st, [])
    reads = _grib_world(monkeypatch)
    monkeypatch.setattr(LB, "point_budget", lambda env=None: LB.PointBudget(100, clock=clock))
    s = _hourly(st, ["batch-a"])
    assert reads and not [u for u, _, _ in reads if "rtma" in u] and s["errors"] == []   # NBM was read for the point lake, RTMA was not
