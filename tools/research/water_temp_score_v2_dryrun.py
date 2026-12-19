#!/usr/bin/env python3
"""WT-SCORE-V2-DRYRUN-1: run already-downloaded night sensor data through the rubric `water-temp-score-v2` (read-only).

The rubric was DRAFT at the registered dry run and is ADOPTED (not published) since 2026-12-18; this runner writes a candidate evidence
file only, never a score block (SC-04), whatever the rubric's status.

What it does
  * reads the frozen T1 cache (`research/band-usgs-2026-11-01/cache/`: USGS IV 00010 bodies and Open-Meteo archive forcing, fetched
    2026-11-01 under the T1 pre-registration) and `out/selection.json` (lake -> sites);
  * NEVER opens a file of a lake named in the exclusions (WT-SAT-1 scored and training lakes, the four protected lakes): those lakes are
    listed as left out with the reason, and their rows are not parsed;
  * builds the lake's night value exactly as the rubric says (median of the readings timestamped 00:00-04:00 local, at least 3 readings,
    one night per lake-local date; several sites -> median across sites), pairs it with production M0 for that date (the single research
    re-implementation in `discovery.py`), and computes per-lake n, RMSE, bias and MAE;
  * applies the rubric's per-lake minimum, splits held-back lakes from in-sample lakes (M0 calibration sensors), and scores the DRAFT
    rubric's measurable dimensions; dimensions whose facts are not measurable here are UNKNOWN or RECORDED, never typed;
  * writes ONE result file (write-once) with every input hash.

What it does not do: publish, write Firebase, change any score, read a protected lake, read a WT-SAT-1 lake, or fit anything.
The result is a candidate, non-authoritative value (Cortex scoring.md SC-10). Adopting the rubric is Michael's decision.

  python3 water_temp_score_v2_dryrun.py --t1 <band-usgs-2026-11-01> --rubric <water-temp-score-v2.json> \
      --exclusions <WT-SCORE-V2-DRYRUN-1.exclusions.json> --facts <coverage facts json> --protocol <protocol.md> --out <dir>
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from discovery import m0_daily, m0_for_date  # noqa: E402  (production M0 re-implementation; never copied)

NIGHT_START_H, NIGHT_END_H, NIGHT_MIN_READINGS = 0, 4, 3
PHYSICAL_C = (-1.0, 40.0)
SEASON = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM", 6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}
COVERAGE_LADDER = ((0.90, 10), (0.75, 9), (0.50, 7), (0.25, 5), (0.10, 3), (0.05, 2))   # scoring.py `ladder`, restated for the draft


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def coverage_ladder(share: float | None) -> int | None:
    if share is None:
        return None
    if share <= 0:
        return 0
    for floor, pts in COVERAGE_LADDER:
        if share >= floor:
            return pts
    return 1


def step_ladder(value: float | None, steps: list) -> float | None:
    """steps = [[upper_bound_inclusive, points], ...] ascending; value above every bound -> 0."""
    if value is None:
        return None
    for bound, pts in steps:
        if value <= bound:
            return float(pts)
    return 0.0


def breadth_ladder(n: int, steps: list) -> float:
    """steps = [[min_lakes, points], ...] descending."""
    for floor, pts in steps:
        if n >= floor:
            return float(pts)
    return 0.0


def safe_name(lake_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", lake_id)


def cached_body(path: str):
    """T1 cache convention: gzip JSON {"body": <text>}; a missing or empty body is None."""
    if not os.path.exists(path):
        return None
    body = json.load(gzip.open(path, "rt")).get("body")
    return body or None


def depth_m(desc: str) -> float | None:
    m = re.findall(r"(\d+(?:\.\d+)?)\s*(m|meter|meters|ft|feet|foot)\b", desc or "", re.I)
    if not m:
        return None
    return min(float(x) * (0.3048 if u.lower().startswith("f") else 1.0) for x, u in m)


GENERIC_NAME_WORDS = {"lake", "reservoir", "res", "pool", "the", "of"}


def normalise_lake_id(lake_id: str) -> str:
    """Lower-case, letters and digits only, state suffix dropped: for the sealed-lake spelling check (never for selection)."""
    base = lake_id.split("|")[0].lower()
    return re.sub(r"[^a-z0-9]", "", base)


def name_tokens(lake_id: str) -> frozenset:
    """The distinguishing words of a lake id: lower-case word tokens of the base name without generic words (lake, reservoir, ...)."""
    base = lake_id.split("|")[0].lower()
    return frozenset(w for w in re.findall(r"[a-z0-9]+", base) if w not in GENERIC_NAME_WORDS)


def check_sealed_spellings(selection_ids, excluded_lakes: dict, known_distinct=()) -> None:
    """Refuse to run if a selection id names a sealed lake under another spelling: the same normalised name, or distinguishing words
    that are a subset of a sealed lake's ("Guntersville Lake" vs "Guntersville"; "Lake Russell (R.B. Russell)" vs "Lake Russell").
    Conservative on purpose: a genuinely different lake with the same distinguishing words (a second "Storm Lake" in another state) is
    refused too, and the message says so; it is admitted only by listing its exact id in the exclusions' knownDistinct list."""
    sealed = {k: (normalise_lake_id(k), name_tokens(k)) for k in excluded_lakes}
    distinct = set(known_distinct)
    for lid in selection_ids:
        if lid in excluded_lakes or lid in distinct:
            continue
        n, toks = normalise_lake_id(lid), name_tokens(lid)
        for sealed_id, (sn, stoks) in sealed.items():
            if n == sn or (toks and stoks and (toks <= stoks or stoks <= toks)):
                raise SystemExit(f"REFUSED: selection id {lid!r} matches sealed lake {sealed_id!r} by name ({sorted(toks)} vs {sorted(stoks)}). "
                                 f"If it is the same lake, add this spelling to the exclusions; if it is a different lake that shares the "
                                 f"name, list its exact id under knownDistinct in the exclusions before running.")


def site_nights(body: str) -> tuple[dict, str, int]:
    """({date: night median C}, series description, nights dropped as out of -1..40 C) for the shallowest 00010 series of a USGS IV
    JSON body, by the rubric's night rule.

    Local time is the offset USGS reports with each reading (its local standard time). A night is the readings whose local clock time is
    in [00:00, 04:00) on lake-local date D, at least 3 of them; the value is their median. No-data markers are dropped before counting."""
    ts = json.loads(body)["value"]["timeSeries"]
    best = None
    for t in ts:
        for v in t.get("values", []):
            desc = " ".join(m.get("methodDescription", "") for m in v.get("method", []))
            vals = [x for x in v.get("value", []) if x.get("value") not in (None, "", "-999999")]
            if not vals:
                continue
            d = depth_m(desc)
            key = d if d is not None else 1e9
            if best is None or key < best[0]:
                best = (key, desc, vals)
    if best is None:
        return {}, "", 0
    acc: dict[str, list[float]] = {}
    for x in best[2]:
        t = dt.datetime.fromisoformat(x["dateTime"])         # keeps the reading's own offset
        if not (NIGHT_START_H <= t.hour < NIGHT_END_H):
            continue
        try:
            val = float(x["value"])
        except (TypeError, ValueError):
            continue
        acc.setdefault(t.date().isoformat(), []).append(val)
    out, dropped = {}, 0
    for d, vs in acc.items():
        if len(vs) >= NIGHT_MIN_READINGS:
            med = statistics.median(vs)
            if PHYSICAL_C[0] <= med <= PHYSICAL_C[1]:
                out[d] = med
            else:
                dropped += 1                                     # the rubric's night rule: dropped and counted
    return out, best[1], dropped


def lake_nights(site_values: list[dict]) -> dict:
    """Median across the sites that have a value that night."""
    dates = set()
    for s in site_values:
        dates |= set(s)
    return {d: statistics.median([s[d] for s in site_values if d in s]) for d in sorted(dates)}


def metrics(pairs: list[tuple[str, float, float]]) -> dict:
    """pairs = [(date, obs, m0)] -> n, rmseC, biasC (model - obs), maeC, by season."""
    if not pairs:
        return {"n": 0}
    e = [m - o for _, o, m in pairs]
    out = {"n": len(e), "rmseC": round(math.sqrt(sum(x * x for x in e) / len(e)), 3), "biasC": round(sum(e) / len(e), 3),
           "maeC": round(sum(abs(x) for x in e) / len(e), 3), "first": min(p[0] for p in pairs), "last": max(p[0] for p in pairs)}
    return out


def evaluate(t1: str, rubric: dict, exclusions: dict, facts: dict, window: tuple[str, str]) -> dict:
    sel = json.load(open(os.path.join(t1, "out", "selection.json"), encoding="utf-8"))["lakes"]
    excluded_lakes = {}
    for key in ("wtSat1Scored", "wtSat1Training", "protected"):
        for lake in exclusions.get(key, []):
            excluded_lakes[lake] = key
    in_sample_lakes = set(exclusions.get("inSampleLakes", []))
    calib_sites = set(exclusions.get("calibrationSites", []))
    rules = rubric["rules"]
    per_lake_min = int(rules["perLakeMinimumNights"])

    check_sealed_spellings(sel, excluded_lakes, exclusions.get("knownDistinct", []))

    lakes_out, left_out, inputs = {}, [], {}
    for lake_id in sorted(sel):
        if lake_id in excluded_lakes:
            left_out.append({"lake": lake_id, "reason": excluded_lakes[lake_id], "filesOpened": False})
            continue
        sites = sel[lake_id]
        forc_path = os.path.join(t1, "cache", f"forc-{safe_name(lake_id)}.json.gz")
        fb = cached_body(forc_path)
        if fb is None:
            left_out.append({"lake": lake_id, "reason": "FORCING_MISSING", "filesOpened": True})
            continue
        inputs[os.path.relpath(forc_path, t1)] = sha256(forc_path)
        forc = m0_daily(json.loads(fb)["daily"])
        site_vals, descs, site_ids, dropped_nights = [], [], [], 0
        for s in sites:
            p = os.path.join(t1, "cache", f"iv-{s['site']}.json.gz")
            body = cached_body(p)
            if body is None:
                continue
            inputs[os.path.relpath(p, t1)] = sha256(p)
            nights, desc, dropped = site_nights(body)
            dropped_nights += dropped
            if nights:
                site_vals.append(nights)
                descs.append(desc)
                site_ids.append(s["site"])
        ln = lake_nights(site_vals)
        pairs = []
        for d, obs in ln.items():
            if not (window[0] <= d <= window[1]):
                continue
            m0 = m0_for_date(forc, d)
            if m0 is not None:
                pairs.append((d, obs, m0))
        m = metrics(pairs)
        in_sample = lake_id in in_sample_lakes or any(s in calib_sites for s in site_ids)
        if m["n"] < per_lake_min:
            left_out.append({"lake": lake_id, "reason": f"BELOW_MINIMUM ({m['n']} < {per_lake_min} nights)", "filesOpened": True, "n": m["n"]})
            continue
        m["sites"] = site_ids
        m["seriesDescription"] = descs
        m["droppedOutOfRangeNights"] = dropped_nights
        m["set"] = "IN_SAMPLE" if in_sample else "HELD_BACK"
        m["pairs"] = pairs
        lakes_out[lake_id] = m

    held = {k: v for k, v in lakes_out.items() if v["set"] == "HELD_BACK"}
    insample = {k: v for k, v in lakes_out.items() if v["set"] == "IN_SAMPLE"}

    def pool(group: dict) -> dict:
        if not group:
            return {"lakes": 0}
        rm = [v["rmseC"] for v in group.values()]
        allpairs = [p for v in group.values() for p in v["pairs"]]
        seasons, seasons_lake = {}, {}
        min_nights = int(rules.get("seasonMinimumNightsPerLake", 20))
        for s in ("DJF", "MAM", "JJA", "SON"):
            e = [m - o for d, o, m in allpairs if SEASON[int(d[5:7])] == s]
            seasons[s] = {"n": len(e), "biasC": round(sum(e) / len(e), 3) if e else None}          # pooled: reported, never scored (rev. 2)
            per_lake = {}
            for k, v in group.items():
                el = [m - o for d, o, m in v["pairs"] if SEASON[int(d[5:7])] == s]
                if len(el) >= min_nights:
                    per_lake[k] = round(sum(el) / len(el), 3)
            seasons_lake[s] = {"lakes": len(per_lake), "perLakeBiasC": per_lake,
                               "medianLakeBiasC": round(statistics.median(per_lake.values()), 3) if per_lake else None}
        return {"lakes": len(group), "lakeNights": len(allpairs), "medianLakeRmseC": round(statistics.median(rm), 3),
                "equalLakePooledRmseC": round(math.sqrt(sum(x * x for x in rm) / len(rm)), 3),
                "allNightsRmseC": round(math.sqrt(sum((m - o) ** 2 for _, o, m in allpairs) / len(allpairs)), 3),
                "shareLakesRmseLe2C": round(sum(x <= 2.0 for x in rm) / len(rm), 3),
                "lakesRmseLe2C": sum(x <= 2.0 for x in rm), "seasonBiasModelMinusObsC": seasons, "seasonBiasByLakeC": seasons_lake}

    held_pool, in_pool = pool(held), pool(insample)

    # ----- dimensions (the DRAFT rubric; every value is either MEASURED here, RECORDED from a named fact, or UNKNOWN)
    dims_cfg = {d["id"]: d for d in rubric["dimensions"]}
    dims = []

    def add(id_, value, derivation, evidence):
        w = dims_cfg[id_]["weight"]
        # SC-11: a dimension is MEASURED here, RECORDED from a named fact (with evidence), or UNKNOWN; nothing else exists.
        assert derivation in ("MEASURED", "RECORDED", "UNKNOWN"), (id_, derivation)
        if derivation == "RECORDED":
            assert value is not None and evidence, (id_, "RECORDED needs a value and its evidence")
        if value is None:
            dims.append({"id": id_, "weight": w, "status": "UNKNOWN", "derivation": derivation, "evidence": evidence})
        else:
            dims.append({"id": id_, "weight": w, "status": "SCORED", "value": round(float(value), 1), "derivation": derivation, "evidence": evidence})

    n_checked = held_pool["lakes"]
    acc = held_pool.get("medianLakeRmseC")
    add("sensorAccuracy", step_ladder(acc, dims_cfg["sensorAccuracy"]["scale"]["steps"]) if n_checked else None, "MEASURED",
        f"median per-lake RMSE {acc} C over {n_checked} held-back lakes" if n_checked else "no held-back lake reached the minimum")
    add("fitForPurposeShare", held_pool["shareLakesRmseLe2C"] * 10 if n_checked else None, "MEASURED",
        f"{held_pool.get('lakesRmseLe2C')} of {n_checked} held-back lakes with RMSE <= 2.0 C" if n_checked else "no held-back lake")
    min_lakes = int(rules.get("seasonMinimumLakes", 5))
    seasons_ok = {s: v for s, v in held_pool.get("seasonBiasByLakeC", {}).items() if v["lakes"] >= min_lakes} if n_checked else {}
    max_bias = max(abs(v["medianLakeBiasC"]) for v in seasons_ok.values()) if seasons_ok else None
    add("seasonalBias", step_ladder(max_bias, dims_cfg["seasonalBias"]["scale"]["steps"]), "MEASURED",
        f"largest |median over lakes of the per-lake season bias| {max_bias} C over seasons with >= {min_lakes} lakes of >= "
        f"{rules.get('seasonMinimumNightsPerLake', 20)} nights: {sorted(seasons_ok)} (rubric revision 2)" if seasons_ok
        else "no season had enough qualifying lakes")
    add("bandCalibration", None, "UNKNOWN", facts.get("bandCalibrationNote", "the Brain publishes no uncertainty band to grade"))
    add("validationBreadth", breadth_ladder(n_checked, dims_cfg["validationBreadth"]["scale"]["steps"]), "MEASURED", f"{n_checked} held-back lakes checked")
    directory = facts["directoryLakeCount"]
    obs_fresh = facts.get("ownSensorLakesWithFreshObservedValue")
    add("observedCoverage", coverage_ladder(None if obs_fresh is None else obs_fresh / directory), "RECORDED" if obs_fresh is not None else "UNKNOWN",
        facts.get("observedCoverageEvidence", ""))
    fresh = facts.get("lakesWithFreshRealValue")
    add("freshValueCoverage", coverage_ladder(None if fresh is None else fresh / directory), "RECORDED" if fresh is not None else "UNKNOWN",
        facts.get("freshValueCoverageEvidence", ""))
    add("satelliteCoverage", None, "UNKNOWN", facts.get("satelliteCoverageNote", "WT-SAT-1 has not reported"))

    scored_w = sum(d["weight"] for d in dims if d["status"] == "SCORED")
    earned = sum(d["value"] * d["weight"] for d in dims if d["status"] == "SCORED")
    uncapped = round(earned / 100.0, 1)
    fired = []
    g = {x["id"]: x for x in rubric["gates"]}
    if n_checked < int(g["breadth"]["minLakesChecked"]):
        fired.append({"gate": "breadth", "cap": g["breadth"]["cap"], "why": f"{n_checked} lakes checked < {g['breadth']['minLakesChecked']}"})
    if fresh == 0:
        fired.append({"gate": "publication", "cap": g["publication"]["cap"], "why": "no lake has a fresh real value"})
    cap = min([x["cap"] for x in fired], default=10.0)
    value = round(min(uncapped, cap), 1)
    return {
        "lakes": {k: {kk: vv for kk, vv in v.items() if kk != "pairs"} for k, v in lakes_out.items()},
        "leftOut": left_out,
        "heldBack": held_pool, "inSample": in_pool,
        "dimensions": dims,
        "score": {"value": value, "uncapped": uncapped, "completenessPct": scored_w, "scale": 10, "gatesFired": fired,
                  "basis": "CANDIDATE_DRY_RUN", "scoreVersion": rubric["scoreVersion"]},
        "inputs": inputs,
        "_pairs": {k: v["pairs"] for k, v in lakes_out.items()},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--t1", required=True, help="the frozen T1 folder (band-usgs-2026-11-01)")
    ap.add_argument("--rubric", required=True)
    ap.add_argument("--exclusions", required=True)
    ap.add_argument("--facts", required=True, help="recorded coverage facts (JSON), each with its evidence")
    ap.add_argument("--protocol", required=True, help="the registered protocol document; its sha256 is recorded")
    ap.add_argument("--out", required=True)
    ap.add_argument("--window", nargs=2, default=("2025-11-01", "2026-10-25"), metavar=("FROM", "TO"))
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    result_path = os.path.join(a.out, "result.json")
    if os.path.exists(result_path):
        print(f"REFUSED: {result_path} exists (write-once; a re-run needs a new protocol id)", file=sys.stderr)
        return 3
    rubric = json.load(open(a.rubric, encoding="utf-8"))
    if rubric.get("brainId") != "water-temp" or rubric.get("scoreVersion") != "water-temp-score-v2":
        print("REFUSED: this runner evaluates the water-temp-score-v2 rubric only", file=sys.stderr)
        return 4
    exclusions = json.load(open(a.exclusions, encoding="utf-8"))
    facts = json.load(open(a.facts, encoding="utf-8"))
    res = evaluate(a.t1, rubric, exclusions, facts, tuple(a.window))
    pairs = res.pop("_pairs")
    res["protocol"] = {"path": os.path.basename(a.protocol), "sha256": sha256(a.protocol)}
    res["rubric"] = {"path": os.path.basename(a.rubric), "sha256": sha256(a.rubric), "scoreVersion": rubric["scoreVersion"],
                     "status": rubric.get("status"), "revision": (rubric.get("adoption") or {}).get("revision", 1)}
    res["authoritative"] = False
    res["exclusionsSha256"] = sha256(a.exclusions)
    res["factsSha256"] = sha256(a.facts)
    res["runnerSha256"] = sha256(os.path.abspath(__file__))
    res["window"] = list(a.window)
    res["generatedAt"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    res["separationStatement"] = ("Candidate, non-authoritative evidence run (SC-10); this runner never writes a score block (SC-04). The published "
                                  "Water Temp score is what frozen-scores.json / the platform scorer publish (water-temp-level-ladder-v1 = 3.0, FROZEN) "
                                  "and is unchanged by this run. Nothing here is published.")
    with open(os.path.join(a.out, "lakes.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["lake", "set", "n", "rmseC", "biasC", "maeC", "first", "last", "sites"])
        for k, v in sorted(res["lakes"].items()):
            w.writerow([k, v["set"], v["n"], v["rmseC"], v["biasC"], v["maeC"], v["first"], v["last"], ";".join(v["sites"])])
    with gzip.open(os.path.join(a.out, "pairs.csv.gz"), "wt", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["lake", "date", "obsC", "m0C"])
        for k, ps in sorted(pairs.items()):
            for d, o, m in ps:
                w.writerow([k, d, round(o, 3), round(m, 3)])
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    s = res["score"]
    print(f"{rubric['scoreVersion']} dry run: candidate {s['value']} (uncapped {s['uncapped']}, completeness {s['completenessPct']}%), "
          f"{res['heldBack']['lakes']} held-back lakes checked, {len(res['leftOut'])} left out, {res['inSample']['lakes']} in-sample reported")
    return 0


if __name__ == "__main__":
    sys.exit(main())
