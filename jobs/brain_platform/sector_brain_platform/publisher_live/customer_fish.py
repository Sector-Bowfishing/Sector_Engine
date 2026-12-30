"""The Publisher's CUSTOMER-lane Fish copy, `customer/lakes/{k}/fish`: which target fish live in this lake.
Wired into the Publisher job as its own step (publish_job.py step 7), switch absent = nothing read or written.

Schema sector-customer-lake-fish-v1: {schema, lakeId, status, species, reviewedAt, listVersion, runner, publishId}.
Source: Fish's reviewed presence list (schema fish-presence-list-v1), passed in by the caller. The list is private research, so it is never in
this repository; the job reads it from the private object named by PUBLISHER_CUSTOMER_FISH_LIST. The combined Fish package is never published
centrally (cutover_order.json), so this copy cannot follow a Fish publication like the customer_lane.py copies. Gates, all fail closed:

  0. switch      PUBLISHER_CUSTOMER_FISH=1 (default off: nothing computed; a stored copy is withdrawn with UNKNOWN once)
  1. readiness   the Fish Brain (biological-state) is BETA or higher (same rule as the level copy)
  2. list        schema fish-presence-list-v1, owner biological-state, status APPROVED, a version, and a review time that has a zone, is not in
                 the future and is at most MAX_AGE_DAYS old
  3. lake        the lake has a row with at least one TARGET species, each with evidence CONFIRMED (what counts: CUSTOMER_BRAIN_OUTPUT_PATH_V1.md section 8)

Only confirmed species are named. A species that is not listed is not known to be there; it is never reported as absent.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping

from ..keys import key_collisions, lake_key
from . import customer_copies as CC

SCHEMA = "sector-customer-lake-fish-v1"
COPY = "fish"
SWITCH = "PUBLISHER_CUSTOMER_FISH"
LIST_ENV = "PUBLISHER_CUSTOMER_FISH_LIST"   # gs://<private bucket>/<object>; the owner chooses it. Needed only with the switch on
SOURCE_SCHEMA, OWNER = "fish-presence-list-v1", "biological-state"
MAX_AGE_DAYS = 730                       # fish populations change over years; a list nobody has reviewed for two years is not served
#: the only species the tile may name, in the order it names them
SPECIES = ("common_carp", "grass_carp", "silver_carp", "bigmouth_buffalo", "smallmouth_buffalo", "longnose_gar", "spotted_gar", "bowfin")


def copy_path(lake_id: str) -> str:
    return f"customer/lakes/{lake_key(lake_id)}/fish"


def enabled(env) -> bool:
    """True only when the passed environment mapping sets the switch to exactly "1"."""
    return isinstance(env, Mapping) and env.get(SWITCH) == "1"


def list_reviewed_at(doc, now: dt.datetime) -> tuple[dt.datetime | None, str]:
    """(review time, '') of a list that may be served, else (None, why)."""
    if not isinstance(doc, dict) or doc.get("schema") != SOURCE_SCHEMA or doc.get("owner") != OWNER:
        return None, "NO_LIST"
    if doc.get("status") != "APPROVED":
        return None, "LIST_NOT_APPROVED"
    at = CC.utc(doc.get("reviewedAt"))
    if at is None or CC.future(at, now) or not (isinstance(doc.get("version"), str) and doc["version"]):
        return None, "NO_LIST"
    return (None, "STALE") if now - at > dt.timedelta(days=MAX_AGE_DAYS) else (at, "")


def _rows(doc) -> dict:
    """{lakeId: row}; a lake listed twice, or two lakes that share one database key, are ambiguous and get no row."""
    out, twice = {}, set()
    rows = doc.get("lakes") if isinstance(doc, dict) else None
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("lakeId"), str) and r["lakeId"]:
            if r["lakeId"] in out:
                twice.add(r["lakeId"])
            out[r["lakeId"]] = r
    twice.update(lid for ids in key_collisions(out).values() for lid in ids)
    return {k: v for k, v in out.items() if k not in twice}


def confirmed_species(row) -> list[str]:
    """TARGET species with exactly one entry, and that entry CONFIRMED (a species listed twice is ambiguous and is not named)."""
    sp = row.get("species") if isinstance(row, dict) else None
    entries = [s for s in sp if isinstance(s, dict)] if isinstance(sp, list) else []
    return [k for k in SPECIES if [s.get("evidence") for s in entries if s.get("speciesId") == k] == ["CONFIRMED"]]


def unknown_copy(lake_id: str, *, runner: str, publish_id: str) -> dict:
    return {"schema": SCHEMA, "lakeId": lake_id, "status": "UNKNOWN", "runner": CC.check_runner(runner), "publishId": publish_id}


def plan(doc, previous: dict, *, readiness: str | None, runner: str, publish_id: str, now: dt.datetime, env) -> tuple[dict, dict]:
    """-> ({copyPath: copy}, {lakeId: reason}). `previous` = {copyPath: copy} as stored now."""
    def unknown_for(lake_id):
        return unknown_copy(lake_id, runner=runner, publish_id=publish_id)

    if not enabled(env):
        return CC.withdraw(previous, unknown_for)
    rows = _rows(doc)
    at, why = list_reviewed_at(doc, now)

    def copy_for(lake_id):
        if not CC.ready(readiness):
            return None, "FISH_NOT_BETA"
        if at is None:
            return None, why
        species = confirmed_species(rows.get(lake_id))
        if not species:
            return None, "NO_CONFIRMED_SPECIES"
        return {"schema": SCHEMA, "lakeId": lake_id, "status": "AVAILABLE", "species": species, "reviewedAt": CC._iso(at),
                "listVersion": doc["version"], "runner": CC.check_runner(runner), "publishId": publish_id}, "AVAILABLE"

    return CC.plan_lakes(rows, previous, path_for=copy_path, copy_for=copy_for, unknown_for=unknown_for)


_KEY = re.compile(r"^customer/lakes/[^/.#$\[\]]+/fish$")
_LIST = re.compile(r"^gs://([a-z0-9][a-z0-9._-]+)/([A-Za-z0-9._/-]+)$")          # the same pattern as deploy-job.sh


def configured(env) -> bool:
    """True when the switch is present with any value. Absent = this step does nothing at all."""
    return isinstance(env, Mapping) and SWITCH in env


def list_location(env) -> tuple[str, str]:
    """(bucket, object) of the private list. Unset or malformed raises (without the value): it is never read as "no list"."""
    m = _LIST.fullmatch(env.get(LIST_ENV) or "")
    if not m:
        raise ValueError(f"{LIST_ENV} must be gs://<bucket>/<object>")
    return m.group(1), m.group(2)


def assert_keys(writes: dict) -> None:
    bad = sorted(k for k in writes if not _KEY.match(str(k)))
    if bad:
        raise PermissionError(f"fish copy write refused on {len(bad)} key(s) outside customer/lakes/{{k}}/fish")


def _content(copy) -> dict | None:
    return {k: v for k, v in copy.items() if k not in ("runner", "publishId")} if isinstance(copy, dict) else None


def write_pass(*, load_list, rtdb, env, runner: str, publish_id: str, now: dt.datetime, brain_enabled: bool = True) -> dict | None:
    """One bounded pass. None when the switch is absent (nothing read, nothing written). `load_list()` returns the parsed list; it is
    called only with the switch on and Fish at BETA or higher. A list that is missing or can't be read raises, so that never withdraws a copy. A copy whose content is unchanged is
    not rewritten. While the Fish Brain is disabled nothing new is computed, but switching off still withdraws. The report has counts only."""
    if not configured(env):
        return None
    on = enabled(env)
    out = {"schema": "sector-customer-fish-pass-v1", "copy": COPY, "switchedOn": on}
    if on and not brain_enabled:
        return {**out, "status": "HELD", "reason": "Brain disabled in the execution control", "written": 0}
    readiness = rtdb.get(f"brains/{OWNER}/status") if on else None
    readiness = readiness if isinstance(readiness, str) else None
    doc = load_list() if on and CC.ready(readiness) else None
    stored = rtdb.get("customer/lakes")
    previous = {f"customer/lakes/{k}/{COPY}": n[COPY] for k, n in (stored.items() if isinstance(stored, dict) else [])
                if isinstance(n, dict) and isinstance(n.get(COPY), dict)}
    writes, why = plan(doc, previous, readiness=readiness, runner=runner, publish_id=publish_id, now=now, env=env)
    writes = {k: v for k, v in writes.items() if _content(previous.get(k)) != _content(v)}
    assert_keys(writes)
    if writes:
        rtdb.update(writes)
    reasons = {r: list(why.values()).count(r) for r in sorted(set(why.values()))}
    return {**out, "status": "DONE", "readiness": readiness, "listRead": doc is not None, "written": len(writes), "reasons": reasons}
