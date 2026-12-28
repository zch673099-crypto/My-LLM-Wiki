#!/usr/bin/env python3
r"""
deep_read_guard.py — fail-closed state machine for Deep Read protocol.

Exit codes: 0=OK, 1=warning, 2=error, 3=illegal transition.

Commands:
  start      --source-id xxx --reading-note path --chapters §1 §2 ...
  recover    --source-id xxx --reading-note path
  status     --source-id xxx [--json]
  transition --source-id xxx --event <evt> [--chapter §N] [--part P] [--total-parts T]
  defer      --source-id xxx --question-id QN --text "..."
  pause      --source-id xxx
  resume     --source-id xxx
  close      --source-id xxx [--abandon --reason "..."]
"""
import argparse, json, sys, time
from pathlib import Path

from wiki_core.io import local_path, unique_pairs
from wiki_core.reading import (
    _has_chapter_marker, _parse_managed_region, read_guard, readiness,
    record_for, save_guard, state_file, valid_parent, verified_checkpoint, validate_sequence, registered_note,
)

SCHEMA_VERSION = 1

VALID_EVENTS = {
    # Phase 0/1: triage + structure
    "present_triage",         "confirm_triage",
    "present_structure",      "confirm_structure",
    # Phase 2: chapter cycle
    "present_chapter",        "confirm_chapter",
    "continue_part",          "archive_chapter",
    # Phase 3/4: synthesis + writeback
    "present_synthesis",      "confirm_synthesis",
    "present_writeback_plan", "confirm_writeback_plan",
    "complete_writeback",
}

TRANSITIONS = {
    # Phase 0: triage
    ("triage_waiting",       "present_triage"):         "triage_presented",
    ("triage_presented",     "confirm_triage"):         "structure_waiting",
    # Phase 1: structure
    ("structure_waiting",    "present_structure"):      "structure_presented",
    ("structure_presented",  "confirm_structure"):      "chapter_ready",
    # Phase 2: chapter cycle
    ("chapter_ready",        "present_chapter"):        "chapter_presented",
    ("chapter_presented",    "continue_part"):          "chapter_presented",
    ("chapter_presented",    "confirm_chapter"):        "chapter_archive_required",
    ("chapter_archive_required","archive_chapter"):     "chapter_archived",
    ("chapter_archived",     "present_chapter"):        "chapter_presented",
    # Phase 2→3: synthesis
    ("chapter_archived",     "present_synthesis"):      "synthesis_presented",
    ("synthesis_ready",      "present_synthesis"):      "synthesis_presented",
    # Phase 3: synthesis
    ("synthesis_presented",  "confirm_synthesis"):      "writeback_plan_ready",
    # Phase 4: writeback
    ("writeback_plan_ready", "present_writeback_plan"): "writeback_plan_presented",
    ("writeback_plan_presented","confirm_writeback_plan"):"writeback_authorized",
    ("writeback_authorized", "complete_writeback"):     "completed",
}

PHASE2_STATES = {"chapter_ready","chapter_presented","chapter_archive_required","chapter_archived"}

# ── helpers ─────────────────────────────────────────────────
ROOT = Path.cwd()

def _load(sid):
    return read_guard(ROOT, sid)


def _save(sid, data):
    validate_sequence(data)
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    save_guard(ROOT, sid, data)


def _require(sid):
    state = _load(sid)
    if state is None:
        raise ValueError(f"No state for {sid}. Run 'start' or 'recover'.")
    if not state_file(ROOT, sid).is_file():
        return verified_checkpoint(ROOT, sid)
    validate_sequence(state)
    note = registered_note(ROOT, sid, record_for(ROOT, sid))
    if local_path(ROOT, state.get("reading_note"), "04_Source_Notes/Reading_Notes") != note:
        raise ValueError("note_path_mismatch")
    return state


def _prepare(args):
    sid = args.source_id
    record = record_for(ROOT, sid)
    parent = None
    if args.parent_context:
        parent = json.loads(local_path(ROOT, args.parent_context).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_pairs)
        if not valid_parent(parent):
            raise ValueError("parent_context_required")
        from manuscript_workspace import ManuscriptWorkspace
        manager = ManuscriptWorkspace(ROOT)
        if manager.reading_check(parent["project_id"])["status"] != "PASS":
            raise ValueError("invalid_parent_routes")
        route = manager.reading_next(parent["project_id"])
        active = route["next"]
        if (not active or active.get("source_id") != sid or active["route_id"] != parent["line_id"]
                or parent["round_id"] != active["route_id"].split(".")[0]
                or parent["route_role"] != ("derived_line" if route["route"]["parent_route_id"] else "mainline")):
            raise ValueError("parent_locked_or_not_current")
    if record.get("workflow_mode") == "manuscript_subordinate" and not parent:
        raise ValueError("parent_context_required")
    reason = readiness(ROOT, sid, record, note_ready=args.note_ready,
                       original_only=args.original_only, parent=parent)
    if reason:
        raise ValueError(reason)
    note = local_path(ROOT, record["reading_note"])
    if Path(args.reading_note).resolve() != note:
        raise ValueError("Reading Note differs from the registered path")
    return note.relative_to(ROOT).as_posix(), parent


def _evt(data: dict, event: str, chapter: str = "", frm: str = "", to: str = ""):
    data.setdefault("events", []).append({
        "event": event, "chapter": chapter,
        "from": frm, "to": to,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })

# ── commands ────────────────────────────────────────────────
EXIT_OK, EXIT_WARN, EXIT_ERR, EXIT_ILLEGAL = 0, 1, 2, 3

def cmd_start(args):
    sid = args.source_id
    if not args.reading_note:
        print("--reading-note is required", file=sys.stderr)
        return EXIT_ERR
    chapters = getattr(args, 'chapters', []) or []
    if not chapters or len(chapters) != len(set(chapters)):
        print("--chapters is required", file=sys.stderr)
        return EXIT_ERR

    existing = _load(sid)
    if existing and not args.resume:
        print(f"State exists. Use --resume or 'recover' command.", file=sys.stderr)
        return EXIT_ILLEGAL

    if not existing and not args.note_ready and record_for(ROOT, sid).get("note_ready_confirmed") is not True:
        print(
            "New Deep Read state requires --note-ready after explicit user confirmation",
            file=sys.stderr,
        )
        return EXIT_ILLEGAL

    if existing:
        if existing.get("paused"):
            return cmd_resume(args)
        return cmd_status(args)
    note, parent = _prepare(args)
    data = {
            "schema_version": SCHEMA_VERSION, "source_id": sid,
            "reading_note": note,
            "workflow_mode": "manuscript_subordinate" if parent else "standalone_paper",
            "parent_context": parent,
            "original_only": args.original_only or record_for(ROOT, sid).get("original_only_confirmed") is True,
            "chapters": chapters,
            "current_chapter": None,
            "next_chapter": chapters[0],
            "current_part": 1, "total_parts": 1,
            "confirmed_chapters": [], "archived_chapters": [],
            "deferred_questions": [],
            "phase": "triage_waiting", "awaiting_user": False,
            "note_ready_confirmed": True,
            "synthesis_confirmed": False, "writeback_plan_confirmed": False,
            "events": [],
        }

    _save(sid, data)
    print(json.dumps({"status": "ok", "phase": data["phase"], "source_id": sid}, ensure_ascii=False))
    return EXIT_OK


def cmd_recover(args):
    """Rebuild state from Reading Note managed region markers."""
    sid = args.source_id
    if not args.reading_note:
        print("--reading-note is required for recovery", file=sys.stderr)
        return EXIT_ERR
    if _load(sid):
        print("Existing checkpoint: use status/resume, not recover", file=sys.stderr)
        return EXIT_ILLEGAL
    if not args.note_ready and record_for(ROOT, sid).get("note_ready_confirmed") is not True:
        print("Marker recovery requires --note-ready", file=sys.stderr)
        return EXIT_ILLEGAL
    note, parent = _prepare(args)
    info = _parse_managed_region(str(ROOT / note), sid)
    if not info:
        print(f"No valid managed region found for {sid} in {args.reading_note}", file=sys.stderr)
        return EXIT_ERR

    chapters = [c["chapter"] for c in info["chapters"]]
    archived = [c["chapter"] for c in info["chapters"] if c["status"] == "archived"]
    confirmed = [c["chapter"] for c in info["chapters"]
                 if c["status"] in ("confirmed", "archived")]  # archived implies confirmed

    if (not chapters or len(set(chapters)) != len(chapters) or archived != chapters[:len(archived)]
            or confirmed != chapters[:len(confirmed)] or len(confirmed) > len(archived) + 1):
        raise ValueError("Empty, duplicate or noncontiguous chapter history")
    if args.chapters:
        if chapters != args.chapters[:len(chapters)] or len(set(args.chapters)) != len(args.chapters):
            raise ValueError("Chapter inventory mismatch")
        chapters = args.chapters
    elif chapters == archived:
        raise ValueError("Provide the full --chapters inventory before synthesis recovery")
    # Find next chapter to present
    next_ch = chapters[0]
    for ch in chapters:
        if ch not in archived:
            next_ch = ch
            break
    else:
        next_ch = None  # all archived → ready for synthesis

    data = {
        "schema_version": SCHEMA_VERSION, "source_id": sid,
        "reading_note": note, "note_ready_confirmed": True,
        "parent_context": parent, "original_only": args.original_only or record_for(ROOT, sid).get("original_only_confirmed") is True,
        "workflow_mode": "manuscript_subordinate" if parent else "standalone_paper",
        "chapters": chapters,
        "current_chapter": None if next_ch else archived[-1] if archived else None,
        "next_chapter": next_ch,
        "current_part": 1, "total_parts": 1,
        "confirmed_chapters": confirmed, "archived_chapters": archived,
        "deferred_questions": info.get("deferred_questions", []),
        "phase": "synthesis_ready" if (next_ch is None and chapters) else "chapter_archived",
        "awaiting_user": False,
        "synthesis_confirmed": False, "writeback_plan_confirmed": False,
        "events": [],
    }
    if len(confirmed) > len(archived):
        data.update(phase="chapter_archive_required", current_chapter=next_ch)
    _evt(data, "recover", "", "", data["phase"])
    _save(sid, data)
    print(json.dumps({"status": "recovered", "phase": data["phase"],
                       "archived": archived, "next_chapter": next_ch,
                       "deferred_count": len(data["deferred_questions"])},
                     ensure_ascii=False))
    return EXIT_OK


def cmd_status(args):
    sid = args.source_id
    data = _load(sid)
    if data is None:
        print(json.dumps({"error": "no state file", "source_id": sid}, ensure_ascii=False))
        return EXIT_ERR
    if getattr(args, 'json', False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"Phase: {data['phase']}  next: {data.get('next_chapter','?')}")
        print(f"Confirmed: {data.get('confirmed_chapters',[])}")
        print(f"Archived: {data.get('archived_chapters',[])}")
        print(f"Deferred: {[d['question_id'] for d in data.get('deferred_questions',[])]}")
        print(f"awaiting_user: {data.get('awaiting_user',False)}")
    return EXIT_OK


def cmd_transition(args):
    sid, event = args.source_id, args.event
    chapter = getattr(args, 'chapter', None)
    part = getattr(args, 'part', 1)
    total_parts = getattr(args, 'total_parts', None)

    data = _require(sid)

    current = data["phase"]

    if data.get("paused"):
        print(f"Paused at {data.get('paused_from', current)}. Use 'resume'.", file=sys.stderr)
        return EXIT_ILLEGAL

    # awaiting_user guard: phase-driven allowed events
    AWAITING_ALLOWED = {
        "triage_presented":       {"confirm_triage"},
        "structure_presented":    {"confirm_structure"},
        "chapter_presented":      {"confirm_chapter","archive_chapter","continue_part"},
        "synthesis_presented":    {"confirm_synthesis"},
        "writeback_plan_presented":{"confirm_writeback_plan"},
    }
    if data.get("awaiting_user"):
        allowed = AWAITING_ALLOWED.get(current, set())
        if event not in allowed:
            print(f"awaiting_user=true (phase={current}): allowed={sorted(allowed)}, got '{event}'",
                  file=sys.stderr)
            return EXIT_ILLEGAL

    if event not in VALID_EVENTS:
        print(f"Unknown event: {event}", file=sys.stderr)
        return EXIT_ERR

    key = (current, event)
    if key not in TRANSITIONS:
        print(f"Illegal: {current} + {event}", file=sys.stderr)
        return EXIT_ILLEGAL

    new_state = TRANSITIONS[key]

    # ── Phase 0/1: triage + structure (non-chapter events) ──
    if event in ("present_triage", "confirm_triage", "present_structure", "confirm_structure"):
        data["awaiting_user"] = event.startswith("present_")

    # ── present_chapter (Phase 2 only) ──
    elif event == "present_chapter":
        if part != 1 or (total_parts is not None and total_parts < 1):
            return EXIT_ILLEGAL
        # Only allow presenting next_chapter
        expected = data.get("next_chapter")
        if not expected:
            print("No next chapter — all chapters archived?", file=sys.stderr)
            return EXIT_ILLEGAL
        if chapter and chapter != expected:
            print(f"Expected next chapter={expected}, got {chapter}", file=sys.stderr)
            return EXIT_ILLEGAL
        chapter = expected
        if chapter not in data.get("chapters", []):
            print(f"Chapter {chapter} not in chapters {data['chapters']}", file=sys.stderr)
            return EXIT_ERR
        if chapter in data.get("archived_chapters", []):
            print(f"Chapter {chapter} already archived", file=sys.stderr)
            return EXIT_ILLEGAL
        data["current_chapter"] = chapter
        data["current_part"] = part
        data["total_parts"] = total_parts or part
        data["awaiting_user"] = True

    # ── continue_part: advance to next part within a chapter ──
    elif event == "continue_part":
        ch = data.get("current_chapter")
        if not ch:
            print("No current chapter", file=sys.stderr)
            return EXIT_ERR
        cp = data.get("current_part", 1)
        tp = data.get("total_parts", 1)
        if cp >= tp:
            print(f"Already at last part ({cp}/{tp}). Use confirm_chapter.", file=sys.stderr)
            return EXIT_ILLEGAL
        data["current_part"] = cp + 1
        data["awaiting_user"] = True

    # ── confirm_chapter (only when current_part == total_parts) ──
    elif event == "confirm_chapter":
        ch = chapter or data.get("current_chapter")
        if not ch:
            print("No chapter to confirm", file=sys.stderr)
            return EXIT_ERR
        if current not in ("chapter_presented",):
            print(f"confirm_chapter only from chapter_presented, not {current}", file=sys.stderr)
            return EXIT_ILLEGAL
        if ch != data.get("current_chapter"):
            print(f"Confirming {ch} but presented {data.get('current_chapter')}", file=sys.stderr)
            return EXIT_ILLEGAL
        cp = data.get("current_part", 1)
        tp = data.get("total_parts", 1)
        if cp < tp:
            print(f"Part {cp}/{tp} — use continue_part, not confirm_chapter", file=sys.stderr)
            return EXIT_ILLEGAL
        if ch not in data.setdefault("confirmed_chapters", []):
            data["confirmed_chapters"].append(ch)
        data["awaiting_user"] = False
        data["current_chapter"] = ch

    # ── archive_chapter ──
    elif event == "archive_chapter":
        ch = chapter or data.get("current_chapter")
        if not ch:
            print("No chapter to archive", file=sys.stderr)
            return EXIT_ERR
        if ch != data.get("current_chapter"):
            print(f"Archive {ch} but current is {data.get('current_chapter')}", file=sys.stderr)
            return EXIT_ILLEGAL
        if ch not in data.get("confirmed_chapters", []):
            print(f"Chapter {ch} not yet confirmed", file=sys.stderr)
            return EXIT_ILLEGAL

        note = data.get("reading_note")
        if not note:
            print("No reading_note configured — cannot verify archive markers", file=sys.stderr)
            return EXIT_ERR
        if not _has_chapter_marker(str(local_path(ROOT, note, "04_Source_Notes/Reading_Notes")), sid, ch, "archived"):
            print(f"Archive marker for {ch} not found in managed region of {note}", file=sys.stderr)
            return EXIT_ERR

        if ch not in data.setdefault("archived_chapters", []):
            data["archived_chapters"].append(ch)

        # Set next_chapter
        chapters = data.get("chapters", [])
        archived = data.get("archived_chapters", [])
        next_ch = None
        for c in chapters:
            if c not in archived:
                next_ch = c
                break
        data["next_chapter"] = next_ch
        if next_ch is None:
            new_state = "synthesis_ready"  # override: all archived → synthesis

    # ── present_synthesis ──
    elif event == "present_synthesis":
        all_ch = set(data.get("chapters", []))
        arch = set(data.get("archived_chapters", []))
        if not all_ch:
            print("No chapters declared", file=sys.stderr)
            return EXIT_ERR
        if all_ch - arch:
            print(f"Not all archived. Missing: {sorted(all_ch - arch)}", file=sys.stderr)
            return EXIT_ILLEGAL
        data["awaiting_user"] = True

    # ── confirm_synthesis ──
    elif event == "confirm_synthesis":
        data["synthesis_confirmed"] = True
        data["awaiting_user"] = False

    # ── present_writeback_plan ──
    elif event == "present_writeback_plan":
        if not data.get("synthesis_confirmed"):
            print("Synthesis not confirmed", file=sys.stderr)
            return EXIT_ILLEGAL
        data["awaiting_user"] = True

    # ── confirm_writeback_plan ──
    elif event == "confirm_writeback_plan":
        data["writeback_plan_confirmed"] = True
        data["awaiting_user"] = False

    # ── complete_writeback ──
    elif event == "complete_writeback":
        if not data.get("writeback_plan_confirmed"):
            print("Writeback plan not confirmed", file=sys.stderr)
            return EXIT_ILLEGAL

    _evt(data, event, chapter or data.get("current_chapter") or "", current, new_state)
    data["phase"] = new_state
    _save(sid, data)

    print(json.dumps({"status": "ok", "from": current, "to": new_state, "event": event},
                     ensure_ascii=False))
    return EXIT_OK


def cmd_defer(args):
    sid = args.source_id
    data = _require(sid)
    # Only allowed in Phase 2
    if data.get("paused") or data["phase"] not in PHASE2_STATES:
        print(f"defer only allowed in Phase 2, current: {data['phase']}", file=sys.stderr)
        return EXIT_ILLEGAL

    qid = args.question_id
    text = args.text if hasattr(args, 'text') else ""
    ch = data.get("current_chapter", "?")

    data.setdefault("deferred_questions", []).append({
        "question_id": qid, "raised_in": ch, "question": text,
        "status": "deferred",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    _evt(data, "defer", ch)
    _save(sid, data)
    print(json.dumps({"status": "ok", "question_id": qid,
                       "deferred_count": len(data["deferred_questions"])}, ensure_ascii=False))
    return EXIT_OK


def cmd_pause(args):
    sid = args.source_id
    data = _require(sid)
    if data.get("paused") or data["phase"] in {"completed", "closed", "abandoned"}:
        return EXIT_ILLEGAL
    data["paused"] = True
    data["paused_from"] = data["phase"]
    _evt(data, "pause", "", data["phase"], "paused")
    _save(sid, data)
    print(json.dumps({"status": "paused", "from": data["phase"]}, ensure_ascii=False))
    return EXIT_OK


def cmd_resume(args):
    sid = args.source_id
    data = _require(sid)
    if not data.get("paused"):
        print("Not paused", file=sys.stderr)
        return EXIT_ERR
    if not data.get("note_ready_confirmed"):
        if not getattr(args, "note_ready", False):
            print(
                "Legacy paused state requires --note-ready before resume",
                file=sys.stderr,
            )
            return EXIT_ILLEGAL
        data["note_ready_confirmed"] = True
    prev = data.pop("paused_from", data["phase"])
    data["paused"] = False
    data["phase"] = prev
    _evt(data, "resume", "", "paused", prev)
    _save(sid, data)
    print(json.dumps({"status": "resumed", "phase": prev}, ensure_ascii=False))
    return EXIT_OK


def cmd_close(args):
    sid = args.source_id
    data = _require(sid)

    if getattr(args, 'abandon', False):
        reason = getattr(args, 'reason', 'user_abandoned')
        _evt(data, "abandon", "", data["phase"], "abandoned")
        data.pop("paused_from", None)
        data["paused"] = False
        data["awaiting_user"] = False
        data["phase"] = "abandoned"
        data["abandon_reason"] = reason
        _save(sid, data)
        print(json.dumps({"status": "abandoned", "reason": reason}, ensure_ascii=False))
        return EXIT_OK

    if data["phase"] != "completed":
        print(f"Cannot close from '{data['phase']}'. Must be completed or use --abandon.",
              file=sys.stderr)
        return EXIT_ILLEGAL

    _evt(data, "close", "", data["phase"], "closed")
    data["phase"] = "closed"
    _save(sid, data)
    print(json.dumps({"status": "closed"}, ensure_ascii=False))
    return EXIT_OK


# ── CLI ─────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Deep Read State Guard")
    sub = parser.add_subparsers(dest="command")

    p_start = sub.add_parser("start")
    p_start.add_argument("--source-id", required=True)
    p_start.add_argument("--reading-note", required=True)
    p_start.add_argument("--chapters", nargs="*", required=True)
    p_start.add_argument("--resume", action="store_true")
    p_start.add_argument(
        "--note-ready", action="store_true",
        help="confirm that the user explicitly authorized Deep Read to start",
    )

    p_recover = sub.add_parser("recover")
    p_recover.add_argument("--source-id", required=True)
    p_recover.add_argument("--reading-note", required=True)

    p_recover.add_argument("--chapters", nargs="+")
    p_recover.add_argument("--note-ready", action="store_true")
    for parser_ in (p_start, p_recover):
        parser_.add_argument("--original-only", action="store_true")
        parser_.add_argument("--parent-context", help="path to a confirmed parent context JSON in this vault")

    p_migrate = sub.add_parser("migrate")
    p_migrate.add_argument("--source-id", required=True)
    p_migrate.add_argument("--apply", action="store_true")
    p_status = sub.add_parser("status")
    p_status.add_argument("--source-id", required=True)
    p_status.add_argument("--json", action="store_true")

    p_trans = sub.add_parser("transition")
    p_trans.add_argument("--source-id", required=True)
    p_trans.add_argument("--event", required=True)
    p_trans.add_argument("--chapter")
    p_trans.add_argument("--part", type=int, default=1)
    p_trans.add_argument("--total-parts", type=int)

    p_defer = sub.add_parser("defer")
    p_defer.add_argument("--source-id", required=True)
    p_defer.add_argument("--question-id", required=True)
    p_defer.add_argument("--text", default="")

    p_pause = sub.add_parser("pause")
    p_pause.add_argument("--source-id", required=True)

    p_resume = sub.add_parser("resume")
    p_resume.add_argument("--source-id", required=True)
    p_resume.add_argument(
        "--note-ready", action="store_true",
        help="confirm note readiness when resuming a legacy pre-gate state",
    )

    p_close = sub.add_parser("close")
    p_close.add_argument("--source-id", required=True)
    p_close.add_argument("--abandon", action="store_true")
    p_close.add_argument("--reason", default="user_abandoned")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return EXIT_ERR

    try:
        if not (ROOT / ".obsidian").is_dir() and not (ROOT / "_meta/source_registry.yml").is_file():
            raise ValueError("Run from the vault root; no parent directory search")
        if args.command == "migrate":
            sid = args.source_id
            state = verified_checkpoint(ROOT, sid)
            path = state_file(ROOT, sid)
            action = "exists" if path.is_file() else "verified"
            if args.apply and not path.is_file():
                state["reading_note"] = state["reading_note"].replace("\\", "/")
                save_guard(ROOT, sid, state)
                action = "migrated"
            print(json.dumps({"source_id": sid, "status": action, "phase": state["phase"]}))
            return EXIT_OK
        cmds = {"start": cmd_start, "recover": cmd_recover, "status": cmd_status,
                "transition": cmd_transition, "defer": cmd_defer,
                "pause": cmd_pause, "resume": cmd_resume, "close": cmd_close}
        return cmds[args.command](args)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return EXIT_ERR

if __name__ == "__main__":
    sys.exit(main())
