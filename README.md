<img src="docs/assets/logo.png" width="74" alt="My LLM Wiki">

![MIT](docs/assets/badge-0.svg) ![Obsidian Desktop](docs/assets/badge-1.svg) ![Claude Code](docs/assets/badge-2.svg) ![Codex](docs/assets/badge-3.svg) ![9 Skills](docs/assets/badge-4.svg) ![Docs EN / ZH](docs/assets/badge-5.svg)

[Quick start](#start) · [Tour](#tour) · [Skills](#skills) · [AI setup](#setup)

[English](README.md) · [简体中文](README.zh-CN.md) · [Build guide](CONTRIBUTING.md) · [Privacy](SECURITY.md) · [MIT](LICENSE)

# My LLM Wiki

[Website](https://zch673099-crypto.github.io/My-LLM-Wiki/) · [Download v1.0.0](https://github.com/zch673099-crypto/My-LLM-Wiki/releases/tag/v1.0.0)

A local Obsidian workspace for reading papers, connecting evidence and reviewing manuscripts. Work with ordinary files. Add Codex or Claude Code when you choose.

![Find · Read · Connect · Verify · Write](docs/assets/research.png)

<a id="start"></a>

## Get started with 1.0.0

Choose the **AI-Demo** release to explore a worked example, or **Starter** for your own work. Extract Site and open index.html to choose a vault. Source users can [build the packages](CONTRIBUTING.md).

1. Verify SHA256SUMS against a trusted copy. Extract to a new, short path outside any other vault or Git tree. Retain hidden folders.
2. In desktop Obsidian open the folder containing START.md. Read the start page, inspect and enable My LLM Wiki Literature Tracker in Community plugins.
3. From the command palette select Open research desk. Choose a language and optionally save research interests. No Python, model or API key is required for exploring.

> 1.0.0 targets desktop Obsidian. Windows scripts and simulated plugin views have been exercised. Native client and other operating systems still need acceptance tests. Advanced workflows include Chinese controls.

![Research desk](docs/assets/home.png)

**Using the early template?** Back up your vault and extract Starter into a separate directory. Copy one note and check its links and attachments before moving more material in batches. Keep old settings, plugins, hidden directories and Git history in the original vault. Use Update only with compatible releases.

<a id="tour"></a>

## From LLMs to AI Agents

Does a search hit support a scientific claim? Resume the retrieval lesson at §2, follow the two reading routes, and annotate the third draft. The demo includes 12 public bibliographic entries, three bilingual exercises and four original teaching figures. Reading activity, measurements and comments are synthetic. Screenshots use the plugin in a browser test harness.

| Activity | What you can do |
| --- | --- |
| [Read](docs/assets/all.png) | Find a source, compare original and translation, resume a reading session. |
| [Connect](docs/assets/knowledge.png) | Connect concepts, methods, questions and source notes with explicit evidence. |
| [Research](docs/assets/projects.png) | Track questions, projects and optional read-only material bindings. |
| [Write](docs/assets/author.png) | Review versions, anchor comments, resolve edits and export to Word. |

<a id="skills"></a>

## Nine tasks, one workspace

Open the folder containing START.md in VS Code. Pick one client and sign in. Verify skills locally before sharing any text. [Codex](https://marketplace.visualstudio.com/items?itemName=openai.chatgpt) · [Claude Code](https://marketplace.visualstudio.com/items?itemName=anthropic.claude-code)

| Skill | Task | Expected result |
|---|---|---|
| [daily-papers](vault/00_System/Protocols/skills-guide.md) | Discover papers | Candidates or search plan |
| [literature-routing](vault/00_System/Protocols/skills-guide.md) | Plan a route | Reading order and prerequisites |
| [translate-paper](vault/00_System/Protocols/skills-guide.md) | Translate | Draft and terminology |
| [deep-read](vault/00_System/Protocols/skills-guide.md) | Resume reading | Explanation and question |
| [paper-note-audit](vault/00_System/Protocols/skills-guide.md) | Audit notes | Source and inference |
| [paper-ingest](vault/00_System/Protocols/skills-guide.md) | Plan Wiki links | Proposed links |
| [manuscript-authoring](vault/00_System/Protocols/skills-guide.md) | Review a draft | 5/6, 3/5, 3/6 and a comment |
| [wiki-lint](vault/00_System/Protocols/skills-guide.md) | Inspect the Wiki | Locations and evidence |
| [wiki-maintenance](vault/00_System/Protocols/skills-guide.md) | Review health | Prioritized maintenance report |

**[Copy example prompts](vault/00_System/Protocols/skills-guide.md)** · Codex `$deep-read` · Claude Code `/deep-read`

In AI-Demo compare the [six synthetic cases](examples/30_Projects/AgentLab/synthetic.csv) with draft 3. Five claims had a hit. Three were supported. Add a comment distinguishing 3/5 from 3/6.

<a id="setup"></a>

## Optional tools

In a dedicated Starter directory use Git, Python 3.10+ and a fresh Python environment. The Git option creates a local repository only. Review START.md and AI_COLLABORATION.md before authorizing agents.

```sh
python -m pip install -r 00_System/Environment/requirements-core.txt
python wiki.py doctor
python wiki.py init --enable-local-git
python wiki.py check
```

Open the vault root in your AI client. Try “Review this paper and propose three links. Wait before writing.” Use local access only for materials you may share with the selected provider. The two skill adapters use the same [nine workflows](vault/00_System/Protocols/workflow_registry.yml).

[![Read and annotate in Obsidian. In VS Code, Codex or Claude Code can use nine research skills and Python tools on the same local vault.](docs/assets/architecture.svg)](docs/assets/architecture.svg)

Icons from [Obsidian](https://obsidian.md/brand) and [VS Code](https://code.visualstudio.com/brand). Trademarks belong to their respective owners.

## Import and update

Place a plain UTF-8 Markdown manuscript under 01_Inbox with a # heading. Preview it using the first command. To create a new baseline, repeat with --confirm followed by the digest shown after reviewing the file. Keep images separate.

```sh
python wiki.py import 01_Inbox/paper.md --project study
python wiki.py upgrade ../My-LLM-Wiki-Update.zip --plan
python wiki.py upgrade ../My-LLM-Wiki-Update.zip --apply --sha256 TRUSTED_DIGEST
```

Before upgrading, close editors and stop agents. Back up the whole vault separately. Replace TRUSTED_DIGEST with a verified publisher checksum. Check planned conflicts first. The updater backs up changed files under .wiki-backup, retains removed paths and excludes user data. To restore, stop the application and restore the full backup into a fresh directory. The Plugin archive alone is for an existing compatible vault.

[Changelog](CHANGELOG.md) · [Third-party notices](THIRD-PARTY.txt) · [Start guide](vault/START.md)

Independent community project. The MIT license applies to project code and original examples. External publications and third-party software retain their own terms.


[Roadmap · 发展计划](CONTRIBUTING.md) · [Citation · 引用](CITATION.cff) · Maintainer [@poteto_zch](https://x.com/poteto_zch)
