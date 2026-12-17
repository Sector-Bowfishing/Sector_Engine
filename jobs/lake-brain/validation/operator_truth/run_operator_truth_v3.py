#!/usr/bin/env python3
"""Lake Brain operator-truth validation v3, discovery-first (`lake-operator-truth-v3`): READ-ONLY runner of PREREGISTRATION_v3.md.

This file implements the protocol's fetch steps (section 5.2), the freeze record (5.3; the set itself is build_sample_v3.py's) and the
evaluation (5.4), which reuses v2's matching and verdict functions with v3's window and reads only the stored readings.

  run_operator_truth_v3.py verify                         integrity of the protocol lock (no network)
  run_operator_truth_v3.py plan --key bound               what the fetch step would read (offline; no network, no values)
  run_operator_truth_v3.py anchor-text                    open the ledger and print the `Run anchor:` comment for Sector_Ops #51
  run_operator_truth_v3.py fetch --key bound              wait for a Mac mini slot and the disk floor, then download readings (no comparison)
  run_operator_truth_v3.py status                         queue and slot status
  run_operator_truth_v3.py freeze --census-dir DIR        write FREEZE_v3.json once (sample equals the rule; all inputs committed)
  run_operator_truth_v3.py evaluate                       the result step: offline, frozen set, stored readings; #51 start/result
  run_operator_truth_v3.py confirm-result                 confirm the posted `Run result:` later, if the evaluation could not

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
import statistics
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


# ------------------------------------------------------------------------------------------------ freeze (section 5.3)
FREEZE_PATH = os.path.join(HERE, "FREEZE_v3.json")
ADMISSIONS_PATH = os.path.join(HERE, "ADMISSIONS_v3.json")
EVAL_STEP, EVAL_KEY = "evaluate", "all"            # section 5.4: the only result step, key `all`
PENDING_WAIT_S, PENDING_LIMIT_S = 20, 3600         # wait for a #51 comment to be listed (post once; never repost)
# The pass mark is v2's, unchanged (section 6); the evaluation reuses v2's functions, so their constants must equal it.
assert (R2.AGREE_FT, R2.LAKE_MIN_N, R2.LAKE_MIN_SHARE, R2.LAKE_MAX_MEDAE) == (0.50, 14, 0.90, 0.25)
assert (R2.V1_MIN_SCORED, R2.V1_MIN_STRATA, R2.V1_STRATUM_N, R2.V2_MIN_PASS, R2.V3_MIN_NIGHT_SHARE, R2.V4_MIN_STRATUM_PASS) == \
    (45, 3, 5, 0.90, 0.95, 0.75)
assert (R2.SUBDAILY_TOL, R2.DAILY_TOL) == (dt.timedelta(minutes=90), dt.timedelta(hours=13))


def freeze_files() -> dict:
    """Every committed file the frozen set and the evaluation depend on: section 5.3's list (this protocol, the admitted tables' record,
    the adapter and its mappings, sample_v3.json, build_sample_v3.py, this runner) plus the modules and rules they import."""
    import lake_gauge_census as LGC
    import adapt_tables_v3 as A
    return {"protocol": PREREG_PATH, "protocolLock": LOCK_PATH, "admissions": ADMISSIONS_PATH, "adapter": A.__file__,
            "discovered_t1": BS3.DISCOVERED["t1"], "discovered_t2": BS3.DISCOVERED["t2"], "sample": BS3.OUT,
            "builder": BS3.__file__, "runner": os.path.abspath(__file__), "builderV2": BS2.__file__, "runnerV2": R2.__file__,
            "census": LGC.__file__, "censusRules": LGC.RULES, "slots": mini_slots.__file__}


def _rel(p: str) -> str:
    return os.path.relpath(os.path.abspath(p), REPO)


def cmd_freeze(census_dir: str) -> int:
    """Write FREEZE_v3.json once: the sample must equal the rule's output, every table must be decided, and every pinned file committed."""
    import adapt_tables_v3 as A
    problems = verify_lock()
    if problems:
        print("REFUSED: " + "; ".join(problems))
        return 2
    if os.path.exists(FREEZE_PATH):
        print(f"REFUSED: {FREEZE_PATH} exists (write-once)")
        return 2
    adm = json.load(open(ADMISSIONS_PATH, encoding="utf-8"))
    if adm.get("pending") or any(t.get("status") not in ("ADMITTED", "NOT_IN_FRAME") for t in adm["tables"]):
        print("REFUSED: a table is still pending; the freeze comes after the admission deadline or once all three tables are decided (5.3)")
        return 2
    rebuilt = BS3.dumps(BS3.build(BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed(), BS3.load_discovered(),
                                  census_tier_of_bound=A.bound_tier_lookup(census_dir)))
    if not os.path.exists(BS3.OUT) or open(BS3.OUT, encoding="utf-8").read() != rebuilt:
        print("REFUSED: sample_v3.json is missing or differs from build_sample_v3.py's output")
        return 2
    files = freeze_files()
    loose = [n for n, p in files.items() if not discovered_committed(p)]
    if loose:
        print(f"REFUSED: not committed and clean: {', '.join(loose)}")
        return 2
    s = json.loads(rebuilt)
    census_json = os.path.join(census_dir, "census-run-1", "census.json")
    frozen = {"protocol": PROTOCOL, "rule": "PREREGISTRATION_v3.md section 5.3", "frozenUtc": R2._z(dt.datetime.now(dt.timezone.utc)),
              "files": {n: {"path": _rel(p), "sha256": sha256_file(p)} for n, p in sorted(files.items())},
              "tables": [{k: t.get(k) for k in ("key", "pr", "commit", "path", "sha256", "status")} for t in adm["tables"]],
              "censusRun": {"rulesId": A.LGC.RULES_ID, "censusJsonSha256": sha256_file(census_json)},
              "statement": {"frameLakes": s["frameCount"], "verdictSet": s["verdictSet"], "independentSubset": s["independentSubset"],
                            "verdictReachable": s["verdictReachable"], "statusCounts": s["statusCounts"],
                            "note": ("V1 needs >= 45 scored lakes on the whole verdict set AND on the independent subset; a set smaller than that "
                                     "cannot reach it, so the verdict can only be INCONCLUSIVE" if not s["verdictReachable"]
                                     else "V1 is reachable on both sets if enough lakes score")}}
    with open(FREEZE_PATH, "x", encoding="utf-8") as fh:
        fh.write(json.dumps(frozen, indent=1, sort_keys=True) + "\n")
    print(f"wrote {FREEZE_PATH} sha256={sha256_file(FREEZE_PATH)}; verdict set {s['verdictSet']['lakes']}, independent "
          f"{s['independentSubset']['lakes']}, reachable {s['verdictReachable']}. Commit and push it before the evaluation.")
    return 0


def check_freeze() -> dict:
    """The freeze must exist, be committed, pushed (an ancestor of the branch's upstream) and match every pinned file. Returns it."""
    if not os.path.exists(FREEZE_PATH):
        raise SystemExit("REFUSED: no FREEZE_v3.json (section 5.3)")
    if not discovered_committed(FREEZE_PATH):
        raise SystemExit("REFUSED: FREEZE_v3.json is not committed and clean")
    fz = json.load(open(FREEZE_PATH, encoding="utf-8"))
    files = freeze_files()
    if set(fz["files"]) != set(files):
        raise SystemExit(f"REFUSED: the freeze pins {sorted(fz['files'])}, the runner expects {sorted(files)}")
    for n, p in files.items():
        if fz["files"][n]["path"] != _rel(p) or fz["files"][n]["sha256"] != sha256_file(p):
            raise SystemExit(f"REFUSED: {n} ({_rel(p)}) differs from the freeze")
        if not discovered_committed(p):
            raise SystemExit(f"REFUSED: {n} is not committed and clean")
    git = lambda *a: subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True)
    c = git("log", "-1", "--format=%H", "--", FREEZE_PATH).stdout.strip()
    if not c or git("merge-base", "--is-ancestor", c, "@{upstream}").returncode != 0:
        raise SystemExit("REFUSED: the freeze commit is not pushed (not an ancestor of the branch's upstream); section 5.3")
    fz["_commit"] = c
    return fz


# ------------------------------------------------------------------------------------------------ evaluation (sections 5.4, 6, 7)
def fetched_stores(ledger, out: str) -> dict:
    """{key: {"dir", "manifest", "index"}} of each fetch step's COMPLETED attempt in the ledger; its MANIFEST must hash as recorded."""
    stores = {}
    for key in FETCH_KEYS:
        done = [e for e in ledger.entries() if e.get("step") == "fetch" and e.get("key") == key and e.get("status") == "COMPLETED"]
        if len(done) != 1:
            raise SystemExit(f"REFUSED: fetch {key} has {len(done)} COMPLETED attempts in the ledger (need exactly 1)")
        d = os.path.join(out, "raw", key, f"attempt-{done[0]['run']}")
        mpath = os.path.join(d, "MANIFEST.json")
        want = (done[0].get("outputs") or {}).get("manifest")
        if not want or sha256_file(mpath) != want:
            raise SystemExit(f"REFUSED: {mpath} does not hash as the ledger recorded")
        m = json.load(open(mpath, encoding="utf-8"))
        index: dict = {}
        for f in m["files"]:
            index.setdefault((f["lakeId"], f["series"]), []).append(f)
        stores[key] = {"dir": d, "manifest": mpath, "index": index}
    return stores


SKIPPED_STATUSES = ("NOT_EVALUABLE_READER", "NOT_EVALUABLE_ROBOTS", "NOT_EVALUABLE_VALUE", "A1_UNVERIFIED", "EXCLUDED")


def _canon_ref(ref: dict) -> str:
    return json.dumps(ref, sort_keys=True, separators=(",", ":"))


def load_series(store: dict | None, lake_id: str, sid: str, ref: dict) -> tuple[list, str | None]:
    """(readings [(time, ft)] raw, no offset; error or None) of the stored file whose recorded `ref` equals ``ref`` exactly (two candidates
    can share a series id, e.g. one USGS site/parameter with two statistics). Every file read must hash as its step manifest recorded."""
    if store is None:
        return [], "no fetch step for this source"
    hits = store["index"].get((lake_id, sid)) or []
    if not hits:
        return [], "not fetched"
    want = _canon_ref(ref)
    for f in hits:
        body = open(os.path.join(store["dir"], f["path"]), "rb").read()
        if hashlib.sha256(body).hexdigest() != f["sha256"]:
            return [], "stored file does not hash as its manifest recorded"
        rec = json.loads(body)
        if _canon_ref(rec.get("ref") or {}) != want:
            continue
        if f["status"] != "OK":
            return [], f"fetch status {f['status']}"
        return [(R2._iso(t), float(v)) for t, v in rec["readings"]], None
    return [], "no stored file carries this exact reference"


def evaluate_pair(lake: dict, cand: dict, pobs: list, perr: str | None, tobs: list, terr: str | None, verdict_truth: bool) -> dict:
    """Section 6 for one (value series, truth candidate) pair: v2's matching and per-lake class with v3's 21 nights. Offsets as recorded
    (the fetch stored raw readings): the value series' offsetFt and the candidate's offsetFt are ADDED (LakeHistoryOffsets convention)."""
    tz = ZoneInfo(lake["timeZone"])
    instants = [R2.night_instant(d, tz) for d in NIGHTS]
    begin, end = fetch_range(lake["timeZone"])
    p, ref = lake["primary"], cand["ref"]
    lag, cad = int(p.get("lagMin") or 0), int(p.get("cadenceMin") or 0)
    poff, toff = float(p.get("offsetFt") or 0.0), float(ref.get("offsetFt") or 0.0)
    pobs = [(t, v + poff) for t, v in pobs if begin <= t <= end]
    tobs = [(t, v + toff) for t, v in tobs if begin <= t <= end]
    cadence = cand.get("cadence") or ref.get("cadence") or "SUB_DAILY"
    res = {"lakeId": lake["lakeId"], "stratum": lake["primaryProvider"], "set": "verdict" if verdict_truth else "reportOnly",
           "independent": bool(verdict_truth and lake["independent"]), "truthSource": cand["source"], "truthTier": cand.get("tier"),
           "candidateStatus": cand["status"], "truthClass": str(cand.get("class")), "truthKind": ref.get("kind"), "truthCadence": cadence,
           "truthOffsetFt": toff, "valueOffsetFt": poff, "valueDatum": lake.get("valueDatum"),
           "truthDatum": cand.get("datum") if cand["source"] != "bound" else ref.get("datum"),
           "valueSeries": BS3.series_id(p), "truthSeries": cand["series"], "nights": [],
           "errors": ([f"value series: {perr}"] if perr else []) + ([f"truth series: {terr}"] if terr else []),
           "valueReadings": len(pobs), "truthReadings": len(tobs)}
    errs, ages = [], []
    counts = {"NO_BRAIN_VALUE": 0, "STALE_BRAIN_VALUE": 0, "NO_TRUTH_MATCH": 0}
    for d, m in zip(NIGHTS, instants):
        b = R2.brain_value(pobs, m, lag, cad)
        if b is None:
            counts["NO_BRAIN_VALUE"] += 1
            res["nights"].append({"night": d.isoformat(), "status": "NO_BRAIN_VALUE"})
            continue
        age = round((m - b[0]).total_seconds() / 60)
        if not R2.is_fresh(b[0], m, lag, cad):
            counts["STALE_BRAIN_VALUE"] += 1
            res["nights"].append({"night": d.isoformat(), "status": "STALE_BRAIN_VALUE", "tB": R2._z(b[0]), "B": b[1], "ageMin": age})
            continue
        t = R2.match_truth(tobs, b[0], cadence)
        if t is None:
            counts["NO_TRUTH_MATCH"] += 1
            res["nights"].append({"night": d.isoformat(), "status": "NO_TRUTH_MATCH", "tB": R2._z(b[0]), "B": b[1], "ageMin": age})
            continue
        e = R2.r2(b[1] - t[1])
        errs.append(e)
        ages.append(age)
        res["nights"].append({"night": d.isoformat(), "status": "MATCHED", "tB": R2._z(b[0]), "B": b[1], "ageMin": age, "tT": R2._z(t[0]),
                              "T": t[1], "e": e, "dtMin": round((t[0] - b[0]).total_seconds() / 60)})
    n = len(errs)
    abs_e = [abs(x) for x in errs]
    res.update({"n": n, "noBrainValue": counts["NO_BRAIN_VALUE"], "staleBrainValue": counts["STALE_BRAIN_VALUE"],
                "noTruthMatch": counts["NO_TRUTH_MATCH"],
                "medAE": R2.r2(statistics.median(abs_e)) if n else None,
                "shareWithin": round(sum(1 for x in abs_e if x <= R2.AGREE_FT + 1e-9) / n, 4) if n else None,
                "within": sum(1 for x in abs_e if x <= R2.AGREE_FT + 1e-9),
                "meanE": R2.r2(statistics.fmean(errs)) if n else None, "maxAE": R2.r2(max(abs_e)) if n else None,
                "medianAgeMin": statistics.median(ages) if ages else None, "maxAgeMin": max(ages) if ages else None})
    res["result"] = R2.lake_class(n, res["shareWithin"], res["medAE"])
    if res["result"] == "INSUFFICIENT":
        res["insufficientReason"] = "fetch" if res["errors"] else max(counts, key=lambda k: counts[k])
    return res


RUN_STATUSES = ("VERDICT_CANDIDATE", "REPORT_ONLY")      # candidates that are run (the chosen truth in the verdict, the rest report-only)


def evaluate_all(sample: dict, stores: dict) -> dict:
    """The verdict set's truths and every other runnable candidate of every frame lake with a readable value series (section 3.3).
    A candidate the fetch step skipped or could not read by rule (no reader, robots, A1) is listed as not run, not scored."""
    verdict_rows, report_rows, not_run = [], [], []
    for lake in sample["lakes"]:
        runnable_lake = lake["status"] in ("VERDICT", "REPORT_ONLY")
        truth = lake.get("truth") if lake["status"] == "VERDICT" else None
        truth_seen = False
        pobs, perr = (load_series(stores.get("bound"), lake["lakeId"], BS3.series_id(lake["primary"]), lake["primary"]) if runnable_lake
                      else ([], None))

        def skip(c, why):
            not_run.append({"lakeId": lake["lakeId"], "lakeStatus": lake["status"], "stratum": lake["primaryProvider"],
                            "truthSource": c["source"], "truthSeries": c["series"], "truthTier": c.get("tier"),
                            "candidateStatus": c["status"], "truthClass": str(c.get("class")),
                            "reasons": (c.get("reasons") or []) + ([why] if why else [])})
        for c in lake["candidates"]:
            is_truth = bool(truth is not None and not truth_seen and c == truth)
            truth_seen = truth_seen or is_truth
            if not runnable_lake or c["status"] not in RUN_STATUSES:
                skip(c, None)
                continue
            tobs, terr = load_series(stores.get(c["source"]), lake["lakeId"], c["series"], c["ref"])
            if not is_truth and terr and terr.split()[-1] in SKIPPED_STATUSES:
                skip(c, f"not run: {terr}")
                continue
            r = evaluate_pair(lake, c, pobs, perr, tobs, terr, is_truth)
            r["lakeStatus"], r["reasons"] = lake["status"], c.get("reasons") or []
            (verdict_rows if is_truth else report_rows).append(r)
    key = lambda x: (x["lakeId"], x["truthSource"], x["truthSeries"])
    verdict_rows.sort(key=key)
    report_rows.sort(key=key)
    summary = R2.summarize(verdict_rows)
    ind = R2.summarize([x for x in verdict_rows if x["independent"]])
    return {"lakes": verdict_rows, "summary": summary, "independentSummary": ind, "verdict": R2.verdict(summary, ind),
            "reportOnly": {"lakes": report_rows, "summary": R2.summarize(report_rows),
                           "note": "never part of the verdict (section 3.3)"},
            "notRun": sorted(not_run, key=key)}


def preflight(sample: dict, stores: dict) -> list[str]:
    """Before `begin` (no reading is opened): every verdict lake's value series and truth must be in the stores, and no candidate to be
    run may carry a datum constant (D4 constants are not applied by this evaluation; none exists in the frozen set)."""
    problems = []
    for lake in sample["lakes"]:
        if lake["status"] not in ("VERDICT", "REPORT_ONLY"):
            continue
        for c in lake["candidates"]:
            if c["status"] in RUN_STATUSES and c.get("datumConstantFt") is not None:
                problems.append(f"{lake['lakeId']} {c['series']}: datumConstantFt is not applied by this evaluation")
        if lake["status"] == "VERDICT":
            if lake["truth"] not in lake["candidates"]:
                problems.append(f"{lake['lakeId']}: the frozen truth is not among its candidates")
            if (lake["lakeId"], BS3.series_id(lake["primary"])) not in stores["bound"]["index"]:
                problems.append(f"{lake['lakeId']}: value series not in the bound store")
            t = lake["truth"]
            if t["source"] not in stores or (lake["lakeId"], t["series"]) not in stores[t["source"]]["index"]:
                problems.append(f"{lake['lakeId']}: truth {t['series']} not in the {t['source']} store")
    return problems


def validation_node_proposal(result: dict) -> dict | None:
    """Only on PASS (section 7): the /validation/lake-brain value it would PROPOSE, in LakeBrainRunner.ValidationSummary's shape. Never written."""
    if result["verdict"]["verdict"] != "PASS":
        return None
    s = result["summary"]
    return {"brainId": "lake-brain", "modelVersion": "lake-level-rules-v2",
            "validationVersion": f"{PROTOCOL} (prereg {result['preregSha256'][:12]}, runner {result['runnerSha256'][:12]}, run {result['runAt'][:10]})",
            "status": "PARTIAL", "lastRunAt": result["runAt"],
            "holdoutType": ("pre-registered operator-truth comparison: 21 past nights (2026-11-25..12-15, 00:00 lake-local), the frozen verdict "
                            f"set ({s['lakes']} lakes); truth = an operator or other-agency series, never the Brain's value series"),
            "sampleCount": s["lakeNights"], "lakeCount": s["scored"],
            "notes": ["Scope: accuracy of the Brain's fresh current observed level only.",
                      f"{s['pass']} of {s['scored']} scored lakes PASS; {s['lakeNightsWithin']} of {s['lakeNights']} lake-nights within 0.5 ft."]}


CSV_COLS = ["set", "lakeId", "lakeStatus", "stratum", "independent", "truthSource", "truthSeries", "truthTier", "candidateStatus", "truthClass",
            "result", "n", "within", "shareWithin", "medAE", "meanE", "maxAE", "medianAgeMin", "maxAgeMin", "noBrainValue",
            "staleBrainValue", "noTruthMatch", "truthKind", "truthCadence", "truthOffsetFt", "valueOffsetFt", "valueDatum", "truthDatum",
            "valueSeries", "insufficientReason", "reasons", "errors"]


def summary_text(result: dict) -> str:
    s, v = result["summary"], result["verdict"]
    lines = [f"Lake operator-truth validation v3 (prereg {result['preregSha256'][:12]}, runner {result['runnerSha256'][:12]}, freeze "
             f"{result['freezeSha256'][:12]}, commit {result['commit'][:9]}): {v['verdict']}",
             f"Verdict set: {s['lakes']} lakes; scored {s['scored']}: {s['pass']} PASS, {s['fail']} FAIL, {s['insufficient']} INSUFFICIENT."]
    lines += R2._crit_lines("All:", v["criteria"]) + R2._crit_lines("Independent subset:", v["independentCriteria"])
    for x in result["lakes"]:
        lines.append(f"  {x['lakeId']}: {x['result']} n={x['n']} medAE={x['medAE']} within={x['within']}/{x['n']} meanE={x['meanE']} "
                     f"maxAE={x['maxAE']} ({x['truthSource']} tier {x['truthTier']}, {x['truthClass']}, {x['truthSeries']})"
                     + (f" [{x.get('insufficientReason')}]" if x["result"] == "INSUFFICIENT" else ""))
    r = result["reportOnly"]["summary"]
    lines.append(f"Report-only (never in the verdict): {r['lakes']} pairs: {r['pass']} PASS, {r['fail']} FAIL, {r['insufficient']} INSUFFICIENT.")
    lines.append("Proposed /validation/lake-brain: " + ("status PARTIAL (NOT published; owner decision)" if result.get("proposedValidationNode")
                                                       else "no change"))
    return "\n".join(lines) + "\n"


def write_results(result: dict, out_dir: str) -> dict:
    """Write-once result JSON, per-candidate CSV and summary; returns {name: Path}."""
    import csv
    import io
    os.makedirs(out_dir, exist_ok=True)
    paths = {"result": os.path.join(out_dir, "operator_truth_v3_result.json"),
             "lakes": os.path.join(out_dir, "operator_truth_v3_lakes.csv"),
             "summary": os.path.join(out_dir, "operator_truth_v3_summary.txt")}
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for label, rows in (("verdict", result["lakes"]), ("reportOnly", result["reportOnly"]["lakes"]), ("notRun", result["notRun"])):
        for x in rows:
            w.writerow({**x, "set": label, "reasons": " | ".join(x.get("reasons") or []), "errors": " | ".join(x.get("errors") or [])})
    for name, text in (("result", json.dumps(result, indent=1, sort_keys=True) + "\n"), ("lakes", buf.getvalue()),
                       ("summary", summary_text(result))):
        with open(paths[name], "x", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
    return {n: Path(p) for n, p in paths.items()}


def publish(out: str, kind: str, text: str, run: int) -> str:
    """Write a #51 comment text for the operator to post ONCE (never edit or repost); one file per attempt."""
    p = os.path.join(out, "queue", f"pending-{EVAL_STEP}-{EVAL_KEY}-run{run}-{kind}.md")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p) and open(p, encoding="utf-8").read() != text:
        raise SystemExit(f"REFUSED: a different pending {kind} text exists ({p})")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"POST ONCE on Sector-Bowfishing/Sector_Ops#51 (never edit or repost): {p}", flush=True)
    return p


def await_listed(confirm, limit: float = PENDING_LIMIT_S, sleep=time.sleep):
    """Retry confirm() while #51 does not list the comment yet ('wait and retry; do NOT repost')."""
    from protocol_run_ledger import LedgerRefusal, RepeatDetected
    waited = 0.0
    while True:
        try:
            return confirm()
        except RepeatDetected:
            raise
        except LedgerRefusal as e:
            if "not listed yet" not in str(e) or waited >= limit:
                raise
        sleep(PENDING_WAIT_S)
        waited += PENDING_WAIT_S


def retry_ledger(call, what: str, tries: int = 60, wait_s: float = 30, sleep=time.sleep):
    """Retry a ledger call that failed on reading #51 (a transient `gh` error). The ledger allows the same object to call it again."""
    from protocol_run_ledger import LedgerRefusal, RepeatDetected
    for n in range(1, tries + 1):
        try:
            return call()
        except RepeatDetected:
            raise
        except (LedgerRefusal, subprocess.SubprocessError, OSError) as e:
            if n == tries:
                raise
            print(f"{what}: {type(e).__name__}: {e}; retry {n}/{tries - 1} in {wait_s:.0f} s", flush=True)
            sleep(wait_s)


def result_step(ledger, out: str, inputs: dict, compute, write, sleep=time.sleep) -> tuple[dict, dict, int]:
    """begin -> `Run start:` posted and confirmed -> compute -> write outputs once -> record outputs -> complete (retried) ->
    `Run result:` posted and confirmed. The attempt is aborted only if it fails BEFORE compute() returned (no value was seen); after
    that it is never aborted. Ledger writes run with SIGTERM/SIGHUP/SIGINT held. Returns (result, outputs, run)."""
    with signals_blocked():
        ledger.bind_inputs(EVAL_STEP, EVAL_KEY, inputs)
        run = ledger.begin(EVAL_STEP, EVAL_KEY, args={"key": EVAL_KEY}, inputs=inputs)
    computed = False
    try:
        publish(out, "start", ledger.start_text(EVAL_STEP, EVAL_KEY), run)
        with signals_blocked():
            await_listed(lambda: ledger.confirm_started(EVAL_STEP, EVAL_KEY), sleep=sleep)
        result = compute(run)
        computed = True
        with signals_blocked():                       # held from here until complete() returns: no window to leave it open
            outputs = write(result, run)
            retry_ledger(lambda: ledger.record_outputs(EVAL_STEP, EVAL_KEY, outputs), "record_outputs", sleep=sleep)
            small = result_summary(result)
            retry_ledger(lambda: ledger.complete(EVAL_STEP, EVAL_KEY, outputs=outputs, result=small), "complete", sleep=sleep)
    except BaseException as e:                        # noqa: BLE001 - Ctrl-C and signals too
        if not computed:
            with signals_blocked():
                try:
                    ledger.abort_before_result(EVAL_STEP, EVAL_KEY, f"{type(e).__name__}: {e}"[:300])
                except Exception as e2:               # noqa: BLE001
                    print(f"abort_before_result failed: {e2}", flush=True)
        raise
    publish(out, "result", ledger.result_text(EVAL_STEP, EVAL_KEY), run)
    try:
        with signals_blocked():
            await_listed(lambda: ledger.confirm_result(EVAL_STEP, EVAL_KEY), sleep=sleep)
    except Exception as e:                            # noqa: BLE001 - the result stands; confirm later with `confirm-result`
        print(f"Run result not confirmed yet ({e}); post it once, then run `confirm-result`")
    return result, outputs, run


def result_summary(result: dict) -> dict:
    s, ind, v = result["summary"], result["independentSummary"], result["verdict"]
    return {"verdict": v["verdict"],
            "verdictSet": {k: s[k] for k in ("lakes", "scored", "pass", "fail", "insufficient", "lakeNights", "lakeNightsWithin")},
            "independentSubset": {k: ind[k] for k in ("lakes", "scored", "pass", "fail", "insufficient")},
            "reportOnlyPairs": {k: result["reportOnly"]["summary"][k] for k in ("lakes", "scored", "pass", "fail", "insufficient")},
            "v1": {"all": v["criteria"]["V1"]["pass"], "independent": v["independentCriteria"]["V1"]["pass"]},
            "proposedPartial": result.get("proposedValidationNode") is not None}


def cmd_evaluate() -> int:
    """Section 5.4: offline, from the stored readings only, on the frozen set; one counted run (ledger + #51 start and result)."""
    import platform
    import signal
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _on_signal)
    problems = verify_lock()
    if problems:
        print("REFUSED: " + "; ".join(problems))
        return 2
    fz = check_freeze()
    sample = json.load(open(BS3.OUT, encoding="utf-8"))
    root = research_root()
    out = out_root(root)
    ledger = open_ledger(root)
    stores = fetched_stores(ledger, out)
    missing = preflight(sample, stores)
    if missing:
        print("REFUSED: " + "; ".join(missing))
        return 2
    inputs = {n: Path(p) for n, p in freeze_files().items()}
    inputs["freeze"] = Path(FREEZE_PATH)
    inputs.update({f"manifest_{k}": Path(s["manifest"]) for k, s in stores.items()})

    def compute(run):
        result = evaluate_all(sample, stores)
        result.update({"protocol": PROTOCOL, "preregSha256": sha256_file(PREREG_PATH), "runnerSha256": sha256_file(os.path.abspath(__file__)),
                       "freezeSha256": sha256_file(FREEZE_PATH), "sampleSha256": sha256_file(BS3.OUT), "commit": fz["_commit"],
                       "python": platform.python_version(), "runAt": R2._z(dt.datetime.now(dt.timezone.utc)), "run": run,
                       "stores": {k: {"manifest": os.path.relpath(s["manifest"], root), "sha256": sha256_file(s["manifest"])}
                                  for k, s in stores.items()},
                       "window": {"nights": [d.isoformat() for d in NIGHTS], "instant": "00:00 lake-local",
                                  "scope": "fresh Brain value (age <= cadence + lag)"}})
        result["proposedValidationNode"] = validation_node_proposal(result)
        result["published"] = False
        return result

    mini_slots.wait_for_disk(["/", root])
    with mini_slots.slot(f"{PROTOCOL}:{EVAL_STEP}:{EVAL_KEY}") as idx:
        set_status(out, EVAL_STEP, status="RUNNING", slot=idx)
        try:
            result, outputs, run = result_step(ledger, out, inputs, compute,
                                               lambda r, run: write_results(r, os.path.join(out, "result", f"attempt-{run}")))
        except BaseException as e:                    # noqa: BLE001
            set_status(out, EVAL_STEP, status="FAILED", error=f"{type(e).__name__}: {e}"[:300])
            raise
        small = result_summary(result)
        set_status(out, EVAL_STEP, status="DONE", slot=idx, run=run, verdict=small["verdict"],
                   outputs={n: str(p) for n, p in outputs.items()})
        print(json.dumps(small, indent=1, sort_keys=True))
        return 0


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
    fr = sub.add_parser("freeze")
    fr.add_argument("--census-dir", required=True)
    sub.add_parser("evaluate")
    sub.add_parser("confirm-result")
    a = ap.parse_args(argv)
    if a.cmd == "freeze":
        return cmd_freeze(a.census_dir)
    if a.cmd == "evaluate":
        return cmd_evaluate()
    if a.cmd == "confirm-result":
        print(json.dumps(open_ledger(research_root()).confirm_result(EVAL_STEP, EVAL_KEY), indent=1, default=str))
        return 0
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
