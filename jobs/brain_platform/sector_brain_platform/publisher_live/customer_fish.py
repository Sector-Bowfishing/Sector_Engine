"""The Publisher's CUSTOMER-lane Fish copy, `customer/lakes/{k}/fish`: which target fish live in this lake. DRAFT, NOT WIRED.

Schema sector-customer-lake-fish-v1: {schema, lakeId, status, species, reviewedAt, listVersion, runner, publishId}.
Source: Fish's reviewed presence list (schema fish-presence-list-v1), passed in by the caller. The list is private research, so it is never in
this repository and nothing here knows where it is. Gates, all fail closed:

  0. switch      PUBLISHER_CUSTOMER_FISH=1 (default off: nothing computed; a stored copy is withdrawn with UNKNOWN once)
  1. readiness   the Fish Brain (biological-state) is BETA or higher (same rule as the level copy)
  2. list        schema fish-presence-list-v1, owner biological-state, status APPROVED, a version, and a review time that has a zone, is not in
                 the future and is at most MAX_AGE_DAYS old
  3. lake        the lake has a row with at least one TARGET species, each with evidence CONFIRMED: one official survey names
                 it in the lake and a second reader independently read the same (Michael, chat, 2026-12-27)

Only confirmed species are named. A species that is not listed is not known to be there; it is never reported as absent.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

from ..keys import lake_key
from . import customer_copies as CC

SCHEMA = "sector-customer-lake-fish-v1"
COPY = "fish"
SWITCH = "PUBLISHER_CUSTOMER_FISH"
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
    """{lakeId: row}; a lake listed twice is ambiguous and gets no row."""
    out, twice = {}, set()
    rows = doc.get("lakes") if isinstance(doc, dict) else None
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("lakeId"), str) and r["lakeId"]:
            if r["lakeId"] in out:
                twice.add(r["lakeId"])
            out[r["lakeId"]] = r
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
