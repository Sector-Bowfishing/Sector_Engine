"""LivePublisher: the production publication door (repository implementation; no Brain is enabled, no client here is a production client).

Per artifact, in order, failing CLOSED at every step:
  authorization -> quarantine -> shared validation (the SHADOW validators, planner and registry, run in DRY_RUN: they persist nothing)
  -> SKIP on an unchanged fingerprint -> baseline reconciled? -> per-Brain apply lock -> live precondition (live publication == the baseline's)
  -> publisher key guard -> atomic apply (single update, or chunked MANIFEST-LAST) -> authoritative readback -> immutable record + head advance (generation-matched)
  -> score signal (S1).
dry_run() runs the identical preparation and returns the exact update that publish() would apply (dry-run/live parity).
The Publisher never writes /scores, /control, /engine, /jobs or platform health, never calculates a score, and never changes domain content.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from ..keys import check_update
from ..publisher import PublishHistory, PublisherMode, ShadowPublisher, ShadowSink
from ..publisher.canonical import sha256_ref
from ..publisher.model import Result
from ..publisher.plan import rtdb_record
from ..publisher.refs import ArtifactRef, artifact_location
from ..publisher.registry import Registry
from ..publisher.storage import PreconditionFailed
from ..publisher.validate import head_order
from . import apply as AP
from . import baseline as BL
from . import locks as LK
from .authorization import LiveAuthorization
from .model import (COMPLETE, LIVE_LIFECYCLES, LIVE_MODE, LiveError, LiveResult, NoRollbackTarget, NotAuthorized, RtdbAmbiguousFailure, RtdbDefiniteFailure)
from .security_model import assert_publisher_keys

DEFAULT_MAX_UPDATE_BYTES = 4 * 1024 * 1024


def _live_sections(sections):
    """The shadow evaluation labels a changed section "SHADOW"; a live record must never carry that word."""
    return [{**x, "result": "PUBLISHED" if x["result"] == "SHADOW" else x["result"]} for x in sections]


def _live_only(heads):
    return {k: h for k, h in heads.items() if h.get("live")}


def _iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class LivePublishResult:
    result: LiveResult
    record: dict | None = None
    updates: dict | None = None                   # the exact multi-location update (dry_run: what WOULD be applied)
    codes: list = field(default_factory=list)
    detail: str = ""
    score_signal: dict | None = None              # S1: only for PUBLISHED / RECOVERED / ROLLED_BACK
    calls: int = 0
    mode: str | None = None                       # SINGLE | CHUNKED
    mismatched: list = field(default_factory=list)

    @property
    def publish_id(self):
        return (self.record or {}).get("publishId")


class _LiveHistory(PublishHistory):
    """The baseline the validators compare against is the last LIVE head only. A head left by the SHADOW era (no `live` flag) is invisible here, so an artifact is
    never SKIPPED against a baseline that was never proven live (P4); head GENERATIONS are still the real ones, so advance_head stays compare-and-swap."""

    def head(self, brain_id, schema, scope="default"):
        h = super().head(brain_id, schema, scope)
        return h if h and h.get("live") else None


class _NoBaselineHistory(PublishHistory):
    """Rollback re-applies the previous artifact IN FULL, so it is evaluated against NO baseline (never a SKIP, every section changed)."""

    def head(self, brain_id, schema, scope="default"):
        return None


class _RollbackShadow(ShadowPublisher):
    """Identical validation; ONLY the ordering rule differs: an explicit, approved rollback is the one case where an older artifact may replace the baseline.
    The caller (LivePublisher.rollback) has already proven the target is exactly the previous publication of the current live head."""

    def _check_order(self, generated_at, changed_with_heads):
        return None


class LivePublisher:
    def __init__(self, registry: Registry, history: PublishHistory, rtdb, authorization: LiveAuthorization, *, clock=lambda: dt.datetime.now(dt.timezone.utc),
                 id_factory=lambda: str(uuid.uuid4()), release_resolver=None, max_update_bytes: int = DEFAULT_MAX_UPDATE_BYTES, on_published=None):
        if not isinstance(authorization, LiveAuthorization):
            raise TypeError("authorization must be a LiveAuthorization")
        self.registry, self.history, self.rtdb, self.auth = registry, history, rtdb, authorization
        self._clock, self._new_id, self.max_update_bytes, self._on_published = clock, id_factory, max_update_bytes, on_published
        kw = dict(mode=PublisherMode.DRY_RUN, clock=clock, id_factory=id_factory, release_resolver=release_resolver)
        live_view = _LiveHistory(history.store)
        self._shadow = ShadowPublisher(registry, live_view, ShadowSink(), **kw)
        self._raised = {}                             # brain -> the artifacts whose publish raised in this instance (one pass)
        self._rb_shadow = _RollbackShadow(registry, _NoBaselineHistory(history.store), ShadowSink(), **kw)

    # ------------------------------------------------------------------------------------------------------------------------------------
    def publish(self, ref: ArtifactRef) -> LivePublishResult:
        try:
            return self._run(ref, apply=True)
        except Exception:
            self._raised.setdefault(ref.brain_id, set()).add(ref.artifact_id)
            raise

    def dry_run(self, ref: ArtifactRef) -> LivePublishResult:
        """Same preparation as publish(); nothing is written anywhere (no lock, no record, no RTDB update). `updates` is what publish() would send."""
        return self._run(ref, apply=False)

    def _run(self, ref, apply: bool) -> LivePublishResult:
        now = _iso(self._clock())
        try:
            self.auth.check(ref.brain_id)
        except NotAuthorized as e:
            return LivePublishResult(LiveResult.NOT_AUTHORIZED, detail=str(e))
        q = LK.quarantined(self.history.store, ref.brain_id)
        if q:
            return LivePublishResult(LiveResult.QUARANTINED, detail=f"{ref.brain_id} is quarantined by {q.get('publishId')}: {q.get('reason')}; roll back or clear after review")
        wait = self._settle(ref, now) if apply else None
        if wait:
            return LivePublishResult(LiveResult.LOCK_BUSY, detail=wait)
        res = self._shadow.evaluate_reference(ref)
        rec = {**res.record, "mode": LIVE_MODE, "live": False}
        if res.is_rejection:
            if apply:
                self.history.append_record(rec)
            return LivePublishResult(LiveResult(res.result.value), rec, codes=res.codes)
        if rec.get("lifecycle") not in LIVE_LIFECYCLES:                          # structurally valid is not scientifically eligible for the canonical lane
            rec = {**rec, "result": LiveResult.REJECTED.value, "codes": ["LIFECYCLE_NOT_LIVE_ELIGIBLE"]}
            if apply:
                self.history.append_record(rec)
            return LivePublishResult(LiveResult.REJECTED, rec, codes=["LIFECYCLE_NOT_LIVE_ELIGIBLE"], detail=f"lifecycle {rec.get('lifecycle')!r} is not eligible for live publication")
        if res.result is Result.SKIP:
            if apply:
                self.history.append_record(rec)
            return LivePublishResult(LiveResult.SKIP, rec)
        return self._ready(ref, res, rec, now, apply)

    def _settle(self, ref, now):
        """Before an artifact is judged: if a storage error kept the publication that is live NOW from moving every baseline head, move the missing ones. Returns why the
        artifact must wait, or None. Writes only heads, never the database. "Live" is what the `publication` node names: a rolled-back publication is not, but one whose
        data was put back by hand under an unchanged node still is, exactly as if its heads had moved at once."""
        brain = ref.brain_id
        pub_key = f"brains/{brain}/publication"
        live = self.rtdb.get(pub_key)
        live = live if isinstance(live, dict) else {}
        publish_id = live.get("publishId")
        if not publish_id or live.get("artifactId") == ref.artifact_id:                 # the live artifact itself: _commit recovers it
            return None
        rec = self.history.get_record(brain, publish_id)
        if rec is None:                                                                 # applied, but its record could not be stored: its own request is retried
            return f"{live.get('artifactId')} failed part-way in this pass; it is retried on the next one" if live.get("artifactId") in self._raised.get(brain, ()) else None
        if not self._missing_heads(brain, rec):
            return None
        try:
            LK.acquire(self.history.store, brain, publish_id, now)
        except LK.LockBusy as e:
            return str(e)
        try:
            again = self.rtdb.get(pub_key)
            missing = self._missing_heads(brain, rec)
            if not missing or not isinstance(again, dict) or again.get("publishId") != publish_id:
                return "another run published or finished while this one was prepared; it is judged again next time"
            for s, gen in missing:
                self.history.advance_head(brain, s["artifactSchema"], s["scope"], self._pointer(rec, s), gen)
        finally:
            LK.release(self.history.store, brain, publish_id, now)
        return None

    def _missing_heads(self, brain, rec):
        """[(section, generation)] of a live record's changed sections whose head still has the generation the record saw before its publish."""
        if not rec.get("live") or rec.get("status") != COMPLETE:
            return []
        gens = rec.get("headGenerations") or {}
        due = [(s, gens.get(f"{s['artifactSchema']}/{s['scope']}")) for s in rec["sections"] if s["result"] == "PUBLISHED"]
        return [(s, g) for s, g in due if g is not None and self.history.head_generation(brain, s["artifactSchema"], s["scope"]) == g]

    @staticmethod
    def _pointer(rec, section):
        p = {"publishId": rec["publishId"], "artifactId": rec["artifactId"], "outputFingerprint": section["outputFingerprint"], "fingerprintAlgorithm": rec["fingerprintAlgorithm"],
             "generatedAt": rec["generatedAt"], "evaluatedAt": rec["evaluatedAt"], "live": True}
        return {**p, "rollbackOf": rec["rollback"]["fromPublishId"]} if rec.get("rollback") else p

    def _ready(self, ref, res, rec, now, apply) -> LivePublishResult:
        brain, plan = rec["brainId"], res.plan
        pub_key = plan.publication_key
        changed = [s for s in rec["sections"] if s["result"] == "SHADOW"]
        all_heads = self.history.heads(brain)
        moved = self._moved(rec, all_heads)
        if moved:
            return LivePublishResult(LiveResult.LOCK_BUSY, rec, detail=moved)
        heads = {(s["artifactSchema"], s["scope"]): all_heads.get((s["artifactSchema"], s["scope"])) for s in changed}
        store = self.history.store
        for (schema, scope), h in heads.items():
            if not BL.is_reconciled(store, brain, schema, scope, h):
                return LivePublishResult(LiveResult.BASELINE_UNRECONCILED, rec, detail=f"{schema}/{scope}: no live-reconciled baseline; run diff_against_live + acknowledge first")
        live_rec = {**rec, "result": LiveResult.PUBLISHED.value, "status": COMPLETE, "mode": LIVE_MODE, "live": True, "publishedAt": now,
                    "sections": _live_sections(rec["sections"])}
        updates = dict(plan.updates)
        live_rec["updateSha256"] = sha256_ref(AP.canonical_bytes({k: v for k, v in updates.items() if k != pub_key}))        # hash of the data update (the record cannot contain its own hash)
        updates[pub_key] = rtdb_record(live_rec)
        check_update(updates)
        try:
            assert_publisher_keys(brain, updates)
        except PermissionError as e:
            return LivePublishResult(LiveResult.REJECTED, rec, codes=["PATH_NOT_AUTHORIZED"], detail=str(e))
        expected_prev = self._expected_previous(brain, changed, all_heads)
        out = LivePublishResult(LiveResult.PUBLISHED, live_rec, updates, mode="SINGLE" if len(AP.canonical_bytes(updates)) <= self.max_update_bytes else "CHUNKED")
        if not apply:
            return out
        gens = {k: self.history.head_generation(brain, k[0], k[1]) for k in heads}
        pointers = {(s["artifactSchema"], s["scope"]): self._pointer(rec, s) for s in changed}
        return self._commit(brain=brain, updates=updates, pub_key=pub_key, rec_full={**live_rec, "pathSha256": rec.get("pathSha256"), "headGenerations": {f"{k[0]}/{k[1]}": g for k, g in gens.items()}},
                            pointers=pointers, gens=gens, expected_prev=expected_prev, new_artifact_id=rec["artifactId"], now=now, result_ok=LiveResult.PUBLISHED, mode=out.mode, judged=rec)

    @staticmethod
    def _moved(rec, heads):
        """Why this artifact must be judged again, or None: another run published since the evaluation, so what is changed, unchanged or older was judged on an old baseline.
        Answered LOCK_BUSY, with no record: the request waits for the next pass."""
        live = _live_only(heads)
        for s in rec["sections"]:
            h = live.get((s["artifactSchema"], s["scope"]))
            if (h["publishId"] if h else None) != s.get("previousPublishId"):
                return f"{s['artifactSchema']}/{s['scope']}: another run published while this one was prepared; it is judged again next time"
        if live and max(live.values(), key=head_order)["publishId"] != rec.get("previousPublishId"):
            return "another run published a section this artifact leaves out while this one was prepared; it is judged again next time"
        return None

    def _expected_previous(self, brain, changed, all_heads):
        """The artifactId live `publication` must currently show: the newest live head's artifact, or (first live publish of the changed sections) what the baseline
        acknowledgement saw. `publication` names the LAST publication, whichever sections it changed, so every section of the Brain counts: unchanged ones, and ones this artifact leaves out."""
        live = _live_only(all_heads)
        if any((s["artifactSchema"], s["scope"]) in live for s in changed):
            return max(live.values(), key=head_order)["artifactId"]
        for s in changed:
            ack = BL.acknowledgement(self.history.store, brain, s["artifactSchema"], s["scope"])
            if ack:
                return ack.get("liveArtifactId")
        return None

    # ------------------------------------------------------------------------------------------------------------------------------------
    def _plan_for_baseline(self, ref):
        self.auth.check(ref.brain_id)
        res = self._shadow.evaluate_reference(ref)
        if res.plan is None:
            raise LiveError(f"nothing to reconcile: {res.result.value} {res.codes}")
        return res

    def baseline_diff(self, ref: ArtifactRef) -> dict:
        """READ-ONLY: diff of the artifact's plan against what is live (GET only). Review this before acknowledging."""
        res = self._plan_for_baseline(ref)
        return BL.diff_against_live(self.rtdb, ref.brain_id, res.plan.updates)

    def acknowledge_baseline(self, ref: ArtifactRef, *, approval_ref: str) -> dict:
        """Record the DELIBERATE first-live baseline for every changed section of this artifact (diff recomputed now, so the record reflects current live state)."""
        res = self._plan_for_baseline(ref)
        diff = BL.diff_against_live(self.rtdb, ref.brain_id, res.plan.updates)
        live_pub = self.rtdb.get(res.plan.publication_key)
        live_id = live_pub.get("artifactId") if isinstance(live_pub, dict) else None
        now = _iso(self._clock())
        for s in res.record["sections"]:
            if s["result"] == "SHADOW":
                BL.acknowledge(self.history.store, ref.brain_id, s["artifactSchema"], s["scope"], diff=diff, approval_ref=approval_ref, now=now, live_artifact_id=live_id)
        return diff

    def _commit(self, *, brain, updates, pub_key, rec_full, pointers, gens, expected_prev, new_artifact_id, now, result_ok, mode, judged=None) -> LivePublishResult:
        store = self.history.store
        publish_id = rec_full["publishId"]
        try:
            LK.acquire(store, brain, publish_id, now)
        except LK.LockBusy as e:
            return LivePublishResult(LiveResult.LOCK_BUSY, rec_full, detail=str(e))
        try:
            moved = self._moved(judged, self.history.heads(brain)) if judged else None         # again, now that no run can move them
            if moved:
                return LivePublishResult(LiveResult.LOCK_BUSY, rec_full, detail=moved)
            live_pub = self.rtdb.get(pub_key)
            lp = live_pub if isinstance(live_pub, dict) else {}
            pending = lp.get("pending") if isinstance(lp.get("pending"), dict) else None
            already = lp.get("artifactId") == new_artifact_id and lp.get("status") == COMPLETE and result_ok is not LiveResult.ROLLED_BACK
            if already:
                same_marker = all(lp.get(f) == updates[pub_key].get(f) for f in ("artifactId", "outputFingerprint", "status"))
                if same_marker and not AP.readback(self.rtdb, {k: v for k, v in updates.items() if k != pub_key}):
                    rec_ = self._recover(brain, rec_full, pointers, gens, lp.get("publishId"), now)
                    rec_.updates = updates
                    return rec_                                                                                  # an earlier attempt applied it: finalise, do not re-apply
            elif pending and pending.get("artifactId") != new_artifact_id:
                return self._fail(LiveResult.PRECONDITION_FAILED, rec_full, f"an interrupted publication of {pending.get('artifactId')} is pending; resume or roll it back first", now)
            elif not pending and lp.get("artifactId") != expected_prev:
                return self._fail(LiveResult.PRECONDITION_FAILED, rec_full, f"live publication is {lp.get('artifactId')!r}, the baseline expects {expected_prev!r}", now)
            marker = {"artifactId": new_artifact_id, "publishId": publish_id, "startedAt": now}
            calls, kind = 0, mode
            try:
                kind, calls = AP.apply_plan(self.rtdb, updates, pub_key, max_update_bytes=self.max_update_bytes, pending_marker=marker)
            except (RtdbDefiniteFailure, RtdbAmbiguousFailure) as e:
                bad = AP.readback(self.rtdb, updates)
                if bad:
                    now_pub = self.rtdb.get(pub_key)
                    if isinstance(now_pub, dict) and now_pub.get("artifactId") == new_artifact_id and now_pub.get("status") == COMPLETE:
                        return self._mismatch(brain, rec_full, bad, now, "apply raised and the authoritative marker is new but data differs")
                    return self._fail(LiveResult.APPLY_FAILED, rec_full, f"{type(e).__name__}: {e}; previous release remains authoritative", now)
            bad = AP.readback(self.rtdb, updates)
            if bad:
                return self._mismatch(brain, rec_full, bad, now, "authoritative readback differs from the plan")
            fin = self._finalise(brain, rec_full, pointers, gens, now, result_ok, calls, kind)
            fin.updates = updates
            return fin
        finally:
            LK.release(store, brain, publish_id, now)

    def _recover(self, brain, rec_full, pointers, gens, orig_publish_id, now) -> LivePublishResult:
        """A previous attempt applied and verified this exact publication but died before the baseline moved. Finish under THAT attempt's publishId: no second write."""
        rec = self.history.get_record(brain, orig_publish_id)
        if rec is None:
            rec = {**rec_full, "publishId": orig_publish_id, "result": LiveResult.PUBLISHED.value, "status": COMPLETE, "recovered": True}
            self.history.append_record(rec)
        ptrs = {k: {**v, "publishId": orig_publish_id} for k, v in pointers.items()}
        try:
            for (schema, scope), ptr in ptrs.items():
                self.history.advance_head(brain, schema, scope, ptr, gens[(schema, scope)])
        except PreconditionFailed as e:
            LK.quarantine(self.history.store, brain, orig_publish_id, f"HEAD_ADVANCE_FAILED during recovery: {e}", now)
            return LivePublishResult(LiveResult.QUARANTINED, rec, detail="recovery could not move the baseline head")
        signal = {"brainId": brain, "artifactId": rec["artifactId"], "publishId": orig_publish_id, "reason": "PUBLICATION_COMPLETE"}
        if self._on_published:
            try:
                self._on_published(signal)
            except Exception:
                pass
        return LivePublishResult(LiveResult.RECOVERED, rec, score_signal=signal, calls=0, mode="RECOVERED")

    def _finalise(self, brain, rec_full, pointers, gens, now, result, calls, kind) -> LivePublishResult:
        rec = {**rec_full, "result": result.value if result is not LiveResult.RECOVERED else LiveResult.PUBLISHED.value, "status": COMPLETE, "applyMode": kind}
        if result is LiveResult.RECOVERED:
            rec["recovered"] = True
        try:
            self.history.append_record(rec)
            for (schema, scope), ptr in pointers.items():
                self.history.advance_head(brain, schema, scope, ptr, gens[(schema, scope)])
        except PreconditionFailed as e:
            LK.quarantine(self.history.store, brain, rec["publishId"], f"HEAD_ADVANCE_FAILED after a verified live apply: {e}", now)
            return LivePublishResult(LiveResult.QUARANTINED, rec, detail="live apply verified but the baseline head moved concurrently")
        signal = {"brainId": brain, "artifactId": rec["artifactId"], "publishId": rec["publishId"], "reason": "PUBLICATION_COMPLETE"}
        if self._on_published:
            try:
                self._on_published(signal)
            except Exception as e:                      # a score-signal failure never undoes a verified publication
                rec["scoreSignalError"] = repr(e)[:200]
        return LivePublishResult(result, rec, score_signal=signal, calls=calls, mode=kind)

    def _fail(self, result, rec_full, detail, now) -> LivePublishResult:
        rec = {**rec_full, "result": result.value, "status": "FAILED", "live": False}
        rec.pop("publishedAt", None)
        self.history.append_record(rec)
        return LivePublishResult(result, rec, detail=detail)

    def _mismatch(self, brain, rec_full, bad, now, why) -> LivePublishResult:
        rec = {**rec_full, "result": LiveResult.READBACK_MISMATCH.value, "status": "FAILED", "mismatchedKeys": bad[:50]}
        self.history.append_record(rec)
        LK.quarantine(self.history.store, brain, rec["publishId"], why, now)
        return LivePublishResult(LiveResult.READBACK_MISMATCH, rec, detail=why, mismatched=bad)

    # ------------------------------------------------------------------------------------------------------------------------------------
    def rollback(self, brain_id: str, publish_id: str, *, approval_ref: str, reason: str) -> LivePublishResult:
        """Explicit, reviewed rollback of the CURRENT live publication to the publication before it.
        Recovery operation: re-apply the previous immutable artifact (validated by the same validators; only the ordering rule is waived), PLUS typed deletes for
        every path the rolled-back publication wrote and the previous one did not. Verified by readback; clears a quarantine only when verified."""
        now = _iso(self._clock())
        if not (isinstance(approval_ref, str) and approval_ref.strip() and isinstance(reason, str) and reason.strip()):
            raise ValueError("rollback requires an approval reference and a reason")
        try:
            self.auth.check(brain_id)
        except NotAuthorized as e:
            return LivePublishResult(LiveResult.NOT_AUTHORIZED, detail=str(e))
        cur = self.history.get_record(brain_id, publish_id)
        verified_live = bool(cur) and cur.get("status") == COMPLETE and cur.get("live")
        quarantine_source = bool(cur) and LK.quarantined(self.history.store, brain_id) and cur.get("result") == LiveResult.READBACK_MISMATCH.value
        if not (verified_live or quarantine_source):
            raise NoRollbackTarget(f"{publish_id} is not a COMPLETE live publication of {brain_id} (nor the readback-mismatch that quarantined it)")
        target = self.history.rollback_reference(brain_id, publish_id)
        if target is None or not target["artifactStored"]:
            raise NoRollbackTarget(f"no restorable previous publication before {publish_id}")
        prior = self.history.get_record(brain_id, target["restorePublishId"])
        data = self.history.read_artifact_bytes(brain_id, target["artifactId"])
        art = self.history.get_artifact(brain_id, target["artifactId"])
        ref = ArtifactRef(brain_id, target["artifactId"], artifact_location(brain_id, target["artifactId"]), sha256_ref(data), art["lineage"]["executionId"],
                          art["lineage"]["artifactSchema"])
        res = self._rb_shadow.evaluate_reference(ref)
        if res.is_rejection or res.result is Result.SKIP:
            raise NoRollbackTarget(f"previous artifact is not restorable: {res.result.value} {res.codes}")
        plan, rec = res.plan, res.record
        pub_key = plan.publication_key
        held = {(s["artifactSchema"], s["scope"]) for s in rec["sections"]}
        lost = [f"{s['artifactSchema']}/{s['scope']} (its publication before that: {s.get('previousPublishId') or 'none'})" for s in cur.get("sections", ())
                if s["result"] == "PUBLISHED" and (s["artifactSchema"], s["scope"]) not in held]
        if lost:                                                                  # its paths would count as new and be deleted, whatever was there before
            raise NoRollbackTarget(f"the publication before {publish_id} does not hold {', '.join(lost)}; rolling back would delete that data, and could not put back what was there before")
        orphans = sorted(k for k in (cur.get("pathSha256") or {}) if k not in plan.updates and k != pub_key)
        rollback_rec = {**rec, "result": LiveResult.ROLLED_BACK.value, "status": COMPLETE, "mode": LIVE_MODE, "live": True, "publishedAt": now, "sections": _live_sections(rec["sections"]),
                        "rollback": {"fromPublishId": publish_id, "restoredPublishId": prior["publishId"], "approvalRef": approval_ref, "reason": reason[:200]}}
        updates = dict(plan.updates)
        updates.update({k: None for k in orphans})
        updates[pub_key] = rtdb_record(rollback_rec)
        check_update(updates)
        assert_publisher_keys(brain_id, updates)
        changed = [s for s in rec["sections"] if s["result"] == "SHADOW"]
        gens = {(s["artifactSchema"], s["scope"]): self.history.head_generation(brain_id, s["artifactSchema"], s["scope"]) for s in changed}
        pointers = {(s["artifactSchema"], s["scope"]): self._pointer(rollback_rec, s) for s in changed}
        full = {**rollback_rec, "pathSha256": rec.get("pathSha256"), "rollbackDeletes": orphans, "headGenerations": {f"{k[0]}/{k[1]}": g for k, g in gens.items()}}
        out = self._commit(brain=brain_id, updates=updates, pub_key=pub_key, rec_full=full, pointers=pointers, gens=gens, expected_prev=cur["artifactId"],
                           new_artifact_id=rec["artifactId"], now=now, result_ok=LiveResult.ROLLED_BACK,
                           mode="SINGLE" if len(AP.canonical_bytes(updates)) <= self.max_update_bytes else "CHUNKED")
        if out.result is LiveResult.ROLLED_BACK and LK.quarantined(self.history.store, brain_id):
            LK.clear_quarantine(self.history.store, brain_id, out.publish_id, now)
        return out
