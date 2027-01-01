# Fish: do the Lake Erie plant maps match the tracked buffalo? (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner requests 2027-01-01 (Sector_Ops #51, comments 8275940703 and 8285530039). Start note: 8289879802.
- **Scope:** compare USGS Lake Erie plant maps and surveys with the sites of the receivers that positioned smallmouth buffalo and grass carp. No fish position or detection was downloaded or opened. Nothing was tested or validated.
- **Result:** a possible lead, not a usable one yet. Mapped plants lie beside the fish-positioning receivers in the lower Sandusky River, Ohio, mostly emergent. The newest map is August 2018 and the fish data are 2022-2023. The release's file description names grass carp only, so it is not confirmed that buffalo positions are in it.
- **Searches:** the ScienceBase searches that timed out earlier now worked and gave no gar, bowfin, drum or bighead carp tracking with plant data. Zenodo timed out again.
- **Checks:** closeout check 0 findings. `data-check` and the research home check list existing findings only; this change touches no code or data path.
- **Review:** a separate agent recomputed the numbers. Its four must-fix items are fixed; it re-read the corrected report and found it clean.
- **Unchanged:** code, settings, rules, approved Fish knowledge, scores, rubrics, validation status, readiness boxes, contracts, Firebase and everything users see.
- **Data kept (private):** research home `fish-brain/research/erie-plant-map-overlap-2027-01-01/`; closeout `fish-brain/closeouts/2027-01-01-erie-plant-map-overlap.md`.
- **Waiting on Michael:** whether `sciencebase.usgs.gov`, which serves the positions file, may be added to the registered download sources. Only `www.sciencebase.gov` is registered.
