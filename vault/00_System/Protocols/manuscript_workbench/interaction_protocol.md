# Writing Interaction Protocol

## Outline Gate

For each outline item show its purpose, question, central claim, available
Claim IDs, neighboring relationship, exclusions, and evidence risk. The user
may confirm, reorder, split, merge, delete, or defer it. Do not snapshot or
start drafting until the full outline is confirmed.

## Chapter Contract

Before a chapter, agree on:

- objective and central claim;
- paragraph progression;
- Claim IDs;
- allowed inference;
- prohibited conclusion;
- likely critical-sentence checkpoints.

After drafting, show a reverse outline, gaps, unresolved decisions, and the
transition to the next chapter.

## Critical Sentence Gate

讨论给出的候选定句也遵循 evidence_and_citations.md；标明文献依据、作者综合或待核，不把讨论结论当作已获证据的事实。稿件确认前核清相关 citation_gaps。

Pause for core contributions, novelty, causal/mechanistic explanations,
generalization, scope-defining terminology, result statements, evidence-strength
mismatch, and strong terms such as `prove`, `significant`, `robust`, `reliable`,
`superior`, or `optimal`.

Offer:

```text
A. conservative expression
B. balanced expression
C. emphatic expression
```

Explain the evidence each option requires. Also allow retain, custom wording,
or defer.

Long sentences, repetition, unclear references, terminology drift, and weak
transitions are soft reminders and do not interrupt by default.

## Decision Record

Store the original, user intent, options, decision, severity, status, Claim IDs,
and timestamp in `decisions.md`. The draft contains only a decision anchor.
Pending hard decisions prevent chapter confirmation. Do not copy whole chats.

同一对象、指纹、目标和用途的确认只消费一次。结果批次用 result_acceptance；作者同意草稿不等于同意结果、投稿或对外发信。用户询问旧决定先读 decisions 与当前稿件，不重复询问已经解决的问题。

## 阶段正文接受即更新阅读版

阅读版先按已确认 outline.md 建立完整结构（章标题 `## O03 Materials and Methods`，小节行 `  - 3.1 标题：说明`），再按已接受映射填正文。同编号使用已规划的章节标题；无正文时照常展示目录、标题与空白，摘要、关键词、图件预留处同理。不得把 TODO、占位文字、讨论稿、未授权结果或大纲说明带入正文。空标题不计完成进度。结构变更后同样刷新阅读版并核查批注有效性。审阅见 revision_review.md 的逐处批注规则。

已启用阅读版的稿件，用户明确接受一节或一组正文时，同一次写锁内同步，不另问。待审改稿留在 reviews，不写入 draft。结构、修改方向、关键句、素材和结果用途授权都不能单独算作接受整节。仅在科学边界、核引和授权满足时采纳新正文。

1. 按原流程写入获准的 draft 正文及对应 C/S 决定。章文件以数字和下划线起名；分节用二级标题“## 2.1 标题”，否则按整章确认。配套 bibliography.md 每篇一行，格式为 `<!-- cite: 1,2.1 --> 作者（年）. [题名](出版链接). 期刊.`，核对实际引文与书目，不用题录提升论断。图表用库内可展示的嵌入链接，结果另遵守 result_acceptance。
2. 运行 manuscript_workspace.py confirmed-copy --project-id <稿件> --json 取 sections 指纹。尚无映射或待刷新返回 EMPTY/STALE（退出 3）。在 decisions.md 追加 C 系列决定，level: reading_map、status: accepted、reading: 2.4/S015/完整指纹，多个用空格分隔，仅登记本次接受范围。同节以最新接受映射为准；正文指纹不符先查差异，不得直接重签。
3. 在 reading/已确认稿.md 精确路径锁内私下传入 WIKI_WRITER_TOKEN，原命令加 --save；复跑无 --save 应为 PASS。若另节有未确认改动先保留旧版，待核对差异再同步；禁止覆盖手工修改。撤回决定或结果失效时立即停止使用受影响的旧阅读版，重核授权后再出。阅读版非投稿定稿、非证据来源，不参与快照正文。插件仅打开，不确认或写入。

## 定稿前复核

- 作者明确要求“等结果齐了再定”“最后提醒”时，在本稿 `decisions.md` 的「定稿前复核」区登记 `## F001` 等唯一编号。每个问题一条，正文和图涉及同一判断则合并。用单行字段 `- level: final_review`、`- status: deferred`，写清 location、trigger、question、interim（现阶段可用措辞）、criteria、updated_at。若改变旧决定，注明取代范围并保留历史。相同事项更新原条，不另抄到 TODO。立即需要解决的硬分歧仍用原 pending 规则，不得转存绕过。
- “查看待定稿事项”只读本稿。执行 `manuscript_workspace.py check --project-id <id> --json` 查看 final_review；argument-map、evidence-check 也返回同一清单。普通草拟遵守 interim，不反复追问。作者明确告知约定条件满足时提示相关项；全文定稿和投稿前兜底列出所有未结项。按编号合并提示一次：问题、涉及位置、已具备与缺失的依据、建议。没有条件信息不推断，不因部分结果获准、读到文件或完成提醒而关闭。
- 未结项不阻断初稿和阶段快照，但不得宣称全文定稿，submission-check 报 unresolved_final_review。只有作者明确裁定后，原位补 decision、依据或取消原因和日期，改为 accepted 或 cancelled；相关正文、图件改写与结果用途分别授权。新证据推翻适用前提时重新提请复核。提醒仅发生在写作会话内，不后台监测。
