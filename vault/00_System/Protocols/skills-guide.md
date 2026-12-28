# VS Code · Skill guide / 技能演练

Open AI-Demo at START.md. Choose one client and copy a prompt. Results below are expected outputs. Skill access can depend on workspace trust, permissions and installed dependencies. For formal writes use a dedicated local Git root and follow AI_COLLABORATION.md.

请在 AI-Demo 库根目录任选一个客户端。结果是预期示例。只阅读示例无需模型，实际调用需登录，部分检查需 Python。正式入库另需原文、用户确认及工作锁。

## 发现论文 · Discover papers

Codex `$daily-papers` · Claude Code `/daily-papers`

```text
以 RAG 证据可靠性为主题，联网前询问我。离线时只给检索式和筛选标准。 只读，不改文件。
```

→ 候选清单或检索计划

```text
Find recent work on RAG evidence quality. Ask before searching online. Offline, suggest a query and criteria. Read only. Do not edit files.
```

→ Candidates or search plan


## 安排路线 · Plan a route

Codex `$literature-routing` · Claude Code `/literature-routing`

```text
比较 R1.L1 和 R1.L2，推荐先读哪条路线及原因。 只读，不改文件。
```

→ 阅读顺序与先修概念

```text
Compare R1.L1 and R1.L2 and explain which route to start with. Read only. Do not edit files.
```

→ Reading order and prerequisites


## 对照翻译 · Translate

Codex `$translate-paper` · Claude Code `/translate-paper`

```text
为 demo_lesson1 第 2 节拟一份中文译文，保留单位并指出已有译文的差异。 只读，不改文件。
```

→ 译文草案与术语表

```text
Draft a Chinese translation of demo_lesson1 §2, preserving units. Compare it to the reading aid. Read only. Do not edit files.
```

→ Draft and terminology


## 恢复精读 · Resume reading

Codex `$deep-read` · Claude Code `/deep-read`

```text
查看 demo_lesson1 的停点，说明第 2 节为什么需要电流数据，留一道问题后停止。 只读，不改文件。
```

→ 章节解释与思考题

```text
Inspect the stop in demo_lesson1. Explain why §2 needs current and stop after one question. Read only. Do not edit files.
```

→ Explanation and question


## 核查笔记 · Audit notes

Codex `$paper-note-audit` · Claude Code `/paper-note-audit`

```text
对照 demo_lesson1 英文材料和阅读笔记，区分原文与算例假设。 只读，不改文件。
```

→ 原文与推断对照

```text
Check the demo_lesson1 note against the English text. Separate claims from exercise assumptions. Read only. Do not edit files.
```

→ Source and inference


## 规划入库 · Plan Wiki links

Codex `$paper-ingest` · Claude Code `/paper-ingest`

```text
只拟定 RAG、Evidence 和 Verification 的链接方案，标出还缺的原文证据，教学数据不得作为论文证据。 只读，不改文件。
```

→ 待确认的连接方案

```text
Propose links among RAG, Evidence and Verification. Flag missing primary evidence. Exclude teaching data from research claims. Read only. Do not edit files.
```

→ Proposed links


## 审阅稿件 · Review a draft

Codex `$manuscript-authoring` · Claude Code `/manuscript-authoring`

```text
用 AgentLab 的 synthetic.csv 核对 agent-lab 第三稿，分别计算命中、命中后支持和总体支持比例，建议一条批注。 只读，不改文件。
```

→ 5/6、3/5、3/6 与批注建议

```text
Check draft 3 of agent-lab against AgentLab synthetic.csv. Calculate retrieval, conditional support and overall support. Suggest a comment. Read only. Do not edit files.
```

→ 5/6, 3/5, 3/6 and a comment


## 检查知识库 · Inspect the Wiki

Codex `$wiki-lint` · Claude Code `/wiki-lint`

```text
检查索引、链接与证据标记，按优先级报告，未执行项单列。 只读，不改文件。
```

→ 问题位置和依据

```text
Check the index, links and evidence labels. Rank issues and list skipped checks. Read only. Do not edit files.
```

→ Locations and evidence


## 维护复盘 · Review health

Codex `$wiki-maintenance` · Claude Code `/wiki-maintenance`

```text
核查文献记录、索引和双端技能的一致性，只报告需要处理的问题及建议。 只读，不改文件。
```

→ 维护报告与处理顺序

```text
Check records, index freshness and skill parity. Report only issues and suggested actions. Read only. Do not edit files.
```

→ Prioritized maintenance report

