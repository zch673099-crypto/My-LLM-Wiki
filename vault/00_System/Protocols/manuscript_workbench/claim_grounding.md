# Claim Grounding

## Identity Model

`source_id` remains the paper identity truth. Do not create a second evidence
registry. `CLM-*` identifies a proposed manuscript claim only.

Accepted evidence references:

```text
src_YYYY_author_venue_topic#§X.X
src_YYYY_author_venue_topic#Table X
wiki:methods/page.md#heading
project:Repository@40-char-commit:path/to/file.md#heading
```

`idea:` references and other writing materials may inform questions and prose
intent, but they cannot make a claim `ready`.

A project reference only supports background. Candidate pages, unverified
sources, reading aids, personal notes and registry mismatches are ineligible for
ready. Check original role and registered path, not a filename language suffix.
The mechanical check validates identity and locator syntax, not scientific
entailment. Reopen the original passage before accepting a claim.

## Claim Status

- `ready`: evidence and locator support the proposed strength.
- `needs_source`: no authoritative evidence yet.
- `needs_locator`: source exists, precise location is absent.
- `needs_revalidation`: a project source changed.
- `conflicting`: sources disagree or support different scopes.
- `project_context_only`: supports context/design, not scientific effectiveness.
- `blocked_result`: depends on unaccepted experiment or result.

## Draft Rule

Material claims use `<!-- claim: CLM-001 -->`. A paragraph may cite multiple
Claim IDs. The writing agent must preserve differences between paper evidence,
Wiki synthesis, project context, user hypotheses, and writing material.

When evidence is insufficient, write a visible TODO or standard placeholder.
Do not weaken provenance by converting a design intention into past-tense fact.

可用原文行号 #L35-L41，附转换文本指纹；具体核查见 evidence_and_citations。六列结构不变。研究结果的属性为 research_result，引用 result、figure/table 明确定位，遵循 result_acceptance。稿件准备、采纳和撤销之间不自动提升论断。
