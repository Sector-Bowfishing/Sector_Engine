"""Depth: an in-process executor PREPARED but INERT (Sector_Ops #51, 2027-01-02, step 3 of Depth's path).

On the live manifest Depth is executionTarget kind none and PARKED, so it gets no executor: the orchestrator never asks its plan, never runs it and
never leases it, even under an execution control that (wrongly) enables it. Only a reviewed manifest change naming exactly the in-process target
adds it, and even then the execution control and the watchdog policy still have to name it. The executor runs Depth's own run.py with no release
argument, so it uses Depth's CURRENT packaged release; with that release unapproved, --plan says SKIP and --write refuses."""
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ops"))
import orchestrate as OR          # noqa: E402
import brain_readiness as BR      # noqa: E402
from test_central_scheduling import world, stale_world   # noqa: E402,F401  (fixture)
from test_control_plane import enabled_control, ago, NOW   # noqa: E402
from sector_brain_platform import orchestration as O, execution_control as EC, cycle_watchdog as WD   # noqa: E402

pytestmark = pytest.mark.live_manifest
DEPTH = "depth"
TARGET = {"kind": "in-process", "dir": "brains/depth/runtime", "startedByOrchestrator": True, "scoped": True}
EXECUTORS_BEFORE = {"lake-brain", "water-temp", "water-clarity", "wind", "biological-state", "sector-intelligence"}   # main at 85b40987


def switched_on(manifest, active=True):
    """The reviewed manifest change that would name the executor (not made here; switching Depth on needs Michael)."""
    m = copy.deepcopy(manifest)
    m["brains"][DEPTH]["executionTarget"] = dict(TARGET)
    if active:
        m["brains"][DEPTH]["activityState"] = "ACTIVE"
    return m


def control(depth_enabled):
    c = enabled_control()
    c["brains"][DEPTH] = {"enabled": depth_enabled, "limits": {"maxRunsPerDay": 99}}
    return c


# ---------------------------------------------------------------------------------------------------------------- inert today
def test_the_live_manifest_gives_depth_no_executor():
    m = O.load_manifest()
    t = m["brains"][DEPTH]["executionTarget"]
    assert t["kind"] == "none" and t["startedByOrchestrator"] is False and m["brains"][DEPTH]["activityState"] == "PARKED"
    assert OR.planned_in_process_executors(m) == {}
    assert DEPTH not in OR.EXECUTORS
    assert set(OR.EXECUTORS) == EXECUTORS_BEFORE                                   # the executor table is exactly what it was before this change
    assert m["brains"][DEPTH]["customerPublication"] is False and m["brains"][DEPTH]["shadowLane"]["enabled"] is True   # shadow lane unchanged


def test_without_a_manifest_entry_a_cycle_never_plans_runs_or_starts_depth_even_if_the_control_enables_it(world):
    setup, calls = world
    t = stale_world(control(True))
    t["brains"][DEPTH] = {"version": "d1", "readinessCounts": {"SHADOW": 5}}
    db = setup(t)
    assert OR.main([]) == 0
    assert DEPTH not in calls["plan"] and DEPTH not in calls["inproc"] and DEPTH not in calls["start"]
    rec = db.get("control/orchestratorV1") or {}
    assert not any(e.get("brainId") == DEPTH for e in (rec.get("executions") or {}).values())
    assert DEPTH not in (rec.get("brainPlans") or {})


@pytest.mark.parametrize("change", [
    {"kind": "in-process"},                                                        # kind alone
    {"kind": "in-process", "dir": "brains/depth/runtime"},                         # startedByOrchestrator still false
    {"kind": "in-process", "dir": "brains/vegetation/runtime", "startedByOrchestrator": True},
    {"kind": "cloud-run-job", "job": "depth-brain", "startedByOrchestrator": True},
])
def test_a_partial_or_different_target_adds_no_executor(change):
    m = copy.deepcopy(O.load_manifest())
    m["brains"][DEPTH]["executionTarget"].update(change)
    assert OR.planned_in_process_executors(m) == {}


def test_a_retired_depth_gets_no_executor_even_with_the_target_named():
    m = switched_on(O.load_manifest())
    m["brains"][DEPTH]["retirement"] = {"at": "2027-01-02", "ref": "test"}
    assert OR.planned_in_process_executors(m) == {}


# ---------------------------------------------------------------------------------------------------------------- once the manifest names it
def test_naming_the_target_gives_the_in_process_executor_on_the_current_packaged_release():
    on = OR.planned_in_process_executors(switched_on(O.load_manifest()))
    assert set(on) == {DEPTH}
    ex = on[DEPTH]
    assert ex["kind"] == "in-process" and ex["dir"] == OR.shadow_runtime_dir(DEPTH)          # the same runtime the shadow lane runs
    assert os.path.isfile(os.path.join(ex["dir"], "run.py"))
    rel = json.load(open(os.path.join(ex["dir"], "knowledge", "knowledge-release.json")))
    assert rel["releaseId"] == "depth-knowledge-candidate-2026-10-20.1" and rel["approval"]["status"] == "NOT_RECORDED"   # today's packaged candidate


def _cycle(monkeypatch, setup, manifest, ctl):
    monkeypatch.setattr(O, "load_manifest", lambda *a, **k: manifest)
    for b, ex in OR.planned_in_process_executors(manifest).items():
        monkeypatch.setitem(OR.EXECUTORS, b, ex)
    t = stale_world(ctl)
    t["brains"][DEPTH] = {"version": "d1", "readinessCounts": {"SHADOW": 5}}
    setup(t)
    assert OR.main([]) == 0


def test_named_but_disabled_in_the_execution_control_is_never_planned_or_run(world, monkeypatch):
    setup, calls = world
    _cycle(monkeypatch, setup, switched_on(O.load_manifest()), control(False))
    assert DEPTH not in calls["plan"] and DEPTH not in calls["inproc"]


def test_named_but_still_parked_is_never_planned_or_run(world, monkeypatch):
    setup, calls = world
    _cycle(monkeypatch, setup, switched_on(O.load_manifest(), active=False), control(True))
    assert DEPTH not in calls["plan"] and DEPTH not in calls["inproc"]


def test_named_active_and_enabled_is_asked_for_its_plan(world, monkeypatch):
    setup, calls = world
    _cycle(monkeypatch, setup, switched_on(O.load_manifest()), control(True))
    assert DEPTH in calls["plan"] and DEPTH not in calls["start"]                             # in-process: never a Cloud Run start


def test_the_real_runtime_abstains_on_the_current_release(monkeypatch):
    """The executor's two calls against Depth's own run.py: --plan SKIP (BLOCKED, not a plan error) and --write refused, nothing published."""
    monkeypatch.setenv("BRAIN_RTDB_URL", "http://127.0.0.1:9")                                 # no network: both refuse before any read
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("DEPTH_SHADOW_WRITE_APPROVED", "1")                                     # even with the operator intent set
    monkeypatch.setitem(OR.EXECUTORS, DEPTH, OR.planned_in_process_executors(switched_on(O.load_manifest()))[DEPTH])
    plan = OR.brain_plan(DEPTH, timeout=120)
    assert plan["action"] == "SKIP" and plan["status"] == "BLOCKED_AWAITING_APPROVED_RELEASE" and not plan.get("planError")
    assert plan["knowledgeRelease"]["approvalStatus"] == "NOT_RECORDED"
    res = OR.run_in_process(DEPTH, timeout=120)
    assert res["ok"] is False and "BLOCKED_AWAITING_APPROVED_RELEASE" in res["tail"] and not res.get("skipped")


# ---------------------------------------------------------------------------------------------------------------- watchdog and readiness
def test_the_watchdog_policy_does_not_name_depth_so_enabling_it_halts_the_cycle():
    policy = WD.load_policy()
    assert DEPTH not in policy["brains"]                                                        # naming it is an owner decision with an approvalRef
    ctl = {"state": "ENABLED", "brains": {b: {"enabled": True} for b in policy["brains"]}}
    from sector_brain_platform.publisher.storage import MemoryObjectStore
    execs = {"brain-orchestrator": []}

    def trips(c):
        return {t.kind for t in WD.evaluate(policy, store=MemoryObjectStore(), executions=execs, control=c, now=NOW).trips}
    assert "CONTROL_OUTSIDE_POLICY" not in trips(ctl)
    ctl["brains"][DEPTH] = {"enabled": True}
    assert "CONTROL_OUTSIDE_POLICY" in trips(ctl)


def _readiness(manifest, executions=None):
    ev = {"jobs": {"brain-orchestrator": {"lastSuccessfulAt": ago(1)}}, "brains": {}, "scores": {}, "validation": {},
          "control": {"orchestratorV1": {"executions": executions or {}}}}
    rows = {r["brainId"]: r for r in BR.assess(BR.read_evidence(ev), O.parse_time(ago(0)), manifest, frozen={})}
    return rows[DEPTH]


def _gate(row, key):
    return next(g for g in row["gateDetail"] if g["gate"] == key) if isinstance(row.get("gateDetail"), list) else row["gateDetail"][key]


def test_readiness_sees_depth_as_having_no_executor_today():
    row = _readiness(O.load_manifest())
    code, runs = _gate(row, "codeLive"), _gate(row, "runsClean")
    assert code["mark"] == "✗" and "kind 'none'" in code["value"]
    assert runs["mark"] == "✗" and "no executor" in runs["value"]


def test_readiness_once_named_reads_the_orchestrator_job_and_depth_own_executions():
    m = switched_on(O.load_manifest())
    row = _readiness(m)
    assert _gate(row, "codeLive")["mark"] == "✓" and "brain-orchestrator" in _gate(row, "codeLive")["value"]      # box 1
    assert _gate(row, "runsClean")["mark"] == "?"                                                                 # box 2: no run yet is unverified
    row = _readiness(m, {"e1": {"brainId": DEPTH, "startedAt": ago(2), "status": "SUCCEEDED"}})
    assert _gate(row, "runsClean")["mark"] == "✓"
