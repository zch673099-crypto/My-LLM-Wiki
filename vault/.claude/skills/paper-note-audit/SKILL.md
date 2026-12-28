---
name: paper-note-audit
description: >-
  Post-reading comprehension auditor. Takes user's Reading Note, verifies
  each claim against the original-language Converted MD, identifies misunderstandings,
  overstatements, evidence gaps, and missing concepts. Outputs a structured
  Audit Report, saves it, and writes evidence-backed corrections to the Reading
  Note unless the user requests read-only audit. Invoke with "审计我的论文笔记",
  "检查我的阅读笔记", "阅读理解校正", "paper note audit", "note audit".
user-invocable: true
disable-model-invocation: false
---

# paper-note-audit

执行共享协议 `00_System/Protocols/paper_note_audit.md`，按 `00_System/Protocols/workflow_registry.yml` 分派。

任何写操作服从 `AI_COLLABORATION.md` 的范围锁与用户授权；交接不是新增权限。
