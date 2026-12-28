import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "00_System" / "Scripts" / "manuscript_workspace.py"
SPEC = importlib.util.spec_from_file_location("manuscript_workspace", SCRIPT)
module = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["manuscript_workspace"] = module
SPEC.loader.exec_module(module)


class ManuscriptWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "external"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.repo, check=True)
        (self.repo / "README.md").write_text("# External\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "initial"], cwd=self.repo, check=True)
        spec = module.RepoSpec("TestRepo", self.repo, "test context", ("README.md",))
        self.manager = module.ManuscriptWorkspace(self.root, {"TestRepo": spec})

    def tearDown(self):
        self.temp.cleanup()

    def init(self):
        return self.manager.init("paper-one", "Paper One", source_names=["TestRepo"])

    def workspace(self):
        return self.root / "07_Writing" / "Manuscripts" / "paper-one"

    def write_literature_record(
        self,
        source_id="src_main",
        deep_read_status="not_started",
        audit_status="not_started",
        wiki_status="not_ingested",
    ):
        path = self.root / "_meta" / "literature_records" / f"{source_id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            f"source_id: {source_id}\n"
            "conversion_status: checked\n"
            "reading_note_status: present\n"
            f"deep_read_status: {deep_read_status}\n"
            f"audit_status: {audit_status}\n"
            f"wiki_status: {wiki_status}\n"
            "---\n",
            encoding="utf-8",
        )

    def write_candidate_note(
        self,
        candidate_id,
        route_id,
        route_page,
        source_id=None,
        doi=None,
        previous=None,
        next_candidate=None,
        lineage=None,
    ):
        path = self.workspace() / "literature" / "candidates" / f"{candidate_id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        source_line = f"source_id: {source_id}" if source_id else "source_id: null"
        record_link = (
            f"\n- 正式记录：[[_meta/literature_records/{source_id}|{source_id}]]"
            if source_id else ""
        )
        path.write_text(
            "---\n"
            "type: candidate_literature\n"
            f"candidate_id: {candidate_id}\n"
            "project_id: paper-one\n"
            "route_ids:\n"
            f"  - {route_id}\n"
            "candidate_status: accepted\n"
            f"{source_line}\n"
            f"doi: {doi or 'null'}\n"
            "evidence_role: none\n"
            "---\n\n"
            f"# {candidate_id}\n\n"
            "## 阅读路线\n\n"
            f"- 所属阅读线：[[../routes/{Path(route_page).stem}|{route_id}]]\n"
            + (f"- 阅读前驱：[[{previous}|previous]]\n" if previous else "")
            + (f"- 阅读后继：[[{next_candidate}|next]]\n" if next_candidate else "")
            + "- 发现来源：[[project|test project]]"
            + f"{record_link}\n\n"
            + "## 学术谱系\n\n"
            + (f"- 派生关系：[[{lineage}|derived]]\n" if lineage else "- 暂无额外谱系关系。\n"),
            encoding="utf-8",
        )

    def write_routes(self, duplicate_doi=False):
        literature = self.workspace() / "literature"
        routes = literature / "routes"
        routes.mkdir(parents=True, exist_ok=True)
        (routes / "R1_L1_Main.md").write_text(
            "---\n"
            "type: literature_route\n"
            "schema_version: 2\n"
            "project_id: paper-one\n"
            "route_id: R1.L1\n"
            "route_kind: mainline\n"
            "parent_route_id: null\n"
            "locked_until_route_id: null\n"
            "---\n\n"
            "# Main\n\n"
            "## 路线定位\n\n- 主线。\n\n"
            "## 阅读顺序\n\n1. [[../candidates/cand_main|Main (2000)]]\n\n"
            "## 学术谱系\n\n- 派生 [[R1_L1_B1_Branch|Branch]]。\n\n"
            "## 解锁条件\n\n- 无。\n\n"
            "## 稿件用途\n\n- Test evidence.\n",
            encoding="utf-8",
        )
        (routes / "R1_L1_B1_Branch.md").write_text(
            "---\n"
            "type: literature_route\n"
            "schema_version: 2\n"
            "project_id: paper-one\n"
            "route_id: R1.L1.B1\n"
            "route_kind: derived_line\n"
            "parent_route_id: R1.L1\n"
            "locked_until_route_id: R1.L1\n"
            "origin_source_id: src_main\n"
            "---\n\n"
            "# Branch\n\n"
            "## 路线定位\n\n- 父线：[[R1_L1_Main|R1.L1]]。\n"
            "- 来源：[[_meta/literature_records/src_main|src_main]]。\n\n"
            "## 阅读顺序\n\n1. [[../candidates/cand_branch|Branch (2001)]]\n\n"
            "## 学术谱系\n\n- 由 [[../candidates/cand_main|Main]] 派生。\n\n"
            "## 解锁条件\n\n- [[R1_L1_Main|R1.L1]] 闭合后解锁。\n\n"
            "## 稿件用途\n\n- Test branch.\n",
            encoding="utf-8",
        )
        self.write_candidate_note(
            "cand_main", "R1.L1", "R1_L1_Main.md", "src_main",
            doi="10.test/main", lineage="cand_branch",
        )
        self.write_candidate_note(
            "cand_branch", "R1.L1.B1", "R1_L1_B1_Branch.md",
            doi="10.test/main" if duplicate_doi else "10.test/branch",
            lineage="cand_main",
        )

    def test_init_is_fail_closed_and_records_dirty_summary(self):
        (self.repo / "README.md").write_text("dirty\n", encoding="utf-8")
        state = self.init()
        self.assertTrue(state["source_bindings"]["TestRepo"]["dirty"])
        self.assertIn("未提交改动未被读取", (self.workspace() / "sources.md").read_text(encoding="utf-8"))
        with self.assertRaises(module.WorkspaceError):
            self.init()

    def test_rejects_invalid_project_id_and_unknown_source(self):
        with self.assertRaises(module.WorkspaceError):
            self.manager.init("../escape", "Bad")
        with self.assertRaises(module.WorkspaceError):
            self.manager.init("valid", "Bad", source_names=["RuntimeRepo"])
        with self.assertRaises(module.WorkspaceError):
            self.manager.init("valid", "Bad", source_names=["TestRepo", "TestRepo"])

    def test_ready_claim_requires_existing_source_locator_syntax(self):
        self.init()
        claim_map = self.workspace() / "claim_map.md"
        claim_map.write_text(
            "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n"
            "|---|---|---|---|---|---|\n"
            "| CLM-001 | claim | src_demo | paper_evidence | ready | Introduction |\n",
            encoding="utf-8",
        )
        report = self.manager.check("paper-one")
        self.assertIn("ready_claim_missing_locator:CLM-001", report["errors"])

    def test_ready_claim_requires_known_source_and_evidentiary_attribute(self):
        self.init()
        claim_map = self.workspace() / "claim_map.md"
        claim_map.write_text(
            "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n"
            "|---|---|---|---|---|---|\n"
            "| CLM-001 | claim | src_missing#§1 | paper_evidence | ready | Introduction |\n"
            "| CLM-002 | design | project:TestRepo@"
            + self.manager.load_state("paper-one")["source_bindings"]["TestRepo"]["commit"]
            + ":README.md#External | project_context | ready | Introduction |\n",
            encoding="utf-8",
        )
        errors = self.manager.check("paper-one")["errors"]
        self.assertIn("unknown_literature_source:CLM-001:src_missing", errors)
        self.assertIn("non_evidentiary_claim_marked_ready:CLM-002", errors)

    def test_compare_rejects_version_path_traversal(self):
        self.init()
        with self.assertRaises(module.WorkspaceError):
            self.manager.compare("paper-one", "../../escape", "V001_valid")

    def test_pending_hard_decision_blocks_snapshot(self):
        self.init()
        (self.workspace() / "decisions.md").write_text(
            "# Decisions\n\n## S014\n\n- severity: hard\n- status: pending\n",
            encoding="utf-8",
        )
        report = self.manager.check("paper-one")
        self.assertIn("pending_hard_decision:S014", report["errors"])
        with self.assertRaises(module.WorkspaceError):
            self.manager.snapshot("paper-one", "outline_confirmed", confirm_user=True)

    def test_outline_snapshot_allows_pending_chapter_contract(self):
        self.init()
        (self.workspace() / "decisions.md").write_text(
            "# Decisions\n\n"
            "## O001\n\n- level: outline\n- severity: hard\n- status: accepted\n\n"
            "## C001\n\n- level: chapter\n- severity: hard\n- status: pending\n",
            encoding="utf-8",
        )
        result = self.manager.snapshot(
            "paper-one", "outline_confirmed", confirm_user=True
        )
        self.assertEqual(result["version"], "V001_outline_confirmed")
        self.assertEqual(self.manager.load_state("paper-one")["status"], "outline_confirmed")

    def test_commented_decision_example_does_not_block(self):
        self.init()
        (self.workspace() / "decisions.md").write_text(
            "# Decisions\n\n<!--\n## S001\n\n- severity: hard\n- status: pending\n-->\n",
            encoding="utf-8",
        )
        self.assertEqual(self.manager.check("paper-one")["status"], "PASS")

    def test_results_gate_allows_placeholder_and_rejects_unbound_metric(self):
        self.init()
        result_file = self.workspace() / "draft" / "07_results_placeholder.md"
        result_file.write_text("# Results\n\n<!-- placeholder: result_required -->\n", encoding="utf-8")
        self.assertEqual(self.manager.check("paper-one")["status"], "PASS")
        result_file.write_text("# Results\n\nThe model achieved NSE = 0.80.\n", encoding="utf-8")
        errors = self.manager.check("paper-one")["errors"]
        self.assertTrue(any(item.startswith("unauthorized_results_content") for item in errors))
        self.assertTrue(any(item.startswith("result_claim_without_marker") for item in errors))

    def test_formula_is_not_a_drive_path(self):
        pattern = module.POSIX_DRIVE_RE
        self.assertIsNone(pattern.search("未舍入η/D/g及方向"))
        for path in ("/D/g/file", "原始目录/d/data", "η/D/groundwater"):
            self.assertIsNotNone(pattern.search(path))

    def test_local_path_leak_is_rejected_but_local_sources_is_exempt(self):
        self.init()
        project = self.workspace() / "project.md"
        project.write_text("D:\\private\\file.txt\n", encoding="utf-8")
        errors = self.manager.check("paper-one")["errors"]
        self.assertIn("local_path_leak:project.md", errors)
        project.write_text("# Project\n", encoding="utf-8")
        self.assertFalse(any(item.startswith("local_path_leak") for item in self.manager.check("paper-one")["errors"]))

    def test_snapshot_requires_confirmation_is_immutable_and_excludes_local_sources(self):
        self.init()
        with self.assertRaises(module.WorkspaceError):
            self.manager.snapshot("paper-one", "outline_confirmed")
        first = self.manager.snapshot("paper-one", "outline_confirmed", confirm_user=True)
        version = self.root / first["path"]
        self.assertTrue((version / "manifest.json").is_file())
        self.assertFalse((version / "local_sources.json").exists())
        state = json.loads((self.workspace() / "workspace.json").read_text(encoding="utf-8"))
        state["current_version"] = 0
        (self.workspace() / "workspace.json").write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaises(module.WorkspaceError):
            self.manager.snapshot("paper-one", "outline_confirmed", confirm_user=True)

    def test_snapshot_manifest_detects_tampering(self):
        self.init()
        result = self.manager.snapshot("paper-one", "outline_confirmed", confirm_user=True)
        version = self.root / result["path"]
        (version / "outline.md").write_text("tampered\n", encoding="utf-8")
        errors = self.manager.check("paper-one")["errors"]
        self.assertIn(
            f"version_file_tampered:{version.name}:outline.md",
            errors,
        )

    def test_head_drift_fails_check(self):
        self.init()
        (self.repo / "README.md").write_text("# Changed\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "changed"], cwd=self.repo, check=True)
        errors = self.manager.check("paper-one")["errors"]
        self.assertTrue(any(item.startswith("source_head_drift:TestRepo") for item in errors))

    def test_defer_source_requires_confirmation_and_disables_drift_check(self):
        state = self.init()
        old = state["source_bindings"]["TestRepo"]["commit"]
        claim_map = self.workspace() / "claim_map.md"
        claim_map.write_text(
            "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n"
            "|---|---|---|---|---|---|\n"
            f"| CLM-001 | claim | project:TestRepo@{old}:README.md#External | project_context | project_context_only | Introduction |\n",
            encoding="utf-8",
        )
        with self.assertRaises(module.WorkspaceError):
            self.manager.defer_source("paper-one", "TestRepo", "pause")
        result = self.manager.defer_source(
            "paper-one", "TestRepo", "not used in this round", confirm_user=True
        )
        self.assertEqual(result["affected_claims"], ["CLM-001"])
        self.assertEqual(module.parse_claim_rows(claim_map)[0]["status"], "needs_revalidation")
        (self.repo / "README.md").write_text("# Changed\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "changed"], cwd=self.repo, check=True)
        errors = self.manager.check("paper-one")["errors"]
        self.assertFalse(any(item.startswith("source_head_drift:TestRepo") for item in errors))
        sources = (self.workspace() / "sources.md").read_text(encoding="utf-8")
        self.assertIn("用户暂缓", sources)
        self.assertIn(old, sources)

    def test_deferred_source_claim_must_not_remain_active(self):
        state = self.init()
        old = state["source_bindings"]["TestRepo"]["commit"]
        self.manager.defer_source("paper-one", "TestRepo", "pause", confirm_user=True)
        claim_map = self.workspace() / "claim_map.md"
        claim_map.write_text(
            "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n"
            "|---|---|---|---|---|---|\n"
            f"| CLM-001 | claim | project:TestRepo@{old}:README.md#External | project_context | project_context_only | Introduction |\n",
            encoding="utf-8",
        )
        self.assertIn(
            "deferred_source_claim_active:CLM-001:TestRepo",
            self.manager.check("paper-one")["errors"],
        )

    def test_resume_source_preserves_claim_review_requirement(self):
        self.init()
        self.manager.defer_source("paper-one", "TestRepo", "pause", confirm_user=True)
        result = self.manager.resume_source("paper-one", "TestRepo", confirm_user=True)
        self.assertEqual(result["status"], "commit_pinned")
        self.assertEqual(
            self.manager.load_state("paper-one")["source_bindings"]["TestRepo"]["status"],
            "commit_pinned",
        )

    def test_refresh_keeps_changed_blob_claim_on_old_commit(self):
        state = self.init()
        old = state["source_bindings"]["TestRepo"]["commit"]
        claim_map = self.workspace() / "claim_map.md"
        claim_map.write_text(
            "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n"
            "|---|---|---|---|---|---|\n"
            f"| CLM-001 | claim | project:TestRepo@{old}:README.md#External | project_context | project_context_only | Introduction |\n",
            encoding="utf-8",
        )
        (self.repo / "README.md").write_text("# Changed\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "changed"], cwd=self.repo, check=True)
        result = self.manager.refresh_sources("paper-one", confirm_user=True)
        self.assertEqual(result["changes"][0]["needs_revalidation"], ["CLM-001"])
        row = module.parse_claim_rows(claim_map)[0]
        self.assertEqual(row["status"], "needs_revalidation")
        self.assertIn(old, row["evidence_ref"])

    def test_refresh_rebinds_unchanged_blob(self):
        state = self.init()
        old = state["source_bindings"]["TestRepo"]["commit"]
        claim_map = self.workspace() / "claim_map.md"
        claim_map.write_text(
            "# Claim Map\n\n| Claim ID | 拟表达论断 | Evidence Ref | 属性 | 状态 | 目标章节 |\n"
            "|---|---|---|---|---|---|\n"
            f"| CLM-001 | claim | project:TestRepo@{old}:README.md#External | project_context | project_context_only | Introduction |\n",
            encoding="utf-8",
        )
        (self.repo / "OTHER.md").write_text("other\n", encoding="utf-8")
        subprocess.run(["git", "add", "OTHER.md"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "other"], cwd=self.repo, check=True)
        new = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True, text=True, capture_output=True).stdout.strip()
        result = self.manager.refresh_sources("paper-one", confirm_user=True)
        self.assertEqual(result["changes"][0]["rebound_claims"], ["CLM-001"])
        row = module.parse_claim_rows(claim_map)[0]
        self.assertIn(new, row["evidence_ref"])
        self.assertEqual(row["status"], "project_context_only")

    def test_active_deep_read_guard_overrides_stale_record_and_locks_branch(self):
        self.init()
        self.write_literature_record()
        self.write_routes()
        guard = self.root / ".claude" / "tmp" / "deep-read" / "src_main.json"
        guard.parent.mkdir(parents=True)
        guard.write_text('{"source_id":"src_main","schema_version":1,"phase":"chapter_presented"}\n', encoding="utf-8")
        result = self.manager.reading_next("paper-one")
        self.assertEqual(result["next"]["status"], "deep_read_in_progress")
        self.assertEqual(result["next"]["delegated_skill"], "deep-read")
        self.assertEqual(result["locked_routes"][0]["route_id"], "R1.L1.B1")

    def test_eligibility_checks_real_files_and_confirmation(self):
        from paper_fixture import paper
        from wiki_core.io import write_text
        self.init()
        self.write_routes()
        _, rec = paper(self.root, "src_main", english=True)
        record = self.root / "_meta/literature_records/src_main.md"

        def candidate(**changes):
            write_text(record, "---\n" + json.dumps({**rec, **changes}) + "\n---\n")
            return self.manager.reading_next("paper-one")["next"]

        self.assertEqual(candidate()["blocking_gate"], "note_confirmation_required")
        self.assertEqual(candidate(conversion_quality="D")["delegated_skill"], "paper-ingest")
        self.assertEqual(candidate(translation_status="not_started")["delegated_skill"], "translate-paper")
        self.assertEqual(candidate(note_ready_confirmed=True, reading_note_status="revised")["status"],
                         "ready_for_deep_read")
        self.assertEqual(candidate(ingest_mode="retain_only")["delegated_skill"], "none")

    def test_review_plan_has_no_write_effects(self):
        from wiki_health_history import review_plan
        self.init()
        self.write_routes()
        before = {p: p.read_bytes() for p in self.workspace().rglob("*") if p.is_file()}
        result = review_plan(self.root, "paper-one")
        self.assertTrue(result["read_only"])
        self.assertTrue(all(x["relation"] == "pending" for x in result["pending_lineage"]))
        self.assertEqual(before, {p: p.read_bytes() for p in self.workspace().rglob("*") if p.is_file()})

    def test_lineage_direction_does_not_follow_reading_order(self):
        from wiki_core.routes import lineage
        self.assertEqual(lineage("B", "A", "直接延伸自"), lineage("A", "B", "后续延伸"))
        self.assertEqual(lineage("B", "A", "前驱"), lineage("A", "B", "后继"))
        self.assertEqual(lineage("B", "A", "现代案例")[2], "pending")
        self.assertEqual(lineage("A", "B", "并行基础"), lineage("B", "A", "并行基础"))

    def test_closed_parent_unlocks_unregistered_branch_for_ingest(self):
        self.init()
        self.write_literature_record(
            deep_read_status="completed", audit_status="completed", wiki_status="ingested"
        )
        self.write_routes()
        result = self.manager.reading_next("paper-one")
        self.assertEqual(result["route"]["route_id"], "R1.L1.B1")
        self.assertEqual(result["next"]["candidate_id"], "cand_branch")
        self.assertEqual(result["next"]["delegated_skill"], "paper-ingest")

    def test_reading_check_rejects_duplicate_doi(self):
        self.init()
        self.write_literature_record()
        self.write_routes(duplicate_doi=True)
        errors = self.manager._validate_literature_routes("paper-one")["errors"]
        self.assertTrue(any(item.startswith("duplicate_doi:") for item in errors))

    def test_markdown_routes_are_authoritative_and_no_render_command_exists(self):
        self.init()
        self.write_literature_record()
        self.write_routes()
        report = self.manager.reading_check("paper-one")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["route_count"], 2)
        self.assertEqual(report["candidate_count"], 2)
        parser = module.build_parser()
        with self.assertRaises(SystemExit):
            parser.parse_args(["reading-render", "--project-id", "paper-one"])


if __name__ == "__main__":
    unittest.main()
