"""DEPTH-SAT-SHARE-1: Depth's published shallow-share claim against satellite water history (offline research only).

Depth says the share of the reference-pool surface whose bottom is within x ft of the pool is S(x) = (A(P) - A(P-x)) / A(P), +/- 0.13.
JRC Global Surface Water occurrence says how often each 30 m pixel held water in 1984-2021. If the level stands at or above z for E(z)% of
the time, the pixels wet at least E(z)% of the time are the surface at level z, so
    S_obs(x) = (area(occ >= E(P)) - area(occ >= E(P-x))) / area(occ >= E(P)).
Everything that decides the result (lakes, edges, thresholds, file hashes) is in the frozen protocol JSON. The evaluation runs once, through the
protocol run ledger. `check-inputs` never opens the satellite raster.

  python satellite_share.py check-inputs
  python satellite_share.py anchor-text
  python satellite_share.py evaluate --out <new folder>
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
PROTOCOL_PATH = os.path.join(HERE, "records", "DEPTH-SAT-SHARE-1.protocol.json")
RESULT_STEPS = frozenset({"evaluate"})
STEP, KEY = "evaluate", "primary"
sys.path[:0] = [os.path.join(REPO, "tools", "research"), os.path.join(REPO, "brains", "depth", "runtime")]

from depth_brain.rating import load_curves, share_bounds  # noqa: E402


def protocol() -> dict:
    with open(PROTOCOL_PATH, encoding="utf-8") as fh:
        return json.load(fh)


# ---- levels -------------------------------------------------------------------------------------------------------------------
def read_levels(path: str, start: str, end: str) -> dict:
    """{YYYY-MM-DD: level ft}; first value of a day wins; no outlier filter (declared)."""
    out = {}
    with gzip.open(path, "rt", newline="") as fh:
        for r in csv.reader(fh):
            if len(r) < 2 or not (start <= r[0][:10] <= end):
                continue
            try:
                v = float(r[1])
            except ValueError:
                continue
            if math.isfinite(v):
                out.setdefault(r[0][:10], v)
    return out


def exceedance(levels: dict, z: float) -> float:
    """Percent of time at or above z, each calendar month weighted equally (GSW occurrence is month-normalised the same way)."""
    n, k = [0] * 12, [0] * 12
    for d, v in levels.items():
        m = int(d[5:7]) - 1
        n[m] += 1
        k[m] += v >= z
    if not all(n):
        raise ValueError("a calendar month has no level at all")
    return 100.0 * sum(a / b for a, b in zip(k, n)) / 12


def eligible_edges(levels: dict, pool: float, rule: dict) -> dict:
    """{x: (E(P), E(P-x))} for the edges the level history can resolve. Uses levels only."""
    e0, out = exceedance(levels, pool), {}
    for x in rule["edgesFt"]:
        e = exceedance(levels, pool - x)
        if e0 >= rule["minPct"] and e <= rule["maxPct"] and e - e0 >= rule["minGapPct"]:
            out[x] = (e0, e)
    return out


# ---- satellite ----------------------------------------------------------------------------------------------------------------
def observed_share(hist, e_pool: float, e_x: float) -> float | None:
    """hist[v] = lake area with occurrence v% (v = 0..100). Drawing down from P to P-x leaves the pixels wet at least E(P-x)% of the time."""
    at_pool = sum(hist[max(1, math.ceil(e_pool)):101])
    at_x = sum(hist[max(1, math.ceil(e_x)):101])
    return (at_pool - at_x) / at_pool if at_pool > 0 else None


def occurrence_hist(raster: str, geometry: dict, dilate_px: int):
    """Area-weighted histogram of occurrence inside the lake polygon grown by dilate_px pixels."""
    import numpy as np
    import rasterio
    from rasterio.features import geometry_mask, geometry_window
    with rasterio.open(raster) as src:
        w = geometry_window(src, [geometry], pad_x=dilate_px + 2, pad_y=dilate_px + 2)
        occ, tr = src.read(1, window=w), src.window_transform(w)
        inside = ~geometry_mask([geometry], occ.shape, tr)
    for _ in range(dilate_px):
        g = inside.copy()
        g[1:] |= inside[:-1]
        g[:-1] |= inside[1:]
        g[:, 1:] |= inside[:, :-1]
        g[:, :-1] |= inside[:, 1:]
        inside = g
    lat = tr.f + tr.e * (np.arange(occ.shape[0]) + 0.5)
    wt = np.repeat(np.cos(np.radians(lat))[:, None], occ.shape[1], 1)
    ok = inside & (occ <= 100)
    return np.bincount(occ[ok].ravel(), weights=wt[ok].ravel(), minlength=101).tolist()


# ---- scoring ------------------------------------------------------------------------------------------------------------------
def equivalent_depth(curve: dict, pool: float, share: float) -> tuple[float, bool]:
    """Smallest x (0.01 ft grid) at which the rating reaches `share`; (rating floor, True) when it never does."""
    last = int(math.floor((pool - curve["elevFt"][0]) * 100 + 1e-6))
    for i in range(last + 1):
        if share_bounds(curve, pool, i / 100)[0] >= share - 1e-12:
            return i / 100, False
    return last / 100, True


def median(v):
    s = sorted(v)
    return (s[(len(s) - 1) // 2] + s[len(s) // 2]) / 2


def generic_share(curves: dict, lake: str, x: float) -> float:
    """What a typical OTHER rated lake says: the no-lake-knowledge baseline."""
    v = [share_bounds(c, c["poolFt"], x) for k, c in curves.items() if k != lake]
    return median([a for a, b in v if abs(a - b) < 1e-12])


def lake_mean(rows, f):
    by = {}
    for r in rows:
        by.setdefault(r["lake"], []).append(f(r))
    return sum(sum(v) / len(v) for v in by.values()) / len(by)


def summarise(rows: list, crit: dict, seed: int = 1) -> dict:
    err = {"rating": lambda r: abs(r["predicted"] - r["observed"]), "zero": lambda r: abs(r["observed"]),
           "generic": lambda r: abs(r["generic"] - r["observed"])}
    mae = {k: lake_mean(rows, f) for k, f in err.items()}
    within = sum(err["rating"](r) <= crit["toleranceAbs"] for r in rows) / len(rows)
    ft = lake_mean(rows, lambda r: abs(r["equivalentFt"] - r["x"]))
    lakes, rng, boot = sorted({r["lake"] for r in rows}), random.Random(seed), []
    per = {k: [r for r in rows if r["lake"] == k] for k in lakes}
    one = {k: (lake_mean(v, err["rating"]), lake_mean(v, lambda r: abs(r["equivalentFt"] - r["x"]))) for k, v in per.items()}
    for _ in range(2000):
        s = [one[rng.choice(lakes)] for _ in lakes]
        boot.append([sum(a[i] for a in s) / len(s) for i in (0, 1)])
    ci = [[sorted(b[i] for b in boot)[j] for j in (49, 1949)] for i in (0, 1)]
    enough = len(rows) >= crit["minPairs"] and len(lakes) >= crit["minLakes"]
    c = {"C1_withinTolerance": within >= crit["minShareWithin"], "C2_beatsBaselines": mae["rating"] < min(mae["zero"], mae["generic"]),
         "C3_feet": ft <= crit["maxMaeFt"]}
    verdict = ("INSUFFICIENT_DATA" if not enough else "PASS_ALL" if all(c.values())
               else "PASS_SHARE_ONLY" if c["C1_withinTolerance"] and c["C2_beatsBaselines"] else "FAIL")
    return {"verdict": verdict, "criteria": c, "pairs": len(rows), "lakes": len(lakes), "shareWithinTolerance": within, "maeShare": mae,
            "maeFt": ft, "biasShare": lake_mean(rows, lambda r: r["predicted"] - r["observed"]), "ci95MaeShare": ci[0], "ci95MaeFt": ci[1],
            "belowRatingFloor": sum(r["clamped"] for r in rows)}


def score(hists: dict, edges: dict, curves: dict, shift_pct: float = 0.0) -> list:
    rows = []
    for lake in sorted(edges):
        c = curves[lake]
        for x, (e0, ex) in sorted(edges[lake].items()):
            obs = observed_share(hists[lake], min(100, max(0, e0 + shift_pct)), min(100, max(0, ex + shift_pct)))
            if obs is None:
                raise ValueError(f"{lake}: no pixel is wet as often as the pool level is reached")
            eq, clamped = equivalent_depth(c, c["poolFt"], obs)
            rows.append({"lake": lake, "x": x, "exceedPool": round(e0, 2), "exceedX": round(ex, 2), "observed": obs,
                         "predicted": share_bounds(c, c["poolFt"], x)[0], "generic": generic_share(curves, lake, x),
                         "equivalentFt": eq, "clamped": clamped})
    return rows


# ---- run ----------------------------------------------------------------------------------------------------------------------
def lake_data_root() -> str:
    """Lake's research folder is a sibling of Depth's; read only."""
    out = subprocess.run([sys.executable, os.path.join(os.environ["CORTEX_HOME"], "tools", "cortex.py"), "research-path", "sector/engine", "lake-brain"],
                         capture_output=True, text=True, check=True, cwd=REPO).stdout
    return out.splitlines()[0].strip()


def input_files(p: dict, root: str) -> dict:
    f = {"levels:" + k: os.path.join(root, v["path"]) for k, v in p["lakes"].items()}
    f.update({k: os.path.join(root, v["path"]) for k, v in p["shared"].items()})
    f["curves"] = os.path.join(REPO, p["curves"]["path"])
    return f


def verified_inputs(p: dict, root: str) -> dict:
    from protocol_run_ledger import sha256_file
    want = {"levels:" + k: v["sha256"] for k, v in p["lakes"].items()}
    want.update({k: v["sha256"] for k, v in p["shared"].items()})
    want["curves"] = p["curves"]["sha256"]
    files = input_files(p, root)
    bad = [k for k, path in files.items() if sha256_file(path) != want[k]]
    if bad:
        raise SystemExit(f"input hash differs from the protocol: {bad}")
    return files


def all_edges(p: dict, files: dict, curves: dict) -> dict:
    out = {}
    for lake in p["lakes"]:
        lv = read_levels(files["levels:" + lake], *p["window"])
        got = eligible_edges(lv, curves[lake]["poolFt"], p["edgeRule"])
        if sorted(got) != sorted(p["lakes"][lake]["edgesFt"]):
            raise SystemExit(f"{lake}: eligible edges {sorted(got)} are not the registered {p['lakes'][lake]['edgesFt']}")
        out[lake] = got
    return out


def polygons(path: str, lakes) -> dict:
    with gzip.open(path, "rt") as fh:
        feats = json.load(fh)["features"]
    out = {}
    for f in feats:
        q = f["properties"]
        k = q.get("lakeId") or q.get("id") or q.get("lake")
        if k in lakes:
            out[k] = f["geometry"]
    if set(out) != set(lakes):
        raise SystemExit(f"no polygon for {set(lakes) - set(out)}")
    return out


def compute(p: dict, files: dict, curves: dict, edges: dict) -> dict:
    geo = polygons(files["polygons"], p["lakes"])
    hist = {d: {k: occurrence_hist(files["occurrence"], geo[k], d) for k in geo} for d in p["sensitivity"]["dilatePx"] + [p["dilatePx"]]}
    crit, main = p["criteria"], hist[p["dilatePx"]]
    rows = score(main, edges, curves)
    sens = {f"dilate{d}px": summarise(score(hist[d], edges, curves), crit) for d in p["sensitivity"]["dilatePx"]}
    sens.update({f"exceedance{s:+d}pct": summarise(score(main, edges, curves, s), crit) for s in p["sensitivity"]["exceedanceShiftPct"]})
    keep = set(p["sensitivity"]["longHistoryLakes"])
    sens["longHistoryLakesOnly"] = summarise([r for r in rows if r["lake"] in keep], crit)
    return {"protocol": p["protocolId"], "primary": summarise(rows, crit), "sensitivity": sens, "rows": rows}


def open_ledger(out: str | None = None):
    from protocol_run_ledger import Ledger, sha256_file
    return Ledger.for_brain("depth", protocol()["protocolId"], sha256_file(PROTOCOL_PATH), repo=REPO, forbid_under=[out] if out else [],
                            result_steps=RESULT_STEPS)


def post(text: str, issue: str) -> None:
    owner, num = issue.split("#")
    subprocess.run(["gh", "issue", "comment", num, "-R", owner, "--body", text], check=True, capture_output=True)


def listed(fn, tries: int = 12):
    """#51 can take a few seconds to list a new comment: wait and retry, never repost."""
    from protocol_run_ledger import LedgerRefusal, RepeatDetected
    for i in range(tries):
        try:
            return fn()
        except RepeatDetected:
            raise
        except LedgerRefusal:
            if i == tries - 1:
                raise
            time.sleep(5)


def evaluate(out: str) -> None:
    p, root = protocol(), lake_data_root()
    files, curves = verified_inputs(p, root), load_curves()
    edges = all_edges(p, files, curves)
    if os.path.exists(out):
        raise SystemExit("--out must be a new folder")
    led = open_ledger(out)
    bound = {k: Path(v) for k, v in {**files, "protocol": PROTOCOL_PATH, "runner": os.path.abspath(__file__)}.items()}
    led.bind_inputs(STEP, KEY, bound)
    led.begin(STEP, KEY, args={"key": KEY}, inputs=bound)
    seen = False
    try:
        post(led.start_text(STEP, KEY), p["publicTrail"])
        listed(lambda: led.confirm_started(STEP, KEY))
        res = compute(p, files, curves, edges)
        seen = True
        os.makedirs(out)
        path = os.path.join(out, "result.json")
        with open(path, "x", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
        led.record_outputs(STEP, KEY, {"result": Path(path)})
        led.complete(STEP, KEY, outputs={"result": Path(path)}, result={"verdict": res["primary"]["verdict"]})
    except Exception as e:
        if not seen:                                                            # nothing was looked at: an abort is honest
            led.abort_before_result(STEP, KEY, f"{type(e).__name__}: {e}"[:300])
        raise
    post(led.result_text(STEP, KEY), p["publicTrail"])
    listed(lambda: led.confirm_result(STEP, KEY))
    print(json.dumps({"primary": res["primary"], "audit": led.audit(check_external=True)}, indent=1, default=str))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-inputs")
    sub.add_parser("anchor-text")
    sub.add_parser("evaluate").add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "anchor-text":
        print(open_ledger().post_anchor_text())
    elif a.cmd == "evaluate":
        evaluate(os.path.abspath(a.out))
    else:
        p = protocol()
        e = all_edges(p, verified_inputs(p, lake_data_root()), load_curves())
        print(json.dumps({k: {str(x): [round(i, 1) for i in v] for x, v in d.items()} for k, d in e.items()}, indent=1))
        print("lakes", len(e), "pairs", sum(map(len, e.values())))


if __name__ == "__main__":
    main()
