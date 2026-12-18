"""The gauge reader, on answers both USGS services gave at the same moment (2026-10-07, recorded for the Engine's own tests)."""
import email, io, json, os, urllib.error, urllib.request, urllib.response
import pytest
import usgs_flow as U

FIX = os.path.join(os.path.dirname(__file__), "../../Tests/SectorEngineTests/Fixtures/USGS/northalabama-discharge-")
CONT = json.load(open(FIX + "continuous.json"))["features"]
LEGACY = {t["sourceInfo"]["siteCode"][0]["value"]: t for t in json.load(open(FIX + "legacy.json"))["value"]["timeSeries"]}
S = "02388320"


def legacy_doc(site): return {"value": {"timeSeries": [LEGACY[site]]}}
def v1_doc(site): return {"features": [f for f in CONT if f["properties"]["monitoring_location_id"] == f"USGS-{site}"], "links": []}


def obs(value, t="2026-10-07T19:45:00+00:00", sid="a", **kw):
    return {"properties": {"time_series_id": sid, "monitoring_location_id": f"USGS-{S}", "parameter_code": "00060", "time": t,
                           "value": value, "unit_of_measure": "ft^3/s", **kw}}


def doc(*features, next=None): return {"features": list(features), "links": [{"rel": "next", "href": next}] if next else []}
def never(*a): raise AssertionError("must not be called")


def run(api, legacy, v1):
    lines = []
    return U.latest(S, lambda url: legacy, api=api, get=v1, log=lines.append), lines


def test_the_switch_defaults_to_legacy():
    for raw in (None, "", "  ", "ogc", "legacy"):
        assert U.mode({} if raw is None else {"HYDROLOGY_USGS_API": raw}) == "legacy"
    assert U.mode({"HYDROLOGY_USGS_API": " V1 "}) == "v1" and U.mode({"HYDROLOGY_USGS_API": "Shadow"}) == "shadow"


def test_legacy_sends_the_old_request_and_never_asks_v1():
    asked = []
    out = U.latest(S, lambda u: asked.append(u) or legacy_doc(S), api="legacy", get=never, log=never)
    assert out == {"cfs": 2.82, "at": "2026-10-07T15:45:00.000-04:00", "site": S}
    assert asked == [f"https://waterservices.usgs.gov/nwis/iv/?format=json&sites={S}&parameterCd=00060&period=PT3H"]


def test_legacy_missing_values_are_none():
    d = json.loads(json.dumps(legacy_doc(S)))
    d["value"]["timeSeries"][0]["values"][0]["value"][-1]["value"] = "-999999"
    assert U.parse_legacy(d, S) is None and U.parse_legacy(None, S) is None and U.parse_legacy({"value": {"timeSeries": []}}, S) is None


@pytest.mark.parametrize("site", sorted(LEGACY))
def test_both_services_give_the_same_reading_at_every_recorded_gauge(site):
    old, points = U.parse_legacy(legacy_doc(site), site), U.read_v1(site, lambda u: v1_doc(site))
    new = U.latest_v1(points, site)
    assert new["cfs"] == old["cfs"] and U._when(new["at"]) == U._when(old["at"]) and set(new) == set(old)
    assert "verdict=agree" in U.shadow_line(site, True, old, points)


def test_v1_request_names_the_gauge_and_window():
    url = U.v1_url(S)
    assert url.startswith("https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?")
    assert f"monitoring_location_id=USGS-{S}&parameter_code=00060&time=PT3H&" in url


def test_v1_quiet_gauge_is_an_answer_and_does_not_ask_legacy():
    assert U.latest(S, never, api="v1", get=lambda u: doc(), log=never) is None


@pytest.mark.parametrize("last", [None, "-999999", "-12", "NaN"])
def test_v1_newest_missing_or_negative_reading_is_no_value(last):
    d = doc(obs(last), obs("5", t="2026-10-07T19:30:00+00:00"))
    assert U.latest(S, never, api="v1", get=lambda u: d, log=never) is None


@pytest.mark.parametrize("bad,reason", [
    (doc(obs("1", monitoring_location_id="USGS-1")), "another-gauge"), (doc(obs("1", parameter_code="00065")), "another-gauge"),
    (doc(obs("1", unit_of_measure="m^3/s")), "another-unit"), (doc(obs("wet")), "unexpected-answer"),
    (doc(obs("Infinity")), "unexpected-answer"), (doc(obs("1"), next=5), "bad-page-link"),
    ({"features": [obs("1")], "links": [{"rel": "next", "href": None}]}, "bad-page-link"),
    (doc(obs("1", sid=None), obs("2", sid="b")), "TypeError"),
    (doc(obs("1", t="2026-10-07T19:45:00")), "unexpected-answer"), ({"code": "x"}, "unexpected-answer"), (None, "unexpected-answer"),
    (doc(obs("1"), next=U.v1_url(S)), "too-many-pages")])
def test_v1_answer_that_cannot_be_trusted_falls_back_to_legacy(bad, reason):
    out, lines = run("v1", legacy_doc(S), lambda u: bad)
    assert out["cfs"] == 2.82 and lines == [f"[usgs-hydrology] site={S} v1=rejected reason={reason}"]


def test_a_malformed_page_link_or_body_falls_back_too():
    def first_then_real(u):
        return doc(obs("1"), next="https://[x/") if u == U.v1_url(S) else U.v1_get(u, opener=Opener())
    out, lines = run("v1", legacy_doc(S), first_then_real)
    assert out["cfs"] == 2.82 and "v1=rejected" in lines[0]
    def too_deep(u): raise RecursionError
    out, lines = run("v1", legacy_doc(S), too_deep)
    assert out["cfs"] == 2.82 and lines[0].endswith("reason=RecursionError")


def test_the_environment_switch_is_what_the_job_uses(monkeypatch):
    monkeypatch.setenv("HYDROLOGY_USGS_API", "v1")
    assert U.latest(S, never, get=lambda u: v1_doc(S), log=never)["at"].endswith("+00:00")
    monkeypatch.delenv("HYDROLOGY_USGS_API")
    assert U.latest(S, lambda u: legacy_doc(S), get=never, log=never)["at"].endswith("-04:00")


def test_the_job_reads_gauges_through_the_switch(monkeypatch):
    here = os.path.dirname(os.path.abspath(__file__))
    monkeypatch.syspath_prepend(os.path.join(here, "../../scripts/hydrology"))     # deploy-job.sh copies catchment_rain.py from there
    monkeypatch.delenv("HYDROLOGY_USGS_API", raising=False)
    import hourly
    asked = []
    monkeypatch.setattr(hourly, "get_json", lambda u: asked.append(u) or legacy_doc(S))
    assert hourly.usgs_latest(S)["cfs"] == 2.82 and asked == [U.legacy_url(S)]


def test_v1_follows_pages():
    pages = {U.v1_url(S): doc(obs("1", t="2026-10-07T19:30:00+00:00"), next="p2"), "p2": doc(obs("2"), next="p3"), "p3": doc(next="p4")}
    assert U.latest(S, never, api="v1", get=pages.__getitem__, log=never)["cfs"] == 2


def sensors(meta):
    def get(u):
        if "time-series-metadata" not in u:
            return doc(obs("1", sid="a"), obs("2", sid="b"))
        assert "id=a%2Cb" in u
        return {"features": [{"id": k, "properties": v} for k, v in meta.items()]}
    return get


@pytest.mark.parametrize("a,b,cfs", [
    ({"primary": None}, {"primary": "Primary", "sublocation_identifier": "x"}, 2),
    ({"primary": None, "sublocation_identifier": "left"}, {"primary": None, "sublocation_identifier": None}, 2),
    ({"begin": "2020"}, {"begin": "2010"}, 2), ({}, {}, 1)])
def test_several_sensors_pick_one_and_never_merge(a, b, cfs):
    assert U.latest(S, never, api="v1", get=sensors({"a": a, "b": b}), log=never)["cfs"] == cfs


def test_several_sensors_without_their_details_fall_back():
    out, lines = run("v1", legacy_doc(S), sensors({"a": {}}))
    assert out["cfs"] == 2.82 and lines[0].endswith("reason=no-sensor-details")


def fail(u): raise U.V1Error("http-429")


def test_shadow_always_serves_legacy():
    old = U.parse_legacy(legacy_doc(S), S)
    for v1, want in ((lambda u: v1_doc(S), "verdict=agree reason=- delta=0 tsDeltaS=0"), (fail, "reason=v1-failed delta=- tsDeltaS=- v1Error=http-429"),
                     (lambda u: doc(), "reason=v1-empty"), (lambda u: doc(obs("99")), "verdict=disagree reason=value"),
                     (lambda u: 1 / 0, "verdict=not-compared reason=ZeroDivisionError")):
        out, lines = run("shadow", legacy_doc(S), v1)
        assert out == old and len(lines) == 1 and want in lines[0]
    out, lines = run("shadow", None, lambda u: v1_doc(S))
    assert out is None and "verdict=legacy-unavailable" in lines[0]
    out, lines = run("shadow", {"value": {"timeSeries": []}}, lambda u: v1_doc(S))
    assert out is None and "reason=legacy-empty" in lines[0]


@pytest.mark.parametrize("features,reason", [
    ([obs("2.82", t="2026-10-07T19:30:00+00:00")], "v1-older"), ([obs("2.82", t="2026-10-07T21:46:00+00:00")], "v1-newer-than-2h"),
    ([obs("2.82", t="2026-10-07T20:00:00+00:00")], "time-missing-in-v1"), ([obs("2.9", t="2026-10-07T20:00:00+00:00"), obs("3.8")], "-"),
    ([obs("3.9")], "value")])
def test_shadow_rule(features, reason):
    _, lines = run("shadow", legacy_doc(S), lambda u: doc(*features))
    assert f"reason={reason} " in lines[0]


@pytest.mark.parametrize("v1,verdict", [("2010", "agree"), ("2011", "disagree")])      # 0.5 % of 2000 is 10
def test_shadow_tolerance_on_a_big_river(v1, verdict):
    points = U.read_v1(S, lambda u: doc(obs(v1)))
    assert f"verdict={verdict} " in U.shadow_line(S, True, {"cfs": 2000.0, "at": "2026-10-07T15:45:00.000-04:00", "site": S}, points)


class Opener:
    def __init__(self, *answers): self.answers, self.requests = list(answers), []
    def open(self, req, timeout):
        assert timeout == 20
        self.requests.append(req); a = self.answers.pop(0)
        if isinstance(a, Exception): raise a
        return io.BytesIO(a)


def http(code): return urllib.error.HTTPError("https://x", code, "", {}, None)


def test_the_key_is_a_header_and_never_in_the_url(monkeypatch):
    monkeypatch.setenv("USGS_API_KEY", "k3y")
    o = Opener(b"{}")
    assert U.v1_get(U.v1_url(S), opener=o) == {}
    assert o.requests[0].get_header("X-api-key") == "k3y" and "k3y" not in o.requests[0].full_url


def test_the_key_never_leaves_the_api():
    for url in ("https://evil.example/ogcapi", "http://api.waterdata.usgs.gov/x", "https://api.waterdata.usgs.gov.evil.example/", "https://api.waterdata.usgs.gov@evil.example/"):
        with pytest.raises(U.V1Error, match="another-host"):
            U.v1_get(url, opener=Opener())
        with pytest.raises(U.V1Error, match="redirected-away"):
            U._SameHost().redirect_request(urllib.request.Request(U.V1), None, 302, "", {}, url)


def test_the_default_opener_refuses_a_redirect_that_leaves_the_api(monkeypatch):
    sent = []
    class Redirecting(urllib.request.HTTPSHandler):
        def https_open(self, req):
            sent.append(req.full_url)
            head = email.message_from_string("Location: https://evil.example/\n\n")
            r = urllib.response.addinfourl(io.BytesIO(b""), head, req.full_url, 302); r.msg = "Found"
            return r
    real = urllib.request.build_opener
    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: real(urllib.request.ProxyHandler({}), Redirecting, *h))
    with pytest.raises(U.V1Error, match="redirected-away"):
        U.v1_get(U.v1_url(S))
    assert sent == [U.v1_url(S)]


@pytest.mark.parametrize("answers,reason", [([http(429), http(503)], "http-503"), ([http(404)], "http-404"), ([OSError(), TimeoutError()], "unreachable"),
                                            ([b"<html>notice</html>"], "not-json")])
def test_v1_failures(answers, reason):
    o = Opener(*answers)
    with pytest.raises(U.V1Error, match=reason):
        U.v1_get(U.v1_url(S), opener=o, sleep=lambda s: None)
    assert o.answers == []


def test_v1_retries_once():
    assert U.v1_get(U.v1_url(S), opener=Opener(http(429), b'{"a": 1}'), sleep=lambda s: None) == {"a": 1}
