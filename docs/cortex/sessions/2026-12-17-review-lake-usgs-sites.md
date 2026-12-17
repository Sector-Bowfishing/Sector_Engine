# Independent review of the USGS lake-level site inventory (#327), 2026-12-17

Standards: Cortex tooling is not available in this cloud session; the repository's CLAUDE.md was followed.
Reviewed: `9cd5245f`, CSV sha256 `8779689e…`. A separate agent reviewed it for the approved-work runner; the runner re-checked the
named rows marked (checked). **Verdict: CHANGES NEEDED.** The table needs regenerating from the raw catalogs, which are in the Mac mini
research folder, so nothing in the tool or the table was changed here. Line numbers are in `tools/research/usgs_lake_sites.py`.

## HIGH

1. **"X LAKE AT OUTLET" gauges are classed NOT_ON_LAKE.** `outlet` is in `TAIL_WORDS` (line 77) and is matched on the full station name
   (line 403). Affected (checked): Mullett Lake MI 04129950, Priest Lake ID 12393000, Lake Bomoseen VT 04279490. Priest and Bomoseen
   also get a NONE_FOUND row. Mullett's gauge is the app's bound primary; Priest's is bound as history.
   - Houghton Lake MI is NONE_FOUND although the app's bound primary is USGS 442400084472801:62615 (checked). Cause unknown without the catalog.
   - The session record's control check covers 6 bound sites. The `app_bindings` column names 101 (lake, site) bindings: 96 ON_LAKE,
     2 REVIEW, 2 NOT_ON_LAKE, 1 absent.
   - Fix the rule, then add a check that lists every bound USGS site that is not ON_LAKE.
2. **`independent` is put on the wrong sites.** `independence()` (line 481) tests whether the lake's bound CWMS series is labelled a USGS
   copy, then applies the answer to other sites on the lake. At Lanier, 02334401 (Chattahoochee River, Buford Dam) is `independent` and
   02334400 (Lake Sidney Lanier) is `unclear` (checked). At West Point, 1970s sample sites are `independent`. Kerr 02079490 is
   `independent` under NC and `unclear` under VA. Decide it per site, and treat a version label as an inference, not evidence.

## MEDIUM

3. **ON_LAKE false positives:** a lake or dam word in the name cancels the stream and inflow checks, and stream or
   tailwater names without a listed word pass ("stilling basin", "draw", "Rio Grande"). Rough River 03318007 (stilling basin, checked),
   Big Green Lake 04073468 and 040734605 (inlets), Red Lake River 05074500, Diamond Lake 14312500, Cochiti 354316106162510, Flaming
   Gorge 09230300, Kerr VA 02079241, Rend 05595765. The inlet test passes only because its synthetic name omits "LAKE".
4. **Discontinued records are counted.** 238 of the 281 lakes, and 197 of the 234, have a gauge series ending in June 2026 or later. State both.
5. **NONE_FOUND is overstated.** 46 of the 341 are point-only lakes searched within 3 km of one point (the Great Lakes entries, Great Salt Lake).
6. **The robots matcher is weaker than #329's** (agent substring match, percent-encoding, BOM, 401/403/429 allowed, query not checked).
   No effect on this run (404). Reuse `LGC.RobotsRules` from main.

## LOW

- "ON_LAKE gauge with only `unclear` sites" is 228, not 229. "51 states + DC" is 50 + DC. The Markdown's REVIEW definition omits "names another lake".

## CI

Two jobs fail on architecture invariant 15: the CSV and the Markdown are both over 1 MB. A new exception would be an owner policy decision.
Without one: commit the CSV as `gzip -n` (about 177 KB), record the uncompressed sha256, and cut the Markdown to its header, summary and a short table.

## Effect on #324

#324 admitted this CSV as t1 by its sha256. A corrected table will have a different one. #324 reports no discovered row as a verdict
candidate, so no verdict depends on it; its t1 table marks the Mullett and Priest gauges not on lake,
has no row for Houghton or Bomoseen, and carries the Lanier label in finding 2 (#324's own census tier marks that row NOT_INDEPENDENT).

## Verified

CSV sha256, 2,652 rows, all 648 lakes present, Markdown equals CSV on shared columns, the other headline counts, the host and path allow-list,
34 tests pass. Not verified: raw catalogs, request log, outlines and the rebuild hash (not in the repository).
