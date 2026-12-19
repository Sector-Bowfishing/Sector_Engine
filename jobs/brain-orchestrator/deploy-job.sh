#!/usr/bin/env bash
#
# brain-orchestrator: the hourly scale-to-zero executor (docs/brains/ORCHESTRATOR_DESIGN.md; cost work 2026-10-13).
# 1 vCPU / 1 Gi, single task, hourly Cloud Scheduler wake-up at :50 UTC (after wind-hourly at :05 and the
# TVA archive at :20, so a cycle sees the hour's Brain publishes).
#
# Service account (identity split, Sector_Ops #19, owner approval 2026-11-18): this job runs as its OWN account `brain-orchestrator`.
# The account and its grants are created by Michael's identity-split scripts (S7); this script never creates it and never falls back
# to the old shared `brain-writer` account: a missing account FAILS CLOSED. The Cloud Scheduler still calls the job as `brain-writer`
# (SCHEDULER_SA_NAME, decision (c) of 2026-11-18). The legacy grants below apply only to an explicit SA_NAME=brain-writer deploy:
#   roles/firebasedatabase.admin   project-wide (RTDB IAM is project-wide; the client refuses the app databases)
#   roles/run.viewer               read jobs / executions / services for /jobs
#   roles/cloudscheduler.viewer    read schedules for /jobs
#   roles/run.invoker              on jobs lake-brain and water-temp-brain only (job-level)
#   roles/storage.objectViewer     on gs://sector-biology-private (Biological bundle pointer / bundle)
#
#   ./deploy-job.sh                 stage, build, deploy, bind IAM, create/update the scheduler definition (always PAUSED)
#   DRY_RUN=1 ./deploy-job.sh       print the commands only
#
# Switches for a deployer without IAM-admin rights (.github/workflows/deploy-orchestrator.yml; docs/architecture/conditions/DEPLOY_WORKFLOWS_V1.md).
# Each is OFF unless set to 1; the default path above is unchanged.
#   SKIP_IAM=1                   create no service account and add no IAM binding (the bindings above must already exist)
#   SKIP_SCHEDULER_DEFINITION=1  do not create, update or pause the scheduler; only read its state (must already be PAUSED, else exit 1)
#   CARRY_ENV=1                  carry the job's CURRENT env forward (gcloud run jobs describe) and change only CONDITIONS_SOURCES_PROJECTION
#                                (plus DEPLOYMENT_VERSION when a new image is deployed). Without it the script's env list resets every other switch
#                                (RUNNER_LEASES, PUBLICATION_HANDOFF, ...) to the defaults above. The other switch variables are refused with it.
#                                The job's CURRENT memory limit is carried too (2026-12-19: a deploy reset the owner's 2Gi to 1Gi).
#   IMAGE=<registry>/<name>@sha256:<digest>  deploy that PREBUILT image (built from this commit's staged context elsewhere, e.g. the
#                                workflow's build job); no --source, no Cloud Build, no Docker here
#   IMAGE=<registry>/<name>:<tag>  build the staged context with local Docker, push it there, deploy it by digest (no --source, no Cloud Build)
#   CARRY_IMAGE=1                with CARRY_ENV=1: redeploy the job's CURRENT image (an env-only change; the commit label is kept)
set -euo pipefail
# Recorded before the defaults below: with CARRY_ENV=1 these switches would be silently ignored, so setting one is refused.
EXPLICIT_SWITCHES=""
for _v in WIND_MEASUREMENTS PUBLICATION_COORDINATION PUBLICATION_HANDOFF RUNNER_LEASES SI_ARTIFACT_JOB PUBLICATION_ARTIFACT_BUCKET RTDB_URL ENGINE_URL LAKE_BRAIN_ARCHIVE BIOLOGY_BUCKET; do
  [[ -n "${!_v+set}" ]] && EXPLICIT_SWITCHES="$EXPLICIT_SWITCHES $_v"
done
PROJECTION_SET="${CONDITIONS_SOURCES_PROJECTION+set}"
SKIP_IAM="${SKIP_IAM:-0}"
SKIP_SCHEDULER_DEFINITION="${SKIP_SCHEDULER_DEFINITION:-0}"
CARRY_ENV="${CARRY_ENV:-0}"
CARRY_IMAGE="${CARRY_IMAGE:-0}"
IMAGE="${IMAGE:-}"
for _v in SKIP_IAM SKIP_SCHEDULER_DEFINITION CARRY_ENV CARRY_IMAGE; do
  [[ "${!_v}" == "0" || "${!_v}" == "1" ]] || { echo "$_v must be 0 or 1"; exit 1; }
done
if [[ "$CARRY_ENV" == "1" && -n "$EXPLICIT_SWITCHES" ]]; then
  echo "CARRY_ENV=1 carries the job's current values: refusing explicitly set$EXPLICIT_SWITCHES (only CONDITIONS_SOURCES_PROJECTION changes)"; exit 1
fi
[[ "$CARRY_ENV" == "0" || -n "$PROJECTION_SET" ]] || { echo "CARRY_ENV=1 needs CONDITIONS_SOURCES_PROJECTION set explicitly (0 or 1)"; exit 1; }
[[ "$CARRY_IMAGE" == "0" || "$CARRY_ENV" == "1" ]] || { echo "CARRY_IMAGE=1 needs CARRY_ENV=1"; exit 1; }
[[ "$CARRY_IMAGE" == "0" || -z "$IMAGE" ]] || { echo "CARRY_IMAGE=1 and IMAGE are exclusive"; exit 1; }
[[ "$IMAGE" != *$'\n'* && "$IMAGE" != *" "* ]] || { echo "IMAGE: no whitespace"; exit 1; }
PROJECT_ID="${PROJECT_ID:-sector-9393c}"
REGION="${REGION:-us-central1}"
JOB="${JOB:-brain-orchestrator}"
SA_NAME="${SA_NAME:-brain-orchestrator}"
SA="$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
SCHEDULER_SA_NAME="${SCHEDULER_SA_NAME:-brain-writer}"        # the Cloud Scheduler's caller identity (unchanged by the identity split)
SCHEDULER_SA="$SCHEDULER_SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
CRON="${CRON:-50 * * * *}"
# Wind three measurements (wind-specialist-capability-v2, adopted 2026-10-19): OFF unless the deploy is approved with WIND_MEASUREMENTS=on.
WIND_MEASUREMENTS="${WIND_MEASUREMENTS:-off}"
[[ "$WIND_MEASUREMENTS" == "on" || "$WIND_MEASUREMENTS" == "off" ]] || { echo "WIND_MEASUREMENTS must be on or off"; exit 1; }
# Publication coordination (Cortex PL-19). OFF unless the deploy is approved with PUBLICATION_COORDINATION=on. Observation only: it reads sealed artifacts and keeps its own records under
# exports/orchestrator/ of the private artifact bucket; the live Publisher is never constructed by this job; every Brain stays on its direct writer unless a cutover document says otherwise.
PUBLICATION_COORDINATION="${PUBLICATION_COORDINATION:-off}"
[[ "$PUBLICATION_COORDINATION" == "on" || "$PUBLICATION_COORDINATION" == "off" ]] || { echo "PUBLICATION_COORDINATION must be on or off"; exit 1; }
PUBLICATION_ARTIFACT_BUCKET="${PUBLICATION_ARTIFACT_BUCKET:-sector-9393c-brain-artifacts}"
# Hybrid runner path (Sector_Ops #51 O5.1; O3 decision (b)). Both OFF unless the deploy is approved with the switch on.
#   PUBLICATION_HANDOFF=on  with PUBLICATION_COORDINATION=on: write create-only publication requests for CENTRAL Brains and start brain-publisher.
#   RUNNER_LEASES=on        honour runner-policy.json: a Brain whose primary is not the cloud is granted its runner's lease and never started in Cloud Run.
#                           EVERY cloud Brain's start then reads the lease store first: brain-writer needs its exports/runners/ grants (O5.2) before this is on.
PUBLICATION_HANDOFF="${PUBLICATION_HANDOFF:-off}"
[[ "$PUBLICATION_HANDOFF" == "on" || "$PUBLICATION_HANDOFF" == "off" ]] || { echo "PUBLICATION_HANDOFF must be on or off"; exit 1; }
[[ "$PUBLICATION_HANDOFF" == "off" || "$PUBLICATION_COORDINATION" == "on" ]] || { echo "PUBLICATION_HANDOFF=on needs PUBLICATION_COORDINATION=on"; exit 1; }
RUNNER_LEASES="${RUNNER_LEASES:-off}"
[[ "$RUNNER_LEASES" == "on" || "$RUNNER_LEASES" == "off" ]] || { echo "RUNNER_LEASES must be on or off"; exit 1; }
# Sector Intelligence as a lease-only artifact job (SI-A2, SECTOR_INTELLIGENCE_JOB_PLAN_V1). OFF unless the deploy is approved with SI_ARTIFACT_JOB=on.
#   on   the job environment gets SI_ARTIFACT_JOB=1: orchestrate.py runs Sector Intelligence only as a lease-only artifact job (needs RUNNER_LEASES=on).
#   off  (default) the variable is not set at all: the in-process Brain and the job's environment are exactly as before.
SI_ARTIFACT_JOB="${SI_ARTIFACT_JOB:-off}"
[[ "$SI_ARTIFACT_JOB" == "on" || "$SI_ARTIFACT_JOB" == "off" ]] || { echo "SI_ARTIFACT_JOB must be on or off"; exit 1; }
[[ "$SI_ARTIFACT_JOB" == "off" || "$RUNNER_LEASES" == "on" ]] || { echo "SI_ARTIFACT_JOB=on needs RUNNER_LEASES=on (the artifact job is lease-only)"; exit 1; }
# ORCH_ARGS: the job's container arguments, ';'-separated, from an allowlist. Unset (the default) = the deploy leaves the job's current arguments as they are.
# Set it to the empty string ("") to clear them. Example (hybrid, shadow lane off): ORCH_ARGS="--publish-engineering-status;--publish-health"
ORCH_ARGS_ALLOWED=(--publish-engineering-status --publish-health --run-shadow-lane)
ARGS_FLAG=()
if [[ -n "${ORCH_ARGS+set}" ]]; then
  [[ "$ORCH_ARGS" != *$'\n'* && "$ORCH_ARGS" != *$'\r'* ]] || { echo "ORCH_ARGS: no newlines"; exit 1; }
  if [[ -n "$ORCH_ARGS" ]]; then
    IFS=';' read -r -a _orch_args <<< "$ORCH_ARGS"
    _validated=""
    for x in "${_orch_args[@]}"; do
      ok=0; for y in "${ORCH_ARGS_ALLOWED[@]}"; do [[ "$x" == "$y" ]] && ok=1; done
      [[ "$ok" == "1" ]] || { echo "ORCH_ARGS: $x is not allowed (allowed: ${ORCH_ARGS_ALLOWED[*]})"; exit 1; }
      _validated="${_validated:+$_validated;}$x"
    done
    ARGS_FLAG=(--args="^;^$_validated")                          # built from the validated elements only
    echo "job arguments: $_validated"
  else
    ARGS_FLAG=(--args=)                                         # gcloud: an empty --args resets the arguments
    echo "job arguments: reset to none"
  fi
else
  echo "job arguments: unchanged (ORCH_ARGS unset)"
fi
RTDB_URL="${RTDB_URL:-https://sector-brain.firebaseio.com}"
ENGINE_URL="${ENGINE_URL:-https://sector-engine-e43utajroa-uc.a.run.app}"
# Sector Ops conditions-sources projection (Sector_Ops #53 spec §7): 0 (default, nothing probed or written) or 1. Turning it on is the owner's decision.
CONDITIONS_SOURCES_PROJECTION="${CONDITIONS_SOURCES_PROJECTION:-0}"
[[ "$CONDITIONS_SOURCES_PROJECTION" == "0" || "$CONDITIONS_SOURCES_PROJECTION" == "1" ]] || { echo "CONDITIONS_SOURCES_PROJECTION must be 0 or 1"; exit 1; }
LAKE_BRAIN_ARCHIVE="${LAKE_BRAIN_ARCHIVE:-gs://sector-lake-brain}"
BIOLOGY_BUCKET="${BIOLOGY_BUCKET:-sector-biology-private}"
run() { if [[ "${DRY_RUN:-0}" == "1" ]]; then echo "+ $*"; else "$@"; fi; }
cd "$(dirname "$0")"
ROOT="$(git rev-parse --show-toplevel)"
COMMIT="$(git rev-parse --short=12 HEAD)"
# SI_ARTIFACT_JOB guard (Sector_Ops #51, owner approval 2026-11-16): while this commit's cutover says sector-intelligence is CENTRAL, an
# explicit-env deploy must set SI_ARTIFACT_JOB=on, or Sector Intelligence quietly goes back in-process and bypasses the Publisher.
# (A CARRY_ENV=1 deploy is checked below, against the env it actually carries.)
if [[ "$CARRY_ENV" == "0" ]]; then
  python3 "$ROOT/tools/deploy/si_artifact_guard.py" --cutover publication-cutover.json --switch "$SI_ARTIFACT_JOB" || exit 1
fi

# Fail closed: the job's account must already exist. Never create it here, never fall back to another account.
if [[ "${DRY_RUN:-0}" != "1" ]] && ! gcloud iam service-accounts describe "$SA" --project "$PROJECT_ID" >/dev/null 2>&1; then
  echo "✗ service account $SA does not exist (or cannot be read): refusing to deploy. Create it with the identity-split scripts (Sector_Ops #19) first; this script never falls back to brain-writer."; exit 1
fi
# Live-identity guard (Sector_Ops #19 review): never move a job that still runs as the shared brain-writer account onto a new account
# by accident (a routine redeploy). The identity-split scripts switch it; set ALLOW_SA_SWITCH=1 only to do that switch on purpose.
# Fail closed: a describe error other than NOT_FOUND (the job's first deploy) stops the deploy; it is never read as "no account".
CUR_SA=""
if [[ "${DRY_RUN:-0}" != "1" ]]; then
  _sa_err="$(mktemp)"
  if ! CUR_SA="$(gcloud run jobs describe "$JOB" --project "$PROJECT_ID" --region "$REGION" --format='value(spec.template.spec.template.spec.serviceAccountName)' 2>"$_sa_err")"; then
    if grep -qiE 'NOT_FOUND|Cannot find job|could not be found|cannot be found|was not found' "$_sa_err"; then
      CUR_SA=""   # first deploy of this job: nothing to protect yet
    else
      echo "✗ cannot read which account $JOB runs as ($(tail -1 "$_sa_err")): refusing to deploy. The live-identity guard fails closed."; rm -f "$_sa_err"; exit 1
    fi
  fi
  rm -f "$_sa_err"
fi
if [[ "${DRY_RUN:-0}" != "1" && "$CUR_SA" == "brain-writer@$PROJECT_ID.iam.gserviceaccount.com" && "$SA" != "$CUR_SA" && "${ALLOW_SA_SWITCH:-0}" != "1" ]]; then
  echo "✗ $JOB still runs as brain-writer: refusing to move it to $SA_NAME on a routine deploy. Run the identity-split script (Sector_Ops #19), or set ALLOW_SA_SWITCH=1 to switch on purpose."; exit 1
fi
if [[ "$SKIP_IAM" == "1" ]]; then
  echo "▶ service account $SA_NAME: IAM SKIPPED (SKIP_IAM=1; the bindings listed above must already exist)"
elif [[ "$SA_NAME" != "brain-writer" ]]; then
  echo "▶ service account $SA_NAME: IAM owned by the identity-split scripts (Sector_Ops #19); this script adds no binding for it"
else
echo "▶ service account $SA (legacy shared account, explicit SA_NAME=brain-writer)"
for role in roles/firebasedatabase.admin roles/run.viewer roles/cloudscheduler.viewer; do
  run gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$SA" --role "$role" --condition=None --quiet
done
run gcloud storage buckets add-iam-policy-binding "gs://$BIOLOGY_BUCKET" --member "serviceAccount:$SA" --role roles/storage.objectViewer
for j in lake-brain water-temp-brain water-clarity-brain wind-hourly; do
  if gcloud run jobs describe "$j" --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    run gcloud run jobs add-iam-policy-binding "$j" --project "$PROJECT_ID" --region "$REGION" --member "serviceAccount:$SA" --role roles/run.invoker
  else
    echo "  (job $j not deployed yet — bind roles/run.invoker when it is: its brains/*/deploy/deploy-job.sh does it)"
  fi
done
fi

echo "▶ lineage preflight (the deployed commit must be an ancestor of HEAD; no durability protection may be removed)"
if ! python3 "$ROOT/jobs/brain-orchestrator/preflight_lineage.py" --job "$JOB"; then
  echo "  refusing to deploy: rebase/merge onto the deployed shared lineage first (docs/brains/platform/BRAIN_MIGRATION_CHECKLIST.md section 6); override only with a recorded decision: ALLOW_BACKWARD_LINEAGE=1"; exit 1
fi

echo "▶ stale-score guard (generated Brain score blocks must not be older than their Brain's branch)"
if ! python3 "$ROOT/jobs/brain-scores/check_score_artifacts.py"; then
  if [[ "${ALLOW_STALE_SCORES:-0}" == "1" ]]; then echo "  !! ALLOW_STALE_SCORES=1: deploying with a stale score artifact (record the decision)"; else echo "  refusing to deploy: carry the newer generated score block first (docs/brains/scoring/SCORE_ARTIFACT_DURABILITY.md)"; exit 1; fi
fi

echo "▶ stage the repo layout (commit $COMMIT)"
rm -rf stage && mkdir -p stage/jobs stage/docs/brains/scoring
cp -R "$ROOT/jobs/brain_platform" stage/jobs/brain_platform
# Fish Biological Capability V2 inputs for the scorer (fish_capability.attach_capability). Attached only when fish-capability-publication.json is ACTIVE.
mkdir -p stage/docs/brains/scoring/evidence
for f in fish-biological-capability-v2.json fish-capability-cohorts-v2.json fish-capability-publication.json; do cp "$ROOT/docs/brains/scoring/$f" stage/docs/brains/scoring/; done
cp "$ROOT/docs/brains/scoring/evidence/fish-capability-evidence.json" stage/docs/brains/scoring/evidence/
for d in biological-brain sector-intelligence-brain brain-scores brain-orchestrator; do
  mkdir -p "stage/jobs/$d"
  src="$ROOT/jobs/$d"
  [[ "$d" == "biological-brain" ]] && src="$ROOT/brains/fish/runtime"     # Fish Brain canonical home; staged under the legacy job layout the image expects
  [[ "$d" == "sector-intelligence-brain" ]] && src="$ROOT/brains/sector-intelligence/runtime"   # Sector Intelligence canonical home; same legacy layout
  cp "$src"/*.py "stage/jobs/$d/" 2>/dev/null || true
  [[ "$d" == "brain-orchestrator" && -f "$src/publication-cutover.json" ]] && cp "$src/publication-cutover.json" "stage/jobs/$d/"     # reviewed cutover document (DIRECT_WRITE unless listed)
  [[ -f "$src/catalog.json" ]] && cp "$src/catalog.json" "stage/jobs/$d/"
  [[ -f "$src/knowledge-release.json" ]] && cp "$src/knowledge-release.json" "stage/jobs/$d/"     # packaged knowledge release (verified on load)
  cp -R "$src/schemas" "stage/jobs/$d/" 2>/dev/null || true
  [[ "$d" == "biological-brain" && -d "$src/tools" ]] && cp -R "$src/tools" "stage/jobs/$d/" || true
done
cp "$ROOT/docs/brains/scoring/frozen-scores.json" stage/docs/brains/scoring/
# brain-health-v1 (control/healthV1) discovers declared dependencies from brains/*/brain.json and the platform registries / provider
# catalog (read-only inputs; no Brain runtime is staged). Without them the health plane reports declarations UNKNOWN, never invented.
for b in "$ROOT"/brains/*/; do
  [[ -f "$b/brain.json" ]] || continue
  mkdir -p "stage/brains/$(basename "$b")" && cp "$b/brain.json" "stage/brains/$(basename "$b")/"
  # brain-score-explanation-v1 links improvements to research gap ids/status (metadata only; the register holds no data).
  if [[ -f "$b/research/GAPS.json" ]]; then mkdir -p "stage/brains/$(basename "$b")/research" && cp "$b/research/GAPS.json" "stage/brains/$(basename "$b")/research/"; fi
done
# internal SHADOW lane (2026-10-22): Depth and Vegetation runtimes with their packaged CANDIDATE knowledge releases, run by shadow_run.py
# from brains/<dir>/runtime (their package bootstrap resolves the platform at ../../../jobs/brain_platform). Never their write path.
for b in depth vegetation; do cp -R "$ROOT/brains/$b/runtime" "stage/brains/$b/runtime"; done
mkdir -p stage/platform/registries/signals stage/providers
cp "$ROOT/platform/registries/signals/signals.json" stage/platform/registries/signals/
cp "$ROOT/providers/PROVIDERS.json" stage/providers/
# Wind measurements inputs (read by sector_brain_platform.wind_measurements only when WIND_MEASUREMENTS=on; metadata, no data)
mkdir -p stage/docs/brains/scoring/evidence
cp "$ROOT/docs/brains/scoring/wind-specialist-capability-v2.json" stage/docs/brains/scoring/
cp "$ROOT/docs/brains/scoring/evidence/wind-measurements-evidence.json" stage/docs/brains/scoring/evidence/
# Conditions-sources projection inputs (read only when CONDITIONS_SOURCES_PROJECTION=1): the fixed probe points, the phone contract and its validator
mkdir -p stage/verification/fixtures/phone-contract stage/contracts/phone stage/tools/conditions_golden
cp "$ROOT/verification/fixtures/phone-contract/points-v1.json" stage/verification/fixtures/phone-contract/
cp "$ROOT/contracts/phone/conditions-phone-contract-v1.json" stage/contracts/phone/
cp "$ROOT/tools/conditions_golden/capture.py" stage/tools/conditions_golden/
# Sector Ops engineering status (engineering-status-ops-v1): the SANITIZED projection of exactly this commit, published only with
# --publish-engineering-status (decision O-1). A stale or invalid report stages nothing: the orchestrator then publishes an explicit UNAVAILABLE
# instead of an older status. The full internal report never enters the image.
ES_STATE=UNMERGED_BRANCH
git -C "$ROOT" merge-base --is-ancestor HEAD origin/main 2>/dev/null && ES_STATE=MAIN_COMMIT
if python3 "$ROOT/tools/cortex_status/build_engineering_status.py" --emit stage/es-full.json --commit "$(git -C "$ROOT" rev-parse HEAD)" \
   && python3 "$ROOT/tools/cortex_status/ops_projection.py" --report stage/es-full.json --code-state "$ES_STATE" \
        --branch "$(git -C "$ROOT" rev-parse --abbrev-ref HEAD)" --generated-at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        --out stage/jobs/brain-orchestrator/engineering-status-ops.json; then
  echo "engineering status: staged ($ES_STATE)"
else
  echo "engineering status: NOT staged (stale or invalid report); the orchestrator will publish UNAVAILABLE"
  rm -f stage/jobs/brain-orchestrator/engineering-status-ops.json
fi
rm -f stage/es-full.json
find stage -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
find stage -name 'tests' -type d -prune -exec rm -rf {} + 2>/dev/null || true
find stage -name 'test_*.py' -delete
trap 'rm -rf stage' EXIT

echo "▶ job $JOB"
BUILD_FLAGS=(--source .)
LABEL_COMMIT="$COMMIT"
ENV_FLAGS=(--set-env-vars "BRAIN_TOKEN_MODE=metadata,BRAIN_RTDB_URL=$RTDB_URL,ENGINE_URL=$ENGINE_URL,LAKE_BRAIN_ARCHIVE=$LAKE_BRAIN_ARCHIVE,BIOLOGY_BUCKET=$BIOLOGY_BUCKET,DEPLOYMENT_VERSION=brain-orchestrator@$COMMIT,ORCHESTRATOR_SCOPE=pilots,WATER_TEMP_SCOPE=pilots,WIND_MEASUREMENTS=$WIND_MEASUREMENTS,PUBLICATION_COORDINATION=$PUBLICATION_COORDINATION,PUBLICATION_HANDOFF=$PUBLICATION_HANDOFF,RUNNER_LEASES=$RUNNER_LEASES,CONDITIONS_SOURCES_PROJECTION=$CONDITIONS_SOURCES_PROJECTION,PUBLICATION_ARTIFACT_BUCKET=$PUBLICATION_ARTIFACT_BUCKET,PUBLICATION_CUTOVER=/job/jobs/brain-orchestrator/publication-cutover.json")
[[ "$SI_ARTIFACT_JOB" == "off" ]] || ENV_FLAGS=(--set-env-vars "${ENV_FLAGS[1]},SI_ARTIFACT_JOB=1")   # only when on: an off deploy keeps the same key set
MEMORY="1Gi"                                                     # the default; CARRY_ENV=1 keeps the job's current limit instead
CARRY_DIR=""
if [[ "$CARRY_ENV" == "1" ]]; then
  CARRY_DIR="$(mktemp -d)"
  gcloud run jobs describe "$JOB" --project "$PROJECT_ID" --region "$REGION" --format=json > "$CARRY_DIR/describe.json"
  python3 "$ROOT/tools/deploy/job_env.py" snapshot --describe "$CARRY_DIR/describe.json" --out "$CARRY_DIR/snapshot.json"
  MEMORY="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["memory"])' "$CARRY_DIR/snapshot.json")"
  [[ "$MEMORY" =~ ^[1-9][0-9]*(Mi|Gi|M|G)$ ]] || { echo "  CARRY_ENV=1: cannot read the job's memory limit ('$MEMORY'); refusing rather than resetting it"; exit 1; }
  echo "  memory: carried $MEMORY"
  DV_ARGS=(--deployment-version "brain-orchestrator@$COMMIT")
  if [[ "$CARRY_IMAGE" == "1" ]]; then
    DV_ARGS=()                                                  # same image: DEPLOYMENT_VERSION still names it
    BUILD_FLAGS=(--image "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$CARRY_DIR/snapshot.json")")
    LABEL_COMMIT="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$CARRY_DIR/snapshot.json")"
    [[ -n "$LABEL_COMMIT" ]] || { echo "  CARRY_IMAGE=1: the job has no commit label to keep"; exit 1; }
    echo "  image: carried ${BUILD_FLAGS[1]##*[@/]} (commit $LABEL_COMMIT)"
  fi
  python3 "$ROOT/tools/deploy/job_env.py" carry --snapshot "$CARRY_DIR/snapshot.json" --projection "$CONDITIONS_SOURCES_PROJECTION" \
    ${DV_ARGS[@]+"${DV_ARGS[@]}"} --out "$CARRY_DIR/env.yaml"
  python3 "$ROOT/tools/deploy/si_artifact_guard.py" --cutover publication-cutover.json --env-yaml "$CARRY_DIR/env.yaml" || exit 1
  ENV_FLAGS=(--env-vars-file "$CARRY_DIR/env.yaml")
  trap 'rm -rf stage "$CARRY_DIR"' EXIT
fi
if [[ "$IMAGE" == *@sha256:* ]]; then
  BUILD_FLAGS=(--image "$IMAGE")
  echo "  image: prebuilt ${IMAGE##*@}"
elif [[ -n "$IMAGE" ]]; then
  echo "▶ build $IMAGE on this machine (the staged context; no Cloud Build) and push it"
  run docker build -t "$IMAGE" .
  run docker push "$IMAGE"
  DIGEST_REF="$IMAGE@sha256:DRY_RUN"
  [[ "${DRY_RUN:-0}" == "1" ]] || DIGEST_REF="$(docker inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$IMAGE" | grep -F "${IMAGE%:*}@" | head -1)"
  [[ "$DIGEST_REF" == *@sha256:* ]] || { echo "  could not resolve the pushed digest of $IMAGE"; exit 1; }
  BUILD_FLAGS=(--image "$DIGEST_REF")
  echo "  image: ${DIGEST_REF##*@}"
fi
run gcloud run jobs deploy "$JOB" "${BUILD_FLAGS[@]}" \
  --project "$PROJECT_ID" --region "$REGION" --service-account "$SA" \
  --tasks 1 --max-retries 0 --cpu 1 --memory "$MEMORY" --task-timeout 30m \
  --labels "commit=$LABEL_COMMIT" ${ARGS_FLAG[@]+"${ARGS_FLAG[@]}"} \
  "${ENV_FLAGS[@]}"
if [[ "$SKIP_IAM" != "1" ]]; then     # the scheduler's caller starts this job
  run gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT_ID" --region "$REGION" --member "serviceAccount:$SCHEDULER_SA" --role roles/run.invoker
fi

echo "▶ schedule $JOB ($CRON UTC): definition only, always left PAUSED"
# Central scheduling (owner directive 2026-10-23; Rehtac Cortex 2.7.0 PL-15..PL-18): brain-orchestrator is the ONE scheduling authority, and a
# deployment NEVER enables it. The definition is created or updated, then PAUSED. Resuming is owner-only: tools/ops/resume-orchestrator.sh,
# which requires /control/executionControlV1 ENABLED with an owner approvalRef and passing preflight checks. There is no SCHEDULE_STATE switch.
RUN_URI="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/$JOB:run"
if [[ "$SKIP_SCHEDULER_DEFINITION" == "1" ]]; then
  echo "  SKIP_SCHEDULER_DEFINITION=1: definition not created, updated or paused; reading its state only"
elif gcloud scheduler jobs describe "$JOB" --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1; then
  run gcloud scheduler jobs update http "$JOB" --project "$PROJECT_ID" --location "$REGION" \
    --schedule "$CRON" --time-zone UTC --uri "$RUN_URI" --http-method POST --oauth-service-account-email "$SCHEDULER_SA" \
    --max-retry-attempts 0 --attempt-deadline 180s
else
  run gcloud scheduler jobs create http "$JOB" --project "$PROJECT_ID" --location "$REGION" \
    --schedule "$CRON" --time-zone UTC --uri "$RUN_URI" --http-method POST --oauth-service-account-email "$SCHEDULER_SA" \
    --max-retry-attempts 0 --attempt-deadline 180s
fi
[[ "$SKIP_SCHEDULER_DEFINITION" == "1" ]] || run gcloud scheduler jobs pause "$JOB" --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1 || true
state=$(gcloud scheduler jobs describe "$JOB" --project "$PROJECT_ID" --location "$REGION" --format 'value(state)' 2>/dev/null || echo UNKNOWN)
echo "  scheduler $JOB: $state (a deployment never resumes it; owner resumption: tools/ops/resume-orchestrator.sh)"
if [[ "${DRY_RUN:-0}" != "1" && "$state" != "PAUSED" ]]; then echo "  !! scheduler is $state after deploy: refusing to report success"; exit 1; fi
echo "✅ $JOB deployed. Dry cycle: gcloud run jobs execute $JOB --region $REGION --args=--dry-run"
