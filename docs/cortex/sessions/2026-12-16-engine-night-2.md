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
  - CWMS: the location record and the 7-day timeseries for each of 6 series;
  - the Lake Registry outlines.

## Results

| Job | Output | State |
|---|---|---|
| 1. Own-sensor site check | PR #319 (draft) `eng-n2-water-temp-site-check-2026-12-16`; table on #51 comment 7760202422 | 24 IN_LAKE (verified), 5 UNCLEAR (Great Salt Lake, Pend Oreille, Okatibbee, Rend, Wappapello), 0 river or tailwater. First posted as 25 and 4: after the independent review of #319, Great Salt Lake moved to UNCLEAR, because the registry has no outline to check its position against. 02188100 and 03260500 are both in the lake. Up to 16 lakes (first posted as 17) would have a fresh observed value if the switch were on, readiness were BETA and the Brain ran those lakes from this source; 13 would not. Today the switch is off, and the records say the Brain refreshes only the 5 pilot lakes. The registry status that the readiness gate reads is BETA in code (#196); the live value was not read. **Left open for Michael's sign-off; not merged.** Switch, readiness and Pulse unchanged. |
| 2. Review of Sector_Ops #74 | Runner re-review of `7d661976`: CLEAN (0 HIGH, 0 MEDIUM, 4 LOW); posted on the PR and on #51 (comment 7759279683) | Not merged or applied. **Waiting on Michael:** the option C sign-in choice. The 4 LOWs are with the Engine session, not Michael: the "nothing outside `/customer`" wording (own access flags are readable), static-test coverage of other paths, the `18962f3` warning that now looks out of date (keep compare-first), and the schema doc §9. |
| 3. Refresh-token steps | #51 comment 7759086306 | Create the reader identity and claim; sign in once by hand with a temporary token-creator grant on Michael only; store the refresh token in Secret Manager with a secret-scoped accessor; revoke (R1), used only if the secret leaks. Steps 1–3 are each marked permission-changing, with a rollback. **None of it has been run or approved.** #314 unchanged until Michael decides. |
| 4. Close-out | This record; final note on #51 | Pending: the final #51 note was not posted when this record was last edited (2026-12-16, about 06:30Z). The approved-work runner made the review corrections to this record and to #319. |
