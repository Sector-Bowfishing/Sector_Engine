# Wind: landing the outlook-nights result, the Tahoe plan and the second record search — Session Record

```text
Standards: NOT LOADED. Cortex is not available in this cloud session (CORTEX_HOME unset), so the repository CLAUDE.md was followed. Pin 12f9635.
Branch: research/wind-outlook-landing-2026-12-20 (from 0ccfb355, main 75269db1 merged in) · Host: cloud session (approved-work runner) · Date: 2026-12-20
```
- **Why:** PR #374 landed the Wind branch up to 73b149bd. Four later commits, including a finished result, existed only on `research/wind-real-water-2026-12-19`. Standing approvals 1, 2, 3 and 11 cover this.
- **Landed unchanged:** every file in those four commits. Merge commit, not squash, so the commit with the plan (8c9509ea) stays before the one with the result (0ccfb355).
- **Added:** rows 5 and 6 and two notes in `docs/brains/wind/BANK_ANSWERS_RESEARCH_INDEX.md`, and this record.
- **Corrections to `outlook-nights-2026-12-20/REPORT.md`, found by the independent review** (the report itself is left as written):
  - **"Written and pushed before the run" is not proven.** The plan was pushed at 05:20:11Z and the finished report with its results at 05:20:42Z, 31 seconds later. That is
    very little time to run the tool and write the report. Git shows the commit order and that the pass marks did not change, not that they were fixed before the result was seen.
    The same applies to "plan pushed first" in `2026-12-19-wind-real-water.md`. Treat both passes as exploratory unless the Mac mini has a run log that shows otherwise.
  - Five days ahead, today's source caught **44%** of windy nights (0.4445), not 45%. No outcome changes.
  - Seven days ahead, the note only just passes: 33.6% against the 30% mark, with a 95% range that starts at 29.7%.
  - Where NBM has no reading for an hour, the tool uses today's source. Neither the plan nor the report says so, and the number of filled hours is not reported.
- **Update, 2026-12-20 09:10Z (Mac mini helper, [Sector_Ops#51](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7883984633)); on the helper's report, it answers the first and last corrections above:**
  - **Order of plan and run:** the helper reports, from the session log and file times, that one command ran the tests, committed and pushed the plan, and only then ran the tool
    (plan commit 05:20:10Z, push 05:20:11Z, results file 05:20:20Z, report commit 05:20:40Z). The run takes about 7 to 10 seconds. Git matches the two commit times; the push time
    is the one this session read from GitHub; the rest is the helper's report and was not checked from this repository.
  - **Filled hours:** 0 of 584,752 at every lead checked, so no NBM hour was replaced by today's source.
  - **Re-run:** the helper's re-run of the committed tool (Python 3.9.6) gave a byte-identical `results.json`. On Python 3.12 figures move by at most 0.0003 and both checks still pass.
  - **Unchanged:** it is still a re-check of saved data, not a fresh test. The Wind session had read the earlier results for 3 to 7 days ahead before it wrote the plan; the helper
    found no sign in its log that it had worked out the tomorrow-night or note results first. The 44% and the narrow pass at seven days ahead both stand.
- **Not re-run in this cloud session:** the saved W1 and W1b files are on the Mac mini, so the outlook-nights figures were only checked against the committed `results.json`; all match except the 45% above.
- **Not done:** the research home is on the Mac mini, so `research-path`, `research-check` and the manifest were not run.
- **Tahoe stays on hold:** nothing was anchored, downloaded or scored here.
- **Not changed:** runtime, physics, score, rubric, GAPS, switches, releases, live settings. The NBM switch (WS-3) still needs a comment headed "Owner approval".
