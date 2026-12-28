---
name: wiki-maintenance
description: >-
  Schedule-independent maintenance orchestration for My_LLM_Wiki. Reads core
  context, runs/report-routes wiki-lint, checks manifest/source catalog/
  skill sync, and outputs a maintenance report. Does not repair by default.
user-invocable: true
disable-model-invocation: false
---

# wiki-maintenance

执行共享协议 `00_System/Protocols/wiki_maintenance.md`，按 `00_System/Protocols/workflow_registry.yml` 分派。

只读报告；不获取写锁或修改文件。
