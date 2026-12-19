# Wind: unrun rubric measurements, two measurements run, and a practical bar (DRAFT, 2026-12-17)

Status: **proposal for Michael. It replaces no bar and changes no rubric or score.** The Wind certification rubric v1 (3.3),
BWIS v1 (5.4) and Wind Specialist Capability V2 (6.7) stay as they are, and stay authoritative. Every number below that is not
already in `frozen-scores.json` or `wind-measurements-evidence.json` is a **candidate, non-authoritative** value (SC-10).
Request: Sector_Ops #51, owner direction 7830065303 and Michael's chat of 2026-12-17 ("strong enough for bowfishing").

## 1. Wind rubric measurements that have not run, by effort versus points

The dashboard's Wind strength is the certification rubric v1 (`docs/brains/scoring/frozen-scores.json` `wind`, 3.3, frozen
2026-10-13, 32.65 of 100 raw points). Every item of Wind Specialist Capability V2 has been measured (the zeros there, WI4
strong-wind detection and TI3 wave memory, are measured results, not missing runs).

| Rank | Measurement never run | Rubric item | Points at stake | Effort | Blocker |
|---|---|---|---|---|---|
| 1 | **30-day live reliability** (window 2026-10-08 to 11-06; the frozen block stopped at 5 of 30 days) | cert. dim 8, weight 8 | up to +6.7 raw (+0.67 on 10) | **Low**: evidence already on the Mac mini | none to measure; admitting it is a score change (Michael) |
| 2 | **Night-only direction accuracy** (the product is a night product; the rubric scores all hours) | cert. dim 2 (8), V2 WI2 (5) | 0 under the current rubrics; would matter only if Michael changes the definition (gap WIND-CNF-003) | **Low**: same CAL+H1 rows | rubric governance |
| 3 | **Surface class vs public buoys, new pre-declared season** (rubric v2 credits an accepted method for dim 7) | cert. dim 7, weight 20 | about +10 raw under certification rubric v2 only (exact ≈ 0.41 → credit ≈ 0.51) | **Medium**: pre-register, fetch 2024–25 NDBC Great Lakes buoy seasons (small files), run the frozen M0 method (`wave_fresh.py`) | certification rubric v2 is not the scored version (Michael) |
| 4 | **Exposure ordering vs public shoreline stations** (≥ 40 station-direction pairs, ≥ 2 water bodies, ≥ 3 quadrants) | cert. dim 6, weight 20 | up to +20 raw under rubric v2 | **High**: needs paired instrumented shorelines on the same water body (NDBC/C-MAN, USACE/TVA stations) | same as 3 |
| 5 | **Over-water factor** (land-to-water wind ratio from public over-water series) | the 7.0 certification cap | 0 now (the cap does not bind below 7) | Medium | none |
| 6 | **H2 holdout** (live skill on sealed data) | cert. dims 1–4; V2 WI1–WI4 | could move WI4 (10) if a pre-registered strong-wind method passes | Low, but **date-locked**: sealed until 2027-01-01 | calendar |

## 2. The two cheapest, run today (read-only, nothing fetched)

Files: `/Volumes/DevSSD/Research/SectorResearch/wind-brain/research/practical-bar-2026-12-17/` (manifest item
`practical-bar-measurements-2026-12-17`, sha256-tree-v1 `8b274588…00b7`).

### 2a. 30-day live reliability (rank 1)

Inputs: the saved bucket listing (`remote.json`, sha256 `49bacf76…`, 8,641 objects, 10-07 to 10-23) for 10-08 to 10-19, and the
Pulse `wind-hourly` archive on the Mac mini (10-19 to 11-06 04Z), file contents included. Method: `sector_wind.monitor.milestone`
and `scoreboard.dim8`, reproduced over presence (union of both archives) and NBM availability age (file `retrievedAt` where
present, object creation time from the listing otherwise: an upper bound).

| Condition | Result | Credit |
|---|---|---|
| Completeness, worst lake (NBM and RTMA, 720 hours) | 0.9722 for all 4 lakes. The only gap is 11-06 04Z–23Z (the Pulse archive stopped) | 0.982 |
| Median NBM availability age ≤ 90 min | 67.5 min (listing 67.9, Pulse files 65.2; n 2,800) | 1.0 |
| Fallbacks exercised | 73 catch-up runs (415 Pulse runs, 0 with errors) | 1.0 |
| **Dimension 8** | | **0.982 → 7.86 of 8 points** (frozen: 1.33) |

Candidate score (SC-10): `{rubricId: wind-certification-rubric-v1, scale: 10, class: ENG (operational reliability, not
capability), derivation: MEASURED (approximation, see limits), baseline: 3.3, candidate: 3.9}` (raw 32.65 − 1.33 + 7.86 = 39.18).
The 6.0 and 7.0 caps do not bind. This adds **no wind skill**; it records that the pipeline ran reliably for 30 days.
Limits: two runners (cloud to 10-23, Pulse from 10-19) are joined; listing ages are upper bounds; the canonical scorer was not
run against a single store. Admitting a refreshed block goes through `jobs/brain-scores/refresh_wind_score.py` and is
Michael's call (it changes `frozen-scores.json`).

### 2b. Night-only direction accuracy (rank 2), and the windy-night call

Input: the CAL+H1 rows (`rows.pkl`, sha256 prefix `84074d9a890ab3af`, the same file production scored; H2 is not in it). The
all-hours figure reproduces production exactly (0.7583, n 15,516), and the ≥ 15 mph figure reproduces it too (49 events, POD 0).

| Night hours, both speeds ≥ 2.6 m/s (≈ 6 mph) | Within 22.5° | Within 45° | n |
|---|---|---|---|
| All night hours | **0.878** | 0.979 | 1,379 |
| Observed ≥ 10 mph | 0.909 | 0.982 | 386 |
| By lead (1 / 3 / 6 / 12 / 18 h) | 0.899 / 0.887 / 0.872 / 0.859 / 0.863 | | 328 … 234 |

| Night "windy" call, deterministic NBM, leads ≤ 12 h | Observed events | POD | FAR |
|---|---|---|---|
| ≥ 10 mph | 597 | **0.24** | 0.49 |
| ≥ 12 mph | 210 | 0.13 | 0.53 |
| ≥ 15 mph | 42 | 0.00 | — (never forecast) |

These are re-analyses of data already scored (not a fresh validation), so they are evidence for the bar, not new skill.

## 3. Proposed practical bar: PB-WIND-1 (draft)

Question it answers: **is Wind good enough for a bowfisher to pick which bank to fish tonight, and to know when it is too
rough?** Thresholds are written before any new data is read; each line names the data it is checked on.

| # | Criterion | Bar | Today | Data |
|---|---|---|---|---|
| W1 | Night speed error, leads ≤ 12 h | MAE ≤ 1.0 m/s (2.2 mph) and \|bias\| ≤ 0.5 m/s | 0.84 / −0.04 (all leads) → **meets** | METAR, CAL+H1; H2 from 2027-01-01 |
| W2 | Night direction, good enough to rank exposed banks (both speeds ≥ 6 mph) | within 22.5° ≥ 0.80 **and** within 45° ≥ 0.95 | 0.878 / 0.979 → **meets** | same |
| W3 | Exposed vs sheltered banks on real geometry, and the answer holds when the direction is off by one 22.5° sector | the 18 Wind scenarios pass on every lake shown; robustness check (share of banks that keep their exposure class under ±22.5°) **≥ 0.80**: not yet computed | 18/18 on 4 lakes → **meets (scenarios)**; robustness **not measured** | fetch tables + scenario suite |
| W4 | Wave surface class vs lake buoys | exact ≥ 0.40, within one class ≥ 0.75, severe miss ≤ 0.05 | 0.405 / 0.779 / 0.049 → **meets, with little margin** | NDBC 2020–23 holdout (48,572 rows) |
| W5 | "Too windy" warning at night (≥ 10 mph), leads ≤ 12 h | POD ≥ 0.50 with FAR ≤ 0.60 | deterministic 0.24 / 0.49 → **fails**; the exploratory probabilistic flag was 0.49 / 0.64 on CAL+H1 | H2 one-shot test of the pre-registered methods after 2027-01-01 |
| W6 | Runs on schedule | ≥ 97% of hours over 30 days, median data age ≤ 90 min | 0.972 / 67.5 min over 10-08..11-06 → **meets (past window)**; it has not run since 11-06 | readiness box 2 after the plan's Phase A |
| W7 | Honest answers | never invents a value: unknown wind, missing geometry, stale forecast and unsupported lake give no answer (scenarios S07–S09, S15) | pass on 4 lakes → **meets** | scenario suite |

**Not required by this bar** (kept as limitations shown to the user, and as open research): bank-level field truth, over-water
correction, wave memory after the wind drops, deterministic ≥ 15 mph event detection, university-grade holdout depth.

**Reading today:** W1, W2, W4 and W7 meet the bar; W3 needs one cheap robustness run; W6 needs Wind running again; **W5 fails**
and is the one real product gap: the forecast rarely calls a windy night. Until W5 passes, the practical answer is to show the
speed with its typical error, and not to promise "calm".

## 4. What would be needed to adopt it

Michael's decision to record PB-WIND-1 as Wind's practical bar, **next to** (not instead of) the certification rubric. If
adopted, "validated against its bar" (readiness box 6) would need its own versioned definition; that is a scoring-contract
change for Michael too.
