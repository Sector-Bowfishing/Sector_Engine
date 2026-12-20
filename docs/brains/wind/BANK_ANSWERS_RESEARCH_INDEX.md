# Wind bank answers: what the 2026-12-19 and 12-20 research says, in reading order

Research records only. Bank answers ("hardest hit", "out of the wind") stay **hidden**. Nothing here changes Wind's runtime, score, rubric or switches.

**Read the last result first.** The 93% to 99% figures in studies 1 and 2 show that an answer survives normal forecast error. They are not accuracy against
measured waves. Study 3 is the only check on real water, and neither bank answer passed it.

| # | Study | What it tested | Outcome |
|---|---|---|---|
| 1 | [shelter-robustness](shelter-robustness-2026-12-19/REPORT.md) | Does forecast error flip a "sheltered" call? (model against itself) | The 21° margin helps; unproven on water |
| 2 | [pounded-banks](pounded-banks-2026-12-19/REPORT.md) | Forecast error again, for "3 inches or more" and "hardest hit" | 3-inch answer fails. Hardest hit 93% right; out of the wind 97–99% on a normal night, 93–98% in windy hours. Both miss the badly-wrong limit |
| 3 | [real-water](real-water-2026-12-19/REPORT.md) | Both answers against buoy waves (WIND-RW2-2026-12-19, one counted run) | Hardest hit **FAIL**; out of the wind **INCONCLUSIVE**; shore wind PASS |
| 4 | [near-bank-waves](near-bank-waves-2026-12-20/CANDIDATES.md) | Do public near-bank lake wave records exist for a fair second test? | One promising candidate, not yet confirmed usable; no data opened |

Plans were committed before results. Keep those commits: land these files with a merge commit, never a squash.
