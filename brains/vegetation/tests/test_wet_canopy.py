"""Wet-canopy rule (prereg A7/R2): dry-looking plant cells become UNKNOWN, never NO_PLANT; nothing else changes."""
import numpy as np
import vegetation_support  # noqa: F401  (runtime path)
from vegetation_brain import observer as O
from vegetation_brain import wet_canopy as W


def _state():
    return np.array([[O.PLANT, O.PLANT, O.NO_PLANT, O.UNKNOWN, O.OUTSIDE]], "int8")


def test_dry_plants_are_refused_and_wet_plants_kept():
    new, refused = W.apply_wet_canopy(_state(), [np.array([[0.05, 0.30, 0.30, 0.30, 0.30]])])
    assert new.tolist() == [[O.PLANT, O.UNKNOWN, O.NO_PLANT, O.UNKNOWN, O.OUTSIDE]]
    assert refused.tolist() == [[False, True, False, False, False]]


def test_limit_is_inclusive_and_uses_the_median_look():
    looks = [np.full((1, 5), v) for v in (0.05, 0.20, 0.90)]
    assert W.apply_wet_canopy(_state(), looks)[0][0, 0] == O.PLANT
    looks = [np.full((1, 5), v) for v in (0.05, 0.21, 0.90)]
    assert W.apply_wet_canopy(_state(), looks)[0][0, 0] == O.UNKNOWN


def test_missing_swir_is_never_read_as_wet():
    for looks in ([], [np.full((1, 5), np.nan)]):
        new, refused = W.apply_wet_canopy(_state(), looks)
        assert refused[0, :2].all() and not (new == O.PLANT).any()


def test_input_state_is_not_modified():
    s = _state(); W.apply_wet_canopy(s, [])
    assert (s == _state()).all()


def test_cell_swir_averages_plant_pixels_only():
    k = O.C.CELL_PX; plant = np.zeros((k, 2 * k), bool); plant[0, :2] = True
    swir = np.full(plant.shape, 0.5); swir[0, 0], swir[0, 1] = 0.1, 0.3
    f = O.SceneFields(plant=plant, seen=np.ones_like(plant), blocked={}, dark_artifact=np.zeros_like(plant), lake=np.ones_like(plant))
    out = W.plant_swir_cells(f, swir)
    assert abs(out[0, 0] - 0.2) < 1e-9 and np.isnan(out[0, 1])


def test_nothing_in_the_runtime_uses_it_yet():
    import pathlib
    root = pathlib.Path(W.__file__).parents[1]
    users = [p.name for p in root.rglob("*.py") if p.name != "wet_canopy.py" and "wet_canopy" in p.read_text()]
    assert users == []
