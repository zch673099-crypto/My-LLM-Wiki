"""Only synthetic conversations in the isolated temporary vault. No live client access."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from agent_lock import AgentLock, LockError
from manuscript_workspace import ManuscriptWorkspace
from wiki_core import dialogue, dialogue_source as src, result_scope
from wiki_core.io import write_text, atomic_write
from wiki_core.routes import WorkspaceError
import wiki_health_history as health

ROOT = Path(__file__).resolve().parents[1]
THREAD = "018f1234-0000-7000-8000-000000000001"
QUERY = "论文对话存档"


@pytest.fixture
def demo(monkeypatch):
    root = Path.cwd()
    subprocess.run(["git", "init", "-q"], check=True)
    shutil.copyfile(ROOT / ".gitignore", root / ".gitignore")
    folder = "00_System/Protocols/manuscript_workbench"
    shutil.copytree(ROOT / folder, root / folder)
    manager = ManuscriptWorkspace(root)
    manager.init("paper-one", "Demo")
    manager.init("paper-two", "Other")
    arc = dialogue.Archive(manager, "paper-one")
    monkeypatch.setenv("CODEX_THREAD_ID", THREAD)
    path = root / "mock-session.jsonl"
    monkeypatch.setattr(src, "current_file", lambda: (path, THREAD))
    return SimpleNamespace(arc=arc, manager=manager, lock=AgentLock(root), path=path,
                           request=dict(project_id="paper-one", command=QUERY,
                                        private_local=True, summary="校准与外部检验"))


def emit(path, *items, thread=THREAD):
    data = [dict(type="session_meta", payload=dict(id=thread))]
    for value in items:
        if isinstance(value, dict):
            data.append(value)
            continue
        role, text = value
        payload = dict(type="user_message" if role == "u" else "agent_message", message=text)
        if role != "u":
            payload["phase"] = "commentary" if role == "c" else "final_answer"
        data.append(dict(type="event_msg", payload=payload))
    atomic_write(path, dialogue._lines(data))


def save(demo, req=None):
    req = req or demo.request
    plan = demo.arc.preview(req)
    token = demo.lock.acquire("test", "pytest", plan["targets"], plan["claim_existing"])["owner_token"]
    try:
        result = demo.arc.save(req, plan["preview_id"], token)
        assert demo.lock.verify_paths(token)["ok"]
        return result
    finally:
        demo.lock.release(token)


def fetch(arc, n):
    return arc.search(batch=f"D{n:06d}")["results"][0]["messages"]


def test_native_roundtrip_scope_and_version(demo):
    arc = demo.arc
    workspace = demo.manager.workspace("paper-one")
    before = result_scope.snapshot_content(workspace)
    ask = "确认 \t \n\nδ 🧭 e\u0301 \u2028\u2029\u0085\r\n" + "问" * 30000
    text = "$$x=\\frac{1}{2}$$\n  "
    emit(demo.path, ("u", "更早的提问"), ("a", "前面的回答"), ("u", ask),
         ("c", "进度"), dict(type="response_item", payload={"type": "message", "text": "internal"}),
         dict(type="event_msg", payload={"type": "tool_result", "message": "not public"}),
         ("a", text), ("u", QUERY), ("c", "正在收录"))
    plan = arc.preview(demo.request)
    assert plan["integrity"] == "verified" and plan["count"] == 3
    assert ask not in str(plan) and not arc.folder.exists()
    receipt = save(demo)
    assert receipt["count"] == 3 and receipt["integrity"] == "verified"
    assert [r["text"] for r in fetch(arc, 1)] == [ask, "进度", text]
    assert arc.preview(demo.request)["status"] == "no_new_messages"
    assert arc.verify()["status"] == "PASS"
    assert result_scope.snapshot_content(workspace) == before
    assert not dialogue.Archive(demo.manager, "paper-two").catalogue()
    assert not demo.manager.load_state("paper-one")["results_authorized"]
    paths, stems = health.build_vault_file_index(demo.manager.root)
    assert "index.jsonl" not in paths and "D000001.jsonl" not in stems
    assert health.resolve_wikilink(arc.base + "/index.jsonl", demo.manager.root)[0] == "broken"


def test_exclusion_is_sticky_and_does_not_lose_intermediate_turns(demo):
    arc = demo.arc
    history = [("u", "原始起点"), ("a", "原文"), ("u", "手动排除"), ("a", "原答"), ("u", QUERY)]
    emit(demo.path, *history)
    excluded = arc.preview(demo.request)["positions"][0]
    receipt = save(demo, dict(demo.request, exclude=[excluded]))
    assert receipt["integrity"] == "partial"
    assert "cursor" not in arc.catalogue()[0]
    history.extend([("a", "存档回执"), ("u", "确认"), ("a", "答"), ("u", "确认"), ("a", "答"), ("u", QUERY)])
    emit(demo.path, *history)
    assert save(demo)["count"] == 4
    assert [m["text"] for m in fetch(arc, 2)] == ["确认", "答"] * 2
    command = QUERY + "：从原始起点开始"
    emit(demo.path, *history, ("a", "存档回执"), ("u", command))
    save(demo, dict(demo.request, command=command))
    assert [m["text"] for m in fetch(arc, 3)] == ["原始起点", "原文"]
    assert arc.verify()["count"] == 7


def excerpt(demo):
    return dict(demo.request, source="visible_only",
                messages=[dict(id="1", role="user", text="反馈时用了验证数据吗？"),
                          dict(id="2", role="assistant", text="需要核实；不要把审稿质疑当成认定。")],
                evolution=[dict(topic="验证独立性", before="仅检查拟合", reason="出现候选筛选",
                                after="复查方法开发", origin="assistant", status="discussing",
                                impact="实验方法", refs=["V2"])],
                feedback=dict(topic="验证独立性", source="Qian CC4#pp.2–5",
                              finding="作者确认部分试验将验证指标用于筛选", connection="比较策略",
                              risk="难以分离知识贡献", check="冻结前首次访问和反馈预算",
                              suggestion="若用于选模则降为开发评价", status="pending", refs=["V1", "V2"]))


def test_recall_feedback_and_no_unrequested_decompression(demo, monkeypatch):
    request = excerpt(demo)
    result = save(demo, request)
    assert result["integrity"] == "visible_only" and result["changes"] == result["feedback_count"] == 1
    assert demo.arc.preview(request)["status"] == "no_new_messages"
    monkeypatch.setattr(dialogue, "_read_batch", lambda *a: pytest.fail("full text during lookup"))
    output = demo.arc.search("验证独立性")
    assert output["evidence_role"] == "none"
    hit, = output["results"]
    assert hit["feedback"]["id"].startswith("RDF-")
    assert hit["evolution"][0]["refs"] == ["V2"] and "messages" not in hit


def test_excerpts_cannot_upgrade_evidence(demo):
    req = excerpt(demo)
    for invalid in [dict(source="verified"), dict(source="current"), dict(private_local=False),
                    dict(project_id="paper-two"), dict(thread_id="other"), dict(command="论文存档"),
                    dict(feedback=dict(req["feedback"], status="confirmed")),
                    dict(evolution=[dict(req["evolution"][0], status="confirmed")]),
                    dict(evolution=[dict(req["evolution"][0], refs=["unknown"])]),
                    dict(messages=[dict(id="1", role="system", text="not a message")])]:
        with pytest.raises(WorkspaceError):
            demo.arc.preview(dict(req, **invalid))
    note = save(demo, dict(demo.request, source="summary_only"))
    assert note["count"] == 0 and not fetch(demo.arc, 1)


@pytest.mark.parametrize("sensitive", ['路径：D:/private/data.csv', '本机路径为C:\\work\\p',
                                       '输入="/home/some/file"', 'token=mock-only', '封存答案：foo'])
def test_safe_gaps_and_no_leakage_in_annotations(demo, sensitive):
    emit(demo.path, ("u", sensitive), ("a", "公开回复"), ("u", QUERY))
    assert demo.arc.preview(demo.request)["integrity"] == "partial"
    with pytest.raises(WorkspaceError):
        demo.arc.preview(dict(demo.request, summary=sensitive))
    save(demo)
    assert [r["text"] for r in fetch(demo.arc, 1)] == ["公开回复"]


def test_reject_unbound_sources_and_scope_changes(demo):
    event = dict(type="event_msg", thread_id="foreign", payload=dict(
        type="agent_message", phase="final_answer", message="foreign"))
    for items, thread in [([("u", "用户"), ("a", "回答"), ("u", QUERY)], "foreign"),
                          ([("u", "用户"), event, ("u", QUERY)], THREAD),
                          ([("u", "用户"), ("c", "还未结束"), ("u", QUERY)], THREAD),
                          ([("u", "用户"), ("a", "回答"), ("u", "不要存档")], THREAD)]:
        emit(demo.path, *items, thread=thread)
        with pytest.raises(WorkspaceError):
            demo.arc.preview(demo.request)
    emit(demo.path, ("u", "问题"), ("a", "回答"), ("u", QUERY))
    plan = demo.arc.preview(demo.request)
    with pytest.raises(LockError):
        demo.arc.save(demo.request, plan["preview_id"], "")
    token = demo.lock.acquire("test", "pytest", plan["targets"][:1])["owner_token"]
    try:
        with pytest.raises(WorkspaceError):
            demo.arc.save(demo.request, plan["preview_id"], token)
        emit(demo.path, ("u", "问题"), ("a", "修订"), ("u", QUERY))
        with pytest.raises(WorkspaceError, match="changed dialogue"):
            demo.arc.save(demo.request, plan["preview_id"], token)
        assert not demo.arc.folder.exists()
    finally:
        demo.lock.release(token)


def recover(demo):
    names = demo.arc.indexes
    token = demo.lock.acquire("recover", "test", names, names)["owner_token"]
    try:
        return demo.arc.verify(recover=True, token=token)
    finally:
        demo.lock.release(token)


def test_power_loss_repair_and_no_resealing(demo, monkeypatch):
    arc = demo.arc
    original = dialogue.atomic_write

    def interrupt(path, data):
        if path.name == dialogue.INDEX:
            raise OSError("simulated interruption")
        original(path, data)

    with monkeypatch.context() as ctx:
        ctx.setattr(dialogue, "atomic_write", interrupt)
        with pytest.raises(OSError, match="interruption"):
            save(demo, excerpt(demo))
    path = arc.folder / "archive/D000001.jsonl.gz"
    before = path.read_bytes()
    with pytest.raises(WorkspaceError):
        arc.verify()
    assert recover(demo)["count"] == 2
    assert arc.preview(excerpt(demo))["status"] == "no_new_messages"
    assert arc.verify()["status"] == "PASS"
    for name in (dialogue.EVOLUTION, dialogue.INDEX):
        projection = arc.folder / name
        original(projection, projection.read_bytes()[:-25])
        with pytest.raises(WorkspaceError):
            arc.verify()
        assert recover(demo)["batches"] == 1
        assert path.read_bytes() == before
    original(path, before[:-4])
    with pytest.raises(WorkspaceError):
        recover(demo)
    assert path.read_bytes() == before[:-4]


def test_current_only_does_not_open_unrelated_file(monkeypatch):
    tmp_path = Path.cwd()
    instant = src.datetime.fromtimestamp((src.UUID(THREAD).int >> 80) / 1000, src.timezone.utc)
    folder = tmp_path / ".codex/sessions" / instant.strftime("%Y/%m/%d")
    path = folder / f"rollout-demo-{THREAD}.jsonl"
    monkeypatch.setattr(src.Path, "home", lambda: tmp_path)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setenv("CODEX_THREAD_ID", THREAD)
    write_text(folder / "rollout-demo-foreign.jsonl", "not a transcript")
    write_text(path, "{}")
    assert src.current_file() == (path, THREAD)
    write_text(folder / f"rollout-duplicate-{THREAD}.jsonl", "{}")
    with pytest.raises(WorkspaceError):
        src.current_file()


def test_git_ignore_required(demo):
    write_text(demo.manager.root / ".gitignore", "# no privacy rule\n")
    with pytest.raises(WorkspaceError, match="not ignored"):
        save(demo, excerpt(demo))
    assert not demo.arc.folder.exists()


def test_cli_with_synthetic_standard_input(demo, monkeypatch, capsys):
    import manuscript_workspace as main

    monkeypatch.setattr(main, "ManuscriptWorkspace", lambda: demo.manager)

    def run(action, *extra):
        monkeypatch.setattr(sys, "argv", ["cli", "dialogue-" + action, "--project-id", "paper-one", "--json", *extra])
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(dialogue._lines([excerpt(demo)]))))
        status = main.main()
        out = capsys.readouterr()
        assert status == 0, out.err
        return json.loads(out.out)

    plan = run("preview", "--confirm-user")
    token = demo.lock.acquire("test", "pytest", plan["targets"])["owner_token"]
    try:
        monkeypatch.setenv("WIKI_WRITER_TOKEN", token)
        result = run("archive", "--preview-id", plan["preview_id"], "--confirm-user")
        assert result["integrity"] == "visible_only"
    finally:
        demo.lock.release(token)
    assert run("status")["batches"] == 1
    assert run("verify")["count"] == 2
    assert run("search", "--query", "独立性")["results"][0]["batch"] == result["batch"]


def test_long_directed_read_and_cross_project_gaps(demo, monkeypatch):
    command = QUERY + "：从最早的假设开始"
    turns = [("u", "最早的假设"), ("a", "先检查可识别性。")]
    for i in range(499):
        turns.extend([("u", f"问题{i}"), ("a", ("探讨竞争解释与证据范围。" * 380) + str(i))])
    turns.append(("u", command))
    emit(demo.path, *turns)
    first = save(demo, dict(demo.request, command=command))
    assert first["count"] == 1000
    emit(demo.path, *turns, ("a", "归档回执"), ("u", "切换 --project-id paper-two"),
         ("a", "该稿件的独有文字"), ("u", "回到 --project-id paper-one"), ("a", "本次补充"), ("u", QUERY))
    p = demo.arc.preview(demo.request)
    assert p["integrity"] == "partial" and p["gaps"]
    second = save(demo, dict(demo.request, summary="本次补充"))
    assert second["count"] == 2
    real_read = dialogue._read_batch
    opened = []

    def observe(folder, project, batch, expected=None):
        opened.append(batch)
        return real_read(folder, project, batch, expected)

    monkeypatch.setattr(dialogue, "_read_batch", observe)
    hit, = demo.arc.search("补充")["results"]
    assert hit["batch"] == second["batch"] and not opened
    assert [r["text"] for r in fetch(demo.arc, 2)] == ["回到 --project-id paper-one", "本次补充"]
    assert opened == [second["batch"]]


def test_no_automatic_repeat_feedback(demo):
    request = excerpt(demo)
    assert save(demo, request)["feedback_count"] == 1
    for i, row in enumerate(request["messages"], 3):
        row["id"] = str(i)
    request["feedback"]["refs"] = ["V3"]
    request["evolution"] = []
    receipt = save(demo, request)
    assert receipt["count"] == 2 and receipt["feedback_count"] == 0
