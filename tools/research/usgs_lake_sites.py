#!/usr/bin/env python3
"""USGS lake-level site inventory for every lake in the app (Sector_Ops #51, owner approval comment 7787510262, 2026-12-16).

METADATA ONLY. This tool never reads a water-level value. The one endpoint it may call is the NWIS site service
(https://waterservices.usgs.gov/nwis/site/), which returns the site inventory and the series catalog (parameter codes and the
begin/end dates of each series). The fetcher refuses any other host or path, so the IV/DV value services cannot be reached from
here. It never writes Firebase, buckets, bindings, reviewed sets, scores or any live setting; it writes only under --out and to the
--csv/--md/--json paths it is given.

Two steps:
  fetch  (network)  one site-service request per state for the level parameters below (siteStatus=all, seriesCatalogOutput=true),
                    GET-only, rate limited, write-once raw responses with sha256 and a request log.
  build  (offline)  matches every site to every app lake (lakes-directory.json, 648 lakes) by its Lake Registry outline, classifies
                    whether the site is on the lake, and records datum, period of record, identity evidence and operator
                    independence evidence. Lake outlines are read from an existing response cache (the LGC-2026-12-01.1 census
                    cache) and each is verified against the sha256 that run recorded; this step sends no request.

  python3 tools/research/usgs_lake_sites.py fetch --out DIR [--states AL TN]
  python3 tools/research/usgs_lake_sites.py build --out DIR --geometry-cache CACHE --geometry-hashes CENSUS_JSON \
          --csv F.csv --md F.md --json F.json
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lake_gauge_census as LGC  # noqa: E402  (geometry helpers, target table and binding loader; unchanged)

SCHEMA = "sector-lake-usgs-sites-v2"
LABELS = ["INTERNAL_EXPERIMENTAL", "NOT_FOR_CUSTOMERS"]
SITE_SERVICE = "https://waterservices.usgs.gov/nwis/site/"
ALLOWED_PREFIX = SITE_SERVICE
USER_AGENT = "SectorLakeResearch/1.0 (metadata-only; read-only)"
MIN_SECONDS_BETWEEN_REQUESTS = 3.0
TIMEOUT_SECONDS = 300
MAX_ATTEMPTS = 3
EMPTY_BODY = b"No sites found matching all criteria"
REGISTRY_BASE = LGC.REGISTRY_BASE

# Level parameters (USGS parameter code dictionary). Elevation codes carry their datum in the definition; stage codes are local.
LEVEL_PARAMS = {
    "62614": ("Lake or reservoir water surface elevation above NGVD 1929, ft", "ELEVATION", "NGVD29"),
    "62615": ("Lake or reservoir water surface elevation above NAVD 1988, ft", "ELEVATION", "NAVD88"),
    "62616": ("Lake or reservoir water surface elevation above NGVD 1929, m", "ELEVATION", "NGVD29"),
    "62617": ("Lake or reservoir water surface elevation above NAVD 1988, m", "ELEVATION", "NAVD88"),
    "00062": ("Elevation of reservoir water surface above datum, ft", "ELEVATION", None),
    "63158": ("Stream water level elevation above NGVD 1929, ft", "ELEVATION", "NGVD29"),
    "63160": ("Stream water level elevation above NAVD 1988, ft", "ELEVATION", "NAVD88"),
    "00065": ("Gage height, ft", "STAGE", None),
    "30207": ("Gage height, above datum, m", "STAGE", None),
}
STATES = ("AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA "
          "RI SC SD TN TX UT VA VT WA WI WV WY").split()

# Position thresholds (metres). ON_SHORE covers a gauge on the dam, intake tower or bank whose point falls just outside the water
# polygon; NEARBY bounds the "not on lake" context rows (tailwater, inflow) that are listed separately.
ON_SHORE_M = 300
NAME_MATCH_M = 1500
NEARBY_M = 2000
POINT_ONLY_M = 3000
# A lake-type site whose name matches the lake is searched further out: NWIS coordinates are often rounded (a site number like
# 442400084472801 is a 1-second grid point), so a lake's own gauge can be published kilometres from its outline (Houghton Lake MI).
NAME_MATCH_FAR_M = 5000
# A series that ended before this date is ENDED (a discontinued record); later ones are ACTIVE. Six months before the fetch.
ACTIVE_SINCE = "2026-06-01"

TAIL_WORDS = ["tailwater", "tailrace", "tail water", "below", "blw", "bl", "bel", "outflow", "outlet", "spillway", "downstream", "tw",
              "stilling basin"]
POOL_WORDS = ["lake", "lk", "reservoir", "res", "pool", "forebay", "headwater", "hw", "impoundment", "pond", "flowage", "dam"]
RIVER_WORDS = ["river", "r", "rv", "riv", "rvr", "rio", "creek", "c", "cr", "ck", "fork", "fk", "branch", "br", "run", "bayou", "slough",
               "canal", "brook", "trib", "tributary", "arroyo", "draw", "wash"]
INFLOW_WORDS = ["inlet", "inflow", "intake canal"]
LAKE_NOUNS = ["lake", "lk", "reservoir", "res", "rsvr", "pond"]


def subject(station: str) -> str:
    """The part of a station name before its locator ('X LAKE near TOWN' -> 'X LAKE'; 'Y CREEK AT Z' -> 'Y CREEK';
    'MADISON R AB HEBGEN LAKE' -> 'MADISON R'; '110 MILE C IN POMONA RES' -> '110 MILE C')."""
    s = re.split(r"(?i)\s+(?:at|near|nr|abv|above|ab|below|blw|bl|bel|in|@)\s+|,|\s@", station or "", maxsplit=1)[0]
    return s


def head_noun(subj: str) -> str | None:
    """What the station is: the last pool, river or inflow word of its subject. 'RED LAKE RIVER' -> river, 'LAKE CREEK' -> creek,
    'ISLAND CREEK RESERVOIR' -> reservoir. 'dam' is a place on a river or a lake, not what is measured, so it is skipped
    ('CHATTAHOOCHEE RIVER BUFORD DAM' -> river)."""
    vocab = set(POOL_WORDS + RIVER_WORDS + INFLOW_WORDS) - {"dam"}
    ws = words(subj)
    for i in range(len(ws) - 1, -1, -1):
        if i and f"{ws[i - 1]} {ws[i]}" in vocab:
            return f"{ws[i - 1]} {ws[i]}"
        if ws[i] in vocab:
            return ws[i]
    return None


def tail_cues(name: str, subj: str) -> list[str]:
    """Tailwater/downstream words of a station name. 'outlet' in the locator of a lake-named station ('MULLETT LAKE AT OUTLET') places
    the gauge at the lake's outlet, on the lake; 'X LAKE OUTLET near Y' (outlet in the subject) is the outlet stream."""
    hits = has_any(name, TAIL_WORDS)
    if "outlet" in hits and "outlet" not in has_any(subj, TAIL_WORDS) and head_noun(subj) in POOL_WORDS:
        hits = [h for h in hits if h != "outlet"]
    return hits


# Small-stream words: a gauge so named at the shoreline is a tributary inflow gauge, not the lake.
TRIBUTARY_WORDS = ["creek", "c", "cr", "ck", "brook", "branch", "br", "run", "trib", "tributary", "fork", "fk", "slough", "arroyo", "draw",
                   "wash"]
GENERIC_NAME_WORDS = {"lake", "lakes", "reservoir", "res", "the", "of", "and", "pond", "dam", "river", "lk", "l", "at", "near", "nr",
                      "upper", "lower", "north", "south", "east", "west", "new", "old", "big", "little", "creek", "fork"}
ABBREV = {"lk": "lake", "res": "reservoir", "rsvr": "reservoir", "mt": "mount", "st": "saint", "ft": "fort", "pt": "point"}

# NWIS agency codes of agencies that operate or regulate dams; a record under one of these codes is that agency's own data.
OPERATOR_AGENCY = {"USCE": "USACE", "TVA": "TVA", "USBR": "USBR", "IBWC": "IBWC"}
# Words that name an operator or a data-furnished note in a station or series description.
OPERATOR_WORDS = ["usace", "corps", "coe", "tva", "tennessee valley", "power", "duke", "apco", "georgia power", "reclamation", "bor",
                  "furnished", "provided by", "data from", "operator", "utility", "authority", "district", "energy", "electric"]
BOUND_FAMILY = {"cwms": "USACE", "a2w": "USACE", "tva": "TVA", "rise": "USBR", "usgs": "USGS", "nwps": "NWS", "hads": "NWS"}

UNCLEAR_USGS_REASON = (
    "USGS-agency record (agency_cd USGS). The NWIS site inventory and series catalog carry no data-source or cooperator field, so "
    "they cannot show whether USGS measures the lake with its own sensor or republishes the operator's reading. The station "
    "description that states this ('records furnished by ...', cooperator) was not read: waterdata.usgs.gov refused this "
    "client (HTTP 403), the Water Data API items path is disallowed by its robots.txt, and the annual water-data reports contain "
    "values, which this task may not download.")


# ------------------------------------------------------------------------------------------------------------------ helpers
def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def words(s: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9&]+", re.sub(r"['\u2019]", "", (s or "").lower())) if w]  # D'Arbonne = Darbonne


def has_any(s: str, vocab: list[str]) -> list[str]:
    ws = words(s)
    low = " " + " ".join(ws) + " "
    hit = []
    for v in vocab:
        if " " in v:
            if f" {v} " in low:
                hit.append(v)
        elif v in ws:
            hit.append(v)
    return hit


def name_tokens(lake_name: str) -> set[str]:
    out = set()
    for w in words(lake_name):
        w = ABBREV.get(w, w)
        if w not in GENERIC_NAME_WORDS and len(w) > 2:
            out.add(w)
    return out


def name_match(lake_name: str, station: str) -> list[str]:
    st = {ABBREV.get(w, w) for w in words(station)}
    return sorted(t for t in name_tokens(lake_name) if t in st)


def site_page(site_no: str) -> str:
    return f"https://waterdata.usgs.gov/monitoring-location/USGS-{site_no}/"


# ------------------------------------------------------------------------------------------------------------------ fetching
class Refused(Exception):
    pass


class Fetcher:
    """GET-only, one allowlisted endpoint (the NWIS site service), rate limited, never follows redirects, logs every request."""

    def __init__(self, transport=None, sleep=time.sleep, clock=time.monotonic, gap: float = MIN_SECONDS_BETWEEN_REQUESTS):
        self.transport = transport or self._urllib
        self.sleep, self.clock, self.gap = sleep, clock, gap
        self.last = None
        self.log: list[dict] = []

    @staticmethod
    def check(url: str):
        if not url.startswith(ALLOWED_PREFIX + "?"):
            raise Refused(f"only the NWIS site service may be queried: {url[:120]}")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if q.get("seriesCatalogOutput", ["false"])[0].lower() != "true" and "siteOutput" not in q:
            raise Refused("site-service query without seriesCatalogOutput or siteOutput")

    def _urllib(self, url: str) -> tuple[int, bytes]:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
        try:
            with opener.open(req, timeout=TIMEOUT_SECONDS) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return r.status, body
        except urllib.error.HTTPError as e:
            body = e.read()
            if e.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return e.code, body

    def get(self, url: str) -> tuple[int, bytes]:
        self.check(url)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if self.last is not None:
                wait = self.gap * attempt - (self.clock() - self.last)
                if wait > 0:
                    self.sleep(wait)
            self.last = self.clock()
            try:
                status, body = self.transport(url)
            except Exception as ex:  # timeout, reset: recorded, retried
                status, body = -1, str(ex).encode()
            self.log.append({"url": url, "attempt": attempt, "status": status, "bytes": len(body), "sha256": sha256_bytes(body),
                             "at": now_utc()})
            if 300 <= status < 400:
                raise Refused(f"redirect {status} (never followed)")
            if status == 200 or (status == 404 and EMPTY_BODY in body):
                return status, body
            if status not in (-1, 429, 500, 502, 503, 504):
                return status, body
        return status, body


ROBOTS_URL = "https://waterservices.usgs.gov/robots.txt"


def robots_allows(text: str, path: str, agent: str = USER_AGENT) -> bool:
    """RFC 9309 matching through the census tool's RobotsRules (#329): `*` and `$`, longest match wins, Allow wins a tie, product-token
    agent match, percent-encoding and a leading BOM handled, and the query string is part of the path judged."""
    return LGC.RobotsRules(text, agent).allows(path)


def robots_check(transport=None) -> dict:
    """Fetch robots.txt once. 2xx is parsed and judged against a real query URL; 401/403/429 disallow all; other 4xx allow all (RFC 9309
    2.3.1.3); 5xx or no answer disallow all. Refuses the run if the site-service query is disallowed."""
    f = Fetcher(transport=transport)
    status, body = (transport or f._urllib)(ROBOTS_URL)
    rec = {"url": ROBOTS_URL, "httpStatus": status, "sha256": sha256_bytes(body), "fetchedAt": now_utc()}
    if status == 200:
        ok = robots_allows(body.decode("utf-8", "replace"), state_url("AL"))
        rec.update(state="PARSED", allowsSiteService=ok, text=body.decode("utf-8", "replace")[:4000])
    elif status in (401, 403, 429):  # as the census tool (#329): an access refusal or rate limit is read as disallow-all
        rec.update(state=f"HTTP_{status}_DISALLOW_ALL", allowsSiteService=False)
    elif 400 <= status < 500:
        rec.update(state=f"HTTP_{status}_ALLOW_ALL", allowsSiteService=True)
    else:
        rec.update(state=f"HTTP_{status}_UNREACHABLE", allowsSiteService=False)  # RFC 9309 2.3.1.4: assume complete disallow
    return rec


def state_url(state: str) -> str:
    return SITE_SERVICE + "?" + urllib.parse.urlencode(
        {"format": "rdb", "stateCd": state, "parameterCd": ",".join(sorted(LEVEL_PARAMS)), "siteStatus": "all",
         "seriesCatalogOutput": "true"}, safe=",")


def cmd_fetch(a) -> int:
    raw = os.path.join(a.out, "raw")
    os.makedirs(raw, exist_ok=True)
    f = Fetcher()
    states = a.states or STATES
    index_path = os.path.join(a.out, "fetch-index.json")
    index = json.load(open(index_path)) if os.path.exists(index_path) else {"schema": SCHEMA + "-fetch", "states": {}}
    robots = robots_check()
    index.setdefault("robots", []).append(robots)
    json.dump(index, open(index_path, "w"), indent=1)
    print(f"robots.txt: {robots['state']} allowsSiteService={robots['allowsSiteService']}", flush=True)
    if not robots["allowsSiteService"]:
        raise SystemExit("REFUSED: waterservices.usgs.gov robots.txt does not allow /nwis/site/ (or could not be read)")
    for st in states:
        if index["states"].get(st, {}).get("status") in ("OK", "EMPTY"):
            continue  # write-once: a state already fetched is never fetched again
        url = state_url(st)
        status, body = f.get(url)
        rec = {"url": url, "httpStatus": status, "bytes": len(body), "sha256": sha256_bytes(body), "fetchedAt": now_utc()}
        if status == 200:
            path = os.path.join(raw, f"{st}.rdb")
            if os.path.exists(path):
                raise SystemExit(f"REFUSED: {path} exists (write-once)")
            open(path, "wb").write(body)
            rec.update(status="OK", file=f"raw/{st}.rdb")
        elif status == 404 and EMPTY_BODY in body:
            rec.update(status="EMPTY")
        else:
            rec.update(status="FAILED", error=body[:300].decode("utf-8", "replace"))
        index["states"][st] = rec
        print(f"{st}: {rec['status']} HTTP {status} {len(body)} bytes", flush=True)
        json.dump(index, open(index_path, "w"), indent=1)
    with open(os.path.join(a.out, "requests.jsonl"), "a", encoding="utf-8") as fh:
        for r in f.log:
            fh.write(json.dumps(r) + "\n")
    failed = [s for s, r in index["states"].items() if r["status"] == "FAILED"]
    print(f"states OK/EMPTY {len(index['states']) - len(failed)}, FAILED {failed}")
    return 3 if failed else 0


# ------------------------------------------------------------------------------------------------------------------ parsing
def parse_catalog(text: str) -> dict[str, dict]:
    """Series-catalog RDB -> {site_no: site} with the level-parameter series of each site (no values: dates and counts only)."""
    sites: dict[str, dict] = {}
    for r in LGC.parse_rdb(text):
        p = r.get("parm_cd")
        if p not in LEVEL_PARAMS:
            continue
        s = sites.setdefault(r["site_no"], {
            "site": r["site_no"], "agency": (r.get("agency_cd") or "").strip(), "name": r.get("station_nm", "").strip(),
            "siteType": (r.get("site_tp_cd") or "").strip(), "lat": LGC._f(r.get("dec_lat_va")), "lon": LGC._f(r.get("dec_long_va")),
            "coordAccuracy": (r.get("coord_acy_cd") or "").strip() or None,
            "altFt": LGC._f(r.get("alt_va")), "altAccuracyFt": LGC._f(r.get("alt_acy_va")),
            "altDatum": (r.get("alt_datum_cd") or "").strip() or None, "huc": (r.get("huc_cd") or "").strip() or None,
            "series": []})
        s["series"].append({"param": p, "dataType": r.get("data_type_cd"), "stat": (r.get("stat_cd") or "").strip() or None,
                            "begin": (r.get("begin_date") or "").strip() or None, "end": (r.get("end_date") or "").strip() or None,
                            "locWebDs": (r.get("loc_web_ds") or "").strip() or None})
    return sites


def datum_text(site: dict, param: str) -> str:
    _, kind, fixed = LEVEL_PARAMS[param]
    if fixed:
        return f"{fixed} (parameter definition)"
    alt, ad, acy = site.get("altFt"), site.get("altDatum"), site.get("altAccuracyFt")
    if alt is None or not ad:
        return "local gage datum; datum elevation not published in NWIS"
    acy_s = f", +/-{acy:g} ft" if acy is not None else ""
    if abs(alt) < 0.5:
        return f"gage datum {alt:g} ft above {ad}{acy_s} (reads as {ad})"
    return f"local gage datum = {alt:g} ft above {ad}{acy_s}"


def series_summary(site: dict) -> tuple[str, str | None, str | None]:
    by: dict[tuple, list] = {}
    for s in site["series"]:
        by.setdefault((s["param"], s["dataType"]), []).append(s)
    parts, begins, ends = [], [], []
    for (p, t), rows in sorted(by.items()):
        b = min((r["begin"] for r in rows if r["begin"]), default=None)
        e = max((r["end"] for r in rows if r["end"]), default=None)
        if b:
            begins.append(b)
        if e:
            ends.append(e)
        parts.append(f"{p}:{t} {b or '?'}..{e or '?'}")
    return "; ".join(parts), min(begins) if begins else None, max(ends) if ends else None


# ------------------------------------------------------------------------------------------------------------------ geometry
def load_outlines(lakes: list[dict], cache_dir: str, hashes: dict) -> dict:
    """Outline per lake from the census response cache, verified against the sha256 that run recorded. Never fetches."""
    report = {"verified": 0, "missing": [], "mismatch": [], "pointOnly": 0}
    for lake in lakes:
        want = hashes.get(lake["lakeId"])
        if not want:
            report["pointOnly"] += 1
            continue
        url = f"{REGISTRY_BASE}/lakes/{LGC.lake_key(lake['lakeId'])}/geometry.v1.analysis.geojson.gz"
        path = os.path.join(cache_dir, sha256_bytes((url + "|").encode()))
        if not os.path.exists(path):
            report["missing"].append(lake["lakeId"])
            continue
        body = open(path, "rb").read()
        if sha256_bytes(body) != want:
            report["mismatch"].append(lake["lakeId"])
            continue
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        lake["_polys"] = LGC.polygons_of(json.loads(body))
        lake["_bbox"] = LGC.bbox_of(lake["_polys"])
        report["verified"] += 1
    return report


def near_box(lake: dict, lat: float, lon: float, margin_m: float = NEARBY_M) -> bool:
    if lake.get("_bbox"):
        w, s, e, n = LGC.expand_bbox(lake["_bbox"], margin_m)
    else:
        w, s, e, n = LGC.expand_bbox([lake["lon"], lake["lat"], lake["lon"], lake["lat"]], POINT_ONLY_M)
    return w <= lon <= e and s <= lat <= n


# ------------------------------------------------------------------------------------------------------------------ classification
def relation(lake: dict, site: dict, pos: dict) -> tuple[str, str, list[str]]:
    """(relation, identity strength, evidence). relation: ON_LAKE, ON_LAKE_REVIEW, NOT_ON_LAKE, or None (too far)."""
    name = site["name"]
    subj = subject(name)  # pool/river cues come from what the station is ON, not the town it is near
    tail, pool, river = tail_cues(name, subj), has_any(subj, POOL_WORDS), has_any(subj, RIVER_WORDS)
    # River or creek words that are not part of the lake's own name ('UNNAMED TRIB ... LAKE OAHE', 'TROUT C A SOUTH LAKE TAHOE'):
    # such a station is a stream that mentions the lake, so the name cannot identify it off the outline. Lake-type sites are exempt:
    # NWIS typed them as the lake ('ALABAMA RIVER AT MILLERS FERRY DAM', 'RICHELIEU R (LAKE CHAMPLAIN)').
    stream_words = [w for w in river if w not in words(lake["name"])] if site["siteType"] != "LK" else []
    inflow = has_any(subj, INFLOW_WORDS)
    head = head_noun(subj)
    pool_head = head in POOL_WORDS
    if not pool_head:
        pool = []  # 'RED LAKE RIVER', 'GREEN LAKE INLET': the lake word names the river or inlet, not the gauge's water body
    nm = name_match(lake["name"], name)
    # A stream-type site is a stream gauge unless what it names is a pool ('X RESERVOIR AT DAM'); an inflow word always wins.
    stream = (site["siteType"].startswith("ST") and not pool_head) or (bool(inflow) and site["siteType"] != "LK")
    nm_subject = name_match(lake["name"], subj)
    # A reservoir named for a stream ('ISLAND CREEK RESERVOIR') is that stream's own impoundment unless the lake's name has the
    # stream word too: a shared word such as 'island' (Kerr Reservoir (Buggs Island)) is not identity.
    sw = words(subj)
    hi = max((i for i, w in enumerate(sw) if w == head), default=-1) if head and " " not in head else -1
    creek_reservoir = (pool_head and hi > 0 and sw[hi - 1] in TRIBUTARY_WORDS
                       and not has_any(lake["name"], TRIBUTARY_WORDS))
    # A re-regulation (afterbay) lake is its own pool below the main dam ('CARTERS RE-REGULATION LAKE' is not Carters Lake).
    rereg = bool(has_any(subj, REREG_WORDS)) and not has_any(lake["name"], REREG_WORDS)
    names_other_lake = bool(has_any(subj, LAKE_NOUNS)) and bool(name_tokens(lake["name"])) and (not nm or creek_reservoir or rereg)
    # NWIS names the water body measured in brackets: 'KEUKA INLET (KEUKA LAKE)' reads Keuka Lake.
    bracket_names_lake = any(has_any(b, LAKE_NOUNS) and name_match(lake["name"], b) for b in re.findall(r"\(([^)]*)\)", name))
    # A lake-type site named as an inlet or inflow ('GGB right inflow') may read the lake's inlet arm or the stream.
    lake_inflow = bool(inflow) and site["siteType"] == "LK" and not bracket_names_lake
    kinds = {LEVEL_PARAMS[s["param"]][1] for s in site["series"]}
    ev = []
    if nm:
        ev.append(f"station name contains lake-name word(s) {nm}")
    if site["siteType"] == "LK":
        ev.append("NWIS site type LK (lake/reservoir)")
    if "ELEVATION" in kinds:
        ev.append("reservoir/water-surface elevation series")
    if pool:
        ev.append(f"pool/dam cue {pool}")
    if tail:
        ev.append(f"tailwater/downstream cue {tail}")
    if pos["basis"] == "OUTLINE":
        d = pos["distanceToOutlineM"]
        where = "inside the lake outline" if pos["inside"] else f"{d} m outside the lake outline"
        ev.insert(0, where)
        if pos["inside"]:
            if tail:
                return "ON_LAKE_REVIEW", "MODERATE", ev + [
                    "inside this outline but named as a tailwater/downstream gauge: likely the tailwater of an upstream dam, which "
                    "reads this lake's upper (riverine) end, not the pool at its dam"]
            if stream:
                return "ON_LAKE_REVIEW", "MODERATE", ev + [
                    "stream-type site inside the outline named for a river, creek or inlet: check that it measures the impounded "
                    "water, not a tributary or the river above or below the lake"]
            if names_other_lake:
                return "ON_LAKE_REVIEW", "MODERATE", ev + [OTHER_LAKE_NOTE]
            if lake_inflow:
                return "ON_LAKE_REVIEW", "MODERATE", ev + [LAKE_INFLOW_NOTE]
            return "ON_LAKE", "STRONG" if (nm or site["siteType"] == "LK" or pool) else "MODERATE", ev
        if d <= ON_SHORE_M:
            if tail:
                return "NOT_ON_LAKE", "WEAK", ev + ["at the dam but named as tailwater/downstream: not the lake"]
            if stream:
                if inflow or (has_any(subj, TRIBUTARY_WORDS) and not has_any(subj, ["river", "rv", "riv", "rvr", "canal"])):
                    return "NOT_ON_LAKE", "WEAK", ev + ["tributary stream gauge at the shoreline: inflow, not the lake"]
                return "ON_LAKE_REVIEW", "WEAK", ev + [
                    "river/canal gauge at the edge of the outline: it may read the impounded river (the lake) or an inflow or "
                    "outlet channel (not the lake); check"]
            if names_other_lake:
                return "ON_LAKE_REVIEW", "WEAK", ev + [OTHER_LAKE_NOTE]
            if lake_inflow:
                return "ON_LAKE_REVIEW", "WEAK", ev + [LAKE_INFLOW_NOTE]
            return "ON_LAKE", "STRONG" if (nm or site["siteType"] == "LK") else "MODERATE", ev + [
                "on the shoreline/dam (within 300 m of the water polygon)"]
        named = d <= NAME_MATCH_M and nm or d <= NAME_MATCH_FAR_M and nm_subject and site["siteType"] == "LK"
        if (named and (pool or site["siteType"] == "LK") and not tail and not stream and not names_other_lake
                and not stream_words):
            return "ON_LAKE_REVIEW", "MODERATE" if d <= NAME_MATCH_M else "WEAK", ev + [
                "outside the 300 m shoreline band but the station name and type identify this lake: check the published coordinates"
                + (f" (coordinate accuracy code {site['coordAccuracy']})" if site.get("coordAccuracy") else "")]
        if d <= NEARBY_M:
            return "NOT_ON_LAKE", "WEAK", ev
        return None, None, ev
    d = pos["distanceToPointM"]
    ev.insert(0, f"{d} m from the directory point (no Registry outline for this lake)")
    if (d <= POINT_ONLY_M and nm and (pool or site["siteType"] == "LK") and not tail and not stream and not names_other_lake
            and not stream_words):
        return "ON_LAKE_REVIEW", "WEAK", ev + ["point-only lake: identity rests on the name and distance; confirm by hand"]
    if d <= POINT_ONLY_M:
        return "NOT_ON_LAKE", "WEAK", ev
    return None, None, ev


REREG_WORDS = ["re regulation", "reregulation", "rereg", "regulating", "afterbay"]
LAKE_INFLOW_NOTE = ("lake-type site named as an inlet or inflow: it may read the lake's inlet arm or the inflowing stream; check")
OTHER_LAKE_NOTE = ("the station names a lake or reservoir that is not this one (no distinctive name word in common, or a reservoir "
                   "named for a creek this lake's name lacks): possibly a neighbouring lake")


def binding_relation(lake: dict, site: dict, rules: dict) -> tuple[str, str]:
    bound = lake.get("bound") or []
    if not bound:
        return "NO_BINDING", ""
    desc = "; ".join(f"{b['provider']}:{b.get('station')}:{b.get('series')}({b['role']})" for b in bound)
    same = [b["role"] for b in bound if b["provider"] == "usgs" and b.get("station") == site["site"]]
    if same:
        return "SAME_SITE_AS_BINDING:" + "/".join(sorted(set(same))), desc
    copies = [b for b in bound if b["provider"] in ("cwms", "a2w") and b.get("series")
              and LGC.cwms_origin(rules, LGC.cwms_parts(b["series"])["version"]) == "USGS_COPY"]
    if copies:
        return "BINDING_IS_LABELLED_USGS_COPY", desc
    return "DIFFERENT_SOURCE", desc


def labelled_copy(lake: dict, rules: dict) -> bool:
    """True when a CWMS/A2W series the app reads for this lake has a version labelled as a USGS copy."""
    return any(b["provider"] in ("cwms", "a2w") and b.get("series")
               and LGC.cwms_origin(rules, LGC.cwms_parts(b["series"])["version"]) == "USGS_COPY" for b in lake.get("bound") or [])


def copy_original_candidate(site: dict) -> bool:
    """A site that could be the USGS gauge an operator's copy is taken from: a USGS lake-type or elevation gauge with a continuous
    (daily or sub-daily) record. A river gauge at the dam or a field-visit/sample site cannot be."""
    kinds = {LEVEL_PARAMS[s["param"]][1] for s in site["series"]}
    gauge = any(s["dataType"] in GAUGE_TYPES for s in site["series"])
    return site["agency"] == "USGS" and gauge and (site["siteType"] == "LK" or "ELEVATION" in kinds)


def independence(lake: dict, site: dict, rules: dict, copy_lakes: list[str] | None = None) -> tuple[str, str, str]:
    """(verdict, reason, source) under the owner's definition: 'not independent' when USGS only republishes the operator's own
    reading or the site is operated from the operator's sensor. Decided per site: `copy_lakes` are the lakes, among all those this
    site is ON_LAKE for, whose operator-side series is labelled a USGS copy, so a site gets one answer whichever lake row it is on.
    The metadata here never shows independence, so this never returns 'independent'; a copy label is reported as an inference."""
    src = "NWIS site service series catalog (agency_cd, station_nm, loc_web_ds)"
    bound = lake.get("bound") or []
    fams = sorted({BOUND_FAMILY.get(b["provider"], b["provider"].upper()) for b in bound})
    texts = [site["name"]] + [s["locWebDs"] for s in site["series"] if s.get("locWebDs")]
    op_words = sorted({w for t in texts for w in has_any(t, OPERATOR_WORDS)})
    ag = site["agency"]
    if ag != "USGS":
        op = OPERATOR_AGENCY.get(ag)
        if op and op in fams:
            return ("not independent", f"NWIS record under agency_cd {ag}: this is {op}'s own data republished in NWIS, and the app "
                    f"already reads {op} for this lake ({', '.join(fams)}).", src + "; app bindings")
        if op:
            return ("not independent", f"NWIS record under agency_cd {ag}: {op}'s own record republished in NWIS. {op} operates or "
                    f"regulates dams; whether it operates this lake is not shown here (app reads: {', '.join(fams) or 'none'}).", src)
        return ("unclear", f"NWIS record under agency_cd {ag} (not USGS): another agency's record republished in NWIS; whether that "
                f"agency is the lake operator is not shown in the metadata.", src)
    if op_words:
        quoted = " | ".join(t for t in texts if has_any(t, OPERATOR_WORDS))
        return ("unclear", f"USGS-agency record, but its name/series description names an operator or data source "
                f"({', '.join(op_words)}): \"{quoted[:160]}\". Read the station remarks before using it as independent.", src)
    if copy_lakes and copy_original_candidate(site):
        return ("unclear", f"INFERENCE, not evidence: the operator-side CWMS series the app reads for {', '.join(copy_lakes)} has a "
                "version labelled USGS, which suggests the operator republishes a USGS gauge on that lake, and this is a USGS-agency "
                "lake/elevation gauge on it, so it may be that original. The label does not say which site is copied, and the copy is "
                "not independent of its original. " + UNCLEAR_USGS_REASON, src + "; app bindings (CWMS version label, inference)")
    return ("unclear", UNCLEAR_USGS_REASON, src)


# ------------------------------------------------------------------------------------------------------------------ build
CSV_COLUMNS = [
    "lake_id", "lake_name", "lake_state", "lake_geometry", "relation", "usgs_site_no", "station_name", "agency_cd", "site_type",
    "lat", "lon", "coord_accuracy_cd", "series_id", "param_cd", "param_name", "value_kind", "cadence", "record_grade", "data_types",
    "period_begin", "period_end", "datum", "datum_source", "site_level_params", "site_period_begin", "site_period_end",
    "identity_check", "identity_strength", "also_on_lakes", "operator_independence", "independence_reason", "independence_source",
    "app_binding_relation", "app_bindings", "robots_status", "nwis_state_query_sha256", "site_page", "searched", "series_status",
]
SUB_DAILY_TYPES = {"uv", "iv", "id"}
GAUGE_TYPES = SUB_DAILY_TYPES | {"dv"}
# Surface-water NWIS site types. Wells, springs, facilities (taps, outfalls), atmospheric and land sites are not lake gauges.
SURFACE_WATER_TYPES = {"LK", "ST", "ST-CA", "ST-DCH", "ST-TS", "ES", "WE", "OC", "OC-CO"}


def series_rows(site: dict) -> list[dict]:
    """One entry per level parameter of a site: its data types (uv/iv = sub-daily, dv = daily), extents, datum and source."""
    by: dict[str, list] = {}
    for s in site["series"]:
        by.setdefault(s["param"], []).append(s)
    out = []
    for p, rows in sorted(by.items()):
        types = sorted({r["dataType"] for r in rows if r["dataType"]})
        sub = [r for r in rows if r["dataType"] in SUB_DAILY_TYPES]
        # OTHER: only field visits (sv), water-quality samples (qw), peaks (pk) or report rows: readings logged at a visit or a
        # sample, not a continuous lake-level record.
        cadence = "SUB_DAILY" if sub else ("DAILY" if "dv" in types else "OTHER")
        name, kind, fixed = LEVEL_PARAMS[p]
        if fixed:
            dsrc = "USGS parameter-code definition"
        elif site.get("altFt") is not None and site.get("altDatum"):
            dsrc = "NWIS site inventory (alt_va, alt_datum_cd, alt_acy_va)"
        else:
            dsrc = "not published (no gage-datum elevation in NWIS)"
        out.append({"param": p, "name": name, "kind": kind, "cadence": cadence,
                    "types": "|".join(f"{t} {min((r['begin'] for r in rows if r['dataType'] == t and r['begin']), default='?')}.."
                                      f"{max((r['end'] for r in rows if r['dataType'] == t and r['end']), default='?')}" for t in types),
                    "begin": min((r["begin"] for r in rows if r["begin"]), default=None),
                    "end": max((r["end"] for r in rows if r["end"]), default=None),
                    "datum": datum_text(site, p), "datumSource": dsrc})
    return out


def build(lakes: list[dict], sites: dict[str, dict], site_state_sha: dict[str, str], rules: dict, states_searched: list[str],
          robots_status: str = ""):
    """Rows for the table, one per (lake, site, level parameter). Every lake gets either its on-lake rows or one NONE_FOUND row;
    NOT_ON_LAKE context rows follow."""
    matches: dict[str, list] = {l["lakeId"]: [] for l in lakes}
    on_lakes_of_site: dict[str, list] = {}
    nearest: dict[str, tuple] = {}
    for s in sites.values():
        if s["lat"] is None or s["lon"] is None or s["siteType"] not in SURFACE_WATER_TYPES:
            continue
        for lake in lakes:
            if not near_box(lake, s["lat"], s["lon"]) and not (
                    s["siteType"] == "LK" and lake.get("_bbox") and near_box(lake, s["lat"], s["lon"], NAME_MATCH_FAR_M)
                    and name_match(lake["name"], subject(s["name"]))):
                continue
            pos = LGC.position(lake, s["lat"], s["lon"])
            d = pos["distanceToOutlineM"] if pos["basis"] == "OUTLINE" else pos["distanceToPointM"]
            if lake["lakeId"] not in nearest or d < nearest[lake["lakeId"]][0]:
                nearest[lake["lakeId"]] = (d, s["site"])
            rel, strength, ev = relation(lake, s, pos)
            if rel is None:
                continue
            matches[lake["lakeId"]].append([rel, strength, ev, s, pos])
            if rel.startswith("ON_LAKE"):
                on_lakes_of_site.setdefault(s["site"], []).append(lake["lakeId"])
    # One site on several lakes (chained reservoirs: a dam gauge sits on both the upper and the lower lake's outline). The lakes
    # that the station name and position point to keep their relation; the others drop to ON_LAKE_REVIEW with the reason. Equal
    # ranks (the same lake listed twice in the directory, e.g. under two states) all keep theirs.
    by_id = {l["lakeId"]: l for l in lakes}
    for site_no, lids in on_lakes_of_site.items():
        if len(lids) < 2:
            continue
        ranked = {}
        for lid in lids:
            m = next(m for m in matches[lid] if m[3]["site"] == site_no)
            ranked[lid] = (bool(name_match(by_id[lid]["name"], m[3]["name"])), bool(m[4].get("inside")))
        best = max(ranked.values())
        winners = [l for l, r in ranked.items() if r == best]
        for lid, r in ranked.items():
            if r < best:
                m = next(m for m in matches[lid] if m[3]["site"] == site_no)
                if m[0] == "ON_LAKE":
                    m[0], m[1] = "ON_LAKE_REVIEW", "WEAK"
                m[2] = m[2] + [f"also on {', '.join(winners)}, which the station name and/or position match better: probably that "
                               f"lake's gauge (e.g. at the dam between them)"]
    n_states = len([x for x in states_searched if x != "DC"])
    scope = (f"NWIS site service, siteStatus=all, seriesCatalogOutput=true, parameters {','.join(sorted(LEVEL_PARAMS))}, "
             f"{n_states} states{' + DC' if 'DC' in states_searched else ''} queried; any site inside the Registry outline or within "
             f"{NEARBY_M} m of it, lake-type sites named for the lake within {NAME_MATCH_FAR_M} m")
    # Per site: the lakes it is ON_LAKE for whose operator-side series is labelled a USGS copy (see independence()).
    copy_lakes_of_site = {site_no: sorted(lid for lid in lids if labelled_copy(by_id[lid], rules)
                                          and any(m[3]["site"] == site_no and m[0] == "ON_LAKE" for m in matches[lid]))
                          for site_no, lids in on_lakes_of_site.items()}
    rows = []
    order = {"ON_LAKE": 0, "ON_LAKE_REVIEW": 1, "NOT_ON_LAKE": 2}
    for lake in lakes:
        lid = lake["lakeId"]
        geom = "OUTLINE" if lake.get("_polys") else "POINT_ONLY"
        base = {"lake_id": lid, "lake_name": lake["name"], "lake_state": lake["state"], "lake_geometry": geom}
        ms = sorted(matches[lid], key=lambda m: (order[m[0]], m[4].get("distanceToOutlineM") or m[4]["distanceToPointM"], m[3]["site"]))
        if not any(m[0].startswith("ON_LAKE") for m in ms):
            nd = nearest.get(lid)
            near_txt = (f"nearest level site {nd[1]} at {nd[0]} m" if nd else
                        f"no level site within {NEARBY_M if geom == 'OUTLINE' else POINT_ONLY_M} m")
            if geom == "POINT_ONLY":
                near_txt = (f"POINT-ONLY SEARCH: no Registry outline, so only {POINT_ONLY_M} m around one directory point was "
                            f"searched; a gauge elsewhere on a large lake would be missed; {near_txt}")
            rows.append(dict(base, relation="NONE_FOUND", searched=f"{scope}; {near_txt}",
                             app_binding_relation=binding_relation(lake, {"site": None}, rules)[0],
                             app_bindings=binding_relation(lake, {"site": None}, rules)[1]))
        for rel, strength, ev, s, pos in ms:
            _, sb, se = series_summary(s)
            params = sorted({x["param"] for x in s["series"]})
            if rel == "NOT_ON_LAKE":
                verdict, reason, source = "not assessed (not on lake)", "context row: not a reading of this lake", ""
            else:
                verdict, reason, source = independence(lake, s, rules, copy_lakes_of_site.get(s["site"]))
            brel, bdesc = binding_relation(lake, s, rules)
            others = [x for x in on_lakes_of_site.get(s["site"], []) if x != lid]
            for sr in series_rows(s):
                rows.append(dict(
                    base, relation=rel, usgs_site_no=s["site"], station_name=s["name"], agency_cd=s["agency"],
                    site_type=s["siteType"], lat=s["lat"], lon=s["lon"], coord_accuracy_cd=s["coordAccuracy"] or "",
                    series_id=f"USGS-{s['site']}:{sr['param']}", param_cd=sr["param"], param_name=sr["name"], value_kind=sr["kind"],
                    cadence=sr["cadence"], record_grade="GAUGE" if sr["cadence"] != "OTHER" else "FIELD_OR_SAMPLE_ONLY",
                    data_types=sr["types"], period_begin=sr["begin"] or "", period_end=sr["end"] or "",
                    datum=sr["datum"], datum_source=sr["datumSource"], site_level_params="|".join(params),
                    site_period_begin=sb or "", site_period_end=se or "", identity_check="; ".join(ev), identity_strength=strength,
                    also_on_lakes="|".join(others), operator_independence=verdict, independence_reason=reason,
                    independence_source=source, app_binding_relation=brel, app_bindings=bdesc, robots_status=robots_status,
                    nwis_state_query_sha256=site_state_sha.get(s["site"], ""), site_page=site_page(s["site"]), searched="",
                    series_status="ACTIVE" if (sr["end"] or "") >= ACTIVE_SINCE else "ENDED"))
    return rows


def bound_site_check(lakes: list[dict], rows: list[dict], sites: dict[str, dict]) -> list[dict]:
    """Every USGS site the app binds to a lake whose row for that lake is not ON_LAKE: the table's own control check."""
    rel = {}
    for r in rows:
        if r.get("usgs_site_no"):
            k = (r["lake_id"], r["usgs_site_no"])
            rank = {"ON_LAKE": 0, "ON_LAKE_REVIEW": 1, "NOT_ON_LAKE": 2}[r["relation"]]
            if k not in rel or rank < rel[k][0]:
                rel[k] = (rank, r["relation"], r["identity_check"])
    out = []
    for lake in lakes:
        seen = set()
        for b in lake.get("bound") or []:
            st = (b.get("station") or "").split(":")[0]
            if b["provider"] != "usgs" or not st or st in seen:
                continue
            seen.add(st)
            roles = "/".join(sorted({x["role"] for x in lake["bound"] if x["provider"] == "usgs"
                                     and (x.get("station") or "").split(":")[0] == st}))
            got = rel.get((lake["lakeId"], st))
            if got and got[1] == "ON_LAKE":
                continue
            out.append({"lake_id": lake["lakeId"], "usgs_site_no": st, "roles": roles,
                        "relation": got[1] if got else ("NOT_MATCHED" if st in sites else "NOT_IN_CATALOG"),
                        "why": got[2] if got else ("the site is in the catalog but was not within the search distance of this lake"
                                                   if st in sites else "no level-parameter series for this site in the NWIS catalog")})
    return out


def write_csv(rows: list[dict], path: str) -> tuple[str, str]:
    """Writes the CSV gzip-compressed (no name, mtime 0, OS byte 255), so the file is reproducible on any platform and under the
    repo's 1 MB limit. Returns (sha256 of the uncompressed CSV, sha256 of the .gz file)."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k, "")) for k in CSV_COLUMNS})
    data = buf.getvalue().encode("utf-8")
    # GzipFile writes no file name, the given mtime and OS byte 255 on every platform, so the .gz bytes do not depend on the
    # machine (gzip.compress with mtime=0 copies zlib's OS byte, which differs between macOS and Linux).
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, compresslevel=9, mtime=0) as g:
        g.write(data)
    gz = out.getvalue()
    open(path, "wb").write(gz if str(path).endswith(".gz") else data)
    return sha256_bytes(data), sha256_bytes(gz)


def md_cell(v) -> str:
    return ("" if v is None else str(v)).replace("|", "\\|").replace("\n", " ")


def lake_summary(rows: list[dict]) -> list[dict]:
    """One line per lake: its ON_LAKE gauges (site:parameter kind cadence status) and how many review sites it has."""
    by: dict[str, dict] = {}
    for r in rows:
        e = by.setdefault(r["lake_id"], {"lake_id": r["lake_id"], "geometry": r["lake_geometry"], "gauges": [], "review": set(),
                                         "other": [], "none": r["relation"] == "NONE_FOUND"})
        if r["relation"] == "ON_LAKE" and r.get("record_grade") == "GAUGE":
            e["gauges"].append(f"{r['usgs_site_no']}:{r['param_cd']} {r['value_kind'][:4]} {r['cadence']} {r['series_status']}")
        elif r["relation"] == "ON_LAKE":
            e["other"].append(r["usgs_site_no"])
        elif r["relation"] == "ON_LAKE_REVIEW":
            e["review"].add(r["usgs_site_no"])
    out = []
    for e in by.values():
        out.append({"lake_id": e["lake_id"], "geometry": e["geometry"],
                    "on_lake_gauges": "; ".join(e["gauges"]) or ("NONE_FOUND" if e["none"] else "-"),
                    "field_or_sample_only_sites": len(set(e["other"])), "review_sites": len(e["review"])})
    return out


def write_md(rows: list[dict], path: str, header: str, bound_check: list[dict]):
    """Header, summary, the bound-site check and one line per lake. The full table is the CSV (too large for Markdown under the
    repo's 1 MB limit)."""
    out = [header, f"\n## Control check: USGS sites the app binds that are not ON_LAKE for that lake: {len(bound_check)}\n"]
    cols = ["lake_id", "usgs_site_no", "roles", "relation", "why"]
    out += ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(md_cell(b[c]) for c in cols) + " |" for b in bound_check]
    ls = lake_summary(rows)
    cols = ["lake_id", "geometry", "on_lake_gauges", "field_or_sample_only_sites", "review_sites"]
    out += [f"\n## Per lake: ON_LAKE gauges (site:parameter kind cadence status), {len(ls)} lakes\n",
            "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(md_cell(r[c]) for c in cols) + " |" for r in ls]
    open(path, "w", encoding="utf-8").write("\n".join(out) + "\n")


def cmd_build(a) -> int:
    index = json.load(open(os.path.join(a.out, "fetch-index.json")))
    failed = [s for s, r in index["states"].items() if r["status"] not in ("OK", "EMPTY")]
    missing = [s for s in STATES if s not in index["states"]]
    if failed or missing:
        raise SystemExit(f"REFUSED: states not fetched: failed {failed}, missing {missing}")
    sites: dict[str, dict] = {}
    site_sha: dict[str, str] = {}
    for st, rec in sorted(index["states"].items()):
        if rec["status"] != "OK":
            continue
        body = open(os.path.join(a.out, rec["file"]), "rb").read()
        if sha256_bytes(body) != rec["sha256"]:
            raise SystemExit(f"REFUSED: raw/{st}.rdb does not match its recorded sha256")
        for k, v in parse_catalog(body.decode("utf-8", "replace")).items():
            if k in sites:  # a site in two state listings: keep one, merge series
                have = {(x["param"], x["dataType"], x["stat"]) for x in sites[k]["series"]}
                sites[k]["series"] += [x for x in v["series"] if (x["param"], x["dataType"], x["stat"]) not in have]
            else:
                sites[k] = v
                site_sha[k] = rec["sha256"]
    rules, _ = LGC.load_rules()
    t = LGC.load_targets()
    lakes = t["lakes"]
    census = json.load(open(a.geometry_hashes))
    geo = load_outlines(lakes, a.geometry_cache, census["geometry"]["outlines"])
    rb = (index.get("robots") or [{}])[-1]
    robots_status = (f"waterservices.usgs.gov robots.txt {rb.get('state')} at {rb.get('fetchedAt')}: /nwis/site/ "
                     f"{'allowed' if rb.get('allowsSiteService') else 'NOT allowed'}")
    rows = build(lakes, sites, site_sha, rules, STATES, robots_status)
    csv_sha, gz_sha = write_csv(rows, a.csv)
    bcheck = bound_site_check(lakes, rows, sites)
    counts, pairs = {}, {}
    for r in rows:
        counts[r["relation"]] = counts.get(r["relation"], 0) + 1
        if r.get("usgs_site_no"):
            pairs.setdefault(r["relation"], set()).add((r["lake_id"], r["usgs_site_no"]))
    on = [r for r in rows if r["relation"].startswith("ON_LAKE")]
    lakes_with = sorted({r["lake_id"] for r in on})
    lakes_strict = sorted({r["lake_id"] for r in on if r["relation"] == "ON_LAKE"})
    indep = {}
    for k in {(r["lake_id"], r["usgs_site_no"], r["operator_independence"]) for r in on}:
        indep[k[2]] = indep.get(k[2], 0) + 1
    lakes_indep = sorted({r["lake_id"] for r in on if r["operator_independence"] == "independent"})
    lakes_elev = sorted({r["lake_id"] for r in on if r["value_kind"] == "ELEVATION"})
    gauge = [r for r in on if r["record_grade"] == "GAUGE"]
    gauge_strict = [r for r in gauge if r["relation"] == "ON_LAKE"]
    skipped_types = {}
    for s in sites.values():
        if s["siteType"] not in SURFACE_WATER_TYPES:
            skipped_types[s["siteType"] or "?"] = skipped_types.get(s["siteType"] or "?", 0) + 1
    gauge_summary = {
        "lakesWithOnLakeGauge": len({r["lake_id"] for r in gauge}),
        "lakesWithOnLakeGaugeStrict": len({r["lake_id"] for r in gauge_strict}),
        "lakesWithOnLakeElevationGaugeStrict": len({r["lake_id"] for r in gauge_strict if r["value_kind"] == "ELEVATION"}),
        "lakesWithOnLakeSubDailyGaugeStrict": len({r["lake_id"] for r in gauge_strict if r["cadence"] == "SUB_DAILY"}),
        "lakesWithOnLakeGaugeStrictByIndependence": {v: len({r["lake_id"] for r in gauge_strict if r["operator_independence"] == v})
                                                     for v in ("independent", "not independent", "unclear")},
        "lakesWithOnlyFieldOrSampleRecords": len({r["lake_id"] for r in on} - {r["lake_id"] for r in gauge}),
        "lakesWithOnLakeGaugeActive": len({r["lake_id"] for r in gauge if r["series_status"] == "ACTIVE"}),
        "lakesWithOnLakeGaugeStrictActive": len({r["lake_id"] for r in gauge_strict if r["series_status"] == "ACTIVE"}),
        "activeMeans": f"a level series whose catalog end date is {ACTIVE_SINCE} or later",
        "sitesSkippedNotSurfaceWater": skipped_types,
    }
    summary = {
        "schema": SCHEMA, "labels": LABELS, "generatedAt": now_utc(), "csvSha256": csv_sha, "csvGzSha256": gz_sha,
        "csvRows": len(rows),
        "lakes": len(lakes), "lakesWithOnLakeSite": len(lakes_with), "lakesWithOnLakeSiteStrict": len(lakes_strict),
        "lakesWithOnLakeElevationSeries": len(lakes_elev), "lakesNoneFound": counts.get("NONE_FOUND", 0),
        "lakesNoneFoundPointOnlySearch": len({r["lake_id"] for r in rows if r["relation"] == "NONE_FOUND"
                                             and r["lake_geometry"] == "POINT_ONLY"}), **gauge_summary,
        "seriesRowsByRelation": counts, "lakeSitePairsByRelation": {k: len(v) for k, v in pairs.items()},
        "onLakeLakeSitePairsByIndependence": indep, "lakesWithAnIndependentOnLakeSite": len(lakes_indep), "robots": robots_status,
        "onLakeSitesWithCopyLabelInference": len({r["usgs_site_no"] for r in on if r["independence_reason"].startswith("INFERENCE")}),
        "boundUsgsSitesNotOnLake": len(bcheck),
        "lakesWithAnIndependentOnLakeSiteIds": lakes_indep,
        "sitesInCatalog": len(sites), "statesQueried": len(index["states"]),
        "statesEmpty": sorted(s for s, r in index["states"].items() if r["status"] == "EMPTY"),
        "geometry": geo, "inputs": t["inputs"], "geometryHashesFrom": os.path.basename(a.geometry_hashes),
        "fetchIndexSha256": LGC.sha256_file(os.path.join(a.out, "fetch-index.json")),
        "valuesRead": "none (NWIS site service inventory and series catalog only)",
    }
    json.dump({"summary": summary, "boundSiteCheck": bcheck, "rows": rows}, open(a.json, "w"), indent=1)
    header = a.md_header.read() if a.md_header else ""
    header = header.replace("{CSV_SHA256}", csv_sha).replace("{CSV_GZ_SHA256}", gz_sha).replace("{SUMMARY}", json.dumps(
        {k: v for k, v in summary.items() if k not in ("lakesWithAnIndependentOnLakeSiteIds", "inputs")}, indent=1))
    write_md(rows, a.md, header, bcheck)
    print(json.dumps({k: v for k, v in summary.items() if k != "lakesWithAnIndependentOnLakeSiteIds"}, indent=1))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--out", required=True)
    f.add_argument("--states", nargs="*")
    b = sub.add_parser("build")
    b.add_argument("--out", required=True)
    b.add_argument("--geometry-cache", required=True)
    b.add_argument("--geometry-hashes", required=True, help="census.json whose geometry.outlines holds the outline sha256s")
    b.add_argument("--csv", required=True)
    b.add_argument("--md", required=True)
    b.add_argument("--json", required=True)
    b.add_argument("--md-header", type=argparse.FileType("r"))
    a = p.parse_args(argv)
    return cmd_fetch(a) if a.cmd == "fetch" else cmd_build(a)


if __name__ == "__main__":
    sys.exit(main())
