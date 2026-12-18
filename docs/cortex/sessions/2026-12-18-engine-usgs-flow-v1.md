# Clarity and river flow: USGS discharge on the Water Data API, behind a switch that defaults to legacy (2026-12-18, approved-work runner)

Scope: calls E2, E3 and E4 of the USGS WaterServices → Water Data API migration plan (2026-11-22): `ClarityStateLoader.usgsSeries` (last 13 h, and
±3 h around the satellite pass) and `TributaryFlowService.usgs`. Code only. **The switch is off (`legacy`), and nothing was deployed or switched on.**

**Not to be merged without Michael's yes.** The 2026-11-22 session left these customer-facing reads for "after the owner decides", and the runner asked
him on Sector_Ops #51 (comment 7839917309). The branch and the draft PR are covered by the standing approvals; the merge waits for his answer.

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

- New `Sources/SectorEngine/Hydrology/USGSDischarge.swift`: one gauge's discharge for a window, used by all three calls.
- `ENGINE_USGS_FLOW_API` = `legacy` (default, also unset / empty / unknown) | `v1` | `shadow`, read from the Engine service's environment.
  - `legacy`: the same request strings and the same 8 s limit as before.
  - `v1`: the Water Data API, then legacy if that fails, inside the same 8 s in total. An empty answer is an answer and does not fall back.
  - `shadow`: the legacy answer is returned without waiting; v1 is read afterwards and compared by the plan's §5 discharge rule, one `[usgs-flow-shadow]`
    log line per read.
- v1 never merges sensors: with several at a gauge it uses the Engine's existing pick (`USGSWaterData.assemble`, Primary first) and refuses when the
  sensor details did not load. It also refuses a cut-short answer, another gauge, another unit, or a page link to another host.

## Limits

- No Swift toolchain here: build and tests ran in CI only. USGS's API could not be called from here either.
- The 12 recorded gauges (2026-10-07) were recorded with a box query and cut down to one gauge for the tests. The site-pinned request itself has not been
  tried against the live API.
- In `shadow` the comparison runs after the response, when Cloud Run may give the instance little CPU, so some lines can be late or missing.
- `shadow` doubles these USGS requests. The service already has `USGS_API_KEY`.

## Still open in the plan (not done here)

- `WaterLevelService` reads by site or site type (the lake temperature sensor, `ClarityGauge`), `jobs/hydrology-hourly/hourly.py` (fails from 2027-02-01)
  and the research tools still use only the legacy service.
- Owner steps: merge, deploy, `shadow` for at least 7 clean days, then `v1`.
