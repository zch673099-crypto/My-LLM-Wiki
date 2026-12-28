# Literature Routing Orchestration

## Purpose

Coordinate candidate papers that arise inside a manuscript project. The
workflow records why a paper entered the queue, which reading line it belongs
to, when that line becomes eligible, and which existing paper workflow should
run next.

It does not replace `paper-ingest`, `translate-paper`, `deep-read`,
`paper-note-audit`, or Wiki writeback.

## Workflow Hierarchy

The hierarchy is fixed unless the user explicitly changes the manuscript plan:

```text
manuscript-authoring parent task
└── literature-routing evidence mainline
    ├── one-paper workflow executor
    └── derived candidate line, locked by the parent line
```

The active manuscript objective remains the root task. A reading mainline is a
subtask created to close a manuscript evidence gap, not an autonomous reading
project. A derived line is subordinate again. Wiki pages and lineage views are
durable secondary outputs, not proof that the parent task or route is complete.

Before a route delegates any paper, it must carry this Parent Context Packet:

```yaml
workflow_parent: manuscript-authoring
project_id:
parent_task:
manuscript_claim_ids: []
target_sections: []
evidence_need:
round_id:
line_id:
route_role: mainline | derived_line
return_to: literature-routing
```

If Claim IDs do not yet exist, `evidence_need` must state the concrete gap. Pass
the packet unchanged through `paper-ingest`, `deep-read`, and
`paper-note-audit`; do not launch a standalone paper workflow for a routed
paper.

For a legacy route or nonterminal guard created before this contract, recover
the packet from the active manuscript Claim Map, outline, and route origin. If
the mapping is ambiguous, request a manuscript decision. Do not restart,
advance, or duplicate the Deep Read guard while adding this context.

## Project Layout

Each participating manuscript workspace uses:

```text
literature/
├── candidates/
└── routes/
```

- Candidate notes are discovery and provenance nodes, not evidence records.
- Route Markdown pages are authoritative for order, parent-child gates, and
  manuscript purpose. The numbered `## 阅读顺序` list is the sole order truth.
- Candidate notes carry route, discovery, previous/next, formal-record, and
  academic-lineage `[[wikilinks]]` for Obsidian Local Graph.
- Literature records, event streams, audit reports, and Deep Read guards remain
  authoritative for per-paper workflow status.

## Candidate Admission

1. Resolve the active manuscript project and triggering paper or manuscript
   section.
2. Deduplicate by normalized DOI, then normalized title.
3. If a literature record exists, bind its `source_id`; do not create another
   record.
4. If no record exists, create a project-local candidate note with
   `evidence_role: none` and no fabricated `source_id`.
5. Present the proposed line, provenance, reading order, and lineage role.
6. All papers in this project's search log must enter the candidate sequence.
   Follow [the search protocol](manuscript_workbench/literature_discovery.md):
   candidate_required means mandatory, not already routed. Confirm placement
   and order in batches, not eligibility per paper. Reuse existing nodes;
   a node alone does not count as route membership.

Candidate notes preserve title, authors, year, DOI, lawful official/access
links, discovery question, manuscript relevance, evidence boundary, route
membership, and lineage links. Promotion to a formal literature record does not
delete the candidate note; it becomes a provenance node linked to the record.

### 候补问题与关键词（新增、复用和回查均适用）

每个候补在现有 YAML 中维护两个 Obsidian 原生属性，不在正文或另表重复维护：

```yaml
```

- `core_question` 用一句中文问句概括**原研究**的对象、待解释关系或对比和必要条件。综述写综合问题，手册写所解决的技术问题。不要改写为本稿用途、检索触发问题或结论。只见题名可保守提炼主题；无法判定用「待核：…？」注明缺口，勿编造发现。
- `keywords` 为 3–8 个不重复的短语，优先沿用库内同义词，覆盖对象、机制/方法、观测或场景；保留有区分度的缩写或地名。非作者原列关键词，不放路线号、状态、评级或双链。旧条目仅补缺，不覆盖人工修订。
- 入列验收：逐项检查文本和列表类型、非空、去重及与原题/摘要的对应。批量补录只依题名和已有说明归纳；不得当成核实过全文。新检索先在候补目录查关键词，再用问题和正文对照，按 DOI 或规范题名去重；同时查正式原文，不限精读状态。命中后返回题名、问题、路线、来源入口及尚待核对处，不将检索属性视为证据。

## Route Model

A route Markdown page contains frontmatter fields:

- `schema_version` and `project_id`;
- stable `route_id`;
- `route_kind`: `mainline` or `derived_line`;
- optional `parent_route_id`, `locked_until_route_id`, and `origin_source_id`.

Its body contains `路线定位`, numbered `阅读顺序`, `学术谱系`, `解锁条件`,
and `稿件用途`; `相关但非阻塞` is optional. Candidate membership and order are
parsed from these human-readable wikilinks, not copied into a machine JSON.

Reading order controls execution. Academic-lineage links describe scholarly
relationships and never change execution order by themselves.

Child lines remain locked until every paper in the required parent line is
closed. Reprioritization requires an explicit manuscript decision; never infer
it from a request to continue.

## Commands

Resolve one project first; if ambiguous, present choices and stop. 文献候补 / 集中编排检索候补 runs `search-list --pending` first, proposes placement and waits only for unconfirmed arrangements. 候补文献状态 runs `reading-status`; 候补文献 deep read or 回到论文主线 runs `reading-next` for exactly one item. Run `python 00_System/Scripts/manuscript_workspace.py <command> --project-id <id> --json`; after route changes run `reading-check` and `search-list --pending`, reporting any remaining obligations. One 继续 does not start another paper.

An academic edge points from basis to later work, not from the page containing the link. 前驱/延伸自 means target → this paper; 后继/后续延伸 means this paper → target. Parallel bases are symmetric. Unknown wording remains pending; never infer citation from chronology, discovery or reading order. Retain the literal claim until checked against the paper.

## Runtime Status

Derive status instead of copying it into the route file:

1. A nonterminal Deep Read guard means `in_progress`, even if the literature
   record still says `not_started`.
2. A paper is `closed` when `deep_read_status=completed`,
   `audit_status=completed`, and `wiki_status=ingested`.
3. A user-confirmed `waived` override with a reason also closes the route node.
4. Missing `source_id` delegates to `paper-ingest`.
5. Registered papers that have not passed translation/note gates delegate to
   `paper-ingest`, which may hand off to `translate-paper`.
6. An explicitly note-ready paper with acceptable original-language Converted text
   delegates to `deep-read`.
7. A completed Deep Read that still needs evidence audit delegates to
   `paper-note-audit`; an audited paper awaiting Wiki writeback returns to
   `paper-ingest`.

After a subordinate Deep Read, consume its `manuscript_service` result before
resolving the next paper. The result must distinguish located paper evidence,
unsupported or open claims, manuscript consequences, `[project_transfer]`, and
Wiki candidates. Wiki ingestion is part of paper closure but does not replace
this manuscript-facing return.

`skipped`, `blocked`, `not_ingested`, or an unconfirmed override is not closed.

## Obsidian Views

Use candidate notes and route pages for native Graph links. Open Local Graph
from a route page to inspect the manuscript, parent route, derived routes,
candidates, discovery sources, formal records, and academic lineage. Graph
layout is force-directed and is not the order authority; the numbered route
list and candidate previous/next links provide exact sequence.

Do not change `.obsidian/graph.json`, create a route plugin, or generate Canvas,
JSON, or queue projections. Candidate and route files remain project artifacts
and do not enter `index.md`.

### 以单篇为中心的集群与支链

1. **入口是候补本身。** 全库图谱用 `path:"/literature/candidates/" OR path:"/literature/routes/"` 查看各稿候补网络；缩到一稿用 `path:"07_Writing/Manuscripts/<project_id>/literature/"`（替换占位符）。可在图谱 Groups 分别用 `tag:#literature/candidate`、`tag:#literature/route`、`path:"_meta/literature_records/"` 着色；只给出设置建议，不代改用户配置。要看正式来源和稿件，清除路径过滤。
2. **按问题找中心。** 搜索 `path:"/literature/candidates/" [keywords:CFP]`，加 `[core_question:峰值]` 缩窄。属性只用于筛选，不生成边。打开单篇的本地图谱，深度 1 看邻文、来源、路线；深度 2 看跨线问题。若项目页形成大中心，临时仅保留候补路径。打开路线的本地图谱看整组。图谱布局不保证固定分区，箭头只表示链接方向。
3. **关系写在正文。** 每条路线连接父线和成员；单篇链接发现来源、所属线、阅读邻居和已有正式记录。另在「问题对读」只连能解释具体差异的少数论文，每条写明比较维度、可回答的问题与不能推出什么；利用反向链接，不机械补双向边。仅已查明的学术来源关系写入「学术谱系」并注明定位；其余标待核。不按同词或同年份全连接。
4. **分支由问题触发。** 一篇即可依附现有路线；独立证据缺口且有成组文献时，经授权建派生路线。跨线复用优先在「问题对读」引用原节点；确需列入多线时同步其 route_ids 与路线链接，次线用「相关但非阻塞」，不重复排队。不跨稿继承接受状态。正式摄入后保留节点，绑定正式记录；研究结果与论断仍走写作平台审核。

## Validation Safety

Preserve user-authored discovery reasons, evidence boundaries, commentary, and
manuscript-use notes. Validate after every accepted route change:

- unique route and candidate IDs;
- existing parent lines and no parent cycles;
- unique ordered candidates within a line;
- existing candidate notes and bound records;
- no duplicated DOI or normalized title;
- route, discovery, previous/next, and formal-record links are consistent;
- locked children never resolve as next.

## Handoff Packet

```yaml
project_id:
workflow_parent: manuscript-authoring
parent_task:
manuscript_claim_ids: []
target_sections: []
evidence_need:
round_id:
line_id:
route_role: mainline | derived_line
paper_ref:
eligibility:
delegated_skill: paper-ingest | translate-paper | deep-read | paper-note-audit | none
blocking_gate:
manuscript_service:
return_to: literature-routing
```

## 来源和关联的复核

按身份去重：已在主线的论文只链接，不为新观点复制登记。保留发现来源的章节与触发问题，将方法延伸、对照、独立复现、限制和反证分别表述，标明方向、原文依据与待核状态。阅读顺序、发现来源、学术传承与证据关系不可互推。非阻塞参考不计入解锁分母。稿件路线返回科学问题、论断、证据强度、局限和仍缺什么；不给候补证据资格，不在支线启动研究读取。
