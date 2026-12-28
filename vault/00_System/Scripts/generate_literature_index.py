#!/usr/bin/env python3
"""Generate _meta/literature_index.json — unified data source for the Obsidian plugin.

Merges data from:
  1. _meta/source_registry.yml   → venue, venue_tier, sci_quartile
  2. _meta/literature_records/   → 47 workflow fields per paper
  3. _meta/reading_events.jsonl  → timeline activities
  4. Translations/*_zh.md        → Chinese titles (extracted from # heading)

Usage:
    python generate_literature_index.py            # dry-run: print summary
    python generate_literature_index.py --write    # write _meta/literature_index.json
    python generate_literature_index.py --check    # report staleness only
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

CST = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent.parent
INDEX_PATH = ROOT / "_meta" / "literature_index.json"
REGISTRY_PATH = ROOT / "_meta" / "source_registry.yml"
RECORDS_DIR = ROOT / "_meta" / "literature_records"
EVENTS_PATH = ROOT / "_meta" / "reading_events.jsonl"

from wiki_core.io import sources as read_sources, write_text, local_path
from wiki_core.records import load_records as read_records, display_record
from wiki_core.events import load_jsonl, visible_history


def load_registry():
    sources = read_sources(REGISTRY_PATH)
    result = {}
    for sid, entry in sources.items():
        result[sid] = {
            "venue": str(entry.get("venue", "")),
            "venue_tier": entry.get("venue_tier"),
            "sci_quartile": str(entry.get("sci_quartile", "")) if entry.get("sci_quartile") else None,
        }
    return result


def load_records():
    records, issues = read_records(ROOT)
    errors = [f"{p}: {problems}" for p, problems in issues.items()]
    return [display_record(ROOT, rec) for rec in records.values()], errors, len(records) + len(issues)


def load_events():
    history = load_jsonl(EVENTS_PATH)
    if history is None:
        raise ValueError("Invalid event stream")
    return [{"source_id": e["source_id"], "date": (e.get("timestamp") or e.get("occurred_at") or "")[:10],
             "event": e.get("event", e.get("field", ""))}
            for e in visible_history(history) if e.get("source_id")]


def extract_zh_title(translation_path):
    """Extract Chinese title from a translation file.
    Tries # heading first, then **bold** text as fallback."""
    path = local_path(ROOT, translation_path, "03_Raw_Sources/Converted/Translations")
    if not path.exists():
        return None
    try:
        content = path.read_text(encoding="utf-8")[:2000]
        # Pattern 1: H1 heading after frontmatter
        m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
        if m:
            return m.group(1).strip()
        # Pattern 2: Bold text title (used in some translations)
        m = re.search(r"^\*\*(.+?)\*\*\s*$", content, re.MULTILINE)
        if m:
            title = m.group(1).strip()
            # Skip if it looks like an English title
            if any("一" <= c <= "鿿" for c in title):
                return title
    except Exception:
        pass
    return None


# ── Build ────────────────────────────────────────────────────────

def build_index():
    registry = load_registry()
    records, errors, disk_count = load_records()
    events = load_events()

    # Fail-closed: report parse errors and halt
    if errors:
        print(f"ERROR: {len(errors)} record(s) failed to parse:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        print(f"  Disk files: {disk_count}, successfully parsed: {len(records)}", file=sys.stderr)
        sys.exit(1)

    # Merge registry data into records
    zh_count = 0
    for rec in records:
        sid = rec.get("source_id", "")
        reg = registry.get(sid, {})
        rec["venue"] = reg.get("venue", "")
        rec["venue_tier"] = reg.get("venue_tier")
        rec["sci_quartile"] = reg.get("sci_quartile")

        # Extract Chinese title from translation file
        tf = rec.get("translation_file")
        if tf:
            zh = extract_zh_title(str(tf))
            if zh:
                rec["zh_title"] = zh
                zh_count += 1

    # Normalize nulls for JSON
    for rec in records:
        for key in list(rec.keys()):
            if rec[key] is None:
                rec[key] = "" if key in ("next_action", "audit_report", "source_note") else rec[key]

    return {
        "version": 1,
        "generated_at": datetime.now(CST).isoformat(),
        "total": len(records),
        "zh_title_count": zh_count,
        "records": records,
        "events": events,
    }


def main():
    parser = argparse.ArgumentParser(description="Generate literature index for Obsidian plugin")
    parser.add_argument("--write", action="store_true", help="Write _meta/literature_index.json")
    parser.add_argument("--check", action="store_true", help="Report staleness only, exit 1 if stale")
    args = parser.parse_args()

    index = build_index()
    records = index["records"]

    # Count disk records for fail-closed comparison
    disk_files = [f for f in RECORDS_DIR.glob("*.md") if not f.name.startswith("_")]
    disk_count = len(disk_files)
    print(f"Records: {len(records)} (parsed), {disk_count} (disk files)")
    print(f"Events: {len(index['events'])}")
    print(f"Chinese titles: {index['zh_title_count']}")

    if args.check:
        if not INDEX_PATH.exists():
            print("STATUS: index missing — needs write")
            sys.exit(1)
        old = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        # Compare ignoring generated_at
        old_ts = old.pop("generated_at", "")
        new_ts = index.pop("generated_at", "")
        if old != json.loads(json.dumps(index, default=str)):
            print("STATUS: index stale — needs rewrite")
            sys.exit(1)
        print("STATUS: up to date")
        return

    new_content = json.dumps(index, indent=2, ensure_ascii=False, default=str)
    if args.write:
        if INDEX_PATH.exists():
            old = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
            old["generated_at"] = index["generated_at"]
            if old == json.loads(new_content):
                print("Index unchanged")
                return
        write_text(INDEX_PATH, new_content)
        print(f"Written: {INDEX_PATH}")
    else:
        # Dry-run: show per-record summary
        print()
        for rec in records:
            sid = rec.get("source_id", "?")[-40:]
            zh = "✅ zh" if rec.get("zh_title") else "  --"
            dr = rec.get("deep_read_status", "?")[:5]
            w = rec.get("wiki_status", "?")[:5]
            print(f"  {zh} | {dr:5s} | {w:5s} | {sid}")
        print(f"\nDry-run complete. Use --write to generate the file.")


if __name__ == "__main__":
    main()
