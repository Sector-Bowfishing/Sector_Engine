"""USGS lake-level site inventory, offline. Every station, site number, lake and coordinate here is synthetic."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import lake_gauge_census as LGC  # noqa: E402
import usgs_lake_sites as U  # noqa: E402

RULES, _ = LGC.load_rules()
HEAD = ("agency_cd\tsite_no\tstation_nm\tsite_tp_cd\tdec_lat_va\tdec_long_va\tcoord_acy_cd\tdec_coord_datum_cd\talt_va\talt_acy_va\t"
        "alt_datum_cd\thuc_cd\tdata_type_cd\tparm_cd\tstat_cd\tts_id\tloc_web_ds\tmedium_grp_cd\tparm_grp_cd\tsrs_id\taccess_cd\t"
        "begin_date\tend_date\tcount_nu")


def rdb(*rows):
    lines = ["# synthetic", HEAD, "5s\t" * 23 + "5s"]
    for r in rows:
        d = dict(agency="USGS", site="00000001", name="TESTLAKE LAKE AT TESTDAM, ZZ", tp="LK", lat="35.005", lon="-90.005",
                 alt="0", acy="0.01", ad="NAVD88", dt="uv", p="62615", stat="", ds="", b="2001-01-01", e="2026-12-15")
        d.update(r)
        lines.append("\t".join([d["agency"], d["site"], d["name"], d["tp"], d["lat"], d["lon"], "S", "NAD83", d["alt"], d["acy"],
                                d["ad"], "00000000", d["dt"], d["p"], d["stat"], "1", d["ds"], "wat", "", "0", "0", d["b"], d["e"],
                                "10"]))
    return "\n".join(lines) + "\n"


def lake(lid="Testlake|ZZ", name="Testlake", bound=None):
    # a 0.02 x 0.02 degree square lake centred on 35.0, -90.0
    poly = [[[[-90.01, 34.99], [-89.99, 34.99], [-89.99, 35.01], [-90.01, 35.01], [-90.01, 34.99]]]]
    return {"lakeId": lid, "name": name, "state": "ZZ", "lat": 35.0, "lon": -90.0, "bound": bound or [], "_polys": poly,
            "_bbox": LGC.bbox_of(poly)}


def rows_for(lk, text):
    sites = U.parse_catalog(text)
    return U.build([lk], sites, {k: "x" for k in sites}, RULES, U.STATES, "robots test")


# --------------------------------------------------------------------------------------------------------- fetcher safety
@pytest.mark.parametrize("url", [
    "https://waterservices.usgs.gov/nwis/iv/?sites=00000001&format=json",
    "https://waterservices.usgs.gov/nwis/dv/?sites=00000001",
    "https://api.waterdata.usgs.gov/ogcapi/v0/collections/monitoring-locations/items",
    "https://waterservices.usgs.gov/nwis/site/?format=rdb&sites=00000001",   # no catalog/inventory output: refused
    "http://waterservices.usgs.gov/nwis/site/?seriesCatalogOutput=true",
])
def test_fetcher_refuses_anything_but_the_site_catalog(url):
    with pytest.raises(U.Refused):
        U.Fetcher(transport=lambda u: (200, b"")).get(url)


def test_fetcher_accepts_state_catalog_and_treats_no_sites_404_as_empty():
    calls = []
    f = U.Fetcher(transport=lambda u: (calls.append(u), (404, b"No sites found matching all criteria"))[1], sleep=lambda s: None)
    st, body = f.get(U.state_url("ZZ"))
    assert st == 404 and len(calls) == 1 and "seriesCatalogOutput=true" in calls[0] and "siteStatus=all" in calls[0]


def test_fetcher_retries_429_then_stops():
    f = U.Fetcher(transport=lambda u: (429, b"slow down"), sleep=lambda s: None)
    st, _ = f.get(U.state_url("ZZ"))
    assert st == 429 and len(f.log) == U.MAX_ATTEMPTS


def test_fetcher_never_follows_redirects():
    with pytest.raises(U.Refused):
        U.Fetcher(transport=lambda u: (302, b""), sleep=lambda s: None).get(U.state_url("ZZ"))


# --------------------------------------------------------------------------------------------------------- robots (RFC 9309)
def test_robots_wildcards_are_honoured():
    txt = "User-agent: *\nDisallow: /ogcapi/*/collections/*/items*\nAllow: /samples-data/docs*\n"
    assert not U.robots_allows(txt, "/ogcapi/v0/collections/time-series-metadata/items")
    assert U.robots_allows(txt, "/ogcapi/v0/collections")
    assert U.robots_allows(txt, "/nwis/site/")
    assert not U.robots_allows("User-agent: *\nDisallow: /nwis/\n", "/nwis/site/")
    assert U.robots_allows("User-agent: *\nDisallow: /nwis/\nAllow: /nwis/site/\n", "/nwis/site/")


def test_robots_404_allows_and_5xx_refuses():
    assert U.robots_check(transport=lambda u: (404, b"not found"))["allowsSiteService"] is True
    assert U.robots_check(transport=lambda u: (503, b""))["allowsSiteService"] is False


# --------------------------------------------------------------------------------------------------------- parsing and datum
def test_parse_catalog_keeps_level_params_only_and_no_values():
    s = U.parse_catalog(rdb({}, {"p": "00010"}, {"dt": "dv", "p": "62615"}))
    assert list(s) == ["00000001"]
    assert {(x["param"], x["dataType"]) for x in s["00000001"]["series"]} == {("62615", "uv"), ("62615", "dv")}
    assert all(set(x) == {"param", "dataType", "stat", "begin", "end", "locWebDs"} for x in s["00000001"]["series"])


def test_datum_text():
    site = {"altFt": 512.3, "altDatum": "NGVD29", "altAccuracyFt": 0.1}
    assert U.datum_text(site, "62614").startswith("NGVD29")
    assert U.datum_text(site, "00065") == "local gage datum = 512.3 ft above NGVD29, +/-0.1 ft"
    assert "reads as NAVD88" in U.datum_text({"altFt": 0.0, "altDatum": "NAVD88", "altAccuracyFt": None}, "00062")
    assert "not published" in U.datum_text({"altFt": None, "altDatum": None}, "00065")


def test_cadence():
    s = U.parse_catalog(rdb({}, {"dt": "dv"}, {"site": "00000002", "dt": "dv"}, {"site": "00000003", "dt": "pk"}))
    assert U.series_rows(s["00000001"])[0]["cadence"] == "SUB_DAILY"
    assert U.series_rows(s["00000002"])[0]["cadence"] == "DAILY"
    assert U.series_rows(s["00000003"])[0]["cadence"] == "OTHER"


# --------------------------------------------------------------------------------------------------------- identity
def test_pool_gauge_inside_outline_is_on_lake():
    r = rows_for(lake(), rdb({}))
    assert [x["relation"] for x in r] == ["ON_LAKE"]
    assert r[0]["identity_strength"] == "STRONG" and "inside the lake outline" in r[0]["identity_check"]
    assert r[0]["series_id"] == "USGS-00000001:62615" and r[0]["value_kind"] == "ELEVATION"


def test_tailwater_below_dam_outside_is_not_on_lake_and_lake_is_none_found():
    r = rows_for(lake(), rdb({"name": "TESTLAKE TAILWATER BELOW TESTDAM, ZZ", "tp": "ST", "lat": "34.9885", "p": "00065"}))
    assert [x["relation"] for x in r] == ["NONE_FOUND", "NOT_ON_LAKE"]


def test_upstream_tailwater_inside_outline_needs_review():
    r = rows_for(lake(), rdb({"name": "OTHER RIVER BELOW UPPER DAM, ZZ", "tp": "ST", "p": "00065"}))
    assert r[0]["relation"] == "ON_LAKE_REVIEW" and "upstream dam" in r[0]["identity_check"]


def test_far_site_is_ignored():
    r = rows_for(lake(), rdb({"lat": "36.5"}))
    assert [x["relation"] for x in r] == ["NONE_FOUND"]


def test_point_only_lake_needs_name_and_review():
    lk = lake()
    lk.pop("_polys"), lk.pop("_bbox")
    r = rows_for(lk, rdb({"lat": "35.01"}))
    assert r[0]["relation"] == "ON_LAKE_REVIEW" and r[0]["identity_strength"] == "WEAK"


# --------------------------------------------------------------------------------------------------------- independence
def test_operator_agency_record_is_not_independent():
    lk = lake(bound=[{"provider": "cwms", "station": "XXX", "series": "Testlake.Elev.Inst.1Hour.0.Raw-XXX", "role": "primary"}])
    r = rows_for(lk, rdb({"agency": "USCE"}))
    assert r[0]["operator_independence"] == "not independent" and "USACE" in r[0]["independence_reason"]


def test_usgs_record_where_operator_series_is_a_labelled_usgs_copy_is_independent():
    lk = lake(bound=[{"provider": "cwms", "station": "XXX", "series": "Testlake.Elev.Inst.15Minutes.0.Raw-USGS", "role": "primary"}])
    r = rows_for(lk, rdb({}))
    assert r[0]["operator_independence"] == "independent" and r[0]["app_binding_relation"] == "BINDING_IS_LABELLED_USGS_COPY"


def test_plain_usgs_record_is_unclear_with_reason():
    r = rows_for(lake(), rdb({}))
    assert r[0]["operator_independence"] == "unclear" and "403" in r[0]["independence_reason"]


def test_operator_words_in_station_name_are_unclear():
    r = rows_for(lake(), rdb({"name": "TESTLAKE LAKE AT TESTDAM (DATA PROVIDED BY TESTCO POWER), ZZ"}))
    assert r[0]["operator_independence"] == "unclear" and "power" in r[0]["independence_reason"]


def test_same_site_as_binding_is_reported():
    lk = lake(bound=[{"provider": "usgs", "station": "00000001", "series": "62615", "role": "primary"}])
    assert rows_for(lk, rdb({}))[0]["app_binding_relation"] == "SAME_SITE_AS_BINDING:primary"


def test_csv_is_deterministic(tmp_path):
    rows = rows_for(lake(), rdb({}))
    a, b = U.write_csv(rows, tmp_path / "a.csv"), U.write_csv(rows, tmp_path / "b.csv")
    assert a == b and len(a) == 64


# --------------------------------------------------------------------------------------------------------- quality rules
def test_wells_springs_and_facilities_are_not_lake_gauges():
    for tp in ("GW", "SP", "FA-WDS", "FA-OF", "AT", "LA-SR"):
        assert [x["relation"] for x in rows_for(lake(), rdb({"tp": tp}))] == ["NONE_FOUND"], tp


def test_sample_only_series_is_graded_field_or_sample_only():
    r = rows_for(lake(), rdb({"dt": "qw"}))
    assert r[0]["relation"] == "ON_LAKE" and r[0]["cadence"] == "OTHER" and r[0]["record_grade"] == "FIELD_OR_SAMPLE_ONLY"
    assert rows_for(lake(), rdb({}))[0]["record_grade"] == "GAUGE"


def test_dam_gauge_shared_by_chained_lakes_stays_with_the_named_lake():
    upper, lower = lake("Upperlake|ZZ", "Upperlake"), lake("Lowerlake|ZZ", "Lowerlake")
    # move the lower lake so the gauge sits 100 m outside both outlines' shared edge region
    sites = U.parse_catalog(rdb({"name": "UPPERLAKE AT TESTDAM, ZZ", "lat": "35.0105"}))
    lower["_polys"] = [[[[-90.01, 35.011], [-89.99, 35.011], [-89.99, 35.03], [-90.01, 35.03], [-90.01, 35.011]]]]
    lower["_bbox"] = LGC.bbox_of(lower["_polys"])
    rows = U.build([upper, lower], sites, {k: "x" for k in sites}, RULES, U.STATES, "")
    rel = {r["lake_id"]: r["relation"] for r in rows if r.get("usgs_site_no")}
    assert rel == {"Upperlake|ZZ": "ON_LAKE", "Lowerlake|ZZ": "ON_LAKE_REVIEW"}


def test_same_lake_listed_twice_keeps_both():
    a, b = lake("Testlake|ZZ", "Testlake"), lake("Testlake|YY", "Testlake")
    sites = U.parse_catalog(rdb({}))
    rows = U.build([a, b], sites, {k: "x" for k in sites}, RULES, U.STATES, "")
    assert [r["relation"] for r in rows] == ["ON_LAKE", "ON_LAKE"]


def test_shoreline_tributary_is_inflow_and_shoreline_river_needs_review():
    # 35.0105 is about 55 m north of the synthetic outline's top edge (35.01)
    trib = rows_for(lake(), rdb({"name": "GATES BROOK NEAR TESTTOWN, ZZ", "tp": "ST", "lat": "35.0105", "p": "00065"}))
    assert [x["relation"] for x in trib] == ["NONE_FOUND", "NOT_ON_LAKE"]
    assert trib[1]["operator_independence"] == "not assessed (not on lake)"
    river = rows_for(lake(), rdb({"name": "BIG RV AT TESTTOWN, ZZ", "tp": "ST", "lat": "35.0105", "p": "00065"}))
    assert river[0]["relation"] == "ON_LAKE_REVIEW"


def test_river_abbreviation_inside_outline_needs_review():
    r = rows_for(lake(), rdb({"name": "SABINE RV AT TESTTOWN, ZZ", "tp": "ST", "p": "00065"}))
    assert r[0]["relation"] == "ON_LAKE_REVIEW"


def test_river_sharing_the_lake_name_is_review_not_on_lake():
    r = rows_for(lake(), rdb({"name": "TESTLAKE RIVER AT TESTTOWN, ZZ", "tp": "ST", "p": "00065"}))
    assert r[0]["relation"] == "ON_LAKE_REVIEW"


def test_cues_ignore_the_town_name():
    assert U.subject("HILL CREEK NR MOUTH NEAR GREEN LAKE, WI") == "HILL CREEK"
    r = rows_for(lake(), rdb({"name": "HILL CREEK NR MOUTH NEAR TESTLAKE LAKE, ZZ", "tp": "ST", "lat": "35.0105", "p": "00065"}))
    assert [x["relation"] for x in r] == ["NONE_FOUND", "NOT_ON_LAKE"]


def test_inlet_at_shoreline_is_inflow():
    r = rows_for(lake(), rdb({"name": "TESTLAKE SW INLET @ CT HWY K, ZZ", "tp": "ST", "lat": "35.0105", "p": "00065"}))
    assert [x["relation"] for x in r] == ["NONE_FOUND", "NOT_ON_LAKE"]


def test_station_naming_another_lake_is_review():
    r = rows_for(lake(), rdb({"name": "OTHERNAME LK NR TESTTOWN, ZZ"}))
    assert r[0]["relation"] == "ON_LAKE_REVIEW" and "neighbouring lake" in r[0]["identity_check"]
