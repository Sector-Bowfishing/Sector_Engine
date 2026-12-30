# 2026-12-30: lake-fish tile wired (switch absent), PB-FISH-1 adopted

Standards: Rehtac Cortex 3.2.1 @ 74c334e, pack sector/engine.
Approval: Michael, chat, 2026-12-30 14:02 CT, recorded as Sector_Ops #51 comment 8233061083 (four items: hidden Fish run, tile wiring and `fish` key with
switches off, PB-FISH-1, removing the spare worktree). Nothing deployed or switched on by this change; users see no change.

## What changed
- **Publisher step 7** (`publish_job.py`, `customer_fish.py`): `customer/lakes/{k}/fish` from Fish's private approved list. It is its own step because the
  central Publisher refuses the combined Fish package (`cutover_order.json`), so the copy can't follow a Fish publication.
  - `PUBLISHER_CUSTOMER_FISH` absent (the live job today): no client, no read, no write. `1`: plan with the existing gates. Other values: withdraw stored copies once.
  - `PUBLISHER_CUSTOMER_FISH_LIST`: the list's private location, read only with the switch on. Set nowhere.
  - A failed list read is reported and withdraws nothing. An unchanged copy isn't rewritten. With Fish disabled in the execution control nothing new is
    computed. The job report has counts only, never a lake or a species.
- `deploy-job.sh` carries both variables and checks them; `owner-redeploy.sh` clears both from its own environment.
- **`fish` contract key:** already on main, switched off (Sector_Engine PR 413). Nothing to add.
- **PB-FISH-1** is `docs/brains/fish/PRACTICAL_BAR_PB-FISH-1.md`, criteria unchanged from the draft in PR 336.
- Spare worktree `scratchpad/wt395` removed after checking it was clean and on main; its branch is kept.

## Choices made here
- The wiring doesn't pick the list's location: the runner's note of 2026-12-29 left that to Michael, so it is a setting.
- The copy's `runner` is `cloud`, because the Publisher job makes it.

## Still needs Michael before anyone could see the tile
Fish at `BETA`; the list's location and the Publisher's read access; the Engine reader's access; the switches; the Cortex family (CG-3.2-5); an app screen.

## Fish's hidden run
The daily run (PR 409) is live in Orchestrator `562cd0d6`. It starts when Fish is enabled in the execution control, which needs the owner's Google
identity. This session has none, so the command is posted for Michael.

## Checks (local)
brain_platform 1312, brain-publisher 67, brain-orchestrator 403, verification 53 (3 skipped), tools/deploy 164: passed. tools/ops: 168 passed, 6 failed, all in
`test_owner_redeploy.py`, as before this change on this Mac (its `tee`); this change edits that script's `env -u` line, so CI is the check for it.
Engineering-status certification re-collected on this code (failing: none); `--check` OK. Data check: no finding in the changed Publisher files.
