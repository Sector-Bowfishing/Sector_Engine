# Session record: the missing `data_ownership --sync` command, 2026-12-18

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Why.** `data_ownership.json` says to refresh it with `python3 -m sector_brain_platform.data_ownership --sync <cortex data dir>`, but the module had no such
command: it exited 0 without writing. The 3.2.0 re-pin (#341) had to use a one-off script. This is that re-pin's last follow-up (Sector_Ops #51 comments
7834784209 and 7836895899; re-pinning approved in 7830337877, item 3). Branch `cortex/data-ownership-sync-2026-12-18` from `58fb2284`.

**What changes.**
- `data_ownership.py` gains `--sync DATA_DIR`. It only reads Cortex. It rewrites the mirror and prints every row added, removed or changed, so an ownership
  change is seen before it is committed.
- It refuses, and writes nothing, when the Cortex files or `VERSION` are uncommitted, are missing or not in a git checkout, lack an
  expected column, list nothing, or repeat an id. Running the module with no
  arguments is now an error instead of a silent exit.
- `docs/cortex/engineering-status/`: digests re-recorded. No proof or status changed.

**What does not change.** `data_ownership.json` is untouched, so no path, writer or role changes. No runtime code calls the new functions. Nothing was deployed.

**Proof.** Started from the 3.1.6 mirror (the file before #341), the command reproduced today's committed `data_ownership.json` byte for byte and reported one
added row, `fam.control-conditions-sources`. On the current mirror it writes nothing.

**Checks (Mac mini).** Platform 1135, Orchestrator 378, scores 43, Publisher 35, cutover 35, deploy 99: all passed. Architecture: 196 passed after
the digests were re-recorded (6 failed before that, as any code change makes them). `data-check` reports pre-existing items only; this change adds no path, reader or writer.

**Closeout.** No research data was read or created. No worktree was registered: the work used a temporary clone in the session scratchpad.
