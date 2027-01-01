# Fish P1: can outside fish records name the fish in a lake? (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner request 2027-01-01 (Sector_Ops #51, comment 8275940703), row 6.
- **Scope:** development for PB-FISH-1 P1, common carp mainly. Stopped before a test. It validates nothing, and P1 is still not met.
- **Data:** Water Quality Portal (WQP) fish records and USGS NAS carp records, both on registered hosts, plus the survey readings already saved.
- **Result:** outside records since 2000 name carp at 57 development lakes where the approved list doesn't. They can't yet prove precision: NAS confirms 7 of 42 WQP lakes, at most 6 of them independently.
- **Better check, too scarce:** against surveys that list every species, records agree at 4 of 5 lakes that don't share a source. Such surveys were found for 21 of 74 lakes searched in LIST-3.
- **Sealed lakes:** 319 lakes were set aside by hash (split sha256 `be67159b21a4f1c9409fb1cf136c3f1c1185f72438673ca2ae08b3d24fa445d3`). No NAS result was computed for them.
- **Review:** a separate agent recomputed the figures. Its 11 findings and two later wording points are fixed. The most serious: 10 NAS lakes rested only on a road atlas and are now left out.
- **Checks:** closeout check 0 findings. The research home check still reports 320 older findings, none on this study. `data-check` lists existing path findings; this change touches no code or data path.
- **Unchanged:** code, settings, scores, rubrics, validation status, readiness boxes, the approved lake list, Firebase and everything users see.
- **Data kept (private):** research home `fish-brain/research/presence-wqp-2027-01-01/`; closeout `fish-brain/closeouts/2027-01-01-presence-wqp-dev.md`.
- **Waiting on Michael:** whether a WQP fish sample since 2000 counts the same as one official survey. If yes, the next step is a locked two-reader check on 33 sealed lakes, for common carp only.
