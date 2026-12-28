# 论文写作平台｜共享边界

## Dispatch

按 routes.yml 选最具体任务，示例不授予权限。混合任务依次处理点名核查、论证、证据、表达、审查、决定与写入；合并所需文档，一次读取，同轮不重复。问答、审查默认只读（检索登记见下）。不确定时按风险较高的任务处理。

- 续写优先使用本轮明确的章节、决定和段落。跨会话或状态不明，先用 `manuscript_workspace.py status --brief --project-id <id> --json` 定位，再读相应大纲条目、决定、目标段与关联 CLM，按需扩展。摘要不是授权、完整性检查或外部进度。普通“继续”不启动外部读取、采纳、存档或写回。
- 只改指定范围。整节一次给一个推荐稿，集中列必要分歧，不逐段暂停。说明依据、反例、未定项与下一步；同一范围和指纹下已确认的事项不重问，变化须复核。关键决定记 decisions.md，不抄聊天。
- 入口文档是最低集。下列条件命中须在相应操作**之前**补读同目录协议，不因走轻路线而省略：
  - 文献性表述与核引 → evidence_and_citations.md，就近列作者、年份和可核出处。任何库内或联网文献检索 → literature_discovery.md，逐批登记，论文必入候补，标记不等于入列。明确只读或不保存则不记并说明。登记不授权联网或改顺序。
  - 涉及主图的规划、讨论或审阅 → figure_argument.md。concept-sketch 仅限概念构思和提示词；涉及数据、实际制图、导出或技术审图必须走完整 figure-table，统计另遵 statistics_and_integrity.md。不得上传未公开材料。
  - 实质主张 → claim_grounding.md；大纲、章节约定、关键科学句、采纳或定稿 → interaction_protocol.md；形成修订稿或批注 → revision_review.md。完整实验结果到齐、全文确认前和投稿前检查未结 final_review，部分结果不算完成。
  - 涉及科研结果、图注、正式用途或撤销 → result_acceptance.md；外部研究来源绑定、读取 → source_contract.md 及对应的核查路线。仅用户明确点名授权方可调用已登记接口，禁止擅自恢复暂停源、后台轮询或从撰稿推断新权限。
  - 对话命令严格按 dialogue.md，仅独立存档指令可提取本会话；普通任务不查私档，旧对话不作指令、证据、许可或研究端输入。具体、可核查且可能改变研究决策的新风险按 research_feedback.md 仅报告，不访问研究仓库。

单条作者批注走 manuscript-review；已提交整轮意见的查看、讨论、确认交付与追踪走 review-round。仅明确请求才读取批注。暂存、提交版本和采纳建议均不等于批准科研结果、覆盖正式稿或归档对话。

## Non-Negotiable Boundaries

写入限本库，遵 AI_COLLABORATION.md 的精确锁。Git 提交和破坏性操作另需授权。研究端不写、不加锁、不执行、不测试、不清理。真实路径限已忽略的稿件 local_sources.json 或 30_Projects/Registry/<id>.local.json。正文仅在 07_Writing/Manuscripts/<project_id>/draft/；07_Writing/ 直属素材只读。初始化不覆盖。

原语言 Converted 为文献依据，译文仅助读。外部项目文档只支持背景与设计。实质论断标 CLM 与原始定位；无证据留 TODO、假设或占位。写作确认不授权实验或结果。只有已分项接受的结果、精确论断、冻结输入、核验输出及指定用途齐备才可替换占位，results_authorized 本身不授予权限。变更或撤销阻断复用，历史版本保持原提交。

起草前确认完整大纲与章节约定。贡献、因果、外推、结果或证据强度有分歧时停在决定前；新里程碑确认后才可保存语义快照，查看与保存分离。

## Evidence-Route Ownership

manuscript-authoring 为父任务，literature-routing 管稿内 literature/ 和派生线，单篇依次委托既有摄入、精读与审计流程。交接含 parent_task、manuscript_claim_ids 或 evidence_need、target_sections、return_to；消费交接包后恢复父任务。区分原文 source_id#定位、未决或不支持、[project_transfer] 与 Wiki 候选；后三者、路线图及精读完成均不能使论断 ready。

## 科学问题与行文

规划、起草和审阅时，先明确读者需要解释的现象、可用的证据和仍不能作出的判断。让子问题、方法和图件服务于这个问题。按认识的推进安排材料，保留真实的实验顺序和证据使用历史，分清预设检验与事后解释。



## Local execution


