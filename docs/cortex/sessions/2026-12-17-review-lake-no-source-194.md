# Independent review of the 194 no-source lakes report (#325), 2026-12-17

Standards: Cortex tooling is not available in this cloud session; the repository's CLAUDE.md was followed.
Reviewed: `79f49f6b`. A separate agent reviewed it for the approved-work runner and re-ran `scoring.score_lake` on facts rebuilt from
the committed bindings. The runner checked the items marked (checked). **Verdict: CHANGES NEEDED.** The change itself is safe: docs only,
and no data, list, score or rubric change. The score tables need a re-run of `score_effect.py`, which is in the Mac mini research folder,
so they are not edited here; both reports carry a note that points to this file.

N194 = `LAKE_BRAIN_NO_SOURCE_194_2026-12-16.md`, B3 = `LAKE_BRAIN_BATCH3_BINDING_DRAFT_2026-12-16.md`.

**Status, later on 2026-12-17:** findings 1–3 were answered by the re-run (session record of the 194 lakes, part 4), findings 4–10 and the LOW
items in the text (part 5). Gap renumbering is left for merge. The findings below are kept as written.

## HIGH

1. **"Plan and flood pool confirmed" is not supported for Mansfield Hollow CT or Marion KS** (checked). B3 lists only Top of Normal and
   Top of Flood (Mansfield Hollow), and Top of Conservation and Top of Flood (Marion). `LAKE_BRAIN_INTEGRATION.md` ("Operator plan
   evidence") needs a guide curve, or a zone with both a top and a bottom. So neither has an operator plan as documented.
   - Marion's Top of Conservation can be its flood-pool bottom. No committed binding uses Top of Normal that way.
   - Recomputed effect of adding each lake (uncapped × 1000): Marion about +0.6, Mansfield Hollow about −1.2, not +3.9 for both.
   - "187 of 189 lower it" then becomes 188 of 189. If CWMS also publishes a bottom level for either lake, name it in B3.
2. **The score tables were not updated with the history B3 measured.** N194 puts Chicot, Lillinonah, Lake Thompson and West Grand in "no
   readable history"; B3 measures 12, 9, 5 and 15 complete years. N194 puts Dillon at 5 years or more; B3 measures 4 (checked).

   | Scenario | N194 | With B3's history and finding 1 (recomputed) |
   |---|---|---|
   | A, 23 lakes, uncapped | 6.2 | 6.3 (6.2 if Riffe has no history) |
   | B, 49 lakes, uncapped | 6.4 | 6.5 |
   | C, 189 lakes, published at 95 % `OBSERVED` | 4.9 | 5.0 (4.9 from about 7.5 % not `OBSERVED`) |

   Today's published 5.0 is unaffected.

## MEDIUM

3. The 26, 140 and 5 lakes are not listed, only counted. Commit a small per-lake CSV.
4. Riffe WA: #327 lists USGS 14234800 (62614, daily from 1973, silent since 2026-08-24), which is not mentioned. Its Corps reader is
   "existing" in N194 and "(new)" in B3; division offices are already read (Lake Washington, `NWDP`).
5. R8 is stricter here than in accepted batches 1 and 2, which passed USGS 00062 and NWPS HP series (Lake Greenwood SC, Burton GA). Say
   so: Pymatuning, Mansfield Hollow and Lillinonah are held on R8 alone.
6. Lillinonah is "live" here, but #328 has no observation for LLIC3. Most level rows show no time, although the header promises one.
7. Chicot: R9 is not independent, because #328 gives LVGA4 the same owner (USACE Vicksburg). #328 also puts LVGA4 274 m from the outline,
   a lead for a lake-side gauge.
8. Great East Lake NH: the terms are unconfirmed (review protocol §1 hold), and the row omits it.
9. Becks Pond DE reads 7.1 ft above full pool with no independent source. The protocol's hard flag applies; "7 DEOS ponds pass" needs it.
10. #328 found that the terms of Brookfield, Dominion, NIPSCO and CWLP prohibit this use. They need the operator's permission, not only
    an owner decision.

## LOW

- "140 … 12 also have a nadir series": the 12 are of the 194 and include Salton Sea, so at most 11 are among the 140.
- "At least 97 %" is about 96 % on the report's own inputs. "D never moves" is false below about 90 % `OBSERVED`.
- "Every lake without an operator plan lowers the average": should say "without an operator plan or flood pool".
- Burt Lake MI: USGS 04129950 is already Mullett Lake's bound primary, so R5 applies.
- Pymatuning is new to the binding research, not to the repository (`docs/data/full_pool.csv`).
- Marion's wrong outline (0.564 km²) also appears in the Vegetation knowledge file. Add it to the fix.
- Gaps CG-3.1-29 and -30 are also used by #327 and #328; renumber at merge.

## Verified

The counts add up and agree (194 = 23 + 26 + 140 + 5; 23 = 0 + 22 + 1). The baseline reproduces (294 lakes, uncapped 6.3, published 5.0),
and so do scenarios A to D on the report's own inputs. The R1–R9 wording, the missing readers, the 23 lakes' states and the full-pool
differences match the repository.

## Not verified

Anything held only on the Mac mini or at a provider: the per-lake membership of the 26 and 140, raw readings, history counts, distances,
the CWMS level lists (finding 1 rests on what B3 reports), terms pages, and the satellite searches.
