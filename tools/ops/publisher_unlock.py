#!/usr/bin/env python3
"""OWNER TOOL: get one Brain publishing again after the central Publisher locked it.

The Publisher stops a Brain in two ways, and the watchdog then halts EVERY Brain until it is dealt with:
  quarantine   a publish was sent and the read-back did not match, or its bookkeeping could not be finished
  stuck lock   a Publisher run died while publishing, so its lock was never released
`watchdog.py clear` lifts neither. This tool does, for any Brain published centrally. Run by the owner, in Cloud Shell, with their own gcloud login, from a
checkout of the commit the Publisher is deployed from (if that commit is older than this tool, the tool prints how to add it). It changes no IAM and no
switch. Nothing deploys or schedules it.

  python3 tools/ops/publisher_unlock.py show [--brain B]                                read-only: what is locked, why, and what each way out would do
  python3 tools/ops/publisher_unlock.py unlock   --brain B <who>                        go FORWARD: lift the lock and quarantine; the next pass publishes
  python3 tools/ops/publisher_unlock.py rollback --brain B <who>                        go BACK: put the previous publication live again, then lift them
  <who> is: --changed-by <name> --approval-ref <the #51 comment> --reason "<why>"

Before either way out is offered, the real Publisher code is run against the real data with every write kept in memory. If that rehearsal does not end well,
the tool refuses and writes nothing. `unlock` and `rollback` need the scheduler PAUSED and nothing running, and ask for a typed confirmation.

Know before choosing
  * `unlock` usually means the locked artifact is published again by the next pass. Use it when the cause was passing (a lost connection, a killed job).
  * `rollback` does not stop that either when the bad publish never completed: its artifact is still waiting. The tool says so. If the values themselves are bad,
    switch the Brain off before resuming.
  * A Brain's first live publication has nothing to roll back to.
  * Customer copies (customer/lakes/...) are written by the Publisher job after a good publish. `rollback` does not touch them; the next good publish does.

Neither way resumes anything or clears the watchdog; the last lines say how. Evidence (0700, never commit) goes to ~/publisher-unlock-evidence/<time>/."""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wind_first_publish as W  # noqa: E402  (its gcloud runner, its log and its Stop; it also puts jobs/brain_platform on the path)
from sector_brain_platform import cycle_watchdog as WD, publication_requests as PR, publication_stage as PS  # noqa: E402
from sector_brain_platform.publisher.canonical import canonical_bytes  # noqa: E402
from sector_brain_platform.publisher.storage import OverlayObjectStore, PreconditionFailed  # noqa: E402
from sector_brain_platform.publisher_live import locks as LK  # noqa: E402
from sector_brain_platform.publisher_live.model import COMPLETE, LiveResult  # noqa: E402

Stop, say = W.Stop, W.say
OWN_FILES = ("tools/ops/publisher_unlock.py", "tools/ops/wind_first_publish.py")
#: what the next pass may end in for `unlock` to be safe: it publishes, finishes an earlier publish, has nothing new, or asks for a first-publish review
GOOD_NEXT = (LiveResult.PUBLISHED, LiveResult.RECOVERED, LiveResult.SKIP, LiveResult.BASELINE_UNRECONCILED)


def _parts(path):
    return [p for p in path.split("/") if p]


class RehearsalDb:
    """Reads the real database; keeps every write in memory and shows it to later reads, as the real database would."""

    def __init__(self, db):
        self._db, self.writes = db, []

    def update(self, updates):
        self.writes += [(_parts(k), copy.deepcopy(v)) for k, v in updates.items()]

    def get(self, path):
        want, start, node = _parts(path), 0, None
        for i in range(len(self.writes) - 1, -1, -1):                   # the newest write at or above this path decides it; then the ones below it
            at, value = self.writes[i]
            if want[:len(at)] == at:
                node, start = copy.deepcopy(value), i + 1
                for p in want[len(at):]:
                    node = node.get(p) if isinstance(node, dict) else None
                break
        else:
            node = copy.deepcopy(self._db.get(path))
        for at, value in self.writes[start:]:
            if len(at) > len(want) and at[:len(want)] == want:
                node = self._below(node, at[len(want):], value)
        return node

    @classmethod
    def _below(cls, node, rest, value):
        """`node` with `value` written at `rest`. None removes, and a parent left empty goes too, as in the real database."""
        node = dict(node) if isinstance(node, dict) else {}
        new = cls._below(node.get(rest[0]), rest[1:], value) if len(rest) > 1 else copy.deepcopy(value)
        if new is None:
            node.pop(rest[0], None)
        else:
            node[rest[0]] = new
        return node or None


class Unlocker:
    """One Brain. `view` is the Publisher's view of the artifact store, `db` its guarded database client, `make_live(view, db)` builds a LivePublisher."""

    def __init__(self, brain, *, view, db, make_live, cutover, now):
        self.brain, self.view, self.db, self.make_live, self.cutover, self.now = brain, view, db, make_live, cutover, now
        self.lock, self.lock_gen = self._marker(LK.lock_key(brain), "HELD")
        self.quarantine, self.quarantine_gen = self._marker(LK.quarantine_key(brain), "QUARANTINED")

    def _marker(self, key, state):
        """(document, generation) when it stands, else (None, generation). The generation is read first: a change in between is then refused at the write."""
        gen = self.view.generation(key)
        body = self.view.get(key)
        doc = json.loads(body) if body else {}
        return (doc if doc.get("state") == state else None), gen

    @property
    def blocked(self):
        return bool(self.lock or self.quarantine)

    def node(self, db=None):
        n = (db or self.db).get(f"brains/{self.brain}/publication")
        return n if isinstance(n, dict) else {}

    def iso(self):
        return self.now().astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def lock_age_min(self):
        try:
            return (self.now() - dt.datetime.fromisoformat(str(self.lock.get("since")).replace("Z", "+00:00"))).total_seconds() / 60
        except (ValueError, TypeError):
            return float("inf")                                          # no usable time: the watchdog counts it as stuck too

    def rollback_id(self):
        return (self.quarantine or {}).get("publishId") or self.node().get("publishId")

    # ---- the rehearsal: real code, real data, writes in memory -------------------------------------------------------------------------------------
    def _rehearse(self):
        view, db = OverlayObjectStore(self.view), RehearsalDb(self.db)
        return view, db, self.make_live(view, db)

    def _next(self, view, db, live):
        """What the next Publisher pass would do for this Brain. -> (ok, artifactId or None, result text, paths)."""
        todo, problems = PR.pending(view, self.brain, self.cutover)
        if not todo:
            if problems:
                return False, None, f"requests the Publisher cannot use: {problems[:2]}", 0
            ok, why = self._coherent(view, db)
            return ok, None, why, 0
        ref = todo[0][1]
        out = live.publish(ref)
        return out.result in GOOD_NEXT, ref.artifact_id, f"{out.result.value} {out.detail}".strip(), len(out.updates or {}) if out.result is LiveResult.PUBLISHED else 0

    def _coherent(self, view, db):
        """With nothing waiting there is no publish to rehearse: then the live publication must be the one the Publisher's own bookkeeping expects."""
        heads = [json.loads(view.get(k)) for k in view.list(f"publishes/{self.brain}/_heads/")]
        heads = [h for h in heads if h.get("live")]
        node = self.node(db)
        newest = max(heads, key=lambda h: (h.get("evaluatedAt", ""), h["publishId"]), default=None)
        if newest and node.get("artifactId") == newest["artifactId"] and node.get("status") == COMPLETE and not node.get("pending"):
            return True, "nothing is waiting, and the live publication matches the Publisher's records"
        return False, "nothing is waiting, and the live publication does not match the Publisher's records"

    def rehearse_unlock(self):
        view, db, live = self._rehearse()
        self._lift(view)
        return self._next(view, db, live)

    def rehearse_rollback(self, publish_id, approval_ref="rehearsal", reason="rehearsal"):
        """-> (result or None, why not, next pass as in _next or None)."""
        view, db, live = self._rehearse()
        if self.lock:
            view.put(LK.lock_key(self.brain), canonical_bytes({"state": "RELEASED"}))
        try:
            out = live.rollback(self.brain, publish_id, approval_ref=approval_ref, reason=reason)
        except Exception as e:                                           # noqa: BLE001 - no target, a missing record, an unusable artifact: all mean "not this way"
            return None, f"{type(e).__name__}: {e}", None
        if out.result is not LiveResult.ROLLED_BACK:
            return None, f"{out.result.value} {out.detail}", None
        return out, "", self._next(view, db, live)

    # ---- the writes ---------------------------------------------------------------------------------------------------------------------------------
    def _lift(self, view, only_lock=False, **who):
        """Release what stands, keeping the old document as evidence. Refused if either changed since it was read."""
        for key, doc, gen, state in ((LK.lock_key(self.brain), self.lock, self.lock_gen, "RELEASED"),
                                     (LK.quarantine_key(self.brain), None if only_lock else self.quarantine, self.quarantine_gen, "CLEARED")):
            if doc:
                try:
                    view.put(key, canonical_bytes({"state": state, "at": self.iso(), "liftedBy": "tools/ops/publisher_unlock.py", **who, "previous": doc}),
                             if_generation_match=gen)
                except PreconditionFailed:
                    raise Stop(f"{key} changed while this ran: something else is working on {self.brain}. Run `show` again") from None

    def unlock(self, **who):
        self._lift(self.view, **who)
        if type(self)(self.brain, view=self.view, db=self.db, make_live=self.make_live, cutover=self.cutover, now=self.now).blocked:
            raise Stop("the lock or quarantine still reads as standing")

    def rollback(self, publish_id, *, approvalRef, reason, **who):
        self._lift(self.view, only_lock=True, approvalRef=approvalRef, reason=reason, **who)
        out = self.make_live(self.view, self.db).rollback(self.brain, publish_id, approval_ref=approvalRef, reason=reason)
        if out.result is not LiveResult.ROLLED_BACK:
            raise Stop(f"the rollback ended {out.result.value}: {out.detail}")
        return out


# ---- the command ---------------------------------------------------------------------------------------------------------------------------------------
def check_publisher_checkout(cloud):
    """The rehearsal only means something with the Publisher's own code and releases, so run from the commit it is deployed from. Only this tool's own files may
    differ: they are newer than some deployed commits."""
    changed = {line.split()[-1] for line in cloud.read(["git", "status", "--porcelain"], "the checkout").splitlines()} - set(OWN_FILES)
    if changed:
        raise Stop(f"this checkout has local changes: {sorted(changed)[:5]}")
    sha = cloud.read(["git", "rev-parse", "HEAD"], "the checkout's commit")
    commit = (cloud.job(W.PUBLISHER)["metadata"].get("labels") or {}).get("commit") or ""
    if len(commit) < 12 or not sha.startswith(commit):
        raise Stop(f"{W.PUBLISHER} is deployed from '{commit}' and this checkout is {sha[:12]}. Run these, then this tool again:\n"
                   f"  git fetch -q origin && git checkout -q --detach {commit}\n  git checkout -q origin/main -- {' '.join(OWN_FILES)}")
    return sha


def check_quiet(cloud):
    if cloud.scheduler() != "PAUSED":
        raise Stop("pause the scheduler first (GitHub Actions, ops-control)")
    if cloud.busy():
        raise Stop("a cycle or a publish is still running; wait until it ends, then run this again")


def describe(u):
    n = u.node()
    say(f"\n{u.brain}: live publication {n.get('publishId')} ({n.get('status')}), artifact {n.get('artifactId')}")
    if n.get("pending"):
        say(f"  an unfinished publish of {n['pending'].get('artifactId')} is marked in the database")
    if u.quarantine:
        say(f"  QUARANTINED since {u.quarantine.get('at')} by publish {u.quarantine.get('publishId')}: {u.quarantine.get('reason')}")
    if u.lock:
        say(f"  LOCK HELD since {u.lock.get('since')} by publish {u.lock.get('publishId')}")
    if not u.blocked:
        say("  not locked")


def say_next(nxt, after):
    ok, artifact, text, paths = nxt
    say(f"  {after}, the next Publisher pass would take: {artifact or 'nothing'}")
    say(f"    result: {text}" + (f" ({paths} paths written)" if paths else ""))
    return ok


def show(u):
    describe(u)
    if not u.blocked:
        return
    say("  rehearsing both ways out (reads only, can take a few minutes) ...")
    ok = say_next(u.rehearse_unlock(), "after `unlock`")
    say(f"    unlock: {'POSSIBLE' if ok else 'REFUSED'}")
    pid = u.rollback_id()
    out, why, nxt = u.rehearse_rollback(pid) if pid else (None, "no publication to roll back", None)
    if out is None:
        say(f"    rollback: NOT POSSIBLE ({why})")
        return
    say(f"  `rollback` would put publication {out.record['rollback']['restoredPublishId']} back: {len(out.updates)} paths, {len(out.record['rollbackDeletes'])} of them removed")
    say_next(nxt, "after `rollback`")
    say("    rollback: POSSIBLE")


def act(cloud, u, a, evidence, ask):
    describe(u)
    if not u.blocked:
        raise Stop(f"{u.brain} is not locked")
    if u.lock and u.lock_age_min() < WD.load_policy()["lockHeldMaxMinutes"]:
        raise Stop(f"the lock is only {int(u.lock_age_min())} minutes old; a publish may still be running somewhere. Try again later")
    who = {"changedBy": a.changed_by, "approvalRef": a.approval_ref, "reason": a.reason}
    record = {"brain": u.brain, "command": a.cmd, "lock": u.lock, "quarantine": u.quarantine, "publication": u.node(), **who}
    say("  rehearsing (reads only, can take a few minutes) ...")
    if a.cmd == "unlock":
        nxt = u.rehearse_unlock()
        if not say_next(nxt, "after `unlock`"):
            raise Stop("the next publish would not end well, so unlocking would only halt everything again; nothing was written. Look at `show` for a rollback")
    else:
        pid = u.rollback_id()
        if not pid:
            raise Stop("there is no publication to roll back")
        out, why, nxt = u.rehearse_rollback(pid, a.approval_ref, a.reason)
        if out is None:
            raise Stop(f"this rollback is not possible: {why}; nothing was written")
        say(f"  puts publication {out.record['rollback']['restoredPublishId']} back: {len(out.updates)} paths, {len(out.record['rollbackDeletes'])} of them removed")
        if not say_next(nxt, "after `rollback`"):
            say("  The pass after the rollback would not end well: switch this Brain off before resuming.")
        record["publishId"], record["before"] = pid, {p: u.db.get(p) for p in sorted(out.updates)}
    with open(os.path.join(evidence, "before.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
    word = f"{a.cmd.upper()} {u.brain}"
    if ask(f"Type {word} to go on (anything else stops): ") != word:
        raise Stop("not confirmed; nothing was written")
    check_quiet(cloud)                                                   # the rehearsal and the prompt took time
    if a.cmd == "unlock":
        u.unlock(**who)
        say(f"DONE: {u.brain} is unlocked.")
    else:
        done = u.rollback(pid, **who)
        say(f"DONE: {u.brain} is rolled back and unlocked. Publication {done.publish_id} is live and was read back.")
    say(f"Evidence (private, never commit): {evidence}")
    if nxt[1]:
        say(f"\nThe next pass takes artifact {nxt[1]}. If that artifact is the bad one, switch the Brain off before resuming:")
        say(f"  python3 tools/ops/execution_control.py brain --brain {u.brain} --disable --changed-by {a.changed_by} --reason \"{a.cmd} reviewed\"")
    say("\nNothing is resumed. The failed publish still trips the watchdog, so clear it, check it, then resume:")
    say(f"  python3 tools/ops/watchdog.py clear --changed-by {a.changed_by} --approval-ref '{a.approval_ref}' --reason \"{u.brain} {a.cmd} done\"")
    say("  python3 tools/ops/watchdog.py check")
    say("  OWNER_APPROVAL_REF='<approvalRef from execution_control.py show>' bash tools/ops/resume-orchestrator.sh")


def release_dirs():
    """{brainId: its packaged knowledge release}, the folders the Publisher's deploy script stages."""
    out = {}
    base = os.path.join(W.ROOT, "brains")
    for d in sorted(os.listdir(base)):
        p = os.path.join(base, d, "brain.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                out[json.load(fh)["brainId"]] = os.path.join(base, d, "runtime")
    return out


def connect(brain, cutover):
    """The real clients, with the owner's own gcloud token."""
    from sector_brain_platform.object_bucket import GcsRestObjectStore
    from sector_brain_platform.publisher import PublishHistory, default_registry
    from sector_brain_platform.publisher_live.authorization import BrainAuthorization, LiveAuthorization
    from sector_brain_platform.publisher_live.publisher import LivePublisher
    from sector_brain_platform.publisher_live.release_resolver import PackagedReleaseResolver
    from sector_brain_platform.publisher_live.rtdb_client import RtdbRestPublisherClient
    from sector_brain_platform.rtdb import TokenProvider
    os.environ.pop("BRAIN_ACCESS_TOKEN", None)                          # never a runner's token: this runs as the owner
    tokens = TokenProvider("gcloud")
    resolver = PackagedReleaseResolver(release_dirs()[brain], brain, require_approved=True)
    auth = LiveAuthorization(BrainAuthorization(brain, cutover[brain]["approvalRef"]))
    return Unlocker(brain, view=PR.publisher_job_view(GcsRestObjectStore(W.BUCKET, tokens)), cutover=cutover, now=lambda: dt.datetime.now(dt.timezone.utc),
                    db=RtdbRestPublisherClient(W.RTDB, brain_id=brain, tokens=tokens, armed=True),
                    make_live=lambda view, db: LivePublisher(default_registry(), PublishHistory(view), db, auth, release_resolver=resolver))


def main(argv=None, *, cloud=None, connect=connect, ask=input, cutover_path=W.CUTOVER) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show").add_argument("--brain")
    for name in ("unlock", "rollback"):
        p = sub.add_parser(name)
        for flag in ("--brain", "--changed-by", "--approval-ref", "--reason"):
            p.add_argument(flag, required=True)
    a = ap.parse_args(argv)
    cloud = cloud or W.Cloud()
    try:
        cut, problems = PS.load_cutover(cutover_path)
        if problems or not cut:
            raise Stop(f"publication-cutover.json is not usable: {problems[:3]}")
        central = sorted(b for b, e in cut.items() if e.get("state") == "CENTRAL")
        if a.brain and a.brain not in central:
            raise Stop(f"{a.brain} is not published centrally in this commit; known: {', '.join(central)}")
        if a.cmd != "show" and not all(x.strip() for x in (a.changed_by, a.approval_ref, a.reason)):
            raise Stop("--changed-by, --approval-ref and --reason must not be empty")
        say(f"commit {check_publisher_checkout(cloud)[:12]}")
        if a.cmd == "show":
            for b in [a.brain] if a.brain else central:
                show(connect(b, cut))
            return 0
        evidence = os.path.join(os.path.expanduser("~"), "publisher-unlock-evidence", dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ"))
        os.makedirs(evidence, mode=0o700)
        W.LOG[:] = [open(os.path.join(evidence, "run.log"), "a", encoding="utf-8")]
        check_quiet(cloud)
        act(cloud, connect(a.brain, cut), a, evidence, ask)
        return 0
    except (Exception, KeyboardInterrupt) as e:                         # noqa: BLE001 - whatever went wrong, say where things stand
        say(f"\nSTOP: {e if isinstance(e, Stop) else f'{type(e).__name__}: {e}'}")
        if a.cmd != "show":
            say("Do not resume the scheduler yet. Run `show` to see where things stand, and post this on Sector_Ops #51.")
        return 1
    finally:
        while W.LOG:
            try:
                W.LOG.pop().close()
            except OSError:                                             # a full disk: the terminal has the text
                pass


if __name__ == "__main__":
    sys.exit(main())
