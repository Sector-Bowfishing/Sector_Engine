"""tools/ops/publisher_unlock.py: the owner's way out of a Publisher quarantine or a stuck lock. The real LivePublisher and the real request queue run against an
in-memory store and a fake database; Google Cloud is a fake command runner. No network, no credentials."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
for p in (os.path.join(ROOT, "tools", "ops"), os.path.join(ROOT, "jobs", "brain_platform"), os.path.join(ROOT, "jobs", "brain_platform", "tests")):
    sys.path.insert(0, p)
import publisher_unlock as U  # noqa: E402
from gatep_fixtures import bundle, lake_section, registry_section, source_section  # noqa: E402
from publisher_fixtures import LAKE_A, T0  # noqa: E402
from sector_brain_platform import publication_requests as PR  # noqa: E402
from sector_brain_platform.publisher import ArtifactWriter, PublishHistory, default_registry  # noqa: E402
from sector_brain_platform.publisher_live import locks as LK  # noqa: E402
from sector_brain_platform.publisher_live.authorization import BrainAuthorization, LiveAuthorization  # noqa: E402
from sector_brain_platform.publisher_live.fakes import FakeRtdb  # noqa: E402
from sector_brain_platform.publisher_live.model import LiveResult  # noqa: E402
from sector_brain_platform.publisher_live.publisher import LivePublisher  # noqa: E402
from sector_brain_platform.publisher_live.rig import make_store  # noqa: E402

REF, SHA, PUB = "owner-approval-2026-12-27/sector-ops-51-wind", "ab" * 20, "brains/wind/publication"
WHO = ["--changed-by", "michael", "--approval-ref", "sector-ops-51#1", "--reason", "reviewed"]
REAL_FINISH = U.Unlocker._finish
WIND = f"lakes/{LAKE_A}/states/wind"


class Killed(BaseException):
    """The Publisher process dies: no handler of its own runs to a useful end."""


class World:
    def __init__(self, tmp_path, kind, first=True):
        self.raw, self.db = make_store(kind), FakeRtdb()
        self.view, self.now = PR.publisher_job_view(self.raw), T0 + dt.timedelta(hours=6)
        self.scheduler, self.running, self.status, self.commit = "PAUSED", "0", "", SHA[:12]
        self.cutover_path = str(tmp_path / "cutover.json")
        with open(U.W.CUTOVER, encoding="utf-8") as fh:
            doc = json.load(fh)                                        # the committed document, plus the entry the Wind cutover adds
        doc["brains"]["wind"] = {"state": "CENTRAL", "approvalRef": REF}
        with open(self.cutover_path, "w") as fh:
            json.dump(doc, fh)
        self.cutover = doc["brains"]
        self.n, self.prompts, self.at_prompt, self.release_ok = 0, [], None, True
        if not first:
            return
        first = self.submit(4.0)
        self.live().acknowledge_baseline(first, approval_ref="t")
        assert self.live().publish(first).result is LiveResult.PUBLISHED

    def live(self, view=None, db=None, later=0):
        if later == 0 and view is None:
            self.now += dt.timedelta(seconds=1)                        # every real publish has its own second
        at = self.now + dt.timedelta(seconds=later)
        return LivePublisher(default_registry(), PublishHistory(view or self.view), db or self.db, LiveAuthorization(BrainAuthorization("wind", REF)), clock=lambda: at,
                             release_resolver=lambda *a: self.release_ok)

    def submit(self, speed, version=None, sections=None, **over):
        """An artifact whose lake and registry sections changed; its source section did not."""
        self.n += 1
        sections = sections or [lake_section(speed=speed), registry_section(version=version or f"v{self.n}"), source_section()]
        ref = ArtifactWriter(self.raw, "wind").write(bundle(n=self.n, minutes=30 * self.n, sections=sections, **over))
        PR.write_request(self.raw, PR.build_request(ref, approval_ref=REF, requested_at=f"2026-10-15T{self.n:02d}:30:00Z", run_id="r"))
        return ref

    def next_pass(self):
        todo, _ = PR.pending(self.view, "wind", self.cutover)
        return self.live().publish(todo[0][1])

    def mismatch(self, speed=8.0, **over):
        """A publish whose read-back differs: the Brain is quarantined."""
        ref = self.submit(speed, **over)
        self.db.corrupt_after_apply = lambda t: t["lakes"][LAKE_A]["states"]["wind"].update(windMS=99)
        out = self.live().publish(ref)
        self.db.corrupt_after_apply = None
        assert out.result is LiveResult.READBACK_MISMATCH
        return ref, out

    def killed(self, where, version=None):
        """The process dies at `where`; its lock is never released."""
        ref = self.submit(8.0, version)
        live, real_update, real_release = self.live(), self.db.update, LK.release

        def before(_):
            raise Killed

        def after(u):
            real_update(u)
            raise Killed
        self.db.update, LK.release = {"before": before, "after": after}[where], lambda *a: None
        try:
            with pytest.raises(Killed):
                live.publish(ref)
        finally:
            self.db.update, LK.release = real_update, real_release
        self.now += dt.timedelta(hours=1)
        return ref

    def run(self, argv, *, capture=True, env=None):
        line = " ".join(argv)
        if "status --porcelain" in line:
            return 0, self.status
        if argv[0] == "git":
            return 0, SHA + "\n"
        if "scheduler jobs describe" in line:
            return 0, self.scheduler + "\n"
        if "run jobs describe brain-publisher" in line:
            return 0, json.dumps({"metadata": {"labels": {"commit": self.commit}}})
        if "executions list" in line:
            return 0, self.running
        raise AssertionError(f"unexpected command: {line}")

    def connect(self, brain, cutover):
        return U.Unlocker(brain, view=self.view, db=self.db, make_live=self.live, cutover=cutover, now=lambda: self.now)

    def state(self):
        return {k: self.raw.generation(k) for k in self.raw.list("publishes/")}, self.db.snapshot()

    def go(self, cmd, *argv, answer=None):
        def ask(q):
            self.prompts.append(q)
            if self.at_prompt:
                self.at_prompt()
            return answer if answer is not None else f"{cmd.upper()} wind"
        extra = [] if cmd == "show" else ["--brain", "wind", *WHO]
        return U.main([cmd, *extra, *argv], cloud=U.W.Cloud(run=self.run), connect=self.connect, ask=ask, cutover_path=self.cutover_path)

    def locked(self):
        u = self.connect("wind", self.cutover)
        return bool(u.blocked or u.unfinished)


@pytest.fixture(params=["memory", "gcs"])
def world(tmp_path, monkeypatch, request):
    monkeypatch.setenv("HOME", str(tmp_path))
    return World(tmp_path, request.param)


def test_show_reports_an_unlocked_brain_and_writes_nothing(world, capsys):
    before = world.state()
    assert world.go("show") == 0
    assert "not locked" in capsys.readouterr().out and world.state() == before


def test_show_rehearses_the_way_out_of_a_quarantine_and_writes_nothing(world, capsys):
    ref, out = world.mismatch()
    before = world.state()
    assert world.go("show") == 0
    text = capsys.readouterr().out
    assert "QUARANTINED" in text and out.publish_id in text and "unlock: POSSIBLE" in text and ref.artifact_id in text
    assert world.state() == before and world.prompts == []


def test_unlock_lifts_the_quarantine_and_the_next_pass_ends_as_rehearsed(world, capsys):
    ref, out = world.mismatch()
    db = world.db.snapshot()
    assert world.go("unlock") == 0
    text = capsys.readouterr().out
    assert f"{ref.artifact_id}: PUBLISHED" in text and f"The next cycles publish, in this order: {ref.artifact_id}." in text and "watchdog.py clear" in text and "--disable" in text
    assert not world.locked() and world.db.snapshot() == db                                     # it writes the two markers only, never the Brain database
    doc = json.loads(world.view.get(LK.quarantine_key("wind")))
    assert doc["state"] == "CLEARED" and doc["previous"]["publishId"] == out.publish_id and doc["approvalRef"] == "sector-ops-51#1" and doc["changedBy"] == "michael"
    again = world.next_pass()
    assert again.result is LiveResult.PUBLISHED and again.record["artifactId"] == ref.artifact_id and world.db.get(WIND)["windMS"] == 8


def test_the_evidence_is_private_and_holds_what_stood(world, tmp_path):
    world.mismatch()
    assert world.go("unlock") == 0
    (folder,) = (tmp_path / "publisher-unlock-evidence").iterdir()
    assert json.loads((folder / "before.json").read_text())["quarantine"]["state"] == "QUARANTINED" and folder.stat().st_mode & 0o777 == 0o700


def die_in_bookkeeping(world, after_heads):
    """Killed once the record is written and `after_heads` of the baseline heads have moved."""
    ref, real, moved = world.submit(8.0), PublishHistory.advance_head, []

    def advance(self, *a):
        if len(moved) == after_heads:
            raise Killed
        moved.append(1)
        return real(self, *a)
    release = LK.release
    PublishHistory.advance_head, LK.release = advance, lambda *a: None
    try:
        with pytest.raises(Killed):
            world.live().publish(ref)
    finally:
        PublishHistory.advance_head, LK.release = real, release
    world.now += dt.timedelta(hours=1)
    return ref


@pytest.mark.parametrize("after_heads", [0, 1])
@pytest.mark.parametrize("more", [False, True])
def test_bookkeeping_a_dead_run_left_behind_is_completed(world, after_heads, more, capsys):
    ref = die_in_bookkeeping(world, after_heads)
    newer = world.submit(5.0) if more else None
    tree, before = world.db.snapshot(), world.state()
    assert world.go("show") == 0 and "UNFINISHED" in capsys.readouterr().out and world.state() == before
    assert world.go("unlock") == 0
    assert "completes the bookkeeping" in capsys.readouterr().out and not world.locked() and world.db.snapshot() == tree
    heads = [json.loads(world.view.get(k)) for k in world.view.list("publishes/wind/_heads/")]
    assert [h["artifactId"] for h in heads].count(ref.artifact_id) == 2
    if more:
        out = world.next_pass()
        assert out.result is LiveResult.PUBLISHED and out.record["artifactId"] == newer.artifact_id and world.db.get(WIND)["windMS"] == 5


def test_an_unlock_that_dies_before_the_bookkeeping_can_be_run_again(world, monkeypatch, capsys):
    die_in_bookkeeping(world, 1)
    with monkeypatch.context() as m:
        m.setattr(U.Unlocker, "_finish", lambda self, view, db: (_ for _ in ()).throw(KeyboardInterrupt()) if view is self.view else REAL_FINISH(self, view, db))
        assert world.go("unlock") == 1 and "Do not resume" in capsys.readouterr().out
    assert not world.connect("wind", world.cutover).blocked and world.locked()            # the lock is gone, the bookkeeping is not done, and it still says so
    assert world.go("unlock") == 0 and not world.locked()


def test_bookkeeping_is_not_completed_over_changed_data(world, capsys):
    die_in_bookkeeping(world, 0)
    world.db.update({WIND + "/windMS": 77})
    before = world.state()
    assert world.go("unlock") == 1 and "could not be completed" in capsys.readouterr().out and world.state() == before


def test_the_real_run_cannot_write_the_brain_database(world):
    with pytest.raises(PermissionError):
        world.connect("wind", world.cutover).db.update({"lakes/x": 1})


def test_an_artifact_refused_for_good_does_not_block_the_way_out(world, capsys):
    old = ArtifactWriter(world.raw, "wind").write(bundle(n=90, minutes=-600, sections=[lake_section(speed=3.0), registry_section(), source_section()]))
    PR.write_request(world.raw, PR.build_request(old, approval_ref=REF, requested_at="2026-10-14T00:00:00Z", run_id="r"))
    ref, _ = world.mismatch()
    assert world.go("unlock") == 0
    text = capsys.readouterr().out
    assert f"{old.artifact_id}: REJECTED" in text and "expect to clear it again" in text and f"The next cycles publish, in this order: {ref.artifact_id}." in text
    assert world.next_pass().result is LiveResult.REJECTED and world.next_pass().result is LiveResult.PUBLISHED


def test_a_skip_is_no_proof_that_live_is_right(world, capsys):
    """An artifact equal to the records is skipped without reading live, so a foreign live value would stay and block the next change."""
    LK.acquire(world.view, "wind", "p-dead", "2026-10-15T04:00:00Z")
    world.now += dt.timedelta(hours=1)
    world.submit(4.0, version="v1")
    assert world.go("show") == 0 and "unlock: POSSIBLE" in capsys.readouterr().out            # the same artifact, with live as recorded
    world.db.update({PUB + "/artifactId": "another-writer"})
    before = world.state()
    assert world.go("unlock") == 1
    assert ": SKIP" in capsys.readouterr().out and world.state() == before


def test_a_quarantined_artifact_refused_for_good_then_a_skip_is_not_a_way_out(world, capsys):
    ref, _ = world.mismatch(knowledge_release="r1", manifest_ref="image:knowledge-release.json", manifest_sha256="sha256:" + "a" * 64)
    world.submit(4.0, version="v1")
    world.release_ok = False
    before = world.state()
    assert world.go("unlock") == 1
    text = capsys.readouterr().out
    assert "FAILED_VALIDATION" in text and ": SKIP" in text and "does not match" in text and world.state() == before


def test_a_later_waiting_artifact_that_would_fail_refuses_the_unlock(world, monkeypatch, capsys):
    first, later, real = world.killed("before"), world.submit(5.0), U.RehearsalDb.update

    def spoiled(db, updates):                                                                    # only the later one reads back differently
        real(db, {**updates, WIND: {**updates[WIND], "windMS": 99}} if updates.get(WIND, {}).get("windMS") == 5 else updates)
    monkeypatch.setattr(U.RehearsalDb, "update", spoiled)
    before = world.state()
    assert world.go("unlock") == 1
    text = capsys.readouterr().out
    assert f"{first.artifact_id}: PUBLISHED" in text and f"{later.artifact_id}: READBACK_MISMATCH" in text and world.state() == before


def test_waiting_artifacts_that_change_different_sections_all_go_out(world, capsys):
    first = world.killed("before", version="v1")                                                 # only its lake section changed
    later = world.submit(8.0, version="v9")                                                      # only its registry section changed
    assert world.go("unlock") == 0 and f"in this order: {first.artifact_id}, {later.artifact_id}." in capsys.readouterr().out
    assert [world.next_pass().result for _ in range(2)] == [LiveResult.PUBLISHED] * 2


def test_every_waiting_artifact_is_listed_in_order_and_goes_out(world, capsys):
    a, b = world.mismatch()[0], world.submit(5.0)
    assert world.go("unlock") == 0 and f"in this order: {a.artifact_id}, {b.artifact_id}." in capsys.readouterr().out
    assert [world.next_pass().result for _ in range(2)] == [LiveResult.PUBLISHED] * 2 and world.db.get(WIND)["windMS"] == 5


def test_a_first_publish_that_was_never_acknowledged_may_be_unlocked(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    w = World(tmp_path, "memory", first=False)
    w.submit(4.0)
    LK.acquire(w.view, "wind", "p-dead", "2026-10-15T04:00:00Z")
    assert w.go("unlock") == 0 and "BASELINE_UNRECONCILED" in capsys.readouterr().out and not w.locked()


def test_the_rehearsal_goes_on_past_an_artifact_that_needs_its_first_review(world, capsys):
    a = world.killed("before")
    new = world.submit(6.0, sections=[lake_section(speed=6.0, scope="fleet-readiness", lakes=("synthetic_other",)), registry_section(version="n")])
    b = world.submit(5.0)
    assert world.go("unlock") == 0
    text = capsys.readouterr().out
    assert f"{new.artifact_id}: BASELINE_UNRECONCILED" in text and "watched first publish" in text and f"in this order: {a.artifact_id}, {b.artifact_id}." in text
    results = [world.live().publish(x).result for _, x in PR.pending(world.view, "wind", world.cutover)[0]]
    assert results == [LiveResult.PUBLISHED, LiveResult.BASELINE_UNRECONCILED, LiveResult.PUBLISHED]


def test_requests_the_publisher_ignores_do_not_block_the_way_out(world, capsys):
    LK.acquire(world.view, "wind", "p-dead", "2026-10-15T04:00:00Z")
    world.now += dt.timedelta(hours=1)
    with open(world.cutover_path) as fh:
        doc = json.load(fh)
    doc["brains"]["wind"]["approvalRef"] = "owner-approval-2026-12-30/new"
    with open(world.cutover_path, "w") as fh:
        json.dump(doc, fh)
    assert world.go("unlock") == 0 and "REQUEST_APPROVAL_MISMATCH" in capsys.readouterr().out and not world.locked()


def test_one_unreadable_brain_does_not_hide_the_others(world, monkeypatch, capsys):
    world.mismatch()
    real = world.connect
    monkeypatch.setattr(world, "connect", lambda b, c: real(b, c) if b == "wind" else (_ for _ in ()).throw(OSError("boom")))
    assert world.go("show") == 1
    text = capsys.readouterr().out
    assert "lake-brain could not be read" in text and "unlock: POSSIBLE" in text


def test_the_printed_commands_survive_a_name_with_a_space(world, capsys):
    world.mismatch()
    assert U.main(["unlock", "--brain", "wind", "--changed-by", "Michael Cather", *WHO[2:]], cloud=U.W.Cloud(run=world.run), connect=world.connect,
                  ask=lambda q: "UNLOCK wind", cutover_path=world.cutover_path) == 0
    assert "--changed-by 'Michael Cather'" in capsys.readouterr().out


@pytest.mark.parametrize("where,want", [("before", "PUBLISHED"), ("after", "RECOVERED")])
def test_a_lock_left_by_a_killed_publisher(world, where, want, capsys):
    ref = world.killed(where)
    assert world.live().publish(ref).result is LiveResult.LOCK_BUSY
    assert world.go("unlock") == 0
    assert f"{ref.artifact_id}: {want}" in capsys.readouterr().out and not world.locked()
    out = world.next_pass()
    assert out.result.value == want and out.record["artifactId"] == ref.artifact_id and world.db.get(WIND)["windMS"] == 8


def test_a_lock_with_nothing_waiting_is_lifted_only_when_live_matches_the_records(world, capsys):
    LK.acquire(world.view, "wind", "p-dead", "2026-10-15T04:00:00Z")
    world.now += dt.timedelta(hours=1)
    assert world.go("show") == 0 and "unlock: POSSIBLE" in capsys.readouterr().out
    world.db.update({PUB + "/pending": {"artifactId": "x"}})
    assert world.go("unlock") == 1 and world.locked()
    world.db.update({PUB + "/pending": None, PUB + "/artifactId": "someone-else"})
    assert world.go("unlock") == 1 and world.locked() and "does not match the Publisher's records" in capsys.readouterr().out
    assert world.prompts == []


def test_unlock_is_refused_when_the_next_publish_would_fail(world, capsys):
    world.mismatch()
    world.db.update({PUB + "/artifactId": "another-writer"})
    before = world.state()
    assert world.go("unlock") == 1
    text = capsys.readouterr().out
    assert "PRECONDITION_FAILED" in text and "Do not resume" in text and world.state() == before and world.prompts == []


@pytest.mark.parametrize("change,why", [
    (lambda w: setattr(w, "scheduler", "ENABLED"), "pause the scheduler"),
    (lambda w: setattr(w, "running", "1\n0"), "still running"),
    (lambda w: setattr(w, "commit", "cd" * 6), "git checkout -q --detach cdcdcdcdcdcd"),
    (lambda w: setattr(w, "commit", ""), "is deployed from ''"),
    (lambda w: setattr(w, "status", " M jobs/x.py"), "local changes"),
])
def test_a_failed_check_writes_nothing(world, change, why, capsys):
    world.mismatch()
    change(world)
    before = world.state()
    assert world.go("unlock") == 1 and why in capsys.readouterr().out and world.state() == before and world.prompts == []


def test_only_this_tools_own_files_may_differ_from_the_deployed_commit(world):
    world.status = "M  tools/ops/publisher_unlock.py\nA  tools/ops/wind_first_publish.py"
    assert world.go("show") == 0


def test_anything_but_the_typed_words_writes_nothing(world):
    world.mismatch()
    before = world.state()
    assert world.go("unlock", answer="yes") == 1 and world.state() == before


def test_an_unlocked_brain_is_left_alone(world, capsys):
    before = world.state()
    assert world.go("unlock") == 1 and "is not locked" in capsys.readouterr().out and world.state() == before


def test_a_young_lock_is_left_alone(world, capsys):
    LK.acquire(world.view, "wind", "p-now", world.now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    assert world.go("show") == 0 and "once nothing is running" in capsys.readouterr().out
    assert world.go("unlock") == 1 and "minutes old" in capsys.readouterr().out and world.locked()


def test_a_marker_that_changes_at_the_prompt_is_not_overwritten(world, capsys):
    world.mismatch()
    world.at_prompt = lambda: LK.quarantine(world.view, "wind", "p-new", "a new problem", "2026-10-15T09:00:00Z")
    assert world.go("unlock") == 1 and "changed while this ran" in capsys.readouterr().out
    assert LK.quarantined(world.view, "wind")["publishId"] == "p-new"


def test_a_resume_at_the_prompt_stops_it(world, capsys):
    world.mismatch()
    world.at_prompt = lambda: setattr(world, "scheduler", "ENABLED")
    assert world.go("unlock") == 1 and "pause the scheduler" in capsys.readouterr().out and world.locked()


def test_a_brain_outside_the_cutover_and_an_empty_reason_are_refused(world, capsys):
    assert U.main(["unlock", "--brain", "fish", *WHO], cloud=U.W.Cloud(run=world.run), connect=world.connect, cutover_path=world.cutover_path) == 1
    assert "not published centrally" in capsys.readouterr().out
    assert U.main(["unlock", "--brain", "wind", *WHO[:-1], " "], cloud=U.W.Cloud(run=world.run), connect=world.connect, cutover_path=world.cutover_path) == 1
    assert "must not be empty" in capsys.readouterr().out


def test_every_central_brain_has_a_packaged_release():
    with open(U.W.CUTOVER, encoding="utf-8") as fh:
        central = [b for b, e in json.load(fh)["brains"].items() if e["state"] == "CENTRAL"]
    dirs = U.release_dirs()
    assert central and all(os.path.exists(os.path.join(dirs[b], "knowledge-release.json")) for b in central)


def test_the_rehearsal_database_reads_like_the_real_one():
    real = FakeRtdb({"a": {"b": {"c": 1, "d": 2}}, "z": 1})
    sim = U.RehearsalDb(FakeRtdb(real.snapshot()))
    for u in ({"a/b/c": 5}, {"a/b/e/f": {"g": 1}}, {"a/b": {"x": {"y": 2}}}, {"a/b/x/y": None, "a/b/w": 3}, {"a/q": {"r": 1}}, {"z": None}, {"a/q/r": None}):
        real.update(u)
        sim.update(u)
        for p in ("a", "a/b", "a/b/c", "a/b/d", "a/b/e", "a/b/e/f/g", "a/b/x", "a/b/x/y", "a/b/w", "a/q", "a/q/r", "z", "nope/x"):
            assert (sim.get(p) or None) == (real.get(p) or None), (u, p)
