/** Statistics view — 7-day activity summary + status distribution. */

import type { MutableLiteratureRecord } from "../types";

import { hasTranslation } from "../model";

export function renderStatsView(container: HTMLElement, records: MutableLiteratureRecord[], lang: "zh" | "en") {
  container.empty();
  container.addClass("mlwlt-stats");

  const total = records.length;
  const byStatus = {
    deepRead: records.filter((r) => r.deep_read_status === "completed").length,
    audited: records.filter((r) => r.audit_status === "completed").length,
    wiki: records.filter((r) => r.wiki_status === "ingested").length,
    translated: records.filter(hasTranslation).length,
    converted: records.filter((r) => r.conversion_status === "converted" || r.conversion_status === "checked").length,
    unread: records.filter((r) => !r.reading_status || r.reading_status === "unread").length,
  };

  const title = lang === "zh" ? "📊 统计概览" : "📊 Stats Overview";
  container.createEl("h3", { text: title });

  // Status distribution as a simple horizontal bar chart
  const items: [string, number, string][] = [
    [lang === "zh" ? "已转换" : "Converted", byStatus.converted, "#1565c0"],
    [lang === "zh" ? "已阅读" : "Read", total - byStatus.unread, "#e65100"],
    ["Deep Read", byStatus.deepRead, "#2e7d32"],
    [lang === "zh" ? "已翻译" : "Translated", byStatus.translated, "#f9a825"],
    [lang === "zh" ? "已审计" : "Audited", byStatus.audited, "#6a1b9a"],
    ["Wiki", byStatus.wiki, "#c62828"],
  ];

  const chart = container.createDiv("mlwlt-stats-chart");
  for (const [label, count, color] of items) {
    const row = chart.createDiv("mlwlt-stats-row");
    row.style.display = "flex";
    row.style.alignItems = "center";
    row.style.marginBottom = "6px";
    row.style.gap = "8px";

    const lbl = row.createSpan({ text: label });
    lbl.style.width = "80px";
    lbl.style.fontSize = "var(--font-small)";

    const bar = row.createDiv();
    bar.style.flex = "1";
    bar.style.height = "14px";
    bar.style.borderRadius = "7px";
    bar.style.backgroundColor = "var(--background-modifier-border)";
    bar.style.overflow = "hidden";

    const fill = bar.createDiv();
    const pct = total > 0 ? (count / total) * 100 : 0;
    fill.style.width = `${pct}%`;
    fill.style.height = "100%";
    fill.style.borderRadius = "7px";
    fill.style.backgroundColor = color;
    fill.style.transition = "width 0.3s ease";

    const num = row.createSpan({ text: String(count) });
    num.style.width = "30px";
    num.style.textAlign = "right";
    num.style.fontSize = "var(--font-small)";
    num.style.color = "var(--text-muted)";
  }

  // Summary text
  const summary = container.createDiv("mlwlt-stats-summary");
  summary.style.marginTop = "16px";
  summary.style.padding = "12px";
  summary.style.background = "var(--background-secondary)";
  summary.style.borderRadius = "8px";
  summary.style.fontSize = "var(--font-small)";
  summary.setText(
    lang === "zh"
      ? `${total} 篇文献 · ${byStatus.deepRead} 篇 Deep Read · ${byStatus.wiki} 篇 Wiki 摄入 · ${byStatus.unread} 篇待读`
      : `${total} papers · ${byStatus.deepRead} deep read · ${byStatus.wiki} wiki ingested · ${byStatus.unread} unread`
  );
}
