#!/usr/bin/env python3
"""One hourly cycle of Wind's 7-day Pulse shadow (protocol wind-pulse-shadow-v1, docs/architecture/production/WIND_PULSE_SHADOW_PROTOCOL_V1.md).

Pulse's sandbox lets a job write only its own run folder and its own data folder, so one job does both things the protocol asks of Pulse:

  1. the shadow seal: `artifact_entry.py --store local:ARCHIVE --artifact-dir ARTIFACTS --read-rtdb`, WITHOUT --emit (no hand-off, no upload),
     then a plain copy of the sealed artifact to SEALS/<artifactId>.json (create-only). The local artifact store keeps each object as
     `<key>.g<N>`, which `wind_pulse_shadow.py report --artifacts` (it reads *.json) would not see; SEALS is the folder the report reads;
  2. the C2 re-seal, once per UTC day: right after the first successful seal of that UTC day, and so before the next run,
     `tools/ops/wind_pulse_shadow.py reseal --store local:ARCHIVE --artifact SEALS/<that seal> --out RESEALS/<YYYY-MM-DD>T<HH>Z.json --read-rtdb`.

  python shadow_cycle.py --store local:DIR --artifact-dir DIR --seals DIR --reseals DIR
env: BRAIN_ACCESS_TOKEN (the runner's READ token, GET only), SECTOR_ENGINE_COMMIT

Nothing here writes a database, a bucket or a policy, and nothing is handed off: there is no --emit. Both steps are the unchanged Engine code.
Exit codes: the seal's own code when it is not 0 (2 refused, 3 nothing publishable, 1 error; no re-seal is tried); 0 sealed and copied (and re-sealed equal,
or no re-seal due this hour); 4 sealed, but the copy failed, or the re-seal was different, refused or failed (the report shows it under C1/C2).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHADOW_TOOL = os.path.normpath(os.path.join(HERE, "..", "..", "..", "tools", "ops", "wind_pulse_shadow.py"))


def _run(argv: list[str]) -> tuple[int, str]:
    p = subprocess.run(argv, stdout=subprocess.PIPE, text=True)        # stderr passes through to the job log
    sys.stdout.write(p.stdout)
    return p.returncode, p.stdout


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


def stored_object(artifact_dir: str, key: str) -> str | None:
    """The newest generation of `key` in a LocalDirObjectStore folder (<root>/<key>.g<N>)."""
    base = os.path.join(artifact_dir, key)
    folder, name = os.path.split(base)
    gens = []
    for f in os.listdir(folder) if os.path.isdir(folder) else []:
        if f.startswith(name + ".g") and f[len(name) + 2:].isdigit():
            gens.append((int(f[len(name) + 2:]), os.path.join(folder, f)))
    return max(gens)[1] if gens else None


def resealed_today(reseals: str, day: dt.date) -> bool:
    if not os.path.isdir(reseals):
        return False
    return any(f.startswith(day.isoformat()) and f.endswith(".json") for f in os.listdir(reseals))


def cycle(store: str, artifact_dir: str, seals: str, reseals: str, *, now: dt.datetime | None = None, run=_run) -> int:
    if not store.startswith("local:"):
        print("REFUSED: --store must be local:DIR", file=sys.stderr)
        return 2
    rc, out = run([sys.executable, "-B", os.path.join(HERE, "artifact_entry.py"), "--store", store, "--artifact-dir", artifact_dir, "--read-rtdb"])
    if rc != 0:
        return rc
    ref = _seal_reference(out)
    src = stored_object(artifact_dir, ref["location"]) if ref else None
    if src is None:
        print("SEAL_COPY_FAILED: the seal printed no reference, or its object is not in the artifact store", file=sys.stderr)
        return 4
    os.makedirs(seals, exist_ok=True)
    artifact = os.path.join(seals, f"{ref['artifactId']}.json")
    with open(src, "rb") as fh:
        data = fh.read()
    with open(artifact, "xb") as fh:                                  # create-only: a seal copy is never overwritten
        fh.write(data)
    now = now or dt.datetime.now(dt.timezone.utc)
    if resealed_today(reseals, now.date()):
        return 0
    os.makedirs(reseals, exist_ok=True)
    record = os.path.join(reseals, f"{now:%Y-%m-%dT%H}Z.json")
    rrc, _ = run([sys.executable, "-B", SHADOW_TOOL, "reseal", "--store", store, "--artifact", artifact, "--out", record, "--read-rtdb"])
    return 0 if rrc == 0 else 4


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", required=True, help="the shadow's Wind archive: local:DIR")
    ap.add_argument("--artifact-dir", required=True, help="a LOCAL, durable artifact store for the window's seals")
    ap.add_argument("--seals", required=True, help="a LOCAL, durable folder for plain copies of the seals (what the report reads)")
    ap.add_argument("--reseals", required=True, help="a LOCAL, durable folder for the daily re-seal records")
    a = ap.parse_args(argv)
    return cycle(a.store, a.artifact_dir, a.seals, a.reseals)


if __name__ == "__main__":
    sys.exit(main())
