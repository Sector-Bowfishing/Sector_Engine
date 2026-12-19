# Named USGS gauges and site-type boxes on the Water Data API, behind a switch that defaults to legacy (2026-12-18, approved-work runner)

Scope: call E1(b) of the USGS WaterServices → Water Data API migration plan (2026-11-22): the `WaterLevelService` reads that ask for a gauge by name
(`sites=`) or a box by site type (`siteType=LK`). They serve a lake's own USGS temperature sensor (`LakeTempSensorService`), the lake temperature gauge
close by (`nearestWaterTemp`) and Clarity's arm gauge (`ClarityGauge`). The Water Temperature Brain uses the first two. Code only. **The switch is off
(`legacy`), and nothing was deployed or switched on.**

**Not to be merged without Michael's yes**, the same as Sector_Engine#347, its sister change for river flow: the 2026-11-22 session left these
customer-facing reads for "after the owner decides", and the question is open on Sector_Ops #51 (comment 7839917309).

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

- New `Sources/SectorEngine/Fetchers/USGSSiteSeries.swift`; `WaterLevelService` sends its named and site-type reads through it.
- `ENGINE_USGS_SITE_API` = `legacy` (default, also unset / empty / unknown) | `v1` | `shadow`, read from the process environment. It is separate from #347's
  `ENGINE_USGS_FLOW_API`, so each can be compared and switched on its own.
  - `legacy`: the same request and time limits as before.
  - `v1`: the Water Data API (at most 5 s), then legacy if that fails. An empty answer is an answer and does not fall back.
  - `shadow`: legacy is returned without waiting; v1 is read afterwards and compared by the plan's §5 rule, one `[usgs-site-shadow]` log line per gauge.
- v1 refuses a water temperature when the sensor's details did not load, because they say whether it sits deep. It also refuses a cut-short answer, another
  gauge, another unit, a page link to another host, and a site-type box in which a gauge's type is unknown.

## Limits

- No Swift toolchain here: build and tests ran in CI only. USGS's API could not be called from here.
- **No water-temperature answer from the new service has been recorded.** Those tests are hand-built. Not confirmed against the live API: that
  `web_description` or `sublocation_identifier` carries the depth that legacy puts in `methodDescription`, and that `site_type_code` is `LK` for lakes. A
  rejected lookup falls back to legacy; a depth that is simply absent does not, and a deep sensor would pass. Before `v1`, check every USGS lake sensor in
  `docs/data/temp_sensors.csv` in the shadow log.
- `ClarityGauge` runs under a 3 s limit. If v1 fails slowly, legacy is not asked and the last good reading (if any) is served.
- `shadow` adds requests on the same USGS key as the served level, discharge and turbidity reads, with no back-off. If USGS starts answering 429, turn it off.
- The log lines are not worded like the Lake Brain's `[usgs-shadow]` lines. An empty legacy answer counts as `disagree` here, not `legacy-unavailable`.
- `HTTP.get` follows redirects with the key header attached. This is already so for the existing USGS reads.
- In `shadow` the comparison runs after the response, when Cloud Run may give the instance little CPU, so some lines can be late or missing.
- The Water Temperature Brain job runs this code in its own environment. It has neither the switch nor `USGS_API_KEY`.

## Review

Round 1 (75d5a581): default path identical to main. One MEDIUM (in `v1`, a slow failure could cost Clarity its last good reading) and 8 LOW. Fixed: the
MEDIUM, the `api=` label after a fallback, unreadable pages passing for "no readings", details that lack the depth field, tests, comments. Recorded as
limits above: shadow back-off, log wording, redirects. Not tested: how `nearbyReadings` builds the query.

## Still open in the plan (not done here)

- `jobs/hydrology-hourly/hourly.py` (fails from 2027-02-01) and the research tools still use only the legacy service.
- Owner steps: merge, deploy, `shadow` for at least 7 clean days, then `v1`. The 7 days must end before 2027-01-11; after that legacy has no answer to
  compare with.
