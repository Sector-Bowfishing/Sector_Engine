# Wind: night speed on a second year (WIND-NS2-2026-12-27) — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Branch: cortex/wind-readiness-2026-12-27 (from main e69f6ae0) · Host: Mac mini · Date: 2026-12-27
```
- **Request:** raise Wind's readiness; work out whether it can be shown for what passes.
- **Added:** plan, offline tool, 7 synthetic tests, results and report in `docs/brains/wind/night-speed-second-year-2026-12-27/`; one paragraph in the Wind research index.
- **Result:** PASS on all five marks, one counted run. 135 candidate lakes. Limits are in the report.
- **Order:** plan and tool committed, pushed and posted on Sector_Ops #51 before scoring. Land with a merge commit, never a squash.
- **Data:** the saved W-NOW-3 archive, read only. Nothing downloaded. No forecast file from Wind's sealed window was opened.
- **Independent review:** a separate recompute reproduced every mark and both lake lists (pooled figures within 0.0002 mph), and a re-run of the tool was byte-identical. Eight findings on wording and limits are stated in the report; three text fixes from round 2 are applied.
- **Checks:** ops-check 0 findings. research-check, data-check and worktree-check exit 4 with repo-wide findings that were already there; research-check and data-check list no new one against the cutover branch, which starts from the same main commit.
- **Not changed:** runtime, physics, score, rubric, validation status, switches, live settings, Pulse. WIND-VAL-001 stays open.
- **Open:** the shadow report (window ends 2026-12-28 09:00Z), the cutover (draft PR 389) and Michael's decisions.
