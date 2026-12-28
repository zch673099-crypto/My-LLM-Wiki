import { hasTranslation } from "../model";
import type { Activity, Paper } from "../types";

export function buildDailyGroups(records: Paper[], events: Activity[]) {
  const byId = new Map(records.map(r => [r.source_id, r]));
  const dates = new Map<string, Map<string, Paper>>();
  const seen = new Set<string>();
  function put(id: string, raw?: string) {
    const date = raw?.slice(0, 10);
    const paper = byId.get(id);
    if (!date || !paper || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return;
    let group = dates.get(date);
    if (!group) dates.set(date, group = new Map());
    group.set(id, paper);
    seen.add(id);
  }
  for (const event of events) put(event.source_id, event.date);
  for (const r of records) {
    if (!seen.has(r.source_id)) put(r.source_id, r.last_updated);
    if (r.checkpoint) put(r.source_id, r.checkpoint.updated_at);
  }
  return [...dates.keys()].sort().reverse().map(date => {
    const papers = [...dates.get(date)!.values()];
    return { date, papers, stats: {
      total: papers.length, translated: papers.filter(hasTranslation).length,
      deepRead: papers.filter(p => p.deep_read_status === "completed").length,
      wiki: papers.filter(p => p.wiki_status === "ingested").length,
    }};
  });
}

export type DailyGroup = ReturnType<typeof buildDailyGroups>[number];

/** A page never builds a card for every event in a large vault. */
export function dailyPage(groups: DailyGroup[], offset: number, limit: number) {
  const result: DailyGroup[] = [];
  let total = 0;
  for (const group of groups) {
    const start = Math.max(0, offset - total);
    const end = Math.max(0, offset + limit - total);
    if (end > start && start < group.papers.length) {
      result.push({ ...group, papers: group.papers.slice(start, end) });
    }
    total += group.papers.length;
  }
  return { groups: result, total };
}
