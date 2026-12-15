"""Per-phase wall time and peak memory for one orchestrator cycle (Sector_Ops #51, 2026-12-14).

Brain cycles grew from about 1 min to 5-14 min, and the job was killed on signal 9 at 512 Mi (Dec 11). The cycle log said
neither where the time went nor which process held the memory. This module only MEASURES and PRINTS: it reads the clock,
getrusage and (when present) the container's cgroup counters. It changes nothing the cycle decides, starts or writes.

Memory sources, all read-only:
- selfPeakMiB: this process's peak RSS (getrusage RUSAGE_SELF ru_maxrss).
- childPeakMiB: the peak RSS of the largest child already waited for (RUSAGE_CHILDREN). The in-process Brains (`run.py
  --plan/--write`), the scorer and the shadow lane run as children, and their memory counts against the same container limit.
- rssMiB: this process's current RSS (/proc/self/status VmRSS; Linux only).
- cgroupPeakMiB: the container's peak (cgroup v2 memory.peak, else v1 memory.max_usage_in_bytes); this is the number the
  platform compares with the limit. Absent locally.
"""
from __future__ import annotations

import json
import os
import resource
import sys
import time
from typing import Callable

_CGROUP_PEAK_FILES = ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes")


def _maxrss_mib(who: int) -> float:
    kb = resource.getrusage(who).ru_maxrss
    # Linux reports KiB, macOS bytes
    return round((kb / 1024 / 1024 if sys.platform == "darwin" else kb / 1024), 1)


def _proc_rss_mib(path: str = "/proc/self/status") -> float | None:
    try:
        with open(path) as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except (OSError, ValueError, IndexError):
        return None
    return None


def _cgroup_peak_mib(files=_CGROUP_PEAK_FILES) -> float | None:
    for p in files:
        try:
            with open(p) as f:
                return round(int(f.read().strip()) / 1024 / 1024, 1)
        except (OSError, ValueError):
            continue
    return None


def memory_snapshot() -> dict:
    snap = {"selfPeakMiB": _maxrss_mib(resource.RUSAGE_SELF), "childPeakMiB": _maxrss_mib(resource.RUSAGE_CHILDREN)}
    rss, cg = _proc_rss_mib(), _cgroup_peak_mib()
    if rss is not None:
        snap["rssMiB"] = rss
    if cg is not None:
        snap["cgroupPeakMiB"] = cg
    return snap


class CycleProfile:
    """`mark(phase)` closes the phase that ran since the previous mark; `timed(label, fn, *args)` times one call inside a phase
    (a Brain's --plan, an in-process run). Every line goes to stdout at once, so a cycle killed mid-way still shows how far it got
    and what memory looked like up to there."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, snapshot: Callable[[], dict] = memory_snapshot, emit=print):
        self.clock, self.snapshot, self.emit = clock, snapshot, emit
        self.t0 = self.last = clock()
        self.phases: list[dict] = []
        self.calls: list[dict] = []

    def _snap(self) -> dict:
        """The memory snapshot, or a marker if taking it failed: measuring must never change what the cycle does or returns."""
        try:
            return dict(self.snapshot())
        except Exception as e:  # noqa: BLE001
            return {"snapshotError": type(e).__name__}

    def _line(self, kind: str, row: dict) -> None:
        self.emit(f"[cycle-profile] {kind} " + json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)

    def mark(self, phase: str) -> dict:
        now = self.clock()
        row = {"phase": phase, "seconds": round(now - self.last, 2), **self._snap()}
        self.last = now
        self.phases.append(row)
        self._line("phase", row)
        return row

    def timed(self, label: str, fn: Callable, *args, **kwargs):
        start = self.clock()
        try:
            return fn(*args, **kwargs)
        finally:
            # A raise here would replace fn's result or exception, so nothing in the measurement may escape (#294 review LOW).
            try:
                row = {"call": label, "seconds": round(self.clock() - start, 2), **self._snap()}
                self.calls.append(row)
                self._line("call", row)
            except Exception:  # noqa: BLE001
                pass

    def summary(self) -> dict:
        snap = self._snap()
        slowest = sorted(self.phases, key=lambda r: -r["seconds"])[:3]
        out = {"totalSeconds": round(self.clock() - self.t0, 2), **snap,
               "slowestPhases": [{"phase": r["phase"], "seconds": r["seconds"]} for r in slowest],
               "phases": {r["phase"]: r["seconds"] for r in self.phases}}
        self._line("summary", out)
        return out
