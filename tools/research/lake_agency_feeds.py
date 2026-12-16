#!/usr/bin/env python3
"""Lake agency and operator feed census (rules LAF-2026-12-16.1): every non-USGS, non-USACE lake-level feed for every directory lake.

The companion of the USGS / CWMS gauge census (LGC-2026-12-01.1). For each of the directory lakes it lists:
  - NWS NWPS gauges in or on the lake (catalog: one request for the national gauge list), each with its identity (outline position,
    SHEF code class, name match, activity) and the DCP owner from the HADS station definitions (one request);
  - NOAA CO-OPS Great Lakes water-level stations for the Great Lakes (station list, one request, if robots.txt allows it);
  - the operator's own feed where it is TVA (never contacted: robots.txt) or Reclamation RISE (disabled: robots.txt);
  - state agency, utility, river authority, water district, city and tribal sources from the desk survey (no request here);
and marks every row's independence from the lake operator's own feed. Lakes with nothing get one NONE_FOUND row.

Metadata only. The NWPS gauge list carries each gauge's latest value: the parser keeps id, name, place, SHEF code, time stamp and an
out-of-service flag and drops every value before anything is stored; value-bearing bodies are never written to disk (only their
sha256). It never writes Firebase, buckets, bindings, accepted lists, knowledge releases or scores.

Rules: docs/brains/lake-agency-feeds/LAF-2026-12-16.<n>.rules.json, each committed alone with its sha256 sidecar before any run of it.
.1 (run 1 kept) and .2 (corrected HADS owner-code rule) are both registered; --rules-id picks one, default the latest.
Fetching reuses lake_gauge_census.Fetcher (GET only, host allow-list, robots.txt per RFC 9309 conservative, per-host spacing, request
budget, notBefore guard, no redirects). Its built-in never-list is the LGC census's own; this census sets its never-list from its
rules (TVA and data.usbr.gov always included).

    verify      check the rules against the committed sha256 sidecar and the work branch
    lakes       offline: the target table (operator family, bound families) as JSON
    run         the census: --desk DIR (desk survey JSON files) --out DIR (write-once run folder) [--docs DIR]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lake_gauge_census as lgc  # noqa: E402  (shared fetcher, targets, geometry)

REPO = lgc.REPO
REGISTERED = ("LAF-2026-12-16.1", "LAF-2026-12-16.2")
RULES_ID = REGISTERED[-1]
DOCS = os.path.join(REPO, "docs", "brains", "lake-agency-feeds")
RULES = os.path.join(DOCS, f"{RULES_ID}.rules.json")


def rules_path(rules_id: str = RULES_ID) -> str:
    if rules_id not in REGISTERED:
        raise SystemExit(f"REFUSED: {rules_id} is not a registered rulesId")
    return os.path.join(DOCS, f"{rules_id}.rules.json")
LAKE_DIRECTORY_SWIFT = os.path.join(REPO, "Sources", "SectorEngine", "Support", "LakeDirectory.swift")
NWPS_URL = "https://api.water.noaa.gov/nwps/v1/gauges"
HADS_URL = "https://hads.ncep.noaa.gov/compressed_defs/all_dcp_defs.txt"
COOPS_URL = "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=waterlevels"
REGISTRY = lgc.REGISTRY_BASE
ALWAYS_NEVER = {"tva.com", "www.tva.com", "data.usbr.gov"}
COLUMNS = ["lakeId", "name", "state", "operator", "operatorFamily", "bindingStatus", "boundFamilies", "family", "provider", "stationId",
           "stationName", "lat", "lon", "basis", "identity", "distanceToOutlineM", "distanceToPointM", "shefCode", "seriesClass",
           "nameMatch", "shared", "lastObservedUtc", "activity", "origin", "originEvidence", "independence", "access", "accessEvidence",
           "endpoint", "note"]


# ------------------------------------------------------------------------------------------------------------------ rules
def load_rules(path: str = RULES, rules_id: str | None = None) -> tuple[dict, str]:
    rules_id = rules_id or os.path.basename(path).removesuffix(".rules.json")
    digest = lgc.sha256_file(path)
    side = path + ".sha256"
    if not os.path.exists(side):
        raise SystemExit(f"REFUSED: no committed hash sidecar {os.path.basename(side)}")
    if digest != open(side, encoding="utf-8").read().split()[0]:
        raise SystemExit(f"REFUSED: rules sha256 {digest} differs from the pre-registered sidecar")
    rules = json.load(open(path, encoding="utf-8"))
    if rules.get("rulesId") != rules_id or rules_id not in REGISTERED:
        raise SystemExit(f"REFUSED: rules {rules.get('rulesId')} are not {rules_id}")
    return rules, digest


def registration(path: str = RULES) -> dict:
    """The commit that registered the rules, and proof that HEAD carries them unchanged (pre-registration is immutable)."""
    rel = os.path.relpath(path, REPO)
    git = lambda *a: subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, check=True).stdout.strip()
    first = git("log", "--diff-filter=A", "--format=%H %cI", "--", rel).splitlines()
    if not first:
        raise SystemExit("REFUSED: the rules file is not committed")
    commit, at = first[-1].split()
    head_blob = subprocess.run(["git", "-C", REPO, "show", f"HEAD:{rel}"], capture_output=True, check=True).stdout
    if lgc.sha256_bytes(head_blob) != lgc.sha256_file(path):
        raise SystemExit("REFUSED: the working copy of the rules differs from HEAD")
    if git("log", "--format=%H", f"{commit}..HEAD", "--", rel):
        raise SystemExit("REFUSED: the rules were changed after registration; register a new rulesId instead")
    return {"commit": commit, "committedAt": at}


# ------------------------------------------------------------------------------------------------------------------ fetching
class Fetcher(lgc.Fetcher):
    """lake_gauge_census.Fetcher with this census's never-list and a faster spacing for Sector's own registry bucket."""

    def __init__(self, rules: dict, **kw):
        super().__init__(rules, out=None, **kw)          # out=None: no cache, nothing raw is written
        self.never = set(rules.get("neverContacted") or {}) | ALWAYS_NEVER
        self.registry_gap = float(rules["fetch"].get("registryMinSecondsBetweenRequests", self.gap))

    def _wait(self, host: str):
        gap, self.gap = self.gap, (self.registry_gap if host == "storage.googleapis.com" else self.gap)
        try:
            super()._wait(host)
        finally:
            self.gap = gap


# ------------------------------------------------------------------------------------------------------------------ targets
def directory_operators(path: str = LAKE_DIRECTORY_SWIFT) -> dict[str, str]:
    out = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith('{"name"'):
            r = json.loads(line.rstrip().rstrip(","))
            out[f"{r['name']}|{r['state']}"] = (r.get("operatorName") or "").strip()
    return out


FAMILY_KEYWORDS = [("TVA", "TVA"), ("USBR", "USBR"), ("RECLAMATION", "USBR"), ("USACE", "USACE"), ("CORPS", "USACE"),
                   ("IBWC", "IBWC"), ("NOAA", "GREAT_LAKES_BOARD"), ("IJC", "GREAT_LAKES_BOARD"), ("GREAT LAKE", "GREAT_LAKES_BOARD")]


def operator_family(name: str) -> str:
    u = (name or "").upper()
    hits = [(m.start(), fam) for kw, fam in FAMILY_KEYWORDS for m in [re.search(r"(?<![A-Z])" + re.escape(kw), u)] if m]
    if hits:
        return min(hits)[1]
    if not u.strip() or u.strip() in ("—", "-") or re.match(r"^(NONE|NATURAL|TIDAL)", u.strip()):
        return "NONE"
    return "OTHER"


BOUND_FAMILY = {"tva": "TVA", "cwms": "USACE", "a2w": "USACE", "usgs": "USGS", "usgsStage": "USGS", "rise": "USBR", "nwps": "NWS",
                "hads": "NWS", "cdec": "CDEC", "coops": "NOAA_COOPS"}


def targets() -> tuple[list[dict], dict]:
    t = lgc.load_targets()
    ops = directory_operators()
    missing = [l["lakeId"] for l in t["lakes"] if l["lakeId"] not in ops]
    if missing:
        raise SystemExit(f"REFUSED: {len(missing)} directory lakes have no operator row in LakeDirectory.swift: {missing[:5]}")
    for lake in t["lakes"]:
        lake["operator"] = ops[lake["lakeId"]]
        lake["operatorFamily"] = operator_family(lake["operator"])
        fams = []
        for ref in lake["bound"]:
            f = BOUND_FAMILY.get(ref["provider"], (ref["provider"] or "UNKNOWN").upper())
            if f not in fams:
                fams.append(f)
        lake["boundFamilies"] = fams
        prim = [r for r in lake["bound"] if r["role"] == "primary"]
        lake["primaryFamily"] = BOUND_FAMILY.get(prim[0]["provider"]) if prim else None
    t["inputs"][os.path.relpath(LAKE_DIRECTORY_SWIFT, REPO)] = lgc.sha256_file(LAKE_DIRECTORY_SWIFT)
    return t["lakes"], t


# ------------------------------------------------------------------------------------------------------------------ parsers
def parse_nwps(body: bytes) -> list[dict]:
    """Keep identity fields only; every value (primary, secondary, units, flood category text) is dropped here."""
    d = json.loads(body)
    gauges = d.get("gauges") if isinstance(d, dict) else d
    out = []
    for g in gauges or []:
        obs = ((g.get("status") or {}).get("observed") or {})
        out.append({"lid": (g.get("lid") or "").strip().upper(), "name": (g.get("name") or "").strip(),
                    "state": ((g.get("state") or {}).get("abbreviation") or ""),
                    "lat": g.get("latitude"), "lon": g.get("longitude"),
                    "pe": (((g.get("pedts") or {}).get("observed")) or "").strip().upper(),
                    "validTime": obs.get("validTime"), "outOfService": obs.get("floodCategory") == "out_of_service"})
    return out


def map_owner(value: str, vocab: dict) -> str | None:
    v = (value or "").strip().upper()
    if not v:
        return None
    for key, fam in vocab.items():
        if v == key or v.startswith(key):
            return fam
    return None


OWNER_CODE = re.compile(r"^(?=[A-Z0-9]*[A-Z])[A-Z0-9]{6}$")


def map_owner_code(value: str, codes: list) -> str | None:
    """.2: the family of the first registered owner-code pattern the code matches; None outside every pattern."""
    v = (value or "").strip()
    for pattern, fam in codes:
        if re.search(pattern, v):
            return fam
    return None


def parse_hads(text: str, lids: set[str], hads: dict) -> tuple[dict[str, str], dict]:
    """DCP owner family per NWS location id. Field positions are found by the registered rule, never assumed.

    `hads` is the registration's hads section: .1 carries ownerVocabulary (owner field = >= 80% of lines in the vocabulary);
    .2 carries ownerCodes (owner field = >= 95% of lines a 6-character code, 20-2000 distinct values; unmatched codes OTHER:<code>).
    A bare vocabulary dict is read as .1."""
    if "ownerCodes" not in hads and "ownerVocabulary" not in hads:
        hads = {"ownerVocabulary": hads}
    rows = [[f.strip() for f in line.split("|")] for line in text.splitlines() if "|" in line]
    info = {"lines": len(rows), "nwsliField": None, "ownerField": None, "state": "CATALOG_UNUSABLE"}
    if not rows:
        return {}, info
    width = max(len(r) for r in rows)
    lid_hits = [sum(1 for r in rows if i < len(r) and r[i].upper() in lids) for i in range(width)]
    best = max(lid_hits)
    if best == 0 or lid_hits.count(best) != 1:
        return {}, info
    ni = lid_hits.index(best)
    if "ownerCodes" in hads:
        codes = hads["ownerCodes"]
        def owner_field(i):
            vals = [r[i] for r in rows if i < len(r) and r[i]]
            return (sum(1 for v in vals if OWNER_CODE.match(v)) >= 0.95 * len(rows) and 20 <= len(set(vals)) <= 2000)
        fam_of = lambda v: map_owner_code(v, codes) or f"OTHER:{v.strip()}"
    else:
        vocab = hads["ownerVocabulary"]
        owner_field = lambda i: sum(1 for r in rows if i < len(r) and map_owner(r[i], vocab)) >= 0.8 * len(rows)
        fam_of = lambda v: map_owner(v, vocab) or f"OTHER:{v.strip().upper()}"
    owner_ok = [i for i in range(width) if i != ni and owner_field(i)]
    info["nwsliField"] = ni
    if len(owner_ok) != 1:
        info["ownerCandidates"] = owner_ok
        return {}, info
    oi = owner_ok[0]
    info.update(ownerField=oi, state="PARSED")
    fams: dict[str, set] = {}
    raw: dict[str, set] = {}
    for r in rows:
        if ni < len(r) and oi < len(r) and r[ni]:
            lid = r[ni].upper()
            fam = fam_of(r[oi])
            fams.setdefault(lid, set()).add(fam)
            raw.setdefault(lid, set()).add(r[oi].strip())
    owners = {lid: (next(iter(f)) if len(f) == 1 else "UNKNOWN") for lid, f in fams.items()}
    info["ownerRaw"] = {lid: sorted(v) for lid, v in raw.items()}
    info["ambiguous"] = sorted(lid for lid, f in fams.items() if len(f) > 1)
    return owners, info


def parse_coops(body: bytes) -> list[dict]:
    d = json.loads(body)
    out = []
    for s in d.get("stations") or []:
        if s.get("greatlakes") is True:
            out.append({"id": str(s.get("id")), "name": s.get("name") or "", "lat": s.get("lat"), "lon": s.get("lng")})
    return out


# ------------------------------------------------------------------------------------------------------------------ classification
GENERIC = {"lake", "lakes", "reservoir", "res", "pond", "ponds", "the", "of"}


def name_tokens(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", (name or "").lower()) if len(w) >= 3 and w not in GENERIC}


def name_match(lake_name: str, gauge_name: str) -> bool:
    return bool(name_tokens(lake_name) & set(re.findall(r"[a-z]+", (gauge_name or "").lower())))


def series_class(rules: dict, pe: str, name: str) -> str:
    n = (name or "").lower()
    if re.search(r"tail ?water|below (the )?dam|blw dam|(?<![a-z])tw(?![a-z])", n):
        return "TAILWATER"
    code = (pe or "")[:2]
    for cls, codes in rules["nwps"]["seriesClass"].items():
        if isinstance(codes, list) and code in codes:
            return cls
    return "OTHER"


def parse_time(s: str | None) -> dt.datetime | None:
    t = lgc.parse_time(s) if s else None
    return None if (t is None or t.year < 1900) else t


def activity(g: dict, fetched_at: dt.datetime) -> str:
    if re.search(r"inactive|decommissioned", g["name"].lower()):
        return "INACTIVE"
    if g.get("outOfService"):
        return "OUT_OF_SERVICE"
    t = parse_time(g.get("validTime"))
    if t is None:
        return "NO_OBSERVATION"
    return "ACTIVE" if fetched_at - t <= dt.timedelta(days=7) else "STALE"


def search_box(lake: dict) -> list[float]:
    if lake.get("_polys"):
        return lgc.expand_bbox(lgc.bbox_of(lake["_polys"]), 1600)
    return lgc.expand_bbox([lake["lon"], lake["lat"], lake["lon"], lake["lat"]], 5100)


def has_level_row(r: dict) -> bool:
    """A row that gives the lake something: an NWPS/CO-OPS lake-level or stage series that was read, an operator-feed row (TVA, RISE),
    or a desk source that publishes a level (whatever its access verdict)."""
    if r.get("access") == "READ" and r.get("provider") in ("nwps", "coops") and r.get("seriesClass") in ("LAKE_LEVEL", "STAGE"):
        return True
    if r.get("family") in ("TVA", "USBR"):
        return True
    return r.get("access") in ("USABLE", "HOLD", "FORBIDDEN") and r.get("seriesClass") == "LAKE_LEVEL"


def identity(lake: dict, lat, lon) -> dict | None:
    """IN_LAKE / ON_SHORE (outline basis, <= 1500 m) or NEAR_POINT (no outline, <= 5000 m); None when outside the area."""
    if lat is None or lon is None:
        return None
    pos = lgc.position(lake, float(lat), float(lon))
    if pos["basis"] == "OUTLINE":
        if pos["inside"]:
            return dict(pos, identity="IN_LAKE")
        return dict(pos, identity="ON_SHORE") if pos["distanceToOutlineM"] <= 1500 else None
    return dict(pos, identity="NEAR_POINT") if pos["distanceToPointM"] <= 5000 else None


NON_FEDERAL = {"STATE", "UTILITY", "LOCAL", "PRIVATE"}


def independence(origin: str, lake: dict) -> str:
    op, bound, primary = lake["operatorFamily"], lake["boundFamilies"], lake.get("primaryFamily")
    if op not in ("OTHER", "NONE") and origin == op:
        return "NOT_INDEPENDENT"
    if primary and origin == primary:
        return "NOT_INDEPENDENT"
    if origin == "USGS":
        return "COPY_OF_USGS"
    if op == "NONE" and not bound:
        return "NO_OPERATOR_FEED"
    if origin == "UNKNOWN":
        return "UNCERTAIN"
    if op == "OTHER" and (origin in NON_FEDERAL or origin.startswith("OTHER:") or origin.startswith("SRC:")):
        return "UNCERTAIN"
    if origin in bound:
        return "NOT_INDEPENDENT"
    return "INDEPENDENT_AGENCY"


SOURCE_GENERIC = {"the", "and", "of", "dam", "lake", "lakes", "river", "power", "energy", "water", "state", "dept", "department",
                  "county", "city", "district", "authority", "company", "inc", "park", "parks", "reservoir", "natural", "resources",
                  "project", "unit", "outlet", "local", "public", "supply", "works", "commission", "conservancy", "irrigation",
                  "services", "utilities", "utility", "renewable", "renewables", "corporation", "corp", "board", "control", "agency",
                  "division", "office", "for", "data", "management", "regional", "group", "missouri", "carolina", "south", "north"}


def operator_named(source: dict, operator: str) -> bool:
    """True when the desk source and the lake's operator share a distinctive word (or the source id is an operator word)."""
    words = lambda s: {w for w in re.findall(r"[a-z0-9&]+", (s or "").lower()) if len(w) >= 3 and w not in SOURCE_GENERIC}
    op = words(operator)
    return bool(op & (words(source.get("source")) | words((source.get("sourceId") or "").replace("-", " "))))


DESK_ORIGIN = {"COPY_USGS": "USGS", "COPY_USACE": "USACE", "COPY_USBR": "USBR", "COPY_NWS": "NWS", "AGGREGATOR": "UNKNOWN",
               "UNKNOWN": "UNKNOWN"}


def desk_independence(src: dict, lake: dict) -> tuple[str, str]:
    origin = src.get("origin") or "UNKNOWN"
    if origin == "OWN_GAUGE":
        if operator_named(src, lake["operator"]):
            return "OPERATOR_FEED", f"SRC:{src.get('sourceId')}"
        fam = f"SRC:{src.get('sourceId')}"
        return independence(fam, lake), fam
    fam = DESK_ORIGIN.get(origin, "UNKNOWN")
    return independence(fam, lake), fam


# ------------------------------------------------------------------------------------------------------------------ census
def base_row(lake: dict) -> dict:
    return {"lakeId": lake["lakeId"], "name": lake["name"], "state": lake["state"], "operator": lake["operator"],
            "operatorFamily": lake["operatorFamily"], "bindingStatus": lake["bindingStatus"],
            "boundFamilies": "+".join(lake["boundFamilies"])}


def bound_station(lake: dict, provider: str) -> str:
    return ";".join(sorted({str(r["station"]) for r in lake["bound"] if r["provider"] == provider and r.get("station")}))


def load_desk(desk_dir: str) -> tuple[list[dict], dict]:
    sources, hashes = [], {}
    for fn in sorted(os.listdir(desk_dir)):
        if fn.endswith(".json"):
            p = os.path.join(desk_dir, fn)
            hashes[fn] = lgc.sha256_file(p)
            for s in json.load(open(p, encoding="utf-8")):
                s["_file"] = fn
                sources.append(s)
    return sources, hashes


def run(rules: dict, digest: str, fetcher: Fetcher, lakes: list[dict], desk: list[dict], now: dt.datetime) -> dict:
    by_id = {l["lakeId"]: l for l in lakes}
    rows: list[dict] = []
    errors: list[dict] = []
    families: dict[str, dict] = {}

    # geometry (Lake Registry), as the LGC census reads it
    try:
        st, body = fetcher.get(f"{REGISTRY}/registry/lakes.v1.json")
        if st != 200:
            raise RuntimeError(f"HTTP {st}")
        idx = json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
        entries = {e["lakeId"]: e for e in (idx.get("lakes") if isinstance(idx, dict) else idx) or []}
        geo = {"index": lgc.sha256_bytes(body), "outlines": {}}
        for lake in lakes:
            e = entries.get(lake["lakeId"])
            if not e or not e.get("geometry"):
                continue
            try:
                st, b = fetcher.get(f"{REGISTRY}/lakes/{lgc.lake_key(lake['lakeId'])}/geometry.v1.analysis.geojson.gz")
                if st != 200:
                    raise RuntimeError(f"HTTP {st}")
                geo["outlines"][lake["lakeId"]] = lgc.sha256_bytes(b)
                lake["_polys"] = lgc.polygons_of(json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b))
            except Exception as ex:
                errors.append({"stage": "geometry", "lakeId": lake["lakeId"], "error": str(ex)[:200]})
    except Exception as ex:
        errors.append({"stage": "geometry", "error": f"registry index: {str(ex)[:200]}"})
        geo = {"index": None, "outlines": {}}

    def fetch_catalog(fam: str, url: str) -> tuple[bytes | None, dt.datetime | None]:
        try:
            st, body = fetcher.get(url, cache=False)
        except lgc.Refused as ex:
            families[fam] = {"access": "PROVIDER_DISABLED", "why": str(ex)}
            return None, None
        if st != 200:
            families[fam] = {"access": "CATALOG_FAILED", "why": f"HTTP {st}"}
            return None, None
        families[fam] = {"access": "READ", "bytes": len(body), "sha256": lgc.sha256_bytes(body)}
        return body, fetcher.last_fetched_at

    # NWS NWPS + HADS owners
    body, fetched = fetch_catalog("NWPS", NWPS_URL)
    gauges = parse_nwps(body) if body else []
    body = None   # the value-bearing body is released, never written
    owners, hads_info = {}, {"state": "NOT_READ"}
    if gauges:
        hb, _ = fetch_catalog("HADS", HADS_URL)
        if hb:
            owners, hads_info = parse_hads(hb.decode("utf-8", "replace"), {g["lid"] for g in gauges}, rules["hads"])
            families["HADS"]["parse"] = {k: v for k, v in hads_info.items() if k not in ("ownerRaw",)}
    nwps_hits: dict[str, list[str]] = {}
    located = [g for g in gauges if g["lat"] is not None and g["lon"] is not None]
    for lake in lakes:
        w, s_, e, n = search_box(lake)
        for g in located:
            if not (w <= g["lon"] <= e and s_ <= g["lat"] <= n):
                continue
            pos = identity(lake, g["lat"], g["lon"])
            if pos is None:
                continue
            nwps_hits.setdefault(g["lid"], []).append(lake["lakeId"])
            cls = series_class(rules, g["pe"], g["name"])
            origin = owners.get(g["lid"], "UNKNOWN")
            ev = ("HADS owner " + "/".join(hads_info.get("ownerRaw", {}).get(g["lid"], []))) if g["lid"] in owners else \
                 ("HADS: no definition for this lid" if hads_info.get("state") == "PARSED" else f"HADS {hads_info.get('state')}")
            ind = independence(origin, lake)
            if lake["bindingStatus"] != "NONE" and g["lid"] in bound_station(lake, "nwps").split(";") + bound_station(lake, "hads").split(";"):
                ind = "NOT_INDEPENDENT"
                ev += "; this lid is the lake's bound nwps/hads series"
            rows.append(dict(base_row(lake), family="NWS", provider="nwps", stationId=g["lid"], stationName=g["name"], lat=g["lat"],
                             lon=g["lon"], basis=pos["basis"], identity=pos["identity"], distanceToOutlineM=pos["distanceToOutlineM"],
                             distanceToPointM=pos["distanceToPointM"], shefCode=g["pe"], seriesClass=cls,
                             nameMatch=name_match(lake["name"], g["name"]), shared=False, lastObservedUtc=g["validTime"] or "",
                             activity=activity(g, fetched), origin=origin, originEvidence=ev, independence=ind, access="READ",
                             accessEvidence="NWPS gauge list (values dropped at parse)", endpoint=f"{NWPS_URL}/{g['lid']}",
                             note="HAND_REVIEW (no outline)" if pos["basis"] == "POINT_ONLY" else ""))
    shared = {lid for lid, ls in nwps_hits.items() if len(ls) > 1}
    for r in rows:
        if r["provider"] == "nwps" and r["stationId"] in shared:
            r["shared"] = True
    if not gauges:
        for lake in lakes:
            rows.append(dict(base_row(lake), family="NWS", provider="nwps", access=families.get("NWPS", {}).get("access", "CATALOG_FAILED"),
                             accessEvidence=families.get("NWPS", {}).get("why", ""), independence="", note="family incomplete"))

    # NOAA CO-OPS (Great Lakes)
    gl = [l for l in lakes if l["operatorFamily"] == "GREAT_LAKES_BOARD"]
    if gl:
        cb, _ = fetch_catalog("COOPS", COOPS_URL)
        stations = parse_coops(cb) if cb else []
        for lake in gl:
            if not cb:
                rows.append(dict(base_row(lake), family="NOAA_COOPS", provider="coops", access=families["COOPS"]["access"],
                                 accessEvidence=families["COOPS"].get("why", ""), independence="", note="family incomplete"))
                continue
            hits = []
            if lake.get("_polys"):   # outline + 1500 m first, else 25 km of the directory point (rules sourceRows.COOPS)
                hits = [(s, p) for s in stations for p in [identity(lake, s["lat"], s["lon"])] if p is not None]
            if not hits:
                for s in stations:
                    d = lgc.haversine_m(lake["lat"], lake["lon"], float(s["lat"]), float(s["lon"]))
                    if d <= 25000:
                        hits.append((s, {"basis": "POINT_25KM", "identity": "NEAR_POINT", "distanceToOutlineM": None,
                                         "distanceToPointM": round(d)}))
            for s, pos in hits:
                ind = "OPERATOR_FEED" if "NOAA" in lake["operator"].upper() else independence("NOAA_COOPS", lake)
                rows.append(dict(base_row(lake), family="NOAA_COOPS", provider="coops", stationId=s["id"], stationName=s["name"],
                                 lat=s["lat"], lon=s["lon"], basis=pos["basis"], identity=pos["identity"],
                                 distanceToOutlineM=pos["distanceToOutlineM"], distanceToPointM=pos["distanceToPointM"],
                                 seriesClass="LAKE_LEVEL", nameMatch=name_match(lake["name"], s["name"]), origin="NOAA_COOPS",
                                 originEvidence="CO-OPS station list (greatlakes=true)", independence=ind, access="READ",
                                 accessEvidence="mdapi station list", endpoint=f"{COOPS_URL.split('?')[0]}"))

    # operator feeds never contacted: TVA, RISE
    for lake in lakes:
        if lake["operatorFamily"] == "TVA":
            rows.append(dict(base_row(lake), family="TVA", provider="tva", stationId=bound_station(lake, "tva"), origin="TVA",
                             independence="OPERATOR_FEED", access="NEVER_CONTACTED", accessEvidence=rules["neverContacted"]["tva.com"],
                             endpoint="https://www.tva.com/RestApi/observed-data-48-hours/{LID}", note="bound TVA id from the bindings" if bound_station(lake, "tva") else "no TVA binding"))
        if lake["operatorFamily"] == "USBR":
            rows.append(dict(base_row(lake), family="USBR", provider="rise", stationId=bound_station(lake, "rise"), origin="USBR",
                             independence="OPERATOR_FEED", access="PROVIDER_DISABLED", accessEvidence=rules["neverContacted"]["data.usbr.gov"],
                             endpoint="https://data.usbr.gov/rise/api/result?itemId={item}", note="bound RISE item from the bindings" if bound_station(lake, "rise") else "no RISE binding"))

    # desk survey sources (no request)
    unmatched = []
    for src in desk:
        for lid in src.get("lakes") or []:
            lake = by_id.get(lid)
            if not lake:
                unmatched.append({"file": src["_file"], "sourceId": src.get("sourceId"), "lakeId": lid})
                continue
            ind, fam = desk_independence(src, lake)
            if src.get("verdict") == "NO_FEED":
                ind = ""
            rows.append(dict(base_row(lake), family=src.get("kind") or "OTHER", provider=src.get("sourceId") or "",
                             stationId=(src.get("stationIds") or {}).get(lid, ""), stationName=src.get("source") or "",
                             seriesClass="LAKE_LEVEL" if src.get("publishesLevel") == "yes" else "", origin=fam,
                             originEvidence=f"desk survey origin {src.get('origin')}", independence=ind, access=src.get("verdict") or "",
                             accessEvidence=f"robots {src.get('robots')}; terms {src.get('terms')}; login {src.get('login')}; {src.get('why') or ''}".strip(),
                             endpoint=src.get("endpoint") or "", note=f"desk {src['_file']} {src.get('checkedAt') or ''}".strip()))

    have = {r["lakeId"] for r in rows if has_level_row(r)}
    for lake in lakes:
        if lake["lakeId"] not in have:
            rows.append(dict(base_row(lake), family="NONE", provider="", independence="", access="NONE_FOUND",
                             note="no NWPS lake-level or stage gauge in or on the lake, no operator feed row, no desk source with a level"))
    for r in rows:
        for c in COLUMNS:
            r.setdefault(c, "")
    rows.sort(key=lambda r: (r["lakeId"], r["family"], str(r["provider"]), str(r["stationId"])))
    return {"rows": rows, "errors": errors, "families": families, "geometry": geo, "unmatchedDeskLakes": unmatched,
            "hads": {k: v for k, v in hads_info.items() if k != "ownerRaw"}}


def table_bytes(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("true" if v is True else "false" if v is False else v) for k, v in r.items()})
    return buf.getvalue().encode("utf-8")


def summarize(rows: list[dict], lakes: list[dict]) -> dict:
    from collections import Counter
    lev = [r for r in rows if r["provider"] == "nwps" and r["seriesClass"] == "LAKE_LEVEL"]
    usable_lev = [r for r in lev if r["activity"] == "ACTIVE"]
    per_lake = lambda rs: len({r["lakeId"] for r in rs})
    indep = [r for r in usable_lev if r["independence"] == "INDEPENDENT_AGENCY"]
    desk_ok = [r for r in rows if r["access"] == "USABLE" and r["seriesClass"] == "LAKE_LEVEL"]
    return {
        "lakes": len(lakes), "rows": len(rows),
        "byFamily": dict(Counter(r["family"] for r in rows)),
        "byAccess": dict(Counter(r["access"] for r in rows)),
        "nwps": {"rows": sum(1 for r in rows if r["provider"] == "nwps"),
                 "bySeriesClass": dict(Counter(r["seriesClass"] for r in rows if r["provider"] == "nwps")),
                 "lakesWithActiveLakeLevelGauge": per_lake(usable_lev),
                 "activeLakeLevelByIndependence": dict(Counter(r["independence"] for r in usable_lev)),
                 "lakesWithActiveIndependentAgencyLakeLevel": per_lake(indep),
                 "byOrigin": dict(Counter(r["origin"] for r in rows if r["provider"] == "nwps"))},
        "desk": {"rows": sum(1 for r in rows if r["note"].startswith("desk")),
                 "byVerdict": dict(Counter(r["access"] for r in rows if r["note"].startswith("desk"))),
                 "lakesWithUsableSource": per_lake(desk_ok)},
        "noneFound": sum(1 for r in rows if r["access"] == "NONE_FOUND"),
        "byOperatorFamily": dict(Counter(l["operatorFamily"] for l in lakes)),
    }


# ------------------------------------------------------------------------------------------------------------------ main
def _write_once(path: str, body: bytes):
    if os.path.exists(path):
        raise SystemExit(f"REFUSED: {path} exists (write-once)")
    lgc._atomic_write(path, body)


def main(argv=None, now: dt.datetime | None = None, transport=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules-id", default=RULES_ID, choices=REGISTERED, help="which registration to use (default the latest)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    sub.add_parser("lakes")
    r = sub.add_parser("run")
    r.add_argument("--desk", required=True, help="folder of desk-survey JSON files (research folder)")
    r.add_argument("--out", required=True, help="write-once run folder (research folder)")
    r.add_argument("--docs", default=DOCS, help="where the table, its sha256 and the summary are written for the PR")
    a = ap.parse_args(argv)
    rid, rpath = a.rules_id, rules_path(a.rules_id)
    rules, digest = load_rules(rpath, rid)
    if a.cmd == "verify":
        print(json.dumps({"rulesId": rid, "sha256": digest, "registration": registration(rpath)}, indent=1))
        return 0
    lakes, t = targets()
    if a.cmd == "lakes":
        print(json.dumps([{k: v for k, v in l.items() if not k.startswith("_")} for l in lakes], indent=1))
        return 0
    reg = registration(rpath)
    start = now or dt.datetime.now(dt.timezone.utc)
    if dt.datetime.fromisoformat(reg["committedAt"]) >= start:
        raise SystemExit("REFUSED: the rules were registered after the run start")
    desk, desk_hashes = load_desk(a.desk)
    os.makedirs(a.out, exist_ok=False)
    fetcher = Fetcher(rules, transport=transport, now=(lambda: now) if now else None)
    result = run(rules, digest, fetcher, lakes, desk, start)
    end = dt.datetime.now(dt.timezone.utc) if now is None else now
    table = table_bytes(result["rows"])
    tsha = lgc.sha256_bytes(table)
    summary = {"rulesId": rid, "rulesSha256": digest, "registration": reg, "start": start.isoformat(timespec="seconds"),
               "end": end.isoformat(timespec="seconds"), "labels": rules["labels"], "tableSha256": tsha,
               "inputs": t["inputs"], "deskFiles": desk_hashes, "families": result["families"], "hads": result["hads"],
               "geometry": {"index": result["geometry"]["index"], "outlines": len(result["geometry"]["outlines"]),
                            "outlinesSha256": lgc.sha256_bytes(json.dumps(result["geometry"]["outlines"], sort_keys=True).encode())},
               "robots": fetcher.robots_report(), "requests": fetcher.count, "errors": result["errors"],
               "unmatchedDeskLakes": result["unmatchedDeskLakes"], "counts": summarize(result["rows"], lakes)}
    sbytes = (json.dumps(summary, indent=1, sort_keys=True) + "\n").encode()
    _write_once(os.path.join(a.out, "table.csv"), table)
    _write_once(os.path.join(a.out, "summary.json"), sbytes)
    _write_once(os.path.join(a.out, "requests.jsonl"), "".join(json.dumps(x) + "\n" for x in fetcher.log).encode())
    _write_once(os.path.join(a.out, "geometry-hashes.json"), json.dumps(result["geometry"], indent=1, sort_keys=True).encode())
    os.makedirs(a.docs, exist_ok=True)
    for name, body in ((f"{rid}.table.csv", table), (f"{rid}.summary.json", sbytes)):
        _write_once(os.path.join(a.docs, name), body)
    _write_once(os.path.join(a.docs, f"{rid}.table.csv.sha256"), f"{tsha}  {rid}.table.csv\n".encode())
    print(json.dumps({"tableSha256": tsha, "rows": len(result["rows"]), "requests": fetcher.count, "counts": summary["counts"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
