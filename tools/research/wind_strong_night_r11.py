#!/usr/bin/env python3
"""Wind strong-wind nights from HRRR: read-only scorer for protocol WSW-2026-12-12-R11 (the third attempt at the same HRRR hypothesis).

The protocol (docs/brains/wind-strong-wind/WSW-2026-12-12-R11.protocol.json) is pinned by sha256 below; the runner refuses any
other file. R11 is a NEW protocol, not a recovery of R9 or R10. Both stalled before their fit on the same all-or-nothing completeness
rule (R8.completeness_gap: any station above 15% rows without an observation aborts the fit):
  R9  (#51 7651475040): CAL9 rows without an observation at 8A1 7040/7040, 15M 3380, 9A4 1135 (others 15..185);
  R10 (#51): CAL rows without an observation at SEM 1450/7040 = 20.6% (others 15..185); 0 missing HRRR pairs or features.
R11 is R9's method unchanged (features, damped Newton solver, ridge penalty, threshold rule, decision precedence, block bootstrap with
a new seed 20261215, leads, night hours, windows, budget, guards, retry rule, smoke floor and confirmation guards) plus three changes:
  1. a mechanical per-station DATA-QUALITY DROP RULE, applied identically to CAL and PW: a station is dropped when more than 15% of its
     planned rows have no observation (presence only, computed by code). The window is usable only if at least 5 stations remain;
     otherwise it is INCOMPLETE (counted, with the record). Missing HRRR/NBM pairs, missing observation days and more than 5% of the
     remaining rows without an observation stay hard gaps (R8's rule on the remaining stations);
  2. CAL = the union of R9's cal9 store (frozen 8) and R10's CAL store (R10's CAL stations), reused READ ONLY and bound by their
     sha256-tree-v1 hashes, frozen in the protocol and verified before anything is read. R11 has NO CAL fetch;
  3. PW = R10's PW5 stations (R10's counted pw/pw5-stations.json, sha256 pinned; chosen from metadata only, never fetched). The PW
     fetch, rows and score steps are R11's own, with the drop rule applied in rows:pw, before scoring.
One method is decided, once, on the PW window (night valid hours 01..08 UTC on the valid dates 2025-10-07..2026-02-28):
  B0   deterministic NBM v4.3 10 m speed >= 15 mph (reference; R8's B0, through R9)
  H-S  R9's ridge logistic classifier on HRRR x1 = S10, x2 = ln((S80+0.5)/(S10+0.5)), x3 = TMP 2 m - TMP surface (primary)
  H-W  the same classifier on x1 only (descriptive)
SUPPORTED iff the Bonferroni (1 method x 5 leads) block-bootstrap lower bound of CSI(H-S) - CSI(B0) > 0 at every lead.
Every output is labelled INTERNAL_EXPERIMENTAL / NOT_FOR_CUSTOMERS. No H2 step; no init or valid time on or after 2026-10-07.

R9's runner (and through it R8's and R6's) and R10's runner are reused by import and never modified.

    verify                              protocol sha256 == the pinned registration (and lakes.json, points.json)
    anchor                              write the 'Run anchor:' text to post on #51 (before any step)
    plan    --window pw                 (init, lead) pairs and the byte estimate; no network (CAL: nothing is fetched)
    cal-check --out O                   no ledger: bound hashes, the CAL union, the overlap check and the drop rule (presence counts only)
    fit     --out O                     key fit:cal (result step): verify the bound CAL inputs, union, drop rule, H-S and H-W
    fetch   --window pw --month M|smoke key fetch:pw:<M>; resumable inside a key; needs --fit-sha
    rows    --window pw --fit-sha S     key rows:pw (result step): rows, then the drop rule (before scoring)
    score   --window pw --fit-sha S     key score:pw (result step)
    confirm-result --step S --window W  retry confirming a posted 'Run result:' comment
    audit                               the ledger summary, checked against #51

Fitting and scoring are standard library; fit/cal-check/fetch/rows import the Wind runtime (numpy, eccodes) lazily.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_night_r9 as R9  # noqa: E402  (R9 runner, reused by import; never modified)
import wind_strong_night_r10 as R10  # noqa: E402  (R10 runner: constants and the CAL configuration rule; never modified)

R8, WSW = R9.R8, R9.WSW                             # R8's and R6's runners, as R9 imports them (never modified)
Refused, BudgetExceeded = WSW.Refused, WSW.BudgetExceeded
sha256_bytes, sha256_file = WSW.sha256_bytes, WSW.sha256_file
_patched = R9._patched

REPO = WSW.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-12-R11.protocol.json")
REGISTERED_SHA256 = "a73d49f3d5e07ea5c457e2367feb9bde504f4eb5504f1169fa2851d21e21c544"
PROTOCOL_ID = "WSW-2026-12-12-R11"
RESULT_STEPS = frozenset({"fit", "rows", "score"})  # no select step: both station sets are reused
WINDOWS = ("cal", "pw")                             # no H2 step in R11
R9_WINDOW = {"cal": "cal9", "pw": "pw"}             # R9's name of the same pairs (CAL = R9's CAL9 dates and pairs)
FETCH_MONTHS = {"pw": R9.FETCH_MONTHS["pw"]}        # no CAL fetch in R11
UTC = dt.timezone.utc
CAL_VALID_DATES = R9.CAL9_VALID_DATES               # 2024-10-07..2025-03-31
PW_VALID_DATES = R9.PW_VALID_DATES                  # 2025-10-07..2026-02-28
H2_START = R9.H2_START
LEADS, NIGHT_HOURS = R9.LEADS, R9.NIGHT_HOURS
LABELS = R9.LABELS
WINDOW_LABEL = ("HRRR (fit 2024-25 cool season, R9+R10 CAL stores after the data-quality drop) vs NBM v4.3, 2025-26 cool-season "
                "nights at R10's PW5 stations after the data-quality drop (season and site-transfer caveats)")
T15 = R9.T15
METHODS, FEATURES = R9.METHODS, R9.FEATURES
BOOT_N, BOOT_SEED = R9.BOOT_N, 20261215             # R10 used 20261214, R9 20261213, R8 20261212
LOWER_PCT = R9.LOWER_PCT
BUSY_FROM_MINUTE = R9.BUSY_FROM_MINUTE              # 36
BUDGET_BYTES, PROJECTED_STOP_BYTES = R9.BUDGET_BYTES, R9.PROJECTED_STOP_BYTES
SMOKE_MIN_STORED = R9.SMOKE_MIN_STORED              # 30
FETCH_RETRIES = R9.FETCH_RETRIES                    # 2
FIT_FILE = "wsw-r11-fit.json"
SMOKE_FILE = R9.SMOKE_FILE                          # pw/smoke.json (R9's guard_smoke reads it)
DATA_QUALITY_FILE = "data-quality.json"             # <out>/cal/ and <out>/pw/
RESULT_FILE = "wsw-r11-result.json"
OUT_NAME = "wsw-2026-12-12-r11"
FOREIGN_RUN_FOLDERS = frozenset(R10.FOREIGN_RUN_FOLDERS | {R10.OUT_NAME})
WAIT_SECONDS, WAIT_LIMIT_SECONDS = R9.WAIT_SECONDS, R9.WAIT_LIMIT_SECONDS

# The data-quality drop rule (both windows)
DROP_MAX_OBS_MISSING_PCT = 15                       # dropped iff 100 x missing > 15 x planned (more than 15%; exactly 15% stays)
MIN_STATIONS_AFTER_DROP = 5

# CAL: two stores reused READ ONLY, bound by sha256-tree-v1 (computed 2026-12-12 before registration; see the protocol)
R9_CAL_STORE_REL = "wsw-2026-12-12-r9/cal9/store"
R10_CAL_STORE_REL = "wsw-2026-12-12-r10/cal9/store"
R9_CAL_STORE_TREE_SHA256 = "7b1a813e4ce965dffb93b0059373346cda1033168ecdaf28344fcf11f2908e4d"
R10_CAL_STORE_TREE_SHA256 = "f2002d7c9439c9b4faec05ef3f1eb552cca1e08c768f20ce2142d31de81cd8c1"
R10_CAL_STATIONS_REL = "wsw-2026-12-12-r10/cal/cal-stations.json"
R10_CAL_STATIONS_SHA256 = "05f55fa3b5361c9fa4fa50054e05b4faf98e84043deae235de64c8c027436224"
R10_CAL_IDS = ("4A6", "DCU", "HSV", "MSL", "SNH", "IIY", "SEM", "SXS")
FROZEN_IDS = WSW.STATION_IDS                        # 15M, 4A6, 8A1, 9A4, DCU, HSV, MSL, SNH (lakes.json; R9's CAL9 stations)
READ_ONLY_FOLDERS = ("wsw-2026-12-12-r9", "wsw-2026-12-12-r10")
H2_PATH_MARKERS = ("h2-", "FROZEN_", "history-live-mirror")   # path components that begin the sealed H2 holdout folders; never read

# PW: R10's PW5 stations (chosen by R10's counted select:pw from metadata only; never fetched by R10)
R10_PW5_STATIONS_REL = "wsw-2026-12-12-r10/pw/pw5-stations.json"
R10_PW5_STATIONS_SHA256 = "86390de90e74afd97b26f63342299c6f42b463932e42d3aa1cb63146e85b34bd"
R10_PW5_IDS = ("TOI", "BHM", "VKS", "PIM", "CKV", "STF", "AJR", "PHT")


def _utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


# ----------------------------------------------------------------------------------------------------------------- protocol
def load_protocol(path: str = PROTOCOL) -> tuple[dict, str]:
    """The registered protocol only: its bytes must hash to the pinned sha256 (and agree with the sidecar)."""
    raw = open(path, "rb").read()
    got = sha256_bytes(raw)
    if got != REGISTERED_SHA256:
        raise Refused(f"REFUSED: protocol sha256 {got} is not the registered {REGISTERED_SHA256}")
    side = path + ".sha256"
    if os.path.exists(side) and open(side).read().split()[0].strip() != got:
        raise Refused("REFUSED: protocol sidecar disagrees with the registered sha256")
    return json.loads(raw), got


# ------------------------------------------------------------------------------------------------------------------ windows
def _r9w(window: str) -> str:
    if window not in WINDOWS:
        raise Refused(f"REFUSED: window {window!r} is not part of R11 (cal, pw only; R11 has no H2 step)")
    return R9_WINDOW[window]


def night_pairs(window: str):
    """R9's pairs: cal = R9's CAL9 pairs (valid 2024-10-07..2025-03-31), pw = R9's (and R8's) pw pairs. Never a pair on or after H2."""
    return R9.night_pairs(_r9w(window))


def month_pairs(window: str, month: str | None):
    if window != "pw":
        raise Refused("REFUSED: R11 fetches nothing for CAL (the R9 and R10 CAL stores are reused read only)")
    return R9.month_pairs("pw", month)


def store_root(out: str, window: str) -> str:
    """Where R9's do_fetch (reused unchanged) keeps the PW store: <out>/pw/store. CAL has no store in --out."""
    if window != "pw":
        raise Refused("REFUSED: R11 keeps no CAL store in --out; CAL is the bound R9 and R10 stores, read only")
    return os.path.join(out, "pw", "store")


def ledger_keys() -> dict:
    return {"fit": ["fit:cal"], "fetch": [f"fetch:pw:{m}" for m in FETCH_MONTHS["pw"]], "rows": ["rows:pw"], "score": ["score:pw"]}


def key_for(step: str, window: str, month: str | None = None) -> str:
    key = f"{step}:{window}" + (f":{month}" if step == "fetch" else "")
    if key not in ledger_keys().get(step, []):
        raise Refused(f"REFUSED: {step} key {key} is not one of the protocol's fixed keys")
    return key


# ------------------------------------------------------------------------------------------------------ the drop rule (both)
def station_over_limit(missing: int, planned: int) -> bool:
    """More than 15% of the station's planned rows without an observation (integer arithmetic: exactly 15% is NOT over)."""
    if planned <= 0:
        raise Refused("REFUSED: a station with no planned rows")
    return 100 * missing > DROP_MAX_OBS_MISSING_PCT * planned


def drop_rule(acc: dict) -> dict:
    """dataQualityDrop: presence counts only (acc['obsMissingByStation'], acc['plannedRowsPerStation']). Never reads a value."""
    per = acc.get("plannedRowsPerStation") or 0
    by = dict(sorted((acc.get("obsMissingByStation") or {}).items()))
    dropped = [s for s, n in by.items() if station_over_limit(n, per)]
    kept = [s for s in by if s not in dropped]
    rec = {"rule": f"a station is dropped iff more than {DROP_MAX_OBS_MISSING_PCT}% of its planned rows have no observation "
                   f"(100 x missing > {DROP_MAX_OBS_MISSING_PCT} x planned); at least {MIN_STATIONS_AFTER_DROP} stations must remain",
           "plannedRowsPerStation": per, "obsMissingByStation": by,
           "obsMissingShareByStation": {s: round(n / per, 4) if per else None for s, n in by.items()},
           "dropped": dropped, "kept": kept, "keptCount": len(kept), "minimumStations": MIN_STATIONS_AFTER_DROP}
    if len(kept) < MIN_STATIONS_AFTER_DROP:
        rec.update({"status": "INCOMPLETE", "why": f"{len(kept)} stations remain after the data-quality drop (< {MIN_STATIONS_AFTER_DROP})"})
    else:
        rec["status"] = "OK"
    return rec


_PAIR_FIELDS = ("plannedPairs", "plannedObsDays", "missingObsDays", "missingPairs", "missingPairKeys", "hrrrMissingPairs",
                "hrrrMissingPairKeys", "nbmMissingPairKeys")


def accounting_for(rows: list[dict], stations, base: dict) -> dict:
    """The accounting of `rows` at `stations`: the pair- and day-level fields from `base` (unchanged by a station drop), the row-level
    fields recomputed exactly as R9.build_rows counts them. Counts only."""
    stations = sorted(stations)
    keep = set(stations)
    use = [r for r in rows if r["station"] in keep]
    acc = {k: base[k] for k in _PAIR_FIELDS if k in base}
    acc.update({"plannedRows": base["plannedPairs"] * len(stations), "plannedRowsPerStation": base["plannedPairs"],
                "rowsBuilt": sum(1 for r in use if not r.get("hrrrPairMissing")), "rowsNotBuilt": sum(1 for r in use if r.get("hrrrPairMissing")),
                "obsMissing": sum(1 for r in use if r.get("obsSpeed") is None),
                "obsMissingByStation": {s: sum(1 for r in use if r["station"] == s and r.get("obsSpeed") is None) for s in stations}})
    for k in ("s10", "s80", "t2m", "tsfc"):
        acc[f"{k}Missing"] = sum(1 for r in use if not R9._finite(r.get(k)))
    acc["featuresMissing"] = sum(1 for r in use if R9.features(r) is None)
    if "nbm" in base:
        acc["nbm"] = {"missingPairs": base["nbm"]["missingPairs"], "rowsBuilt": sum(1 for r in use if not r.get("nbmPairMissing")),
                      "rowsNotBuilt": sum(1 for r in use if r.get("nbmPairMissing")),
                      "s10Missing": sum(1 for r in use if not r.get("nbmPairMissing") and not R9._finite(r.get("b0S10"))),
                      "beforeDrop": dict(base["nbm"])}
    if len(use) != acc["plannedRows"]:
        raise Refused(f"REFUSED: {len(use)} rows at {len(stations)} stations, but {acc['plannedRows']} were planned")
    return acc


def apply_drop(rows: list[dict], acc: dict) -> tuple[list[dict], dict, dict]:
    """The drop rule, then the rows and accounting of the stations that remain. With fewer than 5 remaining no row is kept."""
    rec = drop_rule(acc)
    kept = rec["kept"] if rec["status"] == "OK" else []
    if not kept:
        return [], dict(acc, plannedRows=0, droppedAll=True), rec
    return [r for r in rows if r["station"] in set(kept)], accounting_for(rows, kept, acc), rec


# --------------------------------------------------------------------------------------------------------- CAL: bound inputs
def _guard_not_h2(path: str) -> str:
    if any(part.startswith(H2_PATH_MARKERS) for part in Path(os.path.realpath(path)).parts):
        raise Refused(f"REFUSED: {path} is inside the sealed H2 holdout; R11 never reads it")
    return path


def refuse_symlinks(path: str, name: str) -> None:
    """No symlink at or anywhere under a path that is read (os.walk does not hash a symlinked folder, but a store read follows it)."""
    if os.path.islink(path):
        raise Refused(f"REFUSED: {name} ({path}) is a symlink; R11 reads no symlinked input")
    if os.path.isdir(path):
        for dirpath, dirnames, filenames in os.walk(path):
            for n in dirnames + filenames:
                if os.path.islink(os.path.join(dirpath, n)):
                    raise Refused(f"REFUSED: {os.path.join(dirpath, n)} under {name} is a symlink; R11 reads no symlinked input")


def read_pinned(path: str, sha: str, name: str) -> bytes:
    """The file's bytes, read ONCE, hashed and returned (the caller parses these same bytes)."""
    refuse_symlinks(path, name)
    if not os.path.isfile(path):
        raise Refused(f"REFUSED: {name} is missing ({path})")
    with open(path, "rb") as fh:
        raw = fh.read()
    got = sha256_bytes(raw)
    if got != sha:
        raise Refused(f"REFUSED: {name} hashes to {got}, not the frozen {sha}; nothing is read")
    return raw


def _json_body(obj) -> bytes:
    return json.dumps(obj, indent=1, sort_keys=True).encode()          # WSW._write_once's serialization


def write_or_same(path: str, body: bytes) -> str:
    """Write once; an existing file is accepted only if it is byte-identical (a retry of the same deterministic output)."""
    if os.path.exists(path):
        with open(path, "rb") as fh:
            if fh.read() == body:
                return sha256_bytes(body)
        raise Refused(f"REFUSED: {os.path.basename(path)} already exists with different content; it is never overwritten")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "xb") as fh:
        fh.write(body)
    return sha256_bytes(body)


def cal_paths(root: str) -> dict:
    """The bound CAL inputs under the research root (fixed relative paths), each inside R9's or R10's run folder."""
    p = {"r9Store": os.path.join(root, R9_CAL_STORE_REL), "r10Store": os.path.join(root, R10_CAL_STORE_REL),
         "r10CalStations": os.path.join(root, R10_CAL_STATIONS_REL)}
    for name, path in p.items():
        real = os.path.realpath(path)
        if os.path.commonpath([os.path.realpath(root), real]) != os.path.realpath(root) or \
                not set(Path(real).parts) & set(READ_ONLY_FOLDERS):
            raise Refused(f"REFUSED: the bound CAL input {name} ({path}) is not inside R9's or R10's run folder")
        _guard_not_h2(path)
    return p


def verify_cal_binding(root: str) -> dict:
    """runBinding.calStores: every bound CAL input must hash to the protocol's frozen value BEFORE anything in it is read."""
    p = cal_paths(root)
    WSW.check_lakes()                                # the frozen 8 (R9's CAL9 stations) and their coordinates
    want = {"r9Store": R9_CAL_STORE_TREE_SHA256, "r10Store": R10_CAL_STORE_TREE_SHA256, "r10CalStations": R10_CAL_STATIONS_SHA256}
    got = {}
    for name, path in p.items():
        refuse_symlinks(path, f"the bound CAL input {name}")
        if name.endswith("Store"):
            if not os.path.isdir(path):
                raise Refused(f"REFUSED: the bound CAL store {name} is missing ({path})")
            got[name] = PRL.sha256_tree(path)
        else:
            if not os.path.isfile(path):
                raise Refused(f"REFUSED: the bound CAL input {name} is missing ({path})")
            got[name] = sha256_file(path)
        if got[name] != want[name]:
            raise Refused(f"REFUSED: the bound CAL input {name} hashes to {got[name]}, not the frozen {want[name]}; nothing is read")
    got["lakes.json"] = WSW.LAKES_JSON_SHA256
    return got


def cal_configs(root: str) -> dict:
    """The CAL sources (protocol calUnion.sourceRule): R10's CAL stations from R10's store (R10's cal_config, R10's coordinates);
    the frozen-8 stations NOT in R10's file from R9's store (lakes.json coordinates); the frozen-8 stations in both are read from
    both stores only for the overlap check."""
    doc = json.loads(read_pinned(cal_paths(root)["r10CalStations"], R10_CAL_STATIONS_SHA256, "the R10 CAL station document"))
    if doc.get("protocolSha256") != R10.REGISTERED_SHA256 or doc.get("schema") != R10.CAL_STATIONS_SCHEMA or doc.get("status") != "SELECTED":
        raise Refused("REFUSED: the R10 CAL station document is not R10's counted SELECTED document")
    r10 = R10.cal_config(doc)
    if tuple(s["id"] for s in doc["stations"]) != R10_CAL_IDS:
        raise Refused(f"REFUSED: the R10 CAL stations are not the pinned {R10_CAL_IDS}")
    lakes = json.load(open(WSW.LAKES_JSON))["stations"]
    r9 = {"version": f"{PROTOCOL_ID} R9 CAL9 stations (lakes.json)", "lakes": {}, "stations": {s: dict(lakes[s]) for s in FROZEN_IDS}}
    overlap = sorted(set(FROZEN_IDS) & set(r10["stations"]))
    for s in overlap:
        if (lakes[s]["lat"], lakes[s]["lon"]) != (r10["stations"][s]["lat"], r10["stations"][s]["lon"]):
            raise Refused(f"REFUSED: overlap station {s} has different coordinates in lakes.json and R10's CAL file")
    return {"r10": r10, "r9": r9, "r9Only": sorted(set(FROZEN_IDS) - set(r10["stations"])), "overlap": overlap}


def build_rows(window: str, root: str, cfg: dict):
    """R9's build_rows (reused unchanged) on one store."""
    _guard_not_h2(root)
    return R9.build_rows(_r9w(window), root, cfg)


_COMPARE = ("obsSpeed", "s10", "s80", "t2m", "tsfc")


def overlap_check(rows9: list[dict], rows10: list[dict], stations) -> dict:
    """For each overlap station: the number of rows where R9's store and R10's store disagree on observation presence, on the
    observation, or on any HRRR feature, and the number of rows present in one store only. Counts only; no value is reported."""
    idx = {(r["station"], r["init"], r["lead"]): r for r in rows10 if r["station"] in stations}
    out = {}
    for s in stations:
        a = {(r["station"], r["init"], r["lead"]): r for r in rows9 if r["station"] == s}
        b = {k: v for k, v in idx.items() if k[0] == s}
        both = a.keys() & b.keys()
        out[s] = {"rows": len(both), "onlyInOneStore": len(a.keys() ^ b.keys()),
                  "obsPresence": sum(1 for k in both if (a[k].get("obsSpeed") is None) != (b[k].get("obsSpeed") is None)),
                  "obsValue": sum(1 for k in both if a[k].get("obsSpeed") is not None and b[k].get("obsSpeed") is not None
                                  and a[k]["obsSpeed"] != b[k]["obsSpeed"]),
                  "features": sum(1 for k in both if any(a[k].get(f) != b[k].get(f) for f in _COMPARE[1:])),
                  "pairPresence": sum(1 for k in both if bool(a[k].get("hrrrPairMissing")) != bool(b[k].get("hrrrPairMissing")))}
    out = {"byStation": out, "disagreeingRows": sum(v["obsPresence"] + v["obsValue"] + v["features"] + v["pairPresence"] + v["onlyInOneStore"]
                                                   for v in out.values())}
    out["agree"] = out["disagreeingRows"] == 0
    return out


def union_accounting(acc9: dict, acc10: dict) -> dict:
    """Pair- and day-level fields of the union: a pair or day missing in EITHER store counts as missing (conservative)."""
    if acc9["plannedPairs"] != acc10["plannedPairs"] or acc9["plannedObsDays"] != acc10["plannedObsDays"]:
        raise Refused("REFUSED: the R9 and R10 CAL stores were built on different planned pairs or days")
    hk = sorted(set(acc9["hrrrMissingPairKeys"]) | set(acc10["hrrrMissingPairKeys"]))
    mk = sorted(set(acc9["missingPairKeys"]) | set(acc10["missingPairKeys"]))
    return {"plannedPairs": acc9["plannedPairs"], "plannedObsDays": acc9["plannedObsDays"],
            "missingObsDays": sorted(set(acc9["missingObsDays"]) | set(acc10["missingObsDays"])),
            "missingPairs": len(mk), "missingPairKeys": mk, "hrrrMissingPairs": len(hk), "hrrrMissingPairKeys": hk}


def cal_union(root: str) -> dict:
    """calUnion: rows from both bound stores (read only), the overlap check, the union accounting and the drop rule. Returns the
    kept rows and every count; the caller decides (fit). Must be called after verify_cal_binding."""
    c = cal_configs(root)
    p = cal_paths(root)
    rows9, acc9 = build_rows("cal", p["r9Store"], c["r9"])
    rows10, acc10 = build_rows("cal", p["r10Store"], c["r10"])
    ov = overlap_check(rows9, rows10, c["overlap"])
    rows = sorted([r for r in rows9 if r["station"] in c["r9Only"]] + rows10, key=lambda r: (r["init"], r["lead"], r["station"]))
    stations = sorted(set(c["r9Only"]) | set(c["r10"]["stations"]))
    acc = accounting_for(rows, stations, union_accounting(acc9, acc10))
    kept_rows, kept_acc, rec = apply_drop(rows, acc)
    rec["sources"] = {s: ("R10 CAL store" if s in c["r10"]["stations"] else "R9 CAL9 store") for s in stations}
    gap = R8.completeness_gap(kept_acc) if rec["status"] == "OK" else None
    if rec["status"] == "OK" and not ov["agree"]:
        status, why = "INCOMPLETE", f"the R9 and R10 CAL stores disagree on {ov['disagreeingRows']} overlap rows (protocol calUnion.overlapCheck)"
    elif rec["status"] != "OK":
        status, why = "INCOMPLETE", rec["why"]
    elif gap:
        status, why = "INCOMPLETE", f"CAL gap after the data-quality drop: {gap}"
    else:
        status, why = "OK", None
    summ = {k: v for k, v in acc.items() if not k.endswith("Keys")}
    return {"status": status, "why": why, "rows": kept_rows if status == "OK" else [], "acc": kept_acc, "unionAccounting": summ,
            "dataQuality": rec, "overlap": ov, "stations": stations, "r9Only": c["r9Only"], "overlapStations": c["overlap"],
            "storeAccounting": {"r9": {k: v for k, v in acc9.items() if not k.endswith("Keys")},
                                "r10": {k: v for k, v in acc10.items() if not k.endswith("Keys")}}}


def cal_report(u: dict) -> dict:
    """What cal-check prints and fit records: counts only (presence, pairs, days, overlap agreement), never a value or an event count."""
    acc = {k: v for k, v in u["acc"].items() if not k.endswith("Keys")}
    return {"status": u["status"], "why": u["why"], "dataQuality": u["dataQuality"], "overlap": u["overlap"],
            "unionAccounting": u["unionAccounting"], "keptAccounting": acc, "storeAccounting": u["storeAccounting"]}


# --------------------------------------------------------------------------------------------------------------- PW stations
def pw_paths(root: str) -> str:
    path = os.path.join(root, R10_PW5_STATIONS_REL)
    real = os.path.realpath(path)
    if not set(Path(real).parts) & set(READ_ONLY_FOLDERS):
        raise Refused(f"REFUSED: the PW5 station file ({path}) is not inside R10's run folder")
    return _guard_not_h2(path)


def read_pw5(root: str) -> tuple[dict, dict]:
    """R10's counted PW5 station document, sha256 pinned, and its fetch/rows configuration (R9's pw4_config)."""
    path = pw_paths(root)
    doc = json.loads(read_pinned(path, R10_PW5_STATIONS_SHA256, "R10's pw5-stations.json"))
    if doc.get("protocolSha256") != R10.REGISTERED_SHA256 or doc.get("schema") != R10.STATIONS_SCHEMA or doc.get("status") != "SELECTED":
        raise Refused("REFUSED: the PW5 station document is not R10's counted SELECTED document")
    if tuple(s["id"] for s in doc["stations"]) != R10_PW5_IDS:
        raise Refused(f"REFUSED: the PW5 stations are not the pinned {R10_PW5_IDS}")
    banned = set(R10_PW5_IDS) & (set(FROZEN_IDS) | set(R10_CAL_IDS) | set(R10.R9_PW4_IDS) | set(R8.R7_PW2_IDS) | set(R8.R6_PW_IDS))
    if banned:
        raise Refused(f"REFUSED: {sorted(banned)} are CAL or earlier PW stations; never scored")
    cfg = R9.pw4_config(doc)
    cfg["version"] = f"{PROTOCOL_ID} PW5 stations (R10's counted selection)"
    for lake in cfg["lakes"].values():
        lake["role"] = "R11 PW5 carrier for the NBM B0 point (R8 carrier rule); HRRR uses the nearest grid point"
    return doc, cfg


# ---------------------------------------------------------------------------------------------------- method (R9, by import)
_R9_BOOTSTRAP = R9.bootstrap
features, fit_logistic, fit_model, forecasts = R9.features, R9.fit_logistic, R9.fit_model, R9.forecasts


def bootstrap(scored: list[dict], fc: list[dict], n: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    """R9's bootstrap (R8's block bootstrap) with R11's seed."""
    return _R9_BOOTSTRAP(scored, fc, n, seed)


def score(rows: list[dict], fit: dict, acc: dict, data_quality: dict, boot_n: int = BOOT_N) -> dict:
    """R9's score (metrics, dimension 1 gate, decision precedence) on the rows that remain after the PW drop, with R11's seed and
    label. A PW drop leaving fewer than 5 stations is INCOMPLETE (no metric is computed)."""
    if fit.get("H-S", {}).get("status") != "FITTED":
        return {"labels": LABELS, "windowLabel": WINDOW_LABEL, "outcome": "NOT_FITTED", "why": fit.get("H-S", {}).get("reason"),
                "dataQuality": data_quality}
    if data_quality.get("status") != "OK":
        return {"labels": LABELS, "windowLabel": WINDOW_LABEL, "outcome": "INCOMPLETE", "why": data_quality.get("why"),
                "dataQuality": data_quality}
    keep = set(data_quality["kept"])
    if any(r["station"] not in keep for r in rows) or set(acc.get("obsMissingByStation") or {}) != keep:
        raise Refused("REFUSED: the scored rows hold a dropped station; the drop rule is applied before scoring")
    with _patched(R9, bootstrap=bootstrap, WINDOW_LABEL=WINDOW_LABEL):
        res = R9.score(rows, fit, acc, boot_n)
    res["dataQuality"] = data_quality
    return res


# ----------------------------------------------------------------------------------------------------- run-ledger plumbing
def _open_ledger(forbid_under=()) -> "PRL.Ledger":
    return PRL.Ledger.for_brain("wind", PROTOCOL_ID, REGISTERED_SHA256, repo=REPO, forbid_under=forbid_under, result_steps=RESULT_STEPS)


def guard_clock(led) -> None:
    es = led.entries()
    now = _utcnow()
    if es and now < WSW._utc_of(es[-1]):
        raise Refused(f"REFUSED: the system clock {now:%Y-%m-%dT%H:%M:%SZ} is earlier than the newest ledger entry {es[-1]['utc']}")


def guard_busy_minute() -> None:
    m = _utcnow().minute
    if m >= BUSY_FROM_MINUTE:
        raise Refused(f"REFUSED: minute :{m:02d} UTC; a fetch starts only between :00 and :35 (Pulse busy minutes :40-:59)")


def guard_r11_out(out: str) -> str:
    real = os.path.realpath(out)
    if os.path.basename(real) != OUT_NAME or set(Path(real).parts[:-1]) & FOREIGN_RUN_FOLDERS:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME}, outside the R6/R7/R7b/R8/R9/R10 folders (got {out})")
    _guard_not_h2(real)
    return out


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def code_identity() -> dict:
    out = R9.code_identity()
    out["r9RunnerSha256"] = out.pop("runnerSha256")
    out["r10RunnerSha256"] = sha256_file(os.path.abspath(R10.__file__))
    out["runnerSha256"] = sha256_file(os.path.abspath(__file__))
    return out


def runner_files() -> dict:
    return {"runner": Path(os.path.abspath(__file__)), "r10Runner": Path(os.path.abspath(R10.__file__)),
            "r9Runner": Path(os.path.abspath(R9.__file__)), "r8Runner": Path(os.path.abspath(R8.__file__)),
            "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__)}


def cal_input_files(root: str) -> dict:
    p = cal_paths(root)
    return dict({"r9CalStore": Path(p["r9Store"]), "r10CalStore": Path(p["r10Store"]), "r10CalStations": Path(p["r10CalStations"]),
                 "lakes.json": Path(WSW.LAKES_JSON)}, **runner_files())


def input_files(root: str, out: str) -> dict:
    s = store_root(out, "pw")
    return dict({"hrrr": Path(s, "hrrr"), "nbm": Path(s, "nbm"), "metar": Path(s, "metar"), "grids": Path(s, "grids"),
                 "stations": Path(pw_paths(root)), "lakes.json": Path(WSW.LAKES_JSON),
                 "windRuntime": Path(WSW.WIND_RUNTIME, "sector_wind")}, **runner_files())


_sleep = time.sleep


def pending_path(led, key: str, kind: str) -> str:
    d = os.path.join(str(led.dir), f"{PROTOCOL_ID}.pending")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{key.replace(':', '_')}.{kind}.md")


def publish(led, key: str, kind: str, text: str) -> str:
    p = pending_path(led, key, kind)
    if os.path.exists(p) and open(p).read() != text:
        raise Refused(f"REFUSED: a different pending {kind} text for {key} already exists ({p})")
    with open(p, "w") as fh:
        fh.write(text)
    print(f"POST ONCE on {PRL.ANCHOR_REPO}#{PRL.ANCHOR_ISSUE} (research record; never edit or repost): {p}", flush=True)
    return p


def await_listed(confirm, limit: float = WAIT_LIMIT_SECONDS) -> dict:
    waited = 0.0
    while True:
        try:
            return confirm()
        except PRL.RepeatDetected:
            raise
        except PRL.LedgerRefusal as e:
            if "not listed yet" not in str(e) or waited >= limit:
                raise
        _sleep(WAIT_SECONDS)
        waited += WAIT_SECONDS


def result_step(led, step: str, key: str, args: dict, inputs: dict, compute):
    """R6-R10 sequence: begin -> start posted and confirmed -> compute -> complete -> result posted and confirmed."""
    run = led.begin(step, key, args, inputs)
    try:
        publish(led, key, "start", led.start_text(step, key))
        await_listed(lambda: led.confirm_started(step, key))
        outputs, result = compute(run)
    except BaseException as e:
        try:
            led.abort_before_result(step, key, f"{type(e).__name__}: {e}"[:300])
        except PRL.LedgerRefusal:
            pass
        raise
    entry = led.complete(step, key, outputs, result)
    publish(led, key, "result", led.result_text(step, key))
    try:
        await_listed(lambda: led.confirm_result(step, key))
    except PRL.LedgerRefusal as e:
        print(f"Run result for {key} not confirmed yet ({e}); post it once, then run confirm-result", file=sys.stderr)
    return entry, run


def guard_confirmed(led, step: str, key: str, window: str) -> None:
    """runBinding.resultStepSequence: a 'Run result:' must be posted AND confirmed (RESULT_CONFIRMED) before the steps that use it."""
    if not any(e["step"] == step and e["key"] == key and e["status"] == PRL.RESULT_CONFIRMED for e in led.entries()):
        raise Refused(f"REFUSED: the 'Run result:' for {key} is not confirmed on #51; post it once, then run "
                      f"`confirm-result --step {step} --window {window}` first")


def guard_results_confirmed(led) -> None:
    """Before any PW fetch, rows or score: fit:cal confirmed."""
    guard_confirmed(led, "fit", "fit:cal", "cal")


def guard_pw_stations(led, out: str) -> tuple[dict, dict]:
    return read_pw5(str(led.root))


def guard_fit_sha(led, out: str, given: str | None) -> tuple[dict, str]:
    try:
        recorded = led.require("fit", "fit:cal")["outputs"]["fit"]
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted fit in the run ledger ({e})")
    if not given or given.strip().lower() != recorded:
        raise Refused(f"REFUSED: --fit-sha {given} is not the counted fit in the run ledger ({recorded})")
    fit, fsha = WSW.load_fit(os.path.join(out, FIT_FILE), REGISTERED_SHA256)
    if fsha != recorded:
        raise Refused(f"REFUSED: the fit file in --out ({fsha}) is not the counted fit ({recorded})")
    return fit, fsha


def guard_fitted(fit: dict) -> None:
    """No PW fetch unless H-S is FITTED. A CAL that is INCOMPLETE after the drop (or NOT_FITTED) is final for R11."""
    if fit.get("status") == "INCOMPLETE":
        raise Refused(f"REFUSED: the counted CAL is INCOMPLETE ({fit.get('why')}); the outcome is INCOMPLETE and no PW data is fetched")
    R9.guard_fitted(fit)


guard_smoke = R9.guard_smoke                        # fetch:pw:smoke COMPLETED, pw/smoke.json, the 30-pair floor and the 95 GB stop
guard_pw_fetched = R9.guard_pw_fetched              # every fetch:pw key COMPLETED, none open


# ------------------------------------------------------------------------------------------------------------- fetch (R9's)
def do_fetch(window: str, out: str, pairs, budget, min_free_gb: float = WSW.DEFAULT_MIN_FREE_GB, opener=None,
             cfg: dict | None = None) -> dict:
    """R9's fetch (HRRR plus R8's NBM B0 pair) with the PW5 configuration; objects are labelled with R11's id. PW only."""
    if window != "pw":
        raise Refused("REFUSED: R11 fetches nothing for CAL (the R9 and R10 CAL stores are reused read only)")
    if cfg is None:
        raise Refused("REFUSED: R11's fetch needs the PW5 station configuration")
    with _patched(R9, PROTOCOL_ID=PROTOCOL_ID):
        res = R9.do_fetch("pw", out, pairs, budget, min_free_gb, opener, cfg)
    res["window"] = window
    return res


def smoke_document(pairs, res: dict, psha: str) -> dict:
    doc = R9.smoke_document(pairs, res, psha)          # R9's projection and its 30-pair floor
    doc.update({"schema": "sector-wind-wsw-r11-smoke-v1", "protocolId": PROTOCOL_ID})
    return doc


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, name: str, max_bytes: int = BUDGET_BYTES):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{name}.json"), max_bytes=max_bytes)


def _cmd_fetch(a, psha, led) -> int:
    if a.window != "pw":
        raise Refused("REFUSED: R11 has no CAL fetch: CAL is the union of the R9 and R10 CAL stores, reused read only and bound by hash")
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (a fixed key, or 'smoke')")
    key = key_for("fetch", "pw", a.month)
    guard_busy_minute()
    smoke = a.month == "smoke"
    cfg = guard_pw_stations(led, a.out)[1]
    guard_fitted(guard_fit_sha(led, a.out, a.fit_sha)[0])
    guard_results_confirmed(led)
    if smoke and os.path.exists(os.path.join(a.out, "pw", SMOKE_FILE)):
        raise Refused(f"REFUSED: {SMOKE_FILE} already exists; the smoke result is never overwritten")
    if not smoke:
        guard_smoke(led, a.out)
    if began(led, "rows", "rows:pw"):
        raise Refused("REFUSED: the inputs of this window are fixed (rows has begun); no further fetch")
    pairs = month_pairs("pw", a.month)
    free = WSW.guard_free_space(a.out, a.min_free_gb)
    led.begin("fetch", key, {"window": "pw", "month": a.month, "pairs": len(pairs)})
    try:
        res = do_fetch("pw", a.out, pairs, _budget(led, "pw"), a.min_free_gb, cfg=cfg)
    except BaseException as e:
        led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
        raise
    outputs = None
    if res.get("pairsFailed"):
        # R8/R9/R10's rule, smoke included: FETCH_RETRIES re-runs (stored pairs kept and skipped), then the key completes with its
        # failures in a write-once file and the completeness rule decides at rows; smoke also needs >= 30 of 40 pairs stored.
        prior = sum(1 for e in led.entries() if e["step"] == "fetch" and e["key"] == key and e["status"] == PRL.ABORTED
                    and "pairs failed" in str(e.get("reason") or ""))
        if prior < FETCH_RETRIES:
            led.abort_before_result("fetch", key, f"{res['pairsFailed']} pairs failed; re-run this key")
            print(json.dumps(res, indent=1))
            raise Refused(f"REFUSED: {res['pairsFailed']} pairs failed in {key}; re-run the same fetch command "
                          f"(stored pairs are kept; retry {prior + 1} of {FETCH_RETRIES})")
        if smoke and (res.get("storedPairs") or 0) < SMOKE_MIN_STORED:
            led.abort_before_result("fetch", key, f"{res['pairsFailed']} pairs failed after {FETCH_RETRIES} retries; "
                                                  f"{res.get('storedPairs')} stored, below the smoke floor")
            print(json.dumps(res, indent=1))
            raise Refused(f"REFUSED: after {FETCH_RETRIES} retries only {res.get('storedPairs')} of {len(pairs)} smoke pairs stored "
                          f"(< {SMOKE_MIN_STORED}); no projection is made; stop and report")
        p = os.path.join(a.out, "pw", f"fetch-failures-{a.month}.json")
        WSW._write_once(p, {"key": key, "pairsFailed": res["pairsFailed"], "errors": res.get("errors", []),
                            "afterRetries": FETCH_RETRIES, "rule": "the completeness rule (<= 1% of pairs missing) decides at rows"
                            + ("; smoke pairs still missing are left to the 2025-10 month's own retries" if smoke else "")})
        outputs = {"failures": Path(p)}
    if smoke:
        try:
            p = os.path.join(a.out, "pw", SMOKE_FILE)
            WSW._write_once(p, smoke_document(pairs, res, psha))
        except BaseException as e:
            led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
            raise
        outputs = dict(outputs or {}, smoke=Path(p))
    led.complete("fetch", key, outputs)
    res.update({"freeGbBefore": round(free, 1), "key": key})
    print(json.dumps(res, indent=1))
    return 0


def _cmd_fit(a, psha, led) -> int:
    root = str(led.root)
    hashes = verify_cal_binding(root)               # before bind/begin: a changed input refuses WITHOUT beginning fit:cal
    files = cal_input_files(root)
    led.bind_inputs("fit", "fit:cal", files)
    entry, run = result_step(led, "fit", "fit:cal", {"source": "R9 + R10 CAL stores (read only)", "storeHashes": hashes}, files,
                             lambda run: compute_fit(root, a.out, hashes, psha, run))
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any PW fetch.")
    return 0


def compute_fit(root: str, out: str, hashes: dict, psha: str, run: int) -> tuple[dict, dict]:
    """fit:cal's compute: everything is built first; the two output files are written back to back at the end. The data-quality file
    is deterministic (no run number, no time), so an identical file left by an attempt that failed after writing it is accepted."""
    fit_path = os.path.join(out, FIT_FILE)
    dq_path = os.path.join(out, "cal", DATA_QUALITY_FILE)
    if os.path.exists(fit_path):
        raise Refused("REFUSED: a fit file already exists in --out")
    u = cal_union(root)
    try:                                            # the stores did not change while they were read
        again = verify_cal_binding(root)
    except Refused as e:
        raise Refused(f"REFUSED: a bound CAL input changed while it was read ({e.msg})") from None
    if again != hashes:
        raise Refused("REFUSED: a bound CAL input changed while it was read")
    rep = cal_report(u)
    dq_body = _json_body(dict(rep, schema="sector-wind-wsw-r11-cal-data-quality-v1", protocolId=PROTOCOL_ID, protocolSha256=psha,
                              labels=LABELS, inputHashes=hashes))
    base = {"schema": "sector-wind-wsw-r11-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
            "window": "CAL: HRRR hourly inits, night valid hours 01..08 UTC on valid dates 2024-10-07..2025-03-31, the union of the "
                      "R9 CAL9 and R10 CAL stores (read only) after the data-quality drop",
            "calStores": hashes, "dataQuality": u["dataQuality"], "overlap": u["overlap"], "calStations": u["dataQuality"]["kept"]
            if u["status"] == "OK" else [], "accounting": rep["keptAccounting"], "runNumber": run,
            "frozenAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}", "dataQualitySha256": sha256_bytes(dq_body)}
    if u["status"] != "OK":
        nf = {"status": "NOT_FITTED", "reason": f"CAL INCOMPLETE: {u['why']}"}
        fit = dict(base, status="INCOMPLETE", why=u["why"], **{"H-S": dict(nf), "H-W": dict(nf)})
    else:
        for r in u["rows"]:
            r["obsEvent"] = r.get("obsSpeed") is not None and r["obsSpeed"] >= T15
        fit = dict(base, **R9.fit_from_rows(u["rows"], u["acc"]))
    fit_body = _json_body(fit)
    summ = {m: {k: fit[m].get(k) for k in ("status", "reason", "pStar", "thresholdRule", "calCsi", "fitRows", "fitEventRows", "coef",
                                           "iterations")} for m in ("H-S", "H-W")}
    dq = u["dataQuality"]
    result = dict(summ, status=fit["status"], dataQuality={"status": dq["status"], "dropped": dq["dropped"], "kept": dq["kept"],
                                                          "obsMissingByStation": dq["obsMissingByStation"],
                                                          "plannedRowsPerStation": dq["plannedRowsPerStation"]},
                  overlapAgree=u["overlap"]["agree"], why=u["why"], runNumber=run)
    write_or_same(dq_path, dq_body)
    write_or_same(fit_path, fit_body)
    return {"fit": Path(fit_path), "dataQuality": Path(dq_path)}, result


def _cmd_rows(a, psha, led) -> int:
    root = str(led.root)
    cfg = guard_pw_stations(led, a.out)[1]
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_fitted(fit)
    guard_results_confirmed(led)
    guard_smoke(led, a.out)
    guard_pw_fetched(led)
    key = key_for("rows", "pw")
    sroot = store_root(a.out, "pw")
    refuse_symlinks(sroot, "the PW store")
    files = input_files(root, a.out)
    led.bind_inputs("rows", key, files)
    entry, run = result_step(led, "rows", key, {"fitSha256": fsha, "window": "pw"}, files,
                             lambda run: compute_rows(sroot, a.out, cfg, psha, run))
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], **entry["outputs"]}, indent=1))
    return 0


def compute_rows(sroot: str, out: str, cfg: dict, psha: str, run: int) -> tuple[dict, dict]:
    """rows:pw's compute: rows, then the drop rule (presence only, before anything is scored); all three outputs are built first and
    written back to back at the end. They are deterministic (no run number, no time), so identical files left by an attempt that
    failed while writing them are accepted."""
    rows_path, acc_path = os.path.join(out, "pw", "rows.jsonl"), os.path.join(out, "pw", "accounting.json")
    dq_path = os.path.join(out, "pw", DATA_QUALITY_FILE)
    refuse_symlinks(sroot, "the PW store")
    rows, acc = build_rows("pw", sroot, cfg)
    kept_rows, kept_acc, rec = apply_drop(rows, acc)
    before = {k: v for k, v in acc.items() if not k.endswith("Keys")}
    dq_body = _json_body({"schema": "sector-wind-wsw-r11-pw-data-quality-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha,
                          "labels": LABELS, "dataQuality": rec, "accountingBeforeDrop": before})
    rows_body = "".join(json.dumps(r, sort_keys=True) + "\n" for r in kept_rows).encode()
    acc_body = _json_body(dict(kept_acc, dataQuality=rec))
    summary = {k: v for k, v in kept_acc.items() if not k.endswith("Keys") and k not in ("obsMissingByStation", "missingObsDays", "nbm")}
    summary.update({"missingObsDays": len(kept_acc.get("missingObsDays") or []), "runNumber": run,
                    "dataQuality": {"status": rec["status"], "dropped": rec["dropped"], "kept": rec["kept"],
                                    "obsMissingByStation": rec["obsMissingByStation"], "plannedRowsPerStation": rec["plannedRowsPerStation"]}})
    write_or_same(dq_path, dq_body)
    write_or_same(rows_path, rows_body)
    write_or_same(acc_path, acc_body)
    return {"rows": Path(rows_path), "accounting": Path(acc_path), "dataQuality": Path(dq_path)}, summary


def _cmd_score(a, psha, led) -> int:
    root = str(led.root)
    guard_pw_stations(led, a.out)
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_results_confirmed(led)
    guard_confirmed(led, "rows", "rows:pw", "pw")
    rkey, key = key_for("rows", "pw"), key_for("score", "pw")
    try:
        rows_entry = led.require("rows", rkey)
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted rows for this window ({e})")
    refuse_symlinks(store_root(a.out, "pw"), "the PW store")
    ihash = led.check_inputs("rows", rkey, input_files(root, a.out))
    paths = {"rows": os.path.join(a.out, "pw", "rows.jsonl"), "accounting": os.path.join(a.out, "pw", "accounting.json"),
             "dataQuality": os.path.join(a.out, "pw", DATA_QUALITY_FILE)}
    raw = {}
    for name, path in paths.items():
        try:
            raw[name] = read_pinned(path, rows_entry["outputs"][name], f"pw/{os.path.basename(path)}")
        except Refused:
            raise Refused(f"REFUSED: {os.path.basename(path)} differs from the counted rows entry") from None
    res_path = os.path.join(a.out, "pw", RESULT_FILE)
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"],
              "dataQuality": rows_entry["outputs"]["dataQuality"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        rows = [json.loads(l) for l in raw["rows"].decode().splitlines() if l.strip()]
        acc = json.loads(raw["accounting"])
        dq = json.loads(raw["dataQuality"])["dataQuality"]
        if acc.get("dataQuality") != dq:
            raise Refused("REFUSED: the accounting and the data-quality record disagree")
        res = score(rows, fit, {k: v for k, v in acc.items() if k != "dataQuality"}, dq)
        res.update({"schema": "sector-wind-wsw-r11-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "dataQualitySha256": inputs["dataQuality"],
                    "inputHashes": ihash, "ledgerAnchor": led.anchor(), "code": code_identity(), "runNumber": run, "window": "pw",
                    "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}", "h2": "R11 has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "dim1Gate": res.get("dim1Gate"), "runNumber": run,
                                            "dataQuality": {"status": dq["status"], "dropped": dq["dropped"], "kept": dq["kept"]}}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def plan(window: str) -> dict:
    if window != "pw":
        raise Refused("REFUSED: R11 fetches nothing for CAL (the R9 and R10 CAL stores are reused read only); plan is for pw")
    p = dict(R9.plan("pw"))
    p["window"] = "pw"
    p["plannedRows"] = f"{len(night_pairs('pw'))} pairs x {len(R10_PW5_IDS)} PW5 stations, before the data-quality drop"
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "cal-check", "fit", "fetch", "rows", "score", "confirm-result", "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("fit", "rows", "score"))
    ap.add_argument("--out", help=f"output folder <research root>/{OUT_NAME}")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256")
    ap.add_argument("--month", help="fetch: YYYY-MM (valid month) of the PW window, or 'smoke'")
    ap.add_argument("--min-free-gb", type=float, default=WSW.DEFAULT_MIN_FREE_GB)
    a = ap.parse_args(argv)
    try:
        proto, psha = load_protocol()
        if a.cmd == "verify":
            WSW.check_lakes()
            WSW.check_points()
            print(f"OK {proto['protocolId']} sha256 {psha}")
            return 0
        if a.cmd == "plan":
            print(json.dumps(plan(a.window or "pw"), indent=1))
            return 0
        WSW.check_lakes()
        if a.cmd in ("anchor", "audit", "confirm-result"):
            led = _open_ledger()
            if a.cmd == "anchor":
                publish(led, "anchor", "anchor", led.post_anchor_text())
                return 0
            if a.cmd == "audit":
                print(json.dumps(led.audit(check_external=True), indent=1, default=str))
                return 0
            if not (a.step and a.window):
                raise Refused("REFUSED: confirm-result needs --step and --window")
            print(json.dumps(await_listed(lambda: led.confirm_result(a.step, key_for(a.step, a.window))), indent=1, default=str))
            return 0
        if not a.out:
            raise Refused("REFUSED: --out is required")
        led = _open_ledger(forbid_under=[a.out])
        a.out = guard_r11_out(WSW.guard_out(a.out, led))
        if a.cmd == "cal-check":                    # diagnostic, no ledger step: bound hashes, union, overlap, drop (counts only)
            root = str(led.root)
            hashes = verify_cal_binding(root)
            rep = cal_report(cal_union(root))
            print(json.dumps(dict(rep, inputHashes=hashes), indent=1))
            print(f"CAL {rep['status']}" + (f": {rep['why']}" if rep["why"] else ": fit would proceed on " + ", ".join(rep["dataQuality"]["kept"])))
            return 0 if rep["status"] == "OK" else 3
        guard_clock(led)
        if a.cmd == "fit":
            return _cmd_fit(a, psha, led)
        if not a.window:
            raise Refused(f"REFUSED: {a.cmd} needs --window")
        if a.cmd == "fetch":
            return _cmd_fetch(a, psha, led)
        if a.window == "cal":
            raise Refused("REFUSED: CAL is used only by fit")
        if a.cmd == "rows":
            return _cmd_rows(a, psha, led)
        return _cmd_score(a, psha, led)
    except PRL.LedgerRefusal as e:
        print(f"REFUSED by the run ledger: {e}", file=sys.stderr)
        return 3
    except Refused as e:
        print(e.msg, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
