# 2026-12-29: Sector Intelligence and Fish in the app feed, switched off

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Approval: Michael, Sector_Ops #51 comment 8173827447, item 2. Not merged and not deployed by this session.

## What changed
`GET /conditions` can carry two new optional objects, `sectorIntelligence` and `fish`. Each has its own switch, off by default:
`SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT` and `SECTOR_CONDITIONS_FISH_OUTPUT` (on only when `1`; both can be set by `deploy-engine`). Off: no read, and the
same bytes as before. On: a key appears only when a fresh customer copy passes every check. Shapes and rules: `docs/architecture/conditions/CONDITIONS_CONSOLIDATION_SPEC_V1.md`,
"Sector Intelligence and Fish".

- **Engine:** `Sources/SectorEngine/API/ConditionsBrainFeed.swift`. Reads start with the request and get 1 s from then.
- **Sector Intelligence copy:** no customer copy existed, so one is drafted (`customer_intelligence.py`), **not wired** into the Publisher.
- **Fish:** reuses the reader and copy drafted in PR 395. Its writer stays unwired and the lake list stays private.
- **Phone contract 1.1.0:** both objects added as optional.

## Turning the switches on today adds nothing
1. The Engine has no Brain reader in this repository's defaults (`SECTOR_BRAIN_OUTPUT_READER` unset).
2. Neither copy is written: both writers are unwired.
3. Both need their Brain at `BETA`; Sector Intelligence is at `CALIBRATION` and Fish is at `PROFILED`.

## Choices made
- **Two switches, not one:** `fish` makes a lake's fish list public; `sectorIntelligence` does not.
- **Only Sector Intelligence's own statement is copied.** Its facts restate other Brains, including modeled water temperature and recorded fish, which those Brains don't release to customers.
- **An abstained evaluation is not a value,** so the key is left out.
- **Age limit 24 h** for an evaluation: the Brain re-evaluates at least that often when it runs.
- **`fish.validationStatus` is a constant** (`NOT_VALIDATED`): the copy carries no status, and Fish has no adopted validation.

## After the independent review (clean at `b5b9d776`)
- **Whole-request test:** `testAWholeRequestFollowsTheSwitchesAndItsOwnLake` runs `SectorEngineAPI.conditions(..., providers:)` at two lakes with no network. It fails when the `apply` call is
  deleted, when both switches are forced on, and when one lake is hard-coded. It needed a small injection point, `ConditionsLiveInputs`; its defaults are the same shared services as before.
- **`oldestInputAt`:** a time after `evaluatedAt`, or over 7 days before it, now drops the whole object, in the Publisher and the Engine. A wrong input time means the copy can't be trusted,
  and dropping only the field would hide that. The Brain uses no input older than 26 h.
- **Not done: cancelling the reads when a request has no live input.** `withDeadline` doesn't pass a cancel on to its work, so one line would change nothing. The reads end within 1 s anyway.

## Client check, repeated here by reading source
iOS `v4.1.0-28` (`f3f28514`) and Michael-Master (`06737f5b`), Android Michael-Master (`5fc4914e`), Web main (`e9815331`): each reads named keys and skips unknown ones. None loops over the
top-level keys. iOS and Android keep the raw body in their on-device cache and parse it again the same way. Only source was read; no app was run.

## Checks
- **Swift:** this Mac's `swift build` fails on any commit (its package tools don't match its compiler) and it has no XCTest. The library was compiled
  directly with `swiftc`, with a stub in place of the network client, and seven test files ran on a small XCTest stand-in: 107 tests, 0 failures. Removing three gates made the new tests fail. The full suite runs in CI.
- **Python (local, offline):** brain_platform 1288, brain-orchestrator 403, brain-publisher 62, brain-scores 43, tools/deploy 164, tools/runner 10, tools/cutover 35,
  Sector Intelligence 135 and Fish 614 (2 skipped) passed. tools/architecture and verification are in the PR.
- **Cortex:** `ops-check` 0 findings. `data-check` has one finding more than main (586 against 585): the new path has no registered family, like every other customer copy (CG-3.2-6).
  `research-check` is unchanged (88). `mission-audit` has 4 findings, all on Brain packages this change does not touch.

## For Michael, before this can show a value
- **Decide on `inputs.biology` before `SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT` goes on.** `NOT_PUBLISHED` tells anyone reading the feed that the lake has no fish-presence record, and
  any other value that it has one. `docs/cortex/CORTEX_GAPS.md` (CG-3.2-5) calls per-lake presence private. The choices are to accept that or to leave `biology` out of the object.
- `BETA` for each Brain, or a decision to serve Sector Intelligence at `CALIBRATION`.
- Wiring each writer into the Publisher, the reader's access, and then each switch.
- Sector Intelligence's state says `customerPath.consumesThisEvaluation: false`, fixed by its contract. That must change before its switch goes on.
