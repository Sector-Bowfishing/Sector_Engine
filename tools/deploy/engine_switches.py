#!/usr/bin/env python3
"""Environment switches of the `sector-engine` service that an owner-approved deploy may set (DEPLOY_WORKFLOWS_V1.md §1a).
Standard library only; never calls gcloud itself.

  python3 tools/deploy/engine_switches.py check --switches "K=V,K=V" [--approval URL]
        validates the request and prints it as one canonical `K=V,K=V` line (empty for no switches).
  python3 tools/deploy/engine_switches.py verify --switches "K=V,K=V" --serving serving.json --candidate candidate.json
        exit 1 unless every switch below on the candidate revision is the requested value, or the serving revision's when not requested.
        The files are `gcloud run revisions describe <revision> --format=json`. Only the switches below are read or printed.
  python3 tools/deploy/engine_switches.py preview --switches "K=V,K=V" --serving serving.json --service service.json
        the same test BEFORE a deploy, on what the candidate would get: the service's template (`gcloud run services describe`) plus the
        request. The workflow runs its own copy, so it also covers an older commit whose deploy.sh has no `verify`.

Why `verify` and `preview` exist: a rollback moves traffic, not the service's template. A switch set by a deploy that was rolled back stays in the
template, so the NEXT deploy would turn it on without anyone asking.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

# name -> allowed values; the first is the explicit "off" (the code default). A value that is not here needs a reviewed change.
# `v1` of the two USGS switches is left out on purpose: it moves customers to the new service, after the comparison.
SWITCHES = {
    "ENGINE_USGS_FLOW_API": ("legacy", "shadow"),                          # Sources/SectorEngine/Hydrology/USGSDischarge.swift
    "ENGINE_USGS_SITE_API": ("legacy", "shadow"),                          # Sources/SectorEngine/Fetchers/USGSSiteSeries.swift
    "SECTOR_WIND_FORECAST_MODEL": ("best_match", "ncep_nbm_conus"),        # Sources/SectorEngine/Forecast/ConditionsForecast.swift
    "SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT": ("0", "1"),                   # Sources/SectorEngine/API/ConditionsBrainFeed.swift
    "SECTOR_CONDITIONS_FISH_OUTPUT": ("0", "1"),                           # the same file
}
APPROVAL = re.compile(r"https://github\.com/Sector-Bowfishing/Sector_Ops/issues/(?:51|53)#issuecomment-[0-9]+", re.IGNORECASE)


class Refused(Exception):
    pass


def parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not text.strip():
        return out
    for item in text.split(","):
        name, eq, value = item.strip().partition("=")
        if not eq or name not in SWITCHES:
            raise Refused(f"each switch must be NAME=value, with NAME one of: {', '.join(SWITCHES)}")
        if value not in SWITCHES[name]:
            raise Refused(f"{name} must be one of: {', '.join(SWITCHES[name])}")
        if name in out:
            raise Refused(f"{name} is given twice")
        out[name] = value
    return out


def canonical(switches: dict[str, str]) -> str:
    return ",".join(f"{k}={switches[k]}" for k in SWITCHES if k in switches)


def check_approval(switches: dict[str, str], approval: str) -> None:
    """The format only: whoever starts the run must have read the comment and checked that it covers these switches.
    Turning switches off needs none: it is the way back (as in conditions_tiles_flag.py)."""
    if any(v != SWITCHES[k][0] for k, v in switches.items()) and not APPROVAL.fullmatch(approval.strip()):
        raise Refused("turning a switch on needs the link of the Owner approval comment on Sector_Ops #51 or #53 that covers them")


def of_revision(describe: dict) -> dict[str, str]:
    try:
        containers = describe["spec"]["containers"]
    except (KeyError, TypeError):
        raise Refused("the revision description has no spec.containers") from None
    if not isinstance(containers, list) or len(containers) != 1:
        raise Refused("expected exactly one container in the revision")
    out = {}
    for e in containers[0].get("env") or []:
        name = e.get("name")
        if name in SWITCHES:
            if "valueFrom" in e:
                raise Refused(f"{name} is a secret reference, not a plain value")
            out[name] = str(e.get("value", ""))
    return out


def verify(requested: dict[str, str], serving: dict[str, str], candidate: dict[str, str]) -> list[str]:
    """-> the problems, one line each; empty when the candidate is exactly serving + requested."""
    problems = []
    for name, (off, *_) in SWITCHES.items():                   # unset and the explicit off value behave the same in the Engine
        want, got = requested.get(name) or serving.get(name) or off, candidate.get(name) or off
        if got != want:
            why = ""
            if name not in requested:
                why = (f" (left over from an earlier deploy; to clear it, deploy with switches {name}={off})" if want == off
                       else " (the live value is not in the service's settings, so this deploy would change it unasked)")
            problems.append(f"{name}: the new revision has {got}, expected {want}{why}")
    return problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("preview")
    w.add_argument("--switches", default="")
    w.add_argument("--serving", required=True)
    w.add_argument("--service", required=True)
    c = sub.add_parser("check")
    c.add_argument("--switches", default="")
    c.add_argument("--approval", help="when given (also empty), turning a switch on needs a valid approval link")
    v = sub.add_parser("verify")
    v.add_argument("--switches", default="")
    v.add_argument("--serving", required=True)
    v.add_argument("--candidate", required=True)
    a = p.parse_args(argv)
    try:
        requested = parse(a.switches)
        if a.cmd == "check":
            if a.approval is not None:
                check_approval(requested, a.approval)
            print(canonical(requested))
            return 0
        docs = []
        for path in (a.serving, a.candidate if a.cmd == "verify" else a.service):
            try:
                with open(path, encoding="utf-8") as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                raise Refused("could not read a revision or service description") from None
            if docs and a.cmd == "preview":                    # the service: its template, then the request on top
                template = (doc.get("spec") or {}).get("template") if isinstance(doc, dict) else None
                docs.append({**of_revision(template), **requested})
            else:
                docs.append(of_revision(doc))
        problems = verify(requested, *docs)
        if problems:
            raise Refused("; ".join(problems))
        print("  switches: " + (", ".join(f"{k}={x}" for k, x in docs[1].items()) or "none set (all at their code defaults)"))
        return 0
    except Refused as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
