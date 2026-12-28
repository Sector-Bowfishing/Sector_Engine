"""earlyRefresh wiring in orchestrate.py (checklist nw4, review of Sector_Engine#274): the Orchestrator's early-start check reads the last start
and the last early signature from the execution ledger. The ledger's records are re-observed from Cloud Run on later cycles (trigger UNKNOWN,
no earlySignature), so the daily cap and the once-per-signature rule must still hold after that re-observation."""
import copy
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import orchestrate as o  # noqa: E402
import control_plane as CP  # noqa: E402,F401  (same import path main() uses)
from sector_brain_platform import orchestration as O, control_state as CS  # noqa: E402

# No Brain declares earlyRefresh since Weather was retired (2026-12-28). The mechanism stays in the Orchestrator, so it is tested on Water Temp's
# entry with the block and edge it carried until then.
M = copy.deepcopy(O.load_manifest())
WT = M["brains"]["water-temp"]
WT["allowedTriggers"] = ["SCHEDULE", "MANUAL", "DEPENDENCY_CHANGED", "ADMIN"]
WT["dependencies"] = [{"id": "weather", "requirement": "OPTIONAL", "usesFields": ["weatherChange"], "maxAgeHours": 3, "onStale": "DEPENDENCY_STALE",
                       "provisional": True, "deferIfUpstreamStarted": False}]
WT["earlyRefresh"] = {"trigger": "DEPENDENCY_CHANGED", "from": "weather", "signalField": "weatherChange", "maxPerDay": 4, "minIntervalMinutes": 120,
                      "yieldsStartSlots": True}
T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.timezone.utc)


def weather(sig):
    return {"weather": {"weatherChange": {"changeLakeCount": 2, "watchLakeCount": 0, "steadyLakeCount": 0, "signature": sig}}}


def start_record(eid, started, sig):
    """What main() appends to exec_records for an early start (execution_record + earlySignature)."""
    rec = O.execution_record(eid, "water-temp", "DEPENDENCY_CHANGED", "early refresh", started, None, "STARTED", job_id="water-temp-brain")
    rec["earlySignature"] = sig
    return rec


def relisted(eid, started):
    """What control_plane.executions_from_cloud_run produces for the same execution on the next cycle (no cron: trigger UNKNOWN)."""
    return O.execution_record(eid, "water-temp", O.infer_trigger(started, None), "started outside the orchestrator (trigger not recorded)",
                              started, started + dt.timedelta(minutes=8), "SUCCEEDED", source="cloud-run", job_id="water-temp-brain")


def next_cycle_ledger(prev_ledger, new_records):
    """The control-plane ledger the next cycle reads (build_control_state's merge of prev executions with this cycle's records)."""
    by_id = {e["executionId"]: e for e in prev_ledger}
    for e in new_records:
        by_id[e["executionId"]] = CS.merge_execution(by_id.get(e["executionId"]), e)
    return list(by_id.values())


def check(ledger, brains, now):
    day = f"{now:%Y-%m-%d}"
    mine = [e for e in ledger if e.get("brainId") == "water-temp" and (e.get("startedAt") or "").startswith(day)
            and e.get("status") in ("STARTED", "RUNNING", "SUCCEEDED", "SKIPPED", "FAILED", "DEGRADED")]
    return o.early_start_check(WT, "water-temp", ledger, brains, now, mine)


def test_a_relisted_execution_keeps_its_trigger_reason_and_signature():
    first = start_record("wt-1", T0, "sigA")
    merged = CS.merge_execution(first, relisted("wt-1", T0))
    assert merged["status"] == "SUCCEEDED" and merged["trigger"] == "DEPENDENCY_CHANGED" and merged["earlySignature"] == "sigA"
    assert merged["reason"] == "early refresh"
    assert CS.merge_execution(None, relisted("wt-1", T0))["trigger"] == "UNKNOWN"          # nothing recorded: never guessed


def test_the_same_signature_is_not_acted_on_again_after_relisting():
    ledger = next_cycle_ledger([], [start_record("wt-1", T0, "sigA")])
    ledger = next_cycle_ledger(ledger, [relisted("wt-1", T0)])                           # cycle 2 re-observes it from Cloud Run
    ok, why, _ = check(ledger, weather("sigA"), T0 + dt.timedelta(hours=3))
    assert not ok and "already acted on" in why
    ok, _, sig = check(ledger, weather("sigB"), T0 + dt.timedelta(hours=3))
    assert ok and sig == "sigB"


def test_the_daily_cap_holds_after_relisting():
    ledger, t = [], T0 - dt.timedelta(hours=9)                                           # 00:00Z
    for i in range(4):
        ok, _, sig = check(ledger, weather(f"s{i}"), t)
        assert ok, i
        ledger = next_cycle_ledger(ledger, [start_record(f"wt-{i}", t, sig)])
        ledger = next_cycle_ledger(ledger, [relisted(f"wt-{i}", t)])
        t += dt.timedelta(hours=2)
    ok, why, _ = check(ledger, weather("s-new"), t)
    assert not ok and "maxPerDay 4" in why


def test_min_interval_counts_any_start_and_a_missing_upstream_holds():
    ledger = next_cycle_ledger([], [relisted("wt-sched", T0)])                         # a start with no early record still counts as the last start
    ok, why, _ = check(ledger, weather("sigA"), T0 + dt.timedelta(minutes=60))
    assert not ok and "minIntervalMinutes" in why
    ok, why, _ = check(ledger, {}, T0 + dt.timedelta(hours=5))
    assert not ok and "no CHANGE lake" in why
