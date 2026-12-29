# Depth against dated satellite images: plan and scoring tool (2026-12-29)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

- **Result:** a draft test plan with pass marks, the scoring tool and tests on made-up data. No image or level was downloaded and nothing was scored.
- **Plan:** `docs/brains/depth/DEPTH_DATED_IMAGE_1_PLAN.md`. Exact rules: `brains/depth/research/tools/depth_research/records/DEPTH-DATED-IMAGE-1.protocol.json`.
- **Tool:** `dated_image.py` (choose, download, measure, score) and `dated_image_sim.py` in `brains/depth/research/tools/depth_research/`.
- **Simulation:** with the expected errors, an exact Depth passes 99% of runs. Ratings from other lakes, or 0.4 to 0.5 times the rating, pass 0%. Weak spots are in the plan. The error sizes are assumptions.
- **Read:** ratings, outlines and level files already on the mini, #51 comments, and two web searches on satellite water-mapping errors.
- **Self-review fixes:** a check for bad images could have thrown out images of very dry lakes; a network fault could have changed which images were used; easy pairs could have hidden misses (C1b added).
- **Blocked on:** Michael's yes to the download, Microsoft's terms and robots.txt, registering both hosts (CG-3.2-6), independent review, and the anchor on #51.
- **Unchanged:** Depth's runtime, scores, validation status, field bar, DEPTH-VAL-001 (open), Firebase and everything users see.
- **Found, not fixed:** in `stage_area_curves.json`, Philpott Lake VA has a pool area of about 3 acres instead of about 2,880, a unit fault. Its shares are not affected. It is not in this test.
- **Closeout:** `depth/closeouts/2026-12-29-depth-dated-image-plan.md` in the research home.
