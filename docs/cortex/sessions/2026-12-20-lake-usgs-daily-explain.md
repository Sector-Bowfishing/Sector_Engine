# Lake: the USGS comparison now says why daily history disagrees (2026-12-20, approved-work runner)

Scope: the Lake part of the USGS move (Sector_Ops #51, owner approval 7858644796 item 2). The 12-20 run (comment 7877462815) found two lakes whose daily history
disagrees and asked an Engine session to choose the daily series for them. **The default is unchanged (`legacy`); nothing was deployed, and no served level, pick,
agreement rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain either:
the Swift build and tests run in CI only. This session did not contact USGS.

## Why the two lakes are not fixed here
| Lake (gauge, parameter) | What the run reported | What is not known |
|---|---|---|
| Monona WI (05429000, 00065, `dv`) | two daily-mean series, both marked Primary: refused; legacy gives 21 days | which of the two legacy serves |
| Murray SC (02168500, 00062, `dv`) | the daily mean is ambiguous and dropped; another statistic is used, up to 0.09 ft off, ending a day earlier | which daily-mean series legacy serves |

The live pins cannot be reused: a daily series has its own id. Naming one by its age or its mark would be a guess, and no single rule picked the right live sensor at
Columbus, Marion and Livingston. The `[usgs-shadow]` line did not name the daily series, so the evidence does not exist yet.

## What changed
`LAKE_USGS_API=shadow` only: a `kind=daily` line with `verdict=disagree` also carries `ogcSeries="..."` (fields in `LAKE_BRAIN_PROVIDERS.md` section 8), as live lines have since
2026-12-19. It covers every series of every statistic the answer held, including dropped and refused ones. No extra request: the rows and the metadata are the ones the read
already fetched. The length limit of `ogcSeries` went from 1,200 to 4,000 characters, because a daily answer can hold several series of several statistics; live lines share the new limit, and a longer text is still cut without a mark.

## Next
1. Mac mini: rebuild the comparison from main and run it. At Monona and Murray, note the 8-character id of the `stat=00003` series whose `same=n/m` has `n` = `m` = `legacyN`.
   If none does, or more than one does, post the whole line. It can mean mixed series or statistics, a revised value, a date v1 lacks, or a series v1 did not return; the line
   cannot tell which.
2. Engine session: name those two series for daily history, as `livePins` does for live readings, with a test each.
3. Both before about 2027-01-02: the 7 clean days must end before 2027-01-11.

## Limits
- Not covered: history built from instantaneous readings (`stat` `iv`), an empty daily answer, and a read that missed its deadline.
- A match over about 22 days shows which series legacy serves today, not that it is the better sensor.
- The list is built inside the timed v1 read. For the usual read of about 22 days that is negligible; on a full-history read that was already close to its 20 s deadline it could turn
  the line into `ogc-timeout`. Not measured.

## Review
Round 1 (58077a1f): no code defect; 1 MEDIUM (step 1 read more into a missing match than the line can show), fixed, and 3 LOW, recorded above.
