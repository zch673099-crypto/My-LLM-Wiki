import { type App, ItemView, type WorkspaceLeaf, type ViewStateResult } from "obsidian";
import { safePath } from "../model";

export const REVIEW = "mlwlt-revision";
const files = ["reading/已确认稿.md", "reviews/全稿优化讨论稿.md", "bibliography.md", "reviews/revision_annotations.json"];
type Change = [number, number, number, number];
type Row = {
  section: string; old: number[]; new: number[]; kind?: string;
  heading?: boolean; edits?: Change[]; start?: number; note?: number; ref?: number;
};
type Report = {version: number; sources: string[]; rows: Row[]; notes: Record<string, [string, string][]>};

async function sha(s: string) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, "0")).join("");
}

export async function openRevision(app: App, dir: string) {
  const ws = app.workspace;
  const leaf = ws.getLeavesOfType(REVIEW).find(l => l.getViewState().state?.dir === dir) ?? ws.getLeaf("tab");
  await leaf.setViewState({type: REVIEW, state: {dir}, active: true});
  await ws.revealLeaf(leaf);
}

function readLines(lines: string[], indices: number[]) {
  return indices.map(i => {
    if (!Number.isInteger(i) || lines[i] === undefined) throw Error();
    return lines[i];
  }).join("\n");
}

export class RevisionView extends ItemView {
  private dir = "";
  private epoch = 0;
  constructor(leaf: WorkspaceLeaf, private language: () => string) { super(leaf); }
  private t(zh: string, en: string) { return this.language() === "zh" ? zh : en; }
  override getViewType() { return REVIEW; }
  override getDisplayText() { return this.t("查看修改", "Review changes"); }
  override getIcon() { return "file-diff"; }
  override getState() { return {dir: this.dir}; }
  override async setState(state: Record<string, unknown>, result: ViewStateResult) {
    await super.setState(state, result);
    const dir = state.dir;
    if (!safePath(dir) || !/^07_Writing\/Manuscripts\/[^/]+$/.test(dir)) return this.stale();
    this.dir = dir;
    await this.refresh();
  }
  invalidate(paths: string[]) {
    if (files.some(f => paths.includes(this.dir + "/" + f))) void this.refresh();
  }
  private stale() {
    this.contentEl.empty();
    this.contentEl.createDiv({cls: "mlwlt-error", text: this.t("版本不匹配或批注缺失，请在写作平台重新生成批注。", "Missing or stale review. Regenerate annotations.")});
  }
  private async refresh() {
    const ticket = ++this.epoch;
    this.contentEl.empty();
    try {
      const texts = await Promise.all(files.map(async file => {
        const path = this.dir + "/" + file;
        if (file === "bibliography.md" && !await this.app.vault.adapter.exists(path)) return "";
        return (await this.app.vault.adapter.read(path)).replace(/\r\n/g, "\n");
      }));
      const report: Report = JSON.parse(texts[3]!);
      const hashes = await Promise.all(texts.slice(0, 3).map(sha));
      if (ticket !== this.epoch) return;
      if (report.version !== 1 || hashes.some((h, i) => h !== report.sources[i])) throw Error();
      this.draw(report, texts[0]!.split("\n"), texts[1]!.split("\n"), texts[2]!.split("\n"));
    } catch { if (ticket === this.epoch) this.stale(); }
  }

  private draw(data: Report, before: string[], after: string[], bibliography: string[]) {
    const root = this.contentEl;
    root.addClass("mlwlt-revision");
    const t = this.t.bind(this);
    const bar = root.createDiv("mlwlt-revbar");
    bar.createEl("strong", {text: t("待审稿", "Proposal")});
    const toc = bar.createEl("select");
    toc.setAttr("aria-label", t("目录", "Contents"));
    const prev = bar.createEl("button", {text: "‹"});
    prev.setAttr("aria-label", t("上一处", "Previous"));
    const counter = bar.createSpan();
    const next = bar.createEl("button", {text: "›"});
    next.setAttr("aria-label", t("下一处", "Next"));
    const toggle = bar.createEl("button");
    const layout = root.createDiv("mlwlt-revbody");
    const paper = layout.createDiv("mlwlt-paper");
    const aside = layout.createDiv("mlwlt-revnote");
    const anchors: HTMLElement[] = [];
    const changes: {mark: HTMLElement; old: string; revised: string; category: string; why: string; action: string; section: string;
      context: [string, string, string, string]}[] = [];
    const counts = new Map<string, number>();
    for (const r of data.rows) counts.set(r.section, (counts.get(r.section) ?? 0) + (r.edits?.length ?? 0));
    let current = -1;
    const go = (index: number, jump = true) => {
      const change = changes[index];
      if (!change) return;
      changes[current]?.mark.classList.remove("is-current");
      current = index;
      const {mark, old, revised, category, why, action, section} = change;
      mark.addClass("is-current");
      if (jump) mark.scrollIntoView({block: "center"});
      counter.setText((index + 1) + " / " + changes.length);
      prev.disabled = index === 0;
      next.disabled = index === changes.length - 1;
      aside.empty();
      const tag = "#" + String(index+1).padStart(3, "0");
      const link = aside.createEl("button", {text: tag + " · §" + section + " · " + action});
      link.onclick = () => mark.scrollIntoView({block: "center"});
      aside.createEl("strong", {text: category});
      if (["概念与科学表述","证据与引用"].includes(category) || /[0-9%±=≠$]|不|未|可能|证明|显著/.test(old + revised))
        aside.createSpan({cls: "mlwlt-caution", text: t("需重点核对", "Check carefully")});
      aside.createEl("p", {text: why});
      const [left, right, start, end] = change.context;
      for (const [label, value, prefix, suffix] of [[t("原文", "Original"), old, left, right], [t("改为", "Proposed"), revised, start, end]] as const) {
        aside.createDiv({cls: "mlwlt-muted", text: label});
        const snippet = aside.createDiv("mlwlt-excerpt");
        snippet.append(prefix);
        snippet.createEl("mark", {text: value === "" ? (prefix || suffix ? "│" : "—") :
          value.replace(/\n/g, "↵\n").replace(/^ +| +$/g, s => "␣".repeat(s.length))});
        snippet.append(suffix);
      }
      aside.scrollTop = 0;
    };
    for (const row of data.rows) {
      const old = readLines(before, row.old);
      const revised = row.ref !== undefined ? readLines(bibliography, [row.ref]).replace(/^<!-- cite: [\d.,]+ --> /, "") :
        row.new.length || row.edits ? readLines(after, row.new) : old;
      const heading = row.heading ? /^(#{1,3}) /.exec(revised) : null;
      const el = paper.createEl(heading ? (["p","h1","h2","h3"] as const)[heading[1]!.length]! : "p");
      if (heading) {
        const count = counts.get(row.section);
        toc.createEl("option", {text: revised.slice(heading[0].length) + (count ? " · " + count : "")});
        anchors.push(el);
      }
      if (!row.edits) {
        const text = revised.slice(heading?.[0].length ?? 0);
        const ref = row.section === "References" && /^(.*?)\[([^\]]+)\]\((https:\/\/[^ ]+)\)(.*)$/.exec(text);
        if (ref) {
          el.append(ref[1]!);
          const a = el.createEl("a", {text: ref[2]});
          a.href = ref[3]!;
          a.rel = "noreferrer";
          el.append(ref[4]!);
        } else el.setText(text);
        continue;
      }
      const [category, why] = data.notes[row.section]![row.note!]!;
      const a = Array.from(old), b = Array.from(revised);
      let i = 0, j = 0;
      if (row.start !== changes.length + 1) throw Error();
      if (!row.new.length && row.ref === undefined) el.addClass("mlwlt-removed");
      for (const [l, h, u, v] of row.edits) {
        const idx = changes.length;
        if (i > l || j > u || h < l || v < u || h > a.length || v > b.length ||
            a.slice(i, l).join("") !== b.slice(j, u).join("")) throw Error();
        el.append(b.slice(Math.max(j, heading?.[0].length ?? 0), u).join(""));
        const mark = el.createSpan("mlwlt-edit");
        const from = a.slice(l,h).join(""), to = b.slice(u,v).join("");
        const action = row.kind || (from && to ? t("替换","Replace") : from ? t("删除","Delete") : t("新增","Insert"));
        if (row.kind?.startsWith("移动")) mark.addClass("mlwlt-moved");
        if (row.kind) mark.createSpan({cls:"mlwlt-kind",text:row.kind});
        if (from && !row.kind?.startsWith("移动")) {
          mark.createEl("del", {text: from.length > 14 ? t("删","−") + Array.from(from).length : from});
        }
        if (to) {
          const ref = row.ref !== undefined && /^(.*?)\[([^\]]+)\]\((https:\/\/[^ ]+)\)(.*)$/.exec(to);
          const ins = mark.createEl("ins");
          if (ref) {
            ins.append(ref[1]!);
            const link = ins.createEl("a", {text:ref[2]});
            link.href = ref[3]!;
            link.rel = "noreferrer";
            ins.append(ref[4]!);
          } else ins.setText(to);
        }
        mark.tabIndex = 0;
        mark.setAttr("role", "button");
        mark.title = "#" + (idx+1) + " · " + action;
        mark.setAttr("aria-label", mark.title);
        mark.onclick = () => { if (!layout.classList.contains("is-clean")) go(idx, false); };
        mark.onkeydown = e => {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(idx); }
        };
        changes.push({mark, old:from, revised:to, category, why, action, section:row.section,
          context:[a.slice(Math.max(0,l-18),l).join(""), a.slice(h,h+18).join(""),
            b.slice(Math.max(0,u-18),u).join(""), b.slice(v,v+18).join("")]});
        i = h; j = v;
      }
      if (a.slice(i).join("") !== b.slice(j).join("")) throw Error();
      el.append(b.slice(j).join(""));
    }
    toc.onchange = () => anchors[toc.selectedIndex]?.scrollIntoView({block: "start"});
    prev.onclick = () => go(current - 1);
    next.onclick = () => go(current + 1);
    function show(clean: boolean) {
      const top = paper.getBoundingClientRect().top;
      const anchor = Array.from(paper.children).find(e => !e.classList.contains("mlwlt-removed") && e.getBoundingClientRect().bottom > top);
      const y = anchor?.getBoundingClientRect().top ?? top;
      layout.classList.toggle("is-clean", clean);
      if (anchor) paper.scrollTop += anchor.getBoundingClientRect().top - y;
      toggle.setText(clean ? t("显示修改标记","Show changes") : t("隐藏修改标记","Hide changes"));
      for (const el of [prev,next,counter]) el.hidden = clean;
      for (const {mark} of changes) mark.tabIndex = clean ? -1 : 0;
    }
    show(false);
    toggle.onclick = () => show(!layout.classList.contains("is-clean"));
    if (changes.length) go(0, false);
    else {
      show(true);
      toggle.disabled = true;
      toggle.setText(t("无修改", "No changes"));
    }
  }
}
