# Session record: Engine afternoon, 2026-12-15

Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

Owner request (chat, pasted 2026-12-15) and owner approval on Sector_Ops #51, comment 7750480813 (Michael, 2026-12-15). The approval covers option C as code (off by default) and as a rules PR for the owner to apply, and "observed = the lake's own sensor only" for Water Temp, and closing Engine #10–#16 (closed unmerged at 21:30Z, branches kept). **Not approved:** applying the rules, the self-only token-creator grant, any deploy, the Engine settings, the `waterLevel` tile at `serve`, option A, adding lakes to Pulse, raising Water Temp readiness, and turning publishing on. Branches are prefixed `eng-aft-`. New #51 comments are headed "Engine afternoon"; the edited login block (7726899131) keeps its "Engine overnight" heading.

**Rules followed:**
- Nothing deployed or published.
- Scheduler not touched.
- No score, rubric, published value, feature flag, tile, IAM or rules change. The rules change is a draft PR, not applied.
- No branch, data or repo deleted.
- Gated drafts #186/#184/#177/#114/#83 not touched.
- WT-SAT-1, Wind R12b and the Mac mini's research files not touched.

**This session runs on the owner's MacBook Pro.** Nothing heavy ran here: only git/gh, `py_compile`, the stdlib digest helper, and read-only runs of `tools/ops/brain_readiness.py` on small evidence files. Tests run in CI. Independent reviews come from the approved-work runner (a separate review agent).

## Results

| Job | Output | State |
|---|---|---|
| 1. Option C reader code | PR #314 `eng-aft-customer-claim-reader-2026-12-15` | `SECTOR_BRAIN_OUTPUT_READER=rtdb-claim` plus `SECTOR_FIREBASE_WEB_API_KEY`; unset = no reader. Signs in as `sector-engine-customer-reader` with claim `sectorCustomerReader`, reads only `customer/` with the ID token as `?auth=`. Tests cover a wrong path refused, the claim missing refused and the setting off doing nothing. Review round 1: code CLEAN (4 LOW). **Merge held** for the owner's design decision (see below). LOWs 1 and 4 fixed and LOW 3 partly fixed in `ffa65a24`; main merged in `0a7b2201`; re-review requested. |
| 2. Option C rules | Sector_Ops PR #74 (draft) `eng-aft-customer-reader-rules-2026-12-15` | Adds `customer` readable only by that uid with that claim, writable by nobody, in `database.rules.json` (Firebase target `brain`). Static test in CI; emulator test written but not run. Review round 1: CHANGES NEEDED (1 HIGH design, 1 MEDIUM rollback, 2 LOW). MEDIUM and the app-database wording LOW fixed in the PR description (the rollback also in the login block); the e2e LOW fixed in `5e55beb`. **For the owner to apply; never merged by a session.** |
| 3. Login block | #51 comment 7726899131 | Step 3 rewritten for option C (3a rules, 3b self-only grant, 3c settings, 3d tile), each marked permission-changing or customer-visible with a rollback; option A kept only as a marked NOT APPROVED fallback. After review: a HOLD note on 3a/3b, the 3b exposure text corrected, and the 3a rollback pinned to `221b39a`. |
| 4. Water Temp own sensor | PR #315 | CLEAN (5 LOW), merged `479fe5bd`. Observed = the lake's own sensor only, from a list where every entry is `verified: false`, so no lake changes. Switch stays off. |
| 5. Readiness box 2 | PR #316, table on #51 comment 7753953463 | Review: CHANGES NEEDED (1 HIGH: an orchestrator cycle was credited to Brains that may not have run; 1 MEDIUM: adding sources together could hide failures; 4 LOW). The runner fixed it on the branch, a separate agent re-reviewed CLEAN, merged `49987163`. Cycles are now context only. Re-run from main: Lake level, Sector Intelligence, Water Clarity and Water Temperature are ✓ on box 2; Fish and Wind `?`. |

## The option C design finding (HIGH, from the review of Sector_Ops #74)

The self-only `roles/iam.serviceAccountTokenCreator` grant lets `sector-engine-runtime` mint a Firebase custom token for **any** uid in sector-9393c, not only the reader's. If the Engine were compromised, it could sign in as a master user of the app databases. The earlier options note said the grant "opens no data"; that was wrong. The rule itself is correct. A safer variant keeps the same rule: the owner mints the reader's sign-in once, and the Engine holds only that identity's refresh token in Secret Manager, with no signing right. This is the owner's decision; #314 stays unmerged until then.

## Deferred LOWs (before anything is enabled)
- #314 LOW 2: a cold sign-in can take about 8 s, and `/lake/level` and `/lakes/ready` have no outer deadline.
- #314 LOW 3 (part): `contracts/phone/lakes-ready-v1.json` gate text still names only `rtdb`; left unchanged to avoid a contract revision while nothing is enabled.
- #315 LOWs 1–5: tie the published value to the one matched source; refuse `verified: true` with `siteCheck: PENDING`; a missing list should not stop the pass; say the rule covers the Publisher copy only; a second-withdrawal test.
- #316 LOWs: extreme timestamps, trusting the file's totals, success-then-hand-off failure.
