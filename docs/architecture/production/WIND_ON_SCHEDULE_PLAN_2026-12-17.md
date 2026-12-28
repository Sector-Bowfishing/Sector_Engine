# Wind on schedule, every lake it can cover, with a customer copy: plan (DRAFT, revision 3, 2026-12-19 UTC)

> **Revision 3.** Two decisions are now made (Owner approval, Sector_Ops #51 comment 7860536067): the Google backup ceiling is
> **$5 a month**, and "observed" wind means **station and buoy readings only**. The commands Michael runs are in
> `WIND_OWNER_BATCH_2026-12-19.md`, which replaces the §7 commands L3 and L4 of revision 2 (both were wrong, see §7).
> Still open: Michael's yes to start the 7-day shadow (P4).

Status: **draft for Michael.** Revision 2 follows Michael's direction of 2026-12-17 (chat, relayed in the Engine session):
**every Brain runs on the Mac mini through Pulse; Google Cloud is the backup only.** Revision 1 (2026-12-17) restored the
cloud job first; that route is withdrawn. Source of the request: Sector_Ops #51, owner direction comment 7830065303.
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (pin a785035), pack sector/engine.

This plan changes no score, rubric, execution control, Publisher switch, schedule or customer-visible setting. Steps marked
**[LOGIN]** need Michael signed in to Google Cloud or Firebase as himself. They are collected, with exact commands and rollback
targets, in §7. Steps marked **[OK]** need his yes but no login. Everything else an agent does under the standing approvals in
`CLAUDE.md`. Nothing runs on the MacBook Pro.

## 1. Where Wind is today (observed 2026-12-18)

| Fact | Evidence |
|---|---|
| **Wind has not run since 2026-11-06.** The cloud archive stops at 2026-10-23 (owner pause); a Pulse `wind-hourly` archive on the Mac mini ran 10-19 to 11-06 04Z | `wind-brain/research/archive-continuity-2026-11-23/README.md`; Pulse `runs/wind-hourly` (3 runs, last 11-06) |
| On the Mac mini, Pulse's Wind jobs are all off: `wind-hourly` off, `wind-artifact` off, `wind-central` (the lease job) off. `wind-bakeoff` (research collector) is on | `~/Library/Application Support/SectorPulse/config.json` (read 2026-12-18) |
| The Wind → Pulse move was staged on 2026-11-23 (`tools/ops/hybrid-stage/wind.json`): runner primary `pulse`, cutover CENTRAL, IAM W-H1 done, Mac mini power settings done, `wind-central` passes `--read-rtdb` (Sector-Pulse #22). Open: the 7-day shadow, the archive seed, the owner approvals | `tools/ops/hybrid-stage/wind.json` `blockers` |
| The cloud `wind-hourly` Cloud Scheduler is recorded PAUSED and deprecated ("never resume: the orchestrator is the only scheduling authority") | `jobs/brain_platform/sector_brain_platform/control_manifest.json` `wind.schedule.deprecatedScheduler` |
| Runner policy: Wind's primary is the default (`cloud`); failover is OFF for every Brain | `jobs/brain_platform/sector_brain_platform/runner-policy.json` |
| Whether Wind is enabled in `/control/executionControlV1` is **NOT_VERIFIED** (no read token on this host) | ops-status run 50209049563 |
| Lakes: live wind state for 4 TVA lakes; a QA-passed exposure profile (no wind) for 70 more; `DISCOVERED` for the rest of the directory | `brains/wind/runtime/sector_wind/brain/publish.py` |
| No Wind customer copy. The phone's wind is the Engine's own Open-Meteo call, labelled `ESTIMATE` | `docs/architecture/data/CUSTOMER_BRAIN_OUTPUT_PATH_V1.md` §8–9 |

## 2. What Cortex already says (Pulse first, cloud as backup)

Cortex `projects/sector/shared/standards/platform.md`, section **"Sector Pulse"**:

- **PL-13 Pulse compatibility and independence.** Pulse jobs use the same contracts, artifacts, monitoring and publication
  gates as cloud jobs, and local execution does not authorize production writes. Cloud and local may coexist only with explicit
  writer ownership and **no duplicate scheduled writers**. Pulse "may run eligible background jobs on the Mac mini to reduce
  cost" but is "never a required dependency for customer-facing production intelligence". **Every job production needs has a
  cloud execution path or a documented continuity path** (a cloud fallback, or bounded staleness with an explicit degraded
  state), and the behaviour when Pulse is offline is documented and tested. **Pulse-only Brains (CG-3.1-28):** a Brain may run
  only on Pulse while it is not production-required; before it becomes production-required (customer eligibility approved, or
  a customer copy consumes it) it gains a cloud continuity path or a recorded owner exception.
- **PL-20 Off-cloud runner.** Pulse is a second executor, never a second scheduling authority: the Orchestrator stays the only
  scheduler and grants a compare-and-swap **lease**, so only one runner holds a cycle. **Failover between runners is off by
  default.** Credentials on the Mac mini are short-lived tokens only.

What follows for Wind:
1. Pulse is Wind's primary runner (owner direction; recorded per Brain in `runner-policy.json` by the cutover PR, as for
   Water Clarity, Lake, Water Temp and Sector Intelligence).
2. The Google job is the backup, used only through the lease with failover enabled for Wind. While failover is off, a missed
   Pulse cycle means stale wind (bounded by `staleAfterHours` 1.5 and shown as stale), not a cloud run.
3. The old `wind-hourly` Cloud Scheduler stays PAUSED forever, so Wind can never run in both places (PL-13, PL-15).
4. Before a Wind customer copy goes live (Phase C), Wind becomes production-required, so the Google backup must be armed or
   Michael records an exception (CG-3.1-28).

Gap: Cortex does not state "every Brain runs on Pulse first, the cloud is the backup" as a rule. It allows it per Brain.
Recorded as CG-3.2-2 in `docs/cortex/CORTEX_GAPS.md` for a Cortex maintenance session.

## 3. Phase 1 (first): Wind's Pulse job on the Mac mini

The route is the one Water Clarity and Lake took: a 7-day shadow on Pulse, then the cutover to `wind-central` under the lease.

| # | Step | Who | Status |
|---|---|---|---|
| P1 | Seed the shadow archive on the Mac mini from the Wind candidate archive (D5) and run `tools/ops/wind_archive_continuity.py` | agent | **DONE 2026-12-18.** The 83 required fetch-table and grid objects were copied from the local frozen copy (`wind-brain/validation/candidate-archive/FROZEN_2026-10-15`), each MD5-identical to the bucket listing of 2026-11-23. No cloud login was used. Verdict **CONTINUOUS**, watchdog scope PASS (74 D3 lakes). Location: `~/Library/Application Support/SectorPulse/job-data/wind-shadow/archive` |
| P2 | Build the shadow job: Engine `brains/wind/runtime/shadow_cycle.py` (seal with `--read-rtdb`, no `--emit`; plain copy for the report; daily re-seal) and the Pulse catalog job `wind-shadow`, **off** | agent | **Built:** Sector_Engine #337 and Sector-Pulse #32 (tests green; independent review findings fixed). Merge Engine first. **Recorded deviation from the protocol's Setup:** the shadow uses `job-data/wind-shadow/archive`, not `wind-central`'s folder, because Pulse's sandbox lets a job write only its own data folder; P7 moves it to `wind-central` at the cutover, so it is still the archive `wind-central` will use |
| P3 | Rehearsal seal on a scratch copy of the archive (live NOAA ingest, nothing handed off) | agent | **Not run:** the permission system declined the local run in this session. The first shadow cycle serves as the rehearsal |
| P4 | Start the 7-day window: update the Pulse checkout to main, restart the Pulse service at a quiet minute, turn on `wind-shadow`, name the window start (the first full hour after the first good seal), write it to `job-data/wind-shadow/window-start` (`YYYY-MM-DDTHH:00:00Z`; re-seals begin only then) and post it on #51 | **[OK]** Michael (protocol owner step 1). No login | ready after P2 merges |
| P5 | Watch the window. Daily: the seal count, re-seal records, Mac mini sleep log. Day 8: `wind_pulse_shadow.py report --artifacts …/seals --store local:…/archive --reseals …/reseals --start <window start> --pmset-log <file>` and post the verdict | agent | — |
| P6 | Cutover, after a PASS: `tools/ops/hybrid_stage.py apply --brain wind --approval-ref <Michael's #51 comment> --blockers-cleared --write` in a PR (runner primary `pulse`, CENTRAL, watchdog), the Wind knowledge-release approval record, then the routine Orchestrator and Publisher deploy | agent prepares, **[OK]** Michael (owner approvals listed in the stage file) | Wind release already approved (comment 7093921466). The PR must also set `freshness.dueAfterHours` 0.75 for `wind` in `control_manifest.json`: with only `staleAfterHours` 1.5, the hourly Orchestrator grants Wind every second cycle, so it would run every 2 h, not hourly. Replaces draft #177 |
| P7 | Copy the shadow archive to `wind-central`'s data folder on the SSD (`/Volumes/DevSSD/SectorPulse/job-data/wind-shadow/archive` → `/Volumes/DevSSD/SectorPulse/job-data/wind-central/archive`; Pulse's `jobs.dataRoot` since 2026-12-28, not the old internal folder), re-run the continuity check, turn on `wind-central` in Pulse | agent, after P6 | — |
| P8 | Switch Wind on in the execution control (owner batch step 6), with `maxStartsPerCycle` raised (last recorded value 2; Lake and an hourly Wind would fill both). **Never before P6 is deployed:** the watchdog trips `CONTROL_OUTSIDE_POLICY` for an enabled Brain missing from `watchdog-policy.json`, which halts every Brain | **[LOGIN]** Michael | after P6–P7 |
| P8b | First-publish baseline acknowledgement (cutover plan M6): the Publisher refuses the first Wind artifact as `BASELINE_UNRECONCILED` until Michael reviews the diff and types ACK. Script to be adapted from the reviewed Water Temp one (comment 6890543318) | agent prepares, **[LOGIN]** Michael | not written |
| P9 | **Confirm it publishes real values:** the first CENTRAL Wind publish, then the 4 live lakes' states read back (speed, direction, time, `source`), readiness box 2 ("runs clean") and box 3 ("real values") on `tools/ops/brain_readiness.py`. Posted on #51 | agent (read-only) | — |

Order matters: the shadow protocol requires Wind to stay **off** in the execution control and the cloud job to stay paused for
the whole window. Turning Wind on earlier voids the window (`WIND_PULSE_SHADOW_PROTOCOL_V1.md` "No other live Wind writer").

## 4. The Google backup

| # | Step | Who |
|---|---|---|
| G1 | Keep the backup **off**: `runner-policy.json` failover stays `enabled: false`; the `wind-hourly` Cloud Scheduler stays PAUSED (§7 L2 confirms it) | — |
| G2 | Code the self-stop, **default off**: a cloud-only monthly run cap for failover in `runner-policy.json` (for example `failover.monthlyRunCap.wind`), enforced where the lease is granted (`runner_lease.py`), so the cloud stops taking Wind's lease once the month's cap is reached. Tests, review, merge | agent (PR) |
| G3 | **Not ready (found 2026-12-19):** `wind-hourly` as deployed by `brains/wind/deploy/deploy-job.sh` sets `SECTOR_WIND_BRAIN_RTDB_URL` and writes the database directly, around the Publisher. Once Wind is CENTRAL, the backup must first be changed to seal an artifact and hand it off like Pulse does (agent PR), with G2. Then: redeploy it (the script needs `MICHAEL_APPROVED_WIND_DEPLOY=yes` and adds IAM bindings), then a policy PR setting failover on for `wind` with his `approvalRef`, then the routine Orchestrator deploy | **[LOGIN]** + **[OK]** Michael |
| G4 | Second guard: a Google Cloud budget alert at the ceiling on the project | **[LOGIN]** Michael (billing) |

**Cost estimate (Google backup only; the Mac mini costs nothing per run).** Basis:
`docs/brains/platform/cost-freeze/PREPRODUCTION_RECURRING_JOB_INVENTORY.md`, where `wind-hourly` measured 198 s per run at
1 vCPU / 2 GiB, $4.1 for 720 runs. That is **≈ $0.0057 per run**, for 4 live lakes.

| Case | Cloud runs a month | Cost a month |
|---|---|---|
| Pulse healthy, backup armed but unused | 0 | $0 (plus about $0.05 for the 47 MB bucket, already paid today) |
| Mac mini down 1 day a month | 12–24 (Wind is due every 1.5 h; one per hourly or two-hourly cycle) | ≈ $0.07–0.14 |
| Mac mini down the whole month (worst case, 4 lakes) | 360–720 | ≈ $2.1–4.1 |
| More lakes turned on (Phase B) | same count | per-run cost rises with the batches turned on; see the batch PR's estimate |

At today's 4 lakes the worst case is under $5, so the cap only binds once more lake batches are on. The free tier is probably
used up by the `sector-engine` service, so the estimate assumes incremental billing. **Ceiling: $5 a month, approved by Michael
(Sector_Ops #51 comment 7860536067), with the backup stopping itself at the ceiling (G2 + G4, not built yet).**

## 5. Phase B: every lake it can cover (code only; each batch off)

| # | Step | Who | Gate |
|---|---|---|---|
| B1 | Coverage record per directory lake: fetch table (70 today) and point forcing (4 today) | agent | read-only |
| B2 | **Merged** (Sector_Engine #338, e462de39; every batch off). Code: a wind **state** from NBM and RTMA at one point per lake, grouped in named batches (batch 1: the 70 profiled lakes with fetch QA PASS; then FLAGGED; then the rest of the directory by region), **every batch off**, tests proving today's output is unchanged | agent (PR) | written 2026-12-18; PR listed in the #51 report |
| B3 | Fetch tables (bank exposure) for directory lakes with a HIGH or MEDIUM shoreline, by the frozen 9-ray method and the national QA | agent (research, then PR) | — |
| B4 | Turn on one batch at a time, each checked against the practical bar (`docs/brains/scoring/drafts/WIND_PRACTICAL_BAR_DRAFT_2026-12-17.md`) | **[OK]** Michael per batch | output change |
| B5 | Per-batch cost on the Google backup (§4) before each batch | agent | spend → **[OK]** above the ceiling |

## 6. Phase C: a customer copy

| # | Step | Who | Gate |
|---|---|---|---|
| C1 | **DECIDED** (Michael, comment 7860536067): what counts as "observed" wind (IO-14) is **station and buoy readings only** (ASOS/METAR, NDBC, with the observation time and distance); every forecast, including RTMA analysis and Open-Meteo, stays `ESTIMATE` | **[OK]** Michael | defines "observed" for Wind |
| C2 | Publisher planner and writer behind `PUBLISHER_CUSTOMER_WIND`, default off, and a read-only Engine reader | agent (PR) | merge with the switch off |
| C3 | Database rules for `customer/lakes/{k}/wind` | **[LOGIN]** Michael (Firebase) | rules |
| C4 | Arm the Google backup (G3) or record the exception (CG-3.1-28), then the Publisher switch on | **[LOGIN]**/**[OK]** Michael | customer-visible |
| C5 | Serve the Wind tile from the copy | **[OK]** Michael | customer-visible |

## 7. Michael's login steps, in one batch

Run in Cloud Shell or on the Mac mini, never on the MacBook Pro. Record the rollback target **before** each step and paste it
on #51. None of these is taken by an agent.

| # | When | Record first (rollback target) | Command | Rollback |
|---|---|---|---|---|
| L1 | any time (read-only) | — | `python3 tools/ops/execution_control.py show > wind-control-$(date -u +%Y%m%dT%H%MZ).json` (this file is also L3's rollback target) | none needed |
| L2 | any time (read-only) | — | `gcloud scheduler jobs describe wind-hourly --project sector-9393c --location us-central1 --format 'value(state)'` (expect `PAUSED`) | if it says `ENABLED`: `gcloud scheduler jobs pause wind-hourly --project sector-9393c --location us-central1` |
| L3 | after P6–P7 | — | **Replaced by owner batch step 6.** The revision 2 command ignored `--approval-ref` (the `brain` command keeps the existing one) and left out the first publish (P8b) | owner batch step 6 |
| L4 | **do not run** | — | **Withdrawn:** it omitted `MICHAEL_APPROVED_WIND_DEPLOY=yes` (the script refuses without it), and it deploys the direct database writer and adds IAM bindings. See G3 | — |
| L5 | with L4 | the project's budget list: `gcloud billing budgets list --billing-account <account>` | a budget at the confirmed ceiling with an alert at 100% (G4) | delete that budget |
| L6 | Phase C only | the current rules file in Sector_Ops | the rules deploy for `customer/lakes/{k}/wind` | redeploy the recorded rules |

Not login steps, but Michael's **[OK]**: P4 (start the shadow window), P6 (cutover approvals), G3 policy PR, each Phase B
batch, C1, C5.

## 8. Decisions list

1. The Google backup ceiling: **$5 a month. DECIDED** (comment 7860536067).
2. Whether to arm the Google backup at all before Phase C (after Phase C it is required, or an exception).
3. **P4: start the 7-day shadow window. OPEN; the next step for Wind.**
4. Each Phase B batch.
5. C1: observed wind = stations and buoys only. **DECIDED** (comment 7860536067).
6. Adopting the practical Wind bar (draft) and admitting the 30-day reliability measurement (3.3 → 3.9). **Not approved.**

## 9. What this plan does not change

The Wind certification score (3.3), BWIS v1 (5.4), Wind Specialist Capability V2 (6.7), every rubric, `frozen-scores.json`,
the execution control, every Publisher switch, the runner policy, every Cloud Scheduler job and the Publisher order are unchanged.
