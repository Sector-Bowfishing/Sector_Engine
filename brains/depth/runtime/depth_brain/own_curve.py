"""A lake's own-image curve (DEPTH-OWN-CURVE-1, attempt 3, PASS 2027-01-01) as depth-share knowledge: the NEW, candidate Depth release.

The curve is built offline (research/tools/depth_research/own_curve_release.py) from the lake's own Sentinel-2 images on days with a known level,
at pool and about 1.5, 6 and 12 ft down, exactly as the passed test built it: straight lines between the step medians
[[feet below pool, dry share of the pool surface], ...], the first point at pool. It answers the same question as an operator's area table
(rating.py): the share S(x) of the pool surface that is dry when the level stands x ft below pool. How much, never where.

The test's refusal rules, unchanged (the builder applies them; `check_curve` re-checks what it can on load and fails closed):
  - fewer than MIN_STEPS known levels, the pool counted (a bend cannot be found from two)          -> no curve
  - under MIN_RISE_PER_FT of the pool surface drying per foot, pool to lowest step ("too steep")   -> no curve
  - a lake with only an outline whose satellite pool area is over FLAG_AREA_DIFF off it             -> no curve (builder)
  - a level outside the curve's own known levels (x not strictly between its first and last point) -> no answer for that level
One refusal is NOT the test's. It was added on 2027-01-02, after the result was known, and was not tested:
  - a known level that reads less dry than the one above it (a falling lake cannot get wetter)     -> no curve
It can only take answers away. The test read one such lake (Lake Martin AL), so MEASURED still counts it and is never recomputed without it.
Nothing is extrapolated, smoothed or retuned. Pure: no I/O, no clock."""
from __future__ import annotations

import math

SCHEMA = "depth-own-image-curves-v1"
PROTOCOL = "DEPTH-OWN-CURVE-1"
KIND = "own-image-curve"

# Locked in DEPTH-OWN-CURVE-1.protocol.json (measure.minSteps, measure.minRisePerFt, marks.flagAreaDiff, marks.toleranceAbs); a test holds them equal.
MIN_STEPS = 3
MIN_RISE_PER_FT = 0.005
FLAG_AREA_DIFF = 0.25
SHARE_TOLERANCE_ABS = 0.13
# What the counted run measured (DEPTH-OWN-CURVE-1.result.json primary.feet): reported beside every answer, never used to decide one.
MEASURED = {"maeFt": 0.40, "range95Ft": [0.25, 0.60], "lakesRead": 17, "lakesTried": 31, "pairs": 45,
            "record": "Sector_Engine#446 (DEPTH-OWN-CURVE-1 result)"}

# Why a lake or a level gets no answer (machine codes).
NO_CURVE = "NO_OWN_CURVE"
TOO_FEW_KNOWN_LEVELS = "OWN_CURVE_TOO_FEW_KNOWN_LEVELS"
TOO_STEEP = "OWN_CURVE_SHORE_TOO_STEEP"
DIPS = "OWN_CURVE_DIPS"
MALFORMED = "OWN_CURVE_MALFORMED"
POOL_MISMATCH = "OWN_CURVE_POOL_IS_NOT_THE_REFERENCE_POOL"
OUTSIDE = "LEVEL_OUTSIDE_OWN_CURVE"


def _points(entry: dict | None) -> list | None:
    pts = (entry or {}).get("curve")
    if not isinstance(pts, list) or not pts:
        return None
    out = []
    for p in pts:
        if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in p)):
            return None
        out.append((float(p[0]), float(p[1])))
    return out


def too_steep(points: list) -> bool:
    """The test's rule, on the same numbers: the curve rises less than MIN_RISE_PER_FT per foot from its first point (pool) to its last."""
    (x0, y0), (x1, y1) = points[0], points[-1]
    return y1 - y0 < MIN_RISE_PER_FT * (x1 - x0)


def dips(points: list) -> bool:
    """Some known level reads a smaller dry share than the level above it. No margin: a margin would be a number chosen after seeing the result."""
    return any(b[1] < a[1] for a, b in zip(points, points[1:]))


def check_curve(entry: dict | None, pool_ft: float | None) -> tuple[list | None, str]:
    """(points, "ok") or (None, reason). Fails closed on anything the builder should never have written."""
    if not entry:
        return None, NO_CURVE
    pts = _points(entry)
    if pts is None or any(b[0] <= a[0] for a, b in zip(pts, pts[1:])):
        return None, MALFORMED
    if len(pts) < MIN_STEPS:
        return None, TOO_FEW_KNOWN_LEVELS
    if too_steep(pts):
        return None, TOO_STEEP
    if dips(pts):
        return None, DIPS
    if pool_ft is None or not isinstance(entry.get("poolFt"), (int, float)) or abs(float(entry["poolFt"]) - float(pool_ft)) > 1e-6:
        return None, POOL_MISMATCH
    return pts, "ok"


def inside(points: list, x: float) -> bool:
    """The test's level rule: a level is answered only strictly between the curve's first and last known level."""
    return points[0][0] < x < points[-1][0]


def share_at(points: list, x: float) -> float | None:
    """S(x) on the lake's own curve: straight lines between its points (research on_curve), None outside its known levels."""
    if not inside(points, x):
        return None
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return None                                                              # unreachable: x < last point


def share_bounds(points: list, x: float) -> tuple[float, float]:
    """For zones.effective_zones: (0, 0) at or above pool (nothing below the pool surface is dry), the exact share inside the curve, and (0, 1),
    i.e. unknown, anywhere else. Unknown is never narrowed towards a guess, so a band that needs it is withheld."""
    if x <= 0:
        return 0.0, 0.0
    s = share_at(points, x)
    return (s, s) if s is not None else (0.0, 1.0)


def cumulative_at(points: list, edges=(3.0, 6.0, 10.0)) -> dict:
    """S at the edges the curve answers (strictly inside its known levels)."""
    return {x: round(share_at(points, x), 4) for x in edges if inside(points, x)}


def reference_zones(entry: dict, pool_ft: float) -> tuple[dict | None, str]:
    """-> (candidate referenceZones record, "ok") or (None, reason). Built by the offline builder into the new release's candidate records."""
    pts, why = check_curve(entry, pool_ft)
    if pts is None:
        return None, why
    return {"kind": KIND, "cumulative": {f"{k:g}": v for k, v in cumulative_at(pts).items()}, "intervalFt": None, "coverage": 1.0,
            "source": f"the lake's own Sentinel-2 images at known levels ({PROTOCOL})", "referenceStatus": "VERIFIED", "referencePoolFt": float(pool_ft),
            "ownCurve": {"knownLevelsFt": [round(p[0], 3) for p in pts], "protocol": PROTOCOL},
            "note": "shares of the pool surface dry at a level, from the lake's own dated images (how much, never where)"}, "ok"
