import { type App, Notice, TFile, type WorkspaceLeaf } from "obsidian";
import { HOVER } from "./constants";
import { safePath } from "./model";
import type { Paper, Language } from "./types";

function normalize(text: string) {
  return text.trim().toLowerCase().replace(/^#+\s*|^§\s*/g, "").replace(/\s+/g, " ");
}

export function locate(text: string, anchor: string): number | undefined {
  const lines = text.split(/\r?\n/);
  const key = normalize(anchor);
  if (!key) return;
  const unique = (test: (line: string) => boolean) => {
    const matches = lines.flatMap((line, i) => test(line) ? [i] : []);
    return matches.length === 1 ? matches[0] : undefined;
  };
  const exact = unique(s => key.startsWith("^") ? s.endsWith(" " + key) :
    /^#{1,6}\s/.test(s) && normalize(s) === key);
  if (exact !== undefined) return exact;
  const line = /^L(\d+)(?:-L?\d+)?$/i.exec(key);
  if (line) {
    const n = Number(line[1]) - 1;
    return n >= 0 && n < lines.length ? n : undefined;
  }
  const matches = (s: string) => normalize(s) === key || normalize(s).startsWith(key + " ");
  const heading = unique(s => /^#{1,6}\s/.test(s) && matches(s));
  if (heading !== undefined) return heading;
  // A two-column conversion can leave the section title at the end of the
  // opposite column. Require a unique title-like pair, not an isolated number.
  if (/^\d{1,2}$/.test(key) && anchor.trim().startsWith("§")) {
    const part = (suffix: string) => new RegExp("(?:^|\\s)" + key + suffix +
      "\\s+[A-Z][A-Za-z &–-]{3,80}\\s*$");
    const section = part(""), first = part("\\.1");
    const candidates = lines.flatMap((s, i) => section.test(s) &&
      lines.slice(i + 1, i + 5).some(next => first.test(next)) ? [i] : []);
    if (candidates.length) return candidates.length === 1 ? candidates[0] : undefined;
  }
  const label = unique(matches);
  if (label !== undefined) return label;
  if (key.length >= 6) return unique(s => normalize(s).includes(key));
}

export type Pane = "tab" | "split" | "reuse";

export class Navigator {
  constructor(public app: App, private language: () => Language) {}

  private file(path: string) {
    if (!safePath(path) || !/\.(md|pdf|png|jpg|jpeg|webp)$/i.test(path)) return;
    const file = this.app.vault.getAbstractFileByPath(path);
    return file instanceof TFile ? file : undefined;
  }

  async open(path: string, anchor = "", where: Pane = "reuse") {
    const file = this.file(path);
    const zh = this.language() === "zh";
    if (!file) {
      new Notice((zh ? "文件缺失或格式不支持，未创建：" : "Unavailable; not created: ") + path);
      return;
    }
    const { workspace } = this.app;
    let existing: WorkspaceLeaf | undefined;
    workspace.iterateAllLeaves(leaf => {
      const state = leaf.getViewState();
      if (!existing && state.state?.file === file.path) existing = leaf;
    });
    const cached = this.app.metadataCache.getFileCache(file);
    let line: number | undefined;
    const page = file.extension === "pdf" && anchor.match(/^(?:page=|p\.?\s*)([1-9]\d*)$/i);
    if (anchor && file.extension === "md") {
      const headings = cached?.headings?.filter(h => normalize(h.heading) === normalize(anchor));
      if (headings?.length === 1) line = headings[0]?.position.start.line;
      if (anchor.startsWith("^")) line = cached?.blocks?.[anchor.slice(1)]?.position.start.line;
      if (line === undefined) line = locate(await this.app.vault.cachedRead(file), anchor);
    }
    if (anchor && !page && line === undefined) {
      new Notice((zh ? "定位未唯一匹配，仅打开文件：" : "No unique match; file only: ") + anchor);
    }
    const reading = file.path.endsWith("/reading/已确认稿.md");
    if (existing && where === "reuse") {
      if (reading && existing.getViewState().state?.mode !== "preview")
        await existing.setViewState({type: "markdown", state: {file: file.path, mode: "preview"}});
      await workspace.revealLeaf(existing);
      if (line !== undefined) existing.setEphemeralState({ line });
      if (page) existing.setEphemeralState({ subpath: "#page=" + page[1] });
      return existing;
    }
    const leaf = where === "split" ? workspace.getLeaf("split", "vertical") : workspace.getLeaf("tab");
    const eState = page ? { subpath: "#page=" + page[1] } : line !== undefined ? { line } : {};
    await leaf.openFile(file, { active: true, eState, ...(reading ? {state: {mode: "preview"}} : {}) });
    return leaf;
  }

  link(el: HTMLElement, label: string, path: string, anchor = "") {
    const a = el.createEl("a", { cls: "mlwlt-link internal-link", text: label });
    const linktext = path + (anchor ? "#" + anchor : "");
    a.setAttr("aria-label", linktext);
    a.setAttr("tabindex", "0");
    a.setAttr("role", "link");
    a.setAttr("data-href", linktext);
    a.addEventListener("click", e => {
      e.preventDefault();
      e.stopPropagation();
      void this.open(path, anchor, e.shiftKey ? "split" : e.metaKey || e.ctrlKey ? "tab" : "reuse");
    });
    a.addEventListener("keydown", e => { if (e.key === "Enter") a.click(); });
    a.addEventListener("mouseover", event => {
      if (this.file(path)) this.app.workspace.trigger("hover-link", {
        event, source: HOVER, hoverParent: a, targetEl: a, linktext, sourcePath: "",
      });
    });
    return a;
  }

  async compare(rec: Paper) {
    const files = [...new Set([rec.converted_file, rec.translation_file, rec.reading_note]
      .filter((p): p is string => !!p && !!this.file(p)))];
    if (files.length < 2) {
      new Notice(this.language() === "zh" ? "至少需要两份可用文件" : "Two available files required");
      return;
    }
    for (const [i, path] of files.entries()) {
      let opened = false;
      this.app.workspace.iterateAllLeaves(leaf => { if (leaf.getViewState().state?.file === path) opened = true; });
      const anchor = path === rec.reading_note ? "" : rec.checkpoint?.current_chapter ?? "";
      await this.open(path, anchor, !opened && i > 0 ? "split" : "reuse");
    }
  }

  async copy(text: string) {
    const zh = this.language() === "zh";
    try {
      await navigator.clipboard.writeText(text);
      new Notice(zh ? "已复制" : "Copied");
    } catch {
      new Notice(zh ? "复制失败，请检查剪贴板权限" : "Clipboard unavailable");
    }
  }
}
