"""Water-first rule on made-up cells."""
import os

import numpy as np

from vegetation_brain import observer as O
from vegetation_research import water_first as W

P, N, U = O.PLANT, O.NO_PLANT, O.UNKNOWN


def test_dark_before_the_season_is_kept_and_bright_becomes_unknown():
    state = np.array([[P, P, P]])
    out, refused = W.apply_water_first(state, [np.array([[0.01, 0.08, 0.20]])])
    assert out.tolist() == [[P, P, U]] and refused.tolist() == [[False, False, True]]
    assert state.tolist() == [[P, P, P]]


def test_cells_that_were_not_plant_never_change():
    state = np.array([[N, U]])
    out, refused = W.apply_water_first(state, [np.array([[0.30, 0.01]])])
    assert out.tolist() == [[N, U]] and not refused.any()


def test_missing_evidence_refuses():
    state = np.array([[P, P]])
    assert W.apply_water_first(state, [])[0].tolist() == [[U, U]]
    assert W.apply_water_first(state, [np.array([[np.nan, 0.02]])])[0].tolist() == [[U, P]]


def test_one_dark_look_does_not_let_a_tree_through():
    looks = [np.array([[v]]) for v in (0.02, 0.30, 0.30)]
    assert W.apply_water_first(np.array([[P]]), looks)[0].tolist() == [[U]]


def test_one_bright_or_unclear_look_does_not_hide_a_plant():
    for odd in (0.50, np.nan):
        looks = [np.array([[v]]) for v in (0.02, odd, 0.03)]
        assert W.apply_water_first(np.array([[P]]), looks)[0].tolist() == [[P]]


def test_the_limit_is_the_one_measured():
    assert W.apply_water_first(np.array([[P, P]]), [np.array([[0.08, 0.081]])])[0].tolist() == [[P, U]]


def test_the_runtime_does_not_import_the_rule():
    root = os.path.dirname(O.__file__)
    assert os.path.exists(os.path.join(root, "wet_canopy.py"))
    for folder, _, files in os.walk(root):
        for f in files:
            if f.endswith(".py"):
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    assert "water_first" not in fh.read(), f
