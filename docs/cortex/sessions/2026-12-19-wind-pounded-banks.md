# Wind: pounded banks and bowfishing effect — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ a9cc506 (clean), pack sector/engine
Branch: research/wind-shelter-robustness-2026-12-19 (pushed 2026-12-19 after Michael's yes in chat; not merged) · Host: cloud session · Date: 2026-12-19
```
- **Request (Michael, chat):** "How windy is it? What banks are getting pounded? I need the wind strong enough to know how this affects bowfishing." He also answered "yes" to the four questions in the first report.
- **Registered before scoring:** PLAN.md (bae0df1), ADDENDUM.md (13f985c). Method change after results: the addendum (RS-30).
- **Results:** POUNDED (3 in) FAIL at every guard; calm-enough misses one limit (badly wrong 0.0066 against 0.005, windy-hour error, small-lake formula); hardest-hit 0.9305 right, badly wrong 0.0100 against 0.005, FAIL on that limit.
- **Verification:** the small-lake formula reproduces a published worked example (0.56 m, 2.11 s) and is asserted at every run; geometry and frozen physics checks as in the sheltered study. The hardest-hit result has no independent recomputation.
- **Not changed:** runtime, physics, score, rubric, GAPS, switches, releases. The approved items 1 and 4 are not implemented here.
- **Files:** `tools/research/wind_pounded_banks.py`, `tools/research/wind_hardest_hit.py`, `docs/brains/wind/pounded-banks-2026-12-19/` (`lakes.csv` gives pounded and calm-enough shares for 584 lakes by wind speed and direction).
- **Decision (Michael, chat, 2026-12-19 14:10 CT, "yes"):** use the small-lake formula for "out of the wind", still hidden. Not implemented here: it needs a Wind rules release, together with the approved 21 deg margin.
