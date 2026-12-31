#!/usr/bin/env bash
#
# OWNER-ONLY, run in Cloud Shell with Michael's own login: the Orchestrator + Publisher redeploy as ONE paste (Sector_Ops #51, requests
# 7938735089 and 7938777548; replaces the step-by-step batch in 7860620934 and the 07:50Z changes in 7863405809).
#
#   cd ~/Sector_Engine && git fetch -q origin && git checkout -q <SHA> && bash tools/ops/owner-redeploy.sh <SHA>
#   cd ~/Sector_Engine && git fetch -q origin && git checkout -q <SHA> && bash tools/ops/owner-redeploy.sh <SHA> --publisher-only
#
# <SHA> is the full commit on main named in the #51 batch. The script asks nothing. It takes about 80 minutes, most of it waiting for the
# first real cycle; leave the tab open. In order, stopping at the first failed check:
#   0. read-only preflight, nothing changes: the checkout is <SHA>, on main, clean; the newest real cycle succeeded and the watchdog shows no
#      halt (tools/deploy/ops_status.py gate); the scheduler is ENABLED; the execution control is ENABLED with the approvalRef; the schedule
#      audit passes; the Orchestrator runs as brain-orchestrator at 2Gi; the Publisher's image, args, memory and switches are recorded.
#   1. pause the brain-orchestrator scheduler and wait until no cycle is running.
#   2. Orchestrator: jobs/brain-orchestrator/deploy-job.sh with SKIP_IAM=1 SKIP_SCHEDULER_DEFINITION=1 CARRY_ENV=1 (env, memory and args
#      carried; CONDITIONS_SOURCES_PROJECTION kept at its current value), the same checks as .github/workflows/deploy-orchestrator.yml, and one
#      dry cycle. Any failure puts the previous image, env, commit label, service account and memory limit back.
#   3. resume with tools/ops/resume-orchestrator.sh (its own preflight and dry cycle).
#   4. wait for the first real cycle after the resume: it must succeed, and its publication phase's cgroupPeakMiB must be under
#      PEAK_LIMIT_MIB (700; the 1 GiB kills peaked at about 1,000 before Sector_Engine#353). The resume time is kept in
#      ~/owner-redeploy-<sha12>.resumed-at for --publisher-only.
#   5. Publisher (Owner approval 7858644796 item 1): PUBLISHER_MODE=live jobs/brain-publisher/deploy-job.sh, between :10 and :35 with no
#      Publisher run active; then its commit, args, memory, account and every env value (only DEPLOYMENT_VERSION may change) are checked.
#      Any failure puts its previous image, account, env and commit label back and checks them. Skipped (the script says why) when the
#      Publisher is not on `--max-artifacts 4 --live` at 1Gi as sector-publisher.
#   6. a summary to paste on Sector_Ops #51.
# After step 1, every failure ends with the scheduler resumed (cycles running), or, if the resume itself fails, with the one line to paste.
# A failure in step 4 or 5 leaves the new Orchestrator running at 2Gi. --publisher-only runs steps 0 (Publisher part), 4 and 5, for a run
# that stopped before step 5: the Orchestrator must be on <SHA>, resumed by a full run of this script, and the first real cycle after that
# resume must pass step 4. Recovery ignores Ctrl-C; the log in the state folder stays complete.
#
# What a session does afterwards, not this script: the approved Engine deploy (deploy-engine.yml, Owner approval 7935890486).
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-sector-9393c}"
REGION="${REGION:-us-central1}"
ORCH=brain-orchestrator
PUB=brain-publisher
OWNER_APPROVAL_REF="${OWNER_APPROVAL_REF:-owner-decisions-2026-11-24/sector-ops-51-7154041302}"
PEAK_LIMIT_MIB="${PEAK_LIMIT_MIB:-700}"
WANT_ORCH_MEMORY="2Gi"
WANT_PUB_ARGS="--max-artifacts 4 --live"
WANT_PUB_MEMORY="1Gi"
CYCLE_WAIT_MIN="${CYCLE_WAIT_MIN:-100}"

SHA="${1:-}"
MODE="all"
case "${2:-}" in
  "") ;;
  --publisher-only) MODE="publisher-only" ;;
  *) echo "usage: bash tools/ops/owner-redeploy.sh <40-character commit> [--publisher-only]" >&2; exit 2 ;;
esac
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "usage: bash tools/ops/owner-redeploy.sh <40-character commit> [--publisher-only]" >&2; exit 2; }
SHA12="${SHA:0:12}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

STATE="${OWNER_REDEPLOY_STATE:-$HOME/owner-redeploy-$SHA12-$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$STATE"
exec > >(trap '' INT HUP TERM PIPE; exec tee -i --output-error=warn -a "$STATE/run.log") 2>&1   # tee survives Ctrl-C / a closed tab, so recovery stays logged
TEE_PID=$!
export CLOUDSDK_CORE_DISABLE_PROMPTS=1      # gcloud never waits for an answer (it takes its default)
RESUMED_FILE="$HOME/owner-redeploy-$SHA12.resumed-at"   # written after step 3; --publisher-only reads it

say() { printf '%s  %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }
SUMMARY=()
note() { SUMMARY+=("$*"); say "$*"; }
STAGE="preflight"            # preflight -> paused -> deploying -> deployed -> resumed -> publisher -> done
RESULT="STOPPED"
REASON=""
stop() { REASON="$*"; say "STOP: $*"; exit 1; }
# j FILE EXPR: evaluate a Python expression on the JSON file (bound to d); prints the result.
j() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2"; }
C='d["spec"]["template"]["spec"]["template"]["spec"]["containers"][0]'

running_count() {   # running executions among the newest five of job $1; prints "error" when the list cannot be read
  local out
  out="$(gcloud run jobs executions list --job "$1" --region "$REGION" --project "$PROJECT_ID" --limit 5 --format='value(status.runningCount)')" \
    || { echo error; return 0; }
  awk '$1 ~ /^[1-9]/ {n++} END {print n+0}' <<< "$out"
}
sched_state() { gcloud scheduler jobs describe "$ORCH" --location "$REGION" --project "$PROJECT_ID" --format='value(state)'; }

resume() {
  say "▶ resume $ORCH (tools/ops/resume-orchestrator.sh, approvalRef $OWNER_APPROVAL_REF)"
  if OWNER_APPROVAL_REF="$OWNER_APPROVAL_REF" PROJECT_ID="$PROJECT_ID" REGION="$REGION" bash "$ROOT/tools/ops/resume-orchestrator.sh"; then
    [[ "$(sched_state)" == "ENABLED" ]] && return 0
  fi
  return 1
}

rollback_orch() {
  say "▶ Orchestrator rollback: previous image, env, commit label, service account and memory limit"
  local prev_image prev_commit prev_sa prev_mem
  prev_image="$(j "$STATE/orch-before.json" 'd["image"]')"
  prev_commit="$(j "$STATE/orch-before.json" 'd["commit"] or ""')"
  prev_sa="$(j "$STATE/orch-before.json" 'd["serviceAccount"] or ""')"
  prev_mem="$(j "$STATE/orch-before-describe.json" "(($C.get('resources') or {}).get('limits') or {}).get('memory') or ''")"
  if gcloud run jobs describe "$ORCH" --project "$PROJECT_ID" --region "$REGION" --format=json > "$STATE/orch-now-describe.json" \
     && python3 tools/deploy/job_env.py snapshot --describe "$STATE/orch-now-describe.json" --out "$STATE/orch-now.json" \
     && python3 tools/deploy/job_env.py compare --snapshot "$STATE/orch-now.json" --env "$STATE/orch-restore.yaml" --image "$prev_image" \
     && [[ "$(j "$STATE/orch-now.json" 'd["commit"] or ""')" == "$prev_commit" ]] \
     && [[ "$(j "$STATE/orch-now.json" 'd["serviceAccount"] or ""')" == "$prev_sa" ]] \
     && [[ "$(j "$STATE/orch-now-describe.json" "(($C.get('resources') or {}).get('limits') or {}).get('memory') or ''")" == "$prev_mem" ]]; then
    say "  the job still has its previous image, env, label, account and memory: nothing to roll back"
    return 0
  fi
  gcloud run jobs update "$ORCH" --project "$PROJECT_ID" --region "$REGION" --image "$prev_image" \
    ${prev_sa:+--service-account "$prev_sa"} ${prev_mem:+--memory "$prev_mem"} \
    --env-vars-file "$STATE/orch-restore.yaml" ${prev_commit:+--update-labels "commit=$prev_commit"} --quiet || return 1
  gcloud run jobs describe "$ORCH" --project "$PROJECT_ID" --region "$REGION" --format=json > "$STATE/orch-now-describe.json" || return 1
  python3 tools/deploy/job_env.py snapshot --describe "$STATE/orch-now-describe.json" --out "$STATE/orch-now.json" || return 1
  python3 tools/deploy/job_env.py compare --snapshot "$STATE/orch-now.json" --env "$STATE/orch-restore.yaml" --image "$prev_image" || return 1
  [[ "$(j "$STATE/orch-now-describe.json" "(($C.get('resources') or {}).get('limits') or {}).get('memory') or ''")" == "$prev_mem" ]] || return 1
  say "  ROLLED BACK: the Orchestrator is on its previous image ($prev_commit) with memory ${prev_mem:-unset}"
  note "Orchestrator: ROLLED BACK to $prev_commit"
}

rollback_pub() {   # previous image, account, env and commit label, then checked
  gcloud run jobs update "$PUB" --region "$REGION" --project "$PROJECT_ID" --image "$PUB_IMAGE" ${PUB_SA:+--service-account "$PUB_SA"} \
    --env-vars-file "$STATE/pub-restore.yaml" ${PUB_COMMIT:+--update-labels "commit=$PUB_COMMIT"} --quiet || return 1
  gcloud run jobs describe "$PUB" --region "$REGION" --project "$PROJECT_ID" --format=json > "$STATE/pub-now-describe.json" || return 1
  python3 tools/deploy/job_env.py snapshot --describe "$STATE/pub-now-describe.json" --out "$STATE/pub-now.json" || return 1
  python3 tools/deploy/job_env.py compare --snapshot "$STATE/pub-now.json" --env "$STATE/pub-restore.yaml" --image "$PUB_IMAGE" || return 1
  [[ "$(j "$STATE/pub-now.json" 'd["serviceAccount"] or ""')" == "$PUB_SA" ]]
}

# cycle_verdict SINCE: the first real (:50) cycle created after SINCE -> "WAIT ..." | "UNKNOWN ..." | "FAIL ..." | "HIGH ..." | "OK ..."
cycle_verdict() {
  OPS_STATUS_ACCESS_TOKEN="$(gcloud auth print-access-token)" OPS_STATUS_PROJECT="$PROJECT_ID" OPS_STATUS_REGION="$REGION" \
    python3 - "$1" "$PEAK_LIMIT_MIB" <<'EOF'
import os, re, sys
sys.path.insert(0, "tools/deploy")
import ops_status as o
since = o._ts(sys.argv[1]); limit = float(sys.argv[2])
try:
    fetch = o.http_fetch(os.environ["OPS_STATUS_ACCESS_TOKEN"])
    rows = [r for r in o.read_executions(fetch, 10) if r["kind"] == "real" and (o._ts(r["created"]) or since) > since]
except o.Unreadable as e:
    print(f"WAIT executions not readable ({e})"); sys.exit(0)
if not rows:
    print("WAIT no real cycle since the resume yet"); sys.exit(0)
r = sorted(rows, key=lambda r: o._ts(r["created"]))[0]
if not r["done"]:
    print(f"WAIT {r['name']} is running"); sys.exit(0)
if not (r["succeeded"] >= 1 and not r["failed"] and not r["cancelled"]):
    print(f"FAIL {r['name']} did not succeed (succeeded {r['succeeded']}, failed {r['failed']}, cancelled {r['cancelled']})"); sys.exit(0)
try:
    phases = o.profile_rows([t for t, platform in o.read_execution_log(fetch, r) if not platform])
except o.Unreadable as e:
    print(f"UNKNOWN {r['name']} succeeded, but its log is not readable ({e})"); sys.exit(0)
pub = next((p for p in phases if p.split(" ", 1)[0] == "publication"), "")
m = re.search(r"\bcgroupPeakMiB=([0-9.]+)", pub)
if not m:
    print(f"UNKNOWN {r['name']} succeeded, but no publication cgroupPeakMiB line was found yet"); sys.exit(0)
peak = float(m.group(1))
print(f"{'OK' if peak < limit else 'HIGH'} {r['name']} succeeded; publication cgroupPeakMiB={peak:g} (limit {limit:g})")
EOF
}

summary() {
  echo
  echo "================ paste everything between the lines on Sector_Ops #51 ================"
  echo "Owner redeploy run (tools/ops/owner-redeploy.sh $SHA12 ${MODE}), finished $(date -u +%Y-%m-%dT%H:%MZ): $RESULT"
  [[ -n "$REASON" ]] && echo "Stopped because: $REASON"
  for s in "${SUMMARY[@]+"${SUMMARY[@]}"}"; do echo "- $s"; done
  echo "- scheduler $ORCH now: $(sched_state 2>/dev/null || echo 'not readable')"
  echo "- full log: $STATE/run.log (Cloud Shell)"
  echo "======================================================================================="
}

on_exit() {
  local rc=$?
  [[ "$BASHPID" == "$$" ]] || exit "$rc"   # a command substitution that inherited the trap: only the script itself recovers
  trap - EXIT
  trap '' INT TERM HUP PIPE   # recovery is never interrupted
  set +e
  [[ $rc -ne 0 && "$STAGE" != "preflight" && "$STAGE" != "done" ]] && say "recovering: do not interrupt"
  if [[ $rc -ne 0 ]]; then
    [[ -n "$REASON" ]] || REASON="a command failed (exit $rc) during the $STAGE step; see the lines above"
    case "$STAGE" in
      preflight)
        note "nothing was changed" ;;
      paused)
        note "the Orchestrator was not deployed"
        if resume; then note "scheduler resumed: cycles are running"; else note "RESUME FAILED. Paste: cd ~/Sector_Engine && OWNER_APPROVAL_REF='$OWNER_APPROVAL_REF' bash tools/ops/resume-orchestrator.sh"; fi ;;
      deploying|deployed)
        if [[ "$STAGE" == "deploying" ]]; then
          say "  waiting 60 s so an interrupted deploy settles before the rollback reads the job"; sleep 60
        fi
        if [[ "$(sched_state 2>/dev/null)" == "ENABLED" ]]; then
          note "the scheduler is already ENABLED (the resume got through), so the deployed Orchestrator was kept; check the next cycle"
        elif rollback_orch; then
          if resume; then note "scheduler resumed on the previous Orchestrator: cycles are running"; else note "RESUME FAILED. Paste: cd ~/Sector_Engine && OWNER_APPROVAL_REF='$OWNER_APPROVAL_REF' bash tools/ops/resume-orchestrator.sh"; fi
        else
          note "ROLLBACK FAILED: the scheduler is still PAUSED. Post this log on #51; do not resume until a session has read it"
        fi ;;
      resumed)
        note "cycles are running on the new Orchestrator; the Publisher was not touched" ;;
      publisher)
        note "cycles are running on the new Orchestrator; the Publisher deploy stopped part-way"
        if rollback_pub; then note "Publisher: ROLLED BACK to $PUB_COMMIT"; else note "Publisher ROLLBACK FAILED. Paste: cd ~/Sector_Engine && gcloud run jobs update $PUB --region $REGION --project $PROJECT_ID --image '$PUB_IMAGE' --service-account '$PUB_SA' --env-vars-file '$STATE/pub-restore.yaml' --update-labels commit=$PUB_COMMIT"; fi ;;
    esac
  fi
  summary
  exec 1>&- 2>&-                 # let tee finish writing the log before the script returns
  wait "$TEE_PID" 2>/dev/null
  exit "$rc"
}
trap on_exit EXIT
trap '[[ "$BASHPID" == "$$" ]] || exit 130; REASON="interrupted (or the terminal closed)"; exit 130' INT TERM HUP PIPE

say "owner-redeploy $SHA12 ($MODE). State and log: $STATE"

# ---- 0. preflight (read-only) -------------------------------------------------------------------------------------------------------
say "▶ 0. preflight (read-only)"
for t in gcloud python3 git awk; do command -v "$t" >/dev/null || stop "$t is not installed"; done
[[ "$(git rev-parse HEAD)" == "$SHA" ]] || stop "the checkout is $(git rev-parse --short=12 HEAD), not $SHA12: run git fetch -q origin && git checkout -q $SHA first"
git fetch -q origin main || stop "git fetch origin main failed"
git merge-base --is-ancestor "$SHA" origin/main || stop "$SHA12 is not on main"
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || stop "the checkout has uncommitted changes (git status): the deploy stages files from it"
[[ -n "$(gcloud config get-value account 2>/dev/null)" ]] || stop "gcloud has no active account: run gcloud auth login"

OPS_STATUS_ACCESS_TOKEN="$(gcloud auth print-access-token)" OPS_STATUS_PROJECT="$PROJECT_ID" OPS_STATUS_REGION="$REGION" \
  python3 tools/deploy/ops_status.py gate --max-cycle-age-hours 2 \
  || stop "the cycle gate refused (newest real cycle not successful within 2 h, or the watchdog latch is not clear)"

gcloud run jobs describe "$PUB" --region "$REGION" --project "$PROJECT_ID" --format=json > "$STATE/pub-before-describe.json"
PUB_COMMIT="$(j "$STATE/pub-before-describe.json" '(d["metadata"].get("labels") or {}).get("commit","")')"
PUB_IMAGE="$(j "$STATE/pub-before-describe.json" "${C}['image']")"
PUB_ARGS="$(j "$STATE/pub-before-describe.json" "' '.join($C.get('args') or [])")"
PUB_MEM="$(j "$STATE/pub-before-describe.json" "(($C.get('resources') or {}).get('limits') or {}).get('memory') or ''")"
PUB_BUCKET="$(j "$STATE/pub-before-describe.json" "next((e.get('value','') for e in $C.get('env') or [] if e.get('name')=='PUBLICATION_ARTIFACT_BUCKET'), '')")"
PUB_SA="$(j "$STATE/pub-before-describe.json" 'd["spec"]["template"]["spec"]["template"]["spec"].get("serviceAccountName") or ""')"
PUB_SWITCHES="$(j "$STATE/pub-before-describe.json" "','.join(sorted(e['name']+'='+('(set)' if e['name'].endswith('_LIST') else str(e.get('value',''))) for e in $C.get('env') or [] if e.get('name','').startswith('PUBLISHER_CUSTOMER')))")"
say "  Publisher before: commit $PUB_COMMIT, args '$PUB_ARGS', memory $PUB_MEM, switches ${PUB_SWITCHES:-none}"
DO_PUB=1
PUB_SKIP=""
if [[ "$PUB_COMMIT" == "$SHA12" ]]; then DO_PUB=0; PUB_SKIP="already on $SHA12"
elif [[ "$PUB_ARGS" != "$WANT_PUB_ARGS" ]]; then DO_PUB=0; PUB_SKIP="its args are '$PUB_ARGS', not '$WANT_PUB_ARGS'"
elif [[ "$PUB_MEM" != "$WANT_PUB_MEMORY" ]]; then DO_PUB=0; PUB_SKIP="its memory is $PUB_MEM; its deploy script would set $WANT_PUB_MEMORY"
elif [[ -z "$PUB_BUCKET" ]]; then DO_PUB=0; PUB_SKIP="it has no PUBLICATION_ARTIFACT_BUCKET"
elif [[ "${PUB_SA%%@*}" != "sector-publisher" ]]; then DO_PUB=0; PUB_SKIP="it runs as '${PUB_SA%%@*}'; its deploy script would set sector-publisher"
fi
if python3 tools/deploy/job_env.py snapshot --describe "$STATE/pub-before-describe.json" --out "$STATE/pub-before.json" \
   && python3 tools/deploy/job_env.py restore --snapshot "$STATE/pub-before.json" --out "$STATE/pub-restore.yaml"; then :; else
  DO_PUB=0; PUB_SKIP="its configuration cannot be recorded for an undo"
fi
[[ "$DO_PUB" == "1" ]] && say "  Publisher: will be deployed in step 5" || say "  Publisher: will NOT be deployed ($PUB_SKIP)"

if [[ "$MODE" == "all" ]]; then
  s="$(sched_state)"
  [[ "$s" == "ENABLED" ]] || stop "the scheduler is $s, not ENABLED: someone paused it; find out why before redeploying"
  python3 - "$OWNER_APPROVAL_REF" <<'EOF' || stop "the execution control is not ENABLED with approvalRef $OWNER_APPROVAL_REF, so the resume in step 3 would refuse"
import json, os, subprocess, sys, urllib.request
tok = subprocess.run(["gcloud", "auth", "print-access-token"], capture_output=True, text=True, check=True).stdout.strip()
base = os.environ.get("BRAIN_RTDB_URL") or "https://sector-brain.firebaseio.com"
raw = json.loads(urllib.request.urlopen(urllib.request.Request(f"{base}/control/executionControlV1.json",
                 headers={"Authorization": f"Bearer {tok}"}), timeout=20).read() or b"null")
ok = isinstance(raw, dict) and raw.get("schema") == "brain-execution-control-v1" and raw.get("state") == "ENABLED" and raw.get("approvalRef") == sys.argv[1]
print("   execution control:", (raw or {}).get("state"), "approvalRef", (raw or {}).get("approvalRef"))
sys.exit(0 if ok else 1)
EOF
  CLOUDSDK_CORE_PROJECT="$PROJECT_ID" REGION="$REGION" python3 jobs/brain-orchestrator/check_preproduction_schedules.py \
    || stop "the schedule audit failed, so the resume in step 3 would refuse"
  gcloud run jobs describe "$ORCH" --region "$REGION" --project "$PROJECT_ID" --format=json > "$STATE/orch-before-describe.json"
  python3 tools/deploy/job_env.py snapshot --describe "$STATE/orch-before-describe.json" --out "$STATE/orch-before.json"
  python3 tools/deploy/job_env.py restore --snapshot "$STATE/orch-before.json" --out "$STATE/orch-restore.yaml"
  ORCH_COMMIT="$(j "$STATE/orch-before.json" 'd["commit"] or ""')"
  ORCH_SA="$(j "$STATE/orch-before.json" 'd["serviceAccount"] or ""')"
  ORCH_MEM="$(j "$STATE/orch-before.json" 'd.get("memory") or ""')"
  PROJ="$(j "$STATE/orch-before.json" 'd["env"].get("CONDITIONS_SOURCES_PROJECTION", "")')"
  say "  Orchestrator before: commit $ORCH_COMMIT, memory $ORCH_MEM, CONDITIONS_SOURCES_PROJECTION=$PROJ"
  [[ "$ORCH_COMMIT" != "$SHA12" ]] || stop "the Orchestrator is already on $SHA12; for the Publisher alone use --publisher-only"
  [[ "${ORCH_SA%%@*}" == "brain-orchestrator" ]] || stop "the Orchestrator runs as ${ORCH_SA%%@*}, not brain-orchestrator"
  [[ "$ORCH_MEM" == "$WANT_ORCH_MEMORY" ]] || stop "the Orchestrator's memory is '$ORCH_MEM', not $WANT_ORCH_MEMORY"
  [[ "$PROJ" == "0" || "$PROJ" == "1" ]] || stop "CONDITIONS_SOURCES_PROJECTION is '$PROJ', not 0 or 1"
  note "preflight passed: Orchestrator $ORCH_COMMIT -> $SHA12, Publisher $PUB_COMMIT -> $([[ $DO_PUB == 1 ]] && echo "$SHA12" || echo "unchanged ($PUB_SKIP)")"

  # Start just after a cycle has begun rather than just before one, so at most one hourly cycle is missed.
  m=$((10#$(date -u +%M)))
  if [[ "${SKIP_MINUTE_WAIT:-0}" != "1" ]] && (( m >= 38 && m < 52 )); then   # SKIP_MINUTE_WAIT: tests only
    say "  it is :$(printf %02d "$m"): waiting until :52 so the :50 cycle starts before the pause"
    sleep $(( (52 - m) * 60 ))
  fi

  # ---- 1. pause ---------------------------------------------------------------------------------------------------------------------
  say "▶ 1. pause $ORCH"
  STAGE="paused"
  gcloud scheduler jobs pause "$ORCH" --location "$REGION" --project "$PROJECT_ID" --quiet >/dev/null
  [[ "$(sched_state)" == "PAUSED" ]] || stop "the scheduler did not report PAUSED"
  for i in $(seq 1 40); do
    [[ "$(running_count "$ORCH")" == "0" ]] && break
    (( i == 40 )) && stop "a cycle was still running after 40 minutes"
    say "  a cycle is running; waiting (check $i of 40)"
    sleep 60
  done
  note "paused at $(date -u +%H:%MZ)"

  # ---- 2. Orchestrator deploy, checks, dry cycle --------------------------------------------------------------------------------------
  say "▶ 2. deploy the Orchestrator ($SHA12; env, args and memory carried; projection $PROJ)"
  STAGE="deploying"
  env -u WIND_MEASUREMENTS -u PUBLICATION_COORDINATION -u PUBLICATION_HANDOFF -u RUNNER_LEASES -u SI_ARTIFACT_JOB \
      -u PUBLICATION_ARTIFACT_BUCKET -u RTDB_URL -u ENGINE_URL -u LAKE_BRAIN_ARCHIVE -u BIOLOGY_BUCKET -u ORCH_ARGS -u IMAGE \
      -u CARRY_IMAGE -u DRY_RUN -u ALLOW_SA_SWITCH -u ALLOW_BACKWARD_LINEAGE -u ALLOW_STALE_SCORES -u SA_NAME -u JOB \
      SKIP_IAM=1 SKIP_SCHEDULER_DEFINITION=1 CARRY_ENV=1 CONDITIONS_SOURCES_PROJECTION="$PROJ" PROJECT_ID="$PROJECT_ID" REGION="$REGION" \
      bash jobs/brain-orchestrator/deploy-job.sh || stop "deploy-job.sh failed"
  STAGE="deployed"                                  # deploy-job.sh returned: no settle wait needed before a rollback
  gcloud run jobs describe "$ORCH" --project "$PROJECT_ID" --region "$REGION" --format=json > "$STATE/orch-after-describe.json"
  python3 tools/deploy/job_env.py snapshot --describe "$STATE/orch-after-describe.json" --out "$STATE/orch-after.json"
  python3 tools/deploy/job_env.py carry --snapshot "$STATE/orch-before.json" --projection "$PROJ" \
    --deployment-version "brain-orchestrator@$SHA12" --out "$STATE/orch-expected.yaml"
  python3 tools/deploy/job_env.py compare --snapshot "$STATE/orch-after.json" --env "$STATE/orch-expected.yaml" \
    || stop "the deployed job's env is not exactly the carried env"
  python3 - "$STATE/orch-before.json" "$STATE/orch-after.json" "$SHA12" <<'EOF' || stop "the deployed job is not as intended (see above)"
import json, sys
b, a = (json.load(open(p)) for p in sys.argv[1:3])
bad = []
if a["image"] == b["image"]: bad.append("the image did not change")
if a["args"] != b["args"]: bad.append(f"args changed: {b['args']} -> {a['args']}")
if a["serviceAccount"] != b["serviceAccount"]: bad.append("the service account changed")
if a["commit"] != sys.argv[3]: bad.append(f"commit label {a['commit']!r}, want {sys.argv[3]!r}")
if a.get("memory") != b.get("memory"): bad.append(f"memory changed: {b.get('memory')!r} -> {a.get('memory')!r}")
for x in bad: print("  ✗", x)
print("  image, args, account, commit label and memory as intended" if not bad else "")
sys.exit(1 if bad else 0)
EOF
  say "  dry cycle (gcloud run jobs execute $ORCH --args=--dry-run --wait)"
  gcloud run jobs execute "$ORCH" --project "$PROJECT_ID" --region "$REGION" --args=--dry-run --wait --format=json > "$STATE/orch-dry.json" \
    || stop "the dry cycle on the new Orchestrator failed"
  j "$STATE/orch-dry.json" '"  dry cycle %s: succeeded %s, failed %s" % (d.get("metadata",{}).get("name","?"), (d.get("status") or {}).get("succeededCount",0), (d.get("status") or {}).get("failedCount",0))'
  [[ "$(j "$STATE/orch-dry.json" 'int(int((d.get("status") or {}).get("succeededCount") or 0) >= 1 and int((d.get("status") or {}).get("failedCount") or 0) + int((d.get("status") or {}).get("cancelledCount") or 0) == 0)')" == "1" ]] \
    || stop "the dry cycle on the new Orchestrator did not succeed"
  note "Orchestrator deployed: $SHA12 at $ORCH_MEM, dry cycle $(j "$STATE/orch-dry.json" 'd.get("metadata",{}).get("name","?")') succeeded"

  # ---- 3. resume --------------------------------------------------------------------------------------------------------------------
  say "▶ 3. resume"
  resume || stop "the resume did not complete"
  STAGE="resumed"
  RESUMED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"     # after the resume: no scheduled cycle can start before it
  printf '%s\n' "$RESUMED_AT" > "$RESUMED_FILE"
  note "resumed at ${RESUMED_AT:11:5}Z"
else
  # --publisher-only: the Orchestrator must already be on this commit, resumed by a full run of this script
  oc="$(gcloud run jobs describe "$ORCH" --region "$REGION" --project "$PROJECT_ID" --format='value(metadata.labels.commit)')"
  [[ "$oc" == "$SHA12" ]] || stop "the Orchestrator is on $oc, not $SHA12: run without --publisher-only"
  [[ "$(sched_state)" == "ENABLED" ]] || stop "the scheduler is not ENABLED"
  [[ -s "$RESUMED_FILE" ]] || stop "no record of a full run of this script for $SHA12 ($RESUMED_FILE), so the first cycle on it cannot be found"
  RESUMED_AT="$(cat "$RESUMED_FILE")"
  [[ "$RESUMED_AT" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || stop "$RESUMED_FILE does not hold a time"
  STAGE="resumed"
fi

# ---- 4. first real cycle on the new Orchestrator (both modes) ---------------------------------------------------------------------------
say "▶ 4. the first real (:50) cycle after the resume at ${RESUMED_AT:11:5}Z (waiting up to $CYCLE_WAIT_MIN minutes; output every few minutes)"
verdict=""
for i in $(seq 1 "$CYCLE_WAIT_MIN"); do
  verdict="$(cycle_verdict "$RESUMED_AT")" || verdict="WAIT status check failed"
  case "$verdict" in
    OK*|HIGH*|FAIL*) break ;;
    UNKNOWN*) (( i % 3 == 0 )) && say "  $verdict" ;;   # the log can lag the execution by a minute or two
    *) (( i % 5 == 1 )) && say "  $verdict" ;;
  esac
  sleep 60
done
say "  $verdict"
case "$verdict" in
  OK*) note "first real cycle: ${verdict#OK }" ;;
  HIGH*) note "first real cycle: ${verdict#HIGH }"; stop "the publication peak is not below $PEAK_LIMIT_MIB MiB, so the memory fix is not proven; the Publisher was not deployed" ;;
  FAIL*) note "first real cycle: ${verdict#FAIL }"; stop "the first real cycle on the new Orchestrator failed; the Publisher was not deployed" ;;
  *) stop "no verdict on the first real cycle within $CYCLE_WAIT_MIN minutes ($verdict); the Publisher was not deployed. Run again later with --publisher-only" ;;
esac

# ---- 5. Publisher --------------------------------------------------------------------------------------------------------------------
if [[ "$DO_PUB" != "1" ]]; then
  note "Publisher: not deployed ($PUB_SKIP)"
else
  say "▶ 5. deploy the Publisher (live) between :10 and :35 with no Publisher run active"
  for i in $(seq 1 70); do
    m=$((10#$(date -u +%M)))
    if (( m >= 10 && m <= 35 )) && [[ "$(running_count "$PUB")" == "0" ]]; then break; fi
    (( i == 70 )) && stop "no quiet window for the Publisher deploy within 70 minutes; run again with --publisher-only"
    (( i % 10 == 1 )) && say "  waiting for the window (now :$(printf %02d "$m"))"
    sleep 60
  done
  STAGE="publisher"                                 # from here any failure puts the Publisher back (on_exit)
  env -u PUBLISHER_CUSTOMER_LAKE_LEVEL -u PUBLISHER_CUSTOMER_CLARITY -u PUBLISHER_CUSTOMER_WATER_TEMP -u PUBLISHER_CUSTOMER_INTELLIGENCE -u PUBLISHER_CUSTOMER_FISH -u PUBLISHER_CUSTOMER_FISH_LIST -u JOB -u SA_NAME -u MAX_ARTIFACTS \
      MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY=yes PUBLISHER_MODE=live PUBLICATION_ARTIFACT_BUCKET="$PUB_BUCKET" \
      PROJECT_ID="$PROJECT_ID" REGION="$REGION" bash jobs/brain-publisher/deploy-job.sh || stop "the Publisher's deploy-job.sh failed"
  gcloud run jobs describe "$PUB" --region "$REGION" --project "$PROJECT_ID" --format=json > "$STATE/pub-after-describe.json"
  python3 tools/deploy/job_env.py snapshot --describe "$STATE/pub-after-describe.json" --out "$STATE/pub-after.json"
  python3 - "$STATE/pub-before.json" "$STATE/pub-after.json" "$SHA12" "$WANT_PUB_ARGS" <<'EOF' || stop "the deployed Publisher is not as intended (see above)"
import json, sys
b, a = (json.load(open(p)) for p in sys.argv[1:3])
sha12, want_args = sys.argv[3], sys.argv[4].split()
bad = []
if a["commit"] != sha12: bad.append(f"commit label {a['commit']!r}, want {sha12!r}")
if a["args"] != want_args: bad.append(f"args {a['args']}, want {want_args}")
if a.get("memory") != b.get("memory"): bad.append(f"memory changed: {b.get('memory')!r} -> {a.get('memory')!r}")
if a["serviceAccount"] != b["serviceAccount"]: bad.append("the service account changed")
if a["image"] == b["image"]: bad.append("the image did not change")
# deploy-job.sh clears an empty list location instead of carrying it, so an empty one before is the same as none after
be = {k: v for k, v in b["env"].items() if k != "DEPLOYMENT_VERSION" and not (k == "PUBLISHER_CUSTOMER_FISH_LIST" and v == "")}
ae = {k: v for k, v in a["env"].items() if k != "DEPLOYMENT_VERSION"}
for k in sorted(set(be) | set(ae)):
    if be.get(k) != ae.get(k):
        bad.append(f"env {k} changed" if k in be and k in ae else f"env {k} {'dropped' if k in be else 'added'}")
if a["env"].get("DEPLOYMENT_VERSION") != f"brain-publisher@{sha12}": bad.append("DEPLOYMENT_VERSION does not name the commit")
for x in bad: print("  ✗", x)
print("  commit, args, memory, account and every other env value as intended" if not bad else "")
sys.exit(1 if bad else 0)
EOF
  note "Publisher deployed: $SHA12, live, switches unchanged (${PUB_SWITCHES:-none}). Its first run comes with the next :50 cycle"
fi

STAGE="done"
RESULT="DONE"
note "next, for a session: the approved Engine deploy (USGS switches in shadow, NBM wind nights 2-7; Owner approval 7935890486)"
