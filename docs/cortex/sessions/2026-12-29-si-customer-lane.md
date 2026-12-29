# 2026-12-29: Sector Intelligence copy wired into the Publisher's customer lane, switch absent

Standards: Rehtac Cortex briefing tooling not available in this cloud session (`CORTEX_HOME` unset); followed the repo's CLAUDE.md.
Approval: Michael, Sector_Ops #51 comment 8173827447 item 2 (app feed), and comment 8195598974 priority 2 (fill the hidden app-feed fields;
code, review, merge, app shows nothing new). Session: approved-work runner. Nothing deployed or switched.

## What changed
- `customer_lane.py`: `sector-intelligence -> intelligence`, switch `PUBLISHER_CUSTOMER_INTELLIGENCE`, planned by the existing
  `customer_intelligence.plan`. Absent switch = no read, no write (today's live job). `"1"` = copy when the registry and the evaluation both say
  `BETA`; any other value = withdraw a stored copy once with `UNKNOWN`. Key guard: only `customer/lakes/{k}/intelligence`.
- `deploy-job.sh` carries the new switch like the other three; `owner-redeploy.sh` clears it from its own environment like the others.
- Docs: the design note, the path-ownership matrix and `paths.py` now say wired.

## Not done, and why
- **Fish copy stays unwired.** Its source is the private presence list, which the lane can't read from a publication's write set and whose location
  isn't decided. Wiring it needs that decision.
- **No real value yet (box 3 does not move).** Sector Intelligence is at `CALIBRATION`; its state says `consumesThisEvaluation: false`; the Engine
  reader and its access aren't set up; Michael's `inputs.biology` decision is open and now applies to the Publisher switch too.

## Checks (local)
brain_platform 1298 (2 skipped), brain-publisher 64, brain-orchestrator 403, brain-scores 43, tools/ops 174 (1 skipped), tools/deploy 164,
tools/runner 10, tools/cutover 35, tools/architecture 197. verification: 1 failure that also fails on main here.
Certification re-collected: every Brain's outcome unchanged except Wind, which can't import `eccodes` here, so its committed block was kept
(as in commit 097bd521); CI re-runs all suites.
