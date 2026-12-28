"""End-to-end simulated manuscript plots. No research repository is consulted."""
from pathlib import Path
import json
import pytest

from test_research_projects import digest_tree, pair
from test_research_inspection import register_data
from agent_lock import AgentLock, LockError
from wiki_core import figures, outputs
from wiki_core.io import write_json
from wiki_core.data_profile import Dataset
from wiki_core.research_reader import inspect_file
from wiki_core.routes import WorkspaceError


def specimen(pair, share=True, table=False):
    desk, repo, _ = pair
    register_data(pair, {"file": "test.csv", "kind": "output", "plot": True, "allow_points": True,
                         "columns": ["time", "e"], "summaries": ["e"],
                         "display": "shareable" if share else "private", "min_group": 3})
    path = repo / "test.csv"
    path.write_bytes(b"time,e\n1,0.4\n2,-0.4\n3,\n4,0\n5,0.04\n")
    meta = inspect_file(desk, "second", "Docs", "test.csv").meta
    inp = {"project": "second", "source": "Docs", "file": path.name, "sha256": meta["sha256"],
           "commit": meta["commit"]}
    spec = {"input": inp, "question": "When does error increase?", "caption": "Five synthetic runs",
            "population": "All scheduled runs", "limitations": "One missing; not field evidence"}
    if table:
        spec["rows"] = [{"id": "mae", "label": "Absolute error", "field": "e",
                         "stat": "mean_absolute", "unit": "m"}]
    else:
        spec["panels"] = [{"id": "a", "kind": "series", "title": "Error trajectory",
                           "x": "time", "y": "e", "x_unit": "day", "unit": "m"}]
    family, aid = ("tables", "TAB-001") if table else ("figures", "FIG-001")
    workspace = desk.papers.workspace("article")
    registry = {"project_id": "article", "schema_version": 1, family: {aid: spec}}
    write_json(workspace / "outputs/manifest.json", registry)
    return workspace, registry, spec, aid


def publish_sample(pair, table=False):
    desk, _, _ = pair
    workspace, registry, spec, aid = specimen(pair, table=table)
    plan = outputs.run_output(desk.papers, "article", aid, "plan")
    expected = plan["prospective_shareable_paths"]
    decisions = (workspace/"decisions.md").relative_to(desk.root).as_posix()
    lock = AgentLock(desk.root)
    token = lock.acquire("fixture", "tests", expected+[decisions], [decisions])["owner_token"]
    result = outputs.run_output(desk.papers, "article", aid, "render", save=True, token=token)
    assert result["storage"] == "vault" and not result["scientific_acceptance"]
    assert outputs.run_output(desk.papers, "article", aid, "check")["verified"]
    return workspace, registry, spec, aid, token


@pytest.mark.parametrize("table", [False, True])
def test_output_saved_and_verified(pair, table):
    desk, repo, _ = pair
    workspace, registry, spec, aid, token = publish_sample(pair, table)
    before = digest_tree(repo)
    files = outputs.paths(workspace, aid, spec)
    assert all(f.is_file() for f in files.values())
    outputs.verify_frozen(desk.papers, "article", registry, aid)
    if table:
        assert "| 0.21 | 4 | 1 | 5 |" in files["md"].read_text()
    else:
        svg = files["svg"].read_text()
        assert "n=4/5" in svg and svg.count('stroke="#006da3"') == 2
        assert files["pdf"].read_bytes().startswith(b"%PDF")
    assert digest_tree(repo) == before
    with pytest.raises(WorkspaceError, match="already exists"):
        outputs.run_output(desk.papers, "article", aid, "render", save=True, token=token)
    files["md" if table else "svg"].write_bytes(b"bad")
    with pytest.raises(WorkspaceError, match="changed"):
        outputs.receipt(workspace, aid, spec)


def test_restricted_render_never_reaches_vault(pair):
    desk, repo, cfg = pair
    workspace, _, spec, aid = specimen(pair, share=False)
    before = digest_tree(repo)
    def attempt(**options):
        return outputs.run_output(desk.papers, "article", aid, "render", **options)
    assert attempt()["storage"] == "memory"
    with pytest.raises(WorkspaceError):
        attempt(save=True)
    for directory in (desk.root, repo):
        grant = cfg["sources"]["Docs"]["research"]
        grant["private_export"] = {"approved": True, "non_synced": True, "manuscript": "article",
                                   "directory": str(directory)}
        register_data(pair, grant["allow"][0])
        cfg["sources"]["Docs"]["research"] = grant
        write_json(desk.root/"30_Projects/Registry/second.local.json", cfg)
        with pytest.raises(WorkspaceError):
            attempt(private=True)
    assert before == digest_tree(repo)
    assert not (workspace / "outputs/rendered").exists()


def test_chinese_vector_labels_roundtrip():
    fitz = pytest.importorskip("fitz")
    spec = {"question": "如何判别", "caption": "设计", "population": "假设", "limitations": "示意",
            "panels": [{"id": "a", "title": "参数补偿诊断", "kind": "schematic", "steps": ["模型", "反证"]}]}
    result = figures.export(figures.draw(spec), spec)
    with fitz.open(stream=result["pdf"], filetype="pdf") as pdf:
        assert "参数补偿诊断" in pdf[0].get_text()


def test_failed_output_rolls_back_only_new_files(pair, monkeypatch):
    desk, repo, _ = pair
    target = Path.cwd() / "isolated"
    target.mkdir()
    existing = target / "before.svg"
    existing.write_bytes(b"preserve")
    attempted = {"svg": target / "test.svg", "pdf": target / "test.pdf"}
    original = Path.open
    def interrupted(self, *args, **kwargs):
        if self == attempted["pdf"]:
            raise OSError("interrupted")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "open", interrupted)
    with pytest.raises(OSError):
        outputs._persist(desk.papers, attempted, {"svg": b"a", "pdf": b"b"}, "", True)
    assert list(target.iterdir()) == [existing] and existing.read_bytes() == b"preserve"


@pytest.mark.parametrize("kind", sorted(figures.CHARTS))
def test_panels(kind):
    panel = {"id": "a", "kind": kind, "title": "Synthetic", "x": "x", "y": "y",
             "x_unit": "d", "unit": "m", "pair": "x", "interval": "range", "definition": "limits",
             "lower": "lo", "upper": "hi", "steps": ["Hypothesis", "Test", "Revise"]}
    data = Dataset(("x", "y", "lo", "hi"), tuple((i, i*2, i*2-1, i*2+1) for i in range(6)), {})
    if kind in {"box", "violin"}:
        data = Dataset(("x", "y"), tuple(("A", i) for i in range(6)), {})
    if kind in {"heatmap", "qualification"}:
        panel["value"] = "z"
        data = Dataset(("x", "y", "z"), tuple(("A", i, x if kind == "qualification" else i)
                       for i, x in enumerate(figures.COLORS)), {})
    spec = {"panels": [panel], "caption": "Synthetic", "question": "Test", "population": "All",
            "limitations": "Simulated"}
    data.policy["columns"] = list(data.fields)
    assert b"panel-a" in figures.draw(spec, data)
    if kind == "qualification":
        assert b"total=6 P=1 N=1 F=1 ?=1 -=1 NA=1" in figures.draw(spec, data)
