# Wind: does "hardest hit" hold close to the bank at Lake Tahoe? Pre-declared plan

Protocol id **WIND-TAHOE-2026-12-19**. Status when frozen: **reviewed twice, not yet anchored on #51, nothing downloaded.** Research only: changes no score, rubric, bar, switch,
release or output. Gap: WIND-VAL-001. Follows `../real-water-2026-12-19/REPORT.md`, where "hardest hit" failed on buoys (79-81% right, 85% needed).

**Question:** of two spots close to shore, does the one with at least twice the open water upwind get the bigger waves?
**Not tested:** "out of the wind". These sensors cannot show that a bank is calm.

## Seen before this plan
- The Dryad page (doi 10.25338/B8W59P): title, summary, file names and sizes. No file has been opened.
- **The summary gives part of the answer away:** the north and east shores are rougher because the wind is mostly from the southwest (up to about 3,000
  hours a year that stir the bottom; a search summary put the south and west shores under 500). It also says a wave model driven by wind and open water
  matched these same stations. So a good result here is **less surprising** than on unseen water, and the report must say so.
- The buoy result above. The rule is applied as it stands. Nothing is tuned.
- Map and formula checks on random numbers (`tools/research/wind_tahoe_feasibility.py`), at rough place-name positions, not the real stations.

## Limits that no result can remove
- One big, deep mountain lake. It cannot prove the answer for small lakes or reservoirs, and it cannot close WIND-VAL-001, which needs 2 water bodies.
- Six spots, in about 2 m (6-7 ft) of water. This compares two spots at a time; the app idea ranks a whole lake's banks.
- Wind is measured out on the lake, not at the bank. The mountains can make the two differ.
- **The sensors favour the rule.** More open water makes longer waves, and the bottom feels longer waves more. In a made-up lake with the *same* wave height
  everywhere, the rule still scores 79-97% right. So unless the file is already corrected for depth, **this test can disprove the rule but cannot prove it**,
  and "right" means a stronger wave signal on the bottom, not proven bigger waves. Comparing a station with itself does not remove this.
- **Short chop is barely felt on the bottom.** At 2 m a 2-second wave is felt at about 25% of its height. In light wind these sensors see nothing, so the
  test covers stronger wind: from 8 mph with 20 km of open water, 12 mph with 10 km, and 19 mph with 5 km.

## Data
- **Dryad, public domain, about 117 MB.** Michael signs in and downloads them by hand: `Nearshore_ReadMeReference.txt`, `Buoys_Wind_ReadMeReference.txt`,
  `STWAVE_ReadMeReference.txt`, `STWAVE_NearshoreStationNodes.txt`, `Nearshore_WaveHeight_1min_5minsmooth.txt`, `Nearshore_StationDepth_1min_5minsmooth.txt`,
  `Buoys_WindSpeed_10min.txt`, `Buoys_WindDir_10min.txt`. The turbidity, sediment, model-output, NASA and 2017 files are not used.
- **Map:** Sector's committed Lake Tahoe outline (`jobs/lake-surface/polygons.geojson.gz`, sha256 b17e06cc...b7ba), with every ring.
- No USGS request, no Firebase, no forecast data. The tool refuses any row dated 2019 or later, so **Wind H2 cannot be read**.

## Step order (each step only after the one before)
1. This plan is reviewed, committed and pushed. Its rules and marks are then frozen.
2. Michael downloads the 8 files into the research home. The four **data** files (wave, depth, wind speed, wind direction) are hashed and not opened.
3. The four **description** files are read. Only the blanks below are filled, in `FACTS.md`, each with the line it came from.
   Any result or model-fit statement seen in them is copied into `FACTS.md`.
4. The scoring tool is written, tested on made-up data only, and reviewed by a separate agent.
5. The sha256 of this plan, `FACTS.md` and the tool are posted on Sector_Ops #51. Run ledger: `WIND-TAHOE-2026-12-19` (RS-45).
6. The tool rehearses on random values placed in the real gaps, printing no value. A crash fixed after the rehearsal needs a new review and a new
   sha256 on #51 before scoring. Then the one counted run (`score:all`).
7. A separate agent recomputes the result from the files with its own code. If its outcome differs, both are reported and no claim is made until the cause is found.

A bug found after scoring: the first result stays in the report and the corrected run is labelled a method change (RS-30). Any other change to a rule or
mark needs a new protocol id.

### Blanks that the description files may fill
| Blank | If it is missing or unsuitable |
|---|---|
| Station positions | The Nearshore description's coordinates are used; the STWAVE node file only if it has none, and the report says so. Fewer than 3 decimals of a degree, or none: **stop** |
| Column layout, which column is which station or buoy, time format | The tool may print header lines and time stamps, never values. If columns still cannot be matched: **stop** |
| Time zone of each file | **Stop** if the wave and wind files cannot be put on one clock. "Local" or "Pacific" is taken as standard time all year (UTC-8) |
| Whether a time stamp marks the start, middle or end of its average | Taken as the end. Start or middle stamps are first shifted to the end of their interval (10 minutes for wind, 1 minute for waves and depth; the 5-minute smoothing is ignored) |
| Units of wave height, depth and wind speed | **Stop** |
| What "wave height" is | Used as given if it is one measure for all stations; **stop** if it differs by station |
| Whether it is already corrected for depth | If not stated: treated as not corrected |
| What "depth" measures | Taken as total water depth. If it is depth above the sensor, the sensor's height is added |
| Sensor height above the bottom | Taken as 0 |
| Wind sensor height | Taken as 3 m |
| Missing-value codes and quality flags | Only documented ones are applied. Negative heights, depths and speeds are missing |
| Which way wind direction points | Taken as **from**. Either way the rehearsal checks it on wind alone: hours of 8 mph or more must come more often from 180-270 degrees than from 0-90, as the summary says. If not: **stop** |

"Stop" means nothing is scored, and the report says why.

## Method
- **Open water upwind (fetch):** unchanged (120 bearings, first land, 30 km cap, mean of 9 rays). A station that plots on land moves to the nearest water within
  300 m, or is dropped. Moves are listed.
- **Wind, hourly:** for hour h, the 10-minute readings stamped after h-60 min up to and including h. Each buoy needs at least 4 with both speed and direction.
  Per buoy: plain mean speed, and direction as the mean of unit vectors. Then the same two averages across buoys, equal weight. One buoy is enough. Hours
  where any two buoys' averages differ by more than 45 degrees are dropped and counted. Speed is raised to 10 m with the 1/7 power law.
- **Waves and depth, hourly:** median of the 1-minute values stamped after h-30 min up to and including h (at least 20 of each, or the station has no value that hour).
  Heights over 4 m are missing. A station-day with at least 60 readings, all identical, is a stuck sensor and is dropped; all-zero days are counted separately.
- **Hours used:** wind at 10 m of 8 mph or more, **and** `felt(u, x, 2.0)` in `tools/research/wind_tahoe_feasibility.py` is at least 3 cm, where u is that wind in m/s and x is the
  called spot's open water in metres. This cannot react to the measured waves. It does keep the stronger-wind, longer-water hours where the rule should do
  best, so the result says nothing about lighter wind. Hours left out are counted.
- **Same depth:** hours where the two stations' water depths differ by more than 0.5 m are dropped, because the deeper sensor feels less.
- The map is loaded with `outline()` in `tools/research/wind_tahoe_feasibility.py`, and the nearest water is found with `Shore.to_water`, refusing moves over 300 m.
- **Where this plan is silent**, `Shore`, `bins`, `angle`, `boot`, `reading_step` and `t1` in `tools/research/wind_real_water.py` at commit a8ef5438 govern. Octants are centred on N, NE and so on; quadrants are
  NW+N, NE+E, SE+S and SW+W. All files are put on the wave file's clock, and dates and station-days are days on that clock. All comparisons allow 1e-9 for rounding.

## The test
- **Call:** the spot with at least 2 times the open water upwind (floored at 50 m) is hit harder. Otherwise no call.
- **Right:** it is higher by 2 cm or more as read, and still higher after both readings are corrected for their own depth. **Wrong:** the other spot is, by the same
  two checks. Anything else is **can't tell**.
- **Depth correction:** reading x cosh(k d) / cosh(k s), with k from linear wave theory at one shared 2.0-second period, d = the station's water depth that hour and
  s = sensor height above the bottom.
- "Right at least" counts can't-tell as wrong; "right at most" counts it as right. The midpoint is halfway between.
- **Badly wrong:** the hour is wrong, and the other spot is higher by 5 cm or more as read, and by 1.5 times or more both as read and after the correction.
- **If the file is already corrected:** the correction is skipped, the margins become 5 cm (right or wrong) and 10 cm (badly wrong), and every other rule stays.
- If a station's values come in steps coarser than the right/wrong margin, that step becomes the margin. The step is found once per station by `reading_step`
  on all its valid non-zero 1-minute heights in metres. A pair uses the larger margin of its two stations.
- **Unit:** station pair x wind octant, with at least 20 hours on 5 dates. Units weigh equally; a pair's score is the plain mean of its
  units. Stations and pairs count only if they have a unit.
- **95% range:** of the midpoint, resampling stations (2,000, seed 20261219). With 6 stations it is approximate and probably too narrow. It describes these spots, not other lakes.
- **Baseline:** always call the spot with more open water averaged over all directions, scored by its midpoint on the same hours with the same checks. Beating it shows that wind *direction* carries the answer.

### Pass marks
Marks 1 to 4 keep the buoy test's levels. "Badly wrong" is measured differently: for 2-second waves 5 cm on the bottom is about 20 cm at the surface, which is more
lenient than the buoy test's 10 cm. For 3-second waves it is about 8 cm, which is stricter.
1. Right at least 85%.
2. Badly wrong at most 0.5%.
3. At least 90% of pairs are 80% right or better.
4. Midpoint at least 5 points above the baseline.
5. With any one station's pairs removed, the remaining units still average at least 80% right. If nothing remains, the mark is missed.

Read top to bottom; the first row that fits is the outcome. "By right at least" (or "at most") means marks 1, 3 and 5 are **all** computed that way. Marks 2 and 4 have one value each.

| Outcome | When |
|---|---|
| INCONCLUSIVE | under 40 units, 5 stations, 8 pairs or 3 wind quadrants |
| **HOLDS AT TAHOE** | all five marks met by "right at least" |
| RIGHT, BUT DIRECTION NOT SHOWN | marks 1, 2, 3 and 5 met by "right at least", mark 4 missed |
| CAN'T TELL | marks 1, 3 and 5 met by "right at most", and mark 2 met |
| BELOW BAR, BUT SUPPORTED | low end of the 95% range above 65%, mark 4 met, badly wrong at most 5% |
| FAIL | anything else |

**If the file is not already corrected for depth**, HOLDS, DIRECTION NOT SHOWN and SUPPORTED are all reported as **NOT DISPROVED**, with the row they landed on in brackets.

All marks are judged on unrounded values. Which quadrant or station falls short is listed.

### What to expect, worked out before any data
From random winds and made-up waves at six rough positions (87 units), read by a bottom sensor at 2 m:

| Made-up lake | Right | Badly wrong | Baseline |
|---|---|---|---|
| Rule true, bank wind close to lake wind | 90-99% | 0.3% | 57% |
| Rule true, ordinary local differences | 80-97% | 1.8% | 57% |
| The same, with mostly southwest and lighter wind | 77-97% | 1.5% | 56% |
| Rule true, large local differences | 72-94% | 4.0% | 57% |
| Rule false: waves ignore open water | 33-66% | 18.4% | 50% |
| Same height everywhere, only wave length follows open water | 79-97% | 1.9% | 57% |

- The test catches a plainly false rule. It **cannot** tell a true rule from the last row, which is why an uncorrected file can give NOT DISPROVED at best.
- **Even a true rule may miss the strict bar** when bank wind differs from lake wind. The bar stays: bowfishers would meet those same differences.
- These figures assume equal depths and do not compute marks 3 and 5 or the range. Real wind should give fewer units.

## Reported, with no pass mark
- **All stations at once**, the closest to the app idea: in hours with 5 or more stations, is the spot with the most open water the roughest, or in the top two?
  Compared with guessing.
- **One station against itself**, which cancels depth: at similar wind speed (2 mph bands), are waves higher when the wind comes over its most open quarter of directions?
- Open-water ratio 4 or more; steady wind (last 3 hours within 30 degrees and 30%); night; November to April (few boats); wind 15 mph or more; hours where
  the rule and the baseline disagree; per pair and per station; and all hours without the same-depth rule.

## What each outcome leads to (decided now)
- **HOLDS AT TAHOE:** worth testing on small lakes. Still not shown in the app.
- **NOT DISPROVED, SUPPORTED, CAN'T TELL or DIRECTION NOT SHOWN:** the idea stays in research. Still not shown.
- **FAIL:** two fails on real water, and, if the file is not corrected for depth, this one with sensors that lean the rule's way. The recommendation to Michael is to drop "hardest hit" as a bank answer.
- **INCONCLUSIVE or stopped:** no claim either way.

The result is posted on Sector_Ops #51 whatever it is. It informs Michael; any release needs his approval.
