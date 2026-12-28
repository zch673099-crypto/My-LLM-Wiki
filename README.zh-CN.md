<img src="docs/assets/logo.png" width="74" alt="My LLM Wiki">

![MIT](docs/assets/badge-0.svg) ![Obsidian Desktop](docs/assets/badge-1.svg) ![Claude Code](docs/assets/badge-2.svg) ![Codex](docs/assets/badge-3.svg) ![9 Skills](docs/assets/badge-4.svg) ![Docs EN / ZH](docs/assets/badge-5.svg)

[快速开始](#start) · [演示](#tour) · [九项技能](#skills) · [接入 AI](#setup)

[English](README.md) · [简体中文](README.zh-CN.md) · [构建指南](CONTRIBUTING.md) · [隐私](SECURITY.md) · [MIT](LICENSE)

# My LLM Wiki

[中文官网](https://zch673099-crypto.github.io/My-LLM-Wiki/zh.html) · [下载正式版](https://github.com/zch673099-crypto/My-LLM-Wiki/releases/tag/v1.0.0)

从文献阅读、知识积累到论文批注，工作都留在一个本地 Obsidian 库中。可按需接入 Codex 或 Claude Code。

![Find · Read · Connect · Verify · Write](docs/assets/research.png)

<a id="start"></a>

## 开始使用 1.0.0

先用 **AI-Demo** 探索完整练习，再用 **Starter** 保存自己的研究。解压 Site 后打开 zh.html，从「选择你的起点」下载。拿到源码也可[自行构建](CONTRIBUTING.md)。

1. 对照可信的 SHA256SUMS 核对文件。解压至其他知识库和 Git 工作树之外的短路径，保留隐藏目录。
2. 用桌面版 Obsidian 打开包含 START.md 的文件夹。先阅读引导，检查并启用随附的社区插件 My LLM Wiki Literature Tracker。
3. 在命令面板选择「科研工作台」，选择语言，按需保存研究兴趣。体验演示无需配置 Python、模型或密钥。

> 1.0.0 面向桌面 Obsidian。已测试 Windows 脚本与模拟插件视图，原生客户端和其他操作系统仍需验收。部分高级功能使用中文界面。

![Research desk](docs/assets/home-zh.png)

**早期模板用户** · 先备份旧库，在独立目录中解压 Starter。只复制一篇普通笔记，核对链接和附件后再分批迁移。保留旧库中的设置和历史记录，避免将旧版插件、隐藏目录或 Git 历史带入新库。Update 仅用于兼容的发行版。

<a id="tour"></a>

## 从大语言模型到智能体

检索到的材料足以支撑科学结论吗？从检索练习第 2 节继续，沿两条阅读路线追踪问题，再给第三稿留下批注。演示库包括 12 条公开论文书目、3 节双语练习和 4 幅原创教学图。阅读记录、数值和批注均为合成示例。截图来自插件的浏览器测试环境。

| 场景 | 可以做什么 |
| --- | --- |
| [阅读](docs/assets/all.png) | 查找文献、对照译文、恢复阅读停点。 |
| [知识](docs/assets/knowledge.png) | 连接概念、方法、问题和来源笔记，保留证据强度。 |
| [研究](docs/assets/projects.png) | 管理多项目和待核问题，按需绑定只读材料。 |
| [写作](docs/assets/author.png) | 对照稿件版本、锚定批注、确认修改并导出 Word。 |

<a id="skills"></a>

## 九项任务，一个工作台

在 VS Code 打开含 START.md 的目录。任选一个扩展并登录，先核对技能和资料授权。 [Codex](https://marketplace.visualstudio.com/items?itemName=openai.chatgpt) · [Claude Code](https://marketplace.visualstudio.com/items?itemName=anthropic.claude-code)

| Skill | 任务 | 预期输出 |
|---|---|---|
| [daily-papers](vault/00_System/Protocols/skills-guide.md) | 发现论文 | 候选清单或检索计划 |
| [literature-routing](vault/00_System/Protocols/skills-guide.md) | 安排路线 | 阅读顺序与先修概念 |
| [translate-paper](vault/00_System/Protocols/skills-guide.md) | 对照翻译 | 译文草案与术语表 |
| [deep-read](vault/00_System/Protocols/skills-guide.md) | 恢复精读 | 章节解释与思考题 |
| [paper-note-audit](vault/00_System/Protocols/skills-guide.md) | 核查笔记 | 原文与推断对照 |
| [paper-ingest](vault/00_System/Protocols/skills-guide.md) | 规划入库 | 待确认的连接方案 |
| [manuscript-authoring](vault/00_System/Protocols/skills-guide.md) | 审阅稿件 | 5/6、3/5、3/6 与批注建议 |
| [wiki-lint](vault/00_System/Protocols/skills-guide.md) | 检查知识库 | 问题位置和依据 |
| [wiki-maintenance](vault/00_System/Protocols/skills-guide.md) | 维护复盘 | 维护报告与处理顺序 |

**[复制双语指令](vault/00_System/Protocols/skills-guide.md)** · Codex `$deep-read` · Claude Code `/deep-read`

在 AI-Demo 对照[六条教学数据](examples/30_Projects/AgentLab/synthetic.csv)与第三稿。五条命中，三条得到支持。请给第三稿批注，区分命中后的 3/5 与总体的 3/6。

<a id="setup"></a>

## 可选工具

在独立空白库中使用 Git、Python 3.10 以上版本和单独的 Python 环境。下列 Git 选项仅在本地初始化仓库。授权智能体前请阅读 START.md 和 AI_COLLABORATION.md。

```sh
python -m pip install -r 00_System/Environment/requirements-core.txt
python wiki.py doctor
python wiki.py init --enable-local-git
python wiki.py check
```

在 AI 客户端中打开独立库根目录。可试用「核对这篇论文并提出三条链接建议，先不要写入」。向外部服务提供材料前先核准授权。两个客户端共用[九条工作流程](vault/00_System/Protocols/workflow_registry.yml)。

[![Obsidian 用于阅读与批注。VS Code 中的 Codex 或 Claude Code 可调用九项科研技能和 Python 工具。两端共用一个本地知识库。](docs/assets/architecture-zh.svg)](docs/assets/architecture-zh.svg)

图标来源：[Obsidian](https://obsidian.md/brand) · [VS Code](https://code.visualstudio.com/brand)。商标归各自权利人所有。

## 导入与升级

将带一级标题的 UTF-8 纯文本 Markdown 放入 01_Inbox。先用第一条命令预览，核对后在原命令末尾追加 --confirm 和显示的摘要，创建新基线。图片另行处理。

```sh
python wiki.py import 01_Inbox/paper.md --project study
python wiki.py upgrade ../My-LLM-Wiki-Update.zip --plan
python wiki.py upgrade ../My-LLM-Wiki-Update.zip --apply --sha256 TRUSTED_DIGEST
```

升级前关闭编辑器和智能体，独立备份全库。先看计划并处理冲突，以可信发布方的校验值替换 TRUSTED_DIGEST。升级会将变更前的系统文件备份至 .wiki-backup，保留已退出管理的旧文件，排除用户内容。需要恢复时，关闭应用，将完整备份恢复到新目录。插件单包仅供已有兼容库使用。

[Changelog](CHANGELOG.md) · [Third-party notices](THIRD-PARTY.txt) · [Start guide](vault/START.md)

独立社区项目。项目代码和原创示例采用 MIT 许可，外部出版物及第三方软件保留各自的许可条件。


[Roadmap · 发展计划](CONTRIBUTING.md) · [Citation · 引用](CITATION.cff) · Maintainer [@poteto_zch](https://x.com/poteto_zch)
