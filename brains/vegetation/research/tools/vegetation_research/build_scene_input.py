"""Write the `scene-input.json` index for a folder of downloaded looks (offline; reads the folder, copies nothing).

  python -m vegetation_research.build_scene_input LOOKS_DIR LAKES.json OUT.json

LAKES.json: [{"lakeId", "key", "referenceDate"}]. The folder holds `<key>_mask.npz` and `<key>_<YYYY-MM-DD>.npz`, as the 2026-12-27 fetchers wrote them.
`vegetation_brain.scene_input` reads the result. A look's reflectance offset counts as confirmed when the saved metadata says, for every source image,
that it was removed (`boa`) or never added (processing baseline below 04.00). On the A9 and A10 looks this
agrees with those scorers' own rule; it is stricter where the metadata is missing."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys

import numpy as np

from vegetation_brain.scene_input import SCHEMA


def _sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _offset_confirmed(path: str) -> bool:
    with np.load(path, allow_pickle=False) as z:
        if "boa" not in z or "baseline" not in z or not len(z["boa"]) or len(z["boa"]) != len(z["baseline"]):
            return False
        return all(bool(boa) or (str(bl) != "" and float(bl) < 4) for boa, bl in zip(z["boa"], z["baseline"]))


def build(looks_dir: str, lakes: list, collection: str = "sentinel-2-l2a") -> dict:
    out = []
    for lake in lakes:
        mask = f"{lake['key']}_mask.npz"
        scenes = []
        for path in sorted(glob.glob(os.path.join(glob.escape(looks_dir), glob.escape(lake["key"]) + "_*.npz"))):
            name = os.path.basename(path)
            m = re.fullmatch(re.escape(lake["key"]) + r"_(\d{4}-\d\d-\d\d)\.npz", name)
            if m:
                scenes.append({"id": m[1], "date": m[1], "collection": collection, "file": name, "sha256": _sha(path),
                               "offsetConfirmed": _offset_confirmed(path)})
        out.append({"lakeId": lake["lakeId"], "referenceDate": lake["referenceDate"],
                    "mask": {"file": mask, "sha256": _sha(os.path.join(looks_dir, mask))}, "scenes": scenes})
    return {"schema": SCHEMA, "lakes": out}


def main(argv: list) -> int:
    looks_dir, lakes, out = argv
    with open(lakes, encoding="utf-8") as fh:
        index = build(looks_dir, json.load(fh))
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(index, fh, indent=1)
    print(f"{len(index['lakes'])} lakes, {sum(len(x['scenes']) for x in index['lakes'])} looks -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
