"""FISH-PRESENCE-LIST-1: draw the lakes, then score the frozen claims against the blind check (docs/brains/fish-presence/FISH-PRESENCE-LIST-1.protocol.md).

  python3 tools/research/fish_presence.py draw --out lakes.json
  python3 tools/research/fish_presence.py score --lakes lakes.json --claims claims.json --claims-sha SHA --check check.json --check-sha SHA --out result.json

Prints counts only, never which species is in which lake (per-lake presence is private).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import re
import sys
from urllib.parse import urlsplit

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DIRECTORY = os.path.join(ROOT, "brains", "moon", "runtime", "knowledge", "lakes-directory.json")
SEED = "FISH-PRESENCE-LIST-1"
SPECIES = ("bigmouth_buffalo", "smallmouth_buffalo", "bowfin", "common_carp", "grass_carp", "silver_carp", "longnose_gar", "spotted_gar")
PILOTS = {"Guntersville|AL", "Wheeler|AL", "Wilson|AL", "Pickwick Lake|TN", "Lake Hartwell|SC"}      # presence already seen: left out
REGIONS = {"SOUTHEAST": (14, "AL AR FL GA KY LA MS NC SC TN VA WV"), "MIDWEST": (10, "IL IN IA MI MN MO OH WI"),
           "PLAINS": (6, "KS NE ND SD OK"), "TEXAS": (5, "TX"), "NORTHEAST": (5, "CT DE MA MD ME NH NJ NY PA RI VT")}
SINCE = 2000
MAX_SOURCES = 3
PASS_SHARE, MIN_LAKES, MIN_REGIONS = 0.90, 30, 3
FINDINGS = ("PRESENT", "ABSENT", "NOT_FOUND")


def sha(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def region(state: str) -> str | None:
    return next((r for r, (_, states) in REGIONS.items() if state in states.split()), None)


def same_water(a: dict, b: dict) -> bool:
    """Two directory rows for one lake (a border lake listed under both states): a shared name word and centres within 60 km."""
    words = [set(re.findall(r"[a-z]{4,}", x["name"].lower())) - {"lake", "reservoir", "river"} for x in (a, b)]
    km = 111 * math.hypot(a["lat"] - b["lat"], (a["lon"] - b["lon"]) * math.cos(math.radians(a["lat"])))
    return bool(words[0] & words[1]) and km < 60


def draw(lakes: list[dict]) -> list[dict]:
    order = sorted(lakes, key=lambda x: hashlib.sha256(f"{SEED}|{x['lakeId']}".encode()).hexdigest())
    pilots = [x for x in lakes if x["lakeId"] in PILOTS]
    out: list[dict] = []
    for name, (quota, _) in REGIONS.items():
        got = 0
        for x in order:
            if got == quota:
                break
            if region(x["state"]) == name and not any(same_water(x, y) for y in out + pilots):
                out.append({k: x[k] for k in ("lakeId", "name", "state", "lat", "lon")} | {"region": name})
                got += 1
        if got < quota:
            raise SystemExit(f"{name}: only {got} lakes")
    return out


def norm_url(u: str) -> str:
    p = urlsplit(u.strip().lower())
    return p.netloc.removeprefix("www.") + p.path.rstrip("/") + ("?" + p.query if p.query else "")


def independent(claim: dict, found: dict) -> bool:
    """A different document AND a different observation: neither the address, the title, nor the survey or record behind it is shared."""
    def text(x, k):
        return " ".join(re.findall(r"[a-z0-9]+", str(x.get(k) or "").lower()))
    if norm_url(claim["source"]) == norm_url(found["source"]) or text(claim, "title") == text(found, "title"):
        return False
    return bool(text(claim, "observation")) and bool(text(found, "observation")) and text(claim, "observation") != text(found, "observation")


def sources(row: dict) -> list[dict]:
    """The row's own source, then up to two more in `also`."""
    return [row] + list(row.get("also") or [])


def confirmed(claim: dict, found: dict) -> bool:
    return any(independent(c, f) for c in sources(claim) for f in sources(found))


def validate(rows: list[dict], lakes: set[str], what: str) -> None:
    seen = set()
    for r in rows:
        key = (r.get("lakeId"), r.get("species"))
        if key[0] not in lakes or key[1] not in SPECIES or key in seen:
            raise SystemExit(f"{what}: unknown or repeated row {len(seen) + 1}")
        seen.add(key)
        if what == "check" and r.get("finding") not in FINDINGS:
            raise SystemExit("check: unknown finding")
        if what == "claims" or r["finding"] != "NOT_FOUND":
            if len(sources(r)) > MAX_SOURCES:
                raise SystemExit(f"{what}: a row has more than {MAX_SOURCES} sources")
            for x in sources(r):
                if not all(str(x.get(k) or "").strip() for k in ("source", "title", "observation", "quote")):
                    raise SystemExit(f"{what}: a source lacks its address, title, observation or quote")
                if (what == "claims" or r["finding"] == "PRESENT") and not (isinstance(x.get("year"), int) and SINCE <= x["year"] <= 2026):
                    raise SystemExit(f"{what}: a source has no year from {SINCE} on")


def score(lakes: list[dict], claims: list[dict], check: list[dict]) -> dict:
    ids = {x["lakeId"]: x["region"] for x in lakes}
    validate(claims, set(ids), "claims")
    validate(check, set(ids), "check")
    if len(check) != len(ids) * len(SPECIES):
        raise SystemExit("the check must answer every lake and species")
    by = {(r["lakeId"], r["species"]): r for r in check}
    rows = []
    for c in claims:
        f = by[(c["lakeId"], c["species"])]
        how = {"ABSENT": "CONTRADICTED", "NOT_FOUND": "NOT_FOUND"}.get(f["finding"]) or ("CONFIRMED" if confirmed(c, f) else "SAME_SOURCE")
        rows.append((c["lakeId"], c["species"], how))
    n, tally = len(rows), collections.Counter(h for *_, h in rows)
    claimed = {lk for lk, *_ in rows}
    out = {"protocol": SEED, "lakesDrawn": len(ids), "lakesWithClaims": len(claimed), "regionsWithClaims": len({ids[k] for k in claimed}), "claims": n,
           "tally": {k: tally[k] for k in ("CONFIRMED", "SAME_SOURCE", "NOT_FOUND", "CONTRADICTED")},
           "strictShare": round(tally["CONFIRMED"] / n, 4) if n else None,
           "shareCountingSameSource": round((tally["CONFIRMED"] + tally["SAME_SOURCE"]) / n, 4) if n else None,
           "bySpecies": {s: [sum(1 for _, x, h in rows if x == s and h == "CONFIRMED"), sum(1 for _, x, _h in rows if x == s)] for s in SPECIES},
           "byRegion": {g: [sum(1 for k, _, h in rows if ids[k] == g and h == "CONFIRMED"), sum(1 for k, *_ in rows if ids[k] == g)] for g in REGIONS},
           "confirmedLakes": len({k for k, _, h in rows if h == "CONFIRMED"}),
           "foundOnlyByCheck": sum(1 for r in check if r["finding"] == "PRESENT" and (r["lakeId"], r["species"]) not in {(a, b) for a, b, _ in rows})}
    enough = out["lakesWithClaims"] >= MIN_LAKES and out["regionsWithClaims"] >= MIN_REGIONS
    out["verdict"] = "INSUFFICIENT" if not enough else ("PASS" if tally["CONFIRMED"] / n >= PASS_SHARE else "FAIL")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("--out", required=True)
    s = sub.add_parser("score")
    for x in ("--lakes", "--claims", "--claims-sha", "--check", "--check-sha", "--out"):
        s.add_argument(x, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "draw":
        result = draw(json.load(open(DIRECTORY, encoding="utf-8"))["lakes"])
    else:
        if sha(a.claims) != a.claims_sha or sha(a.check) != a.check_sha:
            raise SystemExit("a list does not have the registered hash")
        lakes = json.load(open(a.lakes, encoding="utf-8"))
        if lakes != draw(json.load(open(DIRECTORY, encoding="utf-8"))["lakes"]):
            raise SystemExit("the lakes are not the registered draw")
        result = score(lakes, json.load(open(a.claims, encoding="utf-8")), json.load(open(a.check, encoding="utf-8")))
        print(json.dumps(result, indent=1))
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
