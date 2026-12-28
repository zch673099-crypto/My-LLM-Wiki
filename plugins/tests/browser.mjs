import Tracker from "../src/main";
import { fixture } from "./vault.mjs";

const proto = Element.prototype;
proto.createEl = function(tag, opts = {}) {
  const el = document.createElement(tag);
  if (typeof opts === "string") opts = {cls:opts};
  if (opts.cls) el.className = opts.cls;
  if (opts.text != null) el.textContent = opts.text;
  for (const key of ["type", "placeholder", "value"]) if (opts[key] != null) el[key] = opts[key];
  this.append(el);
  return el;
};
proto.createDiv = function(opts) { return this.createEl("div", opts); };
proto.createSpan = function(opts) { return this.createEl("span", opts); };
proto.empty = function() { this.replaceChildren(); };
proto.addClass = function(...names) { this.classList.add(...names); };
proto.setAttr = function(key, value) { this.setAttribute(key, value); };
proto.setText = function(text) { this.textContent = text; };

const assert = (condition, message) => { if (!condition) throw Error(message); };
const data = fixture();
const { app, leaves, listeners } = data;
app.createPane = mode => document.getElementById(mode === "right" ? "right" : "center");
const side = app.createPane("right");
const main = app.createPane("tab");
const plugin = new Tracker(app);
const within = (el, page) => assert(el.scrollWidth <= el.clientWidth + 1, page + " overflow " + el.scrollWidth);
const result = document.querySelector("output");
const find = (el, label) => [...el.querySelectorAll("button")].find(b => b.textContent === label);

async function check() {
  const start = performance.now();
  plugin.onload();
  await plugin.activateView();
  await plugin.activateView(true);
  await plugin.db.ensureDesk();
  await Promise.resolve();
  const detail = leaves[0].view, center = leaves[1].view;
  center.go("home");
  assert(main.textContent.includes("§2") && main.textContent.includes("1 条论断待复核") && !main.textContent.includes("CLM-001"), "home");
  within(side, "daily");
  within(main, "home");
  const load = performance.now() - start;
  find(side, "全部").click();
  assert(side.querySelectorAll(".mlwlt-card").length === 30, "pagination");
  const input = side.querySelector("input");
  input.value = "多变量";
  input.dispatchEvent(new Event("input"));
  assert(side.querySelectorAll(".mlwlt-card").length === 1, "search");
  side.querySelector(".mlwlt-card .mlwlt-title-btn").click();
  assert(side.querySelectorAll("select").length === 2, "only personal choices");
  assert(side.textContent.includes("相关文献"), "lineage");
  within(side, "details");
  find(side, "← 返回").click();
  assert(side.querySelector("input").value === "多变量", "preserve search");
  find(side, "统计").click();
  within(side, "statistics");
  find(side, "EN").click();
  assert(main.textContent.includes("Research desk") && side.textContent.includes("Stats"), "shared language");
  find(main, "中文").click();
  for (const page of ["writing","knowledge","projects","all","stats","daily","home"]) {
    center.go(page);
    within(main, page);
    if (["writing", "projects", "home"].includes(page)) {
      assert(find(main, "批注与改稿") && find(main, "稿件版本"), "reader " + page);
      if (page === "home") assert(!main.textContent.includes("写作工作区"), "compact");
      if (page === "writing") assert(main.textContent.includes("写作资料") && main.textContent.includes("稿件管理"), "resources");
    }
    if (page === "projects") assert(main.textContent.includes("暂停读取"), "paused");
    if (page === "writing") assert(main.textContent.includes("锁定"), "branch");
  }
  center.go("knowledge");
  const knowledge = main.querySelector("input");
  knowledge.value = "证据";
  knowledge.dispatchEvent(new Event("input"));
  listeners.get("file-open")(app.vault.getAbstractFileByPath(data.records[0].reading_note));
  assert(main.querySelector("input") === knowledge && knowledge.value === "证据", "context keeps search");
  center.go("home");
  find(side, "固定").click();
  listeners.get("file-open")(app.vault.getAbstractFileByPath(data.records[1].reading_note));
  assert(side.querySelector(".mlwlt-context").textContent.includes("多变量"), "pin");
  find(side, "取消固定").click();
  detail.go("daily");
  assert(!data.writes.length, "no writes on navigation");
  await plugin.activateView();
  assert(leaves.length === 2, "native tab reuse");
  const base = "07_Writing/Manuscripts/paper/";
  const inputs = [base+"reading/已确认稿.md",base+"reviews/全稿优化讨论稿.md"];
  const hash = async s => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))), b => b.toString(16).padStart(2,"0")).join("");
  data.files.set(base+"reviews/revision_annotations.json", JSON.stringify({
    version: 1, sources: await Promise.all([...inputs.map(f=>hash(data.files.get(f))), hash("")]),
    notes: {"1":[["语言润色","修改说明"]]},
    rows: [{section:"1",old:[5],new:[2],heading:true},
      {section:"1",old:[7],new:[4],start:1,note:0,edits:[[9,9,9,10],[10,13,11,13]]}]
  }));
  app.createPane = () => {
    const pane = main.createDiv();
    pane.style.cssText = "position:fixed;top:0;left:0;width:90vw;height:85vh";
    return pane;
  };
  const legacy = app.workspace.getLeaf("tab");
  await legacy.setViewState({type:"mlwlt-revision", state:{dir:base.slice(0,-1)}, active:true});
  for(let i=0;i<50 && !main.querySelector(".mlwlt-edit");i++) await new Promise(r=>setTimeout(r,10));
  const view = leaves[2].view, root = view.contentEl;
  assert(root.querySelectorAll(".mlwlt-edit").length===2 && root.textContent.includes("修改说明"),"review: "+root.textContent);
  within(root,"review");
  within(root.querySelector(".mlwlt-revbar"),"review controls");
  within(root.querySelector(".mlwlt-paper"),"review body");
  const body = root.querySelector(".mlwlt-revbody");
  const narrow = root.clientWidth <= 760;
  assert(narrow === (body.children[1].offsetTop > body.children[0].offsetTop), "responsive review");
  find(root,"›").click();
  assert(root.textContent.includes("2 / 2"),"next change");
  root.querySelector(".mlwlt-edit").click();
  assert(root.textContent.includes("1 / 2"),"mark click");
  find(root,"隐藏修改标记").click();
  assert(root.querySelector(".mlwlt-paper p").innerText==="Accepted too!","clean");
  find(root,"显示修改标记").click();
  data.files.set(inputs[1], "changed");
  await view.refresh();
  assert(root.textContent.includes("版本不匹配") && !data.writes.length,"stale review");
  root.remove();
  listeners.get("file-open")(app.vault.getAbstractFileByPath(data.records[0].reading_note));
  result.textContent = "PASS " + JSON.stringify({sidebar:side.clientWidth, center:main.clientWidth, firstMs:+load.toFixed(1)});
  for (const dispose of plugin.disposers) dispose();
  assert(!listeners.size, "remove events");
}

check().then(()=>import("./review-browser.mjs")).catch(err => { result.textContent = "FAIL " + err.message; });
