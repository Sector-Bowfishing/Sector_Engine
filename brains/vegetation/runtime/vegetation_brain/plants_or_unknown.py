"""The smaller Vegetation version: plants away from shore, or UNKNOWN (pure; no I/O). Reached only through `run.py --dry-run --scene-input`.

A view of the unchanged pixel observer's result. A lake is PRESENT or UNKNOWN; it is never NOT_OBSERVED, because the shore band and plants the
detector misses are not covered by a clear look at the middle of a lake. The observer itself, its thresholds and its cells are not changed here.

What it may say: surface-reaching plants away from shore, type NOT classified. The detector does not separate floating from emergent plants, so
nothing here says "floating". NOT validated: the sealed test of this detector (preregistration A10) failed gate (a)."""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from . import contract as C
from . import observer as O

ABSENCE_NOT_CLAIMED = "ABSENCE_NOT_CLAIMED"
NOTE = "plants-or-unknown view: only plants away from shore are reported; UNKNOWN does not mean the lake has no plants"
CELL_KM2 = (C.CELL_PX * C.PX_M) ** 2 / 1e6


def plants_or_unknown(obs: O.LakeObservation) -> O.LakeObservation:
    """-> a copy whose `state` cells are PLANT, UNKNOWN or OUTSIDE and whose presence is PRESENT or UNKNOWN. The input is not modified.
    Every lake that was looked at but is not PRESENT gets one reason, so the reason does not pass on the detector's own "none seen"."""
    presence, why = O.presence(obs)
    if presence != "PRESENT" and obs.cells is not None:
        presence, why = "UNKNOWN", ABSENCE_NOT_CLAIMED
    present = presence == "PRESENT"
    state = None
    if obs.state is not None:
        state = np.where(obs.state == O.NO_PLANT, np.int8(O.UNKNOWN), obs.state)
        if not present:                                             # a few plant cells below the presence rule are not a claim either
            state = np.where(state == O.PLANT, np.int8(O.UNKNOWN), state)
    out = replace(obs, cells=None, state=state, plant_cells=obs.plant_cells if present else None, read_cells=None, notes=[*obs.notes, NOTE])
    out.shared_presence = (presence, why)                           # observer.presence() and the state builder take the decision from here
    out.observed_area_km2 = obs.plant_cells * CELL_KM2 if present else None
    return out
