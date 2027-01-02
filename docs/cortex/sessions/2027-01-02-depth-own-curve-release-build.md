# Depth's own-curve release: built on the Mac mini (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Result:** the candidate release is built. 17 lakes have a curve, and they are the same 17 the attempt-3 test scored. The other 14 are refused, each with a reason. It is kept in the research home, outside this repository. Nothing is packaged, approved, switched on or deployed, and no readiness box moves.

**Request:** step 1 of the [next steps for Depth](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8301987657), under [Michael's request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8300623092).

| | |
|---|---|
| Release id | `depth-knowledge-own-curve-candidate-2027-01-02.1` |
| Release digest | `sha256:bf711858f1bf724fe62c1005f53b2a24b283341b2882761e9378141f5b6c96aa` |
| Built by | `brains/depth/research/tools/depth_research/own_curve_release.py` at `85b40987` |
| Built from | the images attempt 3 kept (image manifest sha256 `2f985484…`), with network access blocked |
| Approval | `NOT_RECORDED` |

## Lakes with a curve (17)

Allegheny PA, Arkabutla MS, Bay Springs MS, Berlin OH, Bowman-Haley ND, Canyon TX, Chatfield CO, Dale Hollow TN, DeGray AR, Fern Ridge OR, Harlan County NE, Buchanan TX, Lake Fork TX, Martin AL, Ouachita AR, Stockton MO, Tiber MT. None is a pilot lake.

## Lakes refused (14)

| Reason code | Lakes |
|---|---|
| `OWN_CURVE_SHORE_TOO_STEEP` | Canyon Ferry MT, Isabella CA, Jennings Randolph MD, Pend Oreille ID, Wanaque NJ |
| `OWN_CURVE_TOO_FEW_KNOWN_LEVELS` | Broken Bow OK, Kerr NC, Ashtabula ND, Travis TX, Raystown PA, Salamonie IN |
| `OWN_CURVE_TOO_FEW_POOL_IMAGES` | Center Hill TN, Cumberland KY |
| `OWN_CURVE_TOO_LITTLE_OPEN_WATER` | Great Sacandaga NY |

Three reasons differ from the test record (Broken Bow, Kerr and Jennings Randolph). The release uses every year's images, while the test left out the year being read.

## Settle these before adopting it

The builder applied the test's rules unchanged, so these three lakes passed them. Refusing any of them would be a new rule made after seeing results.

- **Lake Martin AL:** the curve reads slightly wetter at 1.45 ft down than at pool (dry share -0.0049), which can't be right. `own_curve.check_curve` accepts a curve that dips like this. `zones.effective_zones` then clips the share to 0. Its test error was 1.50 ft, the worst of the 17.
- **Allegheny PA:** no known level between 1.98 and 11.66 ft, and only one image at 1.98 ft. Its test error was 1.22 ft.
- **Arkabutla MS:** the dry share near 1.6 ft is 0.126 with every year's images and 0.339 without the 2018 ones, and the 6 ft level rests on one image. Its test error was low (0.19 ft on average over 3 pairs).

At the other lakes that could be compared, leaving out a year moves the curve by 0.03 of the pool surface or less. Allegheny could not be compared: no test curve there left out a year that changed it.

## Checks run

- A second build was byte-identical.
- Builder tests: 11 passed. Depth suite: 235 passed, 2 skipped.
- Offline dry runs through the real reader, with made-up lake levels from 1 ft above pool to 15 ft below: no errors and no negative share. At 8 ft below pool only the 8 lakes with a deeper known level give a dry share; at 15 ft none does. **Real lake levels were not used.**
- `research-check`: closeout 0 findings; the research home shows the same 320 older findings before and after. `worktree-check` was run and no worktree was created or removed.

This is not a new test. It adds no evidence that the method works, and Depth's validation status is unchanged.

**Changed here:** this record only. **Closeout** (in the research home): `depth/closeouts/2027-01-02-depth-own-curve-release-build.md`.

Contains modified Copernicus Sentinel data 2017–2026.
