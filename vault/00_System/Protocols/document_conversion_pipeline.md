# Document Conversion Pipeline

> Raw Source → Converted Markdown → H3 Quality Check → H4 Wiki Ingest
> This protocol documents the complete H2→H3→H4 workflow. H1 rules are in `CLAUDE.md`.

---

## H2: Format Conversion

### Input

- Raw PDF in `03_Raw_Sources/Papers/` (read-only, never modified)

### Tool Chain

1. **MarkItDown baseline** — fast (<30s), determines if PDF has a text layer
2. **Marker primary conversion** — slower but better for complex academic PDFs (tables, formulas, columns)
3. **Degradation**: if Marker fails (model download timeout, CLI not found), baseline is promoted to primary

### Script Entry

```bash
conda activate wiki-local
python 00_System/Scripts/convert_source_to_md.py \
  --input "03_Raw_Sources/Papers/xxx.pdf" \
  --language en \
  --source-role primary_evidence
```

### Output

- `03_Raw_Sources/Converted/Papers/{output_name}.md` — primary converted markdown
- `03_Raw_Sources/Converted/Papers/{output_name}_markitdown_baseline.md` — diagnostic baseline (temporary)
- `03_Raw_Sources/Converted/Papers/_marker_tmp/` — Marker raw output (temporary)

### Frontmatter Template

```yaml
---
type: converted_source
source_type: paper | book | article | manual | report | dataset
source_role: primary_evidence | reading_aid
original_file: 03_Raw_Sources/Papers/<filename>.pdf
original_hash: sha256:<hex>
converted_file: 03_Raw_Sources/Converted/Papers/<output_name>.md
converted_from: pdf
conversion_tool: markitdown | marker
conversion_tool_version:
conversion_date: YYYY-MM-DD
conversion_status: unchecked
conversion_quality:                # filled by H3.1, NOT by script
language: en | zh | mixed
coverage: full
notes:
---
```

### H2 Boundary

| Allowed | Prohibited |
|---------|------------|
| Read Raw Sources | Modify Raw Sources |
| Generate Converted Markdown | Create Source Notes |
| Add frontmatter (`unchecked`) | Write `conversion_quality` |
| Output H2 Report | Write Wiki pages |
| | Update index.md / log.md |
| | git add / commit |

---

## H3: Quality Check

### Checklist (10 items)

1. Paper title present
2. Authors and year visible
3. Abstract readable
4. Section headings (Introduction / Methods / Results / Discussion / Conclusion)
5. Methods section present
6. Conclusion present
7. References preserved
8. No significant garbled text
9. No severe two-column ordering errors
10. No missing figure captions (if figures are referenced)

### Quality Grades

| Grade | Definition | Action |
|-------|------------|--------|
| **A** | Structure complete, all sections readable | Proceed to H4a |
| **B** | Main text readable; tables/formulas/figures may be incomplete | Conservative Ingest; note limitations |
| **C** | Partial text only (abstract + few sections) | Do NOT Ingest; request supplementary text |
| **D** | Unusable (garbled, blank, severe column errors) | Re-convert with different tool |

H3 is **read-only**. It does not modify any files.

### H3.1: Update Frontmatter

After H3 quality check confirms A or B, update the converted markdown frontmatter:

| Grade | Update |
|-------|--------|
| A | `conversion_status: checked`, `conversion_quality: A` |
| B | `conversion_status: checked`, `conversion_quality: B`, `notes: "Main text readable; tables/formulas/figures may be incomplete."` |

This step ensures frontmatter reflects actual check results before git commit.

---

## H4: Wiki Ingest (Wiki-First)

### H4a: Ingest Plan — display plan first, write after confirmation

The `/paper-ingest` Skill auto-executes H4. Claude Code reads Converted MD → outputs Ingest Plan → waits for user confirmation → writes Wiki:

1. **Wiki page (primary output)** → `concepts/<concept>.md` for new foundational concepts, `methods/<method>.md` for new methods
2. Update `index.md` (Concepts/Methods table)
3. Append `log.md`
4. **Source Note (optional)** → ONLY when: (a) key quantitative data needs original-text cross-reference, (b) prompt templates need full archival, (c) user explicitly requests

### Output scope per paper
- New foundational concept → dedicated concept page
- New method → dedicated or updated method page
- Refinement of existing concept → update existing concept page
- Do NOT modify `30_Projects/` or `07_Writing/`

### Wiki-first rule
Per Karpathy's original LLM Wiki design: **Raw Sources → Wiki → Schema**. Source Note is NOT a required step — Wiki is the sole primary output.

---

## Key Rules

- Converted Markdown is a **derived layer**, not knowledge. Do NOT index it in `index.md`.
- Scripts may only write `conversion_status: unchecked`. `conversion_quality` is a human/Claude judgment (H3).
- Raw PDFs are source of truth. Converted files do not replace them.
- If Converted Markdown does not exist, request user to run `convert_source_to_md.py` first. Do not skip this step.
- Quality C (readable but fragmented): acceptable for Deep Read / learning material. Wiki claims derived from C-grade sources must be tagged `{prov:inferred}`.
- `original_hash` is computed by the conversion script (SHA-256 of raw PDF). `converted_hash` is tracked in `.manifest.json`, NOT in frontmatter (to avoid self-referential hash).
- Input from `03_Raw_Sources/Articles/` is allowed but emits a warning — PDFs should normally go to `Papers/`.
- Quality C or D: do NOT proceed to formal Ingest.

## See Also

- `CLAUDE.md` — Main LLM Wiki protocol (general Ingest/Query/Lint rules)
- `03_Raw_Sources/Converted/README.md` — Conversion layer specification
- `00_System/Scripts/README.md` — Script usage rules
- `00_System/Protocols/git_workflow.md` — Git boundaries and commit strategy
