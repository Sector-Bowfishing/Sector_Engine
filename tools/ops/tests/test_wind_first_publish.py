"""tools/ops/wind_first_publish.py: Wind's watched first live publish. The real LivePublisher and the real Publisher pass (publish_job.run_pass) run against an
in-memory store and a fake database; Google Cloud is a fake command runner. No network, no credentials."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
for p in (os.path.join(ROOT, "tools", "ops"), os.path.join(ROOT, "jobs", "brain_platform"), os.path.join(ROOT, "jobs", "brain_platform", "tests"),
          os.path.join(ROOT, "jobs", "brain-publisher")):
    sys.path.insert(0, p)
import publish_job as JOB  # noqa: E402
import wind_first_publish as W  # noqa: E402
from publisher_fixtures import LAKE_A, LAKE_B, T0, wind_artifact, wind_state  # noqa: E402
from sector_brain_platform import execution_control as EC, publication_requests as PR  # noqa: E402
from sector_brain_platform.publisher import PublishHistory, default_registry  # noqa: E402
from sector_brain_platform.publisher.storage import MemoryObjectStore  # noqa: E402
from sector_brain_platform.publisher import ArtifactWriter  # noqa: E402
from sector_brain_platform.publisher_live import locks as LK  # noqa: E402
from sector_brain_platform.publisher_live.authorization import BrainAuthorization, LiveAuthorization  # noqa: E402
from sector_brain_platform.publisher_live.fakes import FakeRtdb  # noqa: E402
from sector_brain_platform.publisher_live.publisher import LivePublisher  # noqa: E402

REF = "owner-approval-2026-12-27/sector-ops-51-wind"
CONTROL_REF = "owner-approval-2026-12-28/sector-ops-51-control"
SHA = "ab" * 20
NOW = T0 + dt.timedelta(hours=6)
with open(W.CUTOVER, encoding="utf-8") as _fh:
    CUTOVER = json.load(_fh)                       # the committed document, plus the entry the cutover PR adds
CUTOVER["brains"]["wind"] = {"state": "CENTRAL", "approvalRef": REF}
LIVE_BEFORE = {"lakes": {LAKE_A: {"states": {"wind": wind_state(1.0)}}}, "snapshots": {LAKE_A: {"latest": {"wind": wind_state(1.0)}}},
               "brains": {"wind": {"version": "old"}}}


class World:
    """One fake project: store, database, scheduler, control and both jobs. `run` is the command runner the tool is given."""

    def __init__(self, tmp_path, artifacts=2):
        self.store, self.db, self.commands = MemoryObjectStore(), FakeRtdb(LIVE_BEFORE), []
        self.scheduler, self.enabled, self.latch, self.trip, self.resume_rc, self.running = "ENABLED", True, "CLEARED", 0, 0, []
        self.commit = {W.ORCHESTRATOR: SHA[:12], W.PUBLISHER: SHA[:12]}
        self.publisher_args, self.dirty, self.before_pass = ["--max-artifacts", "4", "--live"], "", None
        self.home, self.evidence = tmp_path, str(tmp_path)
        self.cutover_path = str(tmp_path / "cutover.json")
        with open(self.cutover_path, "w") as fh:
            json.dump(CUTOVER, fh)
        self.cutover = {b: dict(e) for b, e in CUTOVER["brains"].items()}
        self.refs = [self.submit(wind_artifact(n=i + 1, speed=4.0 + i, minutes=60 * i), hour=i) for i in range(artifacts)]
        self.before = self.db.snapshot()

    def submit(self, art, hour=0):
        ref = ArtifactWriter(self.store, "wind").write(art)
        PR.write_request(self.store, PR.build_request(ref, approval_ref=REF, requested_at=f"2026-10-15T{hour:02d}:30:00Z", run_id="r"))
        return ref

    def live(self, view):
        return LivePublisher(default_registry(), PublishHistory(view), self.db, LiveAuthorization(BrainAuthorization("wind", REF)), clock=lambda: NOW)

    def connect(self, cutover, ref, evidence):
        view = PR.publisher_job_view(self.store)
        return W.FirstPublish(view=view, db=self.db, live=self.live(view), cutover=cutover, evidence=evidence)

    def control(self):
        return EC.document("ENABLED", brains={"wind": {"enabled": self.enabled, "limits": EC.DEFAULT_LIMITS}}, changed_by="t", changed_at="2026-12-28T00:00:00Z",
                           approval_ref=CONTROL_REF, reason="t", max_starts_per_cycle=4)

    def run(self, argv, *, capture=True, env=None):
        line = " ".join(argv)
        self.commands.append(line)
        if argv[:3] == ["git", "status", "--porcelain"]:
            return 0, self.dirty
        if argv[0] == "git":
            return 0, SHA + "\n"
        if "scheduler jobs describe" in line:
            return 0, self.scheduler + "\n"
        if "scheduler jobs pause" in line:
            self.scheduler = "PAUSED"
            return 0, ""
        if "run jobs describe" in line:
            return 0, json.dumps({"metadata": {"labels": {"commit": self.commit[argv[4]]}},
                                  "spec": {"template": {"spec": {"template": {"spec": {"containers": [{"args": self.publisher_args}]}}}}}})
        if "executions list" in line:
            return 0, (self.running.pop(0) if self.running else "\n0\n")
        if "run jobs execute brain-publisher" in line:
            if self.before_pass:
                self.before_pass()
            arg = next(a for a in argv if a.startswith("--args="))[len("--args="):].split(",")
            assert arg == ["--max-artifacts", "1", "--live", "--admin-ref", REF]
            rep = JOB.run_pass(store=self.store, control=EC.parse(self.control()), cutover_path=self.cutover_path, live=True, max_artifacts=1, admin_ref=REF,
                               make_publisher=lambda b: self.live(PR.publisher_job_view(self.store)), clock=lambda: NOW)
            self.report = rep
            return 0, ""
        if "watchdog.py show" in line:
            return 0, json.dumps({"state": self.latch} if self.latch else None)
        if "watchdog.py check" in line:
            return self.trip, "[watchdog] OK" if not self.trip else "[watchdog] TRIP"
        if "execution_control.py show" in line:
            return 0, json.dumps({"raw": self.control()})
        if "resume-orchestrator.sh" in line:
            assert env == {"OWNER_APPROVAL_REF": CONTROL_REF}
            if self.resume_rc == 0:
                self.scheduler = "ENABLED"
            return self.resume_rc, ""
        raise AssertionError(f"unexpected command: {line}")

    def go(self, *argv, answer="ACK"):
        self.asked = []

        def ask(prompt):
            self.asked.append(prompt)
            return answer
        return W.main(list(argv), cloud=W.Cloud(self.run, sleep=lambda s: None), connect=self.connect, ask=ask, policies=lambda: (self.cutover, REF))

    def evidence_used(self):
        base = self.home / "wind-evidence"
        return str(sorted(base.iterdir())[-1])

    def did(self, text):
        return any(text in c for c in self.commands)

    def untouched(self):
        return self.db.snapshot() == self.before and self.db.updates == [] and not list(self.store.list("publishes/"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    return World(tmp_path)


def test_check_is_read_only(world, capsys):
    assert world.go("check") == 0
    out = capsys.readouterr().out
    assert "CHECKS PASSED" in out and "oldest of 2 waiting" in out and "fleet-readiness" in out
    assert world.untouched() and world.asked == [] and not world.did("pause") and not world.did("execute") and not world.did("resume")


def test_publish_sends_only_the_oldest_artifact_verifies_and_resumes(world, capsys):
    assert world.go("publish") == 0
    assert world.db.get(f"lakes/{LAKE_A}/states/wind") == wind_state(4.0)                  # the oldest, not the newest
    assert world.db.get("brains/wind/publication")["artifactId"] == world.refs[0].artifact_id
    assert len(world.db.updates) == 1 and world.report["published"] == 1
    assert world.scheduler == "ENABLED" and "DONE." in capsys.readouterr().out
    todo, probs = PR.pending(PR.publisher_job_view(world.store), "wind", world.cutover)
    assert [r.artifact_id for _, r in todo] == [world.refs[1].artifact_id] and probs == []
    # ... and the next normal cycle publishes the waiting one, with no second acknowledgement
    rep = JOB.run_pass(store=world.store, control=EC.parse(world.control()), cutover_path=world.cutover_path, live=True,
                       make_publisher=lambda b: world.live(PR.publisher_job_view(world.store)), clock=lambda: NOW)
    assert rep["brains"]["wind"]["results"][0]["result"] == "PUBLISHED"


@pytest.mark.parametrize("answer", ["", "ack", "yes"])
def test_anything_but_ack_writes_nothing(world, answer, capsys):
    assert world.go("publish", answer=answer) == 1
    out = capsys.readouterr().out
    assert world.untouched() and "scheduler is PAUSED" in out and "EVERY Brain is paused" in out and CONTROL_REF in out and "--disable" not in out


@pytest.mark.parametrize("change,why", [
    (lambda w: setattr(w, "dirty", " M x"), "local changes"),
    (lambda w: w.commit.update({W.PUBLISHER: "cd" * 6}), "is deployed from"),
    (lambda w: w.commit.update({W.ORCHESTRATOR: ""}), "is deployed from"),
    (lambda w: setattr(w, "publisher_args", ["--max-artifacts", "4"]), "dry-run mode"),
    (lambda w: setattr(w, "enabled", False), "not ENABLED with Wind"),
    (lambda w: setattr(w, "latch", "HALTED"), "HALTED"),
    (lambda w: setattr(w, "trip", 1), "reports a trip"),
    (lambda w: setattr(w, "scheduler", "PAUSED"), "already paused"),
    (lambda w: LK.quarantine(w.store, "wind", "p", "r", "t"), "QUARANTINED"),
    (lambda w: LK.acquire(w.store, "wind", "p", "t"), "HELD"),
])
def test_a_failed_check_stops_before_anything_is_paused(world, change, why, capsys):
    change(world)
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert why in out and "resume-orchestrator.sh" not in out and "--disable" not in out
    assert ("scheduler is ENABLED" in out) == (world.scheduler == "ENABLED")
    assert not world.did("jobs pause") and not world.did("execute") and world.db.updates == [] and world.asked == []


def test_no_waiting_artifact_stops(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    w = World(tmp_path, artifacts=0)
    assert w.go("check") == 1 and "no Wind artifact is waiting" in capsys.readouterr().out


def test_another_brain_in_the_queue_stops(world, monkeypatch, capsys):
    real = PR.pending
    monkeypatch.setattr(PR, "pending", lambda v, b, c: ([("t", None)], []) if b == "lake-brain" else real(v, b, c))
    assert world.go("publish") == 1 and "lake-brain has 1 artifact(s) waiting" in capsys.readouterr().out and not world.did("jobs pause")


def test_it_waits_for_running_cycles_and_gives_up(world, capsys):
    world.running = ["1\n", "0\n", "1\n"]
    assert world.go("publish") == 0
    world.running, world.commands = ["1\n"] * (W.IDLE_TRIES + 1), []
    assert world.go("publish") == 1
    assert "still running after 20 minutes" in capsys.readouterr().out and not world.did("execute")


@pytest.mark.parametrize("lake", [LAKE_A, LAKE_B])                    # A: an existing value changes; B: a missing path appears
def test_live_data_that_moves_before_the_ack_is_refused(world, lake, capsys):
    def ask(prompt):
        world.db.tree["lakes"].setdefault(lake, {"states": {}})["states"]["wind"] = wind_state(9.0)
        return "ACK"
    rc = W.main(["publish"], cloud=W.Cloud(world.run, sleep=lambda s: None), connect=world.connect, ask=ask, policies=lambda: (world.cutover, REF))
    assert rc == 1 and "live data changed" in capsys.readouterr().out
    assert world.db.updates == [] and not list(world.store.list("publishes/wind/_baseline/")) and not world.did("execute")


def test_a_publisher_killed_after_writing_is_reported_and_can_be_undone(world, monkeypatch, capsys):
    def killed(self, rec):
        raise KeyboardInterrupt("killed")
    monkeypatch.setattr(PublishHistory, "append_record", killed)
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    pid = world.db.get("brains/wind/publication")["publishId"]
    assert "6 of the 6 path(s)" in out and f"--publish-id {pid}" in out
    world.enabled = False
    assert world.go("restore", "--evidence", world.evidence_used(), "--publish-id", pid, "--write", answer="RESTORE") == 0
    after = world.db.snapshot()
    after["brains"]["wind"].pop("publication")
    assert after == world.before


def test_ctrl_c_during_the_pass_warns_that_the_publish_may_still_land(world, capsys):
    def ctrl_c():
        world.running = ["1\n"] * 5
        raise KeyboardInterrupt
    world.before_pass = ctrl_c
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "STILL BE GOING" in out and "<that publishId>" in out and "0 of the 6 path(s)" in out and "resume-orchestrator.sh" in out


def test_the_recovery_text_survives_a_dead_terminal(world, monkeypatch):
    import builtins

    def dead(*a, **k):
        raise BrokenPipeError
    world.before_pass = lambda: (monkeypatch.setattr(builtins, "print", dead), (_ for _ in ()).throw(KeyboardInterrupt()))[0]
    assert world.go("publish") == 1
    monkeypatch.undo()
    log = open(os.path.join(world.evidence_used(), "run.log")).read()
    assert "==== 1. checks" in log and "STOP:" in log and "--disable" in log and CONTROL_REF in log


def test_a_held_lock_after_the_stop_says_do_not_resume(world, capsys):
    def dies_holding_the_lock():
        LK.acquire(world.store, "wind", "p", "2026-10-15T09:00:00Z")
        raise KeyboardInterrupt
    world.before_pass = dies_holding_the_lock
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "DO NOT RESUME YET" in out and "HELD" in out and "resume-orchestrator.sh" not in out


def test_a_full_disk_does_not_hide_the_recovery_text(world, capsys):
    def full():
        W.LOG[0].close()
        W.LOG[0] = open("/dev/full", "w")
        raise KeyboardInterrupt
    if not os.path.exists("/dev/full"):
        pytest.skip("no /dev/full")
    world.before_pass = full
    assert world.go("publish") == 1
    assert "resume-orchestrator.sh" in capsys.readouterr().out


def test_an_earlier_failed_record_is_not_taken_for_this_run(world, capsys):
    world.db.inject("definite", 1)
    assert world.go("publish") == 1
    old = next(iter(world.connect(world.cutover, REF, world.evidence).records()))
    world.scheduler = "ENABLED"
    real = world.run
    world.run = lambda argv, **k: (1, "") if "execute" in argv else real(argv, **k)
    capsys.readouterr()
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "recorded no live result" in out and old not in out


def test_the_scheduler_state_is_read_not_assumed(world, capsys):
    real = world.run
    world.run = lambda argv, **k: (1, "") if "pause" in argv else real(argv, **k)
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "did not pause" in out and "scheduler is ENABLED" in out and "EVERY Brain is paused" not in out


def test_a_failed_publish_says_switch_wind_off_before_resuming(world, capsys):
    world.db.inject("definite", 1)
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "APPLY_FAILED" in out and out.index("--disable") < out.index("watchdog.py clear --") < out.index("resume-orchestrator.sh")
    assert world.db.snapshot() == world.before and world.scheduler == "PAUSED"


def test_a_publisher_run_that_records_nothing_stops(world, capsys):
    def die():
        raise RuntimeError("image crashed")
    world.before_pass = die
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "image crashed" in out and "--disable" in out and world.db.updates == []


def test_a_mismatching_read_back_stops_paused_with_the_undo(world, capsys):
    world.db.corrupt_after_apply = lambda tree: tree["lakes"][LAKE_A]["states"].update(wind={"x": 1})
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "READBACK_MISMATCH" in out and "restore --evidence" in out and world.scheduler == "PAUSED"
    assert "DO NOT RESUME YET" in out and "QUARANTINED" in out and "resume-orchestrator.sh" not in out      # a clear would not lift a quarantine


def test_a_refused_resume_after_a_good_publish_does_not_ask_to_switch_wind_off_first(world, capsys):
    world.resume_rc = 1
    assert world.go("publish") == 1
    out = capsys.readouterr().out
    assert "verified:" in out and "BEFORE resuming, switch Wind off" not in out and "watchdog.py clear" not in out and "EVERY Brain is paused" in out


def test_a_later_section_needs_the_tool_again_and_gets_it(world):
    assert world.go("publish") == 0
    art = wind_artifact(n=9, minutes=240, artifactSchema="wind-registry-v1", mutations=[{"op": "SET", "path": "/brains/wind/version", "value": "new"}])
    ref = world.submit(art, hour=9)

    def cycle():
        return JOB.run_pass(store=world.store, control=EC.parse(world.control()), cutover_path=world.cutover_path, live=True,
                            make_publisher=lambda b: world.live(PR.publisher_job_view(world.store)), clock=lambda: NOW)
    assert [r["result"] for r in cycle()["brains"]["wind"]["results"]] == ["PUBLISHED", "BASELINE_UNRECONCILED"]
    assert world.go("publish") == 0
    assert world.db.get("brains/wind/version") == "new" and world.db.get("brains/wind/publication")["artifactId"] == ref.artifact_id


def published(world):
    assert world.go("publish") == 0
    pid = world.db.get("brains/wind/publication")["publishId"]
    world.scheduler, world.enabled = "PAUSED", False
    return pid


def test_restore_previews_then_puts_every_value_back(world, capsys):
    pid = published(world)
    n = len(world.db.updates)
    assert world.go("restore", "--evidence", world.evidence_used(), "--publish-id", pid) == 0
    assert "Preview only" in capsys.readouterr().out and len(world.db.updates) == n and world.asked == []
    world.commit = {W.ORCHESTRATOR: "0" * 12, W.PUBLISHER: "0" * 12}                        # rolled back, jobs and checkout: the undo still works

    def no_cutover():
        raise W.Stop("no cutover here")
    assert W.main(["restore", "--evidence", world.evidence_used(), "--publish-id", pid, "--write"], cloud=W.Cloud(world.run), connect=world.connect,
                  ask=lambda p: "RESTORE", policies=no_cutover) == 0
    after = world.db.snapshot()
    after["brains"]["wind"].pop("publication")
    assert after == world.before


def test_restore_leaves_newer_values_alone(world):
    pid = published(world)
    world.db.tree["lakes"][LAKE_A]["states"]["wind"] = wind_state(7.7)
    assert world.go("restore", "--evidence", world.evidence_used(), "--publish-id", pid, "--write", answer="RESTORE") == 0
    assert world.db.get(f"lakes/{LAKE_A}/states/wind") == wind_state(7.7) and world.db.get(f"lakes/{LAKE_B}/states/wind") is None


@pytest.mark.parametrize("change,why", [
    (lambda w: setattr(w, "scheduler", "ENABLED"), "pause the scheduler first"),
    (lambda w: setattr(w, "enabled", True), "switch Wind off first"),
])
def test_restore_needs_a_paused_scheduler_and_wind_off(world, change, why, capsys):
    pid = published(world)
    n = len(world.db.updates)
    change(world)
    assert world.go("restore", "--evidence", world.evidence_used(), "--publish-id", pid, "--write", answer="RESTORE") == 1
    assert why in capsys.readouterr().out and len(world.db.updates) == n


def test_restore_refuses_files_from_another_publish(world, capsys):
    published(world)
    assert world.go("restore", "--evidence", world.evidence_used(), "--publish-id", "00000000-0000-4000-8000-000000000000", "--write", answer="RESTORE") == 1
    assert "not what publication" in capsys.readouterr().out


def test_todays_main_is_refused_until_the_cutover_is_merged(tmp_path):
    """The three reviewed policies decide. Rewritten copies stand in for the cutover PR."""
    cut = json.load(open(W.CUTOVER))
    cut["brains"].pop("wind", None)
    path = tmp_path / "cutover.json"
    path.write_text(json.dumps(cut))
    with pytest.raises(W.Stop, match="approved cutover"):
        W.check_policies(str(path), W.POLICY_DIR)
    for name, change in (("runner-policy.json", lambda d, r: (d["primary"].update(wind="pulse"), d["approvals"].update(wind=r))),
                         ("watchdog-policy.json", lambda d, r: d["brains"].update(wind={"holder": "pulse", "lakes": ["X"], "approvalRef": r}))):
        d = json.load(open(os.path.join(W.POLICY_DIR, name)))
        change(d, REF)
        (tmp_path / name).write_text(json.dumps(d))
    for ref, ok in ((REF, True), ("owner-approval-PENDING/sector-ops-51-wind", False), (CONTROL_REF, False)):
        cut["brains"]["wind"] = {"state": "CENTRAL", "approvalRef": ref}
        path.write_text(json.dumps(cut))
        if ok:
            assert W.check_policies(str(path), str(tmp_path))[1] == REF
        else:
            with pytest.raises(W.Stop):
                W.check_policies(str(path), str(tmp_path))


def test_sections_and_a_real_wind_artifact(tmp_path, monkeypatch):
    """The section list is Wind's own, and the tool can plan, acknowledge and verify a bundle sealed by the real Wind code and release."""
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    for p in ("runtime", "tests"):
        monkeypatch.syspath_prepend(os.path.join(ROOT, "brains", "wind", p))
    import artifact_entry as E
    import test_brain as TB
    from sector_wind.brain import artifact as A
    from sector_wind.ingest import verified_release
    from sector_brain_platform.publisher_live.release_resolver import PackagedReleaseResolver
    assert {s for s in W.SECTIONS if s[0] == A.SCHEMA_LAKE} == {(A.SCHEMA_LAKE, x) for _, x in A._SCOPES}
    assert {s[0] for s in W.SECTIONS} == set(A._ORDER)
    rep, built = E.build(TB.make_store(tmp_path / "archive"), TB.CFG, now=TB.NOW, run_summary={"runAt": "x", "errors": [], "seconds": 1},
                         execution_id="00000000-0000-4000-8000-000000000001", code_version="wind@test", release=verified_release(), directory=TB.DIRECTORY)
    assert rep["ok"], rep.get("errors")
    monkeypatch.setenv("HOME", str(tmp_path))
    w = World(tmp_path, artifacts=0)
    w.submit(built.artifact)
    w.live = lambda view: LivePublisher(default_registry(), PublishHistory(view), w.db, LiveAuthorization(BrainAuthorization("wind", REF)),
                                        clock=lambda: TB.NOW + dt.timedelta(hours=1), release_resolver=PackagedReleaseResolver(W.RUNTIME, "wind"))
    assert w.go("publish") == 0
    covered = {tuple(s) for s in json.load(open(os.path.join(w.evidence_used(), "baseline-diff.json")))["sections"]}
    assert covered and covered <= set(W.SECTIONS), covered
