# 2026-12-27: Sector Intelligence readiness (fresh inputs, honest facts, historical replay)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Why test lakes got no score.** By design there is no combined score (owner decision 2026-11-16, factors only). Only 5 lakes are evaluated. A defect aged the Lake slot by the profile's update time, so about 267 current lake levels read STALE. Water Temp, Clarity and Wind coverage is thin.

**Changed.**
- `lake_inputs`: Lake is judged by its stale flag, an available reading and the age of the Lake Brain's last run (platform `AGE_EXEMPT_SLOTS`). No threshold, no reading (either letter case) or a future stamp is not fresh.
- `evaluate`: facts and `inputsUsed` come only from usable inputs; below 3 fresh inputs it abstains. This is one of two `CHARTER.json` abstainWhen conditions; "any required input stale" is not implemented and needs an owner decision.
- `SI_EVAL_SCOPE=ready`, default off, evaluates other lakes with 3 fresh inputs. Not enabled anywhere.

**Evidence.** SI-NOW-3 FAILED (14 misses in 159,438), then the amended SI-NOW-3b passed (0 misses). See `docs/brains/SI_NOW_3_RESULT.md`. Registered on Sector_Ops #51 before scoring (comments 8135280152 and 8135308086).

**Not changed.** Score, rubric, validation status, contract shape, `catalog.json`, any live setting. Not deployed. Readiness stays 3 of 5 boxes (box 3 and box 6 open).

**Before `SI_EVAL_SCOPE=ready` is ever enabled.** A lake that drops out keeps its old snapshot copy, readiness and model version (`build_updates` never clears them; the lake state itself is overwritten); more evaluated lakes feed the readiness score; the publication contract says pilots only. `EVAL_VERSION` and `BRAIN_VERSION` were not raised.

**Seen, not fixed here.** Lake Brain published readings stamped ahead of its own run (Bowman-Haley ND, 2026-11-30: reading 23:00Z in a state generated 17:51Z; Laurel River KY, 2026-12-02: 06:00Z against 03:52Z). For the Lake session.

**Local test note.** 6 `tools/ops/tests` tests fail on the Mac mini on untouched main too (`tee` option), so CI is the authority for those.

**Closeout.** Raw outputs are in the research home, `sector-intelligence/research/experiment-results/SI-NOW-3/`.

**Correction, 2026-12-28: merging makes this code live.** Pulse runs a snapshot of Engine `origin/main` (`repositories.engineRef`), so after a merge a later `sector-intelligence-central` run uses it and writes to sector-brain, with no separate deploy. Customers do not see it (`contracts/phone/lakes-ready-v1.json` never emits it). Status record: `docs/brains/SECTOR_INTELLIGENCE_STATUS_RECORD_2026-12-28.md`.
