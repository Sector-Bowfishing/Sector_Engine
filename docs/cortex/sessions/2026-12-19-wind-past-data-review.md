# Wind: past-data review and sheltered-bank robustness — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ a9cc506 (clean), pack sector/engine. WARNING: pin 12f9635 differs; the diff is Cortex's own CLAUDE.md (8 lines), no standard changed.
Repository: Sector-Bowfishing/Sector_Engine · Branch: research/wind-shelter-robustness-2026-12-19 (from main 6431d38f, pushed 2026-12-19 after Michael's yes in chat; not merged) · Host: cloud session · Date: 2026-12-19
```

## 1. Scope
- **Request (Michael, chat):** research only, one Brain: how good is it from past data, where should an internal show bar sit, cheapest held-out improvement, report on Sector_Ops #51.
- **Brain chosen: Wind.** The pasted prompt named none. #51 (7862761655) lists Wind first. This was the session's choice, stated to Michael.
- **Not accessible:** NOAA and station archives (network policy), the research home (cloud session, CG-3.1-22), live settings, RTDB. The linked computer is the MacBook Pro; its folders were listed once while locating the repo, then not used.

## 2. Findings
| ID | Status | Finding | Evidence |
|---|---|---|---|
| F1 | PASS | Night speed ~24 h: 142 of 150 lakes (0.947, 95% CI 0.898-0.973) against best_match 79 of 150 | `APP_WIND_SOURCE_REVIEW_V1.md` §2 |
| F2 | FAIL | PB-WIND-1 W3 robustness 0.529 against 0.80 | `results.json` A_W3 |
| F3 | FAIL | Current sheltered call on held-out lakes 0.9497 against 0.95 | `results.json` heldOut |
| F4 | PASS (addendum, chosen after the first results) | 21 deg guard band: right 0.9825, badly wrong 0.0007; windy-hour error 0.9589 / 0.0016 | `results-addendum.json` |
| F5 | NOT_VERIFIED | Sheltered banks on real water | no data at Sector banks |
| F6 | DECISION | 11-14 launch answer (NBM as is) against W1b: tonight's band 0.701 (best_match) and 0.679 (NBM) | scoring review §3 |

## 3. Work done
Tool `tools/research/wind_shelter_robustness.py` with `wind_shelter_fetch.c`; plan, addendum, two result files and the report in `docs/brains/wind/shelter-robustness-2026-12-19/`. No runtime, score, rubric, GAPS, switch or release file changed.

## 4. Method changes (RS-30)
The plan's selection step chose "no guard". `ADDENDUM.md` changed the selection step after the main results were seen, used development lakes only, and was scored once on held-out lakes. Plan and addendum were committed before their results (eb0b1f6, 565ec1b); both commits are local, so there is no public timestamp.

## 5. Verification
- Method check G0: same exposure class 0.960, within one class 0.998, on 313 resolvable frozen Guntersville banks.
- Vectorised physics equals `sector_wind.bowfishing` on 4,000 random cases (asserted at every run).
- Independent random simulation on the frozen table: right 0.945, badly wrong 0.006; the tool on the same table: 0.945, 0.007.
- `python3 -m pytest -q tools/architecture`: 196 passed. No unit test was added for the research tool.

## 6. Decisions for Michael
The four in `REPORT.md`.

## 7. Next step
Mac mini: pre-register sheltered against exposed water on public shore and buoy station pairs (WIND-VAL-001).
