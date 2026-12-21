# Wind: do "hardest hit" and "out of the wind" hold on real water? Pre-declared plan

Protocol id **WIND-RW2-2026-12-19**. Replaces WIND-RW-2026-12-19 (`PLAN.md`, sha256 68acd209…2a34, anchored on Sector_Ops #51, never scored).
**The main change is where the shoreline file comes from**, plus the ids, file names, redirect hosts and "files seen" line that follow from it: NOAA's copy returned 404, its new archive
returned 503, and Michael chose the authors' copy at the University of Hawaii (chat, 2026-12-19). Same data set and version. Every pass mark, station
and year is unchanged. A second independent review, before any data, added three details marked **(new)** below.
The first plan's fetch stopped at that 404, having saved only NDBC's station table and file index.

Written 2026-12-19, before any wind or wave value was read for it. Research only: changes no score, rubric,
bar, switch, knowledge release or output. Gap: WIND-VAL-001. Follows `../pounded-banks-2026-12-19/REPORT.md`.

## Seen before this plan
- Files in the research home: the NDBC active-station list, station table (positions) and index of yearly file names. No measurements.
- Earlier work read waves from 10 buoys (model fitting and checks). One test (45013, 2023) found exposed wind directions had the higher waves
  in only 0.60 of matched-wind pairs. Those station-years are listed as `USED` in the tool and **never count here**; they are reported apart.
- Nothing is tuned. Both rules are applied as they stand, and no threshold below may change after data is read.

## Limits that no result can remove
- These are bays, sounds and big lakes, not Sector banks. Buoys float 1 km or more offshore, not at the bank.
- Wave buoys respond poorly to waves shorter than about 2 s, and a 3-inch wave on short fetch is about 1 to 1.5 s. Real chop can be missed, so a
  **pass** on "out of the wind" is weaker evidence than a **fail**.
- Many files report waves in 0.1 m (4 in) steps, which straddles the 3-inch line. Readings that cannot be told apart are counted as "can't tell".
- The wind used is the measured wind. Forecast error was tested before and is not re-tested.

## Data (public, no key)
- **NDBC yearly standard files** (`www.ndbc.noaa.gov`, US Government public domain): buoys (numeric ids) 2015-2025, fixed shore and light stations
  (letter ids) 2021-2025. Positions from NDBC `station_table.txt`. Whole years that end 2025-12-31, so **H2 (2026-10-07 to 12-31) cannot be read**;
  the tool also refuses any later year or row. No USGS host, no Firebase, no forecast data.
- **Shoreline:** GSHHG 2.3.7 full resolution, the authors' copy (`www.soest.hawaii.edu/pwessel/gshhg/gshhg-shp-2.3.7.zip`, LGPL), levels 1 to 3.
- Cap 1.5 GB in total, one request at a time. A 404 is listed as missing; any other failure stops the fetch, which can resume. A redirect
  may only lead to one of these two hosts or another `noaa.gov` host.
- **Water bodies (lat, lon boxes):** Chesapeake 36.9-39.7, -77.4 to -75.8 · Long Island Sound 40.8-41.35, -73.85 to -72.2 (41.1 or more north when east of -72.7, to leave out Peconic Bay) · Lake Champlain
  43.5-45.1, -73.6 to -73.0 · western Lake Erie 41.3-42.1, -83.6 to -82.4 · Lake St. Clair 42.2-42.75, -83.0 to -82.3 · Green Bay
  44.4-45.9, -88.1 to -86.6 and west of the line (44.5, -87.9) to (45.3, -86.95) · Saginaw Bay 43.55-44.1, -84.0 to -83.2 · Lake
  Pontchartrain 30.0-30.4, -90.5 to -89.75. Every station in a box is used, at its present position for all years. Stations within 40 km of the ocean mouths (36.95, -76.0) and
  (41.23, -72.06) are dropped, because ocean swell is not local wind.

## Method
- **Open water upwind (fetch):** the method of the earlier studies, unchanged (120 bearings, first land, 30 km cap, mean of 9 rays). A site that plots
  on land moves to the nearest water within 1 km, or is dropped.
- **Hourly values:** wind nearest the hour within 10 min; waves nearest within 30 min. Buoy wind x 1.19 to stand for 10 m (3 m mast, 1/7 power law);
  fixed stations x 1. Waves over 4 m are treated as errors. **(new)** When no reading within 10 min has a
  direction, a speed without one (calm) is kept, for Test 3.
- **Wind at a site:** its own, else the nearest station in the same water body within 40 km, never from a `USED` station-year.
- **Reading step:** per station and month, the coarsest of 0.1, 0.05, 0.02 and 0.01 m that at least 99% of wave readings are multiples of. A reading stands
  for anything within half a step of it.

## Test 1: "hardest hit" (which of two spots gets the bigger waves)
- Two wave sites in one water body, at most 60 km apart, same hour. Wind = mean of the two sites' winds; hours where they differ by more than 45 degrees are
  dropped and counted. Wind 8 mph or more. Hours when both read 0 are skipped.
- **Call:** the spot with at least 2 times the open water upwind (floored at 50 m) is hit harder. Otherwise no call.
- **Right** if it is higher by the two half-steps or more; **wrong** if the other is; else **can't tell**. "Right at least" counts can't-tell as wrong, "right
  at most" counts it as right. **Badly wrong:** the other spot is higher by 0.1 m or more and 1.5 times or more, after allowing for both half-steps.
- **Unit:** site pair x wind octant with at least 20 hours on 5 dates. Units weigh equally. 95% range: of the midpoint, resampling stations (2,000, seed 20261219).
- **Baseline:** always call the spot with more open water averaged over all directions. Beating it shows that wind *direction* carries the answer.
- **Accuracy marks:** right >= 0.85; badly wrong <= 0.005; right >= 0.80 on at least 90% of pairs. The numbers are the bar of the 12-19 addendum, but that bar ranked a
  lake's banks in quarters and thirds; here they judge two spots at a time. **Gain mark:** midpoint at least 0.05 above the baseline.

| Outcome | When |
|---|---|
| PASS | accuracy marks met by "right at least", and the gain mark |
| RIGHT, BUT DIRECTION NOT SHOWN | accuracy marks met by "right at least", gain mark missed |
| CAN'T TELL | accuracy marks met only by "right at most" |
| BELOW BAR, BUT SUPPORTED | accuracy marks missed, but low end of the 95% range above 0.65, gain mark met, badly wrong <= 0.05 |
| FAIL | anything else |
| INCONCLUSIVE | under 40 units, 2 water bodies or 3 wind quadrants (the stop condition of WIND-VAL-001) |

## Test 2: "out of the wind" (under 3 inches)
- **Call:** the small-lake formula gives under 3 in for every bearing within 21 degrees of the measured wind (the approved rule). Wind 8 to 22.5 mph.
- With reading step r: **right** if value + r/2 <= 3 in; **wrong** if value - r/2 >= 3 in; else **can't tell**. **Badly wrong** if value - r/2 >= 6 in. Sites with at least 50 call hours weigh equally.
- **PASS:** right >= 0.95 with every can't-tell counted as wrong, badly wrong <= 0.005, and right >= 0.90 on at least 90% of sites.
  **FAIL:** any of the three is missed even with every can't-tell counted as right. **CAN'T TELL:** in between.
- **Enough data:** at least 5 sites, 2 water bodies, 500 call hours and 50 dates. If not, INCONCLUSIVE.

## Test 3: is the wind itself lower at a sheltered shore?
- Each station with wind, against the station in the same water body within 40 km that has the most open water on average
  and at least 1,000 shared hours, all counted without `USED` station-years. Reference wind 8 mph or
  more, with 3 km or more of open water upwind of the reference. Ratio = station wind / reference wind.
- **Sheltered hours:** the station has under 500 m of water upwind at every bearing within 21 degrees. **Open hours:** 3 km or more at every one. At least 50 hours of
  each. Direction is the reference's.
- A station agrees if its median sheltered ratio is at most 0.9 times its median open ratio. **PASS:** at least 80% of stations agree, with at least 10
  stations in 2 water bodies. **FAIL:** fewer agree. Fewer stations: INCONCLUSIVE. **(new)** A station whose median open ratio is under 0.05 has a stuck
  sensor: it is left out and listed.

**(new)** All marks are judged on unrounded values.

## Reported, with no pass mark
- **Test 1:** open-water ratio 1.25 to 2, and 4 or more; pairs that flip with wind direction (each spot called in at least 10% of hours); hours where the rule
  and the baseline disagree; night (local solar 20:00-05:00); steady wind (last 3 h within 30 degrees and 30%); without the Chesapeake; under 5 km of open water at
  the sheltered spot; `USED` station-years.
- **Same-site test:** wind from the site's most open quarter of directions: are its waves in the top third for that 2 mph wind band? Guessing is 0.33. Wind 8 to 20 mph; sites
  with 200 hours, 50 calls, bands of 30 hours, and a longest fetch at least 1.25 times the shortest.
- **Test 2:** the Brain's own formula; 200 m added to the fetch; night; steady wind; `USED` station-years.

## Order and single run
Ledger `_ledgers/WIND-RW2-2026-12-19.jsonl` (RS-45). This plan's sha256 is anchored on Sector_Ops #51 before any step. Steps: `fetch` (not a result), then
`score` (the only result step, key `score:all`, run once). The tool is committed before the fetch and tested on synthetic data only. Just before
scoring it loads the files and rehearses on random numbers placed in the real gaps, printing no value, so that a crash cannot use up the one run. If a bug is
found after scoring, the first result stays in the report and the corrected run is labelled a method change (RS-30). The ledger stops careless
re-runs, not a deliberate one.

**What a result can do:** inform Michael. Showing bank answers stays off, and any release needs his approval.
