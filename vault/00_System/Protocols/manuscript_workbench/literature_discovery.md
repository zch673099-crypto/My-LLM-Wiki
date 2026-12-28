# Literature Route Discovery

## 检索即标记，候补可集中编排

写作平台内，先查本库已摄入的原文（不要求本人已精读）。每次实际检索文献后，即使只做讨论、未引用、是否定证据或零命中，也按本次检索批次登记。覆盖库内及经授权的网络、数据库检索；不含打开既有清单、回读记录、查程序文件等非文献检索。此规则不启动联网、不提取对话、不改变只读任务。用户指定只读、不保存、稿件不唯一、隐私风险或写锁不可用时，明确未登记及原因，只在回答中列安全题录，不能声称已保存。

1. 仅在当前稿件 `literature/search_log.jsonl` 精确写锁下，经标准输入提交一个 UTF-8 JSON 对象给 `manuscript_workspace.py search-record --project-id <id> --json`；由执行器私下设置 WIKI_WRITER_TOKEN。已有改动按协作协议认领；验证路径并释放。无须逐篇询问。每次检索一个唯一 batch，重试沿用原编号，新增检索另编号。
3. `search-list --project-id <id> --json` 按 DOI、无冲突的规范化题名聚合；可加 `--query <关键词>`、`--unrouted`（尚无对应候补节点）。回执核对批次及命中数；部分结果不可见或写入失败明确缺口。不得把检索台账导入正式引用表。检索记录本身始终 evidence_role: none。

4. 每篇论文首次登记及后续每次命中均由程序写入 `candidate_required: true`。已在库内、已在路线、未精读、未引用、预印本和相反证据均不豁免；只有明确的非论文资料（如期刊指南）标 false，资料类型不明先保留。此标志是必入候补的长期要求，不是已完成状态。旧批次只补标，不改变题录和检索背景。
5. 「检索未候补」、章节收尾和「文献候补」均用 `search-list --project-id <id> --pending --json` 核对。实际入列以本稿路线页的阅读顺序或相关但非阻塞区链接为准；只有候补节点仍属 pending。身份或版本有歧义为 needs_review，也在清单中。已入列 routed 不重复排，非论文 not_applicable 不排。不要用 --unrouted 代替待办，不另建队列。

## Batch routing

「集中编排检索候补」按触发问题、目标章节和证据用途分组，列出来源批次、建议阅读线、顺序或非阻塞位置。纳入义务已经确认，不逐篇重复询问；只对具体安排集中确认，已明确授权的安排直接执行。不得漏排未引用论文或擅自改动阅读顺序。

Candidate orchestration is project-local:

```text
07_Writing/Manuscripts/<project_id>/literature/
```

Use `literature-routing` and
`00_System/Protocols/candidate_literature.md` for node, route, render, and
delegation rules. This is a reading plan, not an evidence registry. Every
candidate note has `evidence_role: none`, must not support manuscript claims,
and cannot change a Claim to `ready`.

The active manuscript task remains the workflow parent. Each reading route must
record and pass forward the concrete `parent_task`, relevant `CLM-*` IDs (or an
explicit evidence gap), `target_sections`, `evidence_need`, route position, and
`return_to`. A route gathers evidence for that task; it does not become a
standalone reading project. Derived lines remain subordinate to their parent
line.

## Eligibility and Local Check

Before candidate admission, check normalized title and DOI against:

1. `_meta/literature_records/`;
2. `_meta/source_registry.yml`;
3. `03_Raw_Sources/Converted/Papers/`;
4. `04_Source_Notes/Reading_Notes/`.

Apply these outcomes:

- Existing record or source identity: create or update one project candidate
  note, link its `source_id`, and retain the project-level discovery reason;
  never create a second literature record.
- Existing record without Deep Read: route its next action through the existing
  paper workflow returned by `reading-next`.
- No local identity: include the paper in the batch with no invented source_id.
- Missing or conflicting identity: keep the obligation pending, identify the
  missing metadata and resolve it before merging or assigning a route.

## Deduplication

Use the normalized lowercase DOI as the primary key. If no DOI exists, compare
titles after Unicode normalization, case folding, punctuation removal, and
whitespace collapse.

If a candidate already exists, preserve its note and append a new dated item
under `发现背景`; do not create a second candidate node. DOI or normalized title
must identify at most one candidate within the project.

## Required Entry

Each candidate records:

- source type, title, authors, year, DOI when available;
- official landing page and a lawful download/access link;
- access state: `open_pdf`, `official_landing`, or `institutional_access`;
- local state and recommended priority;
- the exact triggering question, manuscript project, and section/paragraph;
- why it was searched and how it contributed to the answer;
- a 100–200 Chinese-character synopsis covering object, method, central
  finding, and evidence boundary;
- manuscript relevance and the warning that ingestion is still required.

Never link to pirated copies. If no lawful direct PDF is verified, retain the
official landing page and label access honestly.

## Write and Handoff

After approval of the batch placement, acquire the project writer lock for
exact candidate and route paths. Update candidate notes and route Markdown,
run `reading-check` and `search-list --pending`, verify paths, and release
the lock. Report outstanding papers and identity conflicts explicitly; do
not declare the backlog closed until the pending list is empty.

At completion report:

```text
candidate_literature_added: N
existing_literature_skipped: N
candidate_literature_unverified: N
```

Formal ingestion, translation, Reading Note creation, and Deep Read remain
separate user-triggered workflows.

When a delegated paper returns, preserve its manuscript-facing support,
non-support, evidence boundaries, and `[project_transfer]` items separately
from Wiki candidates. A completed Wiki writeback is not a substitute for
returning the evidence result to the active manuscript task.
