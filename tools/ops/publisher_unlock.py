#!/usr/bin/env python3
"""OWNER TOOL: get one Brain publishing again after the central Publisher locked it.

The Publisher stops a Brain in two ways, and the watchdog then halts EVERY Brain until it is dealt with:
  quarantine   a publish was sent and the read-back did not match, or its bookkeeping could not be finished
  stuck lock   a Publisher run died while publishing, so its lock was never released
`watchdog.py clear` lifts neither. This tool does, for any Brain published centrally. Run by the owner, in Cloud Shell, with their own gcloud login, from a
checkout of the commit the Publisher is deployed from (if that commit is older than this tool, the tool prints how to add it). It changes no IAM and no
switch. Nothing deploys or schedules it.

  python3 tools/ops/publisher_unlock.py show [--brain B]       read-only: what is locked, why, and what the waiting publishes would do
  python3 tools/ops/publisher_unlock.py unlock --brain B --changed-by <name> --approval-ref <the #51 comment> --reason "<why>"

`unlock` lifts the lock and the quarantine. If a run died after publishing but before its bookkeeping was complete, it also completes that. It never writes the
Brain database. First the real Publisher code is run against the real data with every write kept in memory; if the waiting publishes would not end well, the tool
refuses and writes nothing. It needs the scheduler PAUSED and nothing running, and asks for a typed confirmation. If it is interrupted, run it again (it may ask you to wait 30 minutes first).

Know before choosing
  * The locked artifact is usually still waiting, so the next pass publishes it again. The tool lists what goes out. If its values are bad, switch the Brain
    off before resuming.
  * Unlock before deploying a new knowledge release for that Brain. Afterwards the waiting artifact is refused for its old
    release, and the unlock may be too.
  * It does not go back to an older publication. If that is what is needed, or the tool refuses, post on #51.

It resumes nothing and does not clear the watchdog; the last lines say how. Evidence (0700, never commit) goes to ~/publisher-unlock-evidence/<time>/."""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wind_first_publish as W  # noqa: E402  (its gcloud runner, its log and its Stop; it also puts jobs/brain_platform on the path)
from sector_brain_platform import cycle_watchdog as WD, publication_requests as PR, publication_stage as PS  # noqa: E402
from sector_brain_platform.publisher.canonical import canonical_bytes, sha256_ref  # noqa: E402
from sector_brain_platform.publisher.refs import ArtifactRef, artifact_location  # noqa: E402
from sector_brain_platform.publisher.storage import OverlayObjectStore, PreconditionFailed  # noqa: E402
from sector_brain_platform.publisher_live import locks as LK  # noqa: E402
from sector_brain_platform.publisher_live.model import COMPLETE, LiveResult  # noqa: E402

Stop, say = W.Stop, W.say
OWN_FILES = ("tools/ops/publisher_unlock.py", "tools/ops/wind_first_publish.py")
#: decided once and never retried: the pass moves on to the next artifact (the watchdog still counts each one)
REFUSED_ONCE = (LiveResult.REJECTED, LiveResult.FAILED_VALIDATION)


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


class ReadOnlyDb:
    """What the real run gets: this tool never writes the Brain database."""

    def __init__(self, db):
        self._db = db

    def get(self, path):
        return self._db.get(path)

    def update(self, updates):
        raise PermissionError("publisher_unlock never writes the Brain database")


class Unlocker:
    """One Brain. `view` is the Publisher's view of the artifact store, `db` a database reader, `make_live(view, db, later)` builds a
    LivePublisher whose clock runs `later` seconds ahead."""

    def __init__(self, brain, *, view, db, make_live, cutover, now):
        self.brain, self.view, self.db, self.make_live, self.cutover, self.now = brain, view, ReadOnlyDb(db), make_live, cutover, now
        self.lock, self.lock_gen = self._marker(LK.lock_key(brain), "HELD")
        self.quarantine, self.quarantine_gen = self._marker(LK.quarantine_key(brain), "QUARANTINED")
        self.unfinished = self._unfinished(view, self.db)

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

    def _record(self, view, publish_id):
        body = view.get(f"publishes/{self.brain}/{publish_id}/record.json") if publish_id else None
        return json.loads(body) if body else None

    def _unfinished(self, view, db):
        """The live publication's record when the Publisher died between writing it and moving every baseline head to it, else None. Left like that, the next
        publish is refused, or compared with an older baseline and wrongly skips a section."""
        rec = self._record(view, self.node(db).get("publishId"))
        if not rec or not rec.get("live") or rec.get("status") != COMPLETE:
            return None
        for s in rec["sections"]:
            if s["result"] == "PUBLISHED":
                head = view.get(f"publishes/{self.brain}/_heads/{s['artifactSchema']}/{s['scope']}.json")
                if not head or json.loads(head).get("publishId") != rec["publishId"]:
                    return rec
        return None

    def iso(self):
        return self.now().astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def lock_age_min(self):
        try:
            return (self.now() - dt.datetime.fromisoformat(str(self.lock.get("since")).replace("Z", "+00:00"))).total_seconds() / 60
        except (ValueError, TypeError):
            return float("inf")                                          # no usable time: the watchdog counts it as stuck too

    def _finish(self, view, db):
        """Publish the live artifact once more: the Publisher sees it is already live, checks every path and only completes its bookkeeping (RECOVERED)."""
        rec = self.unfinished
        data = view.get(artifact_location(self.brain, rec["artifactId"]))
        if data is None:
            raise Stop(f"the artifact of the live publication {rec['publishId']} is missing from the store")
        lineage = json.loads(data)["lineage"]
        out = self.make_live(view, db, 0).publish(ArtifactRef(self.brain, rec["artifactId"], artifact_location(self.brain, rec["artifactId"]), sha256_ref(data),
                                                           lineage["executionId"], lineage["artifactSchema"]))
        if out.result is not LiveResult.RECOVERED or self._unfinished(view, db):
            raise Stop(f"the bookkeeping of the live publication {rec['publishId']} could not be completed: {out.result.value} {out.detail}")

    def rehearse(self):
        """The unlock and every waiting publish, with the real code and data and every write in memory. -> {ok, artifacts, steps}: `artifacts` are those
        it would publish, in order."""
        view, db, steps = OverlayObjectStore(self.view), RehearsalDb(self.db), []
        self._lift(view)
        if self.unfinished:
            try:
                self._finish(view, db)
            except Stop as e:
                return {"ok": False, "artifacts": [], "steps": [str(e)]}
            steps.append(f"completes the bookkeeping of the live publication {self.unfinished['publishId']}")
        todo, problems = PR.pending(view, self.brain, self.cutover)
        if problems:
            steps.append(f"the Publisher ignores {len(problems)} request(s) it cannot use, for example {problems[0]}")
        takes, first_review = [], False
        for i, (_, ref) in enumerate(todo, 1):                           # all of them, in order: one pass takes several, and a later one can fail on its own
            out = self.make_live(view, db, i).publish(ref)               # a second apart: the Publisher orders its records by whole seconds, and a rehearsal is fast
            steps.append(f"{ref.artifact_id}: {out.result.value} {out.detail or ''}{out.codes or ''}".strip())
            if out.result in (LiveResult.PUBLISHED, LiveResult.RECOVERED):
                takes.append(ref.artifact_id)
            elif out.result in REFUSED_ONCE:
                steps.append("  refused for good, and the watchdog halts once more on that record: expect to clear it again")
            elif out.result is LiveResult.BASELINE_UNRECONCILED:         # it stays waiting; the pass goes on with the next one
                first_review = True
                steps.append("  needs a watched first publish: nobody has acknowledged one of its sections yet. If a newer artifact goes out first, this one is refused "
                             "for good and the watchdog halts once more, so post on #51 before resuming")
            elif out.result is not LiveResult.SKIP:                      # a SKIP reads only the Publisher's records, never live: the check below decides
                return {"ok": False, "artifacts": takes, "steps": steps}
        if first_review and not self._live_heads(view):
            return {"ok": True, "artifacts": takes, "steps": [*steps, "the Publisher has no live baseline for this Brain, so nothing goes out until its watched first publish; that needs the scheduler on"]}
        ok, why = self._coherent(view, db)
        return {"ok": ok, "artifacts": takes, "steps": [*steps, why]}

    def _live_heads(self, view):
        heads = [json.loads(view.get(k)) for k in view.list(f"publishes/{self.brain}/_heads/")]
        return [h for h in heads if h.get("live")]

    def _coherent(self, view, db):
        """How it ends: the live publication must be the one the Publisher's own records expect, or the next new result is refused."""
        newest = max(self._live_heads(view), key=lambda h: (h.get("evaluatedAt", ""), h["publishId"]), default=None)
        node = self.node(db)
        if newest and node.get("artifactId") == newest["artifactId"] and node.get("status") == COMPLETE and not node.get("pending") and not self._unfinished(view, db):
            return True, "after that, the live publication matches the Publisher's records"
        return False, "after that, the live publication does not match the Publisher's records"

    def _lift(self, view, **who):
        """Release what stands, keeping the old document as evidence. Refused if either changed since it was read."""
        for key, doc, gen, state in ((LK.lock_key(self.brain), self.lock, self.lock_gen, "RELEASED"),
                                     (LK.quarantine_key(self.brain), self.quarantine, self.quarantine_gen, "CLEARED")):
            if doc:
                try:
                    view.put(key, canonical_bytes({"state": state, "at": self.iso(), "liftedBy": "tools/ops/publisher_unlock.py", **who, "previous": doc}),
                             if_generation_match=gen)
                except PreconditionFailed:
                    raise Stop(f"{key} changed while this ran: something else is working on {self.brain}. Run `show` again") from None

    def unlock(self, **who):
        self._lift(self.view, **who)
        if self.unfinished:
            self._finish(self.view, self.db)
        now = type(self)(self.brain, view=self.view, db=self.db, make_live=self.make_live, cutover=self.cutover, now=self.now)
        if now.blocked or now.unfinished:
            raise Stop(f"{self.brain} still reads as locked or unfinished")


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
        say(f"  LOCK HELD since {u.lock.get('since')} ({u.lock_age_min():.0f} min) by publish {u.lock.get('publishId')}")
    if u.unfinished:
        say("  UNFINISHED: the live publication's bookkeeping was never completed")
    if not u.blocked:
        say("  not locked")


def rehearse(u):
    say("  rehearsing `unlock` and every waiting publish (reads only, can take a few minutes) ...")
    r = u.rehearse()
    for step in r["steps"]:
        say(f"    {step}")
    return r


def too_young(u):
    return bool(u.lock) and u.lock_age_min() < WD.load_policy()["lockHeldMaxMinutes"]


def show(u, running):
    describe(u)
    if u.blocked or u.unfinished:
        ok = rehearse(u)["ok"]
        wait = " once nothing is running and the lock is old enough" if ok and (running or too_young(u)) else ""
        say(f"  unlock: {'POSSIBLE' if ok else 'REFUSED'}{wait}")


def act(cloud, u, a, evidence, ask):
    describe(u)
    if not (u.blocked or u.unfinished):
        raise Stop(f"{u.brain} is not locked")
    if too_young(u):
        raise Stop(f"the lock is only {int(u.lock_age_min())} minutes old; a publish may still be running somewhere. Try again later")
    r = rehearse(u)
    if not r["ok"]:
        raise Stop("the waiting publishes would not end well, so unlocking would only halt everything again; nothing was written")
    who = {"changedBy": a.changed_by, "approvalRef": a.approval_ref, "reason": a.reason}
    with open(os.path.join(evidence, "before.json"), "w", encoding="utf-8") as fh:
        json.dump({"brain": u.brain, "lock": u.lock, "quarantine": u.quarantine, "publication": u.node(), "rehearsal": r, **who}, fh, indent=1, sort_keys=True)
    word = f"UNLOCK {u.brain}"
    if ask(f"Type {word} to go on (anything else stops): ") != word:
        raise Stop("not confirmed; nothing was written")
    check_quiet(cloud)                                                   # the rehearsal and the prompt took time
    u.unlock(**who)
    say(f"DONE: {u.brain} is unlocked. Evidence (private, never commit): {evidence}")
    by, ref = shlex.quote(a.changed_by), shlex.quote(a.approval_ref)
    if r["artifacts"]:
        say(f"\nThe next cycles publish, in this order: {', '.join(r['artifacts'])}. If any of those values are bad, switch the Brain off before resuming:")
        say(f"  python3 tools/ops/execution_control.py brain --brain {u.brain} --disable --changed-by {by} --reason \"unlock reviewed\"")
    say("\nNothing is resumed. The failed publish still trips the watchdog, so clear it, check it, then resume:")
    say(f"  python3 tools/ops/watchdog.py clear --changed-by {by} --approval-ref {ref} --reason \"{u.brain} unlocked\"")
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
    from sector_brain_platform.rtdb import BrainRtdb, TokenProvider
    os.environ.pop("BRAIN_ACCESS_TOKEN", None)                          # never a runner's token: this runs as the owner
    tokens = TokenProvider("gcloud")
    resolver = PackagedReleaseResolver(release_dirs()[brain], brain, require_approved=True)
    auth = LiveAuthorization(BrainAuthorization(brain, cutover[brain]["approvalRef"]))
    return Unlocker(brain, view=PR.publisher_job_view(GcsRestObjectStore(W.BUCKET, tokens)), cutover=cutover, now=lambda: dt.datetime.now(dt.timezone.utc),
                    db=BrainRtdb(W.RTDB, tokens, brain_id=None),
                    make_live=lambda view, db, later: LivePublisher(default_registry(), PublishHistory(view), db, auth, release_resolver=resolver,
                                                                    clock=lambda: dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=later)))


def main(argv=None, *, cloud=None, connect=connect, ask=input, cutover_path=W.CUTOVER) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show").add_argument("--brain")
    p = sub.add_parser("unlock")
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
            running, failed = cloud.busy(), []
            if running:
                say("a cycle or a publish is RUNNING now, so this can change while you read it")
            for b in [a.brain] if a.brain else central:
                try:
                    show(connect(b, cut), running)
                except Exception as e:                                  # noqa: BLE001 - one unreadable Brain must not hide the others
                    failed.append(b)
                    say(f"  {b} could not be read: {type(e).__name__}: {e}")
            return 1 if failed else 0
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
