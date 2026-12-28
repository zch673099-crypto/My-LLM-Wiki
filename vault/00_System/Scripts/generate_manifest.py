#!/usr/bin/env python3
"""
generate_manifest.py — Generate .manifest.json from Converted Papers.

Scans 03_Raw_Sources/Converted/Papers/ for converted markdown files,
computes SHA-256 hashes, maps each source to Wiki pages, and generates
a manifest for delta tracking (aligned with Ar9av/obsidian-wiki pattern).

Usage:
    conda activate wiki-local
    python 00_System/Scripts/generate_manifest.py           # dry-run report
    python 00_System/Scripts/generate_manifest.py --write   # write .manifest.json
    python 00_System/Scripts/generate_manifest.py --check   # verify integrity

Protocol: 00_System/Protocols/obsidian_wiki_adaptation.md
"""

import argparse
from wiki_core.io import compute_sha256, frontmatter, local_path, unique_pairs, write_text
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


# --- Paths ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CONVERTED_PAPERS = PROJECT_ROOT / "03_Raw_Sources" / "Converted" / "Papers"
RAW_PAPERS = PROJECT_ROOT / "03_Raw_Sources" / "Papers"
WIKI_DIRS = ["concepts", "methods", "synthesis"]
MANIFEST_PATH = PROJECT_ROOT / ".manifest.json"

# --- Status enum ---
STATUS_ENUM = [
    "raw_only",
    "converted_unchecked",
    "converted_checked",
    "converted_pending_ingest",
    "ingested_to_reference",
    "ingested_to_wiki",
    "stale",
    "ignored",
]


def resolve_raw_file(original_file: str) -> tuple[str, str, str | None]:
    """Resolve raw PDF path for manifest tracking.

    Returns (raw_file, raw_file_status, original_hash). When frontmatter points
    to an old path after PDF reclassification, try matching by basename under
    03_Raw_Sources/Papers/. If no local PDF is found, keep the manifest valid by
    marking the raw file as missing_local instead of recording a stale path.
    """
    if not original_file:
        return "", "not_recorded", None

    original_path = local_path(PROJECT_ROOT, original_file, "03_Raw_Sources/Papers")
    if original_path.is_file():
        rel = str(original_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
        return rel, "present", compute_sha256(original_path)

    basename = original_path.name
    if basename and RAW_PAPERS.exists():
        matches = [p for p in RAW_PAPERS.rglob("*") if p.name == basename]
        if len(matches) == 1:
            rel = matches[0].relative_to(PROJECT_ROOT).as_posix()
            match = local_path(PROJECT_ROOT, rel, "03_Raw_Sources/Papers")
            if match.is_file():
                return rel, "relocated_by_basename", compute_sha256(match)

    return "", "missing_local", None


def parse_frontmatter(filepath: Path) -> dict:
    """Report malformed legacy metadata without inventing a quality grade."""
    path = local_path(PROJECT_ROOT, filepath.relative_to(PROJECT_ROOT).as_posix())
    try:
        return frontmatter(path)
    except ValueError:
        print(f"[WARN] Cannot parse frontmatter: {path.name}", file=sys.stderr)
        return {}


def page_sources(directories):
    """Read each note only once per build; no cross-run cache of user data."""
    pages = {}
    for directory in directories:
        for page in sorted(local_path(PROJECT_ROOT, directory).glob("*.md")):
            values = parse_frontmatter(page).get("source")
            if isinstance(values, str):
                values = [values]
            if isinstance(values, list):
                pages[page.relative_to(PROJECT_ROOT).as_posix()] = [s for s in values if isinstance(s, str)]
    return pages


def find_wiki_pages_for_source(converted_rel: str, pages=None) -> list[str]:
    if pages is None:
        pages = page_sources(WIKI_DIRS)
    name = Path(converted_rel).name
    return sorted(page for page, sources in pages.items() if any(name in ref for ref in sources))


def find_reference_note(converted_name: str, pages=None) -> str | None:
    if pages is None:
        pages = page_sources(["references"])
    stem = Path(converted_name).stem
    return next((page for page, sources in pages.items() if any(stem in ref for ref in sources)), None)


def determine_status(meta: dict, wiki_pages: list, ref_note: str | None) -> str:
    """Determine manifest status based on pipeline state.

    Status reflects the farthest the file has progressed through:
      H2 convert → H3 quality check → H4a reference note → H4b wiki ingest
    """
    conv_status = meta.get("conversion_status", "unchecked")

    # Step 1: Is H3 quality check done?
    if conv_status != "checked":
        # Still show pending if wiki pages exist (they were created from
        # this source even though H3 check wasn't formally recorded)
        if wiki_pages:
            return "converted_pending_ingest"
        return "converted_unchecked"

    # Step 2: Quality checked — how far did ingest go?
    if ref_note and wiki_pages:
        return "ingested_to_wiki"
    if ref_note:
        return "ingested_to_reference"
    if wiki_pages:
        return "ingested_to_wiki"
    return "converted_checked"


def build_manifest() -> dict:
    """Build the full manifest from current state of Converted Papers."""
    tracked = {}
    files_processed = 0
    files_skipped = 0

    if not CONVERTED_PAPERS.exists():
        print("[WARN] Converted Papers directory not found.")
        return {"version": "1.0", "tracked": {}, "stats": {}}

    knowledge = page_sources(WIKI_DIRS)
    references = page_sources(["references"])
    for md_file in sorted(CONVERTED_PAPERS.glob("*.md")):
        # Skip baseline files and marker temp
        if "baseline" in md_file.name.lower():
            continue
        if "_marker_tmp" in str(md_file):
            continue

        files_processed += 1
        converted_rel = str(md_file.relative_to(PROJECT_ROOT)).replace("\\", "/")
        meta = parse_frontmatter(md_file)

        # --- Hashes ---
        converted_hash = compute_sha256(md_file)

        original_file = meta.get("original_file", "")
        raw_file, raw_file_status, original_hash = resolve_raw_file(original_file)

        # --- Wiki and reference mapping ---
        wiki_pages = find_wiki_pages_for_source(converted_rel, knowledge)
        ref_note = find_reference_note(md_file.name, references)

        # --- Status ---
        status = determine_status(meta, wiki_pages, ref_note)

        # --- Source type ---
        source_type = _infer_source_type(meta, original_file, md_file.name)

        # --- Source ID (prefer frontmatter, fallback to file path) ---
        source_id = meta.get("source_id", converted_rel)

        # --- Stale detection ---
        stale = False
        stale_reason = []

        # Check if Converted MD hash matches any previously recorded hash for this source_id
        # (simplified: if source_id is new, not stale; if re-generated, need previous hash to compare)

        if not source_id or source_id in tracked:
            raise ValueError(f"Missing or duplicate source identity in {md_file.name}")
        tracked[source_id] = {
            "source_id": source_id,
            "converted_file": converted_rel,
            "raw_file": raw_file,
            "raw_file_status": raw_file_status,
            "converted_hash": converted_hash,
            "original_hash": original_hash,
            "hash_target": "converted_md",
            "source_type": source_type,
            "source_role": meta.get("source_role", "primary_evidence"),
            "conversion_tool": meta.get("conversion_tool", "unknown"),
            "conversion_quality": meta.get("conversion_quality", ""),
            "language": meta.get("language", "unknown"),
            "reference_note": ref_note,
            "wiki_pages": wiki_pages,
            "status": status,
            "stale": stale,
            "stale_reason": stale_reason,
            "conversion_date": str(meta.get("conversion_date", "")),
            "last_manifested": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    # --- Stats ---
    stats = {
        "total": files_processed,
        "ingested_to_wiki": sum(1 for v in tracked.values() if v["status"] == "ingested_to_wiki"),
        "ingested_to_reference": sum(1 for v in tracked.values() if v["status"] == "ingested_to_reference"),
        "converted_pending_ingest": sum(1 for v in tracked.values() if v["status"] == "converted_pending_ingest"),
        "converted_unchecked": sum(1 for v in tracked.values() if v["status"] == "converted_unchecked"),
        "converted_checked": sum(1 for v in tracked.values() if v["status"] == "converted_checked"),
        "has_wiki_pages": sum(1 for v in tracked.values() if v["wiki_pages"]),
        "has_reference_note": sum(1 for v in tracked.values() if v["reference_note"]),
    }

    return {
        "version": "1.0",
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tracked": tracked,
        "stats": stats,
    }


def _infer_source_type(meta: dict, original_file: str, filename: str) -> str:
    """Infer source_type from metadata, filename patterns, or path hints."""
    if meta.get("source_type"):
        return meta["source_type"]

    combined = f"{original_file} {filename}"

    # Heuristic: book-like indicators
    book_indicators = ["入门", "进阶", "深度学习", "斎藤", "斋藤", "教材", "textbook",
                       "learning", "framework", "isbn", "O'Reilly"]
    paper_indicators = ["arxiv", "arXiv", "10.", "preprint", "et al", "conference",
                        "journal", "doi", "nature", "science", "volume", "issue", "proceedings"]

    book_score = sum(1 for kw in book_indicators if kw.lower() in combined.lower())
    paper_score = sum(1 for kw in paper_indicators if kw.lower() in combined.lower())

    if book_score > paper_score and book_score >= 2:
        return "book"
    if "article" in str(meta.get("source_role", "")):
        return "article"
    return "paper"


def print_dry_run(manifest: dict):
    """Print a human-readable dry-run report."""
    tracked = manifest.get("tracked", {})
    stats = manifest.get("stats", {})

    print()
    print("=" * 70)
    print("  Manifest Dry-Run Report")
    print("=" * 70)
    print(f"  Files scanned:         {stats.get('total', 0)}")
    print(f"  ingested_to_wiki:      {stats.get('ingested_to_wiki', 0)}")
    print(f"  ingested_to_reference: {stats.get('ingested_to_reference', 0)}")
    print(f"  converted_pending:     {stats.get('converted_pending_ingest', 0)}")
    print(f"  converted_unchecked:   {stats.get('converted_unchecked', 0)}")
    print(f"  with Wiki pages:       {stats.get('has_wiki_pages', 0)}")
    print(f"  with Reference notes:  {stats.get('has_reference_note', 0)}")
    print()

    if not tracked:
        print("  No tracked files found.")
        return

    print(f"  {'source_id':<55} {'Type':<8} {'Qual':<5} {'Wiki':<5} {'Status':<25}")
    print(f"  {'-'*55} {'-'*8} {'-'*5} {'-'*5} {'-'*25}")
    for sid, entry in tracked.items():
        sid_display = sid if len(sid) <= 53 else sid[:50] + "..."
        stype = entry.get("source_type", "?")[:7]
        quality = entry.get("conversion_quality", "?") or "?"
        wiki_n = len(entry.get("wiki_pages", []))
        status = entry.get("status", "?")[:24]
        print(f"  {sid_display:<55} {stype:<8} {quality:<5} {wiki_n:<5} {status:<25}")

    print()
    print(f"  [Dry-run only -- no .manifest.json written]")
    print(f"  Use --write to generate .manifest.json")
    print("=" * 70)


def write_manifest(manifest: dict):
    """Write manifest to .manifest.json."""
    write_text(local_path(PROJECT_ROOT, ".manifest.json"), json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"\n[OK] .manifest.json written ({len(manifest.get('tracked', {}))} entries)")


def check_manifest(manifest: dict) -> int:
    """Verify manifest integrity. Returns count of issues found."""
    issues = 0
    tracked = manifest.get("tracked", {})

    for sid, entry in tracked.items():
        # Check converted file exists
        conv_file = entry.get("converted_file", sid)
        conv_path = local_path(PROJECT_ROOT, conv_file, "03_Raw_Sources/Converted/Papers")
        if not conv_path.exists():
            print(f"  [ERR] Converted MD missing: {conv_file}")
            issues += 1

        # Check raw file exists
        raw_file = entry.get("raw_file", "")
        if raw_file:
            raw_path = local_path(PROJECT_ROOT, raw_file, "03_Raw_Sources/Papers")
            if not raw_path.exists():
                print(f"  [WARN] Raw file missing: {raw_file}")
                issues += 1
        elif entry.get("raw_file_status") == "missing_local":
            # Explicitly recorded as unavailable locally. This is acceptable for
            # derived Converted MDs whose source PDFs were not retained.
            pass

        # Check wiki_pages exist
        for wp in entry.get("wiki_pages", []):
            wp_path = local_path(PROJECT_ROOT, wp)
            if not wp_path.exists():
                print(f"  [WARN] Wiki page missing: {wp}")

        # Validate status
        if entry.get("status") not in STATUS_ENUM:
            print(f"  [WARN] Unknown status: {entry.get('status')} in {sid}")
            issues += 1

        # Cross-check source_id consistency
        frontmatter_sid = entry.get("source_id", "")
        if frontmatter_sid and frontmatter_sid != sid:
            print(f"  [WARN] source_id mismatch: manifest key={sid}, frontmatter={frontmatter_sid}")
            issues += 1

    if issues == 0:
        print("  [OK] All entries valid")
    else:
        print(f"\n  {issues} issue(s) found")
    return issues


def main():
    parser = argparse.ArgumentParser(
        description="Generate .manifest.json from Converted Papers (obsidian-wiki delta tracking)",
    )
    parser.add_argument(
        "--write", action="store_true",
        help="Write .manifest.json (default: dry-run only)",
    )
    parser.add_argument(
        "--check", action="store_true",
        help="Verify integrity of existing manifest entries",
    )
    args = parser.parse_args()

    if args.check:
        if not MANIFEST_PATH.exists():
            print("[ERROR] .manifest.json not found. Run --write first.")
            sys.exit(1)
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            existing = json.load(f, object_pairs_hook=unique_pairs)
        issues = check_manifest(existing)
        sys.exit(min(issues, 1))

    manifest = build_manifest()

    if args.write:
        write_manifest(manifest)
        # Quick check after write
        check_manifest(manifest)
    else:
        print_dry_run(manifest)

    return 0


if __name__ == "__main__":
    sys.exit(main())
