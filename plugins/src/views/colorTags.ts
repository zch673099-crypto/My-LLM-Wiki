/** Color-coded status tags for visual paper state identification.
 *  Inspired by Zotero Style color tag system.
 */

export const STATUS_COLORS: Record<string, { bg: string; fg: string; label: string; labelEn: string }> = {
  // Pipeline status colors
  completed:   { bg: "#2e7d32", fg: "#fff", label: "已完成", labelEn: "Done" },
  in_progress: { bg: "#e65100", fg: "#fff", label: "进行中", labelEn: "In Progress" },
  draft:       { bg: "#f9a825", fg: "#333", label: "草稿",   labelEn: "Draft" },
  not_started: { bg: "#757575", fg: "#fff", label: "未开始", labelEn: "Not Started" },
  pending:     { bg: "#6a1b9a", fg: "#fff", label: "待处理", labelEn: "Pending" },
  missing:     { bg: "#c62828", fg: "#fff", label: "缺失",   labelEn: "Missing" },
  ingested:    { bg: "#1565c0", fg: "#fff", label: "已摄入", labelEn: "Ingested" },
  needs_revision: { bg: "#d84315", fg: "#fff", label: "需修订", labelEn: "Needs Rev" },
};

export const TIER_COLORS: Record<number, string> = {
  1: "#ffd700", // T1 Gold
  2: "#c0c0c0", // T2 Silver
  3: "#cd7f32", // T3 Bronze
  4: "#9e9e9e", // T4 Grey
  5: "#e0e0e0", // T5 Light grey (preprint)
  6: "#f5f5f5", // T6 Very light
};

export function tierLabelBg(tier: number | null | undefined): string {
  if (tier == null) return "#e0e0e0";
  return TIER_COLORS[tier] || "#e0e0e0";
}

export function tierFg(tier: number | null | undefined): string {
  if (tier == null) return "#333";
  return tier <= 2 ? "#000" : "#333";
}

export function getStatusColor(status: string): { bg: string; fg: string; label: string; labelEn: string } {
  return STATUS_COLORS[status] || { bg: "#e0e0e0", fg: "#333", label: status, labelEn: status };
}

/**
 * Compute a summary color dot for a paper based on its workflow progress.
 * Green = wiki ingested, Blue = deep read done, Yellow = reading started, Grey = untouched.
 */
export function summaryColor(rec: {
  wiki_status?: string;
  deep_read_status?: string;
  reading_status?: string;
  conversion_status?: string;
}): string {
  if (rec.wiki_status === "ingested") return getStatusColor("ingested").bg;
  if (rec.deep_read_status === "completed") return getStatusColor("completed").bg;
  if (rec.reading_status && rec.reading_status !== "unread") return getStatusColor("in_progress").bg;
  if (rec.conversion_status === "converted" || rec.conversion_status === "checked") return getStatusColor("draft").bg;
  return getStatusColor("not_started").bg;
}
