#!/usr/bin/env python3
"""
convert_source_to_md.py — Convert a raw PDF to AI-compatible Markdown.

Part of My_LLM_Wiki document conversion pipeline (Level 2: scripted conversion).
Uses the Conda environment `wiki-local`.

Usage:
    conda activate wiki-local
    python 00_System/Scripts/convert_source_to_md.py \\
        --input "03_Raw_Sources/Papers/paper.pdf" \\
        --language en \\
        --source-role primary_evidence

Protocol: 00_System/Protocols/document_conversion_pipeline.md
"""

import argparse
from wiki_core.files import compute_sha256
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path


# --- Paths ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
RAW_PAPERS = PROJECT_ROOT / "03_Raw_Sources" / "Papers"
RAW_ARTICLES = PROJECT_ROOT / "03_Raw_Sources" / "Articles"
CONVERTED_PAPERS = PROJECT_ROOT / "03_Raw_Sources" / "Converted" / "Papers"
CONVERTED_ARTICLES = PROJECT_ROOT / "03_Raw_Sources" / "Converted" / "Articles"


# --- Frontmatter ---
FRONTMATTER_TEMPLATE = """---
type: converted_source
source_type: {source_type}
source_role: {source_role}
original_file: {original_file}
converted_file: {converted_file}
converted_from: pdf
conversion_tool: {conversion_tool}
conversion_tool_version: {conversion_tool_version}
conversion_date: {conversion_date}
conversion_status: unchecked
conversion_quality:
language: {language}
coverage: full
original_hash: {original_hash}
notes: {notes}
---
"""


def escape_wikilink_patterns(filepath: Path) -> int:
    """Post-process converted markdown to prevent Obsidian wikilink artifacts.

    Obsidian treats [[...]] as wikilinks in ALL .md files. Python/NumPy code like
    np.array([[1,2], [3,4]]) or np.array([[-0.6, -0.4], [0.3, 0.7]]) triggers creation
    of empty stub pages (e.g. "1,2], [3,4.md" or "-0.6, -0.4], [0.3, 0.7.md").
    Fix: insert a space after [[ when followed by a digit or minus — [[1 → [ [1; [[-0 → [ [-0.
    This does not affect code block rendering.

    Returns number of replacements made.
    """
    content = filepath.read_text(encoding="utf-8")
    escaped, count = re.subn(r'\[\[(?=[-0-9])', '[ [', content)
    if count > 0:
        filepath.write_text(escaped, encoding="utf-8")
    return count


def slugify(filename: str) -> str:
    """Convert a filename to a safe slug."""
    name = Path(filename).stem
    name = re.sub(r'[^\w\s-]', '', name)
    name = re.sub(r'[-\s]+', '_', name)
    name = name.strip('_').lower()
    return name[:120]  # reasonable max length


def detect_marker_cli() -> str | None:
    """Detect available Marker CLI. Returns CLI name or None.

    Uses shutil.which() for fast PATH lookup first, then verifies with --help.
    Marker imports torch/transformers so --help can be slow (30s timeout).
    """
    candidates = ["marker_single", "marker"]
    for cmd in candidates:
        if not shutil.which(cmd):
            continue
        try:
            result = subprocess.run(
                [cmd, "--help"], capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                return cmd
        except subprocess.TimeoutExpired:
            # Command exists but --help timed out (heavy imports).
            # Trust shutil.which() — the command is likely usable.
            return cmd
        except FileNotFoundError:
            continue
    # Try python -m marker
    try:
        result = subprocess.run(
            ["python", "-m", "marker", "--help"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return "python -m marker"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


def get_tool_version(tool: str) -> str:
    """Get installed version of a pip package."""
    try:
        result = subprocess.run(
            ["pip", "show", tool],
            capture_output=True, text=True, timeout=10,
        )
        for line in result.stdout.splitlines():
            if line.startswith("Version:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return "unknown"


def check_markitdown() -> bool:
    """Check if markitdown CLI is available."""
    try:
        result = subprocess.run(
            ["markitdown", "--help"], capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return True
    except FileNotFoundError:
        pass
    # Try python -m markitdown
    try:
        result = subprocess.run(
            ["python", "-m", "markitdown", "--help"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            return True
    except FileNotFoundError:
        pass
    return False


def run_markitdown(input_path: Path, output_path: Path) -> bool:
    """Run MarkItDown conversion. Returns True on success."""
    try:
        result = subprocess.run(
            ["markitdown", str(input_path), "-o", str(output_path)],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode == 0 and output_path.exists():
            return True
        # Try python -m
        result = subprocess.run(
            ["python", "-m", "markitdown", str(input_path), "-o", str(output_path)],
            capture_output=True, text=True, timeout=120,
        )
        return result.returncode == 0 and output_path.exists()
    except Exception:
        return False


def run_marker(cli: str, input_path: Path, tmp_dir: Path) -> bool:
    """Run Marker conversion. Returns True on success."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        if cli == "marker_single":
            cmd = ["marker_single", str(input_path), "--output_dir", str(tmp_dir),
                   "--output_format", "markdown"]
        elif cli == "marker":
            cmd = ["marker", str(input_path), str(tmp_dir), "--output_format", "markdown"]
        elif cli == "python -m marker":
            cmd = ["python", "-m", "marker", str(input_path), str(tmp_dir),
                   "--output_format", "markdown"]
        else:
            return False

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        print("  [WARN] Marker timed out (10 min limit)")
        return False
    except Exception as e:
        print(f"  [WARN] Marker error: {e}")
        return False


def find_marker_output(tmp_dir: Path) -> Path | None:
    """Find the main .md file in Marker's output directory."""
    md_files = list(tmp_dir.rglob("*.md"))
    if not md_files:
        return None
    # Prefer the largest .md file (likely the main content)
    return max(md_files, key=lambda f: f.stat().st_size)


def write_frontmatter(output_path: Path, metadata: dict) -> bool:
    """Write frontmatter to a markdown file. Returns True on success."""
    try:
        import frontmatter as fm
        post = fm.load(str(output_path))
    except ImportError:
        print("  [ERROR] python-frontmatter not installed")
        return False

    for key, value in metadata.items():
        post[key] = value

    try:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(fm.dumps(post))
        return True
    except Exception as e:
        print(f"  [ERROR] Failed to write frontmatter: {e}")
        return False


def check_baseline_readable(baseline_path: Path, min_lines: int = 50) -> bool:
    """Quick check if baseline output has readable content."""
    if not baseline_path.exists():
        return False
    try:
        text = baseline_path.read_text(encoding="utf-8")
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if len(lines) < min_lines:
            return False
        # Check for excessive garbled content (high ratio of non-ASCII single chars)
        garbled = sum(1 for l in lines if len(l) < 3 and not l.startswith('#'))
        return garbled < len(lines) * 0.3  # less than 30% suspicious short lines
    except Exception:
        return False


def print_h2_report(metadata: dict, baseline_path: Path, tmp_dir: Path,
                    marker_used: bool, marker_cli: str | None):
    """Print H2 conversion report to stdout."""
    print()
    print("=" * 60)
    print("  H2 Conversion Report")
    print("=" * 60)
    print(f"  Input:       {metadata['original_file']}")
    print(f"  Output:      {metadata['converted_file']}")
    print(f"  Tool:        {metadata['conversion_tool']} {metadata['conversion_tool_version']}")
    print(f"  Language:    {metadata['language']}")
    print(f"  Source role: {metadata['source_role']}")
    print(f"  Date:        {metadata['conversion_date']}")
    print()

    print("  [Files]")
    print(f"  Primary MD:   {Path(metadata['converted_file']).name}")
    if baseline_path.exists():
        print(f"  Baseline:     {baseline_path.name} ({baseline_path.stat().st_size} bytes)")
    if tmp_dir.exists():
        size = sum(f.stat().st_size for f in tmp_dir.rglob("*") if f.is_file())
        print(f"  Marker tmp:   {tmp_dir} ({size} bytes)")
    print()

    print("  [Tool Chain]")
    print(f"  MarkItDown:   baseline generated")
    print(f"  Marker:       {'used' if marker_used else 'NOT used (baseline promoted)'}")
    if marker_cli:
        print(f"  Marker CLI:   {marker_cli}")
    print()

    # Quick stats on output
    output_path = PROJECT_ROOT / metadata['converted_file']
    if output_path.exists():
        text = output_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        print(f"  [Output Stats]")
        print(f"  Total lines:  {len(lines)}")
        print(f"  Total chars:  {len(text)}")
        # Check for key sections
        for section in ["Introduction", "Method", "Result", "Conclusion", "Reference"]:
            found = any(section.lower() in l.lower() for l in lines)
            status = "YES" if found else "MISSING"
            print(f"  {section:<14} {status}")
        print()

    print("  [Boundary Check]")
    print("  Raw PDF modified:    NO")
    print("  Source Note created:  NO")
    print("  Wiki page created:    NO")
    print("  index.md updated:     NO")
    print("  log.md updated:       NO")
    print("  git add/commit:       NO")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description="Convert a raw PDF to AI-compatible Markdown (H2 stage)",
    )
    parser.add_argument(
        "--input", required=True,
        help="Path to input PDF file (e.g., 03_Raw_Sources/Papers/paper.pdf)",
    )
    parser.add_argument(
        "--language", default="en", choices=["en", "zh", "mixed"],
        help="Document language (default: en)",
    )
    parser.add_argument(
        "--source-role", default="primary_evidence",
        choices=["primary_evidence", "reading_aid"],
        help="Role of this source (default: primary_evidence)",
    )
    parser.add_argument(
        "--source-type", default=None,
        choices=["paper", "book", "article", "manual", "report", "dataset"],
        help="Source type (default: auto-detect from filename/path)",
    )
    parser.add_argument(
        "--tool", default="markitdown", choices=["markitdown", "marker"],
        help="Conversion tool (default: markitdown; use 'marker' for complex academic PDFs)",
    )
    parser.add_argument(
        "--output-name", default=None,
        help="Custom output filename (without .md extension)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print plan without executing conversion",
    )
    parser.add_argument(
        "--overwrite", action="store_true",
        help="Overwrite existing output file",
    )
    args = parser.parse_args()

    # --- Validate input ---
    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = PROJECT_ROOT / input_path
    input_path = input_path.resolve()

    if not input_path.exists():
        print(f"[ERROR] Input file not found: {input_path}")
        sys.exit(1)
    if input_path.suffix.lower() != ".pdf":
        print(f"[ERROR] Input must be a PDF file: {input_path}")
        sys.exit(1)

    # --- Generate output path (route by input location) ---
    if args.output_name:
        output_name = args.output_name
    else:
        output_name = slugify(input_path.name) + f"_{args.language}"

    # Determine input source group for output routing
    input_rel = str(input_path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")
    if "Articles" in input_rel:
        CONVERTED_ARTICLES.mkdir(parents=True, exist_ok=True)
        output_dir = CONVERTED_ARTICLES
        print("  [NOTE] Input is in Articles/ — output will go to Converted/Articles/")
        print("  [HINT] Technical PDFs (books, papers) should go to Papers/ instead.")
    else:
        CONVERTED_PAPERS.mkdir(parents=True, exist_ok=True)
        output_dir = CONVERTED_PAPERS

    output_path = output_dir / f"{output_name}.md"
    baseline_path = output_dir / f"{output_name}_markitdown_baseline.md"
    tmp_dir = output_dir / "_marker_tmp"

    # --- Dry run ---
    if args.dry_run:
        print("[DRY RUN] Would execute:")
        print(f"  1. Generate MarkItDown baseline: {baseline_path}")
        if args.tool == "marker":
            marker_cli = detect_marker_cli()
            if marker_cli:
                print(f"  2. Run Marker ({marker_cli}): {tmp_dir}")
                print(f"  3. Extract main .md from {tmp_dir} → {output_path}")
            else:
                print(f"  2. Marker not available → promote baseline to {output_path}")
        else:
            print(f"  2. Tool={args.tool} → use baseline as primary → {output_path}")
        print(f"  N. Add frontmatter (conversion_status: unchecked)")
        print(f"  N+1. Output H2 Report")
        print(f"\n  Output: {output_path}")
        print(f"  Will NOT modify: Raw PDF, Source Notes, Wiki, index.md, log.md")
        return 0

    # --- Check output ---
    if output_path.exists() and not args.overwrite:
        print(f"[ERROR] Output already exists: {output_path}")
        print(f"  Use --overwrite to replace, or --output-name for a different name.")
        sys.exit(1)

    # --- Step 1: MarkItDown baseline ---
    print("[1/5] Generating MarkItDown baseline...")
    if not check_markitdown():
        print("[ERROR] markitdown not available. Check environment.")
        sys.exit(1)

    markitdown_ok = run_markitdown(input_path, baseline_path)
    baseline_readable = check_baseline_readable(baseline_path)

    if not markitdown_ok or not baseline_readable:
        print("[ERROR] MarkItDown baseline failed or output is unreadable.")
        print("  The PDF may be a scanned document (no text layer).")
        print("  Consider: OCR (Adobe/Zotero) → OCR preprocessing or manual text extraction")
        sys.exit(1)
    print(f"  Baseline: {baseline_path.stat().st_size} bytes, readable")

    # --- Step 2: Marker primary (if auto or marker) ---
    marker_used = False
    marker_cli = None
    conversion_tool = "markitdown"
    conversion_tool_version = get_tool_version("markitdown")

    if args.tool == "marker":
        print("[2/5] Detecting Marker CLI...")
        marker_cli = detect_marker_cli()
        if marker_cli:
            print(f"  Found: {marker_cli}")
            print("[3/5] Running Marker conversion...")
            marker_ok = run_marker(marker_cli, input_path, tmp_dir)
            if marker_ok:
                marker_md = find_marker_output(tmp_dir)
                if marker_md:
                    shutil.copy2(str(marker_md), str(output_path))
                    marker_used = True
                    conversion_tool = "marker"
                    conversion_tool_version = get_tool_version("marker-pdf")
                    print(f"  Marker output: {output_path.stat().st_size} bytes")
                else:
                    print("  [WARN] Marker ran but no .md output found")
            else:
                print("  [WARN] Marker conversion failed")
        else:
            print("  [WARN] No Marker CLI available (marker_single/marker not found)")

    # --- Step 3: Fallback to baseline ---
    if not marker_used:
        print("[3/5] Promoting baseline to primary...")
        shutil.copy2(str(baseline_path), str(output_path))
        print(f"  Primary: {output_path.stat().st_size} bytes (from baseline)")

    # --- Step 4: Frontmatter ---
    print("[4/5] Adding frontmatter...")
    original_rel = str(input_path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")
    converted_rel = str(output_path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")

    notes = ""
    if not marker_used:
        notes = "Marker not available or failed; markitdown baseline used as primary."

    # Auto-detect source_type if not provided
    source_type = args.source_type
    if source_type is None:
        source_type = "article" if "Articles" in original_rel else "paper"

    # Compute SHA-256 of original PDF
    original_hash = compute_sha256(input_path) or ""

    metadata = {
        "source_type": source_type,
        "source_role": args.source_role,
        "original_file": original_rel,
        "original_hash": original_hash,
        "converted_file": converted_rel,
        "conversion_tool": conversion_tool,
        "conversion_tool_version": conversion_tool_version,
        "conversion_date": str(date.today()),
        "language": args.language,
        "notes": notes,
    }

    if write_frontmatter(output_path, metadata):
        print("  Frontmatter OK")
    else:
        print("  [ERROR] Frontmatter write failed")
        sys.exit(1)

    # --- Step 4.5: Escape wikilink-like code patterns ---
    n_escaped = escape_wikilink_patterns(output_path)
    if n_escaped > 0:
        print(f"  Escaped {n_escaped} wikilink-like code pattern(s) in primary ([[N → [ [N)")
    if baseline_path.exists():
        n_base = escape_wikilink_patterns(baseline_path)
        if n_base > 0:
            print(f"  Escaped {n_base} wikilink-like code pattern(s) in baseline")

    # --- Step 5: Report ---
    print("[5/5] Generating H2 Report...")
    print_h2_report(
        metadata={**metadata, "conversion_tool": conversion_tool,
                  "conversion_tool_version": conversion_tool_version},
        baseline_path=baseline_path,
        tmp_dir=tmp_dir,
        marker_used=marker_used,
        marker_cli=marker_cli,
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
