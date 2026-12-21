Standards: Rehtac Cortex 3.2.0 @ a9cc506 (clean; the Engine pin is 12f9635, and the only difference is Cortex's own CLAUDE.md), pack sector/engine

## Wind: how good is it really, from past years? (research only, 2026-12-19)

**Summary**
- **Wind's speed forecast is good enough to show for tomorrow night at 142 of the 150 lakes checked.** Its "too windy" and gust warnings are not good enough. Neither is the sheltered-bank answer, because nobody has checked it on the water.
- **The cheapest gain is already built and off:** use Wind's forecast source (NBM) for nights 2–7. The wind band then matches the real night 51–62% of the time, up from 36–43%.
- **Keep the phone's current wind source for tonight.** It matches tonight's band slightly better (70% against 68%).
- **New today:** a small safety margin cuts wrong "sheltered bank" calls from 5.0% to 1.8% on 309 held-out lakes. That covers forecast error only.
- Nothing was changed, switched on or published. Wind stays at 3.3.

### Where the "good enough to show" bar should sit (proposal)
Most of these bars were proposed after the past results were known, so they are for Michael to set, not a pass already earned.

| What a user would see | Proposed bar | Past-years result | Clears it? |
|---|---|---|---|
| **Night wind speed, about 24 h ahead** | Error ≤ 3.5 mph and bias ≤ 2 mph at that lake, against its nearest airport (the bar frozen before W1) | 142 of 150 lakes pass; average error 2.49 mph | **Yes, at those 142 lakes.** Hide the 8 that failed. The other lakes are unchecked |
| **Under 15 mph tonight, with the risk flag clear** | Wind reaches 15 mph in ≤ 1% of those hours | 0.86% (older NBM, about 322,000 hours); 0.46% (current NBM, about 89,000) | **Yes**, but the current NBM has no winter test yet |
| **Night direction, 6 mph and up** | 80% within 22.5° and 95% within 45° | 88% and 98% (n 1,379) | **Yes, weakly:** 8 stations, one warm season, data already used |
| **"Too windy" warning (15 mph+)** | Catch ≥ 50%, false alarms ≤ 50% | Catches 34%, 59% false alarms (905 windy hours) | **No.** Hide it |
| **Gusts (20 knots+)** | Catch ≥ 60%, false alarms ≤ 60% | One sample passed, but a quarter of its readings were missing; an earlier one caught 2–7% | **Not proven.** Hide it |
| **Sheltered bank** | ≥ 95% right, ≤ 0.5% badly wrong, **and** a check on real water | Passes the first two with the margin; no real-water check exists | **No.** Hide it |

A lake or value below its bar shows nothing from Wind, and the app keeps what it shows today.

### What I tested today
**How often does normal forecast error flip a sheltered-bank answer?** 584 real lake outlines, the Brain's own frozen wave rules and its published night error. My method matched the frozen Guntersville table on 96% of exposure classes.

| Held-out lakes (309) | Right | Badly wrong | Sheltered banks kept |
|---|---|---|---|
| Current rule | 94.97% (just misses 95%) | 0.33% | 100% |
| **With the margin: still sheltered if the wind is 21° off either way** | **98.25%** | **0.07%** | 86% |
| Current rule, windy-hour error | 92.5% | 0.68% | 100% |
| With the margin, windy-hour error | 95.9% | 0.16% | 86% |

- **The draft bank check (W3 in PB-WIND-1) fails:** only 53% of banks keep their exact exposure class when the wind is 22.5° off, against a bar of 80%. No lake reaches 80%. So Wind should say "sheltered" or nothing, not a five-step exposure level.
- **I chose the margin after the first results**, from the 275 development lakes only, then scored it once on the held-out lakes.

### Past data: what exists and what doesn't
- **Exists and used:** airport stations, Jul 2024 to Oct 2026, at about 150 lakes. Lake buoys, 2020–2023.
- **Exists, not used for Wind yet:** public lake-shore and buoy stations in pairs, to check sheltered against exposed water.
- **I know of none:** wind or wave readings at any Sector bank, or over the water at these lakes. Buoys show the wave model reading about 4 inches low on big water, which matters when "sheltered" means under 3 inches.

### Dead ends, so nobody repeats them
Four attempts to improve the 15 mph warning have failed (re-tuning NBM twice, NBM wind shear, and HRRR). More tuning on airport data is unlikely to fix it. H2 stays sealed until 2027-01-01.

### Decisions for Michael
1. **Nights 2–7:** switch to NBM (WS-3)? *I recommend yes.* It misses more windy nights (at day 7 it catches 12%, against 38% now). It was still held on 11-06, and I could not read the live setting.
2. **Tonight:** keep the current source? *I recommend yes.* Your 11-14 approval says Wind ships the NBM forecast, so this would narrow it.
3. **The bars above:** adopt them as Wind's internal show bar?
4. **Sheltered-bank margin:** add it to Wind's rules, still hidden? *I recommend yes.*

### Not proven, or not checked
- **I ran no new forecast backtest.** This cloud session can't reach the NOAA or station archives. The speed, direction, warning and gust numbers come from earlier scored tests on #51 and in the repo.
- All wind truth is from land stations. Wind over water is usually stronger.
- The bank test uses the Brain's own wave model as truth. It shows the answer is stable, not that it is right.
- I didn't read Firebase, H2, USGS or the live settings.

**Next research step (Mac mini):** test sheltered against exposed water on public shore and buoy station pairs. That is the one thing that could let the bank answer be shown.

**Sources:** W1 and W1b in [the wind source review](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/brains/wind/APP_WIND_SOURCE_REVIEW_V1.md) and [scoring review](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/brains/wind/APP_WIND_SOURCE_SWITCH_SCORING_REVIEW_V1.md) · [risk flag W-NOW-3](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-6846573811) · [15 mph warning R11](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7661181979) · [gusts R12b](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7729607168) · [night direction and PB-WIND-1](https://github.com/Sector-Bowfishing/Sector_Engine/pull/336) · [11-14 approval](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-6882501008)
