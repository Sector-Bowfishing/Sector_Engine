# Weather, Moon and Generation: keep, fold or drop (2026-12-27)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Scope.** Decide for each of the three 0% Brains whether to keep, fold or drop it, and close the Generation source-access gap found on the way.
Nothing live changes. No database write, no agency data request.

## Recommendations (posted for Michael; none is acted on until Michael answers)

Sector_Ops #51 comment 8127137454: drop Weather, drop Moon, fold Generation into Lake.

| Brain | Evidence |
|---|---|
| Weather | The Engine, Lake, Clarity and Water Temperature each already read or have their own weather input. "No gain" is **not tested**: the pre-registered past-data test WX-RETRO-2026-11-23.5 has never run (`research-path` knows no Weather Brain). |
| Moon | One year offline, 54 lakes, 19,710 lake-nights, Moon Brain code against the Engine's own Moon code: the darkness class differs on 1.65% of nights and illumination by at most 0.029. Asked at sunset, the Engine's `moonRiseSet` returned another night's moonrise 39.1% of the time (7,167 of 18,308); nothing in the Engine reads that value (`ConditionsInput.moonrise` and `moonset` are set but never used; the served moonset comes from the night ribbon), so users do not see it. "No gain for fish activity" is not tested. |
| Generation | Cortex gives dam releases to Lake Brain (BA-05, LB-08, LB-09). A stored 2026-11-01 survey plus SWPA points to a possible source for 226 of 401 dam lakes without TVA (401 was the 2026-11-01 count; the catalog now has 427). No series was read or validated. No usable USGS gauge was found below the dam for any of the 17 TVA-bound lakes. |

## Change in this branch

- `brains/generation/runtime/knowledge/source_access.json`: `tva`, `rise` and `usgs` (the OGC API endpoint) go from ALLOWED to PERMISSION_REQUIRED, with the robots.txt evidence cited.
- New candidate `generation-knowledge-candidate-2026-12-27.1` (approval NOT_RECORDED). `dams.json` is unchanged; its coverage text still calls the
  17 TVA-bound lakes `BOUND`, which describes the binding, not permission to read.
- Lakes readable from the package: 17 before, 0 now.
- Tests: readers and the publisher are still tested on hand-built TVA-shaped fixtures through a test-only access list
  (`generation_support.reader_access`). `test_packaged_access.py` proves that the package itself never requests TVA, RISE or the USGS OGC API.
- Provider notes, plan and engineering-status inputs updated to match.

## Not done

- robots.txt files were not re-read this session (the request was declined); stored evidence is cited instead.
- SWPA stays ACCESS_CHECK_REQUIRED. The 2026-11-23 check found nothing that forbids it; recording that in a release is a separate step.
- The live Engine and Lake Brain TVA and RISE readers are untouched: the recorded decision is no live change for now (Sector_Ops #51 comment 7829886722).
