# Wind night speed, second year: result (WIND-NS2-2026-12-27)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**PASS on all five marks, scored once.** NBM's typical night wind speed held up in an earlier year (July 2024 to October 2025) at 131 of 134 airport stations.
**It supports "typical night wind speed", not "windy nights are right".** Research only: validation status, scores and anything users see stay Michael's decisions.

The [plan](PLAN.md) and tool were pushed and [posted](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127081903) before the run. Numbers: [results.json](results.json).

## Marks
| # | Check | Needed | Got |
|---|---|---|---|
| P1 | Stations that pass, all leads | 90% | 131 of 134 (97.8%) |
| P2 | Leads 12 and 18 h | 85% | 131 of 134 (97.8%) |
| P3 | November to March | 85% | 127 of 133 (95.5%) |
| P4 | Error against persistence | 15% lower, better at 90% of stations | 38.5% lower (2.40 against 3.90 mph), better at 129 of 134 (96.3%) |
| P5 | Sufficient stations | 100 per cut | 134 / 134 / 133 |

Average error 2.40 mph, bias +0.49 mph (291,044 pairs). November to March: 2.54 mph. Within 3 mph 71% of the time, within 5 mph 90%.

## Candidate show list: 135 lakes
The exact list is `showList` in results.json. Seven lakes that passed W1 drop out:
- **Fail all three cuts:** Fort Loudoun Lake TN, Lake Charlevoix MI, Lake Superior WI.
- **Fail winter only:** Douthat Lake VA, Eagle Nest Lake NM, Walker Lake NV.
- **Too little winter data, not a failure:** Hebgen Lake MT (30 pairs).

The 8 lakes W1 failed were not re-tested and stay excluded.

## What the PASS does not say
These come from an independent review. They were computed after the result and have no pass mark.

1. **It reads low when it is windy.** When the observed wind was 15 mph or more, NBM was 3.5 mph too low on average, with an error of 4.5 mph. 36% of observations were calm (0 kt), and there it read
   2.4 mph too high. Without the calm hours, 9 stations fail P1 instead of 3.
2. **The 3.5 mph bar is easy at night.** Always guessing a station's own median wind (3.25 mph error, slightly flattered because it uses the same data) passes at 58 of 134 stations. NBM beats that guess at 120 of 134
   stations, with about 26% less error. The skill is real, but smaller than the comparison with persistence suggests.
3. **Not every hour was tested.** Night pairs fall only at 00, 01, 03, 06, 12, 13 and 15Z. Nothing covers 02, 04, 05 or 07 to 11Z, most of the time after midnight.
4. **The checks overlap.** The pairs cover about 230,000 distinct station-hours, and P1 to P3 share rows. P3 is one winter.
5. **The sample is 134 stations, not 142 lakes.** Some lakes share a station. The list was filtered twice on noisy scores, and one station (PLR) passes narrowly, with bias +1.97 against a limit of 2.0.
6. **Airports, not water.** The median station is 4.9 km from its lake and the farthest 9.9 km. Wind is usually stronger over open water.
7. **Older NBM (v4).** Today's is v5 since 2026-05-04. Its winter cannot be checked before 2027-01-01.
8. **Missing observations.** 6.6% of night rows have none. Gaps are uneven: BGF is missing 81%, APY 52%, WYS 47%. Forecasts on the missing rows were slightly calmer, so there is no sign that windy
   hours were dropped.

## "Too windy" stays failed
All stations together caught 56% of 15 mph hours with 47% false alarms, which would meet the bars Michael set (50% and 50%). **It does not overturn the recorded failure (34% caught, 59% false alarms).** It had no pass mark
here, and the difference is mostly where the stations are. In AL, MS, GA and TN, October to February, 01 to 08Z, this archive caught 29% with 77% false alarms (only 86 windy rows).

## Review
A separate review agent rewrote the scoring from the plan and reproduced every mark and both lake lists; pooled figures differed by 0.0002 mph at most. A re-run of the tool was byte-identical. The reviewer's
first verdict was "not clean" on wording only. Its findings are stated above, plus two corrections:
- The plan misquoted a W-NOW-3 rate; it now carries a dated correction.
- The tool's docstring says the sealed window is "never opened". More exactly: the saved station files run to 2026-11-02, so the tool reads past later observation lines and drops them by date. No such value
  reached a score, and no sealed forecast file was opened. The tool is unchanged so that its hash still matches results.json.

## What this means for showing Wind
- **Can be proposed:** typical night wind speed at the 135 lakes, worded as an estimate.
- **Stays hidden:** the "too windy" warning, "hardest hit", "out of the wind", gusts and wave heights.
- **Still needed:** the Pulse cutover, Michael's validation decision, his approval of the lake batches (only 4 lakes are live; the other 644 are switched off), and a separate yes for anything users see.
