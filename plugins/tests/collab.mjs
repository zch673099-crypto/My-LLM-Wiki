import { build } from "esbuild";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
const bundle=await build({entryPoints:["src/collab.ts"],bundle:true,format:"esm",write:false});
const {receive}=await import("data:text/javascript;base64,"+Buffer.from(bundle.outputFiles[0].contents).toString("base64"));
const dir="07_Writing/Manuscripts/demo";
const hash=s=>createHash("sha256").update(s).digest("hex");
const files=new Map();
const app={vault:{adapter:{list:async()=>({files:[...files.keys()]}),exists:async()=>true,read:async path=>files.get(path)}}};
const work={text:"作者补充\n💧旧句\n另段",cleanBase:"初稿\n💧旧句\n另段",rev:5,started:"a",parent:"20261226-01",
 comments:[{id:"c",text:"建议",start:10,end:12,quote:"另段",status:"open",replies:[]}],suggestions:[]};
const queue=payload=>{
 const string=JSON.stringify({parent:work.parent,started:"a",project:"demo",rev:4,...payload});
 files.set(dir+"/reviews/改稿/incoming/"+hash(string)+".json",string);
};
const change={before:"旧句",after:"新内容",prefix:"💧",suffix:"",reason:"已核对",confirmed:true};
queue({...change,started:"b"});
assert.equal(await receive(app,dir,work),null);
queue(change);
assert.equal(await receive(app,dir,{...work,draft:"input"}),null);
const r=(await receive(app,dir,work)).work;
assert.equal(r.text,"作者补充\n💧新内容\n另段");
assert.equal(r.cleanBase,"初稿\n💧新内容\n另段");
assert.equal(r.comments[0].start,11);
assert.equal(await receive(app,dir,r),null);
assert.equal(work.comments[0].start,10);
for(const text of ["💧冲突","💧旧句\n💧旧句","💧旧句，作者调整"]){
 const conflict=(await receive(app,dir,{...work,text})).work;
 assert.equal(conflict.text,text);
 assert.ok(conflict.suggestions[0].orphan);
}
queue({confirmed:false,commentId:"c",commentDigest:hash("建议"),quote:"另段",reply:"修改建议",before:"另段",after:"另一个段落",prefix:"",suffix:"",reason:"补充"});
const reply=(await receive(app,dir,r)).work;
assert.equal(reply.comments[0].replies.length,1);
assert.equal(reply.suggestions[0].status,"pending");
assert.equal(reply.text,r.text);
console.log("PASS handoff, author edits, anchors, drafts, conflicts, retries, reply");
