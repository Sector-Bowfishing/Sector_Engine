# Session record: Engine night 2, 2026-12-16

Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

Owner request (chat, 2026-12-16): four jobs, done without waiting for the owner. Branches are prefixed `eng-n2-`. Every #51 comment is headed "Engine night 2".

**Rules followed:**
- Nothing deployed.
- Scheduler not touched.
- No rules or IAM change applied.
- No score, rubric, published value, flag, tile or switch change.
- Nothing deleted.
- WT-SAT-1, Wind and the Mac mini's research files not touched.

**This session runs on the owner's MacBook Pro.** Only git/gh, `py_compile`, the stdlib digest helper and read-only public web reads ran here. Tests run in CI. Reviews come from the approved-work runner (a separate review agent).
- **The public reads:** the owner allowed the item 1 fetch in chat after auto mode had blocked it. `curl` stayed blocked by a permission rule, so the reads went through the built-in browser:
  - one USGS site-file request;
  - one USGS 7-day IV request;
  - six CWMS location and timeseries reads;
  - the Lake Registry outlines.

## Results

| Job | Output | State |
|---|---|---|
| 1. Own-sensor site check | PR #319 (draft) `eng-n2-water-temp-site-check-2026-12-16`; table on #51 comment 7760202422 | 25 IN_LAKE (verified), 4 UNCLEAR (Pend Oreille, Okatibbee, Rend, Wappapello), 0 river or tailwater. 02188100 and 03260500 are both in the lake. 17 lakes would have a fresh observed value with the switch on; 12 would not. **Left open for Michael's sign-off; not merged.** Switch, readiness and Pulse unchanged. |
| 2. Review of Sector_Ops #74 | Runner re-review of `7d661976`: CLEAN (0 HIGH, 0 MEDIUM, 4 LOW); posted on the PR and on #51 (comment 7759279683) | Not merged or applied. LOWs left for Michael: the "nothing outside `/customer`" wording (own access flags are readable), static-test coverage of other paths, the `18962f3` warning that now looks out of date (keep compare-first), and the schema doc §9. |
| 3. Refresh-token steps | #51 comment 7759086306 | Create the reader identity and claim; sign in once by hand with a temporary token-creator grant on Michael only; store the refresh token in Secret Manager with a secret-scoped accessor; revoke (R1). Each step is marked permission-changing, with a rollback. #314 unchanged until Michael decides. |
| 4. Close-out | This record; final note on #51 | |
