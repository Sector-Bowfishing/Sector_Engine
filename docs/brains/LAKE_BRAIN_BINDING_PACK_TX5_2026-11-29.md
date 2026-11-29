# Lake Brain: binding pack, 5 Texas lakes, 2026-11-29 (for owner review)

**Status: PROPOSED, for Michael's review.** Nothing here is in a knowledge release, and no generator, test or runtime reads it. No Lake release was cut.

**Asked for by:** Owner approval (Michael, 2026-11-29) item 4, Sector_Ops #51 comment 7259905597. The text: prepare the binding pack for Belton, Lewisville, Lavon, Ray Hubbard and Somerville (R1-R9 passed, 24+ years of history); do NOT cut a Lake release; hold Salton Sea and Grapevine.

**Evidence.** All numbers come from the Mac mini's R1-R9 review (Sector_Ops #51 comment 7251543981, step 4). Its research folder is `lake-brain/research/level-binding-review-24-2026-11-28/`, with closeout `2026-11-28-level-binding-review-24.md` and research-check 0. The review was run under `docs/brains/LAKE_BRAIN_BINDING_REVIEW_PROTOCOL.md`. This cloud session can't reach USGS, so nothing was re-fetched here.

**Records:** `jobs/lake-brain/data/proposed/binding-pack-tx5-2026-11-29.json`. They use the same `live`/`history` shape as `LakeSourceBindingsGenerated`, but they are review records, not generator input: the builder adds `verification`, `plan`, `dam` and `context`.

The PR also refreshes the engineering-status digest, which main needed after #264.

## The five

| Lake | USGS site | Live series | Datum | R1–R8 | R9 | 30-day median vs full pool (ft) | History |
|---|---|---|---|---|---|---|---|
| Belton Lake\|TX | 08102000 | 62614 (iv) | NGVD29 | PASS | n-a (no independent origin; 2 CWMS copies of this gauge) | 592.51 vs 594.0 (−1.49) | SUFFICIENT, 25 yrs (2001–2025) |
| Lewisville Lake\|TX | 08052800 | 62614 (iv) | NGVD29 | PASS | n-a (CWMS SWT LEWS reads 917.43 ft, +399.9 ft: unrelated, not used) | 517.80 vs 522.0 (−4.20) | SUFFICIENT, 27 yrs (1998–2025) |
| Lavon Lake\|TX | 08060500 | 62614 (iv) | NGVD29 | PASS | n-a (2 CWMS copies) | 487.43 vs 492.0 (−4.57) | SUFFICIENT, 25 yrs (2001–2025) |
| Ray Hubbard Lake\|TX | 08061550 | 62614 (iv) | NGVD29 | PASS | n-a (3 CWMS copies) | 431.50 vs 435.5 (−4.00) | SUFFICIENT, 25 yrs (2001–2025) |
| Lake Somerville\|TX | 08109900 | 62614 (iv) | NGVD29 | PASS | n-a (2 CWMS copies) | 236.05 vs 238.0 (−1.95) | SUFFICIENT, 24 yrs (2001–2025) |

The full pool values are the TWDB conservation pool as of 2026-10-13. The lake ids match `LakeDirectory` exactly. All five are `apiLevel: usgsOnly` today, and none is in the accepted set.

## What to know before approving
- **R1 is weaker than usual.** The NHD outline fetch was refused on the Mac mini, so R1 used the distance to the directory centre point (PASS at 1.5 km or less) instead of position inside the outline.
- **R9 has no independent second source for any of the five.** The CWMS series are copies of the same USGS gauge. This is the same situation as most `DIRECT_LAKE_GAUGE` rows already accepted.
- **History `stat` is still to be confirmed.** The review counted complete years with at least 329 daily values. Whether the builder should read USGS `dv` or the daily mean of `iv` is marked `TO_CONFIRM` in the records (every existing `usgsDaily` row uses `dv`). The release builder on the Mac mini sets it when it fetches.
- **Not in the records:** `plan` (operating levels), `dam` (NID) and `context`. The release builder fills those from the research inputs, as it did for batch 2. That only happens on an approved release.
- **Held, as you asked:** Grapevine Lake TX (its R9 PASS may be a relay of the same reading; its live series has only 10 years) and Salton Sea CA.

## If you approve
1. On the Mac mini: build the batch with the same builder as batch 2. That gives a record per lake, plus an accepted-ids file and its check CSV.
2. Cut a knowledge release (`lake-knowledge-2026-11-xx.1`) for your final OK. That is customer-facing: under the 2026-11-20 rule, the customer Lake-level list is the reviewed set, so it grows by 5 (the generated table's accepted set is 289 today, `accepted.289`).
3. Then a LakeBrainJob rebuild and a Pulse `lakeJobBinary` repoint.
