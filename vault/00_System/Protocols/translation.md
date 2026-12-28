# Translate Paper

Produce a Chinese `reading_aid` that follows the English Converted source order.
The active executor performs translation and visual QA in the current session. Deterministic
scripts plan, assemble, and verify; they do not translate.

## Hard Boundaries

1. Do not invoke `claude -p`, Claude CLI, headless runtimes, child model
   sessions, or the retired `paper_translate` pipeline.
2. Original-language Converted Markdown is authoritative and read-only.
3. Translation is a `reading_aid`, never final Wiki evidence.
4. Ask before a large full-paper translation and before replacing a formal
   translation.
5. Do not rewrite a reviewed translation unless the user names it and confirms.
6. A new or repaired formal translation is figure-complete: every numbered
   source figure is embedded and followed by a bounded reading explanation.
   Missing figures or explanations block quality promotion and publication.

## Atomic Write Lock

After confirmation and before writing temporary sections, run
`python 00_System/Scripts/agent_lock.py acquire` with exact work, output,
record, index, event, and log paths. Explicitly `--claim-existing` dirty targets
and retain the owner token. Before completion run `agent_lock.py verify-paths`;
then use `agent_lock.py release`. Translation verification and visual QA remain
Skill gates; they do not alter lock state. Editing `.ai-working.md` does not
acquire ownership.

## Runtime and Agent Identity

- Run every `translate_verify.py` command through
  `conda run -n wiki-local python`; do not fall back to the system
  Python.
- `assemble` must receive `--translator` with the current executor identity (shown below for Codex); never infer this value from an older candidate.
- Candidate quality starts as `pending_verification`. Promote it only through
  `verify --promote-quality`; do not edit the quality field by hand.

## Plan

1. Resolve `source_id`, literature record, English Converted path, target path,
   and image directory.
2. Acquire the exact temporary-path lock before plan writes blocks. Run:

```powershell
conda run -n wiki-local python 00_System/Scripts/translate_verify.py plan `
  --input "<english_converted.md>" `
  --work-dir ".claude/tmp/translate-paper/<source_id>" `
  --images-dir "<images_dir>"
```

3. Report block count/sizes, References boundary, visuals, and removed repeated
   headers. Estimate workload and wait for confirmation.
4. Extend the lock to approved publish targets before those writes.

## Translate and Assemble

Translate each `source_blocks/Bxxx.md` in order and write
`sections/Bxxx_zh.md`:

- preserve the exact `source-block` marker;
- keep figure/table slot comments in place;
- translate all body prose without summarizing;
- preserve formulas, code, DOI, URL, units, names, and inline citations;
- mirror headings and paragraph order;
- do not translate References.

Assemble the candidate with an explicit agent identity:

```powershell
conda run -n wiki-local python 00_System/Scripts/translate_verify.py assemble `
  --work-dir ".claude/tmp/translate-paper/<source_id>" `
  --output ".claude/tmp/translate-paper/<source_id>/candidate_zh.md" `
  --source-id "<source_id>" --translation-date "<YYYY-MM-DD>" `
  --translator codex --images-dir "<images_dir>"
```

Then run final candidate verification and atomic quality promotion:

```powershell
conda run -n wiki-local python 00_System/Scripts/translate_verify.py verify `
  --en "<english_converted.md>" `
  --zh ".claude/tmp/translate-paper/<source_id>/candidate_zh.md" `
  --images-dir "<images_dir>" --manifest "<visual_manifest.json>" `
  --promote-quality
```

A formal candidate must have one copied English References section, matching
authoritative-source SHA, no slot/source markers, and
`translation_quality: acceptable` after the final pass.

## Visual QA

Prefer unchanged image folders that already passed review. For new extraction,
use `extract_pdf_images.py --auto-figures --captions-file`; its count/order check
does not prove semantic matching.

Use two batch contact sheets as the default review path. Do not open every PDF
page or crop one by one unless the batch view exposes an anomaly:

1. Determine candidate pages from standalone source captions. A first body
   mention such as `see Figure 3` is not evidence that Figure 3 is on that page.
   The standalone-caption inventory must accept both compact and spaced forms,
   including `Fig.3.`, `Fig. 3.`, and `Figure 3.`. Planning and final
   verification must use the same inventory rule.
2. Before project writes, render the candidate pages and, when uncertain, their
   adjacent pages to an OS-temp contact sheet:

```powershell
python 00_System/Scripts/visual_contact_sheet.py pages `
  --pdf "<paper.pdf>" --pages "8,10,15,23-24" --adjacent 1 `
  --output "$env:TEMP/My_LLM_Wiki/<source_id>/source_pages.png"
```

3. Inspect that sheet once, establish the complete figure-to-page mapping, and
   batch-extract or crop all candidate visuals.
4. Build one crop contact sheet and inspect it once:

```powershell
python 00_System/Scripts/visual_contact_sheet.py images `
  --input-dir "<candidate_images>" --pattern "*.png" `
  --output "$env:TEMP/My_LLM_Wiki/<source_id>/candidate_crops.png"
```

5. Open an individual full-resolution page or crop only for an item flagged by
   either sheet. Contact sheets are review thumbnails and never replace the
   full-resolution publication asset.

Before declaring visual QA complete, compare the candidate against the full
standalone-caption inventory. Every numbered figure must have an accepted
source-resolution embed, even when an older plan created no slot. Numbered
tables must be reconstructed as readable Markdown or embedded as reviewed
images, with headers, units, notes, and source order preserved. The exact
`（原图见 PDF 图/表 N）` fallback is allowed only in a temporary repair candidate;
it does not satisfy visual QA, quality promotion, or formal publication. If a
visual cannot be extracted or reconstructed reliably, stop and ask the user.
A mechanically acceptable text translation alone does not close visual QA.

The active executor checks changed or uncertain visuals for:

1. figure/table number and caption identity;
2. complete crop, including legends, axes, columns, rows, and footnotes;
3. readability and absence of page headers, page numbers, or unrelated body;
4. placement after the correct source paragraph and in original order;
5. file checksum when a visual manifest is available.

Clear unchanged audited visuals need no repeated review. For an unresolved item,
ask the user rather than handing it to Claude Code. Allowed outcomes are:

- accept and embed;
- recrop/reposition and recheck;
- retain a temporary PDF fallback and block publication;
- user decision required.

The same interface handles later reports: `检查图 N`, `重新裁切图 N`,
`调整图 N 位置`, or `临时改为 PDF fallback（阻断发布）`.

## Figure and Table Explanations

Immediately after each embedded figure and its translated caption, add one
reading-aid callout. This callout is not author text and must use this stable
shape:

```markdown
> [!note] 图件解读（阅读辅助）
> - **图件类型**：说明它是地图、概念示意图、流程图、时间序列、散点图、
>   等值线图、敏感性／不确定性图或其他具体类型。
> - **怎么看**：说明应先看哪些坐标轴、单位、图例、颜色、符号、分面、
>   参照线或空间方向，以及比较顺序。
> - **本文表征**：说明该图在本文中展示的变量、过程、假设、比较或结果，
>   以及它服务于哪一步论证。
> - **证据边界**：区分图题／正文明确说明的含义与从图面得到的有限推断；
>   不把视觉推断写成作者结论。
```

For a multi-panel figure, explain the panel roles and comparison logic rather
than treating it as one undifferentiated image. Choose only the reading cues
that exist in the figure: for maps, usually orientation, scale, symbols and
contours; for plots, axes, units, series and uncertainty marks; for conceptual
diagrams, nodes, arrows and process direction. Do not merely paraphrase the
caption, invent unreadable values, or extend the figure to the user's research
unless the source itself makes that connection. Use the same structure after
substantive tables, changing the title to `表格解读（阅读辅助）` and explaining
rows, columns, units, comparison baseline, and the table's role in the paper.

OS-temp contact sheets do not require the project writer lock because they do
not mutate the Vault. Acquire or retain the lock before writing project temp
sections, candidate images, formal `_images/`, records, indexes, manifests, or
logs. For a paper-specific visual repair, run focused translation verification,
image path/count/checksum checks, and manifest validation. Run the full test
suite only when shared pipeline code changes or the user explicitly requests it.

## Publish

After candidate verification, show translation and visual QA results and wait
for explicit publication or overwrite confirmation. Publish to the translation-date directory, then
update the literature record, generated literature index, event stream, and
append-only log as applicable. Re-run records, index, manifest, and formal
translation verification. Never commit automatically.

Before requesting publication confirmation, verify all of these invariants:

- the embedded figure numbers exactly equal the standalone-caption inventory;
- every embedded asset exists at formal resolution and is covered by the
  visual manifest/checksum review;
- no `原图见 PDF 图/表 N` fallback remains;
- every numbered figure has exactly one complete `图件解读（阅读辅助）` callout;
- every numbered table is readable and every substantive table has a bounded
  explanation.

These requirements apply to new translations and to an existing translation
when the user requests its repair. Do not silently retrofit unrelated reviewed
translations.

For the Deep Read branch, or whenever the record's `next_action` requires the
user to fill a Reading Note first, publication must create the missing Reading
Note from `00_System/Templates/tpl_reading_note.md` or report the existing note
path. Never overwrite an existing note. Synchronize `reading_note_status`,
`reading_note`, `reading_note_date`, and `last_updated` in the literature
record, then regenerate the literature index and dashboard. A publish handoff
is incomplete if it tells the user to fill a note but supplies no note path.
The new note must use the original prewrite structure: complete bibliographic
metadata; four basic questions covering the scientific question, methods and
experiments, tangible resources, and writing/argument structure; an empty
`问题` section reserved for the reader; then blank `原文摘录` and `思考` sections.
Do not prewrite paper-specific questions or answers for the user. Keep
`reading_depth: unread` and do not start Deep Read.

## Translation Completion Checkpoint

For the deep-ingest branch, publication does not authorize Deep Read. Set the
record's next action to “用户填写阅读笔记后启动/恢复 Deep Read”, report the Reading
Note path, and stop. Do not create or advance `deep_read_guard.py` until the
user explicitly says the note is ready or explicitly confirms note readiness when asking to start reading. A same-turn
request such as “摄入并深读” expresses the final goal, not permission to skip
this checkpoint.

## Required Frontmatter

```yaml
type: converted_translation
source_role: reading_aid
language: zh
translation_status: draft
translation_quality: acceptable
translation_date:
source_id:
translation_of:
authoritative_source:
authoritative_source_sha256:
```

## Handoff Packet

```yaml
paper_title:
source_id:
english_converted:
translation:
reading_note:
recommended_next_skill: deep-read
handoff_reason: translation_completed_reading_aid_only
handoff_ready: false
resume_when: user_confirms_reading_note_ready
write_permission: false
quality_flags:
```

## 量值与命题复核

verify 增加 --review-quantities --json，按 quantity_review 核对小数、负号、数量级、不等号、常用单位及百分比，复查变更、单位换写和 OCR。差异仅是待审信号，不等于翻译错误；有差异时不与 --promote-quality 同步晋级。页码、同义单位及拆行可误报。复核后仍按原发布门。逐项比对否定、可能性、适用范围、因果与相关、样本/分母、图例与参考文献；不得把没有矛盾信号当成语义等价。
