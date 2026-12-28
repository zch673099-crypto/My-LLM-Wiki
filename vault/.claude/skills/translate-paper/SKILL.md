---
name: translate-paper
description: >-
  Lean LTC-style full-paper translation. Claude Code translates in the main
  session by source blocks, then uses translate_verify.py for deterministic
  plan/assemble/verify checks. No headless Claude CLI, no paper_translate
  subpipeline. Invoke with "翻译", "全文翻译", "translate", "/translate-paper".
user-invocable: true
disable-model-invocation: false
---

# translate-paper

执行共享协议 `00_System/Protocols/translation.md`，按 `00_System/Protocols/workflow_registry.yml` 分派。

任何写操作服从 `AI_COLLABORATION.md` 的范围锁与用户授权；交接不是新增权限。

主会话翻译，用 `--translator claude-code`；不启子会话。未决图号、页图及裁图接触表可合并交用户复核。
