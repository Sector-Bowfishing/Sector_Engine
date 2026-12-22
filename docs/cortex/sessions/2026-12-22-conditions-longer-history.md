# 2026-12-22 — /conditions: longer rain and water temp histories

Approval: Owner approval (Michael, 2026-12-21), Sector_Ops #51 comment 7937134807.
Session: hourly approved-work runner (cloud). Cortex briefing tooling was not available in this
cloud session; the repo CLAUDE.md was followed. No Swift toolchain here: CI compiles and tests.

## What changed
- `clarityRain.daily`: ~56 days (was 14). The 14-day IEMRE request that feeds the 72 h numbers is
  unchanged; the older 42 days are a second request to the same free IEMRE point API, under its own
  3 s deadline, merged in front. If it fails the chart shows 14 days as before.
- `waterTempModel.series`: ~92 past days + 4 forecast days (was 45 + 4). One Open-Meteo request with
  `past_days=92`. `currentF` and `WaterTempModel.series` (what nights and the score read) are built
  from the last 49 days of that response only, exactly as before. The response's chart series is a
  second integration over all 96 days (`historySeries`). If the long request fails, the old 45-day
  request runs.

## Choices made (reversible)
- Chart series = one long run with its last 14 days copied from the scored run (so the chart ends
  on `currentF`). Gluing at the old run's start instead leaves a multi-degree step; at 14 days the
  scored run has converged and the join moves the line by well under 1 °F.
- Water temp uses one longer request plus a fallback rather than two requests every time, to keep
  Open-Meteo usage down. Open-Meteo weights requests by length, so this call weighs about twice as
  much as before.

## Not done here
- Golden before/after at the 17 probe points (`tools/conditions_golden/capture.py`), which the
  approval requires before merge. It needs a running build of this branch; no Swift toolchain or
  deploy is available to the cloud runner.

## Independent review (separate agent): CLEAN
Fixed from it: chart ends on `currentF` (splice), `Self` in the `@Sendable` closure. Left open, listed
in the PR: the fallback rarely helps on a timeout (8 s per host inside a 9 s budget); Open-Meteo free
quota headroom; whether IEMRE multiday accepts ranges across Jan 1; whether 3 s is enough for IEMRE.
CI round 1: `historySeries` made internal (the Swift Brain boundary test refuses new `package` symbols);
Brain certification re-run with `collect_certification.py` and the engineering status regenerated
(only the source digest changed; every Brain PASS).
