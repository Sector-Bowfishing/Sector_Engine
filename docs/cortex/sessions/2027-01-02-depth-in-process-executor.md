# Session record: Depth in-process executor, prepared and inert (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (pinned export; the briefing reports "uncommitted" because the export has no git), pack sector/engine.
Repository `Sector-Bowfishing/Sector_Engine`, branch `cortex/depth-executor-2027-01-02`, from `main` at `85b40987`. Engineering session (Claude, cloud), not an owner approval.

## Scope

Step 3 of Depth's path (Sector_Ops #51, comment 8301914920, and the coordinator note 8301987657): an in-process Orchestrator executor for Depth that stays inert until the control manifest names it. Inspected: `jobs/brain-orchestrator/orchestrate.py` (EXECUTORS, PLANNED_EXECUTORS, plan and execute loop, shadow lane), the control manifest, `brains/depth/runtime/run.py` and `brain.json`, `cycle_watchdog.py` with `watchdog-policy.json`, and `tools/ops/brain_readiness.py`. Not in scope: the new own-curve release, a Publisher customer lane, an Engine feed, and any switch.

## Findings (observed)

- The existing in-process Brains (`biological-state`, `sector-intelligence`) are fixed entries in `EXECUTORS`. The Brains registered disabled (Weather, Moon, Generation) use `PLANNED_EXECUTORS` plus `planned_executors(manifest)`, which only admits an executor when the manifest names exactly its target. Depth now uses the same pattern for an in-process target (`PLANNED_IN_PROCESS_EXECUTORS`, `planned_in_process_executors`).
- Depth today: `executionTarget.kind` is `none`, `activityState` is `PARKED`, the shadow lane is enabled (`control_manifest.json`). So `planned_in_process_executors` returns `{}` and `EXECUTORS` is unchanged.
- The orchestrator image already stages `brains/depth/runtime` (`deploy-job.sh:207`, for the shadow lane). The executor uses the same directory, so no deploy script or image change is needed.
- `run.py --plan` on today's packaged release (`depth-knowledge-candidate-2026-10-20.1`, approval `NOT_RECORDED`) returns `SKIP` with `BLOCKED_AWAITING_APPROVED_RELEASE`, without a network read. `run.py --write` refuses (exit 2) even with `DEPTH_SHADOW_WRITE_APPROVED=1`.
- The watchdog policy does not name Depth, so enabling Depth in the execution control trips `CONTROL_OUTSIDE_POLICY` and halts the cycle.
- Readiness: with kind `none`, box 1 (code live) and box 2 (runs clean) are ✗. With the in-process target named, box 1 reads `/jobs/brain-orchestrator` (✓ when it has run), and box 2 reads Depth's own orchestrator executions (`?` until one finishes).

## Change (safe class: an additive, inert executor with outputs proven unchanged)

- `jobs/brain-orchestrator/orchestrate.py`: `_depth_runtime_dir()`, `PLANNED_IN_PROCESS_EXECUTORS`, `planned_in_process_executors(manifest)`, joined to `EXECUTORS` at import. `shadow_runtime_dir("depth")` now uses the same resolver, and the path is unchanged.
- `jobs/brain-orchestrator/tests/test_depth_in_process_executor.py`: 15 tests. They cover inertness on the live manifest, a full cycle with a control that enables Depth, partial targets, retirement, the target named, disabled in the control, still parked, the real runtime abstaining, the watchdog, and readiness today and once named.
- `docs/cortex/engineering-status/`: `sourceDigest` recomputed over the tracked files (with the new test) and the report rebuilt (`--check` OK). The Wind certification record is the committed one: Wind's suite needs `eccodes`, which is not installed here, and nothing was downloaded. CI re-collects it byte for byte.

## Verification

- Output equivalence: one full fake cycle (world fixture, a control that enables every Brain including Depth, with and without `--dry-run`) on `main@85b40987` and on this branch. The writes, the calls and the log are identical once wall-clock timestamps and `[cycle-profile]` memory lines are removed (write sha256 prefix `9074f43da6fcce36`, dry `8c1744756145389c`, the same on both).
- `jobs/brain-orchestrator` 450 passed. `brains/depth` 529 passed, 14 skipped. `jobs/brain_platform` 1311 passed, 2 skipped. `tools/ops/tests` 174 passed, 1 skipped. `tools/architecture` 197 passed. `tools/brain_certification` 32 passed.
- Pre-existing local failures, also on `main`, caused by missing local packages: `verification/integration/test_wind_package.py` (1) and `tools/research` (3, including `test_wt_sat_1_fit`).
- Cortex: `ops-check` 0 findings. `data-check`, `research-check` and `mission-audit` findings are pre-existing and in files this change does not touch. `worktree-check` KEEP_MAIN only.
- Standing memory checks (Depth): runtime, knowledge and release files are unchanged. The executor loads the packaged release through Depth's own verified loader (BR-11 a, f), and a missing approval refuses. There are no developer-machine paths (BR-10).

## Needs Michael (not done)

Switching Depth on: the manifest target (`kind in-process`, `dir brains/depth/runtime`, `startedByOrchestrator true`) plus `activityState ACTIVE` and a schedule. Also Depth's name in `watchdog-policy.json` (an owner approvalRef), enabling it in the execution control, and an APPROVED knowledge release with `DEPTH_SHADOW_WRITE_APPROVED` on the job. Depth has never run in production. The Engine Depth feed is a public-contract change.

## Cleanup closeout

No local data was created or downloaded. There is one worktree (the main checkout). A scratch clone of `main` for the equivalence run, and `/tmp` dumps, are outside the repository and disposable.
