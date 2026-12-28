import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { build } from "esbuild";
const b = await build({entryPoints:["src/review.ts"],write:false,bundle:true,format:"esm"});
const {ReviewStore,diff,reanchor,nextId}=await import("data:text/javascript;base64,"+Buffer.from(b.outputFiles[0].contents).toString("base64"));
const now=Date.parse("2026-12-31T16:01:00Z");
assert.equal(nextId(["20261231-98"],now),"20270101-01");
assert.equal(nextId(["20270101-99"],now),"20270101-100");
for(const [a,c] of [["𠀀改。","𠀀改了。"],["abc",""],["aa\nbb\n","bb\naa\n"],["","new"]]){
  assert.equal(diff(a,c).map(v=>v.old).join(""),a);
  assert.equal(diff(a,c).map(v=>v.new).join(""),c);
}
const project="07_Writing/Manuscripts/test";
const lead="模拟段落\n".repeat(1600)+"甲".repeat(2000);
const tail="乙".repeat(2000)+"\n下一段".repeat(1600);
assert.deepEqual(diff(lead+"旧"+tail,lead+"新"+tail).filter(d=>d.old!==d.new),[{old:"旧",new:"新"}]);
const dir=project+"/reviews/改稿";
const files=new Map(), folders=new Set();
let broken=false;
const adapter={
  read:async p=>{assert(files.has(p));return files.get(p);},
  exists:async p=>files.has(p)||folders.has(p),
  list:async p=>({folders:[...folders].filter(q=>q.startsWith(p+"/"))})
};
const vault={
  adapter,createFolder:async p=>{assert(!folders.has(p));folders.add(p);},
  getFileByPath:p=>files.has(p)?{path:p}:null,
  create:async(p,s)=>{if(broken&&p.endsWith("批注.json"))throw Error("disk");assert(!files.has(p));files.set(p,s);},
  process:async(f,cb)=>files.set(f.path,cb(files.get(f.path)))
};
const body='---\naccepted_through: "3.5"\n---\n\n# T\n## A\n💡校准\n';
const digest=createHash("sha256").update(body).digest("hex");
files.set(project+"/reading/已确认稿.md",body+"<!-- accepted-copy:"+digest+" -->\n");
files.set(project+"/reviews/基础初稿.md","# T\n![["+project+"/reading/已确认稿#A]]\n## B\n\n---\n\n### 审阅说明（不入正文）\n不要嵌入");
assert.throws(()=>new ReviewStore({vault},"../test"));
const store=new ReviewStore({vault},project);
await store.init();await store.init();
const {current,versions}=await store.list();
assert.equal(versions.length,2);
const work=await store.start(current);
assert.equal(work.text,"# T\n## A\n💡校准\n## B\n");
const start=work.text.indexOf("校准");
work.comments.push({id:"001",quote:"校准",start,end:start+2,text:"检查",status:"open",replies:[]});
reanchor(work,"新增\n"+work.text);
assert.equal(work.comments[0].start,start+3);
files.set(".ai-lock.json","busy");
await assert.rejects(store.save(work));
files.delete(".ai-lock.json");
const stale=structuredClone(work);
work.rev=await store.save(work);
await assert.rejects(store.save(stale));
broken=true;
await assert.rejects(store.submit(work,"故障测试"));
assert.deepEqual(await store.load(),work);
assert.equal((await store.list()).current,current);
broken=false;
const id=await store.submit(work,"正文与批注");
assert.equal(await store.load(),null);
assert.equal((await store.list()).current,id);
const branch=await store.start(versions[0].id);
const branchId=await store.submit(branch,"旧版返工");
assert.equal((await store.list()).current,id);
await store.setCurrent(branchId);
assert.equal((await store.list()).current,branchId);
const commentsOnly=await store.start(id);
commentsOnly.comments[0].status="resolved";
const another=await store.submit(commentsOnly,"仅批注");
assert.match((await store.list()).versions.at(-1).summary,/未变化/);
assert.equal((await store.read(id)).comments[0].status,"open");
assert.equal((await store.read(another)).comments[0].status,"resolved");
const parked=await store.start(another);
parked.draft=JSON.stringify({text:"保留未发布输入"});
parked.scroll=423;
parked.rev=await store.save(parked);
await assert.rejects(store.submit(parked,"不得提交"));
const otherWindow=new ReviewStore({vault},project);
await otherWindow.load();
const switched=await store.start(id);
assert(!switched.draft);
assert.equal((await store.parkedIds()).has(another),true);
assert.equal((await store.start(id)).rev,switched.rev);
await assert.rejects(otherWindow.start(another));
await assert.rejects(otherWindow.save(parked));
const figures=dir+"/交接/";
files.set(figures+id+".figures.json",JSON.stringify({folder:"Fig07_R1",ids:[1,2]}));
switched.rev=await store.save(switched);
const inherited=await store.submit(switched,"同图");
assert.equal(files.get(figures+inherited+".figures.json"),files.get(figures+id+".figures.json"));
const restored=await store.start(another);
assert(restored.rev>switched.rev);
assert.deepEqual(restored,{...parked,rev:restored.rev});
assert.equal((await store.parkedIds()).size,0);
await assert.rejects(otherWindow.save(parked));
reanchor(work,work.text.replace("校准",""));
assert(work.comments[0].orphan);
files.set(dir+"/"+versions[0].folder+"/稿件.md","tamper");
await assert.rejects(store.read(versions[0].id));
console.log("Review storage tests passed");
