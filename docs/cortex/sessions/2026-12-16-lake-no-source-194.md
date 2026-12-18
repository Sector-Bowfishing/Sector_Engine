# Session record: public level sources for the 194 no-source lakes (draft, 2026-12-16)

Standards: Rehtac Cortex 3.1.6 @ a785035 (clean), pack sector/engine

## Request and authority
Michael, session chat 2026-12-16: "Same approval and limits. Take the 194 lakes that have no level source and look for any public source: satellite altimetry (like SWOT), or local agencies. Report which lakes could be covered and which of them would lower the Lake score under the current rule. Draft only." The approval is Owner approval (Michael, 2026-12-16 ~22:15Z), Sector_Ops #51 comment 7787510262: all-lakes Lake level research, public no-permission read-only sources, Mac mini compute, draft PRs; not approved: any customer-visible change, score, rubric or validation-status change, accepting bindings, rules, IAM, spend, deletion, anything on the MacBook Pro. This session ran on the Mac mini.

## Repository state
Main checkout `/Users/mcather/Sector/Sector_Engine` was on another session's branch `cortex/lake-usgs-sites-2026-12-16` (one untracked file); not touched. Parallel Lake sessions the same day: `research/lake-agency-feeds-2026-12-16` (no commits yet), `cortex/lake-usgs-level-inventory-2026-12-16` (USGS-only inventory of all 648 lakes, method ULI-2026-12-16.1). This work is the non-USGS and satellite side for the 194 and does not duplicate the USGS inventory. Work branch `research/lake-no-source-194-2026-12-16` from `origin/main` `b66fcca3`, new worktree `/Users/mcather/Desktop/Development/Worktrees/Sector_Engine/lake-no-source-194-2026-12-16`, registered ACTIVE (DEV-01).

## Routing
Task router rows: Lake Brain (lake.md LC-01…LC-14), Sector research (research.md), Scoring (scoring.md SC-09…SC-15). Read: Core, PROJECT.md, brain-architecture.md, ROUTER.md, lake.md, scoring.md, research.md §1–§6, the closeout template. Engine sources read: `scoring.py` (`score_lake`), `score_brains.py` (`fetch_facts`), `lake-brain-score-v1.json`, `SCORING.md`, `LakeBrainContract.swift`, `LakeBrainRunner.swift` (scope, `lakePaths`), `LakeLevelBaseline.swift`, `LAKE_BRAIN_INTEGRATION.md`, the bindings and eligible list. Drift: 706 files changed since the snapshot; none of the locations used here was relied on from navigation.

## Observed
| Item | Value | Evidence |
|---|---|---|
| The 194 | part 2 of `batch2_per_lake.csv` (44 YES, 37 PARTIAL, 113 NO on 2026-11-22) | Sector_Ops #51 comment 7074433014; research folder `binding-batch2-2026-11-22` |
| Still unbound | 194 of 194 (none in the 294 reviewed) | `customer_lake_level_eligible.json` |
| Directory | 648 | `brains/moon/runtime/knowledge/lakes-directory.json` |
| Published Lake score | 5.0, COMPUTED lake-brain-score-v1, validation NOT_VALIDATED | Sector_Ops #51 comment 7759074809 (readiness JSON, checked 2026-12-16) |
| Profiled for the score | lakes with a Lake slot in `/lakeFleet`; Pulse runs scope `pilots` = reviewed lakes only | `score_brains.py:51`, `LakeBrainRunner.swift:333-338` |
| Satellite has no source class | `LevelSourceCapability` has no satellite value; `OBSERVED` = operator pool or on-lake gauge | `LakeBrainContract.swift:42-60` |
| Complete year | ≥ 329 days with data | `LakeLevelBaseline.swift:36` |

## Work
- Six read-only searches (web tools only; `curl` was refused by the session's permission settings and not retried): satellite altimetry for all 194; local agencies for the 150 NO/PARTIAL lakes in five regions.
- `code/classify.py` (research folder): per-lake gauge class (judgements written in the file), SWOT feasibility by outline area, nadir matches.
- `code/score_effect.py`: calls the Engine's `score_lake` on the reviewed fleet rebuilt from committed bindings, per lake and per scenario; a sensitivity table for the one assumed fact (share of OBSERVED states).
- Report: `docs/brains/LAKE_BRAIN_NO_SOURCE_194_2026-12-16.md`.

## Findings
| Finding | Status | Evidence |
|---|---|---|
| 23 lakes have a gauge-grade public source (new since November: Pymatuning PA, USGS 03100500) | PASS (as research leads; binding review not run) | report §1–§2; `analysis/per_lake.csv` |
| 26 have a live source that needs work or an owner decision | PARTIAL | same |
| 140 have only a satellite option; SWOT cannot be bound under the current contract | FAIL against the contract as written (decision for Michael) | `LakeBrainContract.swift:42-60`; report §3 |
| 5 have nothing public | — | report §1 |
| Published score under the current rule | 5.0 in scenarios A, B, D at any observed share; C (all 189) drops to 4.9 if ≥ 5 % of today's states are not OBSERVED (superseded by part 4) | `analysis/score_effect.json`, `analysis/sensitivity.txt` |
| Per-lake uncapped effect | 187 of 189 lower it; Mansfield Hollow CT and Marion KS raise it if their Corps plan and flood pool are confirmed (superseded by part 4: 188 of 189, only Marion raises it) | `analysis/score_effect.json` |
| Uncapped baseline | 6.3 (estimate from committed bindings, trend share assumed 100 %) | NOT_VERIFIED against production (no production read) |

## Verification
- `score_effect.py` baseline reproduces the published 5.0 (value) with the Engine's own scorer.
- `lake-audit --repo .` (standing Lake check): exit 0; 23 capabilities, release NOT_ELIGIBLE 22, ELIGIBLE_PENDING_OWNER_APPROVAL 1 (LB-14); coverage block still the dated 2026-10-27 observation (gap CG-3.1-35).
- `research-check --repo .`: 85 findings before and after, all pre-existing (MAC_LOCAL_RUNTIME_PATH and similar); none in files of this change. `research-check --closeout`: see below.
- `worktree-check`: this worktree KEEP_ACTIVE (registered); 19 REMOVABLE_MERGED unregistered worktrees of other sessions left for the owner (DEV-04).
- Security (SEC-01/02): the report contains public agency station ids, public URLs and lake names already in the repository; no secrets, no machine paths in code, no private records. `data-check` not run: no data path, reader, writer or schema changed.
- No Engine code changed, so no Engine test run is needed for this change.

## Decisions for Michael (batched)
1. Binding review (batch-3 draft) for the 23 gauge-grade lakes; reader work for DEOS, CO DWR, NH DES, OR WRD; Riffe access decision.
2. Whether Lake may carry satellite (SWOT) readings, under which source class and state kind; if yes, a Hydroweb.next or Earthdata account for the PLD lookup (account creation is Michael's).
3. Score rule: wider honest coverage lowers the uncapped Lake score under `lake-brain-score-v1` (open gap CG-2.8-4); a new rubric version is Michael's call.
4. Access and terms for the operator pages and dashboards listed in report §5.
5. Directory data corrections (Lake Thompson, Becks Pond, Great East, Marion).
6. Removal of 19 REMOVABLE_MERGED unregistered worktrees of other sessions (DEV-04).

## Not done (gated or out of scope)
No binding, accepted list, generated bindings, knowledge release, score, rubric, validation status, Firebase or production read or write, account, terms acceptance, merge or customer change. No post on Sector_Ops (the request was "draft only").

## Records
Closeout: `SectorResearch/lake-brain/closeouts/2026-12-16-no-source-194.md`. Cortex gaps: CG-3.1-34 (satellite source policy), CG-3.1-35 (stale `lake-audit` coverage). No navigation refresh: nothing here relied on a navigation location.

## Part 2: batch 3 binding check of the 23 gauge lakes (draft)

**Request.** Michael, in chat on 2026-12-16, answered "Yes, draft it" to "prepare the binding-review draft for the 23 gauge lakes". The approval and limits are the same as part 1 (Sector_Ops #51 comment 7787510262): drafts only.

**Routing.** Standards: `lake.md` LC-xx and `docs/brains/LAKE_BRAIN_BINDING_REVIEW_PROTOCOL.md` section 3. Method: the 2026-11-28 24-lake pack
(`research/level-binding-review-24-2026-11-28`). Batch 2 (`LAKE_BRAIN_ACCEPTED_BATCH2_2026-11-22.md`) supplied the format and the copy and spike checks. Engine readers were read for the history rules: `brains/lake/runtime/LakeBrain/LakeLevelFeedsFleet.swift` (`usgsDaily` stat `iv`, `hadsDaily` with a PE parameter) and `LakeSourceBindings.swift` (`Provider`).

**Work.**
- Pre-registration written and hashed before any fetch (sha256 `a4d62170…`, 23:16:11Z).
- Public GET only, from 23:17Z: USGS, CWMS, NWPS, IEM HADS, UD DEOS, CO DWR (anonymous), NH DES and OR WRD, plus the providers' terms pages. Riffe was not fetched (access decision).
- Analysis offline. Every response is in the research folder `binding-batch3-draft-2026-12-16`.
- Deviations are recorded in its README:
  - Pymatuning history comes from instantaneous values, which is the engine's `iv` stat.
  - Dillon history comes from the hourly series.
  - The R5 rival test was fixed: a full-name station match now beats partial matches.

**Result.** 0 candidates, 22 held, 1 not run.
- 6 lakes have FLAGs only, are read by the engine today and are on allowed terms.
- 3 lakes fail only because of wrong reference data: the directory full pool for West Grand and Lake Thompson, and the research outline for Marion (Marion County Lake).
- 7 DEOS ponds are MACHINE_VERIFIED but need a new reader and have no history.
- Great East and Wallowa have FLAGs and need new readers.
- 4 lakes have real problems: Salton Sea's gauge is stale, Chicot's gauge is on the outlet, Lake Union's gauge is at the Locks (a pool shared with Lake Washington), and Dillon is 42 ft down.

Plan and flood pool are confirmed from CWMS location levels for Mansfield Hollow and Marion (superseded by part 4). The part-1 report gained a section 7 with three corrections.

**Files.** `docs/brains/LAKE_BRAIN_BATCH3_BINDING_DRAFT_2026-12-16.md` (new); `docs/brains/LAKE_BRAIN_NO_SOURCE_194_2026-12-16.md` (section 7, and directory item 5). No code, data or bindings file changed.

**Decisions added for Michael.** These are listed in the batch-3 draft:
- clearing the group-A flags;
- the directory and outline fixes for the group-B lakes;
- four new readers (DEOS, NH DES, CO DWR with its customer-visible disclaimer, OR WRD);
- shared-pool lakes (Lake Union with Lake Washington);
- Riffe access;
- holding Salton Sea, Chicot and Dillon.

**Verification (part 2).**
- `research-check --repo`: 85 findings, identical to before (all pre-existing).
- `research-check --closeout` (`closeouts/2026-12-16-binding-batch3-draft.md`): 0 findings.
- `research-check --home`: 187 findings, none in the new folder.
- `lake-audit`: exit 0.
- `worktree-check`: this worktree is KEEP_ACTIVE/KEEP_DIRTY until this commit; 19 REMOVABLE_MERGED worktrees of other sessions are left for the owner.
- Manifest: item and task added; the diff against the earlier copy is additions only.
- No Engine code changed, so no test run is needed.

## Part 3 (2026-12-17): clearing the group-A flags

Standards: Rehtac Cortex 3.1.6 @ a785035 (clean), pack sector/engine

**Request.** Michael, chat 2026-12-17: "Yes, clear the 6", to "Should a reviewer clear the checks on the 6 closest lakes so they can go
into batch 3?". Same approval and limits (Sector_Ops #51 comment 7787510262); draft only.

**Routing.** Binding-review protocol R1-R9 as adapted for batch 3; the independent review of #325 (`2026-12-17-review-lake-no-source-194.md`,
pulled by fast-forward before starting) findings 5 and 6 bear on these lakes. Research home folder `binding-batch3-flags-2026-12-17`.

**Work.** Clearing rules pre-registered and hashed (05:48:07Z) before any fetch; 65 public requests (USGS, CWMS, NWPS, IEM HADS, USGS NHD,
agency and operator documents); a fact-only `EVIDENCE.md`; verdicts from the gatherer and, separately, from a review agent that did not see
them; the stricter stands.

**Result.** Ready for batch 3: Pymatuning PA (R8 cleared on precedent; re-check R6 first, the gauge has been silent since 2026-12-15T18:45Z),
Lake Lillinonah CT (R8 on precedent; live), Great Salt Lake UT (inside the NHD polygon; south arm). Held: Mansfield Hollow CT (R8: datum
named only in an unreadable 1983 Corps report), Eagle Nest NM (R7: 8,199 vs 8,167, no datum), Georgetown MT (R7: no agency full pool;
R3 cleared). Details in `docs/brains/LAKE_BRAIN_BATCH3_BINDING_DRAFT_2026-12-16.md`, "Group A flag clearing".

**Files.** `docs/brains/LAKE_BRAIN_BATCH3_BINDING_DRAFT_2026-12-16.md` (new section, decision 1, not-done). No code, data, directory or
bindings file changed.

**Decisions for Michael.** An accepted-batch-3 PR for the three ready lakes (changes the reviewed set and so the customer list, gated by
release approval); a person opening DTIC ADA127543 for Mansfield Hollow; dam records for the Eagle Nest and Georgetown full pools.

**Verification (part 3).**
- `research-check --repo`: 85 findings, unchanged. `--closeout` (`closeouts/2026-12-17-binding-batch3-flags.md`): 0. `--home`: none in the new folder.
- `lake-audit`: exit 0.
- Manifest: item `binding-batch3-flags-2026-12-17` (sha256-tree-v1 f43cab40…4235, 89 files) and task added; diff additions only.
- No Engine code changed, so no tests.

## Part 4 (2026-12-17): score tables re-run after the review (Mac mini helper)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean; pin a785035, HEAD differs, noted only), pack sector/engine

**Request.** The approved-work runner's asks on Sector_Ops #51 (7793210184 onward): re-run the #325 score tables (review findings 1–3).
Same approval and limits (#51 comment 7787510262); draft only. Done by the hourly Mac mini helper; the branch had been idle since 06:10Z.
Start note #51 7812210161.

**Work.** Corrections pre-registered and hashed (16:10Z) before re-computation, in research folder `no-source-194-rerun-2026-12-17`:
history from the batch 3 table (Chicot 12, Lillinonah 9, Lake Thompson 5, West Grand 15 → SUFFICIENT; Dillon 4 → LIMITED); no operator plan
at Mansfield Hollow or Marion; Marion keeps a flood pool (Top of Conservation is a flood-pool bottom in committed bindings, e.g. Beltzville;
Top of Normal is only ever a zone top). The re-run script is the first-run script plus an overrides file; without overrides it gives the first run's
numbers (the JSON gains one empty `overridesApplied` key). Scorer and its inputs are identical at b66fcca3 and main db743325.

**Result.** 188 of 189 additions lower the uncapped value (Marion +0.5 × 1000 the only riser; Mansfield Hollow −1.2). A 6.3 (6.2 if Riffe has
no history), B 6.5, C 5.0 (4.987); C publishes 5.0 down to 93 % `OBSERVED` and 4.9 from about 92.5 % (scorer, not the exact value). Agrees with the review's own
recomputation. Today's published 5.0 is unaffected.

**Deviation.** The registered CWMS read was refused (curl blocked; web fetch HTTP 406), so the overlay stood. Part 3's `MHD_levels.json`
shows a seasonal Bottom of Normal at Mansfield Hollow in pool stage only; reported as a labelled variant (+2.2 × 1000 if accepted as a plan),
not applied.

**Files.** `docs/brains/LAKE_BRAIN_NO_SOURCE_194_2026-12-16.md` (header note, section 1, section 4 tables and sensitivity, section 7, the
"operator plan or flood pool" wording), `docs/brains/LAKE_BRAIN_BATCH3_BINDING_DRAFT_2026-12-16.md` (header note, finding 1 correction),
new `docs/brains/LAKE_BRAIN_NO_SOURCE_194_GROUPS_2026-12-17.csv` (finding 3: the 194 with group, simulated facts and effect).

**Not done here.** Review findings 4–10 and the LOW items other than the "or flood pool" wording and the 97 % figure; gap renumbering at merge.

**Verification (part 4).**
- `research-check --closeout` (`closeouts/2026-12-17-no-source-194-rerun.md`): 0. `--repo`: 85, unchanged. `--home`: none in the new folder.
- `lake-audit`: exit 0. Manifest: item and task `no-source-194-rerun-2026-12-17` added; diff additions only; the first item's tree hash still matches.
- No Engine code changed, so no tests.

**Independent review of part 4** (separate agent, round 1): CHANGES NEEDED. It reproduced every output byte for byte and found the scoring
logic unchanged. Fixed: C's 4.9 threshold is about 92.5 % `OBSERVED` by the scorer (the earlier 94 % came from the unrounded value);
Mansfield Hollow's levels are all pool stage and its Bottom of Normal (210.01 Nov–Apr, 213.51 May, 211.51 Jun–Oct) makes a zone only
from November to April; Marion's satellite class in the group CSV is LIKELY (the reports' own outline correction); the scenario caption
points at the re-run; "exactly" softened; a pointer to the still-open findings 4–10; A's uncapped is 6.2 at 99 % `OBSERVED` and below.

**Round 2** (separate agent): all seven fixes confirmed; minor CHANGES NEEDED, fixed: A rounds to 6.3 with up to one state not observed
(6.2 from two, 99.3 %); thresholds recorded per state in `no-source-194-rerun-2026-12-17/sweep_by_state.txt`; MHD's channel-capacity
flow level named. `research-check --closeout`: 0.

## Part 5 (2026-12-17): review findings 4–10 and the LOW items (approved-work runner, cloud)

Standards: the Cortex tooling is not available in this cloud session (`CORTEX_HOME` unset); the repository's CLAUDE.md was followed.

**Request.** The rest of the independent review of #325, left open by part 4. Same approval and limits (#51 comment 7787510262); draft only.

**Work.** Text only. Each finding was checked against this repository (bindings, review protocol, full-pool table, Vegetation knowledge file,
the group CSV) and the drafts #327 (`ec5dd6c3`) and #328 (`f3adb7b1`). No provider was contacted, no score or rule was re-run, and nothing
held on the Mac mini was read.

| Finding | Answer |
|---|---|
| 4 Riffe | USGS 14234800 named in both reports; reader is the existing CWMS one (NWDP); group CSV label changed to match (no score input changed) |
| 5 R8 stricter | Stated, with the two precedents |
| 6 Lillinonah, times | Already live in part 3; the table header now says where the times are |
| 7 Chicot | R9 marked not independent; LVGA4 recorded as a lead, with its limits |
| 8 Great East | Terms hold added |
| 9 Becks Pond | Hard flag added; the other DEOS ponds, Mansfield Hollow, Great East and Lake Union are covered in the same caveat |
| 10 Operator terms | Four operators moved to "permission needed"; 9 of the 26 lakes |
| LOW | Nadir count 11 of the 140; Burt Lake R5; Pymatuning "new" scoped; Marion area in the Vegetation file added to the fix list |

The LOW notes on "97 %" and "never moves" were already answered by the part 4 tables.

**Gap renumbering, done at merge (2026-12-18, approved-work runner).** CG-3.1-29 was also used by #324, #327 and #328, and CG-3.1-30 by #327 and
#328. This PR's gaps are now CG-3.1-34 and CG-3.1-35.

**Not done.** Scenario B without the 9 lakes was not scored.

**Independent review of part 5** (separate agent, round 1, `db71b817`): CHANGES NEEDED, text only; it confirmed the scope and the facts above.
All eight findings are fixed. The main ones: "6 of 7 DEOS ponds are clean" was an overclaim, and the hard flag also catches Mansfield Hollow.
