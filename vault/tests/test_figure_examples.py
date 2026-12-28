"""Synthetic checks only. No research inputs or third-party runtime."""
import pytest
from wiki_core import figure_examples as gallery
from wiki_core.figure_design import shortlist, design
from wiki_core.figure_templates import example, previews, draw
from wiki_core.data_profile import Dataset
from wiki_core.routes import WorkspaceError


def test_gallery():
    import ast
    from PIL import Image

    for row in gallery.catalog():
        for ext, digest in row.get("assets", {}).items():
            from hashlib import sha256
            path = gallery.ROOT / (row["id"] + ext)
            assert sha256(path.read_bytes()).hexdigest() == digest
            if ext == ".png":
                with Image.open(path) as image:
                    image.load()
            else:
                ast.parse(path.read_text("utf-8"))
    assert len(gallery.catalog()) >= 18
    assert gallery.page() == (gallery.ROOT/"gallery.md").read_text("utf-8")
    files = list((gallery.ROOT/"previews").glob("*.svg"))
    assert sum(p.stat().st_size for p in files) <= 1536*1024
    for i, raw in enumerate(previews(), 1):
        assert (gallery.ROOT/f"previews/T{i:02}.svg").read_text("utf-8").strip() == raw.decode().strip()


@pytest.mark.parametrize("intent,question,key", [
    ("comparison","同一案例配对","T01"), ("relationship","跨越阈值","T02"),
    ("comparison","热图","T04"), ("composition","判断构成","T06"),
    ("spatial","沿线剖面",""), ("distribution","累积分布","")])
def test_lookup(intent,question,key):
    report = shortlist(question,intent,paired=key=="T01")
    gallery.attach(report)
    assert not report["external_read"] and not report["data_verified"]
    assert 0 < len(report["examples"]) <= 3
    assert report["examples"][0]["template"] == key


def test_unavailable(monkeypatch,tmp_path):
    monkeypatch.setattr(gallery,"ROOT",tmp_path)
    report = shortlist("test","comparison")
    gallery.attach(report)
    assert not report["examples"] and report["gallery_warning"]


@pytest.mark.parametrize("row", [("Test",40,15,10,10,5), ("B",40,15,10,10,None),
    ("B",41,15,10,10,5), ("B",40,-1,21,10,10), ("B",40,1.5,18.5,10,10),
    ("B",0,0,0,0,0)])
def test_bad_counts(row):
    spec,d = example("T06")
    with pytest.raises(WorkspaceError):
        draw(spec,Dataset(d.fields,(row,d.rows[1]),d.policy))


def test_counts():
    spec,d = example("T06")
    assert b"37.5%" in draw(spec,d)
    spec["panels"][0]["unit"]="count"
    assert b"n=50" in draw(spec,d)
    assert "stacked" in design(spec)["panels"][0]["directly_supported"]
    spec["panels"][0]["exclusive"]=False
    with pytest.raises(WorkspaceError):
        draw(spec,d)
