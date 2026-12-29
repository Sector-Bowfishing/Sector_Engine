# Depth's image source registered (2026-12-29)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**The one image host that DEPTH-DATED-IMAGE-2 needs is now in `tools/research/sources.json`.** Nothing was downloaded, and no rule, mark or lake in the protocol changed.

- **Host:** `sentinel-cogs.s3.us-west-2.amazonaws.com`, entry `sentinel-2-l2a-cogs`, with `openData: true`. Cortex 3.2.1 allows it (CG-3.2-7, now marked resolved).
- **Terms, account, payment and robots.txt:** recorded in Cortex, `projects/sector/shared/references/open-data-host-sentinel-cogs-2026-12-29.md`.
- **Credit line:** it needs the year. The reviewed protocol leaves the year out, and its licence text says the terms are still to be recorded. The file stays as reviewed, so the download manifest will carry that older wording. Any published result must use the line with the year.
- **Download approval:** Michael's comment on Sector_Ops #51, 8195667424. At most 20 GB, and all of it on the DevSSD, temporary files included. The tool does not enforce the disk, so `--images`, `--out` and `TMPDIR` must point under `/Volumes/DevSSD/`.

**Order from here:** merge, post the protocol's anchor comment on #51, development lakes, the fault check, then the counted lakes once.
