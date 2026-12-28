import tempfile
import unittest
from pathlib import Path

import fitz

import sys

sys.path.insert(0, "00_System/Scripts")
import visual_contact_sheet as vcs


class TestVisualContactSheet(unittest.TestCase):
    def test_parse_page_spec_supports_ranges_and_dedup(self):
        self.assertEqual([2, 5, 6, 7], vcs.parse_page_spec("2,5-7,6"))

    def test_parse_page_spec_rejects_invalid_ranges(self):
        for value in ("", "0", "4-2", "1-x", "1,,2"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                vcs.parse_page_spec(value)

    def test_expand_adjacent_pages_is_bounded_and_sorted(self):
        self.assertEqual(
            [1, 2, 3, 4, 5], vcs.expand_adjacent_pages([2, 4], 1, 5)
        )
        with self.assertRaises(ValueError):
            vcs.expand_adjacent_pages([6], 0, 5)

    def test_build_page_contact_sheet(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pdf = root / "paper.pdf"
            document = fitz.open()
            for number in range(1, 4):
                page = document.new_page(width=300, height=400)
                page.insert_text((40, 60), f"SOURCE PAGE {number}", fontsize=18)
            document.save(pdf)
            document.close()

            output = root / "pages.png"
            result = vcs.build_page_contact_sheet(
                pdf, [2], output, adjacent=1, columns=2
            )
            self.assertEqual([1, 2, 3], result["pages"])
            self.assertTrue(output.is_file())
            pixmap = fitz.Pixmap(str(output))
            self.assertEqual(840, pixmap.width)
            self.assertEqual(1140, pixmap.height)

    def test_build_image_contact_sheet_uses_stable_order(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for name, color in (("fig_10.png", 0xFFFFFF), ("fig_02.png", 0xCCCCCC)):
                pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 120, 80), False)
                pixmap.clear_with(color)
                pixmap.save(root / name)

            output = root / "crops.png"
            paths = vcs.collect_images(root, "fig_*.png")
            result = vcs.build_image_contact_sheet(paths, output, columns=2)
            self.assertEqual(["fig_02.png", "fig_10.png"], result["images"])
            self.assertTrue(output.is_file())
            pixmap = fitz.Pixmap(str(output))
            self.assertEqual(840, pixmap.width)
            self.assertEqual(340, pixmap.height)


if __name__ == "__main__":
    unittest.main()
