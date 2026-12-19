#!/usr/bin/env python3
"""Lake gauge census, run 2 mechanics: one state at a time, each with its own request budget, resumable (Sector_Ops #51, Engine
overnight 2026-12-15, Job 4), and the registered run 3 (LGC-2026-12-19.1, USGS only) bound to the shared run ledger.
Run 2 (LGC-2026-12-18.1) stopped at its controls step and is finished; "run 2" below means these mechanics.

Why: census run 1 (LGC-2026-12-01.1) spent its single 12,000-request budget on the first 152 of 648 lakes and stopped. Here every
state gets its own budget, so one expensive state can no longer starve every state after it, and a state that runs out is simply
run again later.

How it works (every request still goes through lake_gauge_census.Fetcher: GET-only, allowlisted hosts, robots.txt, rate limit,
notBefore, write-once outputs; the discovery, classification and summary code is lake_gauge_census's, unchanged):
  * The rules file must be a registered rules file (its committed `.sha256` sidecar must match) that declares
    `fetch.maxRequestsPerState`. Run 1's LGC-2026-12-01.1 rules do not, so this tool refuses them.
  * <out>/run.json binds the folder to one rules file, one targets table and one version of the two tools (their sha256s), written
    once by the first invocation. A later invocation with anything different is refused, so a folder never mixes runs.
    One invocation at a time: <out>/.lock is created exclusively and removed at the end (a killed run leaves it; remove it by hand
    after checking nothing is running).
  * Controls run first, with their own per-state-sized budget. <out>/controls.json is written once, and only when every control
    passed; a later invocation reads it instead of re-running them. A failed controls step writes controls-failed-<n>.json, runs no
    state and exits 3 (as run 1 does), so a transient outage is never saved as "these providers are disabled".
  * Lakes are grouped by their directory `state`; states run in alphabetical order (stalled ones last, see Outages).
    Each state attempt gets a fresh Fetcher whose budget is `maxRequestsPerState`, and writes census.json, census.summary.json,
    robots.json and requests.jsonl write-once to <out>/states/<ST>/attempt-<n>/.
  * A state is DONE when an attempt discovered every one of its lakes without exhausting its budget, with no retryable gap: no lake
    carries a retryable discoveryIncomplete code (a provider, office, series or geometry that failed this time) and no run-level stage
    failed (USGS IV, bound coordinates, geometry, catalog listings). Structural gaps (a pagination cap, a box too large, no
    coordinates, a provider disabled by rule) do not block DONE: a retry would find the same. Then <out>/states/<ST>/state.done.json is
    written once. Every attempt writes attempt.started.json when it starts and attempt.json (status, requests, gaps) when it ends, so
    an ERROR or a killed attempt still leaves its folder.
  * A later invocation skips DONE states and re-runs the others. Capped at fetch.maxAttemptsPerState (default 3): INCOMPLETE and
    ERROR attempts, and a BUDGET_EXHAUSTED attempt that discovered no more lakes than the BUDGET_EXHAUSTED attempt before it (no
    progress). A BUDGET_EXHAUSTED attempt that got further is progress and is not counted. A killed or interrupted attempt is not
    counted. No HTTP status excuses a gap: a provider that keeps refusing ends the state as GAVE_UP, visibly.
  * Outages: an attempt whose requests failed and that got no fresh answer from any data provider (USGS, CWMS, RISE) is not counted.
    With no cached provider data either (an outage), it stops the invocation. With cached data (a stall: part of this state is
    already cached, so either the providers are down or only this state's last requests keep failing), the next state runs, and two
    states in a row that stall for the first time stop the invocation (a state that stalled before says nothing new about the
    providers, so it never stops the others). The remaining states are left for the next one. States with fewer stalls and
    outages run first, so a stuck state never holds up an untried one (an outage ends the pass, so without this a small state whose few
    requests always fail would end every pass before the states after it). A state that stalls fetch.maxStalledAttemptsPerState times (default 10) is GAVE_UP,
    so a state whose last requests never succeed still ends, visibly.
    A state that reaches either cap is written once as state.final.json, status GAVE_UP, and is not run again.
  * Resume from where it stopped: all attempts share one response cache (<out>/cache, lake_gauge_census.Fetcher's cache). A cached
    response is replayed without a request and does not count against the budget, so a re-run of a state that ran out replays what it
    already fetched and spends its new budget on the lakes it had not reached. (USGS IV time stamps are never cached, as in run 1.)
    Cache writes are atomic, and each response records the real time it was fetched. A response older than fetch.cacheMaxAgeHours
    (default 168, a week) is fetched again.
  * Time: every candidate is judged at the time its own response was fetched (run_census(per_state_mode=True): the classification's
    future-latest test and S4 liveness use the candidate's `fetchedAt`, from the real clock or, for a replayed response, from its
    cache metadata). Never against the invocation's start: a run of many hours, or a state resumed the next night, judges each
    gauge as it stood when it was read. (Run 1 judged everything against its fixed start; that is unchanged for run 1.)
  * S7 (one station, one lake) across state borders: each state's census takes its reviewed-lake claims from the whole directory
    (run_census(claims_from_table=True)), and every manifest carries a cross-state pass, s7-cross-state-<n>.json: a SHORTLIST or
    HAND_REVIEW candidate whose station is inside or nearer another state's lake is listed as REJECT there. The per-state outputs stay
    as written; the cross-state file is the correction, and it is final only when every state is DONE.
  * Every invocation writes a combined manifest once, <out>/manifest-<n>.json: per state its status, latest attempt, output sha256s,
    requests and lakes discovered/targeted, plus totals. The newest manifest covers every state.

The registered run (LGC-2026-12-19.1; every argument and folder is fixed by the rules, bound to tools/research/protocol_run_ledger.py):
  * One ledger attempt for `controls` and one for `census`, with the Run anchor / Run start / Run result trail on Sector_Ops #51, as in
    run 1. Only census run #1 counts, and a census that stops after its first pass began is terminal.
  * So the census is ONE process that goes through the states in passes (census_passes): what a pass leaves INCOMPLETE, out of budget or
    untried after an outage is run again by the next pass, fetch.passWaitSeconds later, up to fetch.maxPasses. Then it completes with
    every state's status on record. Only DONE states' rows are results (combined.summary.json).
  * `run` (free folder, no ledger) refuses registered rules that declare a runBinding: they can only be run through the ledger.

  python3 tools/research/lake_gauge_census_by_state.py verify | anchor | controls | census | confirm-result | audit
  python3 tools/research/lake_gauge_census_by_state.py plan   [--rules R.json]                  # offline: states, lakes, budget
  python3 tools/research/lake_gauge_census_by_state.py run    --rules R.json --out DIR [--states AL TN] [--max-states N]
  python3 tools/research/lake_gauge_census_by_state.py status --out DIR                         # offline: latest manifest

It never writes Firebase, buckets, bindings, accepted lists, the knowledge release or any score. It writes only under --out.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lake_gauge_census as LGC  # noqa: E402

RULES_ID = "LGC-2026-12-19.1"
RULES = os.path.join(LGC.REPO, "docs", "brains", "lake-gauge-census", f"{RULES_ID}.rules.json")
DONE = "state.done.json"
FINAL = "state.final.json"
SCHEMA = "sector-lake-gauge-census-by-state-v1"
DEFAULT_MAX_ATTEMPTS = 3
#: attempts with failed requests, cached data and no fresh answer: not counted by maxAttemptsPerState, but not unlimited either.
DEFAULT_MAX_STALLED = 10
#: stalls in a row (across states, in one invocation) that mean "the providers are down": stop and leave the rest for next time.
STALLS_TO_STOP = 2
DEFAULT_CACHE_MAX_AGE_HOURS = 168
STATE_CODE = re.compile(r"^[A-Z]{2}$")
#: discoveryIncomplete codes that a later attempt can close: something failed this time. The other codes (a pagination cap, a box too
#: large, no coordinates, a provider disabled by rule) are structural: a retry finds the same, so they do not block DONE.
RETRYABLE = frozenset({"GEOMETRY_UNAVAILABLE", "USGS_SITE_ERROR", "USGS_TSMETA_UNAVAILABLE", "USGS_OGC_PAGE_UNAVAILABLE", "CWMS_OFFICE_UNAVAILABLE",
                       "CWMS_TS_UNAVAILABLE", "RISE_DETAIL_UNAVAILABLE", "RISE_ITEM_UNAVAILABLE", "PROVIDER_FAILED"})
#: run-level stages (errors with no lakeId) whose failure leaves the state's result short.
RUN_STAGES = frozenset({"geometry", "usgs-iv", "bound-coords", "bound-usgs-coords", "bound-rise-coords", "bound-cwms-coords",
                        "cwms-locations", "rise-locations"})
#: the providers whose answers make an attempt "not an outage" (the Lake Registry host is not one).
DATA_PROVIDERS = frozenset({"usgs", "cwms", "rise"})
#: per-lake stages whose errors carry a lakeId but mark no discoveryIncomplete code.
LAKE_RETRY_STAGES = frozenset({"bound-cwms-coords"})


class Refusal(SystemExit):
    pass


class ControlsFailed(Refusal):
    """A positive control was not rediscovered: no state runs (exit 3, as run 1's controls step)."""


# ------------------------------------------------------------------------------------------------------------------ rules
def load_rules_file(path: str) -> tuple[dict, str]:
    """A registered rules file (sha256 equal to its committed sidecar) that declares fetch.maxRequestsPerState."""
    digest = LGC.sha256_file(path)
    side = path + ".sha256"
    if not os.path.exists(side):
        raise Refusal(f"REFUSED: no committed hash sidecar {os.path.basename(side)}")
    expected = open(side, encoding="utf-8").read().split()[0]
    if digest != expected:
        raise Refusal(f"REFUSED: rules sha256 {digest} != pre-registered {expected}")
    rules = json.load(open(path, encoding="utf-8"))
    per_state(rules)
    return rules, digest


def _positive_int(rules: dict, key: str, default: int | None) -> int:
    n = (rules.get("fetch") or {}).get(key, default)
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise Refusal(f"REFUSED: rules {rules.get('rulesId')} fetch.{key} must be a positive integer")
    return n


def per_state(rules: dict) -> int:
    n = (rules.get("fetch") or {}).get("maxRequestsPerState")
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise Refusal(f"REFUSED: rules {rules.get('rulesId')} declare no fetch.maxRequestsPerState: a per-state census needs a rules "
                      "registration that sets it (LGC-2026-12-01.1 does not)")
    return n


def max_attempts(rules: dict) -> int:
    return _positive_int(rules, "maxAttemptsPerState", DEFAULT_MAX_ATTEMPTS)


def max_stalled(rules: dict) -> int:
    return _positive_int(rules, "maxStalledAttemptsPerState", DEFAULT_MAX_STALLED)


def cache_max_age(rules: dict) -> dt.timedelta:
    return dt.timedelta(hours=_positive_int(rules, "cacheMaxAgeHours", DEFAULT_CACHE_MAX_AGE_HOURS))


def state_rules(rules: dict) -> dict:
    """The rules one state's Fetcher runs under: identical, except maxRequests is the per-state budget."""
    r = copy.deepcopy(rules)
    r["fetch"]["maxRequests"] = per_state(rules)
    return r


def fetcher(rules: dict, out: str, now: dt.datetime, transport=None, sleep=time.sleep, clock=None) -> LGC.Fetcher:
    """One Fetcher per controls step or state attempt: the per-state budget, the shared <out>/cache, the cache age limit, and the
    real clock that stamps each fetch (`clock`, default the system clock; injectable for tests)."""
    return LGC.Fetcher(state_rules(rules), out=out, transport=transport, sleep=sleep, now=lambda: now, cache_max_age=cache_max_age(rules),
                       wall=clock)


def data_answers(f: LGC.Fetcher) -> tuple[int, int, int]:
    """(failed, answers, cached) for USGS, CWMS and RISE in this attempt (the Lake Registry is left out). failed: fresh requests,
    robots.txt included, that got 429, 5xx, no answer or a 200 that is not the expected format. answers: fresh data-path requests (not robots.txt) with any other status.
    cached: data-path responses replayed from the cache."""
    hosts = {h for h, v in (f.rules.get("hosts") or {}).items() if isinstance(v, dict) and v.get("provider") in DATA_PROVIDERS}
    failed = ok = cached = 0
    for r in f.log:
        u = LGC.urllib.parse.urlsplit(r.get("url") or "")
        if u.hostname not in hosts:
            continue
        if r.get("cacheHit"):
            cached += 1
            continue
        good = 0 < (r.get("status") or 0) < 500 and r.get("status") != 429 and not r.get("invalid")
        if not good:
            failed += 1
        elif u.path != "/robots.txt":
            ok += 1
    return failed, ok, cached


def no_fresh_answer(rec: dict) -> bool:
    """Failed requests and no fresh data-path answer. Robots.txt answers and cache replays are not fresh answers."""
    return (rec.get("failedRequests") or 0) > 0 and rec.get("dataAnswers") == 0


def outage(rec: dict) -> bool:
    """No fresh answer and nothing cached either: the attempt saw no provider data at all. Stops the invocation; never counted."""
    return no_fresh_answer(rec) and not rec.get("dataCached")


def stalled(rec: dict) -> bool:
    """No fresh answer, but cached provider data: a data-wide outage during a resume, or a state whose last missing requests keep
    failing. One attempt cannot tell the two apart, so it is not counted by maxAttemptsPerState, only by maxStalledAttemptsPerState."""
    return no_fresh_answer(rec) and bool(rec.get("dataCached"))


# ------------------------------------------------------------------------------------------------------------------ files
def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _write_json_once(path: str, obj) -> str:
    """Write-once and atomic: the body goes to a temp file (fsync) that is then hard-linked into place, which fails if the file
    exists. A kill leaves either no file or the whole file, never a truncated one."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = json.dumps(obj, indent=1, default=str).encode()
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "wb") as fh:
        fh.write(body)
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.link(tmp, path)
    finally:
        os.unlink(tmp)
    return _sha(body)


def _read_json(path: str) -> dict | None:
    """The JSON at `path`, or None when absent. An unreadable file (e.g. truncated by an older, non-atomic writer) is moved aside to
    <name>.unreadable-<time> with a warning and reads as absent, so it can never block a later run."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as ex:
        aside = f"{path}.unreadable-{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}"
        os.replace(path, aside)
        print(f"  ⚠ {path} was unreadable ({type(ex).__name__}); moved to {os.path.basename(aside)} and treated as absent", file=sys.stderr)
        return None


# ------------------------------------------------------------------------------------------------------------------ layout
def states_of(lakes: list[dict]) -> dict[str, list[str]]:
    """{state: [lakeId, ...]} in alphabetical state order, lakes in directory order. A lake without a two-letter state is refused
    (a placeholder would be a glob wildcard in the state folder's name)."""
    out: dict[str, list[str]] = {}
    bad = []
    for l in lakes:
        st = str(l.get("state") or "").strip().upper()
        if not STATE_CODE.match(st):
            bad.append(l.get("lakeId"))
            continue
        out.setdefault(st, []).append(l["lakeId"])
    if bad:
        raise Refusal(f"REFUSED: {len(bad)} directory lake(s) have no two-letter state, e.g. {bad[:3]}")
    return {k: out[k] for k in sorted(out)}


def state_dir(out: str, st: str) -> str:
    return os.path.join(out, "states", st)


def done_record(out: str, st: str) -> dict | None:
    return _read_json(os.path.join(state_dir(out, st), DONE))


def final_record(out: str, st: str) -> dict | None:
    return _read_json(os.path.join(state_dir(out, st), FINAL))


def attempts(out: str, st: str) -> list[int]:
    return sorted(int(m.group(1)) for p in glob.glob(os.path.join(glob.escape(state_dir(out, st)), "attempt-*"))
                  if (m := re.search(r"attempt-(\d+)$", p)))


def attempt_record(out: str, st: str, n: int) -> dict:
    """attempt.json of one attempt; KILLED when the attempt started but never wrote it."""
    return _read_json(os.path.join(state_dir(out, st), f"attempt-{n}", "attempt.json")) or {"state": st, "attempt": n, "status": "KILLED"}


def failed_attempts(out: str, st: str) -> int:
    """Attempts that count toward maxAttemptsPerState: INCOMPLETE and ERROR, and a BUDGET_EXHAUSTED attempt that discovered no more
    lakes than the BUDGET_EXHAUSTED attempt before it. An attempt with failures and no fresh data answer (an outage or a stall), an
    INTERRUPTED one (Ctrl-C) and a killed one (it never wrote attempt.json) never count here."""
    n_failed, last_exhausted = 0, None
    for n in attempts(out, st):
        r = attempt_record(out, st, n)
        if no_fresh_answer(r) or r.get("status") == "INTERRUPTED":
            continue
        if r.get("status") in ("INCOMPLETE", "ERROR"):
            n_failed += 1
        elif r.get("status") == "BUDGET_EXHAUSTED":
            got = r.get("lakesDiscovered") or 0
            if last_exhausted is not None and got <= last_exhausted:
                n_failed += 1
            last_exhausted = got
    return n_failed


def stalled_attempts(out: str, st: str) -> int:
    """Attempts that count toward maxStalledAttemptsPerState. An INTERRUPTED one never counts, as in failed_attempts."""
    return sum(1 for n in attempts(out, st) if stalled(r := attempt_record(out, st, n)) and r.get("status") not in ("INTERRUPTED", "DONE"))


def outage_attempts(out: str, st: str) -> int:
    """Attempts of this state that saw no provider data at all (outage()). Never counted toward a cap, only used to order the states."""
    return sum(1 for n in attempts(out, st) if outage(attempt_record(out, st, n)))


def gave_up_why(rules: dict, out: str, st: str) -> str | None:
    """Why this state is not run again, or None while it still may be."""
    if failed_attempts(out, st) >= max_attempts(rules):
        return f"{max_attempts(rules)} attempts ended INCOMPLETE, ERROR or out of budget with no progress"
    if stalled_attempts(out, st) >= max_stalled(rules):
        return f"{max_stalled(rules)} attempts had failed requests and no fresh provider answer (cached data only)"
    return None


def census_doc(out: str, st: str, n: int) -> dict | None:
    return _read_json(os.path.join(state_dir(out, st), f"attempt-{n}", "census.json"))


# ------------------------------------------------------------------------------------------------------------------ run binding
#: hashed when this module is loaded: the code that runs, whatever happens to the checkout during a long run.
_TOOLS = {os.path.basename(p): LGC.sha256_file(p) for p in (os.path.abspath(__file__), os.path.abspath(LGC.__file__))}


def tool_hashes() -> dict:
    return dict(_TOOLS)


def binding(rules: dict, digest: str, tt: dict, registry: str | None = None, usgs_api: str | None = None,
            evidence: dict | None = None) -> dict:
    return {"registry": registry, "usgsApi": usgs_api,
            "evidenceSha256": _sha(json.dumps(sorted((repr(k), v) for k, v in (evidence or {}).items()), default=str).encode()),"schema": SCHEMA + "/run", "rulesId": rules.get("rulesId"), "rulesSha256": digest,
            "rulesContentSha256": _sha(json.dumps(rules, sort_keys=True, default=str).encode()),
            "inputsSha256": _sha(json.dumps(tt.get("inputs"), sort_keys=True, default=str).encode()), "inputs": tt.get("inputs"),
            "lakesSha256": _sha(json.dumps(sorted(l["lakeId"] for l in tt["lakes"])).encode()), "tools": tool_hashes()}


def check_binding(out: str, want: dict):
    """<out>/run.json: written once by the first invocation; any later invocation must match it exactly (rules, inputs, tools)."""
    path = os.path.join(out, "run.json")
    if not os.path.exists(path):
        _write_json_once(path, want)
        return
    try:
        have = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError) as ex:
        raise Refusal(f"REFUSED: {path} is unreadable ({type(ex).__name__}): check the folder by hand") from None
    diff = sorted(k for k in set(want) | set(have) if want.get(k) != have.get(k))
    if diff:
        raise Refusal(f"REFUSED: {out} belongs to another run ({', '.join(diff)} differ from its run.json): use a new --out folder")


class Lock:
    """<out>/.lock, created exclusively: one invocation per folder at a time."""

    def __init__(self, out: str):
        self.path = os.path.join(out, ".lock")

    def __enter__(self):
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise Refusal(f"REFUSED: {self.path} exists: another invocation is running, or a killed one left it (remove it by hand "
                          "once nothing is running)") from None
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps({"pid": os.getpid(), "startedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}))
        return self

    def __exit__(self, *exc):
        os.unlink(self.path)


# ------------------------------------------------------------------------------------------------------------------ run
def controls(rules: dict, out: str, now: dt.datetime, registry: str | None, usgs_api: str, tt: dict, transport=None,
             sleep=time.sleep, skip: bool = False, clock=None) -> dict:
    """The providers the positive controls disable, from <out>/controls.json, or by running the controls (own budget). controls.json
    is written only when every control passed; a failure is written to controls-failed-<n>.json and raises ControlsFailed."""
    path = os.path.join(out, "controls.json")
    saved = _read_json(path)
    if saved is not None:
        return saved
    if skip:
        return {"skipped": True, "disabledByControls": {}}
    f = fetcher(rules, out, now, transport, sleep, clock)
    census = LGC.Census(rules, f, now, usgs_api)
    census.per_state_mode = True
    ids = {c["lakeId"] for c in LGC.CONTROLS}
    targets = {t["lakeId"]: dict(t) for t in tt["lakes"] if t["lakeId"] in ids}
    try:
        census.load_geometry(list(targets.values()), registry)
    except Exception as ex:  # noqa: BLE001 - the lakes stay POINT_ONLY, as in run_census
        census.errors.append({"stage": "geometry", "error": str(ex)[:300]})
    try:
        res = LGC.run_controls(census, targets)
        bad = request_controls(rules, census)
        if bad:
            res["requestControlsFailed"] = bad
            res["disabledByControls"] = dict(res["disabledByControls"], usgs="; ".join(bad))
    except Exception as ex:  # noqa: BLE001 - a controls step that cannot finish is a failed controls step
        res = {"results": {}, "error": f"{type(ex).__name__}: {str(ex)[:300]}", "disabledByControls": {"*": "controls step raised"}}
    res.update({"errors": census.errors, "requests": f.count, "cacheHits": f.cache_hits, "at": now.isoformat(timespec="seconds")})
    k = len(glob.glob(os.path.join(glob.escape(out), "controls-requests-*.jsonl"))) + 1
    LGC._write_once(os.path.join(out, f"controls-requests-{k}.jsonl"), "".join(json.dumps(r) + "\n" for r in f.log).encode())
    if res.get("disabledByControls"):
        n = len(glob.glob(os.path.join(glob.escape(out), "controls-failed-*.json"))) + 1
        _write_json_once(os.path.join(out, f"controls-failed-{n}.json"), res)
        raise ControlsFailed(f"CONTROLS FAILED: {sorted(res['disabledByControls'])} not rediscovered; no state was run "
                             f"(controls-failed-{n}.json). Nothing is saved as disabled: the next invocation runs the controls again.")
    _write_json_once(path, res)
    return res


def request_controls(rules: dict, census) -> list[str]:
    """What is wrong with the USGS requests the positive controls do not cover (rules.requestControls): an area with no lake gauge must get
    the empty answer (run 1 misread it for 120 of 152 lakes), and the time-stamp and bound-site requests, never sent by run 1, must be
    answered. If one of them failed for every state, the one counted run would be spent for nothing. Time stamps only, as in the census."""
    ctl, bad = rules.get("requestControls"), []
    if not ctl:
        return bad
    try:
        st, body = census.f.get(LGC.USGS_SITE, {"format": "rdb", "bBox": ctl["emptyArea"]["bBox"], "parameterCd": ",".join(sorted(census.params)),
                                                "siteStatus": "all", "seriesCatalogOutput": "true"}, valid=LGC.is_usgs_site_rdb)
        if st != 200 and not LGC.waterservices_empty(st, body):
            bad.append(f"empty area: HTTP {st}, {len(body)} bytes, sha256 {LGC.sha256_bytes(body)}")
    except Exception as ex:  # noqa: BLE001 - robots, budget or network: a failed control
        bad.append(f"empty area: {str(ex)[:200]}")
    n = len(census.errors)
    census.usgs_iv_timestamps([dict(c) for c in ctl["timeStamps"]])
    census.usgs_coords([c["station"] for c in ctl["timeStamps"]])
    return bad + [f"{e['stage']}: {e['error']}" for e in census.errors[n:]]


def gaps(result: dict) -> list[str]:
    """What keeps a finished state attempt from DONE: retryable per-lake codes and failed run-level stages. No HTTP status excuses
    a gap: a 4xx may be a temporary block or our own bad request, so the state is retried and, if it never clears, ends visibly as
    GAVE_UP at the cap (never silently DONE with provider data missing)."""
    out = []
    for l in result.get("lakes") or []:
        for code in l.get("discoveryIncomplete") or []:
            if code.split(":")[0] in RETRYABLE:
                out.append(f"{l['lakeId']}: {code}")
    for e in result.get("errors") or []:
        if "lakeId" not in e and e.get("stage") in RUN_STAGES and "pagination cap" not in str(e.get("error")):
            out.append(f"stage {e['stage']}: {str(e.get('error'))[:120]}")
        elif "lakeId" in e and e.get("stage") in LAKE_RETRY_STAGES:
            out.append(f"{e['lakeId']}: stage {e['stage']}: {str(e.get('error'))[:120]}")
    return out


def run_state(rules: dict, digest: str, st: str, lake_ids: list[str], out: str, now: dt.datetime, registry: str | None, usgs_api: str,
              tt: dict, disabled: dict, transport=None, sleep=time.sleep, evidence: dict | None = None, clock=None) -> dict:
    """One attempt for one state with its own budget. Always leaves attempt.started.json and attempt.json; marks the state DONE only
    when it is complete."""
    n = (attempts(out, st) or [0])[-1] + 1
    adir = os.path.join(state_dir(out, st), f"attempt-{n}")
    _write_json_once(os.path.join(adir, "attempt.started.json"), {"state": st, "attempt": n, "at": now.isoformat(timespec="seconds")})
    f = fetcher(rules, out, now, transport, sleep, clock)   # shared cache: <out>/cache
    rec = {"state": st, "attempt": n, "lakesTargeted": len(lake_ids)}
    try:
        try:
            result = LGC.run_census(rules, digest, f, now, registry, only=lake_ids, usgs_api=usgs_api, skip_controls=True,
                                    targets_table=tt, evidence=evidence, disabled=disabled, claims_from_table=True,
                                    per_state_mode=True)
        except LGC.Refused as ex:
            if f.exhausted:      # the budget ran out where run_census does not catch it: this state stays not done
                rec.update(status="BUDGET_EXHAUSTED", error=str(ex)[:300], requests=f.count)
                return rec
            rec.update(status="ERROR", error=f"REFUSED {str(ex)[:300]}", requests=f.count)
            raise                # e.g. a request before notBefore: nothing more can run in this invocation
        except Exception as ex:  # noqa: BLE001 - recorded; this state stays not done and the next state runs
            rec.update(status="ERROR", error=f"{type(ex).__name__}: {str(ex)[:300]}", requests=f.count)
            return rec
        result["byState"] = {"state": st, "attempt": n, "maxRequestsPerState": per_state(rules)}
        shas = LGC.write_outputs(adir, result, f)
        s = result["summary"]
        g = gaps(result)
        discovered_all = s["lakesDiscovered"] == s["lakesTargeted"] == len(lake_ids)
        complete = not s["budgetExhausted"] and discovered_all and not g
        status = "DONE" if complete else ("BUDGET_EXHAUSTED" if s["budgetExhausted"] else "INCOMPLETE")
        rec.update(status=status, outputs=shas, requests=f.count, cacheHits=f.cache_hits, lakesDiscovered=s["lakesDiscovered"],
                   gaps=g[:50], gapCount=len(g))
        if complete:
            _write_json_once(os.path.join(state_dir(out, st), DONE), {k: rec[k] for k in ("state", "attempt", "outputs", "requests",
                                                                                         "cacheHits", "lakesDiscovered", "lakesTargeted")})
        return rec
    except KeyboardInterrupt:  # an operator's Ctrl-C, in discovery or while writing outputs: recorded, never counted toward the cap
        if done_record(out, st) is None:
            rec.update(status="INTERRUPTED", requests=f.count)
        raise
    except Exception as ex:  # e.g. a full disk while writing the outputs or state.done.json: never a DONE without its record
        if done_record(out, st) is None:
            rec.update(status="ERROR", requests=f.count)
            rec.setdefault("error", f"{type(ex).__name__}: {str(ex)[:300]}")
        raise
    finally:
        rec.setdefault("status", "ERROR")
        rec["failedRequests"], rec["dataAnswers"], rec["dataCached"] = data_answers(f)
        _write_json_once(os.path.join(adir, "attempt.json"), rec)


def _score(c: dict) -> tuple:
    p = c["position"]
    return (0 if p.get("inside") else 1, p["distanceToOutlineM"] if p.get("distanceToOutlineM") is not None else p.get("distanceToPointM"))


def cross_state_s7(docs: dict[str, dict]) -> list[dict]:
    """S7 across state borders, from each state's census.json ({state: doc}). The same rule as finalize: a station goes to the lake
    it is inside or nearest; a SHORTLIST or HAND_REVIEW candidate whose station another state's lake has inside or nearer is REJECT."""
    best: dict[tuple, tuple] = {}
    for st, doc in docs.items():
        for l in doc.get("lakes") or []:
            for c in l.get("candidates") or []:
                if not c.get("position"):
                    continue
                k = LGC.series_key(c["provider"], c.get("station"), c.get("series"))
                sc = _score(c)
                if k not in best or sc < best[k][0]:
                    best[k] = (sc, l["lakeId"], st)
    out = []
    for st, doc in docs.items():
        for l in doc.get("lakes") or []:
            for c in l.get("candidates") or []:
                v = (c.get("selection") or {}).get("verdict")
                if v not in ("SHORTLIST", "HAND_REVIEW"):
                    continue
                k = LGC.series_key(c["provider"], c.get("station"), c.get("series"))
                _, owner, owner_st = best.get(k, (None, l["lakeId"], st))
                if owner != l["lakeId"] and owner_st != st:
                    out.append({"state": st, "lakeId": l["lakeId"], "provider": c["provider"], "station": c.get("station"),
                                "series": c.get("series"), "was": v, "now": "REJECT",
                                "reason": f"S7 {owner} ({owner_st}) has this station inside or nearer"})
    return out


def manifest(rules: dict, digest: str, out: str, groups: dict[str, list[str]], now: dt.datetime, this_run: dict[str, dict]) -> dict:
    states, docs = {}, {}
    for st, ids in groups.items():
        d, fin = done_record(out, st), final_record(out, st)
        a = attempts(out, st)
        row = {"lakesTargeted": len(ids), "attempts": a, "ranThisInvocation": st in this_run}
        if d:
            row.update(status="DONE", attempt=d["attempt"], outputs=d["outputs"], lakesDiscovered=d["lakesDiscovered"])
        elif fin:
            row.update(status="GAVE_UP", attempt=fin.get("attempt"), why=fin.get("why"))
        elif st in this_run:
            row.update({k: v for k, v in this_run[st].items() if k in ("status", "attempt", "outputs", "error", "lakesDiscovered", "gapCount")})
        elif a:
            r = attempt_record(out, st, a[-1])
            row.update({k: v for k, v in r.items() if k in ("status", "attempt", "error", "lakesDiscovered", "gapCount")})
        else:
            row["status"] = "NOT_STARTED"
        if st in this_run:
            row["requestsThisInvocation"] = this_run[st].get("requests")
        states[st] = row
        n = row.get("attempt")
        doc = census_doc(out, st, n) if isinstance(n, int) else None
        if doc is not None:
            docs[st] = doc
    tally = {}
    for r in states.values():
        tally[r["status"]] = tally.get(r["status"], 0) + 1
    all_done = all(r["status"] == "DONE" for r in states.values())
    s7 = cross_state_s7(docs)
    return {"schema": SCHEMA, "labels": LGC.LABELS, "rulesId": rules.get("rulesId"), "rulesSha256": digest,
            "maxRequestsPerState": per_state(rules), "maxAttemptsPerState": max_attempts(rules),
            "maxStalledAttemptsPerState": max_stalled(rules),
            "cacheMaxAgeHours": cache_max_age(rules).total_seconds() / 3600, "generatedAt": now.isoformat(timespec="seconds"),
            "states": states, "complete": all_done,
            "crossStateS7": {"final": all_done, "statesCompared": sorted(docs), "rejected": len(s7)}, "_s7": s7,
            "totals": {"states": len(states), "byStatus": tally,
                       "lakesTargeted": sum(r["lakesTargeted"] for r in states.values()),
                       "lakesInDoneStates": sum(r["lakesTargeted"] for r in states.values() if r["status"] == "DONE"),
                       "requestsThisInvocation": sum(r.get("requests") or 0 for r in this_run.values())},
            "valuesRead": "none (USGS IV time stamps only; values dropped at parse time)"}


def run_by_state(rules: dict, digest: str, out: str, now: dt.datetime, registry: str | None = LGC.REGISTRY_BASE, usgs_api: str = "auto",
                 transport=None, sleep=time.sleep, states: list[str] | None = None, max_states: int | None = None,
                 targets_table: dict | None = None, evidence: dict | None = None, skip_controls: bool = False, clock=None,
                 locked: bool = False) -> dict:
    """`locked`: the caller already holds Lock(out) (census_step holds it for the whole census)."""
    per_state(rules)
    max_attempts(rules)
    max_stalled(rules)
    cache_max_age(rules)
    if now < LGC.not_before(rules):
        raise Refusal(f"REFUSED: the census may not run before {rules['notBefore']} ({rules.get('notBeforeReason')})")
    if states is not None and not states:
        raise Refusal("REFUSED: --states names no state (leave it out to run every state)")
    tt = targets_table or LGC.load_targets()
    groups = states_of(tt["lakes"])
    unknown = sorted(set(states or []) - set(groups))
    if unknown:
        raise Refusal(f"REFUSED: no directory lakes in state(s) {unknown}")
    os.makedirs(out, exist_ok=True)
    with contextlib.nullcontext() if locked else Lock(out):
        check_binding(out, binding(rules, digest, tt, registry, usgs_api, evidence))
        ctl = controls(rules, out, now, registry, usgs_api, tt, transport, sleep, skip=skip_controls, clock=clock)
        disabled = dict(ctl.get("disabledByControls") or {})
        this_run: dict[str, dict] = {}
        stopped, stalls = None, []
        try:
            for st, ids in sorted(groups.items(), key=lambda kv: (stalled_attempts(out, kv[0]) + outage_attempts(out, kv[0]), kv[0])):
                if states and st not in states:
                    continue
                if done_record(out, st) or final_record(out, st):
                    continue
                why = gave_up_why(rules, out, st)
                if why:
                    _write_json_once(os.path.join(state_dir(out, st), FINAL),
                                     {"state": st, "status": "GAVE_UP", "attempt": (attempts(out, st) or [None])[-1],
                                      "why": why})
                    continue
                if max_states is not None and len(this_run) >= max_states:
                    break
                print(f"  state {st}: {len(ids)} lakes, budget {per_state(rules)}", file=sys.stderr)
                stalled_before = stalled_attempts(out, st) > 0
                this_run[st] = run_state(rules, digest, st, ids, out, now, registry, usgs_api, tt, disabled, transport, sleep, evidence, clock)
                if outage(this_run[st]):
                    stopped = (f"state {st}: {this_run[st]['failedRequests']} requests failed and no data request was answered "
                               "(an outage): stopping")
                    print(f"  {stopped}", file=sys.stderr)
                    break
                if not stalled_before:
                    stalls = stalls + [st] if stalled(this_run[st]) and this_run[st].get("status") != "DONE" else []
                if len(stalls) >= STALLS_TO_STOP:
                    stopped = (f"states {', '.join(stalls)}: requests failed and no data request was answered in {len(stalls)} states in a "
                               "row, only cached data (a likely outage): stopping")
                    print(f"  {stopped}", file=sys.stderr)
                    break
        finally:   # a manifest is written even when a refusal stops the invocation
            doc = manifest(rules, digest, out, groups, now, this_run)
            n = next_invocation(out)
            doc["invocation"] = n
            doc["stopped"] = stopped
            s7 = doc.pop("_s7")
            doc["crossStateS7"]["file"] = f"s7-cross-state-{n}.json"
            doc["crossStateS7"]["sha256"] = _write_json_once(os.path.join(out, f"s7-cross-state-{n}.json"),
                                                             {"schema": SCHEMA + "/s7", "invocation": n, "final": doc["complete"],
                                                              "rejected": s7})
            _write_json_once(os.path.join(out, f"manifest-{n}.json"), doc)
    return doc


def next_invocation(out: str) -> int:
    """One past the highest number used by either manifest-<n>.json or s7-cross-state-<n>.json, so a kill between the two writes
    never makes a later invocation collide with a leftover file."""
    used = [int(m.group(1)) for p in glob.glob(os.path.join(glob.escape(out), "*-*.json"))
            if (m := re.search(r"(?:manifest|s7-cross-state)-(\d+)\.json$", p))]
    return max(used, default=0) + 1


def latest_manifest(out: str) -> dict | None:
    ms = sorted(glob.glob(os.path.join(glob.escape(out), "manifest-*.json")), key=lambda p: int(p.rsplit("-", 1)[1].split(".")[0]))
    return json.load(open(ms[-1], encoding="utf-8")) if ms else None


# ------------------------------------------------------------------------------------------------------------------ registered run
TERMINAL = ("DONE", "GAVE_UP")


def load_registered(path: str | None = None) -> tuple[dict, str]:
    rules, digest = load_rules_file(path or RULES)
    if rules.get("rulesId") != RULES_ID:
        raise Refusal(f"REFUSED: rules {rules.get('rulesId')} are not the current registration {RULES_ID}")
    return rules, digest


def _patient(read, sleep, wait: int = LGC.CONFIRM_POLL_SECONDS, limit: int = LGC.CONFIRM_WAIT_SECONDS):
    """Retry a ledger call that failed only because `gh` could not read #51 (the ledger documents that the same object may call again).
    Every other refusal is raised at once."""
    waited = 0
    while True:
        try:
            return read()
        except LGC.LedgerRefusal as ex:
            if not str(ex).startswith("gh api") or waited >= limit:
                raise
            print(f"  #51 could not be read ({str(ex)[:120]}); retrying in {wait} s", file=sys.stderr)
        sleep(wait)
        waited += wait


def check_controls(led, base: str) -> None:
    """The census needs this ledger's completed controls step, with its controls.json unchanged and every control rediscovered."""
    done = next((e for e in led.entries() if e["step"] == LGC.CONTROLS_STEP and e["status"] == "COMPLETED"), None)
    if done is None:
        raise LGC.LedgerRefusal("no completed controls step: run `controls` first")
    path, want = os.path.join(base, "controls.json"), done["outputs"].get("controls.json")
    if want is None:
        raise LGC.LedgerRefusal("the controls step completed as failed: no census can run under this rules id")
    if not os.path.exists(path) or LGC.sha256_file(path) != want:
        raise LGC.LedgerRefusal(f"{path} is missing or is not the file the controls step recorded")


def controls_step(rules: dict, digest: str, clock, transport=None, sleep=time.sleep) -> int:
    """The positive controls, once, in one ledger attempt of up to fetch.controlsMaxTries tries. Exit 3 when every try failed."""
    led = LGC.open_ledger(rules, digest)
    base, fixed, tt = LGC.run_folder(led, rules), rules["runBinding"]["fixedArguments"], LGC.load_targets()
    want = binding(rules, digest, tt, fixed["registry"], fixed["usgsApi"])
    tries, wait = _positive_int(rules, "controlsMaxTries", None), _positive_int(rules, "passWaitSeconds", None)
    os.makedirs(base, exist_ok=True)
    with Lock(base):
        check_binding(base, want)
        led.begin(LGC.CONTROLS_STEP, LGC.KEY, args={"tools": tool_hashes(), "rulesSha256": digest, "inputFiles": tt["inputs"],
                                                    "cacheBefore": LGC.tree(os.path.join(base, "cache"))})
        try:
            for i in range(tries):
                try:
                    res, code = controls(rules, base, clock(), fixed["registry"], fixed["usgsApi"], tt, transport, sleep, clock=clock), 0
                    break
                except ControlsFailed as ex:
                    res, code = {"failed": str(ex)}, 3
                    print(str(ex), file=sys.stderr)
                    if i + 1 < tries:
                        sleep(wait)
            names = sorted(n for n in os.listdir(base) if re.match(r"(controls(-failed-\d+)?|run)\.json$|controls-requests-\d+\.jsonl$", n))
            led.complete(LGC.CONTROLS_STEP, LGC.KEY, outputs={n: LGC.sha256_file(os.path.join(base, n)) for n in names})
        except BaseException as ex:
            sent = os.path.isdir(os.path.join(base, "cache"))   # the first Fetcher makes it, before any request
            _end(led, LGC.CONTROLS_STEP, sent, ex)
            raise
    print(json.dumps(res, indent=1, default=str))
    return code


def _end(led, step: str, sent: bool, ex: BaseException) -> None:
    """Abort only an attempt that ended before any request could have been sent; otherwise leave it STARTED with no end (terminal)."""
    if not sent and not isinstance(ex, LGC.LedgerRefusal):
        led.abort_before_result(step, LGC.KEY, f"ended before any request: {type(ex).__name__}: {str(ex)[:200]}")
    else:
        print(f"FAILED: {step} stopped; the attempt stays STARTED with no end, which is terminal for {led.protocol_id} (recovery: a new "
              "rules id and revised rules recording the #51 human review)", file=sys.stderr)


def census_passes(rules: dict, digest: str, out: str, clock, registry: str, usgs_api: str, tt: dict, transport=None,
                  sleep=time.sleep) -> tuple[dict, int]:
    """run_by_state again and again until every state is DONE or GAVE_UP, or fetch.maxPasses. Waits fetch.passWaitSeconds before a pass
    only when that pass will send requests (a state whose cap is reached is only written down as GAVE_UP). Returns the last manifest."""
    n_max, wait = _positive_int(rules, "maxPasses", None), _positive_int(rules, "passWaitSeconds", None)
    for n in range(1, n_max + 1):
        doc = run_by_state(rules, digest, out, clock(), registry=registry, usgs_api=usgs_api, transport=transport, sleep=sleep,
                           targets_table=tt, clock=clock, locked=True)
        left = [st for st, r in doc["states"].items() if r["status"] not in TERMINAL]
        print(f"  pass {n}: {doc['totals']['byStatus']}", file=sys.stderr)
        if not left:
            break
        if n < n_max and any(gave_up_why(rules, out, st) is None for st in left):
            sleep(wait)
    return doc, n


def combined_summary(rules: dict, out: str, doc: dict, tt: dict) -> dict:
    """The fleet summary over the lakes of DONE states only, with the last pass's cross-state S7 file applied. That file compares every
    state with an output, so a station nearer a lake of a state that is not DONE is rejected too (conservative)."""
    done = sorted(st for st, r in doc["states"].items() if r["status"] == "DONE")
    docs = {st: census_doc(out, st, doc["states"][st]["attempt"]) for st in done}
    with open(os.path.join(out, f"s7-cross-state-{doc['invocation']}.json"), encoding="utf-8") as fh:
        s7 = [r for r in json.load(fh)["rejected"] if r["state"] in done]
    gone = {(r["lakeId"], LGC.series_key(r["provider"], r["station"], r["series"])): r["reason"] for r in s7}
    lakes = []
    for st in done:
        for l in docs[st]["lakes"]:
            for c in l["candidates"]:
                why = gone.get((l["lakeId"], LGC.series_key(c["provider"], c.get("station"), c.get("series"))))
                if why and c.get("selection"):
                    c["selection"] = {"verdict": "REJECT", "reasons": [why]}
            best = next((c for c in l["candidates"] if (c.get("selection") or {}).get("verdict") == "SHORTLIST"), None)
            l["bestShortlist"] = best and {"provider": best["provider"], "station": best["station"], "series": best["series"],
                                           "capability": best["capabilityIfBound"]}
            lakes.append(l)
    errs: dict[str, int] = {}
    for d in docs.values():
        for k, v in (d["summary"].get("errorsByStage") or {}).items():
            errs[k] = errs.get(k, 0) + v
    return {"schema": SCHEMA + "/combined", "labels": LGC.LABELS, "rulesId": doc["rulesId"], "rulesSha256": doc["rulesSha256"],
            "statesDone": done, "statesNotDone": {st: r["status"] for st, r in doc["states"].items() if st not in done},
            "lakesInDoneStates": len(lakes), "lakesInStatesNotDone": len(tt["lakes"]) - len(lakes), "crossStateS7Rejected": len(s7),
            "errorsByStage": errs, "summary": LGC.summarize(rules, lakes, reviewed_count=sum(1 for t in tt["lakes"] if t["reviewed"])),
            "valuesRead": doc["valuesRead"]}


def census_step(rules: dict, digest: str, clock, transport=None, sleep=time.sleep, poster=None) -> int:
    """The census, in one ledger attempt, holding the folder lock from before `begin` to the end (a lock found later would be terminal)."""
    led = LGC.open_ledger(rules, digest)
    base = LGC.run_folder(led, rules)
    check_controls(led, base)
    with Lock(base):
        return _census_locked(led, rules, digest, clock, transport, sleep, poster)


def _census_locked(led, rules: dict, digest: str, clock, transport, sleep, poster) -> int:
    base, fixed, tt = LGC.run_folder(led, rules), rules["runBinding"]["fixedArguments"], LGC.load_targets()
    check_binding(base, binding(rules, digest, tt, fixed["registry"], fixed["usgsApi"]))
    if os.path.exists(os.path.join(base, "states")):
        raise LGC.LedgerRefusal(f"{base}/states already exists: states were run before this census began")
    run = led.begin(LGC.CENSUS_STEP, LGC.KEY, args={"tools": tool_hashes(), "rulesSha256": digest, "inputFiles": tt["inputs"],
                                                    "registrySource": fixed["registry"], "usgsApi": fixed["usgsApi"],
                                                    "cacheBefore": LGC.tree(os.path.join(base, "cache"))})
    records, began = os.path.join(base, f"census-run-{run}-records"), False
    try:
        LGC._emit(records, "run-start.txt", led.start_text(LGC.CENSUS_STEP, LGC.KEY), poster)
        _patient(lambda: LGC._wait_for(lambda: led.confirm_started(LGC.CENSUS_STEP, LGC.KEY), sleep, "Run start"), sleep)
        began = True
        doc, passes = census_passes(rules, digest, base, clock, fixed["registry"], fixed["usgsApi"], tt, transport, sleep)
        comb = dict(combined_summary(rules, base, doc, tt), runBinding={"ledger": str(led.path), "anchor": led.anchor(), "attempt": run})
        _write_json_once(os.path.join(base, "combined.summary.json"), comb)
        names = ["run.json", "controls.json", "combined.summary.json", f"manifest-{doc['invocation']}.json",
                 f"s7-cross-state-{doc['invocation']}.json"]
        outputs = {n: LGC.sha256_file(os.path.join(base, n)) for n in names} | {"states": LGC.tree(os.path.join(base, "states"))}
        led.record_outputs(LGC.CENSUS_STEP, LGC.KEY, outputs)
        s = comb["summary"]
        sent = sum(attempt_record(base, st, n).get("requests") or 0 for st in doc["states"] for n in attempts(base, st))
        result = {"passes": passes, "requests": sent, "statesByStatus": doc["totals"]["byStatus"], "statesNotDone": comb["statesNotDone"],
                  "lakesInDoneStates": comb["lakesInDoneStates"], "lakesInStatesNotDone": comb["lakesInStatesNotDone"],
                  "binding": {k: s["binding"][k] for k in ("lakes", "withShortlist", "handReviewOnly", "noCandidate", "incomplete",
                                                           "ceilingIfAllShortlistPassStageB")},
                  "v3EligibleLakes": s["independentTruth"]["lakesWithV3Eligible"], "cacheAfter": LGC.tree(os.path.join(base, "cache"))}
        entry = _patient(lambda: led.complete(LGC.CENSUS_STEP, LGC.KEY, outputs=outputs, result=result), sleep)
    except BaseException as ex:
        _end(led, LGC.CENSUS_STEP, began, ex)
        raise
    print(json.dumps(dict(result, counted=entry["counted"], errorsByStage=comb["errorsByStage"],
                          incompleteCodes=s["binding"]["incompleteCodesAllLakes"], candidateTiers=s["independentTruth"]["candidateTiers"]), indent=1))
    LGC._emit(records, "run-result.txt", led.result_text(LGC.CENSUS_STEP, LGC.KEY), poster)
    print("Then run: lake_gauge_census_by_state.py confirm-result")
    return 0


def registered(cmd: str, clock, transport=None, sleep=time.sleep, poster=None) -> int:
    rules, digest = load_registered()
    if cmd == "verify":
        print(f"OK {rules['rulesId']} sha256 {digest}")
        return 0
    if cmd == "anchor":
        led = LGC.open_ledger(rules, digest)
        LGC._emit(os.path.join(LGC.run_folder(led, rules), "records"), "run-anchor.txt", led.post_anchor_text(), poster)
        return 0
    if cmd == "confirm-result":
        led = LGC.open_ledger(rules, digest)
        print(json.dumps(_patient(lambda: LGC._wait_for(lambda: led.confirm_result(LGC.CENSUS_STEP, LGC.KEY), sleep, "Run result"), sleep),
                         indent=1, default=str))
        return 0
    if cmd == "audit":
        print(json.dumps(LGC.open_ledger(rules, digest).audit(check_external=True), indent=1, default=str))
        return 0
    if clock() < LGC.not_before(rules):
        raise Refusal(f"REFUSED: no networked step may run before {rules['notBefore']} ({rules['notBeforeReason']})")
    if cmd == "controls":
        return controls_step(rules, digest, clock, transport, sleep)
    return census_step(rules, digest, clock, transport, sleep, poster)


# ------------------------------------------------------------------------------------------------------------------ cli
REGISTERED = {"verify": "check the registered rules' sha256", "anchor": "open the run ledger and print the Run anchor text to post on #51",
              "controls": "the positive controls, once", "census": "the census, every state, one process",
              "confirm-result": "after posting the Run result text on #51", "audit": "the ledger audit, checking the #51 trail"}


def main(argv=None, now: dt.datetime | None = None, transport=None, sleep=time.sleep, poster=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in REGISTERED.items():
        sub.add_parser(name, help=text)
    p = sub.add_parser("plan")
    p.add_argument("--rules", default=RULES)
    r = sub.add_parser("run")
    r.add_argument("--rules", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--states", nargs="+")
    r.add_argument("--max-states", type=int)
    s = sub.add_parser("status")
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "status":
            m = latest_manifest(a.out)
            print(json.dumps(m["totals"] if m else {"manifest": None}, indent=1))
            return 0
        if a.cmd in REGISTERED:
            return registered(a.cmd, (lambda: now) if now else (lambda: dt.datetime.now(dt.timezone.utc)), transport, sleep, poster)
        rules, digest = load_rules_file(a.rules)
        if a.cmd == "run" and rules.get("runBinding"):
            raise Refusal(f"REFUSED: {rules.get('rulesId')} is bound to the run ledger: use `controls` and `census`")
        if a.cmd == "plan":
            groups = states_of(LGC.load_targets()["lakes"])
            print(json.dumps({"rulesId": rules.get("rulesId"), "maxRequestsPerState": per_state(rules), "states": len(groups),
                              "lakes": sum(len(v) for v in groups.values()), "largestState": max(groups.items(), key=lambda kv: len(kv[1]))[0],
                              "lakesPerState": {k: len(v) for k, v in groups.items()}}, indent=1))
            return 0
        doc = run_by_state(rules, digest, a.out, now or dt.datetime.now(dt.timezone.utc), transport=transport, sleep=sleep,
                           states=a.states, max_states=a.max_states)
        print(json.dumps(doc["totals"], indent=1))
        return 0
    except ControlsFailed as ex:
        print(str(ex), file=sys.stderr)
        return 3
    except Refusal as ex:
        print(str(ex), file=sys.stderr)
        return 2
    except LGC.LedgerRefusal as ex:
        print(f"REFUSED: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
