# Brain Scores — how Sector answers "how strong is each Brain?"

**Owner:** Sector Engine (platform writer `brain-platform`). **Version:** scoring-v1, 2026-10-12.
Rubrics are machine-readable in this directory (`*-score-v1.json`); the evaluator is
`jobs/brain_platform/sector_brain_platform/scoring.py`; the publisher is `jobs/brain-scores/`.
Ops displays scores; it never computes them.

## What a score is

- A **maturity / evidence score, 0–10, one decimal**, per Brain. It says how much Sector can
  trust that Brain's published truth and how far it is from production-grade. It is **not** a
  probability, not a customer-quality metric, and not comparable across Brains as a ranking of
  "better science".
- Every score carries `scoreVersion`, `scoreRubric`, `scoreUpdatedAt`, `scoreBreakdown`,
  `scoreBlockers`, `nextScoreOpportunity`, `basis` (`FROZEN` or `COMPUTED`) and `completenessPct`.
- **Unknown stays unknown.** A dimension whose facts are not published is `UNKNOWN`: it
  contributes 0 and is excluded from `completenessPct`. A score with low completeness is shown as
  such, never padded.
- **Gates cap, never add.** A failing hard gate caps the final value; the breakdown still shows
  what the dimensions earned so the cap is explainable.
- **Scores move only with evidence.** Each rubric lists what moves each dimension and what cannot
  count (e.g. UI work, docs, un-validated candidates).

## The `score` block (`/scores/{brainId}`; canonical, platform-written — a mirror may appear inside the registry)

```jsonc
{ "value": 3.0, "scale": 10, "basis": "COMPUTED",
  "scoreVersion": "lake-brain-score-v1", "scoreRubric": "docs/brains/scoring/lake-brain-score-v1.json",
  "scoreUpdatedAt": "…", "completenessPct": 95,
  "scoreBreakdown": { "sourceAuthority": { "value": 10, "weight": 15, "status": "SCORED", "evidence": "5/5 profiled lakes on DIRECT_OPERATOR_POOL" }, "…": {} },
  "scoreBlockers": [ { "gate": "coverage", "cap": 3.0, "why": "5 of 621 lakes profiled (0.8 % < 10 %)" } ],
  "nextScoreOpportunity": "…", "uncapped": 4.7 }
```

## Frozen scores (not recomputed by this system)

| Brain | Score | Basis | Provenance |
|---|---|---|---|
| Water Temperature | **3 / 10** (published) | FROZEN | **Published value**: Stage 3C.3 decision, 2026-10-11 (iOS private repo `docs/intelligence/water-temp/WATER_TEMP_STAGE_3C3_PROTECTED_VALIDATION.md`). Level-4 gate FAILED on protected-truth sufficiency, not on model error. Moves when the protected truth gate passes (TVA forebay data or Sector loggers). |
| Water Clarity | **8 / 10 (research)** | FROZEN | R3.1 `CERTIFIED_CANDIDATE`, certified 2026-10-12, `NOT_DEPLOYED`; private certification detail in `gs://sector-clarity-candidate/research-archive/2026-10-12-closeout/`. The production models (`secchi-power-v1`, `rain-decay-v0`) carry no research score. Never promoted by this system. |
| Wind | **3.3 / 10** (certification; the 2026-10-12 value was 3.1) | COMPUTED | `jobs/wind-hourly/sector_wind/brain/validation_evidence.json` (frozen 2026-10-12T06:16Z at `windCertificationScore` 3.1, frozen Stage 1/2 rubric v1; since regenerated, see the note below) and `bowfishingWindIntelligenceScore` 5.4 (BWIS v1, definition sha256 recorded). Production wind (Open-Meteo) is unscored. |

These are published verbatim with `basis: FROZEN`; re-scoring them "for consistency" is forbidden.

> **Water Temperature rubric `water-temp-score-v2` (ADOPTED 2026-12-18, revision 2; NOT PUBLISHED):** Owner approval (Michael, chat 2026-12-18, Sector_Ops #51 comment 7860639501; record `docs/cortex/approvals/water-temp-score-v2-2026-12-18.1.md`). It replaces the level ladder as the Brain's measuring stick: breadth accuracy against every in-lake sensor on held-back nights (median per-lake RMSE 30, share of lakes ≤ 2.0 °C 15, seasonal bias as the median over lakes 10), band calibration 10, lakes checked 10, observed-sensor coverage 10, fresh-value coverage 10, satellite coverage 5; gates cap only (fewer than 10 lakes → 5.0; nothing fresh → 3.0; a typed value → refuse). Lakes below the per-lake minimum or held out by an open protocol are left out by name and never cap the score. **No value is published under it:** `/scores/water-temp` keeps the frozen 3.0 above until Michael approves publishing; the scorer does not load the file (`jobs/brain-scores/test_draft_rubrics_not_loaded.py`, `tools/research/tests/test_water_temp_score_v2_dryrun.py`). Its hash is in the score baseline. The only run so far is the revision-1 dry run `drafts/WT-SCORE-V2-DRYRUN-1.result.json` (candidate 2.5 / 10, 7 lakes, not comparable with 3.0); the first evidence run under the adopted rubric needs registration on #51 and the shared run ledger.
> **Wind score block (2026-10-13):** `frozen-scores.json` → `wind` is now *generated* from the canonical Wind scorer (`jobs/wind-hourly/research/wind_score_entry.py`; basis COMPUTED, never hand-edited) and moves with valid live days. It is durable only after the brain-orchestrator image is rebuilt with this file — see `docs/brains/wind/WIND_SCORE_PUBLICATION_HANDOFF.md`.

> **Wind three measurements (2026-10-19, V2; rubric ADOPTED, publication not active):** the certification block above is unchanged. `sector_brain_platform.wind_measurements` evaluates Wind Capability `wind-specialist-capability-v2` (wind-domain only; superseded the never-adopted `wind-bowfishing-intelligence-v2` proposal with identical logic) (rubric `wind-specialist-capability-v2.json`, **ADOPTED** 2026-10-19 as written; 6.7 at adoption), Scientific Confidence (statuses only) and Production Readiness (gates only), from `evidence/wind-measurements-evidence.json`. `score_brains.py --wind-measurements` attaches them to `/scores/wind` as `measurements` (additive, no `score.changed` event); the flag is off by default and the orchestrator passes it only when deployed with `WIND_MEASUREMENTS=on` (runbook `brains/wind/docs/WIND_MEASUREMENTS_ACTIVATION.md`). A newer certification block enters only through `wind_score_refresh.py` (`jobs/brain-scores/refresh_wind_score.py`): live reliability refreshes automatically, and any other movement is HELD for review. Design: `brains/wind/docs/WIND_BOWFISHING_FIRST_V2.md` §9.


## Computed rubrics

### Lake Brain — `lake-brain-score-v1`
Quality dimensions are evaluated over **profiled** lakes (those with a published `/lakes/{k}/brain`);
coverage and validation are fleet-wide. Weights sum to 100.

| id | Dimension | Weight | Fact | Scale |
|---|---|---|---|---|
| sourceAuthority | level source is the operator pool or the lake's own gauge | 15 | `sourceCapability.level ∈ {DIRECT_OPERATOR_POOL, DIRECT_LAKE_GAUGE}` share | share × 10 |
| operatorPlan | operating guide or zone known | 10 | `operatingPools` has a guide curve or a zone | share × 10 |
| historyQuality | ≥ 5 complete years of daily history | 15 | `historicalCoverage.baselineStatus == SUFFICIENT` share | share × 10 |
| seasonalBaseline | a day-of-year baseline exists | 10 | `baselineStatus ∈ {SUFFICIENT, LIMITED}` share | share × 10 |
| trendQuality | last state is observed, not a proxy | 10 | `states/lake.kind == observed` share | share × 10 |
| floodDroughtContext | flood-pool state known | 5 | `states/lake.floodPoolState != UNKNOWN` share | share × 10 |
| validation | fleet validation | 15 | `/validation/lake-brain.status` | NOT_VALIDATED 0 · PARTIAL 5 · VALIDATED 10 |
| coverage | lakes profiled | 20 | profiled / directory count | 0 → 0; > 0 → 1; ≥ 5 % → 2; ≥ 10 % → 3; ≥ 25 % → 5; ≥ 50 % → 7; ≥ 75 % → 9; ≥ 90 % → 10 |

Gates: coverage < 10 % → cap **3.0**; validation NOT_VALIDATED → cap **5.0**; brain health
FAILED/UNKNOWN → cap **2.0**. Moves up with: reviewed bindings for more lakes, history backfill,
a validation run against operator truth. Cannot count: the 621-lake directory itself, Ops pages.

### Biological Brain — `biological-state-score-v1`
Not an average of species scores. Knowledge depth is **one** dimension.

| id | Dimension | Weight | Fact | Scale |
|---|---|---|---|---|
| registryCompleteness | every registered species is assessed or explicitly NOT_ASSESSED | 10 | registry `responsibilities.speciesKnowledge` | speciesCount > 0 and assessed + notAssessed == speciesCount → 10; else 0 |
| assessedCoverage | share of species assessed | 15 | assessedCount / speciesCount | share × 10 |
| knowledgeDepth | median species-v2 `overallRounded` over assessed species | 20 | `/species/*.knowledge.overallRounded` | median (0–10) |
| evidenceQuality | research maturity | 10 | share of assessed species `researchMaturity ≥ REVIEWED` | VALIDATED share × 10, else REVIEWED share × 7, else RESEARCH present → 2 |
| contradictionsGaps | open contradictions | 10 | mean over assessed of min(contradictionCount, 5)/5 | 10 × (1 − mean) |
| regionalTransfer | knowledge tagged for the lake's region | 5 | not published yet | UNKNOWN |
| biologicalStateImpl | per-lake Biological State exists | 15 | `responsibilities.biologicalState.status` | NOT_STARTED 0 · IN_PROGRESS 4 · LIVE 8 · VALIDATED 10 |
| biologicalStateValidation | per-lake state validated | 10 | same node, `validation` | NOT_STARTED 0 · PARTIAL 5 · VALIDATED 10 |
| productionIntegration | consumed by Intelligence or a customer path | 5 | `/brains/sector-intelligence.dependencies[biological-state].status == CONSUMED` | 10 / 0 |

Gates: Biological State NOT_STARTED → cap **4.0**; no species VALIDATED → cap **6.0**.

### Sector Intelligence — `sector-intelligence-score-v1`

| id | Dimension | Weight | Fact | Scale |
|---|---|---|---|---|
| specialistConnectivity | upstream Brains actually consumed | 20 | consumed / 5 | share × 10 |
| normalizedEvaluations | lakes with a normalized evaluation | 20 | evaluatedLakeCount / directory | same ladder as Lake coverage |
| dependencyHandling | every upstream Brain has a published dependency status | 10 | `dependencies` has all 5 with a status | 10 / proportional |
| provenance | evaluations carry full provenance | 10 | share of evaluated lakes with `provenance` + `inputs` | share × 10; UNKNOWN when nothing evaluated |
| validation | `/validation/sector-intelligence.status` | 15 | | NOT_VALIDATED 0 · PARTIAL 5 · VALIDATED 10 |
| lakeCoverage | supportedLakeCount / directory | 10 | | ladder |
| runtime | health and schedule | 5 | `health == HEALTHY` (+5) and a schedule/job (+5) | |
| synthesisQuality | drivers / limiting factors present and consistent | 10 | not measurable until evaluations exist | UNKNOWN |

Gates: evaluatedLakeCount == 0 → cap **1.0**; consumed == 0 → cap **2.0**; validation
NOT_VALIDATED → cap **5.0**.

## Publishing
`jobs/brain-scores/score_brains.py --dry-run` prints every score with its breakdown from live
Brain facts; `--write` publishes `/scores/{id}` for all six Brains (and `/scores/engine`) (frozen ones verbatim) and
one `score.changed` activity event per changed value, as `brain-platform`. Manual only; no
scheduler (the Orchestrator will own cadence).

## Score explanations (`/scores/{id}/explanation`)
Every written block also carries `explanation` (`brain-score-explanation-v1`): components with earned/possible points when
the breakdown reproduces the score, caps, ranked improvements, the 7.0 planning gap and the change from the previous
evaluation. Derived from the block in the same write, never score content. See `SCORE_EXPLANATION_V1.md`.

## Sector Engine Score — `engine-score-v1` (`/scores/engine`; `/engine/score` kept as an alias)

Not a naive average. Frozen before first computation (2026-10-12); rubric in `engine-score-v1.json`.

| id | Dimension | Weight | Scale |
|---|---|---|---|
| specialistBrainMaturity | mean of the five specialist Brain scores | 25 | mean 0–10 |
| integrationCompleteness | specialist Brains consumed by Intelligence | 20 | consumed/5 × 10 |
| lakeCoverage | lakes with ≥ 1 specialist slot at readiness ≥ CALIBRATION | 10 | share × 10 |
| scientificValidation | mean over six Brains of VALIDATED 10 / PARTIAL or holdout-only 5 / else 0 | 15 | |
| runtimeReliability | Brains and scheduled jobs HEALTHY in their last run | 10 | share × 10 |
| productionConsistency | serving revision's source lineage verified | 10 | 10 / 0 |
| platformHealth | Brains on a conforming platform implementation | 10 | UNKNOWN until Phase 7 publishes it |

Gates: no specialist Brain consumed → cap **4.0**; lineage unverified → cap **3.0**; any Brain
FAILED → cap **5.0**. Output: `engineScore, engineScoreVersion, dimensions, blockers, strongestArea,
weakestArea, updatedAt, brainScores{id→value}`. Engine Score, Brain scores, lifecycle, health,
coverage and beta readiness stay separate nodes.

## Beta Readiness — `beta-readiness-v1` (`/control/beta/{lakeKey}`, pilot lakes)

Separate from Brain scores and never averaged from them. Required slots: lake, waterTemp, waterClarity,
wind. **Hard blockers** (→ NOT_READY): a required slot not published / stale / evidence-stale /
unavailable / readiness below CALIBRATION; no Sector Intelligence evaluation; Intelligence not
VALIDATED; a required Brain FAILED. **Warnings** (→ CANDIDATE): slot readiness below VALIDATED; a
degraded Intelligence input; species-knowledge median < 5; no species presence; a required Brain
NOT_VALIDATED; a stale owning source. READY needs neither. Every item names the slot and the fact.
Rubric: `beta-readiness-v1.json`; module `sector_brain_platform/beta.py`; published by the platform
publisher for the pilot lakes only. Not a customer rollout decision.

### Fish Brain — Biological Capability V2 `FISH_BIOLOGICAL_CAPABILITY_V2` (APPROVED and FROZEN 2.1.0 + cohorts v2, 2026-10-19; approved baseline TARGET 6.81 / overall 3.77; publication INACTIVE; separate from `biological-state-score-v1`)
Per-species 0-10 score of demonstrated, executable biology (owner categories: biology & behaviour 2.5, habitat & depth 2.0, environmental responses 2.0, spawning & seasonality 2.0, day/night 1.0, knowledge application 0.5), plus unweighted means over two versioned rosters (`fish-capability-cohorts-v2`: TARGET 8, ALL_ASSESSED 26 single species; grouped/unresolved and NOT_ASSESSED rows unscored; v1 kept). Rubric `2.1.0`: abstention and input-safety credit scale with executable breadth; spawning credit needs behaviour and seasonal breadth beyond a spawn window. The Fish evaluator supplies evidence only; `sector_brain_platform/fish_capability.py` awards points. Failed or missing evaluations make an aggregate INCOMPLETE (no false total). Scientific confidence and production readiness are statuses/gates, never points. Rubric `fish-biological-capability-v2.json`; full definition `FISH_BIOLOGICAL_CAPABILITY_V2.md`.

## Engineering scores versus scientific intelligence scores (audit 2026-10-23)

Sector Brains are bowfishing intelligence systems: a score is meant to say how accurate, covered and validated their bowfishing predictions are, not how much was built or downloaded. Two kinds of number exist and must never be reported as one:

- **Engineering readiness** (`ENGINEERING_SCORE`, the four-dimension engineering status): wiring, tests, deployment, operations. The Engine score is labelled ENGINEERING_SCORE, but about half of its weight is derived from the scientific specialist scores, so a movement in it can come from either side. Report both halves separately.
- **Scientific / capability scores** (per-Brain rubrics): coverage, prediction quality, validation.

`docs/research/SCORING_CONTRACT_AUDIT_V1.md` classifies every dimension of every rubric as capability, coverage, prediction, validation, engineering or volume, lists which can be moved by downloading data or packaging a release alone, and records the corrections that change rubric meaning (R7-R12) as owner decisions. Research campaigns report candidate scores with their rubric, source (computed / recorded / typed constant) and whether the score can move at all; a typed constant is never presented as a campaign result.
