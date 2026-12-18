# Session record: Lake operator-truth v3b, the runner (nothing registered, nothing run)

Standards: the Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin 12f9635) was followed and the pack files were not read. Date: 2026-12-18. Branch: `cortex/lake-v3b-runner-2026-12-18`. Approved-work runner.

Approval: Owner approval 2026-12-17 (Sector_Ops #51 comment 7823195955), which names the steps of the draft's section 9 as next. This is the runner part of step 5.

## Done
- `run_operator_truth_v3b.py` and its tests. It was written before census run 2 could start (2026-12-18T12:00Z), so nothing in it could be fitted to what run 2 finds. Every command refuses until the locked registration, the frozen list and the evidence files exist and match.
- Matching, the per-lake class and the fleet verdict are v2's own functions, unchanged. The fetch stores raw answers once; the one counted run replays them offline.
- `freeze_v3b.py`: the frozen list now also carries the census's `ivAvailable`. Without it the runner could not tell whether a USGS truth has instantaneous or only daily values. It also carries how the Brain reads each value series (lag, cadence, time zone, CWMS office), taken from the hand-written row where one exists, as the Brain does. No rule changed, and no output of the script exists yet.
- The draft's section 6 now states the last possible window (below).

## Found
- v2's USGS reader uses `waterservices.usgs.gov`, which USGS closes in the first quarter of 2027. By the step dates in the project's migration plan of 2026-11-22, v3b must be on main by the end of 2027-01-19 (before 2027-01-20T05:00Z), with its first night no later than 2027-01-23. USGS's announcement page confirms the quarter; the degradation post with the step dates could not be opened in this session.
- The same closure affects live code. Not changed here, reported on Sector_Ops #51: the Lake Brain's live USGS read has an 8 s cap and `LAKE_USGS_API` defaults to `legacy`; `ClarityStateLoader.swift` and `TributaryFlow.swift` read the old service only.

## Choices made
- A CWMS truth whose interval states no length is matched with v2's 90 minutes (v2's own cadence rule). This can only leave nights unmatched.
- Every report-only candidate is read and listed with its reasons, outside every total.
- A fetch attempt that fails may be tried again, three attempts in all; one can complete. An attempt is also aborted when more than 20 % of a host's requests fail, judged without looking at a level. The draft's section 6 says so.
- The evaluation is never aborted once its start comment has been handed out.
- The request timeout is 180 s, because the old USGS service is being slowed.

## Not done
No request was sent, and no gauge, level or census output was read. Still open from section 9: census run 2, the `metadata` step, the evidence pass, the freeze, the registration. No census rule, binding, list, score, rubric, status or published value changed.

## Review
Independent review, round 1 (d9d1825a): NOT CLEAN, 1 HIGH (Lake Hartwell's hand-written binding was ignored, which would have refused the whole fleet), 6 MEDIUM (lag and cadence not frozen; local storage errors hidden; a signal during `begin`, or one failed read of #51, could burn the one run; an unreachable robots.txt counted as an answer; the deadline was a day late), 6 LOW. Addressed in the next commit. Round 2 (7f9325e7): NOT CLEAN, 1 MEDIUM (a stored answer that became unreadable while the run waited for its start comment dropped its lake), 4 LOW. Addressed in the commit after. Later rounds are on the PR.
