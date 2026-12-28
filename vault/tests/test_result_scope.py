import json
import pytest

from test_research_projects import pair
from test_figure_outputs import publish_sample
from wiki_core.io import write_json, write_text
from wiki_core import result_scope as scope
from wiki_core.routes import WorkspaceError
from agent_lock import LockError


def result_fixture(pair):
    workspace, data, spec, _, token = publish_sample(pair, table=True)
    data["results"] = {}
    lines = []
    for n in ("001", "002"):
        statement = f"The mean absolute error was 0.21 m (series {n})."
        data["results"]["RES-"+n] = {
            "claim_id": "CLM-"+n, "statement": statement, "metric": "mae", "strength": "medium",
            "limits": "Synthetic population only", "targets": ["draft/06_results.md"],
            "assets": ["table:TAB-001#row-mae"]}
        lines.append(f"| CLM-{n} | {statement} | result:RES-{n}#mae;table:TAB-001#row-mae "
                     "| research_result | blocked_result | Results |")
    write_text(workspace/"claim_map.md", "\n".join(lines))
    write_json(workspace/"outputs/manifest.json", data)
    return workspace, data, token


def confirm(pair, token, ids, revoke=False, **opts):
    papers = pair[0].papers
    preview = scope.preview(papers, "article", ids, revoke=revoke)
    if not revoke:
        proof = preview["evidence"]["TAB-001"]
        assert proof["population"] == "All scheduled runs" and proof["input"]["sha256"]
        assert "0.04" not in json.dumps(proof)
    return scope.decide(papers, "article", ids, preview_id=preview["preview_id"],
                        confirm_user=True, token=token, revoke=revoke, **opts)


def test_batch_authorization_is_scoped(pair):
    manager = pair[0].papers
    ws, data, token = result_fixture(pair)
    state = manager.load_state("article")
    write_json(ws/"workspace.json", dict(state, results_authorized=True))
    first = data["results"]["RES-001"]
    path = ws/"draft/06_results.md"
    block = "<!-- claim: CLM-001 -->\n<!-- result: RES-001 -->\n" + first["statement"]
    write_text(path, "# Results\n\n"+block)
    assert manager.check("article")["status"] == "FAIL"
    result = confirm(pair, token, ["RES-001"])
    assert manager.check("article")["status"] == "FAIL"  # blocked claim unchanged
    table = ws/"claim_map.md"
    write_text(table, table.read_text().replace("blocked_result", "ready", 1))
    checked = manager.check("article")
    assert checked["status"] == "PASS", checked
    assert checked["approved_results"] == ["RES-001"]
    with pytest.raises(WorkspaceError):
        scope.decide(manager, "article", ["RES-001"], preview_id=result["batch"],
                     confirm_user=True, token=token)
    for target in ("draft/abstract.md", "draft/07_discussion.md", "draft/图注.md",
                   "presentation/report.md", "submission/letter.md"):
        write_text(ws/target, block)
        assert manager.check("article")["status"] == "FAIL"
        write_text(ws/target, "<!-- placeholder: experiment_pending -->")
    write_text(path, block+" Therefore the model is correct.")
    assert manager.check("article")["status"] == "FAIL"
    write_text(path, block)
    confirm(pair, token, ["RES-001"], revoke=True)
    assert manager.check("article")["status"] == "FAIL"


def test_local_pause_invalidates_approval_without_probe(pair, monkeypatch):
    from test_research_projects import register
    ws, data, token = result_fixture(pair)
    confirm(pair, token, ["RES-001"])
    register(pair[0].root, "second", "paused", "[article]")
    monkeypatch.setattr("wiki_core.research_reader._revision",
                        lambda *args: pytest.fail("external probe"))
    assert pair[0].papers.check("article")["stale_results"] == ["RES-001"]
    confirm(pair, token, ["RES-001"], revoke=True)


def test_stale_inputs_and_decisions(pair):
    manager = pair[0].papers
    ws, data, token = result_fixture(pair)
    ids = ["RES-001", "RES-002"]
    with pytest.raises(LockError):
        confirm(pair, "wrong", ids)
    confirm(pair, token, ids)
    assert manager.check("article")["approved_results"] == ids
    data["results"]["RES-001"]["strength"] = "high"
    write_json(ws/"outputs/manifest.json", data)
    assert manager.check("article")["stale_results"] == ids[:1]
    (pair[1] / "test.csv").write_bytes(b"time,e\n1,0.5")
    with pytest.raises(WorkspaceError):
        scope.preview(manager, "article", ids)
    confirm(pair, token, ids, revoke=True)


@pytest.mark.parametrize("filename,body", [
    ("new.md", "# Results\n\nEverything worked."),
    ("new.md", "NSE=0.99 <!-- placeholder: result_required -->"),
    ("new.md", "# Results: program achieved NSE=0.9"),
    ("new.md", "<!-- claim: CLM-010 -->\n本研究证明了模型正确。"),
    ("discussion.md", "A plausible success."),
    ("conclusion.md", "本方法已有效。")])
def test_no_legacy_bypass(pair, filename, body):
    manager = pair[0].papers
    ws = manager.workspace("article")
    write_json(ws/"workspace.json", dict(manager.load_state("article"), results_authorized=True))
    write_text(ws/"draft"/filename, body)
    assert any("unauthorized_results" in err for err in manager.check("article")["errors"])


def test_snapshot_rejects_unchecked_files_and_matches_outline(pair):
    manager = pair[0].papers
    ws = manager.workspace("article")
    write_text(ws/"draft/nested/manifest.json", "private")
    with pytest.raises(WorkspaceError):
        manager.snapshot("article", "test", confirm_user=True)
    titles = manager._draft_files("research-article")
    assert len(titles) == 8 and "06_results_placeholder.md" in titles
