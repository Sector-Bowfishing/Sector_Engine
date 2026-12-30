# Wind: a silent weather-station server can no longer use up the run

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine (this branch pins 3.2.1 @ 74c334e; the session's briefing ran on 12f9635)

Branch `cortex/wind-metar-wait-2026-12-29` from `3c555853`. Written by the Mac mini helper (Claude), under [Michael's 12:26 CT request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8195598974) (item 1: fix anything that stops Wind's runs running clean).

## Finding
Wind's live runs at 01:59Z and 02:55Z on 2026-12-30 took 556 s and 507 s, against 217 s and 100 s the day before.

| Run | Cause | Evidence |
|---|---|---|
| 01:59Z | Caught up five forecast cycles missed while the schedule was paused. Expected | run report: NBM 20Z to 00Z |
| 02:55Z | About 285 s waiting for the station server (IEM), which never answered. The run finished without that request's readings | run report `errors`; ledger: last row 02:58:11Z, ingest ended about 03:02:55Z |

- **How often:** in the 7-day test job (2026-12-21 to 12-30, 212 run reports), 56 of 239 station requests met at least one dead connection. 46 of them got an answer on a later try, after 76 to 235 s. The other 10 got nothing: they were in 9 hourly runs in a row, 12-21 16:05Z to 12-22 00:05Z, at a cost of about 5 minutes each. The remaining 183 took 0 to 8 s, except one of 35 s. Times are gaps between ledger rows, so they are upper limits.
- **Risk:** the request allowed 4 tries of 300 s. An hourly run asks for up to two days, so up to about 40 minutes if a server connects and then stays silent. (Every failure recorded so far was a dead connection, which macOS ends at about 75 s: about 5 minutes per day asked for.) Pulse stops `wind-central` at 1,500 s, and the whole run would be lost. **This has not happened.**
- **Not a fault:** the high CPU figures on those runs (366 s, 318 s). Pulse's figure counts every job that ends during the run (`system/sandbox.py`, `RUSAGE_CHILDREN`), so it included Lake's.

## Change
`ingest_metar_day` now allows 30 s per try and 6 tries (`METAR_TIMEOUT_S`, `METAR_TRIES`). A server that never answers costs about 3.5 minutes per day asked for. The request, the parsing and the stored readings are unchanged.

**Limits:** the 30 s applies to each network wait, not to the whole reply, so a server that trickles data could still take longer. The forecast and analysis downloads keep 4 tries of 120 s. The cause of the dead connections is not known.

## Checks
| Check | Result |
|---|---|
| New tests (5) | Pass; all fail without the change |
| Wind suite / package gates / Wind research tests | 316 / 7 / 381 passed |
| Certification collector, Kit self-tests, status `--check` | No failing Brain; 32 passed; OK |
| `ops-check` / `data-check` | 0 findings / exit 4 on path-registry findings; this change adds no data path |

## Effect and undo
Pulse runs a saved copy of Engine `main` and refreshes it about every 6 hours, from this Mac's own copy of the repository, which something else must fetch first (`engineAutoFetch` is false). So the change reaches Wind some hours after the merge, with no deploy or restart. It also applies to `wind-shadow` and the paused `wind-hourly`. Wind's output is hidden from users. No score, rubric, validation status, switch or schedule changes. Undo: revert the PR; the same delay applies.

## Closeout
No dataset was created or deleted. The worktree `wind-cutover-2026-12-28` was reused (its earlier branch is merged) and kept.
