# Session record: Depth shallow shares against satellite water history (DEPTH-SAT-SHARE-1), 2026-12-27

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. Depth Brain session on the Mac mini, from main `e69f6ae0`.

**Result: FAIL on all three registered criteria, reported as "pool surface uncertain".** One counted run, 7 lakes, 29 lake/edge pairs.

| Criterion | Needed | Got |
|---|---|---|
| Pairs within Depth's own ±0.13 | at least 90% | 82.8% (24 of 29) |
| Mean share error against two guesses | lower than both | 0.070; "typical other lake" 0.051, "zero" 0.091 |
| Mean depth-equivalent error | 0.5 ft or less | 2.0 ft (95% interval 1.2 to 2.9) |

- All five misses are at Enid, Grenada and Sardis MS, at 6 or 10 ft. There the satellite shows 56 to 72% less drying than the ratings.
- At those three lakes the ratings also did worse than guessing zero.
- Buckhorn errs the other way at 1 to 6 ft: the satellite shows more drying than the rating.
- At Allatoona and Shelbyville every pair is within 0.03. Those are observations after the fact, not a passed subset.
- Every sensitivity run (growth limit, exceedance ±3 points, long-history lakes only) also fails.
- Buckhorn's satellite pool area is 42% below its rated area, over the registered 25% limit, so the leak rule applies.

**What it means.** This is no support for Depth's shallow shares, and a typical-lake guess did better on average (the ratings were closer at
Allatoona and Shelbyville). It doesn't show which side is wrong. Untested
explanations: old ratings or silted lakes, canopy and mixed pixels, and level histories that miss 15 to 28 of the satellite's 38 years at 6 of
the 7 lakes. It has no measured depths, so it couldn't have met the frozen field bar either way.

**Before the run.** An independent review found that the registered outlines cover 39% of Enid's pool and 47% of Grenada's; a perfect
rating would have failed. The surface rule and the runner's failure handling were fixed, and the re-review said CLEAR TO RUN. No satellite
value was read before the public anchor (#51 comment 8127366403; start 8127371837).

**Changed here.** Protocol, runner, tests, result record, `DEPTH-VAL-001` evidence, this record. No runtime code, knowledge release,
tolerance, score, rubric, validation status or live setting. `DEPTH-VAL-001` stays OPEN.

**Closeout** (in the research home): `depth/closeouts/2026-12-27-depth-sat-share-1.md`.

**Open, for Michael.** Whether to download public satellite tiles and Corps/USGS level histories to the mini.
