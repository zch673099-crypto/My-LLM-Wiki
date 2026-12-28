---
type: protocol
status: active
---

# 统一论文工作流

> 本文档定义 `My_LLM_Wiki` 中的统一论文摄入流程——将 translate-paper、deep-read、paper-note-audit、paper-ingest 串联为两个分支路径。

## 入口

**触发词**："摄入新论文""摄入""导入论文""ingest"

**论文推荐**（daily-papers）直接给出下载链接（DOI 直链 + 出版商页面）。

四种入口：只摄入保留（登记、转换、核查，按点名范围停，不启动精读或写 Wiki）、快速摄入 quick_ingest、独立精读 standalone_paper、稿件从属 manuscript_subordinate。后两者按 audited_ingest 对接。先读取 `_meta/literature_dashboard.md`、正式记录和注册表，原始语言优先；按 DOI、标题和路径去重。只处理用户点名范围；新网址只在明确授权后按允许域处理，不改原始队列。

## Handoff Packet

```yaml
paper_title:
source_id:
english_converted:
translation:
reading_note:
recommended_next_skill:
handoff_reason:
write_permission: false
quality_flags: []
approved_scope: []  # 每项包含 source_id、原件/候选摘要、目标路径、操作、阶段、该次授权依据
```

缺失路径用 null。保留历史字段名 `english_converted` 以兼容下游；值为本篇原始语言的转换路径，不能指向辅助译文。交接只传已批准的具体对象、操作和阶段；范围不变的机械子步骤连续执行，不重复索取同一确认。对象、源版本、目标、替换范围或阶段改变须停。同一次确认不能授权下一篇、删除、发布、代替科学判断或提交。稿件附带 candidate_literature.md 父包，返回 manuscript_service。全程遵守 AI_COLLABORATION.md，先锁定才写。

### 端到端顺序硬门

对于英文论文，默认顺序固定为：

`PDF 分类/登记 → English Converted + H3 → 全文翻译发布 → 用户阅读并填写 Reading Note → 用户确认笔记已就绪 → Deep Read`

用户在一条消息中说“摄入并进入深度阅读”，表示最终目标，不表示可以跳过翻译发布确认或用户笔记就绪确认。除非用户明确要求“跳过翻译，直接读英文原文”，否则不得在正式译文发布前启动 `deep_read_guard.py`；用户表示要先填写笔记时，也不得提前展示 Triage 或创建 guard 状态。

## Phase 0: PDF 分类（ingest 第一步）



## Phase 1: 转换 (Convert)

原件 → 原始语言 Converted Markdown（document_conversion_pipeline.md）。已有转换时先检查 source hash 和结构质量，再决定是否重建。质量 C/D 或未知时停止正式摄入、精读并提出复核；翻译文件不作为 Wiki evidence。

H3 完成后必须用 Reading Manager 追加转换事件，不手写 JSONL：

```powershell
conda run -n wiki-local python 00_System/Scripts/reading_manager.py record `
  --source-id "<source_id>" --event converted `
  --file "<english_converted.md>" --quality "<A|B|C|D>" --no-refresh
```

## Phase 2: 翻译 (Translate)

英文论文使用 translation.md，保留原章节锚点、引文、公式与原分辨率图表。中文原文跳过翻译，不改原件。已有授权且用户选定路线不再问深浅分支；需要选择时只问一次。

## Branch A: 深度摄入 (Deep Read Path)

### A0. 笔记模板已就绪

正式翻译发布时生成阅读前预写笔记；原始中文或用户明确选择直读原文时，在进入精读准备阶段复用同一模板（保留既有个人区，不因此新增发布要求）：完整论文元数据、4 个基础核心问题，以及留给读者的空白 `问题`、`原文摘录`、`思考` 区。此时仍为 `unread`，没有代替用户提出或回答论文专属问题。

### A1. 用户阅读 + 写笔记

1. 用户阅读原文或中文辅助译文
2. 自行写入阅读中产生的问题、感兴趣的原文摘录和阅读后思考
3. 笔记可包含：问题列表、初步理解、个人思考、研究迁移设想

### A2. Deep Read

仅收到明确笔记就绪信号后，执行 deep_read_protocol.md。先核查再恢复或新建。

### A3. 三源综合 Wiki 写回

Deep Read 完成后，输出 Writeback Plan → 需用户明确确认"写入 Wiki"后执行。

三源综合：
1. **用户原始笔记**中的问题和思考
2. **Deep Read 逐大章输出**
3. **交互 Q&A**（用户提问 + Claude 回答 + 检查问题讨论）

**Wiki 写回原则**（卡帕西 Wiki 思想）：
- **一次提取，持续增值**：每篇论文的知识只提取一次，日常复用 Wiki，关键判断仍回查原文
- **交叉引用与知识本身同等有价值**：新知识必须链接到 ≥2 个已有页面，已有页面回链
- **新知识叠加于旧知识之上（非并列堆积）**：增量修正和丰富，非条目累加
- **矛盾必须被标记**：新证据与已有 Wiki 声明冲突时，标记而非隐藏
- **写入前先输出 Plan，确认后执行**：不自动写入，不批量创建

**产出形式**：
- 以用户笔记问题和对话交互揭示的**概念深化和设计原则**为重心
- update_existing 优先于 new_page——在已有页面中追加，非每次创建独立页面
- 新页面仅在引入与已有知识体系有**本质差异**的新概念时创建

**粒度要求**：
- ① 基础思想 + 该研究方向的历史演进
- ② 使用的方法 + 实验设置
- ③ 创新点 + 不足之处
- ④ 与本地论文/思想/IDEA 的联系
- ⑤ **与整个知识库的关联**（用户笔记问题 > 对话交互 insight > 论文案例）

执行完后**用户明确触发 Phase A4**。

### A4. 笔记审计

按 paper_note_audit.md 执行。用户明确启动审计即含报告后限定追加；“只审计/不要写回”零写入。不要在交接时自启。

## Branch B: 快速摄入 (Quick Read Path)

### B1. Wiki 大概

不做 Deep Read。生成**方法页** + **已有概念页的关联更新**。

**最小产出**：1 个 `methods/` 页面 + 更新 ≥1 个相关 `concepts/` 页面。

### B2. 标记 ingested

更新：
- `_meta/literature_records/<source_id>.md` → `wiki_status: ingested`
- `index.md` → 新增/更新条目
- `log.md` → 追加记录

---

## 两条写回分支共用门

通读原文，按概念定义/相近概念、创新方法的输入输出/对照/适用条件、演变历史/可证实的前驱与转折提取。快读最低产出以确有证据为前提，无法满足时只保留，不造空页。显示来源与质量、路径、粒度、拟改文件、证据强度与原文定位、入出链及索引/日志/记录/清单影响。独立建页、嵌入已有或不建页按本人关注程度选择。确认方案后才写。

每页含 `## 来源与回查` 和原始语言 Converted 路径、章节/表/图/页码定位；标明 high / medium / low / unverified。禁止把候补、译文、假设当证据。Source Note 仅用于关键量化数据、完整提示词存档或用户点名。至少两出一入的有意义双链，优先既有相关页。仅概念、方法、综合同步 index.md，追加 log.md；更新记录、事件、文献视图并校验路径、manifest、链接、来源目录。报告跳过项和未完成项，不提交。

## 来源质量交接（不新增用户表格）

摄入前按 DOI、规范化题名、作者年份和文件摘要查重复/版本。同论文多稿保留版本、勘误关系与不一致处，不能因相似静默合并。原件、Converted、辅助译文、补充材料与代码有不同角色。检查双栏串行、公式、表脚、图件顺序和定位质量，记录缺失段与影响。正式证据交接保留 source_id、原文位置、版本、质量、限制；快速保留不强制精读或写入 Wiki。
