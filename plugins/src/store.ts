import { App, Notice, TFile } from "obsidian";
import { EVENTS_PATH, INDEX_PATH, RECORDS_DIR, STATE_DIR } from "./constants";
import { batch, metadata, activity, editable, mergeRecord, recordPath, safePath, searchable, validateEdit } from "./model";
import { loadDesk, type Desk } from "./projects";
import { type Activity, type Checkpoint, type Language, type Paper, type PersonalField } from "./types";
import { buildDailyGroups } from "./views/dailyTimeline";

type Index = { version: number; generated_at: string; total: number; records: Paper[]; events: Activity[] };

export class Library {
  lang: Language = "zh";
  records: Paper[] = [];
  events: Activity[] = [];
  groups: ReturnType<typeof buildDailyGroups> = [];
  byId = new Map<string, Paper>();
  byPath = new Map<string, Paper[]>();
  words = new Map<string, string>();
  desk?: Desk;
  warnings: string[] = [];
  historyIncomplete = false;
  stale = false;
  ready = false;
  currentFile = "";
  private pending?: Promise<void>;
  private loadingDesk?: Promise<void>;
  private revision = 0;
  private queue = Promise.resolve();
  private subscribers = new Set<(fileOnly: boolean) => void>();
  private dirty = new Set<string>();
  constructor(public app: App) {}

  interests = "";
  private prefs?: string;
  async preferences(save?: string) {
    const a = this.app.vault.adapter, file = "_meta/preferences.local.json";
    const prev = await a.exists(file) ? await a.read(file) : undefined;
    if (save === undefined) {
      if (prev === undefined) return;
      try {
        const cfg = JSON.parse(prev);
        this.interests = String(cfg.interests ?? "");
        if (cfg.language === "zh" || cfg.language === "en") this.lang = cfg.language;
        this.prefs = prev;
        this.notify();
      } catch { new Notice("Check " + file); }
    } else {
      if (prev !== this.prefs) throw Error("Preferences changed. Reload first.");
      const text = JSON.stringify({...JSON.parse(prev ?? "{}"), language:this.lang,interests:save},null,2);
      await a.write(file,text);
      this.prefs=text;
      this.interests=save;
    }
  }

  listen(fn: (fileOnly: boolean) => void) {
    this.subscribers.add(fn);
    return () => this.subscribers.delete(fn);
  }

  notify(fileOnly = false) { this.subscribers.forEach(fn => fn(fileOnly)); }

  follow(file: TFile | null) {
    if (file && file.path !== this.currentFile) {
      this.currentFile = file.path;
      this.notify(true);
    }
  }

  invalidate(path: string) {
    this.dirty.add(path);
    this.desk = undefined;
    this.revision++;
  }

  async ensureDesk() {
    if (this.desk || this.loadingDesk) return this.loadingDesk;
    const ticket = this.revision;
    this.loadingDesk = loadDesk(this.app, this.byId).then(desk => {
      if (ticket === this.revision) this.desk = desk;
    }).finally(() => { this.loadingDesk = undefined; });
    return this.loadingDesk;
  }

  async refresh(force = false) {
    if (this.pending) {
      await this.pending;
      if (!force && !this.dirty.size) return;
    }
    if (!force && this.ready && !this.dirty.size) return;
    if (force) this.invalidate("*");
    const changed = this.dirty;
    this.dirty = new Set();
    this.pending = this.read(changed).catch(() => {
      this.warnings = ["read"]; this.stale = true; this.ready = false;
    }).finally(() => { this.pending = undefined; this.notify(); });
    return this.pending;
  }

  private async read(changed: Set<string>) {
    const { vault, metadataCache } = this.app;
    const { adapter } = vault;
    const warnings: string[] = [];
    let index: Index | undefined;
    try {
      const data = JSON.parse(await adapter.read(INDEX_PATH)) as Index;
      if (data.version !== 1 || !Array.isArray(data.records) || !Number.isFinite(Date.parse(data.generated_at))) {
        throw Error("version");
      }
      index = data;
    } catch { warnings.push("index"); }
    const stamp = index ? Date.parse(index.generated_at) : 0;
    const projected = new Map(index?.records.map(r => [r.source_id, r]));
    const states = new Map<string, Checkpoint>();
    if (await adapter.exists(STATE_DIR)) {
      const files = (await adapter.list(STATE_DIR)).files;
      await batch(files.filter(f => f.endsWith(".json")), async path => {
        const id = path.slice(STATE_DIR.length + 1, -5);
        if (!safePath(path) || path !== STATE_DIR + "/" + id + ".json" || id.includes("/")) return;
        try {
          const cp = JSON.parse(await adapter.read(path));
          if (!cp || !cp.phase) throw Error("state");
          states.set(id, cp);
        } catch { warnings.push(id); states.set(id, { phase: "invalid" }); }
      });
    }
    const files = vault.getMarkdownFiles().filter(f =>
      f.parent?.path === RECORDS_DIR && !f.basename.startsWith("_"));
    let stale = !index || files.length !== index.total || projected.size !== files.length;
    const batchRecords = await batch(files, async file => {
      try {
        const snapshot = projected.get(file.basename);
        const newer = file.stat.mtime > stamp || changed.has(file.path);
        const cached = metadataCache.getFileCache(file)?.frontmatter;
        const meta = !newer && !changed.has("*") && cached ? cached :
          metadata(await vault.read(file));
        if (meta.source_id !== file.basename || !meta.title || meta.example_only) throw Error("identity");
        const rec = mergeRecord(meta as Paper, snapshot, states.get(file.basename));
        if (newer || !snapshot || snapshot.priority !== rec.priority ||
            snapshot.last_updated !== rec.last_updated || snapshot.reading_status !== rec.reading_status ||
            snapshot.deep_read_status !== rec.deep_read_status ||
            snapshot.checkpoint?.updated_at !== rec.checkpoint?.updated_at) stale = true;
        if (rec.warning) warnings.push(file.basename);
        return rec;
      } catch { warnings.push(file.basename); return undefined; }
    });
    let events = index?.events ?? [];
    try {
      const eventStat = await adapter.stat(EVENTS_PATH);
      if (!eventStat) warnings.push("events");
      else if (eventStat.mtime > stamp || changed.has(EVENTS_PATH) || changed.has("*") || !index) {
        events = activity(await adapter.read(EVENTS_PATH));
        if (events.length !== index?.events?.length) stale = true;
      }
    } catch { warnings.push("events"); }
    this.events = events;
    this.records = batchRecords.filter((r): r is Paper => !!r);
    this.stale = stale;
    this.warnings = warnings;
    this.reindex();
    this.ready = true;
  }

  private reindex() {
    this.records.sort((a, b) => editable.priority.indexOf(b.priority) - editable.priority.indexOf(a.priority));
    this.groups = buildDailyGroups(this.records, this.events);
    this.byId.clear();
    this.byPath.clear();
    this.words.clear();
    for (const r of this.records) {
      this.byId.set(r.source_id, r);
      this.words.set(r.source_id, searchable(r));
      for (const path of [r._record_path, r.raw_file, r.converted_file, r.translation_file,
        r.reading_note, r.audit_report, r.source_note, ...(r.wiki_pages || [])]) {
        if (!safePath(path)) continue;
        const related = this.byPath.get(path) ?? [];
        related.push(r);
        this.byPath.set(path, related);
      }
    }
  }

  edit(paper: Paper, field: PersonalField, value: string) {
    const operation = this.queue.then(() => this.save(paper, field, value));
    this.queue = operation.catch(() => undefined);
    return operation;
  }

  private async save(rec: Paper, field: PersonalField, value: string) {
    if (!this.ready || this.byId.get(rec.source_id) !== rec) throw Error("refresh");
    validateEdit(rec, rec, field, value);
    if (rec[field] === value) return;
    const { vault, fileManager } = this.app;
    const { adapter } = vault;
    const path = recordPath(rec.source_id);
    const file = vault.getAbstractFileByPath(path);
    if (!(file instanceof TFile)) throw Error("record missing");
    const locks = [".ai-lock.json", ".ai-lock.guard"];
    const locked = async () => (await Promise.all(locks.map(p => adapter.exists(p)))).some(Boolean);
    if (await locked()) throw Error("writer active");
    const before = metadata(await vault.read(file));
    validateEdit(rec, before, field, value);
    const timestamp = new Date().toISOString();
    const event = { event_id: "evt_" + crypto.randomUUID(), timestamp, source_id: rec.source_id,
      field, from: rec[field], to: value, actor: "obsidian-plugin", record_schema_version: 1 };
    if (await locked()) throw Error("writer active");
    await fileManager.processFrontMatter(file, (fm: Record<string, unknown>) => {
      if (locks.some(p => vault.getAbstractFileByPath(p)) || file.path !== path) throw Error("writer active");
      validateEdit(rec, fm, field, value);
      fm[field] = value;
      fm.last_updated = timestamp;
    });
    this.invalidate(path);
    this.stale = true;
    const current = this.byId.get(rec.source_id);
    if (current) Object.assign(current, { [field]: value, last_updated: timestamp });
    try {
      if (await locked()) throw Error("writer active");
      if (!await adapter.exists(EVENTS_PATH)) throw Error("missing history");
      const line = JSON.stringify(event);
      await adapter.append(EVENTS_PATH, line + "\n");
      this.events.push(...activity(line));
      this.invalidate(EVENTS_PATH);
    } catch {
      this.historyIncomplete = true;
      new Notice(this.lang === "zh" ? "记录已更新，历史追加失败。请核查，不要重复标记。" :
        "Record saved; history incomplete. Check before retrying.");
    }
    this.reindex();
    this.notify();
  }
}
