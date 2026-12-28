# My LLM Wiki
**Start locally · 本地开始**

1. Open this folder in desktop Obsidian. Review and enable My LLM Wiki Literature Tracker under Community plugins. Use the command palette → Open research desk.
2. Settings → save your language and research interests. Skip this if you prefer.
3. Create a note in 01_Inbox. To explore without a model or an account, open the independent AI Demo release in a second vault.
4. For AI writing, use a separate folder outside any Git repository. Review AI_COLLABORATION.md. In a trusted Python environment install the core dependency with `python -m pip install -r 00_System/Environment/requirements-core.txt`. Run `python wiki.py doctor`, then `python wiki.py init --enable-local-git` only if you want a local Git repository. Open this folder in your chosen AI client. Ask "Register my first paper. Preview the plan and wait for confirmation."
5. Use `python wiki.py check` to verify the vault. Keep a private backup outside this folder.

## 三分钟入门

桌面 Obsidian 打开本目录 → 审查并启用社区插件 → 命令面板打开「科研工作台」。在设置页选择研究方向与语言。第一篇笔记可以直接放到 01_Inbox。体验精读与批注请另开 AI Demo 库。

启用 AI 写入前请按上方第 4 步检查环境。可用指令「登记第一篇论文，先展示计划」「恢复本篇精读」「提出知识连接建议」「规划论文大纲」。AI 服务可能将输入发送到提供方，请先确认材料授权。个人库不公开。保留独立备份。

[[index|Knowledge index]] · [[_meta/literature_dashboard|Library]] · [[30_Projects/项目总览|Projects]]

## First manuscript · 导入首稿

Put a plain Markdown manuscript beginning with a level-one title in 01_Inbox. Run `python wiki.py import 01_Inbox/paper.md --project study`. Check the source, sections and SHA-256. Repeat with `--confirm SHA256` using that digest to create a new workspace, then open Writing → Versions. Images and embedded assets need separate review.

将以一级标题开头的纯文本 Markdown 放入收件箱，先预览再带摘要确认。仅创建全新工作区，原件不变。导入基线只用于审稿，不代表科学结果已获授权。

## VS Code · Optional / 可选

Open this same folder in VS Code. Review the workspace, choose Codex or Claude Code from the extension recommendations and sign in separately. In a new local chat try the read-only prompt below. Check the project skill list using $ in Codex or / in Claude Code. No CLI is required for the offline tour.

用 VS Code 打开本页所在的库根目录，审查项目后任选 Codex 或 Claude Code 扩展并登录。用新会话尝试下方指令。独立命令行检测不能判断扩展是否正常。使用外部模型前确认材料许可，同时只让一个助手写入。

```text
Read the project instructions and list the nine local workflows. Point out missing dependencies. Do not edit or upload files.
```
```text
只读核对本库入口和九项技能，区分已发现的文件与实际可调用的功能。告诉我从哪里开始，不修改文件，不主动上传资料。
```

[9 skill examples · 九项技能案例](00_System/Protocols/skills-guide.md)
