# Sector Intelligence waits for a granted Water Temp run

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine (this branch pins 3.2.1 @ 74c334e; the session's briefing ran on 12f9635)

Branch `cortex/si-wait-water-temp-2026-12-30` from `46be585b`. Written by the Mac mini helper (Claude), under [Michael's 2026-12-29 12:26 CT request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8195598974) (readiness boxes only). It follows the open problem in [the 12-28 Sector Intelligence check](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8166032671).

**Not live.** It changes when Sector Intelligence starts, so merging it is Michael's decision, and it takes effect only with an Orchestrator deploy.

## Finding
Sector Intelligence usually reads a Water Temp result that is past its 6-hour limit, although a newer one exists or is about to. Source: the 101 Sector Intelligence artifacts Pulse has saved (2026-11-17 to 2026-12-30T02:06Z), each compared with Pulse's Water Temp run times.

| Sector Intelligence started | Runs | Read a fresh Water Temp |
|---|---|---|
| In the same cycle as Water Temp | 2 | 0 |
| One cycle after | 59 | 0 |
| Two cycles after | 20 | 18 |
| Three to five cycles after | 17 | 17 |
| Later | 3 | 0 |

The last eight runs all read a stale one.

**Cause:** Sector Intelligence is started before Water Temp's new result is published. It then may not be granted again for 6 h (`regrant_cooldown_minutes`), so it misses the new result.

**Why it was so regular:** the limit on starts per cycle, which was 2.
- Sector Intelligence is ordered last. When Lake and Water Temp were both due they used both starts, and it slipped to the next cycle.
- Pulse's run folders fit that. In 42 cycles Lake and Water Temp ran together six cycles after Sector Intelligence's last run, which is when it could be due again. In 40 of them Sector Intelligence ran one cycle later.
- What starts it is any change in its inputs, including each new Lake result, not only Water Temp turning stale. (The first version of this record blamed that alone; the independent review corrected it.)

**The limit has been 4 since 2026-12-29** ([8177025633](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8177025633)), so the near-total regularity describes the old setting. The problem has not gone away. All three runs since then read a stale result: one started one cycle after Water Temp and two in the same cycle.

The Orchestrator was designed to avoid this: a consumer waits when its upstream was started in this cycle. That rule only knows Cloud Run jobs (`started_async`), and Water Temp has run on Pulse since November.

## Change
- A dependency edge may set `waitAfterGrantMinutes`. While the upstream has a runner grant that recent, the consumer is not granted, and is evaluated again next cycle.
- Only `sector-intelligence -> water-temp` sets it: 90 minutes, which covers the granting cycle and the next in a normal hourly schedule.
- Lake is not included. It is granted every hour, so waiting for it would hold Sector Intelligence for ever.
- A run a person asks for (`--run-now`) never waits. The first version got this wrong; a test caught it.
- The run limits, the 6 h cooldown and every other Brain are unchanged.

**Cost:** Sector Intelligence notes that Water Temp has gone stale up to two hours later than now. If Water Temp's run fails, Sector Intelligence still starts after the wait and reports Water Temp as stale.

**Expected effect, from a simulation only.** The reviewer ran the real Orchestrator cycle over 120 simulated hours with changing inputs and no skipped cycles, at the current limit of 4 and with Wind on:

| | Sector Intelligence runs after the first | In the same cycle as Water Temp, or the next (too early) | Two cycles after | Three to six cycles after |
|---|---|---|---|---|
| Without the wait | 18 | 8 | 1 | 9 |
| With it | 17 | 0 | 17 | 0 |

**Limits:**
- The live effect is not measured.
- The wait goes by time, not by publication. A skipped cycle or a late publication still gives an old result; 2 of the 20 two-cycle runs above were like that. Checking for the publication itself would be sturdier.
- With `SI_JOB_PLAN` or in local mode (neither appears to be in use), a held start may not be tried again next cycle. The re-grant cooldown already has the same weakness.
- It reads every past Water Temp grant record in each cycle where Sector Intelligence is due (over 100 small reads, growing slowly).
- It does not make Lake, Clarity or Wind fresh for Sector Intelligence.

## Checks
| Check | Result |
|---|---|
| New tests (17) | Pass; the full-cycle test fails when the wait is switched off |
| Orchestrator and platform suites | 1,720 passed |
| Independent agent review | No blocking defect in the code. It corrected the cause, asked for a printed warning when grants cannot be read, and listed the limits above |
| `ops-check` | 0 findings |
| `mission-audit` / `data-check` | 4 / 590 findings, the same counts as without this change |

SEC checks: not triggered (no data path, writer, rule or consumer change).

## Undo
Remove `waitAfterGrantMinutes` from the edge or revert the PR, then deploy the Orchestrator.

## Closeout
No dataset was created or deleted. The worktree `wind-cutover-2026-12-28` was reused (its earlier branch is merged) and kept. Pulse's run folders were only read.
