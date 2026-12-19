"""Publication requests: the hand-off from the Orchestrator to the recurring Publisher job (Cortex 3.1 PL-19, FD-15). LOCAL contract; nothing here is wired into a cycle.

The Orchestrator verifies a Brain's sealed artifact and records a REQUEST under its own prefix of the private artifact store:

    exports/orchestrator/publication-requests/{brainId}/{artifactId}.json      (create-only; one per artifact; schema sector-publication-request-v1)

The recurring Publisher job (jobs/brain-publisher/publish_job.py, its own identity) READS requests, publishes each through the existing LivePublisher and leaves the outcome in the
Publisher's immutable history (`publishes/{brainId}/{publishId}/record.json`), which the Orchestrator already imports (`PublicationCoordinator.import_publisher_history`).
Neither side gains a write path into the other's prefix: the Orchestrator writes requests only; the Publisher job writes `publishes/` only.

Rules (tested): a request carries a reference, never content or a database path; a request is accepted only for a Brain the reviewed cutover document marks CENTRAL with an
approvalRef that equals the request's; malformed or foreign requests are reported, never published; an artifact whose stored digest differs from the request is never published.
"""
from __future__ import annotations

import json

from .publisher.canonical import canonical_bytes, sha256_ref
from .publisher.model import Rejected
from .publisher.refs import ArtifactRef, artifact_location
from .publisher.storage import ScopedObjectStore, head_key
from .publisher.validate import head_order

SCHEMA = "sector-publication-request-v1"
PREFIX = "exports/orchestrator/publication-requests/"
LIVE_MODE = "LIVE"                 # the live package's LIVE_MODE, restated: platform modules never import that package (boundary test); the job tests pin equality
FINAL_NOT_APPLIED = ("SKIP", "REJECTED", "FAILED_VALIDATION")      # live-mode records the Publisher keeps for a decided artifact that changed nothing
FIELDS = ("schema", "brainId", "artifactId", "location", "sha256", "executionId", "artifactSchema", "approvalRef", "requestedAt", "runId")


def request_key(brain_id: str, artifact_id: str) -> str:
    return f"{PREFIX}{brain_id}/{artifact_id.replace(':', '-')}.json"


def build_request(ref: ArtifactRef, *, approval_ref: str, requested_at: str, run_id: str) -> dict:
    ref.validate()
    if not (isinstance(approval_ref, str) and approval_ref.strip()):
        raise ValueError("a publication request needs the Brain's cutover approvalRef")
    return {"schema": SCHEMA, "brainId": ref.brain_id, "artifactId": ref.artifact_id, "location": ref.location, "sha256": ref.sha256, "executionId": ref.execution_id,
            "artifactSchema": ref.expected_schema, "approvalRef": approval_ref, "requestedAt": requested_at, "runId": run_id}


def write_request(orchestrator_store, request: dict) -> tuple[str, bool]:
    """Create-only. -> (key, created). An existing identical request is idempotent (False); a different request for the same artifact is an error (never overwritten)."""
    key = request_key(request["brainId"], request["artifactId"])
    have = orchestrator_store.get(key)
    if have is not None:
        if json.loads(have) != request:
            raise ValueError(f"{key} already holds a different request")
        return key, False
    orchestrator_store.put(key, canonical_bytes(request), if_generation_match=0)
    return key, True


def publisher_job_view(store) -> ScopedObjectStore:
    """The recurring Publisher job: the Publisher's own view (read artifacts/ and publishes/, write publishes/ only) plus READ of the request prefix. It can create nothing under
    artifacts/ or exports/ and cannot touch the Orchestrator's ledger."""
    return ScopedObjectStore(store, read=("artifacts/", "publishes/", PREFIX), create=("publishes/",), overwrite=("publishes/",))


def parse_request(raw: bytes | None, key: str, cutover: dict) -> tuple[ArtifactRef | None, dict | None]:
    """-> (ref, None) for an acceptable request, else (None, problem). `cutover` is publication_stage.load_cutover()[0]."""
    def problem(kind, why):
        return None, {"key": key, "kind": kind, "why": why}
    try:
        req = json.loads(raw) if raw is not None else None
    except ValueError:
        return problem("REQUEST_UNREADABLE", "not JSON")
    if not isinstance(req, dict) or req.get("schema") != SCHEMA or set(req) != set(FIELDS):
        return problem("REQUEST_SCHEMA", f"expected {SCHEMA} with exactly {list(FIELDS)}")
    if key != request_key(req["brainId"], req["artifactId"]):
        return problem("REQUEST_KEY", "stored under a key that does not match its Brain and artifact")
    entry = cutover.get(req["brainId"]) or {}
    if entry.get("state") != "CENTRAL":
        return problem("REQUEST_NOT_CENTRAL", f"{req['brainId']} is not CENTRAL in the reviewed cutover document")
    if entry.get("approvalRef") != req["approvalRef"]:
        return problem("REQUEST_APPROVAL_MISMATCH", "approvalRef differs from the cutover document")
    ref = ArtifactRef(req["brainId"], req["artifactId"], req["location"], req["sha256"], req["executionId"], req["artifactSchema"])
    try:
        ref.validate()
    except Rejected as e:
        return problem("REQUEST_REF_INVALID", str(e)[:200])
    if ref.location != artifact_location(ref.brain_id, ref.artifact_id):
        return problem("REQUEST_REF_INVALID", "non-canonical location")
    return ref, None


def _unfinished(store, brain_id: str, published: list) -> str | None:
    """The artifact of the Brain's last publication, if the Publisher stored its record but a storage error stopped it from moving every baseline head (a head still has the
    generation the record saw before the publish). Publishing it again only completes that (RECOVERED)."""
    last = max(published, key=lambda r: head_order({**r, "evaluatedAt": r.get("evaluatedAt") or ""}), default=None)
    gens = (last or {}).get("headGenerations") or {}
    return last["artifactId"] if any(store.generation(head_key(brain_id, *k.split("/", 1))) == g for k, g in gens.items()) else None


def pending(store, brain_id: str, cutover: dict) -> tuple[list, list]:
    """Requests for one Brain that the Publisher's history does not yet show as decided. -> ([(requestedAt, ArtifactRef)], problems), oldest first, but a last publication whose
    bookkeeping is unfinished before all others: until it is complete, they would be judged against an old baseline."""
    refused, published = set(), []
    for k in store.list(f"publishes/{brain_id}/"):
        if k.endswith("/record.json"):
            try:
                r = json.loads(store.get(k))
            except (TypeError, ValueError):
                continue
            if r.get("mode") != LIVE_MODE:
                continue                                           # a shadow record never decides a live request
            if r.get("result") == "PUBLISHED" and r.get("live") and r.get("status") == "COMPLETE":
                published.append(r)
            elif r.get("result") in FINAL_NOT_APPLIED:
                refused.add(r.get("artifactId"))
    unfinished = _unfinished(store, brain_id, published)
    decided = refused | ({r.get("artifactId") for r in published} - {unfinished})       # an unfinished one that was refused since is not tried for ever
    out, problems = [], []
    for k in sorted(store.list(f"{PREFIX}{brain_id}/")):
        raw = store.get(k)
        ref, prob = parse_request(raw, k, cutover)
        if prob:
            problems.append(prob)
            continue
        if ref.artifact_id in decided:
            continue
        data = store.get(ref.location)
        if data is None or sha256_ref(data) != ref.sha256:
            problems.append({"key": k, "kind": "ARTIFACT_DIGEST_MISMATCH" if data is not None else "ARTIFACT_MISSING", "why": "the stored artifact is not the requested one"})
            continue
        out.append((json.loads(raw)["requestedAt"], ref))
    return sorted(out, key=lambda x: (x[1].artifact_id != unfinished, x[0])), problems


_SAME = tuple(f for f in FIELDS if f not in ("requestedAt", "runId"))     # what makes two requests the same request


class RequestHandoff:
    """The Orchestrator's side of the hand-off, used INSIDE the cycle (Sector_Ops #46 Q3, #47 item 4): instead of an in-process live Publisher, the coordinator records a create-only
    request for each collected artifact of a CENTRAL Brain, and the recurring Publisher job publishes it; the Publisher's immutable history is the answer. OFF unless the cycle runs
    with --hand-off-publication. `store` is the Orchestrator's view (orchestrator_view; an overlay in a dry run, so nothing persists)."""

    def __init__(self, store, cutover: dict, run_id: str, clock):
        self.store, self.cutover, self.run_id, self._clock = store, cutover, run_id, clock
        self.written: list[str] = []

    def submit(self, ref: ArtifactRef) -> dict:
        """-> {requestKey, created}. A request already stored for the same artifact (same digest, execution, schema and approval) counts as submitted: a crash between the request
        write and the ledger write never produces a second request. A different request under the same key is an error, never overwritten."""
        entry = self.cutover.get(ref.brain_id) or {}
        if entry.get("state") != "CENTRAL":
            raise ValueError(f"{ref.brain_id} is not CENTRAL in the reviewed cutover document")
        req = build_request(ref, approval_ref=entry.get("approvalRef"), requested_at=self._clock().strftime("%Y-%m-%dT%H:%M:%SZ"), run_id=self.run_id)
        key = request_key(ref.brain_id, ref.artifact_id)
        have = self.store.get(key)
        if have is not None:
            old = json.loads(have)
            if {f: old.get(f) for f in _SAME} != {f: req[f] for f in _SAME}:
                raise ValueError(f"{key} already holds a different request")
            return {"requestKey": key, "created": False}
        write_request(self.store, req)
        self.written.append(key)
        return {"requestKey": key, "created": True}

    def outcome(self, brain_id: str, artifact_id: str) -> dict | None:
        """The Publisher job's decided LIVE record for this artifact, or None while it is still pending (a shadow or dry-run record never decides)."""
        for k in self.store.list(f"publishes/{brain_id}/"):
            if not k.endswith("/record.json"):
                continue
            try:
                r = json.loads(self.store.get(k))
            except (TypeError, ValueError):
                continue
            if r.get("mode") != LIVE_MODE or r.get("artifactId") != artifact_id:
                continue
            if (r.get("result") == "PUBLISHED" and r.get("live") and r.get("status") == "COMPLETE") or r.get("result") in FINAL_NOT_APPLIED:
                return r
        return None
