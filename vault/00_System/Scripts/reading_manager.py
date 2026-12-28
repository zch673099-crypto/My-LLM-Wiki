#!/usr/bin/env python3
"""Reading Manager v2 — full registry integration, validated events, rich pages.

Usage:
    python reading_manager.py check
    python reading_manager.py write
    python reading_manager.py stats
    python reading_manager.py record --source-id <id> --event <event> [--at YYYY-MM-DD]
    python reading_manager.py rate --source-id <id> --value <0-5> [--reason "..."]
    python reading_manager.py void --event-id <id> [--reason "..."]
"""
import argparse
import hashlib
import json
import os
import re
import sys
from wiki_core.io import frontmatter, local_path, sources, write_text
from wiki_core.events import (BADGE_EVENTS, READING_LEVEL_MAP, WORKFLOW_EVENTS, active_events,
                              append_jsonl, build_source_states, generate_event_id, load_jsonl, normalize_events)
from wiki_core.records import display_record, load_records
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

CST = timezone(timedelta(hours=8))
GENERATION_SCHEMA_VERSION = 5
ROOT = Path(__file__).resolve().parent.parent.parent

EVENTS_PATH = ROOT / "_meta" / "reading_events.jsonl"
LOG_PATH = ROOT / "_meta" / "reading_log.md"
DASH_PATH = ROOT / "_meta" / "reading_dashboard.md"
REGISTRY_PATH = ROOT / "_meta" / "source_registry.yml"
FINGERPRINT_PATH = ROOT / "_meta" / ".reading_manager_fingerprint"

LEVEL_LABELS = {0:"未读", 1:"标题摘要", 2:"浏览结论", 3:"关键章节", 4:"全文", 5:"精读"}
VALUE_LABELS = {0:"☆☆☆☆☆", 1:"★☆☆☆☆", 2:"★★☆☆☆", 3:"★★★☆☆", 4:"★★★★☆", 5:"★★★★★"}
EVENT_CN = {"received":"传入","converted":"转换","abstract_read":"读摘要","skimmed":"浏览","methods_read":"读方法",
            "full_read":"全文","deep_read":"精读","audited":"审计","translated":"翻译",
            "wiki_updated":"Wiki写入","reread":"复读","research_value_set":"评级",
            "status_updated":"状态变更","note_created":"创建阅读笔记"}
BADGE_CN = {"translated":"已翻译","audited":"已审计","wiki_updated":"Wiki已更新"}

import yaml


def load_registry():
    return {sid: dict(entry, _source_id=sid) for sid, entry in sources(REGISTRY_PATH).items()}


def reading_level_label(level):
    level = max(0, min(5, int(level)))
    return "●" * level + "○" * (5 - level)


def research_value_label(value):
    return VALUE_LABELS.get(max(0, min(5, int(value))), "☆☆☆☆☆")


def badge_label(badges):
    return "·".join(BADGE_CN[b] for b in sorted(badges) if b in BADGE_CN)


def title_display(sid, registry):
    entry = registry.get(sid, {})
    title = entry.get("title", sid)
    if len(title) > 80:
        title = title[:77] + "..."
    return title


def category_display(sid, registry):
    groups = registry.get(sid, {}).get("source_group", [])
    if not groups:
        return "—"
    TAXONOMY_LABELS = {}
    return ", ".join(TAXONOMY_LABELS.get(g, g) for g in groups)


def next_action(state, registry_prio, goal):
    if goal:
        return goal
    level = state["reading_level"]
    badges = state["badges"]
    value = state["research_value"]
    if level == 0:
        return "阅读摘要"
    if level <= 2 and value >= 4:
        return "建议精读"
    if level >= 4 and "audited" not in badges:
        return "创建 Reading Note"
    if "audited" in badges and "wiki_updated" not in badges:
        return "评估知识沉淀"
    if "wiki_updated" in badges:
        return "已完成"
    return "继续阅读"


# ── File links ──────────────────────────────────────────────

def record_reading_note(source_id, record=None):
    """Return the record-declared Reading Note when it exists and is not an audit."""
    from wiki_core.reading import record_for
    try:
        note = (record if record is not None else record_for(ROOT, source_id)).get("reading_note")
        if note and not note.endswith("_audit.md") and local_path(
                ROOT, note, "04_Source_Notes/Reading_Notes").is_file():
            return Path(note).as_posix()
    except (OSError, ValueError):
        return None
    matches = []
    for path in (ROOT / "04_Source_Notes/Reading_Notes").glob("*.md"):
        if not path.stem.endswith("_audit"):
            try:
                if frontmatter(path).get("source_id") == source_id:
                    matches.append(path.relative_to(ROOT).as_posix())
            except (OSError, ValueError):
                continue
    return matches[0] if len(matches) == 1 else None


def make_file_links(sid, registry, record=None):
    """Build Obsidian wikilinks for all versions of a paper."""
    entry = registry.get(sid, {})
    links = []

    raw = entry.get("raw_file", "")
    if raw:
        links.append(f"[[{raw}|原始{Path(raw).suffix[1:].upper()}]]")
    conv = entry.get("converted_file", "")
    if conv:
        language = frontmatter(local_path(ROOT, conv)).get("language")
        label = "英文转换" if language == "en" else "原文转换"
        links.append(f"[[{conv}|{label}]]")

    from wiki_core.reading import record_for
    if record is None:
        record = record_for(ROOT, sid)
    aid = record.get("translation_file")
    if aid and local_path(ROOT, aid, "03_Raw_Sources/Converted/Translations").is_file():
        links.append(f"[[{aid}|中文翻译]]")

    # reading notes
    declared_note = record_reading_note(sid, record)
    if declared_note:
        links.append(f"[[{declared_note}|阅读笔记]]")
    # wiki pages （from registry — current, not event history)
    wiki_pages = entry.get("wiki_pages", [])
    for wp in wiki_pages[:4]:
        p = Path(str(wp))
        if not p.suffix:
            wp += ".md"
        links.append(f"[[{wp.replace('.md','')}]]")

    return links


# ── Page generation ─────────────────────────────────────────

def _as_cst(as_of=None):
    value = as_of or datetime.now(CST)
    if value.tzinfo is None:
        value = value.replace(tzinfo=CST)
    return value.astimezone(CST)


def report_week_start(as_of=None):
    value = _as_cst(as_of)
    return (value - timedelta(days=value.weekday())).strftime("%Y-%m-%d")


def generate_pages(active, states, registry, as_of=None):
    generated_at = _as_cst(as_of)
    today = generated_at.strftime("%Y-%m-%d")
    week_start = report_week_start(generated_at)

    records, problems = load_records(ROOT)
    if problems:
        raise ValueError(f"Cannot generate pages with invalid records: {sorted(problems)}")
    current = {sid: display_record(ROOT, rec) for sid, rec in records.items()}

    # ── reading_log.md ──
    # Only show events by date (daily activity, NOT cumulative state)
    all_dates = defaultdict(lambda: defaultdict(list))
    for e in active:
        sid = e.get("source_id", "")
        date = (e.get("occurred_at", "") or "")[:10]
        if date and sid:
            all_dates[date][sid].append(e)

    log_lines = [
        "---",
        "generated_by: reading_manager.py",
        f"generated_at: {generated_at.isoformat()}",
        f"generation_schema_version: {GENERATION_SCHEMA_VERSION}",
        "do_not_edit: true",
        "---",
        "",
        "# 文献阅读历史",
        "",
        "> 按日期记录每日阅读活动。点击链接跳转文件。",
        "",
    ]

    for date in sorted(all_dates, reverse=True):
        log_lines.append(f"## {date}")
        log_lines.append("")
        for sid in sorted(all_dates[date]):
            evts = all_dates[date][sid]
            st = states.get(sid, {})
            rv = research_value_label(st.get("research_value", 0))

            title = title_display(sid, registry)
            log_lines.append(f"### {title} {rv}")
            log_lines.append("")

            # 本日活动（中文）
            event_names = [EVENT_CN.get(e["event"], e["event"]) for e in evts]
            log_lines.append(f"- **本日活动**: {' · '.join(event_names)}")

            # 核心贡献
            contrib = registry.get(sid, {}).get("core_contribution", "")
            if contrib:
                log_lines.append(f"- **核心贡献**: {contrib}")

            # 文件链接
            file_links = make_file_links(sid, registry, current.get(sid))
            if file_links:
                log_lines.append(f"- **文件**: {' · '.join(file_links)}")

            log_lines.append("")
        log_lines.append("---")
        log_lines.append("")

    # compact log by merging consecutive separators
    log_text = "\n".join(log_lines)

    # ── reading_dashboard.md ──
    total_registered = len(registry)
    this_week = sum(1 for s in states.values() if (s["last_read_date"] or "") >= week_start)

    dash_lines = [
        "---", "generated_by: reading_manager.py",
        f"generated_at: {generated_at.isoformat()}",
        f"generation_schema_version: {GENERATION_SCHEMA_VERSION}",
        "do_not_edit: true", "---",
        "",
        "# 文献阅读仪表盘",
        f"> 已注册 {total_registered} 篇 · 本周活跃 {this_week}",
        "",
    ]

    # 待读队列
    queue = []
    for sid, st in states.items():
        v = st["research_value"]
        if current.get(sid, {}).get("workflow_mode") == "retain_only":
            continue
        if v >= 4 and st["reading_level"] <= 3:
            queue.append((sid, st))
    queue.sort(key=lambda x: (-x[1]["research_value"], x[0]))

    dash_lines.append("## 待读队列")
    dash_lines.append("")
    if queue:
        dash_lines.append("| 优先 | 价值 | 进度 | 论文 | 下一步 |")
        dash_lines.append("|------|------|------|------|--------|")
        for sid, st in queue:
            entry = registry.get(sid, {})
            prio = entry.get("reading_priority", "—")
            goal = current.get(sid, {}).get("next_action") or entry.get("reading_goal", "")
            dash_lines.append(
                f"| {prio} | {research_value_label(st['research_value'])} | "
                f"{reading_level_label(st['reading_level'])} | "
                f"{title_display(sid, registry)} | {next_action(st, prio, goal)} |"
            )
    else:
        dash_lines.append("暂无待读候选。")
    dash_lines.append("")

    # 全部文献
    all_sorted = sorted(states.items(), key=lambda x: (-x[1]["research_value"], -x[1]["reading_level"], x[0]))
    dash_lines.append("## 全部文献")
    dash_lines.append("")
    dash_lines.append("| 价值 | 进度 | 论文 | 类别 | 状态 | 关联 Wiki |")
    dash_lines.append("|------|------|------|------|------|----------|")
    for sid, st in all_sorted:
        entry = registry.get(sid, {})
        wiki_pages = entry.get("wiki_pages", [])[:3]
        wiki_str = ", ".join(f"[[{p.replace('.md','')}]]" for p in wiki_pages) or "—"
        dash_lines.append(
            f"| {research_value_label(st['research_value'])} | "
            f"{reading_level_label(st['reading_level'])} | "
            f"{title_display(sid, registry)} | {category_display(sid, registry)} | "
            f"{badge_label(st['badges']) or '—'} | {wiki_str} |"
        )
    dash_lines.append("")

    # Stats
    deep_count = sum(1 for s in states.values() if s["reading_level"] == 5)
    audit_count = sum(1 for s in states.values() if "audited" in s["badges"])
    wiki_count = sum(1 for s in states.values() if "wiki_updated" in s["badges"])
    dash_lines.append(f"**统计**: 精读 {deep_count} · 已审计 {audit_count} · Wiki 已更新 {wiki_count}")
    dash_lines.append("")

    dash_text = "\n".join(dash_lines)
    return log_text, dash_text


# ── Fingerprint ─────────────────────────────────────────────

def compute_fingerprint(active, registry, as_of=None):
    data = {
        "schema_version": GENERATION_SCHEMA_VERSION,
        "report_week_start": report_week_start(as_of),
        "events": sorted(active, key=lambda item: (
            str(item.get("occurred_at", "")), str(item.get("event_id", ""))
        )),
        "registry": registry,
    }
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def compute_output_hash(log_text, dash_text):
    # strip generated_at line to avoid timestamp skew
    def strip_ts(text):
        lines = [l for l in text.split("\n") if not l.startswith("generated_at:")]
        return "\n".join(lines)
    return hashlib.sha256((strip_ts(log_text) + strip_ts(dash_text)).encode()).hexdigest()


# ── Validation ──────────────────────────────────────────────

def validate_date(date_str):
    if not date_str:
        return True
    if re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        return True
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$", date_str):
        return True
    return False


def validate_source_id(sid, registry):
    return sid in registry


# ── Command: check ──────────────────────────────────────────

def checked_events():
    events = load_jsonl(EVENTS_PATH)
    if events is None:
        sys.exit(2)
    return events


def require_source(sid, registry):
    if sid not in registry:
        print(f"ERROR: source_id '{sid}' not in registry. Add it to _meta/source_registry.yml first.", file=sys.stderr)
        sys.exit(2)


def cmd_check():
    events = checked_events()

    registry = load_registry()
    active = active_events(events)
    issues = []

    for e in active:
        sid = e.get("source_id", "")
        if sid and not validate_source_id(sid, registry):
            issues.append(f"unknown source_id: {sid} (event {e.get('event_id','?')})")

    if issues:
        for i in issues:
            print(f"WARN: {i}", file=sys.stderr)
        sys.exit(2)

    log_exists = LOG_PATH.exists() and DASH_PATH.exists()
    if not log_exists:
        print("STATUS: pages missing — needs write")
        sys.exit(1)

    as_of = datetime.now(CST)
    input_fp = compute_fingerprint(active, registry, as_of)
    old_fp = FINGERPRINT_PATH.read_text().strip() if FINGERPRINT_PATH.exists() else ""
    if input_fp != old_fp:
        print("STATUS: pages stale — needs write")
        sys.exit(1)

    # output hash check (call generate_pages ONCE to avoid timestamp skew)
    log_old = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else ""
    dash_old = DASH_PATH.read_text(encoding="utf-8") if DASH_PATH.exists() else ""
    states = build_source_states(active, registry)
    log_new, dash_new = generate_pages(active, states, registry, as_of)
    out_old = compute_output_hash(log_old, dash_old)
    out_new = compute_output_hash(log_new, dash_new)
    if out_old != out_new:
        print("STATUS: output modified manually — needs rewrite")
        sys.exit(1)

    print("STATUS: up to date")
    sys.exit(0)


# ── Command: write ──────────────────────────────────────────

def cmd_write():
    events = checked_events()

    registry = load_registry()
    active = active_events(events)
    states = build_source_states(active, registry)

    as_of = datetime.now(CST)
    input_fp = compute_fingerprint(active, registry, as_of)
    old_fp = FINGERPRINT_PATH.read_text().strip() if FINGERPRINT_PATH.exists() else ""

    log_text, dash_text = generate_pages(active, states, registry, as_of)

    if old_fp == input_fp:
        log_old = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else ""
        dash_old = DASH_PATH.read_text(encoding="utf-8") if DASH_PATH.exists() else ""
        out_old = compute_output_hash(log_old, dash_old)
        out_new = compute_output_hash(log_text, dash_text)
        if out_old == out_new:
            print("Pages unchanged")
            return
    write_text(LOG_PATH, log_text)
    write_text(DASH_PATH, dash_text)
    write_text(FINGERPRINT_PATH, input_fp)
    print("Pages written")


# ── Command: stats ──────────────────────────────────────────

def cmd_stats():
    events = checked_events()
    registry = load_registry()
    active = active_events(events)
    states = build_source_states(active, registry)
    deep = sum(1 for s in states.values() if s["reading_level"] == 5)
    print(f"Registry sources: {len(registry)}")
    print(f"Event sources: {len(states)}")
    print(f"Deep read (level 5): {deep}")
    print(f"Total events: {len(active)}")


# ── Command: record ─────────────────────────────────────────

def cmd_record(args):
    registry = load_registry()
    sid = args.source_id
    event = args.event

    valid_events = (
        set(READING_LEVEL_MAP.keys()) | BADGE_EVENTS | WORKFLOW_EVENTS
        | {"reread", "wiki_updated"}
    )
    if event not in valid_events:
        print(f"ERROR: unknown event '{event}'", file=sys.stderr)
        sys.exit(2)

    require_source(sid, registry)

    occurred = args.at if args.at else datetime.now(CST).strftime("%Y-%m-%d")
    if args.at and not validate_date(args.at):
        print(f"ERROR: invalid date format '{args.at}'", file=sys.stderr)
        sys.exit(2)

    # dedup for one-time events
    if event not in (
        "reread", "converted", "translated", "audited", "wiki_updated",
        "research_value_set",
    ):
        existing = load_jsonl(EVENTS_PATH)
        if existing is not None:
            active = active_events(existing)
            for e in active:
                if e.get("source_id") == sid and e.get("event") == event:
                    print(f"SKIP: {event} already recorded for {sid} (void first to re-record)")
                    return

    record = {
        "event_id": generate_event_id(),
        "occurred_at": occurred,
        "source_id": sid,
        "event": event,
    }

    if event == "reread":
        lv = args.level if args.level is not None else 3
        if not 0 <= lv <= 5:
            print("ERROR: reread level must be 0-5", file=sys.stderr)
            sys.exit(2)
        record["level"] = lv
        if args.note:
            record["note"] = args.note

    if event == "wiki_updated" and args.pages:
        record["pages"] = [p.strip() for p in args.pages.split(",")]

    if event in {"converted", "translated"} and args.file:
        record["file"] = args.file

    if event == "converted" and args.quality:
        record["quality"] = args.quality

    if event == "audited" and args.readiness:
        record["readiness"] = args.readiness

    append_jsonl(EVENTS_PATH, record)
    print(f"Recorded: {sid} → {event}")

    if not args.no_refresh:
        cmd_write()


# ── Command: rate ───────────────────────────────────────────

def cmd_rate(args):
    registry = load_registry()
    sid = args.source_id
    value = args.value

    if not 0 <= value <= 5:
        print(f"ERROR: value must be 0-5, got {value}", file=sys.stderr)
        sys.exit(2)

    require_source(sid, registry)

    record = {
        "event_id": generate_event_id(),
        "occurred_at": datetime.now(CST).isoformat(),
        "source_id": sid,
        "event": "research_value_set",
        "value": value,
    }
    if args.reason:
        record["reason"] = args.reason

    append_jsonl(EVENTS_PATH, record)
    print(f"Rated: {sid} → {VALUE_LABELS[value]}")

    if not args.no_refresh:
        cmd_write()


# ── Command: void ───────────────────────────────────────────

def cmd_void(args):
    events = checked_events()

    target = args.event_id
    found = None
    for e in events:
        if e.get("event_id") == target:
            found = e
            break
    if not found:
        print(f"ERROR: event '{target}' not found", file=sys.stderr)
        sys.exit(2)
    if found.get("event") == "event_voided":
        print(f"ERROR: cannot void a tombstone event", file=sys.stderr)
        sys.exit(2)

    # check not already voided
    for e in events:
        if e.get("event") == "event_voided" and e.get("target_event_id") == target and not e.get("voided"):
            print(f"SKIP: event '{target}' already voided")
            return

    tombstone = {
        "event_id": generate_event_id(),
        "occurred_at": datetime.now(CST).isoformat(),
        "event": "event_voided",
        "target_event_id": target,
    }
    if args.reason:
        tombstone["reason"] = args.reason

    append_jsonl(EVENTS_PATH, tombstone)
    print(f"Voided: {target}")

    if not args.no_refresh:
        cmd_write()


# ── Literature Records ─────────────────────────────────────

def load_schema():
    schema_path = ROOT / "_meta" / "literature_record_schema.yml"
    if not schema_path.exists():
        return {}
    if yaml is None:
        return {}
    with open(schema_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def verify_path(rel_path):
    if not rel_path:
        return False
    try:
        return local_path(ROOT, rel_path).is_file()
    except ValueError:
        return False


def validate_record_registry_identity(source_id, record, registry):
    """Validate the record-to-registry identity contract."""
    issues = []
    status = record.get("registry_status")
    registry_ref = record.get("registry_ref")
    if status == "linked":
        if source_id not in registry:
            issues.append("registry_status=linked but source_id is absent from source_registry.yml")
        if registry_ref != source_id:
            issues.append(
                f"registry_ref mismatch: expected '{source_id}', got '{registry_ref}'"
            )
    elif registry_ref is not None and registry_ref != source_id:
        issues.append(
            f"registry_ref mismatch: expected '{source_id}' or null, got '{registry_ref}'"
        )
    return issues


def load_literature_records():
    return load_records(ROOT)


def migrate_record_preview(source_id):
    """Dry-run: show what would be written for one source_id."""
    registry = load_registry()
    events = load_jsonl(EVENTS_PATH)
    if events is None:
        return {"error": "events load failed"}
    active = active_events(events)
    reg_entry = registry.get(source_id, {})
    sid_events = [e for e in active if e.get("source_id") == source_id]

    preview = {
        "type": "literature_progress",
        "record_schema_version": 1,
        "source_id": source_id,
        "registry_ref": source_id if source_id in registry else None,
        "registry_status": "linked" if source_id in registry else "missing",
        "metadata_status": "verified" if source_id in registry else "inferred",
        "title": reg_entry.get("title", ""),
        "authors": [f"{a.get('family','')}, {a.get('given','')}" for a in reg_entry.get("authors", [])],
        "year": reg_entry.get("year", None),
        "source_type": reg_entry.get("source_type", "paper"),
        "added_date": reg_entry.get("downloaded_date", None),
        "priority": reg_entry.get("reading_priority", "none"),
        "raw_status": "present" if reg_entry.get("raw_file") else "unknown",
        "raw_file": reg_entry.get("raw_file", None),
        "conversion_status": "not_started",
        "conversion_quality": "unchecked",
        "converted_file": reg_entry.get("converted_file", None),
        "converted_date": None,
        "translation_status": "not_started",
        "translation_file": None,
        "translation_date": None,
        "reading_status": "unread",
        "reading_note_status": "missing",
        "reading_note": None,
        "reading_note_date": None,
        "deep_read_status": "not_started",
        "deep_read_date": None,
        "audit_status": "not_started",
        "audit_report": None,
        "audit_date": None,
        "source_note_status": "missing",
        "source_note": reg_entry.get("source_note", None),
        "source_note_date": None,
        "wiki_status": "not_ingested",
        "wiki_pages": reg_entry.get("wiki_pages", []),
        "wiki_ingested_date": None,
        "next_action": "",
        "last_updated": datetime.now(CST).isoformat(),
        "provisional_id_basis": None,
    }

    # Derive from events
    for e in sid_events:
        ev = e.get("event", "")
        date = (e.get("occurred_at", "") or "")[:10] or None

        if ev == "converted" and date:
            preview["conversion_status"] = "converted"
            preview["converted_date"] = date
        elif ev == "translated":
            preview["translation_status"] = "draft"
            preview["translation_date"] = preview["translation_date"] or date
            preview["translation_file"] = e.get("file", preview["translation_file"])
        elif ev == "deep_read":
            preview["deep_read_status"] = "completed"
            preview["deep_read_date"] = preview["deep_read_date"] or date
        elif ev == "audited":
            readiness = e.get("readiness", "")
            if "revised" in str(readiness).lower():
                preview["audit_status"] = "completed"
            else:
                preview["audit_status"] = "completed" if readiness else "pending"
            preview["audit_date"] = preview["audit_date"] or date
        elif ev == "wiki_updated":
            preview["wiki_status"] = "ingested"
            preview["wiki_pages"] = e.get("pages", preview["wiki_pages"])
            preview["wiki_ingested_date"] = preview["wiki_ingested_date"] or date
        elif ev == "received":
            pass
        elif ev in READING_LEVEL_MAP:
            lv = READING_LEVEL_MAP[ev]
            if lv >= 4:
                preview["reading_status"] = LV_MAP.get(lv, "full")
            elif lv >= 2:
                preview["reading_status"] = "skimmed"

    LV_MAP = {5: "full", 4: "full", 3: "methods", 2: "skimmed", 1: "abstract", 0: "unread"}

    # Filesystem checks
    conv_file = reg_entry.get("converted_file", "")
    if conv_file:
        path = ROOT / conv_file
        if verify_path(conv_file):
            if not preview["converted_date"]:
                preview["conversion_status"] = "converted"

    # Scan for translation
    trans_dir = ROOT / "03_Raw_Sources/Converted/Translations"
    if conv_file and trans_dir.exists():
        conv_stem = Path(conv_file).stem.replace("_en", "").lower()[:30]
        for tf in trans_dir.rglob("*_zh.md"):
            if conv_stem in tf.name.lower():
                preview["translation_file"] = str(tf.relative_to(ROOT)).replace("\\", "/")
                if not preview["translation_status"] or preview["translation_status"] == "not_started":
                    preview["translation_status"] = "draft"
                break

    # Scan for reading note
    declared_note = record_reading_note(source_id)
    if declared_note:
        preview["reading_note"] = declared_note
        preview["reading_note_status"] = "present"
    # Derive reading_status from registry
    reg_depth = reg_entry.get("reading_depth", "")
    if reg_depth == "deep_read" and preview["reading_status"] == "unread":
        preview["reading_status"] = "full"
    elif reg_depth == "skimmed" and preview["reading_status"] == "unread":
        preview["reading_status"] = "skimmed"

    # Derive ingest/wiki status
    if reg_entry.get("ingest_status") == "wiki_ingested":
        preview["wiki_status"] = "ingested" if not preview["wiki_pages"] else "ingested"

    # next_action
    level = 0
    for e in sid_events:
        if e.get("event") in READING_LEVEL_MAP:
            level = max(level, READING_LEVEL_MAP[e.get("event")])
    if level == 0:
        preview["next_action"] = "阅读摘要"
    elif level <= 2:
        preview["next_action"] = "浏览全文"
    elif level <= 3:
        preview["next_action"] = "完成全文阅读"
    elif "audited" not in [e.get("event") for e in sid_events]:
        preview["next_action"] = "审计阅读笔记"
    elif "wiki_updated" not in [e.get("event") for e in sid_events]:
        preview["next_action"] = "评估 Wiki 摄入"
    else:
        preview["next_action"] = ""

    # observations
    observations = []
    if source_id not in registry:
        observations.append("MISSING: not in registry")
    if not reg_entry.get("raw_file"):
        observations.append("MISSING: raw_file")
    if not conv_file:
        observations.append("MISSING: converted_file")
    if conv_file and not verify_path(conv_file):
        observations.append(f"BROKEN: converted_file not found: {conv_file}")
    if reg_depth == "skimmed" and not any(e.get("event") in READING_LEVEL_MAP for e in sid_events):
        observations.append("LOW_CONFIDENCE: reading_depth from registry only, no event")

    return {"preview": preview, "observations": observations, "event_count": len(sid_events)}


def generate_lit_dashboard(records, registry):
    """Generate _meta/literature_dashboard.md from records."""
    today = datetime.now(CST).strftime("%Y-%m-%d")
    links = []
    for sid, rec in sorted(records.items()):
        rec = display_record(ROOT, rec)
        title = rec.get("title", sid)[:80]
        cv = rec.get("conversion_status", "not_started")
        tv = rec.get("translation_status", "not_started")
        rv = rec.get("reading_status", "unread")
        dv = rec.get("deep_read_status", "not_started")
        if rec.get("workflow_mode") == "retain_only":
            dv += " · 仅保留"
        if rec.get("checkpoint"):
            cp = rec["checkpoint"]
            dv += " " + (cp.get("current_chapter") or cp["phase"])
            dv += " · 暂停" if cp.get("paused") else " · 等待用户" if cp["awaiting_user"] else ""
        av = rec.get("audit_status", "not_started")
        wv = rec.get("wiki_status", "not_ingested")
        rf = rec.get("raw_file", "")
        tf = rec.get("translation_file", "")
        rn = rec.get("reading_note", "")
        wp = ", ".join(f"[[{p.replace('.md','')}]]" for p in (rec.get("wiki_pages") or [])[:3]) or "—"
        sid_link = f"[[_meta/literature_records/{sid}\\|{sid}]]"
        kind = Path(rf).suffix[1:].upper() if rf else ""
        pdf_link = f"[[{rf}\\|{kind or 'Raw'}]]" if rf else "—"
        cv_link = f"[[{rec.get('converted_file','')}\\|Text]]" if rec.get('converted_file') else "—"
        tv_link = f"[[{tf}\\|Translation]]" if tf else "—"
        rn_link = f"[[{rn}\\|Note]]" if rn else "—"
        links.append(f"| {sid_link} | {title} | {rec.get('year','—')} | {pdf_link} | {cv_link} ({cv}) | {tv_link} ({tv}) | {rv} | {dv} | {av} | {wv} | {rn_link} | {wp} |")

    count = len(records)
    content = f"""---
type: generated_literature_dashboard
schema_version: 1
generated_at: {datetime.now(CST).isoformat()}
record_count: {count}
do_not_edit: true
---

# Literature Dashboard

> {count} 篇 · 生成于 {today}

## 全部文献

| Record | 论文 | 年份 | 原件 | Converted | 翻译 | 阅读 | Deep Read | 审计 | Wiki | 笔记 | 关联 Wiki |
|--------|------|------|-----|-----------|------|------|-----------|------|-----|------|----------|
{chr(10).join(links)}

## AI 查询规则

1. 先从本文件定位 source_id
2. 读取 `_meta/literature_records/<source_id>.md`
3. 按文件路径打开原文、翻译或笔记
4. 不将 translation reading_aid 作为正式证据
"""
    return content


def cmd_records(args):
    registry = load_registry()
    records, dup_keys_by_file = load_literature_records()

    if dup_keys_by_file and args.subcmd != "validate":
        raise ValueError(f"Invalid literature records: {dup_keys_by_file}")
    if args.subcmd == "validate":
        schema = load_schema()
        print(f"=== Literature Records Validation ===")
        print(f"Records found: {len(records)}")
        print(f"Schema v{schema.get('schema_version','?')}")
        errors = 0
        warnings = 0
        # Report duplicate YAML keys detected during loading
        for fname, dkeys in dup_keys_by_file.items():
            print(f"  [ERROR] {fname}: invalid record or duplicate YAML keys: {dkeys}")
            errors += 1
        for sid, rec in sorted(records.items()):
            issues = validate_record_registry_identity(sid, rec, registry)
            # Required fields
            for rf in schema.get("required_fields", []):
                val = rec.get(rf)
                if val is None or val == "":
                    issues.append(f"missing {rf}")
            # List fields must be list
            list_fields = ["wiki_pages", "authors"]
            for lf in list_fields:
                if lf in rec and not isinstance(rec.get(lf), list):
                    issues.append(f"{lf} is not a list (got {type(rec.get(lf)).__name__})")
                    rec[lf] = []
            # Enum validation
            enums = schema.get("enums", {})
            for ef, allowed in enums.items():
                if ef in rec and rec[ef] is not None and rec[ef] not in allowed:
                    issues.append(f"invalid {ef}: '{rec[ef]}' (allowed: {allowed})")
            # Invariant: raw_status=present but file missing → ERROR
            if rec.get("raw_status") == "present":
                if not rec.get("raw_file"):
                    issues.append(f"raw_status=present but raw_file is null")
                elif not verify_path(rec["raw_file"]):
                    issues.append(f"raw_status=present but raw_file not found: {rec['raw_file']}")
            # Invariant: conversion done → file must exist
            if rec.get("conversion_status") in ("converted", "checked") and rec.get("converted_file"):
                if not verify_path(rec["converted_file"]):
                    issues.append(f"converted_file not found: {rec['converted_file']}")
            # Invariant: wiki ingested → wiki_pages must be non-empty and pages exist
            if rec.get("wiki_status") == "ingested":
                wps = rec.get("wiki_pages")
                if not wps or len(wps) == 0:
                    issues.append("wiki_status=ingested but wiki_pages is empty")
                else:
                    for wp in wps:
                        if not verify_path(str(wp)):
                            issues.append(f"wiki_page not found: {wp}")
            # Path existence warnings (non-blocking, skip raw_file handled above)
            for pf in ["translation_file", "reading_note", "audit_report"]:
                pv = rec.get(pf)
                if pv and not verify_path(str(pv)):
                    issues.append(f"WARN: {pf} not found: {pv}")
            audit_report = rec.get("audit_report")
            if audit_report and not str(audit_report).startswith(
                "04_Source_Notes/Audit_Reports/"
            ):
                issues.append(
                    "audit_report must be stored under 04_Source_Notes/Audit_Reports/"
                )
            # Invariant: translation_status draft/checked/revised requires file + date
            ts = rec.get("translation_status")
            if ts in ("draft", "checked", "revised"):
                if not rec.get("translation_file"):
                    issues.append(f"translation_status={ts} but translation_file missing")
                if not rec.get("translation_date"):
                    issues.append(f"translation_status={ts} but translation_date missing")
            # Invariant: source_note_status completed requires note + date
            ss = rec.get("source_note_status")
            if ss == "completed":
                if not rec.get("source_note"):
                    issues.append(f"source_note_status=completed but source_note missing")
                if not rec.get("source_note_date"):
                    issues.append(f"source_note_status=completed but source_note_date missing")
            # raw_file missing with raw_status missing/external is OK
            if rec.get("raw_status") not in ("present",) and rec.get("raw_file"):
                if not verify_path(str(rec["raw_file"])):
                    issues.append(f"WARN: raw_file not found: {rec['raw_file']}")
            if issues:
                sev = "ERROR" if any(not i.startswith("WARN:") for i in issues) else "WARN"
                if sev == "ERROR": errors += 1
                else: warnings += 1
                print(f"  [{sev}] {sid}: {'; '.join(issues)}")
            else:
                print(f"  [OK] {sid}")
        if not records:
            print("  No records found (expected: pilot phase)")
        if errors > 0:
            print(f"\n{errors} ERROR(s), {warnings} WARN(s)")
            sys.exit(2)
        elif warnings > 0:
            print(f"\n{warnings} WARN(s)")
            sys.exit(1)
        else:
            print(f"\nAll {len(records)} records OK")
            sys.exit(0)

    elif args.subcmd == "migrate":
        sid = args.source_id
        report = migrate_record_preview(sid)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if args.write:
            rec_dir = ROOT / "_meta" / "literature_records"
            rec_dir.mkdir(parents=True, exist_ok=True)
            rec_path = rec_dir / f"{sid}.md"
            rec = report["preview"]
            lines = ["---"]
            for k, v in rec.items():
                if v is None:
                    lines.append(f"{k}: null")
                elif isinstance(v, list):
                    if len(v) == 0:
                        lines.append(f"{k}: []")
                    else:
                        lines.append(f"{k}:")
                        for item in v:
                            lines.append(f"  - {json.dumps(item, ensure_ascii=False)}")
                elif isinstance(v, str) and ("\\n" in v or ":" in v):
                    lines.append(f'{k}: "{v}"')
                elif isinstance(v, str):
                    lines.append(f'{k}: "{v}"')
                else:
                    lines.append(f"{k}: {json.dumps(v)}")
            lines.append("---\n")
            rec_path.write_text("\n".join(lines), encoding="utf-8")
            print(f"Record written: {rec_path}")

    elif args.subcmd == "dashboard":
        content = generate_lit_dashboard(records, registry)
        dash_path = ROOT / "_meta" / "literature_dashboard.md"
        def stable(text):
            return re.sub(r"(?m)^(generated_at:|> \d+ 篇 · 生成于 ).*$", "", text)
        if dash_path.exists() and stable(dash_path.read_text(encoding="utf-8")) == stable(content):
            print("Dashboard unchanged")
            return
        write_text(dash_path, content)
        print(f"Dashboard written: {dash_path} ({len(records)} records)")

    else:
        print(f"Unknown subcommand: {args.subcmd}", file=sys.stderr)


# ── CLI ─────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Reading Manager v2")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("check")
    sub.add_parser("write")
    sub.add_parser("stats")

    p = sub.add_parser("record")
    p.add_argument("--source-id", required=True)
    p.add_argument("--event", required=True)
    p.add_argument("--at")
    p.add_argument("--level", type=int)
    p.add_argument("--note")
    p.add_argument("--pages")
    p.add_argument("--file")
    p.add_argument("--quality", choices=("A", "B", "C", "D"))
    p.add_argument("--readiness")
    p.add_argument("--no-refresh", action="store_true")

    r = sub.add_parser("rate")
    r.add_argument("--source-id", required=True)
    r.add_argument("--value", type=int, required=True)
    r.add_argument("--reason")
    r.add_argument("--no-refresh", action="store_true")

    v = sub.add_parser("void")
    v.add_argument("--event-id", required=True)
    v.add_argument("--reason")
    v.add_argument("--no-refresh", action="store_true")

    rec = sub.add_parser("records")
    rec_sub = rec.add_subparsers(dest="subcmd")
    rec_validate = rec_sub.add_parser("validate")
    rec_migrate = rec_sub.add_parser("migrate")
    rec_migrate.add_argument("--source-id", required=True)
    rec_migrate.add_argument("--write", action="store_true", help="Write record file (default: dry-run only)")
    rec_dash = rec_sub.add_parser("dashboard")

    args = parser.parse_args()
    if args.command == "check": cmd_check()
    elif args.command == "write": cmd_write()
    elif args.command == "stats": cmd_stats()
    elif args.command == "record": cmd_record(args)
    elif args.command == "rate": cmd_rate(args)
    elif args.command == "void": cmd_void(args)
    elif args.command == "records": cmd_records(args)
    else: parser.print_help()


if __name__ == "__main__":
    main()
