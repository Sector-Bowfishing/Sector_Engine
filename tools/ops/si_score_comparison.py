"""nw5: print the Sector Intelligence vs Conditions Score comparison table from local files only (docs/brains/SECTOR_INTELLIGENCE_SCORE_COMPARISON_2026-11-30.md)."""
import json, sys, glob, os
W = sys.argv[1]; ART = sys.argv[2]
sys.path.insert(0, f"{W}/jobs/brain_platform")
from sector_brain_platform.keys import lake_key
art = json.load(open(ART))
si = {}
for s in art["sections"]:
    for m in s["mutations"]:
        p = m["path"].split("/")
        if len(p) == 5 and p[1] == "lakes" and p[3] == "states" and p[4] == "intelligence": si[p[2]] = m["value"]
pts = {p["slug"]: p for p in json.load(open(f"{W}/verification/fixtures/phone-contract/points-v1.json"))["points"]}
rows = []
for f in sorted(glob.glob(f"{W}/verification/fixtures/phone-contract/2026-11-06/*.json")):
    slug = os.path.basename(f)[:-5]; lid = pts.get(slug, {}).get("lakeId")
    d = json.load(open(f)); rows.append((lid or f"(off-directory: {slug})", d.get("score"), d.get("band"), d.get("generatedAt")))
extra = ["Wilson|AL", "Mille Lacs Lake|MN", "Lake Mead|NV", "Shasta|CA", "Lake Powell|UT", "Lake Sakakawea|ND", "Lake Oahe|SD",
         "Lake Erie|OH", "Ouachita (L. Ouachita)|AR", "Lake Murray SC|SC"]
for e in extra: rows.append((e, None, None, None))
print("| Lake | Region | Conditions Score (2026-11-06 golden) | SI evaluationStatus | SI inputs published/stale/not published of total | SI score field | SI stale reasons |")
print("|---|---|---|---|---|---|---|")
n = 0
for lid, sc, band, at in rows:
    cell = lid.replace("|", "\\|")   # a | inside a lake id would split the Markdown cell
    if lid.startswith("("):
        print(f"| {cell} | — | {sc} ({band}) | not a directory lake | — | — | — |"); continue
    k = lake_key(lid); v = si.get(k)
    if v is None: print(f"| {cell} | {lid.split('|')[-1]} | {sc if sc is not None else 'not captured'} | key {k} not in SI run | — | — | — |"); continue
    n += 1
    ic = v.get("inputCounts", {}); scf = [x for x in ("score", "rating", "shootingScore", "recommendation") if x in v]
    print(f"| {cell} | {lid.split('|')[-1]} | {f'{sc} ({band})' if sc is not None else 'not captured'} | {v.get('evaluationStatus')} | "
          f"{ic.get('published')}/{ic.get('stale')}/{ic.get('notPublished')} of {ic.get('total')} | {', '.join(scf) or 'none'} | "
          f"{'; '.join((v.get('freshness') or {}).get('staleReasons', [])) or '—'} |")
print(f"\nlakes with an SI state: {n}", file=sys.stderr)
