# WT-SCORE-V2-DRYRUN-1: read-only dry run of the DRAFT rubric `water-temp-score-v2` on already-downloaded sensor data

Standards: Rehtac Cortex 3.2.0 @ 12f9635, pack sector/engine. Registered on Sector_Ops #51 **before any sensor value is read**
(RS-18, RS-45, SC-16). Request: Michael, chat 2026-12-17 (task 4 of the Water Temp rubric direction). Owner: Water Temperature
Brain (`water-temp`). Research folder: `research-path sector/engine water-temp` → `SectorResearch/water-temperature`.

## 1. Question

If the DRAFT rubric `water-temp-score-v2` were applied today to the sensor data already on the Mac mini, what candidate value would
it give, from how many lakes, and what can it not grade? **This scores nothing.** The authoritative score stays
`water-temp-level-ladder-v1` = 3.0 (FROZEN). The result is a candidate, non-authoritative value (SC-10), for Michael's decision
whether to adopt the rubric.

## 2. Inputs (all already on disk; nothing is downloaded)

| Input | What | Binding |
|---|---|---|
| T1 cache | `research/band-usgs-2026-11-01/cache/`: 126 gzip files, USGS IV 00010 bodies (`iv-<site>.json.gz`) and Open-Meteo archive daily forcing (`forc-<lake>.json.gz`), fetched 2026-11-01 under the T1 pre-registration | folder hash file `FREEZE.sha256` sha256 `11757ffad7d543c3fbf2c4bcb224eb0fe7525ef12ad33acda270e47423e584bb`; the runner records the sha256 of every file it opens |
| T1 selection | `research/band-usgs-2026-11-01/out/selection.json` (lake → USGS LK sites inside the catalog outline) | sha256 `938b78112987e0cf88f749ee792efe01e37471b38922a0e525099af284227aeb` |
| T1 pre-registration | `PREREGISTRATION_T1_BAND.md` (period 2025-11-01 to 2026-10-25) | sha256 `3ae31a0bbfa1bda58aea3892e7b710de3a68e29ded9195607c90805552fb5742` |
| Production M0 | `tools/research/discovery.py` `m0_daily` / `m0_for_date` (the single research re-implementation of `surface-energy-balance-v2`, k = 0.09; reproduces production to 0.01 C, WT-AUTO-IMPL) | sha256 `e3f78d00afe0eea63e459b85ba42aec4b29e3ead7f11f978a94d8b28bc7423ec` at origin/main 1e3b1f6f |
| Rubric | `docs/brains/scoring/drafts/water-temp-score-v2.json` (DRAFT, adopted: false) | sha256 `9b17fb8a22f09bdf78fd4a94da0fd804869dbdbb59fe59e54fe64b9c6eb6eb32` |
| Exclusions | `WT-SCORE-V2-DRYRUN-1.exclusions.json` | sha256 `a48df0380cc4cad39b3e1009b02a050c202daca346a0cc79934422acac2a8c68` |
| Coverage facts | `WT-SCORE-V2-DRYRUN-1.facts.json` (RECORDED facts with sources; no live read) | sha256 `ef3b73bee6c90b84b0178e875f5657bfd19003e1bbd5e5b25d24525df2b29946` |
| Runner | `tools/research/water_temp_score_v2_dryrun.py` (8 offline tests, synthetic fixtures) | sha256 `9b324bcbd82c4b2e178647946a0577a0778aba1746bb02142ed940bfba18cf9f` |

**Not read, by rule:** any file of a WT-SAT-1 lake (10 scored, 5 training: their names are in the exclusions file and the runner skips
them before opening anything), any protected-lake truth (Guntersville, Wheeler, Wilson, Pickwick), anything under
`wt-sat-1/`, `protected-truth*/`, `validation/valmodel/truth_protected_desc.csv.gz`, and every WT-SAT-1 sealed result.
The WQP grab-sample pools (WT-NOW-2/3/4) are not sensors and are not used.

## 3. Method (fixed; the runner implements it and nothing else)

1. For each lake in the T1 selection, in sorted order: if it is a WT-SAT-1 or protected lake → **LEFT OUT**, files not opened.
2. Otherwise open its forcing and its IV bodies. For each site take the shallowest 00010 series (T1's depth rule). **Night value** on
   lake-local date D = median of the readings whose local clock time, from the offset USGS reports, is in [00:00, 04:00) on D, at least
   3 readings, no-data markers dropped first; a night median outside −1..40 °C is dropped. Several sites → median across the sites
   with a value. (This is the rubric's night rule and WT-SAT-1's truth rule; T1 itself used a sun-angle night mean, so this run's
   per-night values differ from T1's rows by construction.)
3. **Model value** for D = production M0 from the lake's forcing (window D−45..D, 7-day seed, k = 0.09). Pair only nights inside
   2025-11-01..2026-10-25 with an M0 value.
4. **Per lake:** n, RMSE, bias (model − obs), MAE. A lake with n < **60** → LEFT OUT, listed with its count. It never caps anything.
5. **Sets.** A lake is IN_SAMPLE if any of its sites is an M0 calibration sensor (W5 snapshot `inM0CalibrationSet`, 9 sites) or it is
   named in-sample (Lake Marion, the calibration regression-test lake); IN_SAMPLE lakes are reported in their own table and enter no
   dimension. All other lakes at or above the minimum are **HELD_BACK** = the checked set.
6. **Dimensions** (weights from the rubric): sensorAccuracy from the **median** per-lake RMSE of the checked set; fitForPurposeShare =
   share with RMSE ≤ 2.0 °C; seasonalBias = largest |season bias| over seasons with ≥ 300 held-back lake-nights; validationBreadth from
   the checked count; observedCoverage RECORDED (16 of 648, #319 check of 2026-12-16); freshValueCoverage, bandCalibration and
   satelliteCoverage **UNKNOWN** (reasons in the facts file). Gates: breadth (< 10 checked → cap 5.0); publication (0 fresh lakes → cap
   3.0; UNKNOWN does not fire it). Candidate = min(uncapped, cap), with completeness = scored weight.
7. **Reported, not scored:** the equal-lake pooled RMSE, the all-nights RMSE, the IN_SAMPLE table, and (context only) nothing from the
   private band: the C2 band is not evaluated in this run.

## 4. Outputs

`SectorResearch/water-temperature/research/score-v2-dryrun-2026-12-18/`: `result.json` (write-once; every input hash, the
dimensions, the candidate, the left-out list), `lakes.csv`, `pairs.csv.gz`. The result is copied to
`docs/brains/scoring/drafts/WT-SCORE-V2-DRYRUN-1.result.json` and its sha256 posted on #51. Manifest item and closeout follow RS-02/RS-05.

## 5. What this cannot settle (stated before the run)

- It grades the **model only**, on catalog lakes with USGS LK sensors that T1 selected, over one year. It cannot grade the Brain's
  live published value, coverage, the band, satellite coverage, TVA (no in-lake TVA temperature series is bound) or CWMS lakes
  (Dworshak, Lake Union: no local night data).
- Some HELD_BACK lakes may still be among the unrecorded 17 LOLO gauges (T1 limit). That is reported, not corrected after the fact.
- One run. If the runner crashes after values are read, the attempt is recorded as such and a re-run needs a new protocol id.

## 6. Threat model

The write-once result file and the posted hashes stop accidental re-runs and quiet edits; they do not stop a deliberate actor with the
same disk. Human review of this record and the #51 trail is the check.
