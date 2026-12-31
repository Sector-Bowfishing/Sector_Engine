# Vegetation: why three lakes fail, and the USGS river map

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

Branch `claude/vegetation-lakes-and-river-map-2026-12-30` from `2662438a`. Follows Michael's answers, recorded in [Sector_Ops comment 8245309880](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8245309880). Figures and limits: amendment A13 of the [test plan](../../../brains/vegetation/research/tools/vegetation_research/records/VEGETATION_VALIDATION_PREREGISTRATION.md).

**Records only. No sealed test was run and no fresh lake was opened.** No code, runtime, score, gate, validation status or switch changed.

1. **Birch** fails on beds the survey calls sparse. **Ann** fails partly on side ponds inside the USGS outline, and Chisago possibly so; the rest are mostly faint cells beside mapped beds.
2. With both scoring repairs and a research detector (not v0.3), all 15 judged used lakes pass under the unchanged marks. One setting lower gives 14 of 15. The figure is optimistic, and setting sparse beds aside needs Michael's decision.
3. **The 2020 river map was not obtained.** Every official route either refused or had no file. The routes are listed in `vegetation/sources/umrs-2020/PROVENANCE.md` in the research home.

## Things to know
* The reading agent requested the DOI address although `doi.org/robots.txt` answers 404. Only the redirect was read.
* It then opened one `data.usgs.gov` page, whose robots.txt is also missing (404, normally read as no restriction). The page answered 403 and was not tried again.
* The state's download host (`resources.gisdata.mn.gov`) bars automated reads, so its lake outlines were not used.

Working scripts and outputs: `three.py`, `geom.py`, `arms.py`, `fixes.py` and `margins.py` in `vegetation/analysis/preseason-2026-12-30/`.

## Changes after the independent review of PR 429
The reviewer reproduced every figure and asked for wording and disclosure fixes: other detector settings shown, the density label's share of the misses, pools 1 to 3 moved to the right group (the development pools stay the same), the source of the `Sv` definition, weaker evidence for Chisago, and repair 1 marked as an after-the-fact change too. All are made.

## Checks
Certification kit re-run with unchanged outcomes; `build_engineering_status.py --check` OK. Standing memory checks: NOT_APPLICABLE, no runtime, release, deployment or data-access file changed.

Closeout: `vegetation/closeouts/2026-12-30-vegetation-three-lakes.md` in the research home.
