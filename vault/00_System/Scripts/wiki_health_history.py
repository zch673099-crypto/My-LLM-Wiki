#!/usr/bin/env python3
"""Wiki Health History — snapshot-based evolution tracker.

Usage:
    python wiki_health_history.py check          # Read-only health report
    python wiki_health_history.py snapshot       # Append formal stage (requires clean commit)
    python wiki_health_history.py rebuild        # Rebuild evolution page from JSONL
    python wiki_health_history.py bootstrap --from-git  # Rebuild historical stages from git log
"""
import argparse
import json
import os
import re
import subprocess
import sys
import uuid
from wiki_core.files import local_path
from wiki_core.events import append_jsonl
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

CST = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent.parent
SNAPSHOTS_PATH = ROOT / "_meta" / "wiki_health_snapshots.jsonl"
EVOLUTION_PATH = ROOT / "_meta" / "wiki_evolution.md"
INDEX_PATH = ROOT / "index.md"

WIKI_DIRS = {"concepts", "methods", "synthesis", "references", "questions"}

HISTORICAL_DIRS = {
    "05_Wiki/Concepts": "concepts",
    "05_Wiki/Methods": "methods",
    "05_Wiki/Claims": "synthesis",
    "05_Wiki/References": "references",
    "05_Wiki/Questions": "questions",
}


def load_jsonl(path):
    if not path.exists():
        return []
    records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def count_wiki():
    """Count files in each wiki directory."""
    counts = {}
    for d in WIKI_DIRS:
        p = ROOT / d
        counts[d] = len(list(p.glob("*.md"))) if p.exists() else 0
    return counts


def count_index_entries(index_path=INDEX_PATH):
    """Count unique Wiki page entries in index.md."""
    if not index_path.exists():
        return {}
    text = index_path.read_text(encoding="utf-8")
    counts = {}
    for d in WIKI_DIRS:
        targets = re.findall(rf"\[\[{d}/([^\]|#^]+)", text)
        counts[d] = len(set(targets))
    return counts


def index_duplicate_entries(index_path=INDEX_PATH):
    """Return duplicate canonical Wiki paths in the index."""
    if not index_path.exists():
        return []
    text = index_path.read_text(encoding="utf-8")
    targets = re.findall(r"\[\[((?:concepts|methods|synthesis|questions)/[^\]|#^]+)", text)
    grouped = defaultdict(int)
    for target in targets:
        grouped[target] += 1
    return sorted(target for target, count in grouped.items() if count > 1)


VAULT_SCAN_EXCLUDES = {
    ".git", "node_modules", "dist", "__pycache__", ".claude", ".obsidian", "00_System/Cache"
}


def build_vault_file_index(root=ROOT):
    """Build Obsidian-style basename lookup without traversing caches/plugins."""
    by_name = defaultdict(list)
    by_stem = defaultdict(list)
    excluded_names = {".git", "node_modules", "dist", "__pycache__", ".obsidian"}
    for current, dirs, files in os.walk(root, onerror=lambda _exc: None):
        current_path = Path(current)
        rel_current = current_path.relative_to(root).as_posix() if current_path != root else ""
        dirs[:] = [
            name for name in dirs
            if name not in excluded_names
            and name.casefold() != ".dialogue"
            and not (current_path / name).is_symlink()
            and (current_path / name).resolve() == current_path / name
            and not (rel_current == ".claude" and name == "tmp")
            and not (rel_current == "00_System" and name == "Cache")
        ]
        for name in files:
            path = current_path / name
            rel = path.relative_to(root).as_posix()
            by_name[name].append(rel)
            by_stem[path.stem].append(rel)
    return by_name, by_stem


def resolve_wikilink(link, root=ROOT, file_index=None):
    """Resolve one Obsidian wikilink target as valid, broken, or ambiguous."""
    target = link.strip().replace("\\", "/")
    if ".dialogue" in target.casefold().split("/"):
        return "broken", []
    if not target:
        return "valid", []
    by_name, by_stem = file_index or build_vault_file_index(root)
    if "/" in target:
        try:
            candidates = [local_path(root, target)]
        except (ValueError, OSError):
            return "broken", []
        if not Path(target).suffix:
            candidates.append(local_path(root, target + ".md"))
        matches = [p.relative_to(root).as_posix() for p in candidates if p.is_file()]
    else:
        matches = list(by_name.get(target, []))
        matches.extend(by_stem.get(target, []))
    matches = sorted(set(matches))
    if not matches:
        return "broken", []
    if len(matches) > 1:
        return "ambiguous", matches
    return "valid", matches


def link_diagnostics(root=ROOT):
    """Return detailed link failures across persistent Wiki pages."""
    file_index = build_vault_file_index(root)
    diagnostics = []
    for d in sorted(WIKI_DIRS):
        path = local_path(root, d)
        if not path.exists():
            continue
        for source in sorted(path.glob("*.md")):
            text = local_path(root, source.relative_to(root).as_posix()).read_text(encoding="utf-8")
            for match in re.finditer(r"!?\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(?:\|[^\]]*)?\]\]", text):
                target = match.group(1).strip()
                status, matches = resolve_wikilink(target, root, file_index)
                if status != "valid":
                    diagnostics.append({
                        "status": status,
                        "source": source.relative_to(root).as_posix(),
                        "line": text.count("\n", 0, match.start()) + 1,
                        "raw_link": match.group(0),
                        "target": target,
                        "matches": matches,
                    })
    return diagnostics


def link_plan(root=ROOT):
    """Read-only preview. Never choose between two Markdown notes or rewrite embeds."""
    for row in link_diagnostics(root):
        notes = [p for p in row["matches"] if p.endswith(".md")]
        suggested = None
        if (row["status"] == "ambiguous" and len(notes) == 1 and notes[0].startswith("references/")
                and not row["raw_link"].startswith("!") and all(
                    p.lower().endswith((".md", ".pdf")) for p in row["matches"])):
            suggested = row["raw_link"].replace(row["target"], notes[0][:-3], 1)
        yield {**row, "proposed": suggested}


def review_plan(root, project_id):
    """List exactly what needs a human choice. Never edit a link or infer a citation."""
    from manuscript_workspace import ManuscriptWorkspace
    manager = ManuscriptWorkspace(root)
    desk = manager._load_literature_routes(project_id)
    pending = [item for item in desk["lineage_edges"] if item["relation"] == "pending"]
    hints = list(link_plan(root))
    return {"project_id": project_id, "read_only": True, "links": hints,
            "pending_lineage": pending,
            "counts": {"link_findings": len(hints), "pending_lineage": len(pending)}}


def check_broken_links(root=ROOT):
    """Count genuinely unresolved wikilinks across Wiki pages."""
    return sum(1 for item in link_diagnostics(root) if item["status"] == "broken")


def source_link_coverage():
    """Fraction of concepts+methods+synthesis pages with at least one valid source path."""
    total = 0
    covered = 0
    for d in ["concepts", "methods", "synthesis"]:
        p = ROOT / d
        if not p.exists():
            continue
        for f in p.glob("*.md"):
            total += 1
            text = f.read_text(encoding="utf-8")
            # Check for authoritative source: file path pattern in frontmatter or source section
            if re.search(r"(converted_file|original_file|raw_file|权威文本|原文):\s*[\"\']?03_Raw", text):
                covered += 1
            elif re.search(r"source:\s*[\"\']?03_Raw", text):
                covered += 1
            elif re.search(r"\[\[03_Raw_Sources/", text):
                covered += 1
    return covered / total if total > 0 else 0


def precise_locator_coverage():
    """Fraction of wiki pages with section/table/figure/page locators."""
    total = 0
    with_locator = 0
    for d in ["concepts", "methods", "synthesis"]:
        p = ROOT / d
        if not p.exists():
            continue
        for f in p.glob("*.md"):
            total += 1
            text = f.read_text(encoding="utf-8")
            if re.search(r"§\d|Table \d|Figure \d|Fig\. \d|line[s]? \d|¶\d|章节", text):
                with_locator += 1
    return with_locator / total if total > 0 else 0


def git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True
        ).strip()
    except Exception:
        return None


def git_clean():
    try:
        out = subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=str(ROOT), text=True
        )
        return len(out.strip()) == 0
    except Exception:
        return False


def git_log_commits():
    """Return list of (commit_hash, date) from git log, oldest first."""
    try:
        out = subprocess.check_output(
            ["git", "log", "--reverse", "--format=%H %aI"],
            cwd=str(ROOT), text=True,
        )
        commits = []
        for line in out.strip().split("\n"):
            if not line.strip():
                continue
            parts = line.split()
            commits.append((parts[0], parts[1][:10]))
        return commits
    except Exception:
        return []


def count_at_commit(commit, path):
    """Count *.md files in a directory at a given commit."""
    try:
        out = subprocess.check_output(
            ["git", "ls-tree", "--name-only", commit, path],
            cwd=str(ROOT), text=True,
        )
        files = [f for f in out.strip().split("\n") if f.endswith(".md")]
        return len(files)
    except Exception:
        return 0


def cmd_check():
    counts = count_wiki()
    idx_counts = count_index_entries()
    diagnostics = link_diagnostics()
    broken_items = [item for item in diagnostics if item["status"] == "broken"]
    ambiguous_items = [item for item in diagnostics if item["status"] == "ambiguous"]
    broken = len(broken_items)
    duplicates = index_duplicate_entries()
    cov = source_link_coverage()
    precise = precise_locator_coverage()

    print("=== Wiki Health Check ===")
    for d in sorted(WIKI_DIRS):
        c = counts.get(d, 0)
        i = idx_counts.get(d, 0)
        delta = c - i
        if d == "references":
            flag = "not indexed by policy"
        else:
            flag = "OK" if delta == 0 else f"MISMATCH off by {delta}"
        print(f"  {d}: {c} files, {i} in index {flag}")
    print(f"  broken_links: {broken}")
    print(f"  ambiguous_links: {len(ambiguous_items)}")
    print(f"  duplicate_index_entries: {len(duplicates)}")
    for item in broken_items:
        print(f"    BROKEN {item['source']} -> {item['target']}")
    for target in duplicates:
        print(f"    DUPLICATE index -> {target}")
    print(f"  source_link_coverage: {cov:.2f}")
    print(f"  precise_locator_coverage: {precise:.2f}")
    print(f"  working_tree_clean: {git_clean()}")

    # references/ are not required in index per CLAUDE.md
    check_dirs = WIKI_DIRS - {"references"}
    if duplicates or any(counts.get(d, 0) != idx_counts.get(d, 0) for d in check_dirs):
        print("STATUS: index out of sync — needs fix")
        sys.exit(2)
    if broken > 0:
        print(f"STATUS: {broken} broken links")
        sys.exit(2)
    if cov < 0.80 or precise < 0.25:
        print(f"STATUS: coverage below threshold (source={cov:.0%}, locator={precise:.0%})")
        sys.exit(3)
    print("STATUS: healthy")
    sys.exit(0)


def cmd_snapshot():
    if not git_clean():
        print("ERROR: working tree is dirty. Commit changes first.", file=sys.stderr)
        sys.exit(2)

    commit = git_commit()
    if not commit:
        print("ERROR: cannot determine current commit", file=sys.stderr)
        sys.exit(2)

    existing = load_jsonl(SNAPSHOTS_PATH)
    for s in existing:
        if s.get("commit") == commit:
            print(f"SKIP: commit {commit[:7]} already has a snapshot (stage {s['stage_id']})")
            return

    counts = count_wiki()
    idx_counts = count_index_entries()
    broken = check_broken_links()
    cov = source_link_coverage()
    precise = precise_locator_coverage()

    issues = []
    for d in sorted(WIKI_DIRS):
        if counts.get(d, 0) != idx_counts.get(d, 0):
            issues.append({
                "issue_id": f"idx_mismatch_{d}",
                "desc": f"index mismatch: {d} {counts[d]} files, {idx_counts[d]} in index",
            })

    prev_stage = existing[-1]["stage_id"] if existing else None
    stage_num = len(existing) + 1

    record = {
        "stage_id": f"stage_{stage_num:03d}",
        "date": datetime.now(CST).strftime("%Y-%m-%d"),
        "commit": commit,
        "working_tree_clean": True,
        "counts": counts,
        "index_counts": idx_counts,
        "broken_links": broken,
        "source_link_coverage": round(cov, 3),
        "precise_locator_coverage": round(precise, 3),
        "open_issues": issues,
        "resolved_issues": [],
        "previous_stage": prev_stage,
    }
    append_jsonl(SNAPSHOTS_PATH, record)
    print(f"Snapshot saved: {record['stage_id']} at {commit[:7]}")
    cmd_rebuild()


def cmd_rebuild():
    records = load_jsonl(SNAPSHOTS_PATH)
    if not records:
        print("No snapshots to rebuild from.")
        return

    lines = [
        "---",
        "generated_by: wiki_health_history.py",
        f"generated_at: {datetime.now(CST).isoformat()}",
        "do_not_edit: true",
        "---",
        "",
        "# Wiki 演化历史",
        "",
        "> 由 `wiki_health_history.py` 从 `_meta/wiki_health_snapshots.jsonl` 生成。",
        "",
        "| 阶段 | 日期 | Commit | Concepts | Methods | Synthesis | References | Questions | 断链 | 来源覆盖 |",
        "|------|------|--------|----------|---------|-----------|------------|-----------|------|---------|",
    ]
    for r in records:
        c = r["counts"]
        lines.append(
            f"| {r['stage_id']} | {r['date']} | {r['commit'][:7]} "
            f"| {c.get('concepts','?')} | {c.get('methods','?')} | {c.get('synthesis','?')} "
            f"| {c.get('references','?')} | {c.get('questions','?')} "
            f"| {r.get('broken_links','?')} | {r.get('source_link_coverage','?')} |"
        )
    lines.append("")
    text = "\n".join(lines)
    old = EVOLUTION_PATH.read_text(encoding="utf-8") if EVOLUTION_PATH.exists() else ""
    if text != old:
        EVOLUTION_PATH.write_text(text, encoding="utf-8")
        print(f"Evolution page updated: {EVOLUTION_PATH}")
    else:
        print("Evolution page unchanged")


def cmd_bootstrap():
    commits = git_log_commits()
    if not commits:
        print("ERROR: no git history found", file=sys.stderr)
        sys.exit(2)

    dates = sorted({day for _, day in commits})
    stages_def = [("stage_%03d" % (i+1), day, "Local checkpoint") for i,day in enumerate(sorted({dates[0],dates[-1]}))]

    if SNAPSHOTS_PATH.exists():
        print("SKIP: snapshots already exist. Use --force to overwrite.")
        return

    records = []
    for stage_id, date, desc in stages_def:
        # Find the last commit on or before this date
        commit = None
        for h, d in reversed(commits):
            if d <= date:
                commit = h
                break
        if not commit:
            continue

        counts = {}
        for d in WIKI_DIRS:
            counts[d] = count_at_commit(commit, d)
        # Also check historical paths
        for old, new in HISTORICAL_DIRS.items():
            c = count_at_commit(commit, old)
            if c > 0:
                counts[new] = counts.get(new, 0) + c

        records.append({
            "stage_id": stage_id,
            "date": date,
            "description": desc,
            "commit": commit,
            "working_tree_clean": True,
            "counts": counts,
            "index_counts": {},
            "broken_links": 0,
            "source_link_coverage": 0,
            "precise_locator_coverage": 0,
            "open_issues": [],
            "resolved_issues": [],
            "previous_stage": records[-1]["stage_id"] if records else None,
        })

    for r in records:
        append_jsonl(SNAPSHOTS_PATH, r)
    print(f"Bootstrapped {len(records)} historical stages")
    cmd_rebuild()


def main():
    parser = argparse.ArgumentParser(description="Wiki Health History")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check")
    sub.add_parser("link-plan", help="preview ambiguous backlinks; never write")
    sub.add_parser("review-plan", help="preview link and lineage evidence gaps").add_argument(
        "--project-id", required=True)
    sub.add_parser("snapshot")
    sub.add_parser("rebuild")
    p = sub.add_parser("bootstrap")
    p.add_argument("--from-git", action="store_true")
    p.add_argument("--force", action="store_true")
    args = parser.parse_args()

    if args.command == "check":
        cmd_check()
    elif args.command == "link-plan":
        print(json.dumps(list(link_plan()), ensure_ascii=False, indent=2))
    elif args.command == "review-plan":
        print(json.dumps(review_plan(ROOT, args.project_id), ensure_ascii=False, indent=2))
    elif args.command == "snapshot":
        cmd_snapshot()
    elif args.command == "rebuild":
        cmd_rebuild()
    elif args.command == "bootstrap":
        cmd_bootstrap()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
