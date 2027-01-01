# Water Clarity: do the 8 test lakes lack recent readings? (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner request 2027-01-01 (Sector_Ops #51, comment 8275940703), row 5, round 2. Start note: comment 8285192955.
- **Scope:** a coverage check on data already seen. It validates nothing.
- **Result, coverage:** the H1 shadow job's station list leaves out many stations inside the lakes. At five lakes the main cause is that it takes only stations labelled lake or reservoir, and agencies label many main-channel stations as river. Hartwell and Kentucky Lake have other causes. With all stations inside each outline, H1 would answer for 2027 at 8 of 8 entries in the warm season (5 now) and 4 of 8 in the cool season (2 now).
- **Result, accuracy:** on 143 already-seen days from 2023 to 2026 at Guntersville, Wheeler, Wilson and Pickwick, H1 got the right band 51% of the time; always saying "3-6 ft" got 55%. It was never more than one band off. These are only 13 lake-years, so this shows that H1 is not proven better there, not that it is worse.
- **Corrections to round 1** (comment 8280894222): Wheeler and Pickwick do have cool-season readings in the last 10 years, and the newest warm readings are from 2023 at Barkley and 2022 at Kentucky Lake (EPA visit). The Florida test result is unaffected.
- **Fresh pull:** Water Quality Portal, about 1 MB. Nothing was added at these lakes since the 31 October 2026 snapshot.
- **Blocked:** a lookup of other names for water clarity was refused by the session's permissions and not tried another way.
- **Review:** a separate agent recomputed the main figures with its own code. The H1 tables and accuracy shares matched; it corrected the fresh-pull finding and the count of stations outside the outlines. Its eight required fixes are applied to the private report, and it checked the revised text.
- **Unchanged:** code, the running shadow job and its station list, settings, scores, rubrics, validation status, readiness boxes, Firebase, the frozen 2027 test and everything users see.
- **Data kept (private):** research home `water-clarity/research/home-lake-coverage-2027-01-01/`; closeout `water-clarity/closeouts/2027-01-01-home-lake-coverage.md`.
- **Waiting on Michael:** whether H1 goes into the hidden Brain, and where; whether the shadow job may use the corrected station list.
