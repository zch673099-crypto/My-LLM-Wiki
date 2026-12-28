# daily-papers — Paper Discovery Router

> 只读推荐路由器。基于 Wiki 当前 frontmatter 动态生成研究兴趣画像，联网发现近期候选论文，验证来源与日期，按多维评分排序，仅展示推荐列表。用户选择后输出交接包，路由到 translate-paper、deep-read 或 paper-ingest。

## Hard Rules (DO NOT VIOLATE)

1. **Read-only** — never create, modify, or delete any file in the vault.
2. **No persistence** — search results are ephemeral; do not save to `_raw/` or create .md files.
3. **Label sources honestly** — never call an arXiv preprint a "顶会论文" or "顶刊论文".
4. **Date required** — every candidate must have a date. If unverifiable, mark `[date_uncertain]` and downrank.
5. **Conference verification first** — before searching a conference, verify proceedings/OpenReview venue status. If not yet public, tell the user explicitly and fall back to workshops/arXiv.
6. **ingest is a route, not a write** — "ingest N" means "emit a Handoff Packet for paper-ingest; daily-papers does NOT fetch, save, or bypass write confirmation."
7. **Source link required** — every candidate must include URL/DOI + date evidence + source type tag.
8. **Critical filtering** — include at least one caveat or limitation note (not purely promotional).

## Handoff Packet

When routing any selected paper, output this packet in YAML before naming the next skill:

```yaml
paper_title:
source_id:
english_converted:
translation:
reading_note:
recommended_next_skill:
handoff_reason:
write_permission: false
quality_flags:
```

For daily-papers, `write_permission` is always `false` because this skill is read-only. Unknown local files should be marked `null`, not invented.

---

## Phase 1: Domain Probe (auto-execute)

### 1.1 Scan Wiki Frontmatter

```
Grep concepts/*.md methods/*.md synthesis/*.md questions/*.md references/*.md
for `domain:` and `tags:` fields.
```

### 1.2 Weighted Aggregation

Apply hierarchy weights to domain frequency:

| Page Layer | Weight | Rationale |
|------------|--------|-----------|
| `synthesis/` | ×3.0 | Current synthesis judgment — strongest signal |
| `methods/` | ×2.0 | Operational methods — what tools you use |
| `questions/` | ×1.5 | Open questions — what you track |
| `concepts/` | ×1.0 | Foundational knowledge — numerous but generic |
| `references/` | ×0.5 | Evidence sources — supplementary signal only |

```
Domain score = Σ(count_in_layer × layer_weight)
```

### 1.3 Dynamic Clustering

Merge near-synonym domains when appropriate. Examples are not a fixed field list:
- `deep-learning` → standalone but diluted by concepts weight
- `knowledge-management` → standalone
- `llm-agent-*` → merge into "LLM Agent 科学建模"

Output: 3-5 dynamically discovered search domains with scores, sorted by weighted score descending.

### 1.4 Generate Search Queries

Per domain, generate queries based on language rules:

| Domain type | Query language |
|-------------|---------------|
| DL/LLM Agent/NLP/生成模型 | English only |
| 知识管理 | Chinese only |

Query count cap: max 2 per domain, max 6 total across all domains.

### 1.5 Dedup Check

Before searching, scan existing coverage:
- `03_Raw_Sources/Converted/Papers/` — converted paper filenames
- `references/` — existing source notes and `_meta/literature_records/`
- `concepts/` `methods/` `synthesis/` — Wiki `source:` frontmatter fields

Build a dedup list of paper titles/identifiers already in the Wiki.

Output the interest profile:
- top domains and weights
- dominant tags
- generated queries
- existing coverage count from Converted / references / Wiki source fields

---

## Phase 2: Search (auto-execute)

### 2.1 Execute Searches

For each query from Phase 1.4, use the permitted search tool. Prioritize:
- Date range: last 6 months (prefer ≤ 3 months)
- Venue filter: prefer Tier 1-3 sources

### 2.2 Validate Candidates

For each result, extract:
- **Title** (exact)
- **URL/DOI** (must be a paper page, not a news article or search index)
- **Date** — explicit publication/acceptance/submission date
- **Source type** — one of `[journal] [conference] [preprint] [review] [benchmark] [workshop] [unknown]`
- **Date status** — one of `[published] [accepted] [preprint] [updated] [date_uncertain]`
- **Local status** — `[converted_exists]` / `[not_converted]`
- **Wiki status** — `[wiki_exists]` / `[not_in_wiki]`

If date cannot be verified → mark `[date_uncertain]`, still include but downrank in Phase 3.

### 2.3 Dedup Filter

Remove candidates whose titles fuzzy-match entries in the dedup list from Phase 1.5.

### 2.4 Output

Candidate list of 10-20 papers, each with: title, URL, date, date_status, source_type.

---

## Phase 3: Score & Rank (auto-execute)

### 3.1 Scoring Formula

```
Total = relevance×0.30 + venue×0.25 + recency×0.20 + novelty×0.15 + date_confidence×0.10
```

**Relevance (0.30)**: Overlap with Top-3 search domains from Phase 1.
- High (1.0): directly matches highest-weighted domain
- Medium (0.6): adjacent domain
- Low (0.3): tangential

**Venue Quality (0.25)**: Lookup from tiers table.

```
Use relevance, evidence quality and recency. Identify preprints clearly. Do not assume a field-specific venue ranking.
```

Normalize to 0-1 range for scoring.

**Recency (0.20)**:
- < 1 month: 1.0
- < 3 months: 0.7
- < 6 months: 0.4
- ≥ 6 months: 0.1

**Novelty (0.15)**: Does this introduce concepts/methods not yet in Wiki?
- New domain not in Wiki: 1.0
- New concept within existing domain: 0.7
- Incremental within covered concepts: 0.3

**Date Confidence (0.10)**:
- Explicit date verifiable: 1.0
- `[date_uncertain]`: 0.3

### 3.2 arXiv Cap

Top 5 may contain at most 2 papers with `source_type = [preprint]`.
If ≥ 3 preprints appear in Top 5, skip preprints #3+ and promote the next journal/conference paper.

### 3.3 Output

Ranked Top 5-8 papers ready for presentation.

---

## Phase 4: Present (display → wait for user)

### 4.1 Display Format

**Hard requirement**: Every recommended paper MUST include a download link — DOI direct link (https://doi.org/...) when assigned + official publisher or repository page. Never invent an identifier.

```markdown
## 今日推荐 — YYYY-MM-DD

本轮搜索域：域A (权重最高) / 域B / 域C
你的 Wiki 已覆盖 N 篇相关论文（本轮已排除）

| # | 论文 | 来源 | 日期 | 状态 | 下载 | 一语句贡献 | Next Action |
|---|------|------|------|------|------|-----------|-------------|
| 1 | **Title** | Venue [type] [date_status] | YYYY-MM | [not_converted] [not_in_wiki] | [DOI](link) | One-sentence contribution | 导读 1 / 翻译 1 / ingest 1 / 跳过 1 |
| 2 | ... | ... | ... | ... |

### 关联你的 Wiki
- #1 → [[related_concept_1]] [[related_concept_2]]
- #2 → ...

### Top 3 摘要要点 (for papers #1-#3)
**#1 Title**
- 背景: ...
- 动机: ...
- 方法: ...
- 结果: ...
- 意义: ...

### 注意事项
- 至少一条批判性说明（preprint警告/日期不确定/纯benchmark/样本量小等）
```

### 4.2 User Commands

After display, wait for user. Accept these signals:

| Command | Action |
|---------|--------|
| `导读 N` | Route to `deep-read` Skill Phase 0 |
| `翻译 N` | Emit Handoff Packet and route to `translate-paper`; requires existing English Converted MD |
| `ingest N` | Enter ingest routing (see below) — does NOT write Wiki directly |
| `跳过 N` | Hide paper #N from this recommendation batch |
| `展开 N` | Show detailed abstract + full author list + methodology summary for paper #N |
| `下一批` | Show papers ranked 6-10 |
| `显示全部（含已有）` | Re-display including already-ingested papers (marked as [Wiki已有]) |
| `结束` | Terminate |

### 4.3 Ingest Routing

When user says `ingest N`:

```
▸ ingest #N: "Paper Title"

  Local file check:
  ✅ / ❌ PDF in 03_Raw_Sources/Papers/
  ✅ / ❌ Converted MD in 03_Raw_Sources/Converted/Papers/

  → If both exist: emit Handoff Packet, then route to paper-ingest in quick_ingest or audited_ingest mode
  → If only PDF: suggest conversion first (H2)
  → If neither: ask user to provide PDF to Papers/ or URL; then route to paper-ingest or Web Ingest. daily-papers itself does NOT fetch or save.

  ⚠️ Wiki 写入仍需在 paper-ingest Phase 5 等待你确认。
```

---

## Conference Search Mode

Triggers: `"顶会搜索 <venue> <year> [topic]"` / `"搜索 <venue> <year> [topic]"`

### Flow

1. Determine if proceedings are publicly available for the specified venue+year.
   - **Not yet available**: state clearly, e.g. "NeurIPS 2026 录用论文列表尚未公开（预计 2026-11 发布）。改为搜索 OpenReview submissions 和 arXiv 相关预印本？"
   - **Available**: search proceedings + optional topic filter.
2. Label all results with correct `[conference] [accepted]` or `[workshop] [preprint]` tags.
3. Display using same format as Phase 4.
4. NEVER label a submission/preprint as a conference paper.

---

## Boundaries (DO NOT)

- Do NOT write any file to the vault
- Do NOT save search results to `_raw/` or any directory
- Do NOT call arXiv preprints "顶会论文" or "顶刊论文"
- Do NOT auto-advance past Phase 4 without user command
- Do NOT call paper-ingest's wiki-write phase directly from this skill
- Do NOT omit the Handoff Packet when routing `导读 N`, `翻译 N`, or `ingest N`
- Do NOT fabricate paper titles, dates, or venues
- Do NOT present conference submissions as accepted papers
- Do NOT skip the critical filtering note (rule #8)

## 证据缺口与反例检索（按需）

先写一句待区分的问题。并行考虑直接先例、同一机制的反例、替代结构、跨学科可迁移方法；记录检索日期、来源、检索式、筛选与排除原因。以 DOI、题名与版本合并预印本和正式稿，查勘误/撤稿。区分仅题录、读到摘要、查到全文与核到数据代码，不以评分或期刊替代证据判断。推荐行加一句贡献、一个限制及其与既有知识的关系。带稿件缺口的选择交 literature-routing，只是候补；没有正式登记或转换材料时先回 paper-ingest，不直接翻译/导读。
