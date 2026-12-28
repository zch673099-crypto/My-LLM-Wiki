# Deep Read Protocol

> 项目级深度阅读协议。由各端 deep-read 入口共同遵循；状态由 `00_System/Scripts/deep_read_guard.py` 维护。

## 目标与边界

### 目标

- 按论文行文逻辑逐大章导读，帮助读者深入理解论文的每个论证步骤
- 读完后的有价值知识通过 Writeback Plan → 确认 → 写入 Wiki

### 非目标

- 不是自动化 Ingest 管线——不能代替 Paper Ingest Skill
- 不是一次性总结——不跳过论文的任何章节
- 不是自动 Wiki 写入——所有写入必须经过用户确认

Wiki 写回采用四分类（new_concept / new_method / new_synthesis / update_existing）。

## 工作流父子关系

Deep Read 必须显式区分两种模式：

1. `standalone_paper`：用户只要求理解一篇论文，不推断存在稿件父任务。
2. `manuscript_subordinate`：由 `literature-routing` 选出一篇论文，为
   `manuscript-authoring` 的当前写作任务执行单篇精读。

`manuscript_subordinate` 模式必须接收并原样传递`candidate_literature.md` 的 Parent Context Packet；缺项返回路线补齐，不降级。

该上下文只回答“为什么读这篇论文、读完回到哪里”，不得改变论文章节
顺序、预设论文结论，或让稿件所需结论反向支配论文解释。

## 输入要求

1. 使用 `03_Raw_Sources/Converted/Papers/` 中已有 Converted Markdown
2. 不重新转换 PDF
3. 使用前必须检查 Converted Markdown frontmatter：
   - `conversion_status`: 必须为 `checked`
   - `conversion_quality`: 必须为 A 或 B
   - `source_role`: `primary_evidence`（辅助译文不能满足本项）
   - `language`: `en` 或 `zh`

## 工作流就绪门

1. 对端到端英文论文摄入，record 的 `translation_status` 必须已是
   `draft` / `checked` / `revised`；否则先交给 `translate-paper`。只有用户
   明确要求直接阅读英文原文时才可跳过翻译。
2. 用户表示要先根据全文译文填写 Reading Note，或 record 的
   `next_action` 明确要求先填笔记时，Deep Read 必须停在入口：只报告笔记
   路径，不读取笔记正文、不展示 Triage、不创建 guard。
3. “摄入并深读”表示最终目标，不是跳过中间停点的授权。只有用户明确说
   “笔记已完成/开始导读”后才能进入 Phase 0；若记录未持有同一来源有效的 `note_ready_confirmed: true`，由执行器传入 `--note-ready`。已有确认不再让读者重复表态。
4. 同一 `source_id` 已有暂停 guard 时必须恢复原状态，不得另建并行状态；
   对新门实施前创建且缺少就绪标记的旧状态，恢复时使用
   `resume --note-ready` 补记本次用户确认。

## 中文翻译版材料的限制

- 标记为 `reading_aid` 的中文翻译版**不能作为**正式 Wiki claim 的证据
- 导读可以使用翻译版理解内容，但 Wiki 写入时必须追溯原始语言文本或其他 `primary_evidence` 来源
- 权威原文缺失时停在待核验，不用译文补齐

## 多论文处理顺序

1. 一次只处理一篇论文
2. 只有用户明确说"开始第二篇"时，才开始下一篇
3. 每篇论文都必须从 Phase 0: Triage 开始

## 逐大章导读规则

1. **导读起点**：§0 Abstract + Highlights + Keywords（第零章），然后 §1 Introduction → 按论文自身逻辑逐大章推进
2. 严格按论文行文逻辑顺序（非用户自定义顺序）
3. 每大章等待用户信号。用户说“回答后继续”即针对当前章给出回答，并在归档核验后展示下一章；不再索取相同指令
4. 默认不自动推进到下一大章
5. 每大章输出包含：位置、论证结构、核心概念、论证分析、局限、Wiki 关联、1 个检查问题
6. 每大章末给出 1 个苏格拉底式检查问题——必须与当前章论证直接挂钩
7. 导读**不以用户笔记问题为驱动**——按论文自身逻辑走；与笔记自然关联处轻量标记 `（→ 笔记问题 N）`，不展开
8. 大章较长时（含子节），按同一大章整体处理，内部用清晰小节标题区分
9. 全文读完后 → 跨章总结 + 笔记问题回查表 + Writeback Plan


### 稿件服务输出

`manuscript_subordinate` 模式在全文综合时必须额外返回：

```yaml
manuscript_service:
  supported_claims: []
  unsupported_or_open_claims: []
  evidence_boundaries: []
  manuscript_consequences: []
  project_transfer: []
  wiki_candidates: []
```

- `supported_claims` 必须使用原文 `source_id#locator`。
- `unsupported_or_open_claims` 明确论文未回答、证据不足或不能外推之处。
- `[project_transfer]` 是对稿件设计、比较或后续行动的项目级推论，不是
  论文发现；没有独立证据时不得改写成“本文证明”。
- Wiki 候选是可复用副产品，不能替代稿件交接，也不能单独使 Claim
  变为 `ready`。

Phase 4a 生成只读 Writeback Plan 后，或用户明确决定暂缓 Wiki 写回时，
控制权回到 `return_to`（通常为 `literature-routing`），由其判断审计、
Wiki 摄入、下一篇论文以及何时回到 `manuscript-authoring`。这项回交不
授权自动写稿或自动写 Wiki。

## 禁止事项

- ❌ 每节开头列出"本节回答笔记哪些问题"或"本节覆盖 Q1/Q2"
- ❌ 导读结构被笔记问题列表驱动
- ❌ 在 Deep Read 正文中展开回答笔记问题（标记即可，回查时集中回答）
- ❌ Phase 3 笔记回查被跳过或合并到 Writeback Plan 中
- ❌ 短章跳过检查问题——**每大章必须有一个**，无论长短
- ❌ 检查问题与当前章论证脱节——必须是当前章论证的延伸
- ❌ 用户提问占据回合时，误将"回答问题"替代"检查问题"——两者独立，都需输出

## 用户信号

| 信号 | 行为 |
|------|------|
| 开始下一大章 | 进入下一大章 |
| 展开 | 对当前节进行更深入的阐述 |
| 跳过 | 记录暂缓并说明缺口；不伪造确认或归档 |
| 回到上一大章 | 返回并重新阐述上一节 |
| 总结到目前为止 | 对已读内容进行跨章总结 |
| 暂停 | 暂停阅读，等待后续指令 |

## Writeback Plan 规则

1. Phase 4a 只输出计划，不修改任何文件
2. Phase 4b 仅在用户明确确认后才执行
3. 按 unified_paper_workflow.md A3 生成三源综合方案；证据附件可选，不是写入前置条件。
4. 专属问题、原文摘录、思考只由读者填写；归档仅写同一 source_id 的 managed 区。

## 操作细则

## Phase 0: Triage

Before reading, check the Converted Markdown frontmatter:

```
conversion_status: checked
conversion_quality: A or B
source_role: primary_evidence
language: en or zh
```

- Quality A or B → proceed
- Quality C, D, or empty → stop, suggest H3 check or re-conversion
- Chinese translation (全文翻译) → mark as `reading_aid`, cannot serve as sole Wiki evidence
- Locate any existing Chinese translation in `03_Raw_Sources/Converted/Translations/` and Reading Note in `04_Source_Notes/Reading_Notes/`; report them as auxiliary context only.
- **Raw Notes Detection**: Search `04_Source_Notes/Reading_Notes/` for any file containing the paper's source_id or matching the paper's title/author keywords. If found, report: "用户已有原始笔记: `<path>`。Deep Read 结束后将综合此笔记 + 逐章输出 + Q&A 生成 Wiki。"

**Wiki Context Probe** (after paper identity confirmed, before output):
1. Read `index.md` and search Wiki frontmatter for pages related to the paper's topic.
2. List 1–5 most relevant Wiki pages with one-line summaries.
3. Explicitly state: "Wiki Context 只提供先验背景，不得用于替代或预判论文结论。"

Output:

1. Paper metadata (title, authors, year, source)
2. One-sentence core contribution
3. Whether this paper is worth deep reading
4. Reasons
5. Relevance to user's research / existing Wiki
6. If paper is in English: 5-sentence core takeaway (Background / Motivation / Method / Result / Significance, one sentence each)
7. Recommendation: proceed to Phase 1 or skip
8. Handoff Packet:

```yaml
paper_title:
source_id:
english_converted:
translation:
reading_note:
recommended_next_skill: deep-read
handoff_reason:
write_permission: false
quality_flags:
```

Wait for user: "继续" / "跳过"

## Phase 1: Structure Map

**Rule**: Present the paper's own structure. Do NOT map the user's raw note questions to sections — the Deep Read follows the paper's logic, not the user's pre-reading questions. If the user has raw notes, mention "用户已有原始笔记" but do not preview or categorize the questions.

Output:

1. Paper argumentation architecture
2. Chapter/section structure diagram
3. Per-section TL;DR (one sentence each)
4. Key concepts list (with section locations)
5. Method / data / experiment / conclusion locations
6. Recommended reading order (default: follow paper's own order)

Wait for user: "开始第一章" / "开始第X节"

## Phase 2: Deep Read

**Starting point**: §0 Abstract + Highlights + Keywords (第零章), then §1 Introduction → follow the paper's own logical order.

**Hard rule**: One major chapter at a time. Confirm before advancing. Each chapter displayed in dialog first. Never auto-advance.

**Multi-part chapters**: Split into Part 1/2/3... Use `continue_part` between parts; confirm chapter only after the last part.

**Forbidden**: combining chapters, completing before all confirmed, skipping chapters without user confirmation, listing note questions at the start of each chapter (导读不以笔记问题为驱动), skipping check questions for short chapters.

Per-chapter output:

1. Position in the paper
2. Argumentation structure
3. Core concepts
4. Argumentation analysis
5. Limitations or caveats
6. Wiki connections
7. **Natural note connection**: If the section content naturally relates to a question in the user's raw notes, add `（→ 笔记问题 N）` at the relevant point. Do NOT derail the reading flow to answer it fully — that happens in Phase 3.
8. 1 Socratic check question (must relate to the current chapter's argument)
9. Wait for user answer → 执行者 gives answer → proceed to next chapter



User signals:

- "开始下一大章" — next section
- "展开" — elaborate current section deeper
- "跳过" — defer without marking a chapter confirmed
- "回到上一节" — go back
- "总结到目前为止" — summarize progress
- "暂停" — pause reading

## Phase 3: Synthesis

After all sections complete, output:

1. Core knowledge thread across the paper
2. Method thread
3. Evidence thread
4. Limitations thread
5. Cross-reference candidates with existing Wiki pages
6. Value to user's research / learning
7. Candidate Wiki writeback points, classified as `new_concept`, `new_method`, `new_synthesis`, or `update_existing`

In `manuscript_subordinate` mode, also return `manuscript_service`: supported
and unsupported manuscript claims with original-language locators, evidence
boundaries, consequences for the manuscript, `[project_transfer]` items, and
Wiki candidates. A project-transfer item is design or interpretation for the
manuscript, not a finding attributable to this paper without independent
support. Wiki candidates are secondary outputs and do not complete the parent
task or reading route.

### Raw Note Question Review

After the synthesis threads, explicitly review the user's raw reading notes:

1. List every question/requirement from the raw notes
2. Mark each as:
   - `已覆盖` — the section-by-section reading naturally covered it (cite which §)
   - `未覆盖` — not addressed during the reading → answer it now with evidence from the paper
   - `部分覆盖` — partially addressed → supplement with the missing portion

**Format**:
```
### 笔记问题回查

| 笔记问题 | 状态 | 覆盖章节 |
|----------|------|----------|
| Q1: ... | 已覆盖 | §3.1 |
| Q5: ... | 未覆盖 | — → 回答: ... |
```

3. For `未覆盖` questions, provide a complete answer with evidence locators (§X.X).
4. For research hypotheses / personal ideas in the notes, respond with: whether the paper supports, contradicts, or doesn't address the idea.

Wait for synthesis confirmation, not write authorization.

## Phase 4a: Three-Source Synthesis Writeback Plan

**Read-only.** Output plan only, do not modify any files.

### Three Synthesis Sources

The Writeback Plan must synthesize knowledge from **three distinct sources**:

1. **User's Raw Reading Notes** — the free-format notes the user wrote before/during reading (located in `04_Source_Notes/Reading_Notes/`). These contain the user's original questions, initial understanding, and personal observations.

2. **Phase 2 Deep Read Outputs** — 执行者's section-by-section guidance (concept definitions, argumentation steps, method details, limitations). This is the structured layer.

3. **Interactive Q&A** — questions the user asked during Phase 2 and 执行者's answers. These reveal what the user found confusing or worth deeper investigation.

**Rule**: If a term, claim, or concept appears in ≥2 of these three sources, it should be strongly represented in the Wiki. If it appears only in one source, evaluate whether it needs to be included.



## Guard Protocol (fail-closed)

**New session initialization**:
```bash
python 00_System/Scripts/deep_read_guard.py start \
  --source-id xxx --reading-note path --chapters §0 §1 §2 ... --note-ready
```

**Recovery** (interrupted sessions):
```bash
python 00_System/Scripts/deep_read_guard.py recover \
  --source-id xxx --reading-note path --note-ready
```

### Phase-by-phase transitions

```
Phase 0 Triage:
  present_triage       → 展示摘要 → 等待 "继续"
  confirm_triage       → 进入 Structure Map

Phase 1 Structure Map:
  present_structure    → 展示结构 → 等待 "开始第一章"
  confirm_structure    → 进入 Deep Read

Phase 2 Deep Read (per chapter):
  present_chapter §N   → 展示 Part 1 → 等待用户
  continue_part        → 展示下一 Part → 等待用户
  confirm_chapter      → 归档到 Note (only when part==total_parts)
  archive_chapter §N   → 验证标记 → 进入下一章

Phase 2→3 Synthesis:
  present_synthesis    → 展示综合 → 等待 "确认综合"
  confirm_synthesis    → 进入 Writeback Plan

Phase 4a Writeback Plan:
  present_writeback_plan → 展示计划 → 等待 "按计划写入"
  confirm_writeback_plan → 授权写入

Phase 4b Execute:
  complete_writeback   → 完成

Deferred Questions (Phase 2 only):
  defer --question-id QN --text "..."
```

先 status；正式路径 `_meta/reading_state/<source_id>.json`，旧 .claude/tmp/deep-read 只兼容读取。未结束时从停点继续；recover 仅用于状态确实缺失且归档可核对的情况。任何状态写入前先取得精确文件锁，用户等待期间释放。Phase 2 的外部问题暂存到综合阶段再查；将论文、外部语境、个人假设和项目迁移分开。

## 读者主导的研究迁移

不改变“从摘要开始、逐大章、确认后学习写回”的既有顺序。问题、原文摘录、思考由读者写，AI 补充只入标明身份的引导区。适合时追问一个能改变判断的反例：改变哪些前提，结论就不再成立？用户要求代答后继续时直接解释并转下一章，不代写个人理解。全文综合区分作者事实、推断、局限、相反证据和读者迁移。仅稿件从属阅读回传论断 ID、原文位置、可用强度和不能证明什么；不在导读中自动写稿、开启外部读取或提高学习等级。
