# Wind: the 7-day Pulse shadow report — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Branch: cortex/wind-shadow-report-2026-12-28 · Host: Mac mini · Date: 2026-12-28
```
- **Verdict:** INCOMPLETE. C1, C2, C4 and C5 PASS; C3 formed 0 pairs because of a protocol design fault.
- **Extra check WIND-SH-C3B-2026-12-28:** FAIL, 2.68 mph against 2.408. Plan and tool were pushed and posted before scoring; land with a merge commit, never a squash.
- **First report run** stopped on a missing `numpy` before computing anything; the counted run used the research environment.
- **Added:** `docs/brains/wind/pulse-shadow-2026-12-28/`, `tools/research/wind_shadow_own_time_skill.py` and its synthetic tests.
- **Not changed:** Pulse, wind-hourly (still paused), runtime, score, rubric, validation status, switches, protocol v1.
- **Open:** Michael's choice between waiving C3 and a new 7-day window. The cutover draft (PR 389) stays unmerged.
