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


def go(tmp_path, world, per_state=10_000, **kw):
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
        assert sorted(os.listdir(a)) == ["census.json", "census.summary.json", "requests.jsonl", "robots.json"]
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


def test_a_state_that_ran_out_is_resumed_in_a_new_attempt_and_finishes(tmp_path):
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
                         sleep=lambda s: None, targets_table=two_states())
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


# ------------------------------------------------------------------------------------------------------------- cli
def test_cli_plan_refuses_the_current_rules_and_status_reads_the_latest_manifest(tmp_path, capsys):
    assert S.main(["plan", "--rules", G.RULES]) == 2
    assert "maxRequestsPerState" in capsys.readouterr().err
    go(tmp_path, T.World())
    assert S.main(["status", "--out", str(tmp_path / "out")]) == 0
    assert json.loads(capsys.readouterr().out)["byStatus"] == {"DONE": 2}
