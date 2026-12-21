# Lake: Monona's daily series is named; the USGS comparison lists the readings only the old service has (2026-12-21, approved-work runner)

Scope: the Lake part of the USGS move (Sector_Ops #51, owner approval 7858644796 item 2), after the Mac mini's 12-21 run asked an Engine session for two things.
**The default is unchanged (`legacy`); nothing was deployed, and no served level, agreement rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain either: the
Swift build and tests run in CI only. This session did not contact USGS.

## Monona WI (05429000, 00065, daily mean)
The run found two daily means, both marked Primary and both equal to legacy on all 21 dates, so it could not choose. The start dates can:

| Series | Begins | Could supply the binding's 70 complete years (`historyCompleteYears`) |
|---|---|---|
| `e681beb4` | 1915-09-23 | possible by its start date; not checked |
| `550b351a` | 2023-12-10 | no: three years at most |

`e681beb4` is now named for daily history (`dailyPins`), v1 reader only. It is also what the Engine's own rule would pick (Primary, then no sublocation, then earliest start).
If it is missing from an answer that has the other one, the read is refused.
Not checked: whether the two differ on shared dates before 2026-11-29, and that v1 really returns values back to 1915 (its metadata says when the series begins, not that it has no gaps).
Legacy joins all series, so a full-history pull could still differ from legacy after December 2023.

## Fern Ridge OR (14168000, 62614, live)
It failed on 12-20 and 12-21 because legacy's newest reading is not in v1; 12 of 770 readings have no match. The log did not say which. A `verdict=disagree` line now carries
`legacyOnly=k/n` with those times and levels, and marks a time v1 lists without a value (`LAKE_BRAIN_PROVIDERS.md` section 8). No extra request. The pick and the rule are unchanged, so Fern
Ridge can fail again until the cause is known. This gauge is the lake's third live source, after two Army Corps feeds.

## Next
1. Mac mini: rebuild the comparison from main. After the next full run, post Fern Ridge's whole line if it disagrees, and say whether Monona's `kind=daily` line agrees.
2. Murray SC: still needs its `kind=daily` line; name its series then, as here.
3. Both before about 2027-01-02: the 7 clean days must end before 2027-01-11.

## Review
Round 1 (de690233): CLEAN, 4 LOW on wording (comments and docs), applied after it. All checks were green on that commit.
