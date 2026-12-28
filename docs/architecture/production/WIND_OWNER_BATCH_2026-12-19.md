Standards: Rehtac Cortex 3.2.0 @ 12f9635, pack sector/engine

## Wind switch-on batch for Michael (prepared only, nothing run)

Answers item 1 of [7860550143](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7860550143). Item 2, the #339 redeploy, is already in [7860620934](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7860620934). I worked it out separately and agree with its commands and both memory answers. This is not an owner approval.

**In short**
- **Don't switch Wind on yet.** The version running now doesn't have Wind on its safety watchdog's list, so switching it on would stop **every** Brain. The Wind cutover has to be deployed first.
- **What I need from you now: a yes to start the 7-day test on the Mac mini.** *Reply to paste:* "Wind: start the 7-day shadow on the Mac mini." Started 12-19, it ends 12-26. Wind can go on after that if it passes.
- Customers see no change at any step. Wind's results stay internal.

A separate agent reviewed these commands against the code, and I fixed what it found. I have no Google login, so nothing was tested live.

| Step | Who | When |
|---|---|---|
| 1. Read the switches | You, Cloud Shell | Any time |
| 2. Start the 7-day test | A session on the Mac mini, after your yes | Now |
| 3. Cutover PR | A session prepares it, you approve it | After the test passes |
| 4. Redeploy with the cutover | You | After step 3 |
| 5. Turn on Wind's live job in Pulse | A session on the Mac mini | After step 4 |
| 6. Switch Wind on, then the first publish | You, Cloud Shell | After step 5 |

### 1. Read the switches (read-only)
```bash
export P=sector-9393c R=us-central1
cd ~/Sector_Engine && git fetch -q origin && git checkout -q --detach origin/main
python3 tools/ops/execution_control.py show | jq '.raw | {state, approvalRef, limits, wind: .brains.wind, on: [.brains|to_entries[]|select(.value.enabled)|.key]}'
python3 tools/ops/watchdog.py show | jq '.state'
gcloud scheduler jobs describe wind-hourly --project $P --location $R --format='value(state)'
```
**Check:** `wind` is not in `on`, the watchdog isn't `HALTED`, and `wind-hourly` is `PAUSED`. Wind and `wind-hourly` must stay off for the whole test, or it is void.
**Undo:** nothing to undo. If `wind-hourly` says `ENABLED`: `gcloud scheduler jobs pause wind-hourly --project $P --location $R`.

### 2. Start the 7-day test (Mac mini Terminal)
Pulse restarts for a few seconds. Best between :40 and :48.
```bash
cd ~/Sector/Sector-Pulse && git rev-parse HEAD | tee ~/pulse-before-wind.txt
pulse() { PYTHONPATH="$HOME/Sector/Sector-Pulse/service" /opt/homebrew/bin/python3.12 -B -c "import sys,json; from sector_pulse.__main__ import api; print(json.dumps(api(sys.argv[1],sys.argv[2],json.loads(sys.argv[3])),indent=1))" "$1" "${2:-GET}" "${3:-null}"; }
pulse /status | grep -A3 '"running"'
```
Go on only when `running` is `[]`.
```bash
git pull --ff-only && launchctl kickstart -k gui/$(id -u)/com.rehtac.sectorpulse.service && sleep 15
PYTHONPATH=service /opt/homebrew/bin/python3.12 -m sector_pulse prepare-runtime wind-shadow
pulse /jobs/wind-shadow/run POST '{}'
```
Wait until `pulse /jobs/wind-shadow | grep -A8 lastRun` says `SUCCEEDED`. Then turn on the hourly run and name the start, which is the next full hour:
```bash
pulse /jobs/wind-shadow/schedule POST '{"enabled": true}' | grep -A5 localSchedule
date -u -v+1H +%Y-%m-%dT%H:00:00Z | tee ~/Library/"Application Support"/SectorPulse/job-data/wind-shadow/window-start
```
**Check:** `enabled` is `true`, and a new file appears in `job-data/wind-shadow/seals` each hour. The session posts the start time here.
**Undo:**
```bash
pulse /jobs/wind-shadow/schedule POST '{"enabled": false}'
cd ~/Sector/Sector-Pulse && git checkout -q --detach "$(cat ~/pulse-before-wind.txt)" && launchctl kickstart -k gui/$(id -u)/com.rehtac.sectorpulse.service
```

### 3. Cutover PR (no commands for you)
It replaces the old draft [Sector_Engine#177](https://github.com/Sector-Bowfishing/Sector_Engine/pull/177). It makes Pulse run Wind, puts Wind on the watchdog's list and lets the Publisher accept it. It also has to add one setting: **as configured now, Wind would run every 2 hours, not every hour.**
**Undo:** revert the PR.

### 4. Redeploy with the cutover
Use steps 1–5 of the [#339 batch](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7860620934) with these differences:
- `SHA` is the cutover PR's merge commit.
- The "before" values will be the ones from the #339 redeploy, with memory at `1Gi`.

Wind is still off after this, so the other Brains carry on as normal.
**Check:** both jobs show the new commit, and step 1 above still looks the same.
**Undo:** the #339 batch's own undo steps. **They are only safe until step 6.** Once Wind has run, the old Orchestrator would see Wind's leftover lease and stop every Brain, even with Wind switched off. After step 6, undo by switching Wind off only.

### 5. Turn on Wind's live job (Mac mini Terminal)
Paste the `pulse()` line from step 2 again if it's a new window.
```bash
pulse /jobs/wind-shadow/schedule POST '{"enabled": false}' | grep -A5 localSchedule
pulse /status | grep -A3 '"running"'
```
Go on only when `running` is `[]`.
```bash
cd /Volumes/DevSSD/SectorPulse/job-data && mkdir -p wind-central && [ ! -e wind-central/archive ] && cp -Rp wind-shadow/archive wind-central/archive
diff -rq wind-shadow/archive wind-central/archive && echo COPY-OK
```
Only if it prints `COPY-OK` and nothing else:
```bash
cd ~/Sector/Sector-Pulse && PYTHONPATH=service /opt/homebrew/bin/python3.12 -m sector_pulse prepare-runtime wind-central
pulse /jobs/wind-central/schedule POST '{"enabled": true}' > /dev/null
pulse /settings | grep -A2 '"wind-central"'
```
**Check:** it shows `"enabled": true`. The job does nothing until step 6.
**Undo:** `pulse /jobs/wind-central/schedule POST '{"enabled": false}'`

### 6. Switch Wind on (Cloud Shell, between :05 and :40)
**Don't start this until the first-publish script is posted here.** The Publisher refuses Wind's first result until you have seen what it would write and typed `ACK`. That script isn't written yet. A session will adapt the reviewed [Water Temp one](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-6890543318) during the 7 days.
```bash
cd ~/Sector_Engine && export WREF='<the approvalRef written in the cutover PR>'
python3 tools/ops/watchdog.py show | jq '.state'
python3 tools/ops/execution_control.py show > ~/control-before-wind.json
ON=$(jq -r '[.raw.brains|to_entries[]|select(.value.enabled)|.key]+["wind"]|unique|join(",")' ~/control-before-wind.json); echo "$ON"
sw() { python3 tools/ops/execution_control.py enable "$@" --changed-by michael --approval-ref "$WREF" --reason "Wind on Pulse, hidden; 7-day shadow INCOMPLETE, C3 waived by the owner" --brains "$ON" --max-starts-per-cycle 4 --confirm "RESUME RECURRING BRAIN EXECUTION"; }
sw --dry-run | jq '{state, approvalRef, limits, on: [.brains|to_entries[]|select(.value.enabled)|.key]}'
```
Stop if the watchdog says `HALTED`. If the preview lists today's Brains plus `wind`, run it for real and read it back:
```bash
sw
python3 tools/ops/execution_control.py show | jq '.raw | {state, approvalRef, limits, on: [.brains|to_entries[]|select(.value.enabled)|.key]}'
python3 tools/ops/watchdog.py check
```
**Why 4 starts per cycle:** the last recorded limit is 2. Lake and an hourly Wind would use both, and Sector Intelligence would usually wait.
**Check:** the watchdog prints `OK`. After the next :50 cycle, this shows `LEASE wind` and `[watchdog] OK`:
```bash
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="brain-orchestrator" AND (textPayload:"LEASE" OR textPayload:"[watchdog]")' --project $P --freshness=1h --limit 10 --format='value(textPayload)'
```
From then on, a scheduler resume needs the new `WREF`.
**Undo** (stops Wind only):
```bash
python3 tools/ops/execution_control.py brain --brain wind --disable --changed-by michael --reason "rollback Wind"
```

## Still off, and why
| Off | Why |
|---|---|
| The other 644 lakes (11 batches) | Each batch needs your own yes. Wind starts with the 4 live lakes |
| The 3.9 reliability score | Not approved |
| Wind's score | Frozen at 3.3. Nothing here changes it |
| **Google backup** ($5 a month, approved) | **Not ready, so a missed Pulse run means old wind data, not a cloud run.** Today's Google job writes straight to the database, around the Publisher. It needs a code change and the $5 stop first. `wind-hourly` stays `PAUSED` |
| Customer wind copy | Not built. "Observed" will mean station and buoy readings only, as you decided |

**To watch after switch-on:** a result is published in the cycle after it is made, so it is about an hour old by then, and Wind counts as old after 1.5 hours. It may show as old for part of each hour. A session will measure that first.

## Corrections to my [12-18 report](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7831400001)
- **Don't run login step L4** (redeploy `wind-hourly`). It left out the approval flag the script needs. It also didn't say that the script adds permissions and deploys the job that writes around the Publisher.
- **Step 6 replaces L3**, which ignored the approval reference and left out the first publish.
- Wind lake batches 3–10 hold 48–99 lakes each, not 55–99.

---
_Generated by [Claude Code](https://claude.ai/code)_
