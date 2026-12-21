# The status check shows failed Publisher runs (2026-12-20, approved-work runner)

Scope: `tools/deploy/ops_status.py` (the read-only `ops-status.yml` report). Done under the standing approvals (items 1 to 3, 5 and 6). Nothing was deployed; no score, rubric, validation status,
switch, permission, gate or customer path changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was missing
`2026-12-19-publisher-unfinished-bookkeeping.md` left this open: if storage keeps refusing one record, that Brain stops publishing, the Publisher job exits 1 and writes no publication record. The
watchdog judges records, so it does not see that. The Orchestrator's `/jobs/brain-publisher` record should show the failed run, but the status
check, which is what cloud sessions can read, listed only `brain-orchestrator`.

## What changed
The report has one more part: how many `brain-publisher` runs exited 0, failed or ended unclearly in the last 24 hours, whether the newest ones failed, and when and how each failed (at most five).

- It reads Cloud Run's own log lines for that job, not its executions. The status account's role on executions covers only `brain-orchestrator`, and a wider role is a permission change.
- Only known shapes are printed (exit code, signal, memory limit, timeout).
- The gate does not read it and is unchanged. The report still ends normally when this part can't be read.

## Limits
- It reports; it alerts nobody and stops nothing. Someone has to run or read the status check.
- It can't say which Brain failed. The job's own log does.
- **Exit 0 is not a publication.** The job also exits 0 when it held or refused everything (for example `BASELINE_UNRECONCILED`, which writes no record either). The line says so.
- Cloud Run can mark an execution failed after its container exited 0. That verdict is in another log, which this does not read.
- A run whose end is worded in a way this does not know is counted as unclear. "No run found" is not proof that none ran.
- Tested with made-up log answers. The first run from main shows whether the real lines look as expected; the workflow can't run from a branch.

## Review
Round 1 (2a40674e): NOT CLEAN, three medium, four low, three nits. It could say "succeeded" after a newer run it did not recognise, or when nothing was published; and this record wrongly said that
nothing reported a failed run. Fixed, with every failure reason kept, fewer log pages (the report runs before the gate) and tests for the gaps it found.
