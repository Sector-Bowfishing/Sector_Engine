#!/usr/bin/env bash
#
# brain-publisher: the recurring central Publisher job (Cortex 3.1 PL-19, FD-15). PREPARED 2026-10-31; deploying needs Michael's explicit go
# (Sector_Ops 19) and this script refuses without MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY=yes.
#
#   job        $JOB: Cloud Run Job, one task, one bounded pass per execution (publish_job.py). NO scheduler: brain-orchestrator starts it (PL-15).
#   account    $SA: the Publisher identity. It must already exist with its approved grants; this script creates no identity and binds no role
#              (the identity split is its own approved step with a tested denial, Sector_Ops 19).
#   mode       PUBLISHER_MODE=dry-run (default): the identical preparation, nothing written. PUBLISHER_MODE=live passes --live and needs its own approval.
#
#   ./deploy-job.sh --stage-only DIR   assemble the build context into DIR and exit (no gcloud; used by tests and review)
#
set -euo pipefail
JOB_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$JOB_DIR/../.." && pwd)"
CUTOVER="$REPO_ROOT/jobs/brain-orchestrator/publication-cutover.json"      # the ONE reviewed cutover document; the Orchestrator image stages the same file
if [[ "${1:-}" == "--stage-only" && -n "${STAGE_ONLY_CUTOVER:-}" ]]; then CUTOVER="$STAGE_ONLY_CUTOVER"; fi   # tests and review only; a deploy always uses the reviewed file

stage_context() {
  local dest="$1"
  mkdir -p "$dest/releases"
  cp "$JOB_DIR/Dockerfile" "$JOB_DIR/publish_job.py" "$dest/"
  cp "$CUTOVER" "$dest/publication-cutover.json"
  cp -R "$REPO_ROOT/jobs/brain_platform/sector_brain_platform" "$dest/sector_brain_platform"
  # each CENTRAL Brain's packaged knowledge release (knowledge-release.json + the files it lists), under releases/<brainId>/
  python3 - "$CUTOVER" "$REPO_ROOT" "$dest/releases" <<'PY'
import json, os, shutil, sys
cut, root, out = sys.argv[1], sys.argv[2], sys.argv[3]
central = [b for b, e in json.load(open(cut))["brains"].items() if e.get("state") == "CENTRAL"]
dirs = {}
for d in sorted(os.listdir(os.path.join(root, "brains"))):
    p = os.path.join(root, "brains", d, "brain.json")
    if os.path.exists(p):
        dirs[json.load(open(p))["brainId"]] = os.path.join(root, "brains", d, "runtime")
for b in central:
    rel = os.path.join(dirs[b], "knowledge-release.json")
    if not os.path.exists(rel):
        sys.exit(f"{b} is CENTRAL but has no packaged knowledge release")
    os.makedirs(os.path.join(out, b))
    shutil.copy(rel, os.path.join(out, b))
    for f in json.load(open(rel))["files"]:
        dst = os.path.join(out, b, f["path"])
        os.makedirs(os.path.dirname(dst), exist_ok=True)          # Swift Brains list files in subfolders (LakeBrain/..., WaterTemperatureBrain/...)
        shutil.copy(os.path.join(dirs[b], f["path"]), dst)
PY
  find "$dest" -name __pycache__ -type d -prune -exec rm -rf {} +
}
if [[ "${1:-}" == "--stage-only" ]]; then
  stage_context "${2:?--stage-only needs a destination directory}"
  echo "staged brain-publisher build context -> $2"
  exit 0
fi
if [[ "${MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY:-}" != "yes" ]]; then
  echo "Refusing: set MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY=yes only after Michael approves the brain-publisher deploy (Sector_Ops 19)." >&2
  exit 2
fi

PROJECT_ID="${PROJECT_ID:-sector-9393c}"
REGION="${REGION:-us-central1}"
JOB="${JOB:-brain-publisher}"
SA_NAME="${SA_NAME:-sector-publisher}"
SA="$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
ARTIFACT_BUCKET="${PUBLICATION_ARTIFACT_BUCKET:?set PUBLICATION_ARTIFACT_BUCKET to the private artifact bucket}"
PUBLISHER_MODE="${PUBLISHER_MODE:-dry-run}"
[[ "$PUBLISHER_MODE" == "dry-run" || "$PUBLISHER_MODE" == "live" ]] || { echo "PUBLISHER_MODE must be dry-run or live" >&2; exit 2; }
ARGS="--max-artifacts;${MAX_ARTIFACTS:-4}"
[[ "$PUBLISHER_MODE" == "live" ]] && ARGS="$ARGS;--live"
COMMIT="$(git -C "$REPO_ROOT" rev-parse --short=12 HEAD)"
# CUSTOMER-lane copy switches (publisher_live/customer_lane.py): passed through ONLY when set here, and only as 0 or 1. Unset = not
# configured = the job never reads or writes customer/ (the default). 1 = on (needs the owner's flip); 0 = off, withdrawing any stored copy once.
# A switch already set on the live job is carried when not passed (below), so once set it stays 0 or 1; "unset" is only for a job that never had it.
CUSTOMER_ENV=""
for v in PUBLISHER_CUSTOMER_LAKE_LEVEL PUBLISHER_CUSTOMER_CLARITY PUBLISHER_CUSTOMER_WATER_TEMP PUBLISHER_CUSTOMER_INTELLIGENCE PUBLISHER_CUSTOMER_FISH; do
  [[ -z "${!v+x}" ]] && continue
  [[ "${!v}" == "0" || "${!v}" == "1" ]] || { echo "$v must be 0 or 1 (or unset)" >&2; exit 2; }
  CUSTOMER_ENV="$CUSTOMER_ENV,$v=${!v}"
done
# Where the private lake-fish list is (publisher_live/customer_fish.py). A location, not a switch; carried like the switches,
# never printed (it is private), and passed as an empty value to clear it.
show() { printf '%s' "${1#,}" | sed -E 's#(PUBLISHER_CUSTOMER_FISH_LIST=)[^,]*#\1(set)#'; }
CLEARED=""
[[ -n "${PUBLISHER_CUSTOMER_FISH_LIST+x}" && -z "$PUBLISHER_CUSTOMER_FISH_LIST" ]] && CLEARED=",PUBLISHER_CUSTOMER_FISH_LIST"
if [[ -n "${PUBLISHER_CUSTOMER_FISH_LIST:-}" ]]; then
  [[ "$PUBLISHER_CUSTOMER_FISH_LIST" =~ ^gs://[a-z0-9][a-z0-9._-]+/[A-Za-z0-9._/-]+$ ]] || { echo "PUBLISHER_CUSTOMER_FISH_LIST must be gs://<bucket>/<object>" >&2; exit 2; }
  CUSTOMER_ENV="$CUSTOMER_ENV,PUBLISHER_CUSTOMER_FISH_LIST=$PUBLISHER_CUSTOMER_FISH_LIST"
fi

gcloud iam service-accounts describe "$SA" --project "$PROJECT_ID" >/dev/null || { echo "service account $SA missing (create it in the approved identity step)" >&2; exit 2; }

# Carry (Sector_Ops #51, comment 6895061367): --set-env-vars replaces the job's whole env list, so a redeploy made for another reason
# (Water Temp, Sector Intelligence, Wind, Lake B6) would silently turn an enabled CUSTOMER lane off. A switch already set on the live job
# is therefore KEPT, with its live value, when this deploy does not pass it. A switch passed here (0 or 1) always wins. No live job yet =
# nothing to carry; any other describe error stops the deploy.
DESC_ERR="$(mktemp)"
trap 'rm -f "$DESC_ERR"' EXIT
if LIVE_DESC="$(gcloud run jobs describe "$JOB" --project "$PROJECT_ID" --region "$REGION" --format=json 2>"$DESC_ERR")"; then
  CARRIED="$(printf '%s' "$LIVE_DESC" | python3 -c '
import json, re, sys
passed = set(sys.argv[1].split(",")) - {""}
c = json.load(sys.stdin)["spec"]["template"]["spec"]["template"]["spec"]["containers"][0]
env = {e["name"]: e["value"] if "value" in e else (None if "valueFrom" in e else "") for e in c.get("env", [])}   # gcloud omits an empty value
out = ""
for k in ("PUBLISHER_CUSTOMER_LAKE_LEVEL", "PUBLISHER_CUSTOMER_CLARITY", "PUBLISHER_CUSTOMER_WATER_TEMP", "PUBLISHER_CUSTOMER_INTELLIGENCE", "PUBLISHER_CUSTOMER_FISH"):
    if k in env and k not in passed:
        if env[k] not in ("0", "1"):
            sys.exit(f"the live job has {k}={env[k]!r}; pass {k}=0 or {k}=1 explicitly")
        out += f",{k}={env[k]}"
k = "PUBLISHER_CUSTOMER_FISH_LIST"
if env.get(k) != "" and k in env and k not in passed:
    if not re.fullmatch(r"gs://[a-z0-9][a-z0-9._-]+/[A-Za-z0-9._/-]+", env[k] or ""):
        sys.exit(f"the live job has a malformed {k}; pass it explicitly")
    out += f",{k}={env[k]}"
print(out)
' "$(echo "$CUSTOMER_ENV$CLEARED" | tr ',' '\n' | cut -d= -f1 | paste -sd, -)")" || { echo "cannot read the live job's customer switches" >&2; exit 2; }
  [[ -n "$CARRIED" ]] && echo "carried from the live job (not passed here): $(show "$CARRIED")"
  CUSTOMER_ENV="$CUSTOMER_ENV$CARRIED"
elif grep -qF "Cannot find job [$JOB]" "$DESC_ERR"; then       # only gcloud's job-missing message; a bad region/project or a missing gcloud refuses
  echo "no live $JOB job: no customer switches to carry"
else
  cat "$DESC_ERR" >&2; echo "cannot describe the live $JOB job; refusing to deploy without knowing its customer switches" >&2; exit 2
fi

echo "▶ job $JOB (mode $PUBLISHER_MODE; commit $COMMIT; customer copies: $(show "${CUSTOMER_ENV:-not configured}"))"
CONTEXT="$(mktemp -d)"
trap 'rm -rf "$CONTEXT" "$DESC_ERR"' EXIT
stage_context "$CONTEXT"
cd "$CONTEXT"
gcloud run jobs deploy "$JOB" --source . \
  --project "$PROJECT_ID" --region "$REGION" \
  --service-account "$SA" \
  --tasks 1 --max-retries 0 --cpu 1 --memory 1Gi --task-timeout 20m \
  --labels "commit=$COMMIT,mode=$PUBLISHER_MODE" \
  --args="^;^$ARGS" \
  --set-env-vars "BRAIN_TOKEN_MODE=metadata,BRAIN_RTDB_URL=https://sector-brain.firebaseio.com,PUBLICATION_ARTIFACT_BUCKET=$ARTIFACT_BUCKET,DEPLOYMENT_VERSION=brain-publisher@$COMMIT$CUSTOMER_ENV"

echo
echo "✅ deployed (no scheduler: brain-orchestrator starts it). Admin run (needs its own approval): gcloud run jobs execute $JOB --project $PROJECT_ID --region $REGION --args=--admin-ref,<approval> --wait"
echo "   rollback: gcloud run jobs delete $JOB --region $REGION (or redeploy the previous commit); the Publisher's history and heads are never rewritten by a rollback of this job"
