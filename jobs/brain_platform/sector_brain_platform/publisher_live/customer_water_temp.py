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
  4b. own sensor the reading is the lake's OWN sensor: the lake has a verified entry in customer_water_temp_own_sensors.json, the
                 provenance names exactly ONE lake-sensor source and it has that entry's sourceId, and the Brain did not flag the reading
                 as `measurementFromNearbyGauge`. Anything else (a nearby lake gauge, a river or tailwater site, another lake's sensor, two
                 lake sensors, an unverified or missing entry) gets no copy: NOT_OWN_SENSOR. When the list itself is missing or malformed
                 no lake has an own sensor, and every lake's reason is OWN_SENSOR_LIST_INVALID, whatever gate it would have stopped at (the pass
                 still runs, so stored copies are withdrawn)
  5. value       currentTempF is a finite number and `unit` is exactly "degF" (a missing or other unit is refused, never converted)
  6. not expired lastObservationAt is not more than 10 minutes in the future, and observedAt + staleAfterHours (the Brain's own rule) is not before now; that sum is the copy's freshUntil
  7. same reading the own-sensor source's lastObservationAt is the state's lastObservationAt, so the value is that sensor's reading:
                 otherwise NOT_OWN_SENSOR

Own sensor only (owner approval, Michael, 2026-12-15, Sector_Ops #51 comment 7750480813): "observed" means the lake's own sensor. A
nearby lake gauge, or any river or tailwater reading, does not count as observed, so that lake stays model-only (no customer copy). The
own-sensor list holds every directory-configured sensor: a lake passes 4b only once its site is checked and a reviewed PR sets
verified=true. The switch (gate 0) is off by default. Readiness (gate 1) is the registry `status`, which the Brain writes as BETA.

Observed only (owner direction, Michael, 2026-11-29): customer copies carry real values only. A lake with no fresh observed value
shows nothing and is never filled. The modeled "Estimate" copy of owner P4 (Sector_Ops #51, 2026-11-15) is no longer written; a stored
ESTIMATE copy is withdrawn with UNKNOWN by the plan_lakes rule like any other copy that stops passing. The schema is unchanged; the
writer only emits AVAILABLE or UNKNOWN.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re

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
NOT_OWN_SENSOR = "NOT_OWN_SENSOR"
OWN_SENSOR_LIST_INVALID = "OWN_SENSOR_LIST_INVALID"
#: The Brain's flag for a reading taken from a nearby USGS lake gauge rather than the lake's configured sensor.
NEARBY_FLAG = "measurementFromNearbyGauge"
#: The only siteCheck verdict that counts as a checked site (customer_water_temp_own_sensors.json, howToVerify).
SITE_CHECKED = re.compile(r"\s*IN_LAKE[ :]\s*\S")
OWN_SENSORS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "customer_water_temp_own_sensors.json")


class OwnSensorListError(ValueError):
    """The own-sensor list is missing, unreadable or malformed: no lake may be treated as having an own sensor."""


def _site_checked(entry: dict) -> bool:
    """True when siteCheck starts with IN_LAKE (then a space or colon) and says why. Anything else (missing, blank, PENDING, REJECTED, TODO, or a bare
    IN_LAKE with no evidence) is not a site check."""
    check = entry.get("siteCheck")
    return isinstance(check, str) and SITE_CHECKED.match(check) is not None


def own_sensors(path: str = OWN_SENSORS_FILE) -> dict:
    """{lakeId: sourceId} for the VERIFIED own sensors only. An unverified or rejected entry, or one marked verified without a recorded
    site check, is not a lake's own sensor. Raises OwnSensorListError when the file is missing or malformed, or lists a lake twice."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise OwnSensorListError(f"own-sensor list unreadable: {e}") from e
    entries = doc.get("sensors") if isinstance(doc, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) and isinstance(e.get("lakeId"), str) and e["lakeId"] for e in entries):
        raise OwnSensorListError("own-sensor list malformed: `sensors` must be a list of entries, each with a lakeId")
    ids = [e["lakeId"] for e in entries]
    if len(set(ids)) != len(ids):
        raise OwnSensorListError(f"own-sensor list names a lake twice: {sorted({i for i in ids if ids.count(i) > 1})}")
    return {e["lakeId"]: e["sourceId"] for e in entries
            if e.get("verified") is True and _site_checked(e) and isinstance(e.get("sourceId"), str) and e["sourceId"]}


def _lake_sensor_sources(state) -> list:
    """The provenance's lake-sensor sources (never a model, proxy or satellite source)."""
    prov = state.get("provenance")
    sources = prov.get("sources") if isinstance(prov, dict) else None
    return [s for s in sources if isinstance(s, dict) and s.get("sourceType") in OBSERVED_SOURCE_TYPES] if isinstance(sources, list) else []


def _own_sensor_source(state, lake_id: str, own: dict) -> dict | None:
    """The state's one lake-sensor source when it is this lake's verified own sensor (see gate 4b), else None. Two lake-sensor sources are
    refused: nothing in the state says which of them the value came from."""
    sid = own.get(lake_id)
    sources = _lake_sensor_sources(state)
    if not sid or len(sources) != 1 or sources[0].get("sourceId") != sid:
        return None
    flags = state["provenance"].get("qualityFlags")
    if flags is not None and (not isinstance(flags, list) or NEARBY_FLAG in flags):
        return None
    return sources[0]


def copy_path(lake_id: str) -> str:
    return f"customer/lakes/{lake_key(lake_id)}/waterTemp"


def stale_after_hours(updates: dict):
    """The Brain's published staleAfterHours, from its registry write (whole node or the child); None when absent."""
    return CC.stale_after_hours(updates, BRAIN_KEY)


def copy_for(state, lake_id: str, *, readiness: str | None, stale_hours, runner: str, publish_id: str, now: dt.datetime,
             own: dict | None = None) -> tuple[dict | None, str]:
    if not lake_id:
        return None, "NO_PUBLICATION"
    if not CC.ready(readiness):
        return None, "WATER_TEMP_NOT_BETA"
    if not isinstance(state, dict) or state.get("lakeId") != lake_id:
        return None, "NO_PUBLICATION"
    if state.get("stale") is not False or state.get("evidenceStale") is not False:
        return None, "STALE"
    if state.get("kind") != "measured" or state.get("observationType") != "OBSERVED" or not _lake_sensor_sources(state):
        return None, NOT_OBSERVED
    source = _own_sensor_source(state, lake_id, own_sensors() if own is None else own)
    if source is None:
        return None, NOT_OWN_SENSOR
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
    if CC.utc(source.get("lastObservationAt")) != observed:      # the value is not (provably) this sensor's reading
        return None, NOT_OWN_SENSOR
    return {"schema": SCHEMA, "lakeId": lake_id, "status": "AVAILABLE", "valueF": value, "kind": "measured", "observedAt": CC._iso(observed),
            "freshUntil": CC._iso(until), "runner": CC.check_runner(runner), "publishId": publish_id}, "AVAILABLE"


def unknown_copy(lake_id: str, *, runner: str, publish_id: str) -> dict:
    return {"schema": SCHEMA, "lakeId": lake_id, "status": "UNKNOWN", "runner": CC.check_runner(runner), "publishId": publish_id}


def plan(updates: dict, previous: dict, *, readiness: str | None, runner: str, publish_id: str, now: dt.datetime, env,
         stored_stale_hours=None, own: dict | None = None) -> tuple[dict, dict]:
    states = CC.states_at(updates, SLOT)
    if not CC.enabled(COPY, env):
        return CC.withdraw(previous, lambda lid: unknown_copy(lid, runner=runner, publish_id=publish_id))
    hours = stale_after_hours(updates)
    if CC._num(hours) is None:                   # not in this write set (an unchanged registry section is not re-sent): the stored value
        hours = stored_stale_hours
    list_error = False
    if own is None:
        try:
            own = own_sensors()
        except OwnSensorListError:               # never stop the pass: that would leave stored copies up. No lake has an own sensor.
            own, list_error = {}, True
    writes, reasons = CC.plan_lakes(states, previous, path_for=copy_path,
                                    copy_for=lambda lid: copy_for(states.get(lid), lid, readiness=readiness, stale_hours=hours, runner=runner,
                                                                  publish_id=publish_id, now=now, own=own),
                                    unknown_for=lambda lid: unknown_copy(lid, runner=runner, publish_id=publish_id))
    if list_error:                               # a fault of the whole pass: shown on every lake, so an earlier gate (a stale reading) can't hide it
        reasons = {lid: OWN_SENSOR_LIST_INVALID for lid in reasons}
    return writes, reasons
