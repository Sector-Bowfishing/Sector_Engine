# Water Temp score v2: the live score, the level ladder as the Engine records it, a bigger-picture rubric (DRAFT, 2026-12-18)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (pin a785035; Cortex HEAD differs from the pin, reported and not acted on), pack sector/engine.
Status: **ADOPTED on 2026-12-18 with revision 2 (Michael, chat: "Yes, adopt v2 with the revision, publish no value yet"; Sector_Ops #51 comment 7860639501;
record `docs/cortex/approvals/water-temp-score-v2-2026-12-18.1.md`). The rubric now lives at `docs/brains/scoring/water-temp-score-v2.json`. No value
is published under it: the published score stays 3.0 FROZEN under v1.** The text below is the proposal as Michael read it; the drafts/ paths it
names for the rubric are historical.
The authoritative Water Temp score stays `water-temp-level-ladder-v1` = 3.0 (FROZEN, 2026-10-11). Every other number below is a
**candidate, non-authoritative** value (SC-10) or a recorded fact with its source. Request: Michael, chat 2026-12-17 (research and
drafting only; Mac mini). Companion files in this folder: `water-temp-score-v2.json` (the rubric, DRAFT, adopted: false),
`WT-SCORE-V2-DRYRUN-1.{protocol.md,exclusions.json,facts.json,result.json,lakes.csv}`.

## 1. The live Water Temp score today (task 1)

| Where | What it says | How verified |
|---|---|---|
| `docs/brains/scoring/frozen-scores.json` `water-temp`, origin/main `1e3b1f6f` | 3.0 / 10, basis FROZEN, `water-temp-level-ladder-v1`, `scoreUpdatedAt` 2026-10-11, one blocker `level4ProtectedTruth` | read |
| The deployed orchestrator lineage (commit `53e5b225`, per #51 2026-12-18 05:06Z) | the same block, byte-identical in value, version, basis and blocker | `git show 53e5b225:docs/brains/scoring/frozen-scores.json` |
| The publication: `/scores/water-temp` (canonical), `/control/overview/brains/water-temp.score`, `/scores/engine` (`specialistBrainMaturity` mean includes 3.0) | written hourly by `score_brains.py --write --if-changed` from the baked file, verbatim (`SCORE_ARTIFACT_DURABILITY.md` §1) | **NOT_VERIFIED live**: no RTDB read token on this host; ops-status prints no scores; a credentialed production read is owner-gated |
| Last recorded readback | `jobs/brain_platform/tests/score_explanation_live_2026-10-19.json`: `/scores/water-temp` 3.0 FROZEN, completeness 100; `verification/fixtures/scores/score_baseline.json` blockSha256 `526b2d17…` | read; `score_baseline.py --check` on this branch: `water-temp=3.0/10` OK |
| Ops | `src/lib/scoreSource.ts`: `/scores/{brainId}` is the only authoritative record; shown on the Engine Score page (`EngineScore.tsx`). The Brain-readiness panel shows **Water Temperature 67 %** (4 of 6 gates; `validation GLOBAL_HOLDOUT_ONLY`), a readiness percentage, not the score | Sector_Ops tree at HEAD; snapshot `brain-readiness-gates-2026-12-16.json` (a Sector_Ops file, not committed in the Engine: NOT_VERIFIED from this repository) |
| Other statements | `SCORING.md` frozen table 3 / 10; `BRAIN_OPERATING_CONTRACT.md` §16 (ENGINE_READINESS_SCORE, frozen); `BRAIN_MIGRATION_CHECKLIST.md` FROZEN 3.0; `score_improvements_v1.json` one entry `gate:level4ProtectedTruth`; `WaterTemperatureBrain.swift` readiness text "Level-4 protected validation not passed" | read |

**No source disagrees with 3.0.** The only different numbers are different measurements: 67 % readiness (Ops gates), LOLO RMSE 3.40 °F
(validation), the WT-NOW results (band tests). No Sector_Ops #51 comment states another Water Temp score.

## 2. What the level ladder rewards and withholds (task 2)

The ladder's definition, with its per-level points, is in the private iOS document
`docs/intelligence/water-temp/WATER_TEMP_STAGE_3C3_PROTECTED_VALIDATION.md`. **It is not in the Engine and not on this Mac mini**
(the `iOS_Sector` checkout at `88813a17` has no `docs/intelligence/` folder; searched). This is the open gap CG-3.1-23 (SC-16: a frozen
score's gating rule must be restated in the Engine). So the table below is **what the Engine records**; the points column is
`NOT_VERIFIED` wherever the Engine states no number.

| Level | What it rewards (Engine evidence) | Points | Status 2026-12-18 | Evidence |
|---|---|---|---|---|
| 1–2 | Not stated anywhere readable. (The Engine's claim-level model, "model L3, observations L1" in `BRAIN_MIGRATION_CHECKLIST.md`, is a different scale: claim levels, not score levels.) | NOT_VERIFIED | presumed reached (the score is 3.0) | none in the Engine |
| 3 | Model validated globally: leave-one-lake-out on 17 USGS lake gauges, held-out RMSE 3.40 °F (1.89 °C), bias −0.06 °F, n 8,110, 2026-09-23; status `GLOBAL_HOLDOUT_ONLY`. Stage 3C.1 cross-station replay (8 lakes, 60 directions, weekly median RMSE +1.18 °C better than the free model) | NOT_VERIFIED (the value 3.0 is consistent with "three levels passed", but no file says so) | reached | `WaterTemperatureBrain.swift:289,359`; `WATER_TEMP_BRAIN.md` §"Three separate things" |
| 4 | **Protected truth, four named lakes** (Guntersville, Wheeler, Wilson, Pickwick): held-out casts (rule v3, main-body, 2021-01 → 2026-06), **≥ 25 per lake and ≥ 150 total**, then a model comparison. Recorded casts G 90, Wh 18, **Wi 2**, P 57 (167 total). Pass mark of the comparison: private; the Engine's pre-registered stand-in is RMSE ≤ 2.5 °C pooled and per lake (PT-L4 v6/v8) | NOT_VERIFIED | **gate FAILED on sufficiency** (two lakes under 25); the model was never compared | `WaterTemperatureBrain.swift:93-100,345-377`; `frozen-scores.json`; `sessions/2026-11-23-water-temp-protected-truth.md` |
| 5 (if any) | Not stated anywhere readable | NOT_VERIFIED | — | none |

**Gates that cap the score:** exactly one is recorded, `level4ProtectedTruth`, and under the frozen regime nothing else moves the value in
either direction: "Certification, migration and documentation never move it" (operating contract §16); "re-scoring … for consistency is
forbidden" (`SCORING.md`). What the ladder **withholds**: every point above 3.0 until four specific lakes each have 25 grab-sample casts.
What it **ignores**: the 24 verified in-lake sensors (#319), the T1 night test on 23 sensor lakes, the 300- and 46-lake WQP tests, and
how many lakes get a value at all. The protected-truth path has been tried eight times (PT-L4 v1–v8) and still fails on count.

## 3. The proposal: `water-temp-score-v2` (task 3)

Full definition: `water-temp-score-v2.json` (weights sum to 100; every dimension carries its SC-09 class and a bowfishing "why").

| Dimension | Class | Weight | Fact | Scale |
|---|---|---|---|---|
| sensorAccuracy | PRED | 30 | **median** per-lake RMSE (model − sensor night median) over every checked lake, held-back nights | ≤ 1.5 °C → 10 · ≤ 2.0 → 8 · ≤ 2.5 → 6 · ≤ 3.0 → 4 · ≤ 4.0 → 2 · else 0 |
| fitForPurposeShare | PRED | 15 | share of checked lakes with RMSE ≤ 2.0 °C (the charter target) | share × 10 |
| seasonalBias | PRED | 10 | largest \|season bias\| over seasons with ≥ 300 held-back lake-nights | ≤ 0.5 → 10 · ≤ 1.0 → 7 · ≤ 1.5 → 4 · else 0 |
| bandCalibration | VAL | 10 | 80 % coverage of the Brain's **published** band on held-back nights | 0.75–0.85 → 10 · 0.70–0.90 → 6 · 0.65–0.95 → 3 · else 0; UNKNOWN while no band is published |
| validationBreadth | VAL | 10 | lakes actually checked | ≥ 80 → 10 · ≥ 40 → 8 · ≥ 20 → 6 · ≥ 10 → 4 · ≥ 5 → 2 |
| observedCoverage | COV | 10 | directory lakes with a fresh value measured by the lake's own verified sensor / 648 | the scorer's coverage ladder (> 0 → 1 … ≥ 90 % → 10) |
| freshValueCoverage | COV | 10 | directory lakes with any fresh real value (measured or modelled; not stale, not UNKNOWN) / 648 | coverage ladder |
| satelliteCoverage | COV | 5 | sensorless lakes with a validated satellite-adjusted value / sensorless lakes | coverage ladder; UNKNOWN until WT-SAT-1 reports (2027-05-07); 0 measured if it fails |

Rules that answer Michael's points directly:
- **Breadth, not four lakes.** "A real sensor" is any in-lake sensor: the 24 verified own sensors, any USGS LK 00010 site inside the
  outline, a CWMS pool/forebay series, a TVA in-lake series if one is ever bound. Every such lake is checked; the count is reported.
- **A lake below the minimum (60 paired held-back nights) is left out and listed by name. It never caps or lowers the score.** Lakes an open
  protocol holds out or trains on (WT-SAT-1's 15, the protected four) are left out with their files unopened, and join when it reports.
- **Held-back nights only:** sensors in the M0 calibration set are shown in a separate IN_SAMPLE table and never counted.
- **One odd water cannot sink it:** the median per-lake RMSE scores; the equal-lake and all-nights RMSE are shown beside it.
- **Gates are about count and publication, never about which lakes:** fewer than 10 lakes checked → cap 5.0; no lake with a fresh value → cap
  3.0; the rubric declares an integrity gate (REFUSE_TO_PUBLISH on a typed value) and the dry-run runner asserts that every
  dimension is MEASURED, RECORDED with named evidence, or UNKNOWN (SC-11).
- **Unknown stays unknown:** an unmeasurable dimension is UNKNOWN, excluded from completeness, never scored as 0 and never typed (SC-14). It
  adds nothing, so the reachable maximum falls with it; the completeness figure shown beside the score says by how much.
- **Scorer authority (SC-04):** a registered, read-only runner writes an evidence file with every input hash; only the shared scorer turns it
  into a score block. The dry-run runner is `tools/research/water_temp_score_v2_dryrun.py`.

What the proposal **cannot grade directly today** (stated in the rubric's `cannotGradeDirectlyToday`): the published band (none exists; the
app shows "Estimate" with no range), satellite coverage (WT-SAT-1), the live coverage facts (need a credentialed read of the published
states), TVA lakes (no in-lake TVA temperature series is bound anywhere in the Engine; no TVA temperature history is bound either; the launch-readiness note of 2026-11-10 records "TVA keeps no temperature history", and how many hours TVA's own pages hold is NOT_VERIFIED) and the two
CWMS own-sensor lakes (Dworshak, Lake Union: no local night data).

## 4. The dry run: what v2 would give today (task 4)

Protocol `WT-SCORE-V2-DRYRUN-1` (sha256 `816cbaa0…db68`), registered on Sector_Ops #51 (comment 7831985711) with the rubric, runner,
exclusions and facts hashes **before any sensor value was read**. Input: the frozen T1 cache of 2026-11-01 (USGS lake-sensor bodies and
archive forcing for the 28 catalog lakes T1 selected; nothing downloaded). Model: production M0 from archived forcing. Window
2025-11-01 → 2026-10-25. Result `WT-SCORE-V2-DRYRUN-1.result.json` (sha256 `5a3a77bb…06a`), folder item `score-v2-dryrun-2026-12-18`.

**Candidate: 2.5 of 10** (of a reachable 7.5 while 25 % of the weight is UNKNOWN; uncapped 2.5; completeness 75 %; the breadth gate fired, cap 5.0, not binding). `{rubricId:
water-temp-score-v2 (DRAFT), scale: 10, class: PRED/VAL/COV, derivation: MEASURED + RECORDED + UNKNOWN, baseline: 3.0 under
water-temp-level-ladder-v1 (a different rubric; not comparable), candidate: 2.5}`.

| Dimension | Value | Points (of 10) | Derivation | What it rests on |
|---|---|---|---|---|
| sensorAccuracy | median per-lake RMSE **2.12 °C** | 6 | MEASURED | 7 held-back lakes, 1,375 lake-nights |
| fitForPurposeShare | 2 of 7 lakes ≤ 2.0 °C (0.29) | 2.9 | MEASURED | Indian Lake 1.74, Spruce Run 1.82 |
| seasonalBias | largest 2.59 °C (JJA, pooled over lake-nights) | 0 | MEASURED | driven by Lake Taneycomo, see below |
| bandCalibration | — | UNKNOWN | — | no published band |
| validationBreadth | 7 lakes | 2 | MEASURED | |
| observedCoverage | 16 of 648 (2.5 %) | 1 | RECORDED (#319 check 2026-12-16; live node not read) | |
| freshValueCoverage | — | UNKNOWN | two records disagree (5 pilot lakes in the Engine vs "Publisher published 66" in the Sector_Ops snapshot, NOT_VERIFIED here); live node not read | |
| satelliteCoverage | — | UNKNOWN | WT-SAT-1 reports 2027-05-07 | |

**Lakes actually checked (HELD_BACK, 7):**

| Lake | Nights | RMSE °C | Bias (model − obs) °C | Window |
|---|---|---|---|---|
| Indian Lake, OH | 114 | 1.74 | −0.32 | 2026-07-04 → 10-25 |
| Spruce Run Reservoir, NJ | 244 | 1.82 | −1.02 | full |
| Lake Gogebic, MI | 110 | 2.10 | +0.04 | 2026-07-04 → 10-23 |
| Milford Lake, KS | 205 | 2.12 | +0.34 | full |
| Lake Darling, ND | 343 | 2.50 | −1.03 | full |
| Malheur Lake, OR | 118 | 2.84 | +0.53 | 2026-05-19 → 09-14 |
| Lake Taneycomo, MO | 241 | **13.60** | **+10.61** | full |

Lake Taneycomo is a cold tailwater below Table Rock Dam that the directory lists as a lake; the model cannot know about deep-release
water, and it is why the median (2.12) and the equal-lake pooled RMSE (5.53) differ so much. The rubric does not special-case it: the median
absorbs it, as designed. It **does** dominate the pooled seasonal bias (JJA +2.59, SON +2.49), which the rubric did not foresee: see §6.

**Reported, not scored (IN_SAMPLE, 6 lakes, 1,746 nights):** Thurmond 0.98, Marion 0.85, Hoover 1.47, Deep Creek 1.75, Upper Klamath 1.78,
Detroit 1.83 °C; median 1.61, all six ≤ 2.0 °C. These sensors were used to tune M0, so they say how well the model fits where it was
fitted, not how it transfers.

**Left out (15), each by name:** WT-SAT-1 scored lakes Assawompset, Calcasieu, Cheney, Falls, Champlain, Storm, Walker (files not opened);
WT-SAT-1 training lakes Mattamuskeet, Russell, West Grand (files not opened); below the 60-night minimum with **0** qualifying nights:
Blue Mesa, Cheat Lake, Lake Murray, Spirit Lake, West Okoboji. Post-run diagnostic (labelled, changes nothing): the cached USGS bodies for those five lakes' sites (Blue Mesa: 9 sites; the others
one each) contain **no time series at all** (`timeSeries: []`), so the frozen 2026-11-01 download holds no water-temperature values for them;
T1 reported them from a different fetch or found the same. The cause is not a night-rule difference. Nothing else about them was examined.

**Why 2.5 is lower than 3.0 and what that means.** The two numbers are different rubrics and are not comparable (CG-2.8-1). v2 is low
today for three reasons that have nothing to do with four protected lakes: only 7 lakes could be checked (2 of 10 points, and the gate), 10
sensor lakes are reserved by WT-SAT-1 until May, and two of the three coverage dimensions could not be read. On the 7 lakes it could check,
the model's typical miss is 2.1 °C, just over the charter's 2.0 target; where the model was tuned it is 1.6 °C.

## 5. What a rubric change needs (task 5)

Every step below is required by Cortex or by the Engine's own scoring plumbing. None has been done.

1. **Michael's explicit approval, in a session or on #51 as "Owner approval (Michael, date)", for the specific action**: adopting a new
   rubric version for Water Temp, retiring the frozen v1 block, and (separately) publishing any value under v2. Core `release.md`
   ("altering approved scoring rubrics, published scores or scientific baselines"), `PROJECT.md` §7 ("changing, re-versioning or
   re-baselining an approved rubric, or publishing or changing any score value"), `scoring.md` Gates. The standing approvals exclude
   this ("changing scores, rubrics or public contracts" is on the always-ask list), so no session can do it alone.
2. **A new version id and the comparability statement** (SC-02; CG-2.8-1: a new version, results not comparable with the old). Done in the
   draft: `water-temp-score-v2`, `adoption.comparable: false`.
3. **SC-09 classification next to the rubric** (every dimension PRED/VAL/COV; download-movable dimensions marked). Done in the draft.
4. **Restate the old gating rule in the Engine first** (SC-16, CG-3.1-23) or record that v1 is retired as unreadable, so the frozen-score
   history (step 7) states what 3.0 meant.
5. **Move the rubric into the runtime-loaded directory**: `docs/brains/scoring/water-temp-score-v2.json` with `status` ADOPTED,
   `approvedBy`, `approvedAt`; update `SCORING.md` (computed rubrics table; retire the Water Temp row of the frozen table with its date);
   `score_improvements_v1.json` entries for each dimension and gate; `test_draft_rubrics_not_loaded.py`; the score baseline
   (`verification/integration/score_baseline.py --update`, after approval only).
6. **Scorer implementation (SC-04, only the shared scorer computes)**: `sector_brain_platform/scoring.py` gains `score_water_temp(facts)`
   reading the evidence file and the published coverage facts; `score_brains.py` stops treating `water-temp` as frozen; explanation
   support (`brain-score-explanation-v1`); unit tests on fixtures; `describe_contract --check` where a contract changes.
7. **Frozen-score record**: the v1 block leaves `frozen-scores.json` only into a dated history record (e.g. `SCORING.md` "retired frozen
   scores" or `evidence/`), attributed with its date and blocker, never deleted (SC-08; the M07 pattern for Fish). `score_baseline.json`
   fixture updated under approval.
8. **First authoritative evidence run under RS-18/RS-45**: pre-register the window, lakes and rules, post the hashes on #51, run once with
   the shared `protocol_run_ledger.py` ledger (this dry run used a write-once file instead; see the closeout), publish the evidence file
   with every input hash. Lakes held out by WT-SAT-1 join after 2027-05-07.
9. **Consistency changes that are gated or decision-required on their own**: `/validation/water-temp` and the four protected lakes'
   validation nodes (production writes); the Swift `protectedLakes` constants and `lakeReadiness` text that cite the Level-4 gate
   (decision-required; a Swift test pins them).
10. **Review and merge**: independent review and green CI are standing items, but merging a rubric change is excluded from standing
    approval 3, so the merge itself needs Michael.
11. **Deploy and verify**: the orchestrator image bakes `docs/brains/scoring/` (`deploy-job.sh`), the stale-score guard runs; deploy under
    Michael's approval (a score change is on the always-ask list even though scores are INTERNAL, not customer data); then confirm across
    one full :50 cycle: `/scores/water-temp` basis COMPUTED, `score.changed` event, the Engine score's mean moved, Ops shows it.
12. **Records**: session record, compliance ledger rows SC-02…SC-16 for Water Temp, `CORTEX_GAPS.md` (CG-2.8-1 and CG-2.8-6 resolved for
    Water Temp), the navigation refresh if the scorer's shape changes.

## 6. Recommendation

- **Adopt v2 as the measuring stick now, publish no value under it yet.** The rubric answers Michael's objection: breadth and coverage earn
  points, no named lake gates anything, left-out lakes are listed and harmless. Publishing a value today would publish 2.5 with 75 %
  completeness from 7 lakes, which says more about what is reserved and unread than about the Brain.
- **Revision 2 before adoption, one change found after inspecting results (RS-30, recorded as such, not re-run here):** score `seasonalBias`
  as the **median of per-lake season biases**, not the pooled lake-night bias, so one tailwater cannot zero a 10-point dimension. Under the
  per-lake rule the dry run's seasonal picture would have to be re-run under a new protocol id; the number here stays as scored.
- **Get the checked set above 10 lakes without waiting for May:** bind the sparse-cadence sensors with a pre-declared fallback night rule (a
  sun-angle night mean when fewer than 3 readings fall in 00:00–04:00), fetch the CWMS night series for Dworshak and Lake Union, and add
  any USGS LK 00010 site inside a directory outline that T1 did not select. Each is a registered, read-only evidence task.
- **Phone-ready, under v2, would read as:** sensorAccuracy ≥ 8 (median ≤ 2.0 °C), fitForPurposeShare ≥ 0.6, ≥ 10 lakes checked,
  freshValueCoverage ≥ 7 (≥ 50 % of lakes fresh), observedCoverage rising with every verified sensor, completeness ≥ 75 %. That is a
  practical bar for Michael to set, not part of the rubric.
- **The protected-truth path (PT-L4 v8) stays open but stops gating.** Its lakes can join v2 as sensor lakes only if a sensor exists there.

Not done, by rule: no change to `frozen-scores.json`, any rubric in use, any score, validation status, switch or customer-visible setting;
no WT-SAT-1 lake or sealed result read; the WT-SAT-1 fit not started.

## 7. Independent review and what changed after the registered run

Round 1 (separate review agent, 2026-12-18): CLEAN for scope and scoring integrity; 2 MEDIUM, 8 LOW findings, all applied in the
commit after the run. Two of them changed registered files **after** the dry run, so their hashes differ from the ones posted on #51 and
recorded in `WT-SCORE-V2-DRYRUN-1.result.json`; the result file itself is untouched and keeps the hashes of what actually ran:
- `water-temp-score-v2.json`: the `heldBackNights` rule was worded as "calibration sensor **or** night after 2026-09-23" while the runner
  and protocol apply the lake-level rule only. The wording now states the lake-level rule. No number, weight, step or gate changed.
- `water_temp_score_v2_dryrun.py`: now reports `droppedOutOfRangeNights` per lake (the rubric said "dropped and counted"; the run dropped
  none), asserts every dimension's derivation (SC-11), and refuses to run when a selection id matches a sealed lake under a different
  spelling. No computation changed; the registered run's numbers would be identical.
Also fixed: "3 of 10" → "2 of 10" breadth points, 5.54 → 5.53, NOT_VERIFIED labels on the Ops snapshot figures and the TVA history claim,
the reachable-maximum wording, and five new runner tests (bias sign, multi-site median, out-of-range drop, publication gate, window,
spelling refusal).

