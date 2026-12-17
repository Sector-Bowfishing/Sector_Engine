# Session record: WT-SAT-1 0 °C floor (draft), 2026-12-17

Standards: Rehtac Cortex not available in this cloud session (`CORTEX_HOME` unset); the repo CLAUDE.md was followed.

**Why.** The approved-work runner's plain-language review (Sector_Ops #51 comment 7816408475) found that the satellite-adjusted
value S has no lower limit, so an ice-surface reading can pull it far below freezing. Michael has until 2026-12-21 to answer.
This draft is ready to merge if he says yes to the floor. **It must not be merged without his answer**; if he says no, close it.

**What changes.**
- `tools/research/wt_sat_1_fit.py`: `s_value` returns at least 0 °C (`S_FLOOR_C`), and the fit record lists the floor under `rules`.
- `docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md`: the same rule for the fit and the scoring, as a choice for his sign-off.

**What does not change.** The skin-to-water offset, which pairs count, the minimums, the lake list, the dates and the pass bars.
The truth and forcing already fetched stay valid: the fit checks their list sha256 and schema, not the tool's hash.

**Not done.** No fit was run, and no satellite, sensor or model value was read. There is no scoring tool yet; whoever writes it must
use the same floor.

**If merged.** The fit tool's sha256 changes, so post the new one on #51 before the 2026-12-22 fit (the last posted one is
`0d6d1ebe…aae99`, comment 7788769958).
