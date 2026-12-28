# Wind 7-day shadow on Pulse: result

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Verdict under `wind-pulse-shadow-v1`: INCOMPLETE, not a PASS.** Wind ran on time every hour for a week. The wind-skill check (C3) could not be evaluated, and the extra check that stood beside it **FAILED**.
Nothing is switched on. What happens next is Michael's decision.

Window: 2026-12-21T09:00Z to 2026-12-28T09:00Z, on the Mac mini. Report: [shadow-report.json](shadow-report.json).

| Check | Result |
|---|---|
| C1 on time | PASS: 168 of 168 hours sealed within 20 minutes |
| C2 repeatable | PASS: 8 of 8 daily re-seals equal |
| C3 wind skill | **NOT EVALUATED: 0 pairs, needs 200** |
| C4 write limits | PASS: no path outside what Wind owns; states only for the 4 live lakes |
| C5 Mac mini | PASS: no sleep, no overdue raw files |

## Why C3 is empty
It counts only analyses stamped exactly on the hour. The hourly run seals at about :06 using the latest 15-minute analysis, nearly always :45. No window could have produced a pair. The fault is in the protocol,
and the rehearsal on 12-27 missed it because it skipped C3.

## The extra check: FAIL (WIND-SH-C3B-2026-12-28, scored once)
Same rules and bar as C3, except each weather report is matched to the analysis's own time ([plan](PLAN.md), pushed and
[posted](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8145386900) before scoring).

**Error 2.68 mph against a bar of 2.408**, bias +0.90 mph, 1,302 pairs ([results](results.json)). All 4 lakes are over the bar: Wilson 2.47, Wheeler 2.48, Guntersville 2.80, Pickwick 2.97.

## Why it missed (exploratory, worked out after the result, no pass mark)
From [explore_distance.py](explore_distance.py) and [exploration.json](exploration.json):

| Compared with the same airport reports | Error |
|---|---|
| The sealed wind, at the lake | 2.68 mph |
| The same analyses, read at the airport instead | 2.38 mph |
| NBM forecasts 1 h ahead, at the airport, this week | 2.60 mph |
| The recorded figure the bar is built on: NBM at the airport, May to October | 2.19 mph |

- **Distance:** the lake and its airports are different places. Reading the same analyses at the airport removes about 0.3 mph.
- **A harder week:** NBM was also worse than its recorded figure this week, so a May to October figure is a strict bar for December.
- **No sign of a Pulse fault:** every re-seal matched, and the sealed values rest on analysis files that are all present. This does not prove there is none.
- At the airport the error is only just under the bar, so this is not a comfortable pass either. The protocol said beforehand that a miss could come from distance and would still be a FAIL. It is one.

## Limits
- The power log saved at the end starts at 2026-12-21T09:12:24Z, 12 minutes into the window. A log saved on 12-27 covers that gap and shows no sleep.
- One week, 4 lakes, 8 airports. The analysis already uses these airports, so none of this is independent skill.

## Michael's choices
1. **Accept the shadow for what it shows** (Pulse runs Wind reliably), with C3 openly waived, and go on to the hidden cutover. Wind's accuracy is judged separately, by the validation decision.
2. **Run a corrected protocol** with a new id for another 7 days. It could not finish before 2027-01-04.

Raw inputs and logs: `wind-brain/shadow/wind-pulse-shadow-v1-2026-12-28/` in the research home.
