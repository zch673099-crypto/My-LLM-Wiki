#!/usr/bin/env python3
"""Reconstruct legacy two-column papers into reading-order Markdown.

This is a narrow conversion repair tool. It reads the PDF text layer with
PyMuPDF, orders each page by full-width bands and then left/right columns, and
atomically writes a Converted Markdown file. It does not translate content.
"""

from __future__ import annotations

import argparse
import re
from wiki_core.files import sha256_file as _sha256, write_text as atomic_write
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import fitz


TOOL_NAME = "pymupdf_two_column"
TOOL_VERSION = "1"
DOWNLOAD_MARKERS = (
    "downloaded from http",
    "see the terms and conditions",
    "wiley online library on",
)
REFERENCE_HEADINGS = {"references", "bibliography", "literature cited"}
NUMBERED_HEADING_RE = re.compile(
    r"^(?P<section>[1-9]\d*(?:\.\d+)*)\.\s+(?P<title>\S.*)$"
)
HEADING_LOWERCASE_WORDS = {
    "a",
    "an",
    "and",
    "for",
    "in",
    "of",
    "on",
    "the",
    "to",
    "with",
}


def _match_numbered_heading(value: str):
    candidate = value.strip().rstrip(":")
    if not candidate or len(candidate) > 120 or candidate.endswith((".", ";", ",")):
        return None
    match = NUMBERED_HEADING_RE.fullmatch(candidate)
    if not match or int(match.group("section").split(".", 1)[0]) >= 100:
        return None
    title = match.group("title")
    letters = [char for char in title if char.isalpha()]
    if len(letters) < 3 or not letters[0].isupper():
        return None
    if re.search(r"[=#@$]", title):
        return None
    return match


def _looks_like_heading_continuation(value: str) -> bool:
    candidate = value.strip()
    if not candidate or len(candidate) > 60 or candidate.endswith((".", ";", ",", ":")):
        return False
    words = re.findall(r"[^\W\d_]+", candidate, flags=re.UNICODE)
    if not words or len(words) > 9:
        return False
    return all(word.lower() in HEADING_LOWERCASE_WORDS or word[0].isupper() for word in words)


@dataclass(frozen=True)
class TextBlock:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2


def _normalise_for_frequency(text: str) -> str:
    value = re.sub(r"\s+", " ", text).strip().lower()
    value = re.sub(r"\b\d+\b", "#", value)
    return value


def _clean_lines(text: str) -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return ""

    merged: list[str] = []
    for line in lines:
        structural_line = (
            line.rstrip(":").lower() in REFERENCE_HEADINGS
            or bool(_match_numbered_heading(line))
        )
        if not merged:
            merged.append(line)
            continue
        previous = merged[-1]
        previous_structural = (
            previous.rstrip(":").lower() in REFERENCE_HEADINGS
            or bool(_match_numbered_heading(previous))
        )
        if structural_line:
            merged.append(line)
        elif previous_structural:
            merged.append(line)
        elif previous.endswith("-") and re.match(r"^[a-z]", line):
            merged[-1] = previous[:-1] + line
        else:
            merged[-1] = previous + " " + line
    return "\n".join(merged)


def _extract_blocks(document: fitz.Document) -> tuple[list[list[TextBlock]], Counter]:
    pages: list[list[TextBlock]] = []
    edge_frequency: Counter = Counter()
    flags = fitz.TEXTFLAGS_TEXT | fitz.TEXT_PRESERVE_LIGATURES

    for page_index, page in enumerate(document):
        page_blocks: list[TextBlock] = []
        for raw in page.get_text("blocks", flags=flags):
            if len(raw) < 7 or raw[6] != 0:
                continue
            text = _clean_lines(raw[4])
            if not text:
                continue
            block = TextBlock(page_index, raw[0], raw[1], raw[2], raw[3], text)
            page_blocks.append(block)
            if block.y0 < page.rect.height * 0.12 or block.y1 > page.rect.height * 0.88:
                key = _normalise_for_frequency(text)
                if 0 < len(key) <= 180:
                    edge_frequency[key] += 1
        pages.append(page_blocks)
    return pages, edge_frequency


def _is_noise(
    block: TextBlock,
    *,
    page_width: float,
    page_height: float,
    repeated_edges: set[str],
) -> bool:
    text = block.text.strip()
    lowered = text.lower()
    normalised = _normalise_for_frequency(text)

    if any(marker in lowered for marker in DOWNLOAD_MARKERS):
        return True
    if "copyright" in lowered or lowered.startswith("paper number"):
        return True
    if re.fullmatch(r"\d{1,4}", text) and (
        block.y0 < page_height * 0.12 or block.y1 > page_height * 0.88
    ):
        return True
    if normalised in repeated_edges:
        return True
    if block.page > 0 and block.y0 < page_height * 0.12:
        if len(text) <= 80 and re.search(r"\b(review|research|vol\.?|journal)\b", lowered):
            return True
    if block.y1 > page_height * 0.92 and len(text) <= 100:
        if re.search(r"copyright|paper number|\bdoi\b|\d{4}/\d", lowered):
            return True
    if block.x0 < 0 or block.x1 > page_width + 2:
        return True
    return False


def _is_full_width(block: TextBlock, page_width: float) -> bool:
    mid = page_width / 2
    margin = page_width * 0.11
    return (
        block.x1 - block.x0 >= page_width * 0.68
        or (block.x0 < mid - margin and block.x1 > mid + margin)
    )


def _order_page(blocks: list[TextBlock], page_width: float) -> list[TextBlock]:
    full = sorted(
        (block for block in blocks if _is_full_width(block, page_width)),
        key=lambda block: (block.y0, block.x0),
    )
    columns = [block for block in blocks if block not in full]
    emitted: set[TextBlock] = set()
    ordered: list[TextBlock] = []
    lower = float("-inf")

    def flush_band(upper: float) -> None:
        band = [
            block
            for block in columns
            if block not in emitted and lower <= block.center_y < upper
        ]
        mid = page_width / 2
        left = sorted((block for block in band if block.center_x < mid), key=lambda b: (b.y0, b.x0))
        right = sorted((block for block in band if block.center_x >= mid), key=lambda b: (b.y0, b.x0))
        ordered.extend(left)
        ordered.extend(right)
        emitted.update(band)

    for block in full:
        flush_band(block.y0)
        ordered.append(block)
        lower = max(lower, block.y1)
    flush_band(float("inf"))

    leftovers = [block for block in columns if block not in emitted]
    ordered.extend(sorted(leftovers, key=lambda block: (block.y0, block.x0)))
    return ordered


def _looks_like_heading(text: str, *, in_references: bool = False) -> bool:
    value = text.strip().rstrip(":")
    if not value or len(value) > 120 or value.endswith(('.', ';', ',')):
        return False
    if value.lower() in REFERENCE_HEADINGS:
        return True
    if in_references:
        return False
    letters = [char for char in value if char.isalpha()]
    if len(letters) >= 5 and all(char.isupper() for char in letters):
        return True
    numbered = _match_numbered_heading(value)
    if numbered:
        return True
    return False


def extract_markdown(pdf_path: Path) -> tuple[str, dict]:
    document = fitz.open(pdf_path)
    pages, edge_frequency = _extract_blocks(document)
    repeated_edges = {key for key, count in edge_frequency.items() if count >= 2}
    output: list[str] = []
    removed = 0
    heading_count = 0
    in_references = False

    def append_part(value: str, *, heading: bool) -> None:
        nonlocal heading_count
        rendered = f"## {value}" if heading else value
        if (
            not heading
            and output
            and output[-1].startswith("## ")
            and output[-1][3:].lower() not in REFERENCE_HEADINGS
            and _looks_like_heading_continuation(value)
        ):
            output[-1] = f"{output[-1]} {value}"
            return
        output.append(rendered)
        if heading:
            heading_count += 1

    for page_index, blocks in enumerate(pages):
        page = document[page_index]
        retained: list[TextBlock] = []
        for block in blocks:
            if _is_noise(
                block,
                page_width=page.rect.width,
                page_height=page.rect.height,
                repeated_edges=repeated_edges,
            ):
                removed += 1
            else:
                retained.append(block)
        for block in _order_page(retained, page.rect.width):
            text = block.text.strip()
            for part in (value.strip() for value in text.splitlines() if value.strip()):
                is_reference_heading = part.rstrip(":").lower() in REFERENCE_HEADINGS
                is_heading = _looks_like_heading(part, in_references=in_references)
                append_part(part, heading=is_heading)
                if is_reference_heading:
                    in_references = True
        output.append("")

    body = "\n\n".join(part for part in output if part.strip()).strip() + "\n"
    stats = {
        "pages": len(document),
        "removed_noise_blocks": removed,
        "headings": heading_count,
        "characters": len(body),
        "has_references": bool(
            re.search(r"(?im)^##\s+(references|bibliography|literature cited)\s*$", body)
        ),
    }
    document.close()
    return body, stats


def _read_frontmatter(path: Path) -> tuple[list[str], str]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        raise ValueError("frontmatter source does not begin with ---")
    normalised = text.replace("\r\n", "\n")
    end = normalised.find("\n---\n", 4)
    if end < 0:
        raise ValueError("frontmatter closing delimiter not found")
    return normalised[4:end].splitlines(), normalised[end + 5 :]


def _updated_frontmatter(path: Path, pdf_path: Path) -> str:
    lines, _ = _read_frontmatter(path)
    updates = {
        "conversion_tool": TOOL_NAME,
        "conversion_tool_version": TOOL_VERSION,
        "conversion_date": f"'{date.today().isoformat()}'",
        "conversion_status": "unchecked",
        "conversion_quality": "",
        "coverage": "full",
        "original_hash": _sha256(pdf_path),
        "notes": "Two-column reading order reconstructed from the PDF text layer; requires H3 review.",
    }
    seen: set[str] = set()
    result: list[str] = []
    for line in lines:
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):", line)
        if match and match.group(1) in updates:
            key = match.group(1)
            result.append(f"{key}: {updates[key]}".rstrip())
            seen.add(key)
        else:
            result.append(line)
    for key, value in updates.items():
        if key not in seen:
            result.append(f"{key}: {value}".rstrip())
    return "---\n" + "\n".join(result) + "\n---\n\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--frontmatter-from", required=True, type=Path)
    parser.add_argument("--replace", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.input.is_file():
        raise SystemExit(f"ERROR: PDF not found: {args.input}")
    if not args.frontmatter_from.is_file():
        raise SystemExit(f"ERROR: frontmatter source not found: {args.frontmatter_from}")
    if args.output.exists() and not args.replace:
        raise SystemExit("ERROR: output exists; pass --replace to overwrite")

    body, stats = extract_markdown(args.input)
    if stats["characters"] < 1000:
        raise SystemExit("ERROR: extracted body is unexpectedly short")
    if "\ufffd" in body:
        raise SystemExit("ERROR: Unicode replacement character in extracted body")
    content = _updated_frontmatter(args.frontmatter_from, args.input) + body
    atomic_write(args.output, content)
    print(
        f"OK pages={stats['pages']} chars={stats['characters']} "
        f"headings={stats['headings']} removed={stats['removed_noise_blocks']} "
        f"references={stats['has_references']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
