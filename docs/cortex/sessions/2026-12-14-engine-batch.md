# Session record: Engine programming batch, 2026-12-14

Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

Owner request (chat, 2026-12-14): four Engine items, one PR each, independent review on each. Merge only when the review is clean, every check is green, and there is no customer-visible, score, rubric, rules or IAM change. Record each result on Sector_Ops #51.

The owner's "Do not" list was followed: no Orchestrator deploy, no score or rubric change, gated drafts #186/#184/#177/#114/#83 untouched, no branch deleted, nothing published. Nothing ran on the MacBook Pro beyond `py_compile` and git/gh. CI runs the tests.

| Item | PR | Branch | Result |
|---|---|---|---|
| 1. Shared budget for the two USGS 00010 reads | #293 | `fix/water-temp-shared-budget-2026-12-14` | `withDeadline` publishes its deadline (task-local `FetchDeadline`). The legacy 00010 hop and the CWMS sensor read take what is left, less 0.5 s; under 0.5 s left, no request. Worst case is 7 + 1.5 = 8.5 s against 9 s. Tests added. |
| 2. Cycle time and memory | #294 | `obs/orchestrator-cycle-profile-2026-12-14` | Per-phase seconds plus self, child and cgroup peak RSS in the cycle log, measurement only. No clear leak was found. Leading guess (not verified): the scorer reads every profiled lake's two documents, and data growth drives the rest. |
| 3. Watchdog did not trip on Dec 11 | #295 | `fix/watchdog-killed-cycles-2026-12-14` | Cause: no check counted failed cycles. New `CYCLES_FAILING` check reads Cloud Run's own execution records, which exist even for signal 9 kills; policy threshold 4. Replay test included. Remaining gap: a cycle that dies before step 1b needs an external alert, which is an owner IAM/cost decision. |
| 4. Read-only readiness script | #296 | `tools/brain-readiness-gates-2026-12-14` | `tools/ops/brain_readiness.py`: six gates; unverified scores 0 and is flagged; output in the page's shape; GET-only reader. |

Independent review: still pending. Local review agents are barred by the owner rule (no workloads on the MacBook Pro), so the reviews need a cloud session or the approved-work runner. Merges wait for a clean review and green CI.

Cortex gaps: none new.
