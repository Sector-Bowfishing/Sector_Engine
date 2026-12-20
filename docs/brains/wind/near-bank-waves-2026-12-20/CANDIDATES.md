# Wind: public wave records measured near the bank (source search, 2026-12-20)

**Answer: one promising set, not yet confirmed usable.** UC Davis published near-shore wave heights from six stations around Lake Tahoe, with buoy wind.
Two things must be settled before it can test the bank answers: what its six-station file measures, and the need for a second water body (below).
This is the follow-up named in the [real-water report](../real-water-2026-12-19/REPORT.md). Only dataset and publication pages were read.
**No data file was downloaded or opened, and no wave or wind value was used.** Details below are as the pages state them; "not stated" means the page did not say.

## Candidates
| # | Record | What it holds | Good for | Problems to settle first |
|---|---|---|---|---|
| **A** | [Dryad B8W59P](https://datadryad.org/dataset/doi:10.25338/B8W59P), Lake Tahoe, wave model paper (published 2018-12-31) | **Six near-shore stations:** depth, turbidity and wave height each minute, smoothed over 5 minutes. Significant wave height in 20-minute blocks from 16 Hz data, by its file name for **Dollar Point in 2017 only**. Buoy wind speed and direction, a station depth file and a station node file. Hourly NASA wind for 2007 to 2014 | Comparing spots on one lake: up to 15 station pairs | Does the six-station file hold significant wave height? The page doesn't say. Full station list, distance from shore and exact wave dates are not stated. One water body. Download needs a Dryad login; no specific licence is named |
| **B** | [Zenodo 19192013](https://zenodo.org/records/19192013), Lake Tahoe Nearshore Network | 10-minute wave height and depth at Camp Richardson and Timber Cove. CC BY 4.0, 43.7 MB | A later period, if it doesn't overlap A | Two stations. Dates and wind not stated |
| **C** | [USGS, upper Delaware Bay](https://catalog.data.gov/dataset/field-observations-and-spectral-evolution-of-wind-waves-in-upper-delaware-bay-with-living-) (doi 10.5066/P9YEUNTM) | Six wave gauges at one marsh shore, half-hourly, 2018-02-02 to 04-04 | Wave size at a shore | Tidal bay. Built breakwaters nearby. Wind not listed |
| **D** | [USGS, Fog Point, Chesapeake Bay](https://www.usgs.gov/data/field-observation-wind-waves-and-current-velocity-2020-along-fog-point-living-shoreline) (doi 10.5066/P9TXZX5W) | Three gauges, half-hourly, 2020-02-13 to 06-12, in [0 to 2 m of water](https://pubs.usgs.gov/publication/ofr20241004/full). CC0 | Small waves: the report keeps anything from 0.01 m | Tidal bay, and one gauge sits behind a breakwater. The report dropped one gauge's data after 2020-05-11 as inaccurate. Wind not listed |
| **E** | [Zenodo 11077547](https://zenodo.org/records/11077547), GTM estuary, Florida | Files named `wind_data` and `wind_waves`. CC BY 4.0 | Possibly short open water | The page does not say whether the waves are measured or modelled |

## Looked at, not usable now
- **Closest match to our water, but not published as data:** USDA and University of Mississippi wave staffs in [Arkansas irrigation reservoirs](https://www.slideshare.net/slideshow/wind-and-wave-measurments-in-irrigation-reservoirs/37765540)
  with about 450 to 590 m of open water (2005 to 2012). The slides don't say if data is shared. The small-lake wave formula (Ozeren and Wren 2009) is by two of the same authors, so these records might not be an independent test of it.
- [Dryad B84C75](https://datadryad.org/dataset/doi:10.25338/B84C75), Tahoe seiches: ten stations, but only five weeks, and waves are not listed.
- [Dryad hx3ffbgk0](https://datadryad.org/dataset/doi:10.5061/dryad.hx3ffbgk0): ocean surf at Duck, NC. [Zenodo 20753381](https://zenodo.org/records/20753381), Rideau Canal boat wakes: a poster only.
- Not read, because the pages would not load: the USGS Grand Bay, Mississippi release and the journal paper for C.

## What record A can and cannot settle
- **Could, if its wave height is usable:** whether the rule picks the rougher of two near-shore spots on the same lake, and whether waves really stay under 3 inches where it says "out of the wind".
- **Cannot pass on its own under the WIND-RW2 plan.** [That plan](../real-water-2026-12-19/PLAN-2.md) needs at least 2 water bodies for both bank answers, so Tahoe alone would come out INCONCLUSIVE whatever it shows.
- **Cannot:** speak for small reservoirs. Tahoe is large, deep and mountain-sheltered, so a pass would still be one unusual lake, and
  wind from mid-lake buoys may differ from wind at the bank. Boat wakes are in the record too.
- This search was a few web searches, not a complete catalogue. Other records may exist.

## Next step (Mac mini)
1. Read record A's ReadMe and station files only: what "wave height" means there, positions, depths, dates, units, smallest height recorded.
2. Find a second water body. C and D are the first to check, the same way; both need a wind source.
3. If both hold up, write a new plan with its own id. Keep the accuracy marks of WIND-RW2, and justify any change to its minimum data (such as 2 water bodies)
   in that plan. Have it reviewed, and anchor it on Sector_Ops #51 **before any wave value is opened**.
4. Score once. Do not re-tune either rule on the WIND-RW2 buoys.

No spending is needed for this step. Our own wave loggers would be, and stay Michael's decision.
