"""Isolated acceptance for editorial decisions, numerical fidelity and scoped evidence."""

from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest
from test_research_projects import pair, digest_tree
from test_figure_outputs import specimen
from agent_lock import AgentLock
from wiki_core import figures, outputs, result_scope, figure_design, figure_audit
from wiki_core.data_profile import Dataset
from wiki_core.io import write_json, write_text
from wiki_core.research_reader import inspect_file
from wiki_core.routes import WorkspaceError
from manuscript_workspace import build_parser


def recipe(kind="series"):
    return dict(
        craft=2,
        question="What changes?",
        caption="Synthetic",
        population="all",
        limitations="Synthetic",
        design=dict(position="main", message="test", counterevidence="overlap"),
        panels=[
            dict(
                id="a",
                kind=kind,
                x="time",
                y="e",
                title="Error",
                unit="m",
                x_unit="day",
                resolution="daily",
                comparison="control",
                mark="one time",
            )
        ],
    )


def test_before_any_recipe_or_data():
    def pick(intent, paired=False, n=None):
        report = figure_design.shortlist("Compare models", intent, paired, n)
        assert not report["external_read"] and not report["data_verified"]
        return report["panels"][0]["candidates"][0]

    assert pick("comparison", True) == "paired"
    assert pick("comparison") == "box"
    assert pick("distribution", n=6) == "individual points"
    assert pick("relationship", n=8000) == "density"
    for intent in ("network", "spatial", "composition"):
        report = figure_design.shortlist("Specialist design", intent)
        assert report["panels"][0]["directly_supported"] == []


def test_density_layout_cannot_change_counts():
    rows = Dataset(("time", "e"), tuple((i, i % 3) for i in range(120)), {"columns": ["time", "e"]})
    spec = recipe("density")
    spec["panels"][0]["bins"] = [12, 3]

    def counts(width):
        spec["style"] = {"width": width}
        nodes = ET.fromstring(figures.draw(spec, rows))
        return [int(n.attrib["data-count"]) for n in nodes.iter() if "data-count" in n.attrib]

    assert counts("single") == counts("double")
    assert sum(counts("double")) == 120
    before = outputs._science("article", "FIG-001", spec, None)
    spec["style"]["dpi"] = 600
    assert before == outputs._science("article", "FIG-001", spec, None)
    spec["panels"][0]["bins"] = [6, 6]
    assert before != outputs._science("article", "FIG-001", spec, None)


def test_repeat_exports_are_identical():
    spec = recipe()
    rows = Dataset(("time", "e"), tuple((i, i % 3) for i in range(10)), {"columns": ["time", "e"]})
    svg = figures.draw(spec, rows)
    first = figures.export(svg, spec)
    for _ in range(5):
        assert first == figures.export(svg, spec)


def test_shared_signed_scale_and_local_warning():
    spec = recipe("heatmap")
    a = spec["panels"][0]
    a.update(group="head", scale="shared", value="small")
    b = dict(a, id="b", value="large")
    spec["panels"].append(b)
    fields = ("time", "e", "small", "large")
    data = Dataset(
        fields, tuple((i, "A", i * 0.2, i * 2) for i in [-1, 0, 1]), {"columns": list(fields)}
    )

    def fills():
        root = ET.fromstring(figures.draw(spec, data))
        return [
            [n.get("fill") for n in g.iter() if n.tag.endswith("rect")] for g in root if g.get("id")
        ]

    left, right = fills()
    assert left[1] == right[1] == "#ffffff" and left[2] != right[2]
    b["unit"] = "km"
    with pytest.raises(WorkspaceError):
        fills()
    b["unit"] = "m"
    a["scale"] = b["scale"] = "local"
    assert fills()[0] == fills()[1]
    art = figures.export(figures.draw(spec, data), spec)
    assert figure_audit.audit(spec, art["pdf"])["status"] == "REVIEW"


def test_profile_privacy_and_scale():
    cols = ("e", "basin", "station")
    rows = tuple((v, "hidden", str(v)) for v in [-2, 2] for i in range(5))
    d = Dataset(cols, rows, {"columns": list(cols), "summaries": ["e"]})
    basic = d.figure_profile()
    assert "hidden" not in str(basic) and "median" not in basic["fields"]["e"]
    assert basic["candidates"][0]["mae"] == 2
    d.policy.update(figure_stats=True, figure_scales=[cols])
    assert [r["spread"] for r in d.figure_profile()["scales"]] == [0, 4]
    d.policy["min_group"] = 6
    assert d.figure_profile()["scales"][-1]["suppressed"]


def test_same_data_different_question_and_design():
    spec = recipe()
    p = spec["panels"][0]
    assert figure_design.design(spec)["panels"][0]["candidates"][0] == "series"
    p.update(intent="relationship", kind="scatter")
    assert figure_design.design(spec)["panels"][0]["candidates"][0] == "scatter"
    p.update(kind="paired", pair="id")
    with pytest.raises(WorkspaceError):
        figures.plan(spec)
    p["x_unit"] = "m"
    rows = Dataset(
        ("time", "e", "id"), tuple((i, i, 0) for i in range(7)), {"columns": ["time", "e", "id"]}
    )
    with pytest.raises(WorkspaceError, match="pair"):
        figures.draw(spec, rows)


def test_set_and_cli():
    spec = recipe()
    spec["style"] = {"colours": {"A": "#006da3"}}
    spec["panels"][0]["semantic"] = "A"
    second = deepcopy(spec)
    second["style"]["colours"]["A"] = "#aa3838"
    result = figure_design.review_set({"1": spec, "2": second})
    assert result["status"] == "REVIEW" and ["2", "colour", "A"] in result["issues"]
    for name in ("design", "audit", "set-check"):
        args = ["figure-" + name, "--project-id", "article", "--json"]
        build_parser().parse_args(args + ([] if name == "set-check" else ["--asset", "FIG-001"]))


@pytest.mark.parametrize("private", [False, True])
def test_two_inputs_one_evidence_boundary(pair, private):
    desk, repo, cfg = pair
    ws, reg, initial, aid = specimen(pair)
    cfgpath = desk.root / "30_Projects/Registry/second.local.json"
    rules = cfg["sources"]["Docs"]["research"]["allow"]
    rules.append(dict(rules[0], file="second.csv", display="private" if private else "shareable"))
    write_json(cfgpath, cfg)
    other = repo / "second.csv"
    other.write_bytes(b"time,e\n1,0.3\n2,0\n3,-0.3\n4,0\n")
    meta = inspect_file(desk, "second", "Docs", "second.csv").meta
    spec = recipe()
    spec["inputs"] = {
        "cal": initial["input"],
        "test": dict(initial["input"], file=other.name, sha256=meta["sha256"]),
    }
    spec["panels"][0].update(source="cal", semantic="A", group="err")
    spec["panels"].append(dict(spec["panels"][0], id="b", source="test", semantic="B"))
    spec["style"] = {"colours": {"A": "#006da3", "B": "#aa3811"}}
    reg["figures"][aid] = spec
    statement = "The simulated series differed."
    reg["results"] = {
        "RES-001": dict(
            statement=statement,
            claim_id="CLM-001",
            metric="residual",
            strength="low",
            limits="test",
            targets=["draft/06_results.md"],
            assets=["figure:FIG-001#panel-a"],
        )
    }
    write_text(
        ws / "claim_map.md",
        f"| CLM-001 | {statement} | result:RES-001#residual;figure:FIG-001#panel-a | research_result | blocked_result | Results |",
    )
    write_json(ws / "outputs/manifest.json", reg)

    def invoke(action, **kwargs):
        return outputs.run_output(desk.papers, "article", aid, action, **kwargs)

    before = digest_tree(repo)
    assert not invoke("design")["external_read"]
    files = invoke("plan")["prospective_shareable_paths"]
    if private:
        assert invoke("render")["access"] == "private"
        with pytest.raises(WorkspaceError, match="restricted"):
            invoke("render", save=True)
        assert not (ws / "outputs/rendered").exists()
        return
    token = AgentLock(desk.root).acquire("fixture", "tests", files, [])["owner_token"]
    result = invoke("render", save=True, token=token)
    assert {"panel-a.svg", "panel-b.svg", "legend.svg"} <= set(result["formats"])
    assert invoke("check")["verified"] and invoke("audit")["embedded"]

    def preview():
        return result_scope.preview(desk.papers, "article", ["RES-001"])

    assert preview()["evidence"][aid]["inputs"] == spec["inputs"]
    assert before == digest_tree(repo)
    rules[1]["plot"] = False
    write_json(cfgpath, cfg)
    with pytest.raises(WorkspaceError):
        preview()
    rules[1]["plot"] = True
    write_json(cfgpath, cfg)
    other.write_bytes(other.read_bytes() + b"5,0\n")
    with pytest.raises(WorkspaceError):
        preview()
    outputs.paths(ws, aid, spec)["panel-b.svg"].write_bytes(b"tamper")
    with pytest.raises(WorkspaceError, match="changed"):
        invoke("check")


def test_zoom_keeps_overview_and_n():
    spec = recipe("scatter")
    data = Dataset(("time", "e"), tuple((i, i) for i in range(20)), {"columns": ["time", "e"]})
    spec["panels"].append(dict(spec["panels"][0], id="b", overview="a", zoom=[1, 8, 1, 8]))
    art = figures.draw(spec, data)
    assert b"n=8/20" in art and b"stroke-dasharray" in art
    spec["panels"][1]["zoom"][1] = 22
    with pytest.raises(WorkspaceError, match="outside"):
        figures.draw(spec, data)


def test_publication_audit_and_scoped_claim():
    spec = recipe()
    data = Dataset(("time", "e"), tuple((i, i - 2) for i in range(6)), {"columns": ["time", "e"]})
    spec["style"] = {
        "journal": {
            "source": "https://example.org",
            "checked": "2026-12-15",
            "min_pt": 10,
            "max_pt": 11,
            "max_mb": 1,
            "min_dpi": 600,
            "width_mm": 90,
            "height_mm": 200,
        }
    }
    report = figure_audit.audit(spec, figures.export(figures.draw(spec, data), spec)["pdf"])
    assert report["status"] == "REVIEW" and report["landed_pt"] == [9]
    assert not report["scientific_acceptance"]


def test_identity_does_not_change_data_coordinates():
    spec = recipe("scatter")
    p = spec["panels"][0]
    p["x_unit"] = "m"
    rows = Dataset(("time", "e"), tuple((i, i) for i in range(7)), {"columns": ["time", "e"]})
    before = figures.draw(spec, rows)
    p["reference"] = "identity"
    after = figures.draw(spec, rows)

    def points(svg):
        return [n.attrib for n in ET.fromstring(svg).iter() if n.tag.endswith("circle")]

    assert points(before) == points(after) and b"stroke-dasharray" in after


def test_cross_kind_y_and_sequential():
    spec = recipe("series")
    p = spec["panels"][0]
    p["share_y"] = "head"
    spec["panels"].append(dict(p, id="b", kind="box", x="model"))
    rows = Dataset(
        ("time", "model", "e"),
        tuple((i, "A", i) for i in range(7)),
        {"columns": ["time", "model", "e"]},
    )
    assert b"panel-b" in figures.draw(spec, rows)
    spec = recipe("heatmap")
    spec["panels"][0].update(y="model", value="e", palette="sequential", scale="shared", group="g")
    assert b"white 0" in figures.draw(spec, rows)


@pytest.mark.parametrize("kind", ["box", "violin", "interval", "paired", "series", "scatter"])
def test_article_panels(kind):
    spec = recipe(kind)
    p = spec["panels"][0]
    fields = ("time", "e", "id", "lo", "hi")
    rows = Dataset(
        fields,
        tuple(
            (i if kind not in {"box", "violin"} else "set", i, i, i - 1, i + 1) for i in range(8)
        ),
        {"columns": list(fields)},
    )
    if kind == "box":
        p.update(whiskers="tukey")
    if kind == "interval":
        p.update(interval="range", definition="observed", lower="lo", upper="hi")
    if kind == "paired":
        p.update(x_unit="m", pair="id")
    assert b"panel-a" in figures.draw(spec, rows)
