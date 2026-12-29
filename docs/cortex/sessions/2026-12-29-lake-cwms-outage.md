# 2026-12-29 — Lake Brain: a CWMS outage must not use up the run

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

## Why
The hourly Lake job went from about 8 minutes to 16-60 on 2026-12-29 and was stopped at its 60-minute limit three times, so no lake levels were handed over. The first suspect, the HADS archive's 429 waits, was wrong. A connection trace of a live run showed requests to the USACE CWMS API going unanswered: one address closed the connection after 2-3 s, the other stayed silent until the 20 s timeout. Each CWMS request is tried three times (about 66 s), and nothing limited the total.

## How much a run depends on CWMS
Counted from the reviewed bindings (294 lakes, 98 batches of three):
- 154 lakes read a live level from CWMS. For 96 it is a backup, for 40 it is the first source with another behind it, and **for 18 it is the only one**. 134 lakes take daily history from it.
- A run makes 186 CWMS requests, or 322 when every daily history is due. With no answers at all that is about 2 to 3.3 hours of waiting, because a batch waits for its slowest lake.

## Change
`CWMSBreaker` (one per run, shared by live levels, guides, operator levels, daily history and backfill):
1. **CWMS does not answer.** After 12 failed attempts in a row over at least 4 CWMS locations, requests fail at once, except every 20th, which is sent as a probe: one attempt with its usual timeout (20 s), so a CWMS that comes back slowly is noticed too. Any answer ends this. No lake uses more than 3 locations, so one lake with dead series cannot cause this rule or the next.
2. **CWMS answers only some requests**, so the streak keeps ending. After 300 s lost to failures over at least 4 locations, each request gets one attempt of 5 s instead of three of 20 s. The count starts again when a probe is answered and after 20 answers in a row. Once failures have cost 900 s in the run it no longer restarts.

A 404 or any other permanent error is an answer. The operator-level requests (`cwmsLevel`) used a separate client; they now go through the same path, still one attempt of 30 s.

| Virtual time, every daily history due | Before | After |
|---|---|---|
| CWMS healthy | 9.5 min | 9.5 min, same requests |
| CWMS down for the whole run | 202 min | 16 min |
| CWMS down, back after 8 min | 17 min, 307 of 322 requests answered | 14 min, 158 answered |
| The same, but answers then take 6 s | 33 min, 307 answered | 23 min, 158 answered |
| CWMS 3 min down, 1 min up, repeating | 37 min, 288 answered | 20 min, 144 answered |
| Half of all attempts fail | 83 min, 283 answered | 21 min, 159 answered |

- **The cost** is in the last column: fewer CWMS answers than a run that waits. A lake that missed its reading or daily history is asked for again in the next hourly run.
- **Probes:** every 10th request instead of every 20th would answer 228 instead of 158 in the 8-minute cases, but a run without any answer would take about 22 minutes instead of 16.
- **No firm upper limit.** The figures assume that a failed attempt costs at most its timeout. In the HTTP client that timeout ends when the response headers arrive. A body that then stalls is cut off only after 120 s without data, for each attempt, and a body that keeps trickling is not cut off at all. The breaker counts the time of such a failure once it ends, but cannot shorten it. The client was not changed.

## What a skipped lake publishes
A skipped request ends as `.exhausted`, like one that timed out three times. The fleet test compares every lake's state, errors and history file with and without the breaker during a full outage. They are the same apart from the text of the reason.
- **History and baseline are kept.** A failed pull adds no rows, and the file is written only when rows were added.
- **A lake with another source** publishes that source's reading with its own time and the usual flags.
- **A lake with only CWMS does not keep its last level.** It is published as `UNAVAILABLE`, with no level and marked stale. This rule is older than this change (`LakeLevelClassifier.evaluate`). The Publisher's customer copy, when it is switched on, then says `UNKNOWN`. The registry text for `DEGRADED` ("last known value kept and flagged") does not match this.

The 18 lakes: Arkabutla MS, Bay Springs MS, Broken Bow OK, Catahoula LA, Don Pedro CA, Fort Peck MT, John H. Kerr NC, Kissimmee FL, Cumberland KY, Oahe ND, Red Rock IA, Sakakawea ND, Shelbyville IL, Washington WA, Logan Martin AL, Salamonie IN, Tohopekaliga FL, Tuttle Creek KS.

## Also in this branch, as its own commit: HADS
The HADS pulls had the same gap: 60 to 480 s of waiting per refused request, with no limit per run. `HADSGate` now allows 300 s of 429 waiting per run and then sends no further HADS request in that run. It did not cause this incident.

## Log
A stopped run used to lose its log: Swift buffers stdout in a pipe, and `swift_artifact_entry.py` held all output until the job ended. CWMS retries, breaker changes and HADS 429s now go to stderr, and the wrapper passes stderr on as it arrives. If the wrapper's own stderr cannot be written, it keeps reading, so the job never blocks on a full pipe. A finished run ends with one line of counts for CWMS and one for HADS. Water Temperature shares the wrapper; exit codes and the stdout tail are unchanged.

No score, rubric, contract, validation status, binding or lake list changed. No request was sent to CWMS or to the HADS archive.

## Checks
- Lake Swift suite: 310 tests, 0 failures, network denied. This Mac's command line tools have no XCTest, so the test files were compiled unchanged against a small local stand-in. The real XCTest run is CI.
- The fleet tests take all 294 lakes through the real `evaluateLake` with the real CWMS reader, a fake transport and a virtual clock. Deliberately broken versions of each CWMS rule, of the HADS limit and of the wrapper each fail the tests.
- Python suites for the platform, orchestrator, publisher, runner, deploy, Lake and Water Temperature: 0 failures. Certification re-collected, outcomes unchanged.

## Standing memory checks (Lake; Water Temperature for the shared wrapper)
| Check | Result |
|---|---|
| 1 Knowledge ownership and storage | NOT_APPLICABLE: no knowledge or store touched |
| 2 Developer-machine paths | PASS: none added |
| 3 Release loading and versioning | NOT_APPLICABLE: loading unchanged |
| 4 Behaviour when a source or history is unavailable | PASS: `LakeCWMSBreakerTests`, `LakeHADSBackoffTests` |
| 5 Separation | PASS: no output path or approval changed |
| 6 Pulse independence | PASS: the limits are in the Lake code, not in the scheduler |

## Found, not changed
- CWMS answers that are slow but arrive (up to 20 s) are not limited per run. Neither are the single timeouts of the other feeds (30-120 s; HADS 300 s). USGS v1 waits 10 and 20 s on a 429 with no total in `v1` mode, which is not in use.
- `HADSGate.wait` lets lakes that wait together wake together, so the 15 s spacing can be broken.
- If a source fails for more than 21 days, or on a lake's first pull while another source succeeds, the missing older days are never asked for again. If reading the stored history fails, a lake with a second source can write a shorter history.
- `LocalLakeBrainArchive.write` is not atomic, so a stop during a write could cut a file short.

## Next
Owner steps: merge, then build and switch the Mac mini's Lake binary. The limits are in the binary. The wrapper changes only after a git fetch of the Engine checkout that Pulse reads, and that fetch brings in everything on main, not only this change.
Owner decision: whether the 18 CWMS-only lakes should keep showing their last level, marked stale, during an outage. That changes the state contract.
