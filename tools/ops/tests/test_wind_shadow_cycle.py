"""tools/ops/wind_shadow_cycle.py: one hourly cycle of the Wind Pulse shadow (wind-pulse-shadow-v1). Seal (no --emit, --read-rtdb), copy the sealed object to a
plain .json the report can read, then re-seal once per UTC day of the named window. Subprocesses are faked: nothing here runs Wind, reads a
database or the network."""
from __future__ import annotations

import json
import os

import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wind_shadow_cycle as C                                                        # noqa: E402

KEY = "artifacts/wind/abc123/artifact.json"


class FakeRun:
    def __init__(self, artifact_dir, *, generated="2026-12-18T06:05:00Z", seal_rc=0, reseal_rc=0, generations=(1,), print_ref=True,
                 write_record=True):
        self.calls, self.artifact_dir, self.generated = [], artifact_dir, generated
        self.seal_rc, self.reseal_rc, self.generations, self.print_ref, self.write_record = seal_rc, reseal_rc, generations, print_ref, write_record

    def __call__(self, argv):
        self.calls.append(argv)
        if argv[2].endswith("artifact_entry.py"):
            if self.seal_rc:
                return self.seal_rc, ""
            os.makedirs(os.path.join(self.artifact_dir, os.path.dirname(KEY)), exist_ok=True)
            for g in self.generations:
                with open(os.path.join(self.artifact_dir, f"{KEY}.g{g}"), "w") as fh:
                    json.dump({"gen": g, "lineage": {"generatedAt": self.generated}}, fh)
            ref = {"artifactId": "abc123", "location": KEY, "sha256": "sha256:0"}
            return 0, '{"ingest": {}}\n' + (json.dumps(ref) + "\n" if self.print_ref else "")
        if self.write_record and self.reseal_rc in (0, 1):
            open(argv[argv.index("--out") + 1], "x").close()
        return self.reseal_rc, ""


def dirs(tmp_path, start="2026-12-18T06:00:00Z"):
    ws = tmp_path / "window-start"
    if start:
        ws.write_text(start + "\n")
    return f"local:{tmp_path / 'archive'}", str(tmp_path / "art"), str(tmp_path / "seals"), str(tmp_path / "reseals"), str(ws)


def test_seal_never_emits_and_reads_live(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0
    seal = run.calls[0]
    assert "--read-rtdb" in seal and "--emit" not in seal and seal[seal.index("--store") + 1] == store


def test_seal_copy_is_the_newest_generation_and_named_json(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    C.cycle(store, art, seals, reseals, ws, run=FakeRun(art, generations=(1, 2)))
    with open(os.path.join(seals, "abc123.json")) as fh:
        assert json.load(fh)["gen"] == 2


def test_first_seal_of_the_day_is_resealed_from_the_copy(tmp_path, capsys):
    store, art, seals, reseals, ws = dirs(tmp_path)
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0
    assert len(run.calls) == 2
    r = run.calls[1]
    assert r[2] == C.SHADOW_TOOL and r[3] == "reseal" and "--read-rtdb" in r
    assert r[r.index("--artifact") + 1] == os.path.join(seals, "abc123.json")
    assert r[r.index("--out") + 1] == os.path.join(reseals, "2026-12-18T06Z.json")
    assert '"resealEqual": true' in capsys.readouterr().out


def test_the_day_is_the_seals_own_generated_at(tmp_path):
    """A seal generated at 23:55Z on the 17th that finishes after midnight is day 17's re-seal, not the 18th's."""
    store, art, seals, reseals, ws = dirs(tmp_path, start="2026-12-17T00:00:00Z")
    run = FakeRun(art, generated="2026-12-17T23:55:00Z")
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0
    assert run.calls[1][run.calls[1].index("--out") + 1] == os.path.join(reseals, "2026-12-17T23Z.json")


def test_no_second_reseal_the_same_utc_day(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    os.makedirs(reseals)
    open(os.path.join(reseals, "2026-12-18T07Z.json"), "w").close()
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0
    assert len(run.calls) == 1


def test_no_reseal_before_the_window_is_named_or_before_its_start(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path, start=None)
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0 and len(run.calls) == 1   # no window-start file: seal + copy only
    os.makedirs(tmp_path / "b")
    store, art, seals, reseals, ws = dirs(tmp_path / "b", start="2026-12-18T07:00:00Z")
    run = FakeRun(art, generated="2026-12-18T06:05:00Z")                                     # a warm-up seal on the start date
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0 and len(run.calls) == 1
    assert not os.path.isdir(reseals)


def test_a_failed_seal_passes_its_code_and_is_not_resealed(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    for rc in (1, 2, 3):
        run = FakeRun(art, seal_rc=rc)
        assert C.cycle(store, art, seals, reseals, ws, run=run) == rc
        assert len(run.calls) == 1


def test_a_different_reseal_with_a_record_is_exit_0_and_reported(tmp_path, capsys):
    store, art, seals, reseals, ws = dirs(tmp_path)
    assert C.cycle(store, art, seals, reseals, ws, run=FakeRun(art, reseal_rc=1)) == 0       # a retry would only hide it; the report judges C2
    assert '"resealEqual": false' in capsys.readouterr().out


def test_a_refused_reseal_without_a_record_is_exit_4(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    assert C.cycle(store, art, seals, reseals, ws, run=FakeRun(art, reseal_rc=2)) == 4


def test_no_reference_is_exit_4_and_no_reseal(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    run = FakeRun(art, print_ref=False)
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 4
    assert len(run.calls) == 1


def test_a_copy_error_is_exit_4_not_a_traceback(tmp_path):
    store, art, seals, reseals, ws = dirs(tmp_path)
    os.makedirs(seals)
    open(os.path.join(seals, "abc123.json"), "w").close()                                   # the create-only copy target already exists
    assert C.cycle(store, art, seals, reseals, ws, run=FakeRun(art)) == 4


def test_only_a_local_store(tmp_path):
    _, art, seals, reseals, ws = dirs(tmp_path)
    run = FakeRun(art)
    assert C.cycle("gs://sector-wind-candidate/wind/v1", art, seals, reseals, ws, run=run) == 2
    assert run.calls == []


def test_streaming_run_returns_output_and_code(tmp_path):
    import sys
    rc, out = C._run([sys.executable, "-c", "print('a'); print('b'); raise SystemExit(3)"])
    assert (rc, out) == (3, "a\nb\n")


def test_a_restarted_window_on_the_same_day_still_gets_its_reseal(tmp_path):
    """A voided window's 01Z record on the 18th does not count for a new window that starts at 06Z the same day."""
    store, art, seals, reseals, ws = dirs(tmp_path, start="2026-12-18T06:00:00Z")
    os.makedirs(reseals)
    open(os.path.join(reseals, "2026-12-18T01Z.json"), "w").close()
    run = FakeRun(art, generated="2026-12-18T06:05:00Z")
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0
    assert len(run.calls) == 2


def test_a_malformed_window_start_seals_and_exits_0(tmp_path, capsys):
    store, art, seals, reseals, ws = dirs(tmp_path, start="tomorrow")
    run = FakeRun(art)
    assert C.cycle(store, art, seals, reseals, ws, run=run) == 0 and len(run.calls) == 1
    assert "resealSkipped" in capsys.readouterr().out
