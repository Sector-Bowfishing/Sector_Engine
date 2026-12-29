"""VEG-AWAY-1: the next single-use test of the smaller Vegetation version, "plants away from shore, else unknown" (offline research only).

The plan is amendment A11 of records/VEGETATION_VALIDATION_PREREGISTRATION.md. Everything that decides the result is in records/VEG-AWAY-1.protocol.json,
including both answers to each of the owner's two open questions. Nothing here tunes the detector. Commands:

  status              what is still missing before a run (opens no lake)
  reproduce-a10       score the already-used A10 lakes and compare with the recorded result
  estimate            chance of passing under each answer, from already-used lakes only (development, not a gate)
  anchor-text         the comment that locks the protocol on #51 (refused until both answers are recorded)
  select              the fresh lakes and their outlines; prints counts, never plant facts (needs the anchor)
  score --out DIR     the single run: checks the looks, then opens the survey once, behind the ledger and the seal

The research folder comes from Cortex `research-path`; no path on one machine is written here."""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import glob
import hashlib
import itertools
import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from vegetation_brain import observer as O
from vegetation_brain import plants_or_unknown as view_module

from . import holdout
from . import validation as V

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
PROTOCOL_PATH = os.path.join(HERE, "records", "VEG-AWAY-1.protocol.json")
RESULT_STEPS = frozenset({"score"})
KEY = "primary"
CELL_M = O.C.CELL_PX * O.C.PX_M
FLOATING, WATER_PLANTS = "floating", "waterPlants"
WORDING = {FLOATING: "floating plants", WATER_PLANTS: "water plants"}
WORKERS = 4
NOT_CLEAR = (0, 1, 3, 8, 9, 10, 11)                                   # scene classes the fetch script counts as not clear


class NotReady(SystemExit):
    """A step was asked for before the protocol allows it."""


# ---- protocol -----------------------------------------------------------------------------------------------------------------
def protocol(path: str = PROTOCOL_PATH) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def rules_sha256(p: dict) -> str:
    """Hash of every rule except the owner's answers, so the rules can be shown not to have moved when the answers were filled in."""
    return hashlib.sha256(json.dumps({k: v for k, v in p.items() if k != "ownerAnswers"}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def version(p: dict) -> dict:
    """-> {"together": bool, "plants": class}. A missing or non-boolean answer refuses: "no answer" is never read as yes or as no."""
    a = p["ownerAnswers"]
    q1, q2 = a["Q1_foundMarkOnAllLakesTogether"], a["Q2_sayWaterPlants"]
    if type(q1) is not bool or type(q2) is not bool or not a["reference"]:
        raise NotReady("both owner answers (true or false) and where he gave them must be recorded in the protocol first")
    return {"together": q1, "plants": WATER_PLANTS if q2 else FLOATING}


def with_answers(p: dict, q1: bool, q2: bool) -> dict:
    out = copy.deepcopy(p)
    out["ownerAnswers"] = {"Q1_foundMarkOnAllLakesTogether": q1, "Q2_sayWaterPlants": q2, "reference": "development estimate only"}
    return out


def claim(v: dict) -> str:
    found = "of all scorable plant spots, taken over all lakes together" if v["together"] else "of the scorable plant spots on each lake"
    return (f"On Minnesota lakes like those tested, a spot away from shore that the detector marks as {WORDING[v['plants']]} is right at least 8 times in 10 "
            f"against open water, on every judged lake, and the detector finds at least 7 in 10 {found}. Everything else is unknown.")


# ---- looks and truth ------------------------------------------------------------------------------------------------------------
def _sum_blocks(a: np.ndarray) -> np.ndarray:
    return O._blocks(a, O.C.CELL_PX).sum((1, 3))


def read_look(path: str, mask: np.ndarray) -> O.Scene:
    q = np.load(path)
    day = re.search(r"_(\d{4}-\d\d-\d\d)\.npz$", os.path.basename(path))[1]
    if any(not boa and float(base or 0) >= 4 for base, boa in zip(q["baseline"], q["boa"])):    # metadata leaves the offset open: the pixels decide
        water = (q["scl"] == O.C.SCL_WATER) & (q["swir"] > 0)
        if not water.any():
            raise ValueError(f"{path}: the reflectance offset cannot be checked")
        O.check_offset_convention(float(np.median(q["swir"][water])), "sentinel-2-l2a")
    red, nir, swir = (O.reflectance(q[b], "sentinel-2-l2a") for b in ("red", "nir", "swir"))
    return O.Scene(day, dt.date.fromisoformat(day), O.to_cells(O.scene_fields(q["scl"], red, nir, swir, mask)), "sentinel-2-l2a")


def checked_looks(folder: str, rec: dict, mask: np.ndarray, p: dict) -> list:
    """The lake's look files. Any look outside the protocol's `looks` rule refuses the run; it is never quietly left out."""
    rule, files = p["looks"], sorted(glob.glob(f"{folder}/{rec['dow']}_20*.npz"))
    if len(files) > rule["max"]:
        raise NotReady(f"{rec['dow']}: {len(files)} images, the protocol allows {rule['max']}")
    for f in files:
        off = abs((dt.date.fromisoformat(f[-14:-4]) - dt.date.fromisoformat(rec["ref"])).days)
        clear = float((~np.isin(np.load(f)["scl"], NOT_CLEAR))[mask].mean())
        if off > rule["windowDays"] or clear < rule["minClearShare"]:
            raise NotReady(f"{os.path.basename(f)}: {off} days from the survey and {clear:.5f} clear; the protocol needs at most {rule['windowDays']} days and at least {rule['minClearShare']}")
    return files


def check_download(folder: str, p: dict) -> None:
    """The fetch script's own byte records, added up. No record is not read as zero."""
    records, cap = glob.glob(f"{folder}/bytes_*.json"), p["looks"]["downloadCapGB"]
    if not records:
        raise NotReady("no download record (bytes_*.json) beside the images")
    total = 0
    for f in records:
        with open(f, encoding="utf-8") as fh:
            total += json.load(fh)["bytes"]
    if total > cap * 1e9:
        raise NotReady(f"{total / 1e9:.2f} GB downloaded, the protocol allows {cap}")


def observe_lake(folder: str, rec: dict, p: dict) -> O.LakeObservation | None:
    """The unchanged detector on one lake; None when no look was accepted. Reads no survey."""
    mask = np.load(f"{folder}/{rec['dow']}_mask.npz")["mask"]
    scenes = [read_look(f, mask) for f in checked_looks(folder, rec, mask, p)]
    obs = O.observe(scenes, dt.date.fromisoformat(rec["ref"])) if scenes else None
    return obs if obs is not None and obs.cells is not None else None


def gpkg_geometry(blob: bytes):
    import shapely
    return shapely.from_wkb(blob[8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(blob[3] >> 1) & 7]:])


def cell_share(polygons: list, bounds, shape: tuple) -> np.ndarray:
    """Share of each 50 m cell inside the union of `polygons`, from a 2 m raster (the A9 method)."""
    import rasterio.transform
    import shapely
    from rasterio.features import rasterize
    rows, cols = shape
    out = np.zeros(shape, "float32")
    if not polygons:
        return out
    merged = shapely.union_all(polygons)
    for g in getattr(merged, "geoms", [merged]):
        if g.area == 0:
            continue
        x0, y0, x1, y1 = g.bounds
        c0, c1 = max(0, int((x0 - bounds[0]) // CELL_M)), min(cols, int((x1 - bounds[0]) // CELL_M) + 1)
        r0, r1 = max(0, int((bounds[3] - y1) // CELL_M)), min(rows, int((bounds[3] - y0) // CELL_M) + 1)
        if c1 <= c0 or r1 <= r0:
            continue
        tr = rasterio.transform.from_origin(bounds[0] + c0 * CELL_M, bounds[3] - r0 * CELL_M, 2, 2)
        m = rasterize([(g, 1)], out_shape=((r1 - r0) * 25, (c1 - c0) * 25), transform=tr, dtype="uint8")
        out[r0:r1, c0:c1] += m.reshape(r1 - r0, 25, c1 - c0, 25).mean((1, 3))
    return np.minimum(out, 1)


def survey_shares(gpkg: str, rec: dict, bounds, crs: str, shape: tuple) -> dict:
    """OPENS THE SURVEY for one lake. Shares of each cell under floating (FLO), standing (EME), floating or standing (SURFACE) and any mapped stand (ANY)."""
    import pyproj
    import shapely
    tf = pyproj.Transformer.from_crs("EPSG:26915", crs, always_xy=True)
    con = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    kinds = defaultdict(list)
    for kind, blob in con.execute("select communitytype,Shape from lake_plant_stands where dowlknum=? and cast(year as int)=?", (rec["dow"], rec["year"])):
        g = shapely.transform(shapely.make_valid(gpkg_geometry(blob)), lambda a: np.column_stack(tf.transform(a[:, 0], a[:, 1])))
        for name in ({"FLO": ("FLO", "SURFACE"), "EME": ("EME", "SURFACE")}.get(kind, ()) + ("ANY",)):
            kinds[name].append(g)
    con.close()
    return {k: cell_share(kinds[k], bounds, shape) for k in ("FLO", "EME", "SURFACE", "ANY")}


# ---- counting -------------------------------------------------------------------------------------------------------------------
def count_cells(obs: O.LakeObservation, shares: dict, shore_m: np.ndarray, p: dict, use_view: bool = True) -> dict:
    """Counts for one lake, for both wordings. `use_view` counts what the smaller version would show; A10 counted the detector itself."""
    c, interior = p["cells"], obs.cells.interior
    known = interior & (obs.state != O.UNKNOWN)
    shown = view_module.plants_or_unknown(obs).state if use_view else obs.state
    flagged = known & (shown == O.PLANT)
    none = shares["ANY"] < c["noPlantShareBelow"]
    edges = [*c["shoreBinsM"], np.inf]
    out = {"known": int(known.sum()), "flagged": int(flagged.sum()), "detectorCells": int((known & (obs.state == O.PLANT)).sum()),
           "none": int((none & known).sum()), "falseMarks": int((none & flagged).sum()),
           "faintMarks": int((flagged & ~none & (shares["ANY"] < c["faintShareBelow"])).sum()), "looks": int(obs.n_accepted)}
    bins = [(shore_m >= a) & (shore_m < b) for a, b in zip(edges, edges[1:])]
    out["noneByShore"], out["falseByShore"] = ([int((b & m).sum()) for b in bins] for m in (none & known, none & flagged))
    for name, layer in ((FLOATING, "FLO"), (WATER_PLANTS, "SURFACE")):
        pos = shares[layer] >= c["positiveShare"]
        out[name] = {"all": int(pos.sum()), "awayFromShore": int((pos & interior).sum()), "scorable": int((pos & known).sum()),
                     "found": int((pos & flagged).sum()), "byShore": [int((pos & known & b).sum()) for b in bins]}
    standing = (shares["EME"] >= c["positiveShare"]) & (shares["FLO"] < c["positiveShare"]) & known
    out["standing"], out["standingMarked"] = int(standing.sum()), int((standing & flagged).sum())
    return out


def shore_distance(mask: np.ndarray) -> np.ndarray:
    from scipy import ndimage
    return _sum_blocks(np.minimum(ndimage.distance_transform_edt(mask) * O.C.PX_M, 3000).astype("float32")) / O.C.CELL_PX ** 2


def _score_lake(args) -> dict:
    folder, gpkg, rec, p, use_view = args
    row = {"lake": f"{rec['name']} ({rec['dow']})", "kind": rec["kind"]}
    obs = observe_lake(folder, rec, p)
    if obs is None:
        return {**row, "counts": None}
    z = np.load(f"{folder}/{rec['dow']}_mask.npz")
    return {**row, "counts": count_cells(obs, survey_shares(gpkg, rec, z["bounds"], str(z["crs"]), obs.state.shape), shore_distance(z["mask"]), p, use_view)}


def lake_list(folder: str) -> list:
    with open(f"{folder}/lakes.json", encoding="utf-8") as fh:
        return [r for r in json.load(fh) if "dropped" not in r]


def score_lakes(folder: str, gpkg: str, records: list, p: dict, use_view: bool = True) -> list:
    with ProcessPoolExecutor(WORKERS) as ex:
        return list(ex.map(_score_lake, [(folder, gpkg, r, p, use_view) for r in records]))


# ---- marks ----------------------------------------------------------------------------------------------------------------------
def rates(counts: list, plants: str) -> dict:
    """Pooled figures for one wording. A zero denominator is None, never 0 or 1."""
    def total(f):
        return sum(f(c) for c in counts)

    def ratio(a, b):
        return a / b if b else None
    pos, found = total(lambda c: c[plants]["scorable"]), total(lambda c: c[plants]["found"])
    none, false = total(lambda c: c["none"]), total(lambda c: c["falseMarks"])
    pr, rc = ratio(found, found + false), ratio(found, pos)
    return {"positives": pos, "found": found, "noPlantCells": none, "falseMarks": false, "precision": pr, "recall": rc,
            "f1": 2 * pr * rc / (pr + rc) if pr and rc else (0.0 if pos else None), "openWaterFalseShare": ratio(false, none)}


def f1_lower_bound(counts: list, plants: str, resamples: int, seed: int) -> float | None:
    rng = np.random.default_rng(seed)
    if not counts:
        return None
    t = np.array([[c[plants]["found"], c["falseMarks"], c[plants]["scorable"]] for c in counts], float)
    s = np.stack([t[rng.integers(0, len(t), len(t))].sum(0) for _ in range(resamples)])
    s = s[s[:, 2] > 0]                                                # F1 = 2 found / (marked + positives); undefined without positives
    return float(np.quantile(2 * s[:, 0] / (s[:, 0] + s[:, 1] + s[:, 2]), 0.025)) if len(s) else None


def _mark(value, ok) -> str:
    return "NOT_TESTABLE" if value is None else ("MET" if ok(value) else "MISSED")


def verdict(rows: list, p: dict, v: dict) -> dict:
    """PASS, FAIL or INCONCLUSIVE for one fixed version. A missed mark is FAIL whatever the sample size; a small sample can never PASS."""
    m, n, plants = p["marks"], p["sample"], v["plants"]
    read = [r for r in rows if r["counts"]]
    counts = [r["counts"] for r in read]
    pool = rates(counts, plants)
    judged = [{"lake": r["lake"], **rates([r["counts"]], plants)} for r in read if r["counts"][plants]["scorable"] >= m["judgedLakeMinPositives"]]
    for j in judged:                                                  # a judged lake with nothing marked has shown nothing right: it misses
        j["rightEnough"], j["foundEnough"] = (j["precision"] or 0) >= m["minPrecision"], j["recall"] >= m["minRecall"]
    f1 = f1_lower_bound(counts, plants, m["bootstrapResamples"], m["bootstrapSeed"])
    sample = {"lakesRead": (len(read), n["minLakesRead"]), "judgedLakes": (len(judged), n["minJudgedLakes"]),
              "positiveCells": (pool["positives"], n["minPositiveCells"]), "noPlantCells": (pool["noPlantCells"], n["minNoPlantCells"])}
    enough = all(a >= b for a, b in sample.values())
    marks = {"right, all lakes": _mark(pool["precision"], lambda x: x >= m["minPrecision"]),
             "found, all lakes": _mark(pool["recall"], lambda x: x >= m["minRecall"]),
             "right, each judged lake": _mark(judged or None, lambda js: all(j["rightEnough"] for j in js)),
             "open water": _mark(pool["openWaterFalseShare"], lambda x: x <= m["maxOpenWaterFalseShare"]),
             "F1 lower bound": _mark(f1, lambda x: x >= m["minF1LowerBound"])}
    if not v["together"]:
        marks["found, each judged lake"] = _mark(judged or None, lambda js: all(j["foundEnough"] for j in js))
    if marks["F1 lower bound"] == "MISSED" and not enough:            # with few lakes a low bound shows the sample size, not the detector
        marks["F1 lower bound"] = "NOT_TESTABLE"
    out = "FAIL" if "MISSED" in marks.values() else "PASS" if enough and set(marks.values()) == {"MET"} else "INCONCLUSIVE"
    return {"verdict": out, "marks": marks, "sample": {k: {"have": a, "need": b, "ok": a >= b} for k, (a, b) in sample.items()},
            "pooled": pool, "f1Lower": f1, "judgedLakes": judged}


def report(rows: list, p: dict, v: dict) -> dict:
    """The verdict plus everything the plan says must be shown beside it. Only `verdict` decides."""
    res = verdict(rows, p, v)
    read = [r for r in rows if r["counts"]]
    counts, plants = [r["counts"] for r in read], v["plants"]
    t = {k: sum(c[plants][k] for c in counts) for k in ("all", "awayFromShore", "scorable", "found")}
    flagged, faint = sum(c["flagged"] for c in counts), sum(c["faintMarks"] for c in counts)
    by = {k: np.sum([c[k] for c in counts], axis=0) for k in ("noneByShore", "falseByShore")} if counts else {}
    pos_by = np.sum([c[plants]["byShore"] for c in counts], axis=0) if counts else np.zeros(1)
    matched = None
    if counts and (use := (by["noneByShore"] > 0) & (pos_by > 0)).any():
        matched = float((pos_by[use] * by["falseByShore"][use] / by["noneByShore"][use]).sum() / pos_by[use].sum())
    pool = res["pooled"]

    def share(a, b):
        return a / b if b else None
    five = V.partial_gates({"cell_precision": pool["precision"], "cell_recall": pool["recall"], "fpr": pool["openWaterFalseShare"], "f1_ci_lower": res["f1Lower"],
                            "per_lake": [{"positives": j["positives"], "precision": j["precision"], "recall": j["recall"]} for j in res["judgedLakes"]]})
    other = FLOATING if plants == WATER_PLANTS else WATER_PLANTS
    low = [r for r in read if r["kind"] == "low"]
    return {
        "protocol": p["protocolId"], "rulesSha256": rules_sha256(p), "ownerAnswers": p["ownerAnswers"], "claimTested": claim(v), **res,
        "besideTheVerdict": {
            "wholeLakeFoundShare": share(t["found"], t["all"]), "plantCellsNotScorable": share(t["all"] - t["scorable"], t["all"]),
            "plantCellsTouchingShoreOrOutside": t["all"] - t["awayFromShore"], "plantCellsAwayFromShoreButUnreadable": t["awayFromShore"] - t["scorable"],
            "precisionIfEveryOtherMarkIsWrong": share(t["found"], flagged), "precisionIfFaintCellsAreWrong": share(t["found"], t["found"] + pool["falseMarks"] + faint),
            "openWaterFalseShareShoreMatched": matched,
            "falseMarksByShoreDistance": dict(zip(map(str, p["cells"]["shoreBinsM"]), by["falseByShore"].tolist())) if counts else {},
            "standingPlantsMarked": share(sum(c["standingMarked"] for c in counts), sum(c["standing"] for c in counts)),
            "largestLakeShareOfPlantCells": share(max((c[plants]["scorable"] for c in counts), default=0), t["scorable"]),
            "lowPlantLakes": len(low), "lowPlantLakesOver2pct": [r["lake"] for r in low if (share(r["counts"]["flagged"], r["counts"]["known"]) or 0) > 0.02],
            "lakesUnderThreeLooks": sum(c["looks"] < O.C.PERSISTENCE_MIN_SCENES for c in counts), "lakesNotRead": [r["lake"] for r in rows if not r["counts"]],
            "detectorCellsHiddenByTheView": sum(c["detectorCells"] - c["flagged"] for c in counts)},
        "otherWordingNumbersOnlyNoVerdict": {"wording": WORDING[other], **rates(counts, other)},
        "existingSection5Gates": five, "disclosures": p["disclosures"], "lakes": rows}


# ---- chance of passing, from used lakes -----------------------------------------------------------------------------------------
def pass_chance(rows: list, p: dict, v: dict, plant_lakes: int, low_lakes: int, draws: int = 2000, seed: int = 1) -> dict:
    """Development only: draw lakes with replacement from ALREADY-USED lakes and apply the real verdict to each draw."""
    fast = copy.deepcopy(p)
    fast["marks"]["bootstrapResamples"] = 200                         # the F1 bound is far from its mark on these lakes; 200 is enough to see that
    rng = np.random.default_rng(seed)
    pools = [([r for r in rows if r["counts"] and r["kind"] == k], n) for k, n in (("plants", plant_lakes), ("low", low_lakes))]
    tally, missed, judged = defaultdict(int), defaultdict(int), []
    for _ in range(draws):
        res = verdict([pool[i] for pool, n in pools if pool for i in rng.integers(0, len(pool), n)], fast, v)
        tally[res["verdict"]] += 1
        judged.append(len(res["judgedLakes"]))
        for k, s in res["marks"].items():
            missed[k] += s == "MISSED"
    return {"draws": draws, "lakesPerDraw": [plant_lakes, low_lakes], **{k: tally[k] / draws for k in ("PASS", "FAIL", "INCONCLUSIVE")},
            "judgedLakesMedian": statistics.median(judged), "missed": {k: n / draws for k, n in missed.items()}}


# ---- selecting the fresh lakes --------------------------------------------------------------------------------------------------
def survey_rows(con, sel: dict, years: tuple) -> tuple[dict, dict]:
    """-> (latest eligible survey per lake, survey years per lake). Survey summary and dates only; no stand geometry."""
    dates, surveyed, rows = defaultdict(list), defaultdict(set), {}
    for dow, y, s in con.execute("select dowlknum,year,survey_date from lake_plant_stands where survey_date is not null"):
        dates[dow, int(y or 0)].append(dt.date.fromisoformat(s[:10]))
    for dow, y in con.execute("select dowlknum,year from flem_summary where year is not null"):
        surveyed[dow].add(int(y))
    q = ("select dowlknum,lake_name,year,float_acres,total_acres,lake_acres,center_utm_x,center_utm_y from flem_summary "
         "where survey_scope=? and method=? and year between ? and ? and lake_acres>=? order by year")
    for dow, name, y, fl, tot, ac, cx, cy in con.execute(q, (sel["surveyScope"], sel["method"], *years, sel["minLakeAcres"])):
        ds = [d for d in dates[dow, int(y)] if d.year == int(y)]
        if ds:
            mid = dt.date.fromordinal(int(statistics.median(d.toordinal() for d in ds)))
            if tuple(sel["seasonStart"]) <= (mid.month, mid.day) <= tuple(sel["seasonEnd"]):
                rows[dow] = {"dow": dow, "name": name, "year": int(y), "ref": str(mid), "floating": fl or 0, "total": tot or 0, "acres": ac, "center": (cx, cy)}
    return rows, surveyed


def surveyed_again(rec: dict, surveyed: dict, sel: dict) -> bool:
    return any(0 < abs(y - rec["year"]) <= sel["otherSurveyWithinYears"] for y in surveyed[rec["dow"]])


def pick_lakes(gpkg: str, used: set, p: dict) -> list:
    """The fixed rule. The returned records carry no plant figure, only the group each lake was picked for."""
    sel = p["selection"]
    used_numbers = {d[:sel["lakeNumberDigits"]] for d in used}        # the last two digits only name the basin: a sister basin of a used lake is not fresh
    con = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    rows, surveyed = survey_rows(con, sel, (sel["firstYear"], sel["lastYear"]))
    con.close()
    out = []
    for r in sorted(rows.values(), key=lambda r: hashlib.sha256(r["dow"].encode()).digest()):
        if r["dow"][:sel["lakeNumberDigits"]] in used_numbers or surveyed_again(r, surveyed, sel) or any(x in (r["name"] or "").lower() for x in sel["excludedNames"]):
            continue
        kind = "plants" if r["floating"] >= sel["minFloatingAcres"] else "low" if r["total"] < sel["lowPlantShareBelow"] * r["acres"] else None
        if kind:
            out.append({k: r[k] for k in ("dow", "name", "year", "ref", "center")} | {"kind": kind, "dnrAcres": round(r["acres"])})
    return out


def used_lakes(root: str, p: dict) -> set:
    out = set()
    for f, want in p["usedLakeLists"].items():
        path = os.path.join(root, f)
        if holdout.sha256_file(path) != want:
            raise SystemExit(f"{f} differs from the protocol")
        with open(path, encoding="utf-8") as fh:
            out |= {r["dow"] for r in json.load(fh)}
    return out


def add_outlines(picked: list, gpkg: str, nhd: str, out: str, max_diff: float) -> list:
    """NHD waterbody per lake -> `<dow>_mask.npz`; a lake without a fitting outline is dropped and reported, never replaced (A9 rule).
    Only when no outline holds the survey centre are the lake's stands read, to choose the outline; nothing about them is printed or kept."""
    import pyproj
    import rasterio.transform
    import shapely
    from rasterio.features import rasterize
    con, n = (sqlite3.connect(f"file:{f}?mode=ro", uri=True) for f in (gpkg, nhd))
    table = next(t for t, in n.execute("select name from sqlite_master where type='table'") if t.lower() == "nhdwaterbody")
    geom, srs = n.execute("select column_name,srs_id from gpkg_geometry_columns where table_name=?", (table,)).fetchone()
    cols = [x[1] for x in n.execute(f'pragma table_info("{table}")')]
    ftype, pk = next(x for x in cols if x.lower() == "ftype"), cols[0]
    rtree = f"rtree_{table}_{geom}"

    def near(x0, y0, x1, y1):
        q = (f'select t."{geom}" from "{table}" t join "{rtree}" r on t."{pk}"=r.id where r.maxx>=? and r.minx<=? and r.maxy>=? and r.miny<=? '
             f'and t."{ftype}" in (390,436)')
        return [gpkg_geometry(b) for b, in n.execute(q, (x0, x1, y0, y1))]

    def move(g, a, b):
        tf = pyproj.Transformer.from_crs(a, b, always_xy=True)
        return shapely.transform(g, lambda c: np.column_stack(tf.transform(c[:, 0], c[:, 1])))
    done = []
    for r in picked:
        rec = {k: r[k] for k in ("dow", "name", "year", "ref", "kind", "dnrAcres")}
        done.append(rec)
        pt = move(shapely.Point(*r["center"]), "EPSG:26915", f"EPSG:{srs}")
        g = next((w for w in near(pt.x, pt.y, pt.x, pt.y) if w.contains(pt)), None)
        if g is None:
            s = [shapely.make_valid(gpkg_geometry(b)) for b, in con.execute("select Shape from lake_plant_stands where dowlknum=? and cast(year as int)=?", (r["dow"], r["year"]))]
            s = move(shapely.union_all(s), "EPSG:26915", f"EPSG:{srs}")
            g = max(near(*s.bounds) if not s.is_empty else [], key=lambda w: shapely.make_valid(w).intersection(s).area, default=None)
        if g is None:
            rec["dropped"] = "no outline"
            continue
        crs = f"EPSG:{32600 + int((pt.x + 180) // 6) + 1}"
        u = move(g, f"EPSG:{srs}", crs)
        rec["nhdAcres"] = round(u.area / 4046.86)
        if abs(u.area / 4046.86 / r["dnrAcres"] - 1) > max_diff:
            rec["dropped"] = "area differs"
            continue
        x0, y0, x1, y1 = u.bounds
        b = (np.floor(x0 / 100) * 100 - 200, np.floor(y0 / 100) * 100 - 200, np.ceil(x1 / 100) * 100 + 200, np.ceil(y1 / 100) * 100 + 200)
        shape = (int((b[3] - b[1]) / 10), int((b[2] - b[0]) / 10))
        mask = rasterize([(u, 1)], out_shape=shape, transform=rasterio.transform.from_origin(b[0], b[3], 10, 10), dtype="uint8").astype(bool)
        np.savez_compressed(f"{out}/{r['dow']}_mask.npz", mask=mask, bounds=b, crs=crs, ref=r["ref"], kind=r["kind"])
    con.close()
    n.close()
    with open(f"{out}/lakes.json", "x", encoding="utf-8") as fh:
        json.dump(done, fh, indent=1)
    return done


# ---- guards and the single run ----------------------------------------------------------------------------------------------------
def research_root() -> str:
    tool = os.path.join(os.environ["CORTEX_HOME"], "tools", "cortex.py")
    out = subprocess.run([sys.executable, tool, "research-path", "sector/engine", "vegetation"], capture_output=True, text=True, check=True, cwd=REPO).stdout
    return out.splitlines()[0].strip()


def work_folder(root: str, p: dict) -> str:
    """Fixed by the protocol, not by the person running it."""
    return os.path.join(root, "analysis", p["protocolId"], "lakes")


def problems(p: dict, root: str) -> list:
    """Everything that would stop a run. Hashes and answers only: no lake is opened."""
    out = []
    try:
        version(p)
    except NotReady as e:
        out.append(str(e))
    if holdout.observer_fingerprint() != p["candidate"]["observerFingerprint"] or holdout.sha256_file(view_module.__file__) != p["candidate"]["viewSha256"]:
        out.append("the detector or its plants-or-unknown view changed since the plan was written")
    if holdout.sha256_file(os.path.abspath(__file__)) != p["scorerSha256"]:
        out.append("the scorer (away_test.py) is not the one the plan pins")
    files = {p["truth"]["path"]: p["truth"]["sha256"], p["outlines"]["path"]: p["outlines"]["sha256"], **p["usedLakeLists"], **p["fetchScripts"]}
    for f, want in files.items():
        path = os.path.join(root, f)
        if not os.path.exists(path):
            out.append(f"missing: {f}")
        elif holdout.sha256_file(path) != want:
            out.append(f"differs from the protocol: {f}")
    if p["truth"]["id"] in holdout.CONSUMED_TRUTH or os.path.exists(os.path.join(root, p["sealDir"], f"{p['truth']['id']}.seal.json")):
        out.append("this test was already started or used: it runs once")
    return out


def refuse_if(found: list) -> None:
    if found:
        raise NotReady("not ready:\n- " + "\n- ".join(found))


def open_ledger(p: dict, out: str | None = None):
    sys.path.insert(0, os.path.join(REPO, "tools", "research"))
    from protocol_run_ledger import Ledger, sha256_file
    return Ledger.for_brain("vegetation", p["protocolId"], sha256_file(PROTOCOL_PATH), repo=REPO, forbid_under=[out] if out else [], result_steps=RESULT_STEPS)


def clean_tree() -> bool:
    return not subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def select(p: dict, root: str, ledger) -> None:
    import zipfile
    refuse_if(problems(p, root))
    folder, gpkg = work_folder(root, p), os.path.join(root, p["truth"]["path"])
    ledger.begin("select", KEY, inputs={"protocol": Path(PROTOCOL_PATH), "survey": Path(gpkg)})
    try:
        os.makedirs(folder, exist_ok=True)                            # a retry after an abort; lakes.json itself is written once
        picked = pick_lakes(gpkg, used_lakes(root, p), p)
        tmp = os.path.join(root, "analysis", "tmp", p["protocolId"])
        with zipfile.ZipFile(os.path.join(root, p["outlines"]["path"])) as z:
            nhd = z.extract(p["outlines"]["member"], tmp)
        done = add_outlines(picked, gpkg, nhd, folder, p["outlines"]["maxAreaDifference"])
    except BaseException as e:
        ledger.abort_before_result("select", KEY, f"{type(e).__name__}: {e}"[:300])
        raise
    kept = [r for r in done if "dropped" not in r]
    ledger.complete("select", KEY, outputs={"lakes": Path(folder) / "lakes.json"})
    print(f"picked {len(done)}, kept {len(kept)} ({sum(r['kind'] == 'plants' for r in kept)} plant lakes, {sum(r['kind'] == 'low' for r in kept)} low-plant lakes)")


def _readable(args) -> bool:
    return observe_lake(*args) is not None


def readable_lakes(folder: str, records: list, p: dict) -> int:
    """Lakes with a usable look. Refuses if any image breaks the `looks` rule."""
    with ProcessPoolExecutor(WORKERS) as ex:
        return sum(ex.map(_readable, [(folder, r, p) for r in records]))


def run_sealed(p: dict, root: str, folder: str, gpkg: str, truth_sha: str) -> dict:
    """Write the seal, then open the survey, once."""
    v, records = version(p), lake_list(folder)
    params = {"protocolId": p["protocolId"], "protocolSha256": holdout.sha256_file(PROTOCOL_PATH), "rulesSha256": rules_sha256(p), "answers": p["ownerAnswers"],
              "runnerSha256": holdout.sha256_file(os.path.abspath(__file__)), "lakesSha256": holdout.sha256_file(f"{folder}/lakes.json")}
    return holdout.run_once(p["truth"]["id"], truth_sha, os.path.join(root, p["sealDir"]),
                            lambda _: report(score_lakes(folder, gpkg, records, p), p, v), params)["result"]


def score(p: dict, root: str, out: str, ledger=None) -> dict:
    """The single run. Everything that can be checked without the survey is checked before the public start."""
    refuse_if(problems(p, root))
    if not clean_tree():
        raise NotReady("the working tree is not clean: commit first")
    if os.path.realpath(out).startswith(os.path.realpath(REPO) + os.sep):
        raise NotReady("--out must be outside the repository")
    folder, gpkg = work_folder(root, p), os.path.join(root, p["truth"]["path"])
    ledger = ledger or open_ledger(p, out)
    chosen = next((e for e in ledger.entries() if e["step"] == "select" and e["status"] == "COMPLETED"), None)
    if chosen is None or chosen["outputs"].get("lakes") != holdout.sha256_file(f"{folder}/lakes.json"):
        raise NotReady("the lake list is not the one the select step recorded")
    check_download(folder, p)
    n = readable_lakes(folder, lake_list(folder), p)
    if n < p["sample"]["minLakesRead"]:
        raise NotReady(f"only {n} lakes have a usable look; {p['sample']['minLakesRead']} are needed. The survey stays closed and the test has not started")
    sys.path.insert(0, os.path.join(REPO, "tools", "research"))
    from protocol_run_ledger import sha256_tree
    os.makedirs(out)
    bound = {"protocol": Path(PROTOCOL_PATH), "runner": Path(os.path.abspath(__file__)), "survey": Path(gpkg), "looks": sha256_tree(folder)}
    ledger.bind_inputs("score", KEY, bound)
    ledger.begin("score", KEY, inputs=bound)
    seal = os.path.join(root, p["sealDir"], f"{p['truth']['id']}.seal.json")
    try:
        try:
            trail(ledger.start_text("score", KEY), p)
        except subprocess.SubprocessError as e:                       # GitHub may have taken it: #51 decides below, never a second post
            print(f"start comment: gh failed ({e}); checking {p['publicTrail']}")
        listed(lambda: ledger.confirm_started("score", KEY))
        res = run_sealed(p, root, folder, gpkg, p["truth"]["sha256"])
    except BaseException as e:
        if not os.path.exists(seal):                                  # once the seal exists the survey may have been opened: the attempt stays spent
            ledger.abort_before_result("score", KEY, f"{type(e).__name__}: {e}"[:300])
        raise
    path = os.path.join(out, "result.json")
    with open(path, "x", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    ledger.record_outputs("score", KEY, {"result": Path(path)})
    listed(lambda: ledger.complete("score", KEY, outputs={"result": Path(path)}, result={"verdict": res["verdict"]}))
    print(json.dumps({k: v for k, v in res.items() if k != "lakes"}, indent=1))
    trail(ledger.result_text("score", KEY), p)
    listed(lambda: ledger.confirm_result("score", KEY))
    return res


def trail(text: str, p: dict) -> None:
    repo, issue = p["publicTrail"].split("#")
    subprocess.run(["gh", "issue", "comment", issue, "-R", repo, "--body", text], check=True, capture_output=True)


def listed(fn, tries: int = 12):
    """#51 can take a few seconds to list a new comment: wait and ask again, never repost. A repeat or a broken chain is final."""
    import time

    from protocol_run_ledger import ChainBroken, LedgerRefusal, RepeatDetected
    for i in range(tries):
        try:
            return fn()
        except (RepeatDetected, ChainBroken):
            raise
        except LedgerRefusal:
            if i == tries - 1:
                raise
            time.sleep(5)


# ---- development commands (already-used lakes only) ---------------------------------------------------------------------------------
A10 = "analysis/floating-2026-12-27"


def reproduce_a10(p: dict, root: str) -> dict:
    """The recorded A10 figures again, from the same looks and stands, with this scorer. Every lake here is already used."""
    folder, q = os.path.join(root, A10, "test"), copy.deepcopy(p)
    q["marks"]["bootstrapSeed"] = 20261227                            # A10's own seed
    with open(os.path.join(root, A10, "a10_seal", "mn-dnr-flem-test-split-2018-2025.seal.json"), encoding="utf-8") as fh:
        old = json.load(fh)["result"]
    rows = score_lakes(folder, os.path.join(root, p["truth"]["path"]), lake_list(folder), q, use_view=False)
    res = report(rows, q, {"together": False, "plants": FLOATING})
    pool, per, beside = res["pooled"], {r["lake"]: r["counts"] for r in rows}, res["besideTheVerdict"]
    new = {"positives": pool["positives"], "none": pool["noPlantCells"], "precision": pool["precision"], "recall": pool["recall"], "f1": pool["f1"],
           "fpr": pool["openWaterFalseShare"], "strictPrecision": beside["precisionIfEveryOtherMarkIsWrong"],
           "precisionNoneOrFaint": beside["precisionIfFaintCellsAreWrong"], "emergentFlagged": beside["standingPlantsMarked"]}
    lake_ok = all((per[o["lake"]][FLOATING]["scorable"], per[o["lake"]]["none"], per[o["lake"]]["looks"]) == (o["positives"], o["none"], o["accepted"])
                  and rates([per[o["lake"]]], FLOATING)["precision"] == o["precision"] and rates([per[o["lake"]]], FLOATING)["recall"] == o["recall"]
                  for o in old["perLake"])
    same = {**{k: new[k] == old["pooled"][k] for k in new}, "everyLake": lake_ok and len(per) == len(old["perLake"]),
            "f1Lower": abs(res["f1Lower"] - old["f1Lower"]) < 1e-12, "gates": res["existingSection5Gates"] == old["gates"],
            "lakesMeetingBothMarks": sum(j["rightEnough"] and j["foundEnough"] for j in res["judgedLakes"]) == old["lakesWith30"] - len(old["failing30"]),
            "wholeLakeRecall": round(beside["wholeLakeFoundShare"], 3) == 0.308}
    return {"allMatch": all(same.values()), "same": same, "now": {**new, "f1Lower": res["f1Lower"], "wholeLakeRecall": beside["wholeLakeFoundShare"]}, "verdictUnderTheStricterMarks": res["verdict"]}


def used_rows(p: dict, root: str) -> list:
    """Both used halves, less the lakes the plan's own rule leaves out (surveyed again within three years)."""
    gpkg = os.path.join(root, p["truth"]["path"])
    con = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    _, surveyed = survey_rows(con, p["selection"], (p["selection"]["firstYear"], p["selection"]["lastYear"]))
    con.close()
    out = []
    for half in ("dev", "test"):
        folder = os.path.join(root, A10, half)
        recs = [r for r in lake_list(folder) if not surveyed_again(r, surveyed, p["selection"])]
        out += [{**r, "half": half} for r in score_lakes(folder, gpkg, recs, p)]
    return out


def estimate(p: dict, root: str, plant_lakes: int, low_lakes: int) -> dict:
    rows = used_rows(p, root)
    out = {"label": "DEVELOPMENT ONLY, already-used lakes, not a gate", "usedLakes": len(rows), "versions": {}}
    for q1, q2 in itertools.product((False, True), repeat=2):
        v = version(with_answers(p, q1, q2))
        res = verdict(rows, p, v)
        out["versions"][f"Q1 {'yes' if q1 else 'no'}, Q2 {'yes' if q2 else 'no'}"] = {
            "usedLakesAsOneTest": {k: res[k] for k in ("verdict", "marks", "pooled", "f1Lower")},
            "judged": len(res["judgedLakes"]), "judgedRightEnough": sum(j["rightEnough"] for j in res["judgedLakes"]),
            "judgedFoundEnough": sum(j["foundEnough"] for j in res["judgedLakes"]), "judgedBoth": sum(j["rightEnough"] and j["foundEnough"] for j in res["judgedLakes"]),
            "chance": pass_chance(rows, p, v, plant_lakes, low_lakes)}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "reproduce-a10", "anchor-text", "select"):
        sub.add_parser(name)
    e = sub.add_parser("estimate")
    e.add_argument("--plant-lakes", type=int, required=True)
    e.add_argument("--low-lakes", type=int, required=True)
    sub.add_parser("score").add_argument("--out", required=True)
    a = ap.parse_args(argv)
    p, root = protocol(), research_root()
    if a.cmd == "status":
        found = problems(p, root)
        print(json.dumps({"protocolId": p["protocolId"], "rulesSha256": rules_sha256(p), "ready": not found, "missing": found}, indent=1))
    elif a.cmd == "reproduce-a10":
        res = reproduce_a10(p, root)
        print(json.dumps(res, indent=1))
        return 0 if res["allMatch"] else 1
    elif a.cmd == "estimate":
        print(json.dumps(estimate(p, root, a.plant_lakes, a.low_lakes), indent=1))
    elif a.cmd == "anchor-text":
        refuse_if(problems(p, root))
        print(open_ledger(p).post_anchor_text())
    elif a.cmd == "select":
        refuse_if(problems(p, root))
        select(p, root, open_ledger(p))
    else:
        score(p, root, os.path.abspath(a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
