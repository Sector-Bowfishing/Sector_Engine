# FISH-SPAWN-LIST-2: dated spawn records from southern waters (pre-registration)

Written 2026-12-27, registered on Sector_Ops #51 **before any new record is read**. Authority: Michael's chat of 2026-12-27
("backtest against past years' data") and standing approvals 10 and 13.

**Why:** FISH-SPAWN-SCORE-1 could not score any species. Common carp was the only species with enough records, all of them come from
north of 39°N, and Fish has no common carp spawn rule there. The records have to come from where the rules apply.

## What stays the same as FISH-SPAWN-LIST-1 (sha256 `f46ada87…ab5e`)
The 8 species (§2), what counts as a record (§3), the exclusions (§4), the record regions (§5), the search templates (§7) and the freeze
procedure (§8). Records already in v1 are not collected again. v1 is never edited.

## What changes
1. **Area:** only water bodies **south of 39°N and east of 104°W** (the Engine's `south`, below 34°N, and `lowerMid`, 34 to 39°N).
2. **`lat` and `lon` are required**, to 0.1 degree, from the source or a public gazetteer (`coordSource` says which).
3. **Order of species:** common carp, longnose gar, spotted gar, silver carp, grass carp, smallmouth buffalo, bigmouth buffalo, bowfin.
4. **Sources that refuse automated reading are not read.** They are listed in `blocked-sources.csv` (publisher, title, address, what it is
   believed to hold) and never bypassed. ScienceBase is not contacted.
5. **Compiler:** a separate agent that has not seen any Fish or Engine spawn window. It opens no file under `brains/fish/`, no biology
   release, and neither `SpeciesDatabase.swift` nor `SpawnFactor.swift`. The Fish session, which has opened windows, only checks format.
6. Every record carries `quote`: the source's own words giving the date and the event, at most 15 words.

## Scoring (declared now; run once, after the freeze hashes are on #51)
FISH-SPAWN-SCORE-1's verdicts, thresholds and independence rule, with these differences:
- Records are v2 plus the v1 records that lie in the area of rule 1.
- Each record is compared with the window for **its own** Engine region (from `lat`, `lon`). A species' share is over all its records.
- A record in a region where Fish has no rule for the species counts as not covered: it is reported and is not in the share.
- The minimum (20 records, 2 record regions) applies to covered records.

A pass is evidence for Michael. It ticks no box, changes no validation status and shows nothing to users.

## Disclosure
When this was written, the Fish session had run FISH-SPAWN-SCORE-1 (northern records only), knew which species have rules for which
regions, and had seen the customer Engine's own spawn table. It had not seen the months in Fish's southern rules. Nothing about any
window is passed to the compiler.
