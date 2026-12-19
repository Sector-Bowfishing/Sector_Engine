#!/usr/bin/env python3
"""Operator-truth v3b, step 3 of section 9 of PREREGISTRATION_v3b.DRAFT.md: apply sections 3 and 4 to census run 2's rows.

Written before census run 2 started. It reads no level value, changes no binding, list, score or status, and registers nothing.

  metadata   GET only: coordinates, datum and state of the bound gauges (USGS site service, CWMS location catalog), through the census's own
             Fetcher under run 2's registered rules (allowlist, robots.txt, rate limit, notBefore), and the other ids (aliases) of the CWMS
             candidates (rule 4.6). When lakes are missing from the census it also looks up the candidates' states and those lakes' outlines
             (rule 4.7). A failed or empty answer refuses. A single gauge an answer leaves out is written and printed as `unlocated`.
  worklists  offline: lists O and R of ORIGIN_EVIDENCE_PROCEDURE_v3b.md section 1. Prints no count of lakes (the procedure: nobody counts the
             qualifying lakes before the evidence pass ends).
  freeze     offline: after the evidence pass, the truth list and the go / no-go of section 7. Refuses unless the pass log ends every entry.

usage: freeze_v3b.py metadata  --census DIR --out DIR
       freeze_v3b.py worklists --census DIR --metadata F --at ISO --out F
       freeze_v3b.py freeze    --census DIR --metadata F --worklists F --evidence F --relays F --log F --at ISO --out F

Pass log (--log, one JSON object per line): each entry of both lists ends with exactly one line {"list": "O"|"R", "entry":
"<provider>|<station>|<series>", "step": "RESULT", "outcome": "FOUND"|"NOT_FOUND"}. Relay records: {"platformId", "owner", "name", "lat", "lon"}, with
owner the agency family of the LAF-2026-12-16.2 code table (USGS, USACE, ...), or null when the code is not in it.

Where the draft leaves a case open, the choice made is in OPEN_CASES, which every frozen list carries.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "research"))
import build_sample_v2 as BS  # noqa: E402
import lake_gauge_census as LGC  # noqa: E402
import lake_gauge_census_by_state as CBS  # noqa: E402
import v3b_reachability as V3B  # noqa: E402

PROTOCOL = "lake-operator-truth-v3b"
# v3b needs a census that may read the CWMS catalog (draft section 1, case E). Run 3 (USGS only) is the current registration but cannot supply it,
# so v3b stays on run 2's rules, which have no finished census: every step refuses until a CWMS-enabled census is registered and named here.
CENSUS_RULES_ID = "LGC-2026-12-18.1"
CENSUS_RULES = os.path.join(os.path.dirname(CBS.RULES), f"{CENSUS_RULES_ID}.rules.json")
PROCEDURE = os.path.join(HERE, "ORIGIN_EVIDENCE_PROCEDURE_v3b.md")
DRAFT = os.path.join(HERE, "PREREGISTRATION_v3b.DRAFT.md")
HADS = "https://hads.ncep.noaa.gov/compressed_defs/all_dcp_defs.txt"
MAX_ROW_AGE_DAYS = 60                                     # section 4
POINT_ONLY_REACH_M = 5000                                 # the census's search box for a lake without an outline
NO_LOCATION = ("nwps", "tva", "hads")                     # list R
AGENCY = {"usgs": "USGS", "usace": "USACE", "tva": "TVA", "usbr": "USBR"}         # `corroboratedBy`
SECOND = {"usgs2": "usgs", "cwms-nwdm": "cwms", "cwms": "cwms", "nwps": "nwps", "tva": "tva"}   # batch2Check.secondSource prefixes
# Codes that name one national datum. COE1912 (Great Lakes / upper Mississippi) and PRVD02 name one too; IGLD without its epoch does not.
DATUMS = {"NAVD88": "NAVD88", "NGVD29": "NGVD29", "IGLD85": "IGLD85", "COE1912": "COE1912", "PRVD02": "PRVD02"}
# Failing one of these leaves the candidate REPORT_ONLY; failing anything else rejects it.
REPORT_ONLY = {"DATUM_UNNAMED", "DATUM_DIFFERS", "VALUE_OFFSET", "SAME_GAUGE_AS_FALLBACK", "SAME_GAUGE_AS_OFFSET_SERIES", "SAME_GAUGE_AS_SECOND_SOURCE",
               "FALLBACK_LOCATION_UNKNOWN", "FALLBACK_RELAYS_CANDIDATE", "OFFSET_SERIES_LOCATION_UNKNOWN", "SECOND_SOURCE_LOCATION_UNKNOWN",
               "CORROBORATING_AGENCY", "STATE_NOT_DONE"}
OPEN_CASES = [
    "4.1: a value series whose location the lookup did not return makes every candidate uncertain, so its lake has no truth and is on no work list; it is listed in unlocated",
    "4.5: only NAVD88, NGVD29, IGLD85, COE1912 and PRVD02 count as a named datum; any other text is DATUM_UNNAMED and is kept in the row",
    "4.6: a bound USGS, CWMS, a2w or RISE fallback whose location the lookup did not return is treated like a TVA, NWPS or HADS one; list R never clears it",
    "4.6: a series with a recorded offset, or a second source, whose location is unknown makes the lake's candidates report-only",
    "4.6: a platform record identifies the candidate when one of its ids equals the candidate's USGS site, CWMS location or a CWMS alias value, or its name holds the "
    "site number or every distinctive word of the CWMS base location (dam, lake, reservoir and the like ignored). A name spelled another way is missed; the distance test still applies. A CWMS candidate the catalog lookup did not return counts as identified",
    "4.7: a station that two lakes have inside their outlines, or exactly as near, serves neither",
    "4.7: a lake added to the directory after the census is treated like a lake of a state that is not DONE",
    "4.7: near a missing lake without an outline means within 5 km of its directory point (the census's own search box)",
    "one truth (this orders candidates, it removes none): a CWMS interval that states no length (0) sorts after sub-daily, with daily; a missing begin date sorts last",
]
GENERIC = set("dam lake lakes reservoir res resv pool headwater headwaters hw forebay tailwater tw lk lock and the of at nr near ab abv above bl blw below river creek".split())
FIPS = dict(zip("01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 "
                "54 55 56".split(),
                "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA "
                "WV WI WY".split()))


with open(os.path.join(REPO, "docs", "brains", "lake-agency-feeds", "LAF-2026-12-16.2.rules.json"), encoding="utf-8") as _f:
    OWNERS = {family for _, family in json.load(_f)["hads"]["ownerCodes"]}        # the procedure's owner-code table


class Refusal(SystemExit):
    pass


def refuse(why: str):
    raise Refusal(f"REFUSED: {why}")


def dumps(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_once(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        return LGC._write_once(path, text.encode("utf-8"))
    except FileExistsError:
        refuse(f"{path} exists; outputs are never overwritten")


def read_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_at(text: str) -> dt.datetime:
    t = LGC.parse_time(text)
    return t or refuse(f"--at {text!r} is not a date")


def check_at(at: dt.datetime, census: dict, now: dt.datetime, earliest: dt.datetime | None = None):
    """The date the 60-day rule counts to: not before any row was read (or before `earliest`), and not in the future."""
    read = max((t for l in census["lakes"].values() for c in l["candidates"] if (t := LGC.parse_time(c.get("fetchedAt")))), default=at)
    if at < max(read, earliest or read) or at > now:
        refuse(f"--at {at.isoformat()} must lie between the last census read (or the work lists) and now")


# ------------------------------------------------------------------------------------------------------------------ inputs
def load_census(folder: str, rules_id: str = CENSUS_RULES_ID, lakes: list[dict] | None = None, digest: str | None = None) -> dict:
    """The rows of the DONE states, each checked against the sha256 its state.done.json recorded. The census must be finished.
    `lakes`: the directory, whose states decide which states are missing."""
    combined = os.path.join(folder, "combined.summary.json")
    if not os.path.exists(combined):
        refuse(f"{folder} has no combined.summary.json: the census has not finished")
    comb = read_json(combined)
    if comb.get("rulesId") != rules_id:
        refuse(f"the census is {comb.get('rulesId')}, not {rules_id}")
    if digest and comb.get("rulesSha256") != digest:
        refuse("the census ran under another version of its rules")
    docs, files = {}, {}
    for st in comb["statesDone"]:
        done = CBS.done_record(folder, st) or refuse(f"state {st} is listed as DONE but has no {CBS.DONE}")
        path = os.path.join(CBS.state_dir(folder, st), f"attempt-{done['attempt']}", "census.json")
        files[st] = LGC.sha256_file(path)
        if files[st] != done["outputs"]["census.json"]:
            refuse(f"{path} is not the file state {st} recorded")
        docs[st] = read_json(path)
        if docs[st].get("rulesId") != rules_id:
            refuse(f"{path} belongs to {docs[st].get('rulesId')}")
    directory = lakes if lakes is not None else LGC.load_targets()["lakes"]
    found = {l["lakeId"]: l for d in docs.values() for l in d["lakes"]}
    return {"lakes": found, "notDone": sorted(set(CBS.states_of(directory)) - set(docs)),
            "missing": sorted(l["lakeId"] for l in directory if l["lakeId"] not in found), "combined": LGC.sha256_file(combined),
            "sha256": sha(json.dumps({"combined": LGC.sha256_file(combined), "states": files}, sort_keys=True))}


def load_frame() -> dict:
    """Every reviewed lake with its bound series, offsets and review notes at this commit (section 3, rule 4.6)."""
    if "datumOffsetFt:" in _handwritten_block():
        refuse("a hand-written pilot now records an offset; this script reads offsets from the generated table only")
    generated = {r["lakeId"]: r for r in LGC.generated_bindings()}
    contract = BS.load_reviewed()
    review = {}
    for p in V3B.REVIEWS:
        review.update({r["lakeId"]: r["verification"] for r in read_json(p)["bindings"]})
    targets = LGC.load_targets()
    for t in targets["lakes"]:
        rec, v = generated.get(t["lakeId"]) or {}, review.get(t["lakeId"]) or {}
        if t["lakeId"] not in LGC.PILOTS:
            offs = [e.get("datumOffsetFt") for e in rec.get("live") or []] + [e.get("offsetFt") for e in rec.get("history") or []]
            for b, o in zip(t["bound"], offs, strict=True):
                b["offsetFt"] = float(o or 0.0)
        t["reading"] = reading_of(t, rec)
        t["contractDatum"] = (contract.get(t["lakeId"]) or {}).get("datum")
        t["corroboratedBy"] = v.get("corroboratedBy")
        t["secondSource"] = second_source((v.get("batch2Check") or {}).get("secondSource"))
    return targets


def reading_of(t: dict, rec: dict) -> dict | None:
    """How the Brain reads live[0]: lag, cadence and time zone. A hand-written pilot overrides its generated row, as in the Brain."""
    if not t["reviewed"] or not t["bound"] or not_evaluable(t):
        return None
    v = V3B.primary(t)
    if t["lakeId"] in LGC.PILOTS:
        m = re.search(r'lakeId: "' + re.escape(t["lakeId"]) + r'".*?live: \[\s*LevelSeriesRef\(provider: \.(\w+),.*?station: "([^"]+)",\s*series: "([^"]+)",'
                      r'\s*cadenceMin: (\d+), lagMin: (\d+).*?timeZone: "([^"]+)"', _handwritten_block(), re.S)
        if not m or m.group(1, 2, 3) != (v["provider"], v["station"], v["series"]):
            refuse(f"{t['lakeId']}: its hand-written binding cannot be read")
        return {"cadenceMin": int(m.group(4)), "lagMin": int(m.group(5)), "timeZone": m.group(6)}
    live = rec["live"][0]
    if (live["provider"], live["station"], live["series"]) != (v["provider"], v["station"], v["series"]) or not live.get("cadenceMin") \
            or live.get("lagMin") is None or not rec.get("timeZone"):
        refuse(f"{t['lakeId']}: its generated binding has no usable lag, cadence or time zone")
    return {"cadenceMin": live["cadenceMin"], "lagMin": live["lagMin"], "timeZone": rec["timeZone"]}


def _handwritten_block() -> str:
    with open(LGC.HANDWRITTEN, encoding="utf-8") as f:
        s = f.read()
    return s[s.index("static let handWritten"):s.index("public static let pilots")]


def second_source(text: str | None) -> dict | None:
    """`... : usgs2:10055000 (+0.00 ft)` -> the gauge it names. An unreadable note refuses: it would silently drop a rule."""
    if not text:
        return None
    for m in re.finditer(r"([a-z0-9-]+):([A-Za-z0-9_-]+)(?::([A-Za-z0-9_-]+))?", text):
        if m.group(1) in SECOND:
            p = SECOND[m.group(1)]
            if p == "cwms":
                return {"provider": p, "station": m.group(2), "series": (m.group(3) or refuse(f"no CWMS location in {text!r}")) + ".Elev"}
            return {"provider": p, "station": m.group(2), "series": None}
    refuse(f"batch2Check.secondSource names no gauge this script can read: {text!r}")


# ------------------------------------------------------------------------------------------------------------------ identities
def office_of(lake: dict, b: dict) -> str | None:
    """The CWMS office of a cwms or a2w series. a2w: the office of the same lake's cwms entry with the same id (v2 rule A1, which every
    evaluable value series meets), else the office its own station id names, as in the census's bound_coords."""
    if b["provider"] == "cwms":
        return b["station"]
    return next((x["station"] for x in lake["bound"] if x["provider"] == "cwms" and x["series"] == b["series"]),
                (b.get("station") or "").split(":")[0] or None)


def gauge_key(lake: dict, b: dict) -> str | None:
    """Where the metadata file keeps this gauge; None for a gauge no readable source locates."""
    if b["provider"] == "usgs":
        return f"usgs|{b['station']}"
    if b["provider"] in ("cwms", "a2w"):
        office = office_of(lake, b)
        return f"cwms|{office}|{LGC.cwms_parts(b['series'])['location']}" if office else None
    return None


def entry_key(lake: dict, b: dict) -> tuple:
    """(provider, station, series) as the evidence procedure writes it."""
    if b["provider"] in ("cwms", "a2w"):
        return ("cwms", office_of(lake, b), b["series"])
    return (b["provider"], b.get("station") or "", b.get("series") or "")


def station_of(c: dict) -> tuple:
    """One physical station of the census: every parameter, version and interval of it."""
    return (c["provider"], c["station"], c.get("location") if c["provider"] == "cwms" else None)


def station_key(c: dict) -> str:
    return "|".join(str(x) for x in station_of(c) if x is not None)


def claimed_stations(lakes: list[dict]) -> dict[tuple, set]:
    """Stations and series bound by reviewed lakes -> the lakes (rule 4.7)."""
    out = collections.defaultdict(set)
    for t in lakes:
        if not t["reviewed"]:
            continue
        for b in t["bound"]:
            out[LGC.series_key(b["provider"], b.get("station"), b.get("series"))].add(t["lakeId"])
            if b["provider"] == "usgs":
                out[("usgs", b["station"], None)].add(t["lakeId"])
            elif b["provider"] in ("cwms", "a2w"):
                for office in {(b["station"] or "").split(":")[0], office_of(t, b)} - {None, ""}:
                    out[("cwms", office, LGC.cwms_parts(b["series"])["location"])].add(t["lakeId"])
    return out


def nearest_lakes(census: dict) -> dict[tuple, list]:
    """station, and series (the census's S7 key, which for CWMS ignores the office) -> [(inside first, distance), lakeId] over every DONE
    state, with the census's own S7 score."""
    out = collections.defaultdict(dict)
    for lid, l in census["lakes"].items():
        for c in l["candidates"]:
            s = CBS._score(c)
            for k in {station_of(c), LGC.series_key(c["provider"], c["station"], c["series"])}:
                out[k][lid] = min(s, out[k].get(lid, s))
    return {k: sorted((s, lid) for lid, s in v.items()) for k, v in out.items()}


def datum_name(text: str | None) -> str | None:
    return DATUMS.get(re.sub(r"[^A-Z0-9]", "", (text or "").upper()))


def value_datum(t: dict, v: dict, meta: dict) -> str | None:
    """Rule 4.5's order: the reviewed contract, the USGS parameter, the site or location record."""
    return (datum_name(t.get("contractDatum")) or (BS.USGS_DATUM.get(v["series"]) if v["provider"] == "usgs" else None)
            or datum_name((meta["gauges"].get(gauge_key(t, v) or "") or {}).get("datum")))


# ------------------------------------------------------------------------------------------------------------------ section 3
def not_evaluable(t: dict) -> str | None:
    p = V3B.primary(t)["provider"]
    if p not in V3B.EVALUABLE:
        return {"tva": "TVA_PRIMARY", "nwps": "NWPS_PRIMARY", "rise": "RISE_PRIMARY"}.get(p, f"{p.upper()}_PRIMARY")
    return None if V3B.a1_ok(t) else "A2W_OFFICE_NOT_EVIDENCED"


# ------------------------------------------------------------------------------------------------------------------ section 4
class Judge:
    """Section 4 for one set of inputs. `evidence`: entry keys shown to be USACE's. `relays`: entry key -> platform record.
    `assume_known`: the work lists' terms: every unlabelled origin counts as USACE's and rule 4.6's unknown fallback passes."""

    def __init__(self, rules: dict, frame: dict, census: dict, meta: dict, at: dt.datetime, evidence: set | None = None,
                 relays: dict | None = None, assume_known: bool = False):
        self.rules, self.census, self.meta, self.at = rules, census, meta, at
        self.evidence, self.relays, self.assume_known = evidence or set(), relays or {}, assume_known
        self.claimed, self.nearest = claimed_stations(frame["lakes"]), nearest_lakes(census)
        self.same_m = rules["independence"]["sameGaugeDistanceM"]
        self.other_m = rules["independence"]["otherSiteMinDistanceM"]

    def where(self, t: dict, b: dict) -> tuple | None:
        g = self.meta["gauges"].get(gauge_key(t, b) or "")
        return (g["lat"], g["lon"]) if g and g.get("lat") is not None and g.get("lon") is not None else None

    def known(self, t: dict, b: dict) -> bool:
        """Is this series' origin settled as USACE?"""
        return self.assume_known or entry_key(t, b) in self.evidence

    def tier(self, t: dict, c: dict, b: dict) -> dict:
        """The census's independence() of candidate c against one bound series."""
        cb = {"provider": c["provider"], "station": c["station"], "series": c["series"], "bound": []}
        ev = {}
        for x, lake in ((cb, t), (b, t)):
            if x["provider"] in ("cwms", "a2w") and LGC.cwms_origin(self.rules, LGC.cwms_parts(x["series"])["version"]) == "USACE_UNLABELLED" \
                    and self.known(lake, x):
                ev[LGC.series_key(x["provider"], x["station"], x["series"])] = "USACE"
        at = self.where(t, b)
        coords = {(b["provider"], b.get("station"), b.get("series")): at} if at else {}
        return LGC.independence(self.rules, c, [b], coords, ev, {})

    def same_gauge(self, t: dict, c: dict, b: dict) -> bool | None:
        """Rule 4.6's "same gauge"; None when b's location is unknown and no id settles it."""
        if b["provider"] == "usgs" and c["provider"] == "usgs" and b["station"] == c["station"]:
            return True
        if b["provider"] in ("cwms", "a2w") and c["provider"] == "cwms" and \
                LGC.cwms_parts(b["series"])["baseLocation"].lower() == LGC.cwms_parts(c["series"])["baseLocation"].lower():
            return True
        at = self.where(t, b)
        return LGC.haversine_m(c["lat"], c["lon"], *at) <= self.same_m if at else None

    def relayed(self, t: dict, c: dict, b: dict) -> str | None:
        """Rule 4.6 for a fallback with no known location: the reason it bars the candidate, or None when the relayed gauge is a different one."""
        if b["provider"] not in NO_LOCATION or entry_key(t, b) not in self.relays:
            return None if self.assume_known else "FALLBACK_LOCATION_UNKNOWN"
        r = self.relays[entry_key(t, b)]
        if names_candidate(r, c, (self.meta["stations"].get(station_key(c)) or {}).get("aliases")):
            return "FALLBACK_RELAYS_CANDIDATE"
        mine = "USGS" if c["provider"] == "usgs" else "USACE" if self.known(t, c) else None
        d = LGC.haversine_m(c["lat"], c["lon"], r["lat"], r["lon"])
        differ = bool(mine and r["owner"] and mine != r["owner"])
        return None if (d > self.same_m if differ else d >= self.other_m) else "FALLBACK_RELAYS_CANDIDATE"

    def blocks(self, t: dict, c: dict) -> tuple[list[str], str]:
        """(every rule the candidate fails, its tier against the value series)."""
        v, out = V3B.primary(t), []
        tier = self.tier(t, c, v)["tier"]
        if tier not in V3B.TIERS:                                                                    # 4.1 to 4.3
            out.append("NOT_INDEPENDENT" if tier == "NOT_INDEPENDENT" else "INDEPENDENCE_UNCERTAIN")
        if c["class"] != "POOL":                                                                     # 4.4
            out.append("NOT_POOL")
        if LGC.within_r1(self.rules, c["position"]) is not True:
            out.append("NOT_AT_THE_LAKE")
        if c.get("liveByS4") is not True:
            out.append("NOT_LIVE")
        read = LGC.parse_time(c.get("fetchedAt"))
        if read is None or self.at - read > dt.timedelta(days=MAX_ROW_AGE_DAYS):
            out.append("ROW_TOO_OLD")
        a, b = value_datum(t, v, self.meta), datum_name(c.get("datum"))                              # 4.5
        if not a or not b:
            out.append("DATUM_UNNAMED")
        elif a != b:
            out.append("DATUM_DIFFERS")
        if v.get("offsetFt"):
            out.append("VALUE_OFFSET")
        for b in t["bound"]:                                                                         # 4.6
            if b["role"] == "fallback":
                same = self.same_gauge(t, c, b)
                out.append("SAME_GAUGE_AS_FALLBACK" if same else self.relayed(t, c, b) if same is None else None)
            elif b.get("offsetFt"):
                out.append({True: "SAME_GAUGE_AS_OFFSET_SERIES", None: "OFFSET_SERIES_LOCATION_UNKNOWN"}.get(self.same_gauge(t, c, b)))
        if t.get("secondSource"):
            out.append({True: "SAME_GAUGE_AS_SECOND_SOURCE", None: "SECOND_SOURCE_LOCATION_UNKNOWN"}.get(self.same_gauge(t, c, t["secondSource"])))
        agency = AGENCY.get(t.get("corroboratedBy") or "", t.get("corroboratedBy"))
        if agency and agency in LGC.FAMILY.get(c["origin"], {c["origin"]}) | {c["agency"]}:
            out.append("CORROBORATING_AGENCY")
        k = station_of(c)                                                                            # 4.7
        if (self.claimed.get(k, set()) | self.claimed.get(LGC.series_key(c["provider"], c["station"], c["series"]), set())) - {t["lakeId"]}:
            out.append("BOUND_BY_ANOTHER_LAKE")
        mine = CBS._score(c)
        near = self.nearest[k] + self.nearest[LGC.series_key(c["provider"], c["station"], c["series"])]
        if any(lid != t["lakeId"] and (s[0] == 0 or s <= mine) for s, lid in near):
            out.append("NEARER_ANOTHER_LAKE")
        if self.census["missing"]:
            st = self.meta["stations"].get(station_key(c)) or {}
            if st.get("state") not in FIPS.values() or st["state"] in self.census["notDone"] or st.get("nearMissingLakes") != []:
                out.append("STATE_NOT_DONE")
        return sorted({x for x in out if x}), tier

    def candidates(self, t: dict) -> list[dict]:
        """The lake's census rows that are not a bound series of it at this commit (section 4)."""
        bound = {LGC.series_key(b["provider"], b.get("station"), b.get("series")) for b in t["bound"]}
        return [c for c in self.census["lakes"][t["lakeId"]]["candidates"]
                if not c.get("boundToThisLake") and LGC.series_key(c["provider"], c["station"], c["series"]) not in bound]


def names_candidate(relay: dict, c: dict, aliases: list | None) -> bool:
    """Does the platform's id or name identify the candidate's USGS site or CWMS location (OPEN_CASES)? `aliases`: the CWMS location's
    other ids from the lookup; None (not looked up) counts as identified, because it cannot be ruled out."""
    flat = lambda x: re.sub(r"[^a-z0-9]", "", str(x or "").lower())  # noqa: E731
    ids = {flat(relay.get(k)) for k in ("platformId", "nwsId")} - {""}
    name, words = flat(relay.get("name")), set(LGC._words(relay.get("name")))
    if c["provider"] == "usgs":
        return c["station"] in ids or c["station"] in name
    if aliases is None:
        return True
    parts = LGC.cwms_parts(c["series"])
    if ids & ({flat(x) for x in (parts["location"], parts["baseLocation"], *aliases)} - {""}) or flat(parts["location"]) in name:
        return True
    base = parts["baseLocation"].replace("_", " ")              # read whole ("McNary") and split at inner capitals ("TableRock")
    spelled = [set(LGC._words(x)) - GENERIC for x in (base, re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base))]
    return any(own and all(w in words or len(w) > 3 and w in name for w in own) for own in spelled)


def truth_order(c: dict, tier: str) -> tuple:
    """Section 4, "One truth per lake"."""
    if c["provider"] == "usgs":
        daily = not c.get("ivAvailable")
    else:
        m = LGC.interval_minutes(LGC.cwms_parts(c["series"])["interval"])
        daily = m is None or m >= 1440
    begin = LGC.parse_time(c.get("begin"))
    return (V3B.TIERS.index(tier), daily, not c["position"].get("inside"), begin is None, begin.isoformat() if begin else "",
            c["provider"], c["station"], c["series"])


# ------------------------------------------------------------------------------------------------------------------ work lists
def build_worklists(rules: dict, frame: dict, census: dict, meta: dict, at: dt.datetime) -> dict:
    """Lists O and R (procedure section 1), in ascending text order of provider, station, series."""
    j = Judge(rules, frame, census, meta, at, assume_known=True)
    states = {v: " ".join(w.capitalize() for w in k.split()) for k, v in LGC.US_STATES.items()}
    o, r = collections.defaultdict(set), collections.defaultdict(set)
    unlabelled = lambda b: b["provider"] in ("cwms", "a2w") and \
        LGC.cwms_origin(rules, LGC.cwms_parts(b["series"])["version"]) == "USACE_UNLABELLED"  # noqa: E731
    for t in frame["lakes"]:
        if not t["reviewed"] or not t["bound"] or not_evaluable(t):
            continue
        for b in t["bound"]:
            if b["role"] == "fallback" and b["provider"] in NO_LOCATION:
                r[entry_key(t, b)].add(t["lakeId"])
        if t["lakeId"] not in census["lakes"]:
            continue
        for c in j.candidates(t):
            if not j.blocks(t, c)[0]:
                for x in (c, V3B.primary(t)):
                    if unlabelled(x):
                        o[entry_key(t, x)].add(t["lakeId"])
    by_id = {t["lakeId"]: t for t in frame["lakes"]}

    def rows(d: dict) -> list[dict]:
        out = []
        for k in sorted(d):
            first = by_id[min(d[k])]
            out.append({"provider": k[0], "station": k[1], "series": k[2], "lakeId": first["lakeId"],
                        "searchLake": re.sub(r"\s*[\(\[].*?[\)\]]", "", first["name"]).strip(), "searchState": states.get(first["state"], first["state"])})
        return out
    return {"protocol": PROTOCOL, "at": at.isoformat(), "listO": rows(o), "listR": rows(r)}


# ------------------------------------------------------------------------------------------------------------------ evidence
def _entry(e: dict) -> tuple:
    return (e["provider"], e["station"], e["series"])


def check_evidence(rules: dict, lists: dict, evidence: list, relays: list, log: list) -> tuple[set, dict]:
    """The evidence pass's outputs, checked against both lists: every entry ends with one RESULT line, and FOUND there means exactly
    one complete entry here. Returns (entries shown to be USACE's, entry -> platform record)."""
    results = {}
    for line in log:
        if line.get("step") == "RESULT":
            k = (line["list"], line["entry"])
            if k in results or line.get("outcome") not in ("FOUND", "NOT_FOUND"):
                refuse(f"the pass log has a second or an unreadable RESULT for {k}")
            results[k] = line["outcome"]
    want = {("O", "|".join(_entry(e))) for e in lists["listO"]} | {("R", "|".join(_entry(e))) for e in lists["listR"]}
    if set(results) != want:
        refuse(f"the pass log and the work lists differ: {len(want - set(results))} entries without a RESULT, {len(set(results) - want)} not on a list")
    for name, rows in (("O", evidence), ("R", relays)):
        keys = [(name, "|".join(_entry(e))) for e in rows]
        if len(keys) != len(set(keys)) or set(keys) != {k for k, v in results.items() if k[0] == name and v == "FOUND"}:
            refuse(f"the list {name} file and the log's FOUND entries differ")
    for e in evidence + relays:
        ev = e.get("evidence") or {}
        if not all(ev.get(k) for k in ("address", "readAt", "quote")) or "documentDate" not in ev:
            refuse(f"{_entry(e)}: evidence needs address, readAt, documentDate and quote")
    for e in evidence:
        url = urllib.parse.urlsplit(e["evidence"]["address"])
        version = LGC.cwms_parts(e["series"])["version"]
        if e.get("origin") != "USACE" or url.scheme not in ("http", "https") or not ("." + (url.hostname or "")).endswith(".usace.army.mil"):
            refuse(f"{_entry(e)}: list O can only show USACE, from a usace.army.mil address")
        if LGC.cwms_origin(rules, version) != "USACE_UNLABELLED" or any(w in version.lower() for w in V3B.NOT_USACE):
            refuse(f"{_entry(e)}: the series' own label names another owner")
    for e in relays:
        p = e.get("relays") or {}
        if not e["series"].endswith("RG") or e["evidence"]["address"] != HADS or not p.get("platformId") or not p.get("name") \
                or "owner" not in p or p["owner"] is not None and p["owner"] not in OWNERS \
                or not all(isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool) for k in ("lat", "lon")):
            refuse(f"{_entry(e)}: a relay needs an RG series, the HADS file, platformId, owner (a family of the code table, or null), name, lat and lon")
    return {_entry(e) for e in evidence}, {_entry(e): dict(e["relays"], nwsId=e["station"]) for e in relays}


# ------------------------------------------------------------------------------------------------------------------ freeze
def build_freeze(rules: dict, frame: dict, census: dict, meta: dict, at: dt.datetime, evidence: set, relays: dict) -> dict:
    j = Judge(rules, frame, census, meta, at, evidence, relays)
    lakes, strata = [], {t: collections.Counter() for t in V3B.TIERS}
    for t in sorted(frame["lakes"], key=lambda x: x["lakeId"]):
        if not t["reviewed"]:
            continue
        row = {"lakeId": t["lakeId"]}
        lakes.append(row)
        why = not_evaluable(t) if t["bound"] else "NO_BOUND_SERIES"
        if why:
            row.update(status="NOT_EVALUABLE", reason=why)
            continue
        v = V3B.primary(t)
        row.update(primaryProvider=v["provider"], value={"provider": v["provider"], "station": v["station"], "series": v["series"],
                                                         "datum": value_datum(t, v, meta), "offsetFt": v.get("offsetFt") or 0.0,
                                                         "cwmsOffice": office_of(t, v) if v["provider"] != "usgs" else None, "reading": t.get("reading")})
        doc = census["lakes"].get(t["lakeId"])
        if doc is None:
            row.update(status="NOT_DISCOVERED")
            continue
        row["discoveryGaps"] = [g for g in doc["discoveryIncomplete"] if g != "PROVIDER_DISABLED:rise"]
        ok, report, rejected = [], [], collections.Counter()
        for c in j.candidates(t):
            blocks, tier = j.blocks(t, c)
            kept = {k: c.get(k) for k in ("provider", "station", "series", "name", "lat", "lon", "datum", "begin", "fetchedAt", "ivAvailable")}
            kept.update(tier=tier, inside=bool(c["position"].get("inside")), distanceToOutlineM=c["position"].get("distanceToOutlineM"))
            if not blocks:
                others = {"|".join(entry_key(t, b)): j.tier(t, c, b)["tier"] for b in t["bound"] if b is not v}
                ok.append((truth_order(c, tier), dict(kept, tierAgainstOtherBoundSeries=others)))
            elif set(blocks) <= REPORT_ONLY:
                report.append((truth_order(c, tier), dict(kept, reasons=blocks)))
            else:
                rejected.update(x for x in blocks if x not in REPORT_ONLY)
        ok.sort(key=lambda x: x[0])
        report.sort(key=lambda x: x[0])
        row.update(status="VERDICT" if ok else "REPORT_ONLY" if report else "NO_TRUTH", truth=ok[0][1] if ok else None, otherEligible=len(ok[1:]),
                   reportOnly=[x for _, x in report], rejectedByReason=dict(sorted(rejected.items())))
        if ok:
            strata[ok[0][1]["tier"]][v["provider"]] += 1
    both = strata[V3B.TIERS[0]] + strata[V3B.TIERS[1]]
    possible = V3B._v1(both) and V3B._v1(strata[V3B.TIERS[0]])
    return {"protocol": PROTOCOL, "at": at.isoformat(), "statesNotDone": census["notDone"], "lakesMissing": len(census["missing"]), "unlocated": meta["unlocated"], "openCases": OPEN_CASES, "lakes": lakes,
            "byStatus": dict(sorted(collections.Counter(x["status"] for x in lakes).items())),
            "verdictSet": {"lakes": sum(both.values()), "byPrimaryProvider": dict(sorted(both.items()))},
            "independentAgencySet": {"lakes": sum(strata[V3B.TIERS[0]].values()), "byPrimaryProvider": dict(sorted(strata[V3B.TIERS[0]].items()))},
            "goNoGo": "V1_POSSIBLE" if possible else "INCONCLUSIVE_IN_ADVANCE"}


# ------------------------------------------------------------------------------------------------------------------ metadata lookup
def build_metadata(rules: dict, frame: dict, census: dict, fetcher, registry: str) -> dict:
    """Coordinates, datum and state of every bound USGS and CWMS gauge and second source of the reviewed lakes, by metadata request only."""
    lakes = [t for t in frame["lakes"] if t["reviewed"] and t["bound"] and not not_evaluable(t)]
    wanted = {gauge_key(t, b) for t in lakes for b in t["bound"] + ([t["secondSource"]] if t["secondSource"] else [])} - {None}
    located = {station_key(c): c for t in lakes if t["lakeId"] in census["lakes"] for c in census["lakes"][t["lakeId"]]["candidates"]
               if c["class"] == "POOL" and (c["provider"] == "cwms" or census["missing"])}
    found = {}
    sites = sorted({k.split("|")[1] for k in wanted | set(located) if k.startswith("usgs|")})
    for i in range(0, len(sites), 100):          # every one of these sites is known to exist, so an empty answer is a fault too
        st, body = fetcher.get(LGC.USGS_SITE, {"format": "rdb", "sites": ",".join(sites[i:i + 100]), "siteStatus": "all", "siteOutput": "expanded"})
        rows = LGC.parse_rdb(body.decode("utf-8", "replace")) if st == 200 else []
        if not rows or not {"site_no", "dec_lat_va", "dec_long_va", "alt_datum_cd", "state_cd"} <= set(rows[0]):
            refuse(f"USGS site service: HTTP {st} without the expanded site records asked for (a 200 answer is cached: retry with a new --out folder)")
        for r in rows:
            found[f"usgs|{r['site_no']}"] = {"lat": LGC._f(r["dec_lat_va"]), "lon": LGC._f(r["dec_long_va"]), "datum": (r["alt_datum_cd"] or "").strip() or None,
                                             "state": FIPS.get((r["state_cd"] or "").strip().zfill(2)), "aliases": []}
    for office in sorted({k.split("|")[1] for k in wanted | set(located) if k.startswith("cwms|")}):
        if office in rules["cwms"]["offices"]:       # any other office has no registered catalog: its gauges are reported as unlocated
            for k, v in cwms_catalog(fetcher, office).items():
                found[f"cwms|{office}|{k}"] = v
    near = {}
    if census["missing"]:            # rule 4.7
        gone = set(census["missing"])
        missing = [dict(t) for t in frame["lakes"] if t["lakeId"] in gone]
        reader = LGC.Census(rules, fetcher, dt.datetime.now(dt.timezone.utc), "waterservices")
        reader.load_geometry(missing, registry)
        if reader.incomplete:
            refuse(f"outlines unavailable for {sorted(reader.incomplete)[:5]}")
        near = {k: sorted(t["lakeId"] for t in missing if _near(rules, LGC.position(t, c["lat"], c["lon"]))) for k, c in located.items()}
    got = lambda k, f: (found.get(k) or {}).get(f)  # noqa: E731
    return {"protocol": PROTOCOL, "gauges": {k: found.get(k) for k in sorted(wanted)}, "unlocated": sorted(k for k in wanted if got(k, "lat") is None),
            "stations": {k: {"state": got(k, "state"), "aliases": got(k, "aliases"), "nearMissingLakes": near.get(k)} for k in sorted(located)}}


def cwms_catalog(fetcher, office: str) -> dict:
    """Every location of one office's catalog. The census's parser keeps an alias's label but not its id, so the ids are read here."""
    out, page = {}, None
    for _ in range(LGC.CWMS_LOCATION_PAGES):
        st, body = fetcher.get(LGC.CWMS.format(kind="LOCATIONS"), dict({"office": office, "page-size": 5000}, **({"page": page} if page else {})),
                               accept=LGC.CWMS_ACCEPT)
        try:
            raw = json.loads(body)["entries"] if st == 200 else None
        except (ValueError, KeyError, TypeError):
            raw = None
        if raw is None or not (raw or out):
            refuse(f"CWMS location catalog {office}: HTTP {st} without locations (a 200 answer is cached: retry with a new --out folder)")
        rows, page = LGC.parse_cwms_locations(body.decode())
        for e, l in zip(raw, rows, strict=True):
            ids = [x for a in e.get("aliases") or [] for x in ((a.get("value"), a.get("name")) if isinstance(a, dict) else (a,)) if x]
            out[l["name"]] = {"lat": l["lat"], "lon": l["lon"], "datum": l["verticalDatum"], "state": LGC.state_code(l["state"]), "aliases": ids}
        if not page or not raw:
            return out
    refuse(f"CWMS location catalog {office} is truncated")


def _near(rules: dict, pos: dict) -> bool:
    r1 = LGC.within_r1(rules, pos)
    return pos["distanceToPointM"] <= POINT_ONLY_REACH_M if r1 is None else r1


# ------------------------------------------------------------------------------------------------------------------ cli
def stamp(census: dict, frame: dict, digest: str, **files) -> dict:
    return dict({"censusRows": census["sha256"], "censusCombinedSummary": census["combined"], "bindings": sha(json.dumps(frame["lakes"], sort_keys=True)), "censusRules": digest,
                 "script": LGC.sha256_file(os.path.abspath(__file__))}, **files)


def require_lock():
    with open(os.path.splitext(PROCEDURE)[0] + ".sha256", encoding="utf-8") as f:
        if f.read().split()[0] != LGC.sha256_file(PROCEDURE):
            refuse("the evidence procedure does not match its lock")


def same_inputs(doc: dict, now: dict, name: str):
    diff = [k for k in now if doc.get("inputs", {}).get(k) != now[k]]
    if diff:
        refuse(f"{name} was made from other inputs ({', '.join(diff)}): run the steps again from `metadata`, on one commit")


def main(argv=None, transport=None, sleep=None, rules_file: str = CENSUS_RULES, now: dt.datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, names in (("metadata", ()), ("worklists", ("metadata", "at")), ("freeze", ("metadata", "worklists", "evidence", "relays", "log", "at"))):
        p = sub.add_parser(cmd)
        for n in ("census", "out") + names:
            p.add_argument("--" + n, required=True)
    a = ap.parse_args(argv)
    require_lock()
    rules, digest = CBS.load_rules_file(rules_file)
    frame = load_frame()
    census = load_census(a.census, rules["rulesId"], frame["lakes"], digest)
    base = stamp(census, frame, digest)
    clock = (lambda: now) if now else (lambda: dt.datetime.now(dt.timezone.utc))
    if a.cmd == "metadata":
        kw = {"sleep": sleep} if sleep else {}
        f = LGC.Fetcher(rules, out=a.out, transport=transport, now=clock, wall=clock, cache_max_age=CBS.cache_max_age(rules), **kw)
        path = os.path.join(a.out, "bound-metadata.v3b.json")
        if os.path.exists(path):
            refuse(f"{path} exists; outputs are never overwritten")
        try:
            doc = build_metadata(rules, frame, census, f, rules["runBinding"]["fixedArguments"]["registry"])
        except LGC.Refused as ex:      # robots.txt, the request budget, notBefore or an unlisted host
            refuse(str(ex))
        doc = dict(doc, inputs=base,
                   requests=[{k: r.get(k) for k in ("url", "status", "sha256", "at")} for r in f.log], valuesRead="none (metadata only)")
        print(f"{path} sha256 {write_once(path, dumps(doc))}")
        print(f"bound gauges not located: {', '.join(doc['unlocated']) or 'none'}")
        return 0
    meta = read_json(a.metadata)
    same_inputs(meta, base, "the metadata file")
    files, at = {"metadata": LGC.sha256_file(a.metadata)}, parse_at(a.at)
    if a.cmd == "worklists":
        check_at(at, census, clock())
        doc = dict(build_worklists(rules, frame, census, meta, at), inputs=dict(base, **files))
        print(f"{a.out} sha256 {write_once(a.out, dumps(doc))}")
        return 0
    lists = read_json(a.worklists)
    check_at(at, census, clock(), parse_at(lists["at"]))
    if dumps(dict(build_worklists(rules, frame, census, meta, parse_at(lists["at"])), inputs=dict(base, **files))) != open(a.worklists, encoding="utf-8").read():
        refuse("the work lists are not what these inputs give")
    with open(a.log, encoding="utf-8") as f:
        log = [json.loads(line) for line in f if line.strip()]
    shown, relayed = check_evidence(rules, lists, read_json(a.evidence), read_json(a.relays), log)
    files.update({k: LGC.sha256_file(getattr(a, k)) for k in ("worklists", "evidence", "relays", "log")},
                 procedure=LGC.sha256_file(PROCEDURE), draft=LGC.sha256_file(DRAFT))
    doc = dict(build_freeze(rules, frame, census, meta, at, shown, relayed), inputs=dict(base, **files))
    print(f"{a.out} sha256 {write_once(a.out, dumps(doc))}")
    print(json.dumps({k: doc[k] for k in ("byStatus", "verdictSet", "independentAgencySet", "goNoGo")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
