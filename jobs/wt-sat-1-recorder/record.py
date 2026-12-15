"""WT-SAT-1 recorder: the published Water Temp state of the 10 scored lakes, read every hour and kept write-once.

Why: in WT-SAT-1 scoring (from 2026-12-24) M is the published Brain value, `modelCurrentF` of
lakes/{lakeKey}/states/waterTemp in the sector-brain RTDB (docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md, Arms M;
Michael, Sector_Ops #51 comments 7719534068 and 7722552548). The RTDB keeps only the latest state, so this job keeps a copy.
Michael (chat 2026-12-15, #51 7722552548): a local Pulse/launchd job on the Mac mini, read-only, no cloud job.

What it does, each run (Pulse runs it hourly):
  1. Seals every finished UTC day: writes YYYY-MM-DD.jsonl.sha256 (created exclusively), makes the day file read-only, and
     appends the day to chain.sha256 (each line: date, the day's sha256, and sha256(previous chain value + date + day sha)).
  2. Unless the window has ended (--until), reads lakes/{lakeKey}/states/waterTemp once for each of the 10 scored lakes and
     appends one JSON line per lake to YYYY/YYYY-MM-DD.jsonl (UTC date of the read). A failed read is a line too, so a gap
     shows. It never rewrites a line and refuses to append to a sealed day.

Read-only: GET with the short-lived Brain database READ token Pulse passes as BRAIN_ACCESS_TOKEN. It writes only under --data.

usage: record.py record --data DIR [--until 2027-05-01T12:00:00Z]
       record.py verify --data DIR          # re-check every sealed day and the chain
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

SCHEMA = "wt-sat-1-recorder-v1"
RTDB_URL = "https://sector-brain.firebaseio.com"
DEFAULT_UNTIL = "2027-05-01T12:00:00Z"
# The frozen WT-SAT-1 lake list (draft, Frozen values): lakes.canonical.tsv sha256 and its 10 scored lakes, in list order.
LIST_SHA256 = "00095502d6a908bc91c472b2738ad863d1c931c10bb70400beda7af26cbf4d10"
SCORED_LAKES = ("Caesar Creek Lake|OH", "Cheney Reservoir|KS", "Falls Lake|NC", "Walker Lake|NV", "Monroe Lake|IN",
                "Lake Champlain|VT", "Storm Lake|IA", "Assawompset Pond|MA", "Calcasieu Lake|LA", "Old Hickory Lake|TN")
UA = "SectorPulse/1.0 (wt-sat-1-recorder; read-only)"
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
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def day_path(data: str, day: str) -> str:
    return os.path.join(data, day[:4], f"{day}.jsonl")


# ------------------------------------------------------------------------------------------------ reading
def _get(url: str, token: str, timeout: int = 30) -> tuple[int, bytes]:   # pragma: no cover (network)
    if not url.startswith(RTDB_URL + "/lakes/") or not url.endswith("/states/waterTemp.json"):
        raise ValueError(f"not a waterTemp state URL: {url}")
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                return e.code, b""
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{type(last).__name__}: {str(last)[:160]}")


def read_lake(lake_id: str, now: dt.datetime, token: str, get=_get) -> dict:
    key = lake_key(lake_id)
    line = {"schema": SCHEMA, "readAtUtc": iso(now), "lakeId": lake_id, "lakeKey": key, "listSha256": LIST_SHA256,
            "httpStatus": None, "error": None, "state": None, "stateSha256": None, "modelCurrentF": None,
            "lakeLocalDate": None, "lakeTimeZone": None, "kind": None}
    try:
        status, body = get(f"{RTDB_URL}/lakes/{key}/states/waterTemp.json", token)
    except Exception as e:                       # one lake's failure must not stop the others
        line["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        return line
    line["httpStatus"] = status
    if status != 200:
        line["error"] = f"HTTP {status}"
        return line
    try:
        state = json.loads(body)
    except ValueError:
        line["error"] = "body is not JSON"
        return line
    if not isinstance(state, dict):
        line["error"] = "no state at this path"
        return line
    line["state"] = state
    line["stateSha256"] = hashlib.sha256(json.dumps(state, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    for k in ("lakeLocalDate", "lakeTimeZone", "kind"):
        line[k] = state.get(k)
    m = state.get("modelCurrentF")
    line["modelCurrentF"] = float(m) if isinstance(m, (int, float)) and not isinstance(m, bool) else None
    if line["modelCurrentF"] is None:
        line["error"] = "state has no numeric modelCurrentF"
    elif state.get("lakeId") not in (None, lake_id):
        line["error"] = f"state names lakeId {state.get('lakeId')!r}"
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
def record(data: str, until: dt.datetime, token: str | None, now: dt.datetime | None = None, get=_get) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.strftime("%Y-%m-%d")
    os.makedirs(data, exist_ok=True)
    sealed = seal_finished_days(data, today)
    if now >= until:
        return {"status": "WINDOW_ENDED", "until": iso(until), "sealed": sealed, "recorded": 0}
    if not token:
        return {"status": "NO_TOKEN", "sealed": sealed, "recorded": 0}
    path = day_path(data, today)
    if os.path.exists(path + ".sha256"):
        raise RuntimeError(f"{today} is already sealed; refusing to append")
    lines = [read_lake(lake, now, token, get) for lake in SCORED_LAKES]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        for ln in lines:
            fh.write(json.dumps(ln, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    ok = [ln["lakeId"] for ln in lines if ln["error"] is None]
    return {"status": "OK" if len(ok) == len(lines) else "PARTIAL" if ok else "FAILED", "sealed": sealed,
            "recorded": len(lines), "withModelCurrentF": len(ok),
            "errors": {ln["lakeId"]: ln["error"] for ln in lines if ln["error"]}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--data", required=True)
    r.add_argument("--until", default=DEFAULT_UNTIL, help=f"ISO UTC end of the window (default {DEFAULT_UNTIL})")
    v = sub.add_parser("verify")
    v.add_argument("--data", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "verify":
        res = verify(a.data)
        print(json.dumps(res))
        return 0 if res["status"] == "OK" else 1
    res = record(a.data, parse_utc(a.until), os.environ.get("BRAIN_ACCESS_TOKEN"))
    print(json.dumps(res))
    return 0 if res["status"] in ("OK", "PARTIAL", "WINDOW_ENDED") else 1


if __name__ == "__main__":
    sys.exit(main())
