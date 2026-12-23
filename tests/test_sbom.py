import unittest
from pathlib import Path

from scripts.validate_sbom import validate

ROOT = Path(__file__).resolve().parents[1]


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.7",
            "components": [{"name": "example"}],
        }

    def test_valid_inventory(self):
        self.assertEqual(validate(self.doc), 1)

    def test_wrong_root(self):
        with self.assertRaises(ValueError):
            validate([])

    def test_wrong_format(self):
        with self.assertRaises(ValueError):
            validate(dict(self.doc, bomFormat="other"))

    def test_bad_version(self):
        for version in (None, " ", 1.7):
            with self.subTest(version=version), self.assertRaises(ValueError):
                validate(dict(self.doc, specVersion=version))

    def test_missing_components(self):
        del self.doc["components"]
        with self.assertRaises(ValueError):
            validate(self.doc)

    def test_invalid_inventory(self):
        for entries in ([], {}, "package", None):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                validate(dict(self.doc, components=entries))

    def test_bad_second_component(self):
        for item in (None, {}, {"name": " "}, {"name": 123}):
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, r"components\[1\]"):
                validate(dict(self.doc, components=[{"name": "good"}, item]))

    def test_shared_check_before_upload_and_push(self):
        for workflow in ("ci.yml", "validate-container.yml"):
            with self.subTest(workflow=workflow):
                text = (ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8")
                command = "run: python3 scripts/validate_sbom.py sbom.cdx.json"
                self.assertEqual(text.count(command), 1)
                check = text.index(command)
                self.assertLess(text.index("- name: Generate CycloneDX SBOM"), check)
                self.assertLess(check, text.index("uses: actions/upload-artifact@"))
                if workflow == "ci.yml":
                    self.assertLess(check, text.index("- name: Push Docker image"))
