# Orchestrator deploy: keep and restore the job's memory limit (2026-12-19, approved-work runner)

Scope: fault hardening of `deploy-orchestrator`, merged under the standing approvals (item 3). Background: Sector_Ops #51, comments 7859480883 (failed deploy), 7860052305
(Michael set 2 GiB and asked whether a deploy resets it) and 7860620934 (it does, and the rollback did not restore it). **Nothing was deployed; no live setting changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run.

## What changed
- `tools/deploy/job_env.py snapshot` records the memory limit.
- `jobs/brain-orchestrator/deploy-job.sh` with `CARRY_ENV=1` (the workflow's path) deploys with the job's current limit. An unreadable limit stops the deploy before any change.
- `deploy-orchestrator.yml`: verify fails if a carried limit changed; the rollback restores the limit and checks it. Both read the limit recorded in the run's own preflight.

## Consequences
- A deploy of a commit that contains this change keeps the job's 2 GiB, so its dry cycle no longer proves the #353 memory fix at 1 GiB. Read the `publication` peak in `ops-status` instead. Going back to 1 GiB is then
  a separate, deliberate `gcloud run jobs update --memory 1Gi`.
- The workflow file always comes from main and the scripts from the deployed commit. Deploying a commit from before this change, such as `8640dd36` in the batch of comment 7860620934, still sets 1 GiB (the run warns), but a
  failed one now goes back to the previous limit.
- A Cloud Shell deploy without `CARRY_ENV=1` still sets 1 GiB, like every other default of that path.
- The rollback sends memory but not CPU. Above 4 GiB, Cloud Run needs more than 1 CPU (from knowledge, not tested), so restoring such a limit could fail. Not possible at 2 GiB.
- Tests use a fake `gcloud` only. The first real run is the proof.

## Review
Round 2 (ed6834ce): no runtime defect; the step summary row overstated the memory carry for older commits, fixed.

Round 1 (865127ee): no runtime defect; 2 MEDIUM, 4 LOW. Fixed: the wrong statements about what has happened and what the next deploy does, the test path filter and two doc gaps. Left: the CPU limit above.
