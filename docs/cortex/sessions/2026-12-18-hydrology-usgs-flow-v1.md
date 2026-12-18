# Hourly hydrology job: USGS discharge on the Water Data API, behind a switch that defaults to legacy (2026-12-18, approved-work runner)

Scope: call P1 of the USGS WaterServices → Water Data API migration plan (2026-11-22): `usgs_latest` in `jobs/hydrology-hourly/hourly.py`. Code only, under the
standing owner approvals. **The switch is off (`legacy`), the job's scheduler stays paused, and nothing was deployed or switched on.**

The job is classified RESEARCH, has been paused since 2026-10-13, and no customer path reads its output (`sector_brain_platform/jobs.py`). That is why this one
does not wait for the answer asked for on Sector_Ops #51 about the customer-facing reads (#347, #348).

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

- New `jobs/hydrology-hourly/usgs_flow.py`. `HYDROLOGY_USGS_API` = `legacy` (default, also unset / empty / unknown) | `v1` | `shadow`.
  - `legacy`: the same request, the same 60 s limit and 3 tries, the same output.
  - `v1`: the Water Data API (20 s, 2 tries), then legacy if that fails. "No reading" is an answer and does not fall back.
  - `shadow`: the legacy answer is stored; v1 is read after it and compared, one `[usgs-hydrology-shadow]` log line per gauge.
- v1 refuses another gauge, another unit, a time without a zone, a page link or redirect that leaves the API, and several sensors whose details did not load. It
  picks one sensor the way the Engine does and never merges them. The newest reading decides, as in legacy.
- The job had no tests. `test_usgs_flow.py` now runs in `python-jobs-tests`, partly on the answers both services gave at the same moment on 2026-10-07: same value
  and time at all 12 gauges.

## Limits

- Nothing was sent to the live USGS API (not reachable from here). The site-pinned request with `time=PT3H` has not been tried against it.
- In `v1` the stored `at` is UTC (`…+00:00`) instead of the gauge's local offset. It is the same moment, and `ClarityTime.parse` is written to read both.
- `shadow` compares only the one value the job keeps, not the whole window.
- `deploy-job.sh` sets its environment with `--set-env-vars`, which drops anything not listed: a redeploy returns the switch to `legacy` and removes
  `USGS_API_KEY`. Add both there when the switch is approved. Giving the job the key is a permission change (owner).

## Decision before `v1` or `shadow` is switched on

`api.waterdata.usgs.gov/robots.txt` disallows `/ogcapi/*/collections/*/items*` (recorded in CG-3.1-30). The owner's rule is that research follows robots.txt while live
readers stay as they are (Sector_Ops #51, 7829886722), and his 2026-11-22 rule allows documented agency APIs at most hourly. This job is a documented-API reader run hourly,
but it is classified research, so which rule covers it is his call. It only matters if the job is ever resumed.

## Still open in the plan

- P2 to P6: offline and research tools still use only the legacy service (they fail by 2027-02-22).
- Resuming the job at all is a separate owner decision (cost freeze).

## Review

Round 1 (e59a713d): CHANGES NEEDED, 0 HIGH, 1 MEDIUM, 3 LOW; the legacy default was the same as main on 18 answers. In `v1`, some malformed answers crashed the job
instead of falling back; every failure now falls back to legacy. An empty page link and an infinite value are refused, and the tests now cover the switch, the
redirect guard, the time limit, the tolerance and the job's own call.
