import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "00_System" / "Scripts" / "wiki_health_history.py"
SPEC = importlib.util.spec_from_file_location("wiki_health_history", SCRIPT)
health = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(health)


class WikiHealthLinkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("concepts", "methods", "synthesis", "references", "questions"):
            (self.root / name).mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def write(self, rel, text=""):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_basename_resolves_across_entire_vault(self):
        self.write("03_Raw_Sources/Converted/Papers/paper_en.md", "source")
        self.write("concepts/a.md", "[[paper_en|English]]")
        self.assertEqual(health.check_broken_links(self.root), 0)

    def test_alias_heading_block_and_image_resolve(self):
        self.write("methods/target.md", "# Target")
        self.write("assets/fig_1.png", "image")
        self.write("concepts/a.md", "[[target#Part|Alias]] [[target^claim]] ![[fig_1.png]]")
        self.assertEqual(health.check_broken_links(self.root), 0)

    def test_missing_target_is_broken(self):
        self.write("concepts/a.md", "[[does-not-exist]]")
        details = health.link_diagnostics(self.root)
        self.assertEqual(details[0]["status"], "broken")

    def test_duplicate_basename_is_ambiguous_not_broken(self):
        self.write("methods/same.md")
        self.write("references/same.md")
        self.write("concepts/a.md", "[[same]]")
        details = health.link_diagnostics(self.root)
        self.assertEqual(details[0]["status"], "ambiguous")
        self.assertEqual(health.check_broken_links(self.root), 0)

    def test_preview_only_resolves_unambiguous_note_targets(self):
        self.write("references/A.md")
        self.write("raw/A.pdf")
        original = "[[A#Sec|Alias]] ![[A]] [[../../outside]]"
        page = self.write("methods/sample.md", original)
        plan = list(health.link_plan(self.root))
        self.assertEqual([r["proposed"] for r in plan], ["[[references/A#Sec|Alias]]", None, None])
        self.assertEqual(page.read_text(), original)

    def test_index_counts_unique_and_reports_duplicates(self):
        index = self.write(
            "index.md",
            "[[concepts/a]]\n[[concepts/a|again]]\n[[methods/m]]\n",
        )
        counts = health.count_index_entries(index)
        self.assertEqual(counts["concepts"], 1)
        self.assertEqual(health.index_duplicate_entries(index), ["concepts/a"])


if __name__ == "__main__":
    unittest.main()
