#!/usr/bin/env python3
"""Read-only production status for Sector Ops, and the Engine deploy's cycle preflight (Sector_Engine#160, Sector_Ops #51).

Run by .github/workflows/ops-status.yml as the read-only status account (WIF, `GCP_SA_OPS_STATUS`). It READS only: it never writes, deploys,
pauses, resumes, clears a latch or changes IAM. Every call is a GET (or the Logging entries:list query).

  python3 tools/deploy/ops_status.py report [--executions N] [--remote-config-log] [--rtdb]
  python3 tools/deploy/ops_status.py gate   [--max-cycle-age-hours H]

`gate` exits 0 only when
  1. the newest REAL (not --dry-run) completed brain-orchestrator execution succeeded (succeeded >= 1, failed 0) and was created within H
     hours, and
  2. the cycle watchdog latch (exports/orchestrator/watchdog/halt.json in the private artifact bucket) is absent or not HALTED.
Anything it cannot read or cannot classify REFUSES (exit 1). It never guesses that a cycle was real.

The token comes from OPS_STATUS_ACCESS_TOKEN (the auth step's short-lived access token). Output is safe for a public Actions log: names,
times, counts and states only; no account emails, no response bodies, no secret values. HTTP errors print the status code only."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

PROJECT = os.environ.get("OPS_STATUS_PROJECT", "sector-9393c")
REGION = os.environ.get("OPS_STATUS_REGION", "us-central1")
JOB = "brain-orchestrator"
PUBLISHER_JOB = "brain-publisher"                              # orchestrate.PUBLISHER_JOB (pinned by a test)
SERVICE = "sector-engine"
BUCKET = os.environ.get("PUBLICATION_ARTIFACT_BUCKET", "sector-9393c-brain-artifacts")
LATCH_KEY = "exports/orchestrator/watchdog/halt.json"          # sector_brain_platform.cycle_watchdog.LATCH_KEY (pinned by a test)
RTDB = os.environ.get("BRAIN_RTDB_URL", "https://sector-brain.firebaseio.com")
CONTROL_NODE = "control/executionControlV1"                    # sector_brain_platform.execution_control.NODE (pinned by a test)
DRY_RUN_ARG = "--dry-run"
# exactly RemoteConfigStore.refreshLogLine: outcome, status, then optional parameters and the tile flag; nothing else is printed
RC_LINE = re.compile(r"\[remote-config\] refresh outcome=[a-z-]{1,20} status=(?:\d{3}|none)(?: parameters=\d{1,4})?"
                     r"(?: conditions_tiles_v1=(?:present|absent))?(?=\s|$)")
# why an execution failed (report only): fixed shapes, each rebuilt from its captured parts; the surrounding text is never printed
FAIL_SHAPES = (
    (re.compile(r"[Mm]emory limit of (\d{1,6}) ?(MiB|GiB|Mi|Gi)\w* exceeded with (\d{1,6}) ?(MiB|GiB|Mi|Gi)"), "memory limit of {0} {1} exceeded with {2} {3} used"),
    (re.compile(r"terminated on signal:? ?(\d{1,2})\b"), "container terminated on signal {0}"),
    (re.compile(r"\bexit(?:ed with)?(?: status| code)[:( ]+([1-9]\d{0,2})\b"), "container exit code {0}"),
    (re.compile(r"\b(?:maximum|configured) timeout\b"), "timeout"),
)
# how one container run ended, in Cloud Run's own job log (run.googleapis.com/varlog/system)
EXIT_LINE = re.compile(r"\bContainer called exit\((\d{1,3})\)")
PUBLISHER_HOURS = 24
QUIET_CYCLES = 3                                               # successful hourly cycles with no Publisher run before the report warns
REPORT_EXECUTIONS = 10                                         # read at least this many, whatever number is listed, so the count above works
LOG_PAGES = 3                                                  # bounded: the report runs before the gate in the same step
BRAIN_FAILED = re.compile(r"^✗ ([a-z0-9-]{1,40}) \[([A-Z_]{1,30})\]")
EXC_FRAME = re.compile(r'File "[^"\n]*?([A-Za-z0-9_]{1,60}\.py)", line (\d{1,6}), in ([A-Za-z0-9_<>]{1,60})')
EXC_CLASS = re.compile(r"(?:[A-Za-z_][A-Za-z0-9_]*\.)*([A-Z][A-Za-z]{0,58}(?:Error|Exception|Timeout|Disconnected|Exit|Interrupt|Iteration))(?=:|$)")
TRACEBACK = "Traceback (most recent call last):"
PROFILE_PHASE = re.compile(r"^\[cycle-profile\] phase (\{.*\})\s*$")
PROFILE_NUMBERS = ("seconds", "selfPeakMiB", "childPeakMiB", "rssMiB", "cgroupPeakMiB")
SCHEDULE_MINUTE = int(os.environ.get("OPS_STATUS_SCHEDULE_MINUTE", "50"))   # brain-orchestrator runs `50 * * * *` UTC


class Unreadable(Exception):
    """A read failed. The message carries the HTTP status or error class only."""


# ---- transport (injected in tests) ---------------------------------------------------------------------------------------------------

def http_fetch(token: str):
    def fetch(url: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""
        except (urllib.error.URLError, TimeoutError) as e:
            raise Unreadable(type(e).__name__) from None
    return fetch


def _get_json(fetch, url, body=None, missing_ok=False):
    status, raw = fetch(url, body)
    if status == 404 and missing_ok:
        return None
    if status != 200:
        raise Unreadable(f"HTTP {status}")
    try:
        return json.loads(raw or b"null")
    except ValueError:
        raise Unreadable("not JSON") from None


# ---- pure logic ----------------------------------------------------------------------------------------------------------------------

def _ts(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def classify(ex: dict) -> dict:
    """One Cloud Run v2 Execution -> a leak-free row. kind is real | dry-run | unknown (args not visible: never treated as real)."""
    containers = ((ex.get("template") or {}).get("containers")) if isinstance(ex.get("template"), dict) else None
    created = _ts(ex.get("createTime"))
    if isinstance(containers, list) and containers and all(isinstance(c, dict) and "args" in c for c in containers):
        if any(DRY_RUN_ARG in (c.get("args") or []) for c in containers):
            kind = "dry-run"
        elif created is not None and created.minute in (SCHEDULE_MINUTE, (SCHEDULE_MINUTE + 1) % 60):
            kind = "real"         # no --dry-run AND started by the :50 schedule: two independent signals, so a dry run cannot pass alone
        else:
            kind = "manual"       # no --dry-run visible but not at the schedule minute: never counted as the real cycle
    else:
        kind = "unknown"
    running = int(ex.get("runningCount") or 0)
    done = bool(ex.get("completionTime"))
    return {"name": str(ex.get("name", "")).rsplit("/", 1)[-1], "created": ex.get("createTime"), "completed": ex.get("completionTime"),
            "succeeded": int(ex.get("succeededCount") or 0), "failed": int(ex.get("failedCount") or 0),
            "cancelled": int(ex.get("cancelledCount") or 0), "running": running, "done": done, "kind": kind}


def latch_state(doc) -> str:
    if doc is None:
        return "none"
    if isinstance(doc, dict) and doc.get("state") in ("HALTED", "CLEARED"):
        return doc["state"]
    return "unrecognised"


def gate(rows: list[dict], latch: str, now: dt.datetime, max_age_hours: float) -> tuple[bool, list[str]]:
    """(ok, reasons). rows newest first is NOT assumed; they are sorted here."""
    reasons: list[str] = []
    if latch == "HALTED":
        reasons.append("watchdog latch is HALTED")
    elif latch not in ("none", "CLEARED"):
        reasons.append(f"watchdog latch is {latch}")
    rows = sorted(rows, key=lambda r: _ts(r["created"]) or dt.datetime.min.replace(tzinfo=dt.timezone.utc), reverse=True)
    candidate = next((r for r in rows if r["done"] and r["kind"] not in ("dry-run", "manual")), None)   # newest completed scheduled run
    if candidate is not None and candidate["kind"] == "unknown":
        reasons.append(f"cannot tell whether {candidate['name']} was a real or a dry-run cycle (no args visible)")
        return False, reasons
    real = candidate
    if real is None:
        reasons.append("no completed real (non --dry-run) cycle in the listed executions")
        return False, reasons
    created = _ts(real["created"])
    if created is None:
        reasons.append(f"{real['name']} has no readable createTime")
    elif now - created > dt.timedelta(hours=max_age_hours):
        reasons.append(f"newest real cycle {real['name']} was created {created:%Y-%m-%dT%H:%MZ}, older than {max_age_hours:g} h")
    if not (real["succeeded"] >= 1 and real["failed"] == 0 and real["cancelled"] == 0):
        reasons.append(f"newest real cycle {real['name']} did not succeed (succeeded {real['succeeded']}, failed {real['failed']},"
                       f" cancelled {real['cancelled']})")
    return (not reasons), reasons


def remote_config_lines(entries: list[dict]) -> list[str]:
    out = []
    for e in entries or []:
        m = RC_LINE.search(str(e.get("textPayload") or ""))
        if m:
            out.append(f"{str(e.get('timestamp', ''))[:19]}Z {m.group(0)}")
    return out


def _shapes(text: str, shapes) -> list[str]:
    return [fmt.format(*m.groups()) for rx, fmt in shapes for m in [rx.search(text)] if m]


def status_reasons(messages: list[str]) -> list[str]:
    """Why Cloud Run says an execution failed: only FAIL_SHAPES, rebuilt from their captured parts."""
    return list(dict.fromkeys(r for m in messages for r in _shapes(str(m or ""), FAIL_SHAPES)))


def _last_exception(lines: list[str]) -> str | None:
    """Class and code line of the last traceback. The class is the FIRST unindented line after the frames or nothing: a message's own lines and
    later log lines are never searched."""
    if TRACEBACK not in lines:
        return None
    frame = cls = None
    for line in lines[len(lines) - lines[::-1].index(TRACEBACK):]:
        if line[:1] in (" ", "\t", ""):
            frame = EXC_FRAME.search(line) or frame
            continue
        cls = EXC_CLASS.match(line)
        break
    return (f"exception {cls.group(1) if cls else '(class not recognised)'}" + (f" at {frame.group(1)}:{frame.group(2)} in {frame.group(3)}" if frame else "")
            + " (last one logged; it may have been handled)")


def log_reasons(entries: list[tuple[str, bool]]) -> list[str]:
    """What the log says went wrong, from (text, written by the platform) pairs, oldest first. A memory or signal kill counts only from the
    platform's own entries. After a failed Brain's line come the rest of THAT Brain's output lines (orchestrate.py prints its tail), so the
    cycle's own lines are ignored until the next phase mark."""
    out: list[str] = []
    own: list[str] = []
    in_tail = False
    for text, platform in entries:
        if platform:
            out += _shapes(text, FAIL_SHAPES[:2])
            continue
        b = BRAIN_FAILED.match(text)
        if b:
            in_tail = True
            out.append(f"Brain {b.group(1)} [{b.group(2)}] failed")
        elif text.startswith("[cycle-profile] phase "):
            in_tail = False
        elif not in_tail:
            own += text.splitlines()
    exc = _last_exception(own)
    return list(dict.fromkeys(out + ([exc] if exc else [])))


def profile_rows(texts: list[str]) -> list[str]:
    """[cycle-profile] phase lines -> 'phase key=number ...'; the phase name's shape is checked and only the known numeric fields are kept."""
    out = []
    for t in texts:
        m = PROFILE_PHASE.match(str(t or ""))
        if not m:
            continue
        try:
            row = json.loads(m.group(1))
        except (ValueError, RecursionError):
            continue
        if not (isinstance(row.get("phase"), str) and re.fullmatch(r"[A-Za-z0-9]{1,40}", row["phase"])):
            continue
        nums = [f"{k}={row[k]:g}" for k in PROFILE_NUMBERS if type(row.get(k)) in (int, float) and 0 <= row[k] < 1e9]
        out.append(" ".join([row["phase"], *nums]))
    return out


def job_ends(entries: list[dict]) -> list[tuple[str, str, list[str] | None]]:
    """Platform log entries of one job -> (execution, time of its newest entry, reasons), newest first. reasons: [] = only exit 0 seen; a list
    = every failure seen (one is enough, whatever follows it: the job has no retries); None = nothing recognised, never read as a success."""
    seen: dict[str, dict] = {}
    for e in entries:
        name = str((e.get("labels") or {}).get("run.googleapis.com/execution_name") or "")
        at, text = e.get("timestamp"), str(e.get("textPayload") or "")
        if _ts(at) is None or not re.fullmatch(r"[a-z0-9-]{1,80}", name):
            continue
        row = seen.setdefault(name, {"at": at, "exit0": False, "why": []})
        if _ts(at) > _ts(row["at"]):
            row["at"] = at
        m = EXIT_LINE.search(text)
        if m and int(m.group(1)) == 0:
            row["exit0"] = True
        row["why"] += ([f"exit code {int(m.group(1))}"] if m and int(m.group(1)) else []) + _shapes(text, FAIL_SHAPES)
    rows = [(n, r["at"], list(dict.fromkeys(r["why"])) if r["why"] else [] if r["exit0"] else None) for n, r in seen.items()]
    return sorted(rows, key=lambda r: _ts(r[1]), reverse=True)


def publisher_lines(ends: list[tuple[str, str, list[str] | None]], complete: bool) -> list[str]:
    """The Publisher's failed runs. A run that fails before it writes a publication record leaves the watchdog nothing to judge. Exit 0 is only
    that: the job also exits 0 when it held or refused everything."""
    partial = "" if complete else "; the log was not read to its end, so there may be more"
    if not ends:
        return [f"no run found in the last {PUBLISHER_HOURS} h of its log (this does not prove that none ran){partial}"]
    failed = [r for r in ends if r[2]]
    unclear = sum(r[2] is None for r in ends)
    newest = ends[0][2]
    streak = next((i for i, r in enumerate(ends) if not r[2]), len(ends))
    last = ("the newest has no end this check recognises" if newest is None else f"the newest {streak} failed in a row" if streak > 1
            else "the newest failed" if streak else "the newest exited 0")
    return [f"{len(ends)} runs in the last {PUBLISHER_HOURS} h of its log: {len(ends) - len(failed) - unclear} exited 0, {len(failed)} failed, {unclear} unclear; "
            f"{last} ({str(ends[0][1])[:19]}Z). Exit 0 does not prove that anything was published{partial}",
            *(f"  {n} failed at {str(at)[:19]}Z: {'; '.join(why)}" for n, at, why in failed[:5]),
            *([f"  {len(failed) - 5} older failed runs not listed"] if len(failed) > 5 else [])]


def quiet_warning(rows: list[dict], ends: list[tuple[str, str, list[str] | None]], complete: bool, now: dt.datetime) -> list[str]:
    """One WARNING line when QUIET_CYCLES or more real cycles succeeded and none started the Publisher. Every cycle can succeed while no Brain
    runs, so nothing else in the report shows this. A log that was not read to its end and showed no run proves nothing: no warning."""
    if not ends and not complete:
        return []
    last = _ts(ends[0][1]) if ends else now - dt.timedelta(hours=PUBLISHER_HOURS)
    cycles = [r for r in rows if r["kind"] == "real" and r["done"] and r["succeeded"] >= 1 and not r["failed"] and not r["cancelled"]
              and _ts(r["created"]) > last]
    if len(cycles) < QUIET_CYCLES:
        return []
    since = f"since {str(ends[0][1])[:19]}Z" if ends else f"in the last {PUBLISHER_HOURS} h"
    return [f"WARNING: no {PUBLISHER_JOB} run {since}, but at least {len(cycles)} real cycles succeeded in that time. New Brain results may not be going live. "
            "Check that the Brains are still running (Pulse on the Mac mini), then the Orchestrator's log"]


# ---- reads ---------------------------------------------------------------------------------------------------------------------------

def read_executions(fetch, n: int) -> list[dict]:
    url = f"https://run.googleapis.com/v2/projects/{PROJECT}/locations/{REGION}/jobs/{JOB}/executions?pageSize={int(n)}"
    doc = _get_json(fetch, url) or {}
    return [classify(e) for e in doc.get("executions") or []]


def read_condition_messages(fetch, name: str) -> list[str]:
    """The execution's and its tasks' own status messages. Raw: callers print status_reasons() of them, never the text."""
    base = f"https://run.googleapis.com/v2/projects/{PROJECT}/locations/{REGION}/jobs/{JOB}/executions/{name}"
    docs = [_get_json(fetch, base) or {}]
    try:
        docs += (_get_json(fetch, f"{base}/tasks?pageSize=5") or {}).get("tasks") or []
    except Unreadable:
        pass                                                   # the execution's own conditions still count
    msgs = [c.get("message") for d in docs for c in d.get("conditions") or [] if c.get("state") == "CONDITION_FAILED"]
    for d in docs:
        last = d.get("lastAttemptResult") or {}
        msgs.append((last.get("status") or {}).get("message"))
        if last.get("exitCode"):
            msgs.append(f"exit code {last['exitCode']}")
    return [str(m) for m in msgs if m]


def read_execution_log(fetch, row: dict) -> list[tuple[str, bool]]:
    """The execution's log lines that can explain a failure, oldest first, each with "the platform wrote it". Raw: callers print log_reasons() / profile_rows() of them."""
    body = {"resourceNames": [f"projects/{PROJECT}"], "orderBy": "timestamp desc", "pageSize": 100,
            "filter": f'resource.type="cloud_run_job" AND resource.labels.job_name="{JOB}" '
                      f'AND labels."run.googleapis.com/execution_name"="{row["name"]}" AND timestamp>="{row["created"]}" '
                      'AND (textPayload:"[cycle-profile] phase" OR textPayload:"emory limit" OR textPayload:"terminated on signal" '
                      f'OR textPayload:"{TRACEBACK}" OR textPayload:"✗ " OR textPayload=~"^ *File .*, line [0-9]+, in " '
                      'OR textPayload=~"^([A-Za-z_][A-Za-z0-9_]*[.])*[A-Z][A-Za-z]*(Error|Exception|Timeout|Disconnected|Exit|Interrupt|Iteration)(:|$)")'}
    doc = _get_json(fetch, "https://logging.googleapis.com/v2/entries:list", body) or {}
    return [(str(e.get("textPayload") or ""), str(e.get("logName", "")).endswith("run.googleapis.com%2Fvarlog%2Fsystem"))
            for e in reversed(doc.get("entries") or [])]


def explain(fetch, row: dict, out) -> None:
    """Report only: why a failed execution failed, and how far each explained execution got (its per-phase time and memory)."""
    if not re.fullmatch(r"[a-z0-9-]{1,80}", row["name"]) or _ts(row["created"]) is None:
        return
    reasons, notes = [], []
    if row["failed"]:
        try:
            reasons += status_reasons(read_condition_messages(fetch, row["name"]))
        except Unreadable as e:
            notes.append(f"status not readable ({e})")
    phases: list[str] = []
    try:
        entries = read_execution_log(fetch, row)
        phases = profile_rows([t for t, platform in entries if not platform])
        if row["failed"]:
            reasons += [r for r in log_reasons(entries) if r not in reasons]
    except Unreadable as e:
        notes.append(f"log not readable ({e})")
    if row["failed"]:
        out(f"{row['name']} ({row['kind']}) failed: {'; '.join(reasons + notes) or 'no recognised reason in its status or the log lines read'}")
    else:
        out(f"{row['name']} ({row['kind']}) succeeded, for comparison{': ' + '; '.join(notes) if notes else ''}")
    for p in phases:
        out(f"  {p}")


def read_latch(fetch) -> str:
    url = f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/{urllib.parse.quote(LATCH_KEY, safe='')}?alt=media"
    return latch_state(_get_json(fetch, url, missing_ok=True))


def read_scheduler(fetch) -> str:
    d = _get_json(fetch, f"https://cloudscheduler.googleapis.com/v1/projects/{PROJECT}/locations/{REGION}/jobs/{JOB}") or {}
    return f"{d.get('state', '?')} {d.get('schedule', '?')} (last attempt {d.get('lastAttemptTime', '?')})"


def read_engine(fetch) -> str:
    base = f"https://run.googleapis.com/v2/projects/{PROJECT}/locations/{REGION}/services/{SERVICE}"
    s = _get_json(fetch, base) or {}
    traffic = [t for t in s.get("trafficStatuses") or [] if t.get("percent")]
    if not traffic:
        return "no serving revision found"
    rev = max(traffic, key=lambda t: t.get("percent", 0)).get("revision", "")
    r = _get_json(fetch, f"{base}/revisions/{rev}") or {}
    return f"{rev} ({max(t.get('percent', 0) for t in traffic)}% traffic, commit label {(r.get('labels') or {}).get('commit', '?')})"


def read_remote_config_log(fetch) -> list[str]:
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"resourceNames": [f"projects/{PROJECT}"], "orderBy": "timestamp desc", "pageSize": 5,
            "filter": f'resource.type="cloud_run_revision" AND resource.labels.service_name="{SERVICE}" '
                      f'AND textPayload:"[remote-config]" AND timestamp>="{since}"'}
    return remote_config_lines((_get_json(fetch, "https://logging.googleapis.com/v2/entries:list", body) or {}).get("entries"))


def read_publisher(fetch, now: dt.datetime, rows: list[dict]) -> list[str]:
    """From the log, not the job's executions: the status account may read every log but only brain-orchestrator's executions."""
    since = (now - dt.timedelta(hours=PUBLISHER_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"resourceNames": [f"projects/{PROJECT}"], "orderBy": "timestamp desc", "pageSize": 200,
            "filter": f'resource.type="cloud_run_job" AND resource.labels.job_name="{PUBLISHER_JOB}" '
                      f'AND logName="projects/{PROJECT}/logs/run.googleapis.com%2Fvarlog%2Fsystem" AND timestamp>="{since}"'}
    entries: list[dict] = []
    token = None
    for _ in range(LOG_PAGES):                                  # Logging may answer an empty page with a token while it is still searching
        doc = _get_json(fetch, "https://logging.googleapis.com/v2/entries:list", {**body, **({"pageToken": token} if token else {})}) or {}
        entries += doc.get("entries") or []
        token = doc.get("nextPageToken")
        if not token:
            break
    ends = job_ends(entries)
    return publisher_lines(ends, complete=not token) + quiet_warning(rows, ends, not token, now)


def read_control(fetch) -> str:
    d = _get_json(fetch, f"{RTDB}/{CONTROL_NODE}.json")
    if not isinstance(d, dict):
        return "absent (reads as PAUSED)"
    on = sorted(b for b, v in (d.get("brains") or {}).items() if isinstance(v, dict) and v.get("enabled") is True)
    return f"{d.get('state', '?')} approvalRef {str(d.get('approvalRef') or '-')[:80]}; enabled Brains {', '.join(on) or 'none'}"


def _try(label, fn):
    try:
        return fn()
    except Unreadable as e:
        return f"not readable ({e})"


# ---- CLI -----------------------------------------------------------------------------------------------------------------------------

def main(argv=None, fetch=None, now=None, out=print) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("report", "gate"))
    ap.add_argument("--executions", type=int, default=5)
    ap.add_argument("--max-cycle-age-hours", type=float, default=3.0)
    ap.add_argument("--remote-config-log", action="store_true")
    ap.add_argument("--rtdb", action="store_true", help="also read the execution control (needs the optional RTDB read grant)")
    a = ap.parse_args(argv)
    if fetch is None:
        token = os.environ.get("OPS_STATUS_ACCESS_TOKEN", "")
        if not token:
            out("refused: OPS_STATUS_ACCESS_TOKEN is not set (GCP_SA_OPS_STATUS / WIF not configured?)")
            return 1
        fetch = http_fetch(token)
    now = now or dt.datetime.now(dt.timezone.utc)

    try:
        rows = read_executions(fetch, max(a.executions, REPORT_EXECUTIONS))
        exec_err = None
    except Unreadable as e:
        rows, exec_err = [], str(e)
    try:
        latch, latch_err = read_latch(fetch), None
    except Unreadable as e:
        latch, latch_err = "unreadable", str(e)

    out(f"## brain-orchestrator executions (newest first){'' if exec_err is None else f': not readable ({exec_err})'}")
    out("| execution | kind | created | completed | succeeded | failed | running |")
    out("|---|---|---|---|---|---|---|")
    for r in rows[: a.executions]:
        out(f"| {r['name']} | {r['kind']} | {r['created'] or '-'} | {r['completed'] or '-'} | {r['succeeded']} | {r['failed']} | {r['running']} |")
    out(f"watchdog latch: {latch}{'' if latch_err is None else f' ({latch_err})'}")

    if a.cmd == "gate":
        if exec_err is not None:
            out(f"GATE REFUSED: executions not readable ({exec_err})")
            return 1
        ok, reasons = gate(rows, latch, now, a.max_cycle_age_hours)
        if ok:
            out(f"GATE PASSED: the newest real cycle succeeded within {a.max_cycle_age_hours:g} h and the watchdog shows no halt")
            return 0
        for why in reasons:
            out(f"GATE REFUSED: {why}")
        return 1

    out(f"scheduler {JOB}: {_try('scheduler', lambda: read_scheduler(fetch))}")
    out(f"Engine serving revision: {_try('engine', lambda: read_engine(fetch))}")
    try:
        first, *more = read_publisher(fetch, now, rows)
    except Unreadable as e:
        first, more = f"log not readable ({e})", []
    except Exception as e:                                      # noqa: BLE001 - an extra line must never stop the report, or the gate run after it
        first, more = f"log not understood ({type(e).__name__})", []
    out(f"{PUBLISHER_JOB}: {first}")
    for line in more:
        out(line)
    if a.rtdb:
        out(f"execution control: {_try('control', lambda: read_control(fetch))}")
    else:
        out("execution control: not read (run with rtdb=true; needs the optional RTDB read grant)")
    if a.remote_config_log:
        lines = _try("logs", lambda: read_remote_config_log(fetch))
        if isinstance(lines, str):
            out(f"[remote-config] log: {lines}")
        else:
            out("[remote-config] log, newest first (last 3 days):" if lines else "[remote-config] log: no line in the last 3 days")
            for line in lines:
                out(f"  {line}")
    failed = [r for r in rows[: a.executions] if r["done"] and r["failed"]]
    if failed:                                                  # nothing extra is read while every listed cycle succeeded
        good = next((r for r in rows[: a.executions] if r["done"] and r["succeeded"] and not r["failed"]), None)
        for r in failed[:3] + ([good] if good else []):
            try:
                explain(fetch, r, out)
            except Exception as e:                              # noqa: BLE001 - an explanation must never stop the report, or the gate run after it
                out(f"{r['name']}: explanation failed ({type(e).__name__})")
        if len(failed) > 3:
            out(f"{len(failed) - 3} older failed executions listed above are not explained")
    return 0


if __name__ == "__main__":
    sys.exit(main())
