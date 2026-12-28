import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import fitz


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "00_System" / "Scripts" / "reextract_two_column_pdf.py"
SPEC = importlib.util.spec_from_file_location("reextract_two_column_pdf", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class TwoColumnExtractionTests(unittest.TestCase):
    def _make_pdf(self, path: Path) -> None:
        document = fitz.open()
        for page_number in range(2):
            page = document.new_page(width=600, height=800)
            page.insert_text((210, 35), "JOURNAL HEADER")
            if page_number == 0:
                page.insert_text((230, 105), "FULL WIDTH TITLE")
            page.insert_textbox(fitz.Rect(50, 130, 280, 300), f"Left column page {page_number + 1}")
            page.insert_textbox(fitz.Rect(320, 130, 550, 300), f"Right column page {page_number + 1}")
            page.insert_text((295, 770), str(page_number + 1))
        document.save(path)
        document.close()

    def test_orders_full_width_then_left_then_right(self):
        with tempfile.TemporaryDirectory() as temp:
            pdf = Path(temp) / "paper.pdf"
            self._make_pdf(pdf)
            body, stats = MODULE.extract_markdown(pdf)
            self.assertLess(body.index("FULL WIDTH TITLE"), body.index("Left column page 1"))
            self.assertLess(body.index("Left column page 1"), body.index("Right column page 1"))
            self.assertLess(body.index("Right column page 1"), body.index("Left column page 2"))
            self.assertEqual(stats["pages"], 2)

    def test_removes_repeated_header_and_page_numbers(self):
        with tempfile.TemporaryDirectory() as temp:
            pdf = Path(temp) / "paper.pdf"
            self._make_pdf(pdf)
            body, stats = MODULE.extract_markdown(pdf)
            self.assertNotIn("JOURNAL HEADER", body)
            self.assertNotRegex(body, r"(?m)^1$")
            self.assertGreaterEqual(stats["removed_noise_blocks"], 4)

    def test_frontmatter_keeps_identity_and_updates_tool(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pdf = root / "paper.pdf"
            source = root / "source.md"
            self._make_pdf(pdf)
            source.write_text(
                "---\nsource_id: src_test\nconversion_tool: old\n"
                "conversion_status: checked\nconversion_quality: B\n"
                "original_hash: old\n---\n\nold body\n",
                encoding="utf-8",
            )
            frontmatter = MODULE._updated_frontmatter(source, pdf)
            self.assertIn("source_id: src_test", frontmatter)
            self.assertIn("conversion_tool: pymupdf_two_column", frontmatter)
            self.assertIn("conversion_status: unchecked", frontmatter)
            self.assertIn(f"original_hash: {MODULE._sha256(pdf)}", frontmatter)

    def test_atomic_write_replaces_complete_file(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "target.md"
            target.write_text("old", encoding="utf-8")
            MODULE.atomic_write(target, "new\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "new\n")

    def test_reference_year_is_not_a_heading(self):
        self.assertFalse(MODULE._looks_like_heading("1979. Cooley, R. L."))
        self.assertFalse(
            MODULE._looks_like_heading("2 Methods", in_references=True)
        )

    def test_formula_prefix_is_not_a_heading(self):
        self.assertFalse(
            MODULE._looks_like_heading(
                "1 Ca 21(x, m)#21$g T(xua k)Cv 21[z 2 F(a k)]"
            )
        )

    def test_numbered_headings_remain_separate_inside_one_block(self):
        cleaned = MODULE._clean_lines(
            "2. Background\n"
            "2.1. Inversion and Well-Posedness\n"
            "Inverse problems use observations to estimate parameters.\n"
            "The formulation may be ill-posed."
        )
        self.assertEqual(
            cleaned.splitlines(),
            [
                "2. Background",
                "2.1. Inversion and Well-Posedness",
                (
                    "Inverse problems use observations to estimate parameters. "
                    "The formulation may be ill-posed."
                ),
            ],
        )
        self.assertTrue(MODULE._looks_like_heading(cleaned.splitlines()[0]))
        self.assertTrue(MODULE._looks_like_heading(cleaned.splitlines()[1]))

    def test_unicode_heading_and_short_continuation(self):
        self.assertTrue(
            MODULE._looks_like_heading("5.3. Identiﬁability and Experimental Design")
        )
        self.assertTrue(MODULE._looks_like_heading_continuation("Inverse Problem"))
        self.assertFalse(
            MODULE._looks_like_heading_continuation(
                "Our functional approach requires a stochastic parameterization."
            )
        )


if __name__ == "__main__":
    unittest.main()
