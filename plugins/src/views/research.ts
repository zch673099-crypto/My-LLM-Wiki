import { DASHBOARD_PATH, PAGE_SIZE } from "../constants";
import { resume, title } from "../model";
import { Navigator } from "../navigation";
import { openAuthor } from "./author";
import { openHistory } from "./history";
import type { Desk, Link, Manuscript, Project } from "../projects";
import type { Library } from "../store";
import type { Page, Paper } from "../types";

export function button(el: HTMLElement, label: string, action: () => void, cls = "mlwlt-action") {
  const item = el.createEl("button", { text: label, cls });
  item.addEventListener("click", action);
  return item;
}

export function fold(el: HTMLElement, label: string, render: (body: HTMLElement) => void, open = false) {
  const detail = el.createEl("details", { cls: "mlwlt-fold" });
  detail.createEl("summary", { text: label });
  const body = detail.createDiv("mlwlt-stack");
  if (open) { detail.open = true; render(body); }
  else detail.addEventListener("toggle", () => { if (detail.open && !body.childElementCount) render(body); });
  return detail;
}

export class Panels {
  nav: Navigator;
  private knowledgeQuery = "";
  constructor(public db: Library, public go: (page: Page) => void, public select: (id: string) => void) {
    this.nav = new Navigator(db.app, () => db.lang);
  }

  t(zh: string, en: string) { return this.db.lang === "zh" ? zh : en; }
  links(el: HTMLElement, items: Link[]) {
    for (const item of items) this.nav.link(el, item.label, item.path);
  }

  active() {
    return this.db.records.filter(r => r.checkpoint && !r.warning)
      .sort((a, b) => (b.checkpoint?.updated_at ?? "").localeCompare(a.checkpoint?.updated_at ?? ""));
  }

  files(el: HTMLElement, r: Paper, detailed = false) {
    const row = el.createDiv("mlwlt-toolbar");
    const options: [string, string | null | undefined][] = [
      [this.t("原件", "Raw"), r.raw_file], [this.t("原文", "Text"), r.converted_file],
      [this.t("译文", "Translation"), r.translation_file], [this.t("笔记", "Note"), r.reading_note],
    ];
    if (detailed) options.push([this.t("证据页", "Evidence"), r.source_note],
      [this.t("审计报告", "Audit"), r.audit_report], [this.t("记录", "Record"), r._record_path]);
    for (const [label, path] of options) {
      if (path) this.nav.link(row, label, path,
        path === r.converted_file || path === r.translation_file ? r.checkpoint?.current_chapter : "");
    }
    if (detailed) button(row, this.t("分栏对读", "Compare"), () => void this.nav.compare(r));
  }

  checkpoint(el: HTMLElement, r: Paper, desk?: Desk) {
    const cp = r.checkpoint;
    if (!cp) return;
    const tags = el.createDiv("mlwlt-tags");
    tags.createSpan({ cls: "mlwlt-state", text: [cp.current_chapter,
      cp.paused ? this.t("暂停", "Paused") :
      cp.phase === "chapter_presented" ? this.t("已展示", "Presented") : cp.phase,
      cp.awaiting_user ? this.t("等待回应", "Awaiting reply") : ""].filter(Boolean).join(" · ") });
    const parent = cp.parent_context;
    if (desk && parent) {
      const paper = desk.papers.find(p => p.id === parent.project_id);
      const route = paper?.routes.find(rt => rt.id === parent.line_id);
      const index = route?.order.findIndex(n => n.sid === r.source_id) ?? -1;
      if (route && index >= 0) this.nav.link(tags, route.id + " · " + (index + 1) + "/" + route.order.length, route.path);
      if (parent.evidence_need) el.createDiv("mlwlt-muted").setText(parent.evidence_need);
    }
  }

  home(el: HTMLElement, desk?: Desk) {
    const current = this.active(), paper = current[0];
    if (paper) {
      const hero = el.createDiv("mlwlt-hero");
      hero.createDiv("mlwlt-eyebrow").setText(this.t("继续上次学习", "Continue learning"));
      button(hero, title(paper, this.db.lang), () => this.select(paper.source_id), "mlwlt-title-btn");
      this.checkpoint(hero, paper, desk);
      this.files(hero, paper, true);
      const tools = hero.createDiv("mlwlt-toolbar");
      button(tools, this.t("复制恢复指令", "Copy resume prompt"), () => void this.nav.copy(resume(paper)), "mod-cta");
      if (current.length > 1) fold(hero, this.t("其他未完任务", "Other active reading"), body => {
        for (const r of current.slice(1)) button(body, title(r, this.db.lang), () => this.select(r.source_id));
      });
    } else this.nav.link(el, this.t("打开文献进度", "Literature dashboard"), DASHBOARD_PATH);
    if (!desk) return;
    const grid = el.createDiv("mlwlt-grid");
    const todo = grid.createDiv("mlwlt-block");
    todo.createEl("h3", { text: this.t("待处理", "Needs attention") });
    const pending: Link[] = [];
    for (const p of desk.papers) {
      const affected = p.claims.filter(c => c.status === "needs_revalidation");
      if (affected.length) pending.push({path: p.dir + "/claim_map.md",
        label: p.title + " · " + affected.length + this.t(" 条论断待复核", " claims to review")});
    }
    for (const r of this.db.records.filter(r => r.warning || r.audit_status === "needs_revision" ||
      r.checkpoint?.phase === "writeback_plan_presented")) {
      pending.push({label: title(r, this.db.lang), path: r._record_path!});
    }
    const questions = desk.knowledge.filter(k => k.path.startsWith("questions/"));
    this.links(todo, [...pending, ...questions].slice(0, 3));
    if (!pending.length && !questions.length) todo.createDiv("mlwlt-muted").setText(this.t("暂无待处理", "Nothing pending"));
    const project = grid.createDiv("mlwlt-block");
    project.createEl("h3", { text: this.t("研究与写作", "Research & writing") });
    for (const p of desk.papers.slice(0, 3)) {
      project.createEl("strong", {text: p.title});
      this.paperLinks(project, p);
    }
    if (!desk.papers.length) this.links(project, desk.projects.slice(0, 3));
    const activity = el.createDiv("mlwlt-block");
    activity.createEl("h3", { text: this.t("最近七天", "Last seven days") });
    const since = new Date();
    since.setDate(since.getDate() - 6);
    since.setHours(0, 0, 0, 0);
    let shown = 0;
    for (const g of this.db.groups) {
      const day = new Date(g.date + "T00:00:00");
      if (day < since || day.getTime() > Date.now() || shown >= 15) continue;
      for (const r of g.papers.slice(0, 15 - shown)) {
        button(activity, g.date.slice(5) + "  ·  " + title(r, this.db.lang), () => this.select(r.source_id), "mlwlt-text");
        shown++;
      }
    }
    if (!shown) this.nav.link(activity, this.t("暂无新活动 · 查看历史", "No recent activity · History"), DASHBOARD_PATH);
    fold(el, this.t("库健康与数据来源", "Health & data sources"), b => {
      b.createDiv().setText(this.db.records.length + this.t(" 篇 · ", " papers · ") +
        this.db.events.length + this.t(" 条历史 · ", " events · ") + desk.knowledge.length + this.t(" 个知识节点", " knowledge notes"));
      b.createDiv().setText(this.t("仅显示本库。外部研究未刷新。", "Local vault only. Research sources not refreshed."));
      this.nav.link(b, this.t("文献仪表板", "Literature dashboard"), DASHBOARD_PATH);
    });
  }

  paperLinks(el: HTMLElement, paper: Manuscript) {
    const root = paper.dir + "/";
    const row = el.createDiv("mlwlt-toolbar");
    const reader = root + "reading/已确认稿.md";
    if (this.db.app.vault.getAbstractFileByPath(reader)) {
      button(row, this.t("批注与改稿", "Review & edit"), () => void openAuthor(this.db.app, paper.dir));
      button(row, this.t("稿件版本", "Versions"), () => void openHistory(this.db.app, paper.dir));
      const progress = this.db.app.metadataCache.getCache(reader)?.frontmatter?.accepted_through;
      if (typeof progress === "string" && /^\d+(\.\d+)?$/.test(progress)) {
        row.createSpan({cls:"mlwlt-muted", text:this.t("阅读基线 §", "Baseline §") + progress});
      }
    } else row.createSpan({cls: "mlwlt-muted", text: this.t("暂无已确认稿", "No accepted draft")});
  }

  private resources(row: HTMLElement, paper: Manuscript) {
    const root = paper.dir + "/";
    this.nav.link(row, this.t("写作工作区", "Writing workspace"), root + "project.md");
    this.nav.link(row, this.t("论断", "Claims"), root + "claim_map.md");
    this.nav.link(row, this.t("大纲", "Outline"), root + "outline.md");
    const main = paper.routes.find(rt => !rt.parent);
    if (main) this.nav.link(row, main.id + " · " + main.closed + "/" + main.order.length +
      this.t(" 闭合", " closed"), main.path);
  }

  project(el: HTMLElement, item: Project, desk: Desk) {
    const card = el.createDiv("mlwlt-block");
    this.nav.link(card, item.label, item.path);
    card.createDiv("mlwlt-muted").setText(this.t("本库登记 · ", "Local card · ") + item.status);
    for (const p of desk.papers.filter(p => item.papers.includes(p.id))) {
      this.paperLinks(card, p);
      const pending = p.claims.filter(c => c.status === "needs_revalidation");
      if (pending.length) this.nav.link(card, pending.length + this.t(" 条论断待复核", " claims need review"), p.dir + "/claim_map.md");
    }
    for (const source of item.sources) {
      const states: Record<string, string> = {
        deferred_by_user: this.t("暂停读取", "Paused"), commit_pinned: this.t("固定提交", "Pinned"),
        unavailable: this.t("不可用", "Unavailable"), unbound: this.t("未绑定", "Unbound"),
      };
      card.createDiv("mlwlt-muted").setText([source.name, states[source.status], source.date?.slice(0, 10)].filter(Boolean).join(" · "));
    }
    this.nav.link(card, this.t("编辑本库备注", "Edit local notes"), item.path, "项目备注");
  }

  writing(el: HTMLElement, p: Manuscript) {
    const card = el.createDiv("mlwlt-block");
    card.createEl("h3", { text: p.title });
    this.paperLinks(card, p);
    fold(card, this.t("写作资料", "Writing resources"), body => this.resources(body, p));
    const outputs = p.outputs;
    const recorded = outputs?.results.filter(r => r.decision === "recorded").length ?? 0;
    const message = recorded ? this.t("已登记分项决定，使用前复核", "Scoped decisions · recheck before use") :
      p.authorized ? this.t("旧标志不授予结果用途", "Legacy flag grants no uses") :
        this.t("结果未授权", "Results not authorized");
    card.createDiv("mlwlt-muted").setText(p.stage + " · " + message);
    if (outputs) fold(card, this.t("图表与结果", "Figures & results") + " · " +
      (outputs.figures.length + outputs.tables.length) + " / " + outputs.results.length, body => {
      const assets = [...outputs.figures, ...outputs.tables];
      if (assets.length) body.createDiv("mlwlt-muted").setText(assets.join(" · "));
      for (const entry of outputs.results) {
        const state = entry.decision === "recorded" ? this.t("有决定，待核验", "Decision on file · verify") :
          entry.decision === "revoked" ? this.t("已撤销", "Revoked") : this.t("草案", "Draft");
        body.createDiv().setText([entry.id, state, ...entry.targets].join(" · "));
      }
      this.nav.link(body, this.t("核对决定", "Review decisions"), p.dir + "/decisions.md");
    });
    fold(card, this.t("稿件管理", "Manuscript management"), body => {
      const tools = body.createDiv("mlwlt-toolbar");
      for (const [label, file] of [[this.t("缺口", "Gaps"), "TODO"], [this.t("决策", "Decisions"), "decisions"],
        [this.t("审查", "Review"), "reviews/current_review"], [this.t("版本", "Versions"), "revision_log"]]) {
        this.nav.link(tools, label!, p.dir + "/" + file + ".md");
      }
    });
    const needs = p.claims.filter(c => c.status !== "ready");
    const summary = this.t("论断 · 待核验 ", "Claims · review ") + needs.length + " / " + p.claims.length;
    fold(card, summary, body => {
      for (const c of [...needs, ...p.claims.filter(c => c.status === "ready")]) {
        fold(body, c.id + " · " + c.status + " · " + c.title, refs => {
          refs.createDiv("mlwlt-muted").setText(c.section);
          for (const ref of c.refs) {
            const [name, anchor] = ref.split("#");
            const r = name && this.db.byId.get(name);
            if (r && r.converted_file && !r.warning && r.converted_file !== r.translation_file &&
              r.converted_file.startsWith("03_Raw_Sources/Converted/Papers/")) {
              this.nav.link(refs, title(r, this.db.lang) + " · " + (anchor || "?"), r.converted_file, anchor);
              if (!["A", "B"].includes(r.conversion_quality)) refs.createSpan({text: this.t("转换质量待核查", "Check conversion")});
            } else if (/^wiki:(references|methods|concepts|synthesis)\//.test(ref)) {
              this.nav.link(refs, ref, name!.slice(5), anchor);
            } else refs.createDiv("mlwlt-muted").setText(ref);
          }
        });
      }
    });
    for (const rt of p.routes) {
      fold(card, [rt.id, rt.label.replace(/^[R0-9LB_]+/, ""), rt.closed + "/" + rt.order.length,
        rt.locked ? this.t("锁定", "Locked") : ""].join(" · "), body => {
        this.nav.link(body, this.t("打开路线页", "Route page"), rt.path);
        for (const [i, c] of rt.order.entries()) {
          this.nav.link(body, (i + 1) + ". " + (c.closed ? "✓ " : "") + c.label,
            (c.sid && this.db.byId.get(c.sid)?._record_path) || c.path);
        }
      });
    }
  }

  knowledge(el: HTMLElement, desk: Desk) {
    const tools = el.createDiv("mlwlt-toolbar");
    this.nav.link(tools, this.t("核心索引", "Wiki index"), "index.md");
    this.nav.link(tools, this.t("学习与迁移", "Learning"), "00_System/Protocols/learning_and_reuse.md");
    const input = el.createEl("input", {type: "search", placeholder: this.t("查概念、方法或问题", "Search knowledge")});
    input.value = this.knowledgeQuery;
    const results = el.createDiv("mlwlt-stack");
    const render = () => {
      results.empty();
      const val = input.value.trim().toLowerCase();
      for (const [id, label] of [["questions", this.t("开放问题", "Questions")], ["learning", this.t("学习与认识演变", "Learning")],
        ["synthesis", this.t("综合", "Synthesis")], ["concepts", this.t("概念", "Concepts")],
        ["methods", this.t("方法", "Methods")], ["references", this.t("证据笔记", "Evidence")]]) {
        const nodes = (id === "learning" ? desk.learning : desk.knowledge.filter(v => v.path.startsWith(id + "/")))
          .filter(k => k.label.toLowerCase().includes(val));
        if (nodes.length) fold(results, label + " · " + nodes.length, b => {
          let n = 0;
          const more = () => {
            this.links(b, nodes.slice(n, n + PAGE_SIZE));
            n += PAGE_SIZE;
            if (n < nodes.length) {
              const btn = button(b, this.t("更多", "More"), () => { btn.remove(); more(); });
            }
          };
          more();
        }, !!val || id === "questions");
      }
    };
    input.addEventListener("input", () => { this.knowledgeQuery = input.value; render(); });
    render();
  }

  related(el: HTMLElement, r: Paper, desk: Desk) {
    const candidates = desk.candidates.get(r.source_id) ?? [];
    if (candidates.length) fold(el, this.t("相关文献与来源", "Related papers & origin"), b => {
      for (const c of candidates) {
        this.nav.link(b, this.t("进入候补的原因", "Reason for inclusion"), c.path);
        this.links(b, c.discovery);
        for (const paper of desk.papers) {
          for (const rt of paper.routes) {
            const i = rt.order.findIndex(n => n.path === c.path);
            if (i < 0) continue;
            this.nav.link(b, this.t("阅读顺序 ", "Reading order ") + rt.id + " · " + (i + 1) + "/" + rt.order.length, rt.path);
            for (const offset of [-1, 1]) {
              const next = rt.order[i + offset];
              if (next) this.nav.link(b, (offset < 0 ? "← " : "→ ") + next.label, next.path);
            }
          }
        }
        if (c.related.length) {
          b.createDiv("mlwlt-muted").setText(this.t("学术谱系 · 原标注，非已核验引文", "Lineage annotations, not verified citations"));
          this.links(b, c.related);
        }
      }
    });
    for (const paper of desk.papers) {
      const ids = paper.claims.filter(claim => claim.refs.some(ref => ref.startsWith(r.source_id + "#"))).map(c => c.id);
      if (ids.length) this.nav.link(el, this.t("稿件论断 ", "Claims ") + ids.join(" · "), paper.dir + "/claim_map.md");
    }
  }

  context(el: HTMLElement, path: string, desk: Desk) {
    const project = desk.projects.find(p => p.path === path);
    if (project) return this.project(el, project, desk);
    const paper = desk.papers.find(p => path.startsWith(p.dir + "/"));
    if (paper) {
      this.paperLinks(el, paper);
      const route = paper.routes.find(r => r.path === path || r.order.some(c => c.path === path));
      if (route) this.nav.link(el, route.id + " · " + route.closed + "/" + route.order.length, route.path);
      button(el, this.t("查看稿件证据", "Manuscript evidence"), () => this.go("writing"));
      return;
    }
    if (desk.knowledge.some(k => k.path === path)) {
      const file = this.db.app.vault.getAbstractFileByPath(path);
      if (file && "extension" in file) {
        const cache = this.db.app.metadataCache.getCache(path);
        const notes = (cache?.links ?? []).flatMap(l => {
          const dest = this.db.app.metadataCache.getFirstLinkpathDest(l.link, path);
          return dest && dest.extension === "md" ? [{path: dest.path, label: dest.basename}] : [];
        });
        this.links(el, notes.slice(0, 5));
      }
      button(el, this.t("浏览知识", "Knowledge"), () => this.go("knowledge"));
    }
  }
}
