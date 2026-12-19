Standards: Rehtac Cortex 3.2.0 @ a9cc506 (clean; Engine pin 12f9635, no standard differs), pack sector/engine

## Wind for bowfishing: how windy, which banks are getting pounded, and what it does to you (research only, 2026-12-19)

**Summary**
- **Wind can tell a bowfisher which banks are hardest hit (93% right) and where to get out of the wind (93–99% right).** Both were scored on 285 held-out lakes against normal forecast error, not against real water.
- **It can't yet say "this bank has 3-inch waves".** That failed, because the wind-speed forecast isn't exact enough.
- **The Brain's waves look too small for small water.** At 12–15 mph over half a mile of open water, a formula fitted to a small Arkansas reservoir gives waves about 25–35% bigger.
- Nothing live, published or scored was changed.

### What each wind speed means for bowfishing
"Pounded" means waves of 3 inches or more, big enough to stir mud in a foot of water.

| Wind | Banks pounded on an average lake | What it means |
|---|---|---|
| Under 7 mph | few | Fish anywhere. A night survey that counted big fish in under 3 ft of water by spotlight only went out in forecasts under about 7 mph |
| 8 mph | 11% | Skip only the most open banks |
| 10 mph | 20% | Start choosing banks by wind direction |
| 12 mph | 29% | Stay on protected banks |
| 15 mph | 39% | Coves and creeks only |
| 20 mph | 52% | Half the lake is pounded |

The percentages are model results from 584 lakes, using the small-reservoir formula and 6 hours of steady wind. The last column is my reading of them, plus agency and bowfisher advice; no study has measured shots or fish seen against wind.

### How good are the bank answers?
| Answer | Right on held-out lakes | Result |
|---|---|---|
| **Hardest hit** (worst quarter of the lake's banks) | **93%**; worst lake 87%; guessing 33% | **Useful, but misses one strict limit:** badly wrong 1.0% against 0.5% |
| **Out of the wind** (under 3 inches, with the approved 21° margin) | **97–99%** on a normal night, **93–98%** in windy hours | **Useful, but misses one strict limit:** badly wrong 0.66% against 0.5%, in windy hours only |
| **"Pounded: 3 inches or more"** | 79–89% on a normal night, 71–79% in windy hours | **Fails.** Don't show wave heights |

- Hardest hit needs only wind direction, so a speed error doesn't break it. If direction errors were twice as big, it would drop to 84%.
- I chose it after the 3-inch test failed, wrote the rule down first, and scored it once.

### What the published measurements say
- **Seeing fish:** in that night survey, more wind meant fewer pike counted (p = 0.04). It had no clear effect on bream, a carp relative. The wind came from an airport about 14 miles away.
- **Mud:** at Lake Constance, fine bottom sediment lifted once wave motion at the bottom reached about 0.09 m/s in 3 ft of water. A 3-inch wave does that in 1 ft of water, but not in 2 ft.
- **Waves:** at a small German reservoir, waves grew quickly once wind passed about 7–9 mph, and a standard formula then read too low on open water. At the shore it read too high, so this isn't settled.

### Michael's decisions today ("yes to these", in chat)
1. **Nights 2–7 switch to NBM.** Approved. Not done here: an Engine session has to turn it on and deploy it.
2. **Tonight stays on the phone's current source.** Approved. This narrows the 11-14 approval.
3. **The show bars in the [first report](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7862944418) are adopted.** The sheltered-bank bar still needs a real-water check, so bank answers stay hidden for now.
4. **The 21° margin goes into Wind's rules, hidden.** Approved. Not done here: it needs a Wind rules release.

### Needs Michael
- **Use the small-reservoir wave formula for "out of the wind"?** *I recommend yes, still hidden.* Even with the margin, the current formula calls banks sheltered that the new one puts at 3 inches or more: 4% of them at 12 mph, 7% at 15 mph.

### Not proven
- **No bank has been checked on real water.** "Right" here means the answer survives forecast error; both formulas are models.
- The small-reservoir formula was read in two later papers, not the original. Beyond about a mile of open water it is a stretch.
- Boat waves, current, trees and bluffs that block wind, weeds and water depth are not included.

**Next research step (Mac mini):** check "hardest hit" and "out of the wind" against public shore and buoy wind and wave records. That is the check the adopted bar asks for.

**Sources:** [night fish survey](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11949743/) · [Lake Constance mud study](https://kops.uni-konstanz.de/server/api/core/bitstreams/4f818a58-5990-45b3-bb19-7ac179ebd6c0/content) · [German reservoir waves](https://www.mdpi.com/2073-4441/13/22/3270) · small-reservoir formula: [study summary](https://elibrary.asabe.org/abstract.asp??JID=3&AID=27793&CID=t2009&v=52&i=4&T=1), [equations 1](https://www.mdpi.com/2071-1050/12/24/10692), [equations 2](https://www.mdpi.com/2071-1050/15/19/14077)
