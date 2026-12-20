# Russian fan-campaign translation pipeline

## Scope and references

Prepare Russian replacements for Arkham Horror LCG fan campaigns and their investigator expansions. Work from the English objects and supplied Russian artwork; preserve the IDs used to replace English objects.

This file is maintained in `SCED-tools/translation/instructions/russian-fan-campaigns.AGENTS.md` and installed locally by `SCED-tools/translation/setup-local.ps1`. Edit the canonical file and rerun setup; do not commit this installed copy to SCED-downloads. Content paths below are relative to SCED-downloads unless stated otherwise. This directory is the Russian fan-campaign pack's object directory.

See [the translation README](../README.md) in SCED-tools for setup, dependencies, Card Compare commands, validation, control placement and Steam Cloud conversion. From the installed copy, open SCED-tools/translation/README.md.

Use these completed projects as references:
- `AliceinWonderland.39916d`: cards, a PDF guide, and three scripted campaign logs.
- `HeartofDarkness.cc95ff`: cards, a PDF guide, and a scripted campaign log.
- `TheGhostsofOnigawaCampaignExpansion.c6cf48` and `TheGhostsofOnigawaInvestigatorExpansion.83a010`: campaign support objects and investigator alternate states. Russian-only extras were excluded for this project.

## 1. Identify sources and scope

- Check `library.json` for the English source. It may be under `decomposed/campaign/`, `decomposed/playercards/`, or `downloadable/`. Heart of Darkness uses a bundled downloadable JSON as its published source.
- Copy or extract the needed objects into a working area, preserving the English originals and image backups.
- Inventory cards, alternate states, guides, campaign logs, and helper objects. Include investigator expansions when requested.
- Record permitted exclusions. Textless investigator mini-cards may remain untranslated.
- Account for every supplied Russian image as used, a duplicate, a generic back, print material, or an explicitly excluded extra. Report unexplained leftovers; do not force every image into the pack.

## 2. Prepare artwork and match cards

- Use supplied WebP images where available. Standard card sizes are 750x1050 (portrait) and 1050x750 (landscape); preserve appropriate dimensions for logs and helper boards. PDFs are separate assets.
- Adapt the campaign's matching scripts. Current examples are `match_images_alice.py` / `apply_matches_alice.py` and `match_images_hod.py` / `apply_matches_hod.py` under `SCED-tools/translation/scripts/`. Both apply scripts delete and recreate their output directory and can rotate artwork. Target an isolated working copy and preserve originals, corrections and scripts before regeneration. They use `SCED_DOWNLOADS` and `SCED_RUSSIAN_ASSETS` overrides; defaults assume sibling checkouts and artwork in this pack directory.
- Filename suffixes such as `-a`, `-b`, `-1`, `-2`, and `_об` are hints only; front/back assignments can be reversed. Preserve explicit, manually verified overrides and review records when rerunning matching. Use any `manual_matches.txt` as validation evidence, not as a substitute for matching the remaining cards.
- Use the manual `compare_images` review step to confirm associations, front/back assignments, and orientation. Its current entry point is `SCED-tools/translation/compare_images/card_compare.py`, with project files and tracked review decisions under `SCED-tools/translation/projects/`. Automated similarity/OCR results assist this review; exhaustive programmatic inspection of every card's text is not required.
- Reconcile review corrections with the final JSON. Older generated match reports can lag behind manually corrected assignments.
- Use absolute `file:///D:/...` URLs for local testing. Keep referenced assets available locally. Shorten folders when the decoded absolute image path exceeds 200 characters, and update all affected references.

Preserve these generic card backs:
- `https://steamusercontent-a.akamaihd.net/ugc/2342503777940351785/F64D8EFB75A9E15446D24343DA0A6EEF5B3E43DB/`
- `https://steamusercontent-a.akamaihd.net/ugc/2342503777940352139/A2D42E7E5C43D045D72CE5CFC907E4F886C8C690/`

## 3. Preserve replacement IDs and object structure

- Read metadata from inline `GMNotes` or the file referenced by `GMNotes_path`. Preserve an existing `id`; otherwise copy `TtsZoopGuid` from that metadata into `id`.
- Replacement objects need IDs matching the English source. If a guide, log, or helper lacks an ID, add the same stable ID to both the English source and Russian replacement. Update the actual published source, including bundled downloadable JSON when applicable.
- Keep only `id` for ordinary localized cards. Retain both `id` and the matching `type` for CampaignGuide and CampaignLog objects, including errata PDFs. For cards, other gameplay metadata comes from the English object. Preserve the English source's metadata.
- Flatten ordinary card/deck/bag hierarchies into one replacement object per ID. Deduplicate equivalent copies only. Investigate differing artwork or behavior before deleting objects sharing an ID.
- Give independently keyed states their own top-level replacements, as with Alice’s three log pages. For states sharing an ID, preserve `States_path`, supporting directories, scripts and references. Sakura Sanada is the reference: its main card has both `ContainedObjects_path` and `States_path`, and its alternate state remains in a subdirectory.
- Remove only obsolete deck/bag containers after preserving their contents.
- Resolve remaining `.gmnotes` and other sidecar references after moving files; inline ID-only GMNotes are the usual final format.

## 4. Build card definitions and supporting objects

- For individual card images, set `NumWidth` and `NumHeight` to 1. Allocate unused CustomDeck indices after checking the other Russian packs, including alternate states. Set `CardID = deck index * 100`, with a matching CustomDeck key.
- Do not assign the same index to conflicting deck definitions. Preserve needed GUIDs, scale, sideways orientation, unique-back settings, alternate states, and behavior scripts.
- Translate supporting PDFs and token images where available: `CustomPDF.PDFUrl`, `CustomImage.ImageURL`, and other relevant image fields are part of the translation too.
- Put localized campaign-log scripts under `src/localization/ru/<Campaign>/` and reference them with `require("localization/ru/<Campaign>/<Module>")`. Adapt interactive control positions to the Russian log layout and verify them during in-game testing.
- Create `<Campaign>.<GUID>.json` beside its object directory. Its `ContainedObjects_path` names that directory; its sorted `ContainedObjects_order` lists top-level replacement objects exactly once. Shared-ID alternate-state files are reached through their parent, not listed separately.
- Register each campaign/investigator box in `decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC.json`. Update the existing Russian fan-campaign listing in `library.json`.

## 5. Cleanup and validation

Cleanup tools are in `SCED-tools/scripts/`:
1. `language-pack-metadata-removal.py`
2. `default-data-removal.py`
3. `sort-json-keys.py`

Inspect each tool and explicitly set its target to the intended translation before running it. Their hardcoded defaults may point to unrelated packs. Scope ID-only cleanup to cards or restore guide/log types afterward. Review the resulting changes, especially scales, scripts, states, and deck indices. Repeat cleanup only if subsequent changes require it.

Run `python translation/scripts/validate_campaigns.py` from SCED-tools with the relevant projects or `--box` arguments (see README). Review notices and verify the following before staging or testing upload:
- JSON parses; all object, state, sidecar, and script references resolve.
- English replacement-ID coverage is complete except for documented exclusions. Expected scenario/container omissions are distinguished from missing cards or support objects.
- Container ordering matches its top-level objects; duplicate IDs are equivalent copies or intentional states.
- Local asset files exist, images decode, card sizes/orientation are appropriate, and paths meet the length guideline.
- CardID/CustomDeck relationships are valid and indices do not conflict across Russian packs.
- Manual comparison results are accounted for, with unresolved issues clearly reported.
- Individual boxes and the full Russian fan-campaign pack build with TTSModManager; localized Lua is bundled and alternate states survive.
- `git diff --cached --check` passes for the prepared commit.

Use the repository's build tooling (`.vscode/process_saved_object.py` / TTSModManager for local object builds, and `build.py` for the library build). Check platform-specific executable and Lua search paths first. TTSModManager can parse sibling files: use an isolated snapshot of the intended source files when unrelated workspace files would affect validation.

Stage the translation JSON, required Lua, pack registration, library listing, and necessary English-source ID changes. Track tooling, instructions, matching records, and manual review decisions only in SCED-tools. Exclude raw artwork archives, matching caches, temporary builds, and unrelated workspace changes unless specifically requested. Keep local artwork available for testing without committing it by default. Report structural/build verification separately from manual review and in-game testing; do not claim checks that were not performed.

## 6. Testing upload with local URLs

The testing repository supports parallel TTS testing with local assets. After each relevant content change, automatically rebuild and upload the affected artifacts when ready. Verify the test destination and fresh inputs, and pass explicit filenames to `update_github_release.py --files` to avoid replacing unrelated artifacts.

Prepare the source commit with local URLs. Test assets, campaign-log controls and alternate states on the machine with local artwork before conversion.

## 7. Steam Cloud conversion and final reupload

After manual upload, follow the README mapping procedure. Run the validator with `--final --before <snapshot-directory>` to check that only local asset URLs changed. Report unresolved paths and wait for missing uploads. Rebuild, scan the built pack for local URLs, test uploaded assets in TTS and reupload affected artifacts. Keep URL conversion in a separate commit.
