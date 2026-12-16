"""Offline tests for tools/research/lake_agency_feeds.py (LAF-2026-12-16.1 and .2). Synthetic data only; no test makes a network call."""
import datetime as dt
import gzip
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import lake_agency_feeds as laf  # noqa: E402
import lake_gauge_census as lgc  # noqa: E402

RULES, DIGEST = laf.load_rules()
NOW = dt.datetime(2026, 12, 16, 23, 55, tzinfo=dt.timezone.utc)  # after the .2 notBefore
# A synthetic NWPS level value that must never reach any output (no real reading is used in these tests).
SECRET_VALUE = 4321.987


def lake(lake_id, operator, lat=36.0, lon=-90.0, bound=None, status="NONE", polys=None):
    name, state = lake_id.split("|")
    bound = bound or []
    prim = [b for b in bound if b["role"] == "primary"]
    out = {"lakeId": lake_id, "name": name, "state": state, "lat": lat, "lon": lon, "operator": operator,
           "operatorFamily": laf.operator_family(operator), "bindingStatus": status, "bound": bound,
           "boundFamilies": sorted({laf.BOUND_FAMILY[b["provider"]] for b in bound}),
           "primaryFamily": laf.BOUND_FAMILY[prim[0]["provider"]] if prim else None}
    if polys:
        out["_polys"] = polys
    return out


SQUARE = [[[[-90.01, 35.99], [-89.99, 35.99], [-89.99, 36.01], [-90.01, 36.01], [-90.01, 35.99]]]]  # about 1.8 km x 2.2 km


# ------------------------------------------------------------------------------------------------------------------ rules
def test_rules_are_the_registered_ones():
    assert RULES["rulesId"] == "LAF-2026-12-16.2" == laf.RULES_ID
    assert DIGEST == open(laf.RULES + ".sha256").read().split()[0]
    assert "data.usbr.gov" in RULES["neverContacted"] and "tva.com" in RULES["neverContacted"]


def test_first_registration_still_loads_and_differs_only_in_hads():
    r1, d1 = laf.load_rules(laf.rules_path("LAF-2026-12-16.1"), "LAF-2026-12-16.1")
    assert r1["rulesId"] == "LAF-2026-12-16.1" and d1 != DIGEST
    assert laf.registration(laf.rules_path("LAF-2026-12-16.1"))["commit"]
    assert RULES["supersedes"]["rulesId"] == "LAF-2026-12-16.1"
    strip = lambda r, keep: {k: v for k, v in r.items() if k not in keep}
    volatile = {"rulesId", "registeredAt", "notBefore", "notBeforeReason", "hads", "output", "noRelaxation", "supersedes"}
    assert strip(r1, volatile) == strip(RULES, volatile)
    assert {k: v for k, v in r1["hads"].items() if k not in ("parse", "ownerVocabulary", "ownerMapping")} == \
           {k: v for k, v in RULES["hads"].items() if k not in ("parse", "ownerCodes", "ownerCodeMapping")}


def test_unregistered_rules_id_is_refused():
    with pytest.raises(SystemExit):
        laf.rules_path("LAF-2026-12-16.9")


def test_registration_is_a_commit_before_head():
    reg = laf.registration()
    assert len(reg["commit"]) == 40 and reg["committedAt"]


# ------------------------------------------------------------------------------------------------------------------ operator family
@pytest.mark.parametrize("name,fam", [
    ("TVA", "TVA"), ("TVA (Kentucky Dam)", "TVA"), ("USACE Nashville (coord. TVA)", "USACE"), ("USBR / Northern Water (C-BT)", "USBR"),
    ("CAP/USBR (New Waddell)", "USBR"), ("NOAA / USACE Detroit", "GREAT_LAKES_BOARD"), ("IJC / control board", "GREAT_LAKES_BOARD"),
    ("MWCD / USACE Huntington", "USACE"), ("IBWC (US/Mexico)", "IBWC"), ("Reclamation-augmented (control dam)", "USBR"),
    ("none (natural glacial)", "NONE"), ("Natural oxbow", "NONE"), ("—", "NONE"), ("", "NONE"), ("Tidal estuary (natural)", "NONE"),
    ("natural Great Lake", "GREAT_LAKES_BOARD"), ("Natural + USACE diversion", "USACE"), ("Santee Cooper", "OTHER"),
    ("LCRA", "OTHER"), ("Citizens Energy Group", "OTHER"),
])
def test_operator_family(name, fam):
    assert laf.operator_family(name) == fam


# ------------------------------------------------------------------------------------------------------------------ parsers
def nwps_body(gauges):
    return json.dumps({"gauges": gauges}).encode()


def gauge(lid, name, lat, lon, pe="HPIRZ", valid="2026-12-16T22:00:00Z", flood="no_flooding"):
    return {"lid": lid, "name": name, "rfc": {"abbreviation": "XRFC"}, "state": {"abbreviation": "TN"}, "latitude": lat,
            "longitude": lon, "pedts": {"observed": pe, "forecast": "HPIFF"},
            "status": {"observed": {"primary": SECRET_VALUE, "primaryUnit": "ft", "secondary": -999, "secondaryUnit": "kcfs",
                                    "floodCategory": flood, "validTime": valid}}}


def test_parse_nwps_drops_every_value():
    out = laf.parse_nwps(nwps_body([gauge("ABCT1", "Synthetic Lake above Dam", 36.0, -90.0)]))
    assert out == [{"lid": "ABCT1", "name": "Synthetic Lake above Dam", "state": "TN", "lat": 36.0, "lon": -90.0, "pe": "HPIRZ",
                    "validTime": "2026-12-16T22:00:00Z", "outOfService": False}]
    assert str(SECRET_VALUE) not in json.dumps(out)


VOCAB = laf.load_rules(laf.rules_path("LAF-2026-12-16.1"), "LAF-2026-12-16.1")[0]["hads"]["ownerVocabulary"]
CODES = RULES["hads"]


def _hads_line(i, lid, owner):
    """A synthetic HADS-shaped definition line (no values): hex id | lid | owner | state | wfo | lat | lon | 6-digit | interval | name."""
    return f"{i:08X}|{lid}|{owner}|TN|MRX|36 00 00|-90 00 00|{i:06d}|60|SYNTH {i}"


def _filler(n=30):
    return [_hads_line(100 + i, f"Z{i:03d}T", f"STAT{i:02d}") for i in range(n)]   # 30 distinct codes, unmatched


def test_parse_hads_owner_codes_finds_the_code_field():
    lines = [_hads_line(1, "ABCT1", "TENNVA"), _hads_line(2, "DEFT1", "USGS01"), _hads_line(3, "GHIT1", "CESWT1"),
             _hads_line(4, "JKLT1", "BURPNW"), _hads_line(5, "MNOT1", "SOCDWR"), _hads_line(6, "PQRT1", "USIBWC"),
             _hads_line(7, "STUT1", "CELRH1"), _hads_line(8, "STUT1", "USGS01")] + _filler()
    owners, info = laf.parse_hads("\n".join(lines), {"ABCT1", "DEFT1", "GHIT1", "JKLT1", "MNOT1", "PQRT1", "STUT1"}, CODES)
    assert info["state"] == "PARSED" and info["nwsliField"] == 1 and info["ownerField"] == 2
    assert owners["ABCT1"] == "TVA" and owners["DEFT1"] == "USGS" and owners["GHIT1"] == "USACE" and owners["JKLT1"] == "USBR"
    assert owners["MNOT1"] == "OTHER:SOCDWR" and owners["PQRT1"] == "IBWC" and owners["STUT1"] == "UNKNOWN"


def test_parse_hads_owner_codes_ignores_digit_only_and_hex_fields():
    # field 7 is six digits (no letter) and field 0 is 8 hex characters: neither can be the owner field
    owners, info = laf.parse_hads("\n".join(_filler() + [_hads_line(1, "ABCT1", "TENNVA")]), {"ABCT1"}, CODES)
    assert info["ownerField"] == 2 and owners["ABCT1"] == "TVA"


def test_parse_hads_owner_codes_unusable_when_too_few_distinct_codes():
    lines = [_hads_line(i, f"L{i:03d}T", "USGS01") for i in range(30)]   # one distinct code: below 20
    owners, info = laf.parse_hads("\n".join(lines), {f"L{i:03d}T" for i in range(30)}, CODES)
    assert owners == {} and info["state"] == "CATALOG_UNUSABLE"


def test_parse_hads_the_first_rule_fails_on_owner_codes():
    """Reproduces run 1: 6-character owner codes do not reach 80% of the .1 word vocabulary."""
    lines = [_hads_line(1, "ABCT1", "TENNVA"), _hads_line(3, "GHIT1", "CESWT1")] + _filler()
    owners, info = laf.parse_hads("\n".join(lines), {"ABCT1", "GHIT1"}, VOCAB)
    assert owners == {} and info["state"] == "CATALOG_UNUSABLE"


@pytest.mark.parametrize("code,fam", [("USGS01", "USGS"), ("USGSBR", "USGS"), ("CEMVK1", "USACE"), ("TENNVA", "TVA"),
                                      ("BURUCR", "USBR"), ("USIBWC", "IBWC"), ("NWSSRH", "NWS"), ("NOACRD", "NOAA"),
                                      ("DOIFWS", "USFWS"), ("WSCVAN", "WSC"), ("CENTRL", None), ("MINDNR", None)])
def test_map_owner_code(code, fam):
    assert laf.map_owner_code(code, CODES["ownerCodes"]) == fam


def test_parse_hads_finds_fields_by_rule():
    text = "\n".join([
        "DD000001|ABCT1|TVA|TN|MRX|36 00 00|-90 00 00|0001|60|SYNTH LAKE ABOVE DAM",
        "DD000002|DEFT1|USGS|TN|MRX|36 10 00|-90 10 00|0002|60|SYNTH RIVER",
        "DD000003|GHIT1|COE|TN|MRX|36 20 00|-90 20 00|0003|60|SYNTH POOL",
        "DD000004|JKLT1|COE|TN|MRX|36 30 00|-90 30 00|0004|60|SYNTH",
        "DD000005|JKLT1|USGS|TN|MRX|36 30 00|-90 30 00|0005|60|SYNTH (second DCP, other owner)",
    ])
    owners, info = laf.parse_hads(text, {"ABCT1", "DEFT1", "GHIT1", "JKLT1"}, VOCAB)
    assert info["state"] == "PARSED" and info["nwsliField"] == 1 and info["ownerField"] == 2
    assert owners == {"ABCT1": "TVA", "DEFT1": "USGS", "GHIT1": "USACE", "JKLT1": "UNKNOWN"}
    assert info["ambiguous"] == ["JKLT1"]


def test_parse_hads_unusable_without_an_owner_field():
    owners, info = laf.parse_hads("X1|ABCT1|zz\nX2|DEFT1|yy", {"ABCT1", "DEFT1"}, VOCAB)
    assert owners == {} and info["state"] == "CATALOG_UNUSABLE"


def test_parse_hads_owner_outside_vocabulary_kept_verbatim():
    text = "\n".join([f"D{i}|L{i:03d}T|USGS|TN" for i in range(9)] + ["D9|ZZZT1|ACME HYDRO|TN"])
    owners, info = laf.parse_hads(text, {f"L{i:03d}T" for i in range(9)} | {"ZZZT1"}, VOCAB)
    assert info["state"] == "PARSED" and owners["ZZZT1"] == "OTHER:ACME HYDRO"


def test_parse_coops_keeps_great_lakes_only():
    body = json.dumps({"stations": [{"id": "9000001", "name": "Synthetic Harbor", "lat": 42.0, "lng": -87.0, "greatlakes": True},
                                    {"id": "8000001", "name": "Tidal", "lat": 30.0, "lng": -80.0, "greatlakes": False}]}).encode()
    assert laf.parse_coops(body) == [{"id": "9000001", "name": "Synthetic Harbor", "lat": 42.0, "lon": -87.0}]


# ------------------------------------------------------------------------------------------------------------------ classification
@pytest.mark.parametrize("pe,name,cls", [
    ("HPIRZ", "X Lake above Dam", "LAKE_LEVEL"), ("HLIRG", "X Lake", "LAKE_LEVEL"), ("HFIRG", "X forebay", "LAKE_LEVEL"),
    ("HGIRG", "X River at Y", "STAGE"), ("HTIRZ", "X Dam", "TAILWATER"), ("HPIRZ", "X Dam Tailwater", "TAILWATER"),
    ("HPIRZ", "X below Dam", "TAILWATER"), ("HPIRZ", "X Dam TW", "TAILWATER"), ("HRIRZ", "X rule", "RULE_CURVE"),
    ("QRIRG", "X", "OTHER"), ("", "X", "OTHER"),
])
def test_series_class(pe, name, cls):
    assert laf.series_class(RULES, pe, name) == cls


@pytest.mark.parametrize("g,act", [
    ({"name": "X", "validTime": "2026-12-16T20:00:00Z"}, "ACTIVE"),
    ({"name": "X", "validTime": "2026-12-01T20:00:00Z"}, "STALE"),
    ({"name": "X", "validTime": "0001-01-01T00:00:00Z"}, "NO_OBSERVATION"),
    ({"name": "X", "validTime": None}, "NO_OBSERVATION"),
    ({"name": "X", "validTime": "2026-12-16T20:00:00Z", "outOfService": True}, "OUT_OF_SERVICE"),
    ({"name": "X (inactive)", "validTime": "2026-12-16T20:00:00Z"}, "INACTIVE"),
])
def test_activity(g, act):
    assert laf.activity(g, NOW) == act


def test_identity_outline_and_point():
    l = lake("Synthetic Lake|TN", "TVA", polys=SQUARE)
    assert laf.identity(l, 36.0, -90.0)["identity"] == "IN_LAKE"
    assert laf.identity(l, 36.0, -89.98)["identity"] == "ON_SHORE"          # about 0.9 km east of the outline
    assert laf.identity(l, 36.0, -89.97) is None                            # about 1.8 km east
    p = lake("Point Lake|TN", "TVA")
    assert laf.identity(p, 36.03, -90.0)["identity"] == "NEAR_POINT"         # about 3.3 km
    assert laf.identity(p, 36.06, -90.0) is None                             # about 6.7 km
    assert laf.identity(p, None, -90.0) is None


def test_name_match_ignores_generic_words():
    assert laf.name_match("Watauga Lake", "Watauga Dam Headwater")
    assert not laf.name_match("Lake of the Pines", "Big Lake at the Dam")


@pytest.mark.parametrize("origin,op,bound,expected", [
    ("TVA", "TVA", [], "NOT_INDEPENDENT"),
    ("USACE", "TVA", [], "INDEPENDENT_AGENCY"),
    ("USGS", "TVA", [], "COPY_OF_USGS"),
    ("UNKNOWN", "TVA", [], "UNCERTAIN"),
    ("USACE", "USBR", [("cwms", "primary")], "NOT_INDEPENDENT"),       # the bound primary's family
    ("USACE", "USBR", [("rise", "primary"), ("cwms", "fallback")], "NOT_INDEPENDENT"),
    ("NWS", "NONE", [], "NO_OPERATOR_FEED"),
    ("UNKNOWN", "NONE", [], "NO_OPERATOR_FEED"),
    ("NWS", "NONE", [("usgs", "primary")], "INDEPENDENT_AGENCY"),
    ("UTILITY", "OTHER", [], "UNCERTAIN"),
    ("OTHER:ACME HYDRO", "OTHER", [], "UNCERTAIN"),
    ("USACE", "OTHER", [], "INDEPENDENT_AGENCY"),
])
def test_independence(origin, op, bound, expected):
    operator = {"TVA": "TVA", "USBR": "USBR", "NONE": "none", "OTHER": "Acme Power"}[op]
    l = lake("L|TN", operator, bound=[{"provider": p, "station": "S", "series": None, "role": r} for p, r in bound])
    assert laf.independence(origin, l) == expected


def test_desk_operator_feed_and_state_gauge():
    santee = lake("Lake Marion|SC", "Santee Cooper")
    src = {"sourceId": "santee-cooper", "source": "Santee Cooper lake levels", "origin": "OWN_GAUGE"}
    assert laf.desk_independence(src, santee) == ("OPERATOR_FEED", "SRC:santee-cooper")
    usace = lake("Some Lake|OK", "USACE Tulsa")
    state = {"sourceId": "owrb", "source": "Oklahoma Water Resources Board", "origin": "OWN_GAUGE"}
    assert laf.desk_independence(state, usace) == ("INDEPENDENT_AGENCY", "SRC:owrb")
    agg = {"sourceId": "twdb-wdft", "source": "Water Data for Texas", "origin": "AGGREGATOR"}
    assert laf.desk_independence(agg, usace) == ("UNCERTAIN", "UNKNOWN")
    copy = {"sourceId": "x", "source": "X", "origin": "COPY_USGS"}
    assert laf.desk_independence(copy, usace) == ("COPY_OF_USGS", "USGS")


# ------------------------------------------------------------------------------------------------------------------ fetcher
def test_fetcher_never_contacts_rise_or_tva():
    sent = []
    f = laf.Fetcher(RULES, transport=lambda u, h: sent.append(u) or (200, b""), now=lambda: NOW, sleep=lambda s: None)
    for url in ("https://data.usbr.gov/rise/api/location", "https://www.tva.com/RestApi/observed-data-48-hours/FLH",
                "https://cwms-data.usace.army.mil/cwms-data/catalog/TIMESERIES", "https://example.org/x"):
        with pytest.raises(lgc.Refused):
            f.get(url)
    assert sent == []


def test_fetcher_refuses_before_not_before():
    f = laf.Fetcher(RULES, transport=lambda u, h: (200, b""), now=lambda: dt.datetime(2026, 12, 16, 23, 0, tzinfo=dt.timezone.utc),
                    sleep=lambda s: None)
    with pytest.raises(lgc.Refused):
        f.get(laf.NWPS_URL)


# ------------------------------------------------------------------------------------------------------------------ end to end
def world(coops_robots=403):
    poly = {"type": "Polygon", "coordinates": SQUARE[0]}
    index = {"lakes": [{"lakeId": "Synthetic Lake|TN", "geometry": True}]}
    hads = "\n".join([_hads_line(1, "ABCT1", "TENNVA"), _hads_line(2, "DEFT1", "CELRN1"), _hads_line(3, "GHIT1", "USGS01"),
                      _hads_line(4, "XYZT1", "NWSSRH")] + _filler())
    nwps = nwps_body([gauge("ABCT1", "Synthetic Lake above Dam", 36.0, -90.0),
                      gauge("DEFT1", "Synthetic Pool", 36.005, -89.995, valid="2026-11-01T00:00:00Z"),
                      gauge("GHIT1", "Synthetic Tailwater", 36.0, -89.985, pe="HTIRZ"),
                      gauge("XYZT1", "Far Away", 40.0, -100.0)])
    pages = {
        "https://storage.googleapis.com/robots.txt": (404, b""),
        "https://api.water.noaa.gov/robots.txt": (404, b""),
        "https://hads.ncep.noaa.gov/robots.txt": (404, b""),
        "https://api.tidesandcurrents.noaa.gov/robots.txt": (coops_robots, b"" if coops_robots != 200 else b"User-agent: *\nAllow: /\n"),
        f"{laf.REGISTRY}/registry/lakes.v1.json": (200, json.dumps(index).encode()),
        f"{laf.REGISTRY}/lakes/Synthetic_Lake_TN/geometry.v1.analysis.geojson.gz": (200, gzip.compress(json.dumps(poly).encode())),
        laf.NWPS_URL: (200, nwps),
        laf.HADS_URL: (200, hads.encode()),
        laf.COOPS_URL: (200, json.dumps({"stations": [{"id": "9000001", "name": "Synthetic Harbor", "lat": 45.0, "lng": -87.0,
                                                        "greatlakes": True}]}).encode()),
    }
    sent = []

    def transport(url, headers):
        sent.append(url)
        assert headers["User-Agent"] == RULES["fetch"]["userAgent"]
        return pages.get(url, (404, b""))
    lakes = [lake("Synthetic Lake|TN", "TVA", bound=[{"provider": "tva", "station": "SYN", "series": None, "role": "primary"}],
                  status="REVIEWED"),
             lake("Dry Lake|NV", "none (terminal lake)", lat=39.0, lon=-118.0),
             lake("Res|WY", "USBR (Synthetic Dam)", lat=42.0, lon=-106.0),
             lake("Lake Michigan|WI", "NOAA / USACE Detroit", lat=45.01, lon=-87.0),
             lake("Lake Travis|TX", "LCRA", lat=30.4, lon=-97.9)]
    desk = [{"_file": "D.json", "sourceId": "lcra-hydromet", "source": "LCRA Hydromet", "kind": "RIVER_AUTHORITY",
             "lakes": ["Lake Travis|TX", "Not A Lake|ZZ"], "publishesLevel": "yes", "endpoint": "https://example.org/lcra",
             "login": "none", "robots": "ALLOWS", "terms": "SILENT", "origin": "OWN_GAUGE", "stationIds": {"Lake Travis|TX": "MAN"},
             "verdict": "HOLD", "why": "terms silent", "checkedAt": "2026-12-16T23:00:00Z"}]
    return lakes, desk, transport, sent


def test_run_end_to_end_metadata_only():
    lakes, desk, transport, sent = world()
    f = laf.Fetcher(RULES, transport=transport, now=lambda: NOW, sleep=lambda s: None)
    res = laf.run(RULES, DIGEST, f, lakes, desk, NOW)
    rows = res["rows"]
    table = laf.table_bytes(rows)
    assert str(SECRET_VALUE).encode() not in table                       # no level value anywhere in the table
    assert {r["lakeId"] for r in rows} == {l["lakeId"] for l in lakes}    # every lake appears
    syn = {r["stationId"]: r for r in rows if r["lakeId"] == "Synthetic Lake|TN" and r["provider"] == "nwps"}
    assert set(syn) == {"ABCT1", "DEFT1", "GHIT1"}
    assert syn["ABCT1"]["identity"] == "IN_LAKE" and syn["ABCT1"]["seriesClass"] == "LAKE_LEVEL"
    assert syn["ABCT1"]["origin"] == "TVA" and syn["ABCT1"]["independence"] == "NOT_INDEPENDENT"
    assert syn["DEFT1"]["origin"] == "USACE" and syn["DEFT1"]["independence"] == "INDEPENDENT_AGENCY"
    assert syn["DEFT1"]["activity"] == "STALE"
    assert syn["GHIT1"]["seriesClass"] == "TAILWATER" and syn["GHIT1"]["independence"] == "COPY_OF_USGS"
    tva = [r for r in rows if r["lakeId"] == "Synthetic Lake|TN" and r["family"] == "TVA"]
    assert len(tva) == 1 and tva[0]["access"] == "NEVER_CONTACTED" and tva[0]["stationId"] == "SYN"
    rise = [r for r in rows if r["lakeId"] == "Res|WY"]
    assert any(r["family"] == "USBR" and r["access"] == "PROVIDER_DISABLED" for r in rise)
    dry = [r for r in rows if r["lakeId"] == "Dry Lake|NV"]
    assert [r["access"] for r in dry] == ["NONE_FOUND"]
    gl = [r for r in rows if r["lakeId"] == "Lake Michigan|WI"]
    assert any(r["family"] == "NOAA_COOPS" and r["access"] == "PROVIDER_DISABLED" for r in gl)   # robots.txt 403 = disallow all
    trav = [r for r in rows if r["lakeId"] == "Lake Travis|TX"]
    assert len(trav) == 1 and trav[0]["access"] == "HOLD" and trav[0]["independence"] == "OPERATOR_FEED"
    assert res["unmatchedDeskLakes"] == [{"file": "D.json", "sourceId": "lcra-hydromet", "lakeId": "Not A Lake|ZZ"}]
    assert not any("usbr.gov" in u or "tva.com" in u or laf.COOPS_URL == u for u in sent)
    assert laf.table_bytes(rows) == table                                 # deterministic


def test_run_coops_read_when_robots_allow():
    lakes, desk, transport, sent = world(coops_robots=200)
    f = laf.Fetcher(RULES, transport=transport, now=lambda: NOW, sleep=lambda s: None)
    rows = laf.run(RULES, DIGEST, f, lakes, desk, NOW)["rows"]
    gl = [r for r in rows if r["lakeId"] == "Lake Michigan|WI" and r["family"] == "NOAA_COOPS"]
    assert len(gl) == 1 and gl[0]["stationId"] == "9000001" and gl[0]["independence"] == "OPERATOR_FEED"
    assert gl[0]["identity"] == "NEAR_POINT"


def test_catalog_failure_marks_family_incomplete():
    lakes, desk, transport, sent = world()

    def failing(url, headers):
        return (503, b"") if url == laf.NWPS_URL else transport(url, headers)
    f = laf.Fetcher(RULES, transport=failing, now=lambda: NOW, sleep=lambda s: None)
    res = laf.run(RULES, DIGEST, f, lakes, desk, NOW)
    assert res["families"]["NWPS"]["access"] == "CATALOG_FAILED"
    nwps = [r for r in res["rows"] if r["provider"] == "nwps"]
    assert len(nwps) == len(lakes) and all(r["note"] == "family incomplete" for r in nwps)
