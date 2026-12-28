#!/usr/bin/env python3
"""Build compact visual-review contact sheets with PyMuPDF only.

The output is a review aid, not evidence and not a publication asset. Use the
``pages`` command to map figure captions to source PDF pages, then use the
``images`` command to review all candidate crops in one pass.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

try:
    import fitz
except ImportError:
    raise SystemExit("ERROR: PyMuPDF (fitz) is required.")


PAGE_CELL = (420.0, 570.0)
IMAGE_CELL = (420.0, 340.0)
MARGIN = 10.0
LABEL_HEIGHT = 28.0


def parse_page_spec(spec: str) -> list[int]:
    """Parse a 1-based page specification such as ``2,5-7,10``."""
    if not spec or not spec.strip():
        raise ValueError("page specification is empty")

    pages: list[int] = []
    seen: set[int] = set()
    for token in spec.split(","):
        token = token.strip()
        if not token:
            raise ValueError(f"invalid empty page token in {spec!r}")
        if "-" in token:
            parts = token.split("-")
            if len(parts) != 2:
                raise ValueError(f"invalid page range: {token}")
            try:
                start, end = (int(part.strip()) for part in parts)
            except ValueError as exc:
                raise ValueError(f"invalid page range: {token}") from exc
            if start <= 0 or end <= 0 or end < start:
                raise ValueError(f"invalid page range: {token}")
            values = range(start, end + 1)
        else:
            try:
                value = int(token)
            except ValueError as exc:
                raise ValueError(f"invalid page number: {token}") from exc
            if value <= 0:
                raise ValueError(f"page numbers are 1-based: {value}")
            values = (value,)

        for value in values:
            if value not in seen:
                seen.add(value)
                pages.append(value)
    return pages


def expand_adjacent_pages(
    pages: list[int], adjacent: int, page_count: int
) -> list[int]:
    """Add neighboring pages and return a deterministic ascending sequence."""
    if adjacent < 0:
        raise ValueError("adjacent must be zero or greater")
    if not pages:
        raise ValueError("at least one page is required")
    invalid = [page for page in pages if page > page_count]
    if invalid:
        raise ValueError(
            f"page(s) outside PDF range 1..{page_count}: {invalid}"
        )
    expanded = {
        candidate
        for page in pages
        for candidate in range(max(1, page - adjacent), min(page_count, page + adjacent) + 1)
    }
    return sorted(expanded)


def _fit_rect(width: float, height: float, target: fitz.Rect) -> fitz.Rect:
    """Fit an item inside target while preserving aspect ratio."""
    if width <= 0 or height <= 0:
        raise ValueError("visual dimensions must be positive")
    scale = min(target.width / width, target.height / height)
    fitted_width = width * scale
    fitted_height = height * scale
    x0 = target.x0 + (target.width - fitted_width) / 2
    y0 = target.y0 + (target.height - fitted_height) / 2
    return fitz.Rect(x0, y0, x0 + fitted_width, y0 + fitted_height)


def _atomic_save_pixmap(pixmap: fitz.Pixmap, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        prefix=f".{output.stem}.", suffix=".png", dir=output.parent
    )
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        pixmap.save(str(temp_path))
        os.replace(temp_path, output)
    finally:
        temp_path.unlink(missing_ok=True)


def _render_sheet(
    items: list[dict], output: Path, columns: int, cell_size: tuple[float, float]
) -> None:
    if not items:
        raise ValueError("no review items found")
    if columns < 1 or columns > 6:
        raise ValueError("columns must be between 1 and 6")

    cell_width, cell_height = cell_size
    rows = (len(items) + columns - 1) // columns
    sheet = fitz.open()
    page = sheet.new_page(width=columns * cell_width, height=rows * cell_height)

    for index, item in enumerate(items):
        row, column = divmod(index, columns)
        x0 = column * cell_width
        y0 = row * cell_height
        page.draw_rect(
            fitz.Rect(x0, y0, x0 + cell_width, y0 + cell_height),
            color=(0.75, 0.75, 0.75),
            width=0.6,
        )
        page.insert_text(
            fitz.Point(x0 + MARGIN, y0 + 19),
            item["label"],
            fontsize=11,
            color=(0.05, 0.05, 0.05),
        )
        target = fitz.Rect(
            x0 + MARGIN,
            y0 + LABEL_HEIGHT,
            x0 + cell_width - MARGIN,
            y0 + cell_height - MARGIN,
        )
        image_rect = _fit_rect(item["width"], item["height"], target)
        page.insert_image(image_rect, stream=item["png"])

    pixmap = page.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False)
    _atomic_save_pixmap(pixmap, output)
    sheet.close()


def build_page_contact_sheet(
    pdf_path: str | Path,
    pages: list[int],
    output: str | Path,
    *,
    adjacent: int = 0,
    columns: int = 3,
) -> dict:
    """Render selected source PDF pages as one labeled contact sheet."""
    pdf_path = Path(pdf_path)
    output = Path(output)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    document = fitz.open(pdf_path)
    try:
        selected = expand_adjacent_pages(pages, adjacent, len(document))
        items = []
        for page_number in selected:
            source_page = document[page_number - 1]
            preview = source_page.get_pixmap(
                matrix=fitz.Matrix(1.25, 1.25), alpha=False
            )
            items.append(
                {
                    "label": f"PDF page {page_number}",
                    "width": preview.width,
                    "height": preview.height,
                    "png": preview.tobytes("png"),
                }
            )
        _render_sheet(items, output, columns, PAGE_CELL)
    finally:
        document.close()
    return {"output": str(output), "pages": selected, "count": len(selected)}


def collect_images(input_dir: str | Path, pattern: str) -> list[Path]:
    """Collect review images in stable filename order."""
    input_dir = Path(input_dir)
    if not input_dir.is_dir():
        raise FileNotFoundError(f"image directory not found: {input_dir}")
    paths = sorted(
        (path for path in input_dir.glob(pattern) if path.is_file()),
        key=lambda path: path.name.casefold(),
    )
    if not paths:
        raise ValueError(f"no images match {pattern!r} in {input_dir}")
    return paths


def build_image_contact_sheet(
    image_paths: list[str | Path], output: str | Path, *, columns: int = 3
) -> dict:
    """Render candidate crops as one filename- and dimension-labeled sheet."""
    output = Path(output)
    items = []
    ordered_paths = sorted(
        (Path(path) for path in image_paths), key=lambda path: path.name.casefold()
    )
    for path in ordered_paths:
        if not path.is_file():
            raise FileNotFoundError(f"image not found: {path}")
        pixmap = fitz.Pixmap(str(path))
        items.append(
            {
                "label": f"{path.name}  {pixmap.width}x{pixmap.height}",
                "width": pixmap.width,
                "height": pixmap.height,
                "png": pixmap.tobytes("png"),
            }
        )
    _render_sheet(items, output, columns, IMAGE_CELL)
    return {
        "output": str(output),
        "images": [path.name for path in ordered_paths],
        "count": len(ordered_paths),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build deterministic contact sheets for paper visual QA"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    pages = subparsers.add_parser("pages", help="Review selected PDF pages")
    pages.add_argument("--pdf", required=True)
    pages.add_argument("--pages", required=True, help="1-based list/ranges: 2,5-7")
    pages.add_argument("--adjacent", type=int, default=0)
    pages.add_argument("--columns", type=int, default=3)
    pages.add_argument("--output", required=True)
    pages.add_argument("--json", action="store_true")

    images = subparsers.add_parser("images", help="Review candidate crops")
    images.add_argument("--input-dir", required=True)
    images.add_argument("--pattern", default="*.png")
    images.add_argument("--columns", type=int, default=3)
    images.add_argument("--output", required=True)
    images.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    try:
        if args.command == "pages":
            result = build_page_contact_sheet(
                args.pdf,
                parse_page_spec(args.pages),
                args.output,
                adjacent=args.adjacent,
                columns=args.columns,
            )
        else:
            paths = collect_images(args.input_dir, args.pattern)
            result = build_image_contact_sheet(
                paths, args.output, columns=args.columns
            )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}")
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Contact sheet: {result['output']} ({result['count']} items)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
