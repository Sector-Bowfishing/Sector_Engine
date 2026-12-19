"""Census run 3 as registered (LGC-2026-12-19.1, USGS only): the rules against runs 1 and 2, and the run bound to the shared ledger with the #51 trail.
Synthetic services and a synthetic #51 only; no network."""
import datetime as dt
import json
import os
import sys
import urllib.parse

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import lake_gauge_census as G  # noqa: E402
import lake_gauge_census_by_state as S  # noqa: E402
import protocol_run_ledger as PRL  # noqa: E402
import test_lake_gauge_census as T  # noqa: E402
from test_lake_gauge_census_by_state import two_states  # noqa: E402

RULES, DIGEST = S.load_registered()
NOW = dt.datetime(2026, 12, 19, 6, 0, tzinfo=dt.timezone.utc)
RUN2, _ = S.load_rules_file(S.RULES.replace(S.RULES_ID, "LGC-2026-12-18.1"))
CWMS_HOST = "cwms-data.usace.army.mil"
SHA = open(S.RULES + ".sha256", encoding="utf-8").read().split()[0]


# ------------------------------------------------------------------------------------------------------------- the registration
def test_the_registration_hash_is_fixed():
    assert DIGEST == SHA == G.sha256_file(S.RULES) and RULES["rulesId"] == S.RULES_ID


def test_every_rule_that_decides_a_result_is_run_1s_word_for_word():
    """Run 1's result was known when these rules were written, so nothing that decides a verdict may differ."""
    for k in ("purposes", "excludedSources", "usgs", "cwms", "classification", "selection", "independence", "bindingReview", "labels"):
        assert RULES[k] == T.RULES[k], k
    text = RULES["changesFromRun1"]["unchanged"]
    assert all(k in text for k in ("selection", "independence", "classification", "bindingReview"))


def test_run_3_is_run_2_without_cwms_and_nothing_else():
    fetch_texts = {"neverHosts", "neverHostsNote", "maxRequestsPerStateBasis", "cwmsOfficeFailures", "queryEncoding", "passes", "usgsSiteFormat"}
    assert {k for k in set(RULES) | set(RUN2) if RULES.get(k) != RUN2.get(k)} == {
        "rulesId", "title", "registeredAt", "registeredBefore", "notBefore", "scope", "hosts", "fetch", "publication", "controls", "summaryCounts",
        "runBinding", "recordedDisabledProviders", "approval", "changesFromRun1", "changesFromRun2", "previousRun"}
    assert {k for k in set(RULES["fetch"]) | set(RUN2["fetch"]) if RULES["fetch"].get(k) != RUN2["fetch"].get(k)} == fetch_texts
    assert RULES["fetch"]["neverHosts"] == RUN2["fetch"]["neverHosts"] + [CWMS_HOST]
    assert {k for k in RULES["scope"] if RULES["scope"][k] != RUN2["scope"][k]} == {"countsAtRegistration"}
    assert dict(RULES["hosts"], **{CWMS_HOST: RUN2["hosts"][CWMS_HOST]}) == RUN2["hosts"] and CWMS_HOST not in RULES["hosts"]
    for k in ("runBinding", "publication"):
        assert json.loads(json.dumps(RUN2[k]).replace(RUN2["rulesId"], S.RULES_ID)) == RULES[k], k
    off = dict(RULES["recordedDisabledProviders"])
    assert off.pop("cwms")["code"] == "ROBOTS_DISALLOWED" and off == RUN2["recordedDisabledProviders"]
    assert RULES["previousRun"]["sha256"] == G.sha256_file(S.RULES.replace(S.RULES_ID, RUN2["rulesId"]))


def test_finished_run_2_cannot_be_run_again(env, tmp_path):
    old = S.RULES.replace(S.RULES_ID, RUN2["rulesId"])
    with pytest.raises(S.Refusal, match="not the current registration"):
        S.load_registered(old)
    assert S.main(["run", "--rules", old, "--out", str(tmp_path / "free")], now=NOW) == 2


def test_the_usgs_ogc_api_is_never_contacted():
    assert "api.waterdata.usgs.gov" in RULES["fetch"]["neverHosts"] and "api.waterdata.usgs.gov" not in RULES["hosts"]
    assert RULES["runBinding"]["fixedArguments"]["usgsApi"] == "waterservices"
    assert set(T.RULES["hosts"]) - set(RULES["hosts"]) == {"api.waterdata.usgs.gov", CWMS_HOST} and set(RULES["hosts"]) <= set(T.RULES["hosts"])


def test_the_budget_covers_the_real_directory():
    lakes = G.load_targets()["lakes"]
    groups = S.states_of(lakes)
    assert S.per_state(RULES) == 3000 == RULES["fetch"]["maxRequests"]
    assert RULES["coverageArithmetic"]["directoryLakeCount"] == 648 and sum(map(len, groups.values())) == len(lakes)
    assert max(map(len, groups.values())) * 79 < S.per_state(RULES)      # even at run 1's cost per lake, refused requests included


# ------------------------------------------------------------------------------------------------------------- the bound run
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError("real gh reached")))
    monkeypatch.setattr(G, "load_targets", two_states)
    monkeypatch.setattr(G, "CONTROLS", T.SYN_CONTROLS)
    root = tmp_path / "Sector Research" / "lake-brain"
    root.mkdir(parents=True)
    issue = T.FakeIssue()
    monkeypatch.setattr(G, "open_ledger", lambda rules, digest: PRL.Ledger(root, rules["rulesId"], digest,
                                                                         result_steps=G.RESULT_STEPS, gh=lambda p: issue(p)))
    return {"issue": issue, "base": os.path.join(str(root.resolve()), "gauge-census", S.RULES_ID), "naps": [],
            "ledger": lambda: G.open_ledger(RULES, DIGEST)}


def cli(env, cmd, world=None, now=NOW):
    return S.main([cmd], now=now, transport=world or T.World(), sleep=env["naps"].append, poster=env["issue"].post)


def ready(env, world=None):
    assert cli(env, "anchor") == 0 and cli(env, "controls", world) == 0
    return env


def statuses(env, step):
    return [e["status"] for e in env["ledger"]().entries() if e["step"] == step]


def combined(env):
    return json.load(open(os.path.join(env["base"], "combined.summary.json")))


def test_the_full_trail(env):
    w = T.World()
    ready(env, w)
    assert cli(env, "census", w) == 0 and cli(env, "confirm-result") == 0
    assert statuses(env, "controls") == ["STARTED", "COMPLETED"]
    assert statuses(env, "census") == ["STARTED", "START_CONFIRMED", "OUTPUTS_RECORDED", "COMPLETED", "RESULT_CONFIRMED"]
    assert [c["body"].split()[1] for c in env["issue"].comments] == ["anchor:", "start:", "result:"]
    assert not any("Owner" in c["body"] for c in env["issue"].comments)
    led = env["ledger"]()
    done = led.require("census", "all")
    assert done["counted"] is True and done["result"]["statesByStatus"] == {"DONE": 2} and done["result"]["lakesInStatesNotDone"] == 0
    assert set(done["outputs"]) == {"run.json", "controls.json", "combined.summary.json", "manifest-1.json", "s7-cross-state-1.json", "states"}
    assert done["outputs"]["states"] == G.tree(os.path.join(env["base"], "states"))
    assert led.audit(check_external=True)["findings"] == []
    hosts = {urllib.parse.urlsplit(u).hostname for u in w.calls}
    assert hosts <= set(RULES["hosts"]) and not hosts & {"api.waterdata.usgs.gov", CWMS_HOST, "data.usbr.gov", "www.tva.com"}
    ctl = json.load(open(os.path.join(env["base"], "controls.json")))
    assert set(ctl["disabledByRule"]) == {"cwms", "rise"} and ctl["disabledByControls"] == {}
    assert [r["found"] for r in ctl["results"]["usgs"]] and all(r["found"] for r in ctl["results"]["usgs"])
    s = combined(env)["summary"]
    codes = s["binding"]["incompleteCodesAllLakes"]
    assert codes["PROVIDER_DISABLED"] == len(two_states()["lakes"]) and s["binding"]["noCandidate"] == 0
    states = os.path.join(env["base"], "states")
    docs = [json.load(open(os.path.join(states, st, "attempt-1", "census.json"))) for st in sorted(os.listdir(states))]
    assert {c["provider"] for d in docs for l in d["lakes"] for c in l["candidates"]} == {"usgs"}
    assert combined(env)["summary"]["binding"]["lakes"] == sum("BINDING" in l["purposes"] for l in two_states()["lakes"])


def test_run_is_refused_for_registered_rules(env, tmp_path, capsys):
    assert S.main(["run", "--rules", S.RULES, "--out", str(tmp_path / "free")], now=NOW) == 2
    assert "bound to the run ledger" in capsys.readouterr().err and not (tmp_path / "free").exists()


def test_the_order_is_anchor_then_controls_then_census(env):
    w = T.World()
    assert cli(env, "controls", w) == 2                                     # no anchor yet
    assert cli(env, "anchor") == 0
    assert cli(env, "census", w) == 2                                       # no controls yet
    assert w.calls == [] and statuses(env, "census") == [] and "STARTED" not in statuses(env, "controls")
    assert cli(env, "controls", w, now=NOW - dt.timedelta(minutes=1)) == 2    # before notBefore
    assert w.calls == []
    assert cli(env, "controls", w) == 0 and cli(env, "controls", w) == 2      # once only
    assert cli(env, "census", w) == 0 and cli(env, "census", w) == 2
    assert len([c for c in env["issue"].comments if c["body"].startswith("Run start:")]) == 1


def test_failed_controls_are_tried_again_then_end_the_rules_id(env):
    assert cli(env, "anchor") == 0
    assert cli(env, "controls", T.World(ws_status=500)) == 3
    assert env["naps"].count(RULES["fetch"]["passWaitSeconds"]) == RULES["fetch"]["controlsMaxTries"] - 1
    led = env["ledger"]()
    out = next(e for e in led.entries() if e["step"] == "controls" and e["status"] == "COMPLETED")["outputs"]
    assert "controls.json" not in out and {"controls-failed-3.json", "controls-requests-3.jsonl"} <= set(out)
    assert cli(env, "controls") == 2 and cli(env, "census") == 2 and statuses(env, "census") == []


def test_an_unexpected_empty_answer_fails_the_controls_before_the_census(env):
    class Changed(T.World):
        def __call__(self, url, headers):
            st, body = super().__call__(url, headers)
            return (404, b"<html>Not Found</html>") if st == 404 and "bBox=-159" in url else (st, body)
    assert cli(env, "anchor") == 0 and cli(env, "controls", Changed()) == 3
    res = json.load(open(os.path.join(env["base"], "controls-failed-1.json")))
    assert res["requestControlsFailed"][0].startswith("empty area: HTTP 404") and res["results"]["usgs"][0]["found"] is True
    assert cli(env, "census") == 2 and statuses(env, "census") == []


def test_a_dead_time_stamp_service_fails_the_controls_before_the_census(env):
    w = T.World(iv_status=400)
    assert cli(env, "anchor") == 0 and cli(env, "controls", w) == 3
    assert json.load(open(os.path.join(env["base"], "controls-failed-1.json")))["requestControlsFailed"] == ["usgs-iv: HTTP 400"]
    assert any("sites=03012520" in u for u in w.calls) and T.SENTINEL not in open(os.path.join(env["base"], "controls-failed-1.json")).read()


def test_a_changed_controls_file_is_refused(env):
    ready(env)
    with open(os.path.join(env["base"], "controls.json"), "a") as fh:
        fh.write(" ")
    assert cli(env, "census") == 2 and statuses(env, "census") == []


class Flaky(T.World):
    """WaterServices answers 503 until `sleeps` pass waits have gone by."""

    def __init__(self, env, waits):
        super().__init__()
        self.env, self.waits = env, waits

    def __call__(self, url, headers):
        down = self.env["naps"].count(RULES["fetch"]["passWaitSeconds"]) < self.waits
        if down and "/nwis/site/" in url:
            self.calls.append(url)
            return 503, b""
        return super().__call__(url, headers)


def test_a_failed_pass_is_followed_by_another_in_the_same_attempt(env):
    ready(env)
    assert cli(env, "census", Flaky(env, 1)) == 0
    res = env["ledger"]().require("census", "all")["result"]
    assert res["passes"] == 2 and res["statesByStatus"] == {"DONE": 2}
    assert statuses(env, "census")[0] == "STARTED" and statuses(env, "census").count("STARTED") == 1


def test_usgs_down_for_the_whole_run_is_waited_out_then_reported_and_no_lake_is_a_result(env):
    ready(env)
    assert cli(env, "census", Flaky(env, 10 ** 6)) == 0
    res = env["ledger"]().require("census", "all")["result"]
    assert res["passes"] == RULES["fetch"]["maxPasses"] and "DONE" not in res["statesByStatus"]
    assert res["lakesInDoneStates"] == 0 and res["lakesInStatesNotDone"] == 3
    assert combined(env)["summary"]["binding"]["lakes"] == 0


def test_one_state_usgs_never_answers_does_not_hold_up_the_states_after_it(env):
    """With CWMS off, a state whose USGS requests all fail looks like an outage and ends the pass; the next pass must start elsewhere."""
    ready(env)
    first, *rest = sorted(S.states_of(two_states()["lakes"]))

    class OneStateDown(T.World):
        def __call__(self, url, headers):
            tries = S.attempts(env["base"], first)           # the state's attempt is open: started, and attempt.json not written yet
            if tries and "waterservices" in url and not url.endswith("robots.txt") and \
                    S.attempt_record(env["base"], first, tries[-1])["status"] == "KILLED":
                self.calls.append(url)
                return 503, b""
            return super().__call__(url, headers)
    assert cli(env, "census", OneStateDown()) == 0
    doc = S.latest_manifest(env["base"])
    assert doc["states"][first]["status"] != "DONE" and all(doc["states"][st]["status"] == "DONE" for st in rest)
    assert S.attempts(env["base"], rest[0]) == [1] and S.outage_attempts(env["base"], first) == RULES["fetch"]["maxPasses"]


class Maintenance(T.World):
    """WaterServices answers the matching site requests with HTTP 200 and something that is not a site table, until `until()`."""

    def __init__(self, body, match, until):
        super().__init__()
        self.body, self.match, self.until = body, match, until

    def __call__(self, url, headers):
        if "/nwis/site/" in url and self.match in url and not self.until():
            self.calls.append(url)
            return 200, self.body
        return super().__call__(url, headers)


@pytest.mark.parametrize("body", [b"<html>maintenance</html>", b"", b"# a comment only\n"])
@pytest.mark.parametrize("match", ["bBox=", "sites="])
def test_a_200_that_is_not_a_site_table_is_a_failure_and_is_fetched_again(env, body, match):
    ready(env)
    waited = lambda: RULES["fetch"]["passWaitSeconds"] in env["naps"]  # noqa: E731
    assert cli(env, "census", Maintenance(body, match, waited)) == 0
    res = env["ledger"]().require("census", "all")["result"]
    assert res["passes"] == 2 and res["statesByStatus"] == {"DONE": 2}


def test_a_200_that_is_never_a_site_table_ends_with_no_result(env):
    ready(env)
    assert cli(env, "census", Maintenance(b"<html>maintenance</html>", "bBox=", lambda: False)) == 0
    res = env["ledger"]().require("census", "all")["result"]
    assert res["passes"] == RULES["fetch"]["maxPasses"] and "DONE" not in res["statesByStatus"]      # waited out like a 503 outage
    assert res["lakesInDoneStates"] == 0


def test_a_site_table_with_no_rows_is_an_answer():
    assert G.is_usgs_site_rdb(b"# header\nagency_cd\tsite_no\n5s\t15s\n") and not G.is_usgs_site_rdb(b"<html>\tsite_no</html>")


def test_the_passes_end_at_max_passes(env, monkeypatch):
    ready(env)
    seen = []
    doc = {"states": {"AA": {"status": "NOT_STARTED", "lakesTargeted": 1}}, "totals": {"byStatus": {"NOT_STARTED": 1}}}
    monkeypatch.setattr(S, "run_by_state", lambda *a, **k: seen.append(1) or doc)
    got, n = S.census_passes(RULES, DIGEST, env["base"], lambda: NOW, "r", "waterservices", two_states(), sleep=env["naps"].append)
    assert got is doc and n == len(seen) == RULES["fetch"]["maxPasses"]


def test_a_stopped_census_is_terminal(env, monkeypatch):
    ready(env)
    real = S.run_by_state
    monkeypatch.setattr(S, "run_by_state", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        cli(env, "census")
    monkeypatch.setattr(S, "run_by_state", real)
    assert statuses(env, "census") == ["STARTED", "START_CONFIRMED"] and cli(env, "census") == 2


def test_a_failed_read_of_51_at_the_end_does_not_lose_the_run(env, monkeypatch):
    ready(env)
    fails = {"n": 2}
    real = PRL.Ledger.complete

    def flaky(self, *a, **k):
        if fails["n"]:
            fails["n"] -= 1
            raise PRL.LedgerRefusal("gh api repos/x failed (exit 1): network; the step is refused")
        return real(self, *a, **k)
    monkeypatch.setattr(PRL.Ledger, "complete", flaky)
    assert cli(env, "census") == 0 and env["ledger"]().require("census", "all")["counted"] is True
    with pytest.raises(PRL.LedgerRefusal, match="REPEAT"):                     # any other refusal is raised at once
        S._patient(lambda: (_ for _ in ()).throw(PRL.LedgerRefusal("REPEAT: x")), env["naps"].append)


def test_the_combined_summary_applies_the_cross_state_rule(tmp_path, monkeypatch):
    def cand(dist):
        return {"provider": "usgs", "station": "1", "series": "62615", "class": "POOL", "capabilityIfBound": "DIRECT_LAKE_GAUGE",
                "position": {"inside": False, "distanceToOutlineM": dist}, "selection": {"verdict": "SHORTLIST", "reasons": []}}

    def doc(lid, dist):
        return {"summary": {"errorsByStage": {"usgs": 1}}, "lakes": [{"lakeId": lid, "purposes": ["BINDING"], "bound": [], "reviewed": False,
                                                                     "geometryBasis": "OUTLINE", "discovered": True, "candidates": [cand(dist)]}]}
    docs = {"AA": doc("a|AA", 900), "BB": doc("b|BB", 10), "CC": doc("c|CC", 5)}
    monkeypatch.setattr(S, "census_doc", lambda out, st, n: docs[st])
    man = {"rulesId": "x", "rulesSha256": "y", "valuesRead": "none",
           "states": {"AA": {"status": "DONE", "attempt": 1}, "BB": {"status": "DONE", "attempt": 1}, "CC": {"status": "GAVE_UP", "attempt": 3}}}
    man["invocation"], every = 1, S.cross_state_s7(docs)
    (tmp_path / "s7-cross-state-1.json").write_text(json.dumps({"rejected": S.cross_state_s7({k: docs[k] for k in ("AA", "BB")})}))
    out = S.combined_summary(RULES, str(tmp_path), man, {"lakes": [{"lakeId": x, "reviewed": False} for x in ("a|AA", "b|BB", "c|CC")]})
    assert out["summary"]["binding"]["withShortlist"] == 1 and out["crossStateS7Rejected"] == 1
    (tmp_path / "s7-cross-state-1.json").write_text(json.dumps({"rejected": every}))
    full = S.combined_summary(RULES, str(tmp_path), man, {"lakes": [{"lakeId": x, "reviewed": False} for x in ("a|AA", "b|BB", "c|CC")]})
    assert full["summary"]["binding"]["withShortlist"] == 0 and full["crossStateS7Rejected"] == 2     # CC is nearer, though it is not DONE
    assert out["statesNotDone"] == {"CC": "GAVE_UP"} and out["lakesInStatesNotDone"] == 1 and out["errorsByStage"] == {"usgs": 2}


def test_the_tool_hashes_are_those_of_the_loaded_code(monkeypatch):
    before = S.tool_hashes()
    monkeypatch.setattr(G, "sha256_file", lambda p: "0" * 64)                  # the checkout changed under a running census
    assert S.tool_hashes() == before and set(before) == {"lake_gauge_census.py", "lake_gauge_census_by_state.py"}


def test_a_leftover_lock_refuses_before_the_attempt_begins(env):
    ready(env)
    lock = os.path.join(env["base"], ".lock")
    open(lock, "w").close()
    assert cli(env, "census") == 2 and statuses(env, "census") == []
    os.unlink(lock)
    assert cli(env, "census") == 0 and not os.path.exists(lock)


def test_the_text_to_post_is_flushed(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("builtins.print", lambda *a, **k: seen.append(k.get("flush")))
    G._emit(str(tmp_path), "run-start.txt", "Run start: x\n")
    assert seen == [True]
