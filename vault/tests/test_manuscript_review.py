import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "00_System/Scripts"))
import manuscript_review as review


class TestReview(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(base="20261202-01", rev=3, id="C1")
        self.c = dict(id="C1", replies=[], start=2, end=4, quote="补给", status="open")
        self.w = dict(text="💧补给", parent=self.args.base, rev=3, comments=[self.c], suggestions=[])

    def test_utf16_and_stale(self):
        review.respond(self.w, self.args, dict(text="建议明确", after="地下水补给", reason="范围"))
        self.assertEqual(self.w["text"], "💧补给")
        self.assertEqual(self.w["suggestions"][0]["status"], "pending")
        with self.assertRaises(ValueError):
            review.respond(self.w, self.args, dict(text="重试"))
        self.assertEqual(len(self.c["replies"]), 1)

    def test_bad_anchor(self):
        for change in (dict(orphan=True), dict(quote="水头"), dict(status="resolved")):
            with self.assertRaises(ValueError):
                review.respond(dict(self.w, comments=[dict(self.c, **change)]), self.args, dict(text="测试"))
        self.assertFalse(self.c["replies"])

    def test_traversal(self):
        with self.assertRaises(ValueError):
            review.run(SimpleNamespace(project_id="../x"))


class TestRound(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.folder = self.root / "07_Writing/Manuscripts/test/reviews/改稿"
        self.folder.mkdir(parents=True)
        self.work = self.folder / "working.json"
        self.work.write_bytes(review.encoded(dict(closed=True, rev=5)))
        self.index = self.folder / "current.json"
        self.versions = []
        self.seed("20261218-01", "", "旧稿", 0)
        self.seed("20261218-02", "20261218-01", "💧补给", 4)
        self.plan = dict(source=self.call("round")["source"],
                         items={k: dict(decision="修改" if k=="C1" else "保留", reason="明确范围")
                                for k in ("C1", "N1", "D1")},
                         edits=[dict(ids=["C1"], before="补给", after="地下水补给")])

    def seed(self, vid, parent, text, rev):
        name = vid+("_from_"+parent if parent else "_initial")
        path = self.folder / name
        path.mkdir()
        row = dict(id=vid, parent=parent, uid=vid, folder=name, sourceRev=rev)
        comments = [dict(id="C1", quote="补给", start=2, end=4, replies=[], status="open")] if rev else []
        notes = [dict(note="已发布", published=True), dict(note="私人草稿", published=False)]
        data = review.encoded(dict(comments=comments, revisionNotes=notes, suggestions=[]))
        (path / "稿件.md").write_bytes(text.encode())
        (path / "批注.json").write_bytes(data)
        (path / "修改说明.md").write_bytes(b"x")
        meta = review.encoded(dict(row, text=review.digest(text.encode()), comments=review.digest(data),
                                   changes=review.digest(b"x")))
        (path / "manifest.json").write_bytes(meta)
        self.versions.append(dict(row, hash=review.digest(meta)))
        self.index.write_bytes(review.encoded(dict(current=vid, versions=self.versions)))

    def call(self, action, approval=None, confirm=False, paths=()):
        import io
        from unittest.mock import patch
        args = SimpleNamespace(action=action, project_id="test", version=None, approval=approval, confirm_user=confirm,
                               rev=11, base="20261218-02", id="C1")
        data = review.encoded(getattr(self, "plan", {})).decode()
        with patch("sys.stdin", io.StringIO(data)), patch.dict(review.os.environ, WIKI_WRITER_TOKEN="test"), \
                patch.object(review.AgentLock, "_owned", return_value={"allowed_paths":paths}):
            return review.run(args, self.root)

    def test_local_handoff(self):
        baseline = review.encoded(dict(parent="20261218-02",rev=11,text="💧补给",started="session",
            comments=[dict(id="C1",start=2,end=4,quote="补给",text="说明",status="open")],
            draft="private-draft",parked={"old":"private-old"}))
        self.work.write_bytes(baseline)
        for action,delivery,plan in [("plan-edit","apply-edit",dict(before="补给",after="集中补给",reason="核实")),
                                    ("plan-response","respond",dict(text="答复"))]:
            self.plan=plan
            packet=self.call(action)
            path=self.root / packet["path"]
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                self.call(delivery,packet["approval"],True)
            if delivery=="apply-edit":
                with self.assertRaises(ValueError):
                    self.call(delivery,packet["approval"],False,[packet["path"]])
            for _ in range(2):
                self.assertEqual(self.call(delivery,packet["approval"],True,[packet["path"]])["status"],"queued")
            self.assertNotIn(b"private",path.read_bytes())
            self.assertEqual(path.stem,review.digest(path.read_bytes()))
            self.assertEqual(self.work.read_bytes(),baseline)

    def test_confirm_and_freeze(self):
        overlay=self.folder/"交接"/"20261218-02.figures.json"
        overlay.parent.mkdir()
        overlay.write_bytes(review.encoded(dict(folder="Fig01_R2",ids=[1,2])))
        snapshot = self.index.read_bytes()
        self.assertNotIn("私人草稿", str(self.call("round")))
        p = self.call("preview")
        self.assertEqual(snapshot, self.index.read_bytes())
        for confirmed, paths in [(False, p["paths"]), (True, [])]:
            with self.assertRaises(ValueError):
                self.call("deliver", p["approval"], confirmed, paths)
        out = self.call("deliver", p["approval"], True, p["paths"])
        self.assertEqual(overlay.read_bytes(),overlay.with_name(out["version"]+".figures.json").read_bytes())
        self.assertEqual(out["title"], "第2稿 · 整改待审")
        packet = self.call("round")
        self.assertEqual(packet["report"]["approval"], p["approval"])
        self.assertEqual(packet["changes"]["D1"]["after"], "💧地下水补给")
        self.assertTrue(packet["comments"]["C1"]["orphan"])
        self.assertEqual(packet["comments"]["C1"]["replies"][0]["author"], "AI")
        with self.assertRaises(ValueError):
            self.call("deliver", p["approval"], True, p["paths"])

    def test_drift(self):
        p = self.call("preview")
        self.plan["edits"][0]["after"] = "不同方案"
        with self.assertRaises(ValueError):
            self.call("deliver", p["approval"], True, p["paths"])
        del self.plan["items"]["D1"]
        with self.assertRaises(ValueError):
            self.call("preview")

    def test_next_round(self):
        p = self.call("preview")
        second = self.call("deliver", p["approval"], True, p["paths"])
        self.versions = review.json.loads(self.index.read_bytes())["versions"]
        self.seed("20261221-01", second["version"], "💧补给", 8)
        self.plan["source"] = self.call("round")["source"]
        third = self.call("preview")
        self.assertEqual(third["title"], "第3稿 · 整改待审")
        self.assertEqual(third["parent"], "20261221-01")

    def test_frozen_integrity(self):
        parent = self.folder / self.versions[0]["folder"] / "稿件.md"
        parent.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.call("round")

    def test_unsaved(self):
        self.work.write_bytes(b'{"closed":false}')
        with self.assertRaises(ValueError):
            self.call("preview")


