# Session record: Engine overnight, 2026-12-15

Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

Owner request (chat, pasted 2026-12-15): seven overnight jobs, worked in order without stopping. Anything that needs the owner is batched into one "Needs Michael" list. Branches are prefixed `eng-night-`. Every #51 comment is headed "Engine overnight".

**Rules followed:**
- Nothing deployed or published.
- Scheduler not touched.
- No score, rubric, published value, feature flag, tile, IAM or rules change.
- No branch, data or repo deleted.
- Gated drafts #186/#184/#177/#114/#83 not touched.
- The Mac mini research lanes not touched: WT-SAT-1, Wind R12b, the research ledgers and the Pulse recorder.

**This session runs on the owner's MacBook Pro.** Per the owner rule, nothing heavy ran here: only git/gh, `py_compile`, the stdlib digest helper, and one read-only run of `tools/ops/brain_readiness.py` on a small evidence file. Tests run in CI. Independent reviews must come from a separate review agent, the approved-work runner or a cloud session; local review agents are barred here.

## Results

| Job | Output | Notes |
|---|---|---|
| 1. Readiness on real evidence | #51 comment 7726746931 | RTDB was not readable from here (no token), so the evidence is ops-status run 49478853258 plus the control manifest. Every other gate is UNVERIFIED (0, flagged). Fish and Sector Intelligence 17% (code live ✓); Depth, Vegetation, Generation, Moon and Weather 0% with definite ✗ (no executor); the rest 0% unverified. Raw JSON posted. |
| 2a. Readiness script LOWs | PR #308 `eng-night-readiness-fixes-2026-12-15` | A contract-checked tile with nothing covered gives ✗, not ?. When the probe is present, a Brain with no app tile gives ✗. A per-node `--rtdb` read error is recorded as `readErrors` and the run continues. The fixture uses the real `TILES` keys. |
| 2b. #293 cache LOW | PR #311 `eng-night-water-temp-cache-budget-2026-12-15` | `ConditionsSnapshotProvider.sharedFetch` runs the shared, cached fetch with no inherited `FetchDeadline`. Tests: a short-budget first caller cannot poison it, and the combined deadline holds in real time. The first CI run failed in my real-time test (macOS timer overshoot); fixed in `ec9974c6`. |
| 2c. #294 profile LOW | PR #309 `eng-night-cycle-profile-guard-2026-12-15` | `timed()` can never let the measurement mask the call's result or exception. `mark`/`summary` record `snapshotError`. |
| 2d. #295 watchdog LOW | PR #310 `eng-night-watchdog-list-retry-2026-12-15` | The cycle job's execution listing is retried twice (1 s, 3 s) before the cycle holds; still fail-closed, and logged either way. |
| 3. Login block | #51 comment 7726899131 | Orchestrator deploy, then Engine deploy, then lake level (IAM read grant, settings, tile serve), then a read-only check. Each step has a rollback, and every name was checked in the repo. **IAM cannot be path-scoped:** `roles/firebasedatabase.viewer` is a project-wide RTDB read. Nothing was run. |
| 4. Census run 2 code | PR #312 `eng-night-census-by-state-2026-12-15` | A per-state budget, resumable through write-once attempts and the shared cache, with a combined manifest. It refuses LGC-2026-12-01.1 because those rules have no `maxRequestsPerState`, so a new registration is needed. Estimate: 3,000 per state, about 51k requests in total. Not run. |
| 5. Old PR triage | #51 comment 7727040533 | #10–#16 are in main (ancestry or an equivalent commit): safe to close. #9, #17, #36 and #39 are not in main: decisions for the owner. Nothing closed. |
| 6. Water Temp copy blocker | #51 comment 7727066502 | The Publisher already does per-lake "observed or nothing". Blockers: the Brain scope (5 pilots, no sensors), readiness BETA, and the Publisher switch. 10 sensor lakes were confirmed active this week. Open rule question: whether a nearby LK gauge counts as observed. No code. |

Merges, reviews and the final state are in the close-out comment on #51.

## Reviews and merges (added by the approved-work runner, 2026-12-15)

Each PR was reviewed by a separate review agent. The reviews are posted on the PRs.

| PR | Review | Merge |
|---|---|---|
| #308 | CLEAN at `3616f63f` | `42596583` |
| #309 | CLEAN at `9b9e4a58` | `9e0fa5f2` |
| #311 | CLEAN at `ec9974c6`, confirmed at `c4aed581` (main merged, digest re-recorded) | `a92d343b` |
| #310 | CHANGES NEEDED at `fb9d8e09` (2 MEDIUM), fixed by the runner, CLEAN at `7d61c6ae` | `2296b140` |
| #312 | CHANGES NEEDED at `5f03a1b2` (3 HIGH, 4 MEDIUM) | Not merged |

- **#310 fix:** the re-listing now runs in `main()` before the overlap guard, and an empty listing, or one without this cycle's own execution, counts as a failed attempt. The worst added time is about 64 s.
- **Correction to #311's description:** a production caller does run under a deadline (`ConditionsForecast.swift:272`), so the bug was reachable.
- Nothing was deployed. #309 and #310 take effect at the next Orchestrator deploy, #311 at the next Engine deploy.
