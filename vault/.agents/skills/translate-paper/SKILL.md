---
name: translate-paper
description: Lean LTC-style full-paper translation performed in the current Codex session. Use for 翻译, 全文翻译, translate, or translation repair. Plans and verifies mechanically, mirrors source order, preserves references, and lets Codex inspect uncertain figures directly without spawning Claude sessions.
---

# translate-paper

执行共享协议 `00_System/Protocols/translation.md`，按 `00_System/Protocols/workflow_registry.yml` 分派。

任何写操作服从 `AI_COLLABORATION.md` 的范围锁与用户授权；交接不是新增权限。

当前会话亲自执行翻译与视觉复核，用 `--translator codex`，不启动 Claude CLI 或子会话。
