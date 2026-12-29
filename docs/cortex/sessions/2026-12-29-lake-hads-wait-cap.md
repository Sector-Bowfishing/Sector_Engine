# 2026-12-29 — Lake Brain: a limit on HTTP 429 waiting in the HADS history pulls

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

## Why
The hourly Lake job went from about 8 minutes to 16-60 on 2026-12-29 and was stopped at its 60-minute limit three times. The process was asleep with no open connection. Likely cause, **not proven**: `hadsDaily` waited 60, 120, 240 and 480 s for every request the IEM HADS archive refused with HTTP 429 (up to 900 s per request), 32 accepted lakes use that archive, and nothing limited the total. The stopped runs left no log, so the 429s themselves were never seen.

## What a failed HADS pull does (read before the change)
`hadsDaily` has one caller chain: `evaluateLake` → `historyDaily` → `daily` → `fleetDaily` → `hadsDaily`. On nil the runner adds a "history: … unavailable" source error and no rows. The history file is written only when the merged rows are non-empty and differ from the stored ones, so it is not touched. The baseline is rebuilt from the stored rows, so it is the same one, and an empty baseline is never written. The live level, guide and other sources are still read and published. The next hourly run asks again; lakes already filled that day are skipped, so progress carries over.

## Change
- `HADSGate` (one per run, shared by all lakes) holds one budget of **300 s** for 429 waiting. A wait is taken from the budget before the sleep, so lakes waiting side by side cannot overspend it. When the next wait does not fit, the archive is closed for the run: later pulls return nil without a request.
- With the 60 s doubling wait, "does not fit" means one of two things: the same request was refused three times, 60 and 120 s apart, or several lakes together used the budget.
- Why 300 s: a usual run of 5-11 minutes stays under about 16; up to five lakes can still recover from a single 60 s refusal; it equals the budget the USGS comparison already uses.
- Without a 429 the requests, their order, the 15 s spacing and the rows are unchanged.
- Log: one stderr line per 429, and one last line of counts, `HADS (IEM): N x HTTP 429, waited W of at most 300 s, G pulls given up, K skipped`.
- A stopped run used to lose its whole log: Swift buffers stdout in a pipe, and `swift_artifact_entry.py` held all output until the job ended. Stdout is now line-buffered and the wrapper passes stderr on as it arrives. The wrapper is shared with Water Temperature; exit codes and the stdout tail are unchanged.

No score, rubric, contract, validation status, binding or lake list changed.

## Checks
- Lake Swift suite: 295 tests, 0 failures, network denied. This Mac's command line tools have no XCTest, so the test files were compiled unchanged against a small local stand-in. The real XCTest run is CI.
- New tests use a fake clock and fake HTTP. Three deliberately broken versions (no shared total, never closing, charging after the sleep) each fail them.
- Python suites, 0 failures: brain_platform 1,290, brain-orchestrator 403, brain-publisher 62, runner 10, deploy 164, Lake 81 (2 skipped), Water Temperature 82 (2 skipped).
- Certification re-collected and engineering status rebuilt: outcomes unchanged, only the source digest moved.

## Standing memory checks (Lake; Water Temperature for the shared wrapper)
| Check | Result |
|---|---|
| 1 Knowledge ownership and storage | Unchanged: no knowledge or store touched |
| 2 Developer-machine paths | PASS: none added |
| 3 Release loading and versioning | Unchanged |
| 4 Behaviour when history is unavailable | PASS: `testARefusedPullKeepsTheStoredHistoryAndBaseline` |
| 5 Separation | Unchanged |
| 6 Pulse independence | Unchanged: the limit is in the Lake code, not in the scheduler |

## Found, not changed
- `LakeFeedHTTP` callers have no total time limit per run. CWMS retries a request three times (about 66 s, more with a `Retry-After` of at most 30 s). USGS v1 waits 10 and 20 s on a 429 with no total in `v1` mode (not in use; its `shadow` mode has a budget). Other feeds try once, with timeouts of 30-120 s (HADS 300 s).
- `HADSGate.wait` lets lakes that wait at the same time wake together, so the 15 s spacing can be broken when three lakes run at once. That could itself cause 429s. Fixing it changes timing without a 429, so it is left for a separate decision.
- If a source fails for more than 21 days, or on a lake's first pull while another source succeeds, the missing older days are never asked for again. If reading the stored history fails, a lake with a second source can write a shorter history. Both predate this change.
- `LocalLakeBrainArchive.write` is not atomic, so a stop during a write could cut a file short.

## Next
Owner steps: merge, then build and switch the Mac mini's Lake binary (the limit is in the binary; the wrapper follows main). The first slow run after that shows in its log whether 429s were the cause.
