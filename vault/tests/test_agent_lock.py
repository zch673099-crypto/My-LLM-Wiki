import importlib.util
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "00_System" / "Scripts" / "agent_lock.py"
SPEC = importlib.util.spec_from_file_location("agent_lock", SCRIPT)
agent_lock = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(agent_lock)


class AgentLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        subprocess.run(
            ["git", "init", "-q"], cwd=self.root, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.lock = agent_lock.AgentLock(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def acquire(self):
        return self.lock.acquire("task-1", "Codex", ["concepts/example.md"])

    def test_only_one_concurrent_acquire_succeeds(self):
        barrier = threading.Barrier(2)
        results = []

        def worker(name):
            local = agent_lock.AgentLock(self.root)
            barrier.wait()
            try:
                local.acquire("task-1", name, [f"{name}.md"])
                results.append("ok")
            except agent_lock.LockError:
                results.append("blocked")

        threads = [threading.Thread(target=worker, args=(name,)) for name in ("Codex", "Claude")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertCountEqual(results, ["ok", "blocked"])

    def test_rejects_path_traversal_and_duplicates(self):
        with self.assertRaises(agent_lock.LockError):
            self.lock.acquire("x", "Codex", ["../outside"])
        with self.assertRaises(agent_lock.LockError):
            self.lock.acquire("x", "Codex", ["a", "a"])

    def test_rejects_windows_absolute_and_unc_paths(self):
        with self.assertRaises(agent_lock.LockError):
            self.lock.acquire("x", "Codex", [r"D:\vault\file.md"])
        with self.assertRaises(agent_lock.LockError):
            self.lock.acquire("x", "Codex", [r"\\server\share\file.md"])

    def test_owner_token_required(self):
        state = self.acquire()
        with self.assertRaises(agent_lock.LockError):
            self.lock.heartbeat("wrong")
        self.assertEqual(self.lock.heartbeat(state["owner_token"])["status"], "active")

    def test_handoff_changes_owner(self):
        state = self.acquire()
        self.lock.handoff(state["owner_token"], "Claude")
        taken = self.lock.takeover("task-1", "Claude")
        self.assertEqual(taken["agent"], "Claude")
        self.assertNotEqual(taken["owner_token"], state["owner_token"])

    def test_only_owner_can_extend_allowed_paths(self):
        state = self.acquire()
        with self.assertRaises(agent_lock.LockError):
            self.lock.extend("wrong", ["methods/new.md"])
        extended = self.lock.extend(state["owner_token"], ["methods/new.md"])
        self.assertIn("methods/new.md", extended["allowed_paths"])

    def test_owner_can_release_without_review_state(self):
        state = self.acquire()
        with self.assertRaises(agent_lock.LockError):
            self.lock.release("wrong")
        self.assertTrue(self.lock.release(state["owner_token"])["released"])
        self.assertEqual(self.lock.status(), {"status": "idle"})

    def test_handoff_must_be_taken_before_release(self):
        state = self.acquire()
        self.lock.handoff(state["owner_token"], "Claude")
        with self.assertRaises(agent_lock.LockError):
            self.lock.release(state["owner_token"])
        taken = self.lock.takeover("task-1", "Claude")
        self.assertTrue(self.lock.release(taken["owner_token"])["released"])

    def test_lock_state_contains_coordination_fields_only(self):
        state = self.acquire()
        self.assertEqual(state["schema_version"], 2)
        self.assertNotIn("risk", state)
        self.assertNotIn("reviewer", state)
        self.assertNotIn("review_decision", state)

    def test_recovery_requires_confirmation_and_matching_task(self):
        self.acquire()
        with self.assertRaises(agent_lock.LockError):
            self.lock.recover("task-1", False)
        with self.assertRaises(agent_lock.LockError):
            self.lock.recover("wrong", True)
        self.assertTrue(self.lock.recover("task-1", True)["recovered"])

    def test_status_redacts_owner_token(self):
        self.acquire()
        self.assertNotIn("owner_token", self.lock.status())

    def test_existing_ignored_files_need_an_explicit_claim(self):
        (self.root / ".gitignore").write_text("*.bin\n")
        (self.root / "my.bin").write_bytes(b"before")
        with self.assertRaises(agent_lock.LockError):
            self.lock.acquire("x", "Codex", ["my.bin"])
        token = self.acquire()["owner_token"]
        with self.assertRaises(agent_lock.LockError):
            self.lock.extend(token, ["my.bin"], ["elsewhere"])
        with self.assertRaises(agent_lock.LockError):
            self.lock.extend(token, ["my.bin"])
        self.lock.extend(token, ["my.bin"], ["my.bin"])
        self.assertTrue(self.lock.verify_paths(token)["ok"])

    def test_already_dirty_unrelated_edit_is_detected(self):
        original = self.root / "unrelated.md"
        original.write_bytes(b"before")
        token = self.acquire()["owner_token"]
        self.assertTrue(self.lock.verify_paths(token)["ok"])
        original.write_bytes(b"after!")
        with self.assertRaisesRegex(agent_lock.LockError, "unrelated.md"):
            self.lock.verify_paths(token)

    def test_reserved_and_alternate_stream_paths_are_not_targets(self):
        for name in ("D:relative", "note.md:stream", ".git/config", ".ai-lock.json", "*.md"):
            with self.subTest(name=name), self.assertRaises(agent_lock.LockError):
                self.lock.acquire("x", "Codex", [name])


if __name__ == "__main__":
    unittest.main()
