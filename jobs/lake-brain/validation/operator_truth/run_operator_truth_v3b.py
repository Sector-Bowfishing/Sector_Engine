#!/usr/bin/env python3
"""Operator-truth v3b, the READ-ONLY runner (step 5 of section 9 of PREREGISTRATION_v3b.DRAFT.md). Written before census run 2 started.

It cannot run yet. Every command but `--help` refuses until PREREGISTRATION_v3b.md, its .sha256 lock and the frozen list exist and match.
The registration carries two machine-read blocks; this file never needs editing to fill them in:

  <!-- window:begin -->             <!-- pins:begin -->
  first night: YYYY-MM-DD           `file name` sha256          (every name in PINNED)
  <!-- window:end -->               <!-- pins:end -->

  verify          the lock, the pins, the frozen list's own inputs, the window and the 72 h rule (no network but git)
  anchor-text     open the run ledger and print its `Run anchor:` comment for Sector_Ops #51
  fetch           once, inside section 6's fetch window: store every raw answer (write-once). Computes and prints nothing about a level.
  evaluate        the one counted run: offline, from the stored answers only. Start and result are posted on #51.
  confirm-result  write the `Run result:` text if `evaluate` stopped before it did, and confirm it once posted

Once `evaluate` has printed the start comment, leave it running until it prints the result: a process that ends in between leaves the one run
open for good, and the protocol then needs a new id.

Matching, the per-lake class and the fleet verdict are v2's own functions (run_operator_truth_v2.py, pinned), given v3b's nights: the stored
answers are replayed through them. GET only, through the census's Fetcher (host allowlist, robots.txt, 1 s spacing, no redirects). It writes
only into the Lake research folder and the protocol's ledger, and never proposes a status: a PASS changes nothing (section 10, answer 4).
exit: 0 ok; 2 refused; 3 the fetch attempt failed and was aborted
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import datetime as dt
import gzip
import hashlib
import importlib.util
import io
import json
import os
import platform
import re
import signal
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "research"))
import freeze_v3b as FZ  # noqa: E402
import protocol_run_ledger as PRL  # noqa: E402

BS, LGC, CBS, V3B = FZ.BS, FZ.LGC, FZ.CBS, FZ.V3B
Refusal, refuse = FZ.Refusal, FZ.refuse          # a SystemExit, so v2's "record the error and go on" can never swallow it
PROTOCOL = "lake-operator-truth-v3b"
PREREG = os.path.join(HERE, "PREREGISTRATION_v3b.md")
LOCK = os.path.join(HERE, "PREREGISTRATION_v3b.sha256")
FROZEN = os.path.join(HERE, "frozen_v3b.json")
# The frozen list's `inputs` name -> the committed file it must be (section 5: the registration pins the evidence, the relays and the log).
EVIDENCE = {"evidence": os.path.join(HERE, "origin_evidence_v3b.json"), "relays": os.path.join(HERE, "relays_v3b.json"),
            "log": os.path.join(HERE, "evidence_log_v3b.jsonl"), "procedure": FZ.PROCEDURE, "script": os.path.abspath(FZ.__file__),
            "censusRules": FZ.CENSUS_RULES}
CODE = [os.path.abspath(__file__), os.path.join(HERE, "run_operator_truth_v2.py"), BS.__file__, V3B.__file__, LGC.__file__, CBS.__file__, PRL.__file__]
PINNED = {os.path.basename(p): os.path.abspath(p) for p in [FROZEN, *EVIDENCE.values(), *CODE]}

N_NIGHTS = 21
REGISTER_BEFORE = dt.timedelta(hours=72)            # section 6
FETCH_FROM, FETCH_UNTIL = dt.timedelta(hours=24), dt.timedelta(days=6)
HOSTS = ("waterservices.usgs.gov", "cwms-data.usace.army.mil")
TIMEOUT_S = 180                                     # WaterServices is being slowed on purpose before it closes (section 6)
FETCH_ATTEMPTS = 3                                  # attempts begun, over all runs; only one can complete
FETCH, EVALUATE, KEY = "fetch", "evaluate", "all"
RESULT_STEPS = frozenset({EVALUATE})
MAX_UNSETTLED = 0.20                                # share of one host's requests that may end without a settled answer (section 6)
LIST_WAIT_S, LIST_LIMIT_S = 20, 3600                # waiting for #51 to list a comment; it is posted once, never again


def load_v2(nights: list[dt.date]):
    """A private copy of the v2 runner whose only change is the nights; the shared module stays as it is."""
    spec = importlib.util.spec_from_file_location("_operator_truth_v2_for_v3b", os.path.join(HERE, "run_operator_truth_v2.py"))
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    m.NIGHTS = nights
    return m


# ------------------------------------------------------------------------------------------------ registration
def read_window(text: str) -> list[dt.date]:
    m = re.search(r"<!-- window:begin -->\s*first night: (\d{4}-\d{2}-\d{2})\s*<!-- window:end -->", text)
    if not m:
        refuse("the registration has no readable window block")
    try:
        first = dt.date.fromisoformat(m.group(1))
    except ValueError:
        refuse(f"the first night {m.group(1)} is not a date")
    return [first + dt.timedelta(days=i) for i in range(N_NIGHTS)]


def read_registration(prereg: str | None = None, lock: str | None = None, pinned: dict | None = None) -> dict:
    """The locked registration and its frozen list. Any missing or differing file refuses."""
    prereg, lock, pinned = prereg or PREREG, lock or LOCK, PINNED if pinned is None else pinned
    if not os.path.exists(prereg) or not os.path.exists(lock):
        refuse("v3b is not registered: PREREGISTRATION_v3b.md or its .sha256 is missing")
    with open(lock, encoding="utf-8") as f:
        want = (f.read().split() or [""])[0]
    digest = LGC.sha256_file(prereg)
    if digest != want:
        refuse("the registration differs from its .sha256 lock")
    with open(prereg, encoding="utf-8") as f:
        text = f.read()
    nights = read_window(text)
    pins = load_v2(nights).read_pins(text)
    if set(pins) != set(pinned):
        refuse(f"the registration must pin exactly {', '.join(sorted(pinned))}; missing {sorted(set(pinned) - set(pins))}, unknown {sorted(set(pins) - set(pinned))}")
    for name, path in pinned.items():
        if not os.path.exists(path) or LGC.sha256_file(path) != pins[name]:
            refuse(f"{name} is missing or differs from its pin")
    frozen = FZ.read_json(pinned[os.path.basename(FROZEN)])
    if frozen.get("protocol") != PROTOCOL:
        refuse("the frozen list belongs to another protocol")
    for key, path in EVIDENCE.items():
        if frozen["inputs"].get(key) != pins[os.path.basename(path)]:
            refuse(f"the frozen list was not made from the pinned {os.path.basename(path)}")
    return {"nights": nights, "frozen": frozen, "sha256": digest, "pins": pins}


# ------------------------------------------------------------------------------------------------ what is read
def truth_ref(c: dict) -> dict:
    """The frozen truth as v2's reader takes it. A USGS site without instantaneous values is read as daily values, every statistic, with the
    Brain's precedence. The cadence is v2's rule, so a CWMS interval that states no length is matched as sub-daily."""
    if c["provider"] == "usgs":
        if not isinstance(c.get("ivAvailable"), bool):
            refuse(f"USGS {c['station']}: the frozen list does not say whether instantaneous values exist")
        e = {"provider": "usgs", "station": c["station"], "series": c["series"]} if c["ivAvailable"] else \
            {"kind": "usgsDaily", "site": c["station"], "param": c["series"], "stat": "dv"}
    elif c["provider"] == "cwms":
        e = {"provider": "cwms", "station": c["station"], "series": c["series"]}
    else:
        refuse(f"no reader for a {c['provider']} truth")
    ref = BS.candidate(e, "history")
    return dict(ref, datum=c.get("datum"), independence=c["tier"], boundRole="UNBOUND")


def value_ref(lake_id: str, v: dict) -> dict:
    """The frozen value series as v2 reads live[0]. Its lag, cadence, time zone and office are frozen too, so a later binding change cannot
    move this test."""
    how = v.get("reading") or {}
    if not how.get("cadenceMin") or how.get("lagMin") is None or not how.get("timeZone"):
        refuse(f"{lake_id}: the frozen value series has no cadence, lag or time zone")
    ref = BS.candidate({"provider": v["provider"], "station": v["station"], "series": v["series"], "datumOffsetFt": v["offsetFt"],
                        "cadenceMin": how["cadenceMin"], "lagMin": how["lagMin"]}, "value")
    if v["provider"] in ("cwms", "a2w"):
        ref["key"] = [v.get("cwmsOffice") or refuse(f"{lake_id}: the frozen value series has no CWMS office"), v["series"]]
    return ref


def entries(frozen: dict) -> list[dict]:
    """One v2 entry per (lake, truth): the verdict set's one truth each, then every report-only candidate (section 4), never in the verdict."""
    out = []
    for row in frozen["lakes"]:
        if row["status"] not in ("VERDICT", "REPORT_ONLY"):
            continue
        if (row["status"] == "VERDICT") != bool(row["truth"]):
            refuse(f"{row['lakeId']}: status {row['status']} and its truth disagree")
        value = value_ref(row["lakeId"], row["value"])
        for c, label in [(c, "verdict") for c in [row["truth"]] if c] + [(c, "reportOnly") for c in row["reportOnly"]]:
            out.append({"lakeId": row["lakeId"], "timeZone": row["value"]["reading"]["timeZone"], "primaryProvider": row["primaryProvider"], "primary": value,
                        "truth": truth_ref(c), "independentTruth": label == "verdict" and c["tier"] == "INDEPENDENT_AGENCY",
                        "valueDatum": row["value"].get("datum"), "set": label, "reasons": c.get("reasons") or [],
                        "tierAgainstOtherBoundSeries": c.get("tierAgainstOtherBoundSeries"), "discoveryGaps": row.get("discoveryGaps") or []})
    return out


def window(nights: list[dt.date], todo: list[dict]) -> dict:
    """Section 6's instants over every lake that is read."""
    if not todo:
        refuse("the frozen list names no lake to read")
    at = lambda day, e: dt.datetime.combine(day, dt.time(0, 0), ZoneInfo(e["timeZone"])).astimezone(dt.timezone.utc)  # noqa: E731
    first, last = min(at(nights[0], e) for e in todo), max(at(nights[-1], e) for e in todo)
    return {"firstM": first, "lastM": last, "fetchFrom": last + FETCH_FROM, "fetchUntil": last + FETCH_UNTIL}


def merged_at(run=subprocess.run) -> dt.datetime:
    """When the registration, as it is in this checkout, reached main: the newest first-parent commit of origin/main that touched it or its lock."""
    rel = [os.path.relpath(p, REPO) for p in (PREREG, LOCK)]
    git = lambda *a: run(["git", "-C", REPO, *a], capture_output=True, text=True)  # noqa: E731
    if git("fetch", "--quiet", "origin", "main").returncode:
        refuse("origin/main could not be fetched, so the merge time is unknown")
    for p in rel:
        if git("diff", "--quiet", "origin/main", "--", p).returncode:
            refuse(f"{p} is not what main holds")
    line = git("log", "-1", "--first-parent", "-m", "--format=%cI", "origin/main", "--", *rel).stdout.strip()
    return dt.datetime.fromisoformat(line) if line else refuse("the registration is not on main")


def prepare(merge_time=merged_at) -> dict:
    """Everything `fetch` and `evaluate` need, checked in the same way by both."""
    reg = read_registration()
    todo = entries(reg["frozen"])
    w = window(reg["nights"], todo)
    merged = merge_time()
    if merged > w["firstM"] - REGISTER_BEFORE:
        refuse(f"the registration is VOID: it merged {merged.isoformat()}, later than 72 h before the first night ({w['firstM'].isoformat()})")
    return dict(reg, entries=todo, window=w, mergedAt=merged)


# ------------------------------------------------------------------------------------------------ fetch
def request_key(url: str, accept: str) -> str:
    return hashlib.sha256(f"{accept}|{url}".encode()).hexdigest()


def fetch_rules(w: dict, requests: int) -> dict:
    """The census's registered fetch rules with this protocol's hosts, opening time, timeout and budget."""
    rules, _ = CBS.load_rules_file(FZ.CENSUS_RULES)
    rules = copy.deepcopy(rules)
    rules["hosts"] = {h: rules["hosts"][h] for h in HOSTS}
    rules["notBefore"], rules["notBeforeReason"] = w["fetchFrom"].isoformat(), "section 6: 24 h after the last night"
    rules["fetch"].update(userAgent="SectorLakeOperatorTruth/3.1 (read-only validation)", timeoutSeconds=TIMEOUT_S, maxRequests=requests)
    return rules


class Store:
    """Raw answers by request. `get` is the reader v2's functions are given: the network through the Fetcher while fetching (each request is
    sent once, whatever number of lakes need it), the stored answer while evaluating. Offline, every answer is read and checked against its
    manifest hash when the store is opened, and kept in memory: nothing that happens to the disk later can change the counted run."""

    def __init__(self, folder: str, fetcher=None, until: dt.datetime | None = None, now=None):
        self.folder, self.fetcher, self.until = folder, fetcher, until
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self.rows: dict[str, dict] = {}
        self.bodies: dict[str, bytes] = {}
        if fetcher is None:
            doc = FZ.read_json(os.path.join(folder, "MANIFEST.json"))
            self.rows = {r["key"]: r for r in doc["requests"]}
            for key in self.rows:
                self.bodies[key] = self._load(key)

    def path(self, key: str) -> str:
        return os.path.join(self.folder, "responses", key + ".gz")

    def get(self, url: str, accept: str = "application/json") -> tuple[int, bytes]:
        key = request_key(url, accept)
        if key not in self.rows:
            if self.fetcher is None:
                refuse(f"no stored answer for {url}")
            try:
                self._fetch(key, url, accept)
            except Exception as ex:                         # noqa: BLE001 - the Fetcher reports network faults itself, so this one is local
                refuse(f"the answer could not be stored: {type(ex).__name__}: {ex}")
        return self.rows[key]["status"], self.bodies[key]

    def _load(self, key: str) -> bytes:
        try:
            with gzip.open(self.path(key), "rb") as f:
                body = f.read()
        except Exception as ex:                             # noqa: BLE001 - missing, unreadable or damaged: never an answer
            refuse(f"the stored answer {key} is missing or cannot be read: {type(ex).__name__}: {ex}")
        if LGC.sha256_bytes(body) != self.rows[key]["sha256"]:
            refuse(f"the stored answer {key} does not hash as its manifest recorded")
        return body

    def _fetch(self, key: str, url: str, accept: str):
        status, body, why = 0, b"", None
        for attempt in range(3):                            # the Fetcher retries 429, 5xx and network errors; CWMS also answers 408
            if self.now() > self.until:
                refuse(f"the fetch window closed at {self.until.isoformat()} (section 6)")
            try:
                status, body = self.fetcher.get(url, accept=accept, cache=False)
            except LGC.Refused as ex:
                if not str(ex).startswith(("ROBOTS_DISALLOWED", "redirect")):
                    refuse(str(ex))                         # budget, opening time, host: the attempt cannot go on
                robots_settled(self.fetcher, url)
                status, body, why = 0, b"", str(ex)
            if status != 408:
                break
            self.fetcher.sleep(30 * (attempt + 1))
        if status != 200:
            body = b""                                      # v2's reader sees a failed request without a body
        os.makedirs(os.path.dirname(self.path(key)), exist_ok=True)
        with open(self.path(key), "xb") as f:
            f.write(gzip.compress(body, mtime=0))
        self.bodies[key] = body
        self.rows[key] = {"key": key, "url": url, "accept": accept, "status": status, "sha256": LGC.sha256_bytes(body), "refused": why,
                          "json": status == 200 and is_json(body),
                          "at": self.now().isoformat(timespec="seconds")}


def is_json(body: bytes) -> bool:
    try:
        json.loads(body)
    except ValueError:
        return False
    return True


def robots_settled(fetcher, url: str):
    """Only a robots.txt that was read, or refused with 401 or 403, is an answer. One that could not be reached says nothing: stop."""
    host = urllib.parse.urlsplit(url).hostname
    state = (fetcher.robots.get(host) or {}).get("state", "PARSED")
    if state.endswith("DISALLOW_ALL") and state not in ("HTTP_401_DISALLOW_ALL", "HTTP_403_DISALLOW_ALL"):
        refuse(f"{host}/robots.txt could not be read ({state}); try again later")


def hosts_settled(rows: list[dict]):
    """An outage is not evidence. If more than MAX_UNSETTLED of a host's requests ended in a timeout, 408, 429, 5xx, a redirect or a
    200 that is not JSON (a notice page), the attempt is aborted. It never looks at a level."""
    for host in HOSTS:
        mine = [r for r in rows if urllib.parse.urlsplit(r["url"]).hostname == host]
        bad = [r for r in mine if r["status"] in (-1, 408, 429) or r["status"] >= 500 or (r["refused"] or "").startswith("redirect")
               or r["status"] == 200 and not r["json"]]
        if len(bad) > MAX_UNSETTLED * len(mine):
            refuse(f"{host} did not answer {len(bad)} of {len(mine)} requests; try again later")


def request_budget(todo: list[dict]) -> int:
    """Room for paging and retries; a budget that runs out aborts the attempt instead of leaving lakes out."""
    return 100 + 20 * len({json.dumps(e[k]["key"] + [e["timeZone"]]) for e in todo for k in ("primary", "truth")})


def drive(todo: list[dict], nights: list[dt.date], get):
    """Run v2's readers over every series and drop the readings: online it stores each request and page they ask for, offline it proves that
    every one of them is stored."""
    v2 = load_v2(nights)
    for e in todo:
        tz = ZoneInfo(e["timeZone"])
        instants = [v2.night_instant(d, tz) for d in nights]
        for ref in (e["primary"], e["truth"]):
            with contextlib.suppress(Exception):            # v2 could not read the answer; `evaluate` meets and records the same error
                v2.readings(get, ref, instants[0] - v2.FETCH_BEFORE, instants[-1] + v2.FETCH_AFTER, tz)


def run_fetch(todo: list[dict], nights: list[dt.date], store: Store) -> dict:
    drive(todo, nights, store.get)
    return {"protocol": PROTOCOL, "requests": [store.rows[k] for k in sorted(store.rows)], "robots": store.fetcher.robots_report(),
            "requestsSent": store.fetcher.count}


# ------------------------------------------------------------------------------------------------ evaluation
def evaluate_all(todo: list[dict], nights: list[dt.date], get, frozen: dict) -> dict:
    """Sections 6 and 7 with v2's functions. Only the verdict set is summarised; report-only rows carry the reasons that keep them out."""
    v2 = load_v2(nights)
    rows = {"verdict": [], "reportOnly": []}
    for e in todo:
        r = v2.evaluate_lake(e, get)
        r.pop("fetchedAt")                                  # the replay's clock, not the fetch's; the manifest has the real times
        rows[e["set"]].append(dict(r, set=e["set"], reasons=e["reasons"], discoveryGaps=e["discoveryGaps"],
                                   tierAgainstOtherBoundSeries=e["tierAgainstOtherBoundSeries"]))
    for v in rows.values():
        v.sort(key=lambda x: (x["lakeId"], x["truthSeries"]))
    whole, independent = v2.summarize(rows["verdict"]), v2.summarize([x for x in rows["verdict"] if x["independent"]])
    return {"lakes": rows["verdict"], "reportOnly": rows["reportOnly"], "summary": whole, "independentSummary": independent,
            "verdict": v2.verdict(whole, independent),
            "notRun": [{k: x.get(k) for k in ("lakeId", "status", "reason", "rejectedByReason", "discoveryGaps")} for x in frozen["lakes"]
                       if x["status"] not in ("VERDICT", "REPORT_ONLY")],
            "goNoGoAtFreeze": frozen["goNoGo"], "openCases": frozen["openCases"]}


def small(result: dict) -> dict:
    """What the ledger keeps."""
    keys = ("lakes", "scored", "pass", "fail", "insufficient")
    return {"verdict": result["verdict"]["verdict"], "verdictSet": {k: result["summary"][k] for k in keys},
            "independentAgencySet": {k: result["independentSummary"][k] for k in keys}, "reportOnlyPairs": len(result["reportOnly"]),
            "notRunLakes": len(result["notRun"]), "proposedStatusChange": None}


COLUMNS = ["set", "lakeId", "stratum", "independent", "result", "n", "within", "shareWithin", "medAE", "meanE", "maxAE", "medianAgeMin", "maxAgeMin",
           "noBrainValue", "staleBrainValue", "noTruthMatch", "truthClass", "truthKind", "truthCadence", "valueDatum", "truthDatum", "valueSeries", "truthSeries",
           "insufficientReason", "reasons", "errors"]


def summary_text(result: dict, nights: list[dt.date]) -> str:
    v2, s, v = load_v2(nights), result["summary"], result["verdict"]
    lines = [f"Lake operator-truth validation v3b (registration {result['registrationSha256'][:12]}, {nights[0]} to {nights[-1]}): {v['verdict']}",
             f"At the freeze: {result['goNoGoAtFreeze']}. Verdict set {s['lakes']} lakes; scored {s['scored']}: {s['pass']} PASS, {s['fail']} FAIL; "
             f"{s['insufficient']} INSUFFICIENT."]
    lines += v2._crit_lines("All:", v["criteria"]) + v2._crit_lines("Independent agency:", v["independentCriteria"])
    for x in result["lakes"]:
        why = f" [{x['insufficientReason']}]" if x["result"] == "INSUFFICIENT" else ""
        lines.append(f"  {x['lakeId']}: {x['result']} n={x['n']} medAE={x['medAE']} within={x['within']}/{x['n']} ({x['truthClass']}, {x['truthSeries']}){why}")
    lines.append(f"Report-only pairs, never in the verdict: {len(result['reportOnly'])}. Lakes not run: {len(result['notRun'])}.")
    lines.append("No status change is proposed, whatever the verdict (section 10, answer 4).")
    return "\n".join(lines) + "\n"


def write_results(result: dict, nights: list[dt.date], folder: str) -> dict:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for x in result["lakes"] + result["reportOnly"]:
        w.writerow(dict(x, reasons=" | ".join(x["reasons"]), errors=" | ".join(x["errors"])))
    out = {}
    for name, ext, text in (("result", "json", FZ.dumps(result)), ("lakes", "csv", buf.getvalue()), ("summary", "txt", summary_text(result, nights))):
        path = os.path.join(folder, f"operator_truth_v3b_{name}.{ext}")
        FZ.write_once(path, text)
        out[name] = Path(path)
    return out


# ------------------------------------------------------------------------------------------------ ledger steps
def open_ledger(digest: str):
    return PRL.Ledger.for_brain("lake-brain", PROTOCOL, digest, repo=REPO, result_steps=RESULT_STEPS)


def folder_of(ledger) -> str:
    return os.path.join(str(ledger.root), "validation", "operator-truth-v3b")


class Interrupted(BaseException):
    pass


def _raise_interrupted(signum, _frame):
    raise Interrupted(f"signal {signum}")


@contextlib.contextmanager
def signals_held():
    """A signal waits while a ledger entry is written, so no attempt is left half recorded."""
    old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP, signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def wait_listed(confirm, sleep=time.sleep, limit: float | None = LIST_LIMIT_S):
    """Ask again while #51 does not list the comment yet or cannot be read. The comment itself is never posted twice."""
    waited = 0
    while True:
        try:
            return confirm()
        except (PRL.RepeatDetected, PRL.ChainBroken):
            raise
        except PRL.LedgerRefusal as e:
            if limit is not None and waited >= limit:
                raise
            if waited % 600 == 0:
                print(f"waiting for #51: {e}", flush=True)
        sleep(LIST_WAIT_S)
        waited += LIST_WAIT_S


def retry(call, sleep=time.sleep, tries: int = 60):
    """A ledger call that failed on reading #51 may be made again by the same process; a repeat may not."""
    for n in range(tries):
        try:
            return call()
        except (PRL.RepeatDetected, PRL.ChainBroken):
            raise
        except PRL.LedgerRefusal:
            if n == tries - 1:
                raise
        sleep(30)


def announce(folder: str, kind: str, run: int, text: str):
    path = os.path.join(folder, "to-post", f"{EVALUATE}-run{run}-{kind}.md")
    if not os.path.exists(path):
        FZ.write_once(path, text)
    print(f"POST ONCE on {PRL.ANCHOR_REPO}#{PRL.ANCHOR_ISSUE}, never edit or repost: {path}", flush=True)


def fetch_step(ledger, reg: dict, fetcher=None, now=None) -> int:
    clock = now or (lambda: dt.datetime.now(dt.timezone.utc))
    w = reg["window"]
    if not w["fetchFrom"] <= clock() <= w["fetchUntil"]:
        refuse(f"values are fetched once, between {w['fetchFrom'].isoformat()} and {w['fetchUntil'].isoformat()} (section 6)")
    begun = sum(1 for e in ledger.entries() if e["step"] == FETCH and e["status"] == PRL.STARTED)
    if begun >= FETCH_ATTEMPTS:
        refuse(f"{begun} fetch attempts were already begun")
    fetcher = fetcher or LGC.Fetcher(fetch_rules(w, request_budget(reg["entries"])), now=clock)
    for host in HOSTS:                                        # before an attempt is spent; this asks for robots.txt only
        fetcher.robots_ok(f"https://{host}/")
        robots_settled(fetcher, f"https://{host}/")
    run, done = None, False
    try:
        with signals_held():
            run = ledger.begin(FETCH, KEY, inputs={"registration": Path(PREREG), "frozen": Path(FROZEN)})
        folder = os.path.join(folder_of(ledger), "raw", f"attempt-{run}")
        manifest = run_fetch(reg["entries"], reg["nights"], Store(folder, fetcher, w["fetchUntil"], clock))
        path = os.path.join(folder, "MANIFEST.json")
        hosts_settled(manifest["requests"])
        FZ.write_once(path, FZ.dumps(manifest))
        drive(reg["entries"], reg["nights"], Store(folder).get)
        with signals_held():
            ledger.complete(FETCH, KEY, outputs={"manifest": Path(path)})
            done = True
    except BaseException as e:                                # noqa: BLE001 - a refusal, Ctrl-C or a signal too
        if run is not None and not done:
            with signals_held():
                ledger.abort_before_result(FETCH, KEY, f"{type(e).__name__}: {e}"[:300])
        if done or run is None or not isinstance(e, (Exception, Refusal)):
            raise
        print(f"fetch attempt {run} aborted: {type(e).__name__}: {e}")
        return 3
    bad = sum(1 for r in manifest["requests"] if r["status"] != 200)
    print(f"fetch attempt {run} done: {len(manifest['requests'])} answers stored, {bad} of them not HTTP 200; {path}")
    return 0


def fetched(ledger) -> tuple[Store, str]:
    """The one completed fetch; its manifest and every stored answer must hash as recorded (checked before the run is begun)."""
    done = [e for e in ledger.entries() if e["step"] == FETCH and e["status"] == PRL.COMPLETED]
    if len(done) != 1:
        refuse(f"{len(done)} completed fetches in the ledger; exactly one is needed")
    folder = os.path.join(folder_of(ledger), "raw", f"attempt-{done[0]['run']}")
    path = os.path.join(folder, "MANIFEST.json")
    if not os.path.exists(path) or LGC.sha256_file(path) != done[0]["outputs"]["manifest"]:
        refuse(f"{path} is missing or does not hash as the ledger recorded")
    return Store(folder), path


def evaluate_step(ledger, reg: dict, sleep=time.sleep) -> int:
    """begin, post and confirm the start, compute, write once, complete, post and confirm the result. Aborted only before the start text is
    handed out: from then on it may be public, and a second start would make the run a repeat."""
    store, manifest = fetched(ledger)
    drive(reg["entries"], reg["nights"], store.get)           # a missing answer refuses here, before the run is begun
    folder = folder_of(ledger)
    inputs = {"registration": Path(PREREG), "frozen": Path(FROZEN), "runner": Path(os.path.abspath(__file__)), "manifest": Path(manifest)}
    run, handed_out = None, False
    try:
        with signals_held():
            ledger.bind_inputs(EVALUATE, KEY, inputs)
            run = ledger.begin(EVALUATE, KEY, inputs=inputs)
        text = ledger.start_text(EVALUATE, KEY)
        with signals_held():
            announce(folder, "start", run, text)
            handed_out = True
        wait_listed(lambda: ledger.confirm_started(EVALUATE, KEY), sleep, limit=None)
        with signals_held():
            result = evaluate_all(reg["entries"], reg["nights"], store.get, reg["frozen"])
            result.update(protocol=PROTOCOL, registrationSha256=reg["sha256"], pins=reg["pins"], run=run, python=platform.python_version(),
                          manifestSha256=LGC.sha256_file(manifest), nights=[d.isoformat() for d in reg["nights"]], registrationMergedAt=reg["mergedAt"].isoformat(),
                          evaluatedAt=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), proposedStatusChange=None)
            outputs = write_results(result, reg["nights"], os.path.join(folder, "result", f"attempt-{run}"))
            retry(lambda: ledger.record_outputs(EVALUATE, KEY, outputs), sleep)
            retry(lambda: ledger.complete(EVALUATE, KEY, outputs=outputs, result=small(result)), sleep)
    except BaseException as e:                                # noqa: BLE001
        if run is not None and not handed_out:
            with signals_held():
                ledger.abort_before_result(EVALUATE, KEY, f"{type(e).__name__}: {e}"[:300])
        raise
    print(summary_text(result, reg["nights"]), end="")
    return confirm_step(ledger, sleep)


def confirm_step(ledger, sleep=time.sleep) -> int:
    """Write the result comment if it was not written yet, then confirm it. Safe to call again."""
    text = ledger.result_text(EVALUATE, KEY)                  # refuses when there is no result
    run = next(e["run"] for e in ledger.entries() if e["step"] == EVALUATE and e["status"] == PRL.COMPLETED)
    announce(folder_of(ledger), "result", run, text)
    if any(e["step"] == EVALUATE and e["status"] == PRL.RESULT_CONFIRMED for e in ledger.entries()):
        print("already confirmed")
        return 0
    try:
        wait_listed(lambda: ledger.confirm_result(EVALUATE, KEY), sleep)
    except PRL.LedgerRefusal as e:
        print(f"the result stands, but its comment is not confirmed yet ({e}); run confirm-result once it is posted")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["verify", "anchor-text", "fetch", "evaluate", "confirm-result"])
    cmd = ap.parse_args(argv).cmd
    try:
        reg = prepare()
        w = reg["window"]
        if cmd == "verify":
            print(f"registered {reg['sha256']}: nights {reg['nights'][0]} to {reg['nights'][-1]}; merged {reg['mergedAt'].isoformat()}; fetch between "
                  f"{w['fetchFrom'].isoformat()} and {w['fetchUntil'].isoformat()}; {len(reg['entries'])} lake and gauge pairs; at the freeze {reg['frozen']['goNoGo']}")
            return 0
        ledger = open_ledger(reg["sha256"])
        for s in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, _raise_interrupted)
        if cmd == "anchor-text":
            print(ledger.post_anchor_text())
        elif cmd == "fetch":
            return fetch_step(ledger, reg)
        elif cmd == "evaluate":
            return evaluate_step(ledger, reg)
        else:
            return confirm_step(ledger)
        return 0
    except (Refusal, PRL.LedgerRefusal) as e:
        print(e if isinstance(e, Refusal) else f"REFUSED: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
