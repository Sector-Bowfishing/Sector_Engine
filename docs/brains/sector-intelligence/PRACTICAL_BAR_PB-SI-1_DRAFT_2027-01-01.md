# PB-SI-1: Sector Intelligence's practical bar (DRAFT, not adopted)

**Status: draft for Michael.** Written 2027-01-01 by the approved-work runner (Claude, cloud session) for row 8 of
[Michael's 2027-01-01 research request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8275940703)
("a validation plan for box 6"). **Nothing here is adopted.** Adopting a bar is Michael's decision, as it was for
[PB-FISH-1](../fish/PRACTICAL_BAR_PB-FISH-1.md). Adopting it would not pass it: Sector Intelligence stays `NOT_VALIDATED`
until it meets every criterion and Michael changes the status (readiness box 6 reads the recorded status).
This draft changes no score, rubric (`sector-intelligence-score-v1` is untouched), validation status, switch or customer view.

## 1. The question it answers

**Can Sector Intelligence tell a bowfisher what is known about a lake right now (level, water temperature, clarity, wind,
fish), how old each fact is and where it came from, without stating anything stale or false, and stay quiet when too little
is known?**

This is the Brain's own charter ([`CHARTER.json`](../../../brains/sector-intelligence/research/CHARTER.json)):
`conditionsAssembly` ("per-factor status with age and uncertainty") is the one prediction it makes, and `recommendation`
is `ABSTAIN_UNSUPPORTED`. The bar tests the assembly. It does not ask whether conditions predict a good night: the past-years
evidence says a combined score does not hold ([SI-NOW-2](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-6811009776);
T0135, conditions add 0.4%), and the charter forbids one.

## 2. Criteria

Thresholds are set here, before any new data is read. Each counted test is locked with a hash on Sector_Ops #51 first and
uses stored runs the code under test has never been scored on.

| # | Criterion | Bar | Data |
|---|---|---|---|
| S1 | **Stated facts are right.** Each fact a pilot evaluation states equals the specialist Brain's published value at evaluation time (value, unit, source Brain and model version) | 0 misses, over ≥ 14 days of stored runs and all 5 pilot lakes, on runs not used before | Pulse's stored Sector Intelligence and specialist artifacts (Mac mini) |
| S2 | **Nothing stale is stated.** A fact older than its Brain's own `staleAfterHours` is never stated as current | 0 cases, same runs as S1 | same |
| S3 | **Ages are right.** Each fact's `observedAt` / age equals the specialist's `generatedAt`, and `freshness.sourceObservationAt` is the oldest input used | 0 misses, same runs | same |
| S4 | **It abstains when it should.** With fewer than `MIN_FRESH_INPUTS` (3) fresh inputs, it states no fact and says why | 0 misses, same runs | same |
| S5 | **It is useful often enough.** Share of pilot evaluations that state at least one fact | ≥ 50% of evaluations in the S1 runs, live (not a replay) | same |
| S6 | **No unsupported output.** No rating, score, window or recommendation in any evaluation | 0, by schema check on every S1 run | `intelligence-evaluation-v1` schema |
| S7 | **Runs and publishes.** Every granted run finishes and hands off | ≥ 14 consecutive days with no failed run | readiness box 2, Pulse run records |

S1 to S4 and S6 are measured on the **live** code's stored output, not on a replay of a branch: a replay shows the code is
right, the live record shows the deployed code is.

**Not required by this bar:** a combined score or recommendation (forbidden by the charter); predicting catch or
fishing quality; lakes beyond the 5 pilots (widening coverage is a later, separate bar); the specialist Brains' own accuracy
(each has its own bar; Sector Intelligence only restates them); customer copy wording.

## 3. Where Sector Intelligence stands (2027-01-01, from posted evidence only)

| # | State | Evidence |
|---|---|---|
| S1–S4 | **Met on replay, not yet on live output.** The freshness fix (PR 396) made 0 misses in 8,152 checks on stored runs it had not seen (SI-NOW-4); the code running now made 4,337. The fix goes live only with the pending Orchestrator redeploy at `eabf4918` | [12-29 morning summary](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8192257713), [12-28 check](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8166032671) |
| S2 (Water Temp) | **At risk.** Sector Intelligence usually started before Water Temp's new result; the wait fix (PR 424) is merged but not live | [session record](../../cortex/sessions/2026-12-30-si-wait-water-temp.md) |
| S5 | **Not measured live.** On past evaluations the 3-fresh rule would state facts in 261 of 465 (56%); the stricter rule in open question 2 would give 29 of 465 (6%) and fail S5 | [12-28 status record](../SECTOR_INTELLIGENCE_STATUS_RECORD_2026-12-28.md) §6 |
| S6 | Met by design; not yet checked by schema on stored runs | `evaluation.py` emits no rating or score |
| S7 | **Not measured over 14 days.** Runs were clean on 12-16 and 12-28; cycles were missed 12-30/31 while the schedule was paused | [12-31 morning summary](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8259589165) |

## 4. The counted test this bar implies (SI-LIVE-1, not locked)

Outline only; a Mac mini session locks it, with its hash, on #51 before reading any result.
1. **Start:** the first stored Sector Intelligence run after the Orchestrator redeploy puts PR 396 and PR 424 live. Runs before that are excluded.
2. **Length:** 14 days, all 5 pilot lakes, every stored run.
3. **Scoring:** the SI-NOW-3b checker for S1–S4 (tolerances fixed in 3b, no change), the evaluation schema for S6, Pulse run records for S7, a count for S5.
4. **One count.** A miss fails the attempt; the cause is fixed on development data and a new 14-day window is locked. No window is reused.

## 5. Decisions for Michael

1. **Adopt PB-SI-1 as Sector Intelligence's bar for box 6?** *Recommend yes.* The other choice is the charter's current
   `fitForPurpose` target ("at least 1 cross-Brain relationship validated"), which asks for a predictive finding that no
   evidence supports today and would keep box 6 closed indefinitely.
2. **S5's 50%.** It depends on open question 2 from 12-28 (keep the 3-fresh-inputs rule). With the stricter rule, S5 cannot pass.
