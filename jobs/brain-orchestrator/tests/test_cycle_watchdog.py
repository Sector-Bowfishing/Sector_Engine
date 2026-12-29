"""The cycle watchdog (Sector_Ops #51, O6.3 moved into the system): each check trips on its halt condition and ignores history before `since`; an
unreadable store never passes silently; the latch holds every later cycle (nothing granted, started or published) until the owner clears it; a new
trip latches, tries to pause the scheduler and grants nothing."""
import datetime as dt
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import orchestrate as OR                                                     # noqa: E402
from test_central_scheduling import world, stale_world                      # noqa: E402,F401  (fixture)
from test_control_plane import enabled_control, ago                          # noqa: E402
from sector_brain_platform import cycle_watchdog as WD                       # noqa: E402
from sector_brain_platform import runner_lease as RL                         # noqa: E402
from sector_brain_platform.publisher.storage import MemoryObjectStore        # noqa: E402
from sector_brain_platform.publisher_live import locks as LK                 # noqa: E402

pytestmark = [pytest.mark.watchdog, pytest.mark.live_manifest]   # the live board, as test_runner_lease_gate

NOW = dt.datetime(2026, 11, 7, 12, 0, tzinfo=dt.timezone.utc)
POLICY = {"schema": WD.POLICY_SCHEMA, "enabled": True, "since": "2026-11-06T15:44:00Z", "allowedJobs": ["brain-orchestrator", "brain-publisher"],
          "brains": {"water-clarity": {"holder": "pulse", "lakes": ["Guntersville_AL", "Lake_Hartwell_SC"]}}, "lockHeldMaxMinutes": 30,
          "pauseSchedulerJob": "brain-orchestrator"}
CTL = {"state": "ENABLED", "brains": {"water-clarity": {"enabled": True}, "wind": {"enabled": False}}}


def put(store, key, doc):
    store.put(key, json.dumps(doc).encode())


def ex(name, at):
    return {"metadata": {"name": name, "creationTimestamp": at}}


def healthy():
    s = MemoryObjectStore()
    put(s, "exports/runners/leases/water-clarity.json", {"holder": "pulse", "cycleId": "c1"})
    put(s, "exports/runners/grants/water-clarity/c1.json", {"grantedAt": "2026-11-06T15:51:08Z"})
    put(s, "artifacts/water-clarity/sha256-a/artifact.json", {"lineage": {"generatedAt": "2026-11-06T15:51:53Z"}})
    put(s, "artifacts/water-clarity/sha256-old/artifact.json", {"lineage": {"generatedAt": "2026-10-31T18:22:00Z"}})
    put(s, "publishes/water-clarity/p1/record.json", {"mode": "LIVE", "result": "PUBLISHED", "status": "COMPLETE", "live": True,
                                                       "publishedAt": "2026-11-06T17:18:18Z",
                                                       "pathSha256": {"lakes/Guntersville_AL/states/waterClarity": "x", "snapshots/Lake_Hartwell_SC/latest/waterClarity": "y"}})
    put(s, LK.lock_key("water-clarity"), {"state": "RELEASED", "at": "2026-11-06T17:18:18Z"})
    return s


EXECS = {"brain-orchestrator": [ex("brain-orchestrator-a", "2026-11-06T15:50:01Z")], "brain-publisher": [ex("brain-publisher-b", "2026-11-06T17:17:19Z")],
         "water-clarity-brain": [ex("water-clarity-brain-old", "2026-10-29T16:57:00Z")]}


def kinds(store=None, executions=EXECS, control=CTL, policy=POLICY):
    res = WD.evaluate(policy, store=store or healthy(), executions=executions, control=control, now=NOW)
    return sorted({t.kind for t in res.trips}), res


def test_the_live_system_today_is_clean_and_history_before_since_is_ignored():
    k, res = kinds()
    assert k == [] and not res.tripped and len(res.checked) == 8


def test_a_cloud_water_clarity_start_trips():
    k, _ = kinds(executions={**EXECS, "water-clarity-brain": [ex("water-clarity-brain-x", "2026-11-07T11:50:00Z")]})
    assert k == ["EXECUTION_OUTSIDE_POLICY"]


def test_a_lease_for_another_brain_or_another_holder_trips():
    s = healthy()
    put(s, "exports/runners/leases/wind.json", {"holder": "pulse"})
    assert kinds(s)[0] == ["LEASE_OUTSIDE_POLICY"]
    s = healthy()
    put(s, "exports/runners/leases/water-clarity.json", {"holder": "cloud"})
    assert kinds(s)[0] == ["LEASE_OUTSIDE_POLICY"]


def test_two_artifacts_for_one_granted_cycle_trips():
    s = healthy()
    put(s, "artifacts/water-clarity/sha256-b/artifact.json", {"lineage": {"generatedAt": "2026-11-06T16:10:00Z"}})
    assert kinds(s)[0] == ["MORE_ARTIFACTS_THAN_GRANTS"]


def test_grants_or_artifacts_for_another_brain_trip():
    s = healthy()
    put(s, "exports/runners/grants/lake-brain/c9.json", {"grantedAt": "2026-11-07T11:00:00Z"})
    put(s, "artifacts/lake-brain/sha256-l/artifact.json", {"lineage": {"generatedAt": "2026-11-07T11:10:00Z"}})
    assert kinds(s)[0] == ["ARTIFACT_OUTSIDE_POLICY", "GRANT_OUTSIDE_POLICY"]


def test_publishes_outside_the_brain_the_lakes_or_not_complete_trip():
    s = healthy()
    put(s, "publishes/lake-brain/q1/record.json", {"mode": "LIVE", "result": "PUBLISHED", "status": "COMPLETE", "live": True, "publishedAt": "2026-11-07T10:00:00Z"})
    put(s, "publishes/water-clarity/p2/record.json", {"mode": "LIVE", "result": "READBACK_MISMATCH", "status": "COMPLETE", "live": False,
                                                       "publishedAt": "2026-11-07T10:00:00Z"})
    put(s, "publishes/water-clarity/p3/record.json", {"mode": "LIVE", "result": "PUBLISHED", "status": "COMPLETE", "live": True,
                                                       "publishedAt": "2026-11-07T11:00:00Z", "pathSha256": {"/lakes/Wheeler_AL/states/waterClarity": "z"}})
    assert kinds(s)[0] == ["PUBLISH_NOT_COMPLETE", "PUBLISH_OUTSIDE_LAKES", "PUBLISH_OUTSIDE_POLICY"]


def test_a_quarantine_or_a_stuck_lock_trips():
    s = healthy()
    put(s, LK.quarantine_key("water-clarity"), {"state": "QUARANTINED"})
    LK.acquire(s, "water-clarity", "p9", "2026-11-07T10:00:00Z")           # the Publisher's own lock document ({state, publishId, since})
    assert kinds(s)[0] == ["LOCK_STUCK", "QUARANTINED"]


def test_a_lock_held_by_a_publication_in_progress_is_not_stuck():
    s = healthy()
    LK.acquire(s, "water-clarity", "p9", "2026-11-07T11:50:00Z")           # 10 min before NOW: an apply in progress
    assert kinds(s)[0] == []


def test_an_unchanged_publication_is_clean_and_a_rejected_one_trips():
    s = healthy()
    put(s, "publishes/water-clarity/p4/record.json", {"mode": "LIVE", "result": "SKIP", "status": "SKIPPED_UNCHANGED", "live": False,
                                                       "publishedAt": "2026-11-07T11:00:00Z"})
    assert kinds(s)[0] == []
    put(s, "publishes/water-clarity/p5/record.json", {"mode": "LIVE", "result": "REJECTED", "status": "COMPLETE", "live": False,
                                                       "codes": ["LIFECYCLE_NOT_LIVE_ELIGIBLE"], "publishedAt": "2026-11-07T11:30:00Z"})
    assert kinds(s)[0] == ["PUBLISH_NOT_COMPLETE"]


def test_a_cleared_halt_does_not_re_trip_on_the_same_records_but_a_new_fault_does():
    s = healthy()
    RL.record_fault(RL.runner_view(s, "pulse"), "pulse", "water-clarity", "LEASE_RENEWAL_REFUSED", "x", NOW - dt.timedelta(hours=2))
    WD.write_halt(s, [WD.Trip("RUNNER_FAULT", "x")], cycle="c1", now=NOW - dt.timedelta(hours=2), scheduler_pause="PAUSED")
    cleared = WD.clear(s, changed_by="michael", approval_ref="owner/ok", reason="fixed", now=NOW - dt.timedelta(hours=1))
    k, _ = kinds(s)
    res = WD.evaluate(POLICY, store=s, executions=EXECS, control=CTL, now=NOW, latch=cleared)
    assert [t.kind for t in res.trips] == []                                  # the old fault is before the clear
    RL.record_fault(RL.runner_view(s, "pulse"), "pulse", "water-clarity", "RUN_WITHOUT_LEASE", "y", NOW)
    res = WD.evaluate(POLICY, store=s, executions=EXECS, control=CTL, now=NOW, latch=cleared)
    assert [t.kind for t in res.trips] == ["RUNNER_FAULT"]


def test_old_objects_are_skipped_before_any_read_when_the_store_reports_creation_times():
    class Timed(MemoryObjectStore):
        created = {}

        def put(self, key, data, **kw):
            self.created.setdefault(key, "2026-11-07T11:00:00Z")
            return super().put(key, data, **kw)

        def list_created(self, prefix):
            return [(k, self.created.get(k, "")) for k in self.list(prefix)]

        def get(self, key, generation=None):
            if key.startswith("artifacts/water-clarity/bad"):
                raise AssertionError("an old object must not be read")
            return super().get(key, generation)
    s = Timed()
    Timed.created = {"artifacts/water-clarity/bad/artifact.json": "2026-10-01T00:00:00Z"}
    MemoryObjectStore.put(s, "artifacts/water-clarity/bad/artifact.json", b"not json")   # malformed history
    for k, v in [("exports/runners/leases/water-clarity.json", {"holder": "pulse"}), ("exports/runners/grants/water-clarity/c1.json", {"grantedAt": "2026-11-07T10:50:00Z"}),
                 ("artifacts/water-clarity/sha256-a/artifact.json", {"lineage": {"generatedAt": "2026-11-07T11:00:00Z"}})]:
        put(s, k, v)
    k, res = kinds(s)
    assert k == [] and not res.unreadable


def test_a_grant_just_before_a_clear_still_pairs_with_its_artifact_after_it():
    s = MemoryObjectStore()
    put(s, "exports/runners/leases/water-clarity.json", {"holder": "pulse"})
    put(s, "exports/runners/grants/water-clarity/c2.json", {"grantedAt": "2026-11-07T10:55:00Z"})
    put(s, "artifacts/water-clarity/sha256-c/artifact.json", {"lineage": {"generatedAt": "2026-11-07T11:05:00Z"}})
    res = WD.evaluate(POLICY, store=s, executions=EXECS, control=CTL, now=NOW, latch={"state": "CLEARED", "at": "2026-11-07T11:00:00Z"})
    assert [t.kind for t in res.trips] == []


def test_the_execution_control_enabling_another_brain_trips():
    assert kinds(control={"state": "ENABLED", "brains": {"water-clarity": {"enabled": True}, "wind": {"enabled": True}}})[0] == ["CONTROL_OUTSIDE_POLICY"]
    assert kinds(control={"state": "PAUSED", "brains": {"wind": {"enabled": True}}})[0] == []      # a PAUSED control enables nothing


def test_a_pulse_fault_record_trips():
    s = healthy()
    RL.record_fault(RL.runner_view(s, "pulse"), "pulse", "water-clarity", "LEASE_RENEWAL_REFUSED", "renew exit 3", NOW)
    k, res = kinds(s)
    assert k == ["RUNNER_FAULT"] and "LEASE_RENEWAL_REFUSED" in res.trips[0].detail


def test_an_unreadable_store_is_never_a_silent_pass_and_never_latches_by_itself():
    class Broken(MemoryObjectStore):
        def list(self, prefix):
            raise OSError("bucket unreachable")
    k, res = kinds(Broken())
    assert k == ["CHECK_FAILED"] and res.unreadable and not res.tripped
    assert WD.log_line(res).startswith("[watchdog] UNREADABLE")


def test_a_grants_listing_that_times_out_never_trips_the_artifact_comparison():
    """2026-11-25: a timeout part-way through the grants listing left a partial grant count, which the artifact check compared with the
    full artifact counts and latched three false trips. A grants check that fails holds the cycle (CHECK_FAILED, no latch) and the
    artifacts are not compared at all."""
    s = healthy()
    put(s, "artifacts/water-clarity/sha256-b/artifact.json", {"lineage": {"generatedAt": "2026-11-06T16:10:00Z"}})   # would trip if compared

    class GrantsTimeout(MemoryObjectStore):
        def list(self, prefix):
            if prefix.startswith("exports/runners/grants/"):
                raise TimeoutError("listing timed out")
            return super().list(prefix)
    k, res = kinds(GrantsTimeout(s._objects) if hasattr(s, "_objects") else _copy_into(GrantsTimeout(), s))
    assert k == ["CHECK_FAILED"] and res.unreadable and not res.tripped


def _copy_into(dst, src):
    for key in src.list(""):
        dst.put(key, src.get(key))
    return dst


def test_the_latch_keeps_the_first_evidence_and_only_the_owner_clears_it():
    s = MemoryObjectStore()
    assert not WD.is_halted(WD.read_latch(s))
    first = WD.write_halt(s, [WD.Trip("RUNNER_FAULT", "a")], cycle="c1", now=NOW, scheduler_pause="PAUSED")
    again = WD.write_halt(s, [WD.Trip("QUARANTINED", "b")], cycle="c2", now=NOW, scheduler_pause="PAUSED")
    assert WD.is_halted(WD.read_latch(s)) and again == first and first["trips"][0]["kind"] == "RUNNER_FAULT"
    with pytest.raises(ValueError):
        WD.clear(s, changed_by="michael", approval_ref="", reason="x", now=NOW)
    doc = WD.clear(s, changed_by="michael", approval_ref="owner/ok", reason="fixed", now=NOW)
    assert not WD.is_halted(WD.read_latch(s)) and doc["previous"]["state"] == "HALTED"


def test_the_lock_paths_are_the_publishers_own():
    assert WD.lock_key("water-clarity") == LK.lock_key("water-clarity")
    assert WD.quarantine_key("water-clarity") == LK.quarantine_key("water-clarity")


def test_the_committed_policy_matches_the_approved_o6_scope():
    # SI-WD (a), Sector_Ops #51 2026-11-16: Sector Intelligence writes every lake in the Engine's directory, so its list is the whole directory.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "tools", "ops"))
    import si_watchdog_lakes as SL
    SI_LAKES = SL.lake_list(json.load(open(SL.GOLDEN)))
    assert len(SI_LAKES) > 600
    pol = WD.load_policy()
    assert pol["enabled"] and pol["allowedJobs"] == ["brain-orchestrator", "brain-publisher"]
    # All-lakes rollout (owner direction 2026-11-20, Sector_Ops #51 comment 7049169954): Clarity, Water Temp and Lake may publish any directory lake.
    import brain_watchdog_lakes as BL
    scope = BL.SCOPE_REF
    assert pol["brains"] == {"water-clarity": {"holder": "pulse", "lakes": SI_LAKES, "lakesScopeRef": scope},
                             "lake-brain": {"holder": "pulse", "lakes": SI_LAKES,
                                            "approvalRef": "owner-approval-2026-11-12/sector-ops-51-lake-on-pulse", "lakesScopeRef": scope},
                             "water-temp": {"holder": "pulse", "lakes": SI_LAKES,
                                            "approvalRef": "owner-approval-2026-11-16/sector-ops-51-b1-b5", "lakesScopeRef": scope},
                             "sector-intelligence": {"holder": "pulse", "lakes": SI_LAKES,
                                                     "approvalRef": "owner-approval-2026-11-16/sector-ops-51-b1-b5"},
                             "wind": {"holder": "pulse", "lakes": SI_LAKES, "approvalRef": "owner-approval-2026-12-28/sector-ops-51-wind-on-pulse"},
                             # Fish runs in the cloud orchestrator and writes directly (never a lease, never the central Publisher), so no lakes list.
                             "biological-state": {"holder": "cloud", "approvalRef": "owner-approval-2026-12-28/sector-ops-51-fish-daily-refresh"}}
    assert BL.problems(pol, SI_LAKES) == []
    assert pol["approvalRef"].startswith("owner-approval-")


def test_the_committed_policy_lets_fish_be_on_and_still_halts_for_an_unnamed_brain():
    # Found in review of Sector_Engine#409: with Fish missing from the policy, switching it on would have halted every Brain at the next cycle.
    pol = WD.load_policy()

    def control_trips(*on):
        control = {"state": "ENABLED", "brains": {b: {"enabled": True} for b in on}}
        res = WD.evaluate(pol, store=MemoryObjectStore(), executions={}, control=control, now=NOW)
        return [t.detail for t in res.trips if t.kind == "CONTROL_OUTSIDE_POLICY"]

    assert control_trips(*pol["brains"]) == [] and "biological-state" in pol["brains"]
    assert control_trips("biological-state", "depth") == ["execution control enables ['depth']"]


def test_a_pulse_lease_for_fish_trips():
    s = MemoryObjectStore()
    put(s, "exports/runners/leases/biological-state.json", {"holder": "pulse"})
    res = WD.evaluate(WD.load_policy(), store=s, executions={}, control={}, now=NOW)
    assert "LEASE_OUTSIDE_POLICY" in {t.kind for t in res.trips}


# --------------------------------------------------------------------------------------------------------- through the real cycle (orchestrate.main)
PULSE = {"schema": "sector-runner-policy-v1", "defaultPrimary": "cloud", "primary": {"wind": "pulse"}, "failover": {"enabled": False, "brains": []}}
ARGV = ["--runner-leases", "--artifact-store-dir", "x"]


def cycle(world, monkeypatch, store, policy):
    setup, calls = world
    paused = []
    monkeypatch.setattr(OR, "build_publication_store", lambda d, b=None: store if (d or b) else None)
    monkeypatch.setattr(RL, "load_policy", lambda path=None: PULSE)
    monkeypatch.setattr(WD, "load_policy", lambda path=None: policy)
    monkeypatch.setattr(OR.gcp, "pause_scheduler_job", lambda tokens, job: paused.append(job) or {})
    ctl = enabled_control()
    ctl["brains"]["water-temp"]["enabled"] = False                           # as in test_runner_lease_gate: only Wind is due
    t = stale_world(ctl)
    t["brains"]["water-clarity"]["lastSuccessfulRun"] = ago(1)
    t["brains"]["lake-brain"]["lastSuccessfulRun"] = ago(0.5)                       # Lake is due after 0.75 h (about hourly) since 2026-11-21
    setup(t)
    assert OR.main(ARGV) == 0
    return calls, paused


def wind_policy():
    """The scenario's execution control enables every Brain, so the test policy names them all (otherwise CONTROL_OUTSIDE_POLICY, correctly)."""
    every = ["biological-state", "depth", "lake-brain", "sector-intelligence", "vegetation", "water-clarity", "water-temp"]
    return {**POLICY, "since": "2000-01-01T00:00:00Z", "brains": {"wind": {"holder": "pulse", "lakes": []}, **{b: {"holder": "cloud"} for b in every}}}


def test_without_a_trip_the_cycle_grants_as_before(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    calls, paused = cycle(world, monkeypatch, store, wind_policy())
    out = capsys.readouterr().out
    assert "[watchdog] OK" in out and paused == []
    assert RL.read(RL.orchestrator_view(store), "wind")[0]["holder"] == "pulse"          # the grant still happens


def test_a_latched_halt_holds_the_cycle_grants_nothing_and_starts_nothing(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    WD.write_halt(store, [WD.Trip("RUNNER_FAULT", "earlier")], cycle="c0", now=NOW, scheduler_pause="FAILED: 403")
    calls, paused = cycle(world, monkeypatch, store, wind_policy())
    out = capsys.readouterr().out
    assert "[watchdog] HALTED since" in out and calls["start"] == [] and paused == []
    assert RL.read(RL.orchestrator_view(store), "wind")[0] is None                       # no grant


def test_a_new_trip_latches_pauses_the_scheduler_and_grants_nothing(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    RL.record_fault(RL.runner_view(store, "pulse"), "pulse", "wind", "HANDOFF_FAILED_REPEATEDLY", "2 runs", NOW)
    calls, paused = cycle(world, monkeypatch, store, wind_policy())
    out = capsys.readouterr().out
    assert "[watchdog] HALT RUNNER_FAULT" in out and paused == ["brain-orchestrator"] and calls["start"] == []
    latch = WD.read_latch(store)
    assert WD.is_halted(latch) and latch["schedulerPause"] == "PAUSED" and latch["trips"][0]["kind"] == "RUNNER_FAULT"
    assert RL.read(RL.orchestrator_view(store), "wind")[0] is None


def test_a_watchdog_crash_holds_the_cycle_and_says_so(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    monkeypatch.setattr(OR, "watchdog_stage", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    calls, paused = cycle(world, monkeypatch, store, wind_policy())
    assert "[watchdog] UNREADABLE (watchdog error RuntimeError)" in capsys.readouterr().out
    assert RL.read(RL.orchestrator_view(store), "wind")[0] is None and calls["start"] == []


def test_a_failed_scheduler_pause_still_latches(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    RL.record_fault(RL.runner_view(store, "pulse"), "pulse", "wind", "UNEXPECTED_CREDENTIAL", "x", NOW)

    def denied(tokens, job):
        raise OR.gcp.GcpError("POST ...:pause -> 403: PERMISSION_DENIED")
    setup, calls = world
    monkeypatch.setattr(OR, "build_publication_store", lambda d, b=None: store if (d or b) else None)
    monkeypatch.setattr(RL, "load_policy", lambda path=None: PULSE)
    monkeypatch.setattr(WD, "load_policy", lambda path=None: wind_policy())
    monkeypatch.setattr(OR.gcp, "pause_scheduler_job", denied)
    ctl = enabled_control()
    t = stale_world(ctl)
    setup(t)
    assert OR.main(ARGV) == 0
    latch = WD.read_latch(store)
    assert WD.is_halted(latch) and latch["schedulerPause"].startswith("FAILED") and calls["start"] == []


# ------------------------------------------------------------------------- failed cycles (Sector_Ops #51, Dec 11 2026: 13 failed cycles, no trip)
def orch_exec(at: str, outcome: str) -> dict:
    """A brain-orchestrator execution as Cloud Run lists it. 'killed' is what the platform records for a container killed on signal 9: the
    task failed and the execution completed, and the cycle itself wrote nothing anywhere (no record, no store object)."""
    st = {"startTime": at}
    if outcome == "running":
        pass
    elif outcome == "ok":
        st.update(completionTime=at, succeededCount=1, conditions=[{"type": "Completed", "status": "True"}])
    else:
        st.update(completionTime=at, failedCount=1,
                  conditions=[{"type": "Completed", "status": "False", "message": "Task brain-orchestrator-x-task0 failed: the container was "
                                                                                    "terminated on signal 9."}])
    return {"metadata": {"name": f"brain-orchestrator-{at[11:13]}", "creationTimestamp": at}, "status": st}


DEC11 = dt.datetime(2026, 12, 11, 19, 0, tzinfo=dt.timezone.utc)
CYCLE_POLICY = {**POLICY, "maxConsecutiveFailedCycles": 4}


def dec11_executions(failed_hours=range(3, 19), ok_hours=range(0, 3), running=None):
    rows = [orch_exec(f"2026-12-11T{h:02d}:50:01Z", "ok") for h in ok_hours]
    rows += [orch_exec(f"2026-12-11T{h:02d}:50:01Z", "killed") for h in failed_hours]
    if running is not None:
        rows.append(orch_exec(f"2026-12-11T{running:02d}:50:01Z", "running"))
    return {**EXECS, "brain-orchestrator": list(reversed(rows))[:20]}


def test_replay_dec_11_cycles_killed_before_they_could_report_trip_the_watchdog():
    # 03:50Z-18:50Z: every cycle killed on signal 9. None wrote a record or a store object (healthy() holds only the older, clean history).
    res = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=dec11_executions(running=19), control=CTL, now=DEC11)
    trips = [t for t in res.trips if t.kind == "CYCLES_FAILING"]
    assert res.tripped and len(trips) == 1, res.trips
    assert "the last 16 finished cycles failed (since 2026-12-11T03:50:01Z)" in trips[0].detail


def test_the_fourth_failed_cycle_trips_and_the_third_does_not():
    three = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=dec11_executions(failed_hours=range(3, 6), ok_hours=range(0, 3)),
                        control=CTL, now=DEC11)
    four = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=dec11_executions(failed_hours=range(3, 7), ok_hours=range(0, 3)),
                       control=CTL, now=DEC11)
    assert "CYCLES_FAILING" not in {t.kind for t in three.trips}
    assert "CYCLES_FAILING" in {t.kind for t in four.trips}


def test_a_success_ends_the_streak_and_the_running_cycle_is_not_counted():
    rows = [orch_exec("2026-12-11T10:50:01Z", "running"), orch_exec("2026-12-11T09:50:01Z", "ok")]
    rows += [orch_exec(f"2026-12-11T{h:02d}:50:01Z", "killed") for h in range(3, 9)]
    assert WD.failed_cycle_streak(rows, "2026-11-06T15:44:00") == (0, "")
    assert WD.failed_cycle_streak(rows[:1] + rows[2:], "2026-11-06T15:44:00")[0] == 6


def test_failures_before_the_boundary_or_an_owner_clear_are_history():
    ex = dec11_executions()
    cleared = {"state": "CLEARED", "at": "2026-12-11T17:00:00Z"}
    res = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=ex, control=CTL, now=DEC11, latch=cleared)
    assert "CYCLES_FAILING" not in {t.kind for t in res.trips}              # only 17:50Z and 18:50Z are after the clear: 2 < 4


def test_without_a_threshold_the_check_is_off_and_unlisted_executions_never_pass_silently():
    assert "CYCLES_FAILING" not in {t.kind for t in WD.evaluate(POLICY, store=healthy(), executions=dec11_executions(), control=CTL,
                                                                  now=DEC11).trips}
    no_list = {k: v for k, v in EXECS.items() if k != "brain-orchestrator"}
    res = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=no_list, control=CTL, now=DEC11)
    assert res.unreadable and not res.tripped and any("cycles" in t.detail for t in res.trips)


def test_the_committed_policy_counts_failed_cycles():
    assert WD.load_policy()["maxConsecutiveFailedCycles"] == 4


def test_replay_through_the_real_cycle_latches_and_pauses_after_killed_cycles(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    setup, calls = world
    paused = []
    monkeypatch.setattr(OR, "build_publication_store", lambda d, b=None: store if (d or b) else None)
    monkeypatch.setattr(RL, "load_policy", lambda path=None: PULSE)
    monkeypatch.setattr(WD, "load_policy", lambda path=None: {**wind_policy(), "maxConsecutiveFailedCycles": 4})
    monkeypatch.setattr(OR.gcp, "pause_scheduler_job", lambda tokens, job: paused.append(job) or {})
    ctl = enabled_control()
    ctl["brains"]["water-temp"]["enabled"] = False
    t = stale_world(ctl)
    t["brains"]["water-clarity"]["lastSuccessfulRun"] = ago(1)
    t["brains"]["lake-brain"]["lastSuccessfulRun"] = ago(0.5)
    setup(t, executions={"brain-orchestrator": dec11_executions(running=19)["brain-orchestrator"]})
    assert OR.main(ARGV) == 0
    out = capsys.readouterr().out
    assert "[watchdog] HALT CYCLES_FAILING" in out and paused == ["brain-orchestrator"] and calls["start"] == []
    latch = WD.read_latch(store)
    assert WD.is_halted(latch) and latch["trips"][0]["kind"] == "CYCLES_FAILING"
    assert RL.read(RL.orchestrator_view(store), "wind")[0] is None



# ------------------------------------------------- a transient listing failure of the cycle job (#295 review LOW): retry, then fail closed
class FlakyList:
    """gcp.list_executions that fails `fails` times, then returns `rows`."""

    def __init__(self, fails, rows):
        self.fails, self.rows, self.calls = fails, rows, []

    def __call__(self, tokens, job, limit=20):
        self.calls.append(job)
        if len(self.calls) <= self.fails:
            raise OR.gcp.GcpError("503 Service Unavailable")
        return self.rows


def unlisted():
    return {k: v for k, v in dec11_executions(running=19).items() if k != "brain-orchestrator"}


def test_a_transient_listing_failure_is_retried_and_the_check_runs(monkeypatch, capsys):
    flaky, slept = FlakyList(1, dec11_executions(running=19)["brain-orchestrator"]), []
    monkeypatch.setattr(OR.gcp, "list_executions", flaky)
    ex = OR.cycle_executions_listed(CYCLE_POLICY, unlisted(), tokens=None, sleep=slept.append)
    assert flaky.calls == ["brain-orchestrator", "brain-orchestrator"] and slept == [1.0, 3.0]
    assert "[watchdog] executions of brain-orchestrator listed on retry 2" in capsys.readouterr().out
    res = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=ex, control=CTL, now=DEC11)
    assert not res.unreadable and "CYCLES_FAILING" in {t.kind for t in res.trips}       # the real check ran on the retried listing


def test_a_persistent_listing_failure_still_holds_the_cycle(monkeypatch, capsys):
    flaky, slept = FlakyList(99, []), []
    monkeypatch.setattr(OR.gcp, "list_executions", flaky)
    before = unlisted()
    ex = OR.cycle_executions_listed(CYCLE_POLICY, before, tokens=None, sleep=slept.append)
    assert ex == before and len(flaky.calls) == len(OR.CYCLE_LIST_RETRY_SECONDS) == 2 and slept == [1.0, 3.0]
    assert "still unreadable after 2 retries (GcpError)" in capsys.readouterr().out
    res = WD.evaluate(CYCLE_POLICY, store=healthy(), executions=ex, control=CTL, now=DEC11)
    assert res.unreadable and not res.tripped                                         # fail-closed: CHECK_FAILED, as before


def test_no_retry_when_the_check_is_off_or_the_listing_is_there(monkeypatch):
    flaky = FlakyList(0, [])
    monkeypatch.setattr(OR.gcp, "list_executions", flaky)
    ex = unlisted()
    assert OR.cycle_executions_listed(POLICY, ex, tokens=None, sleep=lambda s: None) is ex               # no threshold: check off
    full = dec11_executions()
    assert OR.cycle_executions_listed(CYCLE_POLICY, full, tokens=None, sleep=lambda s: None) is full     # already listed
    assert flaky.calls == []


@pytest.mark.parametrize("rows, me, why", [([], None, "empty listing"), ([], "brain-orchestrator-me", "empty listing"),
                                           (dec11_executions()["brain-orchestrator"], "brain-orchestrator-me", "listing without this execution")])
def test_an_empty_listing_or_one_without_this_execution_is_a_failed_attempt(monkeypatch, capsys, rows, me, why):
    flaky = FlakyList(0, rows)
    monkeypatch.setattr(OR.gcp, "list_executions", flaky)
    ex = OR.cycle_executions_listed(CYCLE_POLICY, unlisted(), tokens=None, me=me, sleep=lambda s: None)
    assert "brain-orchestrator" not in ex and len(flaky.calls) == 2
    assert f"still unreadable after 2 retries ({why})" in capsys.readouterr().out
    assert WD.evaluate(CYCLE_POLICY, store=healthy(), executions=ex, control=CTL, now=DEC11).unreadable


ME = {"metadata": {"name": "brain-orchestrator-me"}, "status": {"startTime": "2026-10-23T03:00:00Z"}}
OTHER = {"metadata": {"name": "brain-orchestrator-other"}, "status": {"startTime": "2026-10-23T02:59:00Z"}}


@pytest.mark.parametrize("lister, granted, line", [
    (lambda: FlakyList(1, [ME]), True, "[watchdog] OK"),                                  # transient: the retry works and the cycle goes on
    (lambda: FlakyList(1, [ME, OTHER]), False, "overlap guard: another orchestrator cycle is running (brain-orchestrator-other)"),
    (lambda: FlakyList(99, []), False, "still unreadable after 2 retries"),               # dead: holds as before
    (lambda: FlakyList(0, []), False, "still unreadable after 2 retries (empty listing)"),
])
def test_through_the_real_cycle_the_retried_listing_also_feeds_the_overlap_guard(world, monkeypatch, capsys, lister, granted, line):
    store, flaky = MemoryObjectStore(), lister()
    monkeypatch.setenv("CLOUD_RUN_EXECUTION", "brain-orchestrator-me")
    monkeypatch.setattr(OR.gcp, "list_executions", flaky)
    monkeypatch.setattr(OR.time, "sleep", lambda s: None)
    calls, paused = cycle(world, monkeypatch, store, {**wind_policy(), "maxConsecutiveFailedCycles": 4})
    out = capsys.readouterr().out
    assert flaky.calls and line in out and paused == []
    assert (RL.read(RL.orchestrator_view(store), "wind")[0] is not None) is granted
    if not granted:
        assert calls["start"] == [] and calls["inproc"] == []


def test_an_unreadable_watchdog_policy_relists_nothing_and_still_holds(world, monkeypatch, capsys):
    flaky = FlakyList(0, [ME])
    monkeypatch.setattr(OR.gcp, "list_executions", flaky)
    monkeypatch.setattr(WD, "load_policy", lambda path=None: (_ for _ in ()).throw(ValueError("bad")))
    assert OR._watchdog_policy_or_empty() == {} and flaky.calls == []
    assert OR.watchdog_stage(_stage_args(), unlisted(), CTL, None, DEC11, write=False) == {"hold": True, "why": "watchdog policy unreadable"}


def _stage_args():
    import types
    return types.SimpleNamespace(local_mode=False, health_only=False, artifact_store_dir="x", artifact_bucket=None, dry_run=True)
