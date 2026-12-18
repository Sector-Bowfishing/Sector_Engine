# Session record: Lake operator-truth v3b, the freeze script (nothing registered, nothing run)

Standards: the Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin 12f9635) was followed and the pack files were not read. Date: 2026-12-18. Branch: `cortex/lake-v3b-freeze-script-2026-12-18`. Approved-work runner.

Approval: Owner approval 2026-12-17 (Sector_Ops #51 comment 7823195955), which names the steps of the draft's section 9 as next. This is step 3.

## Done
- `freeze_v3b.py` and its tests. Three commands: `metadata` (GET only, through the census's own Fetcher and run 2's registered rules), `worklists` and `freeze` (both offline).
- It was written before census run 2 could start (2026-12-18T12:00Z), so no rule in it could be fitted to what run 2 finds.
- Cross-check: given an ideal second gauge at every evaluable lake, it gives the draft's own case C ceiling (93 lakes, 86 cross-agency), by a separate implementation.

## Choices made (each can only remove a candidate; also in the script's `OPEN_CASES`)
- 4.5: only NAVD88, NGVD29, IGLD85, COE1912 and PRVD02 count as a named datum.
- 4.6: a bound USGS, CWMS or RISE fallback the lookup cannot locate is treated like a TVA, NWPS or HADS one. An offset series or a second source with no known location makes the lake's candidates report-only.
- 4.7: a station two lakes have inside their outlines, or exactly as near, serves neither.
- The work-list step prints no count, because the procedure says nobody counts the qualifying lakes before the evidence pass ends.

## Not done
No gauge, level, manual or census output was read and no request was sent. Still open from section 9: census run 2, the `metadata` step on the Mac mini, the HADS parser and the evidence pass, the runner, the registration. No census rule, binding, list, score, rubric, status or published value changed.
