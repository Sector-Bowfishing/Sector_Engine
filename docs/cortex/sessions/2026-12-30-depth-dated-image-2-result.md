# Depth against dated satellite images: result (DEPTH-DATED-IMAGE-2), 2026-12-30

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Result: INCONCLUSIVE. It is not a pass and not a fail.** One counted run: 26 lakes, 36 lake-and-depth pairs. Depth's validation status is unchanged and `DEPTH-VAL-001` stays OPEN.

| Mark | Needed | Got | |
|---|---|---|---|
| C1: pairs within 0.13 | at least 90% | 100% (36 of 36) | met |
| C1b: the same, on pairs where either share is above 0.13 | at least 90% | 100% (10 of 10) | met |
| C2: average share error | below both guesses | 0.029; "typical other lake" 0.038, "nothing dry" 0.086 | met |
| C3: average error as depth | 0.5 ft or less | 1.13 ft | **missed** |

C1, C1b and C2 alone would be PASS_SHARE_ONLY. Two registered checks turned that into INCONCLUSIVE:

1. **The image producer's own water map gives FAIL.** On it, 35 of 36 pairs are within 0.13, but only 8 of 9 (89%) of the pairs that count for C1b, against 90% needed. The miss is Weiss AL at 3 ft: 0.18 rated, 0.04 seen.
2. **Depth's lead over the "typical other lake" guess is thin.** It beats both guesses in 84% of lake resamples; 95% was needed.

The other three check runs (growth limits of 1,500 and 4,500 m, and without flagged lakes) each gave PASS_SHARE_ONLY. No lake was flagged for its pool area.

## What it means

- **At 3 to 6 ft below pool, Depth's dry shares fit these images on the main method.** The first test (DEPTH-SAT-SHARE-1) had 24 of 29 points within the same limit. That FAIL stands.
- **It doesn't show that Depth knows more than a typical lake does.** Counted after the run, Depth was the closer of the two at 22 of 36 pairs.
- **It is no support for depth in feet.** The error is over twice the limit, and the frozen field bar needs measured depths.
- **It says nothing about 10 ft at these lakes beyond one pair**, West Point GA.

## Development lakes (never counted)

GO: no registered fault. The first test's five misses: **mostly the method**, on the main measurement. Three points could be measured again (Enid at 6 ft, Grenada at 6 and 10 ft), and all three misses disappeared. The other two (Enid and Sardis at 10 ft) did not have enough images.

That answer is not firm. The three growth checks give "unclear", and the producer's water map gives "not the method". The change of satellite could also explain it.

## How it ran

- **Trail:** anchor [8196724842](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8196724842), development start 8199597375, counted start 8210031694, counted result 8210047825. Protocol sha256 `cc87fbcb…e0819`; code `24d8ef27` for both steps. The ledger audit has no findings.
- **Download:** 374 images kept (80 development, 294 counted), 7.8 of the approved 20 GB by the tool's own count, everything on the DevSSD, temporary files included. Approval: 8195667424.
- **Two pairs could not be scored:** Lake Milton OH and Shenango River Lake PA at 6 ft had one good image each, and two are needed. That also drops Lake Milton.
- **Three listed images do not exist on the host.** Shenango's folders for 2022-07-28, 2024-08-16 and 2024-08-21 answer 404. The protocol refuses an image after three failed runs, and that is what happened. Other images were used.
- **Outside the tool:** a small script restarted the registered command after network faults and stopped when an image had failed twice, unless the host itself said the file was missing. To check that, I sent about 40 headers-only requests to the same host. They carry no image data and are not in the byte count. No counted image or share was opened before `evaluate`.
- **After the run:** the check-run details above were recomputed from the stored measurements with the same code. The 22 of 36 figure was not registered.

## Limits

- These lakes and dates are used up. A later test on them can't be called fresh.
- Only 10 pairs could miss by the size of their share, so 36 of 36 is weaker than it looks.
- The known limits in [the plan](../../brains/depth/DEPTH_DATED_IMAGE_2_PLAN.md) still apply: hidden shallow water under plants, bright lakebed read as cloud, and the cut-off margins at Beaver, Sam Rayburn and Tuttle Creek.

**Changed here:** two result records, the `DEPTH-VAL-001` evidence list, the plan's status line and this record. No runtime code, knowledge release, tolerance, score, rubric, validation status or live setting.

**Closeout** (in the research home): `depth/closeouts/2026-12-30-depth-dated-image-2.md`.

Contains modified Copernicus Sentinel data 2017–2026.
