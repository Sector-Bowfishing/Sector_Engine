"""FISH-SPAWN-SCORE-1: score Fish spawn months against the frozen dated spawn records (docs/brains/fish-spawn/FISH-SPAWN-SCORE-1.protocol.md).

Local research tool: reads the frozen list and a private biology release from the paths given, checks both hashes, prints counts only
(never rule text), and writes nothing but --out.

  python3 score_spawn_windows.py --records spawn-records.v1.json --bundle /path/to/biology/v1 --out result.json
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "brains", "fish", "runtime"))
import rules as rl  # noqa: E402

RECORDS_SHA = "01b0c1bc52de76b2aa2b2a75a251838bc517fa27e21d1c46a987e4e19b0dc1d2"
MANIFEST_SHA = "f179ec216ecaae928ee15b9c91b7914b96aad09caa3ebf53cc479201266b79e9"
MIN_RECORDS, MIN_REGIONS, PASS_SHARE = 20, 2, 0.80
REGION = "north"                                             # protocol rule 2: every scorable record is north of 39 N


def sha(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def midpoint(rec: dict) -> dt.date:
    a, b = dt.date.fromisoformat(rec["dateStart"]), dt.date.fromisoformat(rec["dateEnd"])
    if b < a:
        raise ValueError(f"{rec['id']}: dateEnd before dateStart")
    return a + (b - a) // 2


def share(records: list[dict], months) -> tuple[int, int]:
    return sum(1 for r in records if midpoint(r).month in months), len(records)


def equal_width_runs(records: list[dict], months) -> dict:
    """How many of the 12 runs of len(months) consecutive months hold at least as many records as the window does."""
    hit, w = share(records, months)[0], len(set(months))
    runs = [share(records, {(s + i) % 12 + 1 for i in range(w)})[0] for s in range(12)]
    return {"runsAtLeastAsGood": sum(1 for x in runs if x >= hit), "bestRun": max(runs), "of": 12}


def verdict(records: list[dict], months) -> dict:
    """`records` are one species' records without duplicates, each with a boolean usedByFish."""
    regions = {r["region"] for r in records}
    out = {"n": len(records), "recordRegions": len(regions)}
    if months:
        out |= {"inside": share(records, months)[0], "windowMonths": len(set(months))}
    if len(records) < MIN_RECORDS or len(regions) < MIN_REGIONS:
        return out | {"verdict": "INSUFFICIENT"}
    if not months:
        return out | {"verdict": "NO_WINDOW"}
    ind = [r for r in records if not r["usedByFish"]]
    k, n = share(records, months)
    ki, ni = share(ind, months)
    out |= {"share": round(k / n, 4), "independentN": ni, "independentInside": ki, "equalWidth": equal_width_runs(records, months)}
    if k / n < PASS_SHARE or (ni >= MIN_RECORDS and ki / ni < PASS_SHARE):
        return out | {"verdict": "FAIL"}
    return out | {"verdict": "PASS" if ni >= MIN_RECORDS else "PASS_NOT_INDEPENDENT"}


def windows(ruleset: rl.RuleSet, species: str) -> dict | None:
    """The runtime's own choice (rules.phenology_window) for the north, whatever the waterbody type."""
    rules = [dict(r, applicability={**(r.get("applicability") or {}), "waterbodyTypes": ["any"]}) for r in ruleset.for_species(species)]
    return rl.phenology_window(rules, {"region": REGION, "waterbodyType": "any", "month": None})


def used_sources(bundle_release: str) -> str:
    """All text of the release, lower case: a record's source counts as used when its DOI or URL appears anywhere in it."""
    text = []
    for d, _, files in os.walk(bundle_release):
        text += [open(os.path.join(d, f), encoding="utf-8", errors="replace").read().lower() for f in sorted(files)]
    return "\n".join(text)


def source_key(source: str) -> str:
    s = source.strip().lower().rstrip("/")
    for p in ("https://", "http://", "doi.org/", "dx.doi.org/", "doi:"):
        s = s[len(p):] if s.startswith(p) else s
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--records", required=True)
    ap.add_argument("--bundle", required=True, help="local biology/v1 folder (latest.json, releases/)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if sha(a.records) != RECORDS_SHA:
        raise SystemExit("the record list is not the frozen v1 file")
    latest = json.load(open(os.path.join(a.bundle, "latest.json")))
    man = os.path.join(a.bundle, latest["manifest"])
    if sha(man) != MANIFEST_SHA:
        raise SystemExit("the biology release is not the registered one")
    release = os.path.dirname(man)
    doc = json.load(open(a.records))
    recs = [r for r in (doc if isinstance(doc, list) else doc["records"]) if not r.get("duplicateOf")]
    ruleset, corpus = rl.load_rules_dir(os.path.join(release, "rules")), used_sources(release)
    result = {"protocol": "FISH-SPAWN-SCORE-1", "recordsSha256": RECORDS_SHA, "manifestSha256": MANIFEST_SHA, "species": {}}
    for sp in sorted({r["species"] for r in recs}):
        rows = [dict(r, usedByFish=source_key(r["source"]) in corpus) for r in recs if r["species"] == sp]
        w = windows(ruleset, sp) or {}
        months = w.get("months") or []
        v = verdict(rows, months)
        v["hasRule"], v["hasMonthList"] = bool(w), bool(months)
        if months:
            v["byRegion"] = {g: share([r for r in rows if r["region"] == g], months) for g in sorted({r["region"] for r in rows})}
            v["byMonth"] = dict(sorted(collections.Counter(midpoint(r).month for r in rows).items()))
            v["studies"] = len({source_key(r["source"]) for r in rows})
        result["species"][sp] = v
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
