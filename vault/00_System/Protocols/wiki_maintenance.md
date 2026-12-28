# Wiki Maintenance

Orchestrate existing deterministic checks and produce one maintenance report.
This skill is read-only unless the user separately confirms saving the report or
repairing an item.

## Workflow

1. Read `AGENTS.md`, `AI_COLLABORATION.md`, `CLAUDE.md`, `MEMORY.md`,
   `index.md`, and the recent append-only `log.md` entries.
2. Run or apply the `wiki_lint.md` ten-pass contract.
3. Check literature records, generated literature index, `.manifest.json`,
   source catalog freshness, and reading-manager state.
4. Run `wiki_health_history.py check`; treat its coverage exit code as WARN when
   structural checks otherwise pass.
5. Validate that `.claude/skills/` and `.agents/skills/` each expose the same
   workflow names registered by `00_System/Protocols/workflow_registry.yml` and that project documentation agrees.
6. Compare unresolved findings with the previous maintenance entry when one
   exists.
7. Include the read-only Git summary below, separately from Wiki quality.
8. Output PASS/WARN/FAIL, changes since the previous check, unresolved issues,
   and a prioritized repair sequence.

Do not scan retired directories, modify `MEMORY.md`, repair Wiki pages, delete
Inbox files, invent links, or write a report unless explicitly requested. Any
repair starts a separate scoped task and follows `AI_COLLABORATION.md`.

Use the project interpreter in 00_System/Scripts: reading_manager.py records validate,
reading_manager.py check, generate_literature_index.py --check, generate_manifest.py
--check, generate_source_catalog.py --check, validate_agent_skills.py --check,
wiki_health_history.py check. Only use local research_projects.py check and
manuscript_workspace.py reading-check for a selected registered project. No refresh.

## 稿件与成果的只读检查

按需运行 manuscript_workspace.py 的本库 check、evidence-check、reading-check，及 wiki_health_history.py 的 link-plan。区分知识库结构故障、定位问题、等待用户核验和正常占位；投稿不就绪不等于系统故障。不在维护中使用 --verify-inputs、读取研究源、重绘、改正文、恢复暂停、重写读者区域或部署插件。

## Git 轻量体检（只读）

在本库用 `git --no-optional-locks status --porcelain=v1 -z -uall`、`git log -1 --format=%cI`、`git branch --show-current`、`git diff --cached --name-status`、`git ls-files -ci --exclude-standard`；完整体检再用 `git fsck --full --strict --no-dangling --no-progress`。本地执行，禁止联网和隐式下载。按 UTF-8、NUL 分隔解析两列状态及重命名，不从压缩的目录计数推断文件数。

只在报告中给一行：Git 等级｜分支、距上次提交天数｜重要变更、未分类、异常删除、暂存数｜预计增量或未核算｜下一步。预算按 PROJECT_MANUAL.md §7.1；权限或数据不足标明缺口，不能把未知当零。不得输出私人正文、凭证或远端认证信息。

- PASS：完整性正常、无冲突，重要资产已保护或有明确安排。
- WARN：重要成果未跟踪、迁移待核、异常忽略或公开历史未复核。实质变更积压超过 7 天提醒，超过 30 天仍有重要成果则优先提醒；同一批不反复催促。
- FAIL：对象损坏、未合并冲突或确认敏感材料已暂存。阻止继续提交，报告原因，不自动恢复或清理。没有授权不暂存、提交或另存报告。
