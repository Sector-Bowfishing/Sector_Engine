# Wind: the hidden cutover to Pulse is applied — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Branch: cortex/wind-cutover-2026-12-28 (PR 389) · Host: Mac mini (hourly helper) · Date: 2026-12-28
```
- **Approval:** Michael, 2026-12-28 16:41 CT, Sector_Ops #51 comment 8166676138 ("well lets move wind to pulse"). Recorded in the policies as `owner-approval-2026-12-28/sector-ops-51-wind-on-pulse`.
- **Changed:** the placeholder approvalRef in the runner policy, watchdog policy and publication cutover; `wind.json` marked APPLIED, with each blocker's outcome under `resolvedBlockers`; the cutover plan's status line; the tests that pin the reference.
- **Not a pass:** the 7-day shadow stays INCOMPLETE and WIND-SH-C3B stays FAIL (2.68 mph against 2.408). C3 is waived by the owner. Nothing here is evidence of Wind's accuracy.
- **Mac mini:** the `wind-shadow` archive was copied to `wind-central` on the SSD job-data path (4,086 files, `diff -rq` clean). `wind-shadow` keeps running until the switch-on, so the copy needs a top-up first. The bucket continuity check (`wind_archive_continuity.py`) was not re-run.
- **Not done, still owner steps:** the Orchestrator and Publisher deploys, the first publish (`tools/ops/wind_first_publish.py`), and enabling wind in the execution control with `--max-starts-per-cycle 4`.
- **Not changed:** scores, rubrics, validation status, customer switches, `wind-hourly` (paused), failover (off).
- **Undo:** before Wind has run, revert the PR and redeploy. Once Wind has run, switch Wind off only.
