# `GET /lakes/ready` answers 503 when the Engine cannot read the copies (2026-12-19, approved-work runner)

Scope: `LakesReadyAPI.swift`, the route in `SectorEngineServer/main.swift`, contract `contracts/phone/lakes-ready-v1.json` (1.3.0). Asked for by the iOS session (Sector_Ops #51 comment 7874261060).
**Not merged by the session:** the contract changes what a failed read answers, and public contract changes are Michael's decision. Nothing was deployed and no switch was set.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong
A failed read of `customer/lakes` (timeout, no token, refused) answered `200` with `lakes: []`. The contract defines an empty list as "no lake is ready: an answer, not an error", so the apps replace their saved list with nothing and close the open lake.

## What changed
| Case | Before | Now |
|---|---|---|
| Route switched off | 404 | 404 |
| No reader configured, or no copies published | 200, `lakes: []` | unchanged |
| Read failed or was refused | 200, `lakes: []` | **503, no body** |
| The answer is not a JSON object (damaged) | 200, `lakes: []`, kept 60 s | **503, no body**, kept 5 s |

The 200 body is unchanged, and the response `version` stays 1.

## Clients (read, not run)
Any status other than 200 and 404 already means "failed, use the saved list": iOS `ConditionsGateway.swift` (`feat/brain-tiles`), Android `ReadyLakes.kt`, web `lakeDock.ts`. None needs a change.

## Not done
- The iOS session's other request, the score breakdown using the old water temp and level. It changes what the score is built from, so it is Michael's decision.
- Whether the route is switched on in production was not checked: this session cannot reach the Engine.
- Swift was compiled and tested by CI only; no toolchain was available here.
