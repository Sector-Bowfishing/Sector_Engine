# Sector Intelligence waits for a granted Water Temp run

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine (this branch pins 3.2.1 @ 74c334e; the session's briefing ran on 12f9635)

Branch `cortex/si-wait-water-temp-2026-12-30` from `46be585b`. Written by the Mac mini helper (Claude), under [Michael's 2026-12-29 12:26 CT request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8195598974) (readiness boxes only). It follows the open problem in [the 12-28 Sector Intelligence check](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8166032671).

**Not live.** It changes when Sector Intelligence starts, so merging it is Michael's decision, and it takes effect only with an Orchestrator deploy.

## Finding
Sector Intelligence usually reads a Water Temp result that is past its 6-hour limit, although a newer one exists or is about to. Source: the 101 Sector Intelligence artifacts Pulse has saved (first self-started runs in November, to 2026-12-30T02:06Z), each compared with Pulse's Water Temp run times.

| Sector Intelligence started | Runs | Read a fresh Water Temp |
|---|---|---|
| In the same cycle as Water Temp | 2 | 0 |
| One cycle after | 59 | 0 |
| Two cycles after | 20 | 18 |
| Three to five cycles after | 17 | 17 |
| Later | 3 | 0 |

The last eight runs all read a stale one.

**Cause (from the code, and consistent with every run above):**
1. Water Temp is due when its result passes 6 h, so its run is granted in the same cycle in which it turns `STALE`.
2. That `STALE` is part of Sector Intelligence's fingerprint (`sector_intelligence_brain.fingerprint`), so its own plan says PUBLISH.
3. The Orchestrator grants Sector Intelligence before Water Temp's new result is published. All 59 one-cycle runs saw Water Temp's status as `STALE`.
4. Sector Intelligence then may not be granted again for 6 h (`regrant_cooldown_minutes`), and an hourly schedule makes that 7 cycles. Water Temp is on the same 7-cycle rhythm, so the two stay locked in this order.

The Orchestrator was designed to avoid this: a consumer waits when its upstream was started in this cycle. That rule only knows Cloud Run jobs (`started_async`), and Water Temp has run on Pulse since November.

## Change
- A dependency edge may set `waitAfterGrantMinutes`. While the upstream has a runner grant that recent, the consumer is not granted, and is evaluated again next cycle.
- Only `sector-intelligence -> water-temp` sets it: 90 minutes, which covers the granting cycle and the next.
- Lake is not included. It is granted every hour, so waiting for it would hold Sector Intelligence for ever.
- A run a person asks for (`--run-now`) never waits. The first version got this wrong; a test caught it.
- The run limits, the 6 h cooldown and every other Brain are unchanged.

**Cost:** Sector Intelligence notes that Water Temp has gone stale up to two hours later than now. If Water Temp's run fails, Sector Intelligence still starts after the wait and reports Water Temp as stale.

**Not shown:** the effect live. A simple replay of the schedule did not reproduce the recorded order of runs, so no predicted figure is given. This does not make Lake, Clarity or Wind fresh for Sector Intelligence.

## Checks
| Check | Result |
|---|---|
| New tests (16) | Pass; the full-cycle test fails when the wait is switched off |
| Orchestrator and platform suites | 1,719 passed |
| `ops-check` | 0 findings |
| `mission-audit` / `data-check` | 4 / 590 findings, the same counts as without this change |

SEC checks: not triggered (no data path, writer, rule or consumer change).

## Undo
Remove `waitAfterGrantMinutes` from the edge or revert the PR, then deploy the Orchestrator.

## Closeout
No dataset was created or deleted. The worktree `wind-cutover-2026-12-28` was reused (its earlier branch is merged) and kept. Pulse's run folders were only read.
