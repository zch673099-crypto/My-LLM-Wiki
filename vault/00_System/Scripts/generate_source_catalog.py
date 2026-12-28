#!/usr/bin/env python3
"""
generate_source_catalog.py — Generate human-readable catalog views from registry + manifest.

Reads _meta/source_registry.yml + .manifest.json and generates:
  _meta/source_catalog.md      — Full catalog sorted by source_id
  _meta/catalog_by_tier.md     — Grouped by venue_tier
  _meta/catalog_by_topic.md    — Grouped by source_group
  _meta/catalog_by_status.md   — Grouped by pipeline_status + reading_depth

Usage:
    conda activate wiki-local
    python 00_System/Scripts/generate_source_catalog.py
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from wiki_core.io import local_path, sources, unique_pairs, write_text

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REGISTRY_PATH = PROJECT_ROOT / "_meta" / "source_registry.yml"
MANIFEST_PATH = PROJECT_ROOT / ".manifest.json"
META_DIR = PROJECT_ROOT / "_meta"

CATALOG_FRONTMATTER = """---
generated_by: generate_source_catalog.py
generated_at: {timestamp}
source_files:
  - _meta/source_registry.yml
  - .manifest.json
do_not_edit: true
---

"""


def load_registry():
    """Load source_registry.yml. Returns dict of sources keyed by source_id."""
    if not REGISTRY_PATH.is_file():
        raise FileNotFoundError(REGISTRY_PATH)
    return sources(REGISTRY_PATH)


def load_manifest():
    """Load .manifest.json. Returns tracked dict."""
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=unique_pairs).get("tracked", {})


def tier_label(tier):
    """Human-readable tier label."""
    if tier is None:
        return "Textbook"
    labels = {1: "T1 Top", 2: "T2 High", 3: "T3 Conf", 4: "T4 Reg", 5: "T5 Pre", 6: "T6 Grey"}
    return labels.get(tier, f"T{tier}")


def depth_label(d):
    labels = {"none": "-", "abstract": "Abs", "skimmed": "Skim", "methods": "Meth",
              "full": "Full", "deep_read": "Deep"}
    return labels.get(d, d or "-")


def status_icon(s):
    icons = {"not_ingested": "-", "reference_note_created": "RN", "wiki_ingested": "Wiki", "synthesis_used": "Syn"}
    return icons.get(s, s or "-")


def generate_catalog(registry, manifest):
    """Generate full source catalog as Markdown."""
    lines = []
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append(CATALOG_FRONTMATTER.format(timestamp=ts))
    lines.append("# Source Catalog\n")
    lines.append(f"> Generated: {ts} | Sources: {len(registry)}\n")

    lines.append("| source_id | Year | Tier | Type | Read | Ingest | Priority | Title |")
    lines.append("|-----------|------|------|------|------|--------|----------|-------|")

    for sid in sorted(registry.keys()):
        r = registry[sid]
        year = r.get("year", "?")
        tier = tier_label(r.get("venue_tier"))
        stype = r.get("source_type", "?")[:4]
        depth = depth_label(r.get("reading_depth"))
        ingest = status_icon(r.get("ingest_status"))
        priority = r.get("reading_priority", "-")[:4]
        title = r.get("title", "?")[:60]
        lines.append(f"| {sid} | {year} | {tier} | {stype} | {depth} | {ingest} | {priority} | {title} |")

    return "\n".join(lines)


def generate_by_tier(registry):
    """Generate catalog grouped by venue_tier."""
    lines = []
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append(CATALOG_FRONTMATTER.format(timestamp=ts))
    lines.append("# Catalog by Venue Tier\n")

    by_tier = {}
    for sid, r in registry.items():
        t = r.get("venue_tier")
        label = tier_label(t)
        by_tier.setdefault(label, []).append((sid, r))

    for label in ["T1 Top", "T2 High", "T3 Conf", "T4 Reg", "T5 Pre", "T6 Grey", "Textbook"]:
        items = by_tier.get(label, [])
        if not items:
            continue
        lines.append(f"## {label}\n")
        lines.append("| source_id | Year | Venue | Read | Ingest | Title |")
        lines.append("|-----------|------|-------|------|--------|-------|")
        for sid, r in sorted(items, key=lambda x: x[1].get("year", 0), reverse=True):
            year = r.get("year", "?")
            venue = r.get("venue", "?")[:25]
            depth = depth_label(r.get("reading_depth"))
            ingest = status_icon(r.get("ingest_status"))
            title = r.get("title", "?")[:55]
            lines.append(f"| {sid} | {year} | {venue} | {depth} | {ingest} | {title} |")
        lines.append("")

    return "\n".join(lines)


def generate_by_topic(registry):
    """Generate catalog grouped by source_group."""
    lines = []
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append(CATALOG_FRONTMATTER.format(timestamp=ts))
    lines.append("# Catalog by Topic\n")

    by_topic = {}
    for sid, r in registry.items():
        groups = r.get("source_group", [])
        if isinstance(groups, str):
            groups = [groups]
        if not groups:
            groups = ["uncategorized"]
        for g in groups:
            by_topic.setdefault(g, []).append((sid, r))

    for topic in sorted(by_topic.keys()):
        items = by_topic[topic]
        lines.append(f"## {topic} ({len(items)})\n")
        lines.append("| source_id | Year | Tier | Title |")
        lines.append("|-----------|------|------|-------|")
        for sid, r in sorted(items, key=lambda x: x[1].get("year", 0), reverse=True):
            year = r.get("year", "?")
            tier = tier_label(r.get("venue_tier"))
            title = r.get("title", "?")[:65]
            lines.append(f"| {sid} | {year} | {tier} | {title} |")
        lines.append("")

    return "\n".join(lines)


def generate_by_status(registry):
    """Generate catalog grouped by pipeline_status + reading_depth."""
    lines = []
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append(CATALOG_FRONTMATTER.format(timestamp=ts))
    lines.append("# Catalog by Status\n")

    # Group by reading_depth
    by_depth = {}
    for sid, r in registry.items():
        d = r.get("reading_depth", "none")
        by_depth.setdefault(d, []).append((sid, r))

    for depth in ["deep_read", "full", "methods", "skimmed", "abstract", "none"]:
        items = by_depth.get(depth, [])
        if not items:
            continue
        lines.append(f"## Reading Depth: {depth} ({len(items)})\n")
        lines.append("| source_id | Year | Tier | Ingest | Title |")
        lines.append("|-----------|------|------|--------|-------|")
        for sid, r in sorted(items, key=lambda x: x[1].get("year", 0), reverse=True):
            year = r.get("year", "?")
            tier = tier_label(r.get("venue_tier"))
            ingest = status_icon(r.get("ingest_status"))
            title = r.get("title", "?")[:60]
            lines.append(f"| {sid} | {year} | {tier} | {ingest} | {title} |")
        lines.append("")

    return "\n".join(lines)


def strip_generated_at(content):
    """Strip volatile timestamp lines for stable comparison."""
    import re
    lines = content.split("\n")
    result = []
    for l in lines:
        if l.startswith("generated_at:") or l.startswith("> Generated:"):
            continue
        result.append(l)
    return "\n".join(result)


def should_write(path, new_content):
    """Returns True only if business content differs (ignores generated_at timestamp)."""
    if not path.exists():
        return True
    old = path.read_text(encoding="utf-8")
    return strip_generated_at(old) != strip_generated_at(new_content)


def validate_registry_files(registry, manifest, root=PROJECT_ROOT):
    """Validate curated registry paths against disk and manifest file entries."""
    manifest_paths = {
        str(entry.get("converted_file", "")).replace("\\", "/")
        for entry in manifest.values()
        if isinstance(entry, dict) and entry.get("converted_file")
    }
    issues = []
    for source_id, entry in sorted(registry.items()):
        converted = str(entry.get("converted_file", "")).replace("\\", "/")
        if not converted:
            continue
        try:
            path = local_path(root, converted)
        except ValueError:
            issues.append(f"{source_id}: invalid converted path")
            continue
        if not path.is_file():
            issues.append(f"{source_id}: converted_file missing: {converted}")
        elif converted not in manifest_paths:
            issues.append(f"{source_id}: converted_file absent from manifest: {converted}")
    return issues


def main():
    parser = argparse.ArgumentParser(description="Generate source catalog views")
    parser.add_argument("--check", action="store_true",
                        help="Read-only: report staleness without writing files")
    args = parser.parse_args()

    if not REGISTRY_PATH.exists():
        print(f"[ERROR] Registry not found: {REGISTRY_PATH}")
        print("  Create _meta/source_registry.yml first.")
        sys.exit(1)

    registry = load_registry()
    manifest = load_manifest()
    validation_issues = validate_registry_files(registry, manifest)

    print(f"Registry entries: {len(registry)}")
    print(f"Manifest entries: {len(manifest)}")

    if validation_issues:
        print(f"\n  [ERROR] {len(validation_issues)} registry file binding issue(s):")
        for issue in validation_issues:
            print(f"    - {issue}")
        return 2

    # Generate views
    views = {
        "_meta/source_catalog.md": generate_catalog(registry, manifest),
        "_meta/catalog_by_tier.md": generate_by_tier(registry),
        "_meta/catalog_by_topic.md": generate_by_topic(registry),
        "_meta/catalog_by_status.md": generate_by_status(registry),
    }

    stale_count = 0
    for rel_path, content in views.items():
        out_path = local_path(PROJECT_ROOT, rel_path)
        if args.check:
            if should_write(out_path, content):
                print(f"  [STALE] {rel_path}")
                stale_count += 1
            else:
                print(f"  [OK] {rel_path}")
        else:
            if should_write(out_path, content):
                write_text(out_path, content)
                print(f"  [OK] {rel_path} (updated)")
            else:
                print(f"  [OK] {rel_path} (unchanged)")

    if args.check and stale_count > 0:
        print(f"\n{stale_count} catalog(s) stale — run without --check to regenerate")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
