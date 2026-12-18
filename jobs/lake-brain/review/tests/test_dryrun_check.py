"""The read-only dry-run gauge check (tools/ops/lake_binding_dryrun_check.py): a normal seasonal drawdown must not fail it (2026-11-21)."""
import datetime as dt
import importlib.util
import json
import os
import sys
import types
import urllib.parse

import pytest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
_spec = importlib.util.spec_from_file_location("lake_binding_dryrun_check", os.path.join(ROOT, "tools", "ops", "lake_binding_dryrun_check.py"))
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)

TODAY = dt.date(2026, 11, 21)
LAKE = "Summersville Lake|WV"


def _archive(tmp_path, rows):
    d = tmp_path / "history" / chk.lake_key(LAKE)
    d.mkdir(parents=True)
    with open(d / "daily.csv", "w", encoding="utf-8") as fh:
        fh.write("date,elevationFt\n")
        for day, ft in rows:
            fh.write(f"{day},{ft}\n")
    return str(tmp_path)


def _args(archive):
    return types.SimpleNamespace(archive=archive, history_ft=5.0, history_days=7, full_pool_ft=25.0, fallback_ft=0.5, usgs_api="legacy")


def _state(ft, **extra):
    return {"currentElevationFt": ft, "kind": "OBSERVED", "sourceCapability": "DIRECT_OPERATOR_POOL",
            "freshness": {"stale": False}, "provenance": {"sources": [{"sourceId": "cwms:LRH"}]}, **extra}


def test_a_steady_drawdown_passes_the_recent_history_check(tmp_path):
    # summer pool 1652 for a year, then a ~1 ft/day drawdown: the 365-day median would be ~1650, far from today's 1598
    rows = [((TODAY - dt.timedelta(days=i)).isoformat(), 1652.0) for i in range(60, 365)]
    rows += [((TODAY - dt.timedelta(days=i)).isoformat(), 1598.0 + i * 0.9) for i in range(1, 60)]
    row = chk.check_lake(LAKE, {"provider": "cwms", "live": [{"provider": "cwms"}]}, _state(1598.06), _args(_archive(tmp_path, rows)), TODAY, False)
    assert row["c"].startswith("PASS"), row["c"]


def test_a_real_jump_against_recent_days_still_fails(tmp_path):
    rows = [((TODAY - dt.timedelta(days=i)).isoformat(), 1652.0) for i in range(1, 40)]
    row = chk.check_lake(LAKE, {"provider": "cwms", "live": [{"provider": "cwms"}]}, _state(1598.0), _args(_archive(tmp_path, rows)), TODAY, False)
    assert row["c"].startswith("FAIL") and row["result"] == "FAIL"


def test_history_is_na_with_fewer_than_three_recent_values(tmp_path):
    rows = [((TODAY - dt.timedelta(days=i)).isoformat(), 1652.0) for i in (40, 50, 60, 1)]
    row = chk.check_lake(LAKE, {"provider": "cwms", "live": [{"provider": "cwms"}]}, _state(1598.0), _args(_archive(tmp_path, rows)), TODAY, False)
    assert row["c"] == "n/a"


def test_reference_prefers_the_guide_curve_then_the_operating_zone():
    assert chk.reference_distance(_state(1598.0, differenceFromGuideFt=-2.0, differenceFromNormalPoolFt=-54.0)) == (2.0, "vs guide curve")
    assert chk.reference_distance(_state(1598.0, operatingZone={"bottomFt": 1574.4, "topFt": 1600.0}, differenceFromNormalPoolFt=-54.0)) == (0.0, "outside operating zone")
    assert chk.reference_distance(_state(1598.0, differenceFromNormalPoolFt=-54.0)) == (54.0, "vs directory full pool")
    assert chk.reference_distance(_state(1598.0)) == (None, "")


def test_a_drawdown_inside_its_operating_zone_passes_the_reference_check(tmp_path):
    st = _state(1598.06, operatingZone={"bottomFt": 1574.4, "topFt": 1652.0}, differenceFromNormalPoolFt=-53.9)
    row = chk.check_lake(LAKE, {"provider": "cwms", "live": [{"provider": "cwms"}]}, st, _args(None), TODAY, False)
    assert row["d"].startswith("PASS") and row["result"] == "PASS"


# ── check (b) on the USGS Water Data API (--usgs-api v1): the 2026-10-07 recordings of both services at the same moment

FIX = os.path.join(ROOT, "Tests", "SectorEngineTests", "Fixtures", "USGS", "fortworth-level-")


def _fix(name):
    with open(FIX + name + ".json", encoding="utf-8") as fh:
        return json.load(fh)


def _v1_get(url):
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    if "/time-series-metadata/" in url:
        return {"features": [f for f in _fix("metadata")["features"] if f["id"] in q["id"].split(",")]}
    assert "/continuous/" in url and q["time"] == "PT24H"
    return {"features": [f for f in _fix("continuous")["features"] if f["properties"]["monitoring_location_id"] == q["monitoring_location_id"]
                         and f["properties"]["parameter_code"] == q["parameter_code"]], "links": []}


def _legacy(site):
    return {"value": {"timeSeries": [t for t in _fix("legacy")["value"]["timeSeries"] if t["sourceInfo"]["siteCode"][0]["value"] == site]}}


def _single_sensor_sites():
    """{(site, parameter)} where each gauge has one sensor; three of them are lake elevations (62614), the rest gage heights (00065)."""
    seen = {}
    for f in _fix("continuous")["features"]:
        p = f["properties"]
        seen.setdefault(p["monitoring_location_id"][5:], set()).add((p["time_series_id"], p["parameter_code"]))
    return [(s, next(iter(ids))[1]) for s, ids in seen.items() if len(ids) == 1]


def test_both_usgs_services_give_the_check_the_same_level(monkeypatch):
    sites = _single_sensor_sites()
    assert len(sites) == 12 and sum(p == "62614" for _, p in sites) == 3
    for site, param in sites:
        monkeypatch.setattr(chk, "_get", lambda url, site=site: _legacy(site))
        # 0.05 ft: one gauge's newest reading differs between the two recordings because the old service's stops an hour earlier
        assert abs(chk.latest_usgs_v1(site, param, _v1_get) - chk.latest_usgs(site, param)) <= 0.05, site


def test_v1_reads_the_primary_sensor_not_the_other_one():
    meta = {f["id"]: f["properties"]["primary"] for f in _fix("metadata")["features"]}
    rows = [f["properties"] for f in _fix("continuous")["features"] if f["properties"]["monitoring_location_id"] == "USGS-08062095"]
    assert len({r["time_series_id"] for r in rows}) == 2
    newest = max((r for r in rows if meta[r["time_series_id"]] == "Primary"), key=lambda r: r["time"])
    assert chk.latest_usgs_v1("08062095", "00065", _v1_get) == float(newest["value"])


def _one(value, unit="ft", hour=1):
    return {"properties": {"time_series_id": "a", "monitoring_location_id": "USGS-1", "parameter_code": "62614",
                           "time": f"2026-12-18T0{hour}:00:00+00:00", "value": value, "unit_of_measure": unit}}


def test_v1_skips_missing_values_and_refuses_another_unit():
    assert chk.latest_usgs_v1("1", "62614", lambda u: {"features": [_one("595.12"), _one(None, hour=2), _one("-999999", hour=3)]}) == 595.12
    assert chk.latest_usgs_v1("1", "62614", lambda u: {"features": []}) is None
    with pytest.raises(Exception, match="another-unit"):
        chk.latest_usgs_v1("1", "62614", lambda u: {"features": [_one("181.4", "m")]})


def test_a_refused_v1_answer_says_why_and_uses_the_real_reader_by_default(monkeypatch):
    sys.path.insert(0, chk.HYDROLOGY)
    import usgs_flow
    asked = []
    monkeypatch.setattr(usgs_flow, "v1_get", lambda url: asked.append(url) or {"features": [_one("181.4", "m")]})
    args = _args(None)
    args.usgs_api = "v1"
    binding = {"provider": "cwms", "live": [{"provider": "cwms"}, {"provider": "usgs", "station": "1", "series": "62614"}]}
    row = chk.check_lake(LAKE, binding, _state(1598.06), args, TODAY, True)
    assert len(asked) == 1 and row["b"] == "n/a (usgs: V1Error another-unit)"


@pytest.mark.parametrize("api,expected", [("legacy", "old"), ("v1", "new")])
def test_the_flag_chooses_the_service(monkeypatch, api, expected):
    asked = []
    monkeypatch.setattr(chk, "latest_usgs", lambda s, p: asked.append("old") or 1598.0)
    monkeypatch.setattr(chk, "latest_usgs_v1", lambda s, p: asked.append("new") or 1598.0)
    args = _args(None)
    args.usgs_api = api
    binding = {"provider": "cwms", "live": [{"provider": "cwms"}, {"provider": "usgs", "station": "1", "series": "62614"}]}
    row = chk.check_lake(LAKE, binding, _state(1598.06), args, TODAY, True)
    assert asked == [expected] and row["b"].startswith("PASS")


def test_the_command_line_default_is_the_old_service(monkeypatch, tmp_path):
    files = {"b": {"bindings": [{"lakeId": LAKE}]}, "a": {"lakeIds": [LAKE]}}
    for k, v in files.items():
        (tmp_path / k).write_text(json.dumps(v), encoding="utf-8")
    seen = []
    real = chk.check_lake
    monkeypatch.setattr(chk, "check_lake", lambda *a: seen.append(a[3].usgs_api) or real(*a))
    chk.main(["--dry-run", str(tmp_path), "--bindings", str(tmp_path / "b"), "--accepted", str(tmp_path / "a"), "--no-network"])
    assert seen == ["legacy"]
