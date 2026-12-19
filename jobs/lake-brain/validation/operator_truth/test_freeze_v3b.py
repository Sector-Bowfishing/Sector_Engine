"""Offline tests of the v3b freeze script: section 4 rule by rule on a synthetic census, and its ceilings against v3b_reachability.py."""
import copy
import datetime as dt
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import freeze_v3b as F  # noqa: E402

L, S, V = F.LGC, F.CBS, F.V3B
RULES, DIGEST = S.load_rules_file(F.CENSUS_RULES)
AT = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
READ = "2026-12-18T15:00:00+00:00"
VALUE = {"provider": "cwms", "station": "LRX", "series": "Test-Lake.Elev.Inst.1Hour.0.OBS", "role": "primary", "offsetFt": 0.0}
HOME = (40.0, -100.0)


def north(m):
    return (HOME[0] + m / 111_195.0, HOME[1])


def cand(provider="usgs", at=5000, **kw):
    lat, lon = north(at)
    c = {"provider": provider, "agency": "USGS", "station": "09999999", "series": "62615", "name": "TEST LAKE NEAR X", "lat": lat, "lon": lon,
         "position": {"basis": "OUTLINE", "inside": True, "distanceToOutlineM": 0, "distanceToPointM": at}, "class": "POOL", "liveByS4": True,
         "fetchedAt": READ, "datum": "NAVD88", "origin": "USGS", "ivAvailable": True, "begin": "2001-01-01", "cadenceMin": None}
    if provider == "cwms":
        c.update(agency="USACE", station="LRX", series="Other.Elev.Inst.1Hour.0.OBS", location="Other", origin="USACE_UNLABELLED", aliases=[])
        c.pop("ivAvailable")
    c.update(kw)
    if provider == "cwms":
        c["location"] = L.cwms_parts(c["series"])["location"]
    return c


def lake(lid="Test Lake|KS", bound=(), **kw):
    return dict({"lakeId": lid, "name": lid.split("|")[0], "state": lid.split("|")[1], "lat": HOME[0], "lon": HOME[1], "reviewed": True,
                 "bound": [dict(VALUE), *bound], "contractDatum": None, "corroboratedBy": None, "secondSource": None}, **kw)


def census(rows, not_done=()):
    return {"lakes": {k: {"lakeId": k, "candidates": v, "discoveryIncomplete": ["PROVIDER_DISABLED:rise"]} for k, v in rows.items()},
            "notDone": list(not_done), "missing": [f"Gone|{s}" for s in not_done], "combined": "y", "sha256": "x"}


def meta(**gauges):
    g = {"cwms|LRX|Test-Lake": {"lat": HOME[0], "lon": HOME[1], "datum": "NAVD88", "state": "KS"}}
    g.update({k.replace("__", "|"): v for k, v in gauges.items()})
    return {"gauges": g, "stations": {}, "unlocated": []}


OWNED = {("cwms", "LRX", VALUE["series"])}


def judge(t, c, m=None, others=(), rows=None, not_done=(), **kw):
    kw.setdefault("evidence", OWNED)
    j = F.Judge(RULES, {"lakes": [t, *others]}, census(dict({t["lakeId"]: [c]}, **(rows or {})), not_done), m or meta(), AT, **kw)
    return j.blocks(t, c)[0]


def fb(provider, station, series, **kw):
    return dict({"provider": provider, "station": station, "series": series, "role": "fallback", "offsetFt": 0.0}, **kw)


# ------------------------------------------------------------------------------------------------------------- rules 4.1 to 4.5
def test_a_clean_candidate_passes_only_when_the_value_series_owner_is_shown():
    assert judge(lake(), cand()) == []
    assert judge(lake(), cand(), evidence=set()) == ["INDEPENDENCE_UNCERTAIN"]
    assert judge(lake(), cand(), evidence={("cwms", "OTHER", VALUE["series"])}) == ["INDEPENDENCE_UNCERTAIN"]   # another office's series


def test_independence_is_judged_against_the_value_series_only_and_by_distance():
    far = {"lat": north(5200)[0], "lon": HOME[1], "datum": None, "state": "KS"}
    history = fb("usgs", "01", "62615", role="history")
    assert judge(lake(bound=[history]), cand(), meta(usgs__01=far)) == []                     # a bound USGS history series does not count (4.1)
    two = OWNED | {("cwms", "LRX", "Other.Elev.Inst.1Hour.0.OBS")}
    assert judge(lake(), cand("cwms"), evidence=two) == []                                    # same agency, 5 km
    assert judge(lake(), cand("cwms"), evidence=OWNED) == ["INDEPENDENCE_UNCERTAIN"]
    assert judge(lake(), cand("cwms", at=900), evidence=two) == ["INDEPENDENCE_UNCERTAIN"]
    assert judge(lake(), cand(at=400)) == []                                                  # another agency needs only 300 m


@pytest.mark.parametrize("change,want", [
    ({"class": "TAILWATER"}, ["NOT_POOL"]), ({"liveByS4": None}, ["NOT_LIVE"]), ({"liveByS4": False}, ["NOT_LIVE"]),
    ({"position": {"basis": "OUTLINE", "inside": False, "distanceToOutlineM": 1501, "distanceToPointM": 9000}}, ["NOT_AT_THE_LAKE"]),
    ({"position": {"basis": "POINT_ONLY", "inside": None, "distanceToOutlineM": None, "distanceToPointM": 10}}, ["NOT_AT_THE_LAKE"]),
    ({"fetchedAt": "2026-10-20T00:00:00+00:00"}, ["ROW_TOO_OLD"]), ({"fetchedAt": None}, ["ROW_TOO_OLD"]),
    ({"datum": "NGVD29"}, ["DATUM_DIFFERS"]), ({"datum": None}, ["DATUM_UNNAMED"]), ({"datum": "IGLD"}, ["DATUM_UNNAMED"]), ({"datum": "NAVD 88"}, [])])
def test_position_class_liveness_age_and_datum(change, want):
    assert judge(lake(), cand(**change)) == want


def test_derived_versions_stay_out_on_either_side():
    rev = dict(VALUE, series="Test-Lake.Elev.Inst.1Hour.0.DCP-rev")
    assert judge(lake(bound=[]) | {"bound": [rev]}, cand(), evidence={("cwms", "LRX", rev["series"])}) == ["INDEPENDENCE_UNCERTAIN"]


def test_the_value_datum_follows_the_drafts_order_and_an_offset_is_report_only():
    t = lake(contractDatum="NGVD29")
    assert judge(t, cand(datum="NGVD29")) == [] and judge(t, cand()) == ["DATUM_DIFFERS"]
    t = lake()
    t["bound"][0]["offsetFt"] = 1.2
    assert judge(t, cand()) == ["VALUE_OFFSET"]
    usgs = {"provider": "usgs", "station": "05", "series": "62614"}
    assert F.value_datum(lake(), usgs, {"gauges": {"usgs|05": {"datum": "NAVD88"}}}) == "NGVD29"      # the parameter comes before the site record
    assert F.value_datum(lake(), dict(usgs, series="00062"), {"gauges": {"usgs|05": {"datum": "NAVD88"}}}) == "NAVD88"


# ------------------------------------------------------------------------------------------------------------- rule 4.6
def test_a_gauge_that_helped_choose_the_lake_is_report_only():
    near, far = ({"lat": north(5000 + d)[0], "lon": HOME[1], "datum": None, "state": "KS"} for d in (299, 320))
    t = lake(bound=[fb("usgs", "02", "00062")])
    assert judge(t, cand(), meta(usgs__02=near)) == ["SAME_GAUGE_AS_FALLBACK"]
    assert judge(t, cand(), meta(usgs__02=far)) == []
    assert judge(t, cand(station="02", series="62615"), meta(usgs__02=far)) == ["SAME_GAUGE_AS_FALLBACK"]      # same site, other parameter
    assert judge(t, cand()) == ["FALLBACK_LOCATION_UNKNOWN"]                                                  # the lookup did not find it
    h = fb("usgs", "02", "62615", role="history")
    assert judge(lake(bound=[h]), cand(), meta(usgs__02=near)) == []                                           # a history series without an offset
    h = dict(h, offsetFt=0.5)
    assert judge(lake(bound=[h]), cand(), meta(usgs__02=near)) == ["SAME_GAUGE_AS_OFFSET_SERIES"]
    assert judge(lake(bound=[h]), cand()) == ["OFFSET_SERIES_LOCATION_UNKNOWN"]
    assert judge(lake(secondSource={"provider": "usgs", "station": "09999999", "series": None}), cand()) == ["SAME_GAUGE_AS_SECOND_SOURCE"]
    assert judge(lake(secondSource={"provider": "nwps", "station": "ABCD1", "series": None}), cand()) == ["SECOND_SOURCE_LOCATION_UNKNOWN"]


def test_a_corroborating_agency_bars_all_its_gauges_on_that_lake():
    assert judge(lake(corroboratedBy="usgs"), cand()) == ["CORROBORATING_AGENCY"]
    assert judge(lake(corroboratedBy="usace"), cand()) == [] == judge(lake(corroboratedBy="tva"), cand())


def test_a_relayed_gauge_clears_the_candidate_only_when_it_is_a_different_one():
    t, nw = lake(bound=[fb("nwps", "TSTK1", "HPIRG")]), ("nwps", "TSTK1", "HPIRG")

    def at(m, owner, name="ELSEWHERE DAM", pid="CE112233"):
        return judge(t, cand(), relays={nw: {"platformId": pid, "owner": owner, "name": name, "lat": north(5000 + m)[0], "lon": HOME[1], "nwsId": "TSTK1"}})
    assert judge(t, cand()) == ["FALLBACK_LOCATION_UNKNOWN"]
    barred = ["FALLBACK_RELAYS_CANDIDATE"]
    assert at(320, "USACE") == [] and at(290, "USACE") == barred                       # known and different owners: more than 300 m
    assert at(990, "USGS") == barred and at(1010, "USGS") == []                        # same owner: at least 1,000 m
    assert at(990, None) == barred and at(1010, None) == []                            # owner code not in the table
    assert at(9000, "USACE", name="USGS 09999999 TEST LAKE") == barred                 # the record names the candidate, at any distance
    c = {"provider": "cwms", "series": "Kaw_Dam-Headwater.Elev.Inst.1Hour.0.OBS", "aliases": ["CE5A5A5A"]}
    named = lambda name, c=c, pid="X", nws="Y", al=(): F.names_candidate({"platformId": pid, "name": name, "nwsId": nws}, c, al)  # noqa: E731
    assert named("KAW DAM NR PONCA CITY") and named("?", pid="CE5A5A5A", al=["CE5A5A5A"]) and named("?", nws="TSTK1", al=["Label", "TSTK1"])
    assert named("?", al=None)                                                          # its aliases were never looked up: not ruled out
    assert not named("KAWEAH DAMSITE") and not named("KEYSTONE LAKE DAM")
    rock = dict(c, series="Table_Rock_Dam-Headwater.Elev.Inst.1Hour.0.OBS")
    for loc, name in (("McNary-Forebay", "MCNARY DAM"), ("DeGray_Dam-Headwater", "DEGRAY LAKE NR ARKADELPHIA"), ("AlumCr-Lake", "ALUMCR LAKE"),
                      ("TableRock-Lake", "TABLE ROCK DAM")):
        assert named(name, dict(c, series=f"{loc}.Elev.Inst.1Hour.0.OBS")), loc
    assert named("TABLE ROCK LAKE NR BRANSON", rock) and not named("ROCK CREEK", rock)
    assert not named("ANY LAKE DAM", dict(c, series="Lake-Pool.Elev.Inst.1Hour.0.OBS"))       # no distinctive word


def test_a_cwms_candidate_of_unknown_owner_needs_the_wider_relay_distance():
    t, nw = lake(bound=[fb("nwps", "TSTK1", "HPIRG")]), ("nwps", "TSTK1", "HPIRG")
    c, key = cand("cwms"), ("cwms", "LRX", "Other.Elev.Inst.1Hour.0.OBS")
    m = dict(meta(), stations={"cwms|LRX|Other": {"aliases": []}})
    rel = {nw: {"platformId": "P", "owner": "USGS", "name": "ELSEWHERE", "lat": north(5500)[0], "lon": HOME[1], "nwsId": "TSTK1"}}
    assert judge(t, c, m, relays=rel, evidence=OWNED) == ["FALLBACK_RELAYS_CANDIDATE", "INDEPENDENCE_UNCERTAIN"]
    assert judge(t, c, m, relays=rel, evidence=OWNED | {key}) == []


def test_cwms_gauges_are_the_same_by_base_location_whatever_the_distance():
    t = lake(bound=[fb("cwms", "LRX", "Other-Pool.Elev.Inst.1Day.0.OBS")])
    far = {"lat": 41.0, "lon": HOME[1], "datum": None, "state": "KS"}
    both = OWNED | {("cwms", "LRX", "Other.Elev.Inst.1Hour.0.OBS")}
    assert judge(t, cand("cwms"), meta(**{"cwms__LRX__Other-Pool": far}), evidence=both) == ["SAME_GAUGE_AS_FALLBACK"]
    assert judge(lake(corroboratedBy="usace"), cand("cwms"), evidence=both) == ["CORROBORATING_AGENCY"]


# ------------------------------------------------------------------------------------------------------------- rule 4.7
def test_one_station_serves_one_lake():
    t, o = lake(), lake("Other Lake|MO", reviewed=False)
    out = dict(cand()["position"], inside=False, distanceToOutlineM=900)
    assert judge(t, cand(), others=[o], rows={o["lakeId"]: [cand(position=out)]}) == []
    assert judge(t, cand(), others=[o], rows={o["lakeId"]: [cand()]}) == ["NEARER_ANOTHER_LAKE"]               # both have it inside
    assert judge(t, cand(position=out), others=[o], rows={o["lakeId"]: [cand(position=out)]}) == ["NEARER_ANOTHER_LAKE"]   # exactly as near
    b = lake("Other Lake|MO") | {"bound": [fb("usgs", "09999999", "00062", role="history")]}
    assert judge(t, cand(), others=[b]) == ["BOUND_BY_ANOTHER_LAKE"]                                           # any parameter of the site
    assert judge(t, cand(), others=[dict(b, reviewed=False)]) == []
    both = OWNED | {("cwms", "LRX", "Other.Elev.Inst.1Hour.0.OBS")}
    cw = lambda office: lake("Other Lake|MO") | {"bound": [fb("a2w", office + ":Other", "Other.Elev.Inst.1Day.0.X", role="primary")]}  # noqa: E731
    assert judge(t, cand("cwms"), others=[cw("LRX")], evidence=both) == ["BOUND_BY_ANOTHER_LAKE"]               # any version of the location
    assert judge(t, cand("cwms"), others=[cw("ZZZ")], evidence=both) == []                                     # another office's location
    copy_ = cand("cwms", station="NWDM")                                                                       # the same series id, other office
    assert judge(t, cand("cwms", position=out), others=[o], rows={o["lakeId"]: [copy_]}, evidence=both) == ["NEARER_ANOTHER_LAKE"]


def test_a_station_inside_another_outline_is_barred_even_if_the_scores_were_not_comparable():
    t, o = lake(), lake("Other Lake|MO", reviewed=False)
    here = dict(cand()["position"], distanceToOutlineM=0)
    there = dict(here, distanceToOutlineM=5)                  # inside, with a larger recorded distance
    assert judge(t, cand(position=here), others=[o], rows={o["lakeId"]: [cand(position=there)]}) == ["NEARER_ANOTHER_LAKE"]


def test_a_station_near_a_state_that_is_not_done_is_report_only():
    def st(**row):
        return dict(meta(), stations={"usgs|09999999": row} if row else {})
    assert judge(lake(), cand(), st(state="KS", nearMissingLakes=[]), not_done=["MO"]) == []
    for m in (st(state="MO", nearMissingLakes=[]), st(state="KS", nearMissingLakes=["X|MO"]), st(state=None, nearMissingLakes=[]), st(),
              st(state="00", nearMissingLakes=[]), st(state="KS", nearMissingLakes=None)):
        assert judge(lake(), cand(), m, not_done=["MO"]) == ["STATE_NOT_DONE"]


# ------------------------------------------------------------------------------------------------------------- lists and freeze
def test_the_work_lists_hold_what_evidence_could_settle_and_nothing_else():
    t = lake(bound=[fb("nwps", "TSTK1", "HPIRG")])
    tva = lake("Tva Lake|TN") | {"bound": [fb("tva", "XXXA1", None, role="primary"), fb("nwps", "XXXA1", "HPIRG")]}
    rows = {t["lakeId"]: [cand(), cand("cwms"), cand("cwms", series="Near.Elev.Inst.1Hour.0.OBS", at=500), cand("cwms", series="Best.Elev.Inst.1Hour.0.Best-X")]}
    w = F.build_worklists(RULES, {"lakes": [t, tva]}, census(rows), meta(), AT)
    assert [e["series"] for e in w["listO"]] == ["Other.Elev.Inst.1Hour.0.OBS", VALUE["series"]]      # both would need USACE; 500 m and Best never pass
    assert [(e["station"], e["searchState"]) for e in w["listR"]] == [("TSTK1", "Kansas")]             # the TVA-primary lake is not evaluable
    a2w = dict(VALUE, provider="a2w", station="DIST:Test-Lake")
    two = [lake(f"{n} (Old Name)|KS") | {"bound": [a2w, fb("cwms", "LRX", VALUE["series"])]} for n in ("Zed", "Alpha")]
    w2 = F.build_worklists(RULES, {"lakes": two}, census({x["lakeId"]: [cand(station=f"1{i}")] for i, x in enumerate(two)}), meta(), AT)
    assert w2["listO"] == [{"provider": "cwms", "station": "LRX", "series": VALUE["series"], "lakeId": "Alpha (Old Name)|KS", "searchLake": "Alpha",
                            "searchState": "Kansas"}]                                # a2w written as its cwms entry, once, under the first lake id
    none = F.build_worklists(RULES, {"lakes": [t]}, census({t["lakeId"]: [cand(datum=None)]}), meta(), AT)
    assert none["listO"] == [] and len(none["listR"]) == 1


def result(which, entry, outcome):
    return {"list": which, "entry": entry, "step": "RESULT", "outcome": outcome}


def test_the_evidence_must_close_every_entry_and_match_the_log():
    o, r = {"provider": "cwms", "station": "LRX", "series": VALUE["series"]}, {"provider": "nwps", "station": "TSTK1", "series": "HPIRG"}
    lists = {"listO": [o], "listR": [r]}
    ev = {"address": "https://www.lrx.usace.army.mil/m.pdf", "readAt": "2026-12-21", "documentDate": None, "quote": "owned by the Corps"}
    ok = dict(o, origin="USACE", evidence=ev)
    rel = dict(r, relays={"platformId": "A1", "owner": None, "name": "N", "lat": 1.0, "lon": 2.0}, evidence=dict(ev, address=F.HADS))
    log = [result("O", f"cwms|LRX|{VALUE['series']}", "FOUND"), result("R", "nwps|TSTK1|HPIRG", "FOUND")]
    shown, relays = F.check_evidence(RULES, lists, [ok], [rel], log)
    assert shown == OWNED and relays[("nwps", "TSTK1", "HPIRG")]["nwsId"] == "TSTK1"
    bad = [([ok], [rel], log[:1]), ([], [rel], log), ([ok, ok], [rel], log), ([ok], [rel], log + log[:1]),
           ([dict(ok, evidence=dict(ev, address="https://usace.army.mil.example.com/x"))], [rel], log), ([dict(ok, origin="TVA")], [rel], log),
           ([dict(ok, evidence=dict(ev, quote=""))], [rel], log), ([ok], [dict(rel, evidence=ev)], log),
           ([ok], [dict(rel, relays=dict(rel["relays"], lat=None))], log)]
    bad += [([ok], [dict(rel, relays=dict(rel["relays"], owner=x))], log) for x in ("OTHER:AB1234", "usgs", "")]
    F.check_evidence(RULES, lists, [dict(ok, evidence=dict(ev, address="http://www.lrx.usace.army.mil/m.pdf"))], [rel], log)
    F.check_evidence(RULES, lists, [ok], [dict(rel, relays=dict(rel["relays"], owner="USGS"))], log)
    for args in bad:
        with pytest.raises(F.Refusal):
            F.check_evidence(RULES, lists, *args)
    rz = dict(r, series="HPIRZ")
    with pytest.raises(F.Refusal, match="RG series"):
        F.check_evidence(RULES, {"listO": [], "listR": [rz]}, [], [dict(rel, series="HPIRZ")], [result("R", "nwps|TSTK1|HPIRZ", "FOUND")])
    for version in ("Raw-APCO", "USGS-raw"):
        s = f"X.Elev.Inst.1Hour.0.{version}"
        with pytest.raises(F.Refusal, match="names another owner"):
            F.check_evidence(RULES, {"listO": [dict(o, series=s)], "listR": []}, [dict(ok, series=s)], [], [result("O", f"cwms|LRX|{s}", "FOUND")])


def test_the_freeze_picks_one_truth_by_the_drafts_order_and_reports_the_rest():
    daily = cand(station="01", ivAvailable=False, begin="1950-01-01")
    late, early = cand(station="03", begin="2010-01-01"), cand(station="04", begin="1990-01-01")
    t, gone = lake(), lake("Gone Lake|MO")
    rows = {t["lakeId"]: [daily, late, early, cand(station="05", datum=None), cand(station="06", **{"class": "RIVER"})]}
    d = F.build_freeze(RULES, {"lakes": [t, gone, lake("New|KS", reviewed=False)]}, census(rows), meta(), AT, OWNED, {})
    a, b = d["lakes"][1], d["lakes"][0]
    assert a["status"] == "VERDICT" and a["truth"]["station"] == "04" and a["otherEligible"] == 2 and a["truth"]["tier"] == "INDEPENDENT_AGENCY"
    assert a["truth"]["ivAvailable"] is True                                                 # the runner chooses instantaneous or daily values by it
    assert [x["reasons"] for x in a["reportOnly"]] == [["DATUM_UNNAMED"]] and a["rejectedByReason"] == {"NOT_POOL": 1}
    assert b == {"lakeId": "Gone Lake|MO", "status": "NOT_DISCOVERED", "primaryProvider": "cwms", "value": b["value"]}
    assert d["byStatus"] == {"NOT_DISCOVERED": 1, "VERDICT": 1} and d["goNoGo"] == "INCONCLUSIVE_IN_ADVANCE" and a["discoveryGaps"] == []


def test_a_station_near_a_lake_added_after_the_census_is_report_only():
    t, c = lake(), cand()
    cen = dict(census({t["lakeId"]: [c]}), missing=["New|KS"])              # every state is DONE, one lake is not in it
    for near, want in ((["New|KS"], ["STATE_NOT_DONE"]), ([], [])):
        m = dict(meta(), stations={"usgs|09999999": {"state": "KS", "nearMissingLakes": near}})
        assert F.Judge(RULES, {"lakes": [t]}, cen, m, AT, evidence=OWNED).blocks(t, c)[0] == want


def test_the_truth_order_is_the_drafts():
    ties = [F.truth_order(cand(station=s, series=p), V.TIERS[0]) for s, p in (("1", "62614"), ("1", "62615"), ("2", "62614"))]
    assert ties == sorted(ties) and len(set(ties)) == 3
    out = dict(cand()["position"], inside=False, distanceToOutlineM=9)
    cw = lambda interval: cand("cwms", series=f"Other.Elev.Inst.{interval}.0.OBS")  # noqa: E731
    A, B = V.TIERS
    ranked = [(cand(), A), (cand(begin="2005-01-01"), A), (cand(begin=None), A), (cand(position=out, begin="1900-01-01"), A),
              (cand(ivAvailable=False, begin="1900-01-01"), A), (cw("1Hour"), B), (cw("~1Day"), B)]
    keys = [F.truth_order(c, tier) for c, tier in ranked]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    assert F.truth_order(cw("0"), B) > F.truth_order(cw("1Hour"), B)


def fleet(n_agency, n_site, strata=("usgs", "cwms", "a2w")):
    lakes, rows, gauges = [], {}, {}
    for i in range(n_agency + n_site):
        p, lid, s = strata[i % len(strata)], f"L{i:03d}|KS", f"V{i}.Elev.Inst.1Hour.0.OBS"
        bound = [dict(VALUE, provider=p, station={"usgs": f"8{i}", "cwms": "LRX", "a2w": f"DIST:V{i}"}[p], series="62615" if p == "usgs" else s)]
        if p == "a2w":
            bound.append(fb("cwms", "LRX", s))
        t = lake(lid) | {"bound": bound}
        gauges[F.gauge_key(t, bound[0])] = {"lat": HOME[0], "lon": HOME[1], "datum": "NAVD88", "state": "KS"}
        usgs = cand(station=f"9{i:07d}")
        cw = cand("cwms", series=f"C{i}.Elev.Inst.1Hour.0.OBS")
        rows[lid] = [cw if (p == "usgs") == (i < n_agency) else usgs]
        lakes.append(t)
    own = {F.entry_key(t, b) for t in lakes for b in t["bound"] if b["provider"] != "usgs"} | \
          {("cwms", "LRX", c["series"]) for v in rows.values() for c in v if c["provider"] == "cwms"}
    return F.build_freeze(RULES, {"lakes": lakes}, census(rows), {"gauges": gauges, "stations": {}, "unlocated": []}, AT, own, {})


def test_go_needs_45_lakes_and_three_strata_in_both_sets():
    d = fleet(45, 0)
    assert (d["goNoGo"], d["verdictSet"]["lakes"], d["independentAgencySet"]["lakes"]) == ("V1_POSSIBLE", 45, 45)
    d = fleet(44, 6)
    assert (d["goNoGo"], d["verdictSet"]["lakes"], d["independentAgencySet"]["lakes"]) == ("INCONCLUSIVE_IN_ADVANCE", 50, 44)
    assert fleet(44, 0)["goNoGo"] == fleet(60, 0, strata=("usgs", "cwms"))["goNoGo"] == "INCONCLUSIVE_IN_ADVANCE"


def test_a_bound_series_is_never_a_candidate():
    own = cand("cwms", series=VALUE["series"], station="NWDM")                       # the same id under another office
    t = lake(bound=[fb("usgs", "09999999", "62615", role="history")])
    j = F.Judge(RULES, {"lakes": [t]}, census({t["lakeId"]: [own, cand(), cand(station="07", boundToThisLake=True)]}), meta(), AT)
    assert j.candidates(t) == []


# ------------------------------------------------------------------------------------------------------------- the real committed bindings
def test_the_real_frame_loads_and_every_review_note_is_readable():
    f = F.load_frame()
    rev = [t for t in f["lakes"] if t["reviewed"]]
    assert len(rev) == f["reviewedCount"]
    assert sum(not F.not_evaluable(t) for t in rev) == V.report()["evaluableLakes"]
    by = {t["lakeId"]: t for t in rev}
    assert by["Lake Oahe|ND"]["secondSource"] == {"provider": "cwms", "station": "NWDM", "series": "OAHE.Elev"}
    assert by["Logan Martin|AL"]["secondSource"]["provider"] == "nwps" and sum(bool(t["secondSource"]) for t in rev) >= 35
    assert any(b.get("offsetFt") for t in rev for b in t["bound"])
    with pytest.raises(F.Refusal):
        F.second_source("a second gauge, see notes")
    a2w = next(b for b in by["Dardanelle|AR"]["bound"] if b["role"] == "fallback" and b["provider"] == "a2w")
    assert F.gauge_key(by["Dardanelle|AR"], a2w).startswith("cwms|SWL|")           # no cwms twin: the office its own station id names


def test_ideal_gauges_give_the_drafts_own_ceilings():
    """An ideal USGS and CWMS gauge at every evaluable lake must give case C of the draft's table, by a second implementation of section 4.
    Like that table, this leaves out offsets and second sources and takes every owner and relay as proven; real lists can only be shorter."""
    frame = F.load_frame()
    rows, gauges = {}, {}
    for i, t in enumerate(t for t in frame["lakes"] if t["reviewed"] and not F.not_evaluable(t)):
        for b in t["bound"]:
            if F.gauge_key(t, b):
                gauges[F.gauge_key(t, b)] = {"lat": HOME[0], "lon": HOME[1], "datum": "NAVD88", "state": "KS"}
        rows[t["lakeId"]] = [dict(cand(station=f"9{i:07d}{n}"), datum=d) for n, d in enumerate(("NAVD88", "NGVD29"))] + \
                            [dict(cand("cwms", series=f"Ideal{i}{n}.Elev.Inst.1Hour.0.OBS"), datum=d) for n, d in enumerate(("NAVD88", "NGVD29"))]
        t["secondSource"] = None                              # a named second source is not an ideal gauge (v3b_reachability.compared_agencies)
    m, want = {"gauges": gauges, "stations": {}, "unlocated": []}, V.report()["C_valueSeriesOnlyPlusOriginEvidence"]
    j = F.Judge(RULES, frame, census(rows), m, AT, assume_known=True)
    best = {}
    for t in frame["lakes"]:
        tiers = [tier for c in (j.candidates(t) if t["lakeId"] in rows else []) for blocks, tier in [j.blocks(t, c)]
                 if not set(blocks) - {"VALUE_OFFSET", "OFFSET_SERIES_LOCATION_UNKNOWN"}]
        tiers = [x for x in tiers if x in V.TIERS]
        named_other = any(w in L.cwms_parts(V.primary(t)["series"] or "")["version"].lower() for w in V.NOT_USACE) if t["bound"] else False
        if tiers and not named_other:
            best[t["lakeId"]] = min(tiers, key=V.TIERS.index)
    assert (len(best), sum(x == V.TIERS[0] for x in best.values())) == (want["lakes"], want["independentAgency"])


# ------------------------------------------------------------------------------------------------------------- files and the lookup
RDB = ("# c\nagency_cd\tsite_no\tstation_nm\tdec_lat_va\tdec_long_va\talt_datum_cd\tstate_cd\n5s\t15s\t50s\t16s\t16s\t10s\t2s\n"
       "USGS\t02\tX\t40.0\t-100.0\tNAVD88\t20\n")


class Services:
    def __init__(self, usgs=(200, RDB.encode()), cwms=200, body=None, registry=200):
        self.usgs, self.cwms, self.body, self.registry, self.urls = usgs, cwms, body, registry, []

    def __call__(self, url, headers):
        self.urls.append(url)
        if url.endswith("robots.txt"):
            return 404, b""
        if "waterservices" in url:
            return self.usgs
        if "cwms-data" in url:
            return self.cwms, self.body or json.dumps({"entries": [{"office": "LRX", "name": "Test-Lake", "latitude": 40.0, "longitude": -100.0, "vertical-datum": "NGVD29",
                                                       "state": "KS", "aliases": [{"name": "Agency Aliases-NWS Handbook 5 ID", "value": "TSTK1"}]}]}).encode()
        if url.endswith("lakes.v1.json"):
            return self.registry, b'{"lakes": []}'
        raise AssertionError(url)


def lookup(world, frame, cen, tmp_path):
    rules = copy.deepcopy(RULES)
    rules["cwms"]["offices"].append("LRX")
    now = dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc)
    f = L.Fetcher(rules, out=str(tmp_path / "m"), transport=world, sleep=lambda s: None, now=lambda: now)
    return F.build_metadata(rules, frame, cen, f, "https://storage.googleapis.com/sector-lake-registry")


def test_the_lookup_reads_metadata_only_and_refuses_a_partial_answer(tmp_path):
    t = lake(bound=[fb("usgs", "02", "00062"), fb("nwps", "TSTK1", "HPIRG")], secondSource={"provider": "usgs", "station": "03", "series": None})
    w = Services()
    m = lookup(w, {"lakes": [t]}, census({t["lakeId"]: [cand(), cand("cwms", series="Test-Lake.Elev.Inst.1Day.0.X"), cand("cwms")]}), tmp_path / "a")
    ids = ["TSTK1", "Agency Aliases-NWS Handbook 5 ID"]
    assert m["gauges"] == {"cwms|LRX|Test-Lake": {"lat": 40.0, "lon": -100.0, "datum": "NGVD29", "state": "KS", "aliases": ids},
                           "usgs|02": {"lat": 40.0, "lon": -100.0, "datum": "NAVD88", "state": "KS", "aliases": []}, "usgs|03": None}
    assert m["unlocated"] == ["usgs|03"] and {k: v["aliases"] for k, v in m["stations"].items()} == {"cwms|LRX|Test-Lake": ids, "cwms|LRX|Other": None}
    assert not any(x in u for u in w.urls for x in ("TIMESERIES", "/iv/", "/dv/", "weather.gov", "noaa.gov", "tva.com"))
    bad = [Services(usgs=(500, b"")), Services(usgs=(200, b"<html>")), Services(usgs=(200, b"a\tb\n1\t2\n3\t4\n")), Services(cwms=503),
           Services(usgs=(404, b"")), Services(body=b'{"entries": []}'), Services(body=b'{"message": "x"}'), Services(body=b"<html>"),
           Services(body=json.dumps({"entries": [{"office": "LRX", "name": "A"}], "next-page": "more"}).encode())]
    for i, w in enumerate(bad):
        with pytest.raises(F.Refusal):
            lookup(w, {"lakes": [t]}, census({t["lakeId"]: []}), tmp_path / f"b{i}")


def test_a_missing_state_makes_the_lookup_locate_candidates_and_that_states_lakes(tmp_path, monkeypatch):
    t, far, near = lake(), lake("Far|MO", lat=45.0), lake("Near|MO", lat=north(9000)[0])
    c = cand(station="02", at=5000)
    monkeypatch.setitem(globals(), "census", lambda rows, nd, f=census: dict(f(rows, nd), missing=["Far|MO", "Near|MO"]))
    m = lookup(Services(), {"lakes": [t, far, near]}, census({t["lakeId"]: [c]}, ["MO"]), tmp_path)
    assert m["stations"] == {"usgs|02": {"state": "KS", "aliases": [], "nearMissingLakes": ["Near|MO"]}}
    with pytest.raises(F.Refusal, match="outlines unavailable"):
        lookup(Services(registry=500), {"lakes": [t, far, near]}, census({t["lakeId"]: [c]}, ["MO"]), tmp_path / "x")


def fake_census(folder, lakes, rules_id=F.CENSUS_RULES_ID, states=("KS",)):
    for st in states:
        d = folder / "states" / st / "attempt-1"
        d.mkdir(parents=True)
        (d / "census.json").write_text(json.dumps({"rulesId": rules_id, "lakes": lakes}))
        (folder / "states" / st / S.DONE).write_text(json.dumps({"attempt": 1, "outputs": {"census.json": L.sha256_file(str(d / "census.json"))}}))
    (folder / "combined.summary.json").write_text(json.dumps({"rulesId": rules_id, "rulesSha256": DIGEST, "statesDone": list(states)}))
    return str(folder)


def test_only_a_finished_untouched_run_2_is_read(tmp_path):
    dirs = [tmp_path / x for x in "abc"]
    [d.mkdir() for d in dirs]
    directory = [{"lakeId": "A|KS", "state": "KS"}, {"lakeId": "B|MO", "state": "MO"}, {"lakeId": "Added later|KS", "state": "KS"}]
    got = F.load_census(fake_census(dirs[0], [{"lakeId": "A|KS"}]), lakes=directory, digest=DIGEST)
    assert got["notDone"] == ["MO"] and list(got["lakes"]) == ["A|KS"] and got["missing"] == ["Added later|KS", "B|MO"]
    with pytest.raises(F.Refusal, match="another version"):
        F.load_census(str(dirs[0]), lakes=directory, digest="0")
    (dirs[0] / "states" / "KS" / "attempt-1" / "census.json").write_text("{}")
    for folder in (str(dirs[0]), fake_census(dirs[1], [], rules_id="LGC-2026-12-01.1"), str(dirs[2])):
        with pytest.raises(F.Refusal):
            F.load_census(folder, lakes=directory)


def test_the_three_steps_run_end_to_end_and_refuse_changed_inputs(tmp_path, monkeypatch, capsys):
    t = lake()
    monkeypatch.setattr(F, "load_frame", lambda: {"lakes": [copy.deepcopy(t)]})
    later = dt.datetime(2027, 1, 5, tzinfo=dt.timezone.utc)
    monkeypatch.setitem(F.CBS.__dict__, "load_rules_file", lambda p: (dict(RULES, cwms=dict(RULES["cwms"], offices=["LRX"])), DIGEST))
    (tmp_path / "c").mkdir()
    cen = fake_census(tmp_path / "c", [{"lakeId": t["lakeId"], "candidates": [cand(datum="NGVD29")], "discoveryIncomplete": []}])
    p = {k: str(tmp_path / k) for k in ("lists", "ev", "rel", "log", "out")}
    now = dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc)
    assert F.main(["metadata", "--census", cen, "--out", str(tmp_path / "m")], transport=Services(), sleep=lambda s: None, now=now) == 0
    md = str(tmp_path / "m" / "bound-metadata.v3b.json")
    common = ["--census", cen, "--metadata", md, "--at", "2026-12-20"]
    for day in ("2025-12-20", "2027-12-20"):                                             # before the rows were read; in the future
        with pytest.raises(F.Refusal, match="must lie between"):
            F.main(["worklists", *common[:-1], day, "--out", p["lists"]], now=later)
    assert F.main(["worklists", *common, "--out", p["lists"]], now=later) == 0
    out = capsys.readouterr().out
    assert "lakes" not in out and "VERDICT" not in out                                   # no count before the evidence pass ends
    ev = {"address": "https://www.lrx.usace.army.mil/m.pdf", "readAt": "2026-12-21", "documentDate": "1999", "quote": "owned by the Corps"}
    json.dump([{"provider": "cwms", "station": "LRX", "series": VALUE["series"], "origin": "USACE", "evidence": ev}], open(p["ev"], "w"))
    json.dump([], open(p["rel"], "w"))
    open(p["log"], "w").write("")
    args = ["freeze", *common, "--worklists", p["lists"], "--evidence", p["ev"], "--relays", p["rel"], "--log", p["log"], "--out", p["out"]]
    with pytest.raises(F.Refusal, match="without a RESULT"):
        F.main(args, now=later)
    open(p["log"], "w").write(json.dumps(result("O", f"cwms|LRX|{VALUE['series']}", "FOUND")) + "\n")
    assert F.main(args, now=later) == 0
    doc = json.load(open(p["out"]))
    assert doc["byStatus"] == {"VERDICT": 1} and doc["lakes"][0]["truth"]["station"] == "09999999" and {"procedure", "log", "metadata"} <= set(doc["inputs"])
    with pytest.raises(F.Refusal, match="must lie between"):
        F.main([("2026-12-19" if x == "2026-12-20" else x) for x in args[:-1]] + [p["out"] + "1"], now=later)      # before the work lists
    tampered = json.load(open(p["lists"]))
    json.dump(dict(tampered, listR=[{"provider": "nwps"}]), open(p["lists"] + "x", "w"))
    with pytest.raises(F.Refusal, match="not what these inputs give"):
        F.main([(p["lists"] + "x" if x == p["lists"] else x) for x in args], now=later)
    with monkeypatch.context() as mp:
        (tmp_path / "P.md").write_text("changed")
        (tmp_path / "P.sha256").write_text("0  P.md")
        mp.setattr(F, "PROCEDURE", str(tmp_path / "P.md"))
        with pytest.raises(F.Refusal, match="does not match its lock"):
            F.main(args, now=later)
    with pytest.raises(F.Refusal, match="never overwritten"):
        F.main(args, now=later)
    monkeypatch.setattr(F, "load_frame", lambda: {"lakes": [dict(copy.deepcopy(t), corroboratedBy="usgs")]})
    with pytest.raises(F.Refusal, match="other inputs"):
        F.main(args[:-1] + [p["out"] + "2"], now=later)


def test_a_hand_written_pilot_is_read_from_its_own_row(monkeypatch):
    pilot = "Lake Hartwell|SC"
    t = lake(pilot, bound=[])
    t["bound"] = copy.deepcopy(L.PILOTS[pilot])
    other = {"live": [{"provider": "usgs", "station": "02187010", "series": "00062", "cadenceMin": 1, "lagMin": 1}], "timeZone": "UTC"}
    assert F.reading_of(t, other) == {"cadenceMin": 60, "lagMin": 120, "timeZone": "America/New_York"}
    t["bound"][0]["series"] = "Another.Elev.Inst.1Hour.0.OBS"
    with pytest.raises(F.Refusal, match="hand-written"):
        F.reading_of(t, other)
    with pytest.raises(F.Refusal, match="generated"):
        F.reading_of(lake(), other)
