from pathlib import Path

import pytest

from manuscript_workspace import ManuscriptWorkspace, WorkspaceError
from wiki_core.evidence import report
from wiki_core.io import write_json, write_text


def test_final_review_is_local_and_deferred_until_submission():
    root = Path.cwd()
    desk = ManuscriptWorkspace(root)
    write_json(root / "_meta/source_registry.yml", {"sources": {}})
    desk.init("first", "First")
    desk.init("second", "Second")
    path = desk.workspace("first") / "decisions.md"
    row = """## F001
- level: final_review
- question: Which interpretation?
- location: Intro and Figure 1
- trigger: full results
- severity: hard
- status: deferred
"""
    write_text(path, "<!--\n## F002\n- status: deferred\n-->\n" + row)
    before = path.read_bytes()
    assert desk.check("first")["status"] == "PASS"
    assert not desk.check("second")["final_review"]
    for action in ("argument-map", "evidence-check", "submission-check"):
        result = report(desk, "first", action)
        assert list(result["final_review"]) == ["F001"]
        assert result["final_review"]["F001"]["trigger"] == "full results"
        assert ("unresolved_final_review:F001" in result["issues"]) == (action == "submission-check")
    assert path.read_bytes() == before
    for state in ("accepted", "cancelled"):
        closed = row.replace("deferred", state) + "- decision:  \n- updated_at: today\n"
        write_text(path, closed)
        assert desk.check("first")["final_review"]
        write_text(path, closed.replace("decision:  ", "decision: omit label"))
        assert not report(desk, "first", "submission-check")["final_review"]
    write_text(path, row + row)
    with pytest.raises(WorkspaceError, match="duplicate final review"):
        desk.check("first")
