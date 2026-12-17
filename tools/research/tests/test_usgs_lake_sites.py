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


@pytest.mark.parametrize("status", [401, 403, 429])
def test_robots_refusal_or_rate_limit_disallows(status):
    # review of #327, finding 6: as the census tool (#329)
    assert U.robots_check(transport=lambda u: (status, b""))["allowsSiteService"] is False


def test_robots_matcher_is_the_census_one():
    # product-token agent match, BOM, percent-encoding and the query string (review of #327, finding 6)
    assert not U.robots_allows("\ufeffUser-agent: SectorLakeResearch\nDisallow: /nwis/\n", "/nwis/site/")
    assert U.robots_allows("User-agent: SectorLakeResearchX\nDisallow: /\n", "/nwis/site/")
    assert not U.robots_allows("User-agent: *\nDisallow: /nwis/site/?*stateCd\n", U.state_url("AL"))
    assert not U.robots_allows("User-agent: *\nDisallow: /nwis/%73ite/\n", "/nwis/site/")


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


COPY = [{"provider": "cwms", "station": "XXX", "series": "Testlake.Elev.Inst.15Minutes.0.Raw-USGS", "role": "primary"}]


def test_copy_label_is_an_inference_on_the_lake_gauge_only():
    # review of #327, finding 2: a CWMS version label is an inference, never 'independent', and it is decided per site
    r = rows_for(lake(bound=COPY), rdb({}))
    assert r[0]["operator_independence"] == "unclear" and r[0]["independence_reason"].startswith("INFERENCE, not evidence")
    assert r[0]["app_binding_relation"] == "BINDING_IS_LABELLED_USGS_COPY"
    # a river gauge at the dam (Lanier 02334401) and a sample-only site (West Point 1970s) cannot be the copied gauge
    river = rows_for(lake(bound=COPY), rdb({"name": "BIG RIVER TEST DAM NR TESTTOWN, ZZ", "tp": "ST", "p": "00065", "lat": "35.0105"}))
    assert not river[0]["independence_reason"].startswith("INFERENCE")
    sample = rows_for(lake(bound=COPY), rdb({"dt": "qw"}))
    assert not sample[0]["independence_reason"].startswith("INFERENCE")


def test_copy_inference_is_the_same_on_every_lake_row_of_a_site():
    # Kerr 02079490 was 'independent' under NC and 'unclear' under VA: one site, one answer
    a, b = lake("Testlake|ZZ", "Testlake", bound=COPY), lake("Testlake|YY", "Testlake")
    sites = U.parse_catalog(rdb({}))
    rows = U.build([a, b], sites, {k: "x" for k in sites}, RULES, U.STATES, "")
    assert len({r["independence_reason"] for r in rows}) == 1 and rows[0]["independence_reason"].startswith("INFERENCE")
    assert all(r["operator_independence"] != "independent" for r in rows)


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
    a, b = U.write_csv(rows, tmp_path / "a.csv.gz"), U.write_csv(rows, tmp_path / "b.csv.gz")
    assert a == b and len(a[0]) == 64 and (tmp_path / "a.csv.gz").read_bytes() == (tmp_path / "b.csv.gz").read_bytes()
    import gzip
    import hashlib
    assert hashlib.sha256(gzip.decompress((tmp_path / "a.csv.gz").read_bytes())).hexdigest() == a[0]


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


# --------------------------------------------------------------------------------------------------------- review of #327 (2026-12-17)
SHORE = "35.0105"   # about 55 m north of the synthetic outline's top edge


def rel(name, tp="ST", lat="35.005", lk=None, **kw):
    r = rows_for(lk or lake(), rdb(dict({"name": name, "tp": tp, "lat": lat, "p": "00065"}, **kw)))
    return [x["relation"] for x in r if x.get("usgs_site_no")] or ["NONE_FOUND"]


def test_lake_at_outlet_is_on_lake_but_outlet_stream_is_not():
    # Mullett 04129950, Priest 12393000, Bomoseen 04279490
    assert rel("TESTLAKE LAKE AT OUTLET NEAR TESTTOWN, ZZ", tp="LK", lat=SHORE) == ["ON_LAKE"]
    assert rel("TESTLAKE LAKE AT OUTLET, NEAR TESTTOWN, ZZ", tp="LK", lat=SHORE) == ["ON_LAKE"]
    assert rel("TESTLAKE LAKE OUTLET NEAR TESTTOWN, ZZ", tp="ST", lat=SHORE) == ["NOT_ON_LAKE"]


def test_stilling_basin_is_tailwater():
    assert rel("RRD STILLING BASIN NR TESTTOWN, ZZ", lat=SHORE) == ["NOT_ON_LAKE"]


def test_inlet_named_with_the_lake_word_is_inflow():
    # Big Green Lake 04073468: the earlier inlet test passed only because its name lacked LAKE
    assert rel("TESTLAKE LAKE INLET AT CT HIGHWAY A NR TESTTOWN, ZZ", lat=SHORE) == ["NOT_ON_LAKE"]


def test_lake_type_site_named_as_inlet_needs_review_unless_the_bracket_names_the_lake():
    assert rel("GGB RIGHT INFLOW AT BRIDGE (GI-R)", tp="LK") == ["ON_LAKE_REVIEW"]
    # NWIS brackets name the water body measured (Keuka 04232450, Cayuga 04233500)
    assert rel("TESTLAKE INLET (TESTLAKE LAKE) AT TESTTOWN ZZ", tp="LK") == ["ON_LAKE"]


def test_what_the_station_measures_is_the_last_water_word():
    assert U.head_noun("RED LAKE RIVER") == "river" and U.head_noun("LAKE CREEK") == "creek"
    assert U.head_noun("ISLAND CREEK RESERVOIR") == "reservoir" and U.head_noun("CHATTAHOOCHEE RIVER BUFORD DAM") == "river"
    assert rel("RED LAKE RIVER NEAR TESTLAKE, ZZ") == ["ON_LAKE_REVIEW"]                 # Red Lake 05074500
    assert rel("LAKE CREEK NEAR TESTLAKE LAKE, ZZ", lat=SHORE) == ["NOT_ON_LAKE"]         # Diamond Lake 14312500


def test_stream_sites_without_a_listed_river_word():
    assert rel("RIO GRANDE AT ARROYO MONTOSO, ZZ") == ["ON_LAKE_REVIEW"]                  # Cochiti
    assert rel("BIRCH SPRING DRAW AT BOUNDARY NR TESTTOWN, ZZ", lat=SHORE) == ["NOT_ON_LAKE"]   # Flaming Gorge
    assert rel("BIG MUDDY SUBIMPOUNDMENT NEAR TESTTOWN, ZZ") == ["ON_LAKE_REVIEW"]        # Rend 05595765


def test_river_gauge_at_the_dam_is_review_not_on_lake():
    # Lanier 02334401 CHATTAHOOCHEE RIVER BUFORD DAM: 'dam' is where it is, not what it measures
    assert rel("TESTRIVER RIVER TEST DAM NR TESTTOWN, ZZ", lat=SHORE) == ["ON_LAKE_REVIEW"]


def test_reservoir_named_for_a_creek_is_another_lake():
    # Kerr Reservoir (Buggs Island) and ISLAND CREEK RESERVOIR AT DAM (02079241)
    lk = lake(name="Testlake Reservoir (Buggs Island)")
    assert rel("ISLAND CREEK RESERVOIR AT DAM NEAR TESTTOWN, ZZ", tp="LK", lk=lk, p="62614") == ["ON_LAKE_REVIEW"]


def test_lake_named_site_with_rounded_coordinates_is_found_for_review():
    # Houghton 442400084472801: published 3.8 km from its outline
    r = rows_for(lake(), rdb({"name": "TESTLAKE LAKE NR TESTLAKE HEIGHTS, ZZ", "tp": "LK", "lat": "35.044", "p": "00065"}))
    assert r[0]["relation"] == "ON_LAKE_REVIEW" and r[0]["identity_strength"] == "WEAK"
    # the lake word only in the locator (the town) is not enough that far out
    assert rel("UNNAMED IMPOUNDMENT NR TESTLAKE, ZZ", tp="LK", lat="35.044") == ["NONE_FOUND"]
    assert rel("TESTLAKE LAKE NR TESTTOWN, ZZ", tp="LK", lat="35.06") == ["NONE_FOUND"]


def test_apostrophes_do_not_split_names():
    assert rel("BAYOU DTESTLAKE LAKE AT DAM, ZZ", tp="LK", lk=lake(name="Lake D'Testlake"), p="62615") == ["ON_LAKE"]


def test_series_status_active_or_ended():
    assert rows_for(lake(), rdb({}))[0]["series_status"] == "ACTIVE"
    assert rows_for(lake(), rdb({"e": "2016-07-19"}))[0]["series_status"] == "ENDED"


def test_point_only_none_found_says_so():
    lk = lake()
    lk.pop("_polys"), lk.pop("_bbox")
    r = rows_for(lk, rdb({"lat": "36.5"}))
    assert r[0]["relation"] == "NONE_FOUND" and "POINT-ONLY SEARCH" in r[0]["searched"]


def test_bound_site_check_lists_bound_sites_not_on_lake():
    bound = [{"provider": "usgs", "station": "00000001", "series": "62615", "role": "primary"},
             {"provider": "usgs", "station": "00000009:62615", "series": "62615", "role": "history"}]
    lk = lake(bound=bound)
    sites = U.parse_catalog(rdb({"name": "TESTLAKE LAKE AT OUTLET, ZZ", "lat": SHORE}))
    rows = U.build([lk], sites, {k: "x" for k in sites}, RULES, U.STATES, "")
    assert U.bound_site_check([lk], rows, sites) == [
        {"lake_id": "Testlake|ZZ", "usgs_site_no": "00000009", "roles": "history", "relation": "NOT_IN_CATALOG",
         "why": "no level-parameter series for this site in the NWIS catalog"}]
    far = U.parse_catalog(rdb({"lat": "36.5"}))
    rows = U.build([lk], far, {k: "x" for k in far}, RULES, U.STATES, "")
    assert [b["relation"] for b in U.bound_site_check([lk], rows, far)] == ["NOT_MATCHED", "NOT_IN_CATALOG"]


def test_scope_counts_fifty_states_and_dc():
    r = rows_for(lake(), rdb({"lat": "36.5"}))
    assert "50 states + DC queried" in r[0]["searched"]


def test_far_name_search_is_for_lake_type_sites_only():
    # review of v2: Hebgen 06037600 'Madison R ab Hebgen Lake', Eleven Mile 06695000 'S PLATTE RIV AB 11-MILE CANYON RES'
    assert U.subject("MADISON R AB HEBGEN LAKE NR WEST YELLOWSTONE MT") == "MADISON R"
    assert rel("OTHER R AB TESTLAKE LAKE NR TESTTOWN, ZZ", lat="35.025") == ["NOT_ON_LAKE"]
    assert rel("TESTLAKE LAKE NR TESTTOWN, ZZ", tp="ST", lat="35.044") == ["NONE_FOUND"]


def test_re_regulation_lake_is_another_lake():
    # Carters 02382400 'CARTERS RE-REGULATION LAKE'
    assert rel("TESTLAKE RE-REGULATION LAKE NEAR TESTTOWN, ZZ", tp="LK", p="62614") == ["ON_LAKE_REVIEW"]
    assert rel("TESTLAKE RE-REGULATION LAKE NEAR TESTTOWN, ZZ", tp="LK", p="62614", lat="35.044") == ["NONE_FOUND"]


def test_creek_arm_sample_site_in_the_lake_is_not_another_lake():
    # Pomona 383935095343003 '110 MILE C IN POMONA RES': the creek is not part of a reservoir name here
    r = rows_for(lake(), rdb({"name": "110 MILE C IN TESTLAKE RES, ZZ", "dt": "qw", "p": "00065"}))
    assert "not this one" not in r[0]["identity_check"]


def test_gzip_bytes_do_not_depend_on_the_platform(tmp_path):
    U.write_csv(rows_for(lake(), rdb({})), tmp_path / "a.csv.gz")
    head = (tmp_path / "a.csv.gz").read_bytes()[:10]
    assert head[:4] == b"\x1f\x8b\x08\x00" and head[4:8] == b"\0\0\0\0" and head[9] == 255


def test_tributary_mentioning_the_lake_is_not_identified_by_name_off_the_outline():
    # Lake Oahe 06361045 'UNNAMED TRIB SWIFT BIRD BAY LAKE OAHE', Scituate 01115120, Tahoe 10336790 'TROUT C A SOUTH LAKE TAHOE'
    assert rel("UNNAMED TRIB SWIFT BAY TESTLAKE LAKE NR TESTTOWN", lat="35.018") == ["NOT_ON_LAKE"]
    # a creek word that is part of the lake's own name does not count
    lk = lake(name="Testcreek Creek Lake")
    assert rel("TESTCREEK CREEK LAKE NR TESTTOWN, ZZ", tp="LK", lat="35.018", lk=lk) == ["ON_LAKE_REVIEW"]
    # a lake-type site named for the river at the dam stays a review (Dannelly 02427505 'ALABAMA RIVER AT MILLERS FERRY DAM')
    assert rel("TESTRIVER RIVER AT TESTLAKE DAM, ZZ", tp="LK", lat="35.018", p="62614") == ["ON_LAKE_REVIEW"]
