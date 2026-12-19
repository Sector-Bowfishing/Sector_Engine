# Water Temp score v2 — research and DRAFT rubric (proposal only) — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean; pin a785035, Cortex HEAD differs from the pin: reported, not acted on), pack sector/engine
Repository: github.com/Sector-Bowfishing/Sector_Engine · Branch: cortex/water-temp-score-v2-draft-2026-12-17 (worktree) · Start commit: 1e3b1f6f (origin/main) · Date: 2026-12-17/18 · Host: Mac mini
```

## 1. Scope
- **Request and mode:** Michael, chat 2026-12-17: research and drafting only on the Water Temp score. Five tasks: (1) confirm the live score and where it is shown; (2) the level ladder, level by level; (3) draft `water-temp-score-v2` as a proposal in `docs/brains/scoring/drafts/`; (4) run already-downloaded sensor data through the draft, read-only; (5) list every step a rubric change needs. Hard limits kept: no change to `frozen-scores.json`, any rubric in use, any score, validation status, switch or customer-visible setting; no WT-SAT-1 held-out lake or sealed result read; the WT-SAT-1 fit not started; nothing on the MacBook Pro.
- **Inspected:** `docs/brains/scoring/` (frozen-scores.json, SCORING.md, score_improvements_v1.json, drafts), `jobs/brain_platform/sector_brain_platform/scoring.py`, `jobs/brain-scores/`, `verification/integration/score_baseline.py` and fixtures, `brains/water-temperature/` (Swift runtime, docs, GAPS), `tools/research/discovery.py` and the T1 band test, Cortex `scoring.md`, `research.md`, `release.md`, `PROJECT.md` §7, Sector_Ops `src/lib/scoreSource.ts` and the 2026-12-16 readiness snapshot, Sector_Ops #51 (WT-NOW, WT-SAT-1 rules, #319), the research home `water-temperature/` (names, manifest; the T1 cache after registration).
- **Scope expansion:** none.
- **Not inspected / not accessible:** the live RTDB (`/scores/water-temp`, `/lakes/*/states/waterTemp`): no read token on this host and a credentialed production read is owner-gated; the private iOS document `WATER_TEMP_STAGE_3C3_PROTECTED_VALIDATION.md` (not in the `iOS_Sector` checkout on this host); every WT-SAT-1 scored or training lake's file and anything under `wt-sat-1/`, `protected-truth*/` (sealed by an open protocol, by rule).

## 2. Findings
| ID | Status | Finding | Evidence |
|---|---|---|---|
| WT-S2-1 live score | PASS (repo) / NOT_VERIFIED (live) | 3.0 FROZEN `water-temp-level-ladder-v1`, 2026-10-11, blocker `level4ProtectedTruth`; identical at the deployed orchestrator lineage `53e5b225`; published verbatim hourly; last readback fixture 2026-10-19 = 3.0; Ops reads `/scores/{id}` only. No source disagrees. The Ops readiness panel's 67 % is a different measure | `docs/brains/scoring/frozen-scores.json`; `git show 53e5b225:docs/brains/scoring/frozen-scores.json`; `jobs/brain_platform/tests/score_explanation_live_2026-10-19.json`; `score_baseline.py --check` OK |
| WT-S2-2 ladder | PARTIAL | Engine records Level 3 reached (LOLO 17 lakes, RMSE 3.40 °F) and Level 4 failed on sufficiency (Wheeler 18, Wilson 2 of 25 casts). Per-level point values exist only in the private iOS doc: NOT_VERIFIED (SC-16, CG-3.1-23 open) | `WaterTemperatureBrain.swift:93-100,289,345-377`; `sessions/2026-11-23-water-temp-protected-truth.md` |
| WT-S2-3 draft rubric | PASS (as a draft) | `water-temp-score-v2.json`, status DRAFT, adopted false, SC-09 classes on every dimension, weights 100, gates cap only, UNKNOWN never 0, left-out lakes listed and harmless; not loaded by the scorer (test) | sha256 `9b17fb8a22f09bdf78fd4a94da0fd804869dbdbb59fe59e54fe64b9c6eb6eb32`; `jobs/brain-scores/test_draft_rubrics_not_loaded.py` 6 passed |
| WT-S2-4 dry run | PASS (protocol followed) | Registered on #51 (comment 7831985711, 06:09Z) before any value was read; read-only; write-once. Candidate 2.5/10 (uncapped 2.5, completeness 75 %, breadth gate 7 < 10 fired, cap 5.0 non-binding). 7 held-back lakes, 1,375 lake-nights, median RMSE 2.12 °C; 6 in-sample lakes reported apart; 15 left out by name (10 WT-SAT-1, files unopened; 5 with no cached series) | result sha256 `5a3a77bb0420f70682be318bba6a5ff9905005a550560532e4a851df16e5006a`; lakes.csv `bb3e751f724b1c0eef96939f48b3d379b14253516eb372dd4c00a8b116012773`; research item `score-v2-dryrun-2026-12-18` tree `a1e2f44fb971bf9a363f92feaabb6d2f825d2207c64ca9541eba08282dcb50bd` |
| WT-S2-5 rubric-change steps | PASS | 12 steps listed in the draft §5, each with its Cortex or Engine source; adoption, re-baseline and publication are owner-gated | `WATER_TEMP_SCORE_V2_DRAFT_2026-12-17.md` §5 |
| WT-S2-6 RS-30 | RECORDED | After inspecting results: pooled `seasonalBias` is dominated by one tailwater (Lake Taneycomo). A revision 2 (median of per-lake season biases) is proposed in the draft §6 and **not applied** to the registered run | draft §4, §6 |
| WT-S2-7 RS-45 | PARTIAL | The dry run used a write-once result file and posted hashes, not the shared `protocol_run_ledger.py` ledger; recorded in the closeout Blockers. An authoritative evidence run must use the ledger | closeout |

## 3. Plan and changes made
| Correction | Class | Finding IDs | Files | Commit |
|---|---|---|---|---|
| Register the DRAFT rubric, protocol, exclusions, facts and runner before reading data | safe (drafts only; nothing loaded) | WT-S2-3, WT-S2-4 | `docs/brains/scoring/drafts/water-temp-score-v2.json`, `WT-SCORE-V2-DRYRUN-1.{protocol.md,exclusions.json,facts.json}`, `tools/research/water_temp_score_v2_dryrun.py`, `tools/research/tests/test_water_temp_score_v2_dryrun.py` | `dcbb060b` |
| Preserve the dry-run result, the narrative draft and these records | safe | WT-S2-1…7 | `WT-SCORE-V2-DRYRUN-1.result.json`, `.lakes.csv`, `WATER_TEMP_SCORE_V2_DRAFT_2026-12-17.md`, this record, `CORTEX_GAPS.md`, `COMPLIANCE.md` | this commit |
| Adopt v2, retire the frozen block, publish a value | **gated: not done** | WT-S2-3 | — | — |

## 3a. Standing checks
| Check | Component | Result | Evidence | Requirement IDs |
|---|---|---|---|---|
| `research-path` | research home | `/Volumes/DevSSD/Research/SectorResearch/water-temperature` | command | RS-01 |
| `research-check sector/engine` (home) | research home | pre-existing findings only (HASH_METHOD_UNDECLARED on older wind-brain items); none on `score-v2-dryrun-2026-12-18` | command, 2026-12-18 | RS-10..RS-17 |
| `research-check --repo .` | repo | 1 pre-existing: MAC_LOCAL_RUNTIME_PATH `tools/conditions_golden/capture.py:16` | command | RS-20 |
| `research-check --closeout` | closeout | 0 findings | command | RS-40 |
| `worktree-check` | worktrees | 8 worktrees before this one, all KEEP_*; this one registered ACTIVE; none touched | command | DEV-01..03 |
| `ops-check --repo .` | ops | 0 findings | command | PL-* |
| `mission-audit --repo .` (re-run at adoption, 2026-12-18) | water-temp | 1 pre-existing finding: UNAUTHORIZED_INPUT MA-fde29341dd, `brains/water-temperature/brain.json` consumes `weather` (the smart-refresh dependency from #274, `84a5d7c5`) while `brain-architecture.json` does not list it as an authorized input of water-temp; the file is unchanged on this branch. Decision-required (owner): add Weather as an authorized input of Water Temp in Cortex, or drop the dependency. 4 other pre-existing: UNREGISTERED_BRAIN generation, moon, weather; LEGACY_COMBINED fish | command | BA-01, BA-* |
| `data-check --repo .` (at adoption) | repo | 1 pre-existing: UNREGISTERED_PATH `verification/test_lakes_ready_contract.py:69` `/lakes` (file unchanged here, last changed `475ce57c` on main) | command | FD-01 |
| `rules-check`, `bundle-scan` | — | not applicable: no rules file or bundle in this change (each needs `--rules` / `--dist`) | — | — |
| `score_baseline.py --check` | scores | OK (water-clarity 8.0, water-temp 3.0, wind 3.3) | command | SC-04, SC-08 |
| `data-check`, `rules-check`, `bundle-scan` | — | not run: no data path, rule, bundle or score-contract change (drafts, research tool and records only) | — | — |
| Core security triggers | — | none (no secrets, no network writes, no new dependencies in the Engine) | — | SEC-* |

## 4. Verification
| Check | Command | Result (actual) |
|---|---|---|
| New runner tests | `pytest tools/research/tests/test_water_temp_score_v2_dryrun.py` | 8 passed at the registered run; 13 passed after the five tests added in review round 1 |
| Drafts not loaded, frozen 3.0 unchanged | `pytest jobs/brain-scores/test_draft_rubrics_not_loaded.py` | 6 passed |
| Research tools | `pytest tools/research` | 1152 passed, 45 skipped |
| Score publisher | `pytest jobs/brain-scores` | 43 passed |
| Dry run | `water_temp_score_v2_dryrun.py` once, under the registered protocol | wrote result.json/lakes.csv/pairs.csv.gz; a second run refuses (write-once, exit 3) |
| Engineering-status report (CI per-commit certification check) | `collect_certification.py` (every Brain's Kit V1 suite; Wind needed the `eccodes` bindings in the scratch venv), then `build_engineering_status.py --write`, `--check`; `pytest tools/architecture/tests` | failing: none; report OK; 196 passed. Regenerated because any code change makes the committed report stale; every Kit V1 outcome unchanged |
Not run: Swift tests (no Swift change).

### Independent review
Round 1 (separate review agent, read-only, on `e7ef76a6`/`20179338`): **CLEAN for scope and scoring integrity**; 2 MEDIUM (write-up "3 of 10" breadth points should be 2; rubric `heldBackNights` wording conflicted with the lake-level rule the runner applies), 8 LOW (SC-11 claim stronger than the code, dropped out-of-range nights not counted, 5.54 rounding, unsourced TVA history claim and Ops snapshot figures, reachable-maximum wording, exact-string sealed-lake check, missing runner tests, not-loaded test unaware of the v2 version). All applied in the next commit; the rubric and runner hashes therefore differ from the registered ones (wording, reporting fields, an assertion and a refusal only; no computation changed). `result.json` keeps the hashes of what ran. Recorded in the write-up §7. Round 2 (on `b90a9f51`): **CLEAN**, 2 LOW (sealed-name check should also catch a base name that contains another; stale test count here), both applied in the next commit. Round 3 (on the adoption commit `2a658169`): **CLEAN**, 3 LOW (assert the revision-2 value, not only the evidence text; evidence runs are governed by RS-18/RS-45, not by the approval; SC-16 wording presumed publication) and 2 nits, all applied in the next commit; the reviewer confirmed the rubric diff is limited to status, adoption, publication, the season rule and text, with weights, steps and gates byte-identical, and that `/scores/water-temp` still resolves to 3.0 FROZEN.

## 5. Open items
### Current release blockers
none: this is a proposal. The authoritative score is unchanged.
### Structural certification blockers
SC-16 / CG-3.1-23: the v1 ladder's points are not restated in the Engine (unchanged by this session).
### Production integration blockers
`freshValueCoverage` and `observedCoverage` need a read of the published lake states; no read token on this host.
### Future capability improvements
Pre-declared fallback night rule for sparse sensors; CWMS night series for Dworshak and Lake Union; USGS LK 00010 sites inside directory outlines that T1 did not select (each a registered, read-only evidence task).
### Future scientific research
WT-SAT-1 (reports 2027-05-07) feeds `satelliteCoverage`; its 15 lakes join v2 then.

## 6. Decisions required and approvals
### Decisions required (options, recommendation)
| # | Item | Options | Recommendation | Evidence |
|---|---|---|---|---|
| 1 | Adopt `water-temp-score-v2` as the Water Temp rubric (CG-2.8-1 / CG-2.8-6 for this Brain) | (a) adopt as measuring stick, publish no value yet; (b) adopt and publish; (c) keep v1; (d) revise first | (a) with revision 2 (seasonalBias as median of per-lake season biases) folded in before adoption | draft §3, §6 |
| 2 | How to retire the v1 frozen block when a value is published under v2 | dated history record in `SCORING.md` / `evidence/`; never deleted | history record | draft §5 step 7 |
| 3 | Water Temp consumes Weather (smart refresh, #274) but the Cortex architecture does not authorize it (mission-audit MA-fde29341dd, pre-existing) | (a) add Weather to water-temp `authorizedInputs` in Cortex (maintenance session); (b) drop the dependency | (a): the dependency is OPTIONAL and bounded; the architecture should say so | `brains/water-temperature/brain.json:138` |
### Approvals (gated)
| # | Action | Target, effect, rollback, risk | Granted / pending |
|---|---|---|---|
| 1 | Adopt `water-temp-score-v2` (revision 2), publish no value | rubric moved to `docs/brains/scoring/` as ADOPTED; `SCORING.md`, operating contract, baseline fixture (`--update`, hash of the new file only; every score value unchanged); rollback = revert the commit; risk = none to the published score | **GRANTED**: Michael, chat 2026-12-18, #51 comment 7860639501; record `approvals/water-temp-score-v2-2026-12-18.1.md` |
| 1b | Publish a value under v2 (scorer change, `frozen-scores.json`, re-baseline of the value, deploy) | as before | **pending (Michael)**, not asked yet |
| 2 | Credentialed production read of `/scores/water-temp` and lake states | read-only | pending |
| 3 | Mark the PR ready and merge | now carries the rubric adoption (a rubric change) | **granted as part of the adoption approval** (the approval record names landing #340 after a clean review and green CI); not covered by the standing items alone |

## 6a. Cleanup (worktrees and local data)
Closeout: `/Volumes/DevSSD/Research/SectorResearch/water-temperature/closeouts/2026-12-18-score-v2-dryrun.md` (research-check --closeout: 0). Manifest item `score-v2-dryrun-2026-12-18` ACTIVE, task `WT-SCORE-V2-DRYRUN-1` DONE. Worktree `~/Desktop/Development/Worktrees/Sector_Engine/water-temp-score-v2-2026-12-17` KEEP_ACTIVE (open PR), registered; other sessions' 8 worktrees untouched. Nothing deleted; the scratch virtualenv under the session scratchpad is disposable.

## 7. Tested vs. intended
Executed and observed: the registered dry run on the frozen T1 cache; every test above; the baseline check; the hash of every input. Documented or expected only: the live `/scores/water-temp` value (readback fixture 2026-10-19, not live); the ladder's point values (private); what v2 would read once the coverage facts and WT-SAT-1 are available.

## 8. Cortex gaps
CG-3.2-3: a rubric dry run must say how to treat lakes that another open protocol has sealed; CG-3.2-4: the scoring standard has no rule for a DRAFT rubric's dry run (write-once file vs the RS-45 ledger). Both appended to `CORTEX_GAPS.md`. CG-3.1-23, CG-2.8-1, CG-2.8-6 unchanged and cited.

## 8a. Adoption (2026-12-18, after Michael's answer)
Michael, chat: "Yes, adopt v2 with the revision, publish no value yet" (recorded #51 comment 7860639501). Changes: `git mv` of the rubric to `docs/brains/scoring/water-temp-score-v2.json`, status ADOPTED, `adoption` filled, `publication.status` NOT_PUBLISHED, revision 2 (`seasonRule`: per-lake season bias with ≥ 20 nights, season graded with ≥ 5 lakes, median over lakes; `seasonMinimumLakeNights` removed; the two thresholds are a reversible choice under standing item 6, stated here); runner computes revision 2 (pooled bias still reported, never scored), accepts the adopted rubric, records `rubric.status`/`revision` and `authoritative: false`, refuses any other rubric; tests updated (+1 revision-2 test); `SCORING.md` and the Water Temp operating contract state the adopted, unpublished rubric; approval record written; `score_baseline.py --update` run in the same commit (the new file's hash; `water-temp=3.0` and every other value unchanged, checked). `frozen-scores.json`, `scoring.py`, `score_brains.py`: untouched. The dry-run result files are unchanged (revision 1; a revision-2 value needs a new registered run).

## 9. Next step
Register (RS-18, #51) and run the first evidence run under the adopted rubric with the shared ledger (RS-45), on the same T1 cache plus any sensor lake not sealed, so a revision-2 candidate exists before WT-SAT-1 reports; publication under v2 stays a separate approval.

Operating-contract §19 line: score before 3.0 (FROZEN, v1) → after 3.0 (FROZEN, v1); rubric adopted v2 (unpublished); no publication change.
