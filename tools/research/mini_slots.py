#!/usr/bin/env python3
"""Mac mini job slots and disk floor, shared by research jobs on the Mac mini. Stdlib only.

The Mac mini runs at most ``SLOTS`` (2) research jobs at once. A job holds one slot for its whole life: ``with slot(job): ...`` takes the first
free slot (an exclusive ``fcntl`` lock on ``<dir>/slot-<i>.lock``) and otherwise waits in the queue, polling. A lock is released by the kernel when
its process exits, so a crashed job never keeps a slot. The slot file records who holds it (job, pid, host, since) for anyone looking.

``disk_ok`` checks the free-space floor (20 GiB by default) on every given path's volume; ``wait_for_disk`` waits until it holds, rechecking,
and never deletes anything to make room.

Nothing here deletes files. The slot files are created once and reused.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import shutil
import socket
import time

SLOTS = 2
def _default_slot_dir() -> str | None:
    """MINI_SLOTS_DIR, else `mini-slots/` beside the research home (SECTOR_RESEARCH_HOME); never a hard-coded machine path."""
    if os.environ.get("MINI_SLOTS_DIR"):
        return os.environ["MINI_SLOTS_DIR"]
    home = os.environ.get("SECTOR_RESEARCH_HOME")
    return os.path.join(os.path.dirname(os.path.abspath(home)), "mini-slots") if home else None


SLOT_DIR = _default_slot_dir()
DISK_FLOOR_BYTES = 20 * 1024 ** 3                      # 20 GiB
POLL_S = 30
DISK_RECHECK_S = 600


class SlotTimeout(Exception):
    pass


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def try_slot(job: str, slot_dir: str | None = SLOT_DIR, slots: int = SLOTS):
    """Take a free slot without waiting. Returns (index, open fd) or None. The caller releases with ``release``."""
    if not slot_dir:
        raise SlotTimeout("no slot folder: set MINI_SLOTS_DIR or SECTOR_RESEARCH_HOME")
    os.makedirs(slot_dir, exist_ok=True)
    for i in range(slots):
        path = os.path.join(slot_dir, f"slot-{i}.lock")
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            continue
        info = json.dumps({"job": job, "pid": os.getpid(), "host": socket.gethostname(), "since": _now()}).encode()
        os.ftruncate(fd, 0)
        os.pwrite(fd, info + b"\n", 0)
        os.fsync(fd)
        return i, fd
    return None


def release(fd: int) -> None:
    try:
        os.ftruncate(fd, 0)
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def holders(slot_dir: str | None = SLOT_DIR, slots: int = SLOTS) -> list:
    """Who holds each slot now (None = free). Read-only."""
    if not slot_dir:
        return [None] * slots
    out = []
    for i in range(slots):
        path = os.path.join(slot_dir, f"slot-{i}.lock")
        if not os.path.exists(path):
            out.append(None)
            continue
        fd = os.open(path, os.O_RDONLY)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
                out.append(None)
            except BlockingIOError:
                raw = os.pread(fd, 4096, 0).decode("utf-8", "replace").strip()
                try:
                    out.append(json.loads(raw))
                except ValueError:
                    out.append({"job": "?"})
        finally:
            os.close(fd)
    return out


@contextlib.contextmanager
def slot(job: str, slot_dir: str | None = SLOT_DIR, slots: int = SLOTS, poll_s: float = POLL_S, timeout_s: float | None = None, on_wait=None):
    """Hold one Mac mini slot for the block; wait (queued) while all are taken. ``on_wait(holders)`` is called once when the job starts waiting."""
    t0 = time.monotonic()
    waited = False
    while True:
        got = try_slot(job, slot_dir, slots)
        if got is not None:
            break
        if not waited and on_wait is not None:
            on_wait(holders(slot_dir, slots))
        waited = True
        if timeout_s is not None and time.monotonic() - t0 > timeout_s:
            raise SlotTimeout(f"no free Mac mini slot after {timeout_s} s")
        time.sleep(poll_s)
    idx, fd = got
    try:
        yield idx
    finally:
        release(fd)


def free_bytes(path: str) -> int:
    """Free bytes on ``path``'s volume. A path under an unmounted /Volumes/<name> counts as 0 (never measured on the boot disk)."""
    parts = os.path.abspath(path).split(os.sep)
    if len(parts) > 2 and parts[1] == "Volumes" and not os.path.ismount(os.sep + os.path.join("Volumes", parts[2])):
        return 0
    p = path
    while not os.path.exists(p) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return shutil.disk_usage(p).free


def disk_ok(paths, floor: int = DISK_FLOOR_BYTES) -> tuple[bool, dict]:
    """(every volume of ``paths`` has at least ``floor`` bytes free, {path: free bytes})."""
    free = {p: free_bytes(p) for p in paths}
    return all(v >= floor for v in free.values()), free


def wait_for_disk(paths, floor: int = DISK_FLOOR_BYTES, recheck_s: float = DISK_RECHECK_S, deadline: dt.datetime | None = None,
                  on_wait=None) -> dict:
    """Return once the floor holds on every volume; wait (rechecking) while it does not. Never deletes anything. Raises TimeoutError at the
    deadline."""
    while True:
        ok, free = disk_ok(paths, floor)
        if ok:
            return free
        if on_wait is not None:
            on_wait(free)
        if deadline is not None and dt.datetime.now(dt.timezone.utc) >= deadline:
            raise TimeoutError(f"disk floor {floor} bytes not met before {deadline.isoformat()}: {free}")
        time.sleep(recheck_s)


if __name__ == "__main__":
    print(json.dumps({"slotDir": SLOT_DIR, "slots": holders() if SLOT_DIR else None,
                      "free": disk_ok(["/"] + ([os.environ["SECTOR_RESEARCH_HOME"]] if os.environ.get("SECTOR_RESEARCH_HOME") else []))[1],
                      "floor": DISK_FLOOR_BYTES}, indent=1))
