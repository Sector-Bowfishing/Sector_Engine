"""The Publisher's CUSTOMER-lane Sector Intelligence copy, `customer/lakes/{k}/intelligence`: that this lake was evaluated, on which inputs.
Wired by customer_lane.py after a verified Sector Intelligence publication, behind its switch (default absent: nothing read or written).
Owner approval for the app feed: Sector_Ops #51 comment 8173827447, item 2; wiring requested in comment 8195598974.

Schema sector-customer-intelligence-v1: {schema, lakeId, status, validationStatus, readiness, evaluationStatus, evaluationVersion, brainVersion,
evaluatedAt, oldestInputAt?, inputsFresh, inputsDegraded, inputs{slot: status}, runner, publishId}.
Source: `lakes/{k}/states/intelligence` (contract intelligence-evaluation-v1). Gates, all fail closed:

  0. switch      PUBLISHER_CUSTOMER_INTELLIGENCE=1 (default off: nothing computed; a stored copy is withdrawn with UNKNOWN once)
  1. readiness   the Brain's registry AND the evaluation itself say BETA. Lower is not served; higher does not fit NOT_VALIDATED (new schema version)
  2. evaluation  an EVALUATED_PILOT evaluation of this lake, of the known version, that says NOT_VALIDATED
  3. abstention  the Brain did not abstain, and its counts match its inputs
  4. age         made at most MAX_AGE_HOURS ago and not in the future; its oldest input is from before it, by at most MAX_INPUT_AGE_HOURS

Only Sector Intelligence's own statement is copied. Its `drivers`, `limitingFactors` and `inputs.*` values restate other Brains (a modeled water
temperature, a level at a lake that is not validated, which fish are recorded there), and those have their own copies, rules and refusals.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

from ..keys import lake_key
from . import customer_copies as CC

SCHEMA = "sector-customer-intelligence-v1"
COPY = "intelligence"
SWITCH = "PUBLISHER_CUSTOMER_INTELLIGENCE"
BRAIN_ID = "sector-intelligence"
READINESS, VALIDATION = "BETA", "NOT_VALIDATED"
EVALUATION_STATUS, EVALUATION_VERSION = "EVALUATED_PILOT", "intelligence-eval-v1"
MAX_AGE_HOURS = 24                       # the Brain re-evaluates at least this often even when no input changed (orchestration.plan)
MAX_INPUT_AGE_HOURS = 168                # an older input time can't be real: the Brain uses no input older than about a day
MIN_FRESH_INPUTS = 3                     # below this the Brain abstains (evaluation.MIN_FRESH_INPUTS)
INPUTS = ("lake", "waterTemp", "waterClarity", "wind", "biology")
INPUT_STATUSES = ("PUBLISHED", "DEGRADED", "STALE", "NOT_PUBLISHED")


def copy_path(lake_id: str) -> str:
    return f"customer/lakes/{lake_key(lake_id)}/intelligence"


def enabled(env) -> bool:
    """True only when the passed environment mapping sets the switch to exactly "1"."""
    return isinstance(env, Mapping) and env.get(SWITCH) == "1"


def _dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def input_statuses(state: dict) -> dict | None:
    """{slot: status} for exactly the known inputs, else None (an unknown input or status is never passed on)."""
    inputs = _dict(state.get("inputs"))
    out = {slot: _dict(inputs.get(slot)).get("status") for slot in INPUTS}
    return out if set(inputs) == set(INPUTS) and all(s in INPUT_STATUSES for s in out.values()) else None


def unknown_copy(lake_id: str, *, runner: str, publish_id: str) -> dict:
    return {"schema": SCHEMA, "lakeId": lake_id, "status": "UNKNOWN", "runner": CC.check_runner(runner), "publishId": publish_id}


def copy_for(state, lake_id: str, *, readiness: str | None, runner: str, publish_id: str, now: dt.datetime) -> tuple[dict | None, str]:
    """-> (copy, reason). copy is None when no copy may be written for this lake (reason says which gate)."""
    s = _dict(state)
    prov = _dict(s.get("provenance"))
    if not s or s.get("lakeId") != lake_id:
        return None, "NO_PUBLICATION"
    if s.get("kind") != "evaluated" or s.get("evaluationStatus") != EVALUATION_STATUS:
        return None, "NOT_EVALUATED"
    if readiness != READINESS or prov.get("readiness") != READINESS:
        return None, "INTELLIGENCE_NOT_BETA"
    if s.get("evaluationVersion") != EVALUATION_VERSION or _dict(s.get("validation")).get("status") != VALIDATION:
        return None, "UNKNOWN_CONTRACT"
    flags, statuses, version = prov.get("qualityFlags"), input_statuses(s), prov.get("brainVersion")
    if not isinstance(flags, list) or statuses is None or not (isinstance(version, str) and version):
        return None, "MALFORMED"
    fresh = sum(1 for v in statuses.values() if v == "PUBLISHED")
    if "ABSTAINED" in flags or fresh < MIN_FRESH_INPUTS:
        return None, "ABSTAINED"
    stated = _dict(s.get("synthesis"))
    if (stated.get("inputsFresh"), stated.get("inputsDegraded")) != (fresh, len(statuses) - fresh):
        return None, "MALFORMED"
    at, raw_oldest = CC.utc(s.get("generatedAt")), _dict(s.get("freshness")).get("sourceObservationAt")
    oldest = CC.utc(raw_oldest)
    if at is None or (raw_oldest is not None and oldest is None):
        return None, "MALFORMED"
    if oldest is not None and not dt.timedelta(0) <= at - oldest <= dt.timedelta(hours=MAX_INPUT_AGE_HOURS):
        return None, "MALFORMED"                 # a wrong input time means the evaluation can't be trusted: no copy, not a copy without it
    if CC.future(at, now) or now - at > dt.timedelta(hours=MAX_AGE_HOURS):
        return None, "STALE"
    copy = {"schema": SCHEMA, "lakeId": lake_id, "status": "AVAILABLE", "validationStatus": VALIDATION, "readiness": READINESS,
            "evaluationStatus": EVALUATION_STATUS, "evaluationVersion": EVALUATION_VERSION, "brainVersion": version, "evaluatedAt": CC._iso(at),
            "inputsFresh": fresh, "inputsDegraded": len(statuses) - fresh, "inputs": statuses,
            "runner": CC.check_runner(runner), "publishId": publish_id}
    if oldest is not None:
        copy["oldestInputAt"] = CC._iso(oldest)
    return copy, "AVAILABLE"


def plan(updates: dict, previous: dict, *, readiness: str | None, runner: str, publish_id: str, now: dt.datetime, env) -> tuple[dict, dict]:
    """-> ({copyPath: copy}, {lakeId: reason}) from one Sector Intelligence publication. `previous` = {copyPath: copy} as stored now."""
    def unknown_for(lake_id):
        return unknown_copy(lake_id, runner=runner, publish_id=publish_id)

    if not enabled(env):
        return CC.withdraw(previous, unknown_for)
    states = CC.states_at(updates, COPY)
    return CC.plan_lakes(states, previous, path_for=copy_path, unknown_for=unknown_for, copy_for=lambda lake_id: copy_for(
        states.get(lake_id), lake_id, readiness=readiness, runner=runner, publish_id=publish_id, now=now))
