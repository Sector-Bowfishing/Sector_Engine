# Wind and Fish, strong enough for bowfishing: plan, measurements and practical bars — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. WARNING: Cortex HEAD 12f9635 differs from the pin a785035 (one commit: "Cortex 3.2.0: Engine gaps to CG-3.1-28 and owner directions since 2026-11-15"); reported, not acted on.
Repository: Sector-Bowfishing/Sector_Engine · Branch: cortex/wind-fish-practical-bars-2026-12-17 (from origin/main e33b32f7) · Host: Mac mini · Date: 2026-12-17
```

## 1. Scope
- **Request (Michael, Sector_Ops #51 owner direction 7830065303 and chat of 2026-12-17):** read-only research and drafts only.
  (1) plan for Wind running on schedule for every lake it can cover and refreshing its customer copy, with the owner-login steps;
  (2) the Wind rubric measurements that have not run, ranked by effort versus points, and run the cheapest;
  (3) a practical Wind bar as a proposal; (4) the same for Fish (why 17%/"20%" and 5.1, what turning it on takes, a bar);
  no score, rubric, switch or live setting changed; one summary on #51.
- **Mode:** research and drafts. Treated as read-only for every live system.
- **Inspected:** `brains/wind/{brain.json, runtime/sector_wind/brain/{publish,lakes}.py, deploy/deploy-job.sh, research/GAPS.json}`,
  `control_manifest.json` (wind, biological-state), `tools/ops/hybrid-stage/wind.json`, `tools/ops/{execution_control,brain_readiness}.py`,
  `docs/brains/scoring/{wind-specialist-capability-v2.json, frozen-scores.json, evidence/wind-measurements-evidence.json, biological-state-score-v1.json}`,
  `brains/wind/research/tools/sector_wind_research/{scoreboard,measurement_evidence,bowfishing_score}.py`, `monitor.milestone`,
  `docs/architecture/data/CUSTOMER_BRAIN_OUTPUT_PATH_V1.md` §8–9, #51 comments 7830065303, 7829886722, 7823195955, 7812792015,
  7759074809, 7726746931, 7726899131, 7524055627, 7527034508, 7509084096, 7750582272, 6811511777; ops-status run 50209049563 (read-only).
  Fish: a read-only subagent inspected `brains/fish/`, the Fish scoring files, Sector_Ops `opsSnapshotPanels.tsx` and the readiness snapshot.
- **Not accessible:** live RTDB (no read token on this host; ops-status does not read the execution control), the Wind cloud bucket
  (the saved listing of 2026-11-23 was used instead), the private Fish bundle.

## 2. Findings
| ID | Status | Finding | Evidence |
|---|---|---|---|
| F1 | FAIL | Wind has not run since 2026-11-06 although the Orchestrator cycles succeed | #51 7759074809 (box 2 "?"), continuity README, ops-status 50209049563 |
| F2 | NOT_VERIFIED | Wind's state in `/control/executionControlV1` | ops-status: "execution control: not read" |
| F3 | FINDING | The October cloud-cost exception for `wind-hourly` ($5/month) reached its stop condition ("reliability gate satisfied ~11-08, then re-decide") | `control_manifest.json` `brains.wind.schedule.exception` |
| F4 | FINDING | Wind has live state for 4 lakes, profiles for 70, `DISCOVERED` for the rest; it has no per-lake customer copy | `publish.py`; `CUSTOMER_BRAIN_OUTPUT_PATH_V1.md` §8–9 |
| F5 | DECISION | IO-14 defines "observed" only for Water Temperature; a wind forecast is modelled, so a Wind customer copy needs Michael's definition | `operations.md` IO-14 |
| F6 | PASS (measured, candidate) | 30-day reliability (cert. dim 8) 0.982 credit, 7.86 of 8 points (frozen 1.33) | `wind-brain/research/practical-bar-2026-12-17/wind-dim8-30d.json` |
| F7 | MEASURED | Night direction within 22.5° 0.878 (n 1,379) vs all-hours 0.758; night ≥ 10 mph call POD 0.24 / FAR 0.49 | `wind-dir-night.json`, `wind-windy-flag.json` |
| F8 | FINDING | Fish readiness is 17% on the dashboard (1 of 6 gates); no "20%" figure exists in Ops or the Engine | `brain_readiness.py:338`; #51 7759074809 |
| F9 | FINDING | Fish 5.1 is `biological-state-score-v1` (5.135); 6.0 cap while no species is validated | `biological-state-score-v1.json`; score explanation fixture 2026-10-19 |
| F10 | FINDING | The phone's species, legality and spawn content come from the customer Engine's own tables, not from Fish (a second copy of Fish domain knowledge) | `Sources/SectorEngine/Engine/Config/SpeciesDatabase.swift`, `Factors/SpawnFactor.swift` |

## 3. Work done (drafts and records only)
| Item | Files | Class |
|---|---|---|
| Wind plan: running on schedule, every lake, customer copy, owner-login list | `docs/architecture/production/WIND_ON_SCHEDULE_PLAN_2026-12-17.md` | Safe (requested draft) |
| Wind unrun measurements ranked; two run; practical bar PB-WIND-1 | `docs/brains/scoring/drafts/WIND_PRACTICAL_BAR_DRAFT_2026-12-17.md` | Safe (requested draft) |
| Fish: 17% and 5.1 explained; turning it on; practical bar PB-FISH-1; unrun measurements ranked | `docs/brains/scoring/drafts/FISH_PRACTICAL_BAR_DRAFT_2026-12-17.md` | Safe (requested draft) |
| Research outputs and manifest item, closeout | `wind-brain/research/practical-bar-2026-12-17/`, `wind-brain/manifest.json`, `wind-brain/closeouts/2026-12-17-practical-bar-measurements.md` | Safe (research home) |
| Cortex gap CG-3.2-1 | `docs/cortex/CORTEX_GAPS.md` | Record |

Not changed: any score, rubric, `frozen-scores.json`, `wind-measurements-evidence.json`, GAPS files, execution control, switches,
schedules, deploys, RTDB, buckets, IAM or rules.

## 4. Standing checks
| Check | Result |
|---|---|
| `research-check sector/engine` | 187 findings, all pre-existing (my first manifest entry raised `UNKNOWN_HASH_METHOD`; fixed to sha256-tree-v1) |
| `research-check --closeout …/2026-12-17-practical-bar-measurements.md` | 0 findings |
| `worktree-check --repo .` | no worktree created; others KEEP_ACTIVE / KEEP_UNIQUE / KEEP_DIRTY (other sessions), untouched |
| `mission-audit --brain wind --text` (plan phases B and C) | 0 findings |
| `mission-audit --brain biological-state --text` (Fish bar measurements) | 0 findings |
| `ops-check --repo .` | 0 findings |
| Security triggers | none (no producer, path, reader, rules, cache or build changed) |
| data-check, memory checks | not applicable (no runtime, data path or knowledge change) |

## 5. Verification
Documentation only; no code changed, so no test suite was affected. The measurement scripts reproduce production on known
values before reporting new ones: all-hours direction 0.7583 (n 15,516) and ≥ 15 mph night events 49 with POD 0, both equal to
`wind-measurements-evidence.json`.

## 6. Decisions required and approvals (batched for Michael)
1. Wind cloud cost: may `wind-hourly` run again, and at what monthly ceiling (A2)?
2. Wind login steps A1, A3, A4 (read control, redeploy `wind-hourly`, enable Wind), or give a session the owner identity for item 9.
3. What a Wind customer copy is under IO-14 (C1).
4. More Wind lakes (B2–B4): approve turning on forcing for the 70 profiled lakes once built.
5. Adopt PB-WIND-1 and PB-FISH-1 as practical bars next to the existing ones (scoring-contract change).
6. Admit the 30-day reliability block (3.3 → candidate 3.9) through `refresh_wind_score.py` (score change).
7. Fish: enable `biological-state` (it ran in production), and approve the next research step (a frozen spawn-record list for P2).

## 7. Blockers
- Production-integration: Wind not running (F1) until steps A1–A4; Fish not running and no Fish tile.
- Future research: Wind W5 (windy-night call) waits for the H2 one-shot test after 2027-01-01; Fish behaviour waits for Depth and Vegetation.

## 8. Navigation drift and Cortex gaps
- Drift: the briefing lists 28 items to verify; this session relied only on locations it read at `origin/main` e33b32f7 (above). No navigation refresh written.
- CG-3.2-1 recorded (IO-14 "observed" for forecast Brains).

## 9. Next step
Michael answers the batch in §6; the cheapest unblocker is A1 (read the execution control) together with A2 (the cost ceiling).
