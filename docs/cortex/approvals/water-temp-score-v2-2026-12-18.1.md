# Approval record: `water-temp-score-v2-2026-12-18.1`

> **APPROVED** by Michael on 2026-12-18: **Owner approval (Michael, 2026-12-18, chat), recorded on Sector_Ops #51 comment 7860639501** ("Yes, adopt v2 with the revision, publish no value yet"), answering the question in comment 7832377421.

| Field | Value |
|---|---|
| Decision | Adopt `water-temp-score-v2` (revision 2) as the Water Temperature Brain's scoring rubric, replacing `water-temp-level-ladder-v1` as the measuring stick. Publish no value under it. |
| Rubric | `docs/brains/scoring/water-temp-score-v2.json`, status ADOPTED, `adoption.revision` 2 (moved from `docs/brains/scoring/drafts/` in the adoption commit) |
| Revision 2 | `seasonalBias` = largest \|median over lakes of the per-lake season bias\| (lake qualifies with ≥ 20 held-back nights in the season; season graded with ≥ 5 lakes). Found after inspecting dry run WT-SCORE-V2-DRYRUN-1, recorded per RS-30, applied here. No other dimension, weight, step or gate changed. |
| Comparability | Not comparable with the level ladder's 3.0 (SC-02; CG-2.8-1 resolved for Water Temp). |
| Published score | **Unchanged**: `/scores/water-temp` = 3.0, basis FROZEN, `water-temp-level-ladder-v1`, from `frozen-scores.json` (not edited). |
| Approved by | Michael Cather (owner), chat 2026-12-18, in the Engine session that drafted the rubric; recorded by Claude on #51 comment 7860639501. |
| Evidence before the decision | #51 comment 7832377421 (live score, ladder, draft rubric, dry-run candidate 2.5 / 10 on 7 lakes, what cannot be graded, 12 rubric-change steps); PR Sector_Engine#340; two independent review rounds (CLEAN). |

## What this approval allows
- The rubric file to live in `docs/brains/scoring/` with status ADOPTED and this approval recorded in it; the score baseline (`verification/integration/score_baseline.py --update`) to record its hash in the same commit.
- `SCORING.md`, the Water Temp operating contract and the Cortex records to state the adopted rubric.
- Landing the adoption on main (PR #340) after a clean independent review and green CI.

Not gated by this approval, governed by the research standard instead: registered, read-only evidence runs under the adopted rubric (RS-18 registration on #51 first; shared run ledger, RS-45). Their results are candidates (SC-10) until publication is approved.

## What it does not allow
- Publishing any value under `water-temp-score-v2`: `/scores/water-temp`, `/control/overview`, `/scores/engine` and every readback keep the frozen 3.0. A scorer change (`scoring.py`, `score_brains.py`), a `frozen-scores.json` change, a re-baseline of the published value, an Orchestrator or Publisher deploy for it, each needs Michael separately.
- Any change to another Brain's score or rubric, the Engine score, Ops display, customer-visible settings, rules or IAM.
- Starting the WT-SAT-1 fit (12-22, under its own rules) or reading any WT-SAT-1 lake before it reports.

## Approval
Approved by Michael in chat on 2026-12-18 ("Yes, adopt v2 with the revision, publish no value yet"), recorded as an Owner approval comment on Sector_Ops #51 (comment 7860639501).
