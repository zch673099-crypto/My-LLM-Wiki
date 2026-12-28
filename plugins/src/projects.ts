import type { App, TFile } from "obsidian";
import { MANUSCRIPTS, REGISTRY } from "./constants";
import { batch, metadata, safePath, stage } from "./model";
import type { Paper } from "./types";

export type Link = { label: string; path: string };
export type Candidate = Link & { sid?: string; discovery: Link[]; related: Link[]; closed: boolean };
export type Route = Link & { id: string; parent?: string; order: Candidate[]; closed: number; locked: boolean };
export type Claim = { id: string; title: string; refs: string[]; status: string; section: string };
type OutputDesk = { figures: string[]; tables: string[]; results: {
  id: string; targets: string[]; decision: "recorded" | "revoked" | "draft";
}[] };
export type Manuscript = {
  outputs?: OutputDesk;
  id: string; dir: string; title: string; stage: string; authorized: boolean; claims: Claim[];
  routes: Route[]; bindings: Record<string, { status: string; commit?: string }>;
};
export type Project = Link & {
  id: string; status: string; papers: string[];
  sources: { name: string; status: string; date?: string }[];
};
export type Desk = {
  projects: Project[]; papers: Manuscript[]; knowledge: Link[]; warnings: string[];
  candidates: Map<string, Candidate[]>; learning: Link[];
};

const idPattern = /^[a-z0-9][a-z0-9-]{0,62}$/;
const list = (value: unknown): string[] => Array.isArray(value) ? value.filter(v => typeof v === "string") : [];

export function parseClaims(text: string): Claim[] {
  return text.split(/\r?\n/).filter(line => /^\|\s*CLM-\d+\s*\|/.test(line)).map(line => {
    const cells = line.split("|").map(s => s.trim());
    if (cells.length !== 8) throw Error("claim_map");
    return { id: cells[1]!, title: cells[2]!, refs: cells[3]!.split(";").map(s => s.trim()),
      status: cells[5]!, section: cells[6]! };
  });
}

function links(app: App, file: TFile, text: string): Link[] {
  const links: Link[] = [];
  for (const match of text.matchAll(/\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]/g)) {
    const target = app.metadataCache.getFirstLinkpathDest(match[1]!, file.path);
    if (target && safePath(target.path)) links.push({ label: match[2] || target.basename, path: target.path });
  }
  return links;
}

function related(app: App, file: TFile, text: string) {
  // Keep relationship wording verbatim; reading order is not a citation graph.
  return text.split(/\r?\n/).flatMap(line => {
    const role = line.match(/^- (.+?)[：:]/)?.[1];
    if (!role) return [];
    return links(app, file, line).map(link => ({ ...link, label: role + " · " + link.label }));
  });
}

async function loadRoutes(app: App, dir: string, files: TFile[], desk: Desk, records: Map<string, Paper>) {
  const items = new Map<string, Candidate>();
  const routes: Route[] = [];
  const documents = await batch(files, async f => [f, await app.vault.cachedRead(f)] as const);
  for (const [file, text] of documents) {
    if (!file.path.startsWith(dir + "/literature/candidates/")) continue;
    const fm = metadata(text);
    const sid = typeof fm.source_id === "string" ? fm.source_id : undefined;
    const r = sid && records.get(sid);
    const waived = fm.closure_override === "waived" && fm.closure_override_confirmed === true &&
      !!String(fm.closure_override_reason ?? "").trim();
    const closed = waived || (!!r && !r.warning && stage(r) !== "retain_only" && r.deep_read_status === "completed" &&
      ["completed", "passed"].includes(r.audit_status) && r.wiki_status === "ingested");
    const node = { sid, closed, path: file.path, label: text.match(/^# (.+)$/m)?.[1] ?? file.basename,
      discovery: related(app, file, text.match(/^- 发现来源：.+$/m)?.[0] ?? ""),
      related: related(app, file, text.split("## 学术谱系")[1]?.split("\n## ")[0] ?? "") };
    items.set(file.path, node);
    if (sid) desk.candidates.set(sid, [...(desk.candidates.get(sid) ?? []), node]);
  }
  for (const [file, text] of documents) {
    if (!file.path.startsWith(dir + "/literature/routes/")) continue;
    const fm = metadata(text);
    const lines = text.split("## 阅读顺序")[1]?.split("\n## ")[0]?.split(/\r?\n/).filter(l => /^\d+\. /.test(l)) ?? [];
    const order: Candidate[] = [];
    for (const line of lines) {
      const link = links(app, file, line)[0];
      const node = link && items.get(link.path);
      if (!node) { desk.warnings.push(file.basename); continue; }
      order.push({ ...node, label: link.label });
    }
    const id = String(fm.route_id || "").trim();
    const parent = String(fm.parent_route_id || "").trim();
    const dependency = String(fm.locked_until_route_id || parent).trim();
    const invalid = !id || !order.length || lines.length !== order.length ||
      new Set(order.map(n => n.path)).size !== order.length ||
      (fm.route_kind === "derived_line" && !parent) || (!!parent && dependency !== parent);
    if (invalid) desk.warnings.push(file.basename);
    routes.push({ path: file.path, label: file.basename, id, parent: dependency || undefined,
      order, closed: order.filter(n => n.closed).length, locked: invalid });
  }
  routes.sort((a, b) => a.id.split(".").length - b.id.split(".").length ||
    a.id.localeCompare(b.id, "en", {numeric: true}));
  const completed = new Set<string>();
  const seen = new Set<string>();
  const counts = new Map<string, number>();
  for (const route of routes) counts.set(route.id, (counts.get(route.id) ?? 0) + 1);
  for (const route of routes) {
    if (counts.get(route.id) !== 1 || (route.parent && !seen.has(route.parent))) {
      route.locked = true;
      desk.warnings.push(route.label);
    }
    seen.add(route.id);
    if (route.parent && !completed.has(route.parent)) route.locked = true;
    if (!route.locked && route.closed === route.order.length) completed.add(route.id);
  }
  return routes;
}

// This projection never evaluates scientific authorization. No paths from the
// manifest are opened: only the two fixed files inside this manuscript.
export function outputDesk(id: string, raw: string, decisions: string): OutputDesk {
  const data = JSON.parse(raw);
  if (data.project_id !== id || data.schema_version !== 1) throw Error("manifest");
  const keys = (key: string, pattern: RegExp) => {
    const group = data[key] ?? {};
    if (typeof group !== "object" || Array.isArray(group)) throw Error(key);
    const ids = Object.keys(group);
    if (!ids.every(name => pattern.test(name))) throw Error(key);
    return ids.sort();
  };
  const states = new Map<string, "recorded" | "revoked">();
  for (const block of decisions.replace(/<!--[\s\S]*?-->/g, "").split(/^## /m)) {
    if (!/^R\d{3,}\s/.test(block) || !/^- level: result_scope\s*$/m.test(block)) continue;
    const rid = block.match(/^- result_id: (RES-\d{3,})\s*$/m)?.[1];
    const status = block.match(/^- status: (accepted|revoked)\s*$/m)?.[1];
    if (rid && status && /^- scope_hash: [a-f0-9]{64}\s*$/m.test(block))
      states.set(rid, status === "accepted" ? "recorded" : "revoked");
  }
  return {
    figures: keys("figures", /^FIG-\d{3,}$/), tables: keys("tables", /^TAB-\d{3,}$/),
    results: keys("results", /^RES-\d{3,}$/).map(key => {
      const targets = list(data.results[key].targets).filter(p =>
        /^(draft|submission|presentation)\/[\w.\-\u4e00-\u9fff]+\.md$/.test(p) && safePath(p));
      return { id: key, targets, decision: states.get(key) ?? "draft" };
    }),
  };
}

export async function loadDesk(app: App, records: Map<string, Paper>): Promise<Desk> {
  const desk: Desk = { projects: [], papers: [], knowledge: [], warnings: [], candidates: new Map(), learning: [] };
  const files = app.vault.getMarkdownFiles().filter(f => safePath(f.path));
  const adapter = app.vault.adapter;
  const literature = new Map<string, TFile[]>();
  for (const file of files) {
    const path = file.path;
    const target = { path, label: file.basename };
    if (/^(concepts|methods|synthesis|questions|references)\//.test(path)) desk.knowledge.push(target);
    if (/^(04_Source_Notes\/Learning_Notes|30_Projects\/(?!Registry\/)[^/]+)\//.test(path)) desk.learning.push(target);
    if (!path.startsWith(MANUSCRIPTS + "/")) continue;
    const id = path.split("/")[2] ?? "";
    if (!idPattern.test(id)) continue;
    if (!literature.has(id)) literature.set(id, []);
    if (/\/literature\/(candidates|routes)\/[^/]+\.md$/.test(path)) literature.get(id)!.push(file);
  }
  for (const [id, nodes] of literature) {
    const dir = MANUSCRIPTS + "/" + id;
    try {
      const info = JSON.parse(await adapter.read(dir + "/workspace.json"));
      if (info.project_id !== id || info.schema_version !== 1) throw Error("id");
      const claims = parseClaims(await adapter.read(dir + "/claim_map.md"));
      const paper: Manuscript = { dir, id, title: String(info.title || id), stage: String(info.status),
        authorized: info.results_authorized === true, bindings: info.source_bindings ?? {},
        claims, routes: [] as Route[] };
      desk.papers.push(paper);
      paper.routes = await loadRoutes(app, dir, nodes, desk, records);
      const register = dir + "/outputs/manifest.json";
      if (await adapter.exists(register)) {
        const log = dir + "/decisions.md";
        paper.outputs = outputDesk(id, await adapter.read(register), await adapter.exists(log) ? await adapter.read(log) : "");
      }
    } catch { desk.warnings.push(id); }
  }
  for (const file of files.filter(f => f.parent?.path === REGISTRY)) {
    try {
      const fm = metadata(await app.vault.cachedRead(file)), id = file.basename;
      if (fm.type !== "research_project" || !idPattern.test(id) || id !== fm.research_project_id) throw Error("card");
      const papers = list(fm.manuscripts);
      const project: Project = { id, papers, path: file.path, label: String(fm.title || id),
        status: String(fm.status), sources: [] };
      const bound = desk.papers.filter(p => papers.includes(p.id));
      if (bound.length !== papers.length) desk.warnings.push(id);
      for (const name of list(fm.source_bindings)) {
        if (!/^[\w-]+$/.test(name)) throw Error("binding");
        const states = bound.map(p => p.bindings[name]?.status);
        const status = fm.sync_mode === "paused" || states.includes("deferred_by_user") ? "deferred_by_user" :
          states.includes("unavailable") ? "unavailable" : states.includes("commit_pinned") ? "commit_pinned" : "unbound";
        const source: Project["sources"][number] = { name, status };
        project.sources.push(source);
        const path = "_meta/project_snapshots/" + id + "/" + name + ".json";
        if (!await adapter.exists(path)) continue;
        const data = JSON.parse(await adapter.read(path));
        if (data.schema_version !== 1 || data.source !== name || data.project !== id) throw Error("snapshot");
        const current = data.snapshots[data.snapshots.length - 1];
        if (!current) continue;
        source.date = current.captured_at;
        for (const paper of bound) {
          for (const claim of paper.claims) {
            const prefix = "project:" + name + "@";
            if (claim.refs.some(r => r.startsWith(prefix) && !r.startsWith(prefix + current.commit + ":"))) {
              claim.status = "needs_revalidation";
            }
          }
        }
      }
      desk.projects.push(project);
    } catch { desk.warnings.push(file.basename); }
  }
  return desk;
}
