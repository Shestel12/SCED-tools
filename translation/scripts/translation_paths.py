"""Portable locations and match-record serialization for translation utilities."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("SCED_DOWNLOADS", str(ROOT.parent.parent / "SCED-downloads"))).resolve()
PACK = REPO / "decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC"
ASSETS = Path(os.environ.get("SCED_RUSSIAN_ASSETS", str(PACK))).resolve()
TESSERACT = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

def project(name):
    return str(ROOT / "projects" / name)

def transform(value, expand=False):
    if isinstance(value, dict):
        return {k: transform(v, expand) for k, v in value.items()}
    if isinstance(value, list):
        return [transform(v, expand) for v in value]
    if not isinstance(value, str):
        return value
    roots = [("${TRANSLATION}", ROOT), ("${SCED_RUSSIAN_ASSETS}", ASSETS), ("${SCED_DOWNLOADS}", REPO)]
    if expand:
        for token, root in roots:
            if value == token or value.startswith(token + "/"):
                return str(root / value[len(token):].lstrip("/"))
    else:
        normalized = value.replace("\\", "/")
        for token, root in roots:
            prefix = root.as_posix()
            if normalized.lower() == prefix.lower() or normalized.lower().startswith(prefix.lower() + "/"):
                return token + normalized[len(prefix):]
    return value

def load_matches(path):
    return transform(json.loads(Path(path).read_text(encoding="utf-8")), expand=True)

def save_matches(path, records):
    Path(path).write_text(json.dumps(transform(records), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
