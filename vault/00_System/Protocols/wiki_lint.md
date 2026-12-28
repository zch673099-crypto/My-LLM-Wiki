# wiki-lint — 10-Pass Health Check

## 适用场景

检查 `concepts/` `methods/` `synthesis/` `references/` `questions/` 结构健康度。

## 触发条件

- 周维护中自动调用
- 用户说"检查 Wiki""wiki health""知识库健康检查""lint"

## 10-Pass 检查

### Pass 1: index 同步
1. 检查 `index.md` 与 `concepts/` `methods/` `synthesis/` 实际文件同步
2. `references/` 与 `questions/` 可统计报告，但不强制进入 `index.md`
3. 输出：缺失、冗余、计数不一致项

### Pass 2: 断链
1. 检查所有 `[[wikilinks]]` 是否指向存在的 Wiki 页面或合法别名
2. 中文链接检查必须使用 UTF-8 读取，避免 PowerShell 默认编码导致误报
3. 输出：文件、行号、断链或歧义目标；解析别名、标题及块锚点

### Pass 3: 入站/出站链接密度
1. 检查每个 Concept / Method / Synthesis 页是否有 >= 2 个出链
2. 检查每个 Wiki 页是否有 ≥1 个实质入链（尤其 Method）
3. 输出：低链接密度页、无入链 Method

### Pass 4: Frontmatter
1. 检查必填字段：type, status, source, tags
2. 检查可选字段：evidence_strength（Claims 页必填）
3. 检查命名规范一致性
4. 输出：缺失字段列表

### Pass 5: 命名规范
1. Concepts: 中文或英文标题，无特殊字符
2. Methods: 中文或英文标题
3. Claims: 清晰的主张式标题
4. 输出：不规范命名列表

### Pass 6: evidence/confidence
1. 检查 Claims 页中是否有同一主张被多个来源重复但未交叉验证
2. 检查是否存在过度依赖单一来源的主张
3. 检查 Claims 页的 confidence 字段完整性
4. 检查是否有 `confidence: unverified` 的主张被其他页当作确定事实引用
5. 输出：证据与置信度问题

### Pass 7: translation misuse
1. 检查 Wiki 页面是否把 `source_role: reading_aid` 翻译文件作为 primary evidence
2. 检查中文翻译是否进入 `index.md`
3. 输出：translation misuse 列表

### Pass 8: skill 文档同步
1. 检查 `.claude/skills/` 与 `.agents/skills/` 是否各有同名的 `workflow_registry.yml` 登记的工作流
2. 检查 `validate_agent_skills.py --check` 的最新结果；在 wiki-maintenance 中运行该脚本，检查 Codex metadata、确认门和协作协议
3. 检查 `CLAUDE.md`、`AGENTS.md`、`.skills/README.md`、`PROJECT_MANUAL.md`、`user_manual.md` 是否记录 `workflow_registry.yml` 登记的共享工作流及双入口路径
4. 输出：缺失 Skill、agent 间契约漂移、文档漂移项

### Pass 9: manifest check
1. 检查 `.manifest.json` 是否存在
2. 建议运行 `conda run -n wiki-local python 00_System/Scripts/generate_manifest.py --check`
3. 输出：缺失、stale、raw_file_status 问题

### Pass 10: source catalog freshness
1. 检查 `_meta/source_registry.yml` 是否与近期 Converted 文件明显脱节
2. 检查 catalog views 是否需要刷新
3. 输出：source catalog freshness 警告

### Optional: 矛盾标记 (Contradiction Detection)
1. 检查不同 Claims 页之间是否有相互矛盾的主张
2. 检查 Concepts 页中是否有与 Claims 页不一致的陈述
3. 输出：矛盾对列表；不得自动写入 index.md

来源链接覆盖率 <80% 或精确定位覆盖率 <25% 时提示 WARN，不把中文原文的文件后缀作为译文证据。

## 输出

健康检查报告，分为 PASS / WARN / FAIL 三级：

```
## Wiki Lint Report

### PASS (无问题)
- Pass 1: index 同步
- Pass 2: 无断链
- Pass 5: 命名规范一致

### WARN (建议修复)
- Pass 8: 1 处文档统计漂移
- Pass 10: source catalog 可能需要刷新

### FAIL (需修复)
- Pass 4: 1 个 Claims 页缺失 evidence_strength
- Pass 7: 发现 translation misuse
```

## 禁止事项

- 不得自动添加链接"修复"孤立笔记
- 不得自动创建文件"修复"断链
- 不得自动补充 frontmatter
- 不得自动修改矛盾标记
- 不得批量修改

## 用户确认

- 报告本身不需要确认
- 如需修复，逐项确认后执行

## 完成标准

10-Pass 全部完成，报告已输出，WARN/FAIL 项清晰标注。

## Git 提醒

纯报告不涉及写入时不需提醒。如需修复写入，提醒用户：**"请用 `git diff` 检查本次修改。"**

## 证据与关联的诊断分级

同名 PDF 与 Markdown 双链只生成 link-plan 建议，文献先后未获原文证实时维持待核。原始中文按 source_role 与登记路径判定，不能靠语言后缀。稿件输出、候补、派生页和图表配方不进入核心索引。分别报告断链、歧义、定位不足与语义待核，禁止自动改页。
