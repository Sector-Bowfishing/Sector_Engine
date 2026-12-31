"""Water-first rule (preregistration A12; DEVELOPMENT, research only). NOT imported by the runtime, a run, a publish or a shared path.

Floating plants die back, so before they grow the same spot looks like open water in short-wave infrared (B11). Trees and dry land stay bright.
A PLANT cell is kept only if its median B11 over the pre-season looks is dark. Otherwise it becomes UNKNOWN, never NO_PLANT, and a cell that was
not PLANT is never changed. It only works where plants die back: in the mild-winter Sacramento Delta it hides most real plants as well.

The caller picks the looks: the clearest ones between 20 October and 20 May before the survey summer. A12 lists what was used in each area.
The limit was seen on every development area before it was written down. It is NOT validated."""
from __future__ import annotations

import warnings

import numpy as np
from vegetation_brain import observer as O

WATER_FIRST_MAX_SWIR = 0.08


def apply_water_first(state: np.ndarray, preseason_swir: list, limit: float = WATER_FIRST_MAX_SWIR) -> tuple[np.ndarray, np.ndarray]:
    """-> (new state, refused mask). `preseason_swir`: cell-mean B11 reflectance of each pre-season look, NaN where not clear.
    A plant cell with no clear pre-season look is refused too: missing evidence is never read as water."""
    plant = state == O.PLANT
    if preseason_swir:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)                       # all-NaN cells are handled below
            med = np.nanmedian(np.stack(preseason_swir), axis=0)
        water = np.isfinite(med) & (med <= limit)
    else:
        water = np.zeros(state.shape, bool)
    refused = plant & ~water
    out = state.copy()
    out[refused] = O.UNKNOWN
    return out, refused
