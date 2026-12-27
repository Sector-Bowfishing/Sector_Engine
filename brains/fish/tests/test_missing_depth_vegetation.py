"""Fish with no usable Depth or Vegetation: every answer is an explicit UNKNOWN with a reason, never a guess and never "none here".

Uses pinned copies of what Depth and Vegetation really publish when they have nothing to say (fixtures/depth_states_v1.json,
fixtures/vegetation_states_v1.json). The lake-state run reads neither Brain today, so it must not claim anything about them either."""
import copy
import datetime as dt
import json
import os

import pytest

import bio_state as bs
import contracts_in as ci
import features as ft
import rules as rl
import run_state_fixtures as fx
import vegetation_adapter as va

HERE = os.path.dirname(os.path.abspath(__file__))
DEPTH = json.load(open(os.path.join(HERE, "fixtures", "depth_states_v1.json")))["states"]
VEG_HABITATS = ("shallowVegetatedHabitat", "floodedVegetation")
NO_DEPTH = ("unavailable_no_level", "unavailable_datum_unknown", "tier_d_no_depth_evidence")


def generated(state) -> dt.datetime:
    return dt.datetime.fromisoformat(state["provenance"]["generatedAt"].replace("Z", "+00:00"))


def assert_depth_unknown(state, now):
    d = ci.normalize_depth(state, now)
    for c in ci.DEPTH_CLASS_FT:
        a = ci.depth_availability(d, c)
        assert a["state"] == ci.UNKNOWN and a["reason"], (c, a)
        assert "lower" not in a and "upper" not in a


@pytest.mark.parametrize("name", NO_DEPTH)
def test_a_depth_abstain_is_unknown_with_a_reason(name):
    assert_depth_unknown(DEPTH[name], generated(DEPTH[name]) + dt.timedelta(hours=1))


@pytest.mark.parametrize("bad", [None, {}, [], "ABSTAIN", {"stateSchema": "something-else"}])
def test_no_depth_state_or_a_strange_one_is_unknown(bad):
    assert_depth_unknown(bad, dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc))


def test_a_good_depth_state_stops_counting_when_it_is_old():
    st = DEPTH["contour_zones_effective"]
    now = generated(st)
    assert ci.depth_availability(ci.normalize_depth(st, now + dt.timedelta(hours=1)), "LT_0_5M")["state"] == "BOUNDED"      # the test can fail
    assert_depth_unknown(st, now + dt.timedelta(hours=ci.MAX_DEPTH_STATE_AGE_H + 1))


def test_depths_real_published_bands_are_read_and_withheld_ones_stay_unknown():
    """Depth's own fixture: the pool fell 3 ft, up to 20% of the surface is dry, and Depth withholds sixToTen and deeper."""
    st = DEPTH["contour_zones_effective"]
    d = ci.normalize_depth(st, generated(st) + dt.timedelta(hours=1))
    assert d["sharesBasis"] == "effective" and d["withheldBands"] == ["6to10", "deeper"]
    assert ci.depth_availability(d, "LT_0_5M") | {"confidence": None} == {"state": "BOUNDED", "lower": 0.0, "upper": 0.2, "basis": "effective", "confidence": None}
    assert ci.depth_availability(d, "M0_5_1_5")["upper"] == 0.4
    for c in ("M1_5_3", "GT_3M"):
        a = ci.depth_availability(d, c)
        assert a["state"] == ci.UNKNOWN and "6to10" in a["reason"]


def test_land_that_went_dry_is_never_counted_as_deep_water():
    st = copy.deepcopy(DEPTH["contour_zones_effective"])
    pt = lambda x: {"lo": x, "hi": x}      # noqa: E731
    st["effectiveZones"]["shares"] = {"dry": pt(0.4), "under3": pt(0.1), "threeToSix": pt(0.1), "sixToTen": pt(0.1), "deeper": pt(0.3)}
    a = ci.depth_availability(ci.normalize_depth(st, generated(st) + dt.timedelta(hours=1)), "GT_3M")
    assert (a["lower"], a["upper"]) == (0.3, 0.4)                                  # not 1 - 0.3 = 0.7


@pytest.mark.parametrize("shares", [None, [], {}, {"under3": None}, {"under3": {"lo": 0.5, "hi": 0.2}}, {"under3": {"lo": 0.1, "hi": 1.7}},
                                    {"under3": {"lo": float("nan"), "hi": 0.2}}, {"under3": 0.2}, {"under3": {"lo": True, "hi": True}}])
def test_a_depth_state_with_broken_shares_is_unknown_not_a_crash(shares):
    st = copy.deepcopy(DEPTH["contour_zones_effective"])
    st["effectiveZones"]["shares"] = shares
    assert_depth_unknown(st, generated(st) + dt.timedelta(hours=1))


@pytest.mark.parametrize("directory_shift", [-3.0, 0.0, 9.0, None])
@pytest.mark.parametrize("margin", [{"floodedMarginUnquantified": True}, {"floodedMarginShare": {"lo": 0.1, "hi": 0.2}}, {}])
@pytest.mark.parametrize("shift, unknown", [(-3.0, set()), (-0.5, {"LT_0_5M"}), (1.0, {"LT_0_5M", "M0_5_1_5"}), (5.0, {"LT_0_5M", "M0_5_1_5", "M1_5_3"}), (None, set(ci.DEPTH_CLASS_FT))])
def test_a_rising_pool_never_says_there_is_no_shallow_water(margin, shift, unknown, directory_shift):
    """Depth's shares cover only the survey-pool surface; new shallow water on flooded ground is outside them (0.8 ft uncertainty here),
    whether or not Depth flags a margin.
    The flooded depth follows the zones' own shift, not the directory-pool shift, which can even have the other sign."""
    st = copy.deepcopy(DEPTH["contour_zones_effective"])
    zero, half = {"lo": 0.0, "hi": 0.0}, {"lo": 0.5, "hi": 0.5}
    st["effectiveDepth"] |= {"shiftFt": directory_shift, "uncertaintyFt": 0.8}
    st["effectiveZones"] = {"available": True, "shiftFt": shift, "shares": {"dry": zero, "under3": zero, "threeToSix": zero, "sixToTen": half, "deeper": half}, **margin}
    d = ci.normalize_depth(st, generated(st) + dt.timedelta(hours=1))
    assert {c for c in ci.DEPTH_CLASS_FT if ci.depth_availability(d, c)["state"] == ci.UNKNOWN} == unknown


def test_shares_that_add_up_to_more_than_the_lake_are_unknown():
    st = copy.deepcopy(DEPTH["contour_zones_effective"])
    st["effectiveZones"]["shares"] = {b: {"lo": 0.9, "hi": 0.9} for b in ("under3", "threeToSix", "sixToTen", "deeper")}
    assert_depth_unknown(st, generated(st) + dt.timedelta(hours=1))


@pytest.mark.parametrize("field", ["freshness", "effectiveDepth", "effectiveZones", "referenceZones", "provenance"])
@pytest.mark.parametrize("junk", ["text", [1], 7, None])
def test_a_depth_state_with_a_broken_section_is_unknown_not_a_crash(field, junk):
    st = copy.deepcopy(DEPTH["contour_zones_effective"])
    now = generated(st) + dt.timedelta(hours=1)
    st["effectiveZones"]["shares"] = None
    st[field] = junk
    assert_depth_unknown(st, now)


def test_a_future_state_and_a_refused_reference_pool_are_not_used():
    st = DEPTH["contour_zones_effective"]
    assert_depth_unknown(st, generated(st) - dt.timedelta(hours=2))
    ref = copy.deepcopy(st)
    ref["effectiveDepth"]["resolvable"] = False
    ref["referenceZones"] = {"shareUnder3Ft": 0.2, "share3To6Ft": 0.2, "share6To10Ft": 0.2}
    ref["effectiveZones"] = {"available": False}
    now = generated(ref) + dt.timedelta(hours=1)
    assert ci.depth_availability(ci.normalize_depth(ref, now), "LT_0_5M")["state"] == "BOUNDED"          # the test can fail
    for why in ("SURVEY_REFERENCE_POOL_UNVERIFIED", "SURVEY_REFERENCE_DATUM_NOT_COMPATIBLE", "RATING_POOL_IS_NOT_THE_REFERENCE_POOL"):
        ref["effectiveZones"]["reason"] = why
        assert_depth_unknown(ref, now)


@pytest.mark.parametrize("bad", [None, {}, [], "ABSTAIN", {"stateSchema": "something-else"}])
@pytest.mark.parametrize("habitat", VEG_HABITATS)
def test_no_vegetation_state_is_unknown_never_clear_water(bad, habitat):
    r = va.vegetation_habitat(bad, habitat, dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc))
    assert r["state"] == ci.UNKNOWN and r["reason"]


@pytest.mark.parametrize("lake", fx.PILOTS)
def test_every_pilot_lake_state_leaves_depth_and_plants_unknown(tmp_path, lake):
    """The full lake path with every upstream input missing: it runs, says UNKNOWN, and makes no habitat claim for the area."""
    import run_state
    ruleset = rl.load_rules_dir(fx.write_rules(str(tmp_path / "rules")))
    meta = run_state.PILOT_LAKES[lake]
    now = dt.datetime.fromisoformat(fx.NOW.replace("Z", "+00:00"))
    st = bs.build_lake_state(lake, region=meta["region"], waterbody_type=meta["waterbodyType"], now=now, inputs=bs.normalize_inputs(None, now),
                             daypart="NIGHT", presence={}, ruleset=ruleset, roster=sorted(ruleset.by_species))
    feats = ft.evaluate_features(bs.normalize_inputs(None, now), {"month": now.month, "daypart": "NIGHT"})
    assert all(feats[h]["state"] == ci.UNKNOWN and feats[h]["reason"] for h in ft.HABITAT_CLASSES)
    assert not set(ft.HABITAT_CLASSES) & set(st["features"])                      # not claimed at lake level
    assert any("habitat" in u for u in st["unknowns"])                            # and the state says why
    assert st["customerPath"] == {"consumed": False} and st["validation"]["status"] == "NOT_VALIDATED"
    json.dumps(st, allow_nan=False)
