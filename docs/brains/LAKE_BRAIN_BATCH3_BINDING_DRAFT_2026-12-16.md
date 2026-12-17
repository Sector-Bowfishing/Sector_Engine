# Lake Brain: batch 3 binding check for the 23 gauge lakes (draft, 2026-12-16)

> **Independent review, 2026-12-17: changes needed.** The Mansfield Hollow and Marion operating plans are not confirmed, and
> several rows need caveats. See
> `docs/cortex/sessions/2026-12-17-review-lake-no-source-194.md`.

**Status: draft for Michael's review. Nothing is bound.** No record was added to `jobs/lake-brain/data/`. `accepted_batch*.json`
did not change and nothing is marked REVIEWED. No customer list, release, score, rubric or validation status changed.
Michael asked for this ("Yes, draft it", chat, 2026-12-16) after `LAKE_BRAIN_NO_SOURCE_194_2026-12-16.md`. It runs under Sector_Ops
#51 comment 7787510262: public, no-permission, read-only sources, on the Mac mini, drafts only.

Evidence: `SectorResearch/lake-brain/research/binding-batch3-draft-2026-12-16/` (pre-registration, code, every raw response,
`out/review.json`, `out/summary.csv`). The rules were written and hashed before any data was fetched (sha256 `a4d62170…`, 2026-12-16
23:16:11Z). The fetch ran from 23:17Z, and live values are aged against 23:30Z.

## What was checked

The rules are binding-review-v1 R1–R9 (`LAKE_BRAIN_BINDING_REVIEW_PROTOCOL.md` section 3), with the adaptations of the 2026-11-28 24-lake pack.
- R1: the gauge is within 1.5 km of the research outline.
- R2: the name matches.
- R3: the gauge is not a trap: no tailwater, outlet or well gauge, and the series is an elevation.
- R4: the gauge is in the lake's state.
- R5: the gauge is unique: no better-matching lake nearby, and no other binding uses it.
- R6: the newest value is under 72 h old (192 h for daily feeds).
- R7: the 30-day median is within −25..+8 ft of the directory full pool.
- R8: the datum is named.
- R9: a different station agrees within 2 ft.

Also checked:
- The dry-run copy check (b): another endpoint for the same gauge agrees within 0.5 ft.
- The spike check (c): the newest value is within 5 ft of the 7-day median.
- The history class on the series the engine's own reader would use: a complete year has ≥ 329 days. SUFFICIENT is ≥ 5 complete years, LIMITED 2–4, INSUFFICIENT 1, NONE 0.
- The provider's terms, read from its own page.
- For the two USACE flood-control lakes, the project's published plan and flood-pool levels.

The pre-registered **draft recommendation** is CANDIDATE only when all of these hold:
- The lake is MACHINE_VERIFIED: R1–R8 PASS, R9, (b) and (c) PASS or n-a.
- The engine already has a reader for the provider.
- The terms are ALLOWED.

Otherwise the recommendation is HOLD, with every reason listed.

## Result: 0 candidates, 22 held, 1 not run

No lake meets all three at once. The nearest groups:

| Group | Lakes | Why held | What would clear it |
|---|---|---|---|
| **A. The engine reads them today and the terms allow use; FLAGs only** (6) | Pymatuning PA, Mansfield Hollow CT, Lake Lillinonah CT | R8: the datum is not named (USGS 00062; the CWMS location has no vertical datum; the NWPS datum list is empty) | A reviewer confirms the datum from the operator or USGS station description |
| | Eagle Nest NM | R7: the directory has no full pool | A full pool value in the directory |
| | Georgetown MT | R3: USGS site type ST (stream site) reporting the lake elevation; R7: no full pool | A reviewer's look at the site; a full pool value |
| | Great Salt Lake UT | R1: no research outline (49.8 km from the directory point) | An outline, plus a decision on which arm (below) |
| **B. FAIL caused by wrong reference data, not by the gauge** (3) | West Grand ME | R7 +37 ft: the directory full pool is 259 ft; the lake reads 296 ft (NAVD88) | Fix the directory full pool |
| | Lake Thompson SD | R7 −42 ft: the directory full pool is 1729 ft; the lake reads 1687 ft (NAVD88) | Fix the directory full pool |
| | Marion Reservoir KS | R1 9.7 km: the research outline is **Marion County Lake** (0.56 km², 38.31–38.33 N), not the USACE reservoir. It is the same mix-up as the directory's NID (KS02548). Everything else passes, and NWPS MLBK1 agrees +0.07 ft | Replace the outline and the NID, then re-run |
| **C. MACHINE_VERIFIED, but the engine has no reader** (7) | Becks, Concord, Griffith, Records, Red Mill, Trap, Wagamons ponds DE | A new UD DEOS reader is needed. History: NONE (the station page serves 30 days at most). DEOS terms: use at own risk, no restriction | A DEOS reader; the lakes would start with no history |
| **D. FLAG and no engine reader** (2) | Great East NH | R8 (the NH DES series names no datum); new reader | An NH DES reader and a datum check |
| | Wallowa OR | R8; OR WRD terms UNCLEAR (no terms page found); 1 complete year | A reader, terms, time |
| **E. Real problems** (4) | Salton Sea CA | R6: the newest value is 2026-12-10, 150 h old; daily values end 2026-09-22. The gauge may be winding down (a 2026 Pacific Institute page said it would stop) | Wait and re-check; don't bind a fading gauge |
| | Chicot AR | R1 1.8 km and R2: the CWMS series is at Ditch Bayou Dam on the outlet. NWPS LVGA4 (also on Ditch Bayou) agrees +0.04 ft. CBGA4 at Connerly Bayou reads +6.4 ft, so it is not the lake | Evidence that the dam reading is the lake side, or a gauge on the lake |
| | Lake Union WA | R1 4.0 km and R2: the series is the Ship Canal at the Ballard Locks. R5: Lake Union shares the pool held by the Locks with Lake Washington, which batch 2 already bound (live LWKW, history LWSC). R8: LOCAL (Locks) datum | A decision on shared-pool lakes (below) |
| | Dillon CO | R7 −42 ft: the reading is real, 20 ft below any mid-December since 2021 (the CO DWR elevation series starts 2021-07, 4 complete years). R8: no datum. New reader. The CO terms require a fixed State of Colorado disclaimer wherever the data is used | A drawdown decision, a reader, and a decision on the disclaimer |
| **Not run** (1) | Riffe WA | The NWD catalog marks the series PRIVATE. It was not fetched, as pre-registered | Michael's access decision |

Comparison with the 2026-11-28 R1–R9 pack, which also ran 5 of these lakes:
- Eagle Nest, Georgetown and West Grand: same results as then.
- **Salton Sea** was MACHINE_VERIFIED then and fails R6 now.
- **Great Salt Lake:** that run read the north arm (10010100, R1 FLAG). This one reads the south arm at Saltair (10010000), the level usually quoted. The arms read 0.6 ft apart today, so the binding should name one arm.

## Per lake

Level = the newest reading. Median = the 30-day median. Full pool = the directory value. History = complete years in the engine reader's series.

| Lake | Source (engine provider) | Level ft (time) | Median − full pool | History | Status |
|---|---|---|---|---|---|
| Pymatuning Reservoir PA | USGS 03100500, 00062 (usgs; history `iv` stat) | 1006.63 (12-15 18:45Z) | −2.0 | SUFFICIENT 12 (from 2008 iv) | FLAG R8 |
| Eagle Nest Lake NM | USGS 07205500, 62614 NGVD29 (usgs) | 8160.04 | none | SUFFICIENT 6 | FLAG R7 |
| Georgetown Lake MT | USGS 12325000, 62615 NAVD88 (usgs) | 6429.08 | none | SUFFICIENT 12 | FLAG R3, R7 |
| Great Salt Lake UT | USGS 10010000, 62614 NGVD29 (usgs) | 4190.60 | −9.6 | SUFFICIENT 36 | FLAG R1 |
| Salton Sea CA | USGS 10254005, 62614 NGVD29 (usgs) | −244.14 (12-10 17:45Z) | −8.1 | SUFFICIENT 38 | FAIL R6 |
| West Grand Lake ME | USGS 01018900, 62615 NAVD88 (usgs) | 296.16 | +37.0 | SUFFICIENT 15 | FAIL R7 (directory) |
| Chicot AR | CWMS MVK Ditch Bayou Dam.Elev.Inst.1Hour.0.DCP-rev, NGVD29 (cwms) | 104.18 | −6.1 | SUFFICIENT 12 | FAIL R1, R2 (R9 PASS LVGA4) |
| Lake Union WA | CWMS NWDP LWSC.Elev-Lake.Inst.15Minutes.0.IRIDIUM-REV, LOCAL (cwms; history LWSC.Elev-Lake.Ave.1Hour.1Hour.IRIDIUM-REV, agrees within 0.015 ft) | 20.02 | +4.0 | SUFFICIENT 17 | FAIL R1, R2; FLAG R5, R8 |
| Mansfield Hollow Lake CT | CWMS NAE MHD.Elev.Inst.15Minutes.0.DCP-rev (cwms) | 214.08 | +2.7 | SUFFICIENT 17 | FLAG R8 |
| Marion Reservoir KS | CWMS SWT MARI.Elev.Inst.1Hour.0.Ccp-Rev, NAVD88 (cwms) | 1350.45 | −0.2 | SUFFICIENT 10 | FAIL R1 (outline); copy PASS MLBK1 |
| Lake Lillinonah CT | NWPS LLIC3 HPIRZ, daily (nwps; HADS HP) | 196.88 | −3.1 | SUFFICIENT 9 | FLAG R8 |
| Lake Thompson SD | NWPS TMPS2 HLIRG, NAVD88 (nwps; HADS **HL**) | 1687.26 | −41.7 | SUFFICIENT 5 | FAIL R7 (directory) |
| Becks Pond DE | DEOS DBCK NAVD88 (new) | 32.02 | +7.1 | NONE | MACHINE_VERIFIED |
| Concord Pond DE | DEOS DCON NAVD88 (new) | 7.76 | +0.1 | NONE | MACHINE_VERIFIED |
| Griffith Lake DE | DEOS DGRF NAVD88 (new) | 20.12 | +0.0 | NONE | MACHINE_VERIFIED |
| Records Pond DE | DEOS DREC NAVD88 (new) | 7.71 | +0.2 | NONE | MACHINE_VERIFIED |
| Red Mill Pond DE | DEOS DRDM NAVD88 (new) | 5.99 | +1.3 | NONE | MACHINE_VERIFIED |
| Trap Pond DE | DEOS DTRP NAVD88 (new) | 31.73 | +0.3 | NONE | MACHINE_VERIFIED |
| Wagamons Pond DE | DEOS DWAG NAVD88 (new) | 7.24 | +0.8 | NONE | MACHINE_VERIFIED |
| Dillon Reservoir CO | CO DWR DILRESCO ELEV hourly (new) | 8973.69 (12-15 07:00Z) | −42.0 | LIMITED 4 | FAIL R7; FLAG R8 |
| Great East Lake NH | NH DES GELNH PELV hourly (new) | 571.69 | −15.9 | SUFFICIENT 10 | FLAG R8 |
| Wallowa Lake OR | OR WRD 13326000 stage-as-elevation (new) | 4365.37 | −6.5 | INSUFFICIENT 1 | FLAG R8; terms UNCLEAR |
| Riffe Lake WA | NWD MOS.Elev-Forebay (new) | not fetched | | | NOT RUN |

Every other rule passed; the per-rule evidence text is in `out/review.json`.

## Corrections to the 194-lake report (same PR)

- **Marion Reservoir KS:** its outline area (0.565 km²) belongs to Marion County Lake. The real reservoir is about 25 km², so its satellite class is LIKELY, not MARGINAL. This does not change any count in the score-effect scenarios.
- **Mansfield Hollow CT and Marion KS:** the plan and flood pool that the score simulation assumed are now confirmed from CWMS location levels.
  - Mansfield Hollow publishes Top of Normal and Top of Flood.
  - Marion publishes Top of Conservation and Top of Flood.

  These two are still the only additions that would raise the uncapped score.

## Decisions for Michael (batched)

1. **Group A (6 lakes):** may a reviewer clear the FLAGs? Each needs one check:
   - Pymatuning, Mansfield Hollow and Lillinonah: the datum.
   - Eagle Nest and Georgetown: a full pool value.
   - Georgetown: also the USGS site type.
   - Great Salt Lake: an outline and the arm.

   Then they would go into an accepted batch 3, in a separate PR that needs your yes.
2. **Group B (3 lakes):** fix the directory full pool for West Grand and Lake Thompson, and the outline and NID for Marion, then re-run.
   The directory is a public-contract data change, so it needs your approval.
3. **New readers:** DEOS (7 lakes, no history), NH DES (1), CO DWR (1, and the CO terms need a customer-visible disclaimer), OR WRD (1, terms unclear).
   Each reader is engine work and should be planned as its own task.
4. **Shared pools:** should Lake Union carry Lake Washington's level (one pool, two directory lakes), as Kentucky Lake KY/TN and Lake Oahe ND/SD already do?
5. **Riffe:** whether to read a series the NWD catalog marks PRIVATE.
6. **Salton Sea, Chicot, Dillon:** keep held (recommended) until the gauge recovers, a lake-side gauge is found, or you decide on drawdown lakes.

## Not done

- No binding record, accepted list, customer list or release.
- No reader code.
- No directory or outline change.
- No post on Sector_Ops.
- No source that needs a login.
- Riffe was not fetched.
