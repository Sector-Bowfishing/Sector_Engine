"""WT-SAT-1 recorder: the Water Temp Brain's own value for the 10 scored lakes, computed every hour by a dry run and kept write-once.

Why: in WT-SAT-1 scoring (from 2026-12-24) M is the WaterTempBrainJob dry-run `modelCurrentF` (Michael, chat 2026-12-15, Sector_Ops #51
research record 7724213844: "Brain job, dry run"). The published RTDB state of these lakes is not refreshed (water-temp-central runs the
five pilot lakes only), so this job runs the Brain itself. Michael (#51 7722552548): a local Pulse/launchd job, no cloud job.

What it does, each run (Pulse runs it hourly):
  1. Seals every finished UTC day, resumably: writes YYYY-MM-DD.jsonl.sha256 (created exclusively), makes the day file read-only, and
     appends the day to chain.sha256 (date, the day's sha256, sha256(previous chain value + date + day sha)). The chain line is the
     commit point: a crash at any step is finished by the next run (a .sha256 cut short is rewritten, a matching .sha256 that is not
     in the chain is appended, a chain line cut short is dropped and rewritten), so a crash never wedges later runs.
  2. Unless the window has ended (--until), runs brains/water-temperature/runtime/artifact_entry.py with the given WaterTempBrainJob
     build, in dry-run artifact mode, for the 10 scored lakes: `--job BIN --lake ... --artifact-dir WORK/store --emit WORK/brain-artifact.json`
     (in its own process group, killed as a group after RUN_TIMEOUT_S). No --read-rtdb (the per-lake value does not depend on the
     previous state, see README), so no token and no database access at all. The artifact goes to a local folder only; it is never
     handed off, published or uploaded, and it is not named {out}/artifact.json, so Pulse does not make a candidate of it.
  3. Appends one JSON line per lake to YYYY/YYYY-MM-DD.jsonl (UTC date of the run) with one os.write on an O_APPEND descriptor:
     `modelCurrentF`, `lakeLocalDate`, the whole state, the artifact's sha256 and id, the job binary's sha256 and the Engine commit.
     A failed run, a missing lake or a non-finite value is a line too. A trailing line left without a newline by a crash is never
     merged into: it is closed and followed by a PARTIAL_LINE_BEFORE flag line.

usage: record.py record --data DIR --job /path/WaterTempBrainJob --work DIR [--until 2027-05-01T12:00:00Z]
       record.py verify --data DIR          # every sealed day, every .sha256, the chain; prints the chain head
env:   SECTOR_ENGINE_COMMIT (recorded; Pulse passes the snapshot's commit; a warning is recorded when it is unset)
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import glob
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import threading

SCHEMA = "wt-sat-1-recorder-v2"
SOURCE = "WaterTempBrainJob dry run (artifact_entry.py, artifact mode, no --read-rtdb)"
DEFAULT_UNTIL = "2027-05-01T12:00:00Z"
HERE = os.path.dirname(os.path.abspath(__file__))
ARTIFACT_ENTRY = os.path.normpath(os.path.join(HERE, "..", "..", "brains", "water-temperature", "runtime", "artifact_entry.py"))
RUN_TIMEOUT_S = 240
# The frozen WT-SAT-1 lake list (draft, Frozen values): lakes.canonical.tsv sha256 and its 10 scored lakes, in list order.
LIST_SHA256 = "00095502d6a908bc91c472b2738ad863d1c931c10bb70400beda7af26cbf4d10"
SCORED_LAKES = ("Caesar Creek Lake|OH", "Cheney Reservoir|KS", "Falls Lake|NC", "Walker Lake|NV", "Monroe Lake|IN",
                "Lake Champlain|VT", "Storm Lake|IA", "Assawompset Pond|MA", "Calcasieu Lake|LA", "Old Hickory Lake|TN")
_SLUG = re.compile(r"[^A-Za-z0-9]+")
DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
SHA_LINE = re.compile(r"^([0-9a-f]{64})  (\d{4}-\d{2}-\d{2})\.jsonl\n$")
CHAIN_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2})  ([0-9a-f]{64})  ([0-9a-f]{64})$")
NO_ENGINE = "SECTOR_ENGINE_COMMIT is unset: the Engine commit of this run is unknown"


def lake_key(lake_id: str) -> str:
    """BrainPlatform.lakeKey / sector_brain_platform.keys.lake_key: every run of non-alphanumerics becomes one '_'."""
    return _SLUG.sub("_", lake_id)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def day_path(data: str, day: str) -> str:
    return os.path.join(data, day[:4], f"{day}.jsonl")


def chain_path(data: str) -> str:
    return os.path.join(data, "chain.sha256")


def append_bytes(path: str, data: bytes) -> None:
    """One os.write on an O_APPEND descriptor, then fsync: a batch is never interleaved with another writer's."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        if os.write(fd, data) != len(data):
            raise OSError(f"short write to {path}")
        os.fsync(fd)
    finally:
        os.close(fd)


def partial_tail(path: str) -> bytes | None:
    """The trailing bytes after the last newline, if the file does not end with one (a write cut short); else None."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    with open(path, "rb") as fh:
        fh.seek(max(0, os.path.getsize(path) - (1 << 20)))
        tail = fh.read()
    return None if tail.endswith(b"\n") else tail.rsplit(b"\n", 1)[-1]


def flag_line(partial: bytes, now: dt.datetime) -> bytes:
    """Closes a cut-short line and names it, so a reader never takes it for (or merges it into) a recorded line."""
    doc = {"schema": SCHEMA, "flag": "PARTIAL_LINE_BEFORE", "partialBytes": len(partial),
           "partialSha256": hashlib.sha256(partial).hexdigest(), "flaggedAtUtc": iso(now)}
    return b"\n" + json.dumps(doc, sort_keys=True, separators=(",", ":")).encode() + b"\n"


# ------------------------------------------------------------------------------------------------ the Brain dry run
def entry_command(job: str, work: str) -> list[str]:
    cmd = [sys.executable, "-B", ARTIFACT_ENTRY, "--job", job]
    for lake in SCORED_LAKES:
        cmd += ["--lake", lake]
    return cmd + ["--artifact-dir", os.path.join(work, "store"), "--emit", os.path.join(work, "brain-artifact.json")]


_TERM = {"defer": False, "pending": None}


def on_term(signum, frame):
    """main's SIGTERM handler: raise SystemExit so the run unwinds through run_entry's finally. While Popen is starting the
    child, the signal is held and raised as soon as the child's handle exists, so no window leaves a job running."""
    if _TERM["defer"]:
        _TERM["pending"] = signum
        return
    raise SystemExit(128 + signum)


def run_entry(cmd: list[str], timeout: float | None = None) -> tuple[int, str]:
    """Runs artifact_entry in a new session. On timeout, SIGTERM, KeyboardInterrupt or any error the whole process group (the
    Swift job too) is killed; after a normal exit (leader reaped) the group is left alone, since its id may be reused."""
    timeout = RUN_TIMEOUT_S if timeout is None else timeout
    p = None
    _TERM["defer"], _TERM["pending"] = True, None
    try:
        try:
            p = subprocess.Popen(cmd, cwd=os.path.dirname(ARTIFACT_ENTRY), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, start_new_session=True)
        finally:
            _TERM["defer"] = False
        if _TERM["pending"] is not None:
            raise SystemExit(128 + _TERM["pending"])
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_group(p)
            return 124, f"artifact_entry timed out after {timeout} s (process group killed)"
    finally:
        _TERM["defer"] = False
        if p is not None and p.returncode is None:     # not reaped: SIGTERM, KeyboardInterrupt, any error
            kill_group(p)
    return p.returncode, (err or out)[-300:]


def kill_group(p: subprocess.Popen) -> None:
    """Kill artifact_entry's whole process group (the Swift job too), whether or not the leader is still running."""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    if p.poll() is None:
        p.kill()
    try:
        p.communicate(timeout=10)
    except (subprocess.TimeoutExpired, ValueError, OSError):
        pass


def states_from_artifact(art: dict) -> dict[str, dict]:
    """lakeKey -> the SET value of /lakes/{key}/states/waterTemp in a sealed water-temp-publication-v1 artifact."""
    out = {}
    for s in art.get("sections") or []:
        for m in s.get("mutations") or []:
            p = m.get("path", "")
            if m.get("op") == "SET" and p.startswith("/lakes/") and p.endswith("/states/waterTemp") and isinstance(m.get("value"), dict):
                out[p.split("/")[2]] = m["value"]
    return out


def dry_run(job: str, work: str, run=run_entry) -> dict:
    """Run the Brain once for the 10 lakes. Returns {error, artifactSha256, artifactId, generatedAt, states}."""
    res = {"error": None, "artifactSha256": None, "artifactId": None, "generatedAt": None, "states": {}}
    if os.path.exists(work) and os.listdir(work):
        res["error"] = f"work folder {work} is not empty"
        return res
    os.makedirs(work, exist_ok=True)
    code, tail = run(entry_command(job, work))
    art_path = os.path.join(work, "brain-artifact.json")
    if code != 0 or not os.path.exists(art_path):
        res["error"] = f"artifact_entry exit {code}: {tail.strip()[-200:]}"
        return res
    res["artifactSha256"] = sha256_file(art_path)
    art = json.load(open(art_path, encoding="utf-8"))
    lin = art.get("lineage") or {}
    res["artifactId"], res["generatedAt"] = lin.get("artifactId"), lin.get("generatedAt")
    res["states"] = states_from_artifact(art)
    return res


def finite_only(x, path=""):
    """(x with every NaN/Infinity replaced by None, the paths replaced): sealed lines stay strict JSON."""
    if isinstance(x, float) and not math.isfinite(x):
        return None, [path]
    if isinstance(x, dict):
        out, bad = {}, []
        for k, v in x.items():
            out[k], b = finite_only(v, f"{path}.{k}" if path else k)
            bad += b
        return out, bad
    if isinstance(x, list):
        out, bad = [], []
        for i, v in enumerate(x):
            c, b = finite_only(v, f"{path}[{i}]")
            out.append(c)
            bad += b
        return out, bad
    return x, []


def lake_line(lake_id: str, now: dt.datetime, run: dict, binary_sha: str | None, engine: str | None,
              warnings: list[str]) -> dict:
    key = lake_key(lake_id)
    st = run["states"].get(key)
    line = {"schema": SCHEMA, "source": SOURCE, "readAtUtc": iso(now), "lakeId": lake_id, "lakeKey": key, "listSha256": LIST_SHA256,
            "engineCommit": engine, "jobBinarySha256": binary_sha, "artifactSha256": run["artifactSha256"],
            "artifactId": run["artifactId"], "artifactGeneratedAt": run["generatedAt"], "error": run["error"], "state": None,
            "stateSha256": None, "modelCurrentF": None, "lakeLocalDate": None, "lakeTimeZone": None, "kind": None,
            "warnings": list(warnings)}
    if run["error"]:
        return line
    if st is None:
        line["error"] = "the artifact has no state for this lake"
        return line
    st, nonfinite = finite_only(st)
    if nonfinite:
        line["warnings"].append(f"non-finite numbers replaced by null in the state: {nonfinite}")
    line["state"] = st
    line["stateSha256"] = hashlib.sha256(json.dumps(st, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    for k in ("lakeLocalDate", "lakeTimeZone", "kind"):
        line[k] = st.get(k)
    m = st.get("modelCurrentF")
    if isinstance(m, (int, float)) and not isinstance(m, bool) and "modelCurrentF" not in nonfinite:
        line["modelCurrentF"] = float(m)
    else:
        line["error"] = "state has no finite numeric modelCurrentF"
    if line["error"] is None and st.get("lakeId") not in (None, lake_id):
        line["error"] = f"state names lakeId {st.get('lakeId')!r}"
        line["modelCurrentF"] = None
    return line


# ------------------------------------------------------------------------------------------------ sealing
def chain_for_append(data: str) -> list[list[str]]:
    """The chain as committed. A last line cut short by a crash was never committed: it is dropped (and rewritten by the caller).
    A malformed complete line is not a crash; it is refused."""
    path = chain_path(data)
    if not os.path.exists(path):
        return []
    raw = open(path, "rb").read()
    if raw and not raw.endswith(b"\n"):
        keep = raw.rfind(b"\n") + 1
        os.truncate(path, keep)
        raw = raw[:keep]
    out = []
    for i, ln in enumerate(raw.decode("utf-8").splitlines(), 1):
        m = CHAIN_LINE.match(ln)
        if not m:
            raise Refused(f"chain.sha256 line {i} is malformed; run verify")
        out.append(list(m.groups()))
    return out


def chain_lines(data: str) -> list[list[str]]:
    path = chain_path(data)
    if not os.path.exists(path):
        return []
    return [ln.split("  ") for ln in open(path, encoding="utf-8").read().splitlines() if ln]


def chain_next(prev: str, day: str, day_sha: str) -> str:
    return hashlib.sha256(f"{prev}{day}{day_sha}".encode()).hexdigest()


def day_files(data: str) -> list[str]:
    out = []
    for f in glob.glob(os.path.join(data, "[0-9][0-9][0-9][0-9]", "*.jsonl")):
        m = DAY_FILE.match(os.path.basename(f))
        if m:
            out.append(m.group(1))
    return sorted(out)


def sha_files(data: str) -> list[str]:
    return sorted(os.path.basename(f)[:10] for f in glob.glob(os.path.join(data, "[0-9][0-9][0-9][0-9]", "*.jsonl.sha256")))


class Refused(RuntimeError):
    """The data folder is not in a state a crash can leave; nothing is written. Run verify."""


def seal_finished_days(data: str, today: str, now: dt.datetime | None = None) -> list[str]:
    """Seal every day before `today` (UTC) that is not in the chain yet, oldest first, finishing any seal a crash cut short.
    Returns the days committed to the chain by this call. A crash leaves at most one .sha256 outside the chain; more than one
    (a deleted or cut-down chain.sha256) is refused, never rebuilt silently."""
    now = now or dt.datetime.now(dt.timezone.utc)
    sealed = []
    chain = chain_for_append(data)
    in_chain = {c[0] for c in chain}
    outside = [d for d in sha_files(data) if d not in in_chain]
    if len(outside) > 1:
        what = "chain.sha256 is missing" if not os.path.exists(chain_path(data)) else "chain.sha256 lacks sealed days"
        raise Refused(f"{what}: {len(outside)} sealed days ({outside[0]} .. {outside[-1]}) are not in the chain; a crash leaves at "
                      "most one. Refusing to rebuild it; run verify and compare with the chain heads posted on #51")
    prev = chain[-1][2] if chain else ""
    for day in day_files(data):
        if day >= today or day in in_chain:
            continue
        if chain and day < chain[-1][0]:
            raise Refused(f"{day} is older than the last sealed day {chain[-1][0]} and was never sealed")
        path = day_path(data, day)
        sha_path = path + ".sha256"
        day_sha = None
        if os.path.exists(sha_path):
            m = SHA_LINE.match(open(sha_path, encoding="utf-8", errors="replace").read())
            if m and m.group(2) == day:
                day_sha = m.group(1)
                if sha256_file(path) != day_sha:
                    raise Refused(f"{day}: day file does not match its .sha256 (not a crash); run verify")
            else:
                os.unlink(sha_path)                              # cut short by a crash, never committed: rewrite it
        if day_sha is None:
            partial = partial_tail(path)
            if partial is not None:
                append_bytes(path, flag_line(partial, now))
            day_sha = sha256_file(path)
            fd = os.open(sha_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(f"{day_sha}  {day}.jsonl\n")
                fh.flush()
                os.fsync(fh.fileno())
        os.chmod(path, 0o444)
        prev = chain_next(prev, day, day_sha)
        append_bytes(chain_path(data), f"{day}  {day_sha}  {prev}\n".encode())      # the commit point
        chain.append([day, day_sha, prev])
        in_chain.add(day)
        sealed.append(day)
    return sealed


def verify(data: str, now: dt.datetime | None = None) -> dict:
    """Never raises on bad content; every inconsistency is a problem. Prints the chain head (the value posted weekly on #51)."""
    today = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d")
    problems, entries = [], []
    cpath = chain_path(data)
    if not os.path.exists(cpath):
        if sha_files(data):
            problems.append("chain.sha256 is missing")
    else:
        raw = open(cpath, "rb").read()
        if raw and not raw.endswith(b"\n"):
            problems.append("chain.sha256 ends with a line cut short")
        for i, ln in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            m = CHAIN_LINE.match(ln)
            if m:
                entries.append(m.groups())
            else:
                problems.append(f"chain.sha256 line {i} is malformed")
    prev, last = "", ""
    for day, day_sha, link in entries:
        if day <= last:
            problems.append(f"{day}: chain out of order")
        last = day
        path = day_path(data, day)
        if not os.path.exists(path):
            problems.append(f"{day}: day file missing")
        elif sha256_file(path) != day_sha:
            problems.append(f"{day}: day file does not match the chain")
        if not os.path.exists(path + ".sha256"):
            problems.append(f"{day}: .sha256 missing")
        else:
            m = SHA_LINE.match(open(path + ".sha256", encoding="utf-8", errors="replace").read())
            if not m or m.group(2) != day:
                problems.append(f"{day}: .sha256 is malformed")
            elif m.group(1) != day_sha:
                problems.append(f"{day}: .sha256 does not match the chain")
        prev = chain_next(prev, day, day_sha)
        if link != prev:
            problems.append(f"{day}: chain link broken")
            prev = link
    in_chain = {e[0] for e in entries}
    for day in sha_files(data):
        if day not in in_chain:
            problems.append(f"{day}: .sha256 present but not in the chain")
    unsealed = [d for d in day_files(data) if d not in in_chain]
    for day in unsealed:
        if day < today:
            problems.append(f"{day}: finished day not sealed")
    return {"status": "OK" if not problems else "BROKEN", "sealedDays": len(entries), "unsealedDays": unsealed,
            "chainHead": {"date": entries[-1][0], "link": entries[-1][2]} if entries else None, "problems": problems}


# ------------------------------------------------------------------------------------------------ run
def last_read_at(path: str) -> str | None:
    if not os.path.exists(path):
        return None
    for ln in reversed(open(path, "rb").read().split(b"\n")):
        try:
            doc = json.loads(ln)
        except ValueError:
            continue
        if isinstance(doc, dict) and doc.get("readAtUtc"):
            return doc["readAtUtc"]
    return None


LOCK_FILE = ".record.lock"


def record(data: str, until: dt.datetime, job: str, work: str, now: dt.datetime | None = None, run=run_entry,
           engine: str | None = None) -> dict:
    """One run, under a non-blocking exclusive flock on DATA/.record.lock (a second recorder on the same data gets LOCKED)."""
    os.makedirs(data, exist_ok=True)
    fd = os.open(os.path.join(data, LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "LOCKED", "reason": f"another record run holds {os.path.join(data, LOCK_FILE)}", "recorded": 0}
        return _record(data, until, job, work, now, run, engine)
    finally:
        os.close(fd)                                     # releases the lock


def _record(data, until, job, work, now, run, engine) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.strftime("%Y-%m-%d")
    sealed = seal_finished_days(data, today, now)
    chain = chain_lines(data)
    if chain and chain[-1][0] >= today:
        return {"status": "CLOCK_BEHIND", "today": today, "lastSealedDay": chain[-1][0], "sealed": sealed, "recorded": 0}
    if now >= until:
        return {"status": "WINDOW_ENDED", "until": iso(until), "sealed": sealed, "recorded": 0}
    path = day_path(data, today)
    if os.path.exists(path + ".sha256"):
        raise Refused(f"{today} is already sealed; refusing to append")
    warnings = [] if engine else [NO_ENGINE]
    prev_read = last_read_at(path)
    if prev_read and prev_read > iso(now):
        warnings.append(f"clock went backwards: the previous line was read at {prev_read}")
    binary_sha = sha256_file(job) if os.path.isfile(job) else None
    if binary_sha is None:
        res = {"error": f"job binary {job} not found", "artifactSha256": None, "artifactId": None, "generatedAt": None, "states": {}}
    else:
        res = dry_run(job, work, run)
    lines = [lake_line(lake, now, res, binary_sha, engine, warnings) for lake in SCORED_LAKES]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    partial = partial_tail(path)
    batch = flag_line(partial, now) if partial is not None else b""
    batch += b"".join(json.dumps(ln, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode() + b"\n"
                      for ln in lines)
    append_bytes(path, batch)
    ok = [ln["lakeId"] for ln in lines if ln["error"] is None]
    return {"status": "OK" if len(ok) == len(lines) else "PARTIAL" if ok else "FAILED", "sealed": sealed, "recorded": len(lines),
            "withModelCurrentF": len(ok), "artifactSha256": res["artifactSha256"], "warnings": warnings,
            "flaggedPartialLine": partial is not None, "errors": {ln["lakeId"]: ln["error"] for ln in lines if ln["error"]}}


def main(argv=None, run=run_entry) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--data", required=True)
    r.add_argument("--job", required=True, help="the WaterTempBrainJob release build")
    r.add_argument("--work", required=True, help="a new or empty folder for this run's dry run (Pulse: under {out})")
    r.add_argument("--until", default=DEFAULT_UNTIL, help=f"ISO UTC end of the window (default {DEFAULT_UNTIL})")
    v = sub.add_parser("verify")
    v.add_argument("--data", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "verify":
        res = verify(a.data)
        print(json.dumps(res))
        return 0 if res["status"] == "OK" else 1
    main_thread = threading.current_thread() is threading.main_thread()   # signal handlers can only be set there
    old = signal.signal(signal.SIGTERM, on_term) if main_thread else None
    try:
        res = record(a.data, parse_utc(a.until), a.job, a.work, run=run, engine=os.environ.get("SECTOR_ENGINE_COMMIT") or None)
    except Refused as e:
        res = {"status": "REFUSED", "reason": str(e), "recorded": 0}
    finally:
        if main_thread:
            signal.signal(signal.SIGTERM, old)
    print(json.dumps(res))
    return 0 if res["status"] in ("OK", "PARTIAL", "WINDOW_ENDED") else 1


if __name__ == "__main__":
    sys.exit(main())
