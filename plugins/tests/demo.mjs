import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { build } from "esbuild";
const b = await build({entryPoints:["src/review.ts"],write:false,bundle:true,format:"esm"});
const {ReviewStore,diff,reanchor,nextId}=await import("data:text/javascript;base64,"+Buffer.from(b.outputFiles[0].contents).toString("base64"));
import {readFileSync,mkdirSync,writeFileSync} from "node:fs";
import {dirname} from "node:path";
const root="../examples/", project="07_Writing/Manuscripts/agent-lab";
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

const baseline=project+"/reading/已确认稿.md";
files.set(baseline,readFileSync(root+baseline,"utf8"));
const Clock=Date;globalThis.Date=class extends Clock {constructor(...t){super(...(t.length?t:["2026-12-28T07:00:00Z"]))} static now(){return Clock.parse("2026-12-28T07:00:00Z")}};
const store=new ReviewStore({vault},project);
await store.init();
for (const [i,comment,extra] of [[1,"请说明命中后的分母。","Among retrieved passages, 3 of 5 supported the claim."],[2,"请明确教学示例的适用范围。","These six fictional cases illustrate a counting rule. They cannot estimate real agent accuracy."]]){
 const w=await store.start((await store.list()).current);
 reanchor(w,w.text+"\n"+extra+"\n");
 const quote="Five claims", start=w.text.indexOf(quote);
 assert(start>=0);
 w.comments.push({id:nextComment(w,i),quote,start,end:start+quote.length,text:comment,status:"open",replies:[]});
 w.rev=await store.save(w);
 await store.submit(w,"Demo · "+extra);
}
function nextComment(w,i){return "00"+i}
assert.equal((await store.list()).versions.length,3);
for(const [p,b] of files) if(p.startsWith(dir+"/")){mkdirSync(dirname(root+p),{recursive:true});writeFileSync(root+p,b)}
