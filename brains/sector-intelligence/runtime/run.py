"""Sector Intelligence Brain run: upstream brain registries + Engine serving revision -> Brain RTDB (sector-brain).

Reads: /brains, /health/brains, /validation/*/status and /lakeFleet in the Brain RTDB; GET /lakes from the Engine;
the Cloud Run service document for sector-engine. Writes only the Sector Intelligence paths (see
sector_intelligence_brain.py). It never calls /conditions, never evaluates a lake and touches no production path.

usage:
  python run.py --plan                       # orchestrator question: is a publish warranted?
  python run.py --dry-run --out out/         # build everything from live reads (GET only), write JSON files, no writes
  python run.py --write                      # publish (one atomic multi-path update)
  python run.py --artifact (--artifact-dir DIR | --artifact-bucket B)   # SI-1 (a) DRAFT: seal ONE artifact, create-only; NO database write
env:
  BRAIN_RTDB_URL (sector-brain), ENGINE_URL, BRAIN_TOKEN_MODE metadata|gcloud,
  DEPLOYMENT_VERSION (else brain/sector-intelligence@<git sha>),
  ENGINE_REVISION (+ optional ENGINE_IMAGE_DIGEST): a runner outside Cloud Run supplies the Engine serving revision instead of reading Cloud Run
  (a read-only database identity cannot read it), SI_ARTIFACT_BUCKET
"""
from __future__ import annotations

import argparse
import datetime as dt
import copy
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brain_platform as bp                  # noqa: E402
import orchestration as orch                 # noqa: E402
import sector_intelligence_brain as sib      # noqa: E402
import evaluation as ev                       # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RTDB_URL = os.environ.get("BRAIN_RTDB_URL", bp.BRAIN_RTDB_URL)
ENGINE_URL = os.environ.get("ENGINE_URL", "https://sector-engine-e43utajroa-uc.a.run.app")


def http_json(url: str, headers: dict | None = None, timeout: float = 60):
    req = urllib.request.Request(url, headers={"Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def cloud_run_service(tokens: bp.TokenProvider, lineage: dict) -> dict | None:
    url = (f"https://run.googleapis.com/v2/projects/{lineage['project']}/locations/{lineage['region']}"
           f"/services/{lineage['service']}")
    try:
        return http_json(url, {"Authorization": f"Bearer {tokens.token()}"}, timeout=30)
    except (urllib.error.URLError, RuntimeError, ValueError) as e:
        print(f"warning: Cloud Run service not readable ({e}); serving revision reported UNKNOWN", file=sys.stderr)
        return None


def runner_service(env=os.environ) -> dict | None:
    """The Engine serving revision supplied by the runner (Pulse sets ENGINE_REVISION), shaped like the Cloud Run service document so
    engine_serving() judges it the same way. Without ENGINE_IMAGE_DIGEST the lineage cannot be verified, and engine_serving says so."""
    rev = env.get("ENGINE_REVISION")
    if not rev:
        return None
    digest = env.get("ENGINE_IMAGE_DIGEST")
    return {"source": "runner", "trafficStatuses": [{"revision": rev, "percent": 100}],
            "template": {"containers": [{"image": f"runner-supplied@{digest}" if digest else "runner-supplied"}]}}


def seal_and_store(updates: dict, *, now: dt.datetime, release: dict, consumed, store, execution_id: str | None = None, emit: str | None = None) -> dict:
    """SI-1 (a): the same update set, sealed as ONE sector-intelligence-publication-v1 artifact and stored create-only. Nothing else is written,
    except, with `emit`, a LOCAL create-only copy of the stored artifact for a runner's hand-off (SI-A5: Pulse reads {out}/artifact.json)."""
    import uuid
    import publish_artifact as pa
    from sector_brain_platform.publisher.flat_artifact import BuildContext
    from sector_brain_platform.publisher.handoff import ArtifactWriter
    built = pa.build_artifact(updates, BuildContext(bp.iso(now), execution_id or str(uuid.uuid4()), deployment_version()), consumed=consumed, release=release)
    if not built.artifact:
        raise RuntimeError("artifact build produced no artifact: nothing was stored")
    ref = ArtifactWriter(store, sib.BRAIN_ID).write(built.artifact)
    if emit:
        # The hand-off is the STORED bytes, not a re-serialization: same bytes, same sha256 as the stored artifact (#172 review).
        from sector_brain_platform.publisher.canonical import canonical_bytes, sha256_ref
        art = copy.deepcopy(built.artifact)
        art.setdefault("lineage", {})["artifactId"] = ref.artifact_id
        data = canonical_bytes(art)
        if sha256_ref(data) != ref.sha256:
            raise RuntimeError("--emit: the hand-off bytes do not match the stored artifact; nothing was emitted")
        with open(emit, "xb") as fh:
            fh.write(data)
    return {"artifactId": ref.artifact_id, "location": ref.location, "sha256": ref.sha256, "executionId": ref.execution_id, "droppedLegacyPaths": len(built.dropped)}


def _local_parent_exists(path: str) -> bool:
    """A hand-off file is created only in a folder that already exists, so a run never stores an artifact and then crashes on the emit."""
    return os.path.isdir(os.path.dirname(os.path.abspath(path)))


def deployment_version() -> str:
    if os.environ.get("DEPLOYMENT_VERSION"):
        return os.environ["DEPLOYMENT_VERSION"]
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True,
                             timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "."], cwd=HERE, capture_output=True, text=True,
                               timeout=10).stdout.strip()
        return f"brain/sector-intelligence@{sha or 'unknown'}{'+local' if dirty else ''}"
    except Exception:
        return "brain/sector-intelligence@unknown"


def load_knowledge(base_dir: str = HERE):
    """Approved memory (Cortex BR-11): verify the packaged knowledge release (knowledge-release.json: id + digests) BEFORE using the catalog.
    A missing, unreadable or tampered release raises KnowledgeReleaseError and nothing is built or published (fail closed); there is no fallback."""
    from sector_brain_platform.knowledge_release import load_release
    release = load_release(base_dir, sib.BRAIN_ID)
    with open(os.path.join(base_dir, "catalog.json"), "rb") as fh:
        raw = fh.read()
    return release, sib.load_catalog(raw), sib.catalog_sha(raw)


def read_upstream(rtdb: bp.BrainRtdb) -> dict:
    out = {}
    for bid in sib.DEPENDENCY_ORDER:
        out[bid] = {"registry": rtdb.get(f"brains/{bid}"), "health": rtdb.get(f"health/brains/{bid}"),
                    "validationStatus": rtdb.get(f"validation/{bid}/status")}
    return out


DECISION_SCHEMA = "sector-job-decision-v1"


def emit_decision(path: str | None, decision: dict, *, artifact_id: str | None = None, forced: bool = False) -> None:
    """SI-P2 (option b): the job's own PUBLISH/SKIP verdict, for a runner (Pulse reads {out}/decision.json). LOCAL and create-only; a SKIP names no artifact.
    It is the same `orch.plan` verdict `--plan` prints, computed from the same reads."""
    if not path:
        return
    doc = {"schema": DECISION_SCHEMA, "brainId": sib.BRAIN_ID, "action": decision.get("action"),
           "reasons": [str(r) for r in (decision.get("reasons") or [])], "artifactId": artifact_id, "forced": forced}
    with open(path, "x") as fh:
        json.dump(doc, fh, sort_keys=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", action="store_true")
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--write", action="store_true")
    g.add_argument("--artifact", action="store_true", help="SI-1 (a): seal one artifact into --artifact-dir / --artifact-bucket; no database write")
    ap.add_argument("--artifact-dir", default=None)
    ap.add_argument("--artifact-bucket", default=os.environ.get("SI_ARTIFACT_BUCKET"))
    ap.add_argument("--out", default="out")
    ap.add_argument("--no-pilot", action="store_true", help="skip the pilot evaluations (inventory-only publish)")
    ap.add_argument("--force", action="store_true", help="publish even when --plan says SKIP")
    ap.add_argument("--emit", default=None, help="SI-A5: with --artifact, also write the sealed artifact JSON to this LOCAL file (create-only; a runner's hand-off)")
    ap.add_argument("--emit-decision", default=None, help="SI-P2: with --artifact, write the job's PUBLISH/SKIP verdict to this LOCAL file (create-only)")
    a = ap.parse_args(argv)
    if a.artifact and not (a.artifact_dir or a.artifact_bucket):
        print("REFUSED (nothing stored): --artifact needs --artifact-dir or --artifact-bucket", file=sys.stderr)
        return 2
    if a.emit and (not a.artifact or "://" in a.emit or os.path.exists(a.emit) or not _local_parent_exists(a.emit)):
        print("REFUSED (nothing stored): --emit needs --artifact and a new LOCAL file", file=sys.stderr)
        return 2
    if a.emit_decision and (not a.artifact or "://" in a.emit_decision or os.path.exists(a.emit_decision) or not _local_parent_exists(a.emit_decision)):
        print("REFUSED (nothing stored): --emit-decision needs --artifact and a new LOCAL file", file=sys.stderr)
        return 2

    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    scope = ev.eval_scope(os.environ)                               # refuses an unknown SI_EVAL_SCOPE before any read
    tokens = bp.TokenProvider()
    release, cat, cat_sha = load_knowledge()

    rtdb = bp.BrainRtdb(RTDB_URL, tokens, brain_id=sib.BRAIN_ID, recorder=bp.ConsumptionRecorder(sib.BRAIN_ID))   # ownership-checked; --plan/--dry-run only GET; every read is recorded as ACTUAL consumption
    published = rtdb.get(f"brains/{sib.BRAIN_ID}")
    upstream = read_upstream(rtdb)
    supplied = runner_service()
    serving = sib.engine_serving(supplied if supplied else cloud_run_service(tokens, cat["codeLineage"]), cat["codeLineage"], now)
    if supplied:
        serving["source"] = "runner (ENGINE_REVISION)"
    deps = {bid: sib.dependency_status(bid, cat["dependencies"][bid], upstream[bid]["registry"], upstream[bid]["health"],
                                       upstream[bid]["validationStatus"], cat, now) for bid in sib.DEPENDENCY_ORDER}
    # Pilot evaluations (Phase 9): real specialist states for the pilot lakes; a lake that cannot be
    # evaluated is recorded as an error and stays NOT_EVALUATED — never invented.
    evaluations, eval_errors = {}, {}
    if not a.no_pilot:
        species = rtdb.get("species") or {}
        targets = {lid: None for lid in ev.PILOT_LAKES}              # lake -> its fleet row when already read
        if scope == ev.SCOPE_READY:                                 # default off: the fleet is then read here instead of after the plan
            lakes = [l["id"] for l in http_json(f"{ENGINE_URL}/lakes")["lakes"]]
            fleet = rtdb.get("lakeFleet") or {}
            targets.update({lid: fleet.get(bp.lake_key(lid)) for lid in ev.ready_candidates(lakes, fleet, deps, now)})
        for lid, row in targets.items():
            k = bp.lake_key(lid)
            try:
                evaluations[lid] = ev.evaluate(lid, snapshot=rtdb.get(f"snapshots/{k}/latest"),
                                               fleet_row=row if row is not None else rtdb.get(f"lakeFleet/{k}"),
                                               presence=rtdb.get(f"lakes/{k}/speciesPresence"), species=species,
                                               deps=deps, cat=cat, serving=serving, now=now)
            except Exception as e:                                 # degrade safely
                eval_errors[lid] = repr(e)[:200]
        for lid in [l for l, e in evaluations.items() if l not in ev.PILOT_LAKES and e["synthesis"]["inputsFresh"] < ev.MIN_FRESH_INPUTS]:
            del evaluations[lid]                                    # a non-pilot lake that would only abstain stays NOT_EVALUATED
    inputs_fp = ev.inputs_fingerprint(evaluations) if evaluations else None
    fp = sib.fingerprint(cat_sha, serving, deps, inputs_fp)
    decision = orch.plan(published, fp, sib.BRAIN_VERSION,
                         published_age_hours=bp.age_hours((published or {}).get("lastSuccessfulRun"), now))
    if a.plan:
        print(json.dumps(decision | {"fingerprint": fp, "engineRevision": serving.get("revision")}, indent=1))
        return 0

    if scope == ev.SCOPE_PILOTS or a.no_pilot:
        lakes = [l["id"] for l in http_json(f"{ENGINE_URL}/lakes")["lakes"]]
        fleet = rtdb.get("lakeFleet") or {}
    updates = sib.build_updates(cat=cat, cat_sha=cat_sha, lakes=lakes, fleet=fleet, upstream=upstream, serving=serving,
                                now=now, deployment=deployment_version(), descriptor=orch.DESCRIPTOR,
                                duration_ms=int((time.time() - t0) * 1000), published=published,
                                event_id=bp.event_id(now, sib.BRAIN_ID, 0),
                                evaluations=evaluations, evaluation_errors=eval_errors, inputs_fp=inputs_fp, fingerprint_value=fp)
    sib.check_keys(updates)
    body = json.dumps({k.lstrip("/"): v for k, v in updates.items()}, separators=(",", ":"), allow_nan=False)
    reg = updates[f"/brains/{sib.BRAIN_ID}"]
    summary = dict(decision=decision, fingerprint=fp, knowledgeRelease=release["releaseId"], knowledgeReleaseDigest=release["releaseDigest"], lakes=len(lakes), paths=len(updates), bytes=len(body),
                   evaluated=sorted(evaluations), evaluationErrors=eval_errors,
                   pilot={lid: {"inputsFresh": e["synthesis"]["inputsFresh"], "degraded": e.get("degradedInputs"), "drivers": [d["fact"] for d in e.get("drivers", [])]}
                          for lid, e in evaluations.items()},
                   engineServing=serving, dependencySummary=reg["dependencySummary"],
                   connection={b: d["connectionStatus"] for b, d in reg["dependencies"].items()},
                   consumed=rtdb.consumed())                      # consumption-lineage-v1: what this run actually read (the orchestrator stores it on the execution)

    if a.dry_run:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "updates.json"), "w") as fh:
            json.dump(updates, fh, indent=1, ensure_ascii=False)
        print(json.dumps(summary, indent=1))
        return 0

    if decision["action"] == "SKIP" and not a.force:
        if a.artifact:
            emit_decision(a.emit_decision, decision)
        print(json.dumps(summary | {"published": False}, indent=1))
        return 0
    if a.artifact:
        if a.artifact_dir:
            from sector_brain_platform.publisher.storage import LocalDirObjectStore
            store = LocalDirObjectStore(a.artifact_dir)
        else:
            from sector_brain_platform.object_bucket import GcsRestObjectStore
            store = GcsRestObjectStore(a.artifact_bucket, tokens)
        try:
            ref = seal_and_store(updates, now=now, release=release, consumed=summary["consumed"], store=store, emit=a.emit)
        except RuntimeError as e:
            print(f"REFUSED: {e}", file=sys.stderr)
            return 2
        emit_decision(a.emit_decision, decision, artifact_id=ref["artifactId"], forced=decision["action"] == "SKIP")
        print(json.dumps(summary | {"published": False, "artifact": ref}, indent=1))
        return 0
    bp.check_schema(rtdb)
    rtdb.update(updates)
    print(json.dumps(summary | {"published": True, "rtdbWrites": rtdb.writes, "rtdbBytes": rtdb.bytes_written}, indent=1))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except sib.CatalogError as e:
        print(f"REFUSED (nothing published): {e}", file=sys.stderr)
        sys.exit(2)
    except Exception as e:                                          # approved memory missing/unverifiable: refuse, never fall back
        if type(e).__name__ != "KnowledgeReleaseError":
            raise
        print(f"REFUSED (nothing published): {e}", file=sys.stderr)
        sys.exit(2)
