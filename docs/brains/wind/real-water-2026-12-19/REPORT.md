Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

## Wind on real water: "hardest hit" failed its check, "out of the wind" is still unproven (research only, 2026-12-19)

**Summary**
- **"Hardest hit" failed.** It picked the rougher of two spots 79–81% of the time and needed 85%. It was badly wrong 3.5% of the time, against a 0.5% limit.
- **"Out of the wind" can't be judged.** Only 2 buoys could test it and the plan needed 5. What they show is poor: 39–48% right, against 95% needed.
- **The wind itself is lower at a sheltered shore.** That passed at 14 of 15 stations, with a caution below.
- **Keep both bank answers hidden.** Nothing live, published or scored was changed.

### Results
The plan and pass marks were [posted on #51](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7877970640) before any reading was opened, and the scoring ran once.

| Question | Result | Needed | Outcome |
|---|---|---|---|
| **Hardest hit:** does the spot with at least twice the open water upwind get the bigger waves? | 79–81% right; 3.5% badly wrong; 3 or 4 of 8 buoy pairs reach 80% | 85% right; 0.5% or less badly wrong; 9 in 10 pairs reach 80% | **FAIL** |
| **Out of the wind:** are waves under 3 inches where the rule says so? | 39–48% right at 2 buoys | 95% right at 5 or more buoys | **INCONCLUSIVE** |
| **Shore wind:** is the wind lower when a shore station is sheltered? | 14 of 15 stations agree; typical wind is 65% of its open-water level | 8 in 10 of at least 10 stations | **PASS** |

A range means some readings were too close to call: the low number counts them as wrong, the high number as right.

### What this means for bowfishing
- **Wind direction added little.** Always picking the spot with more open water overall was right 77% of the time. Using the wind's direction as well was about 3 points better, and the plan asked for 5.
- **It did better in clearer cases, but still missed.** It was right 82–84% of the time in steady wind, and 84–86% where one spot had at least 4 times the open water. Badly wrong stayed at 2% or more.
- **The earlier 93% was a different test.** It showed that the answer survives forecast error on 285 lakes. It did not compare the answer with measured waves.

### How far to trust it
- **These are buoys in Chesapeake Bay and Lake Erie, not lake banks.** "Hardest hit" rests on 10 buoys in 8 pairs. It compared two spots at a time, while the app idea ranks a whole lake's banks.
- **Waves don't always come from the wind at that moment.** Even with wind under 3 mph, waves reached 3 inches in 74% of hours at one "out of the wind" buoy and 32% at the other. Leftover waves, boat wakes or sensor noise could explain that.
- **One buoy is in the wrong place on the map.** The buoy at Huron, Ohio plots on land, so its open water is not believable. It supplied most of the "out of the wind" hours. The other buoy alone was 45–58% right. Without Huron, "hardest hit" is 78–80% right, with too few cases to count.
- **Shore wind is weaker than 14 of 15 sounds.** Eight of those stations also had to be moved to reach water on the map. Of the 7 that weren't moved, 6 agree. It shows less wind at the instrument, not smaller waves at the bank.
- **Buoys miss short chop,** so real small waves may be bigger than recorded.

The checks on single buoys and on wind under 3 mph were done after the result was known. They explain it and do not replace it.

### Independent check
A separate agent recomputed all three tests from the raw files with its own code and reached the same outcomes. One rounding choice (wind directions exactly between two bearings) moves "hardest hit" from 79–81% to 78–81%, which is still a fail.

### Next
- **Don't re-tune the rules on these buoys.** They have now been seen, so they can't give a fair second test.
- **A fair test needs wave readings close to the bank on small lakes or reservoirs.** The next research step is to find out whether any public records like that exist. If none do, it would take our own wave loggers, which cost money and need Michael's approval.

### Data and limits kept
- 358 public files, 342 MB: NOAA buoy and shore-station records for 2015–2025, and the GSHHG 2.3.7 shoreline map from the University of Hawaii. None were missing.
- All 17.55 million rows are dated 2015–2025. Wind H2 stayed sealed. No USGS requests and no Firebase reads.
- Buoy years used in earlier wave work were kept out of the counted results.

**Files:** [plan](PLAN-2.md) · [first plan, never scored](PLAN.md) · [full results](results.json) (sha256 `d19ef7cc…3feb`) · protocol WIND-RW2-2026-12-19
