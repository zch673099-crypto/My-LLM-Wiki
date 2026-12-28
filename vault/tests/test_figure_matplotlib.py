"""Synthetic only. Cover optional dependencies, source policy and receipt replay."""
from dataclasses import replace
import sys

import pytest

from test_research_projects import pair
from test_figure_outputs import specimen
from agent_lock import AgentLock
from wiki_core import figure_design, figures, outputs, figure_matplotlib as mpl
from wiki_core.io import write_json
from wiki_core.routes import WorkspaceError


def test_shared_skill_entry():
    from pathlib import Path
    from wiki_core.workflows import manuscript_route
    for client in (".agents", ".claude"):
        route, refs = manuscript_route(Path(__file__).resolve().parents[1], client,
                                       "参考候选论文原图，用 Matplotlib 画实测与模拟过程图")
        assert route == "figure-table"
        assert {"figure_craft", "figures_and_tables", "literature_discovery"} <= set(refs)


def recipe():
    return dict(craft=2, renderer="matplotlib", question="Daily error?", caption="Test",
                limitations="Synthetic", population="Full dates",
                design=dict(position="demo", message="Compare", counterevidence="Missing"),
                panels=[dict(id="a", kind="series", title="Error", x="time", y="e",
                             unit="m", x_unit="day", mark="day", comparison="zero",
                             reference=0, resolution="daily")])


def test_plan_is_lazy(monkeypatch):
    spec = recipe()
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    assert figure_design.engine(spec) == "wiki-mpl-1"
    assert figures.plan(spec) == spec["panels"]
    with pytest.raises(WorkspaceError, match="Matplotlib"):
        mpl.render(spec, None)
    with pytest.raises(WorkspaceError):
        figures.plan(dict(spec, renderer="script.py"))
    with pytest.raises(WorkspaceError):
        figures.plan(dict(spec, script="file"))
    spec["panels"][0]["overlay"] = ["e"]
    with pytest.raises(WorkspaceError):
        figures.plan(spec)


def test_static_svg_only():
    for unsafe in (b'<image/>', b'<script/>', b'<g onclick="x"/>', b'<use href="file:///x"/>',
                   b'<g style="fill:url(https://example.invalid)"/>'):
        with pytest.raises(WorkspaceError):
            mpl.check_svg(b"<svg>" + unsafe + b"</svg>")


@pytest.fixture
def backend():
    return pytest.importorskip("matplotlib", minversion="3.9")


def test_example_dates_missing_fields_and_repeat(backend):
    import fitz
    from wiki_core.figure_audit import audit
    spec, rows = mpl.example()
    for p in spec["panels"]:
        p["title"] = p["y"]  # Portable across hosts without CJK fonts.
    first = mpl.render(spec, rows)
    assert first == mpl.render(spec, rows)
    assert len(first) == 7
    assert b"159/168" in first["panel-b.svg"] and b"164/168" in first["panel-a.svg"]
    assert b"Residual" not in first["panel-b.svg"]
    assert b"SYNTHETIC" in first["panel-a.svg"]
    assert audit(spec, first["pdf"])["status"] == "UNVERIFIED"
    with fitz.open(stream=first["pdf"], filetype="pdf") as doc:
        assert "SYNTHETIC" in doc[0].get_text()
    for bad in (rows.rows[:5]+rows.rows[6:], rows.rows[::-1], rows.rows[:2]*2):
        with pytest.raises(WorkspaceError, match="each day"):
            mpl.render(spec, replace(rows, rows=bad))
    with pytest.raises(WorkspaceError, match="authorized"):
        mpl.render(spec, replace(rows, policy={"columns": ["Date", "Rain", "Observed"]}))


def test_line_gaps_numeric_and_identity(backend):
    import numpy as np
    from matplotlib.figure import Figure
    from wiki_core.data_profile import Dataset
    d = Dataset(("time","e"), ((0,1),(1,None),(2,0),(3,-1)), {"columns":["time","e"]})
    p = recipe()["panels"][0]
    ax = Figure().subplots()
    mpl._panel(ax, p, d, 9)
    np.testing.assert_equal(ax.lines[0].get_ydata(), np.array([1, np.nan, 0, -1]))
    with pytest.raises(WorkspaceError):
        mpl._axis(dict(p, step=2), d)
    p.update(kind="scatter", x_unit="m", reference="identity")
    spec = dict(recipe(), panels=[p])
    assert mpl.render(spec, d)["pdf"].startswith(b"%PDF")


@pytest.mark.parametrize("shared", [True, False])
def test_registered_workflow(pair, backend, shared):
    desk, _, _ = pair
    workspace, registry, spec, aid = specimen(pair, share=shared)
    spec.update(recipe())
    write_json(workspace / "outputs/manifest.json", registry)
    def run(action, **kwargs):
        return outputs.run_output(desk.papers, "article", aid, action, **kwargs)
    if not shared:
        assert run("render")["storage"] == "memory"
        with pytest.raises(WorkspaceError, match="restricted"):
            run("render", save=True)
        return
    lock = AgentLock(desk.root)
    token = lock.acquire("mpl", "tests", run("plan")["prospective_shareable_paths"])["owner_token"]
    try:
        assert run("render", save=True, token=token)["storage"] == "vault"
        assert run("check")["status"] == "PASS"
        assert not run("audit")["scientific_acceptance"]
        outputs.verify_frozen(desk.papers, "article", registry, aid)
        proof = outputs.receipt(workspace, aid, spec)
        assert proof["runtime"]["packages"]["matplotlib"] == backend.__version__
        assert len(proof["runtime"]["renderer_sha256"]) == 64
        outputs.paths(workspace, aid, spec)["svg"].write_bytes(b"changed")
        with pytest.raises(WorkspaceError, match="changed"):
            run("check")
    finally:
        lock.release(token)
