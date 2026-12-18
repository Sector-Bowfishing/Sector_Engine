"""Census run 2 mechanics (Sector_Ops #51, Engine overnight 2026-12-15, Job 4): one state at a time, a separate budget per state,
resumable, per-state outputs and a combined manifest. Synthetic services only (the run 1 test world); no network."""
import datetime as dt
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import lake_gauge_census as G  # noqa: E402
import lake_gauge_census_by_state as S  # noqa: E402
import test_lake_gauge_census as T  # noqa: E402  (the synthetic world, registry and targets of the run 1 tests)


def rules(per_state=10_000):
    return dict(T.RULES_RISE, fetch=dict(T.RULES_RISE["fetch"], maxRequestsPerState=per_state))


def two_states():
    """The synthetic lakes split over two states: AA (1 lake) and BB (2 lakes)."""
    tt = T.targets()
    for l in tt["lakes"]:
        l["state"] = "AA" if l["lakeId"].startswith("Testa") else "BB"
    return tt


def reg(tmp_path):
    """The synthetic Lake Registry, built once per test folder (T.registry_dir refuses an existing folder)."""
    return str(tmp_path / "registry") if (tmp_path / "registry").exists() else T.registry_dir(tmp_path)


def clock():
    return T.NOW


def go(tmp_path, world, per_state=10_000, **kw):
    kw.setdefault("clock", clock)
    return S.run_by_state(rules(per_state), T.DIGEST, str(tmp_path / "out"), T.NOW, registry=reg(tmp_path), transport=world,
                          sleep=lambda s: None, targets_table=two_states(), skip_controls=True, **kw)


# ------------------------------------------------------------------------------------------------------------- rules
def test_the_current_rules_are_refused_because_they_declare_no_per_state_budget():
    with pytest.raises(S.Refusal, match="maxRequestsPerState"):
        S.load_rules_file(G.RULES)
    with pytest.raises(S.Refusal):
        S.per_state(T.RULES_RISE)
    for bad in (0, -5, "100", True, 1.5):
        with pytest.raises(S.Refusal):
            S.per_state(dict(T.RULES, fetch=dict(T.RULES["fetch"], maxRequestsPerState=bad)))


def test_a_rules_file_whose_hash_does_not_match_its_sidecar_is_refused(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(rules()))
    with pytest.raises(S.Refusal, match="no committed hash sidecar"):
        S.load_rules_file(str(p))
    (tmp_path / "r.json.sha256").write_text("0" * 64 + "  r.json\n")
    with pytest.raises(S.Refusal, match="pre-registered"):
        S.load_rules_file(str(p))
    (tmp_path / "r.json.sha256").write_text(G.sha256_file(str(p)) + "  r.json\n")
    r, digest = S.load_rules_file(str(p))
    assert S.per_state(r) == 10_000 and digest == G.sha256_file(str(p))


def test_each_state_runs_under_its_own_budget_and_nothing_else_changes():
    r = rules(250)
    sr = S.state_rules(r)
    assert sr["fetch"]["maxRequests"] == 250 and r["fetch"]["maxRequests"] == T.RULES_RISE["fetch"]["maxRequests"]
    assert {k: v for k, v in sr["fetch"].items() if k != "maxRequests"} == {k: v for k, v in r["fetch"].items() if k != "maxRequests"}


def test_lakes_are_grouped_by_state_in_alphabetical_order():
    g = S.states_of(two_states()["lakes"])
    assert list(g) == ["AA", "BB"] and g["AA"] == ["Testa Reservoir|ZZ"] and len(g["BB"]) == 2


def test_nothing_runs_before_not_before(tmp_path):
    with pytest.raises(S.Refusal, match="may not run before"):
        S.run_by_state(rules(), T.DIGEST, str(tmp_path / "out"), dt.datetime(2026, 11, 27, tzinfo=dt.timezone.utc),
                       targets_table=two_states(), skip_controls=True)


# ------------------------------------------------------------------------------------------------------------- run
def test_every_state_gets_its_own_outputs_and_a_done_record_and_the_manifest_covers_all(tmp_path):
    w = T.World()
    doc = go(tmp_path, w)
    out = tmp_path / "out"
    assert doc["totals"]["byStatus"] == {"DONE": 2} and doc["totals"]["lakesInDoneStates"] == 3
    for st in ("AA", "BB"):
        a = out / "states" / st / "attempt-1"
        assert sorted(os.listdir(a)) == ["attempt.json", "attempt.started.json", "census.json", "census.summary.json",
                                         "requests.jsonl", "robots.json"]
        assert json.loads((a / "attempt.json").read_text())["status"] == "DONE"
        assert json.loads((out / "states" / st / S.DONE).read_text())["attempt"] == 1
        assert json.loads((a / "census.json").read_text())["byState"] == {"state": st, "attempt": 1, "maxRequestsPerState": 10_000}
    m = json.loads((out / "manifest-1.json").read_text())
    assert m["schema"] == S.SCHEMA and set(m["states"]) == {"AA", "BB"} and m["states"]["BB"]["lakesDiscovered"] == 2
    assert m["valuesRead"].startswith("none")


def test_a_second_invocation_skips_done_states_and_sends_no_request(tmp_path):
    w = T.World()
    go(tmp_path, w)
    calls = len(w.calls)
    doc = go(tmp_path, w)
    assert len(w.calls) == calls                                                      # nothing re-fetched
    assert doc["invocation"] == 2 and doc["totals"]["requestsThisInvocation"] == 0
    assert all(r["status"] == "DONE" and not r["ranThisInvocation"] for r in doc["states"].values())
    assert os.path.exists(tmp_path / "out" / "manifest-1.json") and os.path.exists(tmp_path / "out" / "manifest-2.json")


def test_a_state_that_runs_out_does_not_take_the_next_states_budget(tmp_path):
    doc = go(tmp_path, T.World(), per_state=1)
    for st in ("AA", "BB"):                                    # both states were attempted, each with its own single request
        row = doc["states"][st]
        assert row["ranThisInvocation"] and row["status"] != "DONE" and row["requestsThisInvocation"] <= 1
    assert not os.path.exists(tmp_path / "out" / "states" / "AA" / S.DONE)


def test_a_state_that_ran_out_is_resumed_in_a_new_attempt_and_finishes(tmp_path, monkeypatch):
    # The budget is raised between invocations to model a resume in two steps; a real folder is bound to one rules file
    # (test_an_out_folder_is_bound_to_one_run), so the binding check is switched off here only.
    monkeypatch.setattr(S, "check_binding", lambda out, want: None)
    go(tmp_path, T.World(), per_state=1)
    doc = go(tmp_path, T.World())                               # the next invocation, with a budget that covers the state
    assert doc["totals"]["byStatus"] == {"DONE": 2}
    for st in ("AA", "BB"):
        assert doc["states"][st]["attempts"] == [1, 2] and doc["states"][st]["attempt"] == 2
        assert (tmp_path / "out" / "states" / st / "attempt-1" / "census.json").exists()          # the first attempt is kept
    assert json.loads((tmp_path / "out" / "states" / "BB" / S.DONE).read_text())["attempt"] == 2


def test_max_states_stops_after_n_states_and_the_rest_continue_next_time(tmp_path):
    first = go(tmp_path, T.World(), max_states=1)
    assert first["states"]["AA"]["status"] == "DONE" and first["states"]["BB"]["status"] == "NOT_STARTED"
    second = go(tmp_path, T.World())
    assert not second["states"]["AA"]["ranThisInvocation"] and second["states"]["AA"]["attempts"] == [1]
    assert second["states"]["BB"]["ranThisInvocation"] and second["totals"]["byStatus"] == {"DONE": 2}


def test_only_the_named_states_run_and_an_unknown_state_is_refused(tmp_path):
    doc = go(tmp_path, T.World(), states=["BB"])
    assert doc["states"]["BB"]["status"] == "DONE" and doc["states"]["AA"]["status"] == "NOT_STARTED"
    with pytest.raises(S.Refusal, match="ZZ"):
        go(tmp_path, T.World(), states=["ZZ"])


def test_an_error_in_one_state_is_recorded_and_the_next_state_still_runs(tmp_path, monkeypatch):
    real = G.run_census

    def flaky(rules_, digest, fetcher, now, registry, only=None, **kw):
        if only == ["Testa Reservoir|ZZ"]:
            raise RuntimeError("synthetic failure")
        return real(rules_, digest, fetcher, now, registry, only=only, **kw)
    monkeypatch.setattr(G, "run_census", flaky)
    doc = go(tmp_path, T.World())
    assert doc["states"]["AA"]["status"] == "ERROR" and "synthetic failure" in doc["states"]["AA"]["error"]
    rec = json.loads((tmp_path / "out" / "states" / "AA" / "attempt-1" / "attempt.json").read_text())
    assert rec["status"] == "ERROR" and "synthetic failure" in rec["error"]             # an ERROR attempt still leaves its record
    assert doc["states"]["BB"]["status"] == "DONE"


def test_controls_run_once_and_their_disabled_providers_apply_to_every_state(tmp_path, monkeypatch):
    seen = []
    real = G.run_census

    def spy(*a, **kw):
        seen.append(kw.get("disabled"))
        return real(*a, **kw)
    monkeypatch.setattr(G, "run_census", spy)
    out = tmp_path / "out"
    out.mkdir()
    (out / "controls.json").write_text(json.dumps({"disabledByControls": {"cwms": "positive control not rediscovered"}}))
    doc = S.run_by_state(rules(), T.DIGEST, str(out), T.NOW, registry=reg(tmp_path), transport=T.World(),
                         sleep=lambda s: None, targets_table=two_states(), clock=clock)
    assert seen == [{"cwms": "positive control not rediscovered"}] * 2
    aa = json.loads((out / "states" / "AA" / "attempt-1" / "census.json").read_text())
    assert "cwms" in aa["disabledProviders"] and doc["totals"]["states"] == 2


def test_run_census_disabled_argument_is_additive_and_off_by_default(tmp_path):
    w = T.World()
    f = T.fetcher(tmp_path, w)
    res = G.run_census(T.RULES_RISE, T.DIGEST, f, T.NOW, reg(tmp_path), skip_controls=True, targets_table=T.targets(),
                       disabled={"rise": "test"})
    assert res["disabledProviders"].get("rise") == "test"
    base, _, _ = T.run(tmp_path / "b")
    assert "rise" not in base["disabledProviders"]


# ------------------------------------------------------------------------------------------------------------- review round 1
def dead(url, headers):
    raise OSError("network down")


def test_an_outage_never_marks_a_state_done_stops_the_invocation_and_the_next_one_retries(tmp_path):
    doc = go(tmp_path, dead)                                     # every request fails: AA gets no answer at all
    assert doc["states"]["AA"]["status"] == "INCOMPLETE" and doc["states"]["BB"]["status"] == "NOT_STARTED" and not doc["complete"]
    assert "outage" in doc["stopped"]
    rec = json.loads((tmp_path / "out" / "states" / "AA" / "attempt-1" / "attempt.json").read_text())
    assert S.outage(rec) and rec["dataAnswers"] == 0 and any("PROVIDER_FAILED" in g for g in rec["gaps"])
    assert not (tmp_path / "out" / "states" / "AA" / S.DONE).exists()
    w = T.World()
    again = go(tmp_path, w)                                      # the outage is over: the states are run again and finish
    assert len(w.calls) > 0 and again["totals"]["byStatus"] == {"DONE": 2} and again["complete"] and again["stopped"] is None


def test_outage_attempts_never_count_toward_the_cap(tmp_path):
    for _ in range(4):
        go(tmp_path, dead)
    assert S.failed_attempts(str(tmp_path / "out"), "AA") == 0
    assert go(tmp_path, T.World())["totals"]["byStatus"] == {"DONE": 2}


def test_a_partial_outage_cwms_office_down_keeps_the_state_incomplete(tmp_path):
    doc = go(tmp_path, T.World(locations_fail=-1))
    assert all(r["status"] == "INCOMPLETE" for r in doc["states"].values())
    rec = json.loads((tmp_path / "out" / "states" / "BB" / "attempt-1" / "attempt.json").read_text())
    assert any("CWMS_OFFICE_UNAVAILABLE" in g for g in rec["gaps"])


def test_retries_of_a_state_that_keeps_failing_are_capped(tmp_path):
    for _ in range(3):
        go(tmp_path, T.World(locations_fail=-1))                 # the CWMS office stays down; the other providers answer
    out = str(tmp_path / "out")
    assert (S.failed_attempts(out, "AA"), S.stalled_attempts(out, "AA")) == (3, 0)     # AA: fresh USGS answers every night
    assert (S.failed_attempts(out, "BB"), S.stalled_attempts(out, "BB")) == (1, 2)     # BB: USGS came from the cache on nights 2 and 3
    doc = go(tmp_path, T.World())                                # cap 3 (default): AA is given up; BB recovers with the CWMS office
    assert doc["totals"]["byStatus"] == {"GAVE_UP": 1, "DONE": 1}
    fin = json.loads((tmp_path / "out" / "states" / "AA" / S.FINAL).read_text())
    assert fin["status"] == "GAVE_UP" and fin["attempt"] == 3


def test_structural_gaps_do_not_block_done_but_retryable_ones_do():
    lakes = [{"lakeId": "a", "discoveryIncomplete": ["USGS_OGC_TRUNCATED", "PROVIDER_DISABLED:rise", "USGS_BOX_TOO_LARGE"]}]
    assert S.gaps({"lakes": lakes, "errors": [{"stage": "cwms-locations", "error": "pagination cap reached (truncated)"}]}) == []
    assert S.gaps({"lakes": [{"lakeId": "b", "discoveryIncomplete": ["CWMS_TS_UNAVAILABLE:X"]}], "errors": []}) == ["b: CWMS_TS_UNAVAILABLE:X"]
    assert S.gaps({"lakes": [], "errors": [{"stage": "usgs-iv", "error": "HTTP 503"}]}) == ["stage usgs-iv: HTTP 503"]
    assert S.gaps({"lakes": [], "errors": [{"lakeId": "c", "stage": "bound-cwms-coords", "error": "HTTP 503"}]}) == \
        ["c: stage bound-cwms-coords: HTTP 503"]
    assert S.gaps({"lakes": [{"lakeId": "d", "discoveryIncomplete": ["USGS_OGC_PAGE_UNAVAILABLE:HTTP 503"]}], "errors": []}) == \
        ["d: USGS_OGC_PAGE_UNAVAILABLE:HTTP 503"]


def _attempt(out, st, n, **rec):
    d = out / "states" / st / f"attempt-{n}"
    d.mkdir(parents=True)
    (d / "attempt.json").write_text(json.dumps(dict({"state": st, "attempt": n, "failedRequests": 0, "dataAnswers": 5}, **rec)))


def test_budget_exhausted_attempts_count_only_when_they_make_no_progress(tmp_path):
    out = tmp_path / "out"
    _attempt(out, "AA", 1, status="BUDGET_EXHAUSTED", lakesDiscovered=3)
    _attempt(out, "AA", 2, status="BUDGET_EXHAUSTED", lakesDiscovered=7)          # progress: not counted
    assert S.failed_attempts(str(out), "AA") == 0
    _attempt(out, "AA", 3, status="BUDGET_EXHAUSTED", lakesDiscovered=7)          # no progress: counted
    _attempt(out, "AA", 4, status="INCOMPLETE", failedRequests=3, dataAnswers=0, dataCached=0)   # an outage: not counted
    _attempt(out, "AA", 7, status="INTERRUPTED")                                   # Ctrl-C: not counted
    (out / "states" / "AA" / "attempt-5").mkdir()                                  # killed (an interrupt): not counted
    _attempt(out, "AA", 6, status="ERROR")                                         # an error: counted
    assert S.failed_attempts(str(out), "AA") == 2


def test_a_state_whose_lakes_were_not_all_discovered_is_not_done(tmp_path, monkeypatch):
    real = G.run_census

    def short(*a, **kw):
        res = real(*a, **kw)
        res["summary"]["lakesDiscovered"] -= 1
        return res
    monkeypatch.setattr(G, "run_census", short)
    doc = go(tmp_path, T.World())
    assert all(r["status"] == "INCOMPLETE" for r in doc["states"].values())


def test_failed_controls_are_never_saved_and_no_state_runs(tmp_path, monkeypatch):
    out = tmp_path / "out"
    kw = dict(registry=reg(tmp_path), transport=T.World(), sleep=lambda s: None, targets_table=two_states(), clock=clock)
    with pytest.raises(S.ControlsFailed):                          # the synthetic directory has no control lakes: controls fail
        S.run_by_state(rules(), T.DIGEST, str(out), T.NOW, **kw)
    assert not (out / "controls.json").exists() and (out / "controls-failed-1.json").exists() and not (out / "states").exists()

    def boom(census, targets):
        raise RuntimeError("controls body failed")
    monkeypatch.setattr(G, "run_controls", boom)
    with pytest.raises(S.ControlsFailed):
        S.run_by_state(rules(), T.DIGEST, str(out), T.NOW, **kw)
    assert "controls body failed" in json.loads((out / "controls-failed-2.json").read_text())["error"]
    assert not (out / "controls.json").exists() and not (out / ".lock").exists()

    monkeypatch.setattr(G, "run_controls", lambda census, targets: {"results": {}, "disabledByControls": {}})
    doc = S.run_by_state(rules(), T.DIGEST, str(out), T.NOW, **kw)
    assert (out / "controls.json").exists() and doc["totals"]["byStatus"] == {"DONE": 2}


def test_cli_exits_3_when_the_controls_fail(tmp_path, monkeypatch, capsys):
    r = tmp_path / "r.json"
    r.write_text(json.dumps({k: v for k, v in rules().items() if k != "runBinding"}))
    (tmp_path / "r.json.sha256").write_text(G.sha256_file(str(r)) + "  r.json\n")
    monkeypatch.setattr(G, "load_targets", two_states)
    monkeypatch.setattr(G, "REGISTRY_BASE", reg(tmp_path))
    monkeypatch.setattr(S, "run_by_state", lambda *a, **kw: (_ for _ in ()).throw(S.ControlsFailed("CONTROLS FAILED: x")))
    assert S.main(["run", "--rules", str(r), "--out", str(tmp_path / "out")], now=T.NOW) == 3
    assert "CONTROLS FAILED" in capsys.readouterr().err


def test_s7_claims_of_reviewed_lakes_come_from_the_whole_directory(tmp_path, monkeypatch):
    seen = []
    real = G.run_census

    def spy(*a, **kw):
        seen.append(kw.get("claims_from_table"))
        return real(*a, **kw)
    monkeypatch.setattr(G, "run_census", spy)
    go(tmp_path, T.World())
    assert seen == [True, True]
    tg_u = [{"lakeId": "U|AA", "purposes": ["BINDING"], "reviewed": False, "bound": [], "_polys": None}]
    tg_r = [{"lakeId": "R|BB", "purposes": ["INDEPENDENT_TRUTH"], "reviewed": True,
             "bound": [{"provider": "usgs", "station": "1", "series": "62615", "role": "primary"}]}]
    c = {"provider": "usgs", "station": "1", "series": "62615", "class": "POOL", "host": "waterservices.usgs.gov", "lat": 0, "lon": 0,
         "position": {"basis": "OUTLINE", "inside": True, "distanceToOutlineM": 0, "distanceToPointM": 0}, "latest": T.NOW.isoformat(),
         "cadenceMin": 15, "datum": "NAVD88", "capabilityIfBound": "DIRECT_LAKE_GAUGE", "origin": "USGS"}
    alone = G.finalize(T.RULES, tg_u, {"U|AA": [dict(c)]}, {}, T.NOW, {})
    assert alone[0]["candidates"][0]["selection"]["verdict"] != "REJECT"           # state AA alone cannot see BB's claim
    whole = G.finalize(T.RULES, tg_u, {"U|AA": [dict(c)]}, {}, T.NOW, {}, claim_targets=tg_u + tg_r)
    assert whole[0]["candidates"][0]["selection"] == {"verdict": "REJECT", "reasons": ["S7 bound by reviewed lake R|BB"]}


def _cand(verdict, inside, dist, series="S1"):
    return {"provider": "cwms", "station": "SAS", "series": series, "selection": {"verdict": verdict, "reasons": []},
            "position": {"inside": inside, "distanceToOutlineM": dist, "distanceToPointM": dist}}


def test_the_cross_state_s7_pass_gives_a_border_station_to_the_lake_it_is_inside():
    docs = {"GA": {"lakes": [{"lakeId": "Thurmond|GA", "candidates": [_cand("SHORTLIST", False, 900)]}]},
            "SC": {"lakes": [{"lakeId": "Thurmond|SC", "candidates": [_cand("HAND_REVIEW", True, 0)]}]}}
    out = S.cross_state_s7(docs)
    assert out == [{"state": "GA", "lakeId": "Thurmond|GA", "provider": "cwms", "station": "SAS", "series": "S1", "was": "SHORTLIST",
                    "now": "REJECT", "reason": "S7 Thurmond|SC (SC) has this station inside or nearer"}]
    docs["GA"]["lakes"][0]["candidates"][0]["series"] = "S2"                       # different stations: nothing changes
    assert S.cross_state_s7(docs) == []


def test_every_manifest_carries_the_cross_state_s7_file(tmp_path):
    doc = go(tmp_path, T.World())
    s7 = json.loads((tmp_path / "out" / "s7-cross-state-1.json").read_text())
    assert doc["crossStateS7"]["file"] == "s7-cross-state-1.json" and doc["crossStateS7"]["final"] is True
    assert doc["crossStateS7"]["statesCompared"] == ["AA", "BB"] and s7["final"] is True and isinstance(s7["rejected"], list)


def test_a_cached_response_records_its_real_fetch_time_and_expires_after_the_limit(tmp_path):
    w = T.World()
    r = rules()
    url = "https://waterservices.usgs.gov/nwis/site/?format=rdb&sites=1"
    start = T.NOW                                                                  # the invocation's fixed start
    f1 = S.fetcher(r, str(tmp_path / "o"), start, w, lambda s: None, clock=lambda: start + dt.timedelta(hours=10))
    f1.get(url)
    meta = [p for p in (tmp_path / "o" / "cache").iterdir() if p.name.endswith(".meta.json")]
    assert json.loads(meta[0].read_text())["fetchedAt"] == (start + dt.timedelta(hours=10)).isoformat(timespec="seconds")
    n = len(w.calls)
    f2 = S.fetcher(r, str(tmp_path / "o"), start, w, lambda s: None, clock=lambda: start + dt.timedelta(days=2))
    f2.get(url)                                                                    # next night: replayed, with its own fetch time
    assert f2.cache_hits == 1 and len(w.calls) == n + 1 and f2.last_fetched_at == start + dt.timedelta(hours=10)
    f3 = S.fetcher(r, str(tmp_path / "o"), start, w, lambda s: None, clock=lambda: start + dt.timedelta(days=9))
    f3.get(url)                                                                    # past the week's limit: fetched again
    assert f3.cache_hits == 0 and f3.count == 2 and f3.last_fetched_at == start + dt.timedelta(days=9)


def test_an_outage_is_failures_with_no_data_answer_robots_and_registry_answers_do_not_count():
    f = G.Fetcher(rules(), transport=dead, sleep=lambda s: None, now=lambda: T.NOW)
    f.log = [{"url": "https://storage.googleapis.com/sector-lake-registry/registry/lakes.v1.json", "status": 200},
             {"url": "https://waterservices.usgs.gov/robots.txt", "status": 404},              # robots answers
             {"url": "https://waterservices.usgs.gov/nwis/site/?x", "status": 503},            # ...the data path doesn't
             {"url": "https://cwms-data.usace.army.mil/cwms-data/catalog/x", "cacheHit": True, "status": 200}]
    assert S.data_answers(f) == (1, 0, 1)
    assert S.outage({"failedRequests": 1, "dataAnswers": 0, "dataCached": 0})
    cached_only = {"failedRequests": 1, "dataAnswers": 0, "dataCached": 1}           # cached data, nothing fresh: a stall
    assert S.stalled(cached_only) and not S.outage(cached_only) and not S.stalled({"failedRequests": 1, "dataAnswers": 0, "dataCached": 0})
    assert not S.stalled({"failedRequests": 1, "dataAnswers": 1, "dataCached": 1})   # something answered: an ordinary attempt
    f.log.append({"url": "https://waterservices.usgs.gov/nwis/site/?y", "status": 404})
    assert S.data_answers(f) == (1, 1, 1)
    cached = G.Fetcher(rules(), transport=dead, sleep=lambda s: None, now=lambda: T.NOW)
    cached.log = [{"url": "https://waterservices.usgs.gov/robots.txt", "status": 200},
                  {"url": "https://waterservices.usgs.gov/nwis/site/?x", "cacheHit": True, "status": 200}]
    assert S.data_answers(cached) == (0, 0, 1) and not S.outage({"failedRequests": 0, "dataAnswers": 0, "dataCached": 1})


def test_a_data_wide_503_with_robots_answering_stops_the_invocation(tmp_path):
    def down(url, headers):
        return (404, b"") if url.endswith("/robots.txt") else (503, b"")
    doc = go(tmp_path, down)
    assert "outage" in doc["stopped"] and doc["states"]["BB"]["status"] == "NOT_STARTED"
    assert S.failed_attempts(str(tmp_path / "out"), "AA") == 0


STALL = {"status": "INCOMPLETE", "failedRequests": 2, "dataAnswers": 0, "dataCached": 4}


def _run_states(monkeypatch, tmp_path, recs, states="ABCDE", extra=None):
    """run_by_state over one-lake states AA, BB, ... with run_state replaced by `recs` ({state: attempt fields})."""
    ran = []

    def fake(rules_, digest, st, ids, out, *a, **kw):
        n = (S.attempts(out, st) or [0])[-1] + 1
        rec = dict({"state": st, "attempt": n, "requests": 1, "failedRequests": 0, "dataAnswers": 5, "dataCached": 0, "status": "INCOMPLETE",
                    "lakesDiscovered": 1}, **recs.get(st, {}))
        S._write_json_once(os.path.join(S.state_dir(out, st), f"attempt-{n}", "attempt.json"), rec)
        ran.append(st)
        return rec
    monkeypatch.setattr(S, "run_state", fake)
    tt = {"lakes": [{"lakeId": f"L{c}|{c}{c}", "state": c * 2} for c in states], "inputs": {}}
    r = rules()
    r["fetch"].update(extra or {})
    doc = S.run_by_state(r, T.DIGEST, str(tmp_path / "out"), T.NOW, registry=None, targets_table=tt, skip_controls=True, clock=clock)
    return ran, doc


def test_two_stalls_in_a_row_stop_the_invocation_and_count_toward_neither_state(tmp_path, monkeypatch):
    ran, doc = _run_states(monkeypatch, tmp_path, {"BB": STALL, "CC": STALL})
    assert ran == ["AA", "BB", "CC"] and "BB, CC" in doc["stopped"]
    assert doc["states"]["DD"]["status"] == doc["states"]["EE"]["status"] == "NOT_STARTED"
    out = str(tmp_path / "out")
    assert [S.failed_attempts(out, s) for s in ("AA", "BB", "CC")] == [1, 0, 0]
    assert [S.stalled_attempts(out, s) for s in ("AA", "BB", "CC")] == [0, 1, 1]


def test_one_stalled_state_does_not_stop_the_states_after_it(tmp_path, monkeypatch):
    ran, doc = _run_states(monkeypatch, tmp_path, {"BB": STALL, "DD": STALL})          # CC answered in between
    assert ran == ["AA", "BB", "CC", "DD", "EE"] and doc["stopped"] is None


def test_stalled_states_run_last_so_they_never_hold_up_an_untried_state(tmp_path, monkeypatch):
    stuck = {"AA": STALL, "BB": STALL}
    ran, doc = _run_states(monkeypatch, tmp_path, stuck)
    assert ran == ["AA", "BB"] and doc["stopped"]
    ran, doc = _run_states(monkeypatch, tmp_path, stuck)
    assert ran == ["CC", "DD", "EE", "AA", "BB"] and doc["stopped"] is None              # stalled before: no new outage evidence


def test_states_with_fewer_stalls_run_first_and_many_stuck_states_all_advance(tmp_path, monkeypatch):
    out = tmp_path / "out"
    for st, n in (("AA", 3), ("BB", 1), ("CC", 2)):
        for i in range(n):
            _attempt(out, st, i + 1, **STALL)
    ran, doc = _run_states(monkeypatch, tmp_path, {c * 2: STALL for c in "ABC"}, states="ABC")
    assert ran == ["BB", "CC", "AA"] and doc["stopped"] is None


def test_an_interrupted_or_done_attempt_is_never_a_stall(tmp_path, monkeypatch):
    out = tmp_path / "out"
    _attempt(out, "AA", 1, **dict(STALL, status="INTERRUPTED"))
    _attempt(out, "AA", 2, **dict(STALL, status="DONE"))
    _attempt(out, "AA", 3, **STALL)
    assert S.stalled_attempts(str(out), "AA") == 1
    done = dict(STALL, status="DONE")
    ran, doc = _run_states(monkeypatch, tmp_path / "b", {"AA": done, "BB": done})
    assert ran == ["AA", "BB", "CC", "DD", "EE"] and doc["stopped"] is None


def test_a_state_that_keeps_stalling_ends_as_a_visible_gave_up(tmp_path, monkeypatch):
    for _ in range(4):
        ran, doc = _run_states(monkeypatch, tmp_path, {"AA": STALL}, states="A", extra={"maxStalledAttemptsPerState": 4})
        assert ran == ["AA"]
    ran, doc = _run_states(monkeypatch, tmp_path, {"AA": STALL}, states="A", extra={"maxStalledAttemptsPerState": 4})
    assert ran == [] and doc["states"]["AA"]["status"] == "GAVE_UP" and "no fresh provider answer" in doc["states"]["AA"]["why"]
    assert doc["maxStalledAttemptsPerState"] == 4
    assert S.max_stalled(rules()) == S.DEFAULT_MAX_STALLED == 10
    with pytest.raises(S.Refusal, match="maxStalledAttemptsPerState"):
        _run_states(monkeypatch, tmp_path / "x", {}, extra={"maxStalledAttemptsPerState": 0})


def test_nights_of_a_data_wide_outage_never_make_the_tool_give_up_on_a_state(tmp_path, monkeypatch):
    """The review's case, end to end: a first night caches part of the data, then the data paths are down for five nights."""
    go(tmp_path, T.World(cwms_ts_status=503))                    # USGS answered and is cached; CWMS time series are missing

    def down(url, headers):
        return (404, b"") if url.endswith("/robots.txt") else (503, b"")
    nights = [go(tmp_path, down)["stopped"] for _ in range(5)]
    assert nights[0] and not any(nights[1:])                     # both stalled on the first night: later stalls say nothing new
    out = str(tmp_path / "out")
    assert all(S.failed_attempts(out, s) <= 1 for s in ("AA", "BB"))
    assert go(tmp_path, T.World())["totals"]["byStatus"] == {"DONE": 2}


def test_a_4xx_never_finishes_a_state_with_provider_data_missing(tmp_path):
    for status in (403, 400, 404):
        (tmp_path / str(status)).mkdir()
        doc = go(tmp_path / str(status), T.World(cwms_ts_status=status))
        assert doc["states"]["AA"]["status"] == "INCOMPLETE" and not doc["complete"], status
    assert S.gaps({"lakes": [{"lakeId": "a", "discoveryIncomplete": ["CWMS_TS_UNAVAILABLE:X"]}],
                   "errors": [{"lakeId": "a", "stage": "cwms-ts", "error": "HTTP 404"}]}) == ["a: CWMS_TS_UNAVAILABLE:X"]


def test_ctrl_c_is_recorded_as_interrupted_and_never_counts(tmp_path, monkeypatch):
    def interrupted(*a, **kw):
        raise KeyboardInterrupt()
    monkeypatch.setattr(G, "run_census", interrupted)
    for _ in range(4):
        with pytest.raises(KeyboardInterrupt):
            go(tmp_path, T.World())
    rec = json.loads((tmp_path / "out" / "states" / "AA" / "attempt-1" / "attempt.json").read_text())
    assert rec["status"] == "INTERRUPTED" and S.failed_attempts(str(tmp_path / "out"), "AA") == 0
    assert not (tmp_path / "out" / ".lock").exists()


def test_ctrl_c_while_the_outputs_are_written_never_counts(tmp_path, monkeypatch):
    def interrupted(*a, **kw):
        raise KeyboardInterrupt()
    with monkeypatch.context() as m:
        m.setattr(G, "write_outputs", interrupted)
        for _ in range(4):
            with pytest.raises(KeyboardInterrupt):
                go(tmp_path, T.World())
    rec = json.loads((tmp_path / "out" / "states" / "AA" / "attempt-4" / "attempt.json").read_text())
    assert rec["status"] == "INTERRUPTED" and S.failed_attempts(str(tmp_path / "out"), "AA") == 0
    assert go(tmp_path, T.World())["totals"]["byStatus"] == {"DONE": 2}


@pytest.mark.parametrize("after_link, error", [(False, KeyboardInterrupt), (True, KeyboardInterrupt), (False, OSError), (True, OSError)])
def test_a_failure_around_the_done_record_never_leaves_a_done_status_without_it(tmp_path, monkeypatch, after_link, error):
    real = S._write_json_once

    def broken(path, obj):
        if path.endswith(S.DONE):
            if after_link:
                real(path, obj)
            raise error("simulated")
        return real(path, obj)
    with monkeypatch.context() as m:
        m.setattr(S, "_write_json_once", broken)
        with pytest.raises(error):
            go(tmp_path, T.World())
    sd = tmp_path / "out" / "states" / "AA"
    status = json.loads((sd / "attempt-1" / "attempt.json").read_text())["status"]
    assert (sd / S.DONE).exists() == after_link
    assert status == ("DONE" if after_link else "INTERRUPTED" if error is KeyboardInterrupt else "ERROR")
    assert go(tmp_path, T.World())["totals"]["byStatus"] == {"DONE": 2}


def test_an_ogc_site_is_classified_at_its_own_fetch_time_not_the_last_one(tmp_path, monkeypatch):
    """Two sites whose latest date is the same: in the future when the first was read, in the past when the second was. Only the
    first is a plan series; judging both at the end of the lake would miss it."""
    later = T.NOW + dt.timedelta(days=5)
    f = G.Fetcher(T.RULES_RISE, out=str(tmp_path / "o"), transport=T.World(), sleep=lambda s: None, now=lambda: T.NOW, wall=lambda: later)
    census = G.Census(T.RULES_RISE, f, T.NOW, "ogc")
    census.per_state_mode = True
    lake = dict(next(l for l in T.targets()["lakes"] if l["lakeId"].startswith("Testa")))
    end = (T.NOW + dt.timedelta(days=3)).date().isoformat()

    def row(site, at):
        return {"site": site, "name": "TEST RESERVOIR", "lat": lake["lat"], "lon": lake["lon"], "param": "62614", "siteType": "LK",
                "altDatum": None, "dataTypes": {"dv": {"begin": "2000-01-01", "end": end}}, "ogc": True, "_fetchedAt": at}
    monkeypatch.setattr(census, "_usgs_ogc", lambda box, lk: [row("1", T.NOW), row("2", later)])
    monkeypatch.setattr(census, "_t", lambda: later)
    assert [c["class"] for c in census.usgs(lake)] == ["RULE_CURVE", "POOL"]


def test_on_the_ogc_path_each_site_is_judged_at_its_own_metadata_fetch(tmp_path):
    ticks = iter(T.NOW + dt.timedelta(minutes=i) for i in range(100_000))
    f = G.Fetcher(T.RULES_RISE, out=str(tmp_path / "o"), transport=T.World(iv_status=503, ws_status=404), sleep=lambda s: None,
                  now=lambda: T.NOW, wall=lambda: next(ticks))
    res = G.run_census(T.RULES_RISE, T.DIGEST, f, T.NOW, reg(tmp_path), skip_controls=True, targets_table=T.targets(),
                       per_state_mode=True)
    multi = [u for u in ([c for c in l["candidates"] if c["provider"] == "usgs"] for l in res["lakes"]) if len({c["station"] for c in u}) > 1]
    assert multi                                                                   # a lake with two USGS sites on the OGC path
    for u in multi:                                                                # each site: its own metadata fetch time
        assert len({c["fetchedAt"] for c in u}) == len({c["station"] for c in u})


def test_the_run_binding_covers_registry_api_and_evidence_and_accepts_tuple_keys():
    tt = two_states()
    base = S.binding(rules(), T.DIGEST, tt, "reg-a", "auto", None)
    assert S.binding(rules(), T.DIGEST, tt, "reg-b", "auto", None) != base
    ev = {G.series_key("cwms", "LRP", "S.Elev.Inst.1Hour.0.OBS"): {"provider": "cwms", "series": "S.Elev.Inst.1Hour.0.OBS"}}
    assert S.binding(rules(), T.DIGEST, tt, "reg-a", "auto", ev)["evidenceSha256"] != base["evidenceSha256"]


def test_the_controls_use_the_injected_clock(tmp_path, monkeypatch):
    seen = []
    real = S.fetcher

    def spy(*a, **kw):
        seen.append(a[5] if len(a) > 5 else kw.get("clock"))
        return real(*a, **kw)
    monkeypatch.setattr(S, "fetcher", spy)
    monkeypatch.setattr(G, "run_controls", lambda census, targets: {"results": {}, "disabledByControls": {}})
    S.run_by_state(rules(), T.DIGEST, str(tmp_path / "out"), T.NOW, registry=reg(tmp_path), transport=T.World(),
                   sleep=lambda s: None, targets_table=two_states(), clock=clock)
    assert seen and all(c is clock for c in seen)                                  # controls and both states


def test_selection_measures_s4_from_the_fetch_time_of_a_replayed_response():
    tg = [{"lakeId": "U|ZZ", "purposes": ["BINDING"], "reviewed": False, "bound": [], "_polys": None}]
    c = {"provider": "usgs", "station": "1", "series": "62615", "class": "POOL", "host": "waterservices.usgs.gov", "lat": 0, "lon": 0,
         "position": {"basis": "OUTLINE", "inside": True, "distanceToOutlineM": 0, "distanceToPointM": 0},
         "latest": (T.NOW - dt.timedelta(hours=7)).isoformat(), "cadenceMin": 15, "datum": "NAVD88",
         "capabilityIfBound": "DIRECT_LAKE_GAUGE", "origin": "USGS"}
    later = T.NOW + dt.timedelta(days=5)                                           # judged five days after the response was read
    frozen = G.finalize(T.RULES, tg, {"U|ZZ": [dict(c)]}, {}, later, {})[0]["candidates"][0]
    stamped = G.finalize(T.RULES, tg, {"U|ZZ": [dict(c, fetchedAt=T.NOW.isoformat())]}, {}, later, {})[0]["candidates"][0]
    assert frozen["selection"]["verdict"] == "REJECT" and any("S4 not live" in w for w in frozen["selection"]["reasons"])
    assert stamped["liveByS4"] is True and not any("S4" in w for w in stamped["selection"]["reasons"])


class _Pages:
    """A fetcher stub for _ogc_pages: page 1 answers with a next link, page 2 with `status`."""

    def __init__(self, status):
        self.status, self.n, self.last_fetched_at = status, 0, T.NOW

    def get(self, url, params=None, **kw):
        self.n += 1
        if self.n == 1:
            return 200, json.dumps({"features": [], "links": [{"rel": "next", "href": "https://api.waterdata.usgs.gov/p2"}]}).encode()
        return self.status, b""


def test_a_failed_later_ogc_page_is_a_retryable_code_in_per_state_mode_only():
    lake = {"lakeId": "a"}
    for mode, code in ((False, "USGS_OGC_TRUNCATED"), (True, "USGS_OGC_PAGE_UNAVAILABLE:HTTP 503")):
        c = G.Census(T.RULES_RISE, _Pages(503), T.NOW, "auto")
        c.per_state_mode = mode
        c._ogc_pages("https://api.waterdata.usgs.gov/x", {}, lake)
        assert c.incomplete == {"a": [code]}
        assert c.errors == ([{"lakeId": "a", "stage": "usgs-ogc-page", "page": 2, "error": "HTTP 503"}] if mode else [])


def test_cross_state_best_counts_a_station_bound_to_another_states_lake():
    bound = dict(_cand("HAND_REVIEW", True, 0), boundToThisLake=True)
    bound.pop("selection")
    docs = {"GA": {"lakes": [{"lakeId": "A|GA", "candidates": [_cand("SHORTLIST", False, 900)]}]},
            "SC": {"lakes": [{"lakeId": "B|SC", "candidates": [bound]}]}}
    assert [r["lakeId"] for r in S.cross_state_s7(docs)] == ["A|GA"]


def test_each_candidate_is_judged_at_its_own_fetch_time_not_the_frozen_start(tmp_path):
    early = dict(T.RULES_RISE, notBefore="2026-11-29T00:00:00Z")
    start = T.NOW - dt.timedelta(hours=17)          # the invocation started 17 h before the gauge's latest reading (05:00Z)
    series = "TestA.Elev.Inst.1Hour.0.Raw-DCP"

    def census(mode):
        f = G.Fetcher(early, out=str(tmp_path / mode), transport=T.World(), sleep=lambda s: None, now=lambda: start,
                      wall=lambda: T.NOW)               # ...and this state was read at T.NOW, 7 h after that reading
        res = G.run_census(early, T.DIGEST, f, start, reg(tmp_path), skip_controls=True, targets_table=T.targets(),
                           per_state_mode=(mode == "run2"))
        return T.cand(T.lake(res, "Testa Reservoir|ZZ"), "cwms", series)
    frozen, run2 = census("run1"), census("run2")
    assert frozen["class"] == "RULE_CURVE" and "fetchedAt" not in frozen          # run 1: a "future" latest, so a plan series
    assert run2["class"] != "RULE_CURVE" and run2["fetchedAt"] == T.NOW.isoformat(timespec="seconds")
    assert run2["liveByS4"] is True and run2["ageHours"] == 7.0


def test_with_an_advancing_clock_every_candidate_carries_its_fetch_time(tmp_path):
    ticks = iter(T.NOW + dt.timedelta(minutes=i) for i in range(100_000))
    doc = go(tmp_path, T.World(), clock=lambda: next(ticks))
    assert doc["totals"]["byStatus"] == {"DONE": 2}
    res = json.loads((tmp_path / "out" / "states" / "BB" / "attempt-1" / "census.json").read_text())
    cands = [c for l in res["lakes"] for c in l["candidates"]]
    assert cands and all(c.get("fetchedAt") for c in cands)                       # every provider's candidates are stamped
    stamps = [c["fetchedAt"] for c in cands]
    assert len(set(stamps)) > 1
    iv = [c for c in cands if str(c.get("latestBasis", "")).startswith("IV time stamps")]
    rest = [c for c in cands if c not in iv]
    if iv and rest:                                                               # IV is read after discovery: a later stamp
        assert min(c["fetchedAt"] for c in iv) > max(c["fetchedAt"] for c in rest)


def test_a_cached_body_without_a_fetch_time_is_replayed_by_run_1_but_not_under_an_age_limit(tmp_path):
    w = T.World()
    url = "https://waterservices.usgs.gov/nwis/site/?format=rdb&sites=1"
    T.fetcher(tmp_path, w).get(url)
    for p in (tmp_path / "out" / "cache").glob("*.meta.json"):
        p.unlink()
    f = T.fetcher(tmp_path, w)
    f.get(url)
    assert f.cache_hits == 1                                                       # run 1 (no limit): unchanged
    g = S.fetcher(rules(), str(tmp_path / "out"), T.NOW, w, lambda s: None, clock=clock)
    g.get(url)
    assert g.cache_hits == 0


def test_cache_writes_are_atomic(tmp_path, monkeypatch):
    w = T.World()
    url = "https://waterservices.usgs.gov/nwis/site/?format=rdb&sites=1"
    T.fetcher(tmp_path, w).get(url)
    cache = tmp_path / "out" / "cache"
    assert not [p for p in cache.iterdir() if ".tmp-" in p.name]
    real = G.os.replace

    def killed(src, dst):
        raise RuntimeError("killed mid-write")
    monkeypatch.setattr(G.os, "replace", killed)
    url2 = "https://waterservices.usgs.gov/nwis/site/?format=rdb&sites=2"
    with pytest.raises(RuntimeError, match="killed"):
        T.fetcher(tmp_path, w).get(url2)
    monkeypatch.setattr(G.os, "replace", real)
    key = G.sha256_bytes((url2 + "|").encode())
    assert not (cache / key).exists()                                              # never a partial body under the real name


def test_the_manifest_uses_the_cross_state_pass_and_numbers_never_collide(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "s7-cross-state-1.json").write_text("{}")                               # left by a kill before manifest-1
    row = {"state": "AA", "lakeId": "x", "was": "SHORTLIST", "now": "REJECT"}
    monkeypatch.setattr(S, "cross_state_s7", lambda docs: [row] if docs else [])
    doc = go(tmp_path, T.World())
    assert doc["invocation"] == 2 and (out / "manifest-2.json").exists() and doc["crossStateS7"]["rejected"] == 1
    assert json.loads((out / "s7-cross-state-2.json").read_text())["rejected"] == [row]


def test_a_truncated_done_record_is_set_aside_and_the_state_runs_again(tmp_path):
    go(tmp_path, T.World())
    done = tmp_path / "out" / "states" / "AA" / S.DONE
    done.write_text('{"state": "AA", "att')
    doc = go(tmp_path, T.World())
    assert doc["states"]["AA"]["ranThisInvocation"] and doc["states"]["AA"]["status"] == "DONE"
    assert json.loads(done.read_text())["attempt"] == 2
    assert list((tmp_path / "out" / "states" / "AA").glob(S.DONE + ".unreadable-*"))


def test_state_attempts_share_one_cache(tmp_path):
    go(tmp_path, T.World())
    for st in ("AA", "BB"):
        (tmp_path / "out" / "states" / st / S.DONE).unlink()
    w = T.World()
    doc = go(tmp_path, w)
    second = json.loads((tmp_path / "out" / "states" / "BB" / "attempt-2" / "attempt.json").read_text())
    first = json.loads((tmp_path / "out" / "states" / "BB" / "attempt-1" / "attempt.json").read_text())
    assert second["cacheHits"] > 0 and second["requests"] < first["requests"] and doc["totals"]["byStatus"] == {"DONE": 2}
    assert not list((tmp_path / "out" / "states").glob("*/cache"))


def test_an_out_folder_is_bound_to_one_run(tmp_path):
    go(tmp_path, T.World())
    assert json.loads((tmp_path / "out" / "run.json").read_text())["rulesSha256"] == T.DIGEST
    with pytest.raises(S.Refusal, match="belongs to another run"):
        go(tmp_path, T.World(), per_state=5_000)                                  # other rules content
    other = two_states()
    other["inputs"] = {"synthetic": "y"}
    with pytest.raises(S.Refusal, match="belongs to another run"):
        S.run_by_state(rules(), T.DIGEST, str(tmp_path / "out"), T.NOW, registry=reg(tmp_path), transport=T.World(),
                       sleep=lambda s: None, targets_table=other, skip_controls=True, clock=clock)
    with pytest.raises(S.Refusal, match="belongs to another run"):
        go(tmp_path, T.World(), usgs_api="ogc")                                    # another USGS API
    assert not (tmp_path / "out" / ".lock").exists()


def test_one_invocation_per_folder(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / ".lock").write_text("{}")
    with pytest.raises(S.Refusal, match="another invocation"):
        go(tmp_path, T.World())


def test_an_empty_states_list_and_a_lake_without_a_state_are_refused(tmp_path, capsys):
    with pytest.raises(S.Refusal, match="names no state"):
        go(tmp_path, T.World(), states=[])
    tt = two_states()
    tt["lakes"][0]["state"] = None
    with pytest.raises(S.Refusal, match="two-letter state"):
        S.states_of(tt["lakes"])
    with pytest.raises(SystemExit):
        S.main(["run", "--rules", "r.json", "--out", "o", "--states"])


# ------------------------------------------------------------------------------------------------------------- cli
def test_cli_plan_refuses_the_current_rules_and_status_reads_the_latest_manifest(tmp_path, capsys):
    assert S.main(["plan", "--rules", G.RULES]) == 2
    assert "maxRequestsPerState" in capsys.readouterr().err
    go(tmp_path, T.World())
    assert S.main(["status", "--out", str(tmp_path / "out")]) == 0
    assert json.loads(capsys.readouterr().out)["byStatus"] == {"DONE": 2}
