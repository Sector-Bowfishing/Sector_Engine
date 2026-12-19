# Why Water Clarity looked 456 hours old (2026-12-19, approved-work runner)

Scope: question 3 of Sector_Ops #51 comment 7859480883, and the one wrong verdict it exposed. Merged under the standing approvals (item 3). Nothing was deployed; no score,
rubric, validation status, run decision, schedule or customer path changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. The live database was not read.

## The answer
`published state 456.25 h old` was the age of `/brains/water-clarity/lastSuccessfulRun`, not of the published clarity. The Publisher skips a section whose content is unchanged, and
`lastSuccessfulRun` is a volatile clock: it never counts as a change. Once Water Clarity is in a steady state its registry section is skipped every day, so the field stands still while the
lake states and `/brains/water-clarity/publication` keep moving. `brains/water-clarity/tests/test_registry_clock_stands_still.py` reproduces it with the real run and the real Publisher planner.

This shows the mechanism, not the live state: nobody has read `/brains/water-clarity/publication` back for this record.

## What it affected
| Reader | Before | Now |
|---|---|---|
| `/control/orchestratorV1` (what Sector Ops mainly shows) | right for Clarity, but a failing Brain that still publishes could read FRESH | same function, moved to `operational_truth.py`; a publication counts only while the recorded health is HEALTHY or WARNING |
| `/control/overview` `stale` | **wrong: STALE** | aged from the newest of the registry clock and a live, complete publication, by the same rule |
| `/control/beta` `BRAIN_STALE` blocker (internal, pilot lakes) | **wrong for Clarity** | follows the overview. No lake's beta verdict changes: `SYNTHESIS_NOT_VALIDATED` blocks every lake while Sector Intelligence is NOT_VALIDATED |
| Orchestrator log | "published state N h old" | "registry lastSuccessfulRun N h old" |

## Left alone on purpose
- **The run decision** still uses the registry clock, so Clarity is "due" every hour and the 26 h grant cooldown sets its real cadence. Harmless, and changing it would move when Brains run.
- `lastSuccessfulRun` itself, and Sector Intelligence's own copy of the rule (`sector_intelligence_brain.py`), which still reports Clarity as STALE in its dependency list.

## Follow-up for the Mac mini
Pulse's `publication.engineRevision` is a hand-set label stamped on every Clarity artifact. The last update recorded on #51 is `sector-engine-00095-rax` (2026-11-13); the Engine now serves
`sector-engine-00109-dar`. A new label would have changed the registry section and moved the clock, so the clock standing since about 2026-11-30 01:53Z suggests the label was not updated after the December deploys. What changed the section on 11-30 is not known.

## Review
Round 1 (934811d8): 1 MEDIUM-HIGH (a failing run's publication would have read FRESH), fixed for both planes with tests; 3 LOW wording points, fixed.
Round 2 (a8a9ee76): 1 MEDIUM (an abandoned `/health/brains/lake-brain` record could have vetoed Lake's publications), fixed: the registry's own health decides; 2 LOW wording points, fixed.
Accepted: a Lake or Water Temp that is steadily DEGRADED with an unchanged registry section reads STALE although it publishes on time.
