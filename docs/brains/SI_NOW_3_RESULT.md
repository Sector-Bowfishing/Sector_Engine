# SI-NOW-3: result

Protocol: [SI_NOW_3_PREREGISTRATION.md](SI_NOW_3_PREREGISTRATION.md) (written when the files sat under the Brain's `research/`; the harness is now `tools/ops/si_now_3_replay.py`, bytes unchanged). 93 stored production runs, 2026-11-17 to 2026-12-27. Offline, read-only.

| Run | Code | Checks | Misses | Verdict |
|---|---|---|---|---|
| Rebuild check | `e69f6ae0` (old) against what it published | 29,275 | 0 | rebuild is exact |
| SI-NOW-3 | `08be1b36` | 159,438 | 14 | **FAIL** |
| SI-NOW-3b (amended, registered before running) | `0469e29b` | 159,438 | 0 | **PASS** |
| Comparison under 3b scoring | `e69f6ae0` (old) | 159,438 | 79,757 | 21,086 of them current lake levels labelled stale |

**The 14 misses.** 2: Water Temp at Minnetonka MN and Seminole GA (2026-12-27T02:55Z) labelled fresh with no reading, a real defect (letter case), fixed in `0469e29b`. 12: the oracle's 0.05 h tolerance was wrong; those inputs were 6.005 to 6.015 h old against a 6 h limit and stale was correct (5 pilots' Water Temp, 2026-11-29T18:52Z, counted twice as label and evaluation input; Lake level at Bowman-Haley ND 2026-11-30 and Laurel River KY 2026-12-02).

**Read it with these limits.** 3b is a rerun on data already seen, after a failure. It shows the labels are right, not that the facts predict fishing. Of the 465 pilot evaluations, 204 (44%) abstain. Other lakes reached 3 fresh inputs only recently: median 0 per run, 41 in the last run. 113,189 Water Temp and Clarity labels were published STALE from states with no stored artifact and are left out.

Full output, with every miss: research home `sector-intelligence/research/experiment-results/SI-NOW-3/`.
