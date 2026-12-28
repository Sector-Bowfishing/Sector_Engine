# Weather and Moon Brains retired (2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Decision.** Michael, in chat, 2026-12-28 UTC: yes to dropping Weather and Moon. Basis: Sector_Ops #51 comment 8127137454 and
`2026-12-27-weather-moon-generation-decision.md`. Neither Brain ever ran in production.

## What changed

- `control_manifest.json`: both carry a `retirement` block (status RETIRED). They stay PARKED with no execution target.
- `orchestrate.planned_executors` refuses a Brain that has a `retirement` block, even if its target is switched on.
- Water Temperature no longer lists Weather as an optional input, and its early-start rule on a Weather change signal is gone. This restores its
  setup from before #274. The rule never fired, because Weather never ran.
- `tools/ops/brain_readiness.py` leaves retired Brains out of its table.
- Cutover order, plans, READMEs, `brain.json` notes and engineering-status inputs say RETIRED. Decision W-1 (activate Weather) is withdrawn;
  R-1 (delete the archive) is open.

**Lifecycle stays CALIBRATION.** The certification kit requires `brain.json`, the manifest and the artifact lineage to carry one lifecycle, and the
Weather and Moon publication contracts do not allow RETIRED. Changing those contracts was out of scope, so the `retirement` block carries the status.

**Moon still lists Weather** as an optional input. Both are archived together, and nothing live reads either.

## Water Temperature is unchanged

Old and new manifests were run through the Orchestrator's planner over 640 cases (Water Temp age, other Brains' age, which Brain changed, first
observation or not, paused or not), with Weather absent as it is in production. Run decisions, reasons, manual and admin decisions and start waves
were identical for every live Brain. The only difference: the old manifest also logged a skipped `DEPENDENCY_CHANGED` row for Water Temp.
That row was also stored in `latestDecisions`, where nothing would have replaced it: if the last one before the deploy was WAITING or
MANUAL_APPROVAL, Ops would have shown Water Temp as blocked for good (found in review). `control_state.current_verdicts` now drops a stored
`DEPENDENCY_CHANGED` verdict once a Brain declares no dependencies. Its recorded input fingerprint changes once. Only dependency and input triggers compare that fingerprint, and Water Temp uses neither.

## Undo

Revert the commit. Removing only the `retirement` block un-retires the Brain (the original activation steps then still apply), but
does not bring back Water Temp's Weather input or its early start; only the revert does.

## Not done

Nothing was deleted. Before any deletion:

- `tools/research/lake_gauge_census.py` and `tools/research/fish_presence.py` (added to main 2026-12-28) read `brains/moon/runtime/knowledge/lakes-directory.json`: move that file first.
- `.github/workflows/foundation-verification.yml` names `brains/moon/runtime/knowledge` and `brains/weather/runtime/knowledge`: remove both there.
- Also naming one or both packages (found in review; there may be more): `tools/architecture/tests/test_knowledge_memory_standing.py`, `tools/architecture/tests/test_foundation.py`, the planned-executor entries in `jobs/brain-orchestrator/orchestrate.py`, and `providers/PROVIDERS.json` (Weather).
- `tools/research/weather_retro_validation.py` imports the Weather runtime, and its tests use Weather's recorded fixtures.
- Registry, key, publication-contract, shadow-list and stable-id entries name both ids. Stable ids are never reused.
- The Engine's own weather and moon code and the app's moon tile are separate and stay.

The Cortex proposals to register these two Brains (CG-W-1, CG-3.1-19) are withdrawn in `CORTEX_GAPS.md`.
