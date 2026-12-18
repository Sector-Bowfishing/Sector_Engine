# Lake Brain: batch 3 binding check for the 23 gauge lakes (draft, 2026-12-16)

> **Independent review, 2026-12-17: changes needed; all findings are now answered in the text.** Findings 4–10 are in "Caveats from the
> review" below. Finding 1 (operating plans) is in "Corrections to the 194-lake report", and the 194-lake score tables were re-run. See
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
| **C. MACHINE_VERIFIED, but the engine has no reader** (7) | Becks, Concord, Griffith, Records, Red Mill, Trap, Wagamons ponds DE | A new UD DEOS reader is needed. History: NONE (the station page serves 30 days at most). DEOS terms: use at own risk, no restriction. **Becks Pond also meets a hard flag** (caveat 4) | A DEOS reader; the lakes would start with no history. Becks Pond also needs its full pool or level explained |
| **D. FLAG and no engine reader** (2) | Great East NH | R8 (the NH DES series names no datum); new reader; NH DES terms unconfirmed (caveat 3) | An NH DES reader, a datum check and confirmed terms |
| | Wallowa OR | R8; OR WRD terms UNCLEAR (no terms page found); 1 complete year | A reader, terms, time |
| **E. Real problems** (4) | Salton Sea CA | R6: the newest value is 2026-12-10, 150 h old; daily values end 2026-09-22. The gauge may be winding down (a 2026 Pacific Institute page said it would stop) | Wait and re-check; don't bind a fading gauge |
| | Chicot AR | R1 1.8 km and R2: the CWMS series is at Ditch Bayou Dam on the outlet. NWPS LVGA4 (also on Ditch Bayou) agrees +0.04 ft, but it is the same owner's gauge, not an independent one (caveat 2). CBGA4 at Connerly Bayou reads +6.4 ft, so it is not the lake | Evidence that the dam reading is the lake side, or a gauge on the lake |
| | Lake Union WA | R1 4.0 km and R2: the series is the Ship Canal at the Ballard Locks. R5: Lake Union shares the pool held by the Locks with Lake Washington, which batch 2 already bound (live LWKW, history LWSC). R8: LOCAL (Locks) datum | A decision on shared-pool lakes (below) |
| | Dillon CO | R7 −42 ft: the reading is real, 20 ft below any mid-December since 2021 (the CO DWR elevation series starts 2021-07, 4 complete years). R8: no datum. New reader. The CO terms require a fixed State of Colorado disclaimer wherever the data is used | A drawdown decision, a reader, and a decision on the disclaimer |
| **Not run** (1) | Riffe WA | The NWD catalog marks the series PRIVATE. It was not fetched, as pre-registered | Michael's access decision |

Comparison with the 2026-11-28 R1–R9 pack, which also ran 5 of these lakes:
- Eagle Nest, Georgetown and West Grand: same results as then.
- **Salton Sea** was MACHINE_VERIFIED then and fails R6 now.
- **Great Salt Lake:** that run read the north arm (10010100, R1 FLAG). This one reads the south arm at Saltair (10010000), the level usually quoted. The arms read 0.6 ft apart today, so the binding should name one arm.

## Per lake

Level = the newest reading. Its time is shown only where the value is old (for Lillinonah see "Group A flag clearing"); every other lake that was fetched passed R6, and the
exact times are in `out/review.json`. Median = the 30-day median. Full pool = the directory value. History = complete years in the engine reader's series.

| Lake | Source (engine provider) | Level ft (time) | Median − full pool | History | Status |
|---|---|---|---|---|---|
| Pymatuning Reservoir PA | USGS 03100500, 00062 (usgs; history `iv` stat) | 1006.63 (12-15 18:45Z) | −2.0 | SUFFICIENT 12 (from 2008 iv) | FLAG R8 |
| Eagle Nest Lake NM | USGS 07205500, 62614 NGVD29 (usgs) | 8160.04 | none | SUFFICIENT 6 | FLAG R7 |
| Georgetown Lake MT | USGS 12325000, 62615 NAVD88 (usgs) | 6429.08 | none | SUFFICIENT 12 | FLAG R3, R7 |
| Great Salt Lake UT | USGS 10010000, 62614 NGVD29 (usgs) | 4190.60 | −9.6 | SUFFICIENT 36 | FLAG R1 |
| Salton Sea CA | USGS 10254005, 62614 NGVD29 (usgs) | −244.14 (12-10 17:45Z) | −8.1 | SUFFICIENT 38 | FAIL R6 |
| West Grand Lake ME | USGS 01018900, 62615 NAVD88 (usgs) | 296.16 | +37.0 | SUFFICIENT 15 | FAIL R7 (directory) |
| Chicot AR | CWMS MVK Ditch Bayou Dam.Elev.Inst.1Hour.0.DCP-rev, NGVD29 (cwms) | 104.18 | −6.1 | SUFFICIENT 12 | FAIL R1, R2 (R9 PASS LVGA4 as registered; not independent, caveat 2) |
| Lake Union WA | CWMS NWDP LWSC.Elev-Lake.Inst.15Minutes.0.IRIDIUM-REV, LOCAL (cwms; history LWSC.Elev-Lake.Ave.1Hour.1Hour.IRIDIUM-REV, agrees within 0.015 ft) | 20.02 | +4.0 | SUFFICIENT 17 | FAIL R1, R2; FLAG R5, R8 |
| Mansfield Hollow Lake CT | CWMS NAE MHD.Elev.Inst.15Minutes.0.DCP-rev (cwms) | 214.08 | +2.7 | SUFFICIENT 17 | FLAG R8 |
| Marion Reservoir KS | CWMS SWT MARI.Elev.Inst.1Hour.0.Ccp-Rev, NAVD88 (cwms) | 1350.45 | −0.2 | SUFFICIENT 10 | FAIL R1 (outline); copy PASS MLBK1 |
| Lake Lillinonah CT | NWPS LLIC3 HPIRZ, daily (nwps; HADS HP) | 196.88 | −3.1 | SUFFICIENT 9 | FLAG R8 |
| Lake Thompson SD | NWPS TMPS2 HLIRG, NAVD88 (nwps; HADS **HL**) | 1687.26 | −41.7 | SUFFICIENT 5 | FAIL R7 (directory) |
| Becks Pond DE | DEOS DBCK NAVD88 (new) | 32.02 | +7.1 | NONE | MACHINE_VERIFIED; hard flag (caveat 4) |
| Concord Pond DE | DEOS DCON NAVD88 (new) | 7.76 | +0.1 | NONE | MACHINE_VERIFIED |
| Griffith Lake DE | DEOS DGRF NAVD88 (new) | 20.12 | +0.0 | NONE | MACHINE_VERIFIED |
| Records Pond DE | DEOS DREC NAVD88 (new) | 7.71 | +0.2 | NONE | MACHINE_VERIFIED |
| Red Mill Pond DE | DEOS DRDM NAVD88 (new) | 5.99 | +1.3 | NONE | MACHINE_VERIFIED |
| Trap Pond DE | DEOS DTRP NAVD88 (new) | 31.73 | +0.3 | NONE | MACHINE_VERIFIED |
| Wagamons Pond DE | DEOS DWAG NAVD88 (new) | 7.24 | +0.8 | NONE | MACHINE_VERIFIED |
| Dillon Reservoir CO | CO DWR DILRESCO ELEV hourly (new) | not shown (terms) | −42.0 | LIMITED 4 | FAIL R7; FLAG R8 |
| Great East Lake NH | NH DES GELNH PELV hourly (new) | not shown (terms) | −15.9 | SUFFICIENT 10 | FLAG R8; terms unconfirmed (caveat 3) |
| Wallowa Lake OR | OR WRD 13326000 stage-as-elevation (new) | not shown (terms) | −6.5 | INSUFFICIENT 1 | FLAG R8; terms UNCLEAR |
| Riffe Lake WA | NWD MOS.Elev-Forebay (cwms, office NWDP; access decision) | not fetched | | | NOT RUN |

Every other rule passed; the per-rule evidence text is in `out/review.json`.

## Caveats from the review (findings 4–10, added 2026-12-17)

Added from the repository and the two sibling drafts (#327, #328) only. No provider was contacted and no rule result was re-computed.

1. **Riffe WA (finding 4).** No new reader should be needed: the engine's CWMS reader already reads the NWDP office (Lake Washington). What is
   missing is the access decision. #327 also lists USGS 14234800 in NGVD29 (62614, daily from 1973-10-01), 15 m from the outline, but its last
   value is 2026-08-24, so it would fail R6 today.
2. **Chicot AR (finding 7).** #328 gives LVGA4 the owner CEMVK1 (Corps, Vicksburg), the same district as the CWMS series. The +0.04 ft agreement
   is therefore a copy check, not an independent R9. #328 also puts LVGA4 274 m from the outline. That is a lead for a lake-side gauge, but
   the series is stage (HGIRG) and the station is on Ditch Bayou, so it does not clear R1 or R2 by itself.
3. **Great East Lake NH (finding 8).** NH DES terms are unconfirmed (#328: "terms silent"). The review protocol (§1) already holds Lake
   Winnipesaukee NH for this reason, so the same hold applies here.
4. **Becks Pond DE (finding 9).** It passes R7 (+7.1 ft is inside −25..+8), but the protocol's recommendation step (§3) sets a hard flag when a
   level is more than 3 ft above full pool with no independent source. The directory full pool (24.5 ft, low confidence) may be what is wrong.
   Unless `out/review.json` holds an independent source for them, the same step also affects:
   - **The other six DEOS ponds:** they pass R1–R8, but each has two smaller concerns (no history, a low-confidence full pool), so the
     protocol's hint would be FLAG for all seven.
   - **Mansfield Hollow CT:** the newest reading is +4.1 ft above a low-confidence full pool (210.0 ft). Clearing R8 would not clear this.
   - **Great East Lake NH** (−15.9 ft; 10 ft or more from full pool is a hard flag) and **Lake Union WA** (+4.0 ft; it already fails R1 and R2).
5. **R8 is stricter here than in accepted batches 1 and 2 (finding 5).** Those accepted series with no named datum: USGS 00062 at Lake Greenwood SC
   and NWPS HPIRZ at Burton GA. Pymatuning, Lillinonah and Mansfield Hollow were held on R8 alone among R1–R9. The first two have since been cleared on
   that precedent; Mansfield Hollow stays held (see "Group A flag clearing").
6. **Lake Lillinonah CT (finding 6).** #328 shows no observation for LLIC3 because it read only the NWPS summary field. The series the engine
   reads was live (see "Group A flag clearing").
7. **Operator terms (finding 10)** concern the 26 "needs work" lakes, not these 23. See section 1 of the 194-lake report.

## Corrections to the 194-lake report (same PR)

- **Marion Reservoir KS:** its outline area (0.565 km²) belongs to Marion County Lake. The real reservoir is about 25 km², so its satellite class is LIKELY, not MARGINAL. This does not change any count in the score-effect scenarios.
- **Mansfield Hollow CT and Marion KS (corrected 2026-12-17 after review finding 1):** the plan and flood pool that the first score simulation assumed are **not** both shown. `LAKE_BRAIN_INTEGRATION.md` ("Operator plan evidence") needs a zone with a top and a bottom, and a flood-pool bottom is "Bottom of Flood*" or, as at Beltzville, "Top of Conservation".
  - Mansfield Hollow (`raw/cwms/MHD_levels.json` and `MHD_location.json` of `binding-batch3-flags-2026-12-17`): every pool level is published as stage (`MHD.Stage-Pool.Inst.0.*`, plus storage and a channel-capacity flow), none in elevation; the location elevation is 195.01 ft. Top of Normal is a constant 211.51 ft, Top of Flood 257.01. Bottom of Normal is seasonal and stepped: 210.01 ft Nov–Apr, 213.51 in May, 211.51 Jun–Oct. So the "zone" has a bottom below its top only from November to April; in May it is inverted and from June to October it has zero width. A reader would also have to convert stage to elevation; no committed binding uses a Stage-Pool level. No flood-pool bottom: Top of Normal is only ever a zone top in the committed bindings. (The research README's "Nov–Mar" for the winter value is corrected here.)
  - Marion: Top of Conservation and Top of Flood. Top of Conservation can be the flood-pool bottom; no zone bottom was found, so no plan. (Not re-fetched: a direct CWMS read was refused in the re-run session.)

  The re-run scores Marion as a flood pool only (+0.5 × 1000, the one addition that raises the uncapped value) and Mansfield Hollow with neither (−1.2). If the part-year stage zone were accepted as a plan anyway, Mansfield Hollow would raise it too (+2.2); no scenario changes at one decimal.

## Decisions for Michael (batched)

1. **Group A (6 lakes):** Michael answered "Yes, clear the 6" (chat, 2026-12-17). The result is in "Group A flag clearing" below:
   Pymatuning, Lillinonah and Great Salt Lake are ready for batch 3; Mansfield Hollow, Eagle Nest and Georgetown stay held.
   Putting the three into an accepted batch 3 is a separate PR that needs your yes.
2. **Group B (3 lakes):** fix the directory full pool for West Grand and Lake Thompson, and the outline and NID for Marion, then re-run.
   The directory is a public-contract data change, so it needs your approval.
3. **New readers:** DEOS (7 lakes, no history; Becks Pond also has a hard flag), NH DES (1, terms unconfirmed), CO DWR (1, and the CO terms need a customer-visible disclaimer), OR WRD (1, terms unclear).
   Each reader is engine work and should be planned as its own task.
4. **Shared pools:** should Lake Union carry Lake Washington's level (one pool, two directory lakes), as Kentucky Lake KY/TN and Lake Oahe ND/SD already do?
5. **Riffe:** whether to read a series the NWD catalog marks PRIVATE.
6. **Salton Sea, Chicot, Dillon:** keep held (recommended) until the gauge recovers, a lake-side gauge is found, or you decide on drawdown lakes.

## Group A flag clearing (2026-12-17)

Michael, chat 2026-12-17: "Yes, clear the 6". Same approval and limits; draft only, nothing accepted. Evidence:
`SectorResearch/lake-brain/research/binding-batch3-flags-2026-12-17/` (rules pre-registered and hashed at 05:48:07Z before any fetch;
65 public requests 05:48-06:07Z; facts in `EVIDENCE.md`; closeout `closeouts/2026-12-17-binding-batch3-flags.md`). The evidence gatherer and a
separate review agent each gave verdicts; the reviewer did not see the gatherer's, and where they differ the stricter stands.

| Lake | Flag | Verdict | Outcome |
|---|---|---|---|
| Pymatuning Reservoir PA | R8 datum | CLEARED on precedent (USGS 00062 series were accepted before). USGS Water-Data Report 2001: "Datum of gage is sea level", spillway crest 1,008.0 ft; 30-day median 1006.00 (-2.0 ft) | **Ready**, after an R6 re-check: the gauge has sent nothing since 2026-12-15T18:45Z (36 h at 06:07Z; R6 fails at 72 h) |
| Lake Lillinonah CT | R8 datum; liveness (review finding 6) | CLEARED on precedent (NWPS HPIRZ was accepted on 6 batch-2 and 13 batch-1 rows). FirstLight's summer range is 195.5-200 ft (no datum); median 196.88. Live: the `/stageflow` series the engine reads has a value 19 h old and 29 of 30 days; the NWPS summary field says `obs_not_current`, which is what a summary-only read sees | **Ready** |
| Great Salt Lake UT | R1 outline; arm | CLEARED: gauge 10010000 is inside the USGS NHD "Great Salt Lake" polygon. Arm: USGS keeps the lake's record (1847-) on 10010000, the south arm; its record low 4188.5 (2022-11-07) is the published one. North arm 10010100 reads 0.4 ft lower (30-day medians) and stays a note | **Ready** |
| Mansfield Hollow Lake CT | R8 datum | KEPT (reviewer; the gatherer had cleared it on CWMS precedent). No source that could be read names the datum. The Corps' own CWMS levels give Top of Normal 211.51 and Top of Flood 257.01 ft, which match "211.5 ft NGVD" and spillway crest "257" in a 1983 Corps report that refused automated reads (DTIC ADA127543) | Held. A person can open that report; if it says NGVD, R8 clears |
| Eagle Nest Lake NM | R7 full pool | Not cleared. NM State Parks (2022 draft park plan): "maximum Lake level is 8,199 feet", "normal pool elevation is approximately 8,167 feet", no datum. The median 8159.97 is -39.0 ft from 8,199 and -7.0 ft from 8,167. The storage record (51,230 acre-ft at the 2019 high, record 81,360) puts full pool well above 8,181 | Held. Which figure is the full pool, and its datum, need the dam record (NM OSE / ISC) |
| Georgetown Lake MT | R3 site type; R7 full pool | R3 CLEARED: the site records only lake-surface elevation 62615, no discharge. R7 KEPT: no agency full pool found; only a non-agency 6430.4 ft NAVD88 (the series' record high is 6430.38) | Held until Montana DNRC or the dam owner gives a full pool |

Corrections found in review and recorded in the research README: batch 2 has 6 NWPS HPIRZ rows, not 8; the CWMS Bottom of Normal at MHD is
seasonal (210.01 ft in winter, 213.51 from 1 May); the R8 carried by accepted 00062 and HPIRZ rows comes from the earlier research waves, so
"cleared on precedent" is a lower basis than a named datum. This answers review finding 5 (R8 here was stricter than in batches 1 and 2) for
Pymatuning and Lillinonah, and finding 6 (Lillinonah's live value). Any full pool found here is evidence only; the directory is unchanged.

## Not done

- No binding record, accepted list, customer list or release.
- No reader code.
- No directory or outline change.
- No post on Sector_Ops.
- No accepted batch 3: the three ready lakes need Michael's yes for that PR.
- No source that needs a login.
- Riffe was not fetched.
