#!/usr/bin/env python3
"""Lake operator-truth v3 (`lake-operator-truth-v3`): map an admitted discovery table onto the normalized row of build_sample_v3.py.

Metadata only, offline: it reads the table at its pinned commit (verified by sha256), the committed bindings, the census rules
LGC-2026-12-01.1 and that census run's stored metadata (lake outlines, verified against the run's hashes; bound-gauge coordinates).
It never fetches and reads no water-level value. The output `discovered_<key>.json` is committed BEFORE any value of its series is fetched
(PREREGISTRATION_v3.md section 5).

Per row it records the session's own marks unchanged and adds the census judgements the protocol requires (D1 classification, D2b tier),
computed by `tools/research/lake_gauge_census.py` unchanged.

usage: adapt_tables_v3.py t1 --census-dir DIR [--check]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "research"))
import build_sample_v2 as BS2  # noqa: E402
import build_sample_v3 as BS3  # noqa: E402
import lake_gauge_census as LGC  # noqa: E402

PROTOCOL = "lake-operator-truth-v3"

# Admitted tables. The pins (pr, commit, path, sha256) are read from ADMISSIONS_v3.json, the one record of admission; this module adds
# only what the adapter needs about each table (its catalog time, notes and the mapping's revisions).
ADMISSIONS = os.path.join(HERE, "ADMISSIONS_v3.json")
PIN_KEYS = ("pr", "commit", "path", "sha256")
TABLE_META = {
    "t1": {"catalogTime": "2026-12-16T23:15:09+00:00",
           "revisions": ["r2 (2026-12-17, independent review round 4, before any t1 value was opened): the stage gauge-datum altitude is "
                         "recorded as stageDatumAltitudeFt, not as D4's cross-datum constant; robots status parsed strictly"]},
    "t2": {"catalogTime": "2026-12-16T23:30:00+00:00",
           "note": "LAF-2026-12-16.2 is the table the session designates; LAF-2026-12-16.1 (same PR) is its superseded run (HADS owner rule)",
           "revisions": ["r2 (2026-12-17, independent review round 5, t2's fetch plan was empty so no t2 value exists): OPERATOR_FEED maps to "
                         "unclear, not not-independent; equalsBound covers rise and tva; the census tier is computed only for providers "
                         "the census rules give an origin (others stay None)"]},
}
STAGE_PARAMS = {"00065", "30207"}          # gage height: value = stage above the gauge datum; elevation = stage + the site's alt_va
FETCH_BEGIN, FETCH_END = dt.date(2026, 11, 19), dt.date(2026, 12, 16)   # section 4 fetch range (UTC dates; lake-local differs by < 1 day)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def table_spec(key: str, admissions: str = ADMISSIONS) -> dict:
    """The table's pins from ADMISSIONS_v3.json (status ADMITTED only) plus TABLE_META[key]."""
    rows = [t for t in json.load(open(admissions, encoding="utf-8"))["tables"] if t.get("key") == key]
    if len(rows) != 1 or rows[0].get("status") != "ADMITTED":
        raise SystemExit(f"REFUSED: table {key} is not admitted exactly once in {os.path.basename(admissions)}")
    missing = [k for k in PIN_KEYS if not rows[0].get(k)]
    if missing:
        raise SystemExit(f"REFUSED: table {key} in {os.path.basename(admissions)} lacks pin(s) {missing}")
    if set(PIN_KEYS) & set(TABLE_META[key]):
        raise SystemExit(f"REFUSED: TABLE_META[{key!r}] may not carry a pin ({sorted(set(PIN_KEYS) & set(TABLE_META[key]))})")
    return {**TABLE_META[key], **{k: rows[0][k] for k in PIN_KEYS}}


def read_pinned(spec: dict, repo: str | None = None) -> bytes:
    """The table's bytes at its pinned commit (`git show`, never the working tree), refused unless they hash to the pinned sha256."""
    run = subprocess.run(["git", "-C", repo or REPO, "show", f"{spec['commit']}:{spec['path']}"], capture_output=True)
    if run.returncode != 0:
        raise SystemExit(f"REFUSED: {spec['path']}@{spec['commit'][:8]} is not readable in this checkout "
                         f"(fetch the admitting PR's commit first): {run.stderr.decode('utf-8', 'replace').strip()[:200]}")
    body = run.stdout
    got = sha256_bytes(body)
    if got != spec["sha256"]:
        raise SystemExit(f"REFUSED: {spec['path']}@{spec['commit'][:8]} sha256 {got} != pinned {spec['sha256']}")
    return body


# ------------------------------------------------------------------------------------------------ datum (D4), from the table's metadata text
_LOCAL = re.compile(r"^local gage datum = (-?[\d.]+) ft above (\S+?)(?:, \+/-([\d.]+) ft)?$")
_ZERO = re.compile(r"^gage datum (-?[\d.]+) ft above (\S+?)(?:, \+/-([\d.]+) ft)? \(reads as \S+\)$")
_PARAM = re.compile(r"^(\S+) \(parameter definition\)$")


def datum_of(param: str, text: str) -> dict:
    """{datum, datumConstantFt, stageDatumAltitudeFt, stageDatumAccuracyFt, stageDatumSource}. Stage parameters read above the gauge
    datum; the site's published gauge-datum altitude (NWIS alt_va) converts stage to `datum` and is recorded as stageDatumAltitudeFt
    (applied as the ref's offsetFt). It is NOT a constant between two vertical datums, so datumConstantFt (D4's cross-datum constant)
    stays None: a NAVD88 row on an NGVD29 lake is a D4 mismatch (review round 4). 00062 reads in the site datum (census rule
    LGC-2026-12-01.1 parameterDatum SITE_DATUM), so nothing is added. Unknown text -> datum None (D4 fails, never guessed)."""
    out = {"datum": None, "datumConstantFt": None, "stageDatumAltitudeFt": None, "stageDatumAccuracyFt": None, "stageDatumSource": None}
    m = _PARAM.match(text or "")
    if m:
        out["datum"] = m.group(1)
        return out
    m = _LOCAL.match(text or "") or _ZERO.match(text or "")
    if not m:
        return out
    alt, base, acy = float(m.group(1)), m.group(2), (float(m.group(3)) if m.group(3) else None)
    out["datum"] = base
    if param in STAGE_PARAMS:
        out.update(stageDatumAltitudeFt=alt, stageDatumAccuracyFt=acy,
                   stageDatumSource="USGS NWIS site inventory alt_va/alt_datum_cd/alt_acy_va (gauge datum altitude)")
    return out


# ------------------------------------------------------------------------------------------------ census inputs (stored metadata only)
def load_outlines(targets: list[dict], census: dict, cache_dir: str) -> dict:
    """Attach `_polys` from the census run's response cache, each verified against the sha256 that run recorded. Never fetches."""
    hashes = census["geometry"]["outlines"]
    rep = {"verified": 0, "missing": 0, "mismatch": 0, "pointOnly": 0}
    for lake in targets:
        want = hashes.get(lake["lakeId"])
        if not want:
            rep["pointOnly"] += 1
            continue
        url = f"{LGC.REGISTRY_BASE}/lakes/{LGC.lake_key(lake['lakeId'])}/geometry.v1.analysis.geojson.gz"
        path = os.path.join(cache_dir, sha256_bytes((url + "|").encode()))
        if not os.path.exists(path):
            rep["missing"] += 1
            continue
        body = open(path, "rb").read()
        if sha256_bytes(body) != want:
            rep["mismatch"] += 1
            continue
        lake["_polys"] = LGC.polygons_of(json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body))
        rep["verified"] += 1
    return rep


def bound_coords(targets: list[dict], census: dict, usgs_sites: dict) -> dict:
    """Coordinates of bound gauges, keyed as lake_gauge_census.independence() expects: USGS sites from the table's own site metadata,
    CWMS/Access2Water locations from the census run's stored candidates (same office and location). TVA, NWS stay unknown."""
    cwms_loc = {}
    for l in census["lakes"]:
        for c in l.get("candidates") or []:
            if c.get("provider") == "cwms" and c.get("lat") is not None and c.get("location"):
                cwms_loc[(c["station"], c["location"])] = (c["lat"], c["lon"])
    coords = {}
    for t in targets:
        for b in t["bound"]:
            if b["provider"] == "usgs" and b.get("station") in usgs_sites:
                coords[(b["provider"], b["station"], b.get("series"))] = usgs_sites[b["station"]]
            elif b["provider"] in ("cwms", "a2w"):
                office = (b.get("station") or "").split(":")[0]
                loc = LGC.cwms_parts(b.get("series") or "")["location"]
                if (office, loc) in cwms_loc:
                    coords[(b["provider"], b.get("station"), b.get("series"))] = cwms_loc[(office, loc)]
    return coords


def bound_key(c: dict) -> tuple | None:
    """A build_sample_v2 bound candidate as the census keys bound series: (provider, station, series); None for kinds it cannot key."""
    k, key = c.get("kind"), c.get("key") or [None, None]
    if k == "usgs":
        return ("usgs", c.get("station") or key[0], c.get("series") or key[1])
    if k == "usgsDaily":
        return ("usgs", c.get("site") or key[0], c.get("param") or key[1])
    if k == "cwms":
        return ("cwms", c.get("station") or key[0], c.get("series") or key[1])
    if k == "cwmsDaily":
        return ("cwms", c.get("office") or key[0], c.get("series") or key[1])
    if k == "a2w":
        return ("a2w", c.get("station"), c.get("series"))
    return None


def bound_tier_lookup(census_dir: str):
    """Section 3.3 tier 2: f(lake_assignment, bound_candidate) -> the census independence result (lake_gauge_census.independence(), rules
    LGC-2026-12-01.1) of a bound truth against the lake's OTHER bound live, fallback and history series, from stored metadata only: the
    census run's targets and CWMS locations, and the pinned t1 table's USGS site coordinates. A candidate that cannot be keyed, is not
    among the lake's bound series or has no known location gets tier None with a reason (it then stays tier 3). Never fetches."""
    census_path = os.path.join(census_dir, "census-run-1", "census.json")
    census = json.load(open(census_path, encoding="utf-8"))
    if census.get("rulesId") != LGC.RULES_ID:
        raise SystemExit(f"REFUSED: census run rules {census.get('rulesId')} != {LGC.RULES_ID}")
    rules, _ = LGC.load_rules()
    by_lake = {t["lakeId"]: t for t in LGC.load_targets()["lakes"]}
    rows = list(csv.DictReader(io.StringIO(read_pinned(table_spec("t1")).decode("utf-8"))))
    usgs_sites = {r["usgs_site_no"]: (float(r["lat"]), float(r["lon"])) for r in rows if r["usgs_site_no"] and r["lat"]}
    coords = bound_coords(list(by_lake.values()), census, usgs_sites)

    def none(*why):
        return {"tier": None, "reasons": list(why)}

    def tier(a: dict, c: dict) -> dict:
        lake = by_lake.get(a["lakeId"])
        key = bound_key(c)
        if lake is None:
            return none("lake not among the census targets")
        if a["lakeId"] in LGC.PILOTS:
            # The census targets take a pilot's hand-written binding; section 3.1's candidates come from the generated record. The two
            # can differ, so "the lake's other bound series" would not be the ones section 3.1 assigned: not computed (stays tier 3).
            return none("pilot lake: the census targets' binding differs from the generated record section 3.1 uses")
        if key is None:
            return none(f"bound kind {c.get('kind')} has no census key")
        mine = [b for b in lake["bound"] if (b["provider"], b.get("station"), b.get("series")) == key]
        if not mine:
            return none(f"{key} is not among the lake's bound series in the census targets")
        loc = coords.get(key) or (usgs_sites.get(key[1]) if key[0] == "usgs" else None)
        if loc is None:
            return none(f"location of {key[0]}:{key[1]} unknown")
        others = [b for b in lake["bound"] if (b["provider"], b.get("station"), b.get("series")) != key]
        if not others:
            return none("the lake has no other bound series")
        cand = {"provider": key[0], "station": key[1], "series": key[2],
                "origin": LGC.bound_origin(rules, {"provider": key[0], "station": key[1], "series": key[2]}),
                "lat": loc[0], "lon": loc[1]}
        return LGC.independence(rules, cand, others, coords)
    tier.census = {"rulesId": LGC.RULES_ID, "run": "census-run-1", "censusJsonSha256": sha256_bytes(open(census_path, "rb").read())}
    return tier


# ------------------------------------------------------------------------------------------------ t1: USGS sites table
def robots_ok(status: str) -> bool | None:
    """The table checked robots.txt for /nwis/site/; the reader fetches /nwis/iv/ and /nwis/dv/. Only a host-wide allow (robots.txt
    404 = allow all) covers those paths; a disallow is False; anything else is unknown (None). The runner rechecks at fetch time."""
    if not status:
        return None
    if "disallow" in status.lower():
        return False
    return True if "HTTP_404_ALLOW_ALL" in status else None


def ref_of(r: dict) -> tuple[dict, bool]:
    site, param, cad = r["usgs_site_no"], r["param_cd"], r["cadence"]
    if cad == "SUB_DAILY":
        return {"kind": "usgs", "family": "USGS", "key": [site, param], "station": site, "series": param, "cadence": "SUB_DAILY"}, True
    if cad == "DAILY":
        return {"kind": "usgsDaily", "family": "USGS", "key": [site, param], "site": site, "param": param, "stat": "dv", "cadence": "DAILY"}, True
    return {"kind": "other", "publisher": "USGS field-visit or sample record", "key": [site, param]}, False


def adapt_t1(body: bytes, spec: dict, targets: list[dict], frame: set, rules: dict, census: dict, cache_dir: str) -> dict:
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8"))))
    by_lake = {t["lakeId"]: t for t in targets}
    usgs_sites = {r["usgs_site_no"]: (float(r["lat"]), float(r["lon"])) for r in rows if r["usgs_site_no"] and r["lat"]}
    geo = load_outlines([by_lake[l] for l in sorted(frame) if l in by_lake], census, cache_dir)
    coords = bound_coords([by_lake[l] for l in sorted(frame) if l in by_lake], census, usgs_sites)
    now = dt.datetime.fromisoformat(spec["catalogTime"])
    params = set(rules["usgs"]["parameters"])
    out, counts = [], {"tableRows": len(rows), "noSeries": 0, "notInFrame": 0, "inFrame": 0}
    for r in rows:
        if not r["series_id"]:
            counts["noSeries"] += 1
            continue
        if r["lake_id"] not in frame:
            counts["notInFrame"] += 1
            continue
        counts["inFrame"] += 1
        lake = by_lake[r["lake_id"]]
        lat, lon = float(r["lat"]), float(r["lon"])
        pos = LGC.position(lake, lat, lon)
        cls, cls_why = LGC.classify(rules, r["station_name"], pos,
                                    base_class="POOL" if r["site_type"] in ("LK", "ES") or r["param_cd"] in params else None,
                                    latest=r["period_end"] or None, now=now, date_granular=True)
        cand = {"provider": "usgs", "station": r["usgs_site_no"], "series": r["param_cd"], "origin": "USGS", "lat": lat, "lon": lon}
        ind = LGC.independence(rules, cand, lake["bound"], coords)
        ref, readable = ref_of(r)
        d = datum_of(r["param_cd"], r["datum"])
        if d["stageDatumAltitudeFt"] is not None:
            ref["offsetFt"] = d["stageDatumAltitudeFt"]          # recorded, applied by the evaluation (the fetch stores raw readings)
        begin, end = r["period_begin"], r["period_end"]
        out.append({
            "lakeId": r["lake_id"], "table": "t1", "ref": ref,
            "sessionOnLake": {"ON_LAKE": "ON_LAKE", "NOT_ON_LAKE": "NOT_ON_LAKE"}.get(r["relation"]),   # ON_LAKE_REVIEW: not confirmed
            "sessionRelation": r["relation"], "sessionIdentityStrength": r["identity_strength"] or None,
            "sessionIndependence": r["operator_independence"] if r["operator_independence"] in ("independent", "unclear", "not independent") else None,
            "sessionReason": r["independence_reason"] or None,
            "censusClass": cls, "censusClassWhy": cls_why, "censusPosition": pos,
            "censusTier": ind["tier"], "censusTierReasons": ind["reasons"], "censusTierEvidence": {k: v for k, v in ind.items() if k not in ("tier", "reasons")},
            "equalsBound": any(b["provider"] == "usgs" and b.get("station") == r["usgs_site_no"] and b.get("series") == r["param_cd"] for b in lake["bound"]),
            **d,
            "cadence": r["cadence"] if r["cadence"] in ("SUB_DAILY", "DAILY") else None,
            "periodBegin": begin or None, "periodEnd": end or None,
            "historyCovers": bool(begin and end and begin <= FETCH_BEGIN.isoformat() and end >= FETCH_END.isoformat()),
            "robotsOk": robots_ok(r["robots_status"]),
            "readerAvailable": readable,
            "sourceSeriesId": r["series_id"],
        })
    out.sort(key=lambda x: (x["lakeId"], BS3.series_id(x["ref"])))
    return {"counts": counts, "geometry": geo, "rows": out}


# ------------------------------------------------------------------------------------------------ t2: non-USGS agency feeds table (LAF)
T2_INDEPENDENCE = {"INDEPENDENT_AGENCY": "independent", "UNCERTAIN": "unclear", "NO_OPERATOR_FEED": "unclear",
                   "NOT_INDEPENDENT": "not independent", "COPY_OF_USGS": "not independent",
                   "OPERATOR_FEED": "unclear"}   # the operator's own feed: a separate LAF label, not an exclusion (review round 5)
T2_NO_SERIES = {"NONE_FOUND", "NO_FEED"}
T2_ROBOTS = {"READ": True, "USABLE": True, "FORBIDDEN": False, "PROVIDER_DISABLED": False, "NEVER_CONTACTED": False}   # HOLD: unknown
T2_PROVIDER_ORIGIN = {"nwps": "NWS_REDISTRIBUTION", "hads": "NWS_REDISTRIBUTION", "rise": "RISE_UNCONFIRMED", "tva": "TVA"}  # census rule


def t2_on_lake(r: dict) -> str | None:
    """Session identity: a LAKE_LEVEL series in or on the lake outline is ON_LAKE; a TAILWATER series is NOT_ON_LAKE; a river STAGE
    series, a point-only match or no identity is unconfirmed (None)."""
    if r["seriesClass"] == "TAILWATER":
        return "NOT_ON_LAKE"
    if r["seriesClass"] == "LAKE_LEVEL" and r["identity"] in ("IN_LAKE", "ON_SHORE"):
        return "ON_LAKE"
    return None


def adapt_t2(body: bytes, spec: dict, targets: list[dict], frame: set, rules: dict, census: dict, cache_dir: str) -> dict:
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8"))))
    by_lake = {t["lakeId"]: t for t in targets}
    geo = load_outlines([by_lake[l] for l in sorted(frame) if l in by_lake], census, cache_dir)
    coords = bound_coords([by_lake[l] for l in sorted(frame) if l in by_lake], census, {})
    now = dt.datetime.fromisoformat(spec["catalogTime"])
    out, counts = [], {"tableRows": len(rows), "noSeries": 0, "notInFrame": 0, "inFrame": 0}
    for r in rows:
        if r["access"] in T2_NO_SERIES or not r["provider"]:
            counts["noSeries"] += 1
            continue
        if r["lakeId"] not in frame:
            counts["notInFrame"] += 1
            continue
        counts["inFrame"] += 1
        lake = by_lake[r["lakeId"]]
        prov = r["provider"]
        ref = ({"kind": "nwps", "family": "NWS", "key": [r["stationId"]]} if prov == "nwps"
               else {"kind": "other", "publisher": prov, "key": [r["stationId"] or r["lakeId"]], "endpoint": r["endpoint"] or None})
        cls = tier = None
        known_origin = T2_PROVIDER_ORIGIN.get(prov)
        cls_why, tier_reasons, tier_ev, pos = [], [], {}, None
        if r["lat"] and r["lon"]:
            lat, lon = float(r["lat"]), float(r["lon"])
            pos = LGC.position(lake, lat, lon)
            cls, cls_why = LGC.classify(rules, r["stationName"], pos, latest=r["lastObservedUtc"] or None, now=now)
            if known_origin:
                ind = LGC.independence(rules, {"provider": prov, "station": r["stationId"], "series": None, "origin": known_origin,
                                               "lat": lat, "lon": lon}, lake["bound"], coords)
                tier, tier_reasons = ind["tier"], ind["reasons"]
                tier_ev = {k: v for k, v in ind.items() if k not in ("tier", "reasons")}
            else:   # the census rules define no origin for this publisher; an invented one could read as a different agency
                tier_reasons = [f"census rules LGC-2026-12-01.1 name no origin agency for provider {prov}; tier not computed"]
        out.append({
            "lakeId": r["lakeId"], "table": "t2", "ref": ref,
            "sessionOnLake": t2_on_lake(r), "sessionRelation": f"{r['identity'] or '-'}/{r['seriesClass'] or '-'}",
            "sessionIndependence": T2_INDEPENDENCE.get(r["independence"]), "sessionReason": r["originEvidence"] or None,
            "sessionOrigin": r["origin"] or None, "sessionAccess": r["access"], "sessionActivity": r["activity"] or None,
            "censusClass": cls, "censusClassWhy": cls_why, "censusPosition": pos,
            "censusTier": tier, "censusTierReasons": tier_reasons, "censusTierEvidence": tier_ev,
            "equalsBound": bool(r["stationId"]) and any(
                (b["provider"] in ("nwps", "hads") if prov in ("nwps", "hads") else b["provider"] == prov) and str(b.get("station")) == r["stationId"]
                for b in lake["bound"]),
            "datum": None, "datumConstantFt": None,
            "cadence": None, "historyCovers": None,
            "robotsOk": T2_ROBOTS.get(r["access"]),
            "readerAvailable": False,                         # no committed v3 reader for any t2 publisher (nwps: NWS redistribution)
            "sourceSeriesId": f"{prov}:{r['stationId']}",
        })
    out.sort(key=lambda x: (x["lakeId"], BS3.series_id(x["ref"]), x["sourceSeriesId"]))
    return {"counts": counts, "geometry": geo, "rows": out}


def build(key: str, census_dir: str) -> dict:
    spec = table_spec(key)
    body = read_pinned(spec)
    rules, rules_sha = LGC.load_rules()
    census_path = os.path.join(census_dir, "census-run-1", "census.json")
    census = json.load(open(census_path, encoding="utf-8"))
    if census.get("rulesId") != LGC.RULES_ID:
        raise SystemExit(f"REFUSED: census run rules {census.get('rulesId')} != {LGC.RULES_ID}")
    targets = LGC.load_targets()["lakes"]
    frame = set(BS2.load_accepted())
    res = {"t1": adapt_t1, "t2": adapt_t2}[key](body, spec, targets, frame, rules, census, os.path.join(census_dir, "cache"))
    return {"protocol": PROTOCOL, "table": key, "source": spec, "adapter": "adapt_tables_v3.py",
            "census": {"rulesId": LGC.RULES_ID, "rulesSha256": rules_sha, "run": "census-run-1",
                       "censusJsonSha256": sha256_bytes(open(census_path, "rb").read())},
            "labels": ["INTERNAL_EXPERIMENTAL", "NOT_FOR_CUSTOMERS"], "valuesRead": 0, **res}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("key", choices=sorted(TABLE_META))
    ap.add_argument("--census-dir", required=True, help="the LGC-2026-12-01.1 census folder (census-run-1/census.json and cache/)")
    ap.add_argument("--check", action="store_true", help="rebuild and compare with the committed file")
    ap.add_argument("--revise", action="store_true", help="replace the file; only with a new entry in the table's `revisions`")
    a = ap.parse_args(argv)
    text = BS3.dumps(build(a.key, a.census_dir))
    path = BS3.DISCOVERED[a.key]
    if a.check:
        same = os.path.exists(path) and open(path, encoding="utf-8").read() == text
        print("discovered table matches the adapter" if same else "DIFFERS")
        return 0 if same else 1
    if os.path.exists(path) and not a.revise:
        print(f"REFUSED: {path} exists (write-once before its fetch); use --check")
        return 2
    with open(path, "w" if a.revise else "x", encoding="utf-8") as fh:
        fh.write(text)
    print(f"wrote {path} sha256={sha256_bytes(text.encode())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
