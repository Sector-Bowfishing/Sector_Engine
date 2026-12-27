# FISH-SPAWN-LIST-1: frozen list of dated spawn records (protocol)

Registered on Sector_Ops #51 with this file's sha256 **before any spawn record is read**. Request: Michael's direction of
2026-12-17 (pasted to the Engine session): "freeze the dated spawn-record list (research, public sources only) before any
scoring". This protocol builds and freezes a list. **It scores nothing**, changes no score, rubric, rule or bundle, and does
not switch Fish on.

## 1. Purpose
A list of real, dated spawning observations for the 8 TARGET species (cohorts v2), to test later, in a separate pre-registered
step, whether the spawn windows Fish would show contain real spawning dates (PB-FISH-1 P2, draft; FISH-NOW-1 PHENOLOGY).

## 2. Species (fixed)
| Key | Common name | Scientific name |
|---|---|---|
| bigmouth_buffalo | bigmouth buffalo | *Ictiobus cyprinellus* |
| smallmouth_buffalo | smallmouth buffalo | *Ictiobus bubalus* |
| bowfin | bowfin | *Amia calva* (incl. *Amia ocellicauda* where the source treats it as bowfin) |
| common_carp | common carp | *Cyprinus carpio* |
| grass_carp | grass carp | *Ctenopharyngodon idella* |
| silver_carp | silver carp | *Hypophthalmichthys molitrix* |
| longnose_gar | longnose gar | *Lepisosteus osseus* |
| spotted_gar | spotted gar | *Lepisosteus oculatus* |

## 3. What counts as a record
One wild spawning event at one water body, observed in **North America** (USA, Canada, Mexico), reported in a public source.
Accepted evidence types (field `evidence`):
- `SPAWNING_OBSERVED`: spawning act or spawning aggregation seen;
- `RIPE_ADULTS`: running ripe (freely releasing gametes) adults caught;
- `EGGS`: wild eggs collected and identified;
- `LARVAE_BACKDATED`: wild larvae or young-of-year whose spawn date the **source** back-calculates (the compiler never back-calculates).

Required fields: `species`, `waterBody`, `state` (two letters, or province or country), `dateStart`, `dateEnd` (ISO dates;
equal for a single day), `evidence`, `source` (DOI, or a stable public URL of an agency report or thesis), `locator` (page,
table or figure), `year`. Optional: `lat`, `lon`, `waterTempC` (as reported at spawning), `notes`.

## 4. Exclusions (fixed)
- Hatchery, pond-culture, induced (hormone) or laboratory spawning; aquaria.
- Records outside North America.
- Records whose date span (`dateEnd` − `dateStart`) is longer than **31 days**, or whose only date is a season or month range
  longer than 31 days ("spring", "April–June").
- Model outputs, range maps and general life-history statements with no specific water body and year (for example "spawns in
  April and May"). These are summaries, not observations.
- Tournament catch records (owner decision 2026-11-23) and owner field data (optional evidence, not sought here).
- The same observation reported in several sources: keep the primary source only (`duplicateOf` notes the others).
- A source that cannot be opened and read in full without payment or login, unless its abstract itself gives the water body,
  year, dates and evidence type.

## 5. Regions (fixed, from the record's state)
| Region | States and provinces |
|---|---|
| SOUTHEAST | AL, AR, FL, GA, KY, LA, MS, NC, SC, TN, VA, WV |
| MIDWEST_GREAT_LAKES | IL, IN, IA, MI, MN, MO, OH, WI, ON |
| GREAT_PLAINS | KS, NE, ND, SD, OK, MB, SK |
| SOUTHWEST_TEXAS | TX, NM, AZ, Mexico |
| NORTHEAST | CT, DE, MA, MD, ME, NH, NJ, NY, PA, RI, VT, QC, NB, NS |
| WEST | CA, CO, ID, MT, NV, OR, UT, WA, WY, AK, HI, AB, BC |

## 6. Independence while compiling
The compiler does **not** open the Fish biology bundle, `brains/fish/` rule or knowledge files, the customer Engine's
`SpeciesDatabase.swift` / `SpawnFactor.swift`, or any Fish spawn window, before the list is frozen. Whether a source was also
used to build Fish's knowledge is checked only after the freeze, in the scoring step (field `usedByFish`, filled then).

## 7. Search procedure (fixed)
Public web and scholarly search, per species, with these query templates (common and scientific name each):
1. `"<name>" spawning date <state or river>` for the region's large rivers and reservoirs;
2. `"<name>" spawning season observed water temperature`;
3. `"<name>" larvae back-calculated spawning date`;
4. `"<name>" ripe adults collected`;
5. USGS Publications Warehouse, state wildlife agency report pages, and university theses for the species.
Follow a source's own citations when they report dated observations. Stop a species at **40 accepted records** or when the
templates are exhausted. Every query tried is logged (`queries.log`) with the date.

## 8. Freeze
- Files: `spawn-records.v1.csv` and `spawn-records.v1.json` (same rows), `queries.log`, `rejected.v1.csv` (candidates excluded,
  with the rule number), `SHA256SUMS`.
- Stored in the Fish research folder (`cortex.py research-path sector/engine biological-state`) under
  `spawn-list-2026-12-17/`, registered in its manifest (ARCHIVAL).
- The sha256 of every file is posted on Sector_Ops #51 before any Fish window is read or any comparison is made. After that the
  list is never edited; a correction is a new version (`v2`) with its own registration.

## 9. Minimums (declared now, applied later)
A species is **scorable** only with ≥ 20 accepted records from ≥ 2 regions. Otherwise it is `INSUFFICIENT` and, under PB-FISH-1,
shows no spawn window. A species-region pair needs ≥ 5 records to be scored on its own.

## 10. The later scoring rule (declared now; not run in this task)
A record is **inside** a window when the midpoint of `dateStart`..`dateEnd` lies inside the window for its species and region,
inclusive, comparing month and day only. A species passes P2 when ≥ 80% of its records are inside. Temperature, where
reported, is summarised separately and does not change the pass. The scoring step needs its own approval and registration.
