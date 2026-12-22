"""WT-SAT-1 eligibility tools, pure logic only (offline; synthetic ids and timestamps, no sensor value). numpy is optional."""
import datetime as dt
import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import wt_sat_1_eligibility as E  # noqa: E402

UTC = dt.timezone.utc


def u(*a):
    return dt.datetime(*a, tzinfo=UTC)


# ---------------------------------------------------------------- nights
def test_window_has_151_nights_and_threshold_is_91():
    n = len(E.window_nights())
    assert n == 151
    assert not E.passes_fraction(90, n)
    assert E.passes_fraction(91, n)


def test_night_assignment_central_standard_time():
    tz = "America/Chicago"   # CST = UTC-6 in January
    assert E.night_of(u(2026, 1, 10, 6, 0), tz) == dt.date(2026, 1, 10)      # 00:00 local
    assert E.night_of(u(2026, 1, 10, 9, 59), tz) == dt.date(2026, 1, 10)     # 03:59 local
    assert E.night_of(u(2026, 1, 10, 10, 0), tz) is None                     # 04:00 local excluded
    assert E.night_of(u(2026, 1, 10, 5, 59), tz) is None                     # 23:59 the evening before


def test_night_assignment_across_spring_forward():
    tz = "America/New_York"  # 2026-03-08 02:00 EST -> 03:00 EDT
    assert E.night_of(u(2026, 3, 8, 5, 0), tz) == dt.date(2026, 3, 8)        # 00:00 EST
    assert E.night_of(u(2026, 3, 8, 6, 59), tz) == dt.date(2026, 3, 8)       # 01:59 EST
    assert E.night_of(u(2026, 3, 8, 7, 0), tz) == dt.date(2026, 3, 8)        # 03:00 EDT
    assert E.night_of(u(2026, 3, 8, 7, 59), tz) == dt.date(2026, 3, 8)       # 03:59 EDT
    assert E.night_of(u(2026, 3, 8, 8, 0), tz) is None                       # 04:00 EDT
    # the next night is in EDT (UTC-4)
    assert E.night_of(u(2026, 3, 9, 4, 0), tz) == dt.date(2026, 3, 9)
    assert E.night_of(u(2026, 3, 9, 3, 59), tz) is None                      # 23:59 EDT on 03-08


def test_arizona_has_no_dst():
    tz = E.tz_for_site("MST", "N")
    assert tz == "America/Phoenix"
    assert E.night_of(u(2026, 4, 1, 7, 0), tz) == dt.date(2026, 4, 1)        # 00:00 MST all year
    assert E.night_of(u(2026, 4, 1, 11, 0), tz) is None


def test_tz_mapping_and_unknown():
    assert E.tz_for_site("CST", "Y") == "America/Chicago"
    assert E.tz_for_site("est", "y") == "America/New_York"
    assert E.tz_for_site("XYZ", "Y") is None
    assert E.tz_for_site(None, None) is None


def test_nights_reported_counts_distinct_nights_inside_window_only():
    tz = "America/Chicago"
    times = [u(2026, 1, 10, 6, 0), u(2026, 1, 10, 6, 15), u(2026, 1, 10, 12, 0),   # night 01-10 twice, a midday value
             u(2025, 11, 30, 6, 0),                                                # before the window
             u(2025, 12, 1, 6, 0), u(2026, 4, 30, 8, 45), u(2026, 4, 30, 9, 0)]     # first and last night (CDT); 04:00 CDT excluded
    got = E.nights_reported(times, tz)
    assert got == {dt.date(2026, 1, 10), dt.date(2025, 12, 1), dt.date(2026, 4, 30)}


def test_parse_utc_requires_zone():
    assert E.parse_utc("2026-01-01T06:00:00+00:00") == u(2026, 1, 1, 6)
    assert E.parse_utc("2026-01-01T00:00:00-06:00") == u(2026, 1, 1, 6)
    with pytest.raises(ValueError):
        E.parse_utc("2026-01-01T06:00:00")


# ---------------------------------------------------------------- surface rule (WaterLevelService.isSurfaceSeries)
@pytest.mark.parametrize("text,ok", [
    (None, True), ("", True), ("Bottom", False), ("hypolimnion sonde", False),
    ("at 1.0 ft", True), ("0.5 m below surface", True), ("20 m depth", False), ("10 ft below surface", False),
    ("[at 93.0 ft above NGVD of 1929]", True), ("Sonde, surface", True), ("1.5 m", True), ("1.6 m", False),
    ("4 feet", True), ("4.0 foot", True), ("5 feet", False), ("6 ft", False),
])
def test_is_surface_series(text, ok):
    assert E.is_surface_series(text) is ok


# ---------------------------------------------------------------- split and canonical sha
def test_split_orders_by_sha256_of_utf8_id_and_takes_every_third():
    ids = ["Lake A|XX", "Lake B|XX", "Lake C|XX", "Lake D|XX", "Lake É|XX", "Lake F|XX", "Lake G|XX"]
    rows = E.split(ids)
    hashes = [hashlib.sha256(i.encode("utf-8")).hexdigest() for i in ids]
    assert [r["lakeId"] for r in rows] == [i for _, i in sorted(zip(hashes, ids))]
    assert [r["split"] for r in rows] == ["training", "scored", "scored", "training", "scored", "scored", "training"]
    assert [r["position"] for r in rows] == list(range(7))
    assert E.split(reversed(ids)) == rows                               # input order does not matter
    assert E.split(ids + ids) == rows                                   # duplicates collapse


def test_canonical_text_and_sha():
    rows = E.split(["Lake A|XX", "Lake B|XX"])
    rows[0]["sensors"], rows[1]["sensors"] = ["USGS-2", "USGS-1"], ["USGS-3"]
    text = E.canonical_text(rows)
    lines = text.split("\n")
    assert lines[-1] == "" and len(lines) == 3
    assert lines[0] == f"0\t{rows[0]['lakeId']}\ttraining\tUSGS-1,USGS-2"
    assert lines[1] == f"1\t{rows[1]['lakeId']}\tscored\tUSGS-3"
    assert E.canonical_sha256(rows) == hashlib.sha256(text.encode("utf-8")).hexdigest()
    rows[1]["sensors"] = ["USGS-4"]
    assert E.canonical_sha256(rows) != hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_empty_list_hash_is_sha_of_empty_string():
    assert E.canonical_sha256([]) == hashlib.sha256(b"").hexdigest()


# ---------------------------------------------------------------- guards
def test_continuous_request_outside_window_is_refused():
    ok = (E.USGS.format(c="continuous") + "?time_series_id=x&datetime=" + E.READ_FROM_UTC + "/" + E.READ_TO_UTC)
    E.check_url(ok)
    with pytest.raises(SystemExit):
        E.check_url(E.USGS.format(c="continuous") + "?time_series_id=x&datetime=2026-12-01T00:00:00Z/2026-12-31T00:00:00Z")
    with pytest.raises(SystemExit):
        E.check_url(E.USGS.format(c="continuous") + "?time_series_id=x")
    with pytest.raises(SystemExit):
        E.check_url("https://example.com/ogcapi/v0/collections/continuous/items")
    E.check_url("https://storage.googleapis.com/sector-lake-registry/registry/lakes.v1.json")


def test_directory_parse():
    swift = ('let x = """\n{"name":"Guntersville","state":"AL","states":["AL"],"lat":34.42,"lon":-86.26},\n'
             '{"name":"Pickwick Lake","state":"TN","states":["AL","MS","TN"],"lat":35.0,"lon":-88.2}\n"""')
    d = E.parse_directory(swift)
    assert set(d) == {"Guntersville|AL", "Pickwick Lake|TN"}


def test_protected_ids_are_directory_ids():
    d = E.parse_directory(open(E.DIRECTORY, encoding="utf-8").read())
    assert all(p in d for p in E.PROTECTED)


# ---------------------------------------------------------------- alternatives helpers
def test_alt_distance_and_zone_equivalence():
    np = pytest.importorskip("numpy")
    import wt_sat_1_alternatives as A
    ring = np.array([[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]])
    d = A.seg_distance_m([[ring]], 0.005, -0.005)            # 0.005 deg south of the bottom edge
    assert abs(d - 0.005 * 110540.0) < 1.0
    assert A.same_zone("America/Chicago", "America/Indiana/Knox")
    assert not A.same_zone("America/Denver", "America/Phoenix")  # differ after the March DST change
    assert A.CWMS_NON_SURFACE.search("Foo-TW.Temp-Water.Inst.1Hour.0.Raw")
    assert not A.CWMS_NON_SURFACE.search("Okatibbee.Temp-Water.Inst.15Minutes.0.Raw-LRIT")
    assert E.is_surface_series("DWR_S1-D0,5m".replace(",", "."))
    assert not E.is_surface_series("DWR_S1-D10,0m".replace(",", "."))


# ---------------------------------------------------------------- frozen rule ABCD (no numpy needed)
def _series(lake, source="usgs", nights=76, cells=1, near=True, strict=None, tz="America/Chicago", surface=True, sensor="S"):
    return {"source": source, "sensor": sensor, "near": lake if near else None, "strict": strict,
            "nearCells": cells, "strictCells": cells, "nights": nights, "tz": tz, "surface": surface}


def test_alternatives_imports_without_numpy_and_freezes_abcd():
    import wt_sat_1_alternatives as A
    assert A.FROZEN_RULE == "ABCD"
    assert A.SCENARIOS["ABCD"] == dict(cells=1, near=True, cwms=True, frac=(1, 2))
    assert A.SCENARIOS["base"] == dict(cells=3, near=False, cwms=False, frac=(3, 5))
    assert "7712213680" in A.FROZEN_DECISION and "7711238344" in A.FROZEN_DECISION


def test_abcd_selection_thresholds():
    import wt_sat_1_alternatives as A
    sc = A.SCENARIOS["ABCD"]
    n = len(E.window_nights())                                       # 151 nights: 50% = 76
    ok = [_series("A|XX", nights=76, sensor="a"), _series("B|XX", source="cwms", sensor="b")]
    bad = [_series("C|XX", nights=75), _series("D|XX", cells=0), _series("E|XX", surface=False), _series("F|XX", tz=None),
           _series("G|XX", nights=None), {**_series(None), "near": None}]
    lakes, conflicts = A.select(ok + bad, sc, n)
    assert sorted(lakes) == ["A|XX", "B|XX"] and conflicts == []
    base_lakes, _ = A.select(ok + bad, A.SCENARIOS["base"], n)      # base: strict only, 3 cells, 60%, no CWMS
    assert base_lakes == {}
    strict = _series("H|XX", nights=91, cells=3, near=True, strict="H|XX")
    assert list(A.select([strict], A.SCENARIOS["base"], n)[0]) == ["H|XX"]
    assert A.select([{**strict, "nights": 90}], A.SCENARIOS["base"], n)[0] == {}


def test_abcd_zone_conflict_excludes_lake():
    import wt_sat_1_alternatives as A
    n = len(E.window_nights())
    same = [_series("A|XX", tz="America/Chicago", sensor="1"), _series("A|XX", tz="America/Indiana/Knox", sensor="2")]
    diff = [_series("B|XX", tz="America/Denver", sensor="3"), _series("B|XX", tz="America/Phoenix", sensor="4")]
    lakes, conflicts = A.select(same + diff, A.SCENARIOS["ABCD"], n)
    assert list(lakes) == ["A|XX"] and len(lakes["A|XX"]) == 2
    assert conflicts == [{"lakeId": "B|XX", "zones": ["America/Denver", "America/Phoenix"]}]


def test_step2_refuses_without_step1(tmp_path):
    pytest.importorskip("numpy")
    import wt_sat_1_alternatives as A
    with pytest.raises(SystemExit, match="step 1 first"):
        A.run(str(tmp_path))


def test_draft_states_the_frozen_rule_and_minimum():
    text = open(E.DRAFT, encoding="utf-8").read()
    for needle in ("at least 10 lakes", "7711238344", "7712213680", "rule ABCD", "50% of nights",
                   "within 1 km", "at least 1 pure-water", "CWMS", "wt_sat_1_alternatives.py",
                   "--min-pixels 1", "7714624468", "Scoring starts 2026-12-24", "2026-12-23 23:59Z", "CWMS_NON_SURFACE",
                   "63.3°N", "reported as missed", "7719534068", "modelCurrentF", "published by night D",
                   "night P + 10", "pair-weighted", "mean of the middle two", "At least 3 values", "ends in `-rev`",
                   "against this M0 hindcast", "confirmed by Michael", "7722552548", "One fit, final", "as it stands on 2026-12-22", "7722633909", "7723525726", "There is no later fit", "7724213844", "WaterTempBrainJob dry run", "FIT_CRASHED",
                   "FIT_STARTED.json", "tools/research/wt_sat_1_fit.py", "nearby gauge",
                   "That date filter is a proxy", "This conversion formula is a", "does not apply to it (choice"):
        assert needle in text, needle
    assert "items A-C" not in text and "or every reading from its pass night on" not in text      # A-C are decided
    assert "7 of the 10" not in text                                                             # no unverifiable count


# ---------------------------------------------------------------- place(): the lake assignment that decides the list
def _place(lakes: dict, registry: dict | None = None, directory=None, protected=(), lon=0.0, lat=40.0, cells=None):
    """lakes: id -> {"in": bool, "d": metres to the outline}; registry: id -> same, or None for no registry outline.
    Every lake's box covers the point unless it says "box": False."""
    import wt_sat_1_alternatives as A
    registry = {k: dict(v) for k, v in lakes.items()} if registry is None else registry
    boxes = {k: ((-1.0, 39.0, 1.0, 41.0) if v.get("box", True) else (50.0, 50.0, 51.0, 51.0)) for k, v in lakes.items()}
    return A.place(lon, lat, boxes=boxes, outlines=lakes, directory=set(lakes) if directory is None else directory,
                   reg_geom=lambda lid: registry.get(lid), inside=lambda g, x, y: g["in"], dist=lambda g, x, y: g["d"],
                   cells=lambda lid: (cells or {}).get(lid, 5), protected=protected)


def test_place_inside_one_outline():
    r = _place({"A|XX": {"in": True, "d": 0.0}, "B|XX": {"in": False, "d": 300.0}})
    assert r["strict"] == "A|XX" and r["near"] == "A|XX" and r["distM"] == 0.0 and r["nearCells"] == 5


def test_place_inside_two_outlines_is_ambiguous():
    r = _place({"A|XX": {"in": True, "d": 0.0}, "B|XX": {"in": True, "d": 0.0}})
    assert r["strict"] is None and r["near"] is None
    assert r["strictWhy"] == r["nearWhy"] == "SENSOR_IN_SEVERAL_LAKES"


def test_place_999_m_counts_1001_m_does_not():
    r = _place({"A|XX": {"in": False, "d": 999.0}})
    assert r["strict"] is None and r["strictWhy"] == "NOT_IN_ANY_OUTLINE" and r["near"] == "A|XX" and r["distM"] == 999.0
    r = _place({"A|XX": {"in": False, "d": 1000.0}})
    assert r["near"] == "A|XX"                                        # the limit itself counts (<= 1 km)
    r = _place({"A|XX": {"in": False, "d": 1001.0}})
    assert r["near"] is None and r["nearWhy"] == "NOT_WITHIN_1KM"


def test_place_near_two_lakes_is_ambiguous():
    r = _place({"A|XX": {"in": False, "d": 400.0}, "B|XX": {"in": False, "d": 900.0}})
    assert r["near"] is None and r["nearWhy"] == "NEAR_SEVERAL_LAKES"
    r = _place({"A|XX": {"in": False, "d": 400.0}, "B|XX": {"in": False, "d": 1500.0}})
    assert r["near"] == "A|XX"


def test_place_registry_tolerance():
    lake = {"A|XX": {"in": True, "d": 0.0}}
    r = _place(lake, registry={"A|XX": {"in": False, "d": 800.0}})    # inside skin outline, 800 m outside registry outline
    assert r["strict"] is None and r["strictWhy"] == "OUTSIDE_REGISTRY_OUTLINE"
    assert r["near"] == "A|XX"
    r = _place(lake, registry={"A|XX": {"in": False, "d": 1200.0}})
    assert r["near"] is None and r["nearWhy"] == "NOT_WITHIN_1KM_REGISTRY"
    r = _place(lake, registry={})
    assert r["strict"] is None and r["near"] is None and r["nearWhy"] == "NO_REGISTRY_OUTLINE"


def test_place_rejects_protected_and_non_directory_lakes():
    r = _place({"A|XX": {"in": True, "d": 0.0}}, protected=("A|XX",))
    assert r["strict"] is None and r["near"] is None and r["strictWhy"] == r["nearWhy"] == "PROTECTED_LAKE"
    r = _place({"A|XX": {"in": True, "d": 0.0}}, directory=set())
    assert r["strict"] is None and r["near"] is None and r["nearWhy"] == "OUTLINE_NOT_A_DIRECTORY_LAKE"


def test_place_bbox_prefilter_skips_far_lakes():
    r = _place({"A|XX": {"in": True, "d": 0.0, "box": False}})
    assert r["strict"] is None and r["near"] is None and r["nearWhy"] == "NOT_WITHIN_1KM"


def test_presence_key_includes_zone():
    import wt_sat_1_alternatives as A
    assert A.presence_key("usgs:X", "America/Chicago") != A.presence_key("usgs:X", "America/Denver")


def test_step1_refuses_non_empty_out(tmp_path):
    (tmp_path / "old.json").write_text("{}")
    with pytest.raises(SystemExit, match="new or empty"):
        E.run(str(tmp_path))


def test_cached_refuses_unverified_existing_file(tmp_path):
    raw = tmp_path / "raw" / "registry"
    raw.mkdir(parents=True)
    (raw / "lakes.v1.json").write_bytes(b"stale")
    with pytest.raises(SystemExit, match="REFUSED"):
        E.cached(str(tmp_path), "registry/lakes.v1.json", lambda: b"new", [], "u")
    good = hashlib.sha256(b"stale").hexdigest()
    prov = []
    assert E.cached(str(tmp_path), "registry/lakes.v1.json", lambda: b"new", prov, "u", {"raw/registry/lakes.v1.json": good}) == b"stale"
    assert E.cached(str(tmp_path), "registry/other.json", lambda: b"fresh", prov, "u2") == b"fresh"     # written this run
    assert E.cached(str(tmp_path), "registry/other.json", lambda: b"x", prov, "u2") == b"fresh"         # reuse own write


def test_step2_refuses_unverified_step1_files(tmp_path):
    import wt_sat_1_alternatives as A
    with pytest.raises(SystemExit, match="step 1 first"):
        A.step1_trusted(str(tmp_path))
    (tmp_path / "wt-sat-1-eligibility.json").write_text("{}")
    f = tmp_path / "raw" / "usgs" / "m.json"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"abc")
    (tmp_path / "provenance.json").write_text(json.dumps([{"path": "raw/usgs/m.json", "sha256": hashlib.sha256(b"abc").hexdigest()}]))
    assert A.step1_trusted(str(tmp_path)) == {"raw/usgs/m.json": hashlib.sha256(b"abc").hexdigest()}
    f.write_bytes(b"abd")
    with pytest.raises(SystemExit, match="does not match"):
        A.step1_trusted(str(tmp_path))


def test_manifest_covers_every_file_but_itself(tmp_path):
    import wt_sat_1_alternatives as A
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "a.json").write_text("1")
    (tmp_path / "lakes.canonical.tsv").write_text("x\n")
    sha = A.write_manifest(str(tmp_path))
    text = (tmp_path / "MANIFEST.sha256").read_text()
    assert sha == hashlib.sha256(text.encode()).hexdigest()
    assert sorted(l.split("  ")[1] for l in text.splitlines()) == ["lakes.canonical.tsv", "raw/a.json"]


FROZEN_LIST_SHA256 = "00095502d6a908bc91c472b2738ad863d1c931c10bb70400beda7af26cbf4d10"


def test_draft_frozen_list_table_reproduces_the_frozen_hash():
    """The draft's Frozen values table, read back into lakes.canonical.tsv form, must hash to the committed list sha256."""
    import re
    text = open(E.DRAFT, encoding="utf-8").read()
    assert f"sha256: {FROZEN_LIST_SHA256}" in text
    rows = []
    for line in text.splitlines():
        m = re.match(r"^\| (\d+) \| (.+?) \| (training|scored) \| (.+) \|$", line)
        if m:
            sensors = [x.strip().strip("`") for x in m.group(4).split(",")]
            rows.append(f"{m.group(1)}\t{m.group(2).replace(chr(92) + '|', '|')}\t{m.group(3)}\t{','.join(sensors)}\n")
    assert len(rows) == 15
    assert hashlib.sha256("".join(rows).encode("utf-8")).hexdigest() == FROZEN_LIST_SHA256
    assert sum("\ttraining\t" in r for r in rows) == 5
    # Step 2, the one final fit (2026-12-22): exactly one offset and one tau, and no placeholder left.
    assert re.findall(r"`offset: ([^`]+)`", text) == ["-0.62"] and re.findall(r"`tau: ([^`]+)`", text) == ["0.5"]
    assert "to fill by" not in text


def test_fit_tool_reads_the_frozen_list_sha_from_this_draft():
    """The fit tool parses the frozen list sha256 out of the draft with its own regex (one fit, final): the draft's line must match it.
    Skips until the fit tool with that regex (Sector_Engine #304) is on the same branch."""
    import re
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    try:
        import wt_sat_1_fit as F
    except ImportError:
        pytest.skip("the fit tool is not on this branch yet")
    rx = getattr(F, "DRAFT_LIST_SHA", None)
    if rx is None:
        pytest.skip("the fit tool on this branch does not parse the draft yet (#304)")
    assert F.draft_list_sha256(E.DRAFT) == FROZEN_LIST_SHA256
    assert rx.findall(open(E.DRAFT, encoding="utf-8").read()) == [FROZEN_LIST_SHA256]


def test_slip_rule_stops_once_the_fit_has_started():
    """One fit, final vs the slip rule: the slip paragraph itself must limit slipping to before FIT_STARTED.json exists."""
    text = open(E.DRAFT, encoding="utf-8").read()
    para = text[text.index("- **Slip rule"):]
    para = para[:para.index("\n- ")]
    flat = " ".join(para.split())
    assert "applies only before FIT_STARTED.json exists" in flat
    assert "only if no fit has started" in flat and "nothing slips" in flat and "7723525726" in flat
    for status in ("FITTED", "FIT_FAILED", "FIT_CRASHED"):
        assert status in flat
