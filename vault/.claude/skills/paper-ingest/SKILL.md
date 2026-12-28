---
name: paper-ingest
description: >-
  Unified paper ingest entry point for the LLM Wiki. Routes retention, conversion and gated translation: Branch A (深度摄入: deep-read -> fine-grained Wiki
  -> audit notes writeback) or Branch B (快速摄入: method page + concept updates
  -> ingested). Writes Wiki only after explicit confirmation.
  Invoke when user says "ingest", "摄入", "导入论文", "摄入新论文".
  Full flow: 00_System/Protocols/unified_paper_workflow.md
user-invocable: true
disable-model-invocation: false
model: sonnet
---

# paper-ingest

执行共享协议 `00_System/Protocols/unified_paper_workflow.md`，按 `00_System/Protocols/workflow_registry.yml` 分派。

任何写操作服从 `AI_COLLABORATION.md` 的范围锁与用户授权；交接不是新增权限。
