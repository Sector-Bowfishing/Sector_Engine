# Depth in feet: where the 1.13 ft came from (development only), 2026-12-30

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Status: development on lakes already used. No test was registered or run, and no unseen image was read.** Validation status is unchanged and `DEPTH-VAL-001` stays OPEN. Request: Sector_Ops #51 comment 8243854019.

## Cause of the 1.13 ft

DEPTH-DATED-IMAGE-2 took the dry share seen in the image, looked it up in the operator's elevation-area rating, and compared the resulting feet with the gauge. The gauge level was the truth; no bed depth was measured.

- **Small share errors become large feet errors.** The median counted pair loses 2.6% of its area per foot, so 0.5 ft needs the share right to about 1.3 points. The average share error was 2.9 points.
- **The images miss about the first foot of exposed shore.** With a middle level left out, a straight line between the levels around it is wrong in the same direction at most lakes (average -0.86 ft).

## What was tried (saved images, development lakes only)

33 lakes have saved images: 6 development and 27 counted. The counted lakes are now seen and can only be used for development.

| Check | Result |
|---|---|
| Curve built from half of a lake's images, scored on the other half (18 lakes) | Share error 0.018, against 0.039 for the rating. Feet error 1.08, against 1.19 |
| Middle level left out, straight line (16 lakes, 21 pairs) | 0.98 ft |
| The same, with one shared "missed shore" number fitted on the other lakes | **0.46 ft, 95% range 0.33 to 0.61**. Worst lake Okatibbee MS, 1.19 |
| The same, with the old water rule / the producer's land classes | 0.57 / 0.63 ft |
| The same, "nearest calibrated level" guess | 2.86 ft |

**This does not clearly beat 0.5 ft**, because the range reaches 0.61. It is also optimistic: about 20 water rules and several curve shapes were compared on these same lakes, and only the shared number was held out by lake.

## A trap for the next plan

Holding out images but keeping others at the same level gives 0.26 ft. That is not evidence: guessing the nearest calibrated level gives 0.23 ft, because the saved images sit within 0.5 ft of 0, 3, 6 and 10 ft. The next plan must score levels that were not used for calibration, and must beat that guess.

## Next (written 2026-12-30; what followed is in the [attempt 3 plan](../../brains/depth/DEPTH_OWN_CURVE_1_PLAN.md))

1. Images of already-used lakes at about 1.5, 4.5 and 8 ft below pool, to develop on levels in between. **Michael approved this download** (up to 45 GB, #51 comment 8244113862).
2. If the held-out error is then clearly under 0.5 ft: a power check, a locked plan on unseen lakes, one counted run. From stored levels, 13 unseen rated lakes (23 pairs) have enough dates when calibrating on 2017-2021 and scoring 2022-2026, before any cloud losses. (Later: 23 lakes and 74 pairs once unrated lakes with a settled datum are counted.) That is thin against the minimum of 10 lakes and 20 pairs, so unrated gauged lakes may be needed.

A curve built this way would be a new Depth knowledge release, which needs Michael's approval. A pass would not cover the current release.

Scripts and outputs: `depth/analysis/feet-conversion-2026-12-30/` in the research home. No runtime code, score, rubric, tolerance or live setting changed.

Contains modified Copernicus Sentinel data 2017-2026.
