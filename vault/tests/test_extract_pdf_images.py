import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, "00_System/Scripts")
import extract_pdf_images as epi


class TestCaptionCrossCheck(unittest.TestCase):
    def test_successful_caption_check_returns_zero(self):
        td = Path(tempfile.mkdtemp())
        try:
            pdf = td / "paper.pdf"
            pdf.write_bytes(b"%PDF-pretend")
            captions = td / "captions.md"
            captions.write_text("Figure 1. Caption.\n", encoding="utf-8")
            out = td / "images"
            argv = [
                "extract_pdf_images.py",
                "--input", str(pdf),
                "--output-dir", str(out),
                "--auto-figures",
                "--figure-count", "1",
                "--captions-file", str(captions),
            ]
            result = {"success": True, "saved": [(1, "Fig_01.png", 4096)]}
            buf = io.StringIO()
            with patch.object(sys, "argv", argv), \
                    patch.object(epi, "extract_images", return_value=result), \
                    redirect_stdout(buf):
                self.assertEqual(0, epi.main())
            self.assertIn("Caption cross-check: OK", buf.getvalue())
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)

    def test_caption_mismatch_returns_two(self):
        td = Path(tempfile.mkdtemp())
        try:
            pdf = td / "paper.pdf"
            pdf.write_bytes(b"%PDF-pretend")
            captions = td / "captions.md"
            captions.write_text("Figure 1. Caption.\nFigure 2. Caption.\n", encoding="utf-8")
            out = td / "images"
            argv = [
                "extract_pdf_images.py",
                "--input", str(pdf),
                "--output-dir", str(out),
                "--auto-figures",
                "--figure-count", "2",
                "--captions-file", str(captions),
                "--json",
            ]
            result = {"success": True, "saved": [(1, "Fig_01.png", 4096)]}
            with patch.object(sys, "argv", argv), \
                    patch.object(epi, "extract_images", return_value=result):
                self.assertEqual(2, epi.main())
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
