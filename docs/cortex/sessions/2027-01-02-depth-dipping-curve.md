# Depth's own-curve release: a curve that dips gives no answer (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. The pin in CLAUDE.md is 12f9635; the briefing warns about the difference.

**Result:** Depth now gives no answer for a lake whose curve says it gets wetter as the water drops. Today that is only Lake Martin AL, so the candidate release covers 16 lakes instead of 17. Nothing is packaged, approved, switched on or deployed, and no readiness box moves.

**Request:** item 3 of [Michael's engineering request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8300623092). The [build record](2027-01-02-depth-own-curve-release-build.md) left this open for the engineering work.

## The rule

A lake gets no curve if any known level reads a smaller dry share than the known level above it. The code is `OWN_CURVE_DIPS`. It is one check in `own_curve.check_curve`, which both the offline builder and the runtime reader use, so a release that still holds such a curve is refused when it is read too.

- **Why refuse the lake:** a falling lake can't get wetter, so at least one of its levels is wrong, and the curve doesn't say which. A likely cause is in the [attempt-3 record](2027-01-01-depth-own-curve-1-result.md): the pool images are from May to August and the 1.5 ft ones from April, September and October. Michael's request says a lake Depth can't read gets no answer.
- **Why not clip to zero, as before:** that hides the contradiction and still answers from the same curve.
- **Why no margin for small dips:** any margin would be a number picked after seeing the results. Two levels that read the same are still accepted.

**This rule was made after the attempt-3 result was known, and it has not been tested.** It removes the lake with the worst test error (1.50 ft). So:

- The measured result stays 0.40 ft over 17 lakes and 45 pairs, with Lake Martin in it. No figure without it is claimed here.
- The protocol, the result record and the pinned measuring code are unchanged.
- It can only take answers away.
- The release file lists it under `rulesAddedAfterTheTest`, apart from the test's own rules.

## Checks

- Three new tests fail without the rule and pass with it. A fourth checks that a flat stretch is accepted.
- `brains/depth`: 534 passed, 14 skipped (530 and 14 before). `jobs/brain-orchestrator`: 450 passed. `tools/architecture`: 197 passed.
- Certification: every suite passes. In a first run, with other heavy jobs going, Sector Intelligence's P02 failed once. It passed alone, on this branch and on main, and in the full re-run that is recorded. The cause of that one failure was not traced.
- Trial release `.2`, built twice with network access blocked: byte-identical. Against `.1`, the other 16 lakes' curves and candidate records are identical. Lake Martin moves to the refused list, and Broken Bow and Kerr get the corrected code from [#452](https://github.com/Sector-Bowfishing/Sector_Engine/pull/452).
- Made-up lake levels through the real reader: no errors, and Lake Martin gets no dry share from either release. Real lake levels were not used.
- `ops-check`: 0 findings. `data-check`, `mission-audit` and `research-check --repo` report findings in files this change doesn't touch.

Standing memory checks, for this change only: no new file, network or machine path is read at run time; the packaged release and its digest are unchanged; an own-curve release is still dry-run only and unapproved.

## Still open before this release can be adopted

- 9 of the 16 lakes lose their curve if one year's images are removed (the build record lists them; Lake Martin was the tenth).
- Allegheny PA has no known level between about 2 and 12 ft down.
- Packaging needs its own reviewed change, and approving the release needs Michael.

**Not changed:** switches, lanes, manifests, execution control, deploys, scores, rubrics, validation status, rules, IAM.
