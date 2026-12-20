import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_campaigns import BACKS, check_asset, check_conversion


class ConversionTests(unittest.TestCase):
    def test_only_local_urls_may_change(self):
        old = {"States": [{"FaceURL": "file:///D:/a.webp", "BackURL": next(iter(BACKS))}]}
        card = dict(old["States"][0], FaceURL="https://example.org/a")
        new = {"States": [card]}
        self.assertEqual(list(check_conversion(old, new)), [])
        card["BackURL"] = "https://example.org/wrong"
        self.assertTrue(list(check_conversion(old, new)))
        self.assertTrue(list(check_conversion(old, {"States": []})))

    def test_unconverted_url_fails_both_final_checks(self):
        obj = {"PDFUrl": "file:///D:/guide.pdf"}
        self.assertTrue(list(check_conversion(obj, obj)))
        with self.assertRaisesRegex(ValueError, "remaining local"):
            check_asset("PDFUrl", obj["PDFUrl"], True)

    def test_local_asset_must_exist(self):
        with self.assertRaisesRegex(ValueError, "missing local"):
            check_asset("FaceURL", Path(__file__).with_suffix(".missing").as_uri(), False)
