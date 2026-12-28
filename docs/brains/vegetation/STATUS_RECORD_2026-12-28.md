## [Vegetation readiness for phone launch] Status record (2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. Record by Claude, not an owner approval.

### 1. Readiness now: 0 of 5 boxes, 0 %
| Box | Ticked | Why not |
|---|---|---|
| 1. Code live | No | No approved knowledge release (G-1) and no Pulse job |
| 2. Runs clean | No | Needs box 1 |
| 3. Real values | No | The runtime is given no satellite observations |
| 4. Publishing | No | No live writer; Publisher registration is SHADOW |
| 6. Validated | No | The sealed Minnesota test failed gate (a) |

Evidence: [session record](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/cortex/sessions/2026-12-27-vegetation-readiness.md) ("SR" below) and [test protocol and results](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/brains/vegetation/research/tools/vegetation_research/records/VEGETATION_VALIDATION_PREREGISTRATION.md) ("PR-REG" below).

### 2. What was found
| Test | Outcome | Key number | Report |
|---|---|---|---|
| Why it sees 0 lakes (offline dry run) | Cause found | 51 evaluated, 0 observed: no satellite input is passed in. Not a detection result | SR, [PR 397](https://github.com/Sector-Bowfishing/Sector_Engine/pull/397) |
| Why the older gates failed | Partly explained | (a) and (e) were not testable (0 scorable plant cells). (d) failed on Keystone, cause not established | SR, PR 397 |
| A7: wet-canopy rule, used lakes | Development only, no gate | False plants on no-plant lakes 3.46 % to 1.57 %; 97.9 % of plant cells kept | PR-REG A7, PR 397 |
| A8: sealed Delta test | (a), (b), (e) pass as written; (c), (d) could not be scored. **Not a real pass** | Precision 0.997 as written, but 0.48 counting every other class as an error; it flags riverside trees. One river system. The A7 rule gave no benefit and is not promoted | PR-REG A8, PR 397 |
| Trees against plants, used Delta data | Exploration only | Separation (AUC) about 0.93 for floating plants, about 0.66 for marsh | SR; output on the Mac mini |
| A9: floating-only rule, 29 development lakes | **Refused** | The setting that rejected enough trees cut recall from 0.82 to 0.24. The refusal depended on Leech Lake's faulty survey; it stays dropped for low recall | PR-REG A9, [PR 399](https://github.com/Sector-Bowfishing/Sector_Engine/pull/399) |
| A10: sealed Minnesota test, 42 unseen lakes, detector unchanged | **Gate (a) FAIL**; (b), (e) pass; (c), (d) could not be scored | 6 of 10 judged lakes met both marks. Pooled precision 0.839, recall 0.851 (away from shore only). Open-water false positives 0.52 %. F1 lower bound 0.784 | PR-REG A10, PR 399 |
| A10 follow-up: whole-lake recall | Weakness | **0.31.** 64 % of floating cells were not scorable, mostly for touching the shore. Shore-matched precision was not computed | PR-REG A10, PR 399 |
| Leech Lake (development) | Weakness, cause not established | 26 of 533 scorable floating cells flagged (4.9 %); most were mapped in 2020, images are from 2021 | PR-REG A9, PR 399 |
| **New:** errors on 70 used Minnesota lakes, without Leech | Exploration only | 11 of 16 judged lakes meet both marks; 14 of 16 meet precision. None of 7 simple cut-offs got all 16 through. 93 % of flagged cells have at least 5 % mapped water plants, but only 52 % are mainly floating plants | No PR. Mac mini: `vegetation/analysis/away-from-shore-2026-12-27/errors.txt` |
| **New:** Minnesota lakes never opened (survey details only) | Count | 219 lakes; 47 with at least 20 floating acres | No PR. `fresh_count.py`, same folder |

### 3. Merged, open, stuck
- **Merged:** PR 397 (`7d146e1e`) and PR 399 (`30932d0a`). Neither changed anything customers see.
- **Open:** no Vegetation PR when this was posted. One will be opened to save this record.
- **Stuck:**
  - **Next sealed test:** waiting on question 1 below.
  - **Boxes 1 and 2:** G-1 approval (Michael) and a Pulse job.
  - **Box 3:** no satellite input is wired in. `jobs/lake-surface` reads the Earth Search catalogue, whose robots.txt returned 403 to us, so this work skipped that source.
  - **Box 4:** no live writer.
  - **Box 6:** a passing test on fresh lakes. Riverside trees and the shoreline gap are unsolved.

### 4. Michael's answers in this chat (word for word; Central Time)
- **2026-12-27 19:13:** "Yes, up to 20 GB / I'll get images and plant maps, skip sites that forbid it, then run the backtest"
- **2026-12-27 19:50:** "Yes, I accept / I'll download the map for internal testing, credit the state, and not share it"
- **2026-12-27 23:24:** "Yes, smaller version / Floating plants away from shore only; everything else unknown. Shoreline work waits"

"/" marks a line break. Each is also posted separately below. The question about the 70 % mark has **not** been answered.

### 5. Next steps without Michael
1. **Today, after this record is saved:** build the "plants or unknown" output and its satellite input on the Mac mini only, switched off, with tests.
2. **Then:** a PR and independent review for that code.
3. **Trees:** the Mac mini helper [has started a tree rule](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159743692). I will not duplicate it and will use its result.
4. **After question 1 is answered:** lock and post the test rules before opening any fresh lake, then run the test once.

### 6. Questions for Michael
1. **For the smaller version only, may the 70 % "plants found" mark apply to all lakes combined instead of to each lake? (yes/no)** Recommendation: **yes**. It makes the test easier and was proposed after seeing results, which the records would say. Each judged lake must still be at least 80 % right, and the open-water and F1 marks stay. It could still fail.
2. **May the smaller version cover "water plants" instead of "floating plants"? (yes/no)** Recommendation: **yes**, because about half of what it flags is not mainly floating plants. Final wording would still come to you before users see it.

Truth credit: Minnesota Department of Natural Resources, internal testing only. Nothing written to Firebase; no score, rubric, validation status or switch changed.

## Copies of the approval comments

Record posted as [Sector_Ops #51 comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159778482). Each approval below was posted separately: [1](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159778894), [2](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159779325), [3](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159779762). These copies are a record; the source is Michael's own chat message.

### Owner approval (Michael, 2026-12-27 19:13 CT) — recorded by Claude from his chat message

Session: Vegetation readiness for phone launch.

**His exact words:**

> Yes, up to 20 GB
> I'll get images and plant maps, skip sites that forbid it, then run the backtest

**The question he was answering:** "May I download public Sentinel-2 images and public plant-survey maps to the Mac mini (free, up to 20 GB, skipping any site whose terms forbid automated reads)?"

**Covers:** downloading free, public Sentinel-2 images and plant-survey maps to the Mac mini for the Vegetation backtest, up to 20 GB in total.

**Does not cover:** any site whose terms forbid automated reads, any spend, or anything beyond 20 GB.

### Owner approval (Michael, 2026-12-27 19:50 CT) — recorded by Claude from his chat message

Session: Vegetation readiness for phone launch.

**His exact words:**

> Yes, I accept
> I'll download the map for internal testing, credit the state, and not share it

**The question he was answering:** "Do you accept the Minnesota licence so I can download the map for internal testing only (yes/no)?"

**Covers:** accepting the Minnesota DNR data licence for the Floating Leaf and Emergent Aquatic Plant Communities map, and using it for internal testing with credit to the state.

**Does not cover:** sharing or redistributing the map, or using it in anything customers see.

### Owner approval (Michael, 2026-12-27 23:24 CT) — recorded by Claude from his chat message

Session: Vegetation readiness for phone launch.

**His exact words:**

> Yes, smaller version
> Floating plants away from shore only; everything else unknown. Shoreline work waits

**The question he was answering:** "Should I aim for that smaller version by December 31?"

**Covers:** the direction of work: aim for a smaller Vegetation version that reports floating plants away from shore and marks everything else unknown, with shoreline work after it.

**Does not cover:** showing it to users, the G-1 release, any validation-status change, or any change to the pass marks.
