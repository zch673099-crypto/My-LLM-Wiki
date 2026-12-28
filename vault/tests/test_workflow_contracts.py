from dataclasses import replace
from pathlib import Path

import pytest
from wiki_core.workflows import Scope, contract, decision, registry

ROOT = Path(__file__).resolve().parents[1]
REQUEST = Scope("src_a", "version1", "annotate", "notes/a.md", "report")


@pytest.mark.parametrize("client", [".agents", ".claude"])
def test_shared_handoff_gates(client):
    def decide(skill, request=REQUEST, **options):
        return decision(contract(ROOT, client, skill), request, [REQUEST], **options)

    for name in ("daily-papers", "wiki-lint", "wiki-maintenance"):
        assert decide(name, explicit=True) == "report"
    for name in ("deep-read", "paper-ingest", "translate-paper", "literature-routing", "manuscript-authoring"):
        assert decide(name, read_only=True) == "report"
        assert decide(name) == "approved_scope"
        for field in ("source", "operation", "revision", "target", "phase"):
            assert decide(name, replace(REQUEST, **{field: "different"})) == "confirm"
        assert decide(name, replace(REQUEST, operation="external_write")) == "outside_workflow"
    audit = "paper-note-audit"
    assert decide(audit) == decide(audit, explicit=True) == "report"
    assert decide(audit, explicit=True, report_presented=True, read_only=True) == "report"
    assert decide(audit, explicit=True, report_presented=True) == "scoped_append"
    assert decide(audit, replace(REQUEST, operation="rename"), explicit=True, report_presented=True) == "report"


def test_both_clients_share_exact_protocol_and_entrypoint():
    for name in registry(ROOT):
        assert contract(ROOT, ".agents", name) == contract(ROOT, ".claude", name)

@pytest.mark.parametrize("client", [".agents", ".claude"])
def test_lean_routes_do_not_shadow_more_sensitive_work(client):
    from wiki_core.workflows import manuscript_intents

    def refs(text):
        return {doc for _, docs in manuscript_intents(ROOT, client, text) for doc in docs}

    assert refs("给我概念图的生图提示词") == {"core_boundaries", "figure_argument"}
    assert {"statistics_and_integrity", "research_inspection", "result_acceptance",
            "figures_and_tables"} <= refs("给出概念图，并从数据制图")
    assert "literature_discovery" not in refs("局部修订")
    assert "literature_discovery" in refs("局部修订并检索文献")
    assert "result_acceptance" in refs("起草章节并批量确认结果")
    assert not refs("给概念图和对话存档")


def test_manuscript_contracts_are_shared_not_grants():
    from wiki_core.workflows import manuscript_route, manuscript_routes
    routes = manuscript_routes(ROOT)
    assert {"inspect-research", "figure-table", "scientific-argument", "submission-check",
            "research-presentation", "accept-results", "verify-citations"} <= routes.keys()
    for client in (".agents", ".claude"):
        for name, spec in routes.items():
            for example in spec["examples"]:
                assert manuscript_route(ROOT, client, example) == (name, tuple(spec["references"]))
        assert manuscript_route(ROOT, client, "继续") is None
        from wiki_core.workflows import manuscript_intents
        mixed = "画一张资格矩阵，再总结能否证明模型更正确；目前只看方案"
        assert [r[0] for r in manuscript_intents(ROOT, client, mixed)] == ["figure-table", "scientific-argument"]
        policy = contract(ROOT, client, "manuscript-authoring")
        for op in ("profile-data", "figure-render", "result-accept", "verify-inputs"):
            task = replace(REQUEST, operation=op)
            assert decision(policy, task, [task]) == "confirm"
            assert decision(policy, task, [task], explicit=True) == "verify_local_grant"
        assert decision(policy, replace(REQUEST, operation="external_run")) == "outside_workflow"


@pytest.mark.parametrize("client", [".agents", ".claude"])
def test_standalone_dialogue_is_not_snapshot_or_ambient_authorization(client):
    from wiki_core.workflows import manuscript_intents

    def routes(text):
        return [r for r, _ in manuscript_intents(ROOT, client, text)]

    assert routes("论文对话存档：从批量确认结果到起草章节开始") == ["dialogue-archive"]
    assert routes("对话存档") == ["dialogue-archive"]
    assert routes("查看论文对话存档") == ["dialogue-status"]
    assert routes("回顾论文思想演化：科学论证") == ["dialogue-search"]
    assert routes("研究设计反馈：是否需要查看项目代码") == ["research-feedback"]
    assert routes("研究设计反馈，参考以下材料\n原来写过“保存写作版本”") == ["research-feedback"]
    assert routes("研究设计反馈：\n论文对话存档\n批量确认结果") == ["research-feedback"]
    assert routes("保存写作版本") == ["snapshot-version"]
    for text in ("论文存档", "存档", "我不要论文对话存档", "如何使用对话存档？", "「论文对话存档」",
                 "论文对话存档：怎么用？", "论文对话存档，再批量确认结果", "对话存档\n保存写作版本",
                 "不要保存写作版本，只讨论论文对话存档"):
        assert not routes(text)
    op = replace(REQUEST, operation="dialogue-archive")
    policy = contract(ROOT, client, "manuscript-authoring")
    assert decision(policy, op, [op]) == "confirm"
    assert decision(policy, op, [op], explicit=True) == "verify_local_grant"
    assert decision(policy, op, [op], explicit=True, read_only=True) == "report"
