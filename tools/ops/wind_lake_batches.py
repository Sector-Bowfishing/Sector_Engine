#!/usr/bin/env python3
"""Generate (or check) brains/wind/runtime/sector_wind/brain/lake_batches.json: every canonical directory lake that is not one of the 4 live Wind lakes, in named, reviewed batches.
Deterministic, stdlib only, NO network, no database, no bucket. A batch is written "enabled": false unless its id is in APPROVED_BATCHES (empty today).

  python tools/ops/wind_lake_batches.py            # print a summary of the batches
  python tools/ops/wind_lake_batches.py --write    # (re)write lake_batches.json
  python tools/ops/wind_lake_batches.py --check    # exit 1 if the committed file differs from a fresh build

It lives here, beside wind_watchdog_lakes.py (the generator of Wind's other reviewed lake list), not in the runtime package: the Wind package gate
(verification/integration/test_wind_package.py) refuses shipped modules no runtime entry point reaches.

Inputs (all committed in this repository):
  --watchdog   tools/ops/hybrid-stage/wind.json `watchdog.lakes`: the staged directory list (lake keys) Wind's writes are bounded by
  --directory  Sources/SectorEngine/Support/LakeDirectory.swift: the Engine's compiled lake directory (registry.lakes, what the Engine directory endpoint serves),
               read for lakeId, state, lat, lon from its `lakesJSON` literal. Its key set must equal the watchdog list exactly.
  --national   brains/wind/tests/fixtures/national_fetch_manifest_2026-10-15.json: projection of the archive's fetch/national/MANIFEST.json

Grouping (reviewable; each batch records why):
  batch-01  national fetch tables with QA PASS (inside the NBM CONUS grid)
  batch-02  national fetch tables with QA FLAGGED (inside the NBM CONUS grid)
  then      the remaining CONUS lakes by US Census region (Northeast, Midwest, South, West), states kept whole, ordered by Census division then
            state, packed into balanced batches of at most MAX_BATCH lakes
  last      AK and HI: outside the NBM CONUS (.co) / RTMA-RU grids the hourly run reads (national tables there included); enabling it yields only
            `unavailable` states until a regional grid is ingested
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
RUNTIME = os.path.join(ROOT, "brains", "wind", "runtime")
if RUNTIME not in sys.path:
    sys.path.insert(0, RUNTIME)

from sector_wind.brain.contract import lake_key                                     # noqa: E402
from sector_wind.brain.lakes import WIND_LAKE_IDS                                   # noqa: E402
from sector_wind.brain import lake_batches as LB                                    # noqa: E402

WATCHDOG = os.path.join(ROOT, "tools", "ops", "hybrid-stage", "wind.json")
DIRECTORY = os.path.join(ROOT, "Sources", "SectorEngine", "Support", "LakeDirectory.swift")
NATIONAL = os.path.join(ROOT, "brains", "wind", "tests", "fixtures", "national_fetch_manifest_2026-10-15.json")
VERSION = "wind-lake-batches-2026-12-18.1"
MAX_BATCH = 100
OUTSIDE_CONUS = ("AK", "HI")

#: US Census Bureau regions and divisions (order = packing order; adjacent divisions share batches).
REGIONS = (
    ("northeast", (("New England", ("CT", "MA", "ME", "NH", "RI", "VT")), ("Middle Atlantic", ("NJ", "NY", "PA")))),
    ("midwest", (("East North Central", ("IL", "IN", "MI", "OH", "WI")), ("West North Central", ("IA", "KS", "MN", "MO", "ND", "NE", "SD")))),
    ("south", (("South Atlantic", ("DC", "DE", "FL", "GA", "MD", "NC", "SC", "VA", "WV")), ("East South Central", ("AL", "KY", "MS", "TN")),
               ("West South Central", ("AR", "LA", "OK", "TX")))),
    ("west", (("Mountain", ("AZ", "CO", "ID", "MT", "NM", "NV", "UT", "WY")), ("Pacific", ("CA", "OR", "WA")))),
)


# Batches Michael has approved, one id per approval (cite his Sector_Ops comment next to it). Empty: every batch is off. Changing this needs the
# regenerated batch file AND the regenerated Wind knowledge release in the same PR (lake_batches.py, "Turning a batch on").
APPROVED_BATCHES: tuple[str, ...] = ()


def _rel(p: str) -> str:
    return os.path.relpath(p, ROOT)


def _sha_file(p: str) -> str:
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def read_directory(path: str) -> list[dict]:
    """[{lakeId, state, lat, lon}] from LakeDirectory.swift (the `lakesJSON` raw-string literal), or from the Engine directory endpoint response saved to a file."""
    text = open(path, encoding="utf-8").read()
    m = re.search(r'lakesJSON = #"""\n(.*?)\n"""#', text, re.S)
    if m:
        rows = json.loads(m.group(1))
        return [{"lakeId": f"{r['name']}|{r['state']}", "state": r["state"], "lat": r["lat"], "lon": r["lon"]} for r in rows]
    body = json.loads(text)
    return [{"lakeId": r["id"], "state": r["state"], "lat": r["lat"], "lon": r["lon"]} for r in (body.get("lakes") or [])]


def _lake(d: dict) -> dict:
    return {"key": lake_key(d["lakeId"]), "lakeId": d["lakeId"], "state": d["state"], "lat": d["lat"], "lon": d["lon"]}


def pack(states: list[tuple[str, list[dict]]], cap: int = MAX_BATCH) -> list[list[tuple[str, list[dict]]]]:
    """Whole states, in order, into ceil(n/cap) balanced groups where possible (a state is never split unless it alone exceeds cap)."""
    n = sum(len(ls) for _, ls in states)
    if not n:
        return []
    target = math.ceil(n / math.ceil(n / cap))
    groups, cur, size = [], [], 0
    for st, ls in states:
        if len(ls) > cap:                                      # never happens with today's directory (max 24 per state); kept honest anyway
            for i in range(0, len(ls), cap):
                groups.append([(st, ls[i:i + cap])])
            continue
        if cur and (size >= target or size + len(ls) > cap):
            groups.append(cur); cur, size = [], 0
        cur.append((st, ls)); size += len(ls)
    if cur:
        groups.append(cur)
    return groups


def build(watchdog_path: str = WATCHDOG, directory_path: str = DIRECTORY, national_path: str = NATIONAL, approved=None) -> dict:
    approved = APPROVED_BATCHES if approved is None else tuple(approved)
    watchdog = json.load(open(watchdog_path))["watchdog"]["lakes"]
    national = json.load(open(national_path))
    directory = sorted(read_directory(directory_path), key=lambda d: d["lakeId"])
    by_key = {lake_key(d["lakeId"]): d for d in directory}
    if len(by_key) != len(directory):
        raise SystemExit("directory projection has a lake-key collision")
    if set(by_key) != set(watchdog) or len(watchdog) != len(set(watchdog)):
        raise SystemExit(f"directory projection and watchdog list differ: {sorted(set(by_key) ^ set(watchdog))[:10]}")
    live = {lake_key(lid) for lid in WIND_LAKE_IDS.values()}
    if not live <= set(by_key):
        raise SystemExit(f"live Wind lakes missing from the directory: {sorted(live - set(by_key))}")
    nat_status = {m["lakeId"]: m["status"] for m in national["lakes"] if m.get("tableSha256") and m["status"] in ("PASS", "FLAGGED")}

    remaining = {k: d for k, d in by_key.items() if k not in live}
    outside = {k: d for k, d in remaining.items() if d["state"] in OUTSIDE_CONUS}
    batches = []

    def add(slug, why, lakes, domain=LB.DOMAIN_CONUS):
        lakes = sorted(lakes, key=lambda l: l["key"])
        batches.append({"id": f"batch-{len(batches) + 1:02d}-{slug}", "enabled": f"batch-{len(batches) + 1:02d}-{slug}" in approved, "domain": domain, "why": why,
                        "states": sorted({l["state"] for l in lakes}), "lakeCount": len(lakes), "lakes": lakes})
        for l in lakes:
            remaining.pop(l["key"], None)

    for status, slug in (("PASS", "national-pass"), ("FLAGGED", "national-flagged")):
        sel = [_lake(d) for k, d in remaining.items() if nat_status.get(d["lakeId"]) == status and k not in outside]
        add(slug, f"Nationally profiled: a frozen fetch table with QA {status} exists (fetch/national/MANIFEST.json), so the point state also "
                  f"carries exposure / surface physics{'' if status == 'PASS' else ', flagged with the QA reason'}. Inside the NBM CONUS grid.", sel)
    for region, divisions in REGIONS:
        states = []
        for _, sts in divisions:
            for st in sts:
                ls = [_lake(d) for k, d in sorted(remaining.items()) if d["state"] == st and k not in outside]
                if ls:
                    states.append((st, ls))
        groups = pack(states)
        for i, g in enumerate(groups):
            divs = [name for name, sts in divisions if any(st in sts for st, _ in g)]
            slug = region if len(groups) == 1 else f"{region}-{i + 1}"
            add(slug, f"No national fetch table: point state without exposure. US Census {region.title()} region ({', '.join(divs)}), "
                      f"whole states {', '.join(st for st, _ in g)}, packed to at most {MAX_BATCH} lakes.", [l for _, ls in g for l in ls])
    add("outside-conus", "Alaska and Hawaii: outside the NBM CONUS (.co) and RTMA-RU 2.5 km grids the hourly run reads, so no cut-out cells exist. "
                         "Enabling this batch publishes only `unavailable` states (flag outsideNbmConusGrid) until a regional NBM/RTMA grid is ingested; "
                         "national fetch tables here are kept with their lakes.", [_lake(d) for d in outside.values()], LB.DOMAIN_OUTSIDE)
    if remaining:
        raise SystemExit(f"lakes left without a batch: {sorted(remaining)[:10]}")
    unknown = set(approved) - {b["id"] for b in batches}
    if unknown:
        raise SystemExit(f"approved batch ids that do not exist: {sorted(unknown)}")
    return {
        "schema": LB.SCHEMA, "version": VERSION,
        "note": "Every batch is OFF unless its record says otherwise. A batch runs only when its id is in the setting " + LB.ENV + " AND its record here says \"enabled\": true "
                "(Michael's OK, one batch at a time), after a knowledge release lists this file (BR-11). Generated by tools/ops/wind_lake_batches.py; "
                "do not edit by hand.",
        "enableSetting": {"env": LB.ENV, "default": "", "format": "comma-separated batch ids"},
        "pointMethod": {"source": "NBM v5.0 (core .co) + RTMA-RU 2.5 km: the same fields the hourly run downloads for the live lakes",
                        "point": "canonical directory coordinate (lat, lon below); re-checked against the live directory each run",
                        "cutoutHalfWidthDeg": LB.POINT_HALF_DEG, "maxCoordinateMoveDeg": LB.MAX_MOVE_DEG,
                        "readiness": LB.READINESS, "spatialBasis": LB.SPATIAL_BASIS},
        "inputs": {
            # Named by its generator, not its folder: no file under brains/ names the staging folder (test_hybrid_stage: nothing at runtime reads it).
            "watchdog": {"source": "the staged Wind fragment's watchdog.lakes (tools/ops/wind_watchdog_lakes.py --check keeps it = the directory)",
                         "lakes": len(watchdog), "keysSha256": hashlib.sha256("\n".join(sorted(watchdog)).encode()).hexdigest()},
            "directory": {"path": _rel(directory_path), "sha256": _sha_file(directory_path), "count": len(directory),
                          "lakesSha256": hashlib.sha256(json.dumps(directory, sort_keys=True, separators=(",", ":")).encode()).hexdigest()},
            "nationalManifest": {"path": _rel(national_path), "sourceSha256": national["source"]["sha256"],
                                 "profiled": {s: sum(1 for v in nat_status.values() if v == s) for s in ("PASS", "FLAGGED")}},
        },
        "excludedLive": sorted(live),
        "batchCount": len(batches), "lakeCount": sum(b["lakeCount"] for b in batches),
        "batches": batches,
    }


def dumps(doc: dict) -> str:
    """Stable, reviewable text: one lake per line."""
    head = {k: v for k, v in doc.items() if k != "batches"}
    out = json.dumps(head, indent=1, ensure_ascii=False)[:-2] + ',\n "batches": [\n'
    bs = []
    for b in doc["batches"]:
        meta = json.dumps({k: v for k, v in b.items() if k != "lakes"}, ensure_ascii=False)[:-1]
        lakes = ",\n".join("   " + json.dumps(l, ensure_ascii=False) for l in b["lakes"])
        bs.append(f"  {meta}, \"lakes\": [\n{lakes}\n  ]}}")
    return out + ",\n".join(bs) + "\n ]\n}\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watchdog", default=WATCHDOG)
    ap.add_argument("--directory", default=DIRECTORY)
    ap.add_argument("--national", default=NATIONAL)
    ap.add_argument("--out", default=LB.FILE)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    doc = build(a.watchdog, a.directory, a.national)
    LB.validate(doc)
    text = dumps(doc)
    if json.loads(text) != doc:
        raise SystemExit("serialisation round-trip failed")
    if a.write:
        open(a.out, "w", encoding="utf-8").write(text)
        print(f"wrote {a.out}: {doc['batchCount']} batches, {doc['lakeCount']} lakes, enabled: {[b['id'] for b in doc['batches'] if b['enabled']] or 'none (all off)'}")
        return 0
    if a.check:
        cur = open(a.out, encoding="utf-8").read() if os.path.exists(a.out) else ""
        if cur != text:
            print(f"{a.out}: DRIFT (regenerate with --write and review)")
            return 1
        print(f"{a.out}: OK {doc['version']} ({doc['batchCount']} batches, {doc['lakeCount']} lakes)")
        return 0
    for b in doc["batches"]:
        print(f"{b['id']:34s} {b['lakeCount']:4d}  enabled={b['enabled']}  {' '.join(b['states'])}")
    print(f"total {doc['lakeCount']} lakes in {doc['batchCount']} batches (+ {len(doc['excludedLive'])} live lakes excluded)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
