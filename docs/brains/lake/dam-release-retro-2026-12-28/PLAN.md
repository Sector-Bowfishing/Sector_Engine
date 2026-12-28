# DAM-RELEASE-RETRO-2026-12-28: can permitted sources tell Lake what a dam is releasing?

Research only. Written and frozen before any data for this test was read. Scored once. Nothing is written to Firebase, and nothing users see changes.
Owner direction: Michael, chat, 2026-12-28 UTC: fold Generation into Lake and test permitted dam-release sources on past data.

## Sources
- **USGS WaterServices** (`waterservices.usgs.gov`): instantaneous (`iv`) and daily mean (`dv`) discharge, parameter 00060.
- **USACE CWMS Data API** (`cwms-data.usace.army.mil/cwms-data/timeseries`): the operator's own outflow. The catalog path is never requested.
- Both go through `lake_gauge_census.Fetcher`: `robots.txt` is read first, a disallowed path is never requested, redirects are not followed, one request a second per host. If a path is disallowed, that part ends NOT_RUN.
- Never contacted: TVA, Reclamation RISE, the USGS OGC API. SWPA publishes only the current week, so it has no past data to test.

### Amendment 1 (2026-12-28, before any value was read)
The first fetch failed on request format, so only one file (USGS daily means, unopened) was saved. Two request details change; no lake, date, mark or rule does.
- CWMS gets the `Accept` header it requires (it answered 406).
- WaterServices redirects instantaneous values older than about 120 days to its own archive host, `nwis.waterservices.usgs.gov`. The tool now asks that host directly, after reading its `robots.txt`.
- A host that fails 4 times in a row is left alone until the next run.

## Lakes (`targets.json`, built offline from the stored 2026-11-01 survey)
401 surveyed dam lakes: 204 with a current USGS discharge gauge within 15 km below the dam (198 different gauges), 30 with an observed operator outflow series, 14 with both.
One series per lake, by a fixed order: hourly, then sub-hourly, then daily; average before instantaneous; reviewed before raw. Forecast, model and computed series are excluded.

## Two years
Year 1: 2024-12-01 to 2025-11-30. Year 2: 2025-12-01 to 2026-11-30. Days 2026-10-25 to 2026-11-01 are left out of A and scored nowhere, because the stored survey week was already looked at.

## Test A (primary): does the gauge below the dam show what the operator says it released?
- **Daily means.** Gauge: USGS `dv` mean. Operator: hourly or sub-hourly values averaged over the local standard day (fixed offset, longitude / 15 rounded), at least 18 different hours; an `Ave` value belongs to the interval that ends at its stamp. A daily series is used as published.
- **Day label.** A daily operator series may be stamped a day early or late. The shift (-1, 0 or +1 day) with the best year 1 hit rate is fixed, then used on year 2. Hourly series get no shift.
- **Hit:** gauge within 25% of the operator's outflow, or within 50 cfs, whichever is larger.
- **Scorable:** at least 200 shared days in year 2 (and 100 in year 1 for a daily series).
- **A lake passes** when, in year 2: at least 80% of days hit; the median gauge / operator ratio is 0.85 to 1.15 on days with 50 cfs or more; and the hit rate beats a constant guess (the operator's year 1 median).
- **Verdict:** `SUPPORTED` if at least 10 lakes are scorable and at least 80% of them pass. Otherwise, `SUPPORTED_NEAR_DAM_ONLY` if at least 8 lakes with the gauge within 5 km are scorable and at least 80% of those pass. Otherwise `NOT_SUPPORTED`, or `INSUFFICIENT` if fewer than 10 are scorable overall and fewer than 8 near the dam.
- **Independence:** some operators may compute outflow from the same gauge. A lake with at least 90% of days within 1% is labelled `SAME_NUMBERS`. It is reported, and the verdict is also shown without such lakes.

## Test B: are the gauges there at night?
- **Sample:** days 8 to 14 of each month, 84 nights a year, all 198 gauges.
- **Usable night:** a reading at most 2 hours old at 20:00 local standard time, and at least 3 readings between 21:00 and 03:00. Values flagged ice, equipment or otherwise not numeric do not count.
- **A gauge passes** with at least 90% usable nights in each year. No class verdict: the count of lakes is the result.

## Test C: does the operator series itself have a past record?
All 30 series: share of year 2 days with a value (at least 18 hours for hourly series). Passes at 90%.

## Test D (exploratory, no mark): does the evening flow hold through the night?
On usable nights: share where the 21:00 to 03:00 mean is within 25% or 50 cfs of the 20:00 reading, and share where flow at least doubles or halves (and moves more than 200 cfs). This says how often Lake would have to re-check. It is not a forecast test.

## Limits known in advance
- Past records do not show when a value first became public. CWMS values can arrive late. Live timeliness needs a separate check.
- A gauge below a dam measures the river, including side streams and canals that bypass it. A pass for 14 lakes does not prove the other 190.
- The survey was built from lakes whose level source is CWMS or USGS, so the 14 are not a random sample.
- One week of four of the 14 pairs (Folsom, Fort Gibson, Grand Lake, Jordan) was seen on 2026-12-27, before this plan. The marks were not set from it, but that week is excluded.
- A pass changes no score, status or setting. It only supports asking for the source to be built into Lake.
