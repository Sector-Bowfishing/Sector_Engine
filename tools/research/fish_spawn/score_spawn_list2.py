"""FISH-SPAWN-LIST-2 scorer: each southern record against the Fish spawn window of its own Engine region (docs/brains/fish-spawn/FISH-SPAWN-LIST-2.protocol.md).

Same rules as score_spawn_windows.py (imported), except that the window depends on the record's latitude, and records in a region where Fish has
no rule are counted as not covered and left out of the share. Prints counts only, never rule text or months.

  python3 score_spawn_list2.py --records v2.json --records-sha SHA --v1 spawn-records.v1.json --bundle /path/to/biology/v1 --out result.json
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_spawn_windows as s1  # noqa: E402

rl = s1.rl
NORTH_LIMIT, WEST_LIMIT, SOUTH_BELOW = 39.0, -104.0, 34.0     # protocol rule 1; RegionResolver: south < 34 <= lowerMid < 39
# v1 has no coordinates for these in-area records. Approximate public positions of the named water bodies; the nearest to the
# 34 N boundary is Lake Diversion (33.8), which is south.
V1_COORDS = {"FSL1-005": (32.0, -87.5), "FSL1-041": (30.4, -94.8), "FSL1-052": (30.0, -82.8), "FSL1-090": (33.8, -98.9),
             "FSL1-091": (33.3, -87.5), "FSL1-092": (34.7, -98.5), "FSL1-093": (32.9, -86.3), "FSL1-094": (34.7, -98.5)}


def engine_region(lat: float, lon: float) -> str:
    if isinstance(lat, bool) or isinstance(lon, bool) or not (24 <= lat < NORTH_LIMIT and WEST_LIMIT < lon < -60):
        raise ValueError(f"outside the registered area: {lat}, {lon}")
    return "south" if lat < SOUTH_BELOW else "lowerMid"


def in_area_v1(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        lat, lon = (r["lat"], r["lon"]) if r.get("lat") is not None else V1_COORDS.get(r["id"], (None, None))
        if lat is not None and lat < NORTH_LIMIT and lon > WEST_LIMIT:
            out.append(dict(r, lat=lat, lon=lon))
    return out


def months_for(ruleset, species: str, region: str) -> list[int] | None:
    """The window's months; [] when the rule has no month list; None when Fish has no rule there."""
    rules = [dict(r, applicability={**(r.get("applicability") or {}), "waterbodyTypes": ["any"]}) for r in ruleset.for_species(species)]
    w = rl.phenology_window(rules, {"region": region, "waterbodyType": "any", "month": None})
    return None if w is None else (w.get("months") or [])


def hits(records: list[dict], shift: int = 0) -> int:
    return sum(1 for r in records if s1.midpoint(r).month in {(m - 1 + shift) % 12 + 1 for m in r["months"] or []})


def verdict(records: list[dict]) -> dict:
    """One species: records without duplicates, each with usedByFish and `months` (its own region's window, see months_for).
    A record without a usable title can only be matched by DOI or URL, so it is never counted as independent."""
    cov = [r for r in records if r["months"]]
    out = {"n": len(records), "noRule": sum(r["months"] is None for r in records), "ruleWithoutMonths": sum(r["months"] == [] for r in records),
           "noTitle": sum(not has_title(r) for r in records), "covered": len(cov), "recordRegions": len({r["region"] for r in cov}),
           "inside": hits(cov)}
    if records and not cov:
        return out | {"verdict": "NO_WINDOW"}
    if len(cov) < s1.MIN_RECORDS or out["recordRegions"] < s1.MIN_REGIONS:
        return out | {"verdict": "INSUFFICIENT"}
    ind = [r for r in cov if not r["usedByFish"] and has_title(r)]
    ki, ni = hits(ind), len(ind)
    shifted = [hits(cov, k) for k in range(12)]
    out |= {"share": round(out["inside"] / len(cov), 4), "independentN": ni, "independentInside": ki,
            "equalWidth": {"runsAtLeastAsGood": sum(1 for x in shifted if x >= out["inside"]), "bestRun": max(shifted), "of": 12}}
    if out["inside"] / len(cov) < s1.PASS_SHARE or (ni >= s1.MIN_RECORDS and ki / ni < s1.PASS_SHARE):
        return out | {"verdict": "FAIL"}
    return out | {"verdict": "PASS" if ni >= s1.MIN_RECORDS else "PASS_NOT_INDEPENDENT"}


def check_release(release: str, manifest: dict) -> None:
    """Every file of the release has the hash its manifest gives, and no other file is there but the manifest."""
    want = {f["path"]: f["sha256"] for f in manifest["files"]}
    have = {os.path.relpath(os.path.join(d, f), release) for d, _, fs in os.walk(release) for f in fs}
    bad = [p for p, h in want.items() if p not in have or s1.sha(os.path.join(release, p)) != h]
    if bad or have - set(want) - {"manifest.json"}:
        raise SystemExit(f"the local release does not match its manifest: {len(bad)} changed or missing, {len(have - set(want))} extra")


def plain(text: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in text.lower()).split())


def has_title(record: dict) -> bool:
    """A title long enough to match on (at least four words); a shorter one counts as no title."""
    return len(plain(record.get("title") or "").split()) >= 4


def used(record: dict, corpus: str, corpus_plain: str) -> bool:
    """The record's source is in Fish's release by DOI, URL or title (`title`, when the record has one, of at least four words)."""
    return s1.source_key(record["source"]) in corpus or (has_title(record) and plain(record["title"]) in corpus_plain)


def load(path: str) -> list[dict]:
    doc = json.load(open(path, encoding="utf-8"))
    return [r for r in (doc if isinstance(doc, list) else doc["records"]) if not r.get("duplicateOf")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for x in ("--records", "--records-sha", "--v1", "--bundle", "--out"):
        ap.add_argument(x, required=True)
    a = ap.parse_args(argv)
    if s1.sha(a.records) != a.records_sha:
        raise SystemExit("the v2 list does not have the registered hash")
    if s1.sha(a.v1) != s1.RECORDS_SHA:
        raise SystemExit("the v1 list is not the frozen file")
    man = os.path.join(a.bundle, json.load(open(os.path.join(a.bundle, "latest.json")))["manifest"])
    if s1.sha(man) != s1.MANIFEST_SHA:
        raise SystemExit("the biology release is not the registered one")
    release = os.path.dirname(man)
    check_release(release, json.load(open(man)))
    ruleset, corpus = rl.load_rules_dir(os.path.join(release, "rules")), s1.used_sources(release)
    corpus_plain = plain(corpus)
    recs = load(a.records) + in_area_v1(load(a.v1))
    ids = [r["id"] for r in recs]
    if len(ids) != len(set(ids)):
        raise SystemExit("a record id appears twice")
    by = collections.defaultdict(list)
    for r in recs:
        g = engine_region(r["lat"], r["lon"])
        by[r["species"]].append(dict(r, engineRegion=g, months=months_for(ruleset, r["species"], g), usedByFish=used(r, corpus, corpus_plain)))
    result = {"protocol": "FISH-SPAWN-LIST-2", "recordsSha256": a.records_sha, "v1Sha256": s1.RECORDS_SHA, "manifestSha256": s1.MANIFEST_SHA,
              "species": {}}
    for sp, rows in sorted(by.items()):
        v = verdict(rows)
        v["byEngineRegion"] = {g: [hits([r for r in rows if r["engineRegion"] == g]), sum(r["engineRegion"] == g for r in rows)]
                               for g in sorted({r["engineRegion"] for r in rows})}
        v["studies"] = len({s1.source_key(r["source"]) for r in rows})
        result["species"][sp] = v
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
