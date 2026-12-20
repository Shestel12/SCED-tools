"""Read-only validation for Russian fan campaign replacements."""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from translation_paths import REPO, PACK

BOXES = {
    "alice": ("AliceinWonderland.39916d", "campaign/Alice in Wonderland"),
    "heart-of-darkness": ("HeartofDarkness.cc95ff", "downloadable/campaign/heart_of_darkness.json"),
    "onigawa": ("TheGhostsofOnigawaCampaignExpansion.c6cf48", "campaign/The Ghosts of Onigawa"),
    "onigawa-investigators": ("TheGhostsofOnigawaInvestigatorExpansion.83a010",
                               "playercards/The Ghosts of Onigawa"),
}
BACKS = {
    "https://steamusercontent-a.akamaihd.net/ugc/2342503777940351785/F64D8EFB75A9E15446D24343DA0A6EEF5B3E43DB/",
    "https://steamusercontent-a.akamaihd.net/ugc/2342503777940352139/A2D42E7E5C43D045D72CE5CFC907E4F886C8C690/",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def metadata(obj, path, root):
    raw = obj.get("GMNotes") or "{}"
    if "GMNotes_path" in obj:
        rel = obj["GMNotes_path"]
        file = root / rel
        if not file.exists():
            file = path.parent / rel
        return read(file)
    return json.loads(raw) if isinstance(raw, str) else raw


def children(obj):
    yield obj
    for child in obj.get("ContainedObjects", []) + list(obj.get("States", {}).values()):
        yield from children(child)


def source_ids(source):
    """Read published English objects, ignoring packaging and unkeyed props."""
    root = source if source.is_dir() else source.parent
    ids = {}
    for path in source.rglob("*.json") if source.is_dir() else [source]:
        for obj in children(read(path)):
            if "CardID" not in obj and obj.get("Name") not in ("Custom_PDF", "Custom_Token", "Custom_Tile"):
                continue
            notes = metadata(obj, path, root)
            key = notes.get("id") or notes.get("TtsZoopGuid")
            if key:
                states = set()
                variants = dict(obj.get("States", {}))
                for number, name in obj.get("States_path", {}).items():
                    variants[number] = read(path.parent / obj["ContainedObjects_path"] / (name + ".json"))
                for number, variant in variants.items():
                    info = metadata(variant, path, root)
                    if (info.get("id") or info.get("TtsZoopGuid")) == key:
                        states.add(number)
                previous = ids.get(key, {}).get("state_keys", set())
                ids[key] = dict(notes, state_keys=previous | states)
            elif "CardID" in obj:
                raise ValueError(f"{path}: missing English card ID on {obj.get('Nickname')}")
            elif obj.get("Name") == "Custom_PDF":
                print(f"Review unkeyed English PDF: {path.name} {obj.get('Nickname')}")
    if not ids:
        raise ValueError(f"No English IDs found in {source}")
    return ids


def urls(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower().endswith("url") and item:
                yield key, item
            else:
                yield from urls(item)
    elif isinstance(value, list):
        for item in value:
            yield from urls(item)


def check_conversion(before, after, location=""):
    """Only local asset URL values may change between snapshots."""
    if isinstance(before, dict) and isinstance(after, dict) and before.keys() == after.keys():
        for key, old in before.items():
            new = after[key]
            if key.lower().endswith("url") and str(old).lower().startswith("file:"):
                url = urlsplit(str(new))
                if url.scheme != "https" or not url.hostname or not url.path.strip("/"):
                    yield f"{location}/{key}: expected uploaded HTTPS URL"
            else:
                yield from check_conversion(old, new, f"{location}/{key}")
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for i, (old, new) in enumerate(zip(before, after)):
            yield from check_conversion(old, new, f"{location}/{i}")
    elif before != after:
        yield f"{location}: unexpected change during URL conversion"


def check_asset(field, value, final):
    url = urlsplit(value)
    if url.scheme == "file":
        if final:
            raise ValueError(f"remaining local URL {value}")
        path = Path(re.sub(r"^/([A-Za-z]:/)", r"\1", unquote(url.path)))
        if not path.is_absolute() or not path.is_file():
            raise ValueError(f"missing local asset {path}")
        if len(str(path)) > 200:
            raise ValueError(f"path exceeds 200 characters: {path}")
        if field.lower() != "pdfurl":
            from PIL import Image
            with Image.open(path) as image:
                image.load()
                if field in ("FaceURL", "BackURL") and image.size not in ((750, 1050), (1050, 750)):
                    print(f"Review nonstandard dimensions {image.size}: {path.name}")
    elif url.scheme not in ("https", "http") or not url.hostname:
        raise ValueError(f"invalid asset URL {value}")


def other_decks(skip):
    """Index only registered Russian boxes, skipping ignored working folders."""
    decks = defaultdict(list)
    for manifest in PACK.parent.parent.glob("Russian*/*.json"):
        data = read(manifest)
        if "ContainedObjects_path" not in data:
            continue
        folder = manifest.parent / data["ContainedObjects_path"]
        for name in data.get("ContainedObjects_order", []):
            if folder / name in skip:
                continue
            for path in [folder / (name + ".json"), *(folder / name).rglob("*.json")]:
                if path.is_file():
                    for index, deck in read(path).get("CustomDeck", {}).items():
                        decks[index].append((path, deck))
    return decks


def validate(box, source, decks, args):
    directory = PACK / box
    manifest = PACK / (box + ".json")
    root = read(manifest)
    paths = set(directory.rglob("*.json"))
    top = sorted(p.stem for p in paths if p.parent == directory)
    errors = []
    if read(PACK.with_name(PACK.name + ".json"))["ContainedObjects_order"].count(box) != 1:
        errors.append("pack registration missing or duplicated")
    if root.get("ContainedObjects_path") != box or root.get("ContainedObjects_order") != top:
        errors.append("incorrect box path or ordering")
    expected = source_ids(source)
    seen = set()
    states = set()
    local = set()
    for path in sorted(paths):
        try:
            obj = read(path)
            notes = metadata(obj, path, PACK)
            key = notes.get("id")
            if not key or key not in expected:
                raise ValueError(f"unknown replacement ID {key}")
            if path.parent == directory:
                if key in seen:
                    errors.append(f"{path.name}: duplicate ID {key}")
                seen.add(key)
                if set(obj.get("States_path", {})) != expected[key]["state_keys"]:
                    errors.append(f"{path.name}: alternate states differ from English source")
            kind = expected[key].get("type")
            if kind in ("CampaignGuide", "CampaignLog") and notes.get("type") != kind:
                errors.append(f"{path.name}: missing or incorrect type {kind}")
            for state in obj.get("States_path", {}).values():
                target = path.parent / obj["ContainedObjects_path"] / (state + ".json")
                if target not in paths or target in states:
                    errors.append(f"{path.name}: missing or repeated state {state}")
                elif metadata(read(target), target, PACK).get("id") != key:
                    errors.append(f"{path.name}: nested state ID differs from parent")
                states.add(target)
            for module in re.findall(r'require\(["\x27]([^"\x27]+)', obj.get("LuaScript", "")):
                if not any((base / (module + ".ttslua")).is_file()
                           for base in (REPO / "src", REPO / "SCED/src")):
                    errors.append(f"{path.name}: missing Lua module {module}")
            if kind == "CampaignLog" and not (obj.get("LuaScript") and obj.get("CustomImage", {}).get("ImageURL")):
                errors.append(f"{path.name}: missing log script or image")
            if kind == "CampaignGuide" and not obj.get("CustomPDF", {}).get("PDFUrl"):
                errors.append(f"{path.name}: missing PDF")
            if obj.get("Name") in ("Card", "CardCustom") or "CardID" in obj:
                index, slot = divmod(obj["CardID"], 100)
                deck = obj["CustomDeck"][str(index)]
                if slot or len(obj["CustomDeck"]) != 1 or (deck["NumWidth"], deck["NumHeight"]) != (1, 1):
                    errors.append(f"{path.name}: invalid single-card layout")
                if not deck.get("FaceURL") or not deck.get("BackURL") or deck["FaceURL"] in BACKS:
                    errors.append(f"{path.name}: invalid face or back")
                for other, definition in decks[str(index)]:
                    if definition != deck:
                        errors.append(f"{path.name}: deck {index} conflicts with {other}")
                decks[str(index)].append((path, deck))
            for field, value in urls(obj):
                check_asset(field, value, args.final)
                if value.lower().startswith("file:"):
                    local.add(value)
        except (ValueError, KeyError, OSError, TypeError) as exc:
            errors.append(f"{path.name}: {exc}")
    for path in paths - states:
        if path.parent != directory:
            errors.append(f"unreferenced nested object {path.name}")
    missing = expected.keys() - seen
    minis = {key for key in missing if key.endswith("-m")}
    for key in sorted(missing - minis - set(args.exclude)):
        errors.append(f"missing replacement {key}")
    print(f"{box}: {len(seen)} IDs, {len(states)} states, {len(local)} local assets, "
          f"{len(minis)} omitted mini IDs, {len(errors)} errors")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="*", help=", ".join(BOXES))
    parser.add_argument("--box", action="append", default=[], metavar="BOX=SOURCE",
                        help="custom box and English directory or bundled JSON relative to SCED-downloads")
    parser.add_argument("--exclude", action="append", default=[], help="permitted missing English ID")
    parser.add_argument("--final", action="store_true", help="reject remaining local URLs")
    parser.add_argument("--before", type=Path, help="local-path pack directory for conversion comparison")
    args = parser.parse_args()
    selected = {}
    for name in args.projects or ([] if args.box else BOXES):
        if name not in BOXES:
            parser.error(f"unknown project {name}")
        box, source = BOXES[name]
        selected[box] = REPO / ("" if source.startswith("downloadable/") else "decomposed") / source
    for spec in args.box:
        box, sep, source = spec.partition("=")
        if not sep or not box or not source:
            parser.error("expected BOX=SOURCE")
        selected[box] = REPO / source
    decks = other_decks({PACK / name for name in selected})
    errors = []
    for box, source in selected.items():
        errors.extend(validate(box, source, decks, args))
        if args.before:
            def files(base):
                return {p.relative_to(base) for p in (base / box).rglob("*.json")} | {Path(box + ".json")}
            old, new = files(args.before), files(PACK)
            if old != new:
                errors.append(f"{box}: JSON file set changed during conversion")
            for rel in old & new:
                errors.extend(check_conversion(read(args.before / rel), read(PACK / rel), str(rel)))
    for error in errors:
        print("ERROR:", error)
    return int(bool(errors))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, ImportError) as exc:
        sys.exit(f"Validation failed: {exc}")
