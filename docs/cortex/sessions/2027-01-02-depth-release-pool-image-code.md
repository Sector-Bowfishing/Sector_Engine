# Depth release builder: the right code for too few pool images (2027-01-02)

Standards: Cortex briefing tooling not available in this cloud session; followed the repo CLAUDE.md. Pack sector/engine, pin 74c334e.

**Request:** item 3 of [Michael's engineering push](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8300623092). The Mac mini build record (#451) found that `own_curve_release.py` reports Broken Bow OK and Kerr NC as `OWN_CURVE_TOO_FEW_KNOWN_LEVELS` when the real cause is too few good at-pool images (1 and 2; 3 are needed).

**Cause:** when at least 3 at-pool images reach `measure_lake` but the image rules drop some, the probe is kept and gets no curve. The builder read every such case as too few known levels.

**Change:** in that case the builder now counts the good at-pool images (less the probe) and reports `OWN_CURVE_TOO_FEW_POOL_IMAGES` when they are under `minPoolImages`. Otherwise the code is unchanged.

- Which lakes get a curve doesn't change: the lake is refused either way. Only the refusal's code changes.
- The pinned measuring code, the protocol and the result are untouched; `check_code` still passes.
- The candidate release built on the Mac mini (`sha256:bf711858…`) lists the old code for these two lakes. A rebuild would list the new one and get a new digest. Nothing is packaged.

**Checks:** a new test (fails on main, passes here); builder tests 12 passed; `brains/depth/research/tools/tests` 295 passed, 12 skipped; `brains/depth` 530 passed, 14 skipped. Engineering-status digests refreshed (the source and certification digests only; the local Wind kit couldn't run here without `eccodes`, so its recorded outcomes were left as committed).

**Not changed:** switches, lanes, manifests, execution control, deploys, scores, rubrics, validation status, rules, IAM.
