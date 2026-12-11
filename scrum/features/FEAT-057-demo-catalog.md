# FEAT-057: Demo catalog

**Status:** Review · **Sprint:** 2 · **Points:** 3 · **Branch:** `feature/FEAT-057-demo-catalog`
**Specification section:** none (gap): every later feature needs real files to play, read, rate and recommend

## User story

As the team, we want a catalog of real videos and PDFs, so that players, feedback and recommenders can be built
and shown on realistic content.

## Acceptance criteria

- [x] One run gives 24 published items, each with a valid file (16 videos, 8 PDFs)
- [x] A second run adds nothing
- [x] Every video plays and seeks in Chrome; every PDF parses (`pdfinfo`) and keeps French accents
- [x] Every item has topics, a category, a level and a transcript; English (18) and French (6)
- [x] No sample entry without a file remains
- [x] All checks pass

## Result

- `scripts/demo/catalog.json`: the 24 items, covering the 8 categories and the 12 topics
- `scripts/demo-catalog.sh`: PDFs written by `scripts/demo/build.py` (standard library only), videos rendered
  by FFmpeg (`jrottenberg/ffmpeg:7.1-ubuntu2404`, pinned by digest): 640×360 H.264 and AAC, `faststart`,
  10 to 40 s, title, level and language, a progress bar and the elapsed time on screen
- Loaded through the admin API as `admin@example.com`, so every file passes the FEAT-009 checks; total 5.3 MB
- Each description ends with "Demo content generated for this project."
- `python -m app.seed` creates accounts only again; the 11 sample entries of FEAT-008 and their test are gone
- `scripts/check.sh` now lints and type-checks the demo script (11 checks)

**Choice agreed before "go":** generated content rather than downloaded openly licensed files: small, offline,
reproducible, no licence to track.

**Scope beyond the backlog item, agreed before "go":** removing the FEAT-008 sample entries; FFmpeg as a
script-only tool.

## Tests

Live: two runs (24 added, then 0); database and storage compared (24 rows, 24 files, all referenced); every video
probed (H.264 640×360, AAC, expected duration), played and seeked in Chrome; frames at 12 s and 14 s checked by eye;
every PDF checked with `pdfinfo` and `pdftotext`. A run takes about 25 seconds, as videos are rendered each time.

**Commit message:** `feat(catalog): add generated demo catalog of videos and pdfs (FEAT-057)`
