from test_research_projects import pair
from paper_fixture import paper
from wiki_core.io import sources, write_json, write_text
from wiki_core.evidence import report, locate, references


def test_strict_locator():
    text = "# Chapter\n## 2.3 Methods\nSee Table 1.\nTable 2. Example\n# Results\n# Results"
    assert locate(text, "§2.3") == locate(text, "§Methods") == (2, 2)
    assert locate(text, "L3-L5") == (3, 5)
    assert locate(text, "Table 2") == (4, 4)
    for tag in ("Table 1", "§Results", "§2", "L9", "§Method"):
        assert locate(text, tag) is None


def test_evidence_audit_separates_local_checks(pair):
    desk = pair[0]
    ws = desk.papers.workspace("article")
    _, rec = paper(desk.root, "src_local")
    registry = desk.root / "_meta/source_registry.yml"
    items = sources(registry)
    items["src_local"].update(source_role="primary_evidence", evidence_weight="medium")
    write_json(registry, {"sources": items})
    original = desk.root / rec["converted_file"]
    write_text(original, original.read_text(encoding="utf-8") + "\n## 2 Methods\n")
    write_text(ws/"claim_map.md", "| CLM-001 | test | src_local#§Methods | paper_evidence | ready | Methods |\n")
    write_text(ws/"draft/01_introduction.md", "# Introduction\n\n<!-- claim: CLM-001 -->\nTest.")
    assert desk.papers.check("article")["status"] == "PASS"
    trial = report(desk.papers, "article", "argument-map")
    assert trial["evidence"]["CLM-001"][0]["lines"]
    assert trial["claims"][0]["uses"] and trial["mode"] == "vault_only"
    write_text(original, original.read_text(encoding="utf-8")+"\n## Methods")
    assert report(desk.papers, "article", "evidence-check")["status"] == "BLOCKED"


def test_bibtex_never_invents_metadata():
    rows = [{"evidence_ref": "src_local#§2; src_missing#§1"}]
    meta = {"src_local": {"title": "Two & One", "metadata_status": "verified", "year": 2020,
                          "venue": "Journal", "authors": [{"family": "Li", "given": "Y."}]}}
    result = references(meta, rows)
    assert result["missing"] == ["metadata:src_missing"]
    assert "Two \\& One" in result["bibtex"] and "doi =" not in result["bibtex"]
