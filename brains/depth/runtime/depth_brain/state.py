"""DepthState builder: manifest candidate + Lake Brain state -> `/lakes/{k}/states/depth` payload (pure; no I/O).

Depth never reads raw level feeds and never computes a level. It reads Lake Brain's published `states/lake`
(currentElevationFt, datum, observationTime, sourceCapability, kind) and combines it with the audited, static
reference record. Unknown stays absent; every refusal carries reason codes."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from . import contract as C
from . import zones as Z
from . import rating as R
from . import own_curve as OC
from .datum import DatumAssessment, assess, normalize_datum
from .shift import LevelObservation, ReferencePool, ShiftResult, compute_shift


def _assessment_from_manifest(rec: dict) -> DatumAssessment:
    a = rec.get("datum") or {}
    return DatumAssessment(a.get("status", "UNKNOWN"), float(a.get("sigmaFt", 0.0)), float(a.get("conversionFt", 0.0)), list(a.get("reasons") or []))


def level_from_lake_state(ls: dict | None) -> LevelObservation | None:
    if not ls:
        return None
    return LevelObservation(
        elevation_ft=ls.get("currentElevationFt"), unit=ls.get("unit", "ft"), datum=ls.get("datum"),
        observed_at=C.parse_iso(ls.get("observationTime")), capability=ls.get("sourceCapability"), kind=ls.get("kind"),
        lake_difference_ft=ls.get("differenceFromNormalPoolFt"), seasonal_band=ls.get("seasonalBand"), source_fallback=bool(ls.get("sourceFallback")))


def reference_from_candidate(rec: dict) -> ReferencePool:
    r = rec.get("reference") or {}
    return ReferencePool(pool_ft=r.get("poolFt"), basis=r.get("basis"), confidence=C.norm_pool_conf(r.get("confidence")), datum=r.get("datum"),
                         datum_verified=bool(r.get("datumVerified")), source=r.get("source"), assessment=_assessment_from_manifest(rec), relative_scale_pool=r.get("relativeScalePoolFt"),
                         lake_pool_ft=r.get("lakeBrainPoolFt"))


def input_fingerprint(rec: dict, ls: dict | None, manifest_version: str) -> str:
    key = [rec.get("lakeId"), (rec.get("reference") or {}).get("poolFt"), (rec.get("datum") or {}).get("status"), manifest_version, C.BRAIN_VERSION,
           (ls or {}).get("observationTime"), (ls or {}).get("currentElevationFt"), (ls or {}).get("kind"), (ls or {}).get("sourceCapability")]
    if (rec.get("reference") or {}).get("basis") == "seriesMedian":          # the run-time reference is an input too (fullPool keys are unchanged)
        key += [(ls or {}).get("seasonalBand"), bool((ls or {}).get("sourceFallback"))]
    return hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:16]


def plan(published: dict | None, rec: dict, ls: dict | None, manifest_version: str) -> dict:
    """Orchestrator-facing: PUBLISH when the input fingerprint changed; page views never trigger recompute."""
    fp = input_fingerprint(rec, ls, manifest_version)
    if not published:
        return {"action": "PUBLISH", "reasons": ["no published Depth state"], "fingerprint": fp}
    if (published.get("provenance") or {}).get("inputFingerprint") != fp:
        return {"action": "PUBLISH", "reasons": ["input fingerprint changed (Lake Brain observation, reference, datum, manifest or Depth version)"], "fingerprint": fp}
    return {"action": "SKIP", "reasons": ["inputs unchanged"], "fingerprint": fp}


_REF_WORDS = {   # basis -> (what the reference is called, which depths the shift applies to)
    "fullPool": ("its reference pool", "depths measured at the reference pool"),
    "seriesMedian": ("its usual level for this time of year (this gauge's own seasonal median)", None),
    "lowWaterDatum": ("Low Water Datum (IGLD 1985)", "charted depths (referenced to Low Water Datum)"),
}


def _facts(res: ShiftResult, rec: dict) -> list[str]:
    if res.mode != "shiftOnly":
        return []
    s = res.shift_ft
    name, depths = _REF_WORDS.get(res.reference_basis or "fullPool", _REF_WORDS["fullPool"])
    if abs(s) < 0.05:
        move = f"at {name}"
    elif s < 0:
        move = f"{abs(s):.1f} ft below {name}"
    else:
        move = f"{s:.1f} ft above {name}"
    if depths is None:                                                   # seriesMedian: a level fact only, never a depth adjustment
        out = [f"The lake is {move} (+/- {res.sigma_ft:.1f} ft). This is a level fact only: it must not be applied to charted or contour depths, "
               f"which are referenced to a fixed elevation, not to this gauge's seasonal median."]
    else:
        out = [f"The lake is {move}; {depths} should be read as about {s:+.1f} ft (+/- {res.sigma_ft:.1f} ft). "
               f"This is a shift, not a measured depth for any particular spot."]
    if not res.resolvable:
        out.append("The shift is within the uncertainty of the reference and level inputs; treat it as unresolved.")
    return out


def _effective_zones(z, res, ref) -> dict:
    """Shift the zones relative to the SURVEY reference pool. The state's shift is against the directory pool; when the survey pool differs it is
    re-based (`shift_survey = shift + refPool - surveyPool`) - valid only if the survey pool is in the same datum as the Depth reference."""
    if z.reference_status != "VERIFIED" or z.reference_pool_ft is None:
        return Z.effective_zones(z, res.shift_ft, res.sigma_ft)            # withheld by zones.py (SURVEY_REFERENCE_POOL_UNVERIFIED)
    if z.kind in ("stage-area-rating", "own-image-curve"):                 # built at the Depth reference pool itself: no re-basing, the datum relationship was settled when the manifest was built
        if abs(z.reference_pool_ft - ref.pool_ft) > 1e-6:
            return {"available": False, "reason": "RATING_POOL_IS_NOT_THE_REFERENCE_POOL"}
        return Z.effective_zones(z, res.shift_ft, res.sigma_ft)
    sd, rd = normalize_datum(z.reference_pool_datum), normalize_datum(ref.datum)
    if sd is None or rd is None or sd != rd:
        return {"available": False, "reason": "SURVEY_REFERENCE_DATUM_NOT_COMPATIBLE"}
    return Z.effective_zones(z, res.shift_ft + (ref.pool_ft - z.reference_pool_ft), res.sigma_ft)


def _series_reference(lvl: LevelObservation | None, rec: dict) -> dict:
    """What the seriesMedian reference is and the run-time median it used (Lake Brain seasonalBand). Rules: contract.SERIES_MEDIAN_*."""
    b = (lvl.seasonal_band if lvl else None) or {}
    out = {"statistic": "median (p50) of this gauge's daily levels", "source": "lake-brain states/lake seasonalBand",
           "windowDays": C.SERIES_MEDIAN_WINDOW_DAYS, "minBasisYears": C.SERIES_MEDIAN_MIN_YEARS, "minSampleCount": C.SERIES_MEDIAN_MIN_SAMPLES}
    if b:
        out["band"] = {k: b.get(k) for k in ("p50", "basisYears", "windowDays", "sampleCount") if b.get(k) is not None}
    return out


def build_state(rec: dict, lake_state: dict | None, now: datetime, *, manifest_version: str = "unversioned", brain_version: str = C.BRAIN_VERSION,
                own_curves: dict | None = None) -> tuple[dict, dict]:
    """-> (state payload, meta). meta carries readiness / kind / stale for the publisher's fleet rows.
    own_curves: {lakeId: entry} of the NEW candidate release (own_image_curves.json); None for today's release, whose output it leaves unchanged."""
    lid = rec["lakeId"]
    ref = reference_from_candidate(rec)
    lvl = level_from_lake_state(lake_state)
    res = compute_shift(lvl, ref, now, (rec.get('levelSource') or {}).get('datum')) if rec.get("shiftPossible", False) else ShiftResult("unknown", reasons=["CANDIDATE_BLOCKED"] + list(rec.get("blockedReasons") or []))
    if rec.get("shiftPossible", False) and lake_state is None:
        res = ShiftResult("unknown", reasons=["LAKE_STATE_MISSING"])
    ok = res.mode == "shiftOnly"
    ev = rec.get("evidence") or {}
    tier = ev.get("tier", "UNKNOWN")

    eff = res.as_dict()
    eff["note"] = "shift of reference depths; absolute depth requires a reference depth that this record does not claim" if ok else "no shift defended"
    state: dict = {
        "lakeId": lid, "brainId": C.BRAIN_ID, "slot": C.SLOT, "schemaVersion": C.SCHEMA_VERSION, "stateSchema": C.STATE_SCHEMA,
        "kind": "observed" if ok else "unavailable",
        "reference": {k: v for k, v in {
            "referencePoolFt": ref.pool_ft, "referencePoolBasis": ref.basis, "referencePoolConfidence": ref.confidence,
            "referencePoolDatum": ref.datum, "referencePoolSource": ref.source,
            "referenceMeaning": (C.REFERENCE_BASES.get(ref.basis) if ref.basis in C.NEW_REFERENCE_BASES else None),
            "seriesMedian": (_series_reference(lvl, rec) if ref.basis == "seriesMedian" else None),
            "datumAssessment": (ref.assessment.as_dict() if ref.assessment else None)}.items() if v is not None},
        "effectiveDepth": eff,
        "coverage": {k: v for k, v in {
            "sourceTier": tier, "researchTier": ev.get("researchTier"), "evidenceKind": ev.get("kind", "unknown"),
            "depthEvidence": ("none: lake-level stage-area (hypsometry) only" if ev.get("hypsometryOnly") else ev.get("bestSource")),
            "contourCoverage": ev.get("coverage"), "knownAreaShare": ev.get("coverage"),
            "unknownAreaShare": (round(1 - ev["coverage"], 3) if ev.get("coverage") is not None else None),
            "contourIntervalFt": ev.get("intervalFt"), "surveyYear": ev.get("surveyYear")}.items() if v is not None},
    }
    if lvl is not None and lvl.elevation_ft is not None:
        state["level"] = {k: v for k, v in {
            "currentElevationFt": lvl.elevation_ft, "datum": normalize_datum(lvl.datum) or lvl.datum,
            "observedAt": C.iso(lvl.observed_at) if lvl.observed_at else None, "sourceCapability": lvl.capability,
            "levelDeltaFromReferenceFt": (round(res.shift_ft, 2) if ok else None),
            "sourceBrain": "lake-brain", "lakeBrainDifferenceFromNormalPoolFt": lvl.lake_difference_ft,
            "lakeBrainGuideFt": (lake_state or {}).get("guideFt"), "lakeBrainDifferenceFromGuideFt": (lake_state or {}).get("differenceFromGuideFt"),
            "sourceBrainVersion": ((lake_state or {}).get("provenance") or {}).get("brainVersion")}.items() if v is not None}

    # Contour zones: only for tier A/B/C lakes whose manifest carries supported cumulative shares.
    zr = rec.get("referenceZones")
    zones_withheld = ref.basis != "fullPool"                                  # zones are defined at full pool: never shifted from a median or the LWD
    if zones_withheld:
        zr = None
    own = bool(zr) and zr.get("kind") == OC.KIND
    if own and (own_curves is None or OC.check_curve(own_curves.get(lid), zr.get("referencePoolFt"))[0] is None):
        zr = None                                                           # an own-curve record needs its own, valid curve from the same release: else no answer
    if zr and ok and (tier in ("A", "B", "C") or own):
        kind_z = zr.get("kind", "contour")
        curve = R.load_curves().get(lid) if kind_z == "stage-area-rating" else (own_curves.get(lid) if own else None)
        if kind_z == "stage-area-rating" and (curve is None or curve.get("poolFt") != zr.get("referencePoolFt")):
            zr = None                                                       # the manifest names a rating this build does not carry: no zones, never a guess
    if zr and ok and (tier in ("A", "B", "C") or own):
        z = Z.ReferenceZones({float(k): v for k, v in zr["cumulative"].items()}, zr.get("intervalFt"), zr.get("coverage"), tier, zr.get("source", "?"),
                             zr.get("surveyYear"), zr.get("referencePoolFt"), zr.get("referencePoolDatum"), zr.get("referenceStatus", "UNVERIFIED"), zr.get("flags") or [],
                             curve=curve, kind=kind_z)
        state["referenceZones"] = {"evidenceKind": kind_z, "tier": tier, "source": z.source, **Z.reference_state(z),
                                   "support": ({"contourIntervalFt": z.interval_ft, "coverage": z.coverage, "surveyYear": z.survey_year} if kind_z == "contour" else
                                               {"protocol": OC.PROTOCOL, "knownLevelsFt": (zr.get("ownCurve") or {}).get("knownLevelsFt"),
                                                "imagesPerLevel": sorted([float(x), n] for x, n in ((curve or {}).get("imagesPerLevel") or {}).items()), "imageYears": (curve or {}).get("imageYears")} if own else
                                               {"ratingEffectiveDate": (zr.get("rating") or {}).get("effectiveDate"), "ratingVintageKnown": (zr.get("rating") or {}).get("vintageKnown"),
                                                "ratingId": (zr.get("rating") or {}).get("id")}),
                                   "basis": ("share of the surveyed surface at the survey reference pool" if kind_z == "contour" else
                                             "share of the pool surface dry at a level, from the lake's own dated satellite images (how much, never where)" if own else
                                             "share of the reference-pool surface from the operator's elevation-area rating (how much, never where)")}
        eff_z = _effective_zones(z, res, ref)
        state["effectiveZones"] = eff_z
        if eff_z.get("available"):
            eff["mode"] = "zoned"
    if ok:
        state["facts"] = _facts(res, rec)

    limitations = ["Depth Brain is SHADOW / internal: no customer surface consumes this state.",
                   "A shift is not an absolute depth. Reference depths exist only where real contour evidence is listed under coverage."]
    if not ok:
        limitations.append("No shift is published for this lake this run (see effectiveDepth.reasons).")
    lic = rec.get("licence") or {}
    licence_blocked = tier in ("A", "B", "C") and lic.get("customerDerivedMetricsAllowed") == "false"
    if licence_blocked:
        limitations.append("Contour source terms do not (yet) permit customer-facing derived numbers: internal / shadow use only.")
    own_zoned = own and "referenceZones" in state
    if own_zoned:
        limitations.append(f"Dry shares come from this lake's own satellite images at known levels ({OC.PROTOCOL}): they say how much of the pool surface is dry, "
                           "never where or how deep a spot is, and only between the levels those images covered.")
    if tier in ("D", "UNKNOWN") and not own_zoned:
        limitations.append("No measured or contour depth evidence for this lake: depth zones, flats and drop-offs are unknown, and modeled bathymetry is not used.")
    if ref.basis == "seriesMedian":
        limitations.append("The reference is this gauge's own seasonal median, not full pool: the shift says how far the lake is from its usual level for this time of year.")
    elif ref.basis == "lowWaterDatum":
        limitations.append("The reference is the Great Lakes Low Water Datum (chart datum, IGLD 1985), not full pool.")
    if zones_withheld:
        limitations.append("Depth zones are withheld: they are defined at full pool and this lake's reference is not a full-pool elevation.")
    assumed = [k for k in res.sigma_parts if k in C.SIGMA_ASSUMED] if ok else []
    if assumed:
        limitations.append(f"Uncertainty components ({', '.join(assumed)}) are research estimates, not instrument specifications.")
    state["limitations"] = limitations

    stale_input = (lake_state or {}).get("freshness", {}).get("stale") is True
    evidence_stale = (res.evidence_stale or stale_input) if ok else True
    fresh = {"generatedAt": C.iso(now), "refreshReason": "scheduled", "stale": False, "evidenceStale": bool(evidence_stale)}
    if lvl is not None and lvl.observed_at is not None:
        fresh["sourceObservationAt"] = C.iso(lvl.observed_at)
    reasons = []
    if res.evidence_stale:
        reasons.append(f"Lake Brain level observation is {res.level_age_hours:.1f} h old (> {C.LEVEL_FRESH_HOURS:g} h)")
    if stale_input:
        reasons.append("Lake Brain state is flagged stale")
    if not ok:
        reasons.append("no defended shift: " + ", ".join(res.reasons))
    if reasons:
        fresh["staleReasons"] = reasons
    state["freshness"] = fresh

    flags = list(res.flags)
    if licence_blocked:
        flags.append("contourLicenceInternalOnly")
    if not ok:
        flags.append("shiftUnavailable")
    datum_prov = {k: v for k, v in {
        "status": (rec.get("datum") or {}).get("status"), "confidence": (rec.get("datum") or {}).get("evidenceConfidence") or ("high" if (rec.get("datum") or {}).get("status") in ("SAME_SOURCE", "SAME_DATUM", "SAME_SERIES") else None),
        "basis": (rec.get("datum") or {}).get("basis"), "evidenceUrls": (rec.get("datum") or {}).get("evidenceUrls")}.items() if v}
    lic = rec.get("licence") or {}
    state["provenance"] = {
        "brainId": C.BRAIN_ID, "brainVersion": brain_version, "modelVersion": C.MODEL_ID,
        "processingVersion": f"{C.MODEL_ID} @ manifest {manifest_version}", "generatedAt": C.iso(now),
        "sources": [{"sourceType": "brainState", "sourceId": "lake-brain/states/lake", "lastObservationAt": fresh.get("sourceObservationAt")},
                    {"sourceType": "referencePool", "sourceId": ref.source or "engine-directory:fullPoolFt"}],
        "inputAgeHours": (round(res.level_age_hours, 2) if res.level_age_hours is not None else None),
        "readiness": None, "qualityFlags": flags, "validationRef": "/validation/depth",
        "inputFingerprint": input_fingerprint(rec, lake_state, manifest_version)}
    if datum_prov:
        state["provenance"]["datumEvidence"] = datum_prov
    if lic and lic.get("customerDerivedMetricsAllowed") not in (None, "n/a"):
        state["provenance"]["licence"] = {"classes": lic.get("classes"), "customerDerivedMetricsAllowed": lic.get("customerDerivedMetricsAllowed")}
    else:
        state["provenance"]["licence"] = {"contourData": "none used", "note": "shift-only state: level from the Lake Brain state (operator feed) and the directory reference pool; no third-party depth/contour data is involved"}
    if state["provenance"]["inputAgeHours"] is None:
        del state["provenance"]["inputAgeHours"]

    if ok:
        readiness = "DEGRADED" if evidence_stale else "CALIBRATION"
    elif not rec.get("shiftPossible", False):
        readiness = "BLOCKED"
    else:
        readiness = "DEGRADED"
    state["provenance"]["readiness"] = readiness
    meta = {"readiness": readiness, "kind": state["kind"], "stale": bool(evidence_stale), "mode": eff["mode"], "tier": tier,
            "shiftFt": (round(res.shift_ft, 2) if ok else None), "reasons": list(res.reasons)}
    return state, meta


def brain_plan(published_fingerprints: dict, manifest: dict, lake_states: dict, published_registry_version: str | None = None) -> dict:
    """Brain-level orchestrator verdict (contract section 11): PUBLISH when any evaluable lake's input fingerprint changed, a lake lost/gained a state,
    or the Depth version changed; else SKIP. Pure; reads nothing. Not registered with the orchestrator (shadow)."""
    mv = manifest.get("manifestVersion", "unversioned")
    reasons, changed = [], []
    if published_registry_version != C.BRAIN_VERSION:
        reasons.append(f"Depth version {published_registry_version!r} -> {C.BRAIN_VERSION!r}")
    for rec in manifest["candidates"]:
        lid = rec["lakeId"]
        ls = lake_states.get(lid)
        if ls is None and rec.get("rollout") != "PILOT_VERIFIED" and lid not in published_fingerprints:
            continue                                            # never evaluated and nothing to evaluate
        if published_fingerprints.get(lid) != input_fingerprint(rec, ls, mv):
            changed.append(lid)
    if changed:
        reasons.append(f"{len(changed)} lake(s) with a changed input fingerprint")
    return {"action": "PUBLISH" if reasons else "SKIP", "reasons": reasons or ["inputs unchanged"], "lakes": sorted(changed)}
