# Session record: sector-brain download reduction, fixes 1 and 3 (draft PR, nothing deployed)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. WARNING: the local Cortex HEAD differs from the pin a785035; noted only. Date: 2026-12-18. Branch: `cortex/rtdb-read-reduction-2026-12-18` (from `origin/main` f913dfaf). Machine: Mac mini.

Direction: Michael in chat, 2026-12-17: open the read-reduction fixes as a draft PR; every Brain's output stays byte for byte the same, with a before/after proof on a recorded cycle; no score, rubric, validation, switch, Remote Config, rules or customer-visible change; the activity-list index (a rules change) is not touched; nothing is deployed. Later: "Drop fix 2 for now. Build fixes 1 and 3 only." Background: Sector_Ops #51 comments 7830884021 (overage report), 7830978829 (Michael's step A: all volume is `sector-brain`, about 27 MB an hour, none while the scheduler is paused), 7831147577 (corrected accounting).

## Done
- **Fix 1, connection reuse** (`jobs/brain_platform/sector_brain_platform/rtdb.py`). `BrainRtdb`'s default transport is now `KeepAliveTransport`: one kept-open HTTPS connection per thread instead of a new TLS connection per request. The method, path, query, body, `User-Agent` and `Content-Type` are what urllib sent, and so are the status and decoded text. Redirects, other hosts and configured proxies still go through urllib. A GET on a reused connection that the server had closed is sent once more on a fresh connection. Any other failure, every PATCH included, is raised into `BrainRtdb`'s existing retry and backoff. Injected transports (tests) are unchanged. A redirect is re-sent through urllib only where urllib follows it (a GET answered 301/302/303/307/308); any other 3xx, a PATCH's included, is returned after one send. Connect and send failures are raised as `URLError`, as urllib does, so the recorded error text is unchanged. Every `BrainRtdb` user gets it: Orchestrator, scorer (8 threads), the Publisher (`RtdbRestPublisherClient` wraps `BrainRtdb`, so its one-GET-per-key readback is covered) and Brain jobs.
- **Fix 3, whole-node reads reused within a phase** (`jobs/brain-orchestrator/orchestrate.py`, `CycleReads`). `/brains`, `/health/brains`, `/jobs`, `/scores` and `/sources` are read once per phase of the cycle.
  - A copy is dropped before any write by this process at, under or above it.
  - Every copy is dropped after the execute, publication, scorer and shadow-lane stages, and before the health mirror. Those are the points where another process or client may have written. Every copy is also dropped just before the cycle reads `/brains` and `/health/brains` together, so both come from the same moment, as before.
  - Shallow reads and every other path always go to the database.
  - Copies are deep.
- `verification/rtdb_read_reduction/replay_cycle.py` and `evidence-2026-12-18.json`: the before/after proof (below).
- Tests: `jobs/brain_platform/tests/test_rtdb_keepalive.py` (21) and `jobs/brain-orchestrator/tests/test_cycle_reads.py` (16).

## Before/after proof (what was compared)
An offline replay with no network: every connection and name lookup except 127.0.0.1 is refused. A local stand-in for the RTDB REST API serves one recorded tree, built from the repository's control-plane test world plus the Lake golden run copied to 294 lakes. It counts GETs and TCP connections. The clock is frozen, and Cloud Run, Scheduler and Brain-plan answers are fixed stand-ins. Everything else is real code:
- the real `orchestrate.main(["--publish-health", "--publish-engineering-status"])`, with the real `BrainRtdb`, `sync_jobs`, control plane, health plane and cycle record;
- the real scorer (`score_brains.main`, run in-process so the guard covers it);
- each started Brain writing its registry row and health through its own client while the cycle runs;
- a 1,176-key Lake plan applied through `RtdbRestPublisherClient.update` (its key guard refused none), with the Publisher's readback before and after.

Two scenarios ran on `origin/main` (before) and on this branch (after):
- **busy:** 4 Brains started.
- **quiet:** one unmeasured warm-up cycle first, so the measured cycle starts nothing and skips the scorer.

Compared and identical in both scenarios, byte for byte:
- every PATCH body, in order;
- the final database tree (sha256);
- the full printed cycle log;
- the exit code;
- the Publisher's PATCH and final tree;
- its readback result before and after the apply.

**Sensitivity, and its limit.** With the resets after the execute, publication and scorer stages all removed, the replay reports different writes, tree and log, so it is not vacuous. With only one of them removed it reports nothing: the later resets clear the same copies and nothing cached is read in between, so each one alone is redundant here. The unit tests and the source test pin every reset. A first sensitivity result in 80be17db came from a partial copy of the repository and is withdrawn. Digests are in `verification/rtdb_read_reduction/evidence-2026-12-18.json`.

| | before | after |
| --- | --- | --- |
| Cycle connections (busy / quiet) | 637 / 21 | 14 / 1 |
| Cycle GETs (busy / quiet) | 626 / 18 | 623 / 16 |
| Publisher, 1,176 keys: connections | 2,353 | 1 |
| Publisher GETs | 2,352 | 2,352 |

Not covered by the replay:
- **The publication-coordination stage** (needs an artifact store) and the health mirror. Unit tests cover the cache rules, and a source test pins the resets around them.
- **The conditions-sources projection**, which calls the Engine. It reads only its own node, never a cached one.
- **Error paths of a real Publisher run.** Unit tests cover the transport's error answers and text against urllib.
- **Real Firebase over TLS.** Its keep-alive and idle-close timing are not measured. A kept-open connection the server drops without notice can stall one request up to the 30 s read timeout before the existing retry; a GET on one that is cleanly closed is resent at once.

**Concurrency, not a change in output.** A Brain job started in an earlier hour can write while the cycle runs. Before, two reads of the same node a few seconds apart in one phase could see different values; now they see the first. Which value the first read got was already a matter of timing.

## Expected savings
- **Fix 1: about 330–530 MB a day.** With keep-alive, the 3,600–5,600 requests an hour pay response headers (about 0.5 KB each) instead of a TLS set-up plus headers (about 4–5 KB). About 20–40 processes an hour still each open one connection.
- **Fix 3: about 1–3 MB a day, not the 15–25 MB in comment 7831147577.** The replay shows it removes 2–3 whole-node reads a cycle (`/brains`, `/health/brains`, `/scores`). The other repeats are separated by a write or by another process's stage, so they must be re-read.
- **Expected after both: about 8.5–11 MB an hour, about 200–265 MB a day,** against the 360 MB a day quota. To be confirmed after deploy with Michael's Cloud Monitoring numbers and his request-count profile.

## Review
Independent review round 1 (c4b0dd9e): NOT CLEAN, 2 MEDIUM and 4 LOW. All are fixed in the next commit:
- **M1:** a PATCH answered 3xx was sent twice. Only redirects urllib follows are re-sent now.
- **M2:** `/health/brains` could come from an earlier moment than `/brains`. There is now a reset before they are read together.
- **L1:** connect-error text differed from urllib. It is now wrapped as `URLError`.
- **L2:** the proof claimed more than it showed. Fixed with a DNS guard, Brains that really write, a real quiet hour, the Publisher's guarded client, and a sensitivity run.
- **L3:** test gaps. Added tests for 3xx/4xx/5xx single sends, error text, a stale fresh connection, a timeout, an injected clock, and the new reset.
- **L4:** real Firebase timing is not measured. It is disclosed above.

Round 2 (80be17db): NOT CLEAN.
- **MEDIUM:** the recorded sensitivity result did not reproduce. The single-reset mutant is identical; the first run used a partial copy. Corrected above and in the evidence file.
- **LOW:** the timeout test did not pin that read errors stay bare. Now asserted.
- M1, M2 and L1–L3 were verified fixed.
- The engineering-status record was regenerated after the code change (CI's per-commit certification check); every Kit V1 outcome is unchanged.

Round 3 (a9f33dc3): NOT CLEAN, one MEDIUM. CI's `python-platform` job failed on `test_stale_connection_patch_is_not_resent_by_the_transport`. On Linux the closed connection can show while the PATCH is being sent (`URLError`, as urllib wraps it), not only while the answer is read. The transport was right and did not resend; the test now accepts both forms and checks the cause. The sensitivity correction, the timeout test and the regenerated records were verified.

## Checks
- Suites (Python 3.12, as CI):
  - `jobs/brain_platform`: 1127 passed, 1 failed. The failure is `test_the_engine_mirror_matches_cortex_when_cortex_is_present`. It fails identically on unmodified `origin/main`, because the local Cortex is not at the pin. CI has no Cortex and skips it.
  - `jobs/brain-orchestrator`: 378 passed.
  - `jobs/brain-scores`: 43 passed.
  - `jobs/brain-publisher`: 35 passed.
  - `tools/runner`: 10 passed.
  - `tools/cutover`: 35 passed.
  - `tools/deploy`: 99 passed.
  - `tools/ops/tests`: 32 passed.
- `data-check`: 197 findings on main and on the branch. The only new lines are 2 test-fixture information lines (`/health/brains` in `test_cycle_reads.py`).
- `ops-check --repo`: 0 findings.
- `drift`: unchanged from main (`generation`, `moon`, `weather` in the control manifest).
- Secret scan of the diff: none. The replay's token is a fixed non-secret string sent only to 127.0.0.1.

## Not done (by direction or needs a decision)
- **Fix 2** (scorer reads one per lake): dropped by Michael. Revisit only if the post-deploy numbers are still over quota.
- **The Android `activity` `.indexOn`:** a rules change, so Michael's.
- **Proposed, not built:**
  - gzip (billing effect unverified);
  - a cap on `control/orchestrator.publication.problems` (measure its size first);
  - a cheaper Publisher readback (changes the safety check).
- **No deploy.** Deploying follows the routine-deploy conditions in CLAUDE.md item 8.

## Deleted
Nothing.
