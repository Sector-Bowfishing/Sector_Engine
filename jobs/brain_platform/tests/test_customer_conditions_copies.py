"""The Publisher's conditions-consolidation CUSTOMER-lane copies (Sector_Ops #53 spec §5): clarity, waterTemp, generationBinding, wind outlookModel.
Pure planners; nothing writes. Each sits behind its own env switch, default off, and mirrors the level copy's gates and UNKNOWN overwrite."""
import copy
import datetime as dt
import json
import os
import re

import pytest

from sector_brain_platform.publisher_live import customer_copies as CC
from sector_brain_platform.publisher_live import customer_clarity as CL
from sector_brain_platform.publisher_live import customer_generation_binding as GB
from sector_brain_platform.publisher_live import customer_water_temp as WT
from sector_brain_platform.publisher_live import customer_wind_outlook_model as WM

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CLARITY_BASELINE = json.load(open(os.path.join(ROOT, "brains", "water-clarity", "tests", "golden", "clarity_science_baseline.json")))
CLARITY_GOLDEN = CLARITY_BASELINE["scenarios"]
CLARITY_STALE_H = CLARITY_BASELINE["registry"]["staleAfterHours"]                         # 26
WT_GOLDEN = json.load(open(os.path.join(ROOT, "brains", "water-temperature", "tests", "golden", "water_temp_run_updates.json")))
SWIFT = os.path.join(ROOT, "Sources", "SectorEngine", "API")
ON = {v: "1" for v in CC.SWITCHES.values()}
RUN = dict(runner="pulse", publish_id="7def2674")


def swift_copy_fields(fname):
    s = open(os.path.join(SWIFT, fname)).read()
    block = s[s.index("struct CustomerCopy"):]
    block = block[:block.index("}")]
    return set(re.findall(r"let (\w+):", block))


def test_every_switch_is_the_spec_name_and_defaults_off():
    assert CC.SWITCHES == {"clarity": "PUBLISHER_CUSTOMER_CLARITY", "waterTemp": "PUBLISHER_CUSTOMER_WATER_TEMP",
                           "generationBinding": "PUBLISHER_CUSTOMER_GENERATION_BINDING", "windOutlookModel": "PUBLISHER_CUSTOMER_WIND_MODEL"}
    for name, var in CC.SWITCHES.items():
        assert not CC.enabled(name, None) and not CC.enabled(name, {}) and not CC.enabled(name, {var: "true"}) and not CC.enabled(name, {var: "0"}) and CC.enabled(name, {var: "1"})


@pytest.mark.parametrize("env", [None, {}, {"PUBLISHER_CUSTOMER_CLARITY": "0", "PUBLISHER_CUSTOMER_WIND_MODEL": "on"}])
def test_switch_off_computes_nothing_new(env):
    assert CL.plan(clarity_updates("gaugeFalling"), {}, readiness="BETA", now=CL_NOW, env=env, **RUN) == ({}, {})
    assert WT.plan(WT_GOLDEN, {}, readiness="BETA", now=WT_NOW, env=env, **RUN) == ({}, {})
    assert GB.plan(bound_contract(), {}, readiness="BETA", env=env) == ({}, {})
    assert WM.plan(wind_updates(), None, readiness="BETA", now=WIND_NOW, env=env) == ({}, "NOT_ENABLED")
    assert WM.plan(wind_updates(), {}, readiness="BETA", now=WIND_NOW, env=env) == ({}, "NOT_ENABLED")


def test_switch_off_withdraws_every_live_copy_once_with_unknown():
    off = {}
    cl = cl_plan(clarity_updates("gaugeFalling", "guntersvilleRain"))[0]
    w, why = CL.plan(clarity_updates("gaugeFalling"), cl, readiness="BETA", now=CL_NOW, env=off, **RUN)
    assert {p: c["status"] for p, c in w.items()} == {p: "UNKNOWN" for p in cl} and set(why.values()) == {"NOT_ENABLED"}
    assert CL.plan({}, {**cl, **w}, readiness="BETA", now=CL_NOW, env=off, **RUN)[0] == {}           # already UNKNOWN: not rewritten
    wt = wt_plan()[0]
    assert {p: c["status"] for p, c in WT.plan(WT_GOLDEN, wt, readiness="BETA", now=WT_NOW, env=off, **RUN)[0].items()} == {p: "UNKNOWN" for p in wt}
    gb = gb_plan()[0]
    w, why = GB.plan(bound_contract(), gb, readiness="BETA", env=off)
    assert {p: c["status"] for p, c in w.items()} == {p: "UNKNOWN" for p in gb} and why == {"Guntersville|AL": "NOT_ENABLED"}
    wm = wm_plan(wind_updates())[0][WM.PATH]
    assert WM.plan(wind_updates(), wm, readiness="BETA", now=WIND_NOW, env=off) == ({WM.PATH: WM.unknown_copy()}, "NOT_ENABLED")
    assert WM.plan(wind_updates(), WM.unknown_copy(), readiness="BETA", now=WIND_NOW, env=off) == ({}, "NOT_ENABLED")


def test_each_switch_turns_on_only_its_own_copy():
    only_wind = {"PUBLISHER_CUSTOMER_WIND_MODEL": "1"}
    assert CL.plan(clarity_updates("gaugeFalling"), {}, readiness="BETA", now=CL_NOW, env=only_wind, **RUN)[0] == {}
    assert WM.plan(wind_updates(), None, readiness="BETA", now=WIND_NOW, env=only_wind)[1] == "AVAILABLE"


def test_an_unknown_runner_is_refused():
    with pytest.raises(ValueError):
        CL.unknown_copy("x", runner="laptop", publish_id="p")


# ---------- clarity ----------
CL_NOW = dt.datetime(2026, 10, 12, 12, 0, tzinfo=dt.timezone.utc)


def clarity_updates(*names):
    u = {"brains/water-clarity/staleAfterHours": CLARITY_STALE_H}
    for n in names:
        for k, v in CLARITY_GOLDEN[n]["lakeWrites"].items():
            u[k.lstrip("/")] = copy.deepcopy(v)
    return u


def cl_plan(u, previous=None, readiness="BETA", now=CL_NOW):
    return CL.plan(u, previous or {}, readiness=readiness, now=now, env=ON, **RUN)


def test_clarity_observed_is_available_with_its_range_and_modeled_gets_no_copy():
    """Observed only (owner rule, applied to Clarity 2026-12-08): the rain-decay modeled state (Guntersville) gets no copy and never an ESTIMATE."""
    writes, why = cl_plan(clarity_updates("gaugeFalling", "guntersvilleRain"))
    a = writes[CL.copy_path("Gauge A|AL")]
    assert CL.copy_path("Guntersville|AL") == "customer/lakes/Guntersville_AL/clarity"
    assert a == {"schema": "sector-customer-clarity-v1", "lakeId": "Gauge A|AL", "status": "AVAILABLE", "centralFt": 3.21, "lowFt": 1.33, "highFt": 4.45,
                 "confidence": "medium", "observedAt": "2026-10-12T06:12:03Z", "freshUntil": "2026-10-13T08:12:03Z", "runner": "pulse", "publishId": "7def2674"}
    assert CL.copy_path("Guntersville|AL") not in writes                              # never filled with the model value
    assert why == {"Gauge A|AL": "AVAILABLE", "Guntersville|AL": "NOT_OBSERVED"}
    assert not any(c.get("status") == "ESTIMATE" for c in writes.values())


def test_a_stored_clarity_estimate_copy_is_withdrawn_once_with_unknown():
    """A modeled ESTIMATE copy written before 2026-12-08 is withdrawn with UNKNOWN once, then left alone."""
    before = {CL.copy_path("Guntersville|AL"): {"schema": "sector-customer-clarity-v1", "lakeId": "Guntersville|AL", "status": "ESTIMATE", "centralFt": 2.52,
                                                 "confidence": "low", "observedAt": "2026-10-12T06:12:03Z", "freshUntil": "2026-10-13T08:12:03Z",
                                                 "runner": "pulse", "publishId": "old"}}
    writes, why = CL.plan(clarity_updates("gaugeFalling", "guntersvilleRain"), before, readiness="BETA", now=CL_NOW, env={"PUBLISHER_CUSTOMER_CLARITY": "1"}, **RUN)
    assert writes[CL.copy_path("Guntersville|AL")]["status"] == "UNKNOWN"
    assert why["Guntersville|AL"] == "NOT_OBSERVED"
    again, _ = CL.plan(clarity_updates("gaugeFalling", "guntersvilleRain"), {**before, **writes}, readiness="BETA", now=CL_NOW, env={"PUBLISHER_CUSTOMER_CLARITY": "1"}, **RUN)
    assert CL.copy_path("Guntersville|AL") not in again                               # once: already UNKNOWN


def test_an_old_evaluation_republished_by_a_new_run_is_stale():
    """freshUntil is run time + staleAfterHours; a new run restating a 4-day-old evaluation must not look fresh."""
    u = clarity_updates("gaugeFalling")
    st = u["lakes/Gauge_A_AL/states/waterClarity"]
    st["evaluationTime"] = "2026-10-08T12:00:00Z"                                          # 4 days before CL_NOW
    st["freshness"].update(generatedAt="2026-10-12T11:30:00Z", freshUntil="2026-10-13T13:30:00Z")
    before = {CL.copy_path("Gauge A|AL"): {"schema": CL.SCHEMA, "lakeId": "Gauge A|AL", "status": "AVAILABLE"}}
    writes, why = cl_plan(u, previous=before)
    assert why["Gauge A|AL"] == "STALE" and writes[CL.copy_path("Gauge A|AL")]["status"] == "UNKNOWN"
    no_rule = clarity_updates("gaugeFalling"); del no_rule["brains/water-clarity/staleAfterHours"]
    assert cl_plan(no_rule) == ({}, {"Gauge A|AL": "STALE"})                                   # without the Brain's rule: fail closed


def test_future_source_times_are_refused_beyond_ten_minutes():
    u = clarity_updates("gaugeFalling")
    u["lakes/Gauge_A_AL/states/waterClarity"]["evaluationTime"] = "2026-10-12T12:10:01Z"
    assert cl_plan(u)[1]["Gauge A|AL"] == "STALE"
    u["lakes/Gauge_A_AL/states/waterClarity"]["evaluationTime"] = "2026-10-12T12:10:00Z"   # exactly 10 min: allowed
    assert cl_plan(u)[1]["Gauge A|AL"] == "AVAILABLE"
    w = copy.deepcopy(WT_GOLDEN)
    w["lakes/Guntersville_AL/states/waterTemp"]["lastObservationAt"] = "2026-07-15T03:10:01Z"
    assert wt_plan(w)[1]["Guntersville|AL"] == "STALE"
    assert wm_plan(wind_updates(decidedAt="2026-11-10T12:10:01Z")) == ({}, "STALE")
    assert wm_plan(wind_updates(decidedAt="2026-11-10T12:10:00Z"))[1] == "AVAILABLE"


def test_empty_lake_id_returns_early():
    assert CL.copy_for({"lakeId": ""}, "", readiness="BETA", stale_hours=26, now=CL_NOW, **RUN) == (None, "NO_PUBLICATION")
    assert WT.copy_for({"lakeId": ""}, "", readiness="BETA", stale_hours=6, now=WT_NOW, **RUN) == (None, "NO_PUBLICATION")
    assert GB.copy_for({"lakeId": ""}, "", readiness="BETA", updated=None) == (None, "NO_PUBLICATION")


def test_clarity_observed_at_is_the_evaluation_time_never_the_run_time():
    c = cl_plan(clarity_updates("gaugeFalling"))[0][CL.copy_path("Gauge A|AL")]
    st = clarity_updates("gaugeFalling")["lakes/Gauge_A_AL/states/waterClarity"]
    assert c["observedAt"] == st["evaluationTime"] != st["generatedAt"]


@pytest.mark.parametrize("scenario,reason", [("noRain", "NOT_OBSERVED"), ("malformed", "STALE"), ("partial", "STALE")])
def test_clarity_fallback_unavailable_and_timeless_states_get_no_copy(scenario, reason):
    writes, why = cl_plan(clarity_updates(scenario))
    assert writes == {} and list(why.values()) == [reason]


@pytest.mark.parametrize("change,reason", [
    ({"freshness": {"stale": True, "freshUntil": "2026-10-13T08:30:00Z"}}, "STALE"),
    ({"freshness": {"stale": False, "evidenceStale": True, "freshUntil": "2026-10-13T08:30:00Z"}}, "STALE"),
    ({"freshness": {"stale": False, "freshUntil": "2026-10-12T11:59:00Z"}}, "STALE"),
    ({"freshness": {"stale": False, "freshUntil": "2026-10-13T08:30:00"}}, "STALE"),       # zoneless: never guessed
    ({"clarityFt": None}, "NO_VALUE"),
    ({"clarityFt": float("nan")}, "NO_VALUE"),
    ({"kind": "modeled"}, "NOT_OBSERVED"),                                                   # observed basis labelled modeled: not observed
])
def test_clarity_each_failing_gate_writes_no_copy(change, reason):
    u = clarity_updates("gaugeFalling")
    u["lakes/Gauge_A_AL/states/waterClarity"].update(change)
    writes, why = cl_plan(u)
    assert writes == {} and why["Gauge A|AL"] == reason


@pytest.mark.parametrize("readiness", ["CALIBRATION", "PROFILED", None, "beta"])
def test_clarity_below_beta_writes_no_copy(readiness):
    writes, why = cl_plan(clarity_updates("gaugeFalling"), readiness=readiness)
    assert writes == {} and set(why.values()) == {"CLARITY_NOT_BETA"}


def test_a_state_whose_stored_lake_id_differs_never_writes_the_other_lakes_copy():
    """Lake keys are lossy: a state under Gauge_A_AL whose stored lakeId is another lake is that lake's state, never Gauge A|AL's."""
    before = cl_plan(clarity_updates("gaugeFalling"))[0]
    u = clarity_updates("gaugeFalling")
    u["lakes/Gauge_A_AL/states/waterClarity"]["lakeId"] = "Gauge A AL"                     # same key, different lake
    writes, why = cl_plan(u, previous=before)
    assert writes[CL.copy_path("Gauge A|AL")]["status"] == "UNKNOWN" and why["Gauge A|AL"] == "NO_PUBLICATION"
    assert CL.copy_for(u["lakes/Gauge_A_AL/states/waterClarity"], "Gauge A|AL", readiness="BETA", stale_hours=26, now=CL_NOW, **RUN) == (None, "NO_PUBLICATION")
    w = copy.deepcopy(WT_GOLDEN)
    w["lakes/Guntersville_AL/states/waterTemp"]["lakeId"] = "Guntersville AL"
    assert WT.copy_for(w["lakes/Guntersville_AL/states/waterTemp"], "Guntersville|AL", readiness="BETA", stale_hours=6, now=WT_NOW, **RUN) == (None, "NO_PUBLICATION")


def test_clarity_that_stops_passing_gets_unknown_once():
    before = cl_plan(clarity_updates("gaugeFalling"))[0]
    writes, _ = cl_plan(clarity_updates("gaugeFalling"), previous=before, readiness="CALIBRATION")
    assert writes == {CL.copy_path("Gauge A|AL"): {"schema": CL.SCHEMA, "lakeId": "Gauge A|AL", "status": "UNKNOWN", "runner": "pulse", "publishId": "7def2674"}}
    assert cl_plan(clarity_updates("gaugeFalling"), previous={**before, **writes}, readiness="CALIBRATION")[0] == {}
    gone, why = cl_plan({}, previous=before)                                              # the lake left the write set entirely
    assert gone[CL.copy_path("Gauge A|AL")]["status"] == "UNKNOWN" and why["Gauge A|AL"] == "NO_PUBLICATION"


# ---------- water temp ----------
WT_NOW = dt.datetime(2026, 7, 15, 3, 0, tzinfo=dt.timezone.utc)


#: The fixture's Guntersville sensor, as a verified own sensor (the real list does not include Guntersville).
OWN = {"Guntersville|AL": "USGS:03573500"}


def wt_plan(u=WT_GOLDEN, previous=None, readiness="BETA", now=WT_NOW, own=OWN):
    return WT.plan(u, previous or {}, readiness=readiness, now=now, env=ON, own=own, **RUN)


def test_water_temp_measured_is_available_with_the_brains_own_freshness():
    writes, why = wt_plan()
    assert WT.stale_after_hours(WT_GOLDEN) == 6
    assert writes == {WT.copy_path("Guntersville|AL"): {"schema": "sector-customer-water-temp-v1", "lakeId": "Guntersville|AL", "status": "AVAILABLE",
                      "valueF": 80.6, "kind": "measured", "observedAt": "2026-07-15T01:00:00Z", "freshUntil": "2026-07-15T07:00:00Z",
                      "runner": "pulse", "publishId": "7def2674"}}
    assert why == {"Guntersville|AL": "AVAILABLE", "Lake Hartwell|SC": "NOT_OBSERVED", "Wheeler|AL": "NOT_OBSERVED"}


def test_water_temp_modeled_lakes_get_no_copy_observed_only():
    """Owner direction (Michael, 2026-11-29): customer copies carry real values only. A modeled lake shows nothing; it is never filled
    with the model value (this replaces the P4 ESTIMATE copy of 2026-11-15). Valid lake-local day or not, the answer is the same."""
    writes, why = wt_plan()
    assert WT.copy_path("Wheeler|AL") not in writes and WT.copy_path("Lake Hartwell|SC") not in writes
    assert not any(c.get("status") == "ESTIMATE" or c.get("kind") == "modeled" for c in writes.values())
    assert not any(k in c for c in writes.values() for k in ("lowF", "highF", "rangeF", "band"))         # no range is ever copied
    for now in (WT_NOW, dt.datetime(2026, 7, 15, 5, 0, tzinfo=dt.timezone.utc), dt.datetime(2026, 7, 14, 4, 59, tzinfo=dt.timezone.utc)):
        assert wt_plan(now=now)[1]["Wheeler|AL"] == "NOT_OBSERVED"


def test_a_previously_written_estimate_copy_is_withdrawn_with_unknown_once():
    old = {WT.copy_path(x): {"schema": WT.SCHEMA, "lakeId": x, "status": "ESTIMATE", "valueF": 80, "kind": "modeled",
                             "observedAt": "2026-07-14T05:00:00Z", "freshUntil": "2026-07-15T05:00:00Z", "runner": "pulse", "publishId": "old"}
           for x in ("Wheeler|AL", "Lake Hartwell|SC")}
    writes, why = wt_plan(previous=old)
    unknown = lambda x: {"schema": WT.SCHEMA, "lakeId": x, "status": "UNKNOWN", "runner": "pulse", "publishId": "7def2674"}
    assert writes[WT.copy_path("Wheeler|AL")] == unknown("Wheeler|AL")
    assert writes[WT.copy_path("Lake Hartwell|SC")] == unknown("Lake Hartwell|SC")
    assert writes[WT.copy_path("Guntersville|AL")]["status"] == "AVAILABLE"
    assert why["Wheeler|AL"] == why["Lake Hartwell|SC"] == "NOT_OBSERVED"
    again = wt_plan(previous={**old, **writes})[0]                                                       # already UNKNOWN: not rewritten
    assert set(again) == {WT.copy_path("Guntersville|AL")}
    gone, why = wt_plan({}, previous=old)                                                                # the lake left the write set
    assert {p: c["status"] for p, c in gone.items()} == {p: "UNKNOWN" for p in old}


@pytest.mark.parametrize("change", [
    {"kind": "modeled", "observationType": "MODELED"},
    {"kind": "modeled"},                                                                   # observed label with a modeled kind
    {"observationType": "MODELED"},                                                        # measured kind with a modeled label
    {"observationType": "ESTIMATE"},
    {"observationType": None},
    {"kind": "estimate"},
    {"kind": "proxy"},
    {"kind": "satellite"},
    {"kind": "unavailable", "observationType": "UNKNOWN"},
    {"provenance": {"sources": [{"sourceType": "energyBalanceModel", "sourceId": "open-meteo-forecast"}]}},
    {"provenance": {"sources": [{"sourceType": "viirsSkinTemp", "sourceId": "VNP21A1N", "lastObservationAt": "2026-07-15T01:00:00Z"}]}},
    {"provenance": {"sources": []}},
    {"provenance": None},
])
def test_water_temp_anything_but_an_observed_sensor_reading_is_withdrawn(change):
    u = copy.deepcopy(WT_GOLDEN)
    u["lakes/Guntersville_AL/states/waterTemp"].update(change)
    writes, why = wt_plan(u, previous=wt_plan()[0])
    assert writes[WT.copy_path("Guntersville|AL")]["status"] == "UNKNOWN" and why["Guntersville|AL"] == "NOT_OBSERVED"


@pytest.mark.parametrize("change,reason", [
    ({"stale": True}, "STALE"),
    ({"evidenceStale": True}, "STALE"),
    ({"evidenceStale": None}, "STALE"),
    ({"lastObservationAt": None}, "NO_OBSERVATION_TIME"),
    ({"lastObservationAt": "2026-07-15T01:00:00"}, "NO_OBSERVATION_TIME"),                 # zoneless: never guessed
    ({"lastObservationAt": "2026-07-14T20:59:00Z"}, "STALE"),                              # observation + 6 h is before now
    ({"lastObservationAt": "2026-07-15T03:10:01Z"}, "STALE"),                              # more than 10 min in the future
    ({"currentTempF": None}, "NO_VALUE"),
    ({"currentTempF": float("nan")}, "NO_VALUE"),
    ({"currentTempF": "80.6"}, "NO_VALUE"),
    ({"currentTempF": True}, "NO_VALUE"),
    ({"unit": "degC"}, "NO_VALUE"),
    ({"unit": "F"}, "NO_VALUE"),
    ({"unit": None}, "NO_VALUE"),
    ({"kind": "unavailable"}, "NOT_OBSERVED"),
])
def test_water_temp_each_failing_gate_writes_no_copy(change, reason):
    u = copy.deepcopy(WT_GOLDEN)
    u["lakes/Guntersville_AL/states/waterTemp"].update(change)
    writes, why = wt_plan(u)
    assert WT.copy_path("Guntersville|AL") not in writes and why["Guntersville|AL"] == reason
    withdrawn, _ = wt_plan(u, previous=wt_plan()[0])                                       # a stored AVAILABLE copy is withdrawn
    assert withdrawn[WT.copy_path("Guntersville|AL")]["status"] == "UNKNOWN"


def test_water_temp_missing_unit_is_refused_not_defaulted():
    u = copy.deepcopy(WT_GOLDEN)
    del u["lakes/Guntersville_AL/states/waterTemp"]["unit"]
    assert wt_plan(u) == ({}, {"Guntersville|AL": "NO_VALUE", "Lake Hartwell|SC": "NOT_OBSERVED", "Wheeler|AL": "NOT_OBSERVED"})


def test_water_temp_cwms_sensor_is_an_observed_source():
    u = copy.deepcopy(WT_GOLDEN)
    u["lakes/Guntersville_AL/states/waterTemp"]["provenance"]["sources"] = [{"sourceType": "cwmsLakeSensor", "sourceId": "CWMS:X",
                                                                             "lastObservationAt": "2026-07-15T01:00:00Z"}]
    assert wt_plan(u)[1]["Guntersville|AL"] == "NOT_OWN_SENSOR"                        # not the lake's own sensor id
    assert wt_plan(u, own={"Guntersville|AL": "CWMS:X"})[1]["Guntersville|AL"] == "AVAILABLE"


# ---------- water temp: own sensor only (owner approval, Michael, 2026-12-15, Sector_Ops #51 comment 7750480813) ----------
SENSOR = {"sourceType": "usgsLakeSensor", "sourceId": "USGS:03573500", "lastObservationAt": "2026-07-15T01:00:00Z"}


@pytest.mark.parametrize("change,own,reason", [
    ({"provenance": {"qualityFlags": ["measurementFromNearbyGauge"], "sources": [SENSOR]}}, OWN, "NOT_OWN_SENSOR"),    # a nearby lake gauge
    ({"provenance": {"sources": [dict(SENSOR, sourceId="USGS:03575100")]}}, OWN, "NOT_OWN_SENSOR"),      # another site: river, tailwater, other lake
    ({}, {}, "NOT_OWN_SENSOR"),                                                                           # no verified own sensor for the lake
    ({}, {"Wheeler|AL": "USGS:03573500"}, "NOT_OWN_SENSOR"),                                              # another lake's entry
    ({"provenance": {"qualityFlags": "measurementFromNearbyGauge", "sources": [SENSOR]}}, OWN, "NOT_OWN_SENSOR"),  # flags not a list
    ({"provenance": {"qualityFlags": "other", "sources": [SENSOR]}}, OWN, "NOT_OWN_SENSOR"),              # not a list, and not the flag's text either
    ({"provenance": {"qualityFlags": {}, "sources": [SENSOR]}}, OWN, "NOT_OWN_SENSOR"),
    ({"provenance": {"sources": [dict(SENSOR, sourceType="usgsRiverGauge")]}}, OWN, "NOT_OBSERVED"),     # right id, not a lake-sensor type
    ({"provenance": {"sources": [SENSOR, dict(SENSOR, sourceId="USGS:03575100")]}}, OWN, "NOT_OWN_SENSOR"),    # two lake sensors: whose value?
    ({"provenance": {"sources": [dict(SENSOR, sourceId="USGS:03575100"), SENSOR]}}, OWN, "NOT_OWN_SENSOR"),    # in either order
    ({"provenance": {"sources": [SENSOR, SENSOR]}}, OWN, "NOT_OWN_SENSOR"),                               # exactly one, even when both match
    ({"provenance": {"sources": [dict(SENSOR, lastObservationAt="2026-07-15T00:00:00Z")]}}, OWN, "NOT_OWN_SENSOR"),  # another reading's time
    ({"provenance": {"sources": [dict(SENSOR, lastObservationAt=None)]}}, OWN, "NOT_OWN_SENSOR"),         # no source time to tie the value to
])
def test_water_temp_only_the_lakes_own_sensor_is_observed(change, own, reason):
    u = copy.deepcopy(WT_GOLDEN)
    u["lakes/Guntersville_AL/states/waterTemp"].update(change)
    writes, why = wt_plan(u, own=own)
    assert WT.copy_path("Guntersville|AL") not in writes and why["Guntersville|AL"] == reason
    before = wt_plan()[0]
    withdrawn, _ = wt_plan(u, previous=before, own=own)                                    # a stored AVAILABLE copy is withdrawn once
    assert withdrawn[WT.copy_path("Guntersville|AL")]["status"] == "UNKNOWN"
    assert wt_plan(u, previous={**before, **withdrawn}, own=own)[0] == {}                  # the second pass writes nothing
    assert why["Wheeler|AL"] == why["Lake Hartwell|SC"] == "NOT_OBSERVED"                  # every other lake stays model-only


def test_water_temp_own_sensor_with_the_right_id_and_no_nearby_flag_is_available():
    writes, why = wt_plan()
    assert why["Guntersville|AL"] == "AVAILABLE" and writes[WT.copy_path("Guntersville|AL")]["kind"] == "measured"
    u = copy.deepcopy(WT_GOLDEN)                                                           # a model source beside the one sensor is normal
    u["lakes/Guntersville_AL/states/waterTemp"]["provenance"] = {"sources": [SENSOR, {"sourceType": "energyBalanceModel", "sourceId": "m"}]}
    assert wt_plan(u)[1]["Guntersville|AL"] == "AVAILABLE"


@pytest.mark.parametrize("text", [None, "{not json", "[]", "{}", '{"sensors": {}}', '{"sensors": ["x"]}', '{"sensors": [{"verified": true}]}',
                                  '{"sensors": [{"lakeId": "", "sourceId": "USGS:1", "verified": true, "siteCheck": "IN_LAKE: LK"}]}',
                                  json.dumps({"sensors": [{"lakeId": "A|AL", "sourceId": "USGS:1", "verified": True, "siteCheck": "LK"},
                                                          {"lakeId": "A|AL", "sourceId": "USGS:2", "verified": False, "siteCheck": "PENDING"}]})])
def test_a_missing_or_malformed_own_sensor_list_withdraws_stored_copies_and_is_reported(text, tmp_path, monkeypatch):
    p = tmp_path / "own.json"
    if text is not None:
        p.write_text(text)
    with pytest.raises(WT.OwnSensorListError):
        WT.own_sensors(str(p))
    load = WT.own_sensors
    monkeypatch.setattr(WT, "own_sensors", lambda: load(str(p)))
    before = wt_plan()[0]
    writes, why = wt_plan(previous=before, own=None)
    assert {k: c["status"] for k, c in writes.items()} == {WT.copy_path("Guntersville|AL"): "UNKNOWN"}
    assert why == {"Guntersville|AL": "OWN_SENSOR_LIST_INVALID", "Lake Hartwell|SC": "OWN_SENSOR_LIST_INVALID", "Wheeler|AL": "OWN_SENSOR_LIST_INVALID"}
    assert wt_plan(previous={**before, **writes}, own=None)[0] == {}


def test_a_broken_own_sensor_list_is_reported_even_when_every_reading_is_stale(monkeypatch):
    def broken():
        raise WT.OwnSensorListError("broken")
    monkeypatch.setattr(WT, "own_sensors", broken)
    u = copy.deepcopy(WT_GOLDEN)
    for k, v in u.items():
        if k.endswith("/states/waterTemp"):
            v["stale"] = True
    before = wt_plan()[0]
    writes, why = wt_plan(u, previous=before, own=None)
    assert why and set(why.values()) == {"OWN_SENSOR_LIST_INVALID"}
    assert writes[WT.copy_path("Guntersville|AL")]["status"] == "UNKNOWN"                  # still withdrawn
    assert set(wt_plan(u)[1].values()) == {"STALE"}                                        # a good list: the ordinary reason


# The site check of 2026-12-16 (Engine night 2, docs/brains/WATER_TEMP_OWN_SENSOR_SITE_CHECK_2026-12-16.md): IN_LAKE sites only.
VERIFIED_OWN_SENSOR_LAKES = {
    "Assawompset Pond|MA",
    "Calcasieu Lake|LA",
    "Cheney Reservoir|KS",
    "Clarks Hill / J.S. Thurmond|GA",
    "Deep Creek Lake|MD",
    "Detroit Lake|OR",
    "Dworshak Reservoir|ID",
    "Falls Lake|NC",
    "Great Salt Lake|UT",
    "Hoover Reservoir|OH",
    "Indian Lake|OH",
    "Lake Champlain|VT",
    "Lake Darling|ND",
    "Lake Gogebic|MI",
    "Lake Mattamuskeet|NC",
    "Lake Monona|WI",
    "Lake Russell (R.B. Russell)|GA",
    "Lake Strom Thurmond (Clarks Hill)|SC",
    "Lake Union|WA",
    "Malheur Lake|OR",
    "Milford Lake|KS",
    "Storm Lake|IA",
    "Upper Klamath Lake|OR",
    "Walker Lake|NV",
    "West Grand Lake|ME",
}


def test_the_shipped_own_sensor_list_verifies_only_the_checked_in_lake_sites():
    """Only sites with clear IN_LAKE evidence, or an owner-accepted exception (Great Salt Lake), are verified; UNCLEAR sites stay
    unverified. The switch and readiness are unchanged, so nothing is published. Changing a lake's verification is a reviewed change to customer_water_temp_own_sensors.json (update this pin)."""
    own = WT.own_sensors()
    assert set(own) == VERIFIED_OWN_SENSOR_LAKES
    assert not {"Lake Pend Oreille|ID", "Okatibbee Lake|MS", "Rend Lake|IL", "Wappapello Lake|MO"} & set(own)
    doc = json.load(open(WT.OWN_SENSORS_FILE))
    assert all(e["siteCheck"].startswith("IN_LAKE") for e in doc["sensors"] if e["verified"])
    assert all(e["siteCheck"].startswith("PENDING (UNCLEAR") for e in doc["sensors"] if not e["verified"])
    writes, why = WT.plan(WT_GOLDEN, {}, readiness="BETA", now=WT_NOW, env=ON, **RUN)
    assert writes == {} and why["Guntersville|AL"] == "NOT_OWN_SENSOR"


def test_the_own_sensor_list_is_exactly_the_directorys_configured_sensors(tmp_path):
    doc = json.load(open(WT.OWN_SENSORS_FILE))
    assert doc["schema"] == "sector-water-temp-own-sensors-v1" and "own sensor only" in doc["rule"].lower()
    swift = open(os.path.join(ROOT, "Sources", "SectorEngine", "Support", "LakeDirectory.swift")).read()
    configured = {}
    for m in re.finditer(r'\{"name":"([^"]+)","state":"(\w+)".*?"tempSensor":("[^"]+"|null)\}', swift):
        if m.group(3) != "null":
            sensor = json.loads(m.group(3))
            parts = sensor.split(":", 2)
            configured[f"{m.group(1)}|{m.group(2)}"] = (sensor, f"USGS:{parts[1]}" if parts[0] == "usgs" else f"CWMS:{parts[2]}")
    listed = {e["lakeId"]: (e["directorySensor"], e["sourceId"]) for e in doc["sensors"]}
    assert len(configured) > 0 and listed == configured
    assert len(listed) == len(doc["sensors"])                                              # one entry per lake
    assert all(isinstance(e["verified"], bool) and e["siteCheck"] for e in doc["sensors"])
    assert all(WT._site_checked(e) for e in doc["sensors"] if e["verified"])               # verified only with recorded evidence
    # The loader takes verified entries with a recorded site check only.
    p = tmp_path / "own.json"
    p.write_text(json.dumps({"sensors": [{"lakeId": "A|AL", "sourceId": "USGS:1", "verified": True, "siteCheck": "IN_LAKE: USGS site type LK"},
                                         {"lakeId": "B|AL", "sourceId": "USGS:2", "verified": False, "siteCheck": "IN_LAKE: USGS site type LK"},
                                         {"lakeId": "C|AL", "sourceId": "USGS:3", "verified": "true", "siteCheck": "IN_LAKE: USGS site type LK"},
                                         {"lakeId": "D|AL", "verified": True, "siteCheck": "IN_LAKE: USGS site type LK"},
                                         {"lakeId": "E|AL", "sourceId": "USGS:5", "verified": True, "siteCheck": "PENDING"},
                                         {"lakeId": "F|AL", "sourceId": "USGS:6", "verified": True, "siteCheck": " rejected: river"},
                                         {"lakeId": "G|AL", "sourceId": "USGS:7", "verified": True, "siteCheck": "  "},
                                         {"lakeId": "H|AL", "sourceId": "USGS:8", "verified": True},
                                         {"lakeId": "I|AL", "sourceId": "", "verified": True, "siteCheck": "IN_LAKE: USGS site type LK"}]}))
    assert WT.own_sensors(str(p)) == {"A|AL": "USGS:1"}


@pytest.mark.parametrize("check,ok", [
    ("IN_LAKE (checked 2026-12-16): USGS type LK", True), ("IN_LAKE by owner-accepted exception", True), (" IN_LAKE: type LK", True),
    ("IN_LAKE", False), ("IN_LAKE: ", False), ("IN_LAKES type LK", False), ("IN_LAKE?  maybe", False), ("in_lake: type LK", False), ("NOT IN_LAKE: tailwater", False), ("TODO check", False),
    ("USGS site type LK", False), ("PENDING (UNCLEAR)", False), ("REJECTED: river", False), ("", False), ("  ", False), (None, False), (True, False)])
def test_only_an_in_lake_site_check_with_evidence_counts(check, ok):
    assert WT._site_checked({"siteCheck": check}) is ok


def test_water_temp_without_the_brains_stale_rule_writes_nothing_and_below_beta_clears():
    u = copy.deepcopy(WT_GOLDEN)
    del u["brains/water-temp"]
    assert WT.copy_path("Guntersville|AL") not in wt_plan(u)[0] and wt_plan(u)[1]["Guntersville|AL"] == "STALE"
    before = wt_plan()[0]
    cleared = wt_plan(previous=before, readiness="CALIBRATION")[0]
    assert {p: c["status"] for p, c in cleared.items()} == {WT.copy_path("Guntersville|AL"): "UNKNOWN"}


# ---------- generation binding ----------
def bound_contract():
    c = GB.load_contract()
    for r in c["reviewed"]:
        if r["lakeId"] == "Guntersville|AL":
            r["damBinding"] = {"operatorId": "tva", "damId": "tva:GUH", "damName": "Guntersville Dam", "tvaCode": "GUH"}
    return c


def gb_plan(contract=None, previous=None, readiness="BETA"):
    return GB.plan(contract if contract is not None else bound_contract(), previous or {}, readiness=readiness, env=ON)


def test_generation_binding_today_has_no_dam_binding_so_nothing_is_written():
    writes, why = GB.plan(GB.load_contract(), {}, readiness="BETA", env=ON)
    assert writes == {} and set(why.values()) == {"NO_DAM_BINDING"} and len(why) == len(GB._records(GB.load_contract())) >= 5   # the documented Lake gap


def test_generation_binding_copies_only_the_published_dam_binding():
    writes, why = gb_plan()
    assert GB.copy_path("Guntersville|AL") == "customer/lakes/Guntersville_AL/generationBinding"
    assert writes == {GB.copy_path("Guntersville|AL"): {"schema": "sector-customer-generation-binding-v1", "lakeId": "Guntersville|AL", "operatorId": "tva",
                      "damId": "tva:GUH", "damName": "Guntersville Dam", "tvaCode": "GUH", "updatedAt": "2026-10-13T00:00:00Z"}}
    assert why["Wheeler|AL"] == "NO_DAM_BINDING"
    c = bound_contract(); c["reviewedAt"] = "2026-11-01T10:00:00Z"
    assert gb_plan(c)[0][GB.copy_path("Guntersville|AL")]["updatedAt"] == "2026-11-01T10:00:00Z"
    c["reviewedAt"] = "2026-11-01T10:00:00"                                                # zoneless: unparseable, never assumed UTC
    assert gb_plan(c) == ({}, {lid: "NO_REVIEW_TIME" for lid in GB._records(c)})


@pytest.mark.parametrize("mutate,reason", [
    (lambda c: c.update(bindingVersion="unversioned"), "NO_REVIEW_TIME"),
    (lambda c: GB._records(c)["Guntersville|AL"]["damBinding"].pop("damName"), "NO_VALUE"),
    (lambda c: GB._records(c)["Guntersville|AL"]["damBinding"].update(operatorId=""), "NO_VALUE"),
])
def test_generation_binding_gates(mutate, reason):
    c = bound_contract()
    assert "damBinding" in GB._records(c)["Guntersville|AL"]
    mutate(c)
    writes, why = gb_plan(c)
    assert writes == {} and why["Guntersville|AL"] == reason


def test_generation_binding_wrong_contract_or_demoted_lake_clears_old_copies():
    before = gb_plan()[0]
    for bad in ({**bound_contract(), "schema": "reviewed-lake-bindings-v2"}, {**bound_contract(), "owner": "water-temp"}, {}):
        writes, _ = gb_plan(bad, previous=before)
        assert {p: c["status"] for p, c in writes.items()} == {GB.copy_path("Guntersville|AL"): "UNKNOWN"}
    writes, why = gb_plan(previous=before, readiness="CALIBRATION")
    assert writes[GB.copy_path("Guntersville|AL")]["status"] == "UNKNOWN" and why["Guntersville|AL"] == "LAKE_NOT_BETA"


# ---------- wind outlook model ----------
WIND_NOW = dt.datetime(2026, 11, 10, 12, 0, tzinfo=dt.timezone.utc)


def wind_updates(**block):
    b = {"tonight": "best_match", "nights2to7": "ncep_nbm_conus", "decidedBy": "owner (Sector_Ops #44)", "evidence": "W1 NBM night point wind SUPPORTED",
         "decidedAt": "2026-11-05T12:00:00Z", **block}
    return {"brains/wind/activeProductionModel": {"modelId": "open-meteo-best-match", "outlookModel": b}}


def wm_plan(u, previous=None, readiness="BETA", now=WIND_NOW):
    return WM.plan(u, previous, readiness=readiness, now=now, env=ON)


def test_wind_outlook_model_copy():
    writes, why = wm_plan(wind_updates())
    assert writes == {"customer/wind/outlookModel": {"schema": "sector-customer-wind-outlook-model-v1", "tonight": "best_match", "nights2to7": "ncep_nbm_conus",
                      "decidedBy": "owner (Sector_Ops #44)", "evidence": "W1 NBM night point wind SUPPORTED", "updatedAt": "2026-11-05T12:00:00Z"}}
    assert why == "AVAILABLE"


def test_wind_today_publishes_no_decision():
    import importlib.util
    spec = importlib.util.spec_from_file_location("wind_contract", os.path.join(ROOT, "brains", "wind", "runtime", "sector_wind", "brain", "contract.py"))
    WC = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(WC)                                                            # the Wind Brain's real activeProductionModel
    assert wm_plan({"brains/wind/activeProductionModel": WC.PRODUCTION_MODEL}) == ({}, "NO_PUBLICATION")


@pytest.mark.parametrize("block,reason", [
    ({"tonight": "ncep_nbm_conus"}, "NO_VALUE"),                                           # WS-5
    ({"nights2to7": "gfs_global"}, "NO_VALUE"),
    ({"decidedBy": ""}, "NO_VALUE"),
    ({"decidedAt": "2026-10-27T11:59:00Z"}, "STALE"),                                      # older than 14 days
    ({"decidedAt": "2026-11-05T12:00:00"}, "STALE"),                                       # zoneless
])
def test_wind_gates(block, reason):
    assert wm_plan(wind_updates(**block)) == ({}, reason)


def test_wind_decision_that_stops_passing_gets_unknown_once():
    before = wm_plan(wind_updates())[0]["customer/wind/outlookModel"]
    assert wm_plan(wind_updates(), previous=before, readiness="CALIBRATION") == ({"customer/wind/outlookModel": {"schema": WM.SCHEMA, "status": "UNKNOWN"}}, "WIND_NOT_BETA")
    assert wm_plan(wind_updates(), previous={"schema": WM.SCHEMA, "status": "UNKNOWN"}, readiness="CALIBRATION") == ({}, "WIND_NOT_BETA")


# ---------- the Engine reads what the Publisher writes ----------
@pytest.mark.parametrize("fname,copy_fn", [
    ("ClarityBrainOutput.swift", lambda: cl_plan(clarity_updates("gaugeFalling"))[0][CL.copy_path("Gauge A|AL")]),
    ("WaterTempBrainOutput.swift", lambda: wt_plan()[0][WT.copy_path("Guntersville|AL")]),
    ("GenerationBindingOutput.swift", lambda: gb_plan()[0][GB.copy_path("Guntersville|AL")]),
    ("WindOutlookModelOutput.swift", lambda: wm_plan(wind_updates())[0]["customer/wind/outlookModel"]),
])
def test_publisher_copy_fields_are_exactly_what_the_engine_decodes(fname, copy_fn):
    c = copy_fn()
    fields = swift_copy_fields(fname)
    assert set(c) <= fields, set(c) - fields
    schema = re.search(r'copySchema = "([^"]+)"', open(os.path.join(SWIFT, fname)).read()).group(1)
    assert c["schema"] == schema


def test_copy_paths_match_the_engine():
    s = open(os.path.join(SWIFT, "WindOutlookModelOutput.swift")).read()
    assert f'copyPath = "{WM.PATH}"' in s
    for fname, mod in (("ClarityBrainOutput.swift", CL), ("WaterTempBrainOutput.swift", WT), ("GenerationBindingOutput.swift", GB)):
        tail = re.search(r'"customer/lakes/\\\(BrainPlatform\.lakeKey\(lakeId\)\)/(\w+)"', open(os.path.join(SWIFT, fname)).read()).group(1)
        assert mod.copy_path("A|B").endswith("/" + tail)


# ---------- registration ----------
def test_every_copy_path_is_a_registered_placeholder_customer_family_and_in_the_matrix():
    from sector_brain_platform.publisher.paths import CUSTOMER_COPY_FAMILIES
    from sector_brain_platform.publisher.registry import default_registry
    written = [CL.copy_path("Guntersville|AL"), WT.copy_path("Guntersville|AL"), GB.copy_path("Guntersville|AL"), WM.PATH,
               "customer/lakes/Guntersville_AL/level"]
    for p in written:
        fams = [f for f in CUSTOMER_COPY_FAMILIES if f.match("/" + p)]
        assert len(fams) == 1 and fams[0].status == "PLACEHOLDER", p
    assert not any(f.match("/customer/lakes/Guntersville_AL/states") for f in CUSTOMER_COPY_FAMILIES)
    for spec in default_registry()._specs.values():                                        # no Brain artifact can target a customer copy
        assert not any(fam.pattern.startswith("/customer/") for fam in spec.families + spec.delete_families), spec.schema_id
    matrix = json.load(open(os.path.join(ROOT, "docs", "architecture", "data", "RTDB_PATH_OWNERSHIP_MATRIX.json")))
    rows = {r["path"]: r for r in matrix["paths"]}
    md = open(os.path.join(ROOT, "docs", "architecture", "data", "RTDB_PATH_OWNERSHIP_MATRIX.md")).read()
    for f in CUSTOMER_COPY_FAMILIES:
        path = f.pattern.replace("{k}", "{lakeKey}")
        assert rows[path]["targetOwner"] == "platform.publisher-live" and rows[path]["problem"].startswith("PLACEHOLDER")
        assert f"| `{f.pattern}` |" in md


def test_the_proposed_rules_deny_every_client_on_every_copy_and_change_nothing_else():
    sec = os.path.join(ROOT, "platform", "security")
    target = json.load(open(os.path.join(sec, "rtdb.rules.target.json")))["rules"]
    proposed = json.load(open(os.path.join(sec, "rtdb.rules.customer-copies.PROPOSED.json")))["rules"]
    assert "customer" not in target                                                       # the target (and today) has no customer grant: root deny
    assert {k: v for k, v in proposed.items() if k != "customer"} == target
    cust = proposed["customer"]

    def grants(node):
        for k, v in node.items():
            if k in (".read", ".write"):
                assert v is False, k
            elif isinstance(v, dict):
                grants(v)
    grants(cust)
    assert set(cust["lakes"]["$lakeKey"]) == {"level", "clarity", "waterTemp", "generationBinding"} and set(cust["wind"]) == {"outlookModel"}


def test_generation_binding_review_date_reads_the_accepted_batch_version():
    import datetime as _dt
    assert GB.reviewed_at({"bindingVersion": "bindings-2026-10-13.1+accepted.189.ac62647d"}) == _dt.datetime(2026, 10, 13, tzinfo=_dt.timezone.utc)
    assert GB.reviewed_at({"bindingVersion": "bindings-2026-10-13.1+accepted.x.zz"}) is None
