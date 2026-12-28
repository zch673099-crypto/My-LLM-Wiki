"""No tests in this module open real projects or use the user's live binding."""
import json
from io import BytesIO
from pathlib import Path

import pytest

from test_research_projects import digest_tree, pair, register
from research_projects import REGISTRY, WorkspaceError
from wiki_core.io import write_json
from wiki_core import research_reader as reader
from wiki_core.data_profile import dataset
from wiki_core.research_reader import Input, inspect, inspect_file


def register_data(pair, rule=None):
    desk, repo, cfg = pair
    first = {"file": "test.csv", "kind": "data", "summaries": ["e"], "min_group": 3,
             "columns": ["id", "e"], "plot": True, "display": "private"}
    cfg["sources"]["Docs"]["research"] = {
        "version": 1, "approved": True, "mode": "git", "allow": [rule or first],
        "manuscripts": ["article"]}
    write_json(desk.root / REGISTRY / "second.local.json", cfg)
    return first


def test_opt_in_and_bad_paths_before_probe(pair, monkeypatch):
    desk, repo, cfg = pair
    monkeypatch.setattr(reader, "_revision", lambda *a: pytest.fail("external probe"))
    with pytest.raises(WorkspaceError):
        inspect(desk, "second", "Docs", "README.md")
    register_data(pair)
    for path in ["test.csv:alt", "//server/a", "../test.csv", "a./b", "f/.git/x", "aux.csv",
                 "holdout/a.csv", "d:/x", "unlisted.csv", "private.csv", "test.csv."]:
        with pytest.raises(WorkspaceError):
            inspect(desk, "second", "Docs", path)
    with pytest.raises(WorkspaceError):
        inspect_file(desk, "second", "Docs", "test.csv", "other")
    register(desk.root, "second", "paused", "[article]")
    with pytest.raises(WorkspaceError):
        inspect(desk, "second", "Docs", "test.csv")


def test_directory_opt_in_and_safe_outline(pair):
    desk, repo, _ = pair
    folder = repo / "reports"
    folder.mkdir()
    (folder / "source.py").write_text("def fit(x=123):\n    pass\n", encoding="utf-8")
    (folder / "sealed.py").write_bytes(b"forbidden")
    (folder / "env.csv").write_bytes(b"not visible")
    rule = {"directory": "reports", "kind": "code", "outline": True}
    register_data(pair, rule)
    with pytest.raises(WorkspaceError):
        reader.inventory(desk, "second", "Docs", "reports")
    register_data(pair, dict(rule, list_names=True))
    assert reader.inventory(desk, "second", "Docs", "reports")["files"] == ["reports/source.py"]
    result = inspect(desk, "second", "Docs", "reports/source.py")
    assert result["outline"] == [{"line": 1, "name": "fit"}]
    sample = Input({"kind": "config"}, {"outline": True}, b"mode=NEVER_EXPORT\npassword=secret")
    assert sample.inspect()["outline"] == [{"line": 1, "name": "mode"}]
    assert "NEVER_EXPORT" not in str(sample.inspect())


def test_no_unapproved_columns_or_substring_grants(pair):
    desk, repo, cfg = pair
    table = dataset(Input({"file": "x.csv"}, {}, b"not_a_header\n2"))
    assert table.summary()["fields"] == {}
    register_data(pair)
    cfg["sources"]["Docs"]["research"]["manuscripts"] = "article-two"
    write_json(desk.root / REGISTRY / "second.local.json", cfg)
    with pytest.raises(WorkspaceError, match="invalid manuscript list"):
        inspect_file(desk, "second", "Docs", "test.csv", "article")


def test_worktree_is_transient_and_without_leaks(pair, monkeypatch):
    desk, repo, cfg = pair
    rule = register_data(pair)
    path = repo / "test.csv"
    path.write_bytes(b"id,e\nA,0.4\nA,-0.4\nB,\nC,0\nD,0.04\n")
    before = digest_tree(repo)
    meta = inspect(desk, "second", "Docs", path.name, profile=True)
    assert meta["version"] == "untracked" and meta["rows"] == 5
    assert meta["fields"]["e"]["mean_absolute"] == pytest.approx(.21)
    assert meta["fields"]["e"]["missing"] == meta["fields"]["e"]["zeros"] == 1
    assert "0.4" not in json.dumps(meta)
    assert before == digest_tree(repo)
    rule["sha256"] = meta["sha256"]
    register_data(pair, rule)
    path.write_bytes(path.read_bytes().replace(b"+", b"-").replace(b"0.04", b"0.05"))
    with pytest.raises(WorkspaceError, match="frozen"):
        inspect(desk, "second", "Docs", path.name)
    register_data(pair)
    old = reader.read_stable
    def revoke(*args):
        content = old(*args)
        register(desk.root, "second", "paused", "[article]")
        return content
    monkeypatch.setattr(reader, "read_stable", revoke)
    with pytest.raises(WorkspaceError):
        inspect(desk, "second", "Docs", path.name)


def test_no_redirects_or_secrets(pair):
    desk, repo, cfg = pair
    register_data(pair)
    original = repo / "linked.csv"
    original.write_bytes(b"e\n1")
    (repo / "test.csv").hardlink_to(original)
    with pytest.raises(WorkspaceError):
        inspect(desk, "second", "Docs", "test.csv")
    rule = {"file": "README.md", "kind": "document"}
    register_data(pair, rule)
    res = inspect(desk, "second", "Docs", "README.md")
    assert res["version"] == "worktree_differs" and not res["untrusted_excerpts"]
    register_data(pair, dict(rule, excerpt_lines=[1], sha256=res["sha256"]))
    assert inspect(desk, "second", "Docs", "README.md")["untrusted_excerpts"]
    body = b"password=DO_NOT_LEAK"
    (repo / "README.md").write_bytes(body)
    register_data(pair, dict(rule, excerpt_lines=[1], sha256=reader.digest(body)))
    with pytest.raises(WorkspaceError, match="withheld"):
        inspect(desk, "second", "Docs", "README.md")


def tab(suffix, raw, **opts):
    return dataset(Input({"file": "test." + suffix}, {"min_group": 3, "columns": ["c0", "e", "x"]}, raw), **opts)


@pytest.mark.parametrize("suffix,raw", [
    ("csv", b"e\n1\n2\n3"), ("tsv", b"e\tx\n1\t0\n2\t0\n3\t0"),
    ("json", b'[{"e":1},{"e":2},{"e":3}]'), ("jsonl", b'{"e":1}\n{"e":2}\n{"e":3}')])
def test_formats(suffix, raw):
    assert list(map(float, tab(suffix, raw).column("e"))) == [1, 2, 3]


def test_excel():
    xl = pytest.importorskip("openpyxl")
    book = xl.Workbook()
    book.active.append(["e"])
    book.active.append([2])
    stream = BytesIO()
    book.save(stream)
    assert tab("xlsx", stream.getvalue()).column("e") == [2]
    book.active.append(["=1+1"])
    stream = BytesIO()
    book.save(stream)
    with pytest.raises(WorkspaceError):
        tab("xlsx", stream.getvalue())


def test_arrays_and_malformed_data():
    np = pytest.importorskip("numpy")
    for suffix, func in (("npy", np.save), ("npz", np.savez)):
        stream = BytesIO()
        func(stream, np.array([1, np.nan, 3]))
        assert tab(suffix, stream.getvalue()).column("c0") == [1, None, 3]
    stream = BytesIO()
    np.save(stream, np.array([object()], dtype=object))
    with pytest.raises(WorkspaceError):
        tab("npy", stream.getvalue())
    for raw in [b"x,x\n1,2", b"secret\nabc", b"a\n1,2", b"123456789101112\n1"]:
        with pytest.raises(WorkspaceError):
            tab("csv", raw)
    sample = dataset(Input({"file": "a.csv"}, {"columns": ["x"], "summaries": ["x"]}, b"x\n42\n99"))
    assert sample.summary()["fields"]["x"]["suppressed"]
