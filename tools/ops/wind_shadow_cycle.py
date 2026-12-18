#!/usr/bin/env python3
"""One hourly cycle of Wind's 7-day Pulse shadow (protocol wind-pulse-shadow-v1, docs/architecture/production/WIND_PULSE_SHADOW_PROTOCOL_V1.md).

Pulse's sandbox lets a job write only its own run folder and its own data folder, so one job does both things the protocol asks of Pulse.
It lives in tools/ops (beside the runner), not in Wind's shipped runtime, which carries only code its production entry points reach:

  1. the shadow seal: `artifact_entry.py --store local:ARCHIVE --artifact-dir ARTIFACTS --read-rtdb`, WITHOUT --emit (no hand-off, no upload),
     then a plain copy of the sealed artifact to SEALS/<artifactId>.json (create-only). The local artifact store keeps each object as
     `<key>.g<N>`, which `wind_pulse_shadow.py report --artifacts` (it reads *.json) would not see; SEALS is the folder the report reads;
  2. the C2 re-seal, once per UTC day of the window: right after the first seal of that UTC day (the day of the seal's own
     `lineage.generatedAt`, the clock the report groups by) and so before the next run,
     `tools/ops/wind_pulse_shadow.py reseal --store local:ARCHIVE --artifact SEALS/<that seal> --out RESEALS/<YYYY-MM-DD>T<HH>Z.json --read-rtdb`.
     Re-seals start only once the window is named: the file WINDOW_START holds the window's first hour (YYYY-MM-DDTHH:00:00Z, written
     when Michael names the start) and seals generated before it are never re-sealed, so a warm-up seal on the start date cannot use up
     that day's re-seal. With no WINDOW_START file the job seals and copies but re-seals nothing.

  python tools/ops/wind_shadow_cycle.py --store local:DIR --artifact-dir DIR --seals DIR --reseals DIR --window-start-file FILE
env: BRAIN_ACCESS_TOKEN (the runner's READ token, GET only), SECTOR_ENGINE_COMMIT

Nothing here writes a database, a bucket or a policy, and nothing is handed off: there is no --emit. Both steps are the unchanged Engine code.
Exit codes: the seal's own code when it is not 0 (2 refused, 3 nothing publishable, 1 error; no re-seal is tried); 0 sealed and copied, and
either a re-seal record was written (equal or not: the last stdout line says {"resealEqual": ...}; the report judges C2) or none was due;
4 sealed, but the copy failed or a due re-seal wrote no record (worth a retry).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SHADOW_TOOL = os.path.join(HERE, "wind_pulse_shadow.py")
ARTIFACT_ENTRY = os.path.join(ROOT, "brains", "wind", "runtime", "artifact_entry.py")


def _run(argv: list[str]) -> tuple[int, str]:
    """Run a step, streaming its stdout to the job log line by line (a killed run keeps what was printed); stderr passes through."""
    lines = []
    with subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, bufsize=1) as p:
        for line in p.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append(line)
    return p.returncode, "".join(lines)


def _seal_reference(stdout: str) -> dict | None:
    """artifact_entry prints the stored artifact's reference as its last JSON line on success."""
    for line in reversed(stdout.strip().splitlines()):
        try:
            ref = json.loads(line)
        except ValueError:
            continue
        if isinstance(ref, dict) and ref.get("artifactId") and ref.get("location"):
            return ref
    return None


def _parse_hour(s: str) -> dt.datetime:
    return dt.datetime.strptime(s.strip(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def _generated_at(artifact: dict) -> dt.datetime:
    """The seal's own clock (lineage.generatedAt, UTC): the report groups seals and re-seals by it."""
    t = dt.datetime.fromisoformat(artifact["lineage"]["generatedAt"].replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc)


def stored_object(artifact_dir: str, key: str) -> str | None:
    """The newest generation of `key` in a LocalDirObjectStore folder (<root>/<key>.g<N>)."""
    base = os.path.join(artifact_dir, key)
    folder, name = os.path.split(base)
    gens = []
    for f in os.listdir(folder) if os.path.isdir(folder) else []:
        if f.startswith(name + ".g") and f[len(name) + 2:].isdigit():
            gens.append((int(f[len(name) + 2:]), os.path.join(folder, f)))
    return max(gens)[1] if gens else None


def window_start(path: str | None) -> dt.datetime | None:
    if not path or not os.path.exists(path):
        return None
    with open(path) as fh:
        return _parse_hour(fh.read())


def resealed_on(reseals: str, day: dt.date, start: dt.datetime) -> bool:
    """A re-seal record of THIS window exists for `day`: records named for an hour before the window start (a voided earlier window
    restarted on the same UTC date) do not count, because the report drops them too."""
    if not os.path.isdir(reseals):
        return False
    floor = f"{start:%Y-%m-%dT%H}"
    return any(f.endswith(".json") and f[:10] == day.isoformat() and f[:13] >= floor for f in os.listdir(reseals))


def cycle(store: str, artifact_dir: str, seals: str, reseals: str, window_start_file: str | None = None, *, run=_run) -> int:
    if not store.startswith("local:"):
        print("REFUSED: --store must be local:DIR", file=sys.stderr)
        return 2
    rc, out = run([sys.executable, "-B", ARTIFACT_ENTRY, "--store", store, "--artifact-dir", artifact_dir, "--read-rtdb"])
    if rc != 0:
        return rc
    ref = _seal_reference(out)
    src = stored_object(artifact_dir, ref["location"]) if ref else None
    if src is None:
        print("SEAL_COPY_FAILED: the seal printed no reference, or its object is not in the artifact store", file=sys.stderr)
        return 4
    artifact = os.path.join(seals, f"{ref['artifactId']}.json")
    try:
        os.makedirs(seals, exist_ok=True)
        with open(src, "rb") as fh:
            data = fh.read()
        with open(artifact, "xb") as fh:                              # create-only: a seal copy is never overwritten
            fh.write(data)
        generated = _generated_at(json.loads(data))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"SEAL_COPY_FAILED: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    try:
        start = window_start(window_start_file)
    except (OSError, ValueError) as e:
        print(json.dumps({"resealSkipped": f"the window start file is unreadable ({e})"}))     # exit 0: a retry would only seal again
        return 0
    if start is None or generated < start or resealed_on(reseals, generated.date(), start):
        return 0
    os.makedirs(reseals, exist_ok=True)
    record = os.path.join(reseals, f"{generated:%Y-%m-%dT%H}Z.json")
    rrc, _ = run([sys.executable, "-B", SHADOW_TOOL, "reseal", "--store", store, "--artifact", artifact, "--out", record, "--read-rtdb"])
    if os.path.exists(record) and rrc in (0, 1):
        print(json.dumps({"resealEqual": rrc == 0, "resealRecord": os.path.basename(record)}))
        return 0
    return 4


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", required=True, help="the shadow's Wind archive: local:DIR")
    ap.add_argument("--artifact-dir", required=True, help="a LOCAL, durable artifact store for the window's seals")
    ap.add_argument("--seals", required=True, help="a LOCAL, durable folder for plain copies of the seals (what the report reads)")
    ap.add_argument("--reseals", required=True, help="a LOCAL, durable folder for the daily re-seal records")
    ap.add_argument("--window-start-file", default=None, help="a file holding the window's first hour (YYYY-MM-DDTHH:00:00Z); no file = no re-seals")
    a = ap.parse_args(argv)
    return cycle(a.store, a.artifact_dir, a.seals, a.reseals, a.window_start_file)


if __name__ == "__main__":
    sys.exit(main())
