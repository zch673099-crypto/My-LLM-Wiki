import { ItemView, Notice, type WorkspaceLeaf } from "obsidian";
import { DASHBOARD_PATH, PAGE_SIZE, VIEW_TYPE, WORKSPACE_VIEW } from "../constants";
import { context, editable, filterPapers, resume, stage, title, venue } from "../model";
import type { Library } from "../store";
import type { Page, Paper, PersonalField } from "../types";
import { summaryColor } from "./colorTags";
import { dailyPage } from "./dailyTimeline";
import { renderProgressRing } from "./progressRing";
import { button, fold, Panels } from "./research";
import { renderStatsView } from "./statsView";

const tabs: [Page, string, string][] = [
  ["home", "首页", "Home"], ["all", "文献", "Library"], ["knowledge", "知识", "Knowledge"],
  ["projects", "项目", "Projects"], ["writing", "写作", "Writing"], ["settings","设置","Settings"],
];
const libraryTabs: typeof tabs = [["daily", "日报", "Daily"], ["all", "全部", "All"], ["stats", "统计", "Stats"]];
const stages: Record<string, [string, string]> = {
  not_started: ["未开始", "Not started"], reading: ["阅读中", "Reading"], draft: ["已有译文", "Translated"],
  in_progress: ["正在精读", "Deep reading"], completed: ["已精读", "Deep read"],
  ingested: ["已写入 Wiki", "In Wiki"], review: ["需复核", "Review"],
  retain_only: ["仅保留", "Retained only"],
};

/** Both native leaves subscribe to one library. No detached root or background process. */
export class LiteratureDashboardView extends ItemView {
  private page: Page;
  private selection = "";
  private query = "";
  private filter = "";
  private offset = 0;
  private pinned = "";
  private panels: Panels;
  private off?: () => void;
  private generation = 0;

  constructor(leaf: WorkspaceLeaf, private db: Library, private center: boolean,
    private openCenter: (page?: Page) => void) {
    super(leaf);
    this.page = center ? "home" : "daily";
    this.panels = new Panels(db, p => center ? this.go(p) : openCenter(p), id => this.select(id));
  }

  override getViewType() { return this.center ? WORKSPACE_VIEW : VIEW_TYPE; }
  override getDisplayText() { return this.center ? this.t("科研工作台", "Research desk") : this.t("文献追踪", "Literature tracker"); }
  override getIcon() { return this.center ? "panels-top-left" : "book-open-check"; }

  override async onOpen() {
    this.contentEl.addClass("mlwlt-dashboard", this.center ? "mlwlt-center" : "mlwlt-side");
    this.off = this.db.listen(fileOnly => {
      if (fileOnly && (this.center || this.selection || this.pinned)) return;
      this.render();
    });
    this.register(this.off);
    this.render();
    await this.db.refresh();
  }

  override async onClose() {
    this.off?.();
    this.off = undefined;
    this.generation++;
  }

  private t(zh: string, en: string) { return this.panels.t(zh, en); }

  go(page: Page) {
    this.page = page;
    this.selection = "";
    this.offset = 0;
    this.render();
    this.contentEl.scrollTop = 0;
  }

  select(id: string) {
    this.selection = id;
    this.render();
    this.contentEl.scrollTop = 0;
  }

  private tabs(el: HTMLElement, items: typeof tabs, active: Page) {
    const row = el.createDiv("mlwlt-tab-bar");
    for (const [key, zh, en] of items) {
      const btn = button(row, this.t(zh, en), () => this.go(key),
        "mlwlt-tab-btn" + (key === active ? " mlwlt-tab-active" : ""));
      btn.setAttr("aria-pressed", String(key === active));
    }
  }

  private render() {
    const root = this.contentEl, db = this.db;
    const ticket = ++this.generation;
    const scroll = root.scrollTop;
    const focused = root.querySelector("input:focus") as HTMLInputElement | null;
    root.empty();
    const header = root.createDiv("mlwlt-header");
    if (this.center) header.createEl("h2", { text: this.getDisplayText() });
    else button(header, this.t("科研工作台 ↗", "Research desk ↗"), () => this.openCenter(), "mlwlt-title-btn");
    const right = header.createDiv("mlwlt-toolbar");
    button(right, db.lang === "zh" ? "EN" : "中文", () => {
      db.lang = db.lang === "zh" ? "en" : "zh";
      db.notify();
    });
    button(right, "↻", () => void db.refresh(true)).setAttr("aria-label", this.t("刷新", "Refresh"));
    if (db.historyIncomplete) root.createDiv("mlwlt-error").setText(this.t("记录已保存 · 历史不完整", "Saved · history incomplete"));
    if (db.warnings.length) root.createDiv("mlwlt-error").setText(this.t("数据需检查：", "Review data: ") + db.warnings.slice(0, 3).join(", "));
    if (db.stale) root.createDiv("mlwlt-muted").setText(this.t("索引待刷新 · 以正式记录为准", "Index stale · using records"));
    if (!db.ready) {
      this.panels.nav.link(root, this.t("文献进度", "Literature dashboard"), DASHBOARD_PATH);
      this.panels.nav.link(root, this.t("项目总览", "Projects"), "30_Projects/项目总览.md");
      return;
    }
    const library = libraryTabs.some(([id]) => id === this.page);
    if (this.center) this.tabs(root, tabs, library || this.selection ? "all" : this.page);
    const rec = db.byId.get(this.selection);
    const slot = root.createDiv("mlwlt-stack");
    const desk = db.desk;
    if (rec) {
      button(slot, this.t("← 返回", "← Back"), () => this.select(""));
      this.detail(slot, rec);
    } else if (library) {
      if (!this.center) this.follow(slot);
      this.tabs(slot, libraryTabs, this.page);
      const toolbar = slot.createDiv("mlwlt-toolbar");
      button(toolbar, this.t("复制 AI 上下文", "AI context"), () => void this.panels.nav.copy(context(this.filtered())));
      this.panels.nav.link(toolbar, this.t("文献进度", "Dashboard"), DASHBOARD_PATH);
      const body = slot.createDiv("mlwlt-tab-content");
      if (this.page === "stats") renderStatsView(body, db.records, db.lang);
      else if (this.page === "all") this.all(body);
      else this.daily(body);
    } else if (this.page === "settings") {
      const card=slot.createDiv("wiki-banner");
      card.createEl("h3",{text:this.t("本地偏好","Local preferences")});
      card.createEl("p",{text:this.t("用顶部按钮切换语言。输入研究方向或从本库记录中提取关键词，确认后保存。","Switch language above. Enter topics or suggest from local paper titles, then save.")});
      const field=card.createEl("input");
      field.value=db.interests;
      field.placeholder=this.t("研究方向","Research topics");
      field.setAttr("aria-label",field.placeholder);
      button(card,this.t("生成建议","Suggest"),()=>{
        const terms=new Map<string,number>();
        for(const r of db.records) for(const k of new Set(r.title.toLowerCase().match(/[a-z]{4,}|[\u4e00-\u9fa5]{2,6}/g)??[]))
          if(!["from","with","demo","using","through","based","into","their"].includes(k)) terms.set(k,(terms.get(k)??0)+1);
        const proposed=[...terms].sort((a,b)=>b[1]-a[1]).slice(0,5).map(e=>e[0]);
        if(proposed.length)field.value=proposed.join(", ");
        else new Notice(this.t("请先登记文献","Add a paper first"));
      });
      button(card,this.t("确认保存","Save locally"),()=>void db.preferences(field.value.trim()).then(()=>new Notice(this.t("已保存","Saved"))).catch(e=>new Notice(String(e))));
      this.panels.nav.link(slot,this.t("配置与隐私","Setup & privacy"),"START.md");
    } else if (this.page === "home") {
      if(db.app.vault.getFileByPath?.("START.md")) {
        const card=slot.createDiv("wiki-banner");
        const demo=db.records.some(p=>p.source_id.startsWith("demo_"));
        card.createEl("h3",{text:demo?"From LLMs to AI Agents":"My LLM Wiki"});
        card.createEl("p",{text:demo?this.t("教学演示 · 从检索到验证","Teaching vault · From retrieval to verification"):this.t("文献、知识与写作，保存在你的设备上。","Your reading, knowledge and writing in one local workspace.")});
        this.panels.nav.link(card,this.t("开始使用","Start here"),"START.md");
        button(card,this.t("偏好设置","Preferences"),()=>this.go("settings"));
      }
      this.panels.home(slot,desk);
    }
    else if (desk) {
      if (this.page === "knowledge") this.panels.knowledge(slot, desk);
      else if (this.page === "projects") {
        this.panels.nav.link(slot, this.t("项目总览", "All projects"), "30_Projects/项目总览.md");
        for (const p of desk.projects) this.panels.project(slot, p, desk);
      } else for (const p of desk.papers) this.panels.writing(slot, p);
    }
    const file = this.pinned || db.currentFile;
    if (!desk && (rec || !library || (!this.center && file && !db.byPath.has(file)))) {
      void db.ensureDesk().then(() => {
        if (ticket === this.generation && db.desk) this.render();
      }).catch(() => {
        if (ticket === this.generation) slot.createDiv("mlwlt-error").setText(this.t("项目数据未加载", "Project data unavailable"));
      });
    } else if (desk?.warnings.length) {
      slot.createDiv("mlwlt-error").setText(this.t("检查项目：", "Review project: ") + desk.warnings.join(", "));
    }
    if (focused && (this.page === "all" || this.page === "knowledge")) {
      const input = root.querySelector("input");
      input?.focus();
      input?.setSelectionRange(focused.selectionStart, focused.selectionEnd);
    }
    root.scrollTop = scroll;
  }

  private follow(slot: HTMLElement) {
    const path = this.pinned || this.db.currentFile;
    const related = this.db.byPath.get(path);
    const active = this.panels.active()[0];
    const box = slot.createDiv("mlwlt-context");
    const head = box.createDiv("mlwlt-toolbar");
    head.createSpan({text: path ? path.split("/").pop()!.replace(/\.md$/, "") : this.t("继续学习", "Resume")});
    if (path) button(head, this.pinned ? this.t("取消固定", "Unpin") : this.t("固定", "Pin"), () => {
      this.pinned = this.pinned ? "" : path;
      this.render();
    });
    if (path && this.db.desk && !related?.length) this.panels.context(box, path, this.db.desk);
    const records = related?.slice(0, 3) ?? (active && box.childElementCount === 1 ? [active] : []);
    for (const r of records) {
      button(box, title(r, this.db.lang), () => this.select(r.source_id), "mlwlt-title-btn");
      this.panels.checkpoint(box, r, this.db.desk);
      this.panels.files(box, r);
    }
    if (!path && !active) box.remove();
  }

  private filtered() {
    return filterPapers(this.db.records, this.db.words, this.query, this.filter);
  }

  private pager(el: HTMLElement, count: number, redraw: () => void) {
    const row = el.createDiv("mlwlt-pager");
    const move = (n: number) => {
      this.offset = Math.max(0, this.offset + n);
      redraw();
      this.contentEl.scrollTop = 0;
    };
    button(row, "‹", () => move(-PAGE_SIZE)).disabled = !this.offset;
    row.createSpan({ text: (count ? this.offset + 1 : 0) + "–" + Math.min(count, this.offset + PAGE_SIZE) + " / " + count });
    button(row, "›", () => move(PAGE_SIZE)).disabled = this.offset + PAGE_SIZE >= count;
  }

  private all(el: HTMLElement) {
    const controls = el.createDiv("mlwlt-search");
    const input = controls.createEl("input", { type: "search", placeholder: this.t("题名、作者、期刊或编号", "Title, author, venue or ID") });
    input.value = this.query;
    const select = controls.createEl("select");
    select.setAttr("aria-label", this.t("阅读阶段", "Stage"));
    select.createEl("option", { text: this.t("所有阶段", "All stages"), value: "" });
    for (const [key, pair] of Object.entries(stages)) select.createEl("option", { value: key, text: this.t(...pair) });
    select.value = this.filter;
    const list = el.createDiv("mlwlt-stack");
    const redraw = () => {
      list.empty();
      const filtered = this.filtered();
      if (this.offset >= filtered.length) this.offset = 0;
      this.pager(list, filtered.length, redraw);
      for (const rec of filtered.slice(this.offset, this.offset + PAGE_SIZE)) this.card(list, rec);
    };
    input.addEventListener("input", () => { this.query = input.value; this.offset = 0; redraw(); });
    select.addEventListener("change", () => { this.filter = select.value; this.offset = 0; redraw(); });
    redraw();
  }

  private daily(el: HTMLElement) {
    const { groups, total } = dailyPage(this.db.groups, this.offset, PAGE_SIZE);
    if (!groups.length) {
      el.createDiv("mlwlt-muted").setText(this.t("暂无活动", "No activity"));
      return;
    }
    this.pager(el, total, () => this.render());
    for (const { date, papers, stats } of groups) {
      const summary = [date, stats.total + this.t(" 篇", " papers"),
        stats.translated + this.t(" 已译", " translated"), stats.deepRead + this.t(" 精读", " deep"), stats.wiki + " Wiki"].join(" · ");
      fold(el, summary, b => { for (const rec of papers) this.card(b, rec); }, true);
    }
  }

  private card(el: HTMLElement, r: Paper) {
    const card = el.createDiv("mlwlt-card");
    const top = card.createDiv("mlwlt-card-top");
    renderProgressRing(top, r, 20);
    button(top, title(r, this.db.lang), () => this.select(r.source_id), "mlwlt-title-btn");
    const tags = card.createDiv("mlwlt-tags");
    tags.createSpan({ cls: "mlwlt-dot" }).style.backgroundColor = summaryColor(r);
    tags.createSpan({ cls: "mlwlt-state", text: this.t(...stages[stage(r)]!) });
    if (r.audit_status === "completed") tags.createSpan({ text: this.t("已审计", "Audited") });
    tags.createSpan({ text: venue(r) });
    this.panels.files(card, r);
  }

  private detail(el: HTMLElement, r: Paper) {
    const box = el.createDiv("mlwlt-block");
    box.createEl("h3", {text: title(r, this.db.lang)});
    box.createDiv("mlwlt-muted").setText(venue(r) + " · " + r.source_id);
    this.panels.checkpoint(box, r, this.db.desk);
    if (r.warning) box.createDiv("mlwlt-error").setText(this.t("只读 · 请核查 ", "Read only · check ") + r.warning);
    if (r.next_action && !r.checkpoint) box.createDiv().setText(r.next_action);
    this.panels.files(box, r, true);
    const details = box.createDiv("mlwlt-tags");
    for (const text of [
      this.t("转换 ", "Conversion ") + r.conversion_quality,
      this.t("翻译 ", "Translation ") + r.translation_status, "Deep Read " + r.deep_read_status,
      this.t("审计 ", "Audit ") + r.audit_status, "Wiki " + r.wiki_status,
    ]) details.createSpan({text, cls: "mlwlt-state"});
    if (!r.warning) {
      const row = box.createDiv("mlwlt-toolbar");
      for (const field of Object.keys(editable) as PersonalField[]) {
        const label = row.createEl("label", {text: field === "priority" ?
          this.t("优先级 ", "Priority ") : this.t("个人进度 ", "Personal reading ")});
        const select = label.createEl("select");
        for (const value of editable[field]) {
          const zh: Record<string, string> = {none: "无", low: "低", medium: "中", high: "高",
            unread: "未读", abstract: "摘要", skimmed: "浏览", methods: "方法", full: "全文"};
          select.createEl("option", { value, text: this.t(zh[value] ?? value, value) });
        }
        select.value = r[field];
        select.addEventListener("change", async () => {
          select.disabled = true;
          try {
            await this.db.edit(r, field, select.value);
          } catch {
            select.value = r[field];
            new Notice(this.t("未修改。请检查写锁、文件版本或并发更改。", "Not changed: check writer, version or conflict."));
            await this.db.refresh(true);
          } finally { select.disabled = false; }
        });
      }
    }
    const tools = box.createDiv("mlwlt-toolbar");
    button(tools, this.t("复制恢复指令", "Copy resume prompt"), () => void this.panels.nav.copy(resume(r)));
    button(tools, this.t("复制 AI 上下文", "Copy AI context"), () => void this.panels.nav.copy(context([r])));
    if (r.wiki_pages?.length) fold(box, this.t("关联知识", "Linked knowledge"), b => {
      for (const path of r.wiki_pages) this.panels.nav.link(b, path.split("/").pop()!.replace(/\.md$/, ""), path);
    });
    if (this.db.desk) this.panels.related(box, r, this.db.desk);
  }
}
