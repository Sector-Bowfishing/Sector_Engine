# Water Temp: can a lake's own readings correct the night model? (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner request 2027-01-01 (Sector_Ops #51, comment 8275940703), row 3.
- **Scope:** development on lakes that earlier tests had already used. It validates nothing. Round 1's results on these waters, including a favourable look at a similar correction, were known before the plan was written.
- **Method:** correct the averaged night model (M3) at a lake from one three-night visit per season, and score only nights more than 21 days from any visit. Plan and code hashes were posted before the run (comment 8282829180).
- **Result:** failed. Mean change over 17 waters -0.164 C (95% interval -0.397 to -0.008), but without Walker Lake -0.063 C (-0.160 to 0.008), which misses the plan's second mark. The typical lake did not change (median error 1.43 C before and after). Three waters gave 96% of the gain.
- **One follow-up rule,** correcting only when visits agree and the offset is at least 1 C, missed the same mark. It was designed after seeing the first result, on the same waters. No more rules will be tried on these waters.
- **Limits:** the readings came from the same sensor at the same hours, so this is a best case. Most records are about one year or less.
- **Review:** a separate agent wrote its own version. Both rules miss the second mark in 20 of 20 random seeds. It found no leakage or code bug.
- **Checks:** closeout check 0 findings. The research home check reports no finding on this study.
- **Unchanged:** code, settings, scores, rubrics, validation status, readiness boxes, Firebase and everything users see.
- **Data kept (private):** research home `water-temperature/research/wt-night-3-2027-01-01/`; closeout `water-temperature/closeouts/2027-01-01-wt-night-3-dev.md`.
- **Waiting on Michael:** permission for the helper's session to reach the USGS and Open-Meteo download hosts (asked in comment 8277843468). Any future test on unused lakes would need it; neither correction rule here justifies one.
