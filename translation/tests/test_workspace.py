import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "compare_images"))
import translation_paths as paths
from cardcompare.project import Project

class WorkspaceTests(unittest.TestCase):
    def test_match_paths_round_trip(self):
        data = {"ru_face": str(paths.ASSETS / "alice/c/test.webp"),
                "cache": str(ROOT / "projects/alice/english/test.jpg"),
                "url": "https://example.org/card.webp", "nick": "Card"}
        encoded = paths.transform(data)
        self.assertTrue(encoded["ru_face"].startswith("${SCED_RUSSIAN_ASSETS}/"))
        self.assertTrue(encoded["cache"].startswith("${TRANSLATION}/"))
        self.assertEqual(data, paths.transform(encoded, expand=True))

    def test_project_override_does_not_modify_tracked_configuration(self):
        (ROOT / ".local").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as folder:
            p = Path(folder) / "card_compare.project.json"
            data = {"title": "Test", "russian_cards": "ru", "english_cards": "en",
                    "russian_images": "images", "english_cache": "cache"}
            p.write_text(json.dumps(data), encoding="utf-8")
            p.with_suffix(".local.json").write_text(json.dumps({"russian_images": "custom"}), encoding="utf-8")
            project = Project.load(p)
            self.assertEqual(project.russian_images, p.parent / "custom")
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), data)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 needed")
    def test_setup_idempotence_and_local_edit_protection(self):
        (ROOT / ".local").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as folder:
            repo = Path(folder)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            command = ["pwsh", "-NoProfile", "-File", str(ROOT / "setup-local.ps1"), "-DownloadsRoot", str(repo)]
            subprocess.run(command, check=True, capture_output=True)
            exclude = repo / ".git/info/exclude"
            before = exclude.read_bytes()
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(before, exclude.read_bytes())
            target = repo / "decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/AGENTS.md"
            self.assertEqual(target.read_bytes(), (ROOT / "instructions/russian-fan-campaigns.AGENTS.md").read_bytes())
            target.write_text("Unmerged local edit\n", encoding="utf-8")
            result = subprocess.run(command, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(target.read_text(encoding="utf-8"), "Unmerged local edit\n")
            ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "--", str(target)], capture_output=True)
            self.assertEqual(ignored.returncode, 0)

if __name__ == "__main__":
    unittest.main()
