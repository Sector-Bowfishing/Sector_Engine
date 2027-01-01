# Wind risky-night flag: why it caught less live (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner request 2027-01-01 (Sector_Ops #51, comment 8275940703), row 7.
- **Scope:** exploratory, on forecasts and wind reports already scored. Nothing downloaded; home-lake H2 data not opened. It validates nothing.
- **Result:** not settled. Counting and method do not explain the drop from 46.3% to 35.6% caught. Time of year alone does not either: over the same five weeks, the older forecast version (NBM v4.x) caught 66% in 2024 and 55% in 2025.
- **Chance:** the pre-set test was met as written (7.7% of 35-night windows on v4.x were as low), by summer windows only. A later, unplanned check of cool-season windows found none as low. The interval for the drop only narrowly excludes zero (1 to 20 points).
- **Suspect, not proven:** at the same forecast speed NBM v5.0 flags fewer cases (12 to 13.5 mph: 47% against 62% in the same months). That did not lower the share caught in May to October, so it does not by itself explain the live drop.
- **Plan:** sha256 `024e64c2e8bce1a42dfb4b8a206a5f44e7039e816d9586aecfc4f25c8b64a1a9`, posted in #51 comment 8278646010 before any number. Follow-up checks were added after the first results and are labelled so.
- **Review:** a separate agent recomputed the main figures with its own code and got the same results.
- **Checks:** closeout check 0 findings. The research home check still reports older findings, none on this study.
- **Unchanged:** code, settings, scores, rubrics, validation status, readiness boxes, Firebase and everything users see. The flag stays off.
- **Data kept:** research home `wind-brain/research/pw15-why-lower-2027-01-01/`; closeout `wind-brain/closeouts/2027-01-01-pw15-why-lower.md`.
- **Next:** a new locked plan for a wider flag, tested on v5.0 cold-season data that no Wind study has read.
