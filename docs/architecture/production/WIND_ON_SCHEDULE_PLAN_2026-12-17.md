# Wind on schedule, every lake it can cover, with a customer copy: plan (DRAFT, 2026-12-17)

Status: **draft for Michael.** Nothing in this plan has been done. It changes no score, rubric, switch, schedule or live setting.
Source of the request: Sector_Ops #51, owner direction comment 7830065303 and Michael's chat of 2026-12-17 ("strong enough for
bowfishing, not a university research standard"). Standards: Rehtac Cortex 3.2.0 @ 12f9635 (pin a785035), pack sector/engine.

Steps marked **[LOGIN]** need Michael signed in to Google Cloud or Firebase as himself. Steps marked **[DECIDE]** need his
decision but no login. Everything else an agent can do under the standing approvals in `CLAUDE.md` (branches, PRs, reviews,
merges that change nothing customer-visible, the routine deploy, read-only checks).

## 1. Where Wind is today (observed)

| Fact | Evidence |
|---|---|
| Wind's runner is the Cloud Run job `wind-hourly`, started by the Orchestrator when Wind is due (every 1.5 h). Its own Cloud Scheduler is deprecated and paused | `control_manifest.json` `brains.wind.executionTarget`, `schedule.deprecatedScheduler` |
| The Orchestrator scheduler is ENABLED and its hourly cycles succeed (5 of 5, last 01:50Z on 12-18), latch CLEARED | ops-status run 50209049563 |
| **Wind has not run since 2026-11-06.** No Wind execution in the 24 h before 12-16 04:19Z; readiness 33% (code live ✓, runs clean ?, real values ✓, customer copy ✗, reaches app ✗, validated ✗) | #51 comment 7759074809 |
| The cloud archive (`gs://sector-wind-candidate/wind/v1`) stops at 2026-10-23 (the owner pause). A Pulse `wind-hourly` archive on the Mac mini ran 10-19 to 11-06 04Z and then stopped | `wind-brain/research/archive-continuity-2026-11-23/README.md` |
| Whether Wind is enabled in `/control/executionControlV1` is **NOT_VERIFIED**: ops-status does not read it without the optional RTDB read grant, and this host has no read token | ops-status 50209049563 ("execution control: not read") |
| The cloud-run exception that kept `wind-hourly` running (approved 2026-10-14, at most $5/month) had the stop condition "reliability gate satisfied (about 2026-11-08), then re-decide". That point has passed, so the cost needs re-deciding | `control_manifest.json` `brains.wind.schedule.exception` |
| Lakes: live wind **state** for 4 TVA lakes (Guntersville, Wheeler, Wilson, Pickwick; the only lakes with forcing archived). 70 more lakes have a QA-passed fetch **profile** (geometry, no wind). Every other directory lake gets readiness `DISCOVERED` | `brains/wind/runtime/sector_wind/brain/publish.py` §1–2; continuity README (profile cache 70) |
| Customer copy: **Wind has no per-lake customer copy.** Its only planned copy, `/customer/wind/outlookModel` (a global model choice), has an unwired writer. The phone's wind comes from the Engine's own Open-Meteo call, labelled `ESTIMATE` (owner approval 2026-11-11) | `docs/architecture/data/CUSTOMER_BRAIN_OUTPUT_PATH_V1.md` §8–9 |
| The Pulse path (`wind-central`) still has open blockers: the Pulse catalog must pass `--read-rtdb` (Sector-Pulse code), the 7-day shadow, the archive seed, and owner approvals | `tools/ops/hybrid-stage/wind.json` `blockers` |

## 2. Recommended route: restore the cloud path first

Wind has run in production on `wind-hourly`. Restoring it is the shortest route to "running on schedule" and does not depend
on the Mac mini staying awake (Wind is the hourly Brain; failover is off on the Pulse path). The Pulse move stays as a later
cost saving, with its blockers unchanged.

### Phase A: running on schedule again (4 lakes live, 70 profiled)

| # | Step | Who | Gate |
|---|---|---|---|
| A1 | Read the live control: `python3 tools/ops/execution_control.py show`. Record Wind's `enabled` and limits, and the current `approvalRef` | **[LOGIN]** Michael (Cloud Shell), or an agent with the RTDB read grant | read-only |
| A2 | Decide whether `wind-hourly` may run in the cloud again, and at what monthly ceiling. The October exception was $5/month | **[DECIDE]** Michael | spend (CLAUDE.md "anything that costs money") |
| A3 | Redeploy the `wind-hourly` job from current `main` with `brains/wind/deploy/deploy-job.sh` (it never creates or resumes a scheduler; it only pauses one it finds ENABLED). Record the old image first for rollback | **[LOGIN]** Michael (Cloud Shell). There is no GitHub workflow for this job | deploy (no approved workflow covers it) |
| A4 | Enable Wind in the execution control: `execution_control.py brain --brain wind --enable-brain --changed-by michael --reason "restore Wind (ran in production until 2026-11-06)"` | **[LOGIN]** Michael, or an agent under standing approval item 9 if Michael gives the session the owner identity | restores a Brain that already ran in production (item 9) |
| A5 | Watch the next 3 cycles: ops-status, then `tools/ops/brain_readiness.py` box 2 ("runs clean"). Post the result on #51 | agent | read-only |
| A6 | Rollback if a cycle fails twice: `execution_control.py brain --brain wind --disable`; restore the old `wind-hourly` image | **[LOGIN]** Michael | — |

Expected result: Wind readiness box 2 ✓ (33% → 50%). No customer change.

### Phase B: every lake it can cover

Wind can only give a bank-level answer where it has a fetch table (lake shoreline geometry) and forcing (forecast and
observation points for that lake).

| # | Step | Who | Gate |
|---|---|---|---|
| B1 | Coverage record: for every directory lake, list whether a QA-passed fetch table exists (70 today) and whether NBM/RTMA points are cut out for it (4 today). Write it as the RS-41 Wind coverage record | agent | read-only research |
| B2 | Code: extract NBM and RTMA at one point per profiled lake (the lake centre from the Lake Registry extent), so the 70 profiled lakes get a wind **state**, not only a profile. Default off behind a lake-list setting; tests prove the 4 current lakes are unchanged | agent (PR) | output change → **[DECIDE]** Michael approves turning it on |
| B3 | Build fetch tables for the remaining directory lakes that have a HIGH or MEDIUM confidence shoreline in the Lake Registry, with the frozen 9-ray method and the existing national QA | agent (research, then PR) | output change → **[DECIDE]** |
| B4 | Roll out in batches (IO-13): each batch is checked against the practical bar (`docs/brains/scoring/drafts/WIND_PRACTICAL_BAR_DRAFT_2026-12-17.md`) before it is turned on | agent prepares, **[DECIDE]** Michael per batch | — |
| B5 | Cost check before B2 goes live: minutes per cycle and bucket bytes per day for 74 lakes, then for the full set | agent | spend → **[DECIDE]** if above the A2 ceiling |

### Phase C: refreshing a customer copy

| # | Step | Who | Gate |
|---|---|---|---|
| C1 | **Decide what a Wind customer copy is.** Owner rule IO-14 lets a customer copy hold only real observations of that lake, never a modelled value. A wind forecast is modelled. Options: (a) **"wind now" per lake**: the latest observed speed and direction from the nearest ASOS/METAR station within a set distance, plus the observation time (a real observation, but of the airport, not the lake); (b) (a) plus the RTMA analysis value (RTMA blends observations into a model grid: Michael decides whether that counts as observed); (c) keep today's Engine Open-Meteo forecast (labelled `ESTIMATE`) and publish no Wind copy. Bank exposure for tonight is a forecast product under any option | **[DECIDE]** Michael | defines "observed" for Wind (IO-14) |
| C2 | Build the chosen copy the same way as the Clarity and Water Temp copies: a Publisher planner and writer behind a new switch `PUBLISHER_CUSTOMER_WIND`, **default off**, plus a read-only Engine reader. Tests, review, merge | agent (PR) | merge allowed only with the switch off |
| C3 | Database rules for `customer/lakes/{k}/wind` (deny every client write; reader identity only), added to the Sector_Ops rules PR | **[LOGIN]** Michael (Firebase deploy) | rules |
| C4 | Turn the Publisher switch on (copies start refreshing every Wind cycle) | **[LOGIN]**/**[DECIDE]** Michael (deploy setting) | customer-visible |
| C5 | Serve the Wind tile from the copy | **[DECIDE]** Michael (`serve` flip) | customer-visible |

Note: the customer reader identity (option C of 2026-12-16, Cloud Shell block step 3b) is shared with the other copies and is
not repeated here.

## 3. Everything that needs Michael's login, in one list

1. A1 read the execution control (or grant the optional RTDB read role to the status account so agents can read it: IAM).
2. A3 redeploy `wind-hourly` from `main`.
3. A4 enable Wind in the execution control (or give a session the owner identity for standing approval item 9).
4. A6 rollback, if needed.
5. C3 database rules for the Wind copy.
6. C4 the Publisher switch.

Decisions without login: A2 (cloud cost ceiling), B2/B3/B4 (more lakes), C1 (what a Wind copy is), C5 (serve), and the
practical bar itself.

## 4. What this plan does not change

The Wind certification score (3.3), BWIS v1 (5.4), Wind Specialist Capability V2 (6.7), every rubric, `frozen-scores.json`,
the execution control, every switch, every schedule and the Publisher order (Water Clarity → Fish → Wind) are unchanged.
