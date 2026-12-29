# Sector Intelligence: status record, 2026-12-28

Copy of the [Sector_Ops #51 comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159826433).

## [Sector Intelligence readiness to 100%] Status record (2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

Research record from Claude, not an owner approval. Written 2026-12-28, about 18:30Z.

### 1. Readiness now: 60% (3 of 5 boxes), unchanged since I started

| Box | Mark | Evidence |
|---|---|---|
| 1 Code live | ✓ | [12-16 readiness run](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7759074809); Pulse's newest stored run is 12-28 12:55Z |
| 2 Runs clean | ✓ | Same 12-16 run (2 ok, 0 failed). Today: 3 stored runs in the last 24 h (12-27 22:55Z, 12-28 05:55Z and 12:55Z), all decided PUBLISH with empty error logs |
| 3 Real values only | ✗ | The Engine serves no Sector Intelligence conditions tile |
| 4 Customer copy publishing | ✓ | Same 12-16 run |
| 6 Validated against its bar | ✗ | Status is NOT_VALIDATED |

**Limit:** the last full per-box measurement I have is 12-16. Today I read only Pulse's stored runs on the Mac mini, not the database, so box 4 was not re-measured.

### 2. What I found

**Why the 25 test lakes had no score**
- By design there is no combined score (factors only, approved 2026-11-16).
- Only 5 lakes are evaluated; the list is fixed in the code.
- A bug marked about 267 current lake levels stale. It is fixed in [PR 396](https://github.com/Sector-Bowfishing/Sector_Engine/pull/396).
- Inputs are thin: when I checked on 12-27, Water Temp covered 78 lakes and Clarity 2, and Wind was not live.

**Tests I ran**

| Test | Result | Key number | Report |
|---|---|---|---|
| Rebuild check, first try (inputs matched by run start time) | **FAIL** | 2,696 misses; method replaced | [protocol](https://github.com/Sector-Bowfishing/Sector_Engine/blob/0dfcd33eb8680ff377ae14e31bac8d3b09533e54/docs/brains/SI_NOW_3_PREREGISTRATION.md) |
| Rebuild check, old code against what it published | PASS | 0 misses in 29,275 | [result](https://github.com/Sector-Bowfishing/Sector_Engine/blob/0dfcd33eb8680ff377ae14e31bac8d3b09533e54/docs/brains/SI_NOW_3_RESULT.md) |
| SI-NOW-3, 93 stored runs | **FAIL** | 14 misses in 159,438: 2 a real bug (fixed), 12 a wrong tolerance in my checker | [post](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8135308086) |
| SI-NOW-3b, amended rerun on the same data | PASS | 0 misses in 159,438 | [post](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8135397579), [correction](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8135507975) |
| Old code under 3b scoring (comparison) | not a pass/fail test | 79,757 misses, 21,086 of them current lake levels called stale | [result](https://github.com/Sector-Bowfishing/Sector_Engine/blob/0dfcd33eb8680ff377ae14e31bac8d3b09533e54/docs/brains/SI_NOW_3_RESULT.md) |
| Independent review of PR 396 (separate agent) | round 1: **2 must-fix**; round 2: clean | both fixed; round 2 read `86f06991`, and only wording changed after it | [PR 396](https://github.com/Sector-Bowfishing/Sector_Engine/pull/396) |
| CI at `0dfcd33e` | PASS | 7 of 7 checks | [checks](https://github.com/Sector-Bowfishing/Sector_Engine/pull/396/checks) |
| Local test suites | PASS, except one file | SI 135, Kit 32, architecture 197 on the final code; verification 52, platform 1,224, orchestrator 400 before the review fix. 6 tests in `test_owner_redeploy.py` **fail** on this Mac on untouched main too | [PR 396](https://github.com/Sector-Bowfishing/Sector_Engine/pull/396) |

**How far to trust the PASS**
- 3b is a rerun on data already seen, after a failure. It shows the labels are right, not that the facts predict fishing.
- 102,292 of the 159,438 checks are on lakes production doesn't evaluate, and most of those pass automatically. The parts that carry weight are 25,098 Lake labels, 1,936 Water Temp and Clarity labels, and 465 evaluations of the 5 pilot lakes.

**Not scored**
- 113,189 Water Temp and Clarity labels whose source state was never stored.
- The pilots' own Lake labels, how the Brain handles its stale flag on pilot inputs, and the missing-state Lake fix. The first two aren't in the stored record and the third never occurs in it; a unit test covers the third.
- Anything before 2026-11-17, because nothing earlier is stored.

**Past-years evidence I read but did not run:** both argue against a combined score.
- [SI-NOW-2](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-6811009776) (2009–2022 catch): does not hold.
- T0135 (9,960 electrofishing runs, 2002–2025): conditions add 0.4%. It has no web link; it is on the Mac mini under `sector-intelligence/research/experiment-results/T0135-ee5918.json`.

**Correction to what I told Michael: merging PR 396 would make it live.**
- I said merging doesn't make it live. That was wrong. Pulse runs a snapshot of Engine `origin/main`, and today's 12:55Z run is stamped with main's latest commit, `9e71820c`.
- After a merge, the new code would run in a later Sector Intelligence run and write to sector-brain, with no separate deploy.
- Customers wouldn't see it: the [phone contract](https://github.com/Sector-Bowfishing/Sector_Engine/blob/9e71820c/contracts/phone/lakes-ready-v1.json) never emits Sector Intelligence.
- Effect: the 5 pilot lakes would state facts less often (204 of 465 past evaluations would state none), and about 267 more lakes would show a current level in the inventory.

### 3. Merged, open and stuck

- **Merged:** nothing from this session.
- **Open and stuck:** [PR 396](https://github.com/Sector-Bowfishing/Sector_Engine/pull/396). CI and review are clean at `0dfcd33e`. What blocks it:
  1. A merge conflict with main in two generated files, `engineering-status.json` and `inputs/certification.json`. I can fix this.
  2. Question 1 below, because of the correction above.
- **Box 3:** not started.
- **Box 6:** needs Michael's decision on validation status. It isn't ready to ask yet, because the live code still has the label bug.

### 4. Michael's answers in this chat

- **2026-12-27 19:12 CT:** "Yes, run it / I replay the 93 stored runs offline, read-only, and report every label miss". Recorded separately: [owner approval](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159821569).
- **2026-12-27 12:06 CT:** the opening instructions, which are not a yes to any question. They include: "A Brain that isn't ready writes nothing to sector-brain Firebase." and "Keep everything hidden from users."
- No other answers. My question about the stale-input rule is unanswered.

### 5. Next steps without Michael

1. **Today, right after this record:** merge main into the PR 396 branch, rebuild the two status files, rerun the tests and push. I will not merge the PR.
2. **Next:** register a replay of the 3 runs stored since the backtest, then score it once. The new code has never seen them, so this is a fairer test than 3b.
3. **After that:** build the hidden box 3 tile, switched off, as its own PR. It won't tick box 3 by itself.

### 6. Questions for Michael (one word each)

1. **Merge PR 396, knowing its new labels then go live in the hidden Sector Intelligence data?** Recommend **yes**: the code running now mislabels current lake levels.
2. **Keep the 3-fresh-inputs rule, even when another input is stale?** Recommend **yes**. Stale values are never stated, and the stricter rule would leave 29 of 465 past evaluations with any facts, instead of 261. The [morning summary](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8156883761) recommends the stricter rule as safer; a "no" here chooses that.
3. **Let Sector Intelligence keep writing to sector-brain while it isn't ready?** Recommend **yes**. It has done so since the November approval and customers don't see it, but it conflicts with the 12-27 instruction quoted above.
4. **Should Sector Intelligence become the app's shooting score?** (Asked by the [approved-work runner](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8128795876).) Recommend **no**: the past-years evidence doesn't support it.

No score, rubric, validation status, switch or customer-visible item was changed for this record.
