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

For a nonstandard content checkout, pass `-DownloadsRoot <path>` to setup and set `SCED_DOWNLOADS` for the matching scripts. `SCED_RUSSIAN_ASSETS` overrides the artwork root (default: the Russian fan-campaign pack directory). Do not move artwork merely to reorganize tools: card JSON currently contains absolute local URLs.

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

The migrated match records are historical candidates: final manual corrections are represented by the current game JSON and review records. In particular, the Cheshire Cat sides and Heart of Darkness corrections postdate some matching output. Do not blindly reapply old candidates over completed translations. Inspect the application script, preserve a backup, reconcile manual corrections, and review the resulting content diff. Application scripts write content and may rotate local artwork; they were not run during this migration. Preserve `russian_originals/` because repeated rotation relies on those originals.

For generic extraction, explicitly set `SCED_EXTRACT_SOURCE` and `SCED_EXTRACT_OUTPUT`, then run `scripts/extract_images.py`.

## Updating instructions and preparing commits

1. Edit the canonical instructions in this repository and rerun setup. If the installed copy has unrecognized edits, merge them into the canonical file before retrying.
2. Commit scripts, project settings, matching data, and review decisions in SCED-tools. Push the tools branch to your fork.
3. In SCED-downloads, stage only the intended game content and supporting runtime files. `.git/info/exclude` keeps local instructions and artwork/work folders out of ordinary `git add` operations; force-add can bypass exclusions.
4. Follow the canonical workflow for testing uploads with local URLs and the separate Steam Cloud URL-conversion commit.

The setup exclusions are local and must be installed again for a new checkout/worktree. No Git hooks or global Git settings are modified.
