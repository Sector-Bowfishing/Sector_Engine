"""The Publisher's CUSTOMER-lane Water Temp copy, `customer/lakes/{k}/waterTemp` (Sector_Ops #53 spec §5). Wired by customer_lane.py after a verified publication, behind its switch (default off).

Schema sector-customer-water-temp-v1: {schema, lakeId, status, valueF, kind, observedAt, freshUntil, runner, publishId}.
Source: the Water Temp Brain's published per-lake state (`lakes/{k}/states/waterTemp`) and its `staleAfterHours` (the registry write
in the same write set). Gates, all fail closed:

  0. switch      PUBLISHER_CUSTOMER_WATER_TEMP=1 (default off; a stored copy is withdrawn with UNKNOWN once)
  1. readiness   the Water Temp Brain's status is BETA or higher
  2. publication the lake's state exists and its stored lakeId matches
  3. fresh       stale and evidenceStale are both False
  4. observed    kind `measured` AND observationType `OBSERVED`, with a lake-sensor source (usgsLakeSensor / cwmsLakeSensor) in its
                 provenance and a source observation time (lastObservationAt). Anything else (modeled, estimate, proxy, satellite,
                 unavailable) gets no copy: NOT_OBSERVED
  5. value       currentTempF is a finite number and `unit` is exactly "degF" (a missing or other unit is refused, never converted)
  6. not expired lastObservationAt is not more than 10 minutes in the future, and observedAt + staleAfterHours (the Brain's own rule) is not before now; that sum is the copy's freshUntil

Observed only (owner direction, Michael, 2026-11-29): customer copies carry real values only. A lake with no fresh observed value
shows nothing and is never filled. The modeled "Estimate" copy of owner P4 (Sector_Ops #51, 2026-11-15) is no longer written; a stored
ESTIMATE copy is withdrawn with UNKNOWN by the plan_lakes rule like any other copy that stops passing. The schema is unchanged; the
writer only emits AVAILABLE or UNKNOWN.
"""
from __future__ import annotations

import datetime as dt

from ..keys import lake_key
from . import customer_copies as CC

SCHEMA = "sector-customer-water-temp-v1"
COPY = "waterTemp"
SLOT = "waterTemp"
BRAIN_KEY = "brains/water-temp"
UNIT = "degF"
#: Provenance source types that are a real in-lake reading (the Engine's WaterTemperatureState.SourceKind sensor cases).
OBSERVED_SOURCE_TYPES = frozenset({"usgsLakeSensor", "cwmsLakeSensor"})
NOT_OBSERVED = "NOT_OBSERVED"


def copy_path(lake_id: str) -> str:
    return f"customer/lakes/{lake_key(lake_id)}/waterTemp"


def stale_after_hours(updates: dict):
    """The Brain's published staleAfterHours, from its registry write (whole node or the child); None when absent."""
    return CC.stale_after_hours(updates, BRAIN_KEY)


def _observed_source(state) -> bool:
    """True when the state's provenance names a lake sensor/gauge source (never a model, proxy or satellite source)."""
    prov = state.get("provenance")
    sources = prov.get("sources") if isinstance(prov, dict) else None
    return isinstance(sources, list) and any(isinstance(s, dict) and s.get("sourceType") in OBSERVED_SOURCE_TYPES for s in sources)


def copy_for(state, lake_id: str, *, readiness: str | None, stale_hours, runner: str, publish_id: str, now: dt.datetime) -> tuple[dict | None, str]:
    if not lake_id:
        return None, "NO_PUBLICATION"
    if not CC.ready(readiness):
        return None, "WATER_TEMP_NOT_BETA"
    if not isinstance(state, dict) or state.get("lakeId") != lake_id:
        return None, "NO_PUBLICATION"
    if state.get("stale") is not False or state.get("evidenceStale") is not False:
        return None, "STALE"
    if state.get("kind") != "measured" or state.get("observationType") != "OBSERVED" or not _observed_source(state):
        return None, NOT_OBSERVED
    observed = CC.utc(state.get("lastObservationAt"))
    if observed is None:
        return None, "NO_OBSERVATION_TIME"
    if CC.future(observed, now):
        return None, "STALE"
    value = CC._num(state.get("currentTempF"))
    if value is None or state.get("unit") != UNIT:
        return None, "NO_VALUE"
    if CC._num(stale_hours) is None or stale_hours <= 0:
        return None, "STALE"
    until = observed + dt.timedelta(hours=stale_hours)
    if now > until:
        return None, "STALE"
    return {"schema": SCHEMA, "lakeId": lake_id, "status": "AVAILABLE", "valueF": value, "kind": "measured", "observedAt": CC._iso(observed),
            "freshUntil": CC._iso(until), "runner": CC.check_runner(runner), "publishId": publish_id}, "AVAILABLE"


def unknown_copy(lake_id: str, *, runner: str, publish_id: str) -> dict:
    return {"schema": SCHEMA, "lakeId": lake_id, "status": "UNKNOWN", "runner": CC.check_runner(runner), "publishId": publish_id}


def plan(updates: dict, previous: dict, *, readiness: str | None, runner: str, publish_id: str, now: dt.datetime, env,
         stored_stale_hours=None) -> tuple[dict, dict]:
    states = CC.states_at(updates, SLOT)
    if not CC.enabled(COPY, env):
        return CC.withdraw(previous, lambda lid: unknown_copy(lid, runner=runner, publish_id=publish_id))
    hours = stale_after_hours(updates)
    if CC._num(hours) is None:                   # not in this write set (an unchanged registry section is not re-sent): the stored value
        hours = stored_stale_hours
    return CC.plan_lakes(states, previous, path_for=copy_path,
                         copy_for=lambda lid: copy_for(states.get(lid), lid, readiness=readiness, stale_hours=hours, runner=runner,
                                                       publish_id=publish_id, now=now),
                         unknown_for=lambda lid: unknown_copy(lid, runner=runner, publish_id=publish_id))
