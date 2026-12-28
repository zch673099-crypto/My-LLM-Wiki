"""Persistent, client-neutral chapter checkpoints and common paper readiness gates."""
from __future__ import annotations

import json
from pathlib import Path
import re

from .io import frontmatter, local_path, sha256_file, sources, unique_pairs, write_json

STATE_DIR = "_meta/reading_state"
LEGACY_DIR = ".claude/tmp/deep-read"
TERMINAL = {"completed", "closed", "abandoned"}
PHASES = TERMINAL | {
    "triage_waiting", "triage_presented", "structure_waiting", "structure_presented",
    "chapter_ready", "chapter_presented", "chapter_archive_required", "chapter_archived",
    "synthesis_ready", "synthesis_presented", "writeback_plan_ready",
    "writeback_plan_presented", "writeback_authorized",
}
PARENT_KEYS = ("project_id", "parent_task", "target_sections", "round_id", "line_id", "route_role")


def identity(sid: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,190}", sid) or sid.endswith("."):
        raise ValueError("Invalid source_id")
    return sid


def state_file(root, sid, *, legacy=False):
    key = identity(sid)
    directory = LEGACY_DIR if legacy else STATE_DIR
    return local_path(root, f"{directory}/{key[:64] if legacy else key}.json")


def read_guard(root: Path, sid: str) -> dict | None:
    """Never create on read. Refuse corrupt, mismatched or competing checkpoints."""
    current, old = state_file(root, sid), state_file(root, sid, legacy=True)
    if not current.is_file() and not old.is_file():
        return None
    path = current if current.is_file() else old
    state = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_pairs)
    if (not isinstance(state, dict) or state.get("source_id") != sid
            or state.get("schema_version") != 1 or state.get("phase") not in PHASES):
        raise ValueError(f"Invalid state identity/version/phase: {sid}")
    if "chapters" in state:
        validate_sequence(state)
    if path == current and old.is_file() and state.get("legacy_sha256") != sha256_file(old):
        backup = json.loads(old.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_pairs)
        if state != backup:
            raise ValueError(f"Divergent checkpoints: {sid}")
    return state


def save_guard(root, sid, state):
    old = state_file(root, sid, legacy=True)
    if old.exists():
        state.setdefault("legacy_sha256", sha256_file(old))
    write_json(state_file(root, sid), state)


def valid_parent(packet):
    return (isinstance(packet, dict) and all(packet.get(k) for k in PARENT_KEYS)
            and packet.get("workflow_parent") == "manuscript-authoring"
            and packet.get("return_to") == "literature-routing"
            and packet.get("route_role") in {"mainline", "derived_line"}
            and isinstance(packet["target_sections"], list)
            and isinstance(packet.get("manuscript_claim_ids", []), list)
            and bool(packet.get("manuscript_claim_ids") or packet.get("evidence_need")))


def record_for(root, sid):
    return frontmatter(local_path(root, f"_meta/literature_records/{identity(sid)}.md"))


def registered_note(root, sid, record, registry=None):
    if registry is None:
        registry = sources(local_path(root, "_meta/source_registry.yml"))
    if (record.get("record_schema_version") != 1 or record.get("source_id") != sid
            or record.get("registry_ref") != sid or record.get("registry_status") != "linked"
            or registry.get(sid, {}).get("source_id") != sid):
        raise ValueError("registration_required")
    if record.get("reading_note_status") not in {"present", "revised"} or not record.get("reading_note"):
        raise ValueError("note_missing")
    note = local_path(root, record["reading_note"], "04_Source_Notes/Reading_Notes")
    if not note.is_file() or note.suffix != ".md" or note.name.endswith("_audit.md"):
        raise ValueError("note_missing")
    return note


def readiness(root, sid, record=None, *, registry=None, note_ready=False, original_only=False,
              parent=None, locked=False, existing=None):
    """Return the first meaningful stop; a template is never an acknowledgement."""
    if locked:
        return "parent_locked"
    if parent is not None and not valid_parent(parent):
        return "parent_context_required"
    try:
        if existing is None:
            existing = read_guard(root, sid)
        if existing:
            return "already_active" if existing["phase"] not in TERMINAL else "existing_history"
        if registry is None:
            registry = sources(local_path(root, "_meta/source_registry.yml"))
        rec = record if record is not None else record_for(root, sid)
        if rec.get("workflow_mode") == "retain_only" or rec.get("ingest_mode") == "retain_only":
            return "retain_only"
        note = registered_note(root, sid, rec, registry)
        if rec.get("conversion_status") != "checked" or rec.get("conversion_quality") not in {"A", "B"}:
            return "conversion_quality"
        registered = registry[sid]
        if (registered.get("converted_file") != rec["converted_file"]
                or registered.get("source_role", "primary_evidence") != "primary_evidence"
                or rec["converted_file"] == rec.get("translation_file")):
            return "original_unverified"
        original = local_path(root, rec["converted_file"], "03_Raw_Sources/Converted/Papers")
        fm = frontmatter(original, required=True)
        if (fm.get("source_role") != "primary_evidence" or fm.get("source_id", sid) != sid
                or fm.get("conversion_status") != "checked" or fm.get("conversion_quality") not in {"A", "B"}
                or fm.get("language") not in {"en", "zh"}):
            return "original_unverified"
        if fm["language"] == "en" and not (original_only or rec.get("original_only_confirmed") is True):
            if rec.get("translation_status") not in {"draft", "checked", "revised"} or not rec.get("translation_file"):
                return "translation_required"
            aid = frontmatter(local_path(root, rec["translation_file"], "03_Raw_Sources/Converted/Translations"))
            if (aid.get("source_id") != sid or aid.get("source_role") != "reading_aid"
                    or aid.get("translation_quality") != "acceptable"
                    or aid.get("authoritative_source") != rec["converted_file"]
                    or aid.get("authoritative_source_sha256") != sha256_file(original)):
                return "translation_unverified"
        if not (note_ready or rec.get("note_ready_confirmed") is True):
            return "note_confirmation_required"
        if frontmatter(note).get("source_id") != sid:
            return "note_mismatch"
    except (ValueError, KeyError, OSError, TypeError) as exc:
        return str(exc) if str(exc) in {"registration_required", "note_missing"} else "invalid_record_or_path"
    return None

MANAGED_START_RE = re.compile(r'<!--\s*deep-read-managed\s*:\s*start\s+source_id\s*=\s*(\S+)\s*-->')
MANAGED_END_RE = re.compile(r'<!--\s*deep-read-managed\s*:\s*end\s*-->')
CHAPTER_MARKER_RE = re.compile(r'<!--\s*deep-read\s*:\s*chapter\s*=\s*(\S+)\s+status\s*=\s*(\S+)\s*-->')

def _parse_managed_region(note_path: str, expected_sid: str) -> dict | None:
    """Parse the Reading Note managed region. Returns {source_id, chapters, markers} or None."""
    p = Path(note_path)
    if not p.exists():
        return None
    text = p.read_text(encoding="utf-8")
    ms = MANAGED_START_RE.search(text)
    me = MANAGED_END_RE.search(text)
    if (not ms or not me or me.start() < ms.end() or len(MANAGED_START_RE.findall(text)) != 1
            or len(MANAGED_END_RE.findall(text)) != 1):
        return None
    sid = ms.group(1)
    if sid != expected_sid:
        return None
    region = text[ms.end():me.start()]
    chapters = []
    deferred = []
    for m in CHAPTER_MARKER_RE.finditer(region):
        chapters.append({"chapter": m.group(1), "status": m.group(2)})
    # Find deferred questions
    for m in re.finditer(r'\|\s*(Q\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(deferred)\s*\|', region):
        deferred.append({"question_id": m.group(1), "question": m.group(2).strip(),
                         "raised_in": m.group(3).strip(), "status": m.group(4)})
    return {"source_id": sid, "chapters": chapters, "deferred_questions": deferred,
            "region_start": ms.start(), "region_end": me.end()}

def _has_chapter_marker(note_path: str, source_id: str, chapter: str, status: str) -> bool:
    """Verify chapter marker exists WITHIN the managed region."""
    info = _parse_managed_region(note_path, source_id)
    if not info:
        return False
    for ch in info["chapters"]:
        if ch["chapter"] == chapter and ch["status"] == status:
            return True
    return False


def validate_sequence(state):
    """Check a checkpoint without touching the reading note or requiring an AI client."""
    chapters = state.get("chapters")
    archived = state.get("archived_chapters")
    confirmed = state.get("confirmed_chapters")
    if (not all(isinstance(group, list) for group in (chapters, archived, confirmed))
            or not chapters or not all(isinstance(c, str) and c for c in chapters)
            or len(set(chapters)) != len(chapters) or chapters[:len(confirmed)] != confirmed
            or confirmed[:len(archived)] != archived or len(confirmed) - len(archived) > 1):
        raise ValueError("chapter_order_conflict")
    phase = state["phase"]
    expected = chapters[len(archived)] if len(archived) < len(chapters) else None
    if state.get("next_chapter") != expected:
        raise ValueError("next_chapter_conflict")
    part, total = state.get("current_part"), state.get("total_parts")
    if type(part) is not int or type(total) is not int or not 1 <= part <= total:
        raise ValueError("chapter_part_conflict")
    if phase in {"chapter_presented", "chapter_archive_required"}:
        if (not expected or state.get("current_chapter") != expected
                or (phase == "chapter_presented") != (confirmed == archived)
                or (phase == "chapter_archive_required" and part != total)):
            raise ValueError("current_chapter_conflict")
    if phase.endswith("_presented") and not state.get("awaiting_user"):
        raise ValueError("awaiting_user_conflict")
    if phase.startswith(("synthesis", "writeback")) or phase in {"completed", "closed"}:
        if archived != chapters:
            raise ValueError("incomplete_archive")
    if phase in {"completed", "closed"} and not (
            state.get("synthesis_confirmed") and state.get("writeback_plan_confirmed")):
        raise ValueError("completion_conflict")
    if state.get("workflow_mode") == "manuscript_subordinate" and not valid_parent(state.get("parent_context")):
        raise ValueError("parent_context_required")
    if state.get("paused") and state.get("paused_from") != phase:
        raise ValueError("paused_phase_conflict")
    events = state.get("events", [])
    last = next((e.get("to") for e in reversed(events) if isinstance(e, dict) and e.get("to")), None)
    if last != ("paused" if state.get("paused") else phase) and (events or phase != "triage_waiting"):
        raise ValueError("event_history_conflict")


def verified_checkpoint(root, sid, registry=None):
    """Check a single real source before migration. Never infer from filename or timestamp."""
    state = read_guard(root, sid)
    if not state:
        raise ValueError("state_missing")
    rec = record_for(root, sid)
    note = registered_note(root, sid, rec, registry)
    if local_path(root, state.get("reading_note"), "04_Source_Notes/Reading_Notes") != note:
        raise ValueError("note_path_mismatch")
    parsed = _parse_managed_region(note, sid)
    metadata = frontmatter(note)
    # Pre-template completed notes can be identified by their unique managed
    # source marker + registered path + verified closed history, never a filename.
    if not parsed or (metadata.get("source_id") != sid and
                      (metadata or state["phase"] not in {"completed", "closed"})):
        raise ValueError("note_identity_or_marker_mismatch")
    markers = [x["chapter"] for x in parsed["chapters"] if x["status"] == "archived"]
    validate_sequence(state)
    if markers != state["archived_chapters"]:
        raise ValueError("chapter_order_or_marker_conflict")
    if state["phase"] in {"completed", "closed"} and rec.get("deep_read_status") != "completed":
        raise ValueError("completion_conflict")
    if state["phase"] not in TERMINAL and rec.get("deep_read_status") == "completed":
        raise ValueError("record_conflict")
    return state
