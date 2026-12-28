"""Biological CONSUMPTION contracts for specialist Brain states (provisional until each upstream Brain publishes).

Biological never calculates environmental truth. It validates what a specialist published, and anything it does not recognise,
cannot verify, or that is stale or only modelled becomes UNKNOWN. Ownership:
  * Depth owns environmental depth; Biological owns species depth PREFERENCE; Intelligence matches the two.
  * Vegetation owns the actual plant state; Biological owns species vegetation association.
  * Lake owns pool level, trend and (when published) tributary discharge; lake pool trend is NOT tributary discharge.
  * Water Temp owns temperature and trend; Clarity owns clarity.
Shapes follow the upstream sessions' own documents (Depth: docs/brains/depth/DEPTH_STATE_CONTRACT.md; Vegetation: proposed classes/tiers).
"""
from __future__ import annotations

import datetime as dt
import math

import features as ft

CONTRACTS_VERSION = "biological-input-contracts-v1"
UNKNOWN = "UNKNOWN"

# ---------------------------------------------------------------- Water Temp / Lake sanity
TEMP_F_RANGE = (28.0, 110.0)
# Water Temp `evidenceClass` (water-temp-state-v1; values `sensor` | `modeled`). Only `sensor` is a measurement Biological may use.
# Each field is gated on its OWN basis, because a sensor lake still publishes model values:
#   currentTempF needs evidenceClass `sensor` AND the per-reading `kind` `measured` (WaterTemperatureBrain stateKind: measured | modeled | unavailable);
#   trend24hF needs a trendBasis in WATER_TEMP_MEASURED_TREND_BASES. Water Temp publishes only `model:dailyChange(lakeLocal)` today (its `sensorTrend`
#   is a direction word with no magnitude), so the trend is always UNKNOWN until Water Temp publishes a measured basis and it is added here.
WATER_TEMP_MEASURED_CLASS = "sensor"
WATER_TEMP_MEASURED_KIND = "measured"
WATER_TEMP_MEASURED_TREND_BASES: tuple = ()
WATER_TEMP_MODELLED_INPUT = "MODELLED_INPUT"                       # modeled evidence class, modeled reading, or model trend basis
WATER_TEMP_EVIDENCE_MISSING = "EVIDENCE_CLASS_MISSING"             # no evidenceClass / kind / trendBasis: not known to be measured
WATER_TEMP_EVIDENCE_UNRECOGNISED = "EVIDENCE_CLASS_UNRECOGNISED"   # a value outside the Water Temp vocabulary
WATER_TEMP_CLASSES = ("sensor", "modeled")
WATER_TEMP_KINDS = ("measured", "modeled", "unavailable")
NOT_MEASURED = "NOT_MEASURED"                        # input slot status: published, but nothing in it is a measurement -> dependent features UNKNOWN
TREND_F_MAX = 25.0


def sane_temperature(current_f, trend_f) -> tuple:
    """(currentTempF, trend24hF) with implausible values dropped to None (a sensor/model fault is UNKNOWN, not a fish signal)."""
    cur = float(current_f) if isinstance(current_f, (int, float)) and not isinstance(current_f, bool) and TEMP_F_RANGE[0] <= current_f <= TEMP_F_RANGE[1] else None
    tr = float(trend_f) if isinstance(trend_f, (int, float)) and not isinstance(trend_f, bool) and abs(trend_f) <= TREND_F_MAX else None
    return cur, tr


def lake_trend(value) -> str:
    return value if value in ft.STAGE_TRENDS else UNKNOWN


# ---------------------------------------------------------------- Depth
DEPTH_EDGES_FT = (3.0, 6.0, 10.0)                     # the contour-share edges the Depth Brain can publish
M_TO_FT = 3.28084
# Biological depth classes in feet: LT_0_5M [0, 1.64) · M0_5_1_5 [1.64, 4.92) · M1_5_3 [4.92, 9.84) · GT_3M [9.84, inf)
DEPTH_CLASS_FT = {"LT_0_5M": (0.0, 0.5 * M_TO_FT), "M0_5_1_5": (0.5 * M_TO_FT, 1.5 * M_TO_FT), "M1_5_3": (1.5 * M_TO_FT, 3.0 * M_TO_FT), "GT_3M": (3.0 * M_TO_FT, float("inf"))}
MAX_DEPTH_STATE_AGE_H = 48.0
MAX_CLOCK_SKEW_H = 1.0
ZONE_SHIFT_ROUNDING_FT = 0.05                         # Depth publishes the zone shift to 0.1 ft
SHARE_SUM_TOLERANCE = 0.01                            # Depth rounds each share to 3 decimals


def _num(v):
    try:
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    except OverflowError:
        return None


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def normalize_depth(state: dict | None, now: dt.datetime) -> dict:
    """Depth Brain `sector-brain-depth-state-v1` -> {status, shares, sharesBasis, shift...}. Shares are used only when they are valid for the CURRENT level."""
    if not isinstance(state, dict) or state.get("stateSchema") != "sector-brain-depth-state-v1":
        return {"status": "NOT_PUBLISHED", "reason": "no recognised Depth state"}
    fr = _dict(state.get("freshness"))
    if fr.get("stale"):
        return {"status": "STALE", "reason": "Depth state reports itself stale"}
    gen = _dict(state.get("provenance")).get("generatedAt") or fr.get("generatedAt")
    try:
        age = (now - dt.datetime.fromisoformat(str(gen).replace("Z", "+00:00"))).total_seconds() / 3600.0
    except Exception:
        return {"status": "STALE", "reason": "no generatedAt"}
    if age < -MAX_CLOCK_SKEW_H:
        return {"status": "STALE", "reason": "generatedAt is in the future"}
    if age > MAX_DEPTH_STATE_AGE_H:
        return {"status": "STALE", "reason": f"state is {age:.0f} h old"}
    ed = _dict(state.get("effectiveDepth"))
    if ed.get("mode") not in ("shiftOnly", "zoned"):
        return {"status": "PUBLISHED", "mode": ed.get("mode", "unknown"), "shares": None, "sharesBasis": None, "reason": "effective depth is unknown/refused by the Depth Brain"}
    out = {"status": "DEGRADED" if ed.get("confidence") == "LOW" else "PUBLISHED", "mode": ed["mode"], "shiftFt": _num(ed.get("shiftFt")),
           "uncertaintyFt": _num(ed.get("uncertaintyFt")), "confidence": ed.get("confidence"), "resolvable": bool(ed.get("resolvable")),
           "shares": None, "sharesBasis": None}
    ez, rz = _dict(state.get("effectiveZones")), _dict(state.get("referenceZones"))
    if ez.get("available") is True:
        # Depth publishes {band: {lo, hi}} under `shares` and leaves out a band it cannot resolve (`withheldBands`): that band stays None here.
        # `dry` is reference surface now out of the water; it is never counted as any depth class.
        bands = _dict(ez.get("shares"))
        shares = {k: _bnd(bands.get(b)) for k, b in DEPTH_BANDS.items()}
        if any(v is not None for v in shares.values()) and sum(v[0] for v in shares.values() if v) <= 1.0 + SHARE_SUM_TOLERANCE:
            out["shares"], out["sharesBasis"] = shares, "effective"
            out["withheldBands"] = sorted(k for k, v in shares.items() if v is None)
            # While the pool is (or, within the uncertainty, may be) above the pool the bands are measured from, newly flooded ground 0 to
            # shift + uncertainty ft deep is in no published band. The shift is the bands' own: Depth measures it from the SURVEY pool, which can
            # differ from effectiveDepth.shiftFt (directory pool).
            zone_shift, unc = _num(ez.get("shiftFt")), out["uncertaintyFt"]
            if zone_shift is None or unc is None or not (math.isfinite(zone_shift) and math.isfinite(unc)):
                out["floodedToFt"] = float("inf")
            else:
                out["floodedToFt"] = max(0.0, zone_shift + abs(unc) + ZONE_SHIFT_ROUNDING_FT)
    elif ed.get("resolvable") is False and not ez.get("reason") and all(_share(rz.get(k)) is not None for k in ("shareUnder3Ft", "share3To6Ft", "share6To10Ft")):
        # the level is within the shift uncertainty of the reference pool, so the survey's reference shares still describe today (nothing is dry);
        # a stated refusal of the zones (unverified pool, incompatible datum, wrong rating pool) refuses the reference shares too
        u3, m36, m610 = (float(rz[k]) for k in ("shareUnder3Ft", "share3To6Ft", "share6To10Ft"))
        if u3 + m36 + m610 <= 1.0 + SHARE_SUM_TOLERANCE:
            deeper = max(0.0, 1.0 - (u3 + m36 + m610))
            out["shares"] = {"under3": (u3, u3), "3to6": (m36, m36), "6to10": (m610, m610), "deeper": (deeper, deeper)}
            out["sharesBasis"] = "reference(level not resolvably different)"
    return out


# our band key -> the key in Depth's effectiveZones.shares (brains/depth zones.effective_zones)
DEPTH_BANDS = {"under3": "under3", "3to6": "threeToSix", "6to10": "sixToTen", "deeper": "deeper"}


def _share(x):
    v = _num(x)
    return v if v is not None and 0.0 <= v <= 1.0 else None


def _bnd(x):
    """(lo, hi) from a published {lo, hi} share bound, or None when it is missing or not a share range."""
    lo, hi = (_share(x.get("lo")), _share(x.get("hi"))) if isinstance(x, dict) else (None, None)
    return (lo, hi) if lo is not None and hi is not None and lo <= hi else None


# Bands each Biological class can overlap. A class is a lower and upper bound because the classes straddle the 3/6/10 ft edges: only a band that lies
# wholly inside the class can raise the lower bound (deeper than 10 ft lies wholly inside GT_3M; no other band lies wholly inside a class).
DEPTH_CLASS_BANDS = {"LT_0_5M": (("under3",), ()),               # [0, 1.64) ft lies inside [0, 3)
                     "M0_5_1_5": (("under3", "3to6"), ()),       # [1.64, 4.92) ft straddles 3 ft
                     "M1_5_3": (("3to6", "6to10"), ()),          # [4.92, 9.84) ft straddles 6 ft
                     "GT_3M": (("6to10", "deeper"), ("deeper",))}


def depth_availability(depth: dict, depth_class: str) -> dict:
    """Bounds on the share of lake surface in a Biological depth class, from 3/6/10 ft contour shares: a LOWER and UPPER bound, never an interpolated
    point. UNKNOWN if the Depth Brain cannot support shares for today's level, or withholds a band the class needs. Effective shares are of the
    reference-pool surface (Depth's basis), so a class that newly flooded ground can reach is UNKNOWN while the pool is above the reference."""
    if depth.get("status") not in ("PUBLISHED", "DEGRADED") or not depth.get("shares"):
        return {"state": UNKNOWN, "reason": depth.get("reason") or "no depth shares valid for the current level"}
    if depth_class not in DEPTH_CLASS_BANDS:
        return {"state": UNKNOWN, "reason": f"unknown depth class {depth_class!r}"}
    if DEPTH_CLASS_FT[depth_class][0] < depth.get("floodedToFt", 0.0):
        return {"state": UNKNOWN, "reason": "the pool is above the reference level: newly flooded ground at this depth is not in Depth's shares"}
    over, inside = DEPTH_CLASS_BANDS[depth_class]
    missing = [b for b in over if depth["shares"].get(b) is None]
    if missing:
        return {"state": UNKNOWN, "reason": f"the Depth Brain withholds or lacks a usable bound for: {', '.join(missing)}"}
    return {"state": "BOUNDED", "lower": round(sum(depth["shares"][b][0] for b in inside), 4),
            "upper": round(min(1.0, sum(depth["shares"][b][1] for b in over)), 4), "basis": depth.get("sharesBasis"), "confidence": depth.get("confidence")}


# ---------------------------------------------------------------- Vegetation
VEG_CLASSES = ("EMERGENT", "FLOATING", "SUBMERGED", "FLOODED_TERRESTRIAL", "NONE_SIGNIFICANT", "SURFACE_REACHING_MIXED", "UNKNOWN")
# SURFACE_REACHING_MIXED = the Vegetation Brain's own broadType for plants that reach the surface but whose kind is NOT_CLASSIFIED. It is shallow
# vegetation, but it cannot be told apart from flooded terrestrial plants, so floodedVegetation is UNKNOWN for it (never FALSE).
VEG_SURFACE_CLASSES = ("SUBMERGED", "EMERGENT", "FLOATING", "SURFACE_REACHING_MIXED")
VEG_DENSITY = ("NONE", "SCATTERED", "MODERATE", "DENSE")
VEG_OBSERVED_TIERS = ("OBSERVED_SATELLITE", "OBSERVED_SURVEY")          # PRIOR_MAPPED / SEASONAL_EXPECTATION / POTENTIAL_HABITAT never count as presence
MAX_VEG_AGE_DAYS = 45.0                                                  # engineering default: an observation older than this is not "current"; not a biological threshold


def vegetation_habitat_state(cell: dict | None, habitat_class: str, now: dt.datetime, max_age_days: float = MAX_VEG_AGE_DAYS) -> dict:
    """TRUE / FALSE / UNKNOWN for `shallowVegetatedHabitat` or `floodedVegetation` from one Vegetation cell/segment. A model, prior, expectation or
    refusal is never presence; a stale observation is UNKNOWN."""
    if habitat_class not in ("shallowVegetatedHabitat", "floodedVegetation"):
        return {"state": UNKNOWN, "reason": f"{habitat_class} is not a vegetation-owned habitat class"}
    if not isinstance(cell, dict):
        return {"state": UNKNOWN, "reason": "no vegetation state published for this area"}
    cls, tier = cell.get("class"), cell.get("tier")
    if cls not in VEG_CLASSES or cls == "UNKNOWN":
        return {"state": UNKNOWN, "reason": "vegetation class unknown or unrecognised (refusal)"}
    if tier not in VEG_OBSERVED_TIERS:
        return {"state": UNKNOWN, "reason": f"evidence tier {tier!r} is not an observation"}
    try:
        age = (now - dt.datetime.fromisoformat(str(cell.get("observedAt")).replace("Z", "+00:00"))).total_seconds() / 86400.0
    except Exception:
        return {"state": UNKNOWN, "reason": "no observation date"}
    if age < 0 or age > max_age_days:
        return {"state": UNKNOWN, "reason": f"observation is {age:.0f} days old" if age >= 0 else "observation date in the future"}
    dens = cell.get("density")
    if cls == "NONE_SIGNIFICANT":
        return {"state": "FALSE", "reason": "observed clear of cover", "ageDays": round(age, 1), "confidence": cell.get("confidence")}
    if habitat_class == "floodedVegetation" and cls == "SURFACE_REACHING_MIXED":
        return {"state": UNKNOWN, "reason": "surface vegetation type is not classified: flooded terrestrial plants cannot be told apart", "ageDays": round(age, 1)}
    if habitat_class == "floodedVegetation":
        ok = cls == "FLOODED_TERRESTRIAL"
    else:
        ok = cls in VEG_SURFACE_CLASSES and dens not in (None, "NONE") and dens in VEG_DENSITY
    if cls in VEG_SURFACE_CLASSES and dens not in VEG_DENSITY and habitat_class == "shallowVegetatedHabitat":
        return {"state": UNKNOWN, "reason": "density missing or unrecognised"}
    return {"state": "TRUE" if ok else "FALSE", "class": cls, "density": dens, "surfaceTopped": cell.get("surfaceTopped"), "ageDays": round(age, 1), "confidence": cell.get("confidence"),
            "reason": f"{cls} {dens or ''} observed {age:.0f} d ago ({tier})".replace("  ", " ")}
