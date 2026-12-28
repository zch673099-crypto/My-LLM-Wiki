import importlib.util
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import generate_manifest as manifest


SCRIPT = Path(__file__).resolve().parents[1] / "00_System" / "Scripts" / "generate_source_catalog.py"
SPEC = importlib.util.spec_from_file_location("generate_source_catalog", SCRIPT)
catalog = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(catalog)


class SourceCatalogTests(unittest.TestCase):
    def test_generated_views_reject_escape_before_read(self):
        issues = catalog.validate_registry_files({"x": {"converted_file": "../content.md"}}, {}, Path.cwd())
        self.assertEqual(issues, ["x: invalid converted path"])
        with self.assertRaises(ValueError):
            manifest.resolve_raw_file("../external/document.pdf")

    def test_manifest_reads_each_note_once_and_rejects_duplicate_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            texts = root / "03_Raw_Sources/Converted/Papers"
            texts.mkdir(parents=True)
            for name in ("a", "b"):
                (texts / f"{name}.md").write_text(f"---\nsource_id: src_{name}\n---\n", encoding="utf-8")
            page = root / "methods/topic.md"
            page.parent.mkdir()
            page.write_text("---\nsource: [a.md, b.md]\n---\n", encoding="utf8")
            with patch.multiple(manifest, PROJECT_ROOT=root, CONVERTED_PAPERS=texts), \
                    patch.object(manifest, "parse_frontmatter", wraps=manifest.parse_frontmatter) as parse:
                tracked = manifest.build_manifest()["tracked"]
                self.assertEqual(list(tracked), ["src_a", "src_b"])
                self.assertTrue(all(v["wiki_pages"] == ["methods/topic.md"] for v in tracked.values()))
                self.assertEqual(parse.call_count, 3)
                (texts / "b.md").write_bytes((texts / "a.md").read_bytes())
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    manifest.build_manifest()

    def test_registry_converted_file_must_exist(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            issues = catalog.validate_registry_files(
                {"src_a": {"converted_file": "papers/a.md"}}, {}, root
            )
            self.assertIn("converted_file missing", issues[0])

    def test_registry_file_must_be_bound_by_manifest_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "papers").mkdir()
            (root / "papers/a.md").write_text("x", encoding="utf-8")
            issues = catalog.validate_registry_files(
                {"src_a": {"converted_file": "papers/a.md"}},
                {"unrelated": {"converted_file": "papers/b.md"}},
                root,
            )
            self.assertIn("absent from manifest", issues[0])

    def test_manifest_key_shape_does_not_matter(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "papers").mkdir()
            (root / "papers/a.md").write_text("x", encoding="utf-8")
            issues = catalog.validate_registry_files(
                {"src_a": {"converted_file": "papers/a.md"}},
                {"path-key-or-source-id": {"converted_file": "papers/a.md"}},
                root,
            )
            self.assertEqual(issues, [])


if __name__ == "__main__":
    unittest.main()
