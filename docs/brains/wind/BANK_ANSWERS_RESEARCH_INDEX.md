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
| 5 | [near-bank records](real-water-2026-12-19/NEAR-BANK-RECORDS.md) | The same question, searched separately by the Wind session | Nothing found tests both answers fairly. Tahoe could retest "hardest hit" only; no data opened |
| 6 | [Tahoe plan](tahoe-2026-12-19/PLAN.md) | Plan and pass marks for that retest (WIND-TAHOE-2026-12-19) | **On hold.** Not anchored, nothing downloaded, no scoring tool |

Plans were committed before results. Keep those commits: land these files with a merge commit, never a squash.

**Studies 4 and 5 overlap.** They also disagree on Tahoe: study 4 says it might check "out of the wind" and names no licence; study 5 and the plan say it can't check
that, and call the data public domain. Follow study 5 and the plan on the first point, because they account for how little short chop a bottom sensor feels. Confirm the licence at download.
The plan's own limit stands: unless the Tahoe file is already corrected for depth, it can disprove "hardest hit" but not prove it.

**Not a bank answer, but the newest Wind result:** [outlook-nights](outlook-nights-2026-12-20/REPORT.md) compares wind sources for the next 7 nights at airports.
It supports NBM for nights 2 to 7 (two days ahead was not in the data) and a "could get windy" note. Both passes are a **re-check of
saved data, not a fresh test**. The Mac mini helper reports that its log shows the plan was pushed before the run ([details and corrections](../../cortex/sessions/2026-12-20-wind-outlook-landing.md)). Neither is live: the NBM switch needs an owner approval, and the note is not built.

**Newest speed result (2026-12-27):** [night-speed-second-year](night-speed-second-year-2026-12-27/REPORT.md) re-tested typical night wind speed on an earlier year. **PASS**: 131 of 134 stations,
135 candidate lakes. It reads about 3.5 mph low when wind is 15 mph or more, so it does not support a "too windy" warning.
