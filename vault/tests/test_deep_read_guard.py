"""Tests for deep_read_guard.py state machine."""
import json, os, subprocess, sys, tempfile, unittest
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from paper_fixture import paper

GUARD = str(Path(__file__).resolve().parents[1] / "00_System/Scripts/deep_read_guard.py")
VAULT = ContextVar("test_vault")

@contextmanager
def _vault():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / ".obsidian").mkdir()
        key = VAULT.set(root)
        try:
            yield root
        finally:
            VAULT.reset(key)

S = chr(167)  # §

def _run(*args):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", GUARD] + list(args),
                          capture_output=True, encoding="utf-8", cwd=VAULT.get())

def _start(*args):
    return _run("start", *args, "--note-ready")

def _make_note(note, sid, chapters):
    lines = ["---", f"source_id: {sid}", "---", f"<!-- deep-read-managed:start source_id={sid} -->"]
    for ch, st in chapters:
        lines.append(f"<!-- deep-read:chapter={ch} status={st} -->")
    lines.append("<!-- deep-read-managed:end -->")
    note.write_text("\n".join(lines), encoding="utf-8")

class TestNewSession(unittest.TestCase):
    def test_recovery_preserves_confirmation_without_skipping_archive(self):
        with _vault() as td:
            sid = "src_recovery"
            note, rec = paper(td, sid)
            rec["note_ready_confirmed"] = True
            record = td / f"_meta/literature_records/{sid}.md"
            record.write_text("---\n" + json.dumps(rec) + "\n---\n", encoding="utf8")
            _make_note(note, sid, [("§0", "archived"), ("§1", "confirmed")])
            args = ("recover", "--source-id", sid, "--reading-note", str(note),
                    "--chapters", "§0", "§1", "§2")
            result = _run(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["phase"], "chapter_archive_required")
            path = td / f"_meta/reading_state/{sid}.json"
            data = json.loads(path.read_text(encoding="utf8"))
            self.assertEqual(data["workflow_mode"], "standalone_paper")
            self.assertEqual(data["next_chapter"], "§1")
            self.assertIsNone(data["parent_context"])
            self.assertNotEqual(_run(*args).returncode, 0)
            self.assertEqual(data, json.loads(path.read_text(encoding="utf8")))

    def test_start_requires_note_ready_confirmation(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1", "historical_draft")])
            r = _run(
                "start", "--source-id", sid, "--reading-note", str(note),
                "--chapters", f"{S}1",
            )
            self.assertEqual(r.returncode, 3)
            self.assertIn("--note-ready", r.stderr)

    def test_start(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            r = _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            self.assertEqual(r.returncode, 0, r.stderr)

class TestFullChapterCycle(unittest.TestCase):
    def test_full_cycle(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","confirmed")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            _run("transition","--source-id",sid,"--event","present_triage")
            _run("transition","--source-id",sid,"--event","confirm_triage")
            _run("transition","--source-id",sid,"--event","present_structure")
            _run("transition","--source-id",sid,"--event","confirm_structure")
            _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}1")
            _run("transition","--source-id",sid,"--event","confirm_chapter")
            _make_note(note, sid, [(f"{S}1","archived")])
            r = _run("transition","--source-id",sid,"--event","archive_chapter","--chapter",f"{S}1")
            self.assertEqual(r.returncode, 0, r.stderr)

class TestAwaitingUserBlocks(unittest.TestCase):
    def test_skip_chapter_blocked(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1",f"{S}2")
            _run("transition","--source-id",sid,"--event","present_triage")
            _run("transition","--source-id",sid,"--event","confirm_triage")
            _run("transition","--source-id",sid,"--event","present_structure")
            _run("transition","--source-id",sid,"--event","confirm_structure")
            _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}1")
            r = _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}2")
            self.assertEqual(r.returncode, 3)

    def test_wrong_chapter_blocked(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1",f"{S}2")
            _run("transition","--source-id",sid,"--event","present_triage")
            _run("transition","--source-id",sid,"--event","confirm_triage")
            _run("transition","--source-id",sid,"--event","present_structure")
            _run("transition","--source-id",sid,"--event","confirm_structure")
            r = _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}2")
            self.assertEqual(r.returncode, 3)

    def test_confirm_before_last_part_blocked(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            _run("transition","--source-id",sid,"--event","present_triage")
            _run("transition","--source-id",sid,"--event","confirm_triage")
            _run("transition","--source-id",sid,"--event","present_structure")
            _run("transition","--source-id",sid,"--event","confirm_structure")
            _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}1","--total-parts","3")
            # Part 1 of 3 — confirm should be blocked
            r = _run("transition","--source-id",sid,"--event","confirm_chapter")
            self.assertEqual(r.returncode, 3)

class TestPhaseGates(unittest.TestCase):
    def test_synthesis_blocked(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived"),(f"{S}2","historical_draft")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1",f"{S}2")
            _run("transition","--source-id",sid,"--event","present_triage")
            _run("transition","--source-id",sid,"--event","confirm_triage")
            _run("transition","--source-id",sid,"--event","present_structure")
            _run("transition","--source-id",sid,"--event","confirm_structure")
            _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}1")
            _run("transition","--source-id",sid,"--event","confirm_chapter")
            _make_note(note, sid, [(f"{S}1","archived"),(f"{S}2","historical_draft")])
            _run("transition","--source-id",sid,"--event","archive_chapter","--chapter",f"{S}1")
            r = _run("transition","--source-id",sid,"--event","present_synthesis")
            self.assertEqual(r.returncode, 3, r.stderr)

    def test_writeback_blocked_without_synthesis(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            r = _run("transition","--source-id",sid,"--event","present_writeback_plan")
            self.assertEqual(r.returncode, 3)

class TestRecoveryAndPersistence(unittest.TestCase):
    def test_recover_archived_implies_confirmed(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived"),(f"{S}2","historical_draft")])
            r = _run("recover","--source-id",sid,"--reading-note",str(note),"--note-ready")
            self.assertEqual(r.returncode, 0, r.stderr)
            state = json.loads(_run("status", "--source-id", sid, "--json").stdout)
            self.assertEqual(state["confirmed_chapters"], [f"{S}1"])
            self.assertEqual(state["archived_chapters"], [f"{S}1"])
            self.assertEqual(state["next_chapter"], f"{S}2")

    def test_pause_resume(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            _run("transition","--source-id",sid,"--event","present_triage")
            self.assertEqual(_run("pause","--source-id",sid).returncode, 0)
            self.assertEqual(_run("resume","--source-id",sid).returncode, 0)

    def test_legacy_pause_requires_note_ready_on_resume(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            state_path = td / "_meta/reading_state" / f"{sid}.json"
            _make_note(note, sid, [(f"{S}1", "historical_draft")])
            try:
                _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
                _run("pause", "--source-id", sid)
                data = json.loads(state_path.read_text(encoding="utf-8"))
                data.pop("note_ready_confirmed", None)
                legacy = td / ".claude/tmp/deep-read" / state_path.name
                legacy.parent.mkdir(parents=True)
                state_path.rename(legacy)
                legacy.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                blocked = _run("resume", "--source-id", sid)
                self.assertEqual(blocked.returncode, 3)
                resumed = _run("resume", "--source-id", sid, "--note-ready")
                self.assertEqual(resumed.returncode, 0)
            finally:
                state_path.unlink(missing_ok=True)

    def test_start_rejects_existing(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            r = _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            self.assertEqual(r.returncode, 3)

class TestEdgeCases(unittest.TestCase):
    def test_defer_only_phase2(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            _make_note(note, sid, [(f"{S}1","archived")])
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            r = _run("defer","--source-id",sid,"--question-id","Q1","--text","t")
            self.assertEqual(r.returncode, 3)

    def test_managed_marker_verified(self):
        with _vault() as td:
            sid = f"t_{os.urandom(4).hex()}"
            note, _ = paper(td, sid)
            # No managed marker at all
            note.write_text(f"---\nsource_id: {sid}\n---\njust text", encoding="utf-8")
            _start("--source-id",sid,"--reading-note",str(note),"--chapters",f"{S}1")
            _run("transition","--source-id",sid,"--event","present_triage")
            _run("transition","--source-id",sid,"--event","confirm_triage")
            _run("transition","--source-id",sid,"--event","present_structure")
            _run("transition","--source-id",sid,"--event","confirm_structure")
            _run("transition","--source-id",sid,"--event","present_chapter","--chapter",f"{S}1")
            _run("transition","--source-id",sid,"--event","confirm_chapter")
            # archive requires managed marker
            r = _run("transition","--source-id",sid,"--event","archive_chapter","--chapter",f"{S}1")
            self.assertNotEqual(r.returncode, 0)

if __name__ == "__main__":
    unittest.main()
