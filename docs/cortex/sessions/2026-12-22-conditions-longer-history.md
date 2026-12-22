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
- Chart series = one long run, not the old 45-day run with older days glued on: gluing leaves a
  multi-degree step where the old run's seed starts. Cost: the chart's recent days can differ from
  the scored values by the leftover spin-up error (~0.05 °F, ~0.1 °F in a fast-cooling month).
- Water temp uses one longer request plus a fallback rather than two requests every time, to keep
  Open-Meteo usage down. Open-Meteo weights requests by length, so this call weighs about twice as
  much as before.

## Not done here
- Golden before/after at the 17 probe points (`tools/conditions_golden/capture.py`), which the
  approval requires before merge. It needs a running build of this branch; no Swift toolchain or
  deploy is available to the cloud runner.
