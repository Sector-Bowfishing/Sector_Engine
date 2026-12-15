"""Cycle profile (Sector_Ops #51, 2026-12-14): per-phase seconds and peak memory in the orchestrator's cycle log. It measures only."""
import json

from sector_brain_platform import cycle_profile as P


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def rig():
    clock, lines = Clock(), []
    snap = iter([{"selfPeakMiB": 80.0 + i, "childPeakMiB": 200.0 + 10 * i} for i in range(20)])
    prof = P.CycleProfile(clock=clock, snapshot=lambda: next(snap), emit=lambda s, flush=True: lines.append(s))
    return prof, clock, lines


def parsed(lines, kind):
    return [json.loads(l.split(" ", 2)[2]) for l in lines if l.startswith(f"[cycle-profile] {kind} ")]


def test_each_phase_gets_the_time_since_the_previous_mark_and_a_memory_snapshot():
    prof, clock, lines = rig()
    clock.t += 2.5
    prof.mark("jobsSync")
    clock.t += 60
    prof.mark("plan")
    rows = parsed(lines, "phase")
    assert [(r["phase"], r["seconds"]) for r in rows] == [("jobsSync", 2.5), ("plan", 60.0)]
    assert rows[1]["selfPeakMiB"] == 81.0 and rows[1]["childPeakMiB"] == 210.0


def test_a_timed_call_returns_its_value_and_is_logged_even_when_it_raises():
    prof, clock, lines = rig()

    def slow(x):
        clock.t += 7
        return x * 2

    assert prof.timed("run:biological-state", slow, 21) == 42

    def boom():
        clock.t += 1
        raise RuntimeError("x")

    try:
        prof.timed("scorer", boom)
    except RuntimeError:
        pass
    calls = parsed(lines, "call")
    assert [(c["call"], c["seconds"]) for c in calls] == [("run:biological-state", 7.0), ("scorer", 1.0)]


def test_summary_names_the_slowest_phases():
    prof, clock, lines = rig()
    for name, s in (("a", 1), ("b", 300), ("c", 5), ("d", 40)):
        clock.t += s
        prof.mark(name)
    out = prof.summary()
    assert out["totalSeconds"] == 346.0
    assert [r["phase"] for r in out["slowestPhases"]] == ["b", "d", "c"]
    assert parsed(lines, "summary")[0]["phases"] == {"a": 1.0, "b": 300.0, "c": 5.0, "d": 40.0}


def test_the_real_snapshot_has_self_and_child_peaks_and_never_fails(tmp_path):
    snap = P.memory_snapshot()
    assert snap["selfPeakMiB"] > 0 and snap["childPeakMiB"] >= 0
    assert P._cgroup_peak_mib(files=(str(tmp_path / "missing"),)) is None
    f = tmp_path / "memory.peak"
    f.write_text(str(512 * 1024 * 1024))
    assert P._cgroup_peak_mib(files=(str(f),)) == 512.0
    assert P._proc_rss_mib(str(tmp_path / "missing")) is None
    s = tmp_path / "status"
    s.write_text("Name:\tpython\nVmRSS:\t  204800 kB\n")
    assert P._proc_rss_mib(str(s)) == 200.0


def _boom():
    raise OSError("getrusage failed")


def test_a_failing_snapshot_never_replaces_the_wrapped_result():
    lines = []
    prof = P.CycleProfile(clock=Clock(), snapshot=_boom, emit=lambda s, flush=True: lines.append(s))
    assert prof.timed("run:x", lambda a, b=0: a + b, 2, b=3) == 5
    assert parsed(lines, "call") == [{"call": "run:x", "seconds": 0.0, "snapshotError": "OSError"}]


def test_a_failing_snapshot_never_masks_the_wrapped_exception():
    prof = P.CycleProfile(clock=Clock(), snapshot=_boom, emit=lambda s, flush=True: None)

    def fails():
        raise ValueError("the real failure")
    try:
        prof.timed("run:x", fails)
    except ValueError as e:
        assert str(e) == "the real failure"
    else:
        raise AssertionError("the wrapped exception was swallowed")


def test_a_failing_emit_never_replaces_the_wrapped_result():
    def bad_emit(s, flush=True):
        raise BrokenPipeError()
    prof = P.CycleProfile(clock=Clock(), snapshot=lambda: {"selfPeakMiB": 1.0}, emit=bad_emit)
    assert prof.timed("plan:x", lambda: "plan") == "plan"


def test_mark_and_summary_survive_a_failing_snapshot():
    lines = []
    prof = P.CycleProfile(clock=Clock(), snapshot=_boom, emit=lambda s, flush=True: lines.append(s))
    assert prof.mark("jobsSync")["snapshotError"] == "OSError"
    assert prof.summary()["snapshotError"] == "OSError"
