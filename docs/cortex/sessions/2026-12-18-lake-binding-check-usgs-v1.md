# Lake binding check: USGS Water Data API behind a flag, and review-pack links that outlive WaterServices (2026-12-18, approved-work runner)

Scope: call P3 and the review-pack link of the USGS WaterServices → Water Data API migration plan (2026-11-22). Offline owner and reviewer tools only, under the
standing owner approvals. **The default is unchanged (legacy); nothing runs on a schedule, nothing was deployed, and no binding, score or status changed.**

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

- `tools/ops/lake_binding_dryrun_check.py`: new `--usgs-api legacy|v1`, default `legacy`. It only affects check (b), the second-provider comparison. `v1` reuses the
  reader from `jobs/hydrology-hourly/usgs_flow.py` (one sensor, never merged; another gauge or a unit other than feet is refused), so there is one Python reader.
- `usgs_flow.read_v1` / `v1_url` take the parameter, unit and window. Their defaults are the hourly job's, so that job's requests are the same.
- `jobs/lake-brain/review/build_review_pack.py`: the "USGS data query" link pointed at WaterServices, which ends on 2027-02-22. It is now the gauge's own graph page.
  The station link uses the current `USGS-<site>` form. Packs already generated are not rewritten.

On the answers both services gave at the same moment on 2026-10-07, 12 single-sensor gauges (3 of them lake elevations) give the check the same level within 0.05 ft.

## Limits

- Nothing was sent to the live USGS API (not reachable from here).
- With `legacy` after 2027-02-22, check (b) reads `n/a` for a USGS second provider instead of failing, as it already does for any provider that can't be reached.
- `api.waterdata.usgs.gov/robots.txt` disallows `/ogcapi/*/collections/*/items*` (CG-3.1-30). Using `v1` needs the owner's answer first; the flag's help says so.

## Not moved, on purpose

- **`tools/research/discovery.py` (P4 to P6).** The owner's rule is that research follows robots.txt (Sector_Ops #51, 7829886722), and the new service's robots.txt
  disallows the only path these calls could use. Code for it would be code the rule forbids running. The same limit applies to the gauge census, `usgs_lake_sites.py`
  and the operator-truth runners. Unless the rule or the source changes, USGS research reads end with WaterServices on 2027-02-22.
- **`scripts/hydrology/finalize_graph.py` (P2).** A one-off build of the Guntersville graph, already built and committed. It is only needed again if that graph is rebuilt.
