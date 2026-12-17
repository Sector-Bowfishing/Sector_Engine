#!/usr/bin/env python3
"""Lake Brain operator-truth validation v3, discovery-first (`lake-operator-truth-v3`): READ-ONLY runner of PREREGISTRATION_v3.md.

This file implements the protocol's fetch steps (section 5.2). The freeze (build_sample_v3.py) and the evaluation step are added before the
freeze commit and pinned there (section 5.3); the evaluation reuses v2's matching and verdict functions with v3's window.

  run_operator_truth_v3.py verify                         integrity of the protocol lock (no network)
  run_operator_truth_v3.py plan --key bound               what the fetch step would read (offline; no network, no values)
  run_operator_truth_v3.py anchor-text                    open the ledger and print the `Run anchor:` comment for Sector_Ops #51
  run_operator_truth_v3.py fetch --key bound              wait for a Mac mini slot and the disk floor, then download readings (no comparison)
  run_operator_truth_v3.py status                         queue and slot status

Read-only: public HTTPS GET only (CWMS Data API, USGS WaterServices, NWS NWPS), robots.txt honoured (RFC 9309 matching; the census rule). It
writes only into the Lake research folder (`<research-path lake-brain>/validation/operator-truth-v3/`, write-once files) and the protocol's
ledger. It computes no comparison: the stored readings are not opened or summarised before the evaluation step.
exit: 0 ok; 2 refused (integrity, window, ledger, input); 3 fetch step failed and was aborted before recording outputs
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "research"))
import build_sample_v2 as BS2  # noqa: E402  (v2 frame and bound-candidate rules, unchanged)
import run_operator_truth_v2 as R2  # noqa: E402  (v2 provider readers, unchanged)
import build_sample_v3 as BS3  # noqa: E402  (v3 screens; plans of the discovered tables)
import mini_slots  # noqa: E402

PROTOCOL = "lake-operator-truth-v3"
PREREG_PATH = os.path.join(HERE, "PREREGISTRATION_v3.md")
LOCK_PATH = os.path.join(HERE, "PREREGISTRATION_v3.sha256")
RESULT_STEPS = frozenset({"evaluate"})
FETCH_KEYS = ("bound", "t1", "t2")                # section 5.2; t3 is recorded only (NOT_IN_FRAME)

# ---- pre-registered constants (sections 4-5) -----------------------------------------------------------------------------------------------
NIGHTS = [dt.date(2026, 11, 25) + dt.timedelta(days=i) for i in range(21)]     # 2026-11-25 .. 2026-12-15, 00:00 lake-local
FETCH_BEFORE = dt.timedelta(days=6)
FETCH_AFTER = dt.timedelta(days=1)
FETCH_DEADLINE = dt.datetime(2026, 12, 31, 23, 59, tzinfo=dt.timezone.utc)
MAX_ATTEMPTS = 3                                  # value-blind transport retries: timeout, 408, 429, 5xx
RETRY_WAITS_S = (5, 30, 120)
HOST_SPACING_S = 1.0
RETRY_STATUS = {408, 429} | set(range(500, 600))
FETCH_STEP_RETRIES = 2                            # a fetch step that fails before recording outputs is aborted and retried at most twice

UA = "SectorLakeOperatorTruth/3.0 (read-only validation)"
READABLE = {"a2w", "cwms", "cwmsDaily", "usgs", "usgsDaily", "nwps", "rise", "riseDaily"}


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def verify_lock(prereg: str = PREREG_PATH, lock: str = LOCK_PATH) -> list[str]:
    if not os.path.exists(prereg) or not os.path.exists(lock):
        return ["protocol or its lock file is missing"]
    with open(lock, encoding="utf-8") as fh:
        want = (fh.read().split() or [""])[0]
    got = sha256_file(prereg)
    return [] if got == want else [f"protocol sha256 {got} differs from its lock {want}"]


def research_root() -> str:
    home = os.environ.get("CORTEX_HOME")
    if not home:
        raise SystemExit("REFUSED: CORTEX_HOME is not set; the research root is never guessed")
    r = subprocess.run([sys.executable, os.path.join(home, "tools", "cortex.py"), "research-path", "sector/engine", "lake-brain"],
                       cwd=REPO, capture_output=True, text=True, timeout=60)
    paths = [ln.strip() for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith("#")]
    if r.returncode != 0 or not paths:
        raise SystemExit(f"REFUSED: research-path failed: {(r.stderr or r.stdout)[:300]}")
    return paths[0]


def out_root(root: str) -> str:
    return os.path.join(root, "validation", "operator-truth-v3")


# ------------------------------------------------------------------------------------------------ window
def fetch_range(tz_name: str) -> tuple[dt.datetime, dt.datetime]:
    tz = ZoneInfo(tz_name)
    first = dt.datetime.combine(NIGHTS[0], dt.time(0, 0), tz)
    last = dt.datetime.combine(NIGHTS[-1], dt.time(0, 0), tz)
    return first - FETCH_BEFORE, last + FETCH_AFTER


# ------------------------------------------------------------------------------------------------ plan (offline)
def series_id(ref: dict) -> str:
    return f"{ref['kind']}:{':'.join(map(str, ref['key']))}"


def plan_bound(generated: dict, accepted: list, reviewed: dict) -> dict:
    """Every series the `bound` fetch step reads: each frame lake's value series and its bound candidates except SAME_SERIES. Offline."""
    lakes, skipped = [], []
    for lake_id in accepted:
        row = BS2.assign(generated[lake_id], reviewed)
        p = row["primary"]
        if p["kind"] not in BS2.RECONSTRUCTIBLE:
            skipped.append({"lakeId": lake_id, "reason": "VALUE_NOT_RECONSTRUCTIBLE", "valueSeries": series_id(p)})
            continue
        if p["kind"] == "a2w" and not p.get("a2wOffice"):
            skipped.append({"lakeId": lake_id, "reason": "A1_UNVERIFIED", "valueSeries": series_id(p)})
            continue
        series = [{"role": "value", "ref": p}]
        for c in row["candidates"]:
            if c["independence"] == "SAME_SERIES":
                continue
            if c["kind"] == "a2w" and not c.get("a2wOffice"):
                series.append({"role": "candidate", "ref": c, "skip": "A1_UNVERIFIED"})
            elif c["kind"] not in READABLE:
                series.append({"role": "candidate", "ref": c, "skip": "NOT_EVALUABLE_READER"})
            else:
                series.append({"role": "candidate", "ref": c})
        lakes.append({"lakeId": lake_id, "timeZone": row["timeZone"], "primaryProvider": row["primaryProvider"], "series": series})
    return {"key": "bound", "lakes": lakes, "skipped": skipped,
            "inputs": {"generatedSha256": sha256_file(BS2.GENERATED), "acceptedSha256": [sha256_file(p) for p in BS2.ACCEPTED],
                       "reviewedSha256": sha256_file(BS2.REVIEWED)}}


FETCHED_STATUSES = ("VERDICT_CANDIDATE", "REPORT_ONLY")   # discovered rows worth reading; excluded and not-evaluable rows are listed, not read


def plan_discovered(key: str, discovered: dict, generated: dict, accepted: list, reviewed: dict) -> dict:
    """The series a table's fetch step reads: its in-frame rows that pass the exclusion and readability screens (D1-D3, D5, D6) as
    verdict candidates or report-only rows. Offline; the lake's value series was read by the `bound` step."""
    built = BS3.build(generated, accepted, reviewed, {key: discovered["rows"]})
    lakes, skipped = [], []
    for l in built["lakes"]:
        series = [{"role": "candidate", "ref": c["ref"]} for c in l["candidates"] if c["source"] == key and c["status"] in FETCHED_STATUSES]
        if series:
            lakes.append({"lakeId": l["lakeId"], "timeZone": l["timeZone"], "primaryProvider": l["primaryProvider"], "series": series})
        skipped += [{"lakeId": l["lakeId"], "reason": c["status"], "valueSeries": c["series"]}
                    for c in l["candidates"] if c["source"] == key and c["status"] not in FETCHED_STATUSES]
    return {"key": key, "lakes": lakes, "skipped": skipped,
            "inputs": {"discoveredSha256": sha256_file(BS3.DISCOVERED[key]), "tableSha256": discovered["source"]["sha256"],
                       "generatedSha256": sha256_file(BS2.GENERATED), "acceptedSha256": [sha256_file(p) for p in BS2.ACCEPTED],
                       "reviewedSha256": sha256_file(BS2.REVIEWED)}}


def discovered_committed(path: str) -> bool:
    """True when the file is tracked and has no uncommitted change (section 5: the mapping is committed before its values are read)."""
    rel = os.path.relpath(path, REPO)
    tracked = subprocess.run(["git", "-C", REPO, "ls-files", "--error-unmatch", rel], capture_output=True).returncode == 0
    clean = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", rel], capture_output=True, text=True).stdout.strip() == ""
    return tracked and clean


def load_plan(key: str) -> dict:
    if key == "bound":
        return plan_bound(BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed())
    if key in BS3.TABLE_KEYS:
        path = BS3.DISCOVERED[key]
        if not os.path.exists(path):
            raise SystemExit(f"REFUSED: fetch key {key!r} has no admitted table yet (section 3.2); its plan is added with its adapter")
        deps = (path, BS3.__file__, BS2.__file__, os.path.join(HERE, "adapt_tables_v3.py"), os.path.abspath(__file__),
                os.path.join(REPO, "tools", "research", "lake_gauge_census.py"),
                os.path.join(REPO, "docs", "brains", "lake-gauge-census", "LGC-2026-12-01.1.rules.json"))
        for p in deps:
            if not discovered_committed(p):
                raise SystemExit(f"REFUSED: {os.path.basename(p)} is not committed (section 5: the mapping and its screens are committed "
                                 "before values are read)")
        with open(path, encoding="utf-8") as fh:
            discovered = json.load(fh)
        return plan_discovered(key, discovered, BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed())
    raise SystemExit(f"REFUSED: unknown fetch key {key!r}")


# ------------------------------------------------------------------------------------------------ transport
class Robots:
    """robots.txt matching per RFC 9309: the group for our product token, else `*`; the LONGEST matching Allow/Disallow path wins and Allow
    wins a tie; `*` and a trailing `$` are honoured. (Python's urllib.robotparser applies the FIRST matching rule, which would let CWMS's leading
    `Allow: /cwms-data/` override its `Disallow: /cwms-data/catalog/`.)"""

    def __init__(self, text: str = "", allow_all: bool = False, disallow_all: bool = False):
        self.allow_all, self.disallow_all = allow_all, disallow_all
        groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
        in_agents = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            field, value = (x.strip() for x in line.split(":", 1))
            field = field.lower()
            if field == "user-agent":
                if not in_agents:
                    groups.append(([], []))
                groups[-1][0].append(value.lower())
                in_agents = True
            elif field in ("allow", "disallow"):
                in_agents = False
                if groups and value:
                    groups[-1][1].append((field == "allow", value))
        token = UA.split("/", 1)[0].lower()
        mine = [r for agents, rules in groups if token in agents for r in rules]           # RFC 9309: groups for one agent are merged
        star = [r for agents, rules in groups if "*" in agents for r in rules]
        self.rules = mine if any(token in agents for agents, _ in groups) else star

    @staticmethod
    def _match(pattern: str, path: str) -> bool:
        anchored = pattern.endswith("$")
        rx = re.escape(pattern[:-1] if anchored else pattern).replace(r"\*", ".*")
        return re.match(rx + ("$" if anchored else ""), path) is not None

    def can_fetch(self, url: str) -> bool:
        if self.disallow_all:
            return False
        if self.allow_all:
            return True
        parts = urllib.parse.urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best = None                                   # (length, allow)
        for allow, pat in self.rules:
            if self._match(pat, path):
                cand = (len(pat), allow)
                if best is None or cand[0] > best[0] or (cand[0] == best[0] and allow):
                    best = cand
        return True if best is None else best[1]


class Transport:
    """GET only; robots.txt per host (RFC 9309 longest match; 2xx parsed, 401/403/429 or 5xx or no answer disallow all, other 4xx allow all);
    one request at a time;
    at least HOST_SPACING_S between requests to one host; value-blind retries. Records every request (url, status, attempt, time)."""

    def __init__(self, raw_get=None, sleep=time.sleep, clock=time.monotonic):
        self.raw_get = raw_get or self._urllib_get
        self.sleep, self.clock = sleep, clock
        self.last: dict[str, float] = {}
        self.robots: dict[str, dict] = {}
        self.log: list[dict] = []

    @staticmethod
    def _urllib_get(url: str, accept: str) -> tuple[int, bytes]:
        req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": UA}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:       # noqa: S310 - fixed public HTTPS hosts, GET only
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def _space(self, host: str):
        t = self.last.get(host)
        if t is not None:
            wait = HOST_SPACING_S - (self.clock() - t)
            if wait > 0:
                self.sleep(wait)
        self.last[host] = self.clock()

    def _once(self, url: str, accept: str) -> tuple[int, bytes]:
        host = urllib.parse.urlsplit(url).hostname or ""
        self._space(host)
        try:
            return self.raw_get(url, accept)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return -1, str(e).encode()

    def robots_ok(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        if host not in self.robots:
            st, body = self._retrying(f"{parts.scheme}://{host}/robots.txt", "text/plain")
            if 200 <= st < 300:
                rp, state = Robots(body.decode("utf-8", "replace")), "PARSED"
            elif 400 <= st < 500 and st not in (401, 403, 429):
                rp, state = Robots(allow_all=True), f"HTTP_{st}_ALLOW_ALL"
            else:
                rp, state = Robots(disallow_all=True), (f"HTTP_{st}_DISALLOW_ALL" if 0 < st < 599 else "UNREACHABLE_DISALLOW_ALL")
            self.robots[host] = {"parser": rp, "state": state, "status": st,
                                 "sha256": hashlib.sha256(body).hexdigest() if 200 <= st < 300 else None}
        return self.robots[host]["parser"].can_fetch(url)

    def get(self, url: str, accept: str = "application/json") -> tuple[int, bytes]:
        if not self.robots_ok(url):
            self.log.append({"url": url, "status": "ROBOTS_DISALLOWED", "attempt": 0})
            raise RobotsDisallowed(url)
        return self._retrying(url, accept)

    def _retrying(self, url: str, accept: str) -> tuple[int, bytes]:
        """Up to MAX_ATTEMPTS attempts; a timeout or network error (status -1), 408, 429 or 5xx is retried, on status alone (value-blind).
        After the last failure the status is returned (599 = no response) and the error text is kept in the request log."""
        st, body = -1, b""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            st, body = self._once(url, accept)
            self.log.append({"url": url, "status": st, "attempt": attempt, "bytes": len(body) if st == 200 else 0,
                             "error": body.decode("utf-8", "replace")[:300] if st == -1 else None,
                             "utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            if st != -1 and st not in RETRY_STATUS:
                return st, body
            if attempt < MAX_ATTEMPTS:
                self.sleep(RETRY_WAITS_S[attempt - 1])
        return (st if st != -1 else 599), b""

    def robots_report(self) -> dict:
        return {h: {k: v for k, v in r.items() if k != "parser"} for h, r in self.robots.items()}


class RobotsDisallowed(Exception):
    pass


# ------------------------------------------------------------------------------------------------ store (write-once)
def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def write_once(path: str, obj) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = (json.dumps(obj, indent=None, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    with open(path, "xb") as fh:                     # refuses to overwrite
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return hashlib.sha256(data).hexdigest()


def fetch_series(tr: Transport, ref: dict, tz_name: str) -> dict:
    """Raw readings of one series over its fetch range, with NO offset applied (the evaluation applies recorded offsets). No comparison."""
    begin, end = fetch_range(tz_name)
    raw_ref = dict(ref, offsetFt=0.0)
    rec = {"series": series_id(ref), "ref": ref, "begin": R2._z(begin), "end": R2._z(end),
           "fetchedAt": R2._z(dt.datetime.now(dt.timezone.utc))}
    try:
        obs = R2.readings(tr.get, raw_ref, begin, end, ZoneInfo(tz_name))
        rec.update(status="OK", readings=[[R2._z(t), v] for t, v in obs])
    except RobotsDisallowed as e:
        rec.update(status="NOT_EVALUABLE_ROBOTS", error=str(e), readings=[])
    except Exception as e:                            # noqa: BLE001 - recorded as a fetch error, never a pass
        rec.update(status="FETCH_ERROR", error=f"{type(e).__name__}: {e}", readings=[])
    return rec


def run_fetch(plan: dict, store: str, tr: Transport, disk_paths, on_lake=None) -> dict:
    """Download every planned series into ``store`` (write-once); returns the step manifest. Computes nothing from the readings."""
    files, counts = [], {}
    for i, lake in enumerate(plan["lakes"]):
        mini_slots.wait_for_disk(disk_paths, deadline=FETCH_DEADLINE)
        for j, s in enumerate(lake["series"]):
            if s.get("skip"):
                rec = {"series": series_id(s["ref"]), "ref": s["ref"], "status": s["skip"], "readings": []}
            else:
                rec = fetch_series(tr, s["ref"], lake["timeZone"])
            rec.update(lakeId=lake["lakeId"], role=s["role"], index=j, protocol=PROTOCOL)
            rel = os.path.join(safe(lake["lakeId"]), f"{j:02d}-{s['role']}-{safe(series_id(s['ref']))}.json")
            files.append({"lakeId": lake["lakeId"], "role": s["role"], "series": rec["series"], "status": rec["status"], "path": rel,
                          "sha256": write_once(os.path.join(store, rel), rec)})
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        if on_lake:
            on_lake(i + 1, len(plan["lakes"]))
    return {"protocol": PROTOCOL, "key": plan["key"], "files": files, "statusCounts": counts, "skippedLakes": plan["skipped"],
            "planInputs": plan["inputs"], "robots": tr.robots_report(), "requests": len(tr.log)}


# ------------------------------------------------------------------------------------------------ queue status (mutable, separate from the store)
def set_status(out: str, key: str, **fields):
    qdir = os.path.join(out, "queue")
    os.makedirs(qdir, exist_ok=True)
    path = os.path.join(qdir, f"fetch-{key}.json")
    cur = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            cur = json.load(fh)
    cur.update(fields, key=key, updated=R2._z(dt.datetime.now(dt.timezone.utc)), pid=os.getpid(), host=socket.gethostname())
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cur, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


# ------------------------------------------------------------------------------------------------ commands
def open_ledger(root: str):
    from protocol_run_ledger import Ledger
    return Ledger.for_brain("lake-brain", PROTOCOL, sha256_file(PREREG_PATH), repo=REPO, result_steps=RESULT_STEPS)


class Interrupted(BaseException):
    pass


def attempts_used(entries: list, key: str) -> int:
    """Attempts of fetch step `key` already begun, in ANY run of this runner (the ledger is the record): section 5.2's limit holds across runs."""
    return sum(1 for e in entries if e.get("step") == "fetch" and e.get("key") == key and e.get("status") == "STARTED")


@contextlib.contextmanager
def signals_blocked():
    """Hold SIGTERM, SIGHUP and SIGINT while a ledger entry is written, so a signal cannot leave a half-recorded attempt."""
    import signal
    sigs = {signal.SIGTERM, signal.SIGHUP, signal.SIGINT}
    old = signal.pthread_sigmask(signal.SIG_BLOCK, sigs)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def _on_signal(signum, _frame):
    raise Interrupted(f"signal {signum}")


def cmd_fetch(key: str) -> int:
    import signal
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _on_signal)
    if key not in FETCH_KEYS:
        print(f"REFUSED: unknown fetch key {key!r} (protocol keys: {', '.join(FETCH_KEYS)})")
        return 2
    problems = verify_lock()
    if problems:
        print("REFUSED: " + "; ".join(problems))
        return 2
    if dt.datetime.now(dt.timezone.utc) > FETCH_DEADLINE:
        print("REFUSED: past the fetch deadline (section 4)")
        return 2
    plan = load_plan(key)
    root = research_root()
    out = out_root(root)
    set_status(out, key, status="QUEUED", lakes=len(plan["lakes"]))

    def waiting(h):
        set_status(out, key, status="QUEUED", waitingFor=h)

    mini_slots.wait_for_disk(["/", root], deadline=FETCH_DEADLINE,
                             on_wait=lambda free: set_status(out, key, status="QUEUED_WAITING_DISK", free=free))
    with mini_slots.slot(f"{PROTOCOL}:fetch:{key}", on_wait=waiting) as idx:
        set_status(out, key, status="RUNNING", slot=idx)
        mini_slots.wait_for_disk(["/", root], deadline=FETCH_DEADLINE,
                                 on_wait=lambda free: set_status(out, key, status="WAITING_DISK", free=free))
        ledger = open_ledger(root)
        while True:
            used = attempts_used(ledger.entries(), key)
            if used >= FETCH_STEP_RETRIES + 1:
                print(f"REFUSED: fetch {key} has used {used} attempts (section 5.2 allows {FETCH_STEP_RETRIES + 1}, across runs)")
                break
            run, completed = None, False
            try:
                with signals_blocked():
                    run = ledger.begin("fetch", key, args={"key": key}, inputs={"protocol": Path(PREREG_PATH)})
                store = os.path.join(out, "raw", key, f"attempt-{run}")
                manifest = run_fetch(plan, store, Transport(), ["/", root],
                                     on_lake=lambda i, n: set_status(out, key, status="RUNNING", slot=idx, attempt=run, done=i, of=n))
                mpath = os.path.join(store, "MANIFEST.json")
                write_once(mpath, manifest)
                with signals_blocked():
                    ledger.complete("fetch", key, outputs={"manifest": Path(mpath)})
                    completed = True
                set_status(out, key, status="DONE", attempt=run, manifest=mpath, statusCounts=manifest["statusCounts"],
                           requests=manifest["requests"])
                print(f"fetch {key}: DONE attempt {run}; {manifest['statusCounts']}; manifest {mpath}")
                return 0
            except BaseException as e:                # noqa: BLE001 - Ctrl-C, SIGTERM and SIGHUP too (section 5.2: abort, then retry)
                if completed:                         # a signal after complete(): the step is recorded; just stop
                    set_status(out, key, status="DONE", attempt=run, note=f"interrupted after completion: {type(e).__name__}")
                    raise
                if run is not None:                   # begun, not completed: close it so a later attempt may begin
                    with signals_blocked():
                        ledger.abort_before_result("fetch", key, f"{type(e).__name__}: {e}")
                set_status(out, key, status="ABORTED" if run is not None else "REFUSED", attempt=run, error=f"{type(e).__name__}: {e}")
                if not isinstance(e, Exception):
                    raise
                if run is None:                       # the ledger refused to begin (e.g. the step already completed): never loop
                    print(f"REFUSED: fetch {key}: {type(e).__name__}: {e}")
                    return 2
                print(f"fetch {key}: attempt {run} aborted: {type(e).__name__}: {e}")
        set_status(out, key, status="FAILED")
        return 3


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    p = sub.add_parser("plan")
    p.add_argument("--key", default="bound")
    sub.add_parser("anchor-text")
    f = sub.add_parser("fetch")
    f.add_argument("--key", required=True)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "verify":
        problems = verify_lock()
        print("protocol lock verified" if not problems else "REFUSED: " + "; ".join(problems))
        return 0 if not problems else 2
    if a.cmd == "plan":
        plan = load_plan(a.key)
        n = sum(1 for l in plan["lakes"] for s in l["series"] if not s.get("skip"))
        print(json.dumps({"key": a.key, "lakes": len(plan["lakes"]), "seriesToRead": n, "skippedLakes": len(plan["skipped"]),
                          "skippedByReason": {r: sum(1 for s in plan["skipped"] if s["reason"] == r) for r in {s["reason"] for s in plan["skipped"]}},
                          "readsByKind": _kinds(plan)}, indent=1, sort_keys=True))
        return 0
    if a.cmd == "anchor-text":
        problems = verify_lock()
        if problems:
            print("REFUSED: " + "; ".join(problems))
            return 2
        print(open_ledger(research_root()).post_anchor_text())
        return 0
    if a.cmd == "fetch":
        try:
            return cmd_fetch(a.key)
        except BaseException as e:                    # noqa: BLE001 - make a refusal visible in the queue, then re-raise
            try:
                set_status(out_root(research_root()), a.key, status="FAILED", error=f"{type(e).__name__}: {e}")
            except BaseException:                     # noqa: BLE001
                pass
            raise
    if a.cmd == "status":
        out = out_root(research_root())
        q = os.path.join(out, "queue")
        rows = []
        if os.path.isdir(q):
            for n in sorted(os.listdir(q)):
                if n.endswith(".json"):
                    with open(os.path.join(q, n), encoding="utf-8") as fh:
                        rows.append(json.load(fh))
        print(json.dumps({"queue": rows, "slots": mini_slots.holders(), "free": mini_slots.disk_ok(["/", out])[1]}, indent=1))
        return 0
    return 2


def _kinds(plan: dict) -> dict:
    out = {}
    for l in plan["lakes"]:
        for s in l["series"]:
            k = s["ref"]["kind"] + (f" ({s['skip']})" if s.get("skip") else "")
            out[k] = out.get(k, 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
