"""Deterministic write-set and sealed-artifact digests for the Wind lake-batch tests (test_lake_batches.py).

Uses only APIs that exist on main (test_brain.make_store, publish(), artifact_entry.build), so the SAME helper produced the golden digests on main
(f913dfaf) and checks them on this branch. Local only: tmp stores, no network, no database."""
from __future__ import annotations

import gzip
import hashlib
import json
import os

import test_brain as TB

HERE = os.path.dirname(os.path.abspath(__file__))
FETCH_FIXTURE = os.path.join(HERE, "fixtures", "guntersville_fetch_subset.json.gz")
EXECUTION_ID = "00000000-0000-4000-8000-000000000000"
BUILD = "wind-batch-test"                     # SECTOR_WIND_BUILD: the deployment version is part of the write set
VOLATILE = ("durationMs",)                    # wall-clock duration of the run: the only non-deterministic value in the patches


def fetch_table() -> dict:
    return json.loads(gzip.decompress(open(FETCH_FIXTURE, "rb").read()))


def add_national(store, entries) -> None:
    """A national MANIFEST (+ one fetch table per entry) like the archive's fetch/national/. entries: [(lakeId, status)]."""
    table = fetch_table()
    lakes = []
    for lid, status in entries:
        name, state = lid.split("|")
        slug = f"{name.lower().replace(' ', '-').replace('.', '')}-{state.lower()}"
        sha = hashlib.sha256(f"{lid}:{table['tableSha256']}".encode()).hexdigest()
        store.put_json(f"fetch/national/{slug}.windfetch.json.gz", {**table, "lakeId": lid, "tableSha256": sha})
        lakes.append({"slug": slug, "name": name, "state": state, "status": status, "reason": None if status == "PASS" else "test flag",
                      "tableSha256": sha, "geometry": {"source": "test", "gnis": name, "reachcodes": ["0"]}, "qa": {"spotCheck": None}})
    store.put_json("fetch/national/MANIFEST.json", {"schema": "sector-wind-national-fetch-manifest-v1", "lakes": lakes})


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def seal(store, directory, **publish_kwargs):
    """(publish report, patches, BuildResult) for one run at TB.NOW through artifact_entry.build (the runner's path)."""
    import artifact_entry as E
    from sector_wind.brain.publish import safe_publish
    from sector_wind.brain.writer import DryRunWriter
    from sector_wind.ingest import verified_release
    if publish_kwargs:                        # the branch's extra publish() options: same steps as E.build, with them passed through
        import hashlib as _h
        from sector_wind.brain import artifact as A
        from sector_brain_platform.knowledge_release import lineage_triple
        w = DryRunWriter()
        rep = safe_publish(store, TB.CFG, w, now=TB.NOW, run_summary=None, directory=directory, **publish_kwargs)
        kr, mref, msha = lineage_triple(verified_release())
        ctx = A.BuildContext(generated_at=TB.C.iso(TB.NOW), execution_id=EXECUTION_ID, code_version="wind@test",
                             evidence_sha256=_h.sha256(open(E.EVIDENCE, "rb").read()).hexdigest(), knowledge_release=kr, manifest_ref=mref,
                             manifest_sha256=msha)
        return rep, w.patches, A.build_artifacts(w.patches, ctx, removals=rep.get("pointRemovals") or ())
    captured = {}
    import sector_wind.brain.writer as W
    real = W.DryRunWriter

    class Capturing(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            captured["w"] = self
    W.DryRunWriter = Capturing
    try:
        rep, built = E.build(store, TB.CFG, now=TB.NOW, run_summary=None, execution_id=EXECUTION_ID, code_version="wind@test",
                             release=verified_release(), directory=directory)
    finally:
        W.DryRunWriter = real
    return rep, captured["w"].patches, built


def digests(store, directory) -> dict:
    rep, patches, built = seal(store, directory)
    assert rep["ok"], rep.get("errors")
    return {"patches": sha(_strip(patches)), "artifact": sha(built.artifact)}


def baseline_store(tmp_path, national: bool):
    st = TB.make_store(tmp_path)
    if national:
        add_national(st, [("Wilson Lake|KS", "PASS"), ("Lake St. Clair|MI", "FLAGGED")])
    return st
