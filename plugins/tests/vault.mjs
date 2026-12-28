/** Isolated in-memory vault. Importing this fixture never looks for the real vault. */
import { TFile, parseYaml } from "obsidian";

export const paper = (i) => ({
  type: "literature_progress", record_schema_version: 1, source_id: "src_" + i,
  _record_path: "_meta/literature_records/src_" + i + ".md",
  title: i ? "Evidence and calibration " + i : "Multivariate calibration",
  zh_title: i ? "模型诊断与独立证据 " + i : "多变量校准可能增加模拟流量的不确定性和模型异参同效性",
  venue: "Hydrology and Earth System Sciences", venue_tier: 1,
  authors: ["Reader", "Pool"], year: 2026, priority: "medium", reading_status: "unread",
  last_updated: "2026-01-01", reading_note_status: "present", conversion_status: "checked", conversion_quality: "B",
  translation_status: "draft", deep_read_status: i === 1 ? "completed" : "not_started",
  audit_status: i === 1 ? "completed" : "not_started", wiki_status: i === 1 ? "ingested" : "not_ingested",
  raw_file: "03_Raw_Sources/Papers/" + i + ".pdf",
  converted_file: "03_Raw_Sources/Converted/Papers/" + i + ".md",
  translation_file: "03_Raw_Sources/Converted/Translations/" + i + ".md",
  reading_note: "04_Source_Notes/Reading_Notes/示例阅读笔记-" + i + ".md", wiki_pages: ["concepts/Example.md"]
});

export function fixture(count = 49) {
  const records = Array.from({length: count}, (_, i) => paper(i));
  const events = Array.from({length: count * 3}, (_, i) => ({
    source_id: "src_" + (i % count), event: "translated",
    date: "2026-12-" + String(12 - Math.floor(i / count)).padStart(2, "0"),
  }));
  const files = new Map(), markdown = [], cache = new Map(), reads = [], writes = [];
  const put = (path, body, fm = null) => {
    const entry = new TFile(path);
    const raw = fm ? "---\n" + JSON.stringify(fm) + "\n---\n" + body : body;
    files.set(path, raw);
    if (path.endsWith(".md") || path.endsWith(".pdf")) {
      markdown.push(entry);
      cache.set(path, { frontmatter: fm });
    }
    return entry;
  };
  for (const r of records) {
    const {venue_tier, zh_title, ...fm} = r;
    put(r._record_path, "# Article\n", fm);
  }
  for (const r of records.slice(0, 3)) {
    put(r.converted_file, "Abstract\n2 Materials and methods\n3 Results\n");
    put(r.translation_file, "# 译文\n## 2 材料与方法\n");
    put(r.reading_note, "## 问题\n\n## 思考\n");
    put(r.raw_file, "");
  }
  put("_meta/literature_index.json", JSON.stringify({version: 1, total: count,
    generated_at: "2026-12-12", records, events}));
  put("_meta/reading_events.jsonl", events.map(e => JSON.stringify(e)).join("\n") + "\n");
  put("_meta/reading_state/src_0.json", JSON.stringify({
    schema_version: 1, source_id: "src_0", current_chapter: "§2", phase: "chapter_presented",
    awaiting_user: true, updated_at: "2026-12-12", parent_context: {
      project_id: "paper", line_id: "R1.L1", evidence_need: "更多观测是否一定降低不确定性？",
    },
  }));
  for (const [id, mode] of [["sample", "manual_readonly"], ["other", "paused"]]) {
    put("30_Projects/Registry/" + id + ".md", "# Card\n## 项目备注\n", {
      type: "research_project", research_project_id: id, title: id === "sample" ? "智能体证据复核 · 示例" : "独立项目 B",
      sync_mode: mode, status: "active", manuscripts: id === "sample" ? ["paper"] : [], source_bindings: ["Docs"],
    });
  }
  const folder = "07_Writing/Manuscripts/paper/";
  put(folder + "workspace.json", JSON.stringify({
    project_id: "paper", schema_version: 1, title: "竞争解释与独立验证", status: "outline_confirmed",
    source_bindings: { Docs: { status: "deferred_by_user" } }, results_authorized: false,
  }));
  put(folder + "project.md", "# Article");
  put(folder + "reading/已确认稿.md", "# Article\n\n## 1. Introduction\n\nAccepted only", {accepted_through: "1"});
  put(folder + "reviews/全稿优化讨论稿.md", "# Article\n\n## 1. Introduction\n\nAccepted too!");
  put(folder + "reviews/revision_annotations.json", "{}");
  put(folder + "outputs/manifest.json", JSON.stringify({
    schema_version: 1, project_id: "paper", figures: {"FIG-001": {}}, tables: {"TAB-001": {}},
    results: {"RES-001": {targets: ["draft/results.md"]}, "RES-002": {targets: ["../../private.md"]}},
  }));
  put(folder + "decisions.md", "## R001\n- level: result_scope\n- result_id: RES-001\n- status: accepted\n- scope_hash: " + "a".repeat(64));
  put(folder + "claim_map.md", "| CLM-001 | 可检验论断 | src_0#§2 | paper_evidence | needs_revalidation | Methods |\n");
  for (const [n, sid] of [["a", "src_1"], ["b", "src_0"], ["c", null]]) {
    put(folder + "literature/candidates/" + n + ".md",
      "# Test\n- 发现来源：[[project]]\n## 学术谱系\n- 前驱：[[a]]\n", { source_id: sid });
  }
  put(folder + "literature/routes/R1.md", "## 阅读顺序\n1. [[a|A]]\n2. [[b|B]]\n## 相关但非阻塞\n- [[c]]",
    {route_id: "R1.L1"});
  put(folder + "literature/routes/B1.md", "## 阅读顺序\n1. [[c|C]]", {route_id: "R1.L1.B1", parent_route_id: "R1.L1"});
  put("concepts/Example.md", "# Example");
  put("questions/独立证据足以区分机制吗.md", "test");
  const index = new Map(markdown.map(f => [f.path, f]));
  const listeners = new Map();
  const on = (type, fn) => { listeners.set(type, fn); return () => listeners.delete(type); };
  const read = async path => {
    reads.push(path);
    if (!files.has(path)) throw Error("missing: " + path);
    return files.get(path);
  };
  const leaves = [];
  const app = {
    views: {},
    workspace: {
      on, trigger() {}, onLayoutReady: fn => fn(), getActiveFile: () => null,
      iterateAllLeaves: fn => leaves.forEach(fn),
      getLeavesOfType: type => leaves.filter(l => l.type === type),
      revealLeaf: async leaf => { app.last = leaf; },
      getLeaf: type => makeLeaf(type), getRightLeaf: () => makeLeaf("right"),
    },
    metadataCache: {
      getCache: path => cache.get(path),
      getFileCache: file => cache.get(file.path),
      getFirstLinkpathDest: p => markdown.find(f => f.basename === p || f.path === p + ".md"),
    },
    vault: {
      on, getAbstractFileByPath: path => index.get(path),
      getMarkdownFiles: () => markdown.filter(f => f.extension === "md"),
      read: file => read(file.path), cachedRead: file => read(file.path),
      adapter: {
        read,
        stat: async path => files.has(path) ? {mtime: 0} : null,
        exists: async path => files.has(path) || path === "_meta/reading_state",
        list: async path => ({files: [...files.keys()].filter(k => k.startsWith(path + "/"))}),
        append: async (path, data) => { writes.push(path); files.set(path, files.get(path) + data); },
      },
    },
    fileManager: {
      processFrontMatter: async (file, update) => {
        const raw = await read(file.path);
        const [prefix, meta, ...body] = raw.split("---\n");
        const fm = parseYaml(meta);
        app.beforeChange?.(fm);
        update(fm);
        writes.push(file.path);
        cache.set(file.path, { frontmatter: fm });
        files.set(file.path, prefix + "---\n" + JSON.stringify(fm) + "\n---\n" + body.join("---\n"));
      },
    },
  };
  function makeLeaf(mode) {
    const leaf = {
      app, mode, state: {},
      setViewState: async state => {
        leaf.state = state;
        leaf.type = state.type;
        leaf.el = app.createPane?.(mode);
        leaf.view = app.views[state.type](leaf);
        await leaf.view.onOpen();
        if (state.state) await leaf.view.setState(state.state, {});
      },
      setEphemeralState: state => { leaf.ephemeral = state; },
      getViewState: () => leaf.state,
      openFile: async (file, options) => {
        leaf.state = { state: { file: file.path, ...options.state } };
        leaf.ephemeral = options.eState;
        listeners.get("file-open")?.(file);
      },
    };
    leaves.push(leaf);
    return leaf;
  }
  return { app, records, events, files, writes, reads, cache, listeners, leaves };
}
