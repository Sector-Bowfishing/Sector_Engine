"""Sector Intelligence waits for a Water Temp run that was granted but not published yet (Sector_Ops #51, 2026-12-30).

Started in the cycle that grants Water Temp, or in the next, Sector Intelligence reads the previous Water Temp and its 6 h re-grant cooldown then hides the new one:
59 of 59 recorded runs one cycle after Water Temp read a stale state."""
import copy
import datetime as dt
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import orchestrate as OR                                                     # noqa: E402
from test_central_scheduling import world, stale_world                      # noqa: E402,F401  (fixture)
from test_control_plane import enabled_control, ago                          # noqa: E402
from sector_brain_platform import orchestration as O, runner_lease as RL     # noqa: E402
from sector_brain_platform.publisher.storage import MemoryObjectStore        # noqa: E402

pytestmark = pytest.mark.live_manifest

SI, WT = "sector-intelligence", "water-temp"
POLICY = {"schema": "sector-runner-policy-v1", "defaultPrimary": "cloud", "primary": {SI: "pulse", WT: "pulse", "lake-brain": "pulse"}, "failover": {"enabled": False, "brains": []}}
NOW = dt.datetime(2026, 12, 30, 12, 50, tzinfo=dt.timezone.utc)


class Args:
    artifact_store_dir, artifact_bucket = "x", None


def granted(store, brain, minutes_ago, now=NOW):
    at = now - dt.timedelta(minutes=minutes_ago)
    RL.grant(RL.orchestrator_view(store), POLICY, brain, "pulse", f"{brain}-{at:%Y%m%dT%H%MZ}", at)


def pending(monkeypatch, store, manifest=None, brain=SI):
    monkeypatch.setattr(OR, "build_publication_store", lambda d, b=None: store)
    return OR.upstream_grant_pending(Args, manifest or O.load_manifest(), brain, NOW)


@pytest.mark.parametrize("minutes, waits", [(0, True), (60, True), (120, False), (360, False)])
def test_waits_in_the_granting_cycle_and_the_next_one_only(monkeypatch, minutes, waits):
    store = MemoryObjectStore()
    granted(store, WT, minutes)
    why = pending(monkeypatch, store)
    assert (why or "").startswith(f"UPSTREAM_GRANTED:{WT}:") is waits and (why is not None) is waits


def test_only_the_declared_edge_waits(monkeypatch):
    store = MemoryObjectStore()
    granted(store, "lake-brain", 0)                                          # Lake is granted every hour: waiting for it would hold Sector Intelligence for ever
    assert pending(monkeypatch, store) is None
    granted(store, WT, 60)
    man = copy.deepcopy(O.load_manifest())
    for d in man["brains"][SI]["dependencies"]:
        d.pop("waitAfterGrantMinutes", None)
    assert pending(monkeypatch, store, man) is None
    assert {(b, d["id"]): d["waitAfterGrantMinutes"] for b, v in O.load_manifest()["brains"].items() for d in v.get("dependencies", [])
            if "waitAfterGrantMinutes" in d} == {(SI, WT): 90}


def test_the_wait_is_shorter_than_the_upstream_cadence():
    man = O.load_manifest()
    assert 90 < OR.regrant_cooldown_minutes(man, WT)                         # so a failing or never-publishing Water Temp cannot hold it twice in a row


def test_an_unreadable_store_does_not_hold_and_says_so(monkeypatch, capsys):
    class Broken:
        def list(self, prefix):
            raise OSError("down")
    assert pending(monkeypatch, None) is None and capsys.readouterr().out == ""
    assert pending(monkeypatch, Broken()) is None and "upstream grants unreadable (OSError): not waiting" in capsys.readouterr().out


def test_a_dry_run_reports_the_wait_and_grants_nothing(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    granted(store, WT, 60, dt.datetime.now(dt.timezone.utc))
    assert "UPSTREAM_GRANTED" in cycle(world, monkeypatch, capsys, store, ["--dry-run"]) and RL.read(store, SI)[0] is None


@pytest.mark.parametrize("value, ok", [(90, True), (180, True), (0, False), (-5, False), (181, False), ("90", False), (True, False)])
def test_the_manifest_refuses_a_bad_wait(value, ok):
    man = copy.deepcopy(O.load_manifest())
    next(d for d in man["brains"][SI]["dependencies"] if d["id"] == WT)["waitAfterGrantMinutes"] = value
    assert (not [e for e in O.validate_manifest(man) if "waitAfterGrantMinutes" in e]) is ok


def cycle(world, monkeypatch, capsys, store, extra=()):
    """One real orchestrate.main() cycle in which Sector Intelligence's own plan says PUBLISH; returns its output."""
    setup, _ = world
    monkeypatch.setattr(OR, "build_publication_store", lambda d, b=None: store)
    monkeypatch.setattr(RL, "load_policy", lambda path=None: POLICY)
    monkeypatch.setitem(OR.EXECUTORS, SI, OR.intelligence_executor({"SI_ARTIFACT_JOB": "1"}))
    t = stale_world(enabled_control())
    t["brains"]["wind"]["lastSuccessfulRun"] = ago(0)
    t["brains"]["water-clarity"]["lastSuccessfulRun"] = ago(1)
    t["brains"]["lake-brain"]["lastSuccessfulRun"] = ago(0.5)
    t["brains"].setdefault(WT, {})["lastSuccessfulRun"] = ago(1)
    t["brains"].setdefault(SI, {"status": "CALIBRATION", "version": "1", "stalenessModel": "FINGERPRINT"})
    setup(t)
    capsys.readouterr()
    assert OR.main(["--runner-leases", "--artifact-store-dir", "x", *extra]) == 0
    return capsys.readouterr().out


def test_a_real_cycle_holds_then_grants(world, monkeypatch, capsys):
    now = dt.datetime.now(dt.timezone.utc)
    store = MemoryObjectStore()
    granted(store, WT, 60, now)
    out = cycle(world, monkeypatch, capsys, store)
    assert f"runner lease: UPSTREAM_GRANTED:{WT}:" in out and RL.read(store, SI)[0] is None
    store = MemoryObjectStore()
    granted(store, WT, 120, now)
    out = cycle(world, monkeypatch, capsys, store)
    assert f"LEASE {SI}" in out and RL.read(store, SI)[0]["holder"] == "pulse"


def test_an_admin_run_never_waits(world, monkeypatch, capsys):
    store = MemoryObjectStore()
    granted(store, WT, 0, dt.datetime.now(dt.timezone.utc))
    out = cycle(world, monkeypatch, capsys, store, ["--run-now", SI, "--requested-by", "test", "--admin-reason", "test"])
    assert "UPSTREAM_GRANTED" not in out and f"LEASE {SI}" in out
