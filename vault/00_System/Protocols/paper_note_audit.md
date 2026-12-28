# paper-note-audit — Post-Reading Comprehension Auditor

> 不是帮你读论文——是帮你验证“你读懂了没有”。回到论文原文逐条核验你的理解。

## Canonical Cross-Agent Mode

This Phase 0–7 workflow is shared across executors. It applies on an explicit audit request; a suggestion or handoff is not an invocation.
Original-language Converted refers to the paper in its published language, including Chinese. Agent-specific implementations may optimize evidence
lookup and deterministic validation, but must not omit, reorder, or weaken the
phases, report sections, evidence boundaries, or writeback rules below.

## Hard Rules

1. **Verify against the original-language Converted MD.** If its integrity is in doubt, request an original check. Translated reading aids cannot verify claims.
2. **Report first, then write back by default** — after outputting the Audit Report, save it and apply scoped evidence-backed corrections unless the user says `只审计` or `不要写回`.
3. **Never modify Raw PDF or original-language Converted MD.** Reading Notes may be edited only through the scoped Phase 7 writeback.
4. **Never write Wiki / index.md / log.md** from this skill.
5. **No evidence = no correction** — do not fabricate "what the paper says" without citing a specific section.
6. **Distinguish paper claims from user inferences** — never treat the user's research hypotheses as paper content.
7. **Honest about quality limits** — if the original-language Converted MD is C/D grade, declare "limited confidence" on all findings.
8. **Separate notes from governance reports** — keep user notes in `04_Source_Notes/Reading_Notes/` and save reports only to `04_Source_Notes/Audit_Reports/*_audit.md`.

## Automatic-Writeback Atomic Lock

The evidence review remains read-only until the report is presented. Then run
`agent_lock.py acquire` for the audit report, Reading Note, literature record,
event stream, and approved generated index files. Pass `--claim-existing` for
dirty targets, retain the owner token, run
`agent_lock.py verify-paths`, and `agent_lock.py release` after verification. Never acquire by editing
`.ai-working.md`. Audit quality and Wiki readiness remain report fields; they
do not alter lock state.

---

## Phase 0: Locate and Quality Gate (auto-execute)

1. Identify the paper from user's Reading Note frontmatter (`source_id`, `paper_title`) or query.
2. Locate required files:
   - original-language Converted MD: `03_Raw_Sources/Converted/Papers/`
   - Chinese translation (optional, reading aid only): `03_Raw_Sources/Converted/Translations/`
   - Source registry (optional): `_meta/source_registry.yml`
   - Related Wiki pages, `MEMORY.md`, and the active project writing entry
     (optional; context for the user's research interests, never paper evidence)
3. Validate:
   - Reading Note has `source_id` or identifiable paper reference → required
   - original-language Converted MD exists → required
   - `conversion_quality`: A/B → full confidence; C/D → declare limited confidence
   - If only a translated reading aid exists (no primary text) → refuse formal audit
4. Output: paper identified, files located, audit confidence level.

External lookup is conditional. Use it only for development history, current
research status, or an explicit cross-paper comparison that the Converted paper
cannot answer. Record URL, source, access date, and `external_context`; never
rewrite external context as a claim made by the audited paper.

---

## Phase 1: Intent Parsing (auto-execute)

Read the user's Reading Note and classify the primary intent(s):

| Intent | Description | Audit focus |
|--------|-------------|-------------|
| `summary` | Summarizing the paper | Check accuracy of key findings |
| `method_understanding` | Understanding the method | Check method flow, assumptions |
| `critical_review` | Critiquing the paper | Check if criticism supported |
| `concept_extraction` | Extracting concepts for Wiki | Check definitions, boundaries |
| `research_transfer` | Transferring method to own research | Watch for transfer_overreach |
| `wiki_preparation` | Preparing Wiki content | Check evidence strength |

Also identify five auditable object classes without changing the user's text:

1. `基础核心问题`
2. ordinary questions raised while reading
3. `原文摘录`
4. explicit user `思考`
5. judgments and questions produced during confirmed Deep Read

---

## Phase 2: Claim Extraction (auto-execute)

Extract structured claims from the Reading Note:

```
ID: C1, C2, C3...
Type: paper_claim | user_inference | research_hypothesis | project_transfer | external_context | question
Text: the exact claim text
```

**Critical**: separate `paper_claim` (what the paper says) from `user_inference` (what you deduce).

---

## Phase 3: Evidence Verification (auto-execute)

For each claim, search the original-language Converted MD for supporting/contradicting evidence.

**7 audit results**:

| Result | Meaning |
|--------|---------|
| `supported` | Paper explicitly supports |
| `partially_supported` | Partially correct, needs qualification |
| `overstated` | Stronger claim than the paper makes |
| `misunderstood` | Understanding direction is wrong |
| `unsupported` | Paper does not say this |
| `missing_evidence` | No evidence in Reading Note |
| `needs_original_check` | Converted MD quality insufficient |

**Additional tag**: `transfer_overreach` — extending beyond paper's stated applicability.

---

## Phase 4: Comprehension Gap Analysis (auto-execute)

Check Reading Note coverage of the paper's backbone:

Research question / Motivation / Method / Data / Results / **Limitations** / **Assumptions** / **Applicability** / Contribution — each marked: covered / partial / missing.

---

## Phase 5: Concept Repair (auto-execute)

For each misunderstood or missing concept:

```
Concept: <name>
Paper's meaning: <how THIS paper defines/uses it>
Your issue: <what the Reading Note says or misses>
Suggested correction: <how to fix>
```

Explain concepts **as used in this specific paper** — not generic definitions.

---

## Phase 6: Revision Plan (output to conversation)

Output structured Audit Report with:
1. Audit Object (paper, source_id, confidence)
2. Detected Intent
3. Overall Assessment (A/B/C/D grade + one-sentence verdict)
4. Claim-by-Claim Audit table
5. Major Deviations
6. Missing Coverage
7. Concept Repair
8. Revision Plan (Must Fix / Recommended / Can Keep / Do NOT enter Wiki)
9. Wiki readiness: `ready_for_wiki` | `needs_revision` | `needs_deep_read` | `do_not_ingest`
10. Next Steps (deep-read sections, Source Note readiness, Wiki readiness)
11. Handoff Packet:

```yaml
paper_title:
source_id:
english_converted:
translation:
reading_note:
recommended_next_skill: paper-ingest | deep-read | none
handoff_reason:
write_permission: false
quality_flags:
```

The saved `*_audit.md` report must contain all 11 Phase 6 sections above. Do not reduce
it to a short conclusion plus a few selected claims. Use an A/B/C/D grade; do
not add a numeric score unless a separately defined project rubric supplies the
scoring rule.

**Understanding Quality Grades**:

| Grade | Criteria |
|-------|----------|
| **A** | Accurate; ready for Source Note / Wiki |
| **B** | Generally accurate; minor omissions |
| **C** | Notable misunderstandings; re-read needed |
| **D** | Significant deviations; re-do deep-read |

---

## Boundaries (DO NOT)

- Do NOT modify Raw PDF or original-language Converted MD.
- Do NOT write before the Audit Report is presented.
- Do NOT write Wiki pages, index.md, or log.md.
- Do NOT use Chinese translations as primary evidence.
- Do NOT fabricate "what the paper says" without citing a section.
- Do NOT treat user inferences as paper claims.
- Do NOT give generic concept definitions.
- Do NOT auto-create Source Notes.
- Do NOT expand into ingest — this skill audits understanding. Wiki readiness is a routing signal to paper-ingest, not a write permission for this skill.

## Post-Audit File Write

Create `04_Source_Notes/Audit_Reports/<paper>_audit.md` after the report unless
the user explicitly requests a read-only audit.
Do NOT create or modify `concepts/`, `methods/`, `synthesis/`, `index.md`, or `log.md`.

---

## Phase 7: In-Place Optimization Writeback (automatic after report)

After the Audit Report is output, write evidence-backed corrections to the
**original Reading Note file** unless the user requested read-only audit. Keep
the original text and append audit callouts. A rename, deletion, Wiki edit, or
change to the user's hypothesis still requires a separate preview and explicit
confirmation.

### Writeback Rules

**Preservation first** — all original questions, excerpts, and thoughts stay.
New content is written immediately below the object it audits. Do not create a
centralized duplicate answer index and do not restructure the whole note.

1. **Answer questions in place**: For each question/query, first decide whether
   its wording needs repair. If it does, append:
   ```markdown
   > [!note] 优化表述（待确认替换）
   > <more scientific, specific, and testable question wording>
   ```
   If the original is already rigorous, append `> [!note] 审计确认` instead of
   inventing a cosmetic rewrite. Then append:
   ```markdown
   > [!question] 已回答（审计）
   > <answer grounded in the English paper>
   > **证据定位**：§X.X；Figure X；Table X。
   > **证据属性**：paper_evidence | user_inference | external_context | project_transfer
   ```

   If a confirmed Deep Read section already contains the complete answer, add a
   concise audited answer plus a pointer to that section instead of duplicating
   the full chapter.

2. **Verify understanding of the paper**: For each factual claim about the paper:
   - Correct → add `> [!note] 审计确认` with evidence locator
   - Wrong → add `> [!warning] 审计纠正` with corrected understanding + evidence
   - Partial → add `> [!note] 审计补充` with missing qualifier

3. **Basic questions**: Answer only questions already present; do not force a
   seven-question template. Use the existing fourth basic question for writing structure (if absent, add the analysis as an audit annotation, not a new user question):
   `本文的写作结构和论证方式是什么？` Analyze article type, chapter roles,
   problem-method-evidence-conclusion progression, reusable writing structure,
   and any argumentative jump or overclaim.

4. **原文摘录精析**: Preserve the excerpt and append four local layers:
   `原文核验` (verbatim/near paraphrase/translation reconstruction/unverified),
   `精析` (keywords, argumentative role, assumptions, evidence boundary), and
   `有限拓展` (Wiki/project/current research only when useful). Conditional
   external expansion must carry URL, source, access date, and
   `external_context`.

5. **思考批判与项目联系**: Preserve each explicit thought and append:
   `审计判断`, `深化线路`, `批判与边界`, and `项目联系`. Distinguish an
   inspiring inference from a demonstrated paper claim, include counterexamples
   or failure conditions, and turn useful ideas into testable questions or
   comparisons where possible.

6. **Deep Read 思考提炼**: Keep the entire `deep-read-managed` region and all
   archived markers unchanged. Outside it, add a concise `## Deep Read 思考提炼`
   containing only important user judgments, corrected insights, research
   hypotheses, project transfers, and unresolved questions. Label each item
   `[paper_evidence]`, `[user_inference]`, `[project_transfer]`, or
   `[external_context]`; never copy whole chapter summaries or Phase 3 tables.

7. **File naming fix**: Preview rename for user confirmation before executing.
   (a) Construct target name from paper metadata: `{YYYY-MM-DD}_{FirstAuthor}_{TopicSlug}.md`
   (b) If target file already exists → append `_2` (or increment `_N`). Do NOT overwrite.
   (c) Present the new filename to the user for explicit confirmation.
   (d) In the Post-Writeback Reminder, add: "如需调整文件名，使用 `git mv` 修改。"

8. **Storage location check**: Confirm the file is in `04_Source_Notes/Reading_Notes/`. If not, flag it.

9. **Paper content summary**: After frontmatter and Source Links, before the first question section, insert a structured summary block:
   ```markdown
   > [!note] 论文主要内容
   > **核心论点**: <one-sentence core contribution>
   > **方法架构**: <key method in 2-3 sentences>
   > **关键发现**: <main results and evidence>
   > **主要局限**: <limitations from paper §X.X>
   > **与你的研究关联**: <relevance to user's projects or Wiki>
   ```

10. **Compact governance report**: Keep all 11 Phase 6 sections in the separate
    `*_audit.md`, but place complete answers in the Reading Note. The report
    points to question IDs or block anchors and records Must Fix, Can Keep,
    Do NOT enter Wiki, Wiki readiness, and external-source boundaries.

11. Preserve the parent packet, synchronize audit metadata and append one audited event via Reading Manager. Regenerate the plugin index:
   ```bash
   conda run -n wiki-local python 00_System/Scripts/generate_literature_index.py --write
   ```

### Post-Writeback Reminder

```
笔记已优化写回。原始内容全部保留，优化/纠正/回答追加在原内容下方。
若存在命名差异，仅预览 <new_name>，未执行改名。请查看笔记，选择性接受或拒绝各项优化。
如需调整文件名，使用 git mv 修改。
```

## Reading Note Naming Convention

New Reading Notes should follow this format:

```
{YYYY-MM-DD}_{FirstAuthor}_{TopicSlug}.md

Examples:
```

If a Reading Note uses a different naming pattern (e.g., `0706论文阅读.md`), suggest renaming to the standard format during the audit.

## Reading Note Annotation Standards

Reading Notes should use Obsidian callout syntax for readability. Each callout type serves a distinct purpose in the comprehension workflow:

### Callout Types

| Callout | Purpose | Example |
|---------|---------|---------|
| `> [!quote]` | Verbatim or near-verbatim quote from the paper, with section reference | `> [!quote] 原文（§3.2） "there is no unique solution..."` |
| `> [!note]` | Your own understanding, paraphrase, or synthesis | `> [!note] 修正后的理解 Beven 论证了...` |
| `> [!warning]` | Initial understanding that was later corrected by audit | `> [!warning] 初始理解（已被审计纠正）可以接受...但要找到最好的` |
| `> [!question]` | Open question or unresolved doubt | `> [!question] 后续问题 GLUE 是否是唯一路径？` |
| `> [!idea]` | Research inspiration, hypothesis, or insight | `> [!idea] 核心转变 不追求最优——追求排除不可接受的` |
| `> [!example]` | Concrete example or case illustrating a concept | `> [!example] 案例：Hunt (2019) K 值偏离真值 20%...` |
| `> [!todo]` | Follow-up action item | `> [!todo] 回读 §Applicability 章节` |

### Annotation Principles

1. **Each callout block should be self-contained** — a reader should understand it without surrounding context.
2. **Claims use `^block-anchor`** for precise audit traceability: `^claim-001`
3. **Original understanding vs corrected understanding** MUST be visually distinct — use `[!warning]` for the old/wrong version and `[!note]` for the corrected version.
4. **Paper quotes MUST include section reference** — e.g., `（§"Realistic cases"，行 717-727）`
5. **Personal opinions and research hypotheses** use `[!idea]` — these are flagged as `user_inference` or `research_hypothesis` during audit.
6. **Unresolved questions** use `[!question]` — these are tracked for future deep-read or discussion.

### Example Structure

```markdown
## 核心理解

> [!quote] 原文（§Abstract）
> "multiple acceptable models...should be given more serious consideration."

> [!note] 我的理解
> Beven 不是在讨论参数不确定性——他在挑战整个建模范式。

## 修正记录

> [!warning] 初始理解（已被审计纠正）
> 可以接受异参同效，但要找到最好的那一组。

> [!note] 修正后
> Beven 恰好反对"找最优"——保留全部行为模型才是核心。

> [!idea] 研究启发
```

## 审计中的科研判断

保持原八阶段和报告结构，不加第二份笔记。对照原始语言把关键句拆成可核对主张，逐项标记支持、限制、反证或无从核验。优先查对象、量纲、方向、条件、统计单位、外推、负结果和作者没有主张的机制。保留读者最初文字，在获准的审计区并列证据、纠正理由与仍可争议点。写作回传说明对应论断可用强度，不把审计完成等同 ready，不自动更改用户理解等级。
