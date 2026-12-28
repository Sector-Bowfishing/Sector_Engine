"""Wet-canopy rule (R2 of preregistration A7; OFFLINE, pure numpy). NOT wired into any run, publish or shared path.

Plants standing in water reflect little short-wave infrared, because the water under and between them absorbs it. Plants on exposed ground
reflect much more. A plant cell whose plant pixels are too bright in B11 is therefore not trusted as AQUATIC vegetation: it becomes UNKNOWN.
It never becomes NO_PLANT, and a cell that was not PLANT is never changed.

The limit was chosen on consumed development lakes by the rule fixed in A7 before scoring. It is NOT validated."""
from __future__ import annotations

import warnings

import numpy as np

from . import contract as C
from . import observer as O

WET_CANOPY_MAX_SWIR = 0.20


def plant_swir_cells(fields: O.SceneFields, swir: np.ndarray, cell_px: int = C.CELL_PX) -> np.ndarray:
    """Mean B11 reflectance of each cell's plant pixels in one scene; NaN where the scene has no plant pixel there."""
    n = O._blocks(fields.plant, cell_px).sum(axis=(1, 3))
    s = O._blocks(np.where(fields.plant, swir, 0.0), cell_px).sum(axis=(1, 3))
    return np.where(n > 0, s / np.maximum(n, 1), np.nan)


def apply_wet_canopy(state: np.ndarray, scene_swir: list, limit: float = WET_CANOPY_MAX_SWIR) -> tuple[np.ndarray, np.ndarray]:
    """-> (new state, refused mask). `scene_swir`: plant_swir_cells of the scenes the observation used. A plant cell with no SWIR evidence
    is refused as well: missing evidence is never read as wet."""
    plant = state == O.PLANT
    if scene_swir:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)                       # all-NaN cells are handled below
            med = np.nanmedian(np.stack(scene_swir), axis=0)
        wet = np.isfinite(med) & (med <= limit)
    else:
        wet = np.zeros(state.shape, bool)
    refused = plant & ~wet
    out = state.copy()
    out[refused] = O.UNKNOWN
    return out, refused
