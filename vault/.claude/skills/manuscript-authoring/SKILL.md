---
name: manuscript-authoring
description: 论文写作平台：稿件讨论、撰写修订、作者批注讨论与整轮整改、证据与引文、检索台账、科学图表、项目只读核查、审稿投稿、汇报、研究设计反馈、论文对话存档与思想回顾。
user-invocable: true
disable-model-invocation: false
---

# manuscript-authoring

仅在用户给出的原句上讨论措辞、标点或语序，且不涉及事实、概念界定、论证强度、引用、数据或执行动作时，直接答一版建议；不查库、不写入。混合请求或不确定时走下述完整分派。

按 `00_System/Protocols/workflow_registry.yml` 的共享入口 `00_System/Protocols/manuscript_workbench/core_boundaries.md` 与同目录 `routes.yml` 分派。一次并行读取入口和路由表，再合并命中项，按条件补读。写入遵守 `AI_COLLABORATION.md` 范围锁与授权。仅独立「论文对话存档」或唯一稿件的「对话存档」可按 dialogue 协议提取本会话。不执行研究工程或其他客户端。
