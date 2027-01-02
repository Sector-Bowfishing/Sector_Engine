"""Build Depth's NEW candidate knowledge release from DEPTH-OWN-CURVE-1 (attempt 3, PASS 2027-01-01): each lake's own-image curve (offline only).

Each lake's curve comes from its own Sentinel-2 images on days with a known level, at pool and the calibration steps (1.5, 6, 12 ft down), built by
the pinned research code itself (own_curve.measure_lake, unchanged and hash-pinned by the protocol). The release curve uses the images of ALL
years: measure_lake is given one extra image with no level, a copy of an at-pool image dated in a year no image has, so no calibration image is
left out, and the curve recorded for it is the lake's all-years curve. The copy changes nothing else: the pool surface, open water and every
calibration image are found from the calibration images alone. Its own reading is thrown away.

Every refusal rule of the passed test applies unchanged, and a refused lake is listed with its reason and gets no answer from the release:
  fewer than 3 at-pool images, too little always-wet water, fewer than 3 known levels with the pool, a shore too steep (under 0.5% of the pool
  surface drying per foot), and, at a lake with only an outline, a satellite pool area over 25% off it. Counted (test) steps never calibrate.
One refusal was added after the test (2027-01-02) and only takes answers away: a curve that dips, i.e. a lower level reads less dry than a higher one
(the reader's check_curve, OWN_CURVE_DIPS).

Reads only local files (the images already kept in the research home, the protocol and the current candidate manifest). No download, no cost.

  python -m depth_research.own_curve_release build --images DIR --out NEW_DIR --release-id depth-knowledge-own-curve-candidate-YYYY-MM-DD.N

The release goes into NEW_DIR (outside the repository), never into the packaged release: Depth keeps one packaged release (BR-11) until a
reviewed change adopts this one. Check it with `run.py --dry-run --own-curve-release NEW_DIR --allow-unapproved-release`.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys

from depth_research import dated_image as D
from depth_research import own_curve as O

RUNTIME = os.path.join(D.REPO, "brains", "depth", "runtime")
PROBE = "__release_probe__"
PROBE_DATE = "0000-01-01"                  # a year no image has: no calibration image is left out of the probe's curve
DATUMS = ("SAME_SOURCE", "SAME_DATUM")     # the protocol's selection.datumStatus

# measure_lake's own words for the refusals that come before any curve (own_curve.py, pinned).
BEFORE_CURVE = (("at-pool images", "OWN_CURVE_TOO_FEW_POOL_IMAGES"), ("too little always-wet water", "OWN_CURVE_TOO_LITTLE_OPEN_WATER"))


def _runtime():
    if RUNTIME not in sys.path:
        sys.path.insert(0, RUNTIME)
    from depth_brain import own_curve as OC
    return OC


def calibration(images: list, p: dict, pool_ft: float) -> list:
    """Only images at pool and at the calibration steps, with their level as feet below pool (own_curve.blind). Counted steps never calibrate."""
    steps = {0.0, *map(float, p["calibrateFt"])}
    return [i for i in O.blind(images, p, pool_ft) if float(i["step"]) in steps and "level" in i]


def lake_curve(outline, images: list, pool_ft: float, p: dict, pad: int) -> dict:
    """-> {"curve": [[ft below pool, dry share], ...], ...} or {"noAnswer": reason}. `images`: this lake's images with level and step."""
    m = p["measure"]
    cal = calibration(images, p, pool_ft)
    pools = sorted((i for i in cal if float(i["step"]) == 0.0), key=lambda i: i["id"])
    for src in pools:                                                           # the first at-pool image that measure_lake keeps serves as the probe
        probe = {k: v for k, v in src.items() if k not in ("level", "down")}
        probe.update(id=PROBE, date=PROBE_DATE, step=0)
        out = O.measure_lake(outline, cal + [probe], m, pad)
        for words, code in BEFORE_CURVE:
            if words in str(out.get("why", "")):
                return {"noAnswer": code, "why": out["why"]}
        rec = next((i for i in out["images"]["primary"] + out.get("rampGap", {}).get("primary", []) if i["id"] == PROBE), None)
        mine = [why for i, why in out["dropped"] if i == PROBE]
        if rec is not None:
            dropped = {i for i, _ in out["dropped"]}
            used = [i for i in cal if i["id"] not in dropped]
            per = {f"{float(s):g}": n for s, n in out["goodImages"].items() if float(s) in {float(x) for x in rec["steps"]}}
            per["0"] = per.get("0", 1) - 1                                      # the probe is not an image of the lake
            return {"curve": [[float(x), float(y)] for x, y in rec["curve"]], "stepsFt": [float(s) for s in rec["steps"]], "poolKm2": round(out["poolKm2"], 4),
                    "imagesPerLevel": per, "imageYears": sorted({i["date"][:4] for i in used})}
        if any("too steep" in w for w in mine):
            return {"noAnswer": "OWN_CURVE_SHORE_TOO_STEEP"}
        if not mine:                                                            # kept, yet no curve: too few good images at pool, or fewer than 3 known levels with it
            if int(out.get("goodImages", {}).get("0", 1)) - 1 < m["minPoolImages"]:    # the probe is not an image of the lake
                return {"noAnswer": "OWN_CURVE_TOO_FEW_POOL_IMAGES", "why": "too few at-pool images pass the image rules"}
            return {"noAnswer": "OWN_CURVE_TOO_FEW_KNOWN_LEVELS"}
    return {"noAnswer": "OWN_CURVE_TOO_FEW_POOL_IMAGES", "why": "no at-pool image passes the image rules"}


def pool_area_rule(entry: dict, reference: dict, p: dict) -> dict:
    """The protocol's pool-area rule: over flagAreaDiff off a table flags the lake; over it off an outline alone gives no answer."""
    if "curve" not in entry:
        return entry
    off = abs(entry["poolKm2"] / reference["km2"] - 1)
    entry = dict(entry, poolArea={"satelliteKm2": entry["poolKm2"], "referenceKm2": reference["km2"], "from": reference["from"]})
    if off > p["marks"]["flagAreaDiff"]:
        if reference["from"] == "outline":
            return {"noAnswer": "OWN_CURVE_POOL_AREA_DOUBTFUL", "poolArea": entry["poolArea"]}
        entry["flagged"] = "pool area over 25% off the operator's table"
    return entry


def release_docs(entries: dict, base_candidates: dict, p: dict, manifest_version: str) -> tuple[dict, dict]:
    """(candidates.json, own_image_curves.json) of the new release: only lakes with a curve that fits their candidate record."""
    OC = _runtime()
    by_id = {c["lakeId"]: c for c in base_candidates["candidates"]}
    lakes, no, cands = {}, {}, []
    for k, e in sorted(entries.items()):
        rec = by_id.get(k)
        if "curve" not in e:
            no[k] = e["noAnswer"]
            continue
        if rec is None:
            no[k] = "NOT_IN_CANDIDATE_MANIFEST"
            continue
        ref = rec.get("reference") or {}
        if ref.get("basis") != "fullPool" or (rec.get("datum") or {}).get("status") not in DATUMS or not rec.get("shiftPossible"):
            no[k] = "CANDIDATE_REFERENCE_NOT_A_VERIFIED_FULL_POOL"
            continue
        entry = {"poolFt": float(ref["poolFt"]), "protocol": OC.PROTOCOL, **{x: y for x, y in e.items() if x != "poolKm2"}}
        zones, why = OC.reference_zones(entry, ref["poolFt"])
        if zones is None:
            no[k] = why
            continue
        out = copy.deepcopy(rec)
        out["referenceZones"] = zones
        cands.append(out)
        lakes[k] = entry
    candidates = {"schema": "depth-candidates-own-curve-v1", "manifestVersion": manifest_version,
                  "note": f"Candidate records of the lakes that have an own-image curve ({OC.PROTOCOL}); every other lake gets no answer from this release.",
                  "summary": {"lakes": len(cands), "noAnswer": len(no)}, "candidates": cands}
    curves = {"schema": OC.SCHEMA, "protocol": OC.PROTOCOL, "status": f"BUILT {manifest_version}",
              "rules": {"minSteps": p["measure"]["minSteps"], "minPoolImages": p["measure"]["minPoolImages"], "minStepImages": p["measure"]["minStepImages"],
                        "minRisePerFt": p["measure"]["minRisePerFt"], "flagAreaDiff": p["marks"]["flagAreaDiff"], "calibrateFt": p["calibrateFt"]},
              "rulesAddedAfterTheTest": {OC.DIPS: "2027-01-02, untested: a known level that reads less dry than the one above it refuses the lake"},
              "credit": p["source"]["credit"], "lakes": lakes, "noAnswer": no}
    return candidates, curves


def write_release(release_dir: str, candidates: dict, curves: dict, release_id: str) -> str:
    sys.path.insert(0, os.path.join(D.REPO, "jobs", "brain_platform"))
    from sector_brain_platform import knowledge_release as K
    for name, doc in (("candidates.json", candidates), ("own_image_curves.json", curves)):
        with open(os.path.join(release_dir, name), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    files = K.describe_files(release_dir, ["candidates.json", "own_image_curves.json"])
    m = {"schemaVersion": K.SCHEMA_VERSION, "brainId": "depth", "releaseId": release_id, "store": "PACKAGED_IN_IMAGE", "owner": "depth",
         "approval": {"status": "NOT_RECORDED", "record": None}, "files": files, "releaseDigest": K.release_digest(files)}
    with open(os.path.join(release_dir, K.MANIFEST), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(m, indent=2) + "\n")
    K.load_release(release_dir, "depth")
    return m["releaseDigest"]


def build(images: str, release_id: str, release_dir: str) -> dict:
    """From the images the attempt kept (<images>/counted/manifest.json, hash-checked by dated_image.load_images) to the new release files."""
    p = O.protocol()
    O.check_code(p)                                                             # the reviewed measuring code, unchanged
    if os.path.realpath(release_dir).startswith(os.path.realpath(D.REPO) + os.sep):
        raise SystemExit("--out must be outside the repository: the packaged release changes only through a reviewed PR")
    os.makedirs(release_dir)                                                    # refuses an existing folder: a release is immutable
    top = os.path.join(images, "counted")
    with open(os.path.join(top, "manifest.json"), encoding="utf-8") as fh:
        notes = json.load(fh)["lakes"]
    entries = {}
    for k, v in p["lakes"].items():
        outline, imgs = D.load_images(top, notes[k]) if k in notes else (None, [])
        e = lake_curve(outline, imgs, v["poolFt"], p, p["growPadM"] // D.PX) if imgs else {"noAnswer": "OWN_CURVE_NO_IMAGES"}
        entries[k] = pool_area_rule(e, v["poolArea"], p)
    with open(D.CANDIDATES, encoding="utf-8") as fh:
        base = json.load(fh)
    candidates, curves = release_docs(entries, base, p, release_id)
    digest = write_release(release_dir, candidates, curves, release_id)
    return {"releaseId": release_id, "releaseDigest": digest, "lakes": sorted(curves["lakes"]), "noAnswer": curves["noAnswer"]}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--images", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--release-id", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(build(os.path.abspath(a.images), a.release_id, os.path.abspath(a.out)), indent=1))


if __name__ == "__main__":
    main()
