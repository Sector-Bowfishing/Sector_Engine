# Fish: which bowfishing fish use water plants, and when? (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner request 2027-01-01 10:26 CT (Sector_Ops #51, comment 8285530039): which fish use plants belongs to Fish; where plants are belongs to Vegetation.
- **Scope:** Fish research on data already held (published studies in the Fish files, USGS LTRM fish survey). Nothing was downloaded. Vegetation's work was not touched.
- **Test:** FISH-PLANTS-FYKE-1, locked on #51 (comment 8286596922, plan sha256 `909adbdb25ec992d9091299424275f735c7a3828ab50c5d4628b7c64bcf145b5`) before any net catch was read, then run once. It asks whether net catches repeat what daytime electrofishing showed.
- **Result:** bowfin were caught more often near plants: SUPPORTED. Common carp, expected to be fewer, were more: CONTRADICTED. Smallmouth buffalo, bigmouth buffalo and a stronger late-season bowfin effect: NOT SHOWN.
- **Meaning:** the two methods disagree on carp, so neither alone shows where carp are. Earlier day-electrofishing plant results for carp and buffalo should not be used alone as location evidence.
- **Limits:** catches within 100 m of plants, not proof of attraction. Upper Mississippi, mid-June to October. Not spring, not night alone, not Southern reservoirs. The bowfin effect depends heavily on one pool.
- **Review:** a separate agent checked the plan before the lock (five disclosure fixes) and recomputed all five claims from the raw file afterwards; all matched. Its nine wording fixes are in.
- **Checks:** closeout check and research home check run; results are in the pull request.
- **Contract or ownership:** no change made or needed for this work.
- **Unchanged:** code, settings, rules, scores, rubrics, validation status, readiness boxes, Firebase and everything users see.
- **Data kept (private):** research home `fish-brain/research/vegetation-use-2027-01-01/`; closeout `fish-brain/closeouts/2027-01-01-vegetation-use.md`.
- **Next:** tagged-fish tracking with plant maps for carp and buffalo, ideally in a Southern reservoir.
