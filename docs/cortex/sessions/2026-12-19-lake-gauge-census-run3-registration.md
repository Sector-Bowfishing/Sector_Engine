# Session record: lake gauge census run 3, USGS only, registration (nothing run)

Standards: the Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin 12f9635) was followed and the pack files were not read. Date: 2026-12-19. Branch: `cortex/census-run-3-usgs-only-2026-12-19`. Approved-work runner.

Approval: Owner approval 2026-12-19 (Sector_Ops #51 comment 7858644796, item 3: "Census: USGS only, CWMS recorded as not allowed."). Registering research rules is standing item 10.

## Done
- `LGC-2026-12-19.1.rules.json` (sha256 `b5b495b0f81355f53173efc9246f5d6f3db1e1b00fbbf8defe748efae3bc2c54`): run 2's rules with CWMS disabled by rule. A test lists every key that differs; the verdict rules are still run 1's word for word.
- `lake_gauge_census_by_state.py` now runs run 3. Run 2's id is refused.
- `MINI_REQUEST_RUN3.md`: the steps for the Mac mini session.

## Found on the way, and fixed before registration
- **One small state could have blocked the rest of the census.** With CWMS off, a state whose few USGS requests all fail looks like a full outage, which ends the pass and is not counted. The next pass started with that same state again, so the states after it would never have run. States with such attempts now go last. The new test fails with the old order.
- **A USGS maintenance page would have counted as "no gauge"** (found by the independent review, round 1 at 2effe019: NOT CLEAN, 1 MEDIUM, 3 LOW). An HTTP 200 that is not the site table was read as an empty result and cached. It is now a failure that is retried. The LOW wording points are applied too.

## Choices made
- **The v3b scripts stay on run 2's rules**, named in `freeze_v3b.py`, instead of following the current registration. They need the CWMS catalog, and run 2 has no finished census, so they still refuse.
- `notBefore` is 2026-12-19T06:00Z, to leave time for review, merge and the anchor.
- Run 1's independence and selection texts still mention CWMS. They were kept word for word; `recordedDisabledProviders.cwms` says what applies.

## Not verified here
- Nothing was requested from USGS. The tests use synthetic services. Run 2's controls did find both USGS control gauges on 2026-12-18.
- Three tests in `tools/research/tests` fail in this sandbox only because it runs as root (read-only file checks). CI decides.
