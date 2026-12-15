"""WT-SAT-1 recorder: the Water Temp Brain's own value for the 10 scored lakes, computed every hour by a dry run and kept write-once.

Why: in WT-SAT-1 scoring (from 2026-12-24) M is the WaterTempBrainJob dry-run `modelCurrentF` (Michael, chat 2026-12-15, Sector_Ops #51
research record 7724213844: "Brain job, dry run"). The published RTDB state of these lakes is not refreshed (water-temp-central runs the
five pilot lakes only), so this job runs the Brain itself. Michael (#51 7722552548): a local Pulse/launchd job, no cloud job.

What it does, each run (Pulse runs it hourly):
  1. Seals every finished UTC day: writes YYYY-MM-DD.jsonl.sha256 (created exclusively), makes the day file read-only, and appends the
     day to chain.sha256 (each line: date, the day's sha256, and sha256(previous chain value + date + day sha)).
  2. Unless the window has ended (--until), runs brains/water-temperature/runtime/artifact_entry.py with the given WaterTempBrainJob
     build, in dry-run artifact mode, for the 10 scored lakes: `--job BIN --lake ... --artifact-dir WORK/store --emit WORK/brain-artifact.json`.
     No --read-rtdb (the per-lake value does not depend on the previous state, see README), so no token and no database access at all.
     The artifact goes to a local folder only; it is never handed off, published or uploaded, and it is not named {out}/artifact.json, so
     Pulse does not make a candidate of it.
  3. Appends one JSON line per lake to YYYY/YYYY-MM-DD.jsonl (UTC date of the run): `modelCurrentF`, `lakeLocalDate`, the whole state,
     the artifact's sha256 and id, the job binary's sha256 and the Engine commit. A failed run or a missing lake is a line too.

usage: record.py record --data DIR --job /path/WaterTempBrainJob --work DIR [--until 2027-05-01T12:00:00Z]
       record.py verify --data DIR          # re-check every sealed day and the chain
env:   SECTOR_ENGINE_COMMIT (recorded; Pulse passes the snapshot's commit)
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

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


# ------------------------------------------------------------------------------------------------ the Brain dry run
def entry_command(job: str, work: str) -> list[str]:
    cmd = [sys.executable, "-B", ARTIFACT_ENTRY, "--job", job]
    for lake in SCORED_LAKES:
        cmd += ["--lake", lake]
    return cmd + ["--artifact-dir", os.path.join(work, "store"), "--emit", os.path.join(work, "brain-artifact.json")]


def run_entry(cmd: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=os.path.dirname(ARTIFACT_ENTRY), capture_output=True, text=True, timeout=RUN_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return 124, f"artifact_entry timed out after {RUN_TIMEOUT_S} s"
    return r.returncode, (r.stderr or r.stdout)[-300:]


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


def lake_line(lake_id: str, now: dt.datetime, run: dict, binary_sha: str | None, engine: str | None) -> dict:
    key = lake_key(lake_id)
    st = run["states"].get(key)
    line = {"schema": SCHEMA, "source": SOURCE, "readAtUtc": iso(now), "lakeId": lake_id, "lakeKey": key, "listSha256": LIST_SHA256,
            "engineCommit": engine, "jobBinarySha256": binary_sha, "artifactSha256": run["artifactSha256"],
            "artifactId": run["artifactId"], "artifactGeneratedAt": run["generatedAt"], "error": run["error"], "state": None,
            "stateSha256": None, "modelCurrentF": None, "lakeLocalDate": None, "lakeTimeZone": None, "kind": None}
    if run["error"]:
        return line
    if st is None:
        line["error"] = "the artifact has no state for this lake"
        return line
    line["state"] = st
    line["stateSha256"] = hashlib.sha256(json.dumps(st, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    for k in ("lakeLocalDate", "lakeTimeZone", "kind"):
        line[k] = st.get(k)
    m = st.get("modelCurrentF")
    line["modelCurrentF"] = float(m) if isinstance(m, (int, float)) and not isinstance(m, bool) else None
    if line["modelCurrentF"] is None:
        line["error"] = "state has no numeric modelCurrentF"
    elif st.get("lakeId") not in (None, lake_id):
        line["error"] = f"state names lakeId {st.get('lakeId')!r}"
    return line


# ------------------------------------------------------------------------------------------------ sealing
def chain_lines(data: str) -> list[list[str]]:
    path = os.path.join(data, "chain.sha256")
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


def seal_finished_days(data: str, today: str) -> list[str]:
    """Seal every day before `today` (UTC) that is not sealed yet, oldest first. Returns the days sealed."""
    sealed = []
    chain = chain_lines(data)
    in_chain = {c[0] for c in chain}
    prev = chain[-1][2] if chain else ""
    for day in day_files(data):
        if day >= today:
            continue
        path = day_path(data, day)
        sha_path = path + ".sha256"
        if os.path.exists(sha_path):
            if day not in in_chain:
                raise RuntimeError(f"{day} is sealed but not in chain.sha256")
            continue
        if chain and day < chain[-1][0]:
            raise RuntimeError(f"{day} is older than the last sealed day {chain[-1][0]} and was never sealed")
        day_sha = sha256_file(path)
        fd = os.open(sha_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"{day_sha}  {day}.jsonl\n")
        os.chmod(path, 0o444)
        prev = chain_next(prev, day, day_sha)
        with open(os.path.join(data, "chain.sha256"), "a", encoding="utf-8") as fh:
            fh.write(f"{day}  {day_sha}  {prev}\n")
            fh.flush()
            os.fsync(fh.fileno())
        chain.append([day, day_sha, prev])
        in_chain.add(day)
        sealed.append(day)
    return sealed


def verify(data: str) -> dict:
    """Every sealed day matches its .sha256 and the chain; every chain entry has its day file."""
    problems, prev = [], ""
    chain = chain_lines(data)
    for day, day_sha, link in chain:
        path = day_path(data, day)
        if not os.path.exists(path):
            problems.append(f"{day}: day file missing")
        elif sha256_file(path) != day_sha:
            problems.append(f"{day}: day file does not match the chain")
        elif open(path + ".sha256", encoding="utf-8").read().split("  ")[0] != day_sha:
            problems.append(f"{day}: .sha256 file does not match the chain")
        prev = chain_next(prev, day, day_sha)
        if link != prev:
            problems.append(f"{day}: chain link broken")
            prev = link
    unsealed = [d for d in day_files(data) if d not in {c[0] for c in chain}]
    return {"status": "OK" if not problems else "BROKEN", "sealedDays": len(chain), "unsealedDays": unsealed,
            "problems": problems}


# ------------------------------------------------------------------------------------------------ run
def record(data: str, until: dt.datetime, job: str, work: str, now: dt.datetime | None = None, run=run_entry,
           engine: str | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.strftime("%Y-%m-%d")
    os.makedirs(data, exist_ok=True)
    sealed = seal_finished_days(data, today)
    if now >= until:
        return {"status": "WINDOW_ENDED", "until": iso(until), "sealed": sealed, "recorded": 0}
    path = day_path(data, today)
    if os.path.exists(path + ".sha256"):
        raise RuntimeError(f"{today} is already sealed; refusing to append")
    binary_sha = sha256_file(job) if os.path.isfile(job) else None
    if binary_sha is None:
        res = {"error": f"job binary {job} not found", "artifactSha256": None, "artifactId": None, "generatedAt": None, "states": {}}
    else:
        res = dry_run(job, work, run)
    lines = [lake_line(lake, now, res, binary_sha, engine) for lake in SCORED_LAKES]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        for ln in lines:
            fh.write(json.dumps(ln, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    ok = [ln["lakeId"] for ln in lines if ln["error"] is None]
    return {"status": "OK" if len(ok) == len(lines) else "PARTIAL" if ok else "FAILED", "sealed": sealed, "recorded": len(lines),
            "withModelCurrentF": len(ok), "artifactSha256": res["artifactSha256"],
            "errors": {ln["lakeId"]: ln["error"] for ln in lines if ln["error"]}}


def main(argv=None) -> int:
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
    res = record(a.data, parse_utc(a.until), a.job, a.work, engine=os.environ.get("SECTOR_ENGINE_COMMIT"))
    print(json.dumps(res))
    return 0 if res["status"] in ("OK", "PARTIAL", "WINDOW_ENDED") else 1


if __name__ == "__main__":
    sys.exit(main())
