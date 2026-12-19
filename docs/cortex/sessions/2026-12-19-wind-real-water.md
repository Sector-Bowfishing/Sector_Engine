# Wind: real-water check of "hardest hit" and "out of the wind" — Session Record (BLOCKED, not scored)

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Branch: research/wind-real-water-2026-12-19 (from research/wind-shelter-robustness-2026-12-19 at 5045d837) · Host: Mac mini · Date: 2026-12-19
```
- **Request (Michael, chat):** check both answers against past public shore and buoy wind and wave records; plan and pass marks before any data; Wind H2
  sealed; no USGS requests; no sector-brain Firebase reads; nothing live changed; result on Sector_Ops #51.
- **Status: no result.** No wind or wave value from the new records has been read.
- **Done:** plan (sha256 68acd209…2a34), tool, 18 synthetic tests, two source registrations, commit f7194f16. Protocol WIND-RW-2026-12-19 anchored on #51
  (comment 7874404791) before the fetch. A separate agent reviewed the plan and tool twice (7 must-fix groups, then 1); all fixed. The last fixes
  (Test 3 reference, redirect rule) are tested but had no third review.
- **Metadata seen before the plan:** the NDBC station list and file index already held in `water-temperature/`. An online lookup of the same was declined
  before the plan existed.
- **Blocker:** GSHHG returned 404 at `/mgg/shorelines/data/gshhg/latest/gshhg-shp-2.3.7.zip` on `www.ngdc.noaa.gov`. The ledger has the fetch as
  ABORTED_BEFORE_RESULT, which may be retried. Cause of the declined lookups: `.claude/settings.json` denies `Bash(curl:*)`. Not changed.
- **Lookup (Michael, chat: "Allow the lookup"), done in the built-in browser:** `www.ngdc.noaa.gov/mgg/shorelines/` now redirects to NOAA archive accession
  **0304143** on `www.ncei.noaa.gov` (the plan allows a redirect to a `noaa.gov` host). The landing, accession, details and download pages all returned
  503; the landing page was tried again after 15 minutes. The file's address there is still unknown.
- **To resume:** correct `SHORE` in `tools/research/wind_real_water.py` (the plan names the file, version and host, not the path, so its sha256 is unchanged), or put the zip in
  `wind-brain/research/real-water-2026-12-19/raw/`; run `fetch`, then `score`. Then: result report, manifest entry, closeout, post on #51.
- **Local data:** that `raw/` folder holds `station_table.txt` and `stdmet_index.html` only (RECONSTRUCTABLE, www.ndbc.noaa.gov). Not yet in the manifest.
- **Worktree:** this branch's worktree is registered ACTIVE and kept for the resume.
- **Not changed:** runtime, physics, score, rubric, GAPS, switches, releases, live settings.
