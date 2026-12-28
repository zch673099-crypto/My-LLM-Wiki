import assert from "node:assert/strict";
import { fixture } from "./vault.mjs";
import { Library } from "../src/store";
import { outputDesk } from "../src/projects";
import { Navigator, locate } from "../src/navigation";
import { activity, filterPapers, safePath, stage, venue, resume } from "../src/model";
import { buildDailyGroups, dailyPage } from "../src/views/dailyTimeline";

const data = fixture();
const {app, files, writes, reads, leaves} = data;
const lib = new Library(app);
await lib.refresh();
assert.equal(lib.records.length, 49);
assert.equal(lib.stale, true);
const pool = lib.byId.get("src_0");
assert.equal(stage(pool), "in_progress");
assert.match(resume(pool), /R1\.L1.*§2/);
const retained = { ...pool, workflow_mode: "retain_only", checkpoint: undefined };
assert.equal(stage(retained), "retain_only");
assert.match(resume(retained), /不启动精读/);
assert.match(resume({ ...pool, warning: "checkpoint" }), /进度冲突/);
assert.match(resume({ ...pool, checkpoint: { ...pool.checkpoint, paused: true } }), /不恢复/);
assert.match(venue(pool), /T1/);
assert.equal(filterPapers(lib.records, lib.words, "多变量 Pool", "in_progress").length, 1);
assert.equal(filterPapers(lib.records, lib.words, "多变量", "not_started").length, 0);
assert.equal(dailyPage(lib.groups, 0, 30).groups.flatMap(g => g.papers).length, 30);
assert.equal(lib.groups[0].stats.total, 49);
const event = { source_id: "src_0", timestamp: "2026-01-01", field: "reading_status" };
const history = [{...event, voided: true}, {...event, event_id: "old"},
  {event: "event_voided", target_event_id: "old"}, event];
assert.deepEqual(activity(history.map(e => JSON.stringify(e)).join("\n")), [
  {source_id: "src_0", date: "2026-01-01", event: "reading_status"},
]);
assert.equal(activity('{"timestamp":"2026-01-01T00:00Z","field":"priority","source_id":"x"}')[0].event, "priority");
assert.equal(activity('{"occurred_at":"2026-01-01","event":"received","source_id":"x"}')[0].date, "2026-01-01");
await lib.ensureDesk();
assert.equal(lib.desk.projects.length, 2);
assert.deepEqual(lib.desk.warnings, []);
assert.equal(lib.desk.projects[0].sources[0].status, "deferred_by_user");
assert.equal(lib.desk.papers[0].authorized, false);
assert.deepEqual(lib.desk.papers[0].outputs.results.map(r => r.decision), ["recorded", "draft"]);
assert.deepEqual(lib.desk.papers[0].outputs.results[1].targets, []);
assert.throws(() => outputDesk("paper", '{"schema_version":1,"project_id":"another"}', ""));
assert.throws(() => outputDesk("paper", "{}", ""));
assert.deepEqual(outputDesk("paper", '{"schema_version":1,"project_id":"paper"}', "").results, []);
assert.ok(!reads.some(p => String(p).includes("private.md")));
assert.equal(lib.desk.papers[0].routes[0].closed, 1);
assert.equal(lib.desk.papers[0].routes[0].order.length, 2);
assert.equal(lib.desk.papers[0].routes[1].locked, true);
assert.equal(lib.desk.candidates.get("src_0")[0].related[0].label, "前驱 · a");
const override = fixture();
const candidate = "07_Writing/Manuscripts/paper/literature/candidates/b.md";
const waiver = JSON.stringify({source_id: "src_0", closure_override: "waived", closure_override_confirmed: true, closure_override_reason: "另读"});
override.files.set(candidate, override.files.get(candidate).replace('{"source_id":"src_0"}', waiver));
const altered = new Library(override.app);
await altered.refresh();
await altered.ensureDesk();
assert.equal(altered.desk.papers[0].routes[1].locked, false);
const branch = "07_Writing/Manuscripts/paper/literature/routes/B1.md";
override.files.set(branch, override.files.get(branch).replace('"parent_route_id":', '"locked_until_route_id":"wrong","parent_route_id":'));
altered.invalidate(branch);
await altered.ensureDesk();
assert.equal(altered.desk.papers[0].routes[1].locked, true);
assert.ok(altered.desk.warnings.length);
assert.equal(reads.some(p => !safePath(p) || p.includes("local_sources")), false);
console.log("PASS: index/guard, timeline, bilingual filter, T1, local projects, locked branch, relation labels");

for (const path of ["../file", "D:/a", ".git/config", "a/b:ads", "\\\\server", "a.local.json", "local_sources.json"]) {
  assert.equal(safePath(path), false);
}
for (const field of ["audit_status", "deep_read_status", "wiki_status", "results_authorized", "__proto__"]) {
  await assert.rejects(lib.edit(pool, field, "completed"), /protected/);
}
await assert.rejects(lib.edit(pool, "priority", "urgent"), /invalid/);
const lock = ".ai-lock.json";
files.set(lock, "active");
await assert.rejects(lib.edit(pool, "priority", "high"), /writer/);
files.delete(lock);
const original = files.get(pool._record_path);
files.set(pool._record_path, original.replace('"record_schema_version":1', '"record_schema_version":99'));
await assert.rejects(lib.edit(pool, "priority", "high"), /version/);
await lib.refresh(true);
assert.ok(lib.byId.get("src_0").warning);
files.set(pool._record_path, original);
await lib.refresh(true);
const fresh = lib.byId.get("src_0");
app.beforeChange = fm => { fm.priority = "low"; };
await assert.rejects(lib.edit(fresh, "priority", "high"), /concurrent/);
app.beforeChange = undefined;
assert.deepEqual(writes, []);
await lib.edit(fresh, "priority", "high");
assert.equal(lib.byId.get("src_0").priority, "high");
await lib.refresh(true);
assert.equal(lib.byId.get("src_0").priority, "high");
assert.equal(lib.events.length, data.events.length + 1);
assert.ok(files.get(pool._record_path).endsWith("# Article\n"));
app.vault.adapter.append = async () => { throw Error("disk"); };
await lib.edit(lib.byId.get("src_0"), "reading_status", "abstract");
assert.ok(lib.historyIncomplete);
await lib.refresh(true);
assert.equal(lib.byId.get("src_0").reading_status, "abstract");
assert.equal(lib.events.length, data.events.length + 1);
assert.deepEqual(writes, [pool._record_path, "_meta/reading_events.jsonl", pool._record_path]);
files.set("_meta/literature_index.json", '{"version":99}');
await lib.refresh(true);
assert.equal(lib.records.length, 49);
assert.ok(lib.warnings.includes("index"));
console.log("PASS: protected fields, schema/lock/CAS, no stale overwrite, partial history, invalid index");

assert.equal(locate("Intro\n2 Methods\n2.1 Options", "§2"), 1);
assert.equal(locate("Earth\n## 2 方法", "§2"), 1);
const columns = "left 2 Materialsandmethods\ntext\nleft 2.1 Studyareaanddataset";
assert.equal(locate(columns, "§2"), 0);
assert.equal(locate(columns + "\n" + columns, "§2"), undefined);
assert.equal(locate("left 2 Materialsandmethods\nResults", "§2"), undefined);
assert.equal(locate("x\nMore ^anchor", "^anchor"), 1);
assert.equal(locate("x\nMore", "L2"), 1);
assert.equal(locate("Figure 2 The thing\nFigure 2 The other", "Figure 2"), undefined);
const nav = new Navigator(app, () => "en");
await nav.compare(pool);
assert.deepEqual(leaves.map(l => l.mode), ["tab", "split", "split"]);
assert.equal(leaves[0].ephemeral.line, 1);
assert.equal(leaves[1].ephemeral.line, 1);
await nav.compare(pool);
await nav.open("missing.md");
assert.equal(leaves.length, 3);
await nav.open(pool.raw_file, "p.2");
assert.equal(leaves[3].ephemeral.subpath, "#page=2");
const copy = "07_Writing/Manuscripts/paper/reading/已确认稿.md";
const reader = await nav.open(copy);
assert.equal(reader.state.state.mode, "preview");
assert.equal(await nav.open(copy), reader);
assert.equal(await nav.open("07_Writing/Manuscripts/empty/reading/已确认稿.md"), undefined);
assert.equal(leaves.length, 5);
console.log("PASS: validated headings, text, blocks, lines, PDF page, split and leaf reuse");

const p95 = xs => +xs.sort((a,b) => a-b)[Math.ceil(.95 * xs.length)-1].toFixed(2);
for (const size of [49, 1000, 5000]) {
  const input = fixture(size);
  const cold = [], warm = [], group = [], search = [], edit = [];
  for (let n = 0; n < 20; n++) {
    const start = performance.now();
    const library = new Library(input.app);
    await library.refresh();
    const a = performance.now();
    library.invalidate("_meta/literature_index.json");
    await library.refresh();
    const b = performance.now();
    const daily = buildDailyGroups(library.records, library.events);
    const c = performance.now();
    const matches = filterPapers(library.records, library.words, "模型诊断 1", "");
    const d = performance.now();
    await library.edit(library.byId.get("src_0"), "priority", n % 2 ? "medium" : "low");
    const e = performance.now();
    assert.equal(library.records.length, size);
    assert.ok(matches.length && daily.length);
    cold.push(a-start); warm.push(b-a); group.push(c-b); search.push(d-c); edit.push(e-d);
  }
  const metrics = {size, runs: 20, cold: p95(cold), warm: p95(warm), group: p95(group),
    search: p95(search), edit: p95(edit)};
  console.log("In-memory p95 ms:", JSON.stringify(metrics));
}
