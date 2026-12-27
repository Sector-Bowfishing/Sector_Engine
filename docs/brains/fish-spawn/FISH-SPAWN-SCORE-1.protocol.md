# FISH-SPAWN-SCORE-1: do Fish's spawn months contain real spawning dates? (pre-registration)

Written 2026-12-27 and registered on Sector_Ops #51 **before any Fish or Engine spawn window was opened** for this test.
Authority: Michael's chat of 2026-12-27 to the Fish session ("backtest against past years' data"), and standing approval 10.
It applies the rule already fixed in FISH-SPAWN-LIST-1 §9 and §10 (sha256 `f46ada87…ab5e`, commit `3c64e8d8`). It changes no
rule, rubric, score, validation status or live setting, whatever the result.

## Inputs (fixed)
| Input | Identity |
|---|---|
| Records | `spawn-records.v1.json`, sha256 `01b0c1bc52de76b2aa2b2a75a251838bc517fa27e21d1c46a987e4e19b0dc1d2` (94 records) |
| Fish windows | private biology release `2026-10-17.1`, manifest sha256 `f179ec216ecaae928ee15b9c91b7914b96aad09caa3ebf53cc479201266b79e9`; active, usable (`RECONCILED` or `APPROVED`) `PHENOLOGY` rules |
| Engine windows | `Sources/SectorEngine/Engine/Config/SpeciesDatabase.swift` at Engine main `e69f6ae0`; reported next to Fish, never part of Fish's verdict |

## Rule
1. A record's date is the midpoint of `dateStart`..`dateEnd` (rounded down to a day). Records with `duplicateOf` are dropped.
2. A record's Engine region comes from its water body's latitude (`RegionResolver`): below 39°N is not expected for any scorable
   record. All 29 common carp records (Hudson and Croton NY 41-43°N, Havana and Beardstown IL 40°N, Delta Marsh MB 50°N) are `north`.
3. The window is the one the runtime would use: the first rule by `ruleId` whose regions include `north` or `any`
   (`rules.phenology_window`), without a waterbody filter. Its window is its `applicability.months`.
   **A rule with no month list has no calendar window: the species is `NO_WINDOW`, never a pass.**
4. A record is inside when its month is in the list. Water temperature is not scored (5 of 94 records report one).

## Verdict per species
- `INSUFFICIENT`: fewer than 20 records or fewer than 2 record regions (FISH-SPAWN-LIST-1 §9). Only common carp can be scored.
- `PASS`: at least 80% inside, over all records **and** over the records whose source Fish did not use to build its knowledge
  (matched by DOI, URL or title in the release's evidence and sources; at least 20 such records needed).
- `PASS_NOT_INDEPENDENT`: at least 80% overall, but fewer than 20 independent records.
- `FAIL`: below 80% on either set.

## Also reported, not part of the verdict
- Window width in months, and how many equal-width runs of consecutive months do at least as well. A wide window passes easily,
  so a pass from a window that covers most of the year says little.
- The hit rate by record region, and by water body and year (many records come from one 1910-1911 study and one marsh).
- Every other species' hit count, marked `INSUFFICIENT`.

## What a pass cannot show
Every scorable record is from the north. A pass says nothing about `south` or `lowerMid`, where most Sector lakes are. It is not
Fish's box 6 (that needs the owner's bar, FISH-NOW-1: held-out Southeast data), and it shows nothing to any user.
