import { parseYaml } from "obsidian";
import { RECORDS_DIR } from "./constants";
import { SUPPORTED_SCHEMA_VERSION, type Activity, type Checkpoint, type Language, type Paper, type PersonalField } from "./types";

export const editable = {
  priority: ["none", "low", "medium", "high"],
  reading_status: ["unread", "abstract", "skimmed", "methods", "full"],
};

export function safePath(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && !/[\\:*?"<>|]/.test(value)
    && !Array.from(value).some(c => c.charCodeAt(0) < 32)
    && value.split("/").every(s => !!s && !s.startsWith(".") && !/[. ]$/.test(s))
    && !/(?:\.local\.json|local_sources\.json)$/i.test(value);
}

export function recordPath(id: string) {
  if (!/^[a-zA-Z0-9][\w.-]{0,190}$/.test(id) || id.endsWith(".")) throw Error("source_id");
  return RECORDS_DIR + "/" + id + ".md";
}

export function validateEdit(record: Paper, fm: Record<string, unknown>, field: string, value: string) {
  if (field !== "priority" && field !== "reading_status") throw Error("protected field");
  const key: PersonalField = field;
  if (!editable[key].includes(value) || !editable[key].includes(record[key])) throw Error("invalid option");
  if (record.warning || record.record_schema_version !== SUPPORTED_SCHEMA_VERSION ||
      fm.record_schema_version !== SUPPORTED_SCHEMA_VERSION || fm.type !== "literature_progress" ||
      fm.source_id !== record.source_id || recordPath(record.source_id) !== record._record_path ||
      fm[field] !== record[field] || fm.last_updated !== record.last_updated) {
    throw Error("version / identity / concurrent change");
  }
}

const terminal = new Set(["closed", "completed", "abandoned"]);
const retained = (r: Paper) => r.workflow_mode === "retain_only" || r.ingest_mode === "retain_only";
const phases = /^(?:(?:triage|structure)_(?:waiting|presented)|chapter_(?:ready|presented|archive_required|archived)|synthesis_(?:ready|presented)|writeback_(?:plan_ready|plan_presented|authorized))$/;
export function mergeRecord(meta: Paper, index?: Paper, state?: Checkpoint): Paper {
  const id = meta.source_id;
  const paper = { ...meta, _record_path: recordPath(id) };
  delete paper.checkpoint;
  if (index && index.source_id === id) {
    paper.venue = meta.venue || index.venue;
    paper.venue_tier = meta.venue_tier ?? index.venue_tier;
    paper.sci_quartile = meta.sci_quartile || index.sci_quartile;
    paper.zh_title = meta.zh_title || index.zh_title;
  }
  if (meta.record_schema_version !== SUPPORTED_SCHEMA_VERSION || meta.type !== "literature_progress") {
    paper.warning = "record_schema_version";
  }
  if (state) {
    if (state.source_id !== id || state.schema_version !== 1 ||
        (!phases.test(state.phase) && !terminal.has(state.phase))) paper.warning = "checkpoint";
    else if (!terminal.has(state.phase)) {
      paper.checkpoint = state;
      paper.deep_read_status = "in_progress";
      paper.next_action = state.current_chapter || state.phase;
    } else if (state.phase === "abandoned" || meta.deep_read_status !== "completed") {
      paper.warning = "checkpoint / record";
    }
  } else if (index?.checkpoint) {
    paper.warning = "missing checkpoint";
  }
  if (retained(paper) && paper.checkpoint) paper.warning = "retain_only / checkpoint";
  return paper;
}

export const hasTranslation = (r: Paper) => ["draft", "checked", "revised"].includes(r.translation_status);
export const title = (r: Paper, lang: Language) => (lang === "zh" && r.zh_title) || r.title || r.source_id;
export const venue = (r: Paper) => [r.venue, r.sci_quartile || (r.venue_tier ? "T" + r.venue_tier : ""), r.year]
  .filter(Boolean).join(" · ");

export function activity(jsonl: string): Activity[] {
  const entries = jsonl.split(/\r?\n/).filter(s => s.trim()).map(s => JSON.parse(s)).filter(e => !e.voided);
  const revoked = new Set(entries.filter(e => e.event === "event_voided" && e.target_event_id).map(e => e.target_event_id));
  return entries.filter(e => !revoked.has(e.event_id) && (e.event !== "event_voided" || e.source_id)).map(item => {
    const date = item.timestamp || item.occurred_at || item.date;
    if (typeof item.source_id !== "string" || typeof date !== "string") throw Error("event");
    return { source_id: item.source_id, date: date.slice(0, 10), event: item.event || item.field };
  });
}

export function stage(r: Paper) {
  if (retained(r) && !r.warning) return "retain_only";
  if (r.warning || r.audit_status === "needs_revision" || r.deep_read_status === "needs_revision") return "review";
  if (r.deep_read_status === "in_progress") return "in_progress";
  if (r.wiki_status === "ingested") return "ingested";
  if (r.deep_read_status === "completed") return "completed";
  if (hasTranslation(r)) return "draft";
  if (r.reading_status !== "unread" || r.reading_note_status !== "missing") return "reading";
  return "not_started";
}

export function searchable(r: Paper) {
  return [r.title, r.zh_title, r.source_id, r.year, r.venue, r.sci_quartile, ...(r.authors ?? [])]
    .filter(Boolean).join(" ").toLowerCase();
}

export function filterPapers(items: Paper[], words: Map<string, string>, query: string, filter: string) {
  const parts = query.trim().toLowerCase().split(/\s+/);
  return items.filter(p => (!filter || stage(p) === filter) &&
    parts.every(q => words.get(p.source_id)?.includes(q)));
}

export function resume(r: Paper) {
  if (retained(r)) return "只读查看 " + r.source_id + "；仅摄入保留，不启动精读、审计或写回。";
  if (r.warning) return "只读检查 " + r.source_id + " 的进度冲突，暂不推进或写回。";
  const cp = r.checkpoint, parent = cp?.parent_context;
  if (cp?.paused) return "只读查看 " + r.source_id + " 的暂停位置，不恢复或推进任务。";
  const task = parent ? "回到论文主线 " + parent.project_id + " / " + parent.line_id : "恢复独立文献阅读";
  return [task, "来源：" + r.source_id,
    cp ? "停点：" + (cp.current_chapter || cp.phase) + " · " + cp.phase : "请先检查实际进度",
    "先核对本库正式记录与精读状态，不代替读者确认，不自动写回。"].join("。");
}

export function context(papers: Paper[]) {
  return papers.slice(0, 5).map(r => [
    "### " + r.title, resume(r),
    "reading: " + r.reading_status + " · deep_read: " + r.deep_read_status + " · audit: " + r.audit_status,
    "wiki: " + r.wiki_status + " · " + (r.wiki_pages || []).join(", "),
    r.next_action && "next: " + r.next_action, r.converted_file, r.translation_file, r.reading_note,
  ].filter(Boolean).join("\n")).join("\n\n");
}

export function metadata(text: string): Record<string, unknown> {
  const yaml = text.match(/^\uFEFF?---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/)?.[1];
  if (!yaml) throw Error("frontmatter");
  return parseYaml(yaml);
}

/** Bounded concurrency for cold caches; never request thousands of files at once. */
export async function batch<T, R>(values: T[], read: (item: T) => Promise<R>) {
  let cursor = 0;
  const result: R[] = [];
  async function worker() {
    while (cursor < values.length) {
      const i = cursor++;
      result[i] = await read(values[i]!);
    }
  }
  await Promise.all(Array.from({length: Math.min(10, values.length)}, worker));
  return result;
}
