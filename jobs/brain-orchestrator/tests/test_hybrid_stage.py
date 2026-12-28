"""Staged hybrid moves for Lake, Water Temp and Wind (tools/ops/hybrid_stage.py; Roadmap Sector_Ops #23 section 2, Sector_Ops #51).

The staged fragments are read by no runtime. Lake is APPLIED (owner, Sector_Ops #51, 2026-11-12): the live policies name Water Clarity and Lake, and
`check` verifies Lake's live entries against its fragment. Wind is applied by its cutover PR, the last of the four. Applied in memory (to the policies as they were before the
Lake flip, for Lake), each fragment gives policies the REAL loaders accept, and the cycle watchdog then allows exactly that Brain's lease, grants,
artifacts and lake-bounded publications."""
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ops"))

import hybrid_stage as HS                                                     # noqa: E402
from sector_brain_platform import cycle_watchdog as WD                       # noqa: E402
from sector_brain_platform import runner_lease as RL                         # noqa: E402
from sector_brain_platform.publisher.storage import MemoryObjectStore        # noqa: E402

pytestmark = [pytest.mark.watchdog]

NOW = dt.datetime(2026, 11, 20, 12, 0, tzinfo=dt.timezone.utc)
STAGED = ()
APPLIED = ("lake-brain", "water-temp", "sector-intelligence", "wind")
WIND_REF = "owner-approval-2026-12-28/sector-ops-51-wind-on-pulse"
LAKE_REF = "owner-approval-2026-11-12/sector-ops-51-lake-on-pulse"
WT_REF = "owner-approval-2026-11-16/sector-ops-51-b1-b5"
WT_ORD = "owner-approval-2026-11-15/sector-ops-51#WT-ORD"


def live():
    """The live policies with every APPLIED Brain taken out again: the world each fragment is merged into (Lake: the policies before its flip)."""
    r, w, c = HS._read(HS.RUNNER_POLICY), HS._read(HS.WATCHDOG_POLICY), HS._read(HS.CUTOVER)
    for b in APPLIED:
        r["primary"].pop(b, None)
        r.get("approvals", {}).pop(b, None)
        w["brains"].pop(b, None)
        c["brains"].pop(b, None)
    return r, w, c


def committed():
    return HS._read(HS.RUNNER_POLICY), HS._read(HS.WATCHDOG_POLICY), HS._read(HS.CUTOVER)


def _pre_flip_files(tmp_path, monkeypatch):
    for name, doc in zip(("runner.json", "watchdog.json", "cutover.json"), live()):
        (tmp_path / name).write_text(json.dumps(doc, indent=2) + "\n")
    monkeypatch.setattr(HS, "RUNNER_POLICY", str(tmp_path / "runner.json"))
    monkeypatch.setattr(HS, "WATCHDOG_POLICY", str(tmp_path / "watchdog.json"))
    monkeypatch.setattr(HS, "CUTOVER", str(tmp_path / "cutover.json"))


def put(store, key, doc):
    store.put(key, json.dumps(doc).encode())


def test_wind_is_applied_hourly_and_the_cloud_can_no_longer_start_it():
    r, w, c = committed()
    assert RL.primary(RL.load_policy(), "wind") == "pulse" and HS.verify(r, w, c, "wind") == []
    assert {r["approvals"]["wind"], w["brains"]["wind"]["approvalRef"], c["brains"]["wind"]["approvalRef"]} == {WIND_REF}
    assert json.loads(HS._text(HS.MANIFEST))["brains"]["wind"]["freshness"] == {"staleAfterHours": 1.5, "dueAfterHours": 0.75}
    assert RL.cloud_may_start(MemoryObjectStore(), RL.load_policy(), "wind", NOW) == (False, "PRIMARY_PULSE_FAILOVER_OFF")


def test_lake_is_applied_and_its_live_entries_match_its_fragment():
    r, w, c = committed()
    assert RL.primary(RL.load_policy(), "lake-brain") == "pulse" and r["approvals"]["lake-brain"] == LAKE_REF
    assert w["brains"]["lake-brain"]["approvalRef"] == LAKE_REF and c["brains"]["lake-brain"]["approvalRef"] == LAKE_REF
    assert HS.is_live("lake-brain", r, w, c) and HS.live_problems(HS.fragments()["lake-brain"], r, w, c) == []


def test_water_temp_is_applied_ahead_of_wind_with_the_owners_order_review():
    r, w, c = committed()
    assert RL.primary(RL.load_policy(), "water-temp") == "pulse" and r["approvals"]["water-temp"] == WT_REF
    assert w["brains"]["water-temp"]["approvalRef"] == WT_REF and c["brains"]["water-temp"]["approvalRef"] == WT_REF
    assert c["brains"]["water-temp"]["orderReviewRef"] == WT_ORD
    assert HS.is_live("water-temp", r, w, c) and HS.live_problems(HS.fragments()["water-temp"], r, w, c) == []


def test_live_check_catches_drift_between_the_live_policies_and_the_fragment():
    f = HS.fragments()["lake-brain"]
    r, w, c = committed()
    w["brains"]["lake-brain"]["lakes"] = w["brains"]["lake-brain"]["lakes"] + ["Lake_Lanier_GA"]
    assert any("holder/lakes differ" in p for p in HS.live_problems(f, r, w, c))
    r, w, c = committed()
    del c["brains"]["lake-brain"]["orderReviewRef"]
    assert any("order review" in p for p in HS.live_problems(f, r, w, c))
    r, w, c = committed()
    assert any("still lists" in p for p in HS.live_problems(dict(f, blockers=["x"]), r, w, c))
    r, w, c = committed()
    w["brains"]["lake-brain"]["approvalRef"] = "other"
    assert any("approvalRefs" in p for p in HS.live_problems(f, r, w, c))


def test_no_runtime_reads_the_stage_folder():
    out = subprocess.run(["git", "grep", "-l", "hybrid-stage", "--", "jobs", "brains"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert [p for p in out if not p.startswith("jobs/brain-orchestrator/tests/")] == []


def test_fragments_ordered_by_readiness_each_with_its_blockers():
    frags = HS.fragments()
    assert sorted(frags) == sorted(STAGED + APPLIED)
    assert [b for b, _ in sorted(frags.items(), key=lambda kv: kv[1]["readiness"])] == ["lake-brain", "water-temp", "sector-intelligence", "wind"]
    for f in frags.values():
        if f["brainId"] in APPLIED:
            assert f["blockers"] == [], f"{f['brainId']} is live: applying it confirmed its blockers were done"
        else:
            assert f["blockers"], f"{f['brainId']} is not ready: its blockers must be listed"
        assert f["watchdog"]["holder"] == "pulse" == f["runnerPolicy"]["primary"]


def test_public_fragments_carry_no_iam_detail():
    for f in HS.fragments().values():
        text = json.dumps(f)
        for word in ("roles/", "serviceAccount", "iam.gserviceaccount.com", "objectCreator", "objectViewer", "objectUser"):
            assert word not in text, f"{f['brainId']}: {word} (IAM details live on Sector_Ops #51 only)"


@pytest.mark.parametrize("brain", ["lake-brain", "wind"])
def test_applied_in_memory_the_real_loaders_make_it_central_with_pulse_primary(brain):
    merged = HS.merged(HS.fragments()[brain], "owner-approval-test", *live())
    assert HS.verify(*merged, brain) == []
    pol = merged[0]
    assert RL.primary(pol, brain) == "pulse"
    ok, why = RL.cloud_may_start(MemoryObjectStore(), pol, brain, NOW)               # the legacy cloud job can no longer start
    assert (ok, why) == (False, "PRIMARY_PULSE_FAILOVER_OFF")
    assert RL.primary(pol, "water-clarity") == "pulse"                               # Water Clarity is untouched


def test_water_temp_carries_the_recorded_wt_ord_order_review():
    """Without the owner's WT-ORD review Water Temp would be refused (CUTOVER_ORDER: Wind first); the fragment now records it (D1, 2026-11-15)."""
    f = HS.fragments()["water-temp"]
    merged = HS.merged(dict(f, cutover={"state": "CENTRAL"}), "owner-approval-test", *live())
    probs = HS.verify(*merged, "water-temp")
    assert len(probs) == 1 and "CUTOVER_ORDER" in probs[0] and "wind" in probs[0]
    merged = HS.merged(f, "owner-approval-test", *live())
    assert merged[2]["brains"]["water-temp"]["orderReviewRef"] == WT_ORD and HS.verify(*merged, "water-temp") == []


def test_lake_carries_the_recorded_l2_order_review():
    _, _, c = HS.merged(HS.fragments()["lake-brain"], "owner-approval-test", *live())
    assert c["brains"]["lake-brain"]["orderReviewRef"] == "owner-approval-2026-11-02/sector-ops-50#L-2"


def _lake_world(lakes_written):
    s = MemoryObjectStore()
    put(s, "exports/runners/leases/water-clarity.json", {"holder": "pulse", "cycleId": "c1"})
    put(s, "exports/runners/leases/lake-brain.json", {"holder": "pulse", "cycleId": "l1"})
    put(s, "exports/runners/grants/lake-brain/l1.json", {"grantedAt": "2026-11-20T11:00:00Z"})
    put(s, "artifacts/lake-brain/sha256-l/artifact.json", {"lineage": {"generatedAt": "2026-11-20T11:20:00Z"}})
    put(s, "publishes/lake-brain/q1/record.json", {"mode": "LIVE", "result": "PUBLISHED", "status": "COMPLETE", "live": True, "publishedAt": "2026-11-20T11:50:00Z",
                                                   "pathSha256": {f"/lakes/{k}/states/lake": "x" for k in lakes_written}})
    return s


def test_the_watchdog_allows_the_staged_brain_once_applied_and_halts_outside_its_lakes():
    _, w, _ = HS.merged(HS.fragments()["lake-brain"], "owner-approval-test", *live())
    ctl = {"state": "ENABLED", "brains": {"water-clarity": {"enabled": True}, "lake-brain": {"enabled": True}}}
    execs = {"brain-orchestrator": [], "brain-publisher": []}
    res = WD.evaluate(w, store=_lake_world(["Guntersville_AL", "Lake_Hartwell_SC"]), executions=execs, control=ctl, now=NOW)
    assert [t.kind for t in res.trips] == []
    res = WD.evaluate(w, store=_lake_world(["Guntersville_AL", "Lake_Lanier_GA"]), executions=execs, control=ctl, now=NOW)
    assert [t.kind for t in res.trips] == ["PUBLISH_OUTSIDE_LAKES"]
    live_w = live()[1]                                                                # before the flip: the same world halts
    res = WD.evaluate(live_w, store=_lake_world(["Guntersville_AL"]), executions=execs, control=ctl, now=NOW)
    assert "LEASE_OUTSIDE_POLICY" in {t.kind for t in res.trips}


def test_a_cloud_start_of_the_legacy_job_still_halts_after_the_move():
    _, w, _ = HS.merged(HS.fragments()["lake-brain"], "owner-approval-test", *live())
    execs = {"lake-brain": [{"metadata": {"name": "lake-brain-x", "creationTimestamp": "2026-11-20T11:55:00Z"}}]}
    res = WD.evaluate(w, store=MemoryObjectStore(), executions=execs, control=None, now=NOW)
    assert "EXECUTION_OUTSIDE_POLICY" in {t.kind for t in res.trips}


def test_water_temp_apply_takes_the_owners_order_review(tmp_path, monkeypatch):
    _pre_flip_files(tmp_path, monkeypatch)                                             # the policies before the Water Temp (and Lake) flips
    base = ["apply", "--brain", "water-temp", "--approval-ref", "owner-approval-test", "--blockers-cleared", "--write"]
    assert HS.main(base) == 2                                                          # the recorded WT-ORD must be restated
    assert HS.main(base + ["--order-review-ref", "other"]) == 2
    assert HS.main(base + ["--order-review-ref", WT_ORD]) == 0
    assert json.loads((tmp_path / "cutover.json").read_text())["brains"]["water-temp"]["orderReviewRef"] == WT_ORD


def test_lake_names_must_be_rtdb_keys(tmp_path):
    f = json.load(open(os.path.join(HS.STAGE_DIR, "lake-brain.json")))
    f["watchdog"]["lakes"] = ["Guntersville|AL"]
    (tmp_path / "lake-brain.json").write_text(json.dumps(f))
    with pytest.raises(HS.StageError):
        HS.load_fragment(str(tmp_path / "lake-brain.json"))


def test_merge_refuses_no_approval_and_a_brain_already_live():
    f = HS.fragments()["lake-brain"]
    with pytest.raises(HS.StageError):
        HS.merged(f, " ", *live())
    r, w, c = HS.merged(f, "owner-approval-test", *live())
    with pytest.raises(HS.StageError):
        HS.merged(f, "again", r, w, c)


def test_apply_refuses_open_blockers_and_writes_only_with_write(tmp_path, monkeypatch, capsys):
    _pre_flip_files(tmp_path, monkeypatch)
    real = HS.fragments
    monkeypatch.setattr(HS, "fragments", lambda *a: {b: (dict(f, blockers=["an open blocker"]) if b in APPLIED else f) for b, f in real(*a).items()})
    before = {p.name: p.read_text() for p in tmp_path.iterdir()}
    assert HS.main(["apply", "--brain", "lake-brain", "--approval-ref", "owner-approval-test"]) == 2          # blockers open
    assert HS.main(["apply", "--brain", "nope", "--approval-ref", "x"]) == 2
    assert HS.main(["apply", "--brain", "water-temp", "--approval-ref", "x", "--blockers-cleared"]) == 2     # the order review is not restated
    assert HS.main(["apply", "--brain", "lake-brain", "--approval-ref", "owner-approval-test", "--blockers-cleared"]) == 2   # L-2 not restated
    assert HS.main(["apply", "--brain", "lake-brain", "--approval-ref", "owner-approval-test", "--blockers-cleared", "--order-review-ref", "other"]) == 2
    L2 = ["--order-review-ref", "owner-approval-2026-11-02/sector-ops-50#L-2"]
    assert HS.main(["apply", "--brain", "lake-brain", "--approval-ref", "owner-approval-test", "--blockers-cleared"] + L2) == 0
    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == before                                     # diff only
    assert HS.main(["apply", "--brain", "lake-brain", "--approval-ref", "owner-approval-test", "--blockers-cleared", "--write"] + L2) == 0
    assert json.loads((tmp_path / "cutover.json").read_text())["brains"]["lake-brain"]["orderReviewRef"] == L2[1]
    assert RL.primary(RL.load_policy(str(tmp_path / "runner.json")), "lake-brain") == "pulse"
    assert "lake-brain" in WD.load_policy(str(tmp_path / "watchdog.json"))["brains"]
    assert HS.main(["apply", "--brain", "lake-brain", "--approval-ref", "again", "--blockers-cleared"] + L2) == 2   # already live


def test_check_and_show_run_against_the_committed_files(capsys):
    assert HS.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "lake-brain: LIVE (applied), OK" in out and "wind: LIVE (applied), OK" in out and "water-temp: LIVE (applied), OK" in out
    assert HS.main(["show"]) == 0


def test_sector_intelligence_is_applied_ahead_of_wind_and_water_temp_only_on_its_order_review():
    """SI is step 5 (publishes last); it is CENTRAL ahead of Wind only on the owner's SI-ORD review (B3, Sector_Ops #51, 2026-11-16)."""
    r, w, c = committed()
    assert c["brains"]["sector-intelligence"]["orderReviewRef"] == "owner-approval-2026-11-16/sector-ops-51-b1-b5#SI-ORD"
    assert HS.is_live("sector-intelligence", r, w, c) and HS.live_problems(HS.fragments()["sector-intelligence"], r, w, c) == []
    c = {**c, "brains": {b: v for b, v in c["brains"].items() if b != "wind"}}         # as it was before Wind's own cutover
    c2 = {**c, "brains": {**c["brains"], "sector-intelligence": {k: v for k, v in c["brains"]["sector-intelligence"].items() if k != "orderReviewRef"}}}
    assert any("CUTOVER_ORDER" in p for p in HS.verify(r, w, c2, "sector-intelligence"))
    assert RL.primary(RL.load_policy(), "sector-intelligence") == "pulse" and RL.primary(RL.load_policy(), "water-clarity") == "pulse"


# ------------------------------------------------------------------------------------ Wind's run cadence (hourly on Pulse, Sector_Ops #51 comment 7860536067)
def _wind_files(tmp_path, monkeypatch):
    """Copies of the committed files without Wind, so these tests read the same before and after Wind's flip."""
    r, w, c = committed()
    for d in (r["primary"], r["approvals"], w["brains"], c["brains"]):
        d.pop("wind", None)
    manifest = json.loads(HS._text(HS.MANIFEST))
    manifest["brains"]["wind"]["freshness"].pop("dueAfterHours", None)
    for attr, name, text in (("RUNNER_POLICY", "runner.json", HS._render(r)), ("WATCHDOG_POLICY", "watchdog.json", HS._render(w)),
                             ("CUTOVER", "cutover.json", HS._render(c)), ("MANIFEST", "manifest.json", HS._render(manifest))):
        (tmp_path / name).write_text(text)
        monkeypatch.setattr(HS, attr, str(tmp_path / name))
    return manifest


def _grants_in_a_day(monkeypatch, manifest, policy):
    import orchestrate as OR
    store = MemoryObjectStore()
    monkeypatch.setattr(OR, "build_publication_store", lambda *a: store)
    monkeypatch.setattr(RL, "load_policy", lambda *a: policy)
    args = type("A", (), {"artifact_store_dir": "x", "artifact_bucket": None, "dry_run": False, "no_execute": False})()
    cool, n = OR.regrant_cooldown_minutes(manifest, "wind"), 0
    for h in range(24):                                                              # the real hourly tick (:50), a few minutes early or late
        ok, _, _ = OR.grant_to_primary(args, "wind", dt.datetime(2026, 12, 28, h, 50 + (h % 3) * 4 - 4, tzinfo=dt.timezone.utc), cool)
        n += ok
    return n


def test_apply_makes_wind_hourly_and_without_it_wind_would_run_every_second_hour(tmp_path, monkeypatch, capsys):
    before = _wind_files(tmp_path, monkeypatch)
    argv = ["apply", "--brain", "wind", "--approval-ref", "owner-approval-2026-12-27/test", "--blockers-cleared"]
    files = {p.name: p.read_text() for p in tmp_path.iterdir()}
    assert HS.main(argv) == 0 and "dueAfterHours" in capsys.readouterr().out
    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == files              # diff only
    assert HS.main(argv + ["--write"]) == 0
    after = json.loads((tmp_path / "manifest.json").read_text())
    assert after["brains"]["wind"]["freshness"] == {"staleAfterHours": 1.5, "dueAfterHours": 0.75}
    after["brains"]["wind"]["freshness"].pop("dueAfterHours")
    assert after == before                                                           # nothing else in the manifest moved
    policy = json.loads((tmp_path / "runner.json").read_text())
    assert _grants_in_a_day(monkeypatch, before, policy) == 12
    assert _grants_in_a_day(monkeypatch, json.loads((tmp_path / "manifest.json").read_text()), policy) == 24


def test_check_refuses_an_applied_wind_with_a_placeholder_approval_open_blockers_or_the_old_cadence(tmp_path, monkeypatch, capsys):
    _wind_files(tmp_path, monkeypatch)
    old_manifest, real = (tmp_path / "manifest.json").read_text(), HS.fragments
    argv = ["apply", "--brain", "wind", "--blockers-cleared", "--write", "--approval-ref"]
    clean = {p.name: p.read_text() for p in tmp_path.iterdir()}
    assert HS.main(argv + ["owner-approval-PENDING/sector-ops-51-wind"]) == 0
    monkeypatch.setattr(HS, "fragments", lambda *a: {b: dict(f, blockers=["still open"] if b == "wind" else []) for b, f in real(*a).items()})
    assert HS.main(["check"]) == 1
    out = capsys.readouterr().out
    assert "placeholder" in out and "still lists 1 blockers" in out
    for name, text in clean.items():
        (tmp_path / name).write_text(text)
    assert HS.main(argv + ["owner-approval-2026-12-27/test"]) == 0
    monkeypatch.setattr(HS, "fragments", lambda *a: {b: dict(f, blockers=[]) for b, f in real(*a).items()})
    capsys.readouterr()
    assert HS.main(["check"]) == 0 and "wind: LIVE (applied), OK" in capsys.readouterr().out
    (tmp_path / "manifest.json").write_text(old_manifest)
    assert HS.main(["check"]) == 1 and "dueAfterHours differs" in capsys.readouterr().out


def test_the_cadence_edit_keeps_the_hand_formatted_manifest_and_touches_one_line():
    doc = json.loads(HS._text(HS.MANIFEST))
    base = HS._text(HS.MANIFEST)
    if "dueAfterHours" in doc["brains"]["wind"]["freshness"]:                        # after Wind's flip there is nothing left to set
        assert HS.with_cadence(HS.fragments()["wind"], base) == base
        return
    out = HS.with_cadence(HS.fragments()["wind"], base)
    a, b = base.splitlines(), out.splitlines()
    assert len(a) == len(b) and len([1 for x, y in zip(a, b) if x != y]) == 1
    assert HS.with_cadence(HS.fragments()["wind"], out) == out                       # idempotent
    assert HS.with_cadence(HS.fragments()["lake-brain"], base) == base               # no cadence in the fragment: untouched


@pytest.mark.parametrize("bad", [{}, {"dueAfterHours": 0}, {"dueAfterHours": True}, {"dueAfterHours": "1"}, {"dueAfterHours": 1, "staleAfterHours": 9}, None, []])
def test_a_fragment_may_set_only_a_positive_run_cadence(tmp_path, bad):
    f = json.load(open(os.path.join(HS.STAGE_DIR, "wind.json")))
    (tmp_path / "wind.json").write_text(json.dumps(dict(f, freshness=bad)))
    with pytest.raises(HS.StageError):
        HS.load_fragment(str(tmp_path / "wind.json"))


def test_a_cadence_the_staleness_rule_would_not_allow_is_refused():
    base = HS._text(HS.MANIFEST)
    f = HS.fragments()["wind"]
    with pytest.raises(HS.StageError, match="must be below"):
        HS.with_cadence(dict(f, freshness={"dueAfterHours": 1.5}), base)
    with pytest.raises(HS.StageError, match="no freshness.staleAfterHours"):
        HS.with_cadence(dict(f, brainId="nope"), base)


@pytest.mark.parametrize("ref", ["TODO", "owner-approval-PENDING/x", "check-only", "owner-approval-2026-12-27", "<approvalRef>"])
def test_only_a_dated_owner_approval_is_accepted_for_a_live_brain(ref):
    f = dict(HS.fragments()["lake-brain"])
    r, w, c = committed()
    r["approvals"]["lake-brain"] = w["brains"]["lake-brain"]["approvalRef"] = c["brains"]["lake-brain"]["approvalRef"] = ref
    assert any("placeholder" in p for p in HS.live_problems(f, r, w, c))


def test_the_cadence_edit_refuses_a_layout_it_would_get_wrong():
    """An earlier "wind" object takes the textual edit; the re-parse must notice and refuse instead of writing the wrong place."""
    text = json.dumps({"decoy": {"wind": {"freshness": {"staleAfterHours": 9}}}, "brains": {"wind": {"freshness": {"staleAfterHours": 1.5}}}})
    with pytest.raises(HS.StageError, match="edit it by hand"):
        HS.with_cadence(HS.fragments()["wind"], text)


def test_check_reports_a_staged_cadence_that_could_not_be_applied(tmp_path, monkeypatch, capsys):
    manifest = _wind_files(tmp_path, monkeypatch)
    del manifest["brains"]["wind"]["freshness"]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    assert HS.main(["check"]) == 1 and "wind: control_manifest" in capsys.readouterr().out
