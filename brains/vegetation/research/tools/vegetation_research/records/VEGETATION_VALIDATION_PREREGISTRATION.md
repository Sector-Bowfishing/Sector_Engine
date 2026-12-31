# Vegetation Brain — Validation Pre-registration (v1)

**Status:** FROZEN before the adoption-cycle validation runs (committed before any scoring in the cycle that produced this file). Changes after a scoring run must be added as a dated **amendment** at the bottom, never by editing the gates. Research basis: branch `docs/vegetation-brain-research` @ `f6772a1d` (`docs/research/vegetation-brain/`).

Scope: **surface-reaching aquatic vegetation** only (floating-leaved, floating mats, emergent belts, surface-topped canopy). **Submerged vegetation is out of scope for observation** and cannot be validated into an "observed" state by anything in this document.

## 1. Observer candidates (defined before scoring)

| Id | Name | Definition |
|---|---|---|
| **S** | single pass | Nearest clear scene (≥75 % of lake cells seen) to the reference date; cell vote only |
| **A** | accepted pass | Clarity-style pass acceptance: the nearest-to-reference scene that **reads ≥ 50 % of the non-plant lake water** (fallback: best coverage ≥ 25 %, else UNKNOWN). One noisy pixel never makes a cell vegetation: a cell needs `plantFraction ≥ 0.5` of its seen 10 m pixels |
| **P** | persistence | Per-cell **median** over accepted clear scenes within ±21 d of the reference date, requiring **≥ 3 accepted scenes**; `plantFraction_median ≥ 0.5`. With fewer than 3 accepted scenes the cell is evaluated as **A** and carries `persistence: INSUFFICIENT` |
| (excluded) | max / second-highest / votes ≥ 2 of N | Research showed these are weak filters (precision 0.21–0.40); **max composites are forbidden** in V1. They may be run only as a documented negative control |

Plant pixel rule (the unit under test, taken from production `derive_water_surface.py`): `NDVI(B8A,B4) ≥ 0.30` on a pixel that is not cloud/shadow/cirrus/snow/no-data (SCL) and not inside the cloud, haze, structure standoffs. Guards that make a cell **UNKNOWN** rather than "no vegetation": insufficient valid pixels (<50 % of the cell seen), cloud/shadow/haze standoff, dark water with unstable ratio (red and B8A both < 0.01 → pixel excluded, cell UNKNOWN if >50 % excluded), glare (SWIR/B8A pattern or Wind disturbance flag when available), shoreline band (cells within 1 pixel of the polygon edge are `SHORE_ADJACENT` and excluded from presence claims), scene–reference gap > 21 d.

## 2. Metrics (all pre-specified)

1. **Shore-distance matching is mandatory.** Negatives are re-weighted to the positives' distance-to-shore histogram (bins 0/15/30/45/60/90/150/300 m). Unmatched AUC is reported only as a warning, never as a result.
2. Cell metrics at the production 50 m cell: precision, recall, F1, IoU, balanced accuracy, and open-water false-positive rate (flagged cells ÷ verified-open-water cells).
3. **Presence-only truth (FWC points, NAS, EDDMapS)** supports recall only; precision/FPR are never computed from it.
4. **Leave-one-lake-out** for any tuned threshold; report per lake and pooled; confidence intervals by bootstrap over **lakes** (not pixels), 2,000 resamples.
5. Survey–image gap ≤ 7 d for headline numbers; 8–30 d reported separately.
6. Negative controls: lakes with NLA 2017 emergent = floating = 0 at **every** station (set built from the data, not from memory) must show lake-level flagged share ≤ 2 %.

## 3. Ground-truth sets and what each may validate

| Set | May validate | Notes |
|---|---|---|
| Snohomish WA dated polygons (5 lakes) | cell presence P/R/F1/IoU, floating-leaf, LOLO | absence is assumed outside mapped beds |
| FWC LTM points (≤10 fleet lakes) | recall only | presence-only |
| FWC LTM lake PAC/PVI sonar | lake-level rank agreement, high/low discrimination | lake-level volume ≠ pixel presence |
| EPA NLA 2017 phab (fleet-joined lakes) | lake-level class/cover agreement; negative controls | shoreline stations; method fixed in §4 |
| USGS UMR LTRM CSV / UMRS 2020 polygons | system-specific presence recall/agreement | turbid river pools; not pooled with clear lakes |
| UMN Minnesota (when acquired) | recall by lake | not yet in hand |

## 4. NLA × Sentinel-2 protocol (fixed)
- Eligible lakes = fleet lakes whose registry polygon (analysis) contains an NLA 2017 site coordinate **and** have ≥1 NLA station row with a cover code; positives = lakes with mean(emergent, floating) station cover code ≥ 1.0 **or** ≥ 20 % of stations at code ≥ 2; negatives = lakes with all stations 0 for emergent, floating and total macrophyte; the rest are reported as "ambiguous" and not scored as positive or negative. Counts are computed, not assumed.
- Scene: S2 L2A within ±21 d of the NLA visit date (summer 2017); if none in the c1 collection, record `NO_SCENE` (do not substitute another year silently; a labelled 2018 substitute may be reported separately).
- Observer score per lake: **shoreline-belt plant share** = flagged cells ÷ seen cells within the 0–90 m band inside the polygon (cells flagged `SHORE_ADJACENT` excluded).
- Metrics: Spearman between belt share and lake-mean (emergent+floating) cover code; lake-level AUC positives vs negatives; negative-control flagged share.

## 5. Gates (validation ladder)

States: `NOT_VALIDATED → RESEARCH → CALIBRATION → PARTIAL → VALIDATED`. Vegetation **begins `NOT_VALIDATED`**.

| State | Entry condition |
|---|---|
| `RESEARCH` | Observer reproduced from production code and scored once on ≥2 independent truth sets; report committed |
| `CALIBRATION` | Thresholds/acceptance rules fixed on a calibration subset disjoint from the evaluation subset; ≥10 truth lakes |
| `PARTIAL` | Surface presence passes **all** of: (a) cell-level precision ≥ 0.80 and recall ≥ 0.70 pooled and for **each** of ≥ 3 independent truth lakes with ≥ 30 positive cells; (b) open-water FPR ≤ 2 % cell-level; (c) NLA lake-level AUC ≥ 0.80 and Spearman ≥ 0.50 on ≥ 15 eligible lakes spanning ≥ 3 regions; (d) negative-control flagged share ≤ 2 %; (e) lower bootstrap bound of pooled F1 ≥ 0.65. A `PARTIAL` claim applies **only to the regions/lake classes that passed** |
| `VALIDATED` | `PARTIAL` plus: ≥ 25 truth lakes across ≥ 5 regions including ≥ 1 turbid reservoir and ≥ 1 southern hydrilla system; temporal persistence validated; density (if exposed) passes §6; pass acceptance behaviour stable across ≥ 2 seasons; independent review |

## 6. Density gate
Density classes (`SPARSE/MODERATE/DENSE`) are exposed only if, on ≥ 15 lakes with density truth (NLA cover codes, Snohomish density, FWC): weighted kappa ≥ 0.40 **and** within-one-class agreement ≥ 90 %. Otherwise the Brain publishes **presence/coverage evidence only** (`coverageClass: NOT_CALIBRATED`).

## 7. Seasonal gate
Seasonal states (`EMERGING/GROWING/PEAK/DECLINING/DORMANT`) are published for a lake only if a ≥ 4-year back-test (2017–2025 where scenes allow) shows that the state assigned by the climatology (lake-specific, not generic-calendar) agrees with the observed accepted-pass belt share class (leave-one-year-out) with exact agreement ≥ 10 points above the generic "calendar-month" baseline **and** within-one ≥ 85 %; otherwise `seasonalState: UNKNOWN` with reason. "July = peak" is never encoded as truth.

## 8. Things that cannot be validated into existence
Submerged observation; species; underwater density; potential habitat as vegetation. Potential habitat is a separate, always `potentialOnly:true` product with its own (non-observation) checks.

## Amendments
**Amendments change definitions, never §5–§7 thresholds. Each cites the evidence that forced it; none was made after seeing a gate-eligible PASS.**

### A1 — 2026-10-14 (after production-code scoring, `notes/06_production_observer_scoring.md`, run on the frozen v1 text)
1. **DARK_WATER (replaces the "red and B8A < 0.01 → pixel excluded, cell UNKNOWN if > 50 % excluded" rule in §1).** As written it blanked 40–58 % of clear-lake cells and made `NOT_OBSERVED` unreachable. New rule: a pixel is a plant pixel only if `NDVI ≥ 0.30` **and** NIR ≥ a floor (provisional 0.03, to be calibrated label-free on open water of negative-control lakes); a cell is `UNKNOWN(DARK_WATER)` only when ≥ 25 % of its pixels cross NDVI 0.30 but fail the floor **and** plant fraction ≥ 0.2 (borderline). Dark water elsewhere is a valid "not plant" look.
2. **Pass acceptance statistic (replaces "reads ≥ 50 % of the non-plant lake water", which is a Clarity turbidity statistic).** Acceptance uses the share of interior cells that are *known* (seen, not hazy/cloudy/shore). Thresholds are unchanged (≥ 50 %; fallback ≥ 25 %, flagged). The production whole-scene SWIR-DN rejection is **not** inherited.
3. **S (single pass) is evaluation-only.** It is never published as presence (`PASS_NOT_ACCEPTED`).
4. **Burst check.** With ≥ 3 accepted scenes, a scene with ≥ 20 plant cells and > 5× the others' median plant-cell count is excluded as an implausible burst (production: one Storm scene gave 39 false cells at coverage 0.03).
5. **Recall population.** Headline recall is **interior-only** (cells not SHORE_ADJACENT); whole-lake recall is reported beside it. Raw prevalence is the headline for precision; shore-matched numbers accompany it. Negatives: strict-none (< 5 % of any mapped class) headline, buffered-none (no label within 2 cells) secondary.
6. **Frame pinned.** Observer cell = 5 × 5 native 10 m pixels (≈ 50 m). Production `daily.py` runs a 36 m frame; results agree within noise on Snohomish, but the observer contract pins 50 m.
7. **Florida / presence-only classes.** At the observer as scored, recall on Florida point truth is < 0.35; presence-only truth never supports a `PARTIAL` claim for that regime.


### A2 — 2026-10-14 (after the seasonal back-test, `notes/08_seasonal_backtest.md`) — STRENGTHENS the seasonal gate
The frozen §7 compares the lake climatology only with the generic calendar rule. The back-test showed that rule is nearly worthless (exact 0.18 pooled), so beating it by 10 points is a low bar: a trivial "always the lake's most common state" guess scored 0.50 pooled and beat the climatology outright at Istokpoga (0.71 vs 0.53) and Sammamish (0.53 vs 0.39). **From A2, the §7 gate must also beat, by the same ≥ 10 exact-agreement points and per lake class, (b) the most-common-state baseline and (c) persistence of the last accepted pass when it is ≤ 30 days old.** This only makes the gate harder. Result on the existing back-test: pooled climatology 0.56 vs most-common-state 0.50 = +6 points ⇒ **the seasonal gate is NOT passed; `seasonalState` stays `UNKNOWN` fleet-wide.** The no-signal rule used in the back-test (climatology max belt share < 5 % ⇒ NOT_TESTABLE) is the back-test author's and is adopted here as: lakes with no measurable surface signal publish `seasonalState: UNKNOWN`, not a state.

### A3 — 2026-10-14 (before evaluating the shipped V1 observer module) — NIR floor calibration protocol
The provisional absolute NIR floor of A1 (0.03) is calibrated **label-free** on open water of lakes with no measurable surface-vegetation signal that are **not** evaluation lakes: Hartwell SC/GA and Leech Lake MN from the seasonal back-test caches (belt share ≈ 0.3 % and ≈ 1 %). Rule, fixed now: `NIR_PLANT_MIN = max(0.03, 99.5th percentile of B8A reflectance over SCL-water pixels ≥ 100 m from the polygon edge, accepted scenes only)`, rounded up to 0.005. No truth label (Snohomish, NLA, FWC, UMN) is used to choose it, and it is then **frozen** for all scoring. The evaluation of `jobs/vegetation-brain/vegetation_brain` (the shipped module, not a replica) follows §1 with A1/A2 and the gates unchanged: Snohomish (cell P/R/F1/IoU, LOLO), NLA 2017 (§4), FWC (recall only), with Snohomish ≥ 30-positive-cell limits making gate (a) NOT_TESTABLE unless more floating-leaf lakes are added. Results from the earlier non-V1 observers (notes 06, 07) are not evidence for the V1 module.

### A4 — 2026-10-14 (after `notes/11_v1_module_evaluation.md`) — observer v0.2 and a strict dev/test split
**Evidence that forced it (A3 was my own flawed protocol, kept as a negative result):** the frozen A3 calibration produced `NIR_PLANT_MIN = 0.13` (a Leech Lake bloom/ice-shoulder tail) and erased real plants; the pixel-level haze rule (SWIR > 0.02, 100 m standoff) blanked 44 % of Snohomish cells; with those two defects V1 recovered 0 of 24 interior positives and passed no gate. Dark-water blanking (A1.1) was genuinely fixed.

**Observer v0.2 (implemented in `observer.py`, tests included):**
1. *NIR floor is per scene and adaptive:* `floor = max(0.03, q99.5 of NIR over the scene's own open water)` where open water = SCL water, NDVI < 0.10, ≥ 100 m from the edge, ≥ 1,000 pixels; a tail above 0.10 marks the scene `BLOOM_AMBIGUOUS` (every cell UNKNOWN). These four constants are **fixed, not tunable**. A3's global calibration is withdrawn.
2. *Haze parameters are explicit:* `haze_swir` (default 0.02) and `haze_standoff_px` (default 10).

**Split (fixed now, by lake, before any v0.2 scoring):**
| Set | Lakes | Use |
|---|---|---|
| DEV | Snohomish: **Roesiger, Serene**; NLA: eligible lakes whose `sha256(lakeId)` first byte is even | the only data the two haze parameters may be tuned on |
| TEST | Snohomish: **Bosworth, Blackmans, Storm**; NLA: odd first byte; FWC points; UMN; SFWMD; UMR Pool 5; the 2018–2019 NLA secondary | scored **once**, with the frozen parameters, never used to choose anything |

**Tuning rule (DEV only):** grid `haze_swir ∈ {0.02, 0.03, 0.04, 0.06, 0.10}` × `haze_standoff_px ∈ {0, 2, 5, 10}`; observer A. Choose the setting that maximises DEV interior cell F1 (raw prevalence, strict-none negatives) **subject to** DEV open-water FPR (known cells) ≤ 2 % and DEV-NLA negative-control flagged share ≤ 2 %; ties → fewer UNKNOWN cells, then the larger `haze_swir`, then the smaller standoff. The chosen pair is written to a file with a timestamp **before** the TEST run and then frozen. If no setting meets the constraints, the constraint-violating minimum-FPR setting is NOT used: the verdict is "no admissible setting" and the observer stays at the defaults.

**TEST reporting:** all gates of §5 for observers S (evaluation only), A and P with the frozen pair; any gate whose population is too thin is NOT_TESTABLE, never relaxed. No re-tuning after TEST, whatever it shows. A result that fails remains in the record.

**Gate (c) caveat (declared now, not an excuse later):** NLA stations are shoreline plots (162 of 467 stations lie 10–90 m from the edge, 191 within 10 m in the unclaimed shore band), so the interior-belt statistic is not co-located with the truth. If gate (c) fails on TEST this is reported as a failure of the V1 *design* to be validated against NLA, with the co-located-truth requirement listed as a blocker, not as a pass.

### A5 — 2026-10-14 (after `notes/12_v02_dev_test_evaluation.md`) — v0.3 = one implementation fix, NOT evaluated
**Result being answered:** on the one-shot TEST, v0.2 passed no gate ((a) and (e) NOT_TESTABLE, (b) literal pass, (c) AUC 0.72 / Spearman 0.22, (d) Keystone 11.3 %). The DEV set had one effective positive lake and two scored negatives, so the A4 tuning chose a degenerate pair (`haze_swir` 0.10, standoff 0 — the haze guard effectively off); that is recorded as a negative result of the DEV design, not as a validated haze rule.
**Change (v0.3):** the scene's open-water NIR tail for the adaptive floor now excludes cloud / cirrus / shadow / snow zones (the tail was reading cloud and smoke as bloom: `BLOOM_AMBIGUOUS` blanked 36 % of NLA and 45 % of FWC cell-scenes, including 13 % of clear Guntersville scenes). The evaluated pair becomes the module default (`HAZE_SWIR_DEFAULT = 0.10`, `HAZE_STANDOFF_DEFAULT = 0`) so that what ships is what was tested, with an explicit limitation. No quantile or cap constant changed.
**Status:** unit-tested only. **TEST has been consumed:** any real-data evaluation of v0.3 needs lakes/years not used in A4's TEST (see blockers) or new co-located truth; none of this changes the validation state, which stays `NOT_VALIDATED`/`RESEARCH`.

### A6 — 2026-10-14 (after the 8-lake pilot and the fleet shadow run) — lake-level presence on SHARED evidence
**Evidence that forced it (disclosed plainly):** the pilot (8/8 PRESENT) and then the fleet shadow run (492 of 547 observed lakes, 90 %, PRESENT) showed the first shared-evidence rule (observed grass ≥ 1 ha) does not discriminate. This amendment was written **after seeing those counts**, so it is a design correction, not a pre-registered test; its constants are derived from §5(b)'s existing tolerance, not fitted to the distribution:
* `PRESENT` requires observed grass share **> 2 %** of the lake (the pre-registered open-water false-positive tolerance, §5(b)) **and** ≥ 1 ha.
* `NOT_OBSERVED` requires a non-fallback accepted look **and** share **≤ 0.5 %** (a quarter of the tolerance, a convention).
* Between 0.5 % and 2 % the state is **`UNKNOWN` (`BELOW_NOISE_TOLERANCE`)**: the share cannot be separated from the observer's tolerated false-positive rate; it is not "none".
* Persistent **zones** (cells that are grass in ≥ 50 % of ≥ 2 looks) are the location evidence; a lake-level share is a coarse summary only.
No gate threshold, TEST set or validation state changes. A large lake whose real vegetation is a small share (e.g. Okeechobee's marsh outside the registry polygon) will read UNKNOWN: that is the correct honest output for this evidence.

### A7 — 2026-12-27 (before any imagery for it was read) — wet-canopy development protocol
**Evidence that forced it:** gate (d) failed on Keystone OK (11.3 %). An offline check on the consumed NLA cells found the false share is spatially persistent (13.4 % of cells read plant in at least half of their looks, 2017–2019), so repeat looks cannot remove it. The suspected cause, not established, is vegetation or ground above the waterline inside the registry polygon.

**Status of this stage: DEVELOPMENT on consumed lakes. It can pass no gate and changes no validation state, threshold in §5–§7, or runtime default.**

* **Data:** the NLA 2017 lakes already classed POS or NEG (`nla_lake_classes.csv`, consumed). Sentinel-2 L2A from the public `sentinel-cogs` bucket. *Summer looks:* ±21 d of the 2017 visit. *Cold looks:* 1 Nov 2017 – 30 Apr 2018. A look needs ≥ 50 % of lake pixels clear by SCL (not cloud, shadow, snow or no-data); at most 5 summer and 4 cold looks per lake, least scene cloud first. Selection never sees a plant result.
* **R0 (baseline):** observer v0.3, persistence mode, unchanged.
* **R1 (cold-season water):** a plant cell stays PLANT only if the median over ≥ 2 cold looks of its share of SCL-water pixels is ≥ 0.5. Below that it becomes UNKNOWN; with < 2 cold looks it becomes UNKNOWN. It never becomes NO_PLANT.
* **R2 (wet canopy):** a plant cell stays PLANT only if the median over the accepted summer looks of its plant pixels' mean B11 reflectance is ≤ t, t ∈ {0.08, 0.10, 0.12, 0.15, 0.20}. Otherwise UNKNOWN.
* **R3:** R1 and R2 together, same grid.
* **Admissible** only if ALL hold: pooled NEG flagged share ≤ 2 %; no single NEG lake > 5 %; lake-level POS-vs-NEG AUC no lower than R0; and ≥ 80 % of R0's plant cells are kept, pooled over POS lakes with ≥ 30 R0 plant cells. Flagged share = PLANT / known interior cells, where cells a rule turned UNKNOWN **stay in the denominator** (a refusal cannot shrink it).
* **Choice:** among admissible settings, most POS cells kept; ties → the simpler rule (R2, then R1, then R3), then the larger t. If none is admissible the verdict is "no admissible rule" and the runtime stays at v0.3. No other rule may be added to this stage after its results are seen.
* **Next stage:** an admissible rule is frozen, then scored **once** on truth that is not in `CONSUMED_TRUTH`, through `holdout.py`, against the unchanged §5 gates.

**A7 result — 2026-12-27 (development, consumed lakes; passes no gate).** 1.87 GB read. 7 NEG and 12 POS lakes were readable (Buchanan TX, Eagle Creek IN and Hamilton AR had no usable summer look; Mead NV had no tile list). Admissible: R2 at t = 0.12, 0.15 and 0.20. R1 and every R3 setting failed the 80 % retention rule. **Chosen by the fixed rule: R2, t = 0.20** (most POS cells kept).

| Rule | NEG pooled | Worst NEG lake | AUC | POS cells kept |
|---|---|---|---|---|
| R0 | 3.46 % | Keystone 8.7 % | 0.74 | 100 % |
| R2 0.12 | 0.12 % | Keystone 0.2 % | 0.82 | 83.6 % |
| R2 0.15 | 0.50 % | Keystone 1.1 % | 0.79 | 91.4 % |
| **R2 0.20** | **1.57 %** | **Keystone 3.8 %** | **0.79** | **97.9 %** |

Limits, stated now: Keystone alone still exceeds 2 % at t = 0.20, AUC stays just under the 0.80 gate, only 5 POS lakes had ≥ 30 plant cells, and most lakes had fewer than 3 accepted looks, so persistence was often not in play. On Keystone, 62 of 2,600 flagged cells read as water in the cold season, which is consistent with plants or ground above the waterline, but **not established**: the same check reads 0 of 248 flagged cells as cold-season water at Box Butte NE, a lake with surveyed plants, and no water-level or elevation data was used.
This stage scores all interior cells (Keystone baseline 8.7 %); gate (d) uses the 0–90 m belt (11.3 % earlier), so gate (d) itself was not rescored.
*Selection deviations, none of which saw a plant result:* the fetch stopped a lake's season after 14 tried dates or when scene cloud passed 80 %, which cut some searches short (Box Butte and Habeeb kept 2 of 4 cold looks), and scenes with a missing file were skipped.
One scoring defect was fixed after a first run that produced no result at all (scene dates were parsed from the folder name, so every look was out of window). No rule changed.

### A8 — 2026-12-27 (before any file of this truth was opened) — single-use backtest of R0 and R2 (t = 0.20) on the Sacramento–San Joaquin Delta
* **Truth:** Khanna, Ustin, Hestir et al., Delta genus and community class maps from airborne spectroscopy, doi:10.5063/F1HH6HJX, CC BY 4.0. Truth id `delta-ca-airborne-classes-2019-2020`. Years **2019** (23–28 Sep) and **2020** (15–18 Jul), the two recent years whose metadata states whole-Delta coverage. 2018, 2021 and 2022 stay unopened. This truth is itself a classification (stated overall accuracy 89.1 % and 90.4 %), not field points.
* **Units ("lakes"):** built from the map's extent mask only, without looking at classes: mapped (not "masked") area, opened with a 100 m radius, connected components ≥ 0.5 km², at most the 12 largest. The unit mask is the component intersected with the mapped area. Same units in both years; mask = area mapped in both years.
* **Cells:** the observer's own 50 m interior cells. *Positive:* ≥ 50 % of the cell in surface-reaching classes (water hyacinth, pennywort, water primrose, primrose-invaded marsh, emergent marsh). *Strict open water:* ≥ 80 % water and < 5 % of all vegetation classes including submerged. All other cells (submerged, mixed, soil, dry vegetation, riparian, shadow) are ambiguous: excluded from the gates and reported separately.
* **Looks:** Sentinel-2 L2A within ±21 d of the mid-flight date, ≥ 50 % of the unit clear by SCL, the 5 nearest in time. Observer v0.3 in persistence mode, then R2.
* **Scoring:** precision = flagged positives ÷ (flagged positives + flagged strict water). Recall denominator = positive interior cells the baseline could read; a cell R2 refuses **counts as missed**. FPR = flagged strict water ÷ readable strict water. A unit's two years are pooled. F1 bound: 2.5th percentile of 2,000 bootstraps over units.
* **Gates tested:** (a), (b), (e), thresholds unchanged. (c) and (d) are NOT_TESTABLE here. **R2 at 0.20 is the candidate under test; R0 is reported beside it and cannot be promoted by this run.**
* **Also reported, never gating:** recall on floating classes only; share of submerged-dominated cells flagged; precision counting every non-positive readable cell as an error; shore-distance-matched FPR.
* **Limits, stated now:** the units are connected parts of ONE tidal system in ONE region. Even a full pass is not three independent lakes in the sense intended by §5, supports no claim outside the Delta, and does not change the validation state, which is the owner's decision. Tide differs between flight and satellite.
* **Single use:** through `holdout.run_once`. No re-tuning after it, whatever it shows; the truth id then joins `CONSUMED_TRUTH`.

**A8 result — 2026-12-27 (sealed, single use; truth id now in `CONSUMED_TRUTH`).** 12 units; unit03 was refused in every look (`BLOOM_AMBIGUOUS`), so 11 were read. 7 units had ≥ 30 positive cells.

| | Precision | Recall | Recall, floating only | Open-water FPR | F1 lower bound | (a) | (b) | (e) | (c), (d) |
|---|---|---|---|---|---|---|---|---|---|
| R0 (v0.3) | 0.997 | 0.998 | 0.998 | 0.08 % | 0.991 | PASS | PASS | PASS | NOT_TESTABLE |
| **R2 (0.20), the candidate** | 0.997 | 0.924 | 0.865 | 0.08 % | 0.912 | PASS | PASS | PASS | NOT_TESTABLE |

Every PASS is on connected units of one system, not on independent lakes.

**This is weaker than the table looks. Read with it:**
* **Trees are flagged as aquatic plants.** The protocol set riparian cells aside. A post-hoc count (gates nothing) shows R0 flagged 10,835 of 10,866 readable riparian-dominated cells and R2 still flagged 10,205. Counting riparian, dry vegetation and soil as errors, precision is about 0.64 (R0) and 0.65 (R2), under the 0.80 gate. The pre-declared strict figure, where every non-positive cell is an error, is 0.48 for both.
* **One unit decides the pooled figures.** unit01 (199.7 km²) holds 93.8 % of the positive cells and 92.7 % of the strict-water cells. The other six units that count for gate (a) have 32 to 472 positives; unit08 has only 9 strict-water cells.
* **Mixed cells are flagged too.** 4,250 of 26,703 set-aside cells that are mostly water (16 %) were flagged by R2.
* **R2 did not help here.** It left the FPR unchanged, removed 6 % of the riparian cells, and lost 7 points of recall (13 on floating plants). Its benefit is shown only on the A7 development lakes. It is not promoted and stays unwired.
* About 85 % of the positive cells are emergent marsh, the easier class. Submerged-dominated cells flagged: 14.7 % pooled (19.3 % in 2019, 9.4 % in 2020). Shore-distance-matched FPR: 0.17 %, twice the unmatched rate.
* unit03 (5.12 km², third largest) was known to be unreadable before the seal: a rehearsal ran the observer on the real images with a made-up plant map. No plant class had been read and no rule changed.
* One connected tidal system in one region, and the truth is itself a classification. The 2019 file is named `201911` although its metadata states 23–28 September.

**What stands:** in this system the observer separates surface plants, including floating ones, from open water. **What does not:** it cannot tell water plants from trees and other land plants inside a lake outline. No threshold, runtime default or validation state changes; Vegetation stays `NOT_VALIDATED`/`RESEARCH`.

### A9 — 2026-12-27 (before any Minnesota stand geometry was read) — floating-leaf rule: development split and single-use test
**Evidence that forced it:** A8 showed trees flagged as water plants. An exploratory look at the consumed Delta 2019–2020 cells found that the index (B8A − B11) / (B8A + B11) separates floating plants from trees (AUC 0.93) but not marsh from trees (0.66). The grid below was written knowing that result. **Candidate scope is therefore floating-leaved plants only**; a refused cell is UNKNOWN, never NO_PLANT.

* **Truth:** Minnesota DNR, *Floating Leaf and Emergent Aquatic Plant Communities*, GPS-mapped stands (credit: MNDNR; internal testing only, dataset not redistributed). Only survey attributes have been read so far.
* **Eligible lakes:** latest survey per lake with scope "Whole lake, all present communities", method "EWR/Fisheries protocol", 2018–2025, median stand date 15 Jun – 30 Sep, lake ≥ 125 acres. 213 lakes. Lakes in the earlier UMN set (Gull, Minnetonka, Winnibigoshish, Mille Lacs) are excluded by name.
* **Split by lake:** first byte of `sha256(dowlknum)`: even = DEV, odd = TEST. In each, in order of the hash: the first 20 lakes with ≥ 20 floating acres, and the first 10 whose mapped plants cover < 1 % of the lake (all if fewer).
* **Outline:** USGS NHD waterbody (LakePond or Reservoir) containing the survey centroid, else the one overlapping its stands most; dropped if its area differs from the DNR lake area by more than 30 %. A dropped lake is reported, not replaced.
* **Looks:** as A8 (±21 d of the median stand date, ≥ 50 % clear, 5 nearest). Observer v0.3, persistence mode.
* **Cells (interior, 50 m):** *floating* = ≥ 50 % of the cell in FLO stands. *No plants* = < 5 % in any stand. The rest (emergent, mixed, submerged, partial) are set aside from the gates and reported.
* **Candidate rule F(i, n):** a PLANT cell is kept only if, over the accepted looks, the median of its plant pixels' index is ≥ i and the median of their B8A is ≥ n. i ∈ {0.25, 0.30, 0.35, 0.40, 0.45}; n ∈ {0, 0.15, 0.20, 0.25}.
* **Choice on DEV:** admissible = DEV pooled precision ≥ 0.80, DEV FPR ≤ 2 %, and ≤ 20 % of the consumed Delta tree cells kept. Take the highest DEV pooled F1; ties → lower i, then lower n. If none is admissible, **TEST is not opened**.
* **TEST, once, through `holdout.run_once`**, truth id `mn-dnr-flem-test-split-2018-2025`: gates (a), (b), (e) with thresholds unchanged, positives = floating cells. A cell the rule refuses counts as missed. (c) and (d) are NOT_TESTABLE. R0 is reported beside it and cannot be promoted.
* **Also reported, never gating:** precision counting every non-floating cell as an error; precision counting only no-plant cells and partial cells with < 25 % of any stand as errors; share of emergent cells flagged; share of low-plant lakes flagged over 2 %; the largest lake's share of positives.
* **Limits, stated now:** one state, one agency, glacial lakes. A pass supports floating plants on such lakes only and does not change the validation state, which is the owner's decision.

**A9 result — 2026-12-27 (development half only). No setting of F(i, n) was admissible, so no floating-leaf rule exists and TEST was not opened.** Best tree rejection at a usable recall was F(0.40, 0): 17.5 % of Delta tree cells kept, but recall fell from 0.82 to 0.24. No setting reached precision 0.80, because one lake dominated the pooled count:
* All 29 DEV lakes, R0: precision 0.169, recall 0.817, FPR 1.51 %. Leech Lake alone supplied 2,851 false cells.
* 28 lakes without Leech, R0 (post-hoc): precision 0.951, recall 0.817, FPR 0.10 %. Per lake with ≥ 30 floating cells, Birch had recall 0.43.
* **Leech is a truth defect.** Its survey was done in sections over 2019, 2020 and 2021, each labelled "whole lake". 2,380 of the 2,851 cells lie in stands mapped in 2020 and 149 in stands mapped in 2019. Against all three years, 322 stay false (FPR 0.21 %). On the same three-year truth the observer flagged only 32 % of the 9,295 cells at least half covered by any stand (mostly emergent).
* **Leech floating plants were almost all missed:** against the three-year truth, 26 of 533 scorable floating cells were flagged (4.9 %). 527 of the 533 come from the 2020 survey and the images are from 2021, so year-to-year change is possible; the cause is not established. Counting them would cut development recall from 0.82 to 0.49.
* **The refusal depended on that defect** (computed after the A10 run). Without Leech, 8 settings meet the written rule and F(0.40, 0) would have been chosen: precision 0.934, recall 0.237. Without all three multi-year lakes it is still admissible: 0.966 / 0.177. The rule had no recall floor. F(0.40, 0) stays dropped because recall near 0.2 cannot meet gate (a), not because its precision failed.

### A10 — 2026-12-27 (TEST still unopened: no TEST stand geometry, outline or image has been read) — single-use test of the UNCHANGED observer
**Why a new amendment:** the A9 candidate was refused, and A9's "latest survey only" truth is wrong for lakes surveyed in sections. **Disclosed:** this candidate and the truth repair were chosen after seeing the DEV half.
* **Candidate:** R0, observer v0.3 exactly as shipped, persistence mode. No parameter was tuned on DEV.
* **Truth repair (attributes only):** a lake is excluded if it has any other survey in `flem_summary` within 3 years of the survey used. This removes 7 TEST lakes, and Lotus, Clearwater and Leech from the DEV sample.
* **TEST lakes:** odd hash half, A9 eligibility, after the repair: **all** lakes with ≥ 20 floating acres and **all** whose mapped plants cover < 1 % of the lake (not capped, for more evidence).
* Outline, looks, cells, metrics, reports, truth id and limits are as in A9. Bootstrap: 2,000 resamples over lakes, 2.5th percentile of pooled F1.
* **Gates (a), (b), (e), thresholds unchanged**, positives = floating cells, including the requirement that **each** lake with ≥ 30 floating cells reaches precision 0.80 and recall 0.70. DEV suggests that single-lake recall is the likely failure. If (a) fails on it, (a) is reported as FAIL.
* **Known gap:** few trees stand inside these outlines, so this test says little about the tree problem found in A8.

**A10 result — 2026-12-27, single use, sealed. Gate (a) FAIL. Gates (b) and (e) PASS. (c) and (d) NOT_TESTABLE. Vegetation is not validated and its status is unchanged.** Observer v0.3 unchanged; 42 lakes scored (35 plant-rich, 7 low-plant); 3 more dropped because the outline and DNR areas differ by over 30 %.

| Measure | Value | Mark |
|---|---|---|
| Pooled precision / recall (972 **interior** floating cells) | 0.839 / 0.851 | 0.80 / 0.70 |
| Lakes with ≥ 30 floating cells that meet both marks | **6 of 10** | all |
| Open-water false-positive rate (30,353 cells) | 0.52 % | ≤ 2 % |
| F1, lower bootstrap bound | 0.784 | ≥ 0.65 |

* **Most floating plants were never scored.** Of 2,686 cells at least half covered by floating stands, 972 (36 %) are scorable interior cells; most of the rest touch the shore, where the observer makes no claim. **Whole-lake recall is 0.31** (827 of 2,686; computed after the run, required beside the headline by A1 item 5). Shore-matched precision and FPR were not computed.
* **The multi-year exclusion removed a lake with very poor recall** (Leech, development half; see the A9 result). No TEST number changes, but these results do not cover such lakes; 7 TEST lakes were excluded by the same rule and not scored.
* **Not fully in persistence mode:** Rogers and Alexander had 2 accepted looks, under the 3 needed, so a single pass was used. They hold 33 positives and 4,000 no-plant cells.
* **Failing lakes:** precision at Ann (0.61) and Chisago (0.66); recall at Pickerel (0.645) and Middle Crooked (0.652).
* **Stricter views, not gating:** precision 0.780 when cells with under 25 % of any stand count as errors; 0.583 when every non-floating cell does. 36 % of emergent cells were flagged. No low-plant lake was flagged over 2 %. The largest lake holds 13.9 % of the positives.
* **Post-hoc, chooses no rule:** Ann, Peltier and Chisago hold 138 of the 159 false cells. 130 of the 159 lie within 150 m of a mapped stand. Whether they are unmapped plants, later growth or errors is **not established**. 87 of 145 missed cells are only 50–90 % covered by a stand.
* **Protocol note:** five images were labelled as possibly not brightness-corrected; their dark-water values showed the correction was already applied. This was checked before the run.
* The truth id is added to `CONSUMED_TRUTH`. Any later rule needs fresh truth.

### A11 — 2026-12-29 (before any lake below was opened) — VEG-AWAY-1: single-use test of the smaller version, waiting for two owner answers
**Status: written, revised once after an independent review (PR 412), not anchored, not run.** The numbers that decide the result are in `records/VEG-AWAY-1.protocol.json`; `away_test.py` applies them. Hash of every rule except the owner's answers: `3a54c2b3ffac9214984470e2d21b4e030af7d73c85cfda10a68917d4e9d63e03`. A test fails if the rules and this hash part. The rules also pin the hash of `away_test.py` itself, so an edit to the scorer after anchoring is refused.

**Why:** A10 failed gate (a) on single lakes. The owner chose a smaller version: plants away from shore, everything else unknown. He has two open questions (Sector_Ops #51, comment 8159778482). Neither is assumed here. **Disclosed:** both questions, this plan and its sample minimums were written after the A10 results were known.

**Claim under test.** On Minnesota lakes like those tested, a spot away from shore that the detector marks as [plants] is right at least 8 times in 10 against open water, on every judged lake, and the detector finds at least 7 in 10 of the scorable [plant] spots [on each lake]. Everything else is unknown.

**The two answers, fixed now.** "No" to both is the existing, stricter rule and the default if he says no. No answer means no run: silence is read neither as yes nor as no.

| Question | No (default, existing rule) | Yes |
|---|---|---|
| Q1. "Plants found" 70 % mark over all lakes together? | All lakes together **and** each judged lake reach 70 % | Only all lakes together reach 70 %. Each lake's figure is still shown |
| Q2. Say "water plants"? | [plants] = floating. A plant spot is a cell at least half covered by floating stands (as A10). Mostly standing plants are set aside | [plants] = water plants. A plant spot is a cell at least half covered by floating or standing plants together. **Standing plants then count in what must be found, not only in what is right** |

**The other marks keep their values under all four combinations, with two exceptions in how they are applied:**

1. *Low F1 bound on a small sample.* If the sample is below the minimums, a bound under 0.65 now gives INCONCLUSIVE. In A10 it would have been a FAIL.
2. *Lakes with fewer than 3 plant cells.* The smaller version shows nothing there, so any false marks on such a lake are hidden and do not count against it. Its plants count as missed. On the 68 used lakes this hides 2 cells.

The values: precision ≥ 0.80 over all lakes and on **each** judged lake (≥ 30 scorable plant spots); open-water false share ≤ 2 %; lower bound of F1 ≥ 0.65 (2,000 resamples over lakes, seed 20261229). A judged lake with nothing marked misses its precision mark.

* **Candidate:** observer v0.3 unchanged, persistence mode, shown through the plants-or-unknown view of PR 408. The view hides a lake with fewer than 3 plant cells; a hidden cell counts as missed. The code hashes are pinned.
* **Truth:** the Minnesota DNR stands of A9 and A10 (credit: MNDNR; internal testing only, not redistributed), new truth id `mn-dnr-flem-unopened-2017-2025`.
* **Lakes (one list, whatever the answers):** latest survey per lake with scope "Whole lake, all present communities", method "EWR/Fisheries protocol", 2017–2025, median stand date 15 Jun – 30 Sep, lake ≥ 125 acres. Never on an A9 or A10 list, not a sister basin of a lake on those lists (below), no other survey within 3 years, not one of the four lakes excluded by name in A9. From these, **all** lakes with ≥ 20 floating acres and **all** lakes whose mapped plants cover < 1 % of the lake. By survey summary this is **35 + 4 lakes** (counted, not listed). The changes from A10 are 2017, which adds 15 of the 35, and the sister-basin rule.
* **Sister basins (rule added after the review, before any data):** the DNR gives the basins of one lake the same first six digits. A lake that shares those six digits with an A9 or A10 lake is not fresh and is left out, whatever its group. Two lakes that had been on the list are such basins of one used lake; both are out. The rule was chosen without opening anything about them. No two of the remaining lakes are basins of the same lake.
* **Looks, enforced by the scorer:** within 21 days of the survey, at least 50 % of the lake clear, at most 5 images a lake, at most 6 GB in all by the fetch script's own byte records. Anything outside this (a sixth image, for example) refuses the run before the survey is opened; it is not quietly skipped. **After such a refusal, all of that lake's images are cleared and fetched again with the pinned script; nobody picks which image to delete.** The bytes already fetched still count toward the 6 GB. **Scoring starts only after every image fetch has finished.**
* **Outline, cells:** as A9. Lakes whose outline does not fit are dropped and reported, never replaced. Interior 50 m cells. No plants = < 5 % in any stand. The rest is set aside and reported.
* **Before the survey is opened:** at least 25 lakes must have a usable look. If not, the test does not start and the lakes stay fresh.
* **Verdict:**
  * **FAIL** if any mark is missed, whatever the sample size.
  * **INCONCLUSIVE** if no mark is missed but the sample is too small: under 25 lakes read, 8 judged lakes, 300 scorable plant spots or 10,000 no-plant cells, or a mark cannot be computed. A low F1 bound on a sample that small counts as "cannot be computed". INCONCLUSIVE is not a pass and spends the lakes.
  * **PASS** only if every mark is met on a large enough sample.
  * *Why 8:* a detector that meets a per-lake mark on 3 lakes in 4 would pass by luck 42 % of the time with 3 judged lakes, and 10 % with 8.
* **Single use:** the protocol run ledger (RS-45) with a public anchor, start and result on Sector_Ops #51, plus the `holdout.run_once` seal, both in fixed places. A crash after the seal spends the test. No re-tuning and no second wording afterwards; the other wording's figures are shown without a verdict. The truth id joins `CONSUMED_TRUTH` whatever the outcome.
* **Riverside trees, shown with any result:** the detector also marks trees (10,835 of 10,866 tree-dominated Delta cells, A8), and the 2026-12-28 tree rule failed. Few trees stand inside these outlines, so this test can neither show nor clear that fault. A pass may not be used for rivers, reservoirs or other wooded banks.
* **Unscorable shoreline, shown with any result:** share of plant spots found over the **whole** lake, share that could not be scored, and how much of that touches the shore; false marks by distance from shore, and the shore-matched false share that A10 left out.
* **What a PASS would mean:** support for this claim on such lakes only. It is not `PARTIAL`: gates (c) and (d) stay untested, and with Q1 = yes a per-lake miss is still a miss of the existing gate (a), which is reported beside the verdict. The validation state is the owner's decision.

**Chance of passing — DEVELOPMENT ONLY, from 68 already-used lakes. Not a gate.** Each draw takes 32 plant lakes and 4 low-plant lakes with replacement and applies the real verdict (2,000 draws). In brackets: 22 + 3 lakes, the smallest number the test may start with, in case many 2017 lakes have no usable image.

**Which came first, the rules or the estimate? The record cannot prove it.** The first estimates were saved at 00:52 on 2026-12-29, the protocol file was last saved at 00:55, and both reached the repository in one commit at 01:00. The author's own session log shows the marks drafted at 00:50 and only a disclosure sentence added to the protocol file at 00:55, but nobody independent timed that log. What can be checked: the precision, found, open-water, F1 and 30-spot values equal the existing section 5 gates (a test compares them). The sample minimums, the F1 exception and Q1/Q2 are new and were written after A10 was known. The sister-basin rule, the enforced look limits and the scorer pin were added after the estimates, following the review; none of them is a mark.

| Q1 | Q2 | PASS | FAIL | INCONCLUSIVE | Used lakes, all taken as one test |
|---|---|---|---|---|---|
| no | no (**default**) | **1 %** (1 %) | 96 % (90 %) | 3 % (9 %) | FAIL: 10 of 15 judged lakes meet both marks |
| **yes** | no | **16 %** (6 %) | 73 % (63 %) | 11 % (31 %) | FAIL: 13 of 15 meet the precision mark |
| no | **yes** | **0 %** (0 %) | 100 % (100 %) | 0 % (0 %) | FAIL: 12 of 26 judged lakes meet both marks |
| **yes** | **yes** | **2 %** (5 %) | 98 % (94 %) | 0 % (1 %) | FAIL: 22 of 26 meet the precision mark; found 67 % overall, under 70 % |

* **"Water plants" looks harder to pass, not easier, but one lake weighs heavily.** Only 32 % of the standing-plant spots are marked (reviewer's range: 20 to 52 %), so counting them drops the found share from 83 % to 66.6 %. The used lake Movil holds 137 of the 740 standing-plant spots, with 6 marked. **Without Movil the water-plants found share is 70.4 %, just over the 70 % mark.** The "yes" suggested for Q2 on #51 looked at what is right and not at what is found.
* **With Q1 = yes the precision mark on each lake is what usually fails.** Two of the 15 judged lakes (Ann, Chisago) miss it, and about 9 judged lakes are expected.
* **These chances are rough.** They rest on 15 (or 26) judged lakes, in the same state and from the same survey, and assume the fresh lakes behave the same way. For the Q1 = yes, Q2 = no chance the independent reviewer's range is 1 to 67 % (computed when the list had two more lakes and the estimate was 17 %).
* On these lakes 29 % of floating-plant spots are found over the whole lake (21 % for water plants), because about two thirds touch the shore.

**Scorer check:** `away_test.py reproduce-a10` returns every recorded A10 figure exactly (pooled, all 42 lakes, the F1 bound, the gates and the whole-lake recall), and the selection and outline code returns the A10 lake list and all 42 masks unchanged.

## A12 — 2026-12-30 — a tree rule that works where plants die back, and why no sealed test follows yet (DEVELOPMENT ONLY)

**Status: DEVELOPMENT on already-used areas. It passes no gate and changes no threshold in §5–§7, validation state, score, runtime default or protocol. No fresh lake was opened. VEG-AWAY-1 (A11) is unchanged and not run.**

**Rule ("water first", `water_first.py`, research only).** A PLANT cell stays PLANT only if its median B11 reflectance over clear looks from *before* the season (between 20 Oct and 20 May; the looks used are listed below) is ≤ 0.08, that is, if the spot looked like open water then. Otherwise it becomes UNKNOWN, never NO_PLANT. No clear pre-season look also gives UNKNOWN.

**Data, all used before:** 68 Minnesota lakes of A9 and A10 (Leech, Lotus and Clearwater left out by the A11 rule); the Sacramento Delta 2019 and 2020; Mississippi Pool 5 (USGS/UMRS 2015 map, 2018 images).

**Pre-season looks actually used.** Minnesota: autumn and spring, up to 2 each, no winter. Pool 5: 2 autumn and 2 spring, no winter found. Delta 2019: autumn for 9 of 11 units, 2 winter, 1 spring. Delta 2020: 2 winter and 1 spring, no autumn. The windows matter: on Pool 5, autumn alone keeps 84.0 % of floating plants and 0.7 % of trees, spring alone 93.8 % and 8.1 % (reviewer's figures). A rule with looks in all three windows has not been measured in Minnesota or on Pool 5.

| Kept after the rule, detector v0.3 | Floating plants | Mostly standing plants | Trees |
|---|---|---|---|
| Pool 5 (floodplain forest) | 94.6 % → 92.4 % | 97.3 % → 79.4 % | **100 % → 1.6 %** (59 of 3,597) |
| Minnesota, A9 half | 79.8 % → 79.5 % | 27.3 % → 26.0 % | land around the lakes 96.7 % → 1.9 % |
| Minnesota, A10 half | 85.1 % → 85.0 % | 37.2 % → 35.1 % | land around the lakes 96.4 % → 2.2 % |
| Delta (mild winter) | 99.8 % → **12.2 %** | 99.8 % → 5.5 % | 99.9 % → 0.4 % |

* The shares count only cells the detector could read (on Pool 5, 3,597 of 3,920 tree cells and 2,063 of 2,089 floating cells).
* Precision on Pool 5 counting trees, other land and open water as errors: 0.405 → 0.885 for floating or standing plants, 0.264 → 0.815 for floating plants. **This leaves out 3,467 of the 7,240 cells still marked (48 %), which fit none of those classes.** 2,393 of them are mostly class `Sv` (read here as submersed plants, not checked against the map's own key). If every one of the 3,467 is counted as wrong, precision is 0.27 → **0.46** for floating or standing plants and 0.14 → 0.26 for floating plants. That is a worst case, because plants under water or mixed beds can be real plants.
* `Sv` cells are marked as plants 75 % of the time before the rule and 70 % after (2,393 of 3,403). How such cells count must be fixed before any river test.
* On Pool 5, open water (which excludes `Sv`) marked as plants stays at 3.1 %, over the 2 % mark. The map is three years older than the images, so whether that is a detector fault is not established.
* Any limit from 0.04 to 0.10 gives the same picture (Pool 5 trees kept 0 to 5.6 %; measured with the lake-relative detector below).

**Limits.** The 0.08 limit was picked after all three areas had been looked at, so none of these figures is a held-out result. "Land around the lakes" is everything at least 30 m outside the outline, not mapped trees. Pool 5 is one river reach. **In the Delta the rule hides most real plants, so it does not solve trees in mild-winter waters.**

**Trees did not cause the A10 failure.** On 15 judged used lakes the rule leaves the count at 10 of 15 meeting both marks. The failures are fixed-brightness misses and three stubborn lakes:

Lakes with fewer than 3 marked cells show nothing, as in A11.

| Detector on the 68 used lakes, water-first rule on | Precision | Recall | Judged lakes meeting both marks |
|---|---|---|---|
| v0.3 (fixed near-infrared floor per scene) | 0.885 | 0.827 | 10 of 15 |
| Near-infrared above the lake's own open water ≥ 0.04, NDVI ≥ 0.35 | 0.891 | 0.867 | 12 of 15 |
| The same at ≥ 0.06 | 0.921 | 0.818 | 12 of 15 |
| Logistic models with more features, or red-edge and green bands, whole lakes held out | no better | | at most 12 of 15 |

Ann, Chisago and Birch fail in most versions. On Birch the missed beds show no plant signal in the images at all. On Ann the false marks look like the true ones. Survey faults are possible but not established.

**Chance of passing on the 35 + 4 fresh Minnesota lakes** (`away_test.pass_chance`, 600 draws, 200 for the last row; used lakes, floating plants). Rough: they rest on 15 judged lakes and move by a few points with more draws (the reviewer got 40 % at the top of the Q1 = yes range with 6,000):

| Detector | Existing marks (Q1 = no) | Q1 = yes |
|---|---|---|
| v0.3 | 2 % | 19 % |
| Best lake-relative settings (6 tried) | 4 to 8 % | 19 to 37 % |
| Setting chosen on half the lakes, chance taken from the other half | 7 % (0 to 22 %, 20 splits) | not computed |

With Q2 = yes ("water plants") no version is above 4 %. **So no protocol is anchored and the fresh lakes stay fresh.** The lake-relative detector is not put in the repository: it is not good enough to test.

**What would make a real test possible.** The USGS/UMRS 2020 land-cover map (doi 10.5066/P9U46VQP; photographs of 11–26 August 2020) covers the whole Upper Mississippi system with trees, floating, standing and open-water classes mapped together, in a year with Sentinel-2 images. Several pools could be used for development and others kept unseen. Its host refuses automated reads, so a person would have to download it. **No figure from that map has been read; only its metadata.** Pool 5 is excluded from any test on it. A plan would be a new amendment, with the existing marks.

## A13 — 2026-12-30 — why Ann, Chisago and Birch fail, and the river-pool split (DEVELOPMENT ONLY)

**Status: DEVELOPMENT on the 68 already-used Minnesota lakes. No gate, threshold in §5–§7, validation state, score, runtime default or protocol changes. No fresh lake was opened. The 70 % found mark stays on each judged lake (Michael, 2026-12-30: no to pooling "for now: fix those lakes first").**

Detector in this section, unless stated: a research detector, **not v0.3 and not what VEG-AWAY-1 is written for**: near-infrared above the lake's own open water ≥ 0.05, NDVI ≥ 0.35, with the water-first rule of A12.

**Causes**

| Lake | What fails | Cause | How sure |
|---|---|---|---|
| Birch (11041200) | All 43 misses (48 % found) | Every one lies in beds of one floating pondweed (code PN) that the survey labels "Sparse". The images show open water there | Clear |
| Ann (33004000) | 20 of 45 false marks | In ponds joined to the lake only by a channel of at most 40 m. The USGS outline includes them; no surveyed stand lies there | Likely: without them the outline goes from 682 to 639 acres, against the state's 653 |
| Chisago | 8 of 19 false marks | The same, in one side pond | Possible: without it the outline goes from 1,044 to 1,024 acres, still well above the state's 944 |
| Ann, Chisago | The other false marks | Mostly beside mapped beds. The detector marks faint cells | Partly fixed by asking for a stronger signal (0.05 or 0.06 instead of 0.04) |

The false-mark counts are for the 0.04 setting. The survey's density label goes with the misses on three used lakes. Sparse beds hold all the misses on Birch and Green, about half on Middle Crooked (23 of 42), and about a third (79 of 246) over all lakes. Most other misses are in beds with no label:

| Survey label of the floating bed | Cells | Found |
|---|---|---|
| Dense | 123 | 98 % |
| Moderate | 26 | 85 % |
| Sparse | 89 (Birch 43, Middle Crooked 25, Green 21) | **11 %** |
| No label | 1,369 | 89 % |

Two cautions. About three quarters of the sparse cells are one species (PN), so label and species are hard to separate; 12 of the 13 PN cells that are not labelled sparse were found, which weakly points to the label. Green's sparse beds were surveyed about four weeks after that lake's reference date, so timing could matter there. (Species and date figures: independent reviewer.)

**Two possible repairs, both to what is scored, not to the detector**

1. *Side ponds.* Leave out water joined to the main lake only by a channel of at most 40 m, and only if that brings the outline closer to the state's recorded lake area. No plant data is used. It changes 3 of 68 lakes: Ann (21 cells), Chisago (8) and Long (8, all true plant cells).
2. *Sparse beds.* Set aside cells at least half covered by floating beds that the survey labels "Sparse": neither right nor missed. The plan calls a cell a plant cell when a *mapped bed* covers half of it, which is not the same as plants covering half of it.

| Existing marks, every judged lake, 0.05 setting | Judged lakes meeting both marks | Chance of passing on 35 + 4 lakes |
|---|---|---|
| Neither repair | 11 of 15 | 5 % |
| Side ponds only | 13 of 15 | 17 % |
| Sparse beds only | 13 of 15 | 19 % |
| Both | **15 of 15** | 80 % (20 % inconclusive) |

**With both repairs, the result depends on the detector setting:**

| Detector, both repairs | Judged lakes meeting both marks | Chance of passing |
|---|---|---|
| v0.3 with water-first | 12 of 15 | 9 % |
| 0.04 | 14 of 15 (Ann fails) | 39 % |
| 0.05 | 15 of 15 | 80 % |
| 0.06 | 15 of 15 | 80 % |
| 0.05, side ponds cut at 100 m | 14 of 15 (Ann fails) | 39 % |

**The 80 % is too optimistic.** Both repairs and the setting were found by studying these same lakes, and a draw from 15 lakes that all pass almost never fails. If 15 passes in 15 is read as a per-lake chance with a flat prior, 9 or 10 judged lakes all pass about 62 to 64 % of the time, still before allowing for the choice made here. The thinnest lakes at 0.05 are Ann (precision 0.83), Spider (recall 0.77), Pickerel (0.77) and Hinds (0.78). Chisago is about as thin (precision 0.88). Cutting side ponds at 60 m also removes 52 cells from Deer and 6 from North Center, without changing the lake counts. Only 677 of 3,952 stands on the used lakes carry a density label, so unlabelled sparse beds can still fail a lake.

**Repair 1 also changes scoring after the failures were seen.** VEG-AWAY-1 does not include it; it needs a new locked plan that says so.

**Repair 2 narrows the claim** to floating plants other than beds surveyed as sparse, and it was proposed after seeing the failures. **It is therefore Michael's decision, and no test is anchored on it.** What the state means by "Sparse" could not be read: its metadata page needs a browser, and its download host bars automated reads. If he agrees, the plan would show the result with sparse beds counted as well.

**River pools: split fixed before any contents exist here.** Order within each group by SHA-256 of `umrs-2020 pool <name>`; Pool 5 is already used.

| | Development | Unseen until a locked test |
|---|---|---|
| Pools 1 to 13 | 11, 12 | 13, 1, 7, 5A, 6, 4, 3, 10, 8, 2, 9 |
| Pools 14 to 26 | 22, 18, 16, 21, 20 | 19, 17, 26, 15, 14, 24, 25 |

Only two of the first group are for development because Pool 5 is already used from that stretch, and because a sealed test needs many unseen pools there: more water plants are expected in it than further down (general knowledge, not read from the map). The Illinois River and the open river below Pool 26 are unseen reserves. A script must cut out the development pools without reading, printing or summarising the others. If the file cannot be split by pool that way, stop and record it.

**Note on A12:** the 2020 map's metadata file defines `Sv` as "Submersed aquatic vegetation" (`2020_LCU_UMRS.xml`, already in the research home since October, SHA-256 `ecac8d03…`; class definitions only, no map contents). That supports the reading of `Sv` in the 2015 Pool 5 map, whose own metadata does not define it.
