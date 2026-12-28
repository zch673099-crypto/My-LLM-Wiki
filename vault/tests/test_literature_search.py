import json
import pytest

from agent_lock import AgentLock, LockError
from test_research_projects import pair
from wiki_core.evidence import visible_citation, report
from wiki_core.io import write_json, write_text
from wiki_core.literature_search import LOG, listing, record
from wiki_core.routes import WorkspaceError


def event(*hits, name="s1"):
    return dict(batch=name, date="2026-12-16", topic="Intro", channel="web", hits=list(hits))


def test_search_history_and_live_candidate_binding(pair):
    desk = pair[0]
    manager = desk.papers
    ws = manager.workspace("article")
    manager.init("second", "Independent")
    target = ws / LOG
    lock = AgentLock(desk.root)
    token = lock.acquire("test", "test", [target.relative_to(desk.root).as_posix()])["owner_token"]
    write_json(desk.root / "_meta/source_registry.yml", {"sources": {
        "src_x": {"title": "A: Study", "year": 2020, "authors": [{"family": "Li"}],
                  "doi": "10.1234/ABC"}}})
    data = event({"source_id": "src_x"}, {"doi": "https://doi.org/10.1234/abc"},
                 {"title": "Ａ STUDY"}, {"title": "Unverified"})
    try:
        with pytest.raises(LockError):
            record(manager, "article", data, "wrong")
        with pytest.raises(WorkspaceError):
            record(manager, "second", data, token)
        assert record(manager, "article", data, token)["hits"] == 4
        assert record(manager, "article", data, token)["status"] == "unchanged"
        assert record(manager, "article", event(name="empty"), token)["hits"] == 0
        record(manager, "article", event({"title": "A Study"}, name="repeat"), token)
        saved = target.read_bytes()
        for bad in [event(), event({"title": "Test", "url": "https://x.org/?key=x"}, name="bad"),
                    event({"title": "Test", "source_id": "src_x"}, name="bad"),
                    event({"title": "D:/private"}, name="bad")]:
            with pytest.raises(WorkspaceError):
                record(manager, "article", bad, token)
        assert target.read_bytes() == saved
        lookup = listing(manager, "article")
        assert (lookup["batches"], lookup["hits"], lookup["count"]) == (3, 5, 2)
        assert listing(manager, "second")["count"] == 0
        assert len(listing(manager, "article", "src_x")["papers"][0]["searches"]) == 2
        write_text(ws / "literature/candidates/cand_x.md", "---\ndoi: 10.1234/abc\n---\n# A study")
        assert listing(manager, "article", unrouted=True)["count"] == 1
        record(manager, "article", event({"title": "A Study", "doi": "10.1234/v2"}, name="v2"), token)
        assert listing(manager, "article", unrouted=True)["count"] == 3
        assert any(p.get("ambiguous_version") for p in listing(manager, "article")["papers"])
    finally:
        lock.release(token)


def test_required_candidates_follow_route_not_just_note(pair):
    desk = pair[0]
    manager = desk.papers
    ws = manager.workspace("article")
    target = ws / LOG
    lock = AgentLock(desk.root)
    token = lock.acquire("test", "test", [target.relative_to(desk.root).as_posix()])["owner_token"]
    data = event({"title": "Paper", "doi": "10.1234/a"}, {"title": "Paper"},
                 {"title": "Style", "kind": "期刊指南"}, {"title": "未核", "kind": "预印本"})
    try:
        record(manager, "article", data, token)
        batch = json.loads(target.read_text(encoding="utf-8"))
        assert [r.pop("candidate_required") for r in batch["hits"]] == [True, True, False, True]
        write_text(target, json.dumps(batch) + "\n")
        original = target.read_bytes()
        assert record(manager, "article", data, token)["status"] == "unchanged"
        assert listing(manager, "article", pending=True)["count"] == 2
        write_text(ws / "literature/candidates/cand_a.md", "---\ndoi: 10.1234/a\n---\n# Paper")
        assert listing(manager, "article", pending=True)["count"] == 2
        path = ws / "literature/routes/main.md"
        for section in ("阅读顺序\n1.", "相关但非阻塞\n-"):
            write_text(path, "---\nproject_id: article\nroute_id: main\n---\n## " + section + " [[cand_a]]\n")
            paper = listing(manager, "article", "10.1234/a")["papers"][0]
            assert paper["candidate_status"] == "routed" and paper["route_ids"] == ["main"]
            assert listing(manager, "article", pending=True)["count"] == 1
        write_text(path, "---\nproject_id: other\nroute_id: main\n---\n## 阅读顺序\n1. [[cand_a]]\n")
        assert listing(manager, "article", pending=True)["count"] == 2
        assert target.read_bytes() == original
    finally:
        lock.release(token)


def test_visible_author_year():
    meta = {"authors": [{"family": "Ma"}], "year": 2026}
    for phrase in ("Ma et al. (2026)", "（Ma 等，2026）", "Ma & Li, 2026a"):
        assert visible_citation(phrase, meta)
    for phrase in ("Emma et al. (2026)", "Ma, 2025", "<!-- Ma, 2026 -->", "Ma suggested in 2026"):
        assert not visible_citation(phrase, meta)


def test_submission_citation_scope(pair):
    desk = pair[0]
    ws = desk.papers.workspace("article")
    write_json(desk.root / "_meta/source_registry.yml", {"sources": {
        "src_x": {"title": "A", "authors": [{"family": "Li"}], "year": 2020}}})
    write_text(ws/"claim_map.md", "| CLM-001 | test | src_x#§Methods | paper_evidence | needs_locator | Methods |\n")
    write_text(ws/"draft/01_introduction.md", "<!-- claim: CLM-001 -->\nLi (2020).\n\n<!-- claim: CLM-001 -->\nMa (2020).")
    result = report(desk.papers, "article", "submission-check")
    assert len(result["citation_gaps"]) == 1
    assert "missing_visible_citation:CLM-001:draft/01_introduction.md#block2" in result["issues"]
