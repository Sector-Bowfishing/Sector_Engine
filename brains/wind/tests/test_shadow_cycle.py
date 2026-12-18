"""shadow_cycle.py: one hourly cycle of the Wind Pulse shadow (wind-pulse-shadow-v1). Seal (no --emit, --read-rtdb), copy the sealed object to a
plain .json the report can read, then re-seal once per UTC day. Subprocesses are faked: nothing here runs Wind, reads a database or the network."""
from __future__ import annotations

import datetime as dt
import json
import os

import shadow_cycle as C

NOW = dt.datetime(2026, 12, 18, 6, 5, tzinfo=dt.timezone.utc)
KEY = "artifacts/wind/abc123/artifact.json"


class FakeRun:
    def __init__(self, artifact_dir, *, seal_rc=0, reseal_rc=0, generations=(1,), print_ref=True):
        self.calls, self.artifact_dir = [], artifact_dir
        self.seal_rc, self.reseal_rc, self.generations, self.print_ref = seal_rc, reseal_rc, generations, print_ref

    def __call__(self, argv):
        self.calls.append(argv)
        if argv[2].endswith("artifact_entry.py"):
            if self.seal_rc:
                return self.seal_rc, ""
            folder = os.path.join(self.artifact_dir, os.path.dirname(KEY))
            os.makedirs(folder, exist_ok=True)
            for g in self.generations:
                with open(os.path.join(self.artifact_dir, f"{KEY}.g{g}"), "w") as fh:
                    json.dump({"gen": g}, fh)
            ref = {"artifactId": "abc123", "location": KEY, "sha256": "sha256:0"}
            return 0, '{"ingest": {}}\n' + (json.dumps(ref) + "\n" if self.print_ref else "")
        return self.reseal_rc, ""


def dirs(tmp_path):
    return f"local:{tmp_path / 'archive'}", str(tmp_path / "art"), str(tmp_path / "seals"), str(tmp_path / "reseals")


def test_seal_never_emits_and_reads_live(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, now=NOW, run=run) == 0
    seal = run.calls[0]
    assert "--read-rtdb" in seal and "--emit" not in seal and seal[seal.index("--store") + 1] == store


def test_seal_copy_is_the_newest_generation_and_named_json(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    C.cycle(store, art, seals, reseals, now=NOW, run=FakeRun(art, generations=(1, 2)))
    with open(os.path.join(seals, "abc123.json")) as fh:
        assert json.load(fh) == {"gen": 2}


def test_first_seal_of_the_day_is_resealed_from_the_copy(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, now=NOW, run=run) == 0
    assert len(run.calls) == 2
    r = run.calls[1]
    assert r[2] == C.SHADOW_TOOL and r[3] == "reseal" and "--read-rtdb" in r
    assert r[r.index("--artifact") + 1] == os.path.join(seals, "abc123.json")
    assert r[r.index("--out") + 1] == os.path.join(reseals, "2026-12-18T06Z.json")


def test_no_second_reseal_the_same_utc_day(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    os.makedirs(reseals)
    open(os.path.join(reseals, "2026-12-18T01Z.json"), "w").close()
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, now=NOW, run=run) == 0
    assert len(run.calls) == 1


def test_a_failed_seal_passes_its_code_and_is_not_resealed(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    for rc in (1, 2, 3):
        run = FakeRun(art, seal_rc=rc)
        assert C.cycle(store, art, seals, reseals, now=NOW, run=run) == rc
        assert len(run.calls) == 1


def test_a_different_or_refused_reseal_is_exit_4(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    assert C.cycle(store, art, seals, reseals, now=NOW, run=FakeRun(art, reseal_rc=1)) == 4


def test_no_reference_is_exit_4_and_no_reseal(tmp_path):
    store, art, seals, reseals = dirs(tmp_path)
    run = FakeRun(art, print_ref=False)
    assert C.cycle(store, art, seals, reseals, now=NOW, run=run) == 4
    assert len(run.calls) == 1


def test_only_a_local_store(tmp_path):
    _, art, seals, reseals = dirs(tmp_path)
    run = FakeRun(art)
    assert C.cycle("gs://sector-wind-candidate/wind/v1", art, seals, reseals, now=NOW, run=run) == 2
    assert run.calls == []
