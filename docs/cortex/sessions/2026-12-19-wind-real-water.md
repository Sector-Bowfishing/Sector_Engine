# Wind: real-water check of "hardest hit" and "out of the wind" — Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Branch: research/wind-real-water-2026-12-19 (from research/wind-shelter-robustness-2026-12-19 at 5045d837) · Host: Mac mini · Date: 2026-12-19
```
- **Request (Michael, chat):** check both answers against past public shore and buoy wind and wave records; plan and pass marks before any data; Wind H2
  sealed; no USGS requests; no sector-brain Firebase reads; nothing live changed; result on Sector_Ops #51.
- **Outcome (WIND-RW2-2026-12-19, one counted run):** hardest hit FAIL, out of the wind INCONCLUSIVE, shore wind PASS. Report:
  `docs/brains/wind/real-water-2026-12-19/REPORT.md`. WIND-VAL-001 stays open; GAPS not edited.
- **Two plans:** WIND-RW-2026-12-19 (`PLAN.md`, anchor comment 7874404791) was never scored. Its fetch stopped when NOAA's shoreline file returned 404; NOAA's
  archive (accession 0304143) returned 503. Michael chose the University of Hawaii copy ("Use the Hawaii copy"), so `PLAN-2.md` has a new id. Anchor 7877970640,
  start 7878046674, result hash 7878049327.
- **Reviews:** one agent reviewed plan 1 twice and another reviewed plan 2 twice before anchoring (1 must-fix: a stuck wind sensor could crash the counted run; fixed). A small
  change after that (a reading with a direction wins over one without) was its suggestion; it is tested, not re-reviewed. A third agent recomputed the result
  from raw files: same outcomes.
- **Declined lookups:** two before plan 2 and one before plan 1. `.claude/settings.json` denies `Bash(curl:*)`. Not changed; the lookups were done in the built-in browser.
- **Local data:** `wind-brain/research/real-water-2026-12-19/` (raw files RECONSTRUCTABLE), in the Wind manifest.
- **Worktree:** this branch's worktree is kept; the branch has no PR and is not merged.
- **Follow-up (Michael, chat: "Look for records"):** `NEAR-BANK-RECORDS.md` beside the report. Descriptions only; no data file opened. Dryad's file service answered 401
  (login needed) for the Tahoe description files; not worked around.
- **Follow-up (Michael, chat: "Write the Tahoe plan"):** `docs/brains/wind/tahoe-2026-12-19/PLAN.md`, protocol WIND-TAHOE-2026-12-19. Written and reviewed by a separate
  agent (8 must-fix wording items, all applied). **Not anchored on #51, nothing downloaded, no scoring tool yet.** Feasibility script:
  `tools/research/wind_tahoe_feasibility.py` (random numbers only). Next: Michael downloads 8 Dryad files; then the description files fill the plan's blanks.
- **Redirected (Michael, chat, 2026-12-20: not lake by lake; make Wind useful for bowfishing):** re-analysis of saved W1/W1b files, plan pushed first (8c9509ea): `docs/brains/wind/outlook-nights-2026-12-20/`.
  NBM for tomorrow night PASS, "could get windy" note PASS. The Tahoe test is on hold: Dryad blocks downloads on new accounts for up to 3 weeks. WS-3 (the NBM switch) still needs a comment headed "Owner approval".
- **Not changed:** runtime, physics, score, rubric, GAPS, switches, releases, live settings.
