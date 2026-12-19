# Wind: does the "sheltered bank" answer survive normal forecast error? Pre-declared plan

Written 2026-12-19 before any result below was computed. Only the lake outlines' size and vertex spacing had been inspected.
Research only. Changes no score, rubric, bar, switch, knowledge release or output. Not a run-ledger protocol (RS-45): no sealed or
downloaded data is used, and the sha256 is recorded in a local commit, not on a public trail.

**What this can and cannot show.** "Truth" here is the Wind Brain's own frozen wave model run with the true wind. The test measures
how often forecast error flips the bank answer. It does NOT show that the wave model is right on the water.

## Inputs
- Outlines: `jobs/lake-surface/polygons.geojson.gz` (599 catalog lakes; islands are land).
- Physics and classes: `brains/wind/runtime/sector_wind/bowfishing.py`, imported unchanged (`cem`, `chop_class`; 6 h steady wind).
- Forecast error: already-published numbers only. Night direction within 22.5 deg 0.878 and within 45 deg 0.979 (Sector_Engine#336,
  n 1,379); night speed MAE 0.84 m/s, bias -0.04 (`wind-measurements-evidence.json`). H2 is not read.

## Method
- Banks: points every 170 m along every ring (the frozen table's median spacing), at most 400 per lake by even thinning; 30 m
  standoff into the water; a bank with no water at the standoff is UNKNOWN and never counted as sheltered.
- Fetch: 120 bearings, exact first-land intersection, 30 km cap, mean of 9 rays (+/-12 deg), as in the frozen method.
- Winds: 10, 12, 15 mph from 16 directions, equal weight. Every lake has equal weight in pooled numbers.
- Lakes: area >= 0.5 km2 and >= 20 resolvable banks. Split by sha256("WSR-2026-12-19|" + lakeId): even last byte = development,
  odd = held-out. Held-out lakes are scored once, after the rule is chosen.
- Error model: direction error = symmetric two-normal mixture fitted to the two published quantiles; speed error = normal with
  MAE 0.84 m/s, bias -0.04, truth = forecast + error, floored at 0. Sensitivity: speed MAE 1.96 m/s (the windy-hour figure).

## Tests and pass marks
- **G0, method check.** At the 314 frozen Guntersville banks (their own standoff points), 8 directions, 10 and 15 mph: exposure class
  equal to the frozen table's >= 0.80 and within one class >= 0.95. If G0 fails, A to C are reported as INVALID.
- **A, PB-WIND-1 W3 as drafted 2026-12-17.** Share of banks that keep their exposure class under BOTH +22.5 and -22.5 deg (nearest
  3 deg bin). Pass >= 0.80. Strict reading; no other reading is substituted if it fails.
- **B, the sheltered call itself (current rule: class PROTECTED or LOW).** Of banks called sheltered: right = truly PROTECTED/LOW;
  badly wrong = truly HIGH/EXTREME. Proposed show bar: right >= 0.95 AND badly wrong <= 0.005 pooled, AND right >= 0.90 on at least 90%
  of lakes.
- **C, cheapest improvement: a guard band.** Call a bank sheltered only if it stays PROTECTED/LOW for every direction within G deg and at
  speed + S mph. Grid G in {0, 12, 21, 30, 45}, S in {0, 2, 4}. On development lakes choose the rule that keeps the most sheltered banks
  among those meeting B's bar. Score that one rule and the current rule once on held-out lakes. If none meets the bar on development
  lakes, report that and score only the current rule.
- Also reported, no pass mark: share of lakes with at least one sheltered bank left under each rule; results by speed.
