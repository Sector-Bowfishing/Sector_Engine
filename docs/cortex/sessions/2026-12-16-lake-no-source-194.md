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
| Published score under the current rule | 5.0 in scenarios A, B, D at any observed share; C (all 189) drops to 4.9 if ≥ 5 % of today's states are not OBSERVED | `analysis/score_effect.json`, `analysis/sensitivity.txt` |
| Per-lake uncapped effect | 187 of 189 lower it; Mansfield Hollow CT and Marion KS raise it if their Corps plan and flood pool are confirmed | `analysis/score_effect.json` |
| Uncapped baseline | 6.3 (estimate from committed bindings, trend share assumed 100 %) | NOT_VERIFIED against production (no production read) |

## Verification
- `score_effect.py` baseline reproduces the published 5.0 (value) with the Engine's own scorer.
- `lake-audit --repo .` (standing Lake check): exit 0; 23 capabilities, release NOT_ELIGIBLE 22, ELIGIBLE_PENDING_OWNER_APPROVAL 1 (LB-14); coverage block still the dated 2026-10-27 observation (gap CG-3.1-30).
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
Closeout: `SectorResearch/lake-brain/closeouts/2026-12-16-no-source-194.md`. Cortex gaps: CG-3.1-29 (satellite source policy), CG-3.1-30 (stale `lake-audit` coverage). No navigation refresh: nothing here relied on a navigation location.
