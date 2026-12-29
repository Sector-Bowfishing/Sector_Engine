# Fish: a daily hidden run through its existing writer — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Branch: cortex/fish-on-pulse-2026-12-28 · Host: Mac mini (hourly helper) · Date: 2026-12-28 (CT)
```
- **Approval:** Michael, 2026-12-28 16:42 CT, Sector_Ops #51 comment 8166719060 (wire every Brain to boxes 1–4, hidden from users).
- **Finding: Fish can't move to Pulse as it is.** The Pulse path ends at the central Publisher, and `biological-state` may never be CENTRAL: `publication_stage.load_cutover` returns `CUTOVER_LEGACY_COMBINED_FROZEN` (BA-04, PL-10, `cutover_order.json`). It needs the Fish / Biological split (M01–M03) first. The rule keeps Fish on its existing direct writer in the Orchestrator, so that is what this change uses. The branch name predates the finding.
- **Finding: why Fish had no runs.** Its own plan says SKIP until its knowledge version changes. The last run on record is about 2026-10-19 (Fish status record, 2026-12-28).
- **Changed:** `orchestration.plan` also asks for a publish when the last one is at least 24 h old (`REFRESH_AFTER_HOURS`); `run.py` passes the age. The run re-reads the private release, re-verifies every hash and republishes the same knowledge. Matching text in `brain.json` and the operating contract. Tests: `test_daily_refresh.py`.
- **Not changed:** the control manifest, triggers, the writer, path ownership, scores, rubrics, validation status, customer switches. The published `schedule.cadence` text still says "manual (version-driven ...)": changing it would change the certified output, so it is left and noted here.
- **What it is not:** evidence about any fish. `lastSuccessfulRun` shows only that Fish ran and its release verified.
- **Takes effect only** after an Orchestrator deploy, and only if the execution control enables `biological-state`. Its live state was NOT_VERIFIED here (no read access).
- **Standing memory checks:** 1 store and owner PASS (`brain.json`, unchanged); 2 developer-machine dependency PASS (none added); 3 version and digest on load PASS (unchanged, re-run daily); 4 memory unavailable PASS (`test_knowledge_memory.py`, and the tampered-release test added here); 5 separation PASS (unchanged; release approval stays NOT_RECORDED, INTERNAL mode); 6 Pulse independence PASS (runs in the cloud Orchestrator).
- **Checks:** `ops-check` 0 findings; `mission-audit` 4 and `data-check` findings all pre-existing, none in a file touched here.
- **Undo:** revert the commit and redeploy, or switch `biological-state` off in the execution control.
