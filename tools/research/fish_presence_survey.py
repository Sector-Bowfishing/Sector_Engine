"""FISH-PRESENCE-LIST-2: one official survey per lake, read twice (docs/brains/fish-presence/FISH-PRESENCE-LIST-2.protocol.md).

  python3 tools/research/fish_presence_survey.py order --out order.json
  python3 tools/research/fish_presence_survey.py score --surveys surveys.json --surveys-sha SHA --reader-a a.json --a-sha SHA --reader-b b.json --b-sha SHA --out result.json

Prints counts only, never which species is in which lake (per-lake presence is private).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fish_presence as fp  # noqa: E402

SEED = "FISH-PRESENCE-LIST-2"
QUOTA = {"SOUTHEAST": 12, "MIDWEST": 10, "PLAINS": 9, "TEXAS": 7, "NORTHEAST": 7}
MAX_LOOKED_AT = 40                                        # per region: the search stops here even when the quota is not met
SKIPS = ("NO_SURVEY_FOUND", "SITE_REFUSED", "CANNOT_BE_READ")
MAX_QUOTE_WORDS = 14
# FISH-PRESENCE-LIST-3 goes on where LIST-2 stopped, and takes only surveys that list every species caught (FISH-PRESENCE-LIST-3.protocol.md).
LOOKED_AT_2 = {"SOUTHEAST": 23, "MIDWEST": 16, "PLAINS": 14, "TEXAS": 7, "NORTHEAST": 15}
QUOTA_3 = {"SOUTHEAST": 5, "MIDWEST": 6, "PLAINS": 4, "TEXAS": 6, "NORTHEAST": 3}
READINGS = ("NAMED", "NOT_NAMED")


def order(lakes: list[dict]) -> dict:
    """{region: lakes in the order they are looked at}: hash order, without LIST-1's lakes, the pilots or a lake already listed."""
    seen = [x for x in lakes if x["lakeId"] in fp.PILOTS] + fp.draw(lakes)
    out: dict = {g: [] for g in QUOTA}
    for x in sorted(lakes, key=lambda x: hashlib.sha256(f"{SEED}|{x['lakeId']}".encode()).hexdigest()):
        g = fp.region(x["state"])
        if g and len(out[g]) < MAX_LOOKED_AT and not any(fp.same_water(x, y) for y in seen):
            seen.append(x)
            out[g].append({k: x[k] for k in ("lakeId", "name", "state", "lat", "lon")})
    return out


def order_3(lakes: list[dict]) -> dict:
    return {g: v[LOOKED_AT_2[g]:] for g, v in order(lakes).items()}


def directory() -> list[dict]:
    return json.load(open(fp.DIRECTORY, encoding="utf-8"))["lakes"]


def taken(surveys: list[dict], ordered: dict, quota: dict = QUOTA) -> dict:
    """{lakeId: region} of the lakes with a survey. Refuses a list that left the order, passed over a lake silently or stopped early."""
    by = {r.get("lakeId"): r for r in surveys}
    if len(by) != len(surveys):
        raise SystemExit("surveys: a lake is listed twice")
    out: dict = {}
    for g, lakes in ordered.items():
        got = 0
        for x in lakes:
            r = by.pop(x["lakeId"], None)
            if r is None:
                if got < quota[g]:
                    raise SystemExit(f"surveys: {g} skips a lake without saying why, or stops early")
                continue
            if got == quota[g]:
                raise SystemExit(f"surveys: {g} goes past its quota")
            if r.get("skip") is None:
                if not all(str(r.get(k) or "").strip() for k in ("source", "title", "agency", "fileSha256")) or \
                        not (isinstance(r.get("year"), int) and fp.SINCE <= r["year"] <= 2026):
                    raise SystemExit("surveys: a survey lacks its source, title, agency, file hash or a year from 2000 on")
                out[x["lakeId"]] = g
                got += 1
            elif r["skip"] not in SKIPS + (("NOT_ALL_SPECIES",) if quota is QUOTA_3 else ()):
                raise SystemExit("surveys: unknown reason for a skipped lake")
    if by:
        raise SystemExit("surveys: a lake is not in the order")
    return out


def readings(rows: list[dict], lakes: dict, who: str) -> dict:
    out: dict = {}
    for r in rows:
        k = (r.get("lakeId"), r.get("species"))
        if k in out or r.get("reading") not in READINGS or (r["reading"] == "NAMED" and not (str(r.get("quote") or "").strip() and str(r.get("where") or "").strip())):
            raise SystemExit(f"reader {who}: a repeated or incomplete answer")
        if len(str(r.get("quote") or "").split()) > MAX_QUOTE_WORDS:
            raise SystemExit(f"reader {who}: a quote is over {MAX_QUOTE_WORDS} words")
        out[k] = r["reading"] == "NAMED"
    if set(out) != {(i, s) for i in lakes for s in fp.SPECIES}:
        raise SystemExit(f"reader {who} must answer every surveyed lake and species, and nothing else")
    return out


def score(surveys: list[dict], a: list[dict], b: list[dict], ordered: dict, number: int = 2) -> dict:
    """LIST-3 has no minimum number of lakes of its own: it adds to a list, and its result says only how well the two readers agree."""
    lakes = taken(surveys, ordered, QUOTA if number == 2 else QUOTA_3)
    ra, rb = readings(a, lakes, "A"), readings(b, lakes, "B")
    claims = [k for k, v in ra.items() if v]
    ok = [k for k in claims if rb[k]]
    claimed = {i for i, _ in claims}
    enough = bool(claims) if number == 3 else len(claimed) >= fp.MIN_LAKES and len({lakes[i] for i in claimed}) >= fp.MIN_REGIONS
    return {"protocol": f"FISH-PRESENCE-LIST-{number}", "lakesLookedAt": len(surveys), "lakesSurveyed": len(lakes), "lakesWithClaims": len(claimed),
            "regionsWithClaims": len({lakes[i] for i in claimed}), "claims": len(claims), "confirmed": len(ok),
            "share": round(len(ok) / len(claims), 4) if claims else None, "namedOnlyByB": sum(1 for k, v in rb.items() if v and not ra[k]),
            "confirmedLakes": len({i for i, _ in ok}),
            "skipped": dict(collections.Counter(r["skip"] for r in surveys if r.get("skip"))),
            "bySpecies": {s: [sum(k[1] == s for k in ok), sum(k[1] == s for k in claims)] for s in fp.SPECIES},
            "byRegion": {g: [sum(lakes[k[0]] == g for k in ok), sum(lakes[k[0]] == g for k in claims)] for g in QUOTA},
            "verdict": "INSUFFICIENT" if not enough else ("PASS" if len(ok) / len(claims) >= fp.PASS_SHARE else "FAIL")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", type=int, choices=(2, 3), default=2)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("order").add_argument("--out", required=True)
    s = sub.add_parser("score")
    for x in ("--surveys", "--surveys-sha", "--reader-a", "--a-sha", "--reader-b", "--b-sha", "--out"):
        s.add_argument(x, required=True)
    a = ap.parse_args(argv)
    result = (order if a.list == 2 else order_3)(directory())
    if a.cmd == "score":
        files = ((a.surveys, a.surveys_sha), (a.reader_a, a.a_sha), (a.reader_b, a.b_sha))
        if any(fp.sha(p) != h for p, h in files):
            raise SystemExit("a list does not have the registered hash")
        if a.a_sha == a.b_sha:
            raise SystemExit("both readers have the same file")
        surveys, ra, rb = (json.load(open(p, encoding="utf-8")) for p, _ in files)
        if any(fp.sha(os.path.join(os.path.dirname(a.surveys), r["file"])) != r["fileSha256"] for r in surveys if r.get("skip") is None):
            raise SystemExit("a survey file is not the one that was registered")
        result = score(surveys, ra, rb, result, a.list)
        print(json.dumps(result, indent=1))
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
