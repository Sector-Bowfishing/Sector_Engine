# Depth against dated satellite images: plan and scoring tool (2026-12-29)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

- **Result:** a draft test plan with pass marks (DEPTH-DATED-IMAGE-2), the scoring tool and tests on made-up data. No image or level was downloaded and nothing was scored.
- **Plan:** `docs/brains/depth/DEPTH_DATED_IMAGE_2_PLAN.md`. Exact rules: `brains/depth/research/tools/depth_research/records/DEPTH-DATED-IMAGE-2.protocol.json`.
- **Tool:** `dated_image.py` (choose, download, measure, score) and `dated_image_sim.py` in `brains/depth/research/tools/depth_research/`.
- **Test size:** 27 lakes and 38 lake-and-depth pairs. About 10 GB to download, stopped at 20 GB.
- **Simulation:** with the expected errors, an exact Depth passes 99% of runs. Ratings from other lakes, or 0.4 to 0.5 times the rating, pass 0%. Weak spots are in the plan. The error sizes are assumptions.
- **Read:** ratings, outlines and level files already on the mini, #51 comments, records of earlier Sentinel-2 use, Vegetation's stored images from this bucket (to check how dark values are stored; no lake's dry share was worked out), and two web searches on satellite water-mapping errors.

## Change of source

DEPTH-DATED-IMAGE-1 (Landsat, two Microsoft hosts) was replaced before it was anchored or run. Its image addresses need a signed token, which RS-19 may count as a credential. DEPTH-DATED-IMAGE-2 uses the open Sentinel-2 bucket only. The marks, the counted lakes and the lake exclusions are the same. The growth limits are the same distances, now written in metres.

## Reviews

- **First independent review (`48e9a319`): not clean, 3 blocking findings.** All fixed: 11 lakes from an earlier satellite comparison left out, redirects never followed, the byte limit enforced across restarts.
- **Second independent review (`354b235f`): not clean, 1 blocking finding.** All its points are addressed:
  - A transfer that died part-way was not counted. The full request now stays counted unless the reply arrives whole.
  - The plan now says what happens at the limit: the download stops and the test stays unscored.
  - The image reader may open GeoTIFF files only, so a file can't send it to another host.
  - The record said every scoring and safety rule had a test. That was not true: 11 rules could be removed without a test failing. They now have tests.
- **Third independent review (`d22ae95c`): not clean, 1 blocking finding.** All its points are addressed:
  - The files store very dark values as 1, not 0, so water that was dark in both bands counted as dry ground. I confirmed the 1 in 579 stored images: 71 million water pixels, none at 0. Values of 1 or less are now the floor: with both bands there, the pixel counts as not seen. A 0 still means no data, and only 0 counts in the missing-band check.
  - A lake now needs only the tiles its shoreline needs. Before, the growth margin added tiles at 5 lakes and would have cost them dates. The margin is cut short there, and the plan says where.
  - Two part-scenes of one tile and date are now joined.
  - The manifest records each scene's processing baseline and offset flag, and each date dropped for a missing tile or cloud.
  - Each set is downloaded once per protocol, recorded in the run ledger, and only that set can be scored.
  - The plan discloses the unchecked offset assumption and the risk that bright dry lakebed is read as cloud.
  - The seven rules that could still be removed unnoticed now have tests.
- **What the tests cover now:** I broke 128 named rules one at a time and every break makes a test fail. Two of them are caught only by the tests that need rasterio. This is a list of named rules, not proof that every line is covered.
- **Not covered in CI:** four tests that open real image files need rasterio, which CI does not have. I ran them with the system Python (rasterio 1.4.3), a small stand-in for pytest and a local web server. All four pass.
- **Fourth independent review (`53e3e2a9`): clean.** Changed after it, at the reviewer's request:
  - Protocol and plan wording: the 3,000 m measurement is cut at Beaver, Sam Rayburn and Tuttle Creek; a short-wave 0 is accepted as water; dry ground dark in both bands would make the dry share too small.
  - One new test: a download can't start in a folder that already exists.
  - This record, and the certification record.
  - No scoring code, pass mark, lake or limit changed.

## Still open

- **Blocked on:** Michael's yes to the download, the Cortex entry for the host (CG-3.2-7), its terms and robots.txt, registration, and the anchor on #51.
- **Not verified:** the tool has never contacted the real bucket. The half-size green copy, tile coverage and image counts come from records and formulas.
- **Unchanged:** Depth's runtime, scores, validation status, field bar, DEPTH-VAL-001 (open), Firebase and everything users see.
- **Found, not fixed:** in `stage_area_curves.json`, Philpott Lake VA has a pool area of about 3 acres instead of about 2,880, a unit fault. Its shares are not affected. It is not in this test.
- **Closeout:** `depth/closeouts/2026-12-29-depth-dated-image-plan.md` in the research home.
