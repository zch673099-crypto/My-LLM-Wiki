"""Test reading_manager.py — event, duplicate-key, and validation invariants."""
import json
import sys, tempfile, unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, '00_System/Scripts')

class TestRecordValidation(unittest.TestCase):
    def test_duplicate_key_detection(self):
        """Duplicate YAML keys must be detected and reported."""
        from reading_manager import load_literature_records

        with tempfile.TemporaryDirectory() as td:
            rec_dir = Path(td) / "_meta" / "literature_records"
            rec_dir.mkdir(parents=True)
            bad = rec_dir / "test_dup.md"
            bad.write_text(
                "---\n"
                "type: literature_progress\n"
                "source_id: t1\n"
                "translation_date: 2024-01-01\n"
                "translation_date: 2024-02-02\n"
                "---\n"
            )
            import reading_manager
            orig = reading_manager.ROOT
            reading_manager.ROOT = Path(td)
            try:
                records, dup_keys = load_literature_records()
                self.assertIn("test_dup.md", dup_keys,
                              f"Duplicate key not detected. dup_keys={dup_keys}")
                self.assertIn("translation_date", dup_keys.get("test_dup.md", []),
                              "translation_date dup not in detected keys")
            finally:
                reading_manager.ROOT = orig

    def test_linked_record_requires_registry_entry(self):
        from reading_manager import validate_record_registry_identity

        issues = validate_record_registry_identity(
            "src_missing",
            {"registry_status": "linked", "registry_ref": "src_missing"},
            {},
        )
        self.assertTrue(any("absent from source_registry" in issue for issue in issues))

    def test_registry_ref_must_match_source_id(self):
        from reading_manager import validate_record_registry_identity

        issues = validate_record_registry_identity(
            "src_one",
            {"registry_status": "linked", "registry_ref": "src_two"},
            {"src_one": {}},
        )
        self.assertTrue(any("registry_ref mismatch" in issue for issue in issues))

    def test_linked_record_identity_accepts_exact_match(self):
        from reading_manager import validate_record_registry_identity

        issues = validate_record_registry_identity(
            "src_one",
            {"registry_status": "linked", "registry_ref": "src_one"},
            {"src_one": {}},
        )
        self.assertEqual([], issues)


class TestGeneratedPageFingerprint(unittest.TestCase):
    def test_week_rollover_changes_fingerprint(self):
        import reading_manager
        tz = timezone(timedelta(hours=8))
        active = [{"event_id": "e1", "source_id": "s1", "event": "received", "occurred_at": "2026-08-02"}]
        registry = {"s1": {"title": "Paper"}}
        sunday = datetime(2026, 8, 9, 12, tzinfo=tz)
        monday = datetime(2026, 8, 10, 12, tzinfo=tz)
        self.assertNotEqual(
            reading_manager.compute_fingerprint(active, registry, sunday),
            reading_manager.compute_fingerprint(active, registry, monday),
        )

    def test_registry_metadata_changes_fingerprint(self):
        import reading_manager
        at = datetime(2026, 8, 9, tzinfo=timezone.utc)
        one = {"s1": {"title": "Old", "wiki_pages": []}}
        two = {"s1": {"title": "New", "wiki_pages": []}}
        self.assertNotEqual(
            reading_manager.compute_fingerprint([], one, at),
            reading_manager.compute_fingerprint([], two, at),
        )

    def test_generate_pages_is_deterministic_for_explicit_time(self):
        import reading_manager
        at = datetime(2026, 8, 9, 8, tzinfo=timezone.utc)
        registry = {"s1": {"title": "Paper", "source_group": [], "wiki_pages": []}}
        states = {"s1": {"research_value": 0, "reading_level": 0, "badges": set(), "last_read_date": ""}}
        first = reading_manager.generate_pages([], states, registry, at)
        second = reading_manager.generate_pages([], states, registry, at)
        self.assertEqual(first, second)


class TestWorkflowEvents(unittest.TestCase):
    def test_received_then_converted_is_supported_and_ordered(self):
        import reading_manager

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            registry = root / "source_registry.yml"
            events = root / "reading_events.jsonl"
            registry.write_text(
                "sources:\n  src_test:\n    source_id: src_test\n    title: Test\n",
                encoding="utf-8",
            )
            original_registry = reading_manager.REGISTRY_PATH
            original_events = reading_manager.EVENTS_PATH
            reading_manager.REGISTRY_PATH = registry
            reading_manager.EVENTS_PATH = events
            try:
                base = {
                    "source_id": "src_test", "at": "2026-08-26",
                    "level": None, "note": None, "pages": None,
                    "readiness": None, "no_refresh": True,
                }
                received = type("Args", (), {
                    **base, "event": "received", "file": None, "quality": None,
                })
                converted = type("Args", (), {
                    **base, "event": "converted", "file": "papers/test_en.md",
                    "quality": "A",
                })
                reading_manager.cmd_record(received)
                reading_manager.cmd_record(converted)
                written = [json.loads(line) for line in events.read_text(
                    encoding="utf-8").splitlines()]
                self.assertEqual(["received", "converted"], [
                    event["event"] for event in written])
                self.assertEqual("papers/test_en.md", written[1]["file"])
                self.assertEqual("A", written[1]["quality"])
            finally:
                reading_manager.REGISTRY_PATH = original_registry
                reading_manager.EVENTS_PATH = original_events


class TestReadingNoteResolution(unittest.TestCase):
    def test_record_note_is_preferred_and_audit_files_are_ignored(self):
        import reading_manager

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            notes = root / "04_Source_Notes" / "Reading_Notes"
            records = root / "_meta" / "literature_records"
            notes.mkdir(parents=True)
            records.mkdir(parents=True)
            main_note = notes / "2026-01-01_Test_Paper.md"
            audit_note = notes / "2026-01-01_Test_Paper_audit.md"
            main_note.write_text("---\nsource_id: src_test\n---\n", encoding="utf-8")
            audit_note.write_text("---\nsource_id: src_test\n---\n", encoding="utf-8")
            record = records / "src_test.md"
            record.write_text(
                "---\nsource_id: src_test\n"
                "reading_note: 04_Source_Notes/Reading_Notes/2026-01-01_Test_Paper.md\n"
                "---\n",
                encoding="utf-8",
            )
            original_root = reading_manager.ROOT
            reading_manager.ROOT = root
            try:
                self.assertEqual(
                    reading_manager.record_reading_note("src_test"),
                    "04_Source_Notes/Reading_Notes/2026-01-01_Test_Paper.md",
                )
                links = reading_manager.make_file_links("src_test", {"src_test": {}})
                self.assertTrue(any("Test_Paper.md|阅读笔记" in link for link in links))
                self.assertFalse(any("_audit.md" in link for link in links))
            finally:
                reading_manager.ROOT = original_root

if __name__ == "__main__":
    unittest.main()
