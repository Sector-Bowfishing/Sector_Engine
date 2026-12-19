# The Engine deploy can set three named switches (2026-12-19, approved-work runner)

Scope: `deploy-engine.yml`, `deploy.sh` (IMAGE mode), `tools/deploy/engine_switches.py`. Done under the standing approvals (items 1 to 3 and 6). Nothing was deployed and no switch was set.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was missing
Two decisions in front of Michael each turn on an environment variable of the `sector-engine` service: the USGS comparison (both `ENGINE_USGS_*_API` switches to `shadow`, needed by about 01-02) and
NBM wind for nights 2 to 7 (`SECTOR_WIND_FORECAST_MODEL`, WS-3). The deploy workflow keeps the service's variables and had no way to change one, so either approval would still have needed his Google login.

## What changed
| Change | Why |
|---|---|
| Inputs `switches` and `switches_approval`, empty by default | An approved switch can be set by the normal deploy, with its smoke test, live check and automatic rollback |
| Three names, two values each. USGS `v1` is not among them | `v1` moves customers to the new service and comes after the comparison |
| The workflow compares the service's switches with the serving revision's before deploying any commit, and `deploy.sh` checks the candidate again | A rollback moves traffic, not the service's settings. Without this, a switch from a rolled-back deploy would go live with the next deploy, unasked |

## Limits
- Tested against a fake `gcloud`, not Google Cloud. The first real run also proves that `gcloud run revisions describe` and `gcloud run services describe` (JSON) have the expected shape; if not, the deploy stops before promotion.
- `./deploy.sh` without `IMAGE` (the Cloud Shell path) has no left-over check.
- The approval link is checked for its form only. The workflow cannot read Sector_Ops.
- The switches are not shown by `ops-status.yml`. The deploy log prints the candidate's.

## Open
- **WS-3 has no comment headed "Owner approval".** Michael's yes to NBM for nights 2 to 7 is noted in a Wind research report (Sector_Ops #51, comment 7873625855), which says it needs an Engine session to turn on and
  deploy. It is customer-visible, so it was not acted on.

## Review
Round 1 (87bdc538): NOT CLEAN, two medium, five low, one nit. All fixed: the left-over check lived only in the deployed commit's `deploy.sh`, so an older commit skipped it; the workflow wiring and the
`--rollback` guard had no tests; turning a switch off needed an approval link; one message was wrong when a live switch was lost; the USGS request load was not mentioned.

Round 2 (537e3897): CLEAN, three low and two nits. The wording notes and the test for a disabled step were added afterwards, without a third review.
