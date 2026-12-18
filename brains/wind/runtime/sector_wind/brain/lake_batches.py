"""Wind lake batches: a wind STATE for directory lakes beyond the 4 live TVA lakes, one reviewed batch at a time (Sector_Ops #51, owner direction
2026-12-17: "Write Wind to the rest of the lakes in batches in code only. Do not turn on any batch. Each batch goes to Michael for his OK.").

Every batch is OFF. Nothing here runs unless ALL THREE hold for a batch (3 is the knowledge release, "Approved memory" below):
  1. its id is in the enable list, the single setting WIND_POINT_BATCHES (comma-separated batch ids; default empty), and
  2. its record in lake_batches.json says "enabled": true (a reviewed PR with Michael's OK for that batch).
A batch listed in the setting but not approved in the file is refused (an error, no state). With the setting empty (the default) the batch file is
never read and the ingest and publish paths are byte-for-byte what they were (tests/test_lake_batches.py pins it against main).

The batch file is generated, never hand-edited: tools/ops/wind_lake_batches.py (--write / --check; no network) from the staged watchdog list, the
Engine directory (LakeDirectory.swift) and a projection of the national fetch manifest.

What an enabled batch gets. The SAME NBM v5.0 + RTMA-RU fields the hourly run already downloads for the 4 live lakes are cut at ONE point per lake:
the canonical directory coordinate (the batch file carries it; publish() re-checks it against the live directory). The cut-out is a small square
(POINT_HALF_DEG) around that point, not a lake-wide box, and the state is the same `sector-brain-wind-state-v1` the live lakes publish (same fields,
same bilinear point value, same `kind` labels: analysis / forecast / unavailable; never observed, IO-14), marked `spatialBasis: "POINT"` with a
`pointState` block. Exposure / surface physics only where a frozen national fetch table exists. No METAR station is configured for these lakes, so
`observation` is null. Fleet readiness is POINT_STATE.

Approved memory (Cortex BR-11): lake_batches.json is NOT yet part of Wind's knowledge release (knowledge-release.json lists lakes.json and
validation_evidence.json only). Loading it from the packaged location therefore REFUSES until a new release includes it: turning a batch on needs
(a) a release that includes this file, (b) "enabled": true for the batch, (c) the setting, each an owner step. An explicit `path` (tests, review
tools) is read as given, like ingest.load_config(path).

Turning a batch on, in order:
  1. ONE PR adds the batch id to APPROVED_BATCHES in tools/ops/wind_lake_batches.py, regenerates this file (--write) AND makes a new
     knowledge release that lists it: add this file's path to `files` in knowledge-release.json by hand, with a new release id and approval record,
     then build_release_manifest.py --write (which only re-hashes files already listed). Never split these: a release whose digest no longer matches this file stops the WHOLE Wind run, live lakes included
     (BR-11). The tests that pin "every batch is off" are updated in that PR on purpose.
  2. After it is deployed, the runner's WIND_POINT_BATCHES names the batch.
Turning a batch off removes it from the setting. The next run deletes the database values Wind wrote for its lakes (point_paths and the snapshot copy),
because an old value that nothing refreshes reads as current. The same happens to any lake that had a point state and gets none this run: one that fails,
moved to another batch, or whose batch is refused. So a mistake in the setting (one unknown or unapproved id refuses the whole list) also removes the
point states until it is fixed; the live lakes are unaffected. Which lakes have one is remembered in what Wind publishes (registry
breakdowns.pointState.lakeKeys), so a refused hand-off is retried. A run in direct mode reads its own last_publish.json instead: do not switch from
sealed to direct mode and turn a batch off in the same step, or those states are not found.
Point lakes are not back-filled, so for about 12 h after enabling, the steady-wind duration is only a lower bound. Until the missing hours no longer
matter, their surface and exposure are withheld (contract.SHORT_HISTORY_FLAG) instead of reading low (lakes with a fetch table only).
On Cloud Run the time spent on point lakes is capped (PointBudget), so that the task's own limit does not cut off the live lakes' fleet, registry and
health records, which are written after the point states. It is checked between lakes and between the forecast hours read for point lakes alone, so one slow call
can still overrun it. A lake left out of publishing is handled like any lake without a state this run. Anywhere else there is no cap.
"""
from __future__ import annotations

import json
import math
import os
import re
import time

from .contract import SLOT, lake_key
from .lakes import WIND_LAKE_IDS

SCHEMA = "sector-wind-lake-batches-v1"
ENV = "WIND_POINT_BATCHES"
HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "lake_batches.json")
RELEASE_PATH = "sector_wind/brain/lake_batches.json"        # the path a knowledge release must list before the packaged file is used
DOMAIN_CONUS = "NBM_CONUS"                                  # inside the NBM CONUS (.co) and RTMA-RU 2.5 km grids the hourly run reads
DOMAIN_OUTSIDE = "OUTSIDE_NBM_CONUS"                        # AK / HI: no cells in those grids; an enabled lake gets an `unavailable` state
POINT_HALF_DEG = 0.05                                       # cut-out half-width (deg latitude; longitude scaled by 1/cos(lat)): ~5.5 km, about 2 cells of 2.5 km each way
MAX_MOVE_DEG = 0.01                                         # the directory coordinate may not move more than this from the batch file's
READINESS = "POINT_STATE"
READINESS_DEFINITION = ("Point wind state (lake batch): the NBM v5.0 forecast and RTMA-RU analysis at ONE point, the canonical directory coordinate, "
                        "cut from the same grids as the live lakes. Not a lake-wide box analysis; no local station validation; exposure only "
                        "where a frozen national fetch table exists.")
SPATIAL_BASIS = "POINT"
CLOUD_BUDGET_S = 150.0                                      # seconds of point-lake work per phase (ingest, publish) on Cloud Run: 900 s task limit, ~200 s for the live lakes


class BatchError(RuntimeError):
    pass


class PointBudget:
    """Time allowed for point-lake work in one phase of a run. `with budget:` counts the time inside (nesting counts once); exhausted() is asked between
    lakes, so one slow call can overrun it but no new lake starts. limit_s None = no cap."""

    def __init__(self, limit_s: float | None, clock=time.monotonic):
        self.limit_s, self._clock = limit_s, clock
        self._spent, self._depth, self._since = 0.0, 0, 0.0

    def __enter__(self):
        if not self._depth:
            self._since = self._clock()
        self._depth += 1
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        if not self._depth:
            self._spent += self._clock() - self._since
        return False

    def exhausted(self) -> bool:
        if self.limit_s is None:
            return False
        return self._spent + (self._clock() - self._since if self._depth else 0.0) >= self.limit_s


def point_budget(env=os.environ) -> PointBudget:
    """Capped inside a Cloud Run job (which sets CLOUD_RUN_JOB), uncapped anywhere else."""
    return PointBudget(CLOUD_BUDGET_S if env.get("CLOUD_RUN_JOB") else None)


def enable_list(env=os.environ) -> list[str]:
    """The single enable setting: batch ids from WIND_POINT_BATCHES. Empty (the default) means every batch is off."""
    return [x.strip() for x in (env.get(ENV) or "").split(",") if x.strip()]


def _released() -> bool:
    from ..ingest import verified_release
    return RELEASE_PATH in (verified_release().get("files") or [])         # load_release returns the verified file paths


def load(path: str | None = None) -> dict:
    """The batch file. The packaged file is used only once a verified knowledge release lists it (BR-11); an explicit path is read as given."""
    if path is None:
        if not _released():
            raise BatchError(f"{RELEASE_PATH} is not in Wind's knowledge release: a batch can be enabled only after a release that includes it")
        path = FILE
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    validate(doc)
    return doc


def validate(doc: dict) -> None:
    if doc.get("schema") != SCHEMA:
        raise BatchError(f"batch file schema {doc.get('schema')!r} is not {SCHEMA}")
    live = {lake_key(lid) for lid in WIND_LAKE_IDS.values()}
    ids, seen = set(), set()
    for b in doc.get("batches") or []:
        if not b.get("id") or b["id"] in ids:
            raise BatchError(f"batch id missing or repeated: {b.get('id')!r}")
        ids.add(b["id"])
        if not isinstance(b.get("enabled"), bool) or b.get("domain") not in (DOMAIN_CONUS, DOMAIN_OUTSIDE) or not b.get("lakes"):
            raise BatchError(f"batch {b['id']}: needs enabled (bool), a domain and lakes")
        for l in b["lakes"]:
            k = l["key"]
            if k in seen or k in live or k != lake_key(l["lakeId"]):
                raise BatchError(f"batch {b['id']}: lake {k!r} repeated, live, or not the key of {l['lakeId']!r}")
            seen.add(k)


def active_lakes(enabled: list[str] | None = None, doc: dict | None = None, path: str | None = None) -> dict[str, dict]:
    """lakeKey -> {lakeId, lat, lon, state, batch, domain} for every lake of every ENABLED batch. {} when the enable list is empty (no file read)."""
    enabled = enable_list() if enabled is None else list(enabled)
    if not enabled:
        return {}
    if doc is None:
        doc = load(path)
    else:
        validate(doc)
    by_id = {b["id"]: b for b in doc["batches"]}
    out = {}
    for bid in enabled:
        b = by_id.get(bid)
        if b is None:
            raise BatchError(f"{ENV} names unknown batch {bid!r}")
        if b["enabled"] is not True:
            raise BatchError(f"batch {bid!r} is in {ENV} but not approved in the batch file (\"enabled\": false)")
        for l in b["lakes"]:
            out[l["key"]] = {"lakeId": l["lakeId"], "lat": l["lat"], "lon": l["lon"], "state": l.get("state"), "batch": bid, "domain": b["domain"]}
    return out


def clean_keys(value) -> set[str]:
    """The well-formed lake keys in a remembered list (RTDB may return a list as an object). Anything else is ignored: a damaged memory must never stop
    the live lakes' run."""
    vals = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return {k for k in vals if isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9_]+", k)}


def published_lake_keys(registry: dict) -> list[str]:
    """Keys of the lakes whose point states are live, from Wind's published registry node (breakdowns.pointState.lakeKeys)."""
    node = registry
    for part in ("breakdowns", "pointState"):
        node = node.get(part) if isinstance(node, dict) else None
    return sorted(clean_keys(node.get("lakeKeys"))) if isinstance(node, dict) else []


def point_paths(key: str, in_directory: bool = True) -> list[str]:
    """What Wind itself writes for a point lake and nothing else refreshes. Never the profile or validation (not the batch's), nor the shared lakeId.
    Fleet readiness is rewritten every run for directory lakes, so it is removed only for a lake that left the directory."""
    return [f"lakes/{key}/states/{SLOT}", f"lakeFleet/{key}/slots/{SLOT}", f"lakeFleet/{key}/modelVersions/{SLOT}"] + (
        [] if in_directory else [f"lakeFleet/{key}/readiness/{SLOT}"])


def point_bbox(lat: float, lon: float, half: float = POINT_HALF_DEG) -> list[float]:
    """[W, S, E, N] around one point (the ingest's cut-out box convention)."""
    hx = half / max(0.2, math.cos(math.radians(lat)))
    return [round(lon - hx, 5), round(lat - half, 5), round(lon + hx, 5), round(lat + half, 5)]


def ingest_lakes(points: dict[str, dict], cfg: dict) -> dict[str, dict]:
    """The point lakes as ingest cut-outs (the shape of cfg['lakes'] entries), keyed by lake key. Lakes outside the NBM CONUS grid are left out (no
    cells). They are never merged into cfg: the live lakes alone decide what the hourly run fetches."""
    clash = set(points) & set(cfg["lakes"])
    if clash:
        raise BatchError(f"point lake keys collide with configured lakes: {sorted(clash)}")
    return {k: {"name": p["lakeId"], "bbox": point_bbox(p["lat"], p["lon"]), "role": f"point state ({p['batch']})"}
            for k, p in sorted(points.items()) if p["domain"] == DOMAIN_CONUS}


def check_directory(point: dict, dir_lake: dict | None) -> str | None:
    """Why the live directory refuses this point (None = fine): the lake left the directory, or its coordinate moved."""
    if dir_lake is None:
        return "not in the canonical directory"
    if abs(dir_lake["lat"] - point["lat"]) > MAX_MOVE_DEG or abs(dir_lake["lon"] - point["lon"]) > MAX_MOVE_DEG:
        return f"directory coordinate ({dir_lake['lat']}, {dir_lake['lon']}) moved from the batch file's ({point['lat']}, {point['lon']})"
    return None


def mark_point_state(state: dict, point: dict, national: dict | None) -> dict:
    """Additive marking of a point state (the 4 live lakes never carry these keys, so their bytes are unchanged)."""
    prov = state["provenance"]
    prov["readiness"] = READINESS
    flags = prov["qualityFlags"]
    flags.append("pointStateNotLakeBox")
    flags.append("noLocalStationValidation")
    if point["domain"] != DOMAIN_CONUS:
        flags.append("outsideNbmConusGrid")
    if national and national.get("status") == "FLAGGED":
        flags.append(f"fetchQaFlagged:{national.get('reason')}")
    state["spatialBasis"] = SPATIAL_BASIS
    state["pointState"] = {
        "batchId": point["batch"],
        "basis": "no NBM / RTMA-RU value is available at the canonical directory coordinate" if state["kind"] == "unavailable" else
                 "NBM v5.0 forecast and RTMA-RU analysis interpolated to the canonical directory coordinate from a small cut-out around it; "
                 "not a lake-wide box analysis",
        "cutoutHalfWidthDeg": POINT_HALF_DEG,
        "domain": point["domain"],
        "exposure": ("frozen national fetch table (QA " + national["status"] + ")") if (national and state.get("exposure")) else None,
        "observation": "none: no METAR station is configured for this lake",
    }
    return state
