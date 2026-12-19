#!/usr/bin/env python3
"""OWNER TOOL: Wind's first live publish through the central Publisher, watched (Sector_Ops #51, step 6 of the Wind switch-on batch).

The Publisher refuses a Brain's first live result (BASELINE_UNRECONCILED) until somebody has looked at what it would change and acknowledged it. This tool
shows that difference, asks for the word ACK, saves the undo data, runs ONE Publisher pass for ONE Wind artifact and checks every path by reading it back.
It is the Wind version of the reviewed Water Temp script (Sector_Ops #51, comment 6890543318). Run by the owner, in Cloud Shell, with their own gcloud
login. It changes no IAM and no switch. Nothing deploys or schedules it.

  python3 -u tools/ops/wind_first_publish.py check      2>&1 | tee ~/wind-check.log             read-only: every check and the difference; pauses nothing
  python3 -u tools/ops/wind_first_publish.py publish    2>&1 | tee ~/wind-first-publish.log     the same checks, then pause, ACK, publish once, verify, resume
  python3 -u tools/ops/wind_first_publish.py restore --evidence DIR --publish-id ID              undo (see below); add --write to really write

Run it from a clean checkout of the commit both jobs are deployed from, after Wind is switched on and a cycle has reported BASELINE_UNRECONCILED for Wind.

How Wind differs from Water Temp
  * Wind runs every hour, so several artifacts may be waiting. This publishes the OLDEST (the one the Publisher takes first). The rest follow in the normal
    cycles, oldest first.
  * An artifact carries only the sections that changed, and each section needs its own acknowledgement. If a later artifact brings a section this run did not
    cover, Wind stops publishing with BASELINE_UNRECONCILED again: run `publish` again. The run prints which sections are still uncovered.

Every failed check stops the run, says whether the scheduler is paused, and prints how to go on. Evidence (0700, never commit) goes to
~/wind-evidence/<time>/: the difference, the planned writes, the value of every planned path BEFORE the publish, and the result.

restore writes the saved values back, only with the scheduler PAUSED and Wind disabled, and only to paths that still hold what the publish wrote. It does not
reset brains/wind/publication or the Publisher's heads, so Wind must stay off until the cause is reviewed on #51."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "jobs", "brain_platform"))
from sector_brain_platform import execution_control as EC, publication_requests as PR, publication_stage as PS  # noqa: E402
from sector_brain_platform.publisher.canonical import canonical_bytes, sha256_ref  # noqa: E402
from sector_brain_platform.publisher_live import apply as AP, locks as LK  # noqa: E402
from sector_brain_platform.publisher_live.model import LiveError, LiveResult  # noqa: E402

BRAIN = "wind"
RUNTIME = os.path.join(ROOT, "brains", "wind", "runtime")
CUTOVER = os.path.join(ROOT, "jobs", "brain-orchestrator", "publication-cutover.json")
POLICY_DIR = os.path.join(ROOT, "jobs", "brain_platform", "sector_brain_platform")
PROJECT, REGION = "sector-9393c", "us-central1"
BUCKET, RTDB = "sector-9393c-brain-artifacts", "https://sector-brain.firebaseio.com"
ORCHESTRATOR, PUBLISHER = "brain-orchestrator", "brain-publisher"
IDLE_TRIES, IDLE_WAIT_S = 40, 30
#: every section a Wind artifact can carry (sector_wind.brain.artifact; a test pins this list to it)
SECTIONS = (("wind-lake-state-v1", "lake-live"), ("wind-lake-state-v1", "lake-static"), ("wind-lake-state-v1", "fleet-readiness"),
            ("wind-registry-v1", "default"), ("wind-source-registry-v1", "default"))
APPROVAL_REF = re.compile(r"owner-[A-Za-z0-9._/#-]+")


class Stop(Exception):
    """A check failed. Nothing after it ran."""


def say(msg=""):
    print(msg, flush=True)


# ---- the Publisher side (every client injected; the tests use fakes) ---------------------------------------------------------------------------------
class FirstPublish:
    """`live` is a LivePublisher for Wind, `view` the Publisher's view of the artifact store, `db` the guarded Wind database client."""

    def __init__(self, *, view, db, live, cutover: dict, evidence: str):
        self.view, self.db, self.live, self.cutover, self.evidence = view, db, live, cutover, evidence

    def _save(self, name, doc):
        with open(os.path.join(self.evidence, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)

    def _load(self, name):
        with open(os.path.join(self.evidence, name), encoding="utf-8") as fh:
            return json.load(fh)

    def locks(self):
        """Fail closed: only a missing object means "no lock"; a storage error propagates."""
        if LK.quarantined(self.view, BRAIN):
            raise Stop("Wind is QUARANTINED in the Publisher; post this on #51 before anything else")
        body = self.view.get(LK.lock_key(BRAIN))
        if body is not None and json.loads(body).get("state") == "HELD":
            raise Stop("Wind's apply lock is HELD by an earlier publish that did not finish; post this on #51 before anything else")

    def target(self):
        """The artifact the Publisher will take: the oldest waiting Wind artifact, with nothing else waiting (one slot per pass, and Wind sorts last)."""
        for b in sorted(self.cutover):
            if b == BRAIN or self.cutover[b].get("state") != "CENTRAL":
                continue
            todo, _ = PR.pending(self.view, b, self.cutover)      # a request with a problem never takes the slot
            if todo:
                raise Stop(f"{b} has {len(todo)} artifact(s) waiting and the Publisher would take those first. Run this again after the next cycle; if {b} is still "
                           "waiting then, post this on #51")
        todo, probs = PR.pending(self.view, BRAIN, self.cutover)
        if probs:
            raise Stop(f"Wind has requests the Publisher cannot use: {probs[:3]}")
        if not todo:
            raise Stop("no Wind artifact is waiting: has a cycle reported BASELINE_UNRECONCILED for Wind yet?")
        return todo[0][1], len(todo)

    def diff(self, ref):
        """Read-only. -> (difference against live, sections this artifact covers)."""
        try:
            res = self.live._plan_for_baseline(ref)
        except LiveError as e:
            raise Stop(f"the Publisher would not publish this artifact: {e}") from None
        d = self.live.baseline_diff(ref)
        covers = sorted((s["artifactSchema"], s["scope"]) for s in res.record["sections"] if s["result"] == "SHADOW")
        self._save("baseline-diff.json", {"artifactId": ref.artifact_id, "generatedAt": res.record.get("generatedAt"), "sections": covers, **d})
        return d, covers, res

    def capture(self, ref, plan):
        """The undo data, saved BEFORE anything is written: the planned writes and what each path holds now (None = absent)."""
        planned = {k: v for k, v in plan.updates.items() if k != plan.publication_key}
        sha = sha256_ref(canonical_bytes(planned))
        before = {p: self.db.get(p) for p in sorted(planned)}
        self._save("planned-updates.json", {"artifactId": ref.artifact_id, "publicationKey": plan.publication_key, "updateSha256": sha, "updates": planned})
        self._save("before-values.json", {"artifactId": ref.artifact_id, "updateSha256": sha, "values": before})
        return planned

    def acknowledge(self, ref, approval_ref, shown: dict, planned: dict):
        """Acknowledge exactly what was shown. Live data that moved since is refused before anything is written."""
        if self.live.baseline_diff(ref)["diffSha256"] != shown["diffSha256"]:
            raise Stop("live data changed after the difference was shown; nothing was acknowledged. Run this again")
        d = self.live.acknowledge_baseline(ref, approval_ref=approval_ref)
        self._save("baseline-ack.json", d)
        out = self.live.dry_run(ref)
        if out.result is not LiveResult.PUBLISHED:
            raise Stop(f"after the acknowledgement the Publisher still would not publish: {out.result.value} {out.detail}")
        pub_key = self._load("planned-updates.json")["publicationKey"]
        if canonical_bytes({k: v for k, v in out.updates.items() if k != pub_key}) != canonical_bytes(planned):
            raise Stop("the Publisher's plan is not the plan that was saved")

    def result(self, artifact_id):
        """The newest LIVE record for this artifact. -> record or None."""
        recs = []
        for k in self.view.list(f"publishes/{BRAIN}/"):
            if k.endswith("/record.json"):
                r = json.loads(self.view.get(k))
                if r.get("artifactId") == artifact_id and r.get("mode") == PR.LIVE_MODE:
                    recs.append(r)
        return max(recs, key=lambda r: (r.get("publishedAt") or r.get("evaluatedAt") or "", r["publishId"]), default=None)

    def verify(self, rec):
        plan = self._load("planned-updates.json")
        bad = AP.readback(self.db, plan["updates"])
        node = self.db.get(plan["publicationKey"])
        node = node if isinstance(node, dict) else {}
        out = {"publishId": rec["publishId"], "artifactId": rec["artifactId"], "result": rec.get("result"), "status": rec.get("status"), "live": rec.get("live"),
               "pathsChecked": len(plan["updates"]), "mismatched": bad,
               "planMatchesRecord": rec.get("updateSha256") == plan["updateSha256"] and rec.get("artifactId") == plan["artifactId"],
               "publicationNodeMatches": node.get("publishId") == rec["publishId"] and node.get("status") == "COMPLETE"}
        self._save("verify.json", out)
        if rec.get("result") != "PUBLISHED" or rec.get("status") != "COMPLETE" or not rec.get("live"):
            raise Stop(f"publication {rec['publishId']} is {rec.get('result')}/{rec.get('status')}, not a completed live publish")
        if bad or not out["planMatchesRecord"] or not out["publicationNodeMatches"]:
            raise Stop(f"the read-back of {rec['publishId']} does not match: {len(bad)} path(s) differ {bad[:5]}, plan matches record: {out['planMatchesRecord']}, "
                       f"publication node matches: {out['publicationNodeMatches']}")
        return out

    def restore(self, publish_id, *, write: bool):
        """Put the saved values back on paths that still hold what `publish_id` wrote. -> (restored, left alone)."""
        plan, before = self._load("planned-updates.json"), self._load("before-values.json")
        raw = self.view.get(f"publishes/{BRAIN}/{publish_id}/record.json")
        rec = json.loads(raw) if raw is not None else {}
        for doc in (rec, before):
            if doc.get("artifactId") != plan["artifactId"] or doc.get("updateSha256") != plan["updateSha256"]:
                raise Stop(f"the saved files are not what publication {publish_id} wrote; nothing restored")
        if set(before["values"]) != set(plan["updates"]):
            raise Stop("the saved values do not cover every path the publish wrote; nothing restored")
        moved = set(AP.readback(self.db, plan["updates"]))
        updates = {p: before["values"][p] for p in plan["updates"] if p not in moved}
        self._save("restore-plan.json", {"publishId": publish_id, "restore": sorted(updates), "leftAlone": sorted(moved), "written": write})
        if write and updates:
            self.db.update(updates)
            bad = AP.readback(self.db, updates)
            if bad:
                raise Stop(f"the restore read-back differs on {len(bad)} path(s): {bad[:5]}")
        return sorted(updates), sorted(moved)


# ---- the Google Cloud side (one injectable command runner) -------------------------------------------------------------------------------------------
def run_command(argv, *, capture=True, env=None):
    """-> (exit code, stdout). Without capture the command talks to the terminal directly."""
    r = subprocess.run(argv, cwd=ROOT, text=True, stdout=subprocess.PIPE if capture else None, env={**os.environ, **env} if env else None)
    return r.returncode, r.stdout or ""


class Cloud:
    def __init__(self, run=run_command, sleep=time.sleep):
        self.run, self.sleep = run, sleep

    def read(self, argv, what):
        rc, out = self.run(argv)
        if rc != 0:
            raise Stop(f"cannot read {what}")
        return out.strip()

    def _g(self, *argv):
        return ["gcloud", *argv, "--project", PROJECT]

    def scheduler(self):
        return self.read(self._g("scheduler", "jobs", "describe", ORCHESTRATOR, "--location", REGION, "--format=value(state)"), "the scheduler state")

    def job(self, name):
        return json.loads(self.read(self._g("run", "jobs", "describe", name, "--region", REGION, "--format=json"), f"the {name} job"))

    def busy(self):
        for j in (ORCHESTRATOR, PUBLISHER):
            out = self.read(self._g("run", "jobs", "executions", "list", "--job", j, "--region", REGION, "--limit", "5", "--format=value(status.runningCount)"), f"{j} runs")
            if any(x.strip() not in ("", "0") for x in out.splitlines()):
                return True
        return False

    def pause(self):
        self.run(self._g("scheduler", "jobs", "pause", ORCHESTRATOR, "--location", REGION))

    def wait_idle(self):
        for i in range(IDLE_TRIES):
            if not self.busy():
                return
            say(f"  a cycle or a publish is still running, waiting {IDLE_WAIT_S} s ({i + 1}/{IDLE_TRIES})")
            self.sleep(IDLE_WAIT_S)
        raise Stop("a cycle or a publish is still running after 20 minutes")

    def publisher_pass(self, approval_ref):
        rc, _ = self.run(self._g("run", "jobs", "execute", PUBLISHER, "--region", REGION, f"--args=--max-artifacts,1,--live,--admin-ref,{approval_ref}", "--wait"), capture=False)
        return rc

    def watchdog(self):
        latch = json.loads(self.read([sys.executable, "tools/ops/watchdog.py", "show"], "the watchdog latch")) or {}
        say(f"watchdog latch: {latch.get('state') or 'none'}")
        if latch.get("state") == "HALTED":
            raise Stop("the watchdog latch is HALTED")
        rc, out = self.run([sys.executable, "tools/ops/watchdog.py", "check"])
        say(out.strip())
        if rc != 0:
            raise Stop("the watchdog check reports a trip, or could not read its inputs")

    def control(self):
        return json.loads(self.read([sys.executable, "tools/ops/execution_control.py", "show"], "the execution control"))["raw"]

    def resume(self, ref):
        rc, _ = self.run(["bash", "tools/ops/resume-orchestrator.sh"], capture=False, env={"OWNER_APPROVAL_REF": ref})
        if rc != 0:
            raise Stop("resume-orchestrator.sh refused")


def check_checkout(cloud) -> str:
    """The clean commit this runs from. -> full sha."""
    if cloud.read(["git", "status", "--porcelain"], "the checkout"):
        raise Stop("this checkout has local changes")
    sha = cloud.read(["git", "rev-parse", "HEAD"], "the checkout's commit")
    for name in (ORCHESTRATOR, PUBLISHER):
        job = cloud.job(name)
        commit = (job["metadata"].get("labels") or {}).get("commit") or ""
        if len(commit) < 12 or not sha.startswith(commit):
            raise Stop(f"{name} is deployed from '{commit}' and this checkout is {sha[:12]}. If both jobs are on '{commit}': git checkout --detach {commit}")
        if name == PUBLISHER:
            args = job["spec"]["template"]["spec"]["template"]["spec"]["containers"][0].get("args") or []
            if "--live" not in args:
                raise Stop("the Publisher is deployed in dry-run mode, so nothing after this publish would go out")
    return sha


def check_policies(cutover_path=CUTOVER, policy_dir=POLICY_DIR):
    """Wind's approved cutover in the three reviewed policies. -> (cutover, approvalRef)."""
    cut, _ = PS.load_cutover(cutover_path)
    entry = cut.get(BRAIN) or {}
    ref = entry.get("approvalRef") or ""
    if entry.get("state") != "CENTRAL" or not APPROVAL_REF.fullmatch(ref) or "PENDING" in ref.upper():
        raise Stop("this commit does not carry Wind's approved cutover (publication-cutover.json)")
    with open(os.path.join(policy_dir, "runner-policy.json"), encoding="utf-8") as fh:
        runner = json.load(fh)
    with open(os.path.join(policy_dir, "watchdog-policy.json"), encoding="utf-8") as fh:
        watch = json.load(fh)["brains"].get(BRAIN) or {}
    if runner["primary"].get(BRAIN) != "pulse" or runner["approvals"].get(BRAIN) != ref or watch.get("holder") != "pulse" or watch.get("approvalRef") != ref:
        raise Stop("Wind's runner policy, watchdog list and cutover do not all carry the same approval")
    return cut, ref


def check_control(raw) -> str:
    """-> the execution control's own approvalRef, which a resume needs exactly."""
    ctl = EC.parse(raw)
    if ctl["state"] != "ENABLED" or not EC.brain_enabled(ctl, BRAIN) or not ctl.get("approvalRef"):
        raise Stop("the execution control is not ENABLED with Wind switched on")
    return ctl["approvalRef"]


def show_diff(ref, waiting, d, covers):
    say(f"artifact {ref.artifact_id} (oldest of {waiting} waiting)")
    say(f"  will change {len(d['differing'])} path(s), add {len(d['missingLive'])}, leave {len(d['equal'])} as they are; {len(d['unplannedLive'])} other live value(s) "
        "are not touched")
    for k, label in (("differing", "change"), ("missingLive", "add"), ("unplannedLive", "not touched")):
        for p in d[k][:15]:
            say(f"    {label}: {p}")
        if len(d[k]) > 15:
            say(f"    {label}: ... {len(d[k]) - 15} more in baseline-diff.json")
    say("  sections covered: " + ", ".join("/".join(c) for c in covers))


def uncovered(fp, covers):
    """Sections neither acknowledged now nor already live: a later artifact carrying one needs this tool again."""
    from sector_brain_platform.publisher_live import baseline as BL
    return [s for s in SECTIONS if s not in covers and not BL.is_reconciled(fp.view, BRAIN, *s, fp.live.history.head(BRAIN, *s))]


def preflight(cloud, fp, raw_control):
    resume_ref = check_control(raw_control)
    fp.locks()
    cloud.watchdog()
    ref, waiting = fp.target()
    d, covers, res = fp.diff(ref)
    show_diff(ref, waiting, d, covers)
    return resume_ref, ref, waiting, d, covers, res


def publish(cloud, fp, cutover_ref, *, ask, state):
    """`state` carries what the stop message needs: paused, acked, resume_ref, publish_id."""
    say("\n==== 1. checks (read-only)")
    if cloud.scheduler() != "ENABLED":
        raise Stop("the scheduler is already paused, and this run did not pause it: find out why and resume it first")
    state["resume_ref"], ref, *_ = preflight(cloud, fp, cloud.control())

    say("\n==== 2. pause the scheduler and wait until nothing runs")
    state["paused"] = True                      # set first: a pause that worked but could not be confirmed still needs the resume line
    cloud.pause()
    if cloud.scheduler() != "PAUSED":
        raise Stop("the scheduler did not pause")
    cloud.wait_idle()

    say("\n==== 3. the same checks while paused")
    state["resume_ref"], now_ref, _, d, covers, res = preflight(cloud, fp, cloud.control())
    if now_ref.artifact_id != ref.artifact_id:
        raise Stop("the oldest waiting Wind artifact changed while pausing; run this again")
    planned = fp.capture(ref, res.plan)
    say(f"saved the current value of all {len(planned)} path(s) as undo data in {fp.evidence}")
    if ask("Type ACK to accept this difference and publish once (anything else stops): ") != "ACK":
        raise Stop("not acknowledged; nothing was written")

    say("\n==== 4. acknowledge, then ONE live Publisher pass")
    state["acked"] = True
    fp.acknowledge(ref, cutover_ref, d, planned)
    if cloud.publisher_pass(cutover_ref) != 0:
        say("  the Publisher run did not end cleanly; reading what it recorded")
    rec = fp.result(ref.artifact_id)
    if rec is None:
        raise Stop("the Publisher recorded no live result for this artifact; read the brain-publisher log")
    state["publish_id"] = rec["publishId"]

    say("\n==== 5. read every path back")
    out = fp.verify(rec)
    state["acked"] = False                      # published and verified: Wind may stay on
    say(f"verified: {out['pathsChecked']} path(s), publication {out['publishId']}")
    cloud.watchdog()

    say("\n==== 6. resume the scheduler (its own checks and one dry cycle first)")
    cloud.resume(state["resume_ref"])
    if cloud.scheduler() != "ENABLED":
        raise Stop("the scheduler is not ENABLED after the resume")
    state["paused"] = False
    left = uncovered(fp, covers)
    say(f"\nDONE. Wind's first publish is {out['publishId']}. Evidence (private, never commit): {fp.evidence}")
    if left:
        say("Not covered yet: " + ", ".join("/".join(s) for s in left) + ". If a later cycle reports BASELINE_UNRECONCILED for Wind, run this again.")


def stop_help(state, evidence):
    off = '  python3 tools/ops/execution_control.py brain --brain wind --disable --changed-by michael --reason "Wind first publish stopped"'
    if state.get("acked"):
        say("\nThe difference may already be acknowledged. BEFORE resuming, switch Wind off so the next cycle cannot publish it unwatched:")
        say(off)
    if state.get("publish_id"):
        say("\nIf the published values are wrong: keep the scheduler paused, switch Wind off, post on #51, then preview the undo:")
        say(off)
        say(f"  python3 -u tools/ops/wind_first_publish.py restore --evidence {evidence} --publish-id {state['publish_id']}")
    if state.get("paused"):
        say("\nThe hourly scheduler is PAUSED, so EVERY Brain is paused. To resume once the cause is understood:")
        say(f"  OWNER_APPROVAL_REF='{state.get('resume_ref') or '<approvalRef from execution_control.py show>'}' bash tools/ops/resume-orchestrator.sh")
    else:
        say("\nThe scheduler was left as it was.")


def connect(cutover, approval_ref, evidence):
    """The real clients, with the owner's own gcloud token."""
    from sector_brain_platform.object_bucket import GcsRestObjectStore
    from sector_brain_platform.publisher import PublishHistory, default_registry
    from sector_brain_platform.publisher_live.authorization import BrainAuthorization, LiveAuthorization
    from sector_brain_platform.publisher_live.publisher import LivePublisher
    from sector_brain_platform.publisher_live.release_resolver import PackagedReleaseResolver
    from sector_brain_platform.publisher_live.rtdb_client import RtdbRestPublisherClient
    from sector_brain_platform.rtdb import TokenProvider
    os.environ.pop("BRAIN_ACCESS_TOKEN", None)                       # never a runner's token: this runs as the owner
    tokens = TokenProvider("gcloud")
    view = PR.publisher_job_view(GcsRestObjectStore(BUCKET, tokens))
    db = RtdbRestPublisherClient(RTDB, brain_id=BRAIN, tokens=tokens, armed=True)
    live = LivePublisher(default_registry(), PublishHistory(view), db, LiveAuthorization(BrainAuthorization(BRAIN, approval_ref)),
                         release_resolver=PackagedReleaseResolver(RUNTIME, BRAIN, require_approved=True))
    return FirstPublish(view=view, db=db, live=live, cutover=cutover, evidence=evidence)


def do_restore(cloud, fp, publish_id, *, write, ask):
    if cloud.scheduler() != "PAUSED":
        raise Stop("pause the scheduler first (GitHub Actions, ops-control)")
    cloud.wait_idle()
    ctl = EC.parse(cloud.control())
    if (ctl["brains"].get(BRAIN) or {}).get("enabled") is True:
        raise Stop("switch Wind off first (execution_control.py brain --brain wind --disable)")
    back, left = fp.restore(publish_id, write=False)
    say(f"would restore {len(back)} path(s); {len(left)} changed since the publish and stay as they are")
    for p in left:
        say(f"    left alone: {p}")
    if not write:
        say("Preview only, nothing written. Add --write to restore.")
        return
    if ask("Type RESTORE to write the saved values back: ") != "RESTORE":
        raise Stop("not confirmed; nothing was written")
    back, _ = fp.restore(publish_id, write=True)
    say(f"restored {len(back)} path(s). Keep Wind switched off until the cause is reviewed on #51.")


def main(argv=None, *, cloud=None, connect=connect, ask=input, policies=check_policies) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("publish")
    r = sub.add_parser("restore")
    r.add_argument("--evidence", required=True)
    r.add_argument("--publish-id", required=True)
    r.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    cloud = cloud or Cloud()
    state, evidence = {}, getattr(a, "evidence", None)
    try:
        cutover, ref = policies()
        if a.cmd != "restore":                                      # an undo must still work after the jobs were rolled back
            say(f"commit {check_checkout(cloud)[:12]}, Wind cutover approval {ref}")
        if evidence is None:
            evidence = os.path.join(os.path.expanduser("~"), "wind-evidence", dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ"))
            os.makedirs(evidence, mode=0o700)
        fp = connect(cutover, ref, evidence)
        if a.cmd == "check":
            _, _, _, _, covers, _ = preflight(cloud, fp, cloud.control())
            say("sections this publish would leave uncovered: " + (", ".join("/".join(s) for s in uncovered(fp, covers)) or "none"))
            say("CHECKS PASSED. Nothing was changed.")
        elif a.cmd == "publish":
            publish(cloud, fp, ref, ask=ask, state=state)
        else:
            do_restore(cloud, fp, a.publish_id, write=a.write, ask=ask)
        return 0
    except (Exception, KeyboardInterrupt) as e:                     # noqa: BLE001 - whatever went wrong, say what state things are in
        say(f"\nSTOP: {e if isinstance(e, Stop) else f'{type(e).__name__}: {e}'}")
        if a.cmd == "publish":
            stop_help(state, evidence)
        say("Post this log on Sector_Ops #51.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
