# Session record: WT-SAT-1 0 °C floor (draft), 2026-12-17

Standards: Rehtac Cortex not available in this cloud session (`CORTEX_HOME` unset); the repo CLAUDE.md was followed.

**Why.** The approved-work runner's plain-language review (Sector_Ops #51 comment 7816408475) found that the satellite-adjusted
value S has no lower limit, so an ice-surface reading can pull it far below freezing. Michael has until 2026-12-21 to answer.
The draft was held for his answer. **He approved it on 2026-12-18 as an explicit named exception** (#51 comment 7829886722).

**It needs an exception to the draft's own rule.** The Training section says nothing in it may change after any training value has
been read. The tools had already read and stored the training inputs by 2026-12-17; the #51 records show counts only, and no
offset, `tau` or error had been computed. The independent review found this, and Michael's approval accepts the exception by name.
His condition: the final WT-SAT-1 result must state that the 0 °C floor was added after the inputs were read. His approval covers
the floor only; the other choices marked for his sign-off at freeze are still open.

**What changes.**
- `tools/research/wt_sat_1_fit.py`: `s_value` returns at least 0 °C (`S_FLOOR_C`), and the fit record lists the floor under `rules`. An OK
  satellite reading that is not a finite number is now refused before the fit is claimed, because the floor would hide it.
- `docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md`: the same rule for the fit and the scoring, as the one approved exception.

**What does not change.** The skin-to-water offset, which pairs count, the minimums, the lake list, the dates and the pass bars.
The truth and forcing already fetched stay valid: the fit checks their list sha256 and schema, not the tool's hash.

**Not done.** No fit was run, and no satellite, sensor or model value was read. There is no scoring tool yet; whoever writes it must
use the same floor.

**After the merge.** The fit tool's sha256 changes, so post the new one on #51 before the 2026-12-22 fit (the last posted one is
`0d6d1ebe…aae99`, comment 7788769958).
