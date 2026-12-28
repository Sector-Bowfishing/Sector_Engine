"""Satellite input for a local dry run: a folder of already-downloaded Sentinel-2 looks -> one observation per lake.

Reads local files only. It never downloads, and nothing schedules it. The folder holds `scene-input.json` plus one mask file and one file per look
(numpy .npz). Every file is checked against its SHA-256 before use. Anything wrong with the input refuses the whole run; a lake with no usable look
is UNKNOWN. These are observations, not knowledge: the knowledge release is loaded and verified separately."""
from __future__ import annotations

import hashlib
import io
import json
import os
import zipfile
import zlib
from datetime import date

import numpy as np

from . import observer as O
from .plants_or_unknown import plants_or_unknown

SCHEMA = "sector-vegetation-scene-input-v1"
INDEX = "scene-input.json"
BANDS = ("scl", "red", "nir", "swir")                               # B04, B8A and B11 as raw digital numbers on the mask's 10 m grid


class SceneInputError(RuntimeError):
    pass


def _arrays(root: str, ref: dict, names: tuple) -> dict:
    f = ref["file"]
    if not isinstance(f, str) or f != os.path.basename(f) or f in ("", ".", ".."):
        raise SceneInputError(f"{f!r} must be a plain file name inside the input folder")
    try:
        with open(os.path.join(root, f), "rb") as fh:
            raw = fh.read()
    except OSError as e:
        raise SceneInputError(f"{f}: unreadable ({e.strerror})") from None
    if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
        raise SceneInputError(f"{f}: SHA-256 does not match the index")
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as z:
            return {n: z[n] for n in names}
    except (KeyError, ValueError, OSError, EOFError, zlib.error, zipfile.BadZipFile) as e:
        raise SceneInputError(f"{f}: not a usable array file ({e})") from None


def _scene(root: str, s: dict, mask: np.ndarray, today: date) -> O.Scene | None:
    """-> the scene, or None when its reflectance offset is neither confirmed by the provider's metadata nor checkable (no open water in the lake).
    `offsetConfirmed` means "the pixels carry no offset", so it only settles the offset-free `sentinel-2-l2a` collection. A confirmed look is not re-checked against its pixels: haze alone can lift real, offset-free water past the pixel limit."""
    when = date.fromisoformat(s["date"])
    if when > today:
        raise SceneInputError(f"{s['file']}: dated {when}, after the run date {today}")
    a = _arrays(root, s, BANDS)
    if any(a[b].shape != mask.shape for b in BANDS):
        raise SceneInputError(f"{s['file']}: bands are not on the mask's grid")
    if not (s["offsetConfirmed"] is True and s["collection"] == "sentinel-2-l2a"):
        water = mask & (a["scl"] == O.C.SCL_WATER) & (a["swir"] > 0)
        if not water.any():
            return None
        O.check_offset_convention(float(np.median(a["swir"][water])), s["collection"])
    red, nir, swir = (O.reflectance(a[b], s["collection"]) for b in BANDS[1:])
    return O.Scene(s["id"], when, O.to_cells(O.scene_fields(a["scl"], red, nir, swir, mask)), s["collection"])


def load(index_path: str, today: date, *, root: str | None = None) -> tuple[dict, dict]:
    """-> ({lakeId: plants-or-unknown observation}, {lakeId: context}) for `publish`. `root` defaults to the index file's folder."""
    root = root or os.path.dirname(os.path.abspath(index_path))
    observations, contexts = {}, {}
    try:
        with open(index_path, encoding="utf-8") as fh:
            index = json.load(fh)
        if index["schema"] != SCHEMA:
            raise SceneInputError(f"schema {index['schema']!r} is not {SCHEMA}")
        for lake in index["lakes"]:
            lid, reference = lake["lakeId"], date.fromisoformat(lake["referenceDate"])
            if lid in observations:
                raise SceneInputError(f"{lid}: listed twice")
            if reference > today:
                raise SceneInputError(f"{lid}: reference date {reference} is after the run date {today}")
            collections = {s["collection"] for s in lake["scenes"]}
            if len(collections) > 1:
                raise SceneInputError(f"{lid}: looks must share one collection")
            for k in ("id", "date", "file", "sha256"):              # one look listed twice would pass for repeated evidence
                if len({s[k] for s in lake["scenes"]}) != len(lake["scenes"]):
                    raise SceneInputError(f"{lid}: two looks have the same {k}")
            mask = _arrays(root, lake["mask"], ("mask",))["mask"]
            if mask.dtype != bool or mask.ndim != 2:
                raise SceneInputError(f"{lid}: the lake mask must be a 2-D boolean array")
            scenes = [_scene(root, s, mask, today) for s in lake["scenes"]]
            obs = plants_or_unknown(O.observe([s for s in scenes if s is not None], reference))
            if None in scenes:
                obs.notes.append(f"{scenes.count(None)} look(s) skipped: reflectance offset not confirmed, and no open water to check it against")
            observations[lid] = obs
            contexts[lid] = {"collection": collections.pop()} if collections else {}
    except (OSError, KeyError, TypeError, ValueError) as e:         # ValueError covers bad JSON, bad dates and a failed offset check
        raise SceneInputError(f"{type(e).__name__}: {e}") from None
    return observations, contexts


def check_lakes(observations: dict, manifest: dict) -> None:
    """Every lake in the input must be one the released fleet manifest says can be observed."""
    usable = {c["lakeId"] for c in manifest["candidates"] if c["readiness"] != "BLOCKED"}
    bad = sorted(set(observations) - usable)
    if bad:
        raise SceneInputError(f"not observable lakes in the knowledge release: {bad}")
