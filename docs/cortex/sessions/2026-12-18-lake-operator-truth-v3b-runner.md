# Session record: Lake operator-truth v3b, the runner (nothing registered, nothing run)

Standards: the Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin 12f9635) was followed and the pack files were not read. Date: 2026-12-18. Branch: `cortex/lake-v3b-runner-2026-12-18`. Approved-work runner.

Approval: Owner approval 2026-12-17 (Sector_Ops #51 comment 7823195955), which names the steps of the draft's section 9 as next. This is the runner part of step 5.

## Done
- `run_operator_truth_v3b.py` and its tests. It was written before census run 2 could start (2026-12-18T12:00Z), so nothing in it could be fitted to what run 2 finds. Every command refuses until the locked registration, the frozen list and the evidence files exist and match.
- Matching, the per-lake class and the fleet verdict are v2's own functions, unchanged. The fetch stores raw answers once; the one counted run replays them offline.
- `freeze_v3b.py`: the frozen list now also carries the census's `ivAvailable`. Without it the runner could not tell whether a USGS truth has instantaneous or only daily values. No rule changed, and no output of the script exists yet.
- The draft's section 6 now states the last possible window (below).

## Found
- v2's USGS reader uses `waterservices.usgs.gov`, which USGS closes in the first quarter of 2027. By the step dates in the project's migration plan of 2026-11-22, v3b must be on main by 2027-01-20 with its first night no later than 2027-01-23. USGS's announcement page confirms the quarter; the degradation post with the step dates could not be opened in this session.
- The same closure affects live code. Not changed here, reported on Sector_Ops #51: the Lake Brain's live USGS read has an 8 s cap and `LAKE_USGS_API` defaults to `legacy`; `ClarityStateLoader.swift` and `TributaryFlow.swift` read the old service only.

## Choices made
- A CWMS truth whose interval states no length is matched with v2's 90 minutes (v2's own cadence rule). This can only leave nights unmatched.
- Every report-only candidate is read and listed with its reasons, outside every total.
- A fetch attempt that fails may be tried again, three attempts in all; one can complete. The evaluation is never aborted once it has begun to compute.
- The request timeout is 180 s, because the old USGS service is being slowed.

## Not done
No request was sent, and no gauge, level or census output was read. Still open from section 9: census run 2, the `metadata` step, the evidence pass, the freeze, the registration. No census rule, binding, list, score, rubric, status or published value changed.

## Review
See the PR.
