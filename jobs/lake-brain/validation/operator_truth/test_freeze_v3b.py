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
RULES, DIGEST = S.load_rules_file(S.RULES)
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
            "notDone": list(not_done), "sha256": "x"}


def meta(**gauges):
    g = {"cwms|LRX|Test-Lake": {"lat": HOME[0], "lon": HOME[1], "datum": "NAVD88", "state": "KS"}}
    g.update({k.replace("__", "|"): v for k, v in gauges.items()})
    return {"gauges": g, "stations": {}}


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
    assert F.names_candidate({"platformId": "X", "name": "KAW DAM NR PONCA CITY"}, c) and F.names_candidate({"platformId": "CE5A5A5A", "name": "?"}, c)
    assert not F.names_candidate({"platformId": "X", "name": "KAWEAH DAMSITE"}, c)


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


def test_a_station_near_a_state_that_is_not_done_is_report_only():
    def st(**row):
        return dict(meta(), stations={"usgs|09999999": row} if row else {})
    assert judge(lake(), cand(), st(state="KS", nearLakesNotDone=[]), not_done=["MO"]) == []
    for m in (st(state="MO", nearLakesNotDone=[]), st(state="KS", nearLakesNotDone=["X|MO"]), st(state=None, nearLakesNotDone=[]), st()):
        assert judge(lake(), cand(), m, not_done=["MO"]) == ["STATE_NOT_DONE"]


# ------------------------------------------------------------------------------------------------------------- lists and freeze
def test_the_work_lists_hold_what_evidence_could_settle_and_nothing_else():
    t = lake(bound=[fb("nwps", "TSTK1", "HPIRG")])
    tva = lake("Tva Lake|TN") | {"bound": [fb("tva", "XXXA1", None, role="primary"), fb("nwps", "XXXA1", "HPIRG")]}
    rows = {t["lakeId"]: [cand(), cand("cwms"), cand("cwms", series="Near.Elev.Inst.1Hour.0.OBS", at=500), cand("cwms", series="Best.Elev.Inst.1Hour.0.Best-X")]}
    w = F.build_worklists(RULES, {"lakes": [t, tva]}, census(rows), meta(), AT)
    assert [e["series"] for e in w["listO"]] == ["Other.Elev.Inst.1Hour.0.OBS", VALUE["series"]]      # both would need USACE; 500 m and Best never pass
    assert [(e["station"], e["searchState"]) for e in w["listR"]] == [("TSTK1", "Kansas")]             # the TVA-primary lake is not evaluable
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
    for args in bad:
        with pytest.raises(F.Refusal):
            F.check_evidence(RULES, lists, *args)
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
    assert [x["reasons"] for x in a["reportOnly"]] == [["DATUM_UNNAMED"]] and a["rejectedByReason"] == {"NOT_POOL": 1}
    assert b == {"lakeId": "Gone Lake|MO", "status": "NOT_DISCOVERED", "primaryProvider": "cwms", "value": b["value"]}
    assert d["byStatus"] == {"NOT_DISCOVERED": 1, "VERDICT": 1} and d["goNoGo"] == "INCONCLUSIVE_IN_ADVANCE" and a["discoveryGaps"] == []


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


def test_ideal_gauges_give_the_drafts_own_ceilings():
    """An ideal USGS and CWMS gauge at every evaluable lake must give case C of the draft's table, by a second implementation of section 4."""
    frame = F.load_frame()
    rows, gauges = {}, {}
    for i, t in enumerate(t for t in frame["lakes"] if t["reviewed"] and not F.not_evaluable(t)):
        for b in t["bound"]:
            if F.gauge_key(t, b):
                gauges[F.gauge_key(t, b)] = {"lat": HOME[0], "lon": HOME[1], "datum": "NAVD88", "state": "KS"}
        rows[t["lakeId"]] = [dict(cand(station=f"9{i:07d}{n}"), datum=d) for n, d in enumerate(("NAVD88", "NGVD29"))] + \
                            [dict(cand("cwms", series=f"Ideal{i}{n}.Elev.Inst.1Hour.0.OBS"), datum=d) for n, d in enumerate(("NAVD88", "NGVD29"))]
        t["secondSource"] = None                              # a named second source is not an ideal gauge (v3b_reachability.compared_agencies)
    m, want = {"gauges": gauges, "stations": {}}, V.report()["C_valueSeriesOnlyPlusOriginEvidence"]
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
    def __init__(self, usgs=(200, RDB.encode()), cwms=200):
        self.usgs, self.cwms, self.urls = usgs, cwms, []

    def __call__(self, url, headers):
        self.urls.append(url)
        if url.endswith("robots.txt"):
            return 404, b""
        if "waterservices" in url:
            return self.usgs
        if "cwms-data" in url:
            return self.cwms, json.dumps({"entries": [{"office": "LRX", "name": "Test-Lake", "latitude": 40.0, "longitude": -100.0, "vertical-datum": "NGVD29",
                                                       "state": "KS"}]}).encode()
        if url.endswith("lakes.v1.json"):
            return 200, b'{"lakes": []}'
        raise AssertionError(url)


def lookup(world, frame, cen, tmp_path):
    rules = copy.deepcopy(RULES)
    rules["cwms"]["offices"].append("LRX")
    now = dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc)
    f = L.Fetcher(rules, out=str(tmp_path / "m"), transport=world, sleep=lambda s: None, now=lambda: now)
    return F.build_metadata(rules, frame, cen, f, "https://storage.googleapis.com/sector-lake-registry")


def test_the_lookup_reads_metadata_only_and_refuses_a_partial_answer(tmp_path):
    t = lake(bound=[fb("usgs", "02", "00062"), fb("nwps", "TSTK1", "HPIRG")])
    w = Services()
    m = lookup(w, {"lakes": [t]}, census({t["lakeId"]: [cand()]}), tmp_path / "a")
    assert m["gauges"] == {"cwms|LRX|Test-Lake": {"lat": 40.0, "lon": -100.0, "datum": "NGVD29", "state": "KS"},
                           "usgs|02": {"lat": 40.0, "lon": -100.0, "datum": "NAVD88", "state": "KS"}} and m["stations"] == {}
    assert not any(x in u for u in w.urls for x in ("TIMESERIES", "/iv/", "/dv/", "weather.gov", "noaa.gov", "tva.com"))
    bad = [Services(usgs=(500, b"")), Services(usgs=(200, b"<html>")), Services(usgs=(200, b"a\tb\n1\t2\n3\t4\n")), Services(cwms=503)]
    for i, w in enumerate(bad):
        with pytest.raises(F.Refusal):
            lookup(w, {"lakes": [t]}, census({t["lakeId"]: []}), tmp_path / f"b{i}")


def test_a_missing_state_makes_the_lookup_locate_candidates_and_that_states_lakes(tmp_path):
    t, far, near = lake(), lake("Far|MO", lat=45.0), lake("Near|MO", lat=north(9000)[0])
    c = cand(station="02", at=5000)
    m = lookup(Services(), {"lakes": [t, far, near]}, census({t["lakeId"]: [c]}, ["MO"]), tmp_path)
    assert m["stations"] == {"usgs|02": {"state": "KS", "nearLakesNotDone": ["Near|MO"]}}


def fake_census(folder, lakes, rules_id=S.RULES_ID, states=("KS",)):
    for st in states:
        d = folder / "states" / st / "attempt-1"
        d.mkdir(parents=True)
        (d / "census.json").write_text(json.dumps({"rulesId": rules_id, "lakes": lakes}))
        (folder / "states" / st / S.DONE).write_text(json.dumps({"attempt": 1, "outputs": {"census.json": L.sha256_file(str(d / "census.json"))}}))
    (folder / "combined.summary.json").write_text(json.dumps({"rulesId": rules_id, "statesDone": list(states)}))
    return str(folder)


def test_only_a_finished_untouched_run_2_is_read(tmp_path):
    dirs = [tmp_path / x for x in "abc"]
    [d.mkdir() for d in dirs]
    directory = [{"lakeId": "A|KS", "state": "KS"}, {"lakeId": "B|MO", "state": "MO"}]
    got = F.load_census(fake_census(dirs[0], [{"lakeId": "A|KS"}]), lakes=directory)
    assert got["notDone"] == ["MO"] and list(got["lakes"]) == ["A|KS"]
    (dirs[0] / "states" / "KS" / "attempt-1" / "census.json").write_text("{}")
    for folder in (str(dirs[0]), fake_census(dirs[1], [], rules_id="LGC-2026-12-01.1"), str(dirs[2])):
        with pytest.raises(F.Refusal):
            F.load_census(folder, lakes=directory)


def test_the_three_steps_run_end_to_end_and_refuse_changed_inputs(tmp_path, monkeypatch, capsys):
    t = lake()
    monkeypatch.setattr(F, "load_frame", lambda: {"lakes": [copy.deepcopy(t)]})
    monkeypatch.setitem(F.CBS.__dict__, "load_rules_file", lambda p: (dict(RULES, cwms=dict(RULES["cwms"], offices=["LRX"])), DIGEST))
    (tmp_path / "c").mkdir()
    cen = fake_census(tmp_path / "c", [{"lakeId": t["lakeId"], "candidates": [cand(datum="NGVD29")], "discoveryIncomplete": []}])
    p = {k: str(tmp_path / k) for k in ("lists", "ev", "rel", "log", "out")}
    now = dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc)
    assert F.main(["metadata", "--census", cen, "--out", str(tmp_path / "m")], transport=Services(), sleep=lambda s: None, now=now) == 0
    md = str(tmp_path / "m" / "bound-metadata.v3b.json")
    common = ["--census", cen, "--metadata", md, "--at", "2026-12-20"]
    assert F.main(["worklists", *common, "--out", p["lists"]]) == 0
    out = capsys.readouterr().out
    assert "lakes" not in out and "VERDICT" not in out                                   # no count before the evidence pass ends
    ev = {"address": "https://www.lrx.usace.army.mil/m.pdf", "readAt": "2026-12-21", "documentDate": "1999", "quote": "owned by the Corps"}
    json.dump([{"provider": "cwms", "station": "LRX", "series": VALUE["series"], "origin": "USACE", "evidence": ev}], open(p["ev"], "w"))
    json.dump([], open(p["rel"], "w"))
    open(p["log"], "w").write("")
    args = ["freeze", *common, "--worklists", p["lists"], "--evidence", p["ev"], "--relays", p["rel"], "--log", p["log"], "--out", p["out"]]
    with pytest.raises(F.Refusal, match="without a RESULT"):
        F.main(args)
    open(p["log"], "w").write(json.dumps(result("O", f"cwms|LRX|{VALUE['series']}", "FOUND")) + "\n")
    assert F.main(args) == 0
    doc = json.load(open(p["out"]))
    assert doc["byStatus"] == {"VERDICT": 1} and doc["lakes"][0]["truth"]["station"] == "09999999" and {"procedure", "log", "metadata"} <= set(doc["inputs"])
    with pytest.raises(F.Refusal, match="never overwritten"):
        F.main(args)
    monkeypatch.setattr(F, "load_frame", lambda: {"lakes": [dict(copy.deepcopy(t), corroboratedBy="usgs")]})
    with pytest.raises(F.Refusal, match="other inputs"):
        F.main(args[:-1] + [p["out"] + "2"])
