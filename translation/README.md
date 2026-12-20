# Translation workspace

Versioned tooling and review decisions for Russian fan campaigns. Game JSON, runtime Lua, and pack/library metadata remain in SCED-downloads. Nothing in this folder needs to be copied into a content feature branch except the locally excluded instruction file.

## Layout and history

- `instructions/russian-fan-campaigns.AGENTS.md`: authoritative workflow; edit this copy.
- `setup-local.ps1`: installs instructions and checkout-local exclusions in SCED-downloads. It refuses to overwrite unrecognized local edits and shows their diff.
- `compare_images/`: Card Compare application and its modules.
- `scripts/`: Alice/Heart of Darkness matchers and application scripts, generic image extraction, portable path helpers.
- `projects/`: comparison settings, reviewed match records, and `review.json`. Onigawa's campaign and investigator projects intentionally share the existing review file.
- Ignored caches and `russian_originals/` backups stay beside their project. `.local/` holds migration recovery copies and machine-only files.

Commit tooling and human review decisions here, then push to your SCED-tools fork for off-machine backup. Do not commit artwork, image caches, generated reports, or temporary builds. Keep original artwork in separate backed-up storage; Git does not back up ignored assets.

## Setup

The default layout is sibling `SCED-tools` and `SCED-downloads` checkouts. From SCED-tools:

```powershell
python -m venv translation/.venv
translation/.venv/Scripts/python.exe -m pip install -r translation/requirements.txt
./translation/setup-local.ps1
```

The matcher scripts additionally need Tesseract installed on the system. `TESSERACT_CMD` overrides its executable path. Native-window mode optionally needs `pywebview`; ordinary browser mode does not.

For a nonstandard content checkout, pass `-DownloadsRoot <path>` to setup and set `SCED_DOWNLOADS` for the matching scripts. `SCED_RUSSIAN_ASSETS` overrides the artwork root (default: the Russian fan-campaign pack directory). Keep artwork paths stable during local testing. Completed projects use Steam Cloud URLs.

Comparison project paths are relative to their project file. For machine-specific locations, create an ignored sibling override, e.g. `card_compare.project.local.json`, containing any of `russian_cards`, `english_cards`, `russian_images`, and `english_cache`. These fields override the tracked project file; relative values resolve from its directory.

## Review

```powershell
translation/.venv/Scripts/python.exe translation/compare_images/card_compare.py translation/projects/alice/card_compare.project.json
translation/.venv/Scripts/python.exe translation/compare_images/card_compare.py translation/projects/heart-of-darkness/card_compare.project.json
translation/.venv/Scripts/python.exe translation/compare_images/card_compare.py translation/projects/onigawa/card_compare.project.json
translation/.venv/Scripts/python.exe translation/compare_images/card_compare.py translation/projects/onigawa/card_compare_investigators.project.json
```

Use `--export` for a text issue report, `--export-pdf` for a PDF, and `--download` to fetch missing English images. Review decisions are saved immediately to the project's tracked `review.json`. Report exports and downloaded assets are ignored.

## Matching and application

Run `scripts/match_images_alice.py` or `scripts/match_images_hod.py` to regenerate matching candidates. Outputs live under the respective tools project, not SCED-downloads. Portable match records use `${SCED_DOWNLOADS}`, `${SCED_RUSSIAN_ASSETS}`, and `${TRANSLATION}` prefixes; `translation_paths.py` expands them when applying results.

The migrated match records are historical candidates: final manual corrections are represented by the current game JSON and review records. In particular, the Cheshire Cat sides and Heart of Darkness corrections postdate some matching output. Do not blindly reapply old candidates over completed translations. Inspect the application script, preserve a backup, reconcile manual corrections, and review the resulting content diff. Both apply scripts delete and recreate their output directory, overwrite card definitions with local URLs and may rotate local artwork; they were not run during this migration. Preserve `russian_originals/` because repeated rotation relies on those originals.

For generic extraction, explicitly set `SCED_EXTRACT_SOURCE` and `SCED_EXTRACT_OUTPUT`, then run `scripts/extract_images.py`.

## Running validation

Run from SCED-tools with the environment above. The default selection covers Alice, Heart of Darkness and both Onigawa expansions. Use project names to narrow it, or supply one or more custom boxes. A custom source is the English decomposed directory (including its root JSON) or a published bundled JSON, relative to SCED-downloads. Use the same checkout for the English source and localized objects.

```powershell
python translation/scripts/validate_campaigns.py
python translation/scripts/validate_campaigns.py --final
python translation/scripts/validate_campaigns.py onigawa onigawa-investigators --final
python translation/scripts/validate_campaigns.py --box "AliceinWonderland.39916d=decomposed/campaign/Alice in Wonderland"
```

The command reads files without modifying game content. Exit code zero means the automated checks passed. Review notices separately. Local mode accepts mixed URLs, decodes local images with Pillow, checks file existence and the 200-character limit, and reports unusual card dimensions. Onigawa's sacrifice display is a board. Final mode rejects local asset URLs. Remote URLs are checked syntactically only.

The validator compares keyed English cards, PDFs, tiles and tokens with top-level replacements. It reads inline/sidecar metadata, checks registration, ordering, state references, log/guide fields, direct Lua modules and conflicting deck definitions across registered Russian packs. Missing IDs ending in `-m` are counted as minis. Inspect the English inventory for unkeyed objects such as Alice's Additional Rules PDF. Document any other approved omission and pass `--exclude ID` once per ID. A pass does not verify translation quality, artwork orientation, all unkeyed props, or in-game behavior. Build the pack separately.

## Placing campaign-log controls

Use SCED-downloads' `src/localization/ru/AliceInWonderland/CampaignLog1.ttslua` for mixed controls and `CampaignLog2.ttslua` for multiline fields. Keep the shared CampaignLogLibrary import. Work in the token's local coordinates. Measure two widely separated marks on each image axis and place corresponding test controls in TTS to obtain their local coordinates. For a pixel column u, interpolate `x = x1 + (u-u1)*(x2-x1)/(u2-u1)`. Apply the same formula to pixel row v and local z. This also handles a reversed axis. Keep the tested height y. Use checkbox and counter centers, then calibrate the text field anchor separately using the first row. Adjust size, rows, width and font size. Verify the first and last control of each group and persistence after saving and reloading.

## Converting local assets and uploading

1. Save a copy of the selected box directories and adjacent box JSON files outside the content checkout before conversion. Keep the same layout under a snapshot directory.
2. After manual Steam Cloud upload, inspect `scripts/steamcloud-export-from-CloudInfo.py` in SCED-tools. Set its BSON_PATH locally for the active Steam account and run it to export `tts_cloud_info.json`. Keep account-specific paths and exports local.
3. Map each decoded absolute source path to the corresponding uploaded URL. Use the actual upload folder, name and size to identify candidates. Repeated names such as `001-card-a.webp` are common. Verify ambiguous matches against the uploaded artwork or a confirmed upload mapping. Leave unresolved paths in place and report them.
4. Replace only matching local URL values, including token images, PDFs and alternate states. Run `python translation/scripts/validate_campaigns.py --final --before "D:\snapshots\Russian-FanCampaigns.RussianFC"` with the same project selection. This compares parsed box JSON and permits only local URL values to become HTTPS URLs. It catches changed generic backs and changed object data. Review the Git diff for other files.
5. Rebuild the full pack and check the built JSON for remaining `file:///` references. Confirm the uploaded images, guides and log controls in TTS. For test releases, run the uploader from SCED-downloads with explicit filenames, e.g. `python update_github_release.py --files russian_fan_campaigns.json library.json` when both changed. Verify the destination, tag and source files first. The uploader checks `.build` before `downloadable/campaign` and the checkout root, so stale files can shadow the intended versions. Verify every requested file was uploaded.

## Updating instructions and preparing commits

1. Edit the canonical instructions in this repository and rerun setup. If the installed copy has unrecognized edits, merge them into the canonical file before retrying.
2. Commit scripts, project settings, matching data, and review decisions in SCED-tools. Push the tools branch to your fork.
3. In SCED-downloads, stage only the intended game content and supporting runtime files. `.git/info/exclude` keeps local instructions and artwork/work folders out of ordinary `git add` operations; force-add can bypass exclusions.
4. Follow the canonical workflow for testing uploads with local URLs and the separate Steam Cloud URL-conversion commit.

The setup exclusions are local and must be installed again for a new checkout/worktree. No Git hooks or global Git settings are modified.
