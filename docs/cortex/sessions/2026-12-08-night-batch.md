# Session record: night batch 2026-12-07/08

Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine. Engine main 0760bef6. The scheduler stays PAUSED (owner-only). No deploys.

## Constraint that shaped the night
Nothing runs on the MacBook Pro (owner rule 2026-11-07): no local tests, builds or review agents. No cloud session was requested, so **no independent review could run, and nothing was merged.** Every change was written with git and edits only. GitHub CI ran the tests.

## Items
| # | Item | Result |
|---|---|---|
| 1 | Pulse "unknown event kind STATUS_UPLOAD_FAILED" | Sector-Pulse #27. The kind was missing from `events.KINDS`; the regression test uses the real store. CI green. Not installed. Waiting on review. |
| 2 | nw4 Water Temp smart refresh | #274 redesigned: 6 h cadence (about 4 starts a day), plus an `earlyRefresh` gate on a Weather CHANGE signal (max 4 a day, 120 min apart, yields start slots). Every start is a full refresh, so the job's last success still means "all lakes fresh". CI green. Waiting on review. |
| 3 | el5 ECCC reader | #273: R8 is FLAG. The mini's raw capture (Sector_Ops #51, 12-08 07:05Z) confirmed the -05:00 instants and the 2-day hourly span. Nothing needs a capture now. Waiting on review. |
| 4 | Hartwell sourceAgeHours -0.13 | #276. Cause: the Lake run fixes `now` at start and fetches readings later in the run. Fix: lag of up to 1 h reads as 0. Customer-visible, so Michael decides. |
| 5 | Clarity ESTIMATE copies | #277 (doc): recommend observed-only, as Water Temp (#270). Customer-visible, so Michael decides. |
| 6 | WT-SAT-1 | #278: scoring starts 2026-12-17, freeze by 12-16 23:59Z, a fixed weekly slip rule, and the lake list committed before scoring. |
| 7 | Wind after the Dec 3–8 outage | Finding below. No protocol changed. |

## Item 7 finding: Wind and the Dec 3–8 outage
**pW15 30-day shadow** (owner approval 2026-11-14, comment 6882501008: "a 30-day live shadow of the flag ... to confirm 0.15 carries over").
- **Lost:** 16 synoptic cycles, 12-03T12Z through 12-07T06Z. The collector looks back only 24 h, so they will not come back on their own.
- **Collector:** resumed 12-08 07:09Z (mini helper, #51 07:10Z).
- **Recorded:** the mini added the lost cycles to `GAPS.md` as a local outage, so the day-30 scorer leaves them out rather than scoring them as "no flag".
- **Restart: not needed.** Each cycle is scored on its own against METAR. The rule is frozen (p* 0.15), and nothing in the approval or in `pw15.py` asks for an unbroken run. A restart would throw away 19 good days.
- **Carry a gap note only: not enough.** The approval asks for 30 days, and ending on 12-15 gives about 26 days of data.
- **Recommendation: extend.** Keep the gap note and move the end date by the 4 lost days, to about 12-19, for 30 days of data. That changes no rule. It is the mini helper's recommendation too.
- **Backfill: recommend no.** A backfill from NOAA's archive would mix in a different collection method in what is a live-collection test.
- **Michael decides** both of these.

**Wind reliability gate** (dimension 8, `scoreboard.dim8`; GAPS WIND-RDY-001 "30 valid days").
- **The outage does not touch it.** `dim8` scores completeness over the first 30 full UTC days from `LIVE_START` 2026-10-08, so a fixed window of 10-08 to 11-06. December is outside it.
- **No valid days are lost.** The refresh gate's `validArchiveDays` can only hold or grow. Its hold rule (`wind_score_refresh`, "valid archive days fell") cannot be triggered by days that were never counted.
- **The outage is a gap in the cloud archive.** `wind-hourly` is started by the Orchestrator, and the scheduler has been PAUSED since 12-03 15:41Z, about 112 h by 12-08 07:00Z. Missing hours affect any later window that includes them.
- **Not checked:** the bucket ledger itself. This session has no read grant.

## Not done / handed on
- **Independent reviews and merges** for Pulse #27 and Engine #273, #274, #278, and this record.
- **#274 later steps:** a WaterTempBrainJob rebuild on the mini, then an Orchestrator deploy (blocked while PAUSED).
- **#273 finding 3:** a daily-median test with several readings per day.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
