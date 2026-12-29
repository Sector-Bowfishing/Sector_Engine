# Depth against dated satellite images: plan and scoring tool (2026-12-29)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

- **Result:** a draft test plan with pass marks, the scoring tool and tests on made-up data. No image or level was downloaded and nothing was scored.
- **Plan:** `docs/brains/depth/DEPTH_DATED_IMAGE_1_PLAN.md`. Exact rules: `brains/depth/research/tools/depth_research/records/DEPTH-DATED-IMAGE-1.protocol.json`.
- **Tool:** `dated_image.py` (choose, download, measure, score) and `dated_image_sim.py` in `brains/depth/research/tools/depth_research/`.
- **Test size:** 27 lakes and 38 lake-and-depth pairs.
- **Simulation:** with the expected errors, an exact Depth passes 99.6% of runs. Ratings from other lakes, or 0.4 to 0.5 times the rating, pass 0%. Weak spots are in the plan. The error sizes are assumptions.
- **Read:** ratings, outlines and level files already on the mini, #51 comments, and two web searches on satellite water-mapping errors.
- **Independent review of `48e9a319`: not clean, 3 blocking findings, fixed on the same branch.**
  - The plan wrongly said no satellite value of a counted lake had been compared with a rating or area change. Three counted lakes were in such a comparison (commit `4f84041d`); all 11 of its lakes are now excluded.
  - Image reads followed redirects. All traffic now uses one connection that never does.
  - The 10 GB limit was not enforced, and a fault restarted a lake from zero. Bytes are now counted across restarts, and saved images are reused.
  - Also fixed: a test for each scoring and safety rule (57 deliberate breaks, all caught), a faulty token reply no longer drops an image, exact fault rules, the growth-limit change disclosed, image addresses and times recorded.
- **Self-review fixes:** a check for bad images could have thrown out images of very dry lakes; a network fault could have changed which images were used; easy pairs could have hidden misses (C1b added).
- **Blocked on:** Michael's yes to the download, Microsoft's terms and robots.txt, registering both hosts (CG-3.2-7, which also asks whether the access token rules the host out), independent review, and the anchor on #51.
- **Unchanged:** Depth's runtime, scores, validation status, field bar, DEPTH-VAL-001 (open), Firebase and everything users see.
- **Found, not fixed:** in `stage_area_curves.json`, Philpott Lake VA has a pool area of about 3 acres instead of about 2,880, a unit fault. Its shares are not affected. It is not in this test.
- **Closeout:** `depth/closeouts/2026-12-29-depth-dated-image-plan.md` in the research home.
