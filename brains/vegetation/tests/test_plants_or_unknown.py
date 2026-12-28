"""The smaller version says "plants away from shore" or "unknown", never "no plants"."""
from datetime import datetime, timezone

import helpers as H
import numpy as np
import pytest

from vegetation_brain import observer as O, state as S
from vegetation_brain.plants_or_unknown import ABSENCE_NOT_CLAIMED, plants_or_unknown

NOW = datetime(2025, 7, 25, 12, tzinfo=timezone.utc)
CAND = {"lakeId": "Test|MN", "tier": "HIGH", "readiness": "PROFILED", "reasons": [], "areaKm2": 5.0, "geometryConfidence": "HIGH", "geometryVersion": "v1"}
BED = H.patch((40, 60), (40, 60))


def looks(n=3, **kw):
    return O.observe([H.scene(f"s{i}", H.days(i), **kw) for i in range(n)], H.REF)


def test_plants_away_from_shore_are_reported():
    raw = looks(plant=BED)
    v = plants_or_unknown(raw)
    assert O.presence(v)[0] == "PRESENT" and v.plant_cells == raw.plant_cells == 16
    assert v.observed_area_km2 == pytest.approx(16 * 0.0025)
    assert np.array_equal(v.state == O.PLANT, raw.state == O.PLANT)


def test_a_clear_look_with_no_plants_is_unknown_not_absent():
    raw = looks()
    assert O.presence(raw)[0] == "NOT_OBSERVED"                                    # what the full observer says about the same looks
    v = plants_or_unknown(raw)
    assert O.presence(v) == ("UNKNOWN", ABSENCE_NOT_CLAIMED) and v.plant_cells is None and v.observed_area_km2 is None


@pytest.mark.parametrize("kw", [{}, {"plant": BED}, {"plant": H.patch((40, 45), (40, 50))}, {"cloud": np.ones((100, 100), bool)}])
def test_no_cell_is_ever_no_plant(kw):
    v = plants_or_unknown(looks(**kw))
    assert O.presence(v)[0] in ("PRESENT", "UNKNOWN")
    assert v.state is None or not (v.state == O.NO_PLANT).any()
    assert v.cells is None                                                         # the detector's own cells still say "no plant" and do not travel on


def test_the_note_and_the_reason_do_not_pass_on_none_seen():
    clear = plants_or_unknown(looks())
    hidden = plants_or_unknown(looks(cloud=H.patch((10, 90), (10, 54))))           # over half the lake unread: the detector itself says UNKNOWN
    assert O.presence(looks(cloud=H.patch((10, 90), (10, 54))))[0] == "UNKNOWN"
    assert O.presence(clear) == O.presence(hidden) == ("UNKNOWN", ABSENCE_NOT_CLAIMED)
    assert clear.notes[-1].endswith("UNKNOWN does not mean the lake has no plants")


def test_a_few_plant_cells_below_the_presence_rule_are_not_a_claim():
    raw = looks(plant=H.patch((40, 45), (40, 50)))                                 # 2 cells; presence needs 3
    assert raw.plant_cells == 2
    v = plants_or_unknown(raw)
    assert O.presence(v)[0] == "UNKNOWN" and not (v.state == O.PLANT).any()


def test_plants_only_at_the_shore_are_unknown():
    assert O.presence(plants_or_unknown(looks(plant=H.patch((10, 14), (10, 90)))))[0] == "UNKNOWN"


def test_no_scene_and_the_input_is_left_alone():
    assert O.presence(plants_or_unknown(O.observe([], H.REF))) == ("UNKNOWN", "NO_SCENE")
    raw = looks()
    before, notes = raw.state.copy(), list(raw.notes)
    plants_or_unknown(raw)
    assert np.array_equal(raw.state, before) and raw.notes == notes and O.presence(raw)[0] == "NOT_OBSERVED"


@pytest.mark.parametrize("kw,kind,headline", [({"plant": BED}, "observed", "Likely surface vegetation"), ({}, "unavailable", "No reliable vegetation observation")])
def test_the_published_shape_never_says_none(kw, kind, headline):
    st, meta = S.build_state(CAND, plants_or_unknown(looks(**kw)), NOW)
    sv = st["surfaceVegetation"]
    assert st["kind"] == kind and st["headline"] == headline and sv["status"] != "NOT_OBSERVED" and st["forIntelligence"]["presence"] != "NOT_OBSERVED"
    assert "readInteriorCells" not in sv and sv["typeBasis"] == "NOT_CLASSIFIED" and st["validation"]["state"] == "NOT_VALIDATED"
    assert st["submergedVegetation"]["observed"] is False and any("plants-or-unknown" in n for n in st["observation"]["notes"])
    assert meta["presence"] == sv["status"]
