import pytest

from agent_lock import AgentLock, LockError
from test_research_projects import pair
from wiki_core.confirmed_copy import OUTPUT, render
from wiki_core.io import write_text
from wiki_core.routes import WorkspaceError
from wiki_core.revision_annotations import compare, spans


@pytest.mark.parametrize("old,new", [
    ("A，B。", "A、B！"), ("$K=1$ [引文](x)", "$K≠1$ [引文](y)"),
    ("👩‍🔬 结果", "👩‍🔬  结果！"), ("", "新增"), ("删除", ""), ("保留", "保留"),
])
def test_round_trip(old, new):
    forward, reverse = old, new
    for a, b, c, d in reversed(spans(old, new)):
        forward = forward[:a] + new[c:d] + forward[b:]
        reverse = reverse[:c] + old[a:b] + reverse[d:]
    assert forward == new and reverse == old


def test_review_scope_and_moves():
    header = "# Title\n## 1. A\n"
    old = header + "甲\n乙\n丙\n## 2. B\n## References\n文献"
    proposal = header + "乙\n甲\n丙\n## 2. B\n新段\n---\n\n### 审阅说明（不入正文）\n说明"
    rows, counts, n = compare(old, proposal, {})
    assert counts == {"1": 1, "2": 1} and n == 2
    assert any(r.get("kind", "").startswith("移动") for r in rows)
    assert rows[-1]["section"] == "References" and "edits" not in rows[-1]
    bib = "<!-- cite: 1,2 --> 文献\n<!-- cite: 2 --> 新引文\n<!-- cite: 3 --> 不使用"
    rows, counts, n = compare(old, proposal, {}, bib)
    assert counts["References"] == 1 and n == 3 and rows[-1]["ref"] == 1
    for a,b,kind in [("甲乙", "甲\n乙", "拆分"), ("甲\n乙","甲乙","合并"), ("甲","","删除")]:
        rows, _, count = compare(header+a, header+b, {})
        assert count == 1 and rows[-1]["kind"] == kind
    with pytest.raises(WorkspaceError):
        compare(old, header + "## 3. Outside\nText", {})


def test_brief_status_is_live_local_navigation_not_approval(pair):
    manager = pair[0].papers
    ws = manager.workspace("article")
    write_text(ws / "outline.md", "## O04 Results Placeholder\n  - 4.1 补偿：待核\n")
    log = ws / "decisions.md"
    write_text(log, "## S001\n- status: pending\n- severity: hard\n"
                    "## F001\n- level: final_review\n- status: deferred\n")
    brief = manager.brief_status("article")
    assert brief["outline"]["4.1"] == "补偿"
    assert brief["pending_hard"] == ["S001"]
    assert brief["open_final_review"] == ["F001"]
    assert not brief["reading_map_unverified"]
    assert "source_bindings" not in brief and "results_authorized" not in brief
    write_text(log, "## S001\n- status: accepted\n## C001\n- status: accepted\n"
                    "- level: reading_map\n- reading: 4.1/S001/" + "a" * 64 + "\n")
    changed = manager.brief_status("article")
    assert changed["reading_map_unverified"] == ["4.1"]
    assert not changed["pending_hard"] and not changed["open_final_review"]
    assert not (ws / OUTPUT).exists()


def test_accepted_copy_is_section_scoped(pair):
    manager = pair[0].papers
    ws = manager.workspace("article")
    draft = ws / "draft/01_introduction.md"
    copy = ws / OUTPUT
    log = ws / "decisions.md"
    write_text(ws / "outline.md", "## O01 Introduction\n")
    text = "# Introduction\n\n## 1.1 A\n<!-- decision: S001 -->\nAccepted.\n\n## 1.2 B\nPending."
    write_text(draft, text)
    write_text(ws / "bibliography.md", "<!-- cite: 1.1 --> First ref\n<!-- cite: 1.2 --> Other ref")
    write_text(log, "## S001\n- status: accepted\n")
    initial = render(manager, "article")
    assert initial["status"] == "EMPTY" and not copy.exists()
    hashes = initial["sections"]
    log_text = log.read_text() + ("## C001\n- level: reading_map\n- status: accepted\n"
                                  f"- reading: 1.1/S001/{hashes['1.1']}\n")
    write_text(log, log_text)
    lock = AgentLock(manager.root)
    token = lock.acquire("test-copy", "Codex", [copy.relative_to(manager.root).as_posix()])["owner_token"]
    with pytest.raises(LockError):
        render(manager, "article", True, "not-owner")
    render(manager, "article", True, token)
    old = copy.read_text(encoding="utf-8")
    assert "Accepted." in old and "First ref" in old
    assert all(x not in old for x in ["decision:", "Other ref", "Pending.", "1.2 B"])
    assert render(manager, "article")["status"] == "PASS"
    write_text(ws / "outline.md", "## O01 Introduction\n  - 1.2 Planned：scope\n## O02 Results Placeholder\n  - 2.1 结构：secret\n")
    render(manager, "article", True, token)
    old = copy.read_text(encoding="utf-8")
    assert "## Abstract\n\n## Keywords" in old
    assert 'accepted_through: "1.1"' in old
    assert "### 1.2 B\n\n## 2. Results\n\n### 2.1 结构\n\n## References" in old
    assert all(s not in old for s in ["Pending.", "Placeholder", "secret", "Other ref"])
    write_text(draft, text.replace("Accepted.", "Changed."))
    preview = render(manager, "article")
    assert preview["status"] == "STALE" and preview["changed"] == ["1.1"]
    assert preview["sections"]["1.1"] != hashes["1.1"]
    with pytest.raises(WorkspaceError, match="unconfirmed"):
        render(manager, "article", True, token)
    assert copy.read_text(encoding="utf-8") == old
    log_text += ("## S003\n- status: accepted\n## C003\n- level: reading_map\n"
                 f"- status: accepted\n- reading: 1.1/S003/{preview['sections']['1.1']}\n")
    write_text(log, log_text)
    render(manager, "article", True, token)
    revised = copy.read_text(encoding="utf-8")
    assert "Changed." in revised and "Pending." not in revised
    write_text(log, log_text + "## S002\n- status: accepted\n## C002\n- level: reading_map\n"
               f"- status: accepted\n- reading: 1.2/S002/{hashes['1.2']}\n")
    render(manager, "article", True, token)
    assert "Other ref" in copy.read_text(encoding="utf-8")
    write_text(copy, "manual notes")
    with pytest.raises(WorkspaceError, match="edited"):
        render(manager, "article", True, token)
    assert copy.read_text() == "manual notes"
    lock.release(token)


@pytest.mark.parametrize("chapter", ["04_results", "05_discussion", "06_conclusions"])
def test_six_section_result_gate(pair, chapter):
    manager = pair[0].papers
    ws = manager.workspace("article")
    write_text(ws / "draft" / (chapter + ".md"), "# Section\n\nAn unapproved finding.")
    assert manager.check("article")["status"] == "FAIL"
