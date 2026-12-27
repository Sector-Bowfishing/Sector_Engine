# Lake: Murray's daily series is named, and a late newest day waits for it (2026-12-22, approved-work runner)

Scope: the Lake part of the USGS move (Sector_Ops #51, owner approval 7858644796 item 2), answering the Mac mini's 12-22 Murray report (comment 7937971085).
**The default is unchanged (`legacy`); nothing was deployed, and no served level, agreement rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain either: the
Swift build and tests run in CI only. This session did not contact USGS.

## Murray SC (02168500, 00062, daily mean)
| Series | Begins | Days equal to legacy | Newest day at 05:09Z on 12-22 |
|---|---|---|---|
| `2fcf5b81` | 1990-10-02 | 20 of 20 | 12-20 |
| `bdaf7b53` (Emergency Spillway) | 2024-02-27 | 21 of 21 | 12-21 |

`2fcf5b81` is now named for daily history (`dailyPins`), v1 reader only, for its longer record, as the Mac mini helper recommended.

**New rule for every named daily series (Monona too):** dates after the named series' newest date are not filled from another statistic. Before, Murray's 12-21 would
have come from the daily maximum (351.29 ft against the 351.26 ft mean) and the job would not have read that date again. Dates inside the named series' range that it has
no value for are still filled, as before. An answer with only the other sensor is still refused (`pinned-series-missing`).

**What shadow will show:** on a day the named series is late, Murray's `kind=daily` line is `disagree ogc-older`, because legacy joins both sensors and has the day from the
spillway series. That is the honest result of this choice; the agreement rule was not changed. If late days keep blocking a clean run, the alternative is `bdaf7b53`, which
starts in 2024 and cannot supply a long history.

Not checked: that v1 returns `2fcf5b81` back to 1990 without gaps, and how far either series is from the binding's listed history.

## Checked
Brain certification re-collected with no failures; `build_engineering_status.py --check` OK; `tools/architecture` tests pass. New Swift test:
`testMurrayDailyHistoryWaitsForItsNamedSeries`. `testADailyDisagreementShowsDroppedAndKeptStatisticsWithTheOffset` used Murray's site as a generic fixture for the ambiguous-drop path and failed in CI once Murray had a named series; it now uses a made-up site, its assertions unchanged. The Monona test is unchanged and its fixture (an interior date filled from the maximum) still covers the old fill.

## Next
Mac mini: rebuild the comparison from main after this merges and post Murray's `kind=daily` line from the next full run.
