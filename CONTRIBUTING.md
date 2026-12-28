# Build and contribute · 开发与贡献

Use a clean source checkout. Keep personal material and backups elsewhere. Prefer synthetic fixtures. Include the smallest test demonstrating a behavior change. Check both UI languages and offline behavior. Avoid unrelated formatting changes.

## Build from the release source

Use Node.js 24 and npm, Git and Python 3.10+ in a clean environment. Run in the source root. Use python -X utf8 on systems with legacy encodings. The dependency install requires a package registry. Once dependencies are present the build works locally.

```sh
python -m pip install -r vault/00_System/Environment/requirements-testing.txt
cd plugins
npm ci
npm run build
npm test
node scripts/check-offline.mjs --built
cd ..
python -m pytest vault/tests -q
python tools/build.py
python tools/smoke.py
python tools/release.py
```

The optional requirements-figures.txt adds the Matplotlib renderer and spreadsheet tests. Start with a clean environment for each optional conversion backend. To preview the local website, extract build/My-LLM-Wiki-Site.zip and open index.html or zh.html. Serve the extracted site as a unit. Standalone source HTML has no downloads until packaging. The source ZIP contains no installed dependencies.

## Working on a change

* Edit generic code in vault/00_System, adapters in vault/.agents and vault/.claude, or desktop source in plugins/src. Preserve the shared workflow registry. Test only with the dedicated fixtures.
* npm run test:ui in plugins builds an optional fixture in the source checkout's .claude/tmp/preview. It does not control a real Obsidian app.
* examples is an approved teaching overlay. tools/demo.py and plugins/tests/demo.mjs are authoring utilities. Regenerating state can change IDs and times. Review the resulting assets before replacing their reviewed digests in tools/example-allow.json.
* The release list in tools/release-files.json is a positive list of reviewed paths and SHA-256 values. The list excludes itself, generated outputs, machine state and installed packages. After review, update only the changed entries using the exact bytes of each file. Use LF endings. A new file needs an explicit entry. Never auto-enroll a directory from a user vault. Rebuild after any plugin source change. Package only in a clean checkout.
* Review the archives and SHA256SUMS, permissions and previous repository history before manually uploading. Keep the repository private until clearance. No release job pushes or switches visibility automatically.

## Native desktop acceptance

Open both release vaults separately in desktop Obsidian. Check that the demo resumes at §2, the third draft opens, two comments survive reopening and a clean Word export can be read. Check a fresh Starter with no AI account. Try a local-only preference and ensure it survives a restart. Test interruption, recovery and upgrade on disposable copies. Repeat on each supported OS before claiming compatibility.

## 中文说明

上面的命令从独立源码目录构建六个压缩包。源码、演示和个人工作库应分开维护。贡献时只提交合成用例，逐项审阅变动并更新对应的 SHA-256 清单。发布前需用真实桌面客户端进行批注恢复、导出和升级验收。

## 1.0.0

Edit tools/cases.json and run python tools/skills_docs.py for both languages. Audit all generated files. Update the example digest for changed examples only. Run the full release from a clean checkout. Unzip Site for offline use or hosting. Opening docs directly only previews the UI, without packaged downloads.

Roadmap · 近期计划

1. Native Obsidian review and Word export checks / 桌面验证。
2. Confirm both extensions with real sessions and document platform differences / 双端实际调用。
3. Cross-platform acceptance and user feedback / 跨平台测试与反馈。
