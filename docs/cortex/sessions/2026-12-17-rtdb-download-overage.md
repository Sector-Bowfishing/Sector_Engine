# Session record: RTDB download overage of 2026-12-17 (read-only investigation)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. The repo pins a785035; the briefing flags that the two differ, and this session only notes it.

- **Request:** Michael, in chat on 2026-12-17. Find why RTDB downloads were 544.2 MB on 2026-12-17 against a 360 MB/day no-cost quota (184.2 MB over), with a December cost so far of $9.19. Read-only: no deploys, switches, rules, scheduler changes or deletes.
- **Machine:** Mac mini (`Mac-Mini.local`, Mac16,10). Not the MacBook Pro.
- **Repository:** Sector_Engine. Record branch `cortex/rtdb-download-overage-2026-12-17` from `origin/main` `f913dfaf`, in its own registered worktree. Another session had switched the main checkout to `cortex/wind-pulse-shadow-job-2026-12-18`, so that checkout was left alone.
- **Classification:** audit or review. Nothing was changed except this record.

## What could and could not be read

| Source | Read? | Why |
|---|---|---|
| Cloud Monitoring `firebasedatabase.googleapis.com/network/sent_bytes_count` | **No** | `gcloud` is denied in this session. The read-only status account (`ops-status.yml`) has no Monitoring read. |
| Cloud Billing report by SKU | **No** | No billing read for any account this session can use |
| RTDB data and profiler | **No** | No approved RTDB read token on this host for `sector-9393c-default-rtdb`. The profiler needs Michael's login. |
| GitHub workflow runs, logs and #51 history | Yes | `gh`, read-only |
| Code: Sector_Engine, Sector-Pulse (local); iOS_Sector, Android_Sector, Web_Sector, Sector_Ops (shallow clones in the session scratchpad) | Yes | Read-only. Three code-search agents plus my own spot checks. |
| Firebase pricing pages | Yes | firebase.google.com/pricing and docs/database/usage/billing |

## Findings

| # | Question | Status | Evidence |
|---|---|---|---|
| F1 | Hourly shape, Dec 1–17 | NOT_VERIFIED | No Monitoring access (see above). The command is in the #51 batch. |
| F2 | Orchestrator and Engine read `sector-9393c-default-rtdb` | FAIL (they cannot) | `jobs/brain_platform/sector_brain_platform/rtdb.py:16-17,33-34` only accepts `sector-brain` and refuses the app databases. `Sources/SectorEngine/Brain/BrainPlatform.swift:23`. `BrainOutputReaderConfig.swift:107`. Sector-Pulse runs Engine code and has no other RTDB client. |
| F3 | Orchestrator deploy 53e5b225 widened RTDB reads | FAIL | Diff `e8af4f5f..53e5b225` adds no new read path. Memory went 512 Mi → 1 Gi, plus timing, the watchdog and the ledger size. |
| F4 | Engine deploy `00109-dar` (b66fcca3) widened reads | FAIL | Diff `579c8cb5..b66fcca3` adds an `rtdb-claim` reader option. It is off unless env vars are set, and it reads `sector-brain` `customer/` only. |
| F5 | Scheduler resume | Observed | Paused 2026-12-03 15:41Z (ops-control 47141491323). Resumed by Michael on 2026-12-08 at about 16:57Z (#51). Paused 2026-12-16 21:49Z for the Orchestrator deploy (ops-control 49913299999) and resumed before the 22:50Z cycle. Cycles run at `50 * * * *` and take 6–7 min (ops-status 50226332937). |
| F6 | Web, iOS or Android release in December | Not found | Web_Sector: only the font change `e981533` (merged 2026-12-17 02:42Z); no hosting deploy run in December. iOS: last version bump 4.2.0 (b30) on 2026-11-11; Dec commits are CLAUDE.md only. Android: no commits since 2026-11-11. Sector_Ops hosting was deployed 2026-12-17 07:24Z and 08:37Z, but Ops reads `sector-brain` only (`Sector_Ops/src/config/env.ts:50`). |
| F7 | Orchestrator cycle reads of `sector-brain` | Observed (sizes inferred) | `orchestrate.py`, `control_plane.py:21-27`: whole `/brains` 3–5× and whole `/jobs` 2–3× per cycle. `score_brains.py` (run at `orchestrate.py:990` on any state change): whole `/lakeFleet`, `/control`, `/species`, `/brains`, `/jobs`, `/scores`, `/activity`, `/validation`, `/sources`, plus 2 GETs per profiled lake (`MAX_LAKE_PROFILES = 1000`, 8 threads; since 5fd727ef, 2026-10-13). About 2.5–3 MB payload per cycle, from the 2026-10-14 sizes in `docs/architecture/data/CURRENT_DATA_INVENTORY.md`. Each GET opens a new HTTPS connection; Firebase counts about 3.5 KB of TLS handshake per connection. |
| F8 | Price | Observed | $1/GB over 360 MB/day. The no-cost quota is project-level (firebase.google.com/pricing). Downloads include protocol and TLS overhead (docs/database/usage/billing). Dec 17 overage ≈ 0.184 GB × $1 ≈ **$0.18**. |
| F9 | Cost split of $9.19 | NOT_VERIFIED | No billing access. The SKU report steps are in the #51 batch. |

Per-client read maps (paths, listener types, file:line) are in the #51 post of 2026-12-18 and came from code only. They are evidence of what *can* read, not of what *did* read on 2026-12-17.

## Decisions and approvals needed (batched on #51)
- Michael runs, with his own login in Cloud Shell: (A) the hourly Monitoring query split by database instance, (B) a 10-minute `database:profile` on `sector-9393c-default-rtdb`, (C) the Billing report grouped by SKU. All are read-only.
- Fixes are proposed only. Any rules change (for example an `.indexOn`) needs Michael's approval and an emulator test first (SEC-08).

## Standing checks
- `worktree-check`: run at start (6 worktrees, all KEEP_*). This session added one registered worktree and removed it at closeout after the branch was pushed.
- `data-check`, `rules-check`, `bundle-scan`, `research-check`: not applicable. No data path, rule, build or research data was changed or created.
- SEC checks: no trigger. Nothing was added or changed.

## Cortex gaps
- CG-3.2-RTDB-1 (proposed): the Cortex data-contract registry (`projects/sector/shared/data/firebase-data-contracts.json`) covers `sector-brain` families only. The customer database `sector-9393c-default-rtdb`, its readers (iOS, Android, Web, Cloud Functions in `iOS_Sector/functions` and `Web_Sector/functions`) and its cost budget are not registered. That leaves a cost question like this one without a Cortex starting map.

## Closeout (DEV-08)
- **Preserved results:** this record, plus the #51 post.
- **Manifests updated:** none.
- **Candidate knowledge:** none.
- **Backups verified:** none needed.
- **Deleted:** nothing. Deleting the DISPOSABLE shallow clones in the session scratchpad was refused by this session's permissions; they stay in the scratchpad, which is cleared automatically, and hold only public-to-the-org code.
- **Worktrees:** `rtdb-download-overage-2026-12-17`, removed after push (`git worktree remove`, no `--force`).
- **Blockers:** no Monitoring, Billing or RTDB-profiler access. These are batched for Michael.
