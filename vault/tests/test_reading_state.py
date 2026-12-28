import json
from pathlib import Path
import pytest

from paper_fixture import paper
from wiki_core.io import write_json
from wiki_core.reading import (read_guard, readiness, save_guard, state_file,
                               valid_parent, verified_checkpoint)


def test_read_only_and_divergent_history():
    root = Path.cwd()
    sid = "src_a"
    assert read_guard(root, sid) is None
    assert not (root / "_meta").exists()
    legacy = state_file(root, sid, legacy=True)
    old = dict(schema_version=1, source_id=sid, phase="triage_waiting")
    write_json(legacy, old)
    assert read_guard(root, sid) == old
    save_guard(root, sid, dict(old, phase="triage_presented"))
    assert read_guard(root, sid)["phase"] == "triage_presented"
    write_json(legacy, dict(old, phase="structure_waiting"))
    with pytest.raises(ValueError, match="Divergent"):
        read_guard(root, sid)


def test_long_ids_dont_collide_or_redirect():
    root = Path.cwd()
    prefix = "src_" + "b" * 62
    assert state_file(root, prefix + "x") != state_file(root, prefix + "y")
    with pytest.raises(ValueError):
        read_guard(root, "../other")
    write_json(state_file(root, prefix, legacy=True), {"source_id":"another"})
    with pytest.raises(ValueError):
        read_guard(root, prefix)
    state_file(root, prefix, legacy=True).write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        read_guard(root, prefix)

@pytest.mark.parametrize("grade", ["C", "D", None])
def test_unready_or_ambiguous_papers(grade):
    root = Path.cwd()
    note, rec = paper(root, "src_a", english=True)

    def reason(data=rec, **flags):
        return readiness(root, "src_a", data, **flags)

    assert reason() == "note_confirmation_required"
    assert reason(note_ready=True) is None
    assert reason(dict(rec, conversion_quality=grade), note_ready=True) == "conversion_quality"
    assert reason(dict(rec, translation_status="not_started")) == "translation_required"
    assert reason(dict(rec, translation_status="not_started"), original_only=True, note_ready=True) is None
    assert reason(dict(rec, reading_note_status="revised"), note_ready=True) is None
    assert reason(dict(rec, workflow_mode="retain_only"), note_ready=True) == "retain_only"
    assert reason(locked=True) == "parent_locked"
    assert reason(parent={}) == "parent_context_required"
    assert not valid_parent({"project_id":"a"})
    assert reason(existing={"phase":"chapter_presented"}) == "already_active"
    assert reason(dict(rec, source_id="other")) == "registration_required"
    assert reason(dict(rec, reading_note="../outside")) == "invalid_record_or_path"
    note.write_text("---\nsource_id: other\n---\n", encoding="utf-8")
    assert reason(note_ready=True) == "note_mismatch"
    note.unlink()
    assert reason(note_ready=True) == "note_missing"


def test_zh_original_and_aid_are_not_classified_by_suffix():
    root = Path.cwd()
    _, rec = paper(root, "src_a")
    rec["translation_status"] = "not_started"
    assert readiness(root, "src_a", rec, note_ready=True) is None
    original = root / rec["converted_file"]
    original.write_text(original.read_text().replace("primary_evidence","reading_aid"))
    assert readiness(root, "src_a", rec, note_ready=True) == "original_unverified"


def test_migration_needs_note_proof_not_just_an_id():
    root = Path.cwd()
    _, rec = paper(root, "src_a")
    write_json(state_file(root, "src_a", legacy=True),
               dict(schema_version=1, source_id="src_a", phase="chapter_presented",
                    reading_note=rec["reading_note"]))
    with pytest.raises(ValueError, match="marker_mismatch"):
        verified_checkpoint(root, "src_a")

def test_record_must_match_registry_and_current_guard():
    root = Path.cwd()
    sid = "src_gate"
    _, rec = paper(root, sid)
    registry = {sid: {"source_id": sid, "converted_file": "other.md"}}
    assert readiness(root, sid, rec, registry=registry, note_ready=True) == "original_unverified"
    write_json(state_file(root, sid), dict(schema_version=1, source_id=sid, phase="triage_waiting"))
    assert readiness(root, sid, rec, note_ready=True) == "already_active"


def test_corrupt_sequence_never_resumes():
    root = Path.cwd()
    state = dict(schema_version=1, source_id="src_gate", phase="chapter_presented",
                 chapters=["§0", "§1"], confirmed_chapters=[], archived_chapters=[],
                 current_part=1, total_parts=1, next_chapter="§0", current_chapter="§0",
                 awaiting_user=True, events=[{"to": "chapter_presented"}])
    write_json(state_file(root, "src_gate"), state)
    assert read_guard(root, "src_gate") == state
    for invalid in (dict(confirmed_chapters=["§1"]), dict(next_chapter="§1"), dict(total_parts=0),
                    dict(awaiting_user=False), dict(events=[{"to": "completed"}]),
                    dict(workflow_mode="manuscript_subordinate")):
        write_json(state_file(root, "src_gate"), {**state, **invalid})
        with pytest.raises(ValueError):
            read_guard(root, "src_gate")

def test_revoked_and_hidden_plugin_events_stay_out_of_both_views():
    from wiki_core.events import active_events, visible_history
    source = {"field": "reading_status", "timestamp": "2026-11-10", "source_id": "src_a", "to": "full"}
    rows = [dict(source, voided=True), dict(source, event_id="old"),
            {"event": "event_voided", "target_event_id": "old"},
            dict(source, event_id="visible")]
    assert visible_history(rows) == rows[2:]
    assert [e["event"] for e in active_events(rows)] == ["event_voided", "full_read"]
