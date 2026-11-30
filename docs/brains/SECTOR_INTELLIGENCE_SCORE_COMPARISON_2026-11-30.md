# Sector Intelligence vs the Conditions Score: pre-switch comparison (nw5, 2026-11-30)

```text
Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine
```

**Verdict: DEFECT FOUND. Do not switch.** Sector Intelligence (SI) cannot be the app's shooting score yet. It produces no score for any lake. The fix is new scoring work, not a code repair that can land and be checked by 2026-11-30.

Owner direction (Michael, in chat, 2026-11-29 20:17 CST):
- Compare on at least 20 real lakes across regions.
- No lake may get a score from missing inputs.
- Never average the two Fish Intelligence engines.
- Fix any defect first, then switch behind the existing flag path with a rollback.

## Inputs (all real, nothing estimated)

**Old score (Engine Conditions Score)**
- Source: the captured `/conditions` responses of 2026-11-06 in `verification/fixtures/phone-contract/2026-11-06/` (15 directory lakes and 2 off-directory points).
- A fresh live capture was not taken from this session. The session's permission policy blocked the outbound call to the production Engine.

**Sector Intelligence**
- Source: the latest SI run on Pulse (Mac mini), run `run_1795978330000_90c8ca5a`, generated 2026-11-29T18:52:10Z.
- Artifact `sha256:e6b7f2364c935cc55c1e343116fbdddc3a61bdaf048b6fdcac3d0ff6c7df1e7c`, code `sector-intelligence-brain@909ae884946e`, knowledge `sector-intelligence-knowledge-2026-10-20.1`.
- It is the same payload SI publishes to `/lakes/{k}/states/intelligence`.

**Lakes:** 25 directory lakes in 18 states, covering the Southeast, Midwest, Plains, Northeast, Southwest, West and Upper Midwest.

## Comparison

| Lake | Region | Conditions Score (2026-11-06 golden) | SI evaluationStatus | SI inputs published/stale/not published of total | SI score field | SI stale reasons |
|---|---|---|---|---|---|---|
| Lake Champlain\|VT | VT | 35 (Poor) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Chickamauga Lake\|TN | TN | 56 (Fair) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Guntersville\|AL | AL | 60 (Fair) | EVALUATED_PILOT | None/None/None of None | none | lake input stale; waterClarity input stale; waterTemp input stale; wind input stale |
| Lake Hartwell\|SC | SC | 69 (Good) | EVALUATED_PILOT | None/None/None of None | none | lake input stale; waterClarity input stale; waterTemp input stale; wind input not_published |
| Havasu\|AZ | AZ | 55 (Fair) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Kentucky Lake\|TN | TN | 71 (Good) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Lake Fork Reservoir\|TX | TX | 74 (Good) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Lake Martin\|AL | AL | 62 (Fair) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Lanier (Sidney Lanier)\|GA | GA | 62 (Fair) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| (off-directory: mississippi-memphis) | — | 62 (Fair) | not a directory lake | — | — | — |
| (off-directory: mobile-bay-al) | — | 69 (Good) | not a directory lake | — | — | — |
| Norfork\|AR | AR | 35 (Poor) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Okeechobee\|FL | FL | 62 (Fair) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Pickwick Lake\|TN | TN | 62 (Fair) | EVALUATED_PILOT | None/None/None of None | none | lake input stale; waterClarity input stale; waterTemp input stale; wind input stale |
| Table Rock Lake\|MO | MO | 67 (Good) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Toledo Bend Reservoir\|TX | TX | 85 (Prime) | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Wheeler\|AL | AL | 62 (Fair) | EVALUATED_PILOT | None/None/None of None | none | lake input stale; waterClarity input stale; waterTemp input stale; wind input stale |
| Wilson\|AL | AL | not captured | EVALUATED_PILOT | None/None/None of None | none | lake input stale; waterClarity input stale; waterTemp input stale; wind input stale |
| Mille Lacs Lake\|MN | MN | not captured | NOT_EVALUATED | 0/3/2 of 5 | none | — |
| Lake Mead\|NV | NV | not captured | NOT_EVALUATED | 0/3/2 of 5 | none | — |
| Shasta\|CA | CA | not captured | NOT_EVALUATED | 0/3/2 of 5 | none | — |
| Lake Powell\|UT | UT | not captured | NOT_EVALUATED | 0/3/2 of 5 | none | — |
| Lake Sakakawea\|ND | ND | not captured | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Lake Oahe\|SD | SD | not captured | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Lake Erie\|OH | OH | not captured | NOT_EVALUATED | 0/3/2 of 5 | none | — |
| Ouachita (L. Ouachita)\|AR | AR | not captured | NOT_EVALUATED | 0/4/1 of 5 | none | — |
| Lake Murray SC\|SC | SC | not captured | NOT_EVALUATED | 0/4/1 of 5 | none | — |

`None/None/None of None` means the pilot state carries no `inputCounts` block. Its inputs are listed under `freshness.staleReasons` instead.

## Findings

1. **SI has no score.**
   - None of the 25 lakes carries a score, rating or recommendation field.
   - SI is built that way: flags `NO_CUSTOMER_SCORE` and `consumesThisEvaluation: false` (`brains/sector-intelligence/runtime/evaluation.py`).
   - The SI catalog names the customer score as `engine-conditions-score` itself.
   - Switching the app to "the SI score" therefore has nothing to switch to.
2. **SI evaluates 5 of 621 lakes.**
   - Fleet breakdown: `EVALUATED_PILOT` 5 and `NOT_EVALUATED` 616.
   - Upstream summary: `0 of 5 published` on 616 lakes.
   - Any score built on today's SI would come from missing inputs on 616 lakes. The owner rule forbids that.
3. **The 5 pilot lakes run on stale and modeled inputs.**
   - The source observations are from 2026-10-12 (Pickwick, Wheeler, Wilson), 2026-10-23 (Guntersville) and 2026-11-26 (Hartwell). That is up to 7 weeks old.
   - Every pilot lists lake, clarity, water temp and wind as stale; Hartwell's wind is not published at all.
   - Water temp is `(modeled)` and clarity is `RAINFALL_MODELED · rain-decay-v0` on every pilot. These are estimates, not real values.
   - SI reads its inputs from `/snapshots/{k}/latest`, which is not being refreshed for these lakes.
4. **The flag path has no score switch.**
   - Remote Config `conditions_tiles_v1` has tiles only: humidity, pressure, temperature, sky, wind, windOutlookModel, waterLevel, clarity, waterTemp and generation. There is no `score` or `intelligence` key.
   - `set-conditions-tiles.yml` refuses any `serve`.
5. **Two Fish Intelligence engines.**
   - These are the Engine Conditions Score and the on-device iOS FishIntel (Guntersville only, its own 0–100). Neither is averaged here, and nothing in this plan averages them.

## Fix needed before any switch (not possible by 2026-11-30)

1. **A score rubric for SI.** There is none. The draft rubrics are in #241. It needs the owner's rubric approval and a `scoreVersion` bump (`ConditionsScoreVersion.swift`).
2. **Fresh, real inputs on every lake SI scores.**
   - The snapshot refresh has to be fixed.
   - Water temp and clarity must be observed values, not modeled.
   - Lakes without real inputs must answer "no score". They must never fall back.
3. **SI evaluation beyond the 5 pilots,** gated per lake on all required inputs being real and fresh.
4. **A score key on the existing flag path:**
   - a `conditions_tiles_v1` key (shadow first, then serve);
   - an Engine read of `customer/lakes/{k}/intelligence`;
   - a 7-day shadow comparison against the Conditions Score on the same 25 lakes, rerun with a live capture.
5. **Rollback, when a switch exists:** set the score key to `off` with the `set-conditions-tiles` preset `off`, or roll back the Remote Config version. The Conditions Score keeps serving throughout.

**Earliest date:** item 4's 7-day shadow can only start after items 1–3 land. Not before mid-December 2026.

## Reproduce

`python3 tools/ops/si_score_comparison.py <engine checkout> <SI artifact.json.g1>` prints the table. It reads only local files.
