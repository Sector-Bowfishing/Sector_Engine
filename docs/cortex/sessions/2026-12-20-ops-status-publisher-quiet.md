# The status check warns when the Publisher stops being started (2026-12-20, approved-work runner)

Scope: `tools/deploy/ops_status.py` (the read-only `ops-status.yml` report). Done under the standing approvals (items 1 to 3, 5 and 6). Nothing was deployed; no score, rubric, validation status,
switch, permission, gate or customer path changed. Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## Why
On 2026-12-20 the Mac mini's disk filled up and Pulse held every Brain job from 01:15Z (Sector_Ops #51). No Publisher run followed the one that ended at 02:01Z, yet each hourly cycle
succeeded, the scheduler was on and the watchdog latch was CLEARED. Every line of the status check looked healthy; a person had to notice one time.

## What changed
The report prints one `WARNING:` line when at least three real cycles succeeded after the newest `brain-publisher` run in the last 24 hours of its log.

- Three is a choice: in the 24 hours before the stop the Publisher ran about once an hour, and one or two quiet cycles can be normal.
- The report now reads at least ten executions, so asking for a short list does not switch the warning off. It still lists only the number asked for.
- A failed or unclear Publisher run counts as started; those have their own lines.

## Limits
- It alerts nobody. Someone, or a scheduled session, has to run the status check.
- It can't see Pulse, so it can't say why. It points at Pulse first because that was the cause this time.
- It can be wrong when no Brain had anything new to publish for three hours, or when automatic work is paused on purpose.
- No warning is not proof of health: it is silent when the executions or the Publisher's log can't be read (the report says so on their own lines), or when that log was cut off before any run was found.
- It misses a partial stop. Any Publisher run resets the count, so one Brain can stop while another keeps publishing, or one stuck request can keep starting the Publisher every hour.
- It can show briefly while the Publisher run that ends a quiet spell has started but not logged yet. Eight or more recent manual or dry runs can push the real cycles off the list and hide it.
- The deploy gate does not use it. Whether a quiet Publisher should block a deploy is a separate decision.
- Tested with made-up answers. The workflow can't run from a branch, so the first real run is from main.

## Review
A separate agent reviewed bfbcecfe: CLEAN, two low findings and two nits. The partial-stop, brief false alarm and manual-run limits above come from it. Left as is: an error in the new check would
also replace the Publisher's own summary line with "log not understood", which needs a timestamp Google does not send.
