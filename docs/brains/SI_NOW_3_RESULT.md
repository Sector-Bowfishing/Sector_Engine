# SI-NOW-3: result

Protocol: [SI_NOW_3_PREREGISTRATION.md](SI_NOW_3_PREREGISTRATION.md) (written when the files sat under the Brain's `research/`; the harness is now `tools/ops/si_now_3_replay.py`, bytes unchanged). 93 stored production runs, 2026-11-17 to 2026-12-27. Offline, read-only.

| Run | Code | Checks | Misses | Verdict |
|---|---|---|---|---|
| Rebuild check | `e69f6ae0` (old) against what it published | 29,275 | 0 | rebuild is exact |
| SI-NOW-3 | `08be1b36` | 159,438 | 14 | **FAIL** |
| SI-NOW-3b (amended, registered before running) | `0469e29b` | 159,438 | 0 | **PASS** |
| Comparison under 3b scoring | `e69f6ae0` (old) | 159,438 | 79,757 | 21,086 of them current lake levels labelled stale |

**The 14 misses.** 2: Water Temp at Minnetonka MN and Seminole GA (2026-12-27T02:55Z) labelled fresh with no reading, a real defect (letter case), fixed in `0469e29b`. 12: the oracle's 0.05 h tolerance was wrong; those inputs were 6.005 to 6.015 h old against a 6 h limit and stale was correct (5 pilots' Water Temp, 2026-11-29T18:52Z, counted twice as label and evaluation input; Lake level at Bowman-Haley ND 2026-11-30 and Laurel River KY 2026-12-02).

**What the count is made of.** 102,292 of the 159,438 checks are four checks on each of 25,573 evaluations of non-pilot lakes, which production does not evaluate; all but 276 of those abstain, so their "no stale fact" checks pass automatically. The pilots' Lake labels are not checked (no fleet slot in the record), and pilot inputs rebuilt from the record drop the Brain's stale flag, so flag handling is not tested there. The meaningful parts are the 25,098 Lake labels, 1,929 Water Temp and Clarity labels, and 465 pilot evaluations.

**Half of the charter's abstain rule is tested.** Only "fewer than 3 inputs fresh" is implemented. Of the 261 pilot evaluations that state facts, 232 still have at least one stale input (labelled, not stated); under "any required input stale" only 29 would state facts. That choice is open. Species presence counts as a fresh input and has no age; in 203 of the 261 it is the third one.

**After review.** A Lake slot with no state (`NONE`, or no state type) was also labelled fresh. It never occurs in the stored runs, so no replay could find it; fixed with a test.

**Harness.** `tools/ops/si_now_3_replay.py`, 3b sha256 `5b9d1a86ea3ad178b524afc5f88800aab1d777eb942ece0557371f9c400eb99c`. The protocol names the first version's hash.

**Read it with these limits.** 3b is a rerun on data already seen, after a failure. It shows the labels are right, not that the facts predict fishing. Of the 465 pilot evaluations, 204 (44%) abstain. Other lakes reached 3 fresh inputs only recently: median 0 per run, 41 in the last run. 113,189 Water Temp and Clarity labels were published STALE from states with no stored artifact and are left out.

Full output, with every miss: research home `sector-intelligence/research/experiment-results/SI-NOW-3/`.
