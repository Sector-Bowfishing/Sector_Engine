# Deploy workflows V1: Engine, Orchestrator, conditions tile flags (GitHub Actions + WIF)

Status: **draft, not runnable yet**. The workflows cannot run until the owner applies the IAM: the WIF pool and provider, the three
deployer service accounts and their grants, and the repository settings (Sector_Ops #55, `docs/deploy/WIF_DEPLOY_IAM_V1.md`).
Context: Sector_Ops #53 (conditions consolidation). The owner approves each production use separately, on their own dates.

Three manually started workflows (`workflow_dispatch` only) authenticate to Google Cloud with Workload Identity Federation. They use no
key file and run nothing on a personal machine. Shared rules:

| Rule | How |
|---|---|
| Only from `main` | `if: github.ref == 'refs/heads/main'` on every job. The WIF provider also accepts only this repository, `refs/heads/main`, event `workflow_dispatch` and these named workflow files (`job_workflow_ref`). |
| Deliberate start | A `confirm` input: `DEPLOY` for the two deploys, `SET` for the flag. One concurrency group per workflow, never cancelled in progress. |
| Token only where needed | Each workflow has two jobs. The **build/validate** job has `contents: read` only and runs every build, smoke test, test and `pip install`. The **deploy/apply** job has `id-token: write` and runs only the checkout, auth, `gcloud`, the checks and the rollback. No dependency install runs in a job that can mint a Google token. |
| Pinned actions | Every action is pinned to a full commit SHA, with its tag in a comment: `actions/checkout` v4.4.0, `google-github-actions/auth` v2.1.13, `actions/upload-artifact` v4.6.2, `actions/download-artifact` v4.3.0. `gcloud` is the one preinstalled on `ubuntu-latest`; `auth` points it at the federated credentials. |
| No identifiers in the repository or the logs | The provider and service accounts come from repository settings: `GCP_WIF_PROVIDER`, `GCP_SA_ENGINE_DEPLOY`, `GCP_SA_ORCHESTRATOR_DEPLOY`, `GCP_SA_CONDITIONS_FLAGS`, and `GCP_AR_REPO` (the registry prefix `<region>-docker.pkg.dev/<project>`, with no repository name). The workflows never echo them. Each name may be a repository **secret** instead of a variable, and a secret wins. This repository's run logs are public, and GitHub masks secrets in logs but not variables: the runner prints a `uses:` step's evaluated `with:` inputs and every step's `env:`, so a **variable** `GCP_WIF_PROVIDER` shows the project number in the log. **Owner decision:** store these as secrets. |
| Images by digest | Images are built on the runner (no Cloud Build) and handed from the build job to the deploy job as a 1-day artifact. The deploy job checks that the image ID is unchanged, then pushes the image to Artifact Registry with the commit as its tag and deploys it **by digest**. The logs show the digest, not the registry path. |
| Commit | `sha` is a full 40-character commit. It must be HEAD of `main` or an ancestor, and it is checked out exactly (`git rev-parse HEAD == sha`). A commit older than the scripts' new switches is refused. |

## 1. `deploy-engine.yml`: the `sector-engine` Cloud Run service

Inputs: `sha`, `confirm=DEPLOY`, `keep_current_identity` (boolean, default false; emergency only), and `switches` with `switches_approval` (§1a).

**Runtime identity (owner decision 2026-11-08).** The Engine runs as its own runtime service account, `sector-engine-runtime`, read from
`GCP_SA_ENGINE_RUNTIME` (secret or variable; never printed). Its grants are in Sector_Ops `docs/deploy/WIF_DEPLOY_IAM_V1.md` step 4E-R:
`secretAccessor` on `usgs-api-key`, and a custom role holding only `cloudconfig.configs.get` (the Remote Config template read). When the
setting is missing, both jobs **stop before anything is built or deployed**, so a deploy cannot silently keep the old identity. Only
`keep_current_identity` deploys without it: the revision then keeps the service's current identity.

1. **build** (no token): validates the commit, builds the root `Dockerfile` and runs `scripts/linux-smoke.sh` against **that** image with
   `SMOKE_SKIP_BUILD=1` (new: it tests a prebuilt image without rebuilding it). The image is then saved as an artifact.
2. **deploy** (WIF, `GCP_SA_ENGINE_DEPLOY`):
   1. Loads the image, checks the image ID, and pushes it to `<GCP_AR_REPO>/sector-engine/sector-engine:<sha>`.
   2. Records the revision serving now. This is the rollback target.
   3. Runs `IMAGE=<digest ref> RUNTIME_SA=<runtime account> SKIP_LINUX_SMOKE=1 ./deploy.sh`. The `IMAGE=` mode of `deploy.sh` follows the
      same flow:
      - a no-traffic `candidate` tag labeled with the commit, running as `RUNTIME_SA` (`--service-account`); a candidate whose
        `spec.serviceAccountName` is not `RUNTIME_SA` is **not promoted**;
      - the smoke test of the candidate (health, a real render, validation);
      - promotion to 100 %;
      - the prod re-check, which rolls back automatically if it fails;
      - `--update-secrets USGS_API_KEY=usgs-api-key:latest`;
      - the existing env is kept (only the switches of §1a can be changed), and the sizing and probes are identical.
   4. Checks that the serving revision is labeled with this commit and, after promotion, that its `spec.serviceAccountName` is the runtime
      account (a mismatch fails the job, which rolls back). Then it runs
      `python3 tools/conditions_golden/capture.py --base <service url> check --live`, the phone contract at all 17 probe points.
   5. **Rollback:** on any failure or cancellation once `deploy.sh` has started, it runs `./deploy.sh --rollback <previous revision>`
      (always, to re-pin the traffic; it does not decide from the served status, which can lag a promotion still in flight) and fails the job.
      The rollback revision keeps its **own** identity: rolling back to a revision from before the switch runs it as the old account again.
   6. The step summary shows the image digest, the revision serving before and after, the serving revision's identity check and each
      check's outcome.

**Runbook: manual check after every Engine deploy (the deployer has no log access).** Remote Config failures are silent to every
automated check: the Engine falls back to its built-in weights and all-off tile flags, so the smoke tests and `capture.py` still pass. Since
this change the server logs ONE line per Remote Config refresh (at most every 10 minutes per instance; status code and counts only, never
the body or a value):

```text
[remote-config] refresh outcome=ok status=200 parameters=<n> conditions_tiles_v1=present|absent
[remote-config] refresh outcome=http-error status=403        # the runtime account cannot read the template (check step 4E-R)
[remote-config] refresh outcome=no-token status=none         # no metadata token (not on Cloud Run)
[remote-config] refresh outcome=not-json|transport-error ...
```

After the deploy, the owner opens Cloud Logging for the new revision (filter `resource.labels.revision_name="<revision>"` and
`textPayload:"[remote-config]"`) and confirms `outcome=ok status=200`. The first refresh happens on the first `/conditions` request, which
the deploy's smoke test makes. Anything else: roll back (`./deploy.sh --rollback <previous revision>`), then fix the runtime account's
grants.

`IMAGE=` mode differs from the default `--source` path (still the Cloud Shell path, unchanged) in these ways:

| Difference | Why |
|---|---|
| `--image <digest>` replaces `--source .` | No Cloud Build. The deployed image is exactly the tested one: a non-digest `IMAGE` is refused. |
| The Linux smoke runs on `IMAGE` without rebuilding it | The workflow runs it in the build job and passes `SKIP_LINUX_SMOKE=1`. |
| `--allow-unauthenticated` is not passed | That flag sets the service IAM policy, which `run.developer` cannot do. The service is already public, and the candidate and prod smoke tests are unauthenticated, so they prove it is still public. |
| A detached HEAD is accepted when it is on `origin/main` | `actions/checkout` of an exact sha is detached. A commit not on main is still refused unless `ALLOW_BRANCH_DEPLOY=1`. |

### 1a. Engine switches (since 2026-12-19)

Some Engine features are turned on by an environment variable on the service. The inputs `switches` and `switches_approval` set them in an
Engine deploy, so this no longer needs a Cloud Shell login. Both are empty by default, and then nothing changes.

| Switch | Off (the code default) | On | Customers see it? |
|---|---|---|---|
| `ENGINE_USGS_FLOW_API`, `ENGINE_USGS_SITE_API` | `legacy` | `shadow`: also asks the new USGS service, and compares in the log | Not directly: the new answer is never served. But it adds requests on the same USGS key as the live level and flow reads, so turn it off if USGS answers 429. `v1`, which customers would see, is refused here |
| `SECTOR_WIND_FORECAST_MODEL` | `best_match` | `ncep_nbm_conus`: nights 2 to 7 of the outlook use NBM wind (WS-3) | **Yes** |
| `SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT` | `0` | `1`: `/conditions` may carry `sectorIntelligence` (CONDITIONS_CONSOLIDATION_SPEC_V1.md, "Sector Intelligence and Fish") | No app shows it, but anyone reading the feed can see it. Adds nothing until the Brain reader is set and the Publisher writes the copy. **Michael must decide first:** `inputs.biology` = `NOT_PUBLISHED` tells anyone that the lake has no fish-presence record (any other value, that it has one), and `docs/cortex/CORTEX_GAPS.md` (CG-3.2-5) calls per-lake presence private |
| `SECTOR_CONDITIONS_FISH_OUTPUT` | `0` | `1`: `/conditions` may carry `fish`, which names the target fish confirmed in a lake | As above. It makes that lake's list public |

- **The inputs approve nothing.** Turning a switch on needs an Owner approval comment (Sector_Ops #51 or #53) that names the switch and the value. The
  workflow checks only that a link of the right form was given; whoever starts the run reads the comment. Turning a switch off needs no link,
  but if customers would see the change, the owner's rules for customer-visible changes still apply.
- **Example:** `switches` = `ENGINE_USGS_FLOW_API=shadow,ENGINE_USGS_SITE_API=shadow`.
- **Refused:** any other name or value, and a commit whose `deploy.sh` is older than this.
- **Left-over switches.** A rollback moves traffic, not the service's settings, so a switch from a rolled-back deploy stays behind. The
  workflow therefore compares the service's settings with the serving revision before it deploys any commit, and `deploy.sh` (from this change
  on) checks the candidate again before promoting it. A switch nobody asked for stops the deploy, and the message says how to clear it.
  Clear it with a commit that has this tool first; an older commit can't set switches and can be deployed after that.
  Only these names are read; no other variable is printed. **Not covered:** the Cloud Shell `--source` path, which has no such check.
- **To undo a switch:** deploy again with its off value, or roll back to the previous revision.

## 2. `deploy-orchestrator.yml`: the `brain-orchestrator` Cloud Run job

Inputs: `sha` (a commit, or `current` to keep the job's current image), `projection` (`0` or `1`) and `confirm=DEPLOY`.

1. **build** (no token): runs `deploy-job.sh`'s own staging block, extracted exactly as `image-build-verification.yml` does it (it contains no
   `gcloud`), builds the staged context, smoke-imports the packaged knowledge, and saves the image. With `current` it builds nothing.
2. **deploy** (WIF, `GCP_SA_ORCHESTRATOR_DEPLOY`):
   1. **Preflight.** It reads the scheduler state. If the scheduler is **not PAUSED** (for example ENABLED), the run **stops before any
      change** and reports this. `deploy-job.sh` always leaves the scheduler PAUSED and resuming it is owner-only, so a running scheduler is
      never paused silently. The preflight then records the job's current image, env, `commit` label, arguments and memory limit (`tools/deploy/job_env.py snapshot`).
      A job whose env holds a secret reference is refused, because an env-vars file cannot carry it.
   2. For a commit, it pushes `<GCP_AR_REPO>/brain-orchestrator/brain-orchestrator:<sha>`.
   3. It runs `SKIP_IAM=1 SKIP_SCHEDULER_DEFINITION=1 CARRY_ENV=1 CONDITIONS_SOURCES_PROJECTION=<0|1> deploy-job.sh` with
      `IMAGE=<digest ref>`, or `CARRY_IMAGE=1` for `current`. `ORCH_ARGS` is unset, so the job's arguments stay unchanged. The lineage
      preflight and the stale-score guard still run.
   4. **Verify.** The job must now have exactly the carried env (everything as before, except `CONDITIONS_SOURCES_PROJECTION`, and
      `DEPLOYMENT_VERSION=brain-orchestrator@<sha12>` when a new image was deployed), the intended image, unchanged arguments, the same
      service account, the intended `commit` label, and the same memory limit as before (carried since 2026-12-19; a deploy of an older
      commit still sets 1 Gi, and the run warns about it). CPU, task timeout and retries are set by `deploy-job.sh` exactly as on the
      Cloud Shell path (1 vCPU / 30 m / 0 retries); they are not carried forward. A Cloud Shell deploy without `CARRY_ENV=1` sets 1 Gi.
   5. **Dry cycle.** It runs `gcloud run jobs execute brain-orchestrator --args=--dry-run --wait` and requires `succeededCount >= 1` with no
      failed or cancelled task. A dry cycle writes nothing and starts nothing. gcloud's progress output is filtered before it is printed,
      because its console link carries the project number.
   6. **Rollback:** on any failure or cancellation after the preflight record, it runs `gcloud run jobs update` with the previous image, the
      previous env (`--env-vars-file`, the whole env), the previous `commit` label and the previous memory limit (whatever commit was deployed), then re-checks it, and fails the job. A job state that
      cannot be read counts as changed, so it restores instead of skipping.
   7. **The projection node is a MANUAL check** (it is in the step summary). The deployer has no database role, and a dry cycle writes
      nothing. `/control/conditionsSourcesV1` appears only after the owner resumes the scheduler and a real cycle runs. Read it the way the
      repository's owner tools read `/control/*` (an authenticated RTDB REST GET, as in `tools/ops/execution_control.py`). Expect
      `schema: sector-conditions-sources-v1`, a recent `generatedAt` and `contractOk: true`.

New `deploy-job.sh` switches. Each is off unless set, and the default path is unchanged (`jobs/brain-orchestrator/tests/test_deploy_switches_wif.py`):

| Switch | Effect |
|---|---|
| `SKIP_IAM=1` | No service-account creation and no `add-iam-policy-binding` (project, bucket, Brain jobs, own job). The bindings must already exist. |
| `SKIP_SCHEDULER_DEFINITION=1` | The scheduler is not created, updated or paused; its state is only read. The existing end check still fails unless it is PAUSED. |
| `CARRY_ENV=1` | Reads the job's current env with `describe` and writes it back through `--env-vars-file`, keeping the current memory limit and changing only `CONDITIONS_SOURCES_PROJECTION` (and `DEPLOYMENT_VERSION` for a new image, because it names the deployed commit). Without it, `--set-env-vars` resets `RUNNER_LEASES`, `PUBLICATION_HANDOFF` and the rest to the script defaults, which would break the live hybrid Water Clarity setup. It refuses the other switch variables when set (they would be ignored), and it refuses an unset projection. |
| `IMAGE=<ref>@sha256:<digest>` | Deploys a prebuilt image. `IMAGE=<ref>:<tag>` builds the staged context with local Docker, pushes it and deploys it by digest (for a Cloud Shell use without Cloud Build). |
| `CARRY_IMAGE=1` | Together with `CARRY_ENV=1`, redeploys the job's current image and keeps its `commit` label: an env-only change. |

## 3. `set-conditions-tiles.yml`: Remote Config `conditions_tiles_v1`

Inputs: `preset` (`off` or `weather-shadow`) and `confirm=SET`. The tool is `tools/deploy/conditions_tiles_flag.py` (stdlib), tested in
`tools/deploy/tests/test_conditions_tiles_flag.py`.

- `weather-shadow` writes exactly
  `{"version":1,"tiles":{"humidity":{"mode":"shadow"},"pressure":{"mode":"shadow"},"temperature":{"mode":"shadow"},"sky":{"mode":"shadow"},"wind":{"mode":"shadow"}}}`
  as a top-level JSON parameter. `off` deletes the parameter, which TileFlags reads as every tile off.
- **Validate** (no token): `pip install pytest`, the tool's tests, and `plan`.
  - The value is checked with **TileFlags semantics**: a Python mirror of `TileFlags.parse` / `mode(for:lakeId:)`. A test pins its keys and
    modes to the Swift enums. The check is stricter than the parser: unknown keys, `lakes` restrictions or a version other than 1 fail it.
  - **Anything containing `serve` is refused.** That flip is customer-visible and the owner approves it separately. `weather-shadow` is also
    refused when the *current* value contains `serve`. `off`, the rollback, is always allowed.
- **Apply** (WIF, `GCP_SA_CONDITIONS_FLAGS`, a 10-minute access token):
  1. It GETs the template and its **ETag**, and prints the template version **before**.
  2. It refuses a `conditions_tiles_v1` inside a parameter group or one with conditional values, because the Engine reads only the top-level
     default (`RemoteConfigREST.defaults`).
  3. It changes ONLY that parameter: `PUT ?validate_only=true`, then `PUT` with `If-Match: <etag>`, so a concurrent edit fails instead of
     being lost.
  4. It reads the template back, requires every other parameter, group and condition to be identical, and re-validates the value. It prints
     the version **after**. If the read-back fails and nothing but this parameter differs from the template before the run, it puts the
     parameter back as it was, with the new ETag. If anything else changed (a concurrent edit), it does not write again and prints the
     manual rollback instead. API errors print only the HTTP code and Google's error status, never the body.
- **Rollback:** run the workflow again with `off`, or roll Remote Config back to the printed "before" version. The Engine picks up a change
  within its 10-minute cache.

## 3a. `ops-status.yml`: read-only status, and the Engine deploy's cycle preflight (Sector_Engine#160)

Why: cloud sessions have no Google login, so every read-only production check waited for the owner to paste Cloud Shell output.

- **Account:** the read-only status account from `GCP_SA_OPS_STATUS` (secret or variable; never printed), trusted for this one workflow
  file on `main` only. It has no write, deploy, IAM or secret role. Grants in §4.
- **Started by:** `workflow_dispatch` (inputs `gate`, `executions`, `remote_config_log`, `rtdb`, `max_cycle_age_hours`), or
  `deploy-engine.yml` through `workflow_call` with `gate: true`. A called reusable workflow keeps this file as its `job_workflow_ref`, so
  one trust binding covers both.
- **What it prints** (`tools/deploy/ops_status.py`; GET requests only, plus the Logging `entries:list` query): the last N
  `brain-orchestrator` executions (name, real or dry-run, created, completed, succeeded, failed, running), the watchdog latch state, the
  scheduler state and schedule, the Engine's serving revision and its commit label, how many `brain-publisher` runs exited 0 or failed in
  the last 24 h (from Cloud Run's own log lines, because the status account can't list that job's executions; report only, the gate ignores it), a `WARNING:` line when three or more
  real cycles succeeded since the last `brain-publisher` run (new Brain results may have stopped; the gate ignores this too), optionally the latest `[remote-config]` lines (only text
  that matches `RemoteConfigStore.refreshLogLine` exactly: outcome, status, parameter count, tile flag present/absent) and optionally the execution control. Never an email, a body or a token; an HTTP
  error prints its status code only.
- **The gate** passes only when the newest **real** completed cycle (no `--dry-run` argument **and** created at the :50 schedule minute; any other run is `manual` and never counts) succeeded (succeeded ≥ 1, failed 0, cancelled
  0) and was created within `max_cycle_age_hours` (3 by default), **and** the watchdog latch is absent or `CLEARED`. An execution whose
  arguments are not visible is never assumed real; anything unreadable refuses.
- **In `deploy-engine.yml`:** the `preflight` job runs the gate before `build`. A refused or failed preflight means nothing is built or
  deployed. `skip_cycle_preflight` (default false) bypasses it only with an Owner action on Sector_Ops #51 that posts the cycle check; the
  run then shows a warning and the step summary says the preflight was skipped. Until the status account is configured, the preflight
  refuses with "GCP_SA_OPS_STATUS is not set".

## 4. GCP permissions per job (role names and resource types only)

These are the grants of the reviewed IAM package (Sector_Ops #55). The owner applies them from Cloud Shell. The workflows are designed to
need nothing more; the items marked *unverified* are listed on Sector_Ops #53.

| Job | Grant | On | Used for |
|---|---|---|---|
| all | `roles/iam.workloadIdentityUser` for the provider's principal set (this repository, `refs/heads/main`, `workflow_dispatch`, the named workflow file) | the job's deployer service account | federation; minting the deployer's tokens |
| **E** deploy-engine | `roles/run.developer` | the `sector-engine` Cloud Run **service** | describe, deploy a revision (no traffic, tag), update traffic, read revisions (`deploy.sh`, `ops/check_warm_tags.sh`) |
| E | `roles/iam.serviceAccountUser` | the dedicated runtime service account `sector-engine-runtime` **only** (step 4E-R) | deploying a revision that runs as it (`--service-account`) |
| E | `roles/artifactregistry.writer` | the Artifact Registry **repository** `sector-engine` | pushing the image |
| E | no Secret Manager role | n/a | `--update-secrets` only references the secret; the runtime account reads it |
| E-R runtime (not a deployer) | `roles/secretmanager.secretAccessor` | the secret `usgs-api-key` | `USGS_API_KEY` at run time |
| E-R runtime | a custom role with only `cloudconfig.configs.get` | project | reading the Remote Config template (`conditions_config`, `conditions_tiles_v1`) |
| **O** deploy-orchestrator | `roles/run.developer` | the `brain-orchestrator` Cloud Run **job** | describe, deploy/update, execute with `--args` overrides (dry cycle), rollback |
| O | `roles/iam.serviceAccountUser` | the `brain-writer` service account | the job runs as it |
| O | `roles/artifactregistry.writer` | the Artifact Registry **repository** `brain-orchestrator` | pushing the image |
| O | `roles/cloudscheduler.viewer` | project | reading the scheduler state (never changing it) |
| O | no IAM-admin and no scheduler-admin role | n/a | hence `SKIP_IAM=1` and `SKIP_SCHEDULER_DEFINITION=1` |
| **F** set-conditions-tiles | `roles/firebaseremoteconfig.admin` | project | reading and publishing the Remote Config template |
| **S** ops-status (read-only) | `roles/run.viewer` | the `brain-orchestrator` Cloud Run **job** | listing its executions |
| S | `roles/run.viewer` | the `sector-engine` Cloud Run **service** | the serving revision and its commit label |
| S | `roles/cloudscheduler.viewer` | project | the scheduler state (scheduler roles have no per-job scope) |
| S | `roles/logging.viewer` | project | the `[remote-config]` line, why a failed cycle failed, and how `brain-publisher` runs ended (no narrower Logging role; the workflow prints only recognised shapes) |
| S | `roles/storage.objectViewer` with an IAM condition on the one object `exports/orchestrator/watchdog/halt.json` | the private artifact **bucket** | the watchdog latch |
| S, optional | `roles/firebasedatabase.viewer` | project | the execution control. Project-wide read of every RTDB instance, so it is optional; the gate does not need it |

*Unverified until a first run:*
- whether service-level `run.developer` covers `gcloud run revisions describe` for that service's revisions;
- whether job-level `run.developer` covers `run jobs execute --args` (`runWithOverrides`) and reading the execution `--wait` polls;
- whether `gcloud run jobs execute --wait --format=json` prints the finished execution with `succeededCount`;
- whether the orchestrator's current image is stored by digest. If it is stored by tag, `current` and the rollback redeploy that tag.

## 5. Tests

| Suite | Covers |
|---|---|
| `tools/deploy/tests/test_conditions_tiles_flag.py` | the exact preset string; TileFlags parse mirror (fail-safe cases) and the Swift enum pin; serve refusals; strict validation; single-parameter edit; read-back detection; ETag/If-Match and `validate_only` against a fake Remote Config; idempotence; dry run |
| `tools/deploy/tests/test_job_env.py` | snapshot, carry-forward (only the projection changes), env-file round trip, secret refusal, restore and compare |
| `tools/deploy/tests/test_orchestrator_rollback_memory.py` | the workflow's own rollback and verify shell against a fake `gcloud`: the memory limit is restored with the image and env, also for a commit that does not record it; a limit that did not come back fails |
| `tools/deploy/tests/test_deploy_sh_image_mode.py` | `deploy.sh` `IMAGE=` flags against a fake `gcloud` in a throwaway repository: same flow, digest only, commit must be on main, default and rollback paths unchanged; `RUNTIME_SA` passed as `--service-account`, a candidate with another identity not promoted, the email never printed, refused on the `--source` path |
| `tools/deploy/tests/test_engine_switches.py` (and the switch cases in `test_deploy_sh_image_mode.py`) | the allowed names and values match the Swift code; refusals; the approval link; a requested, missing or left-over switch against a fake `gcloud`; the workflow passes the inputs only as environment variables |
| `ConditionsTilesFoundationTests.testRemoteConfigRefreshLogLine` (Swift) | the `[remote-config]` line: outcome, status and counts only |
| `tools/deploy/tests/test_ops_status.py` | execution classification (real, dry-run, unknown), the gate (latch, failed, stale, dry-run only, unknown args, newer failure), `[remote-config]` filtering, read-only calls, no identity in the output, the RTDB read only when asked, and the pinned latch key and control node |
| `jobs/brain-orchestrator/tests/test_deploy_switches_wif.py` | the whole `deploy-job.sh` against a fake `gcloud`/`docker`: no IAM or scheduler writes, the env carried exactly, prebuilt, build and carried image, refusals, a non-PAUSED scheduler fails, the default path unchanged |

All run in `python-jobs-tests.yml` (`tools/deploy` added to the platform loop). None of them touches Google Cloud.
