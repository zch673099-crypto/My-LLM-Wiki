import json
from pathlib import Path
import subprocess
import sys

import pytest

import research_projects
from agent_lock import AgentLock, LockError
from research_projects import Projects, REGISTRY, WorkspaceError
from wiki_core import project_sources
from wiki_core.io import sha256_file, write_json, write_text


def git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def digest_tree(repo):
    return {p.relative_to(repo): sha256_file(p) for p in repo.rglob("*") if p.is_file()}


def register(root, key, mode, papers="[]"):
    write_text(root / REGISTRY / f"{key}.md", f"""---
type: research_project
research_project_id: {key}
title: {key}
status: active
sync_mode: {mode}
manuscripts: {papers}
source_bindings: [Docs]
---
""")


@pytest.fixture
def pair():
    vault = Path.cwd() / "wiki"
    vault.mkdir()
    git(vault, "init", "-q")
    register(vault, "first", "paused")
    register(vault, "second", "manual_readonly", "[article]")
    projects = Projects(vault)
    projects.papers.init("article", "A")
    repo = Path.cwd() / "external"
    repo.mkdir()
    git(repo, "init", "-q")
    write_text(repo / "README.md", "# Project\nStage one\nno export\n")
    git(repo, "add", "README.md")
    git(repo, "-c", "user.email=test@example.org", "-c", "user.name=Tests", "commit", "-qm", "v1")
    write_text(repo / "README.md", "uncommitted: never import")
    auth = {"path": str(repo), "approved": True, "commit": git(repo, "rev-parse", "HEAD"),
            "files": ["README.md"], "summary_lines": {"README.md": [2]}}
    config = {"schema_version": 1, "project_id": "second", "sources": {"Docs": auth}}
    write_json(vault / REGISTRY / "second.local.json", config)
    return projects, repo, config


def test_local_only_and_paused_do_not_probe(pair, monkeypatch):
    projects, repo, _ = pair
    monkeypatch.setattr("research_projects.fixed_snapshot", lambda *a: pytest.fail("external probe"))
    assert len(projects.list()["projects"]) == 2
    assert projects.status("second", check=True)["check"] == "PASS"
    assert projects.status("first")["sources"]["Docs"]["binding_status"] == "deferred_by_user"
    with pytest.raises(WorkspaceError):
        projects.preview("first", "Docs")
    with pytest.raises(WorkspaceError):
        projects.view("first", "Docs")
    with pytest.raises(WorkspaceError):
        projects.view("second", "Other")
    with pytest.raises(WorkspaceError):
        projects.preview("second", "Other")
    with pytest.raises(WorkspaceError):
        projects.refresh("second", "Docs")
    with pytest.raises(LockError):
        projects.refresh("second", "Docs", confirm_user=True)


def test_view_cli_only_discloses_approved_lines_and_never_saves(pair, monkeypatch, capsys):
    projects, repo, cfg = pair
    before = digest_tree(repo), digest_tree(projects.root)
    monkeypatch.setattr(research_projects, "Projects", lambda: projects)
    args = ["research_projects.py", "preview-refresh", "--project-id", "second", "--source", "Docs"]
    monkeypatch.setattr(sys, "argv", [*args, "--view-only", "--json"])
    assert research_projects.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report == {"project": "second", "source": "Docs", "view": "read_only",
                      "commit": cfg["sources"]["Docs"]["commit"], "documents": ["README.md"],
                      "section": None, "approved_lines": {"README.md": {"2": "Stage one"}},
                      "evidence_role": "project_context", "results_granted": False}
    for suffix in (["--section", "Project", "--view-only"], ["--document", "README.md"],
                   ["--view-only", "--confirm-user"]):
        monkeypatch.setattr(sys, "argv", args + suffix)
        with pytest.raises(SystemExit) as exc:
            research_projects.main()
        assert exc.value.code == 2
    assert (digest_tree(repo), digest_tree(projects.root)) == before


def test_separately_authorized_section_is_transient_and_document_scoped(pair, monkeypatch):
    projects, repo, cfg = pair
    doc = "governance/Plan.md"
    write_text(repo / doc, "# 研究计划\n## 试验方案\n" + "比较两组模型\n" * 7 + "## 结果\n未授权\n")
    git(repo, "add", doc)
    git(repo, "-c", "user.email=test@example.org", "-c", "user.name=Tests", "commit", "-qm", "plan")
    auth = cfg["sources"]["Docs"]
    auth.update(commit=git(repo, "rev-parse", "HEAD"), files=["README.md", doc],
                view_sections={doc: {"试验方案": [2, 9]}})
    write_json(projects.root / REGISTRY / "second.local.json", cfg)
    write_text(repo / doc, "dirty edit")
    before = digest_tree(repo), digest_tree(projects.root)
    assert projects.preview("second", "Docs")["snapshot"]["approved_lines"] == {"README.md": {"2": "Stage one"}}
    seen = []
    original = project_sources.blob

    def checked_blob(repo, commit, path):
        seen.append(path)
        return original(repo, commit, path)

    monkeypatch.setattr(project_sources, "blob", checked_blob)
    report = projects.view("second", "Docs", document=doc, section="试验方案")
    assert seen == [doc]
    assert report["section"] == "试验方案"
    assert report["approved_lines"] == {doc: {"2": "## 试验方案", **{str(i): "比较两组模型" for i in range(3, 10)}}}
    assert not projects.view("second", "Docs", document=doc)["approved_lines"]
    assert (digest_tree(repo), digest_tree(projects.root)) == before


def test_preview_and_confirm_preserve_git_and_claims(pair):
    projects, repo, config = pair
    claim = projects.papers.workspace("article") / "claim_map.md"
    write_text(claim, "| CLM-001 | thesis | project:Docs@" + "a" * 40 +
               ":README.md#A | project_context | project_context_only | Background |\n")
    before = digest_tree(repo), digest_tree(claim.parent)
    preview = projects.preview("second", "Docs")
    assert preview["snapshot"]["approved_lines"] == {"README.md": {"2": "Stage one"}}
    assert "never import" not in str(preview)
    assert not (projects.root / preview["target"]).exists()
    lock = AgentLock(projects.root)
    token = lock.acquire("refresh", "Test", [preview["target"]])["owner_token"]
    args = dict(confirm_user=True, owner_token=token)
    with pytest.raises(WorkspaceError, match="preview ID required"):
        projects.refresh("second", "Docs", **args)
    with pytest.raises(WorkspaceError, match="preview changed"):
        projects.refresh("second", "Docs", preview_id="stale", **args)
    assert projects.refresh("second", "Docs", preview_id=preview["preview_id"], **args)["written"]
    current = projects.preview("second", "Docs")
    assert not projects.refresh("second", "Docs", preview_id=current["preview_id"], **args)["written"]
    assert lock.verify_paths(token)["ok"]
    lock.release(token)
    assert (digest_tree(repo), digest_tree(claim.parent)) == before
    article = projects.status("second")["papers"][0]
    assert article["effective_revalidation"] == ["CLM-001"]
    assert not article["results_authorized"]
    assert projects.status("first")["sources"]["Docs"]["snapshot"] is None


def test_absent_approval_drift_and_scope(pair, monkeypatch):
    projects, repo, cfg = pair
    path = projects.root / REGISTRY / "second.local.json"
    auth = cfg["sources"]["Docs"]
    for override in ({"approved": False}, {"files": ["../bad.md"]}, {"files": ["private/keys.md"]},
                     {"path": str(repo / "missing")}, {"commit": "a" * 40}, {"commit": "HEAD"}):
        write_json(path, {**cfg, "sources": {"Docs": {**auth, **override}}})
        with pytest.raises(WorkspaceError):
            projects.preview("second", "Docs")
        with pytest.raises(WorkspaceError):
            projects.view("second", "Docs")
    write_json(path, cfg)
    heads = iter([auth["commit"], "0" * 40] * 2)
    monkeypatch.setattr(project_sources, "head", lambda _: next(heads))
    with pytest.raises(WorkspaceError, match="changed"):
        projects.preview("second", "Docs")
    with pytest.raises(WorkspaceError, match="changed"):
        projects.view("second", "Docs")


def test_view_denies_unapproved_or_invalid_scope_before_probe(pair, monkeypatch):
    projects, _, cfg = pair
    monkeypatch.setattr(project_sources, "validate_repo", lambda *_: pytest.fail("external probe"))
    auth = cfg["sources"]["Docs"]
    config = projects.root / REGISTRY / "second.local.json"
    for doc, section in [("../bad.md", None), ("README.md", "Project"), ("Other.md", None)]:
        with pytest.raises(WorkspaceError):
            projects.view("second", "Docs", document=doc, section=section)
    for span in ([0, 1], [3, 2], [True, 3], [1, 81], [1], "all"):
        auth["view_sections"] = {"README.md": {"Project": span}}
        write_json(config, cfg)
        with pytest.raises(WorkspaceError):
            projects.view("second", "Docs", document="README.md", section="Project")
    for doc in ("_drafts/Plan.md", "runtime/Plan.md", "holdout/Plan.md", "data/Plan.md", "Assets/Plan.md"):
        auth.update(files=[doc], summary_lines={doc: [1]})
        write_json(config, cfg)
        with pytest.raises(WorkspaceError):
            projects.view("second", "Docs")


def test_active_project_cannot_override_manuscript_deferral_or_scope(pair, monkeypatch):
    projects, repo, _ = pair
    monkeypatch.setattr(project_sources, "validate_repo", lambda *_: pytest.fail("external probe"))
    state_file = projects.papers.workspace("article") / "workspace.json"
    state = json.loads(state_file.read_text(encoding="utf-8"))
    for status in ("deferred_by_user", "unavailable", "unknown"):
        state["source_bindings"] = {"Docs": {"status": status, "committed_files": ["README.md"]}}
        write_json(state_file, state)
        with pytest.raises(WorkspaceError, match="no probe"):
            projects.view("second", "Docs")
    state["source_bindings"] = {"Docs": {"status": "commit_pinned", "committed_files": ["Plan.md"]}}
    write_json(state_file, state)
    with pytest.raises(WorkspaceError, match="legacy registration"):
        projects.view("second", "Docs")
    write_json(state_file.with_name("local_sources.json"), {"external_paths": {"Docs": str(repo)}})
    with pytest.raises(WorkspaceError, match="exceeds"):
        projects.view("second", "Docs")


def test_unapproved_head_stops_before_any_document_read(pair, monkeypatch):
    projects, _, _ = pair
    monkeypatch.setattr(project_sources, "head", lambda _: "b" * 40)
    monkeypatch.setattr(project_sources, "blob", lambda *_: pytest.fail("read after version drift"))
    with pytest.raises(WorkspaceError, match="HEAD differs"):
        projects.view("second", "Docs")


def test_view_discards_scope_changed_during_read(pair, monkeypatch):
    projects, _, cfg = pair
    original = research_projects.fixed_snapshot

    def revoke(*args, **kwargs):
        result = original(*args, **kwargs)
        cfg["sources"]["Docs"]["approved"] = False
        write_json(projects.root / REGISTRY / "second.local.json", cfg)
        return result

    monkeypatch.setattr(research_projects, "fixed_snapshot", revoke)
    with pytest.raises(WorkspaceError, match="authorization"):
        projects.view("second", "Docs")


def test_view_checks_heading_scope_and_sanitization(pair, monkeypatch):
    projects, _, cfg = pair
    cfg["sources"]["Docs"]["view_sections"] = {"README.md": {"Project": [1, 2]}}
    write_json(projects.root / REGISTRY / "second.local.json", cfg)
    original = project_sources.git_run

    def read_blob(repo, *args, **kwargs):
        result = original(repo, *args, **kwargs)
        if args[:2] == ("cat-file", "blob"):
            result.stdout = content
        return result

    monkeypatch.setattr(project_sources, "git_run", read_blob)
    for content in ("# Wrong\nContext", "# Project\n", "# Project\n### Next", "# Project\none\u2028two",
                    "# Project\nsecret: example", "# Project\nD:/local/example"):
        with pytest.raises(WorkspaceError):
            projects.view("second", "Docs", document="README.md", section="Project")


def test_rejects_committed_symlink_without_opening_it(pair, monkeypatch):
    projects, _, _ = pair
    original = project_sources.git_run

    def redirected(repo, *args, **kw):
        result = original(repo, *args, **kw)
        if args[0] == "ls-tree":
            result.stdout = result.stdout.replace("100644", "120000")
        assert args[0] != "cat-file"
        return result

    monkeypatch.setattr(project_sources, "git_run", redirected)
    with pytest.raises(WorkspaceError, match="redirected"):
        projects.preview("second", "Docs")

def test_claim_checks_original_role_not_language_or_filename(pair):
    from paper_fixture import paper
    from wiki_core.io import sources

    projects, _, _ = pair
    root = projects.root
    _, rec = paper(root, "src_local")
    registry_file = root / "_meta/source_registry.yml"
    registry = sources(registry_file)
    registry["src_local"].update(source_role="primary_evidence", evidence_weight="medium")
    write_json(registry_file, {"sources": registry})
    claim = projects.papers.workspace("article") / "claim_map.md"

    def check(reference):
        write_text(claim, f"| CLM-001 | claim | {reference} | paper_evidence | ready | Methods |\n")
        return projects.papers.check("article")["status"]

    assert rec["converted_file"].endswith("_zh.md")
    assert check("src_local#§2") == "PASS"
    for ref in ("wiki:../escape.md#§2", "wiki:" + rec["translation_file"] + "#§2",
                "wiki:07_Writing/candidates/a.md#§2", "cand_local#§2", "project:Docs@" + "a" * 40 + ":README.md#A"):
        assert check(ref) == "FAIL"
    registry["src_local"].update(evidence_weight="unverified")
    write_json(registry_file, {"sources": registry})
    assert check("src_local#§2") == "FAIL"
    registry["src_local"].update(evidence_weight="medium")
    write_json(registry_file, {"sources": registry})
    original = root / rec["converted_file"]
    write_text(original, original.read_text(encoding="utf8").replace("primary_evidence", "reading_aid"))
    assert check("src_local#§2") == "FAIL"

def test_changed_permission_during_refresh_prevents_save(pair, monkeypatch):
    projects, _, cfg = pair
    preview = projects.preview("second", "Docs")
    lock = AgentLock(projects.root)
    token = lock.acquire("refresh", "Test", [preview["target"]])["owner_token"]
    original = projects._preview

    def change_scope(*args):
        result = original(*args)
        cfg["sources"]["Docs"]["summary_lines"] = {}
        write_json(projects.root / REGISTRY / "second.local.json", cfg)
        return result

    monkeypatch.setattr(projects, "_preview", change_scope)
    with pytest.raises(WorkspaceError, match="scope changed"):
        projects.refresh("second", "Docs", confirm_user=True, preview_id=preview["preview_id"], owner_token=token)
    assert not (projects.root / preview["target"]).exists()
    lock.release(token)
