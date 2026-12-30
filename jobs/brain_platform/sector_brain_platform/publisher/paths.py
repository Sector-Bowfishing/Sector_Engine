"""Path normalisation and authorised path families (BRAIN_PATH_OWNERSHIP_V1).

A family is an exact-depth pattern. `{name}` matches exactly ONE path segment and may carry a constraint. There is no `**`/prefix wildcard:
a family never silently covers a deeper or shallower path, so a broad permission cannot be granted by accident.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from ..keys import BRAINS
from ..ownership import PLATFORM_WRITER, path_allowed

_ILLEGAL = re.compile(r"[.$#\[\]/\x00-\x1f\x7f]")
LAKE_KEY = re.compile(r"[A-Za-z0-9_]+")
PATH_STATUSES = ("CANONICAL", "DERIVED_PROJECTION", "LEGACY_READER_PRESENT", "RETIREMENT_CANDIDATE", "PLACEHOLDER")
#: Publisher-owned children of /brains/{id}. No artifact may write them, nor replace an ancestor (which would erase them).
RESERVED_BRAIN_CHILDREN = frozenset({"publication", "certification"})
#: Roots no Brain artifact can ever target, whatever a schema declares.
FORBIDDEN_ROOTS = frozenset({"access", "control", "jobs", "scores", "engine", "schemaVersion", "controlRequests"})


class PathError(ValueError):
    pass


def normalize_path(p) -> str:
    """'/a/b' form. Rejects non-strings, relative paths, empty/dot segments, trailing slashes and RTDB-illegal characters."""
    if not isinstance(p, str) or not p.startswith("/") or len(p) < 2:
        raise PathError(f"path must be an absolute string starting with '/': {p!r}")
    segs = p[1:].split("/")
    for s in segs:
        if s == "" or _ILLEGAL.search(s):
            raise PathError(f"illegal path segment {s!r} in {p!r}")
    return "/" + "/".join(segs)


def segments(path: str) -> list[str]:
    return path[1:].split("/")


def to_rtdb_key(path: str) -> str:
    """The root-relative key the platform's multi-path update uses (no leading slash)."""
    return path[1:]


def touches_reserved(path: str) -> bool:
    """True for /brains, /brains/{id} (ancestors of the reserved children) and /brains/{id}/{publication|certification}[/...]."""
    s = segments(path)
    return s[0] == "brains" and (len(s) <= 2 or s[2] in RESERVED_BRAIN_CHILDREN)


Check = Callable[[str], bool]


@dataclass(frozen=True)
class PathFamily:
    pattern: str                                    # '/lakes/{k}/states/wind'
    params: dict = field(default_factory=dict)      # name -> Check; an unlisted {name} matches any legal segment
    status: str = "CANONICAL"
    note: str = ""

    def __post_init__(self):
        normalize_path(self.pattern.replace("{", "x").replace("}", "x"))
        if self.status not in PATH_STATUSES:
            raise ValueError(f"unknown path status {self.status!r}")

    def match(self, path: str) -> bool:
        pat, got = segments(self.pattern), segments(path)
        if len(pat) != len(got):
            return False
        for p, g in zip(pat, got):
            if p.startswith("{") and p.endswith("}"):
                chk = self.params.get(p[1:-1])
                if chk is not None and not chk(g):
                    return False
            elif p != g:
                return False
        return not touches_reserved(path)


def lake_key_check(s: str) -> bool:
    return LAKE_KEY.fullmatch(s) is not None


def one_of(values) -> Check:
    vs = frozenset(values)
    return lambda s: s in vs


def not_in(values) -> Check:
    vs = frozenset(values)
    return lambda s: s not in vs and re.fullmatch(r"[A-Za-z0-9_-]+", s) is not None


def contains(token: str) -> Check:
    return lambda s: token in s


#: Prefixes owned by identities that are not Brains (species identity/policy, platform). Used to NAME a cross-domain attempt.
PROTECTED_ROOTS = {"speciesProfiles": "species", "speciesIndexes": "species-registry", "species": "species",
                   "access": "platform", "control": "platform", "jobs": "platform", "scores": "platform", "engine": "platform"}


def foreign_owner(path: str, submitter: str) -> str | None:
    """Who else would legitimately own `path`? Reuses the live ownership table (ownership.path_allowed) plus the protected roots.
    None = nobody known (unauthorised, but not provably cross-domain). Only used to give the right rejection code."""
    s = segments(path)
    if s[0] in PROTECTED_ROOTS and not path_allowed(submitter, "/" + s[0] + "/probe"):         # a root the submitter itself owns is not "foreign" to it
        return PROTECTED_ROOTS[s[0]]
    if (len(s) == 3 and s[0] == "lakeFleet" and s[2] == "lakeId") or (len(s) == 4 and s[0] == "snapshots" and s[2:] == ["latest", "lakeId"]):
        return "platform-lake-registry"                      # lake identity is Platform Lake Registry-owned
    if len(s) >= 2 and s[0] == "health" and s[1] == "jobs":
        return "orchestrator"                                # execution / job health is Orchestrator-owned
    if len(s) >= 3 and s[0] == "lakes" and s[2] == "speciesPresence":
        return "lake-brain"
    for other in list(BRAINS) + [PLATFORM_WRITER]:
        if other != submitter and path_allowed(other, path):
            return other
    return None


#: CUSTOMER-lane copies (design note docs/architecture/data/CUSTOMER_BRAIN_OUTPUT_PATH_V1.md §6; Sector_Ops #53 spec §5). Writer: the Publisher
#: (platform.publisher-live) only, through the Publisher's customer_*.py copy planners; reader: the customer Engine only, read-only. PLACEHOLDER:
#: declared, holds no data. level, clarity and waterTemp are wired into the live Publisher (customer_lane.py, Sector_Engine #187)
#: behind PUBLISHER_CUSTOMER_LAKE_LEVEL / _CLARITY / _WATER_TEMP, and intelligence behind PUBLISHER_CUSTOMER_INTELLIGENCE, and fish (publish_job.py
#: step 7) behind PUBLISHER_CUSTOMER_FISH, all absent (off) by default; generationBinding and wind/outlookModel are drafts, not wired, behind their own default-off switches. They belong to no
#: Brain's SchemaSpec, so no Brain artifact can target them. The Cortex CUSTOMER-lane family is not declared yet (CG-3.1-8).
CUSTOMER_COPY_FAMILIES = (
    PathFamily("/customer/lakes/{k}/level", {"k": lake_key_check}, "PLACEHOLDER", "sector-customer-lake-level-v1; PUBLISHER_CUSTOMER_LAKE_LEVEL=1 (default off)"),
    PathFamily("/customer/lakes/{k}/clarity", {"k": lake_key_check}, "PLACEHOLDER", "sector-customer-clarity-v1; PUBLISHER_CUSTOMER_CLARITY=1 (default off)"),
    PathFamily("/customer/lakes/{k}/waterTemp", {"k": lake_key_check}, "PLACEHOLDER", "sector-customer-water-temp-v1; PUBLISHER_CUSTOMER_WATER_TEMP=1 (default off)"),
    PathFamily("/customer/lakes/{k}/generationBinding", {"k": lake_key_check}, "PLACEHOLDER",
               "sector-customer-generation-binding-v1; PUBLISHER_CUSTOMER_GENERATION_BINDING=1 (default off)"),
    PathFamily("/customer/lakes/{k}/fish", {"k": lake_key_check}, "PLACEHOLDER", "sector-customer-lake-fish-v1; PUBLISHER_CUSTOMER_FISH=1 (default off)"),
    PathFamily("/customer/lakes/{k}/intelligence", {"k": lake_key_check}, "PLACEHOLDER",
               "sector-customer-intelligence-v1; PUBLISHER_CUSTOMER_INTELLIGENCE=1 (default off)"),
    PathFamily("/customer/wind/outlookModel", {}, "PLACEHOLDER", "sector-customer-wind-outlook-model-v1; PUBLISHER_CUSTOMER_WIND_MODEL=1 (default off)"),
)
CUSTOMER_COPY_WRITER = "platform.publisher-live"
