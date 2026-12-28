# Wind shadow, extra skill check at the analysis's own time: plan (WIND-SH-C3B-2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Written after the shadow window closed and before any wind error from it was computed.** It does not change protocol `wind-pulse-shadow-v1`, and it cannot turn that verdict into a PASS.

## Why
The shadow report is INCOMPLETE. C1, C2, C4 and C5 pass. C3 (skill) formed 0 pairs, because it only counts analyses stamped exactly on the hour. The hourly run seals at about :06 using the latest
15-minute analysis, which is nearly always :45. All 680 sealed states are at :15, :30 or :45, so C3 could not have been evaluated in any window.

## The check
Everything in C3 stays the same except one rule.

| | C3 as registered | This check |
|---|---|---|
| Weather report matched | nearest the top of the hour, within 10 min | nearest the **analysis's own time**, within 10 min (a tie takes the earlier report) |
| Analyses used | only those at minute 0 | all in the window |

Unchanged: sealed `analysis` states at the 4 live lakes, from artifacts generated 2026-12-21T09:00Z up to but not including 2026-12-28T09:00Z; each lake's frozen stations; one pair per lake, analysis time and
station; pooled mean absolute error; bar 2.408 mph (1.10 x 2.189); at least 200 pairs. PASS is an error at or under the bar, FAIL is over it. It is scored once.

**Already known:** pair counts by timing only (1,302). No error, bias or wind comparison from this window has been looked at.
**Reported, no bar:** bias, error per lake and per station.

## Limits
Written after the window, so it is weaker evidence than a pre-registered criterion. The analysis already uses these stations, so this shows consistency, not independent skill. **Whether it can stand in for C3 is
Michael's decision.** The other choice is a corrected protocol with a new id and another 7-day window.
