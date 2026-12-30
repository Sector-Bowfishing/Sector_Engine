"""brain-publisher (the recurring central Publisher job): one bounded pass against FAKE clients only. No production service, credential or network is touched."""
import datetime as dt
import json
import os
import re

import pytest

import publish_job as J
from gatep_fixtures import bundle, lake_section, registry_section, source_section
from live_rig import Rig
from publisher_fixtures import LAKE_A
from sector_brain_platform import execution_control as EC
from sector_brain_platform import publication_requests as PR
from sector_brain_platform.publisher import PublishHistory, default_registry
from sector_brain_platform.publisher.storage import AccessDenied, StorageError, orchestrator_view
from sector_brain_platform.publisher_live import locks as LK
from sector_brain_platform.publisher_live.authorization import BrainAuthorization, LiveAuthorization
from sector_brain_platform.publisher_live.publisher import LivePublisher

HERE = os.path.dirname(os.path.abspath(__file__))
JOB = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(JOB))
APPROVAL = "approval/test/wind-cutover"
ENABLED = EC.parse({"schema": EC.SCHEMA, "state": "ENABLED", "approvalRef": "approval/test/resume", "brains": {"wind": {"enabled": True}}})
PAUSED = EC.parse({"schema": EC.SCHEMA, "state": "PAUSED", "brains": {}})


def cutover(tmp_path, brains=None):
    p = tmp_path / "cutover.json"
    p.write_text(json.dumps({"schema": "sector-publication-cutover-v1", "brains": brains if brains is not None else {"wind": {"state": "CENTRAL", "approvalRef": APPROVAL, "orderReviewRef": "review/test"}}}))
    return str(p)


class World:
    """One artifact store + fake Brain database; the Orchestrator writes requests, the job publishes through a LivePublisher whose history uses the job's own view."""
    def __init__(self, store_kind="memory"):
        self.rig = Rig(brains=("wind",), store_kind=store_kind)
        self.store, self.rtdb = self.rig.store, self.rig.rtdb
        self.made = []

    def publisher(self, brain):
        p = LivePublisher(default_registry(), PublishHistory(PR.publisher_job_view(self.store)), self.rtdb, LiveAuthorization(BrainAuthorization(brain, APPROVAL)),
                          clock=lambda: self.rig.clock)
        self.made.append(p)
        return p

    def produce(self, n=1, speed=None, minutes=0, approval=APPROVAL, reconcile=True):
        secs = [lake_section(speed=speed), registry_section(), source_section()] if speed is not None else None
        ref = self.rig.ref(bundle(n=n, minutes=minutes, sections=secs))
        if reconcile:
            self.publisher("wind").acknowledge_baseline(ref, approval_ref="approval/baseline/test")
        PR.write_request(orchestrator_view(self.store), PR.build_request(ref, approval_ref=approval, requested_at=f"2026-10-31T0{n}:00:00Z", run_id=f"run-{n}"))
        return ref

    def run(self, path, *, live, control=ENABLED, **kw):
        return J.run_pass(store=self.store, control=control, cutover_path=path, make_publisher=self.publisher, live=live, clock=lambda: self.rig.clock, **kw)


def test_paused_execution_control_holds_the_whole_pass_and_touches_nothing(tmp_path):
    w = World(); w.produce()
    made, calls = len(w.made), w.rtdb.calls
    rep = w.run(cutover(tmp_path), live=True, control=PAUSED)
    assert rep["status"] == "HELD" and rep["published"] == 0 and len(w.made) == made and w.rtdb.calls == calls
    assert J.run_pass(store=w.store, control=EC.parse(None), cutover_path=cutover(tmp_path), make_publisher=w.publisher, live=True)["status"] == "HELD"   # absent control = PAUSED


def test_an_admin_run_needs_an_explicit_reference(tmp_path):
    w = World(); w.produce()
    rep = w.run(cutover(tmp_path), live=True, control=PAUSED, admin_ref="admin/test/2026-10-31")
    assert rep["status"] == "DONE" and rep["published"] == 1 and rep["adminRef"] == "admin/test/2026-10-31"


def test_dry_run_prepares_the_exact_update_and_writes_nothing_anywhere(tmp_path):
    w = World(); w.produce()
    before = sorted(w.store.list("publishes/"))
    rep = w.run(cutover(tmp_path), live=False)
    r = rep["brains"]["wind"]["results"]
    assert rep["mode"] == "DRY_RUN" and len(r) == 1 and r[0]["result"] == "PUBLISHED" and r[0]["updatePaths"] > 0 and r[0]["applied"] is False
    assert rep["published"] == 0 and w.rtdb.calls == 0 and sorted(w.store.list("publishes/")) == before


def test_live_pass_publishes_once_and_the_next_pass_finds_nothing_pending(tmp_path):
    w = World(); w.produce()
    rep = w.run(cutover(tmp_path), live=True)
    assert rep["published"] == 1 and rep["brains"]["wind"]["results"][0]["applied"] is True
    assert w.rtdb.get("brains/wind/publication")["status"] == "COMPLETE"
    again = w.run(cutover(tmp_path), live=True)
    assert again["brains"]["wind"]["pending"] == 0 and again["published"] == 0              # decided in the Publisher's history: never submitted twice


def test_only_central_brains_with_the_matching_approval_are_considered(tmp_path):
    w = World(); w.produce()
    assert w.run(cutover(tmp_path, brains={}), live=True)["brains"] == {}                    # not in the cutover document: the Brain's direct writer is the writer
    w2 = World(); w2.produce(approval="approval/someone-else")
    rep = w2.run(cutover(tmp_path), live=True)
    assert rep["published"] == 0 and {p["kind"] for p in rep["problems"]} == {"REQUEST_APPROVAL_MISMATCH"}


def test_a_brain_disabled_in_the_execution_control_is_held(tmp_path):
    w = World(); w.produce()
    ctl = EC.parse({"schema": EC.SCHEMA, "state": "ENABLED", "approvalRef": "approval/test/resume", "brains": {"wind": {"enabled": False}}})
    rep = w.run(cutover(tmp_path), live=True, control=ctl)
    assert rep["brains"]["wind"]["status"] == "HELD" and rep["published"] == 0


def test_a_tampered_or_missing_artifact_is_never_published(tmp_path):
    w = World(); ref = w.produce()
    w.store.put(ref.location, b'{"tampered": true}')                                       # a later generation of the same key: the requested digest no longer matches
    rep = w.run(cutover(tmp_path), live=True)
    assert rep["published"] == 0 and rep["problems"][0]["kind"] == "ARTIFACT_DIGEST_MISMATCH"


def test_malformed_requests_are_reported_and_skipped(tmp_path):
    w = World(); w.produce()
    orchestrator_view(w.store).put(PR.PREFIX + "wind/junk.json", b"not json", if_generation_match=0)
    orchestrator_view(w.store).put(PR.PREFIX + "wind/other.json", json.dumps({"schema": PR.SCHEMA}).encode(), if_generation_match=0)
    rep = w.run(cutover(tmp_path), live=True)
    assert rep["published"] == 1 and {p["kind"] for p in rep["problems"]} == {"REQUEST_UNREADABLE", "REQUEST_SCHEMA"}


def test_the_pass_is_bounded(tmp_path):
    w = World()
    for n, speed in ((1, 3.0), (2, 9.0), (3, 14.0)):
        w.produce(n=n, speed=speed, minutes=n, reconcile=(n == 1))
    rep = w.run(cutover(tmp_path), live=True, max_artifacts=2)
    assert len(rep["brains"]["wind"]["results"]) == 2 and rep["brains"]["wind"]["status"] == "BUDGET_EXHAUSTED"


class Outage:
    """Storage errors on the Publisher's own records: the nth write whose key holds `part` fails, `landed` = it was stored and only the reply was lost."""
    def __init__(self, monkeypatch, store, part, nth=1, landed=False):
        real, self.n = store.put, 0

        def put(key, data, **kw):
            if part in key:
                self.n += 1
                if self.n == nth:
                    if landed:
                        real(key, data, **kw)
                    raise StorageError("injected: 503")
            return real(key, data, **kw)
        monkeypatch.setattr(store, "put", put)


def two_changes(w, n, speed, status, minutes):
    ref = w.rig.ref(bundle(n=n, minutes=minutes, sections=[lake_section(speed=speed), registry_section(status=status), source_section()]))
    PR.write_request(orchestrator_view(w.store), PR.build_request(ref, approval_ref=APPROVAL, requested_at=f"2026-10-31T0{n}:00:00Z", run_id=f"run-{n}"))
    return ref


def results(rep):
    return [(x["artifactId"], x["result"]) for x in rep["brains"]["wind"].get("results", [])]


def live_values(w):
    return w.rtdb.get(f"lakes/{LAKE_A}/states/wind")["windMS"], w.rtdb.get("brains/wind/status")


def heads_at(w):
    return {h["artifactId"] for k, h in PublishHistory(w.store).heads("wind").items() if k[0] in ("wind-lake-state-v1", "wind-registry-v1")}


def interrupted(w, path, monkeypatch, part, nth, landed=False):
    """A first artifact is live; a second one goes live, then storing its bookkeeping fails. -> (the second, the live values before it)"""
    w.produce(n=1, speed=3.0)
    assert w.run(path, live=True)["published"] == 1
    first = live_values(w)
    w.rig.clock += dt.timedelta(minutes=1)
    second = two_changes(w, 2, 9.0, "SHADOW", 2)
    with monkeypatch.context() as m:
        Outage(m, w.store, part, nth, landed)
        assert results(w.run(path, live=True)) == [(second.artifact_id, "ERROR")]
    assert live_values(w) == (9.0, "SHADOW")
    w.rig.clock += dt.timedelta(hours=1)
    return second, first


FAULTS = pytest.mark.parametrize("part,nth,landed", [(p, n, x) for p, n in (("/record.json", 1), ("/_heads/", 1), ("/_heads/", 2)) for x in (False, True)])


@pytest.mark.parametrize("kind", ["memory", "gcs"])
@FAULTS
def test_a_storage_error_after_a_publish_never_makes_the_next_artifact_skip_or_fail(tmp_path, monkeypatch, kind, part, nth, landed):
    """The third artifact puts the first one's values back: judged against the first one's baselines, it would be a SKIP."""
    w, path = World(kind), cutover(tmp_path)
    second, first = interrupted(w, path, monkeypatch, part, nth, landed)
    third, calls = two_changes(w, 3, 3.0, first[1], 3), w.rtdb.calls
    got = results(w.run(path, live=True))
    unrecorded = part == "/record.json" and not landed                                          # still waiting itself: recovered, as before
    assert got == ([(second.artifact_id, "RECOVERED")] if unrecorded else []) + [(third.artifact_id, "PUBLISHED")]
    assert w.rtdb.calls == calls + 1 and live_values(w) == first and heads_at(w) == {third.artifact_id}
    h = PublishHistory(w.store)
    last = h.get_record("wind", w.rtdb.get("brains/wind/publication")["publishId"])
    assert h.get_record("wind", last["previousPublishId"])["artifactId"] == second.artifact_id          # a rollback goes to the second one
    assert w.run(path, live=True)["brains"]["wind"]["pending"] == 0


@pytest.mark.parametrize("part,later_result", [("/record.json", "LOCK_BUSY"), ("/_heads/", "PUBLISHED")])
def test_the_next_artifact_of_the_same_pass_is_not_judged_on_a_half_moved_baseline(tmp_path, monkeypatch, part, later_result):
    w, path = World(), cutover(tmp_path)
    w.produce(n=1, speed=3.0)
    w.run(path, live=True)
    first = live_values(w)
    w.rig.clock += dt.timedelta(minutes=1)
    second, third = two_changes(w, 2, 9.0, "SHADOW", 2), two_changes(w, 3, 3.0, first[1], 3)
    with monkeypatch.context() as m:
        Outage(m, w.store, part)
        assert results(w.run(path, live=True)) == [(second.artifact_id, "ERROR"), (third.artifact_id, later_result)]
    w.rig.clock += dt.timedelta(hours=1)
    w.run(path, live=True)
    assert live_values(w) == first and heads_at(w) == {third.artifact_id}


def test_while_storage_still_fails_the_next_artifact_waits_without_a_record(tmp_path, monkeypatch):
    w, path = World(), cutover(tmp_path)
    _, first = interrupted(w, path, monkeypatch, "/_heads/", 2)
    third, before = two_changes(w, 3, 3.0, first[1], 3), w.store.list("publishes/wind/")
    with monkeypatch.context() as m:
        Outage(m, w.store, "/_heads/")
        assert results(w.run(path, live=True)) == [(third.artifact_id, "ERROR")]
    assert w.store.list("publishes/wind/") == before and b"HELD" not in w.store.get("publishes/wind/_locks/apply.json")
    assert results(w.run(path, live=True)) == [(third.artifact_id, "PUBLISHED")] and live_values(w) == first


@pytest.mark.parametrize("nth,third_result", [(1, "PUBLISHED"), (2, "PRECONDITION_FAILED")])
def test_an_interrupted_publication_that_was_undone_never_goes_live_again(tmp_path, monkeypatch, nth, third_result):
    """Everything put back, the publication node too."""
    w, path = World(), cutover(tmp_path)
    w.produce(n=1, speed=3.0)
    w.run(path, live=True)
    before = w.rtdb.snapshot()
    w.rig.clock += dt.timedelta(minutes=1)
    two_changes(w, 2, 9.0, "SHADOW", 2)
    with monkeypatch.context() as m:
        Outage(m, w.store, "/_heads/", nth)
        w.run(path, live=True)
    w.rtdb.tree = before
    heads = PublishHistory(w.store).heads("wind")
    assert w.run(path, live=True)["brains"]["wind"]["pending"] == 0 and w.rtdb.snapshot() == before
    third = two_changes(w, 3, 3.0, "BLOCKED", 3)
    assert results(w.run(path, live=True)) == [(third.artifact_id, third_result)]
    assert live_values(w) == ((3.0, "BLOCKED") if nth == 1 else (3.0, before["brains"]["wind"]["status"]))
    if nth == 2:
        assert PublishHistory(w.store).heads("wind") == heads


@pytest.mark.parametrize("nth", [1, 2, None], ids=["first-head", "second-head", "not-interrupted"])
def test_data_put_back_under_an_unchanged_publication_node_behaves_as_after_a_complete_publication(tmp_path, monkeypatch, nth):
    """What tools/ops/wind_first_publish.py restore leaves: the old data, with the node still naming the undone publication."""
    w, path = World(), cutover(tmp_path)
    w.produce(n=1, speed=3.0)
    w.run(path, live=True)
    before, first = w.rtdb.snapshot(), live_values(w)
    w.rig.clock += dt.timedelta(minutes=1)
    two_changes(w, 2, 9.0, "SHADOW", 2)
    with monkeypatch.context() as m:
        if nth:
            Outage(m, w.store, "/_heads/", nth)
        w.run(path, live=True)
    before["brains"]["wind"]["publication"] = w.rtdb.get("brains/wind/publication")
    w.rtdb.tree = before
    w.run(path, live=True)
    assert live_values(w) == first
    same, new = two_changes(w, 3, 9.0, "SHADOW", 3), two_changes(w, 4, 5.0, "BLOCKED", 4)
    assert results(w.run(path, live=True)) == [(same.artifact_id, "SKIP"), (new.artifact_id, "PUBLISHED")] and live_values(w) == (5.0, "BLOCKED")


def test_an_unrecorded_publication_still_holds_back_the_rest_after_another_error(tmp_path, monkeypatch):
    """Two storage errors in one pass: the second artifact's record, then a read for the third. The fourth puts the first one's values back."""
    w, path = World(), cutover(tmp_path)
    w.produce(n=1, speed=3.0)
    w.run(path, live=True)
    first = live_values(w)
    w.rig.clock += dt.timedelta(minutes=1)
    second, third, fourth = two_changes(w, 2, 9.0, "SHADOW", 2), two_changes(w, 3, 7.0, "SHADOW", 3), two_changes(w, 4, 3.0, first[1], 4)
    real, n = w.store.get, {"quarantine": 0}

    def get(key, *a):
        if key.endswith("quarantine.json"):
            n["quarantine"] += 1
            if n["quarantine"] == 2:
                raise StorageError("injected: 503")
        return real(key, *a)
    with monkeypatch.context() as m:
        Outage(m, w.store, "/record.json")
        m.setattr(w.store, "get", get)
        assert results(w.run(path, live=True)) == [(second.artifact_id, "ERROR"), (third.artifact_id, "ERROR"), (fourth.artifact_id, "LOCK_BUSY")]
    for _ in range(3):                                                                         # an hour apart
        w.rig.clock += dt.timedelta(hours=1)
        w.run(path, live=True)
    assert live_values(w) == first and heads_at(w) == {fourth.artifact_id}


def test_finishing_waits_for_another_runs_lock_and_leaves_it_held(tmp_path, monkeypatch):
    w, path = World(), cutover(tmp_path)
    interrupted(w, path, monkeypatch, "/_heads/", 2)
    third = two_changes(w, 3, 5.0, "BLOCKED", 3)
    LK.acquire(w.store, "wind", "another-run", "t")
    heads = PublishHistory(w.store).heads("wind")
    assert results(w.run(path, live=True)) == [(third.artifact_id, "LOCK_BUSY")]
    assert json.loads(w.store.get(LK.lock_key("wind"))) == {"state": "HELD", "publishId": "another-run", "since": "t"}
    assert PublishHistory(w.store).heads("wind") == heads


@pytest.mark.parametrize("a2", [1, 2])
@pytest.mark.parametrize("rb", [1, 2])
def test_a_rollback_interrupted_by_a_storage_error_holds_and_is_finished_too(tmp_path, monkeypatch, a2, rb):
    w, path = World(), cutover(tmp_path)
    _, first = interrupted(w, path, monkeypatch, "/_heads/", a2)
    with monkeypatch.context() as m:
        Outage(m, w.store, "/_heads/", rb)
        with pytest.raises(StorageError):
            w.publisher("wind").rollback("wind", w.rtdb.get("brains/wind/publication")["publishId"], approval_ref="approval/rb", reason="x")
    assert live_values(w) == first
    w.rig.clock += dt.timedelta(hours=1)
    assert w.run(path, live=True)["brains"]["wind"]["pending"] == 0 and live_values(w) == first
    third = two_changes(w, 3, 5.0, "BLOCKED", 3)
    assert results(w.run(path, live=True)) == [(third.artifact_id, "PUBLISHED")] and heads_at(w) == {third.artifact_id}


def test_a_dry_run_moves_no_head(tmp_path, monkeypatch):
    w, path = World(), cutover(tmp_path)
    interrupted(w, path, monkeypatch, "/_heads/", 1)
    two_changes(w, 3, 5.0, "BLOCKED", 3)
    heads, keys = PublishHistory(w.store).heads("wind"), w.store.list("publishes/")
    w.run(path, live=False)
    assert PublishHistory(w.store).heads("wind") == heads and w.store.list("publishes/") == keys


def test_the_request_module_reads_live_records_with_the_live_publishers_own_mode_name():
    from sector_brain_platform.publisher_live.model import LIVE_MODE
    assert PR.LIVE_MODE == LIVE_MODE


def test_requests_are_create_only_and_idempotent():
    w = World(); ref = w.rig.ref(bundle())
    req = PR.build_request(ref, approval_ref=APPROVAL, requested_at="2026-10-31T01:00:00Z", run_id="r")
    o = orchestrator_view(w.store)
    assert PR.write_request(o, req)[1] is True and PR.write_request(o, req)[1] is False
    with pytest.raises(ValueError):
        PR.write_request(o, {**req, "runId": "different"})
    with pytest.raises(ValueError):
        PR.build_request(ref, approval_ref=" ", requested_at="x", run_id="r")


# ------------------------------------------------------------------------------------------------------------- denied writes (identity split, repository half)
def test_the_publisher_job_view_cannot_write_artifacts_requests_or_the_orchestrator_ledger():
    w = World()
    v = PR.publisher_job_view(w.store)
    for key in ("artifacts/wind/x/artifact.json", PR.PREFIX + "wind/x.json", "exports/orchestrator/ledger.json", "scores/wind/x.json"):
        with pytest.raises(AccessDenied):
            v.put(key, b"{}", if_generation_match=0)
    v.put("publishes/wind/probe/record.json", b"{}", if_generation_match=0)                 # its own prefix only
    assert not hasattr(v, "delete")                                                          # immutable history: no delete at all


def test_the_orchestrator_view_cannot_write_publications_or_heads():
    o = orchestrator_view(World().store)
    for key in ("publishes/wind/x/record.json", "publishes/_heads/x.json", "artifacts/wind/x/artifact.json"):
        with pytest.raises(AccessDenied):
            o.put(key, b"{}", if_generation_match=0)


def test_the_live_publisher_in_the_job_refuses_platform_and_foreign_keys():
    from sector_brain_platform.publisher_live.security_model import AccessDenied as KeyDenied, assert_publisher_keys
    for key in ("scores/wind", "control/executionControlV1", "health/jobs/wind-hourly", "brains/water-clarity/status", "jobs/wind-hourly", "brains/wind/score"):
        with pytest.raises(KeyDenied):
            assert_publisher_keys("wind", {key: 1})


def test_the_job_arms_the_database_client_only_with_live_and_never_weakens_release_approval():
    src = open(os.path.join(JOB, "publish_job.py"), encoding="utf-8").read()
    assert re.findall(r"armed=([^)]*)\)", src) == ["True"] and "if a.live else _ReadOnlyRtdb(reader)" in src
    assert "require_approved=True" in src and "require_approved=False" not in src
    with pytest.raises(PermissionError):
        J._ReadOnlyRtdb(object()).update({"brains/wind/x": 1})


def test_the_deploy_definition_refuses_without_approval_defaults_to_dry_run_and_creates_no_schedule():
    sh = open(os.path.join(JOB, "deploy-job.sh"), encoding="utf-8").read()
    assert 'MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY:-}" != "yes"' in sh
    assert 'PUBLISHER_MODE="${PUBLISHER_MODE:-dry-run}"' in sh and "--live" not in sh.split("PUBLISHER_MODE")[0]
    assert not re.search(r"gcloud\s+scheduler\s+jobs\s+(create|update|resume)", sh)        # PL-15: started by brain-orchestrator only
    assert "add-iam-policy-binding" not in sh and "service-accounts create" not in sh       # identities and grants are a separate approved step (Sector_Ops 19)


def test_the_staged_image_runs_and_verifies_each_central_brains_packaged_release(tmp_path):
    """The deploy context alone (no repo): the job starts and refuses without a bucket; Water Clarity's packaged release verifies file by file, and is NOT approved, so a live
    publication through this job is refused by the release resolver until the release approval is recorded (Sector_Ops 18 D2). That dependency is deliberate and visible."""
    import subprocess
    import sys
    stage = tmp_path / "ctx"
    subprocess.run(["bash", os.path.join(JOB, "deploy-job.sh"), "--stage-only", str(stage)], check=True, capture_output=True, timeout=120)
    r = subprocess.run([sys.executable, "-I", "publish_job.py"], cwd=stage, capture_output=True, text=True, timeout=60, env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)})
    assert r.returncode == 2 and "REFUSED" in r.stderr
    from sector_brain_platform.knowledge_release import load_release
    from sector_brain_platform.publisher_live.release_resolver import PackagedReleaseResolver
    rel = load_release(str(stage / "releases" / "water-clarity"), "water-clarity")
    args = (rel["releaseId"], "image:knowledge-release.json", rel["releaseDigest"])
    assert PackagedReleaseResolver(str(stage / "releases" / "water-clarity"), "water-clarity", require_approved=False)(*args) is True
    assert PackagedReleaseResolver(str(stage / "releases" / "water-clarity"), "water-clarity", require_approved=True)(*args) is (rel["approvalStatus"] == "APPROVED")


def test_swift_brains_packaged_releases_stage_with_their_subfolders(tmp_path):
    """Sector_Ops #48 B5 / WT G4: Lake's and Water Temp's releases list files in subfolders; staging used to fail on them (2026-11-04)."""
    import json
    import subprocess
    cut = tmp_path / "cutover.json"
    cut.write_text(json.dumps({"schema": "sector-publication-cutover-v1", "brains": {b: {"state": "CENTRAL", "approvalRef": "test"} for b in ("lake-brain", "water-temp")}}))
    stage = tmp_path / "ctx"
    r = subprocess.run(["bash", os.path.join(JOB, "deploy-job.sh"), "--stage-only", str(stage)], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "STAGE_ONLY_CUTOVER": str(cut)})
    assert r.returncode == 0, r.stderr[-400:]
    from sector_brain_platform.knowledge_release import load_release
    from sector_brain_platform.publisher_live.release_resolver import PackagedReleaseResolver
    for b in ("lake-brain", "water-temp"):
        rel = load_release(str(stage / "releases" / b), b)
        assert PackagedReleaseResolver(str(stage / "releases" / b), b, require_approved=False)(rel["releaseId"], "image:knowledge-release.json", rel["releaseDigest"]) is True


def test_sector_intelligence_packaged_release_stages_and_resolves_against_its_own_artifact_lineage(tmp_path):
    """SI-A4 (SECTOR_INTELLIGENCE_JOB_PLAN_V1): with Intelligence CENTRAL in a test cutover, its packaged release (one file, catalog.json) stages into the Publisher context and the
    packaged resolver accepts exactly the lineage Intelligence's own artifact declares (run.load_knowledge -> publish_artifact -> lineage_triple). The release is NOT approved, so a
    live publication is refused until the approval is recorded: the same deliberate dependency as Water Clarity's. The reviewed cutover document is not changed."""
    import json
    import subprocess
    cut = tmp_path / "cutover.json"
    cut.write_text(json.dumps({"schema": "sector-publication-cutover-v1", "brains": {"sector-intelligence": {"state": "CENTRAL", "approvalRef": "test"}}}))
    stage = tmp_path / "ctx"
    r = subprocess.run(["bash", os.path.join(JOB, "deploy-job.sh"), "--stage-only", str(stage)], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "STAGE_ONLY_CUTOVER": str(cut)})
    assert r.returncode == 0, r.stderr[-400:]
    from sector_brain_platform.knowledge_release import lineage_triple, load_release
    from sector_brain_platform.publisher_live.release_resolver import PackagedReleaseResolver
    staged = str(stage / "releases" / "sector-intelligence")
    assert sorted(os.listdir(staged)) == ["catalog.json", "knowledge-release.json"]
    repo_rel = load_release(os.path.join(REPO, "brains", "sector-intelligence", "runtime"), "sector-intelligence")
    rel = load_release(staged, "sector-intelligence")
    assert (rel["releaseId"], rel["releaseDigest"]) == (repo_rel["releaseId"], repo_rel["releaseDigest"])
    triple = lineage_triple(repo_rel)                                              # what the Brain's artifact declares
    assert PackagedReleaseResolver(staged, "sector-intelligence", require_approved=False)(*triple) is True
    assert PackagedReleaseResolver(staged, "sector-intelligence", require_approved=True)(*triple) is (rel["approvalStatus"] == "APPROVED")
    assert PackagedReleaseResolver(staged, "sector-intelligence", require_approved=False)(triple[0], triple[1], "sha256:" + "0" * 64) is False
    shipped = json.load(open(os.path.join(REPO, "jobs", "brain-orchestrator", "publication-cutover.json")))["brains"].get("sector-intelligence")
    assert shipped is None or shipped["approvalRef"].startswith("owner-approval-")       # only an owner approval puts it there


# ---- CUSTOMER-lane copies (publisher_live/customer_lane.py; Sector_Ops #51 P1) ---------------------------------------------------------------------------

def test_without_a_customer_lane_the_report_is_unchanged(tmp_path):
    a, b = World(), World()
    a.produce(); b.produce()
    plain = a.run(cutover(tmp_path), live=True)
    wired = b.run(cutover(tmp_path), live=True, customer_lane=lambda brain, res: None)       # a lane that is not configured for the Brain
    strip = lambda rep: json.loads(json.dumps(rep).replace(rep["brains"]["wind"]["results"][0]["publishId"], "P"))   # publish ids are random per world
    assert strip(plain) == strip(wired) and "customerCopies" not in wired["brains"]["wind"]["results"][0]


def test_the_lane_runs_only_after_a_live_publication_and_its_report_is_attached(tmp_path):
    seen = []
    w = World(); w.produce()
    lane = lambda brain, res: seen.append((brain, res.result.value)) or {"copy": "x", "written": 0}
    assert w.run(cutover(tmp_path), live=False, customer_lane=lane)["brains"]["wind"]["results"][0].get("customerCopies") is None and seen == []
    rep = w.run(cutover(tmp_path), live=True, customer_lane=lane)
    assert seen == [("wind", "PUBLISHED")] and rep["brains"]["wind"]["results"][0]["customerCopies"] == {"copy": "x", "written": 0}


def test_a_customer_copy_failure_is_reported_and_never_undoes_the_publication(tmp_path):
    w = World(); w.produce()
    def boom(brain, res):
        raise RuntimeError("database refused")
    rep = w.run(cutover(tmp_path), live=True, customer_lane=boom)
    r = rep["brains"]["wind"]["results"][0]
    assert rep["published"] == 1 and r["applied"] is True and r["customerCopies"]["error"].startswith("RuntimeError")
    assert {"kind": "CUSTOMER_COPY_FAILED", "brainId": "wind", "why": r["customerCopies"]["error"]} in rep["problems"]
    assert w.rtdb.get("brains/wind/publication")["status"] == "COMPLETE"


def test_customer_switches_are_read_only_when_set_and_no_switch_means_no_lane():
    assert J.customer_env({}) == {} and J.make_customer_lane({}, lambda b: None, runner_for=lambda b: "cloud") is None
    env = J.customer_env({"PUBLISHER_CUSTOMER_CLARITY": "1", "PUBLISHER_CUSTOMER_WIND_MODEL": "1", "OTHER": "x"})
    assert env == {"PUBLISHER_CUSTOMER_CLARITY": "1"}                                       # only the wired copies
    assert J.make_customer_lane(env, lambda b: None, runner_for=lambda b: "pulse")("wind", object()) is None


def test_the_customer_lane_database_refuses_any_key_but_the_brains_own_copy():
    class Db:
        def __init__(self): self.sent = []
        def get(self, p): return None
        def update(self, u): self.sent.append(u)
    raw = Db()
    db = J._CustomerLaneDb(raw, "water-clarity")
    db.update({"customer/lakes/Wheeler_AL/clarity": {"status": "UNKNOWN"}})
    for bad in ({"customer/lakes/Wheeler_AL/waterTemp": {}}, {"brains/water-clarity/status": "BETA"}, {"lakes/Wheeler_AL/states/waterClarity": {}}):
        with pytest.raises(PermissionError):
            db.update(bad)
    assert raw.sent == [{"customer/lakes/Wheeler_AL/clarity": {"status": "UNKNOWN"}}]


def test_the_deploy_passes_customer_switches_only_when_set_and_only_0_or_1():
    sh = open(os.path.join(JOB, "deploy-job.sh"), encoding="utf-8").read()
    assert "for v in PUBLISHER_CUSTOMER_LAKE_LEVEL PUBLISHER_CUSTOMER_CLARITY PUBLISHER_CUSTOMER_WATER_TEMP PUBLISHER_CUSTOMER_INTELLIGENCE PUBLISHER_CUSTOMER_FISH; do" in sh
    assert '[[ -z "${!v+x}" ]] && continue' in sh and '[[ "${!v}" == "0" || "${!v}" == "1" ]]' in sh
    assert "DEPLOYMENT_VERSION=brain-publisher@$COMMIT$CUSTOMER_ENV" in sh
    assert not re.search(r"PUBLISHER_CUSTOMER_\w+=1", sh)                                  # nothing turns a copy on by default


# ---- the lake-fish copy (step 7) ---------------------------------------------------------------------------------------------------------------------

def test_the_fish_step_runs_once_only_in_a_live_enabled_pass_and_never_changes_a_publication(tmp_path):
    seen = []
    fish = lambda on: seen.append(on) or {"written": 0}
    w = World(); w.produce()
    assert "fishCopy" not in w.run(cutover(tmp_path), live=False, fish_copy=fish)
    assert w.run(cutover(tmp_path), live=True, control=PAUSED, fish_copy=fish)["status"] == "HELD" and seen == []
    rep = w.run(cutover(tmp_path), live=True, fish_copy=fish)
    assert seen == [False] and rep["fishCopy"] == {"written": 0} and rep["published"] == 1          # Fish is not enabled in ENABLED
    assert "fishCopy" not in w.run(cutover(tmp_path), live=True, fish_copy=lambda on: None)

    def boom(on):
        raise RuntimeError("bucket refused")
    rep = w.run(cutover(tmp_path), live=True, fish_copy=boom)
    assert rep["status"] == "DONE" and [p["brainId"] for p in rep["problems"]] == ["biological-state"]


FISH_ON = {"PUBLISHER_CUSTOMER_FISH": "1", "PUBLISHER_CUSTOMER_FISH_LIST": "gs://private-bkt/fish/list.json"}
FISH_COPY = {"Test_Lake_ZZ": {"fish": {"lakeId": "Test Lake|ZZ", "status": "AVAILABLE", "species": ["bowfin"]}}}


class FishDb:
    def __init__(self, **tree):
        self.tree, self.sent = tree, []

    def get(self, path):
        return self.tree.get(path.split("/")[0])

    def update(self, u):
        self.sent.append(u)


def fish_step(env, db, status=200, body=b"{}"):
    """The real reader over a fake HTTP transport."""
    from sector_brain_platform.object_bucket import read_object
    calls = []

    class Tok:
        def token(self):
            return "t"

    def transport(method, url, data, headers):
        calls.append((method, url))
        return status, body
    return J.make_fish_copy(env, db, lambda b, k: read_object(b, k, Tok(), transport=transport), publish_id="p"), calls


def test_the_fish_step_reads_a_list_at_any_private_object():
    lst = {"schema": "fish-presence-list-v1", "owner": "biological-state", "status": "APPROVED", "version": "1", "reviewedAt": J._iso(dt.datetime.now(dt.timezone.utc)),
           "lakes": [{"lakeId": "Test Lake|ZZ", "species": [{"speciesId": "bowfin", "evidence": "CONFIRMED"}]}]}
    db = FishDb(brains="BETA")
    step, calls = fish_step(FISH_ON, db, body=json.dumps(lst).encode())
    assert step(True)["written"] == 1 and list(db.sent[0]) == ["customer/lakes/Test_Lake_ZZ/fish"]


@pytest.mark.parametrize("env,status,body", [(FISH_ON, 404, b""), (FISH_ON, 403, b"gs://private-bkt/fish"), (FISH_ON, 200, b"not json"), (FISH_ON, 200, b"null"),
                                             ({"PUBLISHER_CUSTOMER_FISH": "1"}, 200, b"{}")])
def test_a_missing_or_unreadable_list_is_reported_without_its_location_and_withdraws_nothing(tmp_path, env, status, body):
    db = FishDb(brains="BETA", customer=FISH_COPY)
    rep = World().run(cutover(tmp_path), live=True, fish_copy=fish_step(env, db, status, body)[0], admin_ref="approval/test")
    assert db.sent == [] and [p["kind"] for p in rep["problems"]] == ["CUSTOMER_COPY_FAILED"] and "private-bkt" not in json.dumps(rep)


def test_the_fish_step_opens_nothing_unless_its_switch_is_on():
    assert fish_step({}, FishDb())[0] is None and fish_step({"PUBLISHER_CUSTOMER_FISH_LIST": "gs://bkt/list.json"}, FishDb())[0] is None
    step, calls = fish_step({**FISH_ON, "PUBLISHER_CUSTOMER_FISH": "0"}, db := FishDb(customer=FISH_COPY))
    assert step(True)["written"] == 1 and calls == [] and db.sent[0]["customer/lakes/Test_Lake_ZZ/fish"]["status"] == "UNKNOWN"
    step, calls = fish_step(FISH_ON, FishDb(brains="BETA"))
    step(True)
    assert calls == [("GET", "https://storage.googleapis.com/storage/v1/b/private-bkt/o/fish%2Flist.json?alt=media")]


@pytest.mark.parametrize("live,switch,wired", [(True, None, False), (True, "1", True), (False, "1", False)])
def test_main_wires_the_fish_step_only_live_and_only_with_its_switch(monkeypatch, live, switch, wired):
    from sector_brain_platform import rtdb
    seen = {}
    monkeypatch.setattr(rtdb.BrainRtdb, "get", lambda self, path: None)
    monkeypatch.setattr(J, "run_pass", lambda **kw: seen.update(kw) or {"brains": {}})
    monkeypatch.delenv("PUBLISHER_CUSTOMER_FISH", raising=False)
    if switch:
        monkeypatch.setenv("PUBLISHER_CUSTOMER_FISH", switch)
    assert J.main(["--artifact-bucket", "b"] + (["--live"] if live else [])) == 0
    assert (seen["fish_copy"] is not None) is wired
