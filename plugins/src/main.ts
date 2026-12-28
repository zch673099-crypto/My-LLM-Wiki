import { addIcon, Plugin, type TAbstractFile, type TFile } from "obsidian";
import { HOVER, PLUGIN_NAME, VIEW_TYPE, WORKSPACE_VIEW } from "./constants";
import { resume } from "./model";
import { Navigator } from "./navigation";
import { Library } from "./store";
import type { Page } from "./types";
import { LiteratureDashboardView } from "./views/literatureDashboardView";
import { REVIEW, RevisionView } from "./views/revision";
import { AUTHOR, AuthorView } from "./views/author";
import { HISTORY, HistoryView } from "./views/history";

export default class LiteratureTrackerPlugin extends Plugin {
  private db!: Library;
  private timer?: number;

  override onload() {
    const { workspace, vault } = this.app;
    this.db = new Library(this.app);
    addIcon("wiki-pages", '<path d="M8 20 25 79 50 52 75 79 92 20 50 41Z" stroke="currentColor" stroke-width="7" stroke-linejoin="round" fill="none"/><circle cx="50" cy="41" r="8" fill="currentColor"/>');
    void this.db.preferences();
    this.registerView(REVIEW, leaf => new RevisionView(leaf, () => this.db.lang));
    this.registerView(AUTHOR, leaf => new AuthorView(leaf, () => this.db.lang));
    this.registerView(HISTORY, leaf => new HistoryView(leaf, () => this.db.lang));
    const open = (page?: Page) => void this.activateView(true, page);
    for (const view of [VIEW_TYPE, WORKSPACE_VIEW]) {
      this.registerView(view, leaf => new LiteratureDashboardView(leaf, this.db, view === WORKSPACE_VIEW, open));
    }
    this.registerHoverLinkSource(HOVER, { display: PLUGIN_NAME, defaultMod: true });
    this.addRibbonIcon("wiki-pages", PLUGIN_NAME, () => void this.activateView());
    this.addCommand({id: "open-desk", name: "科研工作台 / Open research desk", callback: () => open()});
    this.addCommand({id: "open-sidebar", name: "文献侧栏 / Literature sidebar", callback: () => void this.activateView()});
    this.addCommand({id: "open-projects", name: "研究项目 / Projects", callback: () => open("projects")});
    this.addCommand({id: "resume-reading", name: "复制恢复指令 / Copy resume prompt", callback: async () => {
      await this.db.refresh();
      const paper = this.db.records.filter(r => !!r.checkpoint && !r.warning)
        .sort((a, b) => (b.checkpoint?.updated_at ?? "").localeCompare(a.checkpoint?.updated_at ?? ""))[0];
      if (paper) await new Navigator(this.app, () => this.db.lang).copy(resume(paper));
      else open("home");
    }});
    const show = async (file: TFile) => {
      await this.activateView();
      const record = this.db.byPath.get(file.path)?.[0];
      const leaf = workspace.getLeavesOfType(VIEW_TYPE)[0];
      if (record && leaf?.view instanceof LiteratureDashboardView) leaf.view.select(record.source_id);
    };
    this.registerEvent(workspace.on("file-menu", (menu, file) => {
      if (this.db.byPath.has(file.path) || /^(03_Raw_Sources|04_Source_Notes|_meta\/literature_records)\//.test(file.path)) {
        menu.addItem(i => i.setTitle("文献详情 / Paper details").setIcon("book-open-check").onClick(() => show(file as TFile)));
      }
    }));
    this.registerEvent(workspace.on("file-open", file => this.db.follow(file)));
    workspace.onLayoutReady(() => this.db.follow(workspace.getActiveFile()));
    const changed = (file: TAbstractFile, old?: string) => {
      const paths = [file.path, old].filter((p): p is string => !!p && !p.includes("/reviews/改稿/") &&
        /^(?:_meta\/(?:literature_records|literature_index|reading_state|reading_events|project_snapshots)|30_Projects\/|07_Writing\/Manuscripts\/|04_Source_Notes\/Learning_Notes\/|(?:concepts|methods|questions|references|synthesis)\/)/.test(p));
      if (!paths.length) return;
      for (const leaf of workspace.getLeavesOfType(REVIEW)) {
        if (leaf.view instanceof RevisionView) leaf.view.invalidate(paths);
      }
      for (const path of paths) this.db.invalidate(path);
      window.clearTimeout(this.timer);
      this.timer = window.setTimeout(() => {
        if ([VIEW_TYPE, WORKSPACE_VIEW].some(t => workspace.getLeavesOfType(t).length)) void this.db.refresh();
      }, 140);
    };
    this.registerEvent(vault.on("rename", changed));
    this.registerEvent(vault.on("create", changed));
    this.registerEvent(vault.on("delete", changed));
    this.registerEvent(vault.on("modify", changed));
    this.register(() => window.clearTimeout(this.timer));
  }

  async activateView(center = false, page?: Page) {
    const { workspace } = this.app;
    const type = center ? WORKSPACE_VIEW : VIEW_TYPE;
    const existing = workspace.getLeavesOfType(type)[0];
    const leaf = existing ?? (center ? workspace.getLeaf("tab") : workspace.getRightLeaf(false));
    if (!leaf) return;
    if (!existing) await leaf.setViewState({ type, active: true });
    await leaf.loadIfDeferred?.();
    await workspace.revealLeaf(leaf);
    await this.db.refresh();
    if (page && leaf.view instanceof LiteratureDashboardView) leaf.view.go(page);
  }
}
