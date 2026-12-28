---
name: wiki-lint
description: >-
  Check concepts/methods/synthesis/references/questions structure health.
  10-pass check: index sync, broken links, link density, frontmatter,
  naming, evidence/confidence, translation misuse, skill docs, manifest,
  source catalog freshness. Report-only, never auto-fix.
user-invocable: true
disable-model-invocation: false
---

# wiki-lint

执行共享协议 `00_System/Protocols/wiki_lint.md`，按 `00_System/Protocols/workflow_registry.yml` 分派。

只读报告；不获取写锁或修改文件。
