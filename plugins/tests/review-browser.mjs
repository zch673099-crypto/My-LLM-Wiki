// Synthetic browser-only integration test. No access to vault files.
import { EditorView } from "@codemirror/view";
import { AuthorView, AUTHOR } from "../src/views/author";
import { HistoryView, HISTORY } from "../src/views/history";
import { exportDocx, importDocx } from "../src/word";
import { messages } from "obsidian";

const check=(value,label)=>{if(!value)throw Error(label+" "+messages.join(";"));};
const root=document.createElement("div");
root.style.cssText="height:700px;width:100%;overflow:auto";
document.body.append(root);
const output=document.querySelector("output");
const proto=Element.prototype;
proto.createEl=function(tag,opts={}){
  if(typeof opts==="string")opts={cls:opts};
  const e=document.createElement(tag);
  if(opts.cls)e.className=opts.cls;
  for(const k of ["type","placeholder","value"])if(opts[k]!=null)e[k]=opts[k];
  if(opts.text!=null)e.textContent=opts.text;
  this.append(e);return e;
};
proto.createDiv=function(o){return this.createEl("div",o);};
proto.createSpan=function(o){return this.createEl("span",o);};
proto.empty=function(){this.replaceChildren();};
proto.addClass=function(...x){this.classList.add(...x);};
proto.toggleClass=function(k,b){this.classList.toggle(k,b);};
proto.setText=function(t){this.textContent=t;};
proto.appendText=function(t){this.append(t);};
const dir="07_Writing/Manuscripts/test",folder=dir+"/reviews/改稿/";
const files=new Map(),folders=new Set();
const localStore=new Map();
const app={loadLocalStorage:key=>localStore.get(key),saveLocalStorage:(key,value)=>value===null?localStore.delete(key):localStore.set(key,structuredClone(value)),vault:{
  adapter:{read:async p=>files.get(p),exists:async p=>files.has(p)||folders.has(p),
    list:async p=>({files:[...files.keys()].filter(x=>x.startsWith(p+"/")),folders:[...folders].filter(x=>x.startsWith(p+"/"))})},
  getFileByPath:path=>files.has(path)?{path}:null,
  createFolder:async p=>folders.add(p),create:async(p,s)=>{check(!files.has(p),"overwrite");files.set(p,s);},
  process:async(f,cb)=>files.set(f.path,cb(files.get(f.path)))
}};
let view;
const leaf={app,el:root,detach:()=>view.onClose?.(),setViewState:async({type,state})=>{
  view=new (type===AUTHOR?AuthorView:HistoryView)(leaf,()=>"zh");
  await view.setState(state,{});
}};
app.workspace={getLeavesOfType:()=>[],getLeaf:()=>leaf,revealLeaf:async()=>{}};
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const button=t=>[...root.querySelectorAll("button")].find(b=>b.textContent===t);
async function click(t,ready){
  const b=button(t);check(b,"missing "+t+" "+root.innerText.slice(0,120));b.click();
  if(!ready)return wait(70);
  for(let attempt=0;attempt<120;attempt++){
    if(ready())return;
    await wait(15);
  }
  check(false,"timeout "+t+" "+root.innerText.slice(0,120));
}
async function run(){
  const c={id:"C1",start:2,end:6,quote:"研究\n水",author:"作者",date:"2026-01-01",text:"示例<甲>",status:"resolved",replies:[{author:"AI",text:"建议",date:"2026-01-02"}]};
  const w={parent:"20261218-01_abc",text:"初稿研究\n水头",comments:[c]};
  for(const mode of ["clean","comments","changes"]){
    const back=await importDocx(await exportDocx(w,"初稿说明\n水头",mode));
    check(back.text===w.text&&back.parent===w.parent,"Word text "+mode);
    if(mode==="clean")check(!back.comments.length,"clean");
    else {
      const a=back.comments[0];
      check(a?.quote===c.quote&&a.text===c.text&&a.status===c.status&&a.replies[0]?.text==="建议","thread");
    }
  }
  const sample="坐标 $x$ 与 $y=-200\\sim-100$ m ± ≤\n$$\n\\sqrt{\\frac{1}{n}\\sum_{i=1}^n h_i^2}\\tag{1}\n$$\n|量|单位|\n|---|---|\n|$h_i$|m|\n结束";
  for(const mode of ["clean","comments","changes"]){
    const notes=[],doc=await exportDocx({...w,text:sample,comments:[{...c,start:0,end:2,quote:"坐标"}]},sample,mode,notes);
    const back=await importDocx(doc,sample);
    check(!notes.length&&!back.blocked&&back.text===sample,"math roundtrip "+mode+JSON.stringify(back.warnings));
    check((await importDocx(doc,sample.replace("$x$","$z$"))).blocked,"changed object guard");
  }
  for(const mode of ["comments","changes"]){
    const notes=[],text="轴 $h_i$。";
    const doc=await exportDocx({...w,text,comments:mode==="comments"?[{...c,start:5,end:6,quote:"i"}]:[]},"轴 $h_j$。",mode,notes);
    const back=await importDocx(doc,text);
    check(notes.length===1&&back.text===text&&!back.blocked,"internal formula range "+mode);
    if(mode==="comments")check(back.comments[0]?.quote==="i","internal comment");
  }
  const section='井网（$W_0$ 和 $W_1$）。\n\n<div class="mlwlt-figure-gap" aria-hidden="true"><br><br></div>\n\n**表1  空间参数化**\n\n|模型|参数|\n|---|---:|\n|P|6|\n';
  for(const mode of ["comments","changes"]){
    const warnings=[],loc=[];
    const orphan={...c,orphan:true,quote:"旧摘录",start:11,end:14};
    const doc=await exportDocx({...w,text:section,comments:[orphan]},section,mode,warnings,loc);
    const back=await importDocx(doc,section,loc.join(","));
    check(warnings.length===1&&!back.blocked&&back.text===section,"section roundtrip "+mode);
    const note=back.comments[0];
    check(note.orphan&&note.quote===orphan.quote&&note.text===c.text&&note.replies.length===1,"detached thread");
  }
  const heading="## Abstract\n\n文稿";
  const headingWarnings=[];
  const headingDoc=await exportDocx({...w,text:heading,comments:[{...c,start:3,end:11,quote:"Abstract"}]},heading,"comments",headingWarnings);
  const headingBack=await importDocx(headingDoc,heading);
  check(!headingWarnings.length&&headingBack.text===heading&&headingBack.comments[0].quote==="Abstract","heading comment");
  output.textContent="Word OK";
  const body="# 草稿\n## A\n合成测试正文\n"+"观测井与流量。".repeat(8).concat("\n").repeat(150);
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(body))),b=>b.toString(16).padStart(2,"0")).join("");
  files.set(dir+"/reading/已确认稿.md",body+"<!-- accepted-copy:"+hash+" -->\n");
  files.set(dir+"/reviews/基础初稿.md","# 草稿\n![["+dir+"/reading/已确认稿#A]]\n## B\n待补充");
  await leaf.setViewState({type:HISTORY,state:{dir}});
  check(JSON.parse(files.get(folder+"current.json")).versions.length===2,"seed");
  await click("阅读",()=>root.querySelector(".mlwlt-reading-nav select"));
  const toc=root.querySelector(".mlwlt-reading-nav select");
  const sectionIndex=Array.from(toc.options).findIndex(o=>o.text.trim()==="B");
  check(sectionIndex>0&&!toc.hidden,"reading contents");
  toc.selectedIndex=sectionIndex;toc.dispatchEvent(new Event("change"));
  check(root.scrollTop>0&&toc.selectedIndex===0,"jump to section");
  toc.selectedIndex=1;toc.dispatchEvent(new Event("change"));
  check(root.scrollTop<200,"jump to top");
  await click("← 稿件版本",()=>button("开始批注"));
  const live=()=>EditorView.findFromDOM(root.querySelector(".cm-content"));
  const select=(start,end=start)=>{
    const v=live();v.focus();
    v.dispatch({selection:{anchor:start,head:end},scrollIntoView:true});
  };
  const type=async value=>{
    check(document.execCommand("insertText",false,value),"native typing");
    await wait(70);
  };
  await click("开始批注",()=>root.querySelector(".cm-content"));
  check(live().state.doc.toString().includes("待补充"),"draft");
  files.set(".ai-lock.json","{}");
  view.change();
  check(!await view.flush()&&localStore.size===1,"preserve input during lock");
  files.delete(".ai-lock.json");
  check(await view.flush()&&!localStore.size,"clear only after save");
  select(0);
  live().dispatch(live().state.replaceSelection(section));
  select(0);await wait(120);
  const editorToc=root.querySelector('select[aria-label="稿件目录"]');
  editorToc.dispatchEvent(new Event("focus"));
  check(Array.from(editorToc.options).some(o=>o.text.includes("表1")),"current table in contents");
  check(root.querySelector(".ma-live .ma-format-table td")?.textContent==="P","live table");
  check(root.querySelector(".ma-live .ma-gap")&&!root.querySelector(".cm-content").textContent.includes("mlwlt-figure-gap"),"hide gap");
  check(root.querySelector(".ma-live strong")?.textContent==="表1  空间参数化","caption");
  check(root.querySelector(".ma-equation")?.textContent==="W_0","cold math engine");
  await click("撤销");
  select(0);
  live().dispatch(live().state.replaceSelection("坐标 $x$ 与 $y=-200\\sim-100$ m\n$$\nh_i\n$$\n"));
  select(0);await wait(100);
  check(root.querySelector(".ma-equation")?.textContent==="x","live inline");
  root.querySelector(".ma-equation").dispatchEvent(new MouseEvent("mousedown",{bubbles:true,cancelable:true}));
  await wait(80);
  check(root.querySelector(".cm-content").textContent.includes("$x$"),"edit math");
  await click("撤销");
  const i=live().state.doc.toString().indexOf("测试");
  select(i,i+2);
  await click("＋批注");
  const area=root.querySelector(".ma-side textarea");
  area.value="复查";area.dispatchEvent(new Event("input"));
  const enter=(el,opts={})=>el.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true,cancelable:true,...opts}));
  check(enter(area,{isComposing:true})&&enter(area,{shiftKey:true}),"IME and newline");
  check(!enter(area),"Enter publish");
  await wait(90);
  check(getComputedStyle(root.querySelector(".ma-comment")).backgroundColor.includes("148, 91, 246"),"purple");
  view.connect();
  check(root.querySelector(".ma-anchor")?.textContent==="测试"&&root.querySelector("[data-note]"),"anchor");
  check(!root.querySelector("svg.ma-wire"),"default hides wires");
  let copied="";
  Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText:async text=>{copied=text;}}});
  for(const line of [70,110]){
    const v=live(),pos=v.state.doc.line(line).from;
    select(pos,pos+3);
    v.scrollDOM.scrollTop=v.lineBlockAt(pos).top-160;
    await wait(140);
    v.measure();
    const y=v.coordsAtPos(pos).top,top=v.scrollDOM.scrollTop;
    check(top>0,"long manuscript scrolled "+[v.state.doc.lines,v.scrollDOM.clientHeight,v.scrollDOM.scrollHeight,pos]);
    await click("＋批注");
    const field=root.querySelector(".ma-side textarea");
    field.value="私人意见"+line;field.dispatchEvent(new Event("input"));
    if(line===70)enter(field);else await click("发布");
    await wait(150);
    const after=v.coordsAtPos(pos).top;
    check(v===live()&&Math.abs(v.scrollDOM.scrollTop-top)<=1&&Math.abs(after-y)<=1,"stable comment viewport "+[line,top,v.scrollDOM.scrollTop,y,after]);
  }
  const boxes=[...root.querySelectorAll(".ma-side [data-note] input[type=checkbox]")];
  const ids=boxes.map(b=>b.closest("[data-note]").dataset.note);
  check(boxes.length===3&&button("批量与 AI 讨论").disabled,"batch starts empty");
  boxes[2].click();boxes[0].click();
  const firstCard=boxes[0].closest("[data-note]");
  firstCard.querySelector("p").click();
  await wait(180);
  live().measure();view.connect();
  const visible=el=>{
    if(!el)return false;
    const rect=el.getBoundingClientRect(),pane=live().scrollDOM.getBoundingClientRect();
    return rect.bottom>pane.top&&rect.top<pane.bottom;
  };
  check(firstCard.classList.contains("ma-active")&&visible(root.querySelector(".ma-comment.ma-focus")),"comment card jumps to text "+live().scrollDOM.scrollTop);
  check(boxes[2].checked&&boxes[0].checked&&firstCard.isConnected,"jump preserves checked cards");
  await click("批量与 AI 讨论 (2)");
  check(copied.includes(ids[0]+"、"+ids[2])&&!copied.includes(ids[1])&&!copied.includes("私人意见")&&!copied.includes("复查"),"batch only selected IDs");
  delete navigator.clipboard;
  select(i);live().scrollDOM.scrollTop=0;await wait(90);
  await click("暂存退出");
  await leaf.setViewState({type:AUTHOR,state:{dir}});
  check(root.textContent.includes("复查"),"restore");
  const revisionsOn=()=>{
    const viewMode=root.querySelector('select[aria-label="稿件视图"]');
    viewMode.selectedIndex=1;viewMode.dispatchEvent(new Event('change'));
    const lines=root.querySelector('.ma-options select');
    lines.selectedIndex=0;lines.dispatchEvent(new Event('change'));
  };
  revisionsOn();
  const start=live().state.doc.toString().indexOf("待补充");
  select(start,start+3);
  await type("新增一段");
  check(root.querySelector(".ma-live del")?.textContent==="待补充","deletion");
  check(root.querySelector(".ma-live ins")?.textContent==="新增一段","insertion");
  check(root.querySelectorAll(".ma-revision").length===2,"revision cards");
  view.connect();
  if(root.clientWidth>800){
    for(let attempt=0;attempt<8&&!root.querySelector("path.ma-redline");attempt++){
      await wait(40);view.connect();
    }
    check(root.querySelector("path.ma-redline"),"redline");
  }
  const revision=tag=>root.querySelector(".ma-revision "+tag).closest(".ma-revision");
  for(const tag of ["del","ins"]){
    live().scrollDOM.scrollTop=0;
    await wait(100);
    const card=revision(tag);
    card.querySelector(tag).click();
    await wait(180);
    live().measure();view.connect();
    check(card.classList.contains("ma-active")&&visible(root.querySelector(".ma-live "+tag+".ma-focus")),"jump to "+tag);
  }
  const cancel=async tag=>{
    [...revision(tag).querySelectorAll("button")].find(b=>b.textContent==="取消").click();
    await wait(80);
  };
  await cancel("ins");
  check(!root.querySelector(".ma-live ins")&&root.querySelector(".ma-live del"),"cancel insertion alone");
  await cancel("del");
  check(live().state.doc.toString().includes("待补充")&&!root.querySelector(".ma-revision"),"restore deleted");
  const row=live().state.doc.line(4),replacement="观测井与流量。对比观测井与流量。";
  const pair=()=>{
    check(root.querySelectorAll(".ma-revision").length===2&&
      revision("del").querySelector("del").textContent===row.text&&
      revision("ins").querySelector("ins").textContent===replacement,"whole replacement");
    const style=tag=>getComputedStyle(revision(tag).querySelector(tag));
    check(style("del").color!==style("ins").color&&style("ins").textDecorationLine==="underline"&&
      style("del").textDecorationLine==="line-through","distinct marks");
  };
  select(row.from,row.to);
  live().dispatch(live().state.replaceSelection(""));
  live().dispatch(live().state.replaceSelection(replacement));
  await wait(90);pair();
  await cancel("del");
  check(!root.querySelector(".ma-revision del")&&live().state.doc.line(4).text===row.text+replacement,"restore old only");
  await cancel("ins");
  select(row.from,row.to);
  live().dispatch(live().state.replaceSelection(replacement));
  await wait(90);pair();
  await click("暂存退出");
  await leaf.setViewState({type:AUTHOR,state:{dir}});
  revisionsOn();await wait(100);pair();
  await cancel("ins");await cancel("del");
  check(live().state.doc.line(4).text===row.text&&!root.querySelector(".ma-revision"),"restore paragraph");
  select(start,start+3);
  await type("新增一段");
  live().dispatch(live().state.replaceSelection("\n\n新增第二段"));
  await click("暂存退出");
  await leaf.setViewState({type:AUTHOR,state:{dir}});
  check(live().state.doc.toString().includes("新增第二段")&&!live().state.doc.toString().includes("待补充"),"saved edits");
  check(!root.querySelector(".ma-live ins"),"default clean editor");
  revisionsOn();
  select(start,live().state.doc.length);
  document.execCommand("delete");
  await wait(80);
  select(i);live().scrollDOM.scrollTop=0;await wait(90);
  check(!root.querySelector(".ma-live ins")&&root.querySelector(".ma-comment")?.textContent==="测试","delete");
  select(i);
  await type("的");
  check(root.querySelector(".ma-comment")?.textContent==="测试","shift");
  await type("连续");
  for(let k=0;k<2;k++){
    document.execCommand("delete");
    await wait(60);
  }
  check(live().state.doc.toString().includes("合成的测试")&&root.querySelector(".ma-live ins")?.textContent==="的","backspace");
  await click("撤销");
  await click("重做");
  check(live().state.doc.toString().includes("合成的测试"),"undo redo");
  const note=revision("ins").querySelector("textarea");
  note.value="补充连接词";note.dispatchEvent(new Event("input"));
  enter(note);await wait(80);
  check(revision("ins").textContent.includes("已发布"),"publish insertion");
  enter(revision("del").querySelector("textarea"));await wait(80);
  check(revision("del").textContent.includes("已发布"),"publish deletion");
  // Deliver an independent change during the same editing session.
  await wait(750);
  const old=JSON.parse(files.get(folder+"working.json"));
  const text=live().state.doc.toString();
  const newHeading=text.split("\n").find(x=>x.startsWith("# "));
  check(newHeading&&text.indexOf(newHeading)===text.lastIndexOf(newHeading),"unique synthetic newHeading");
  const packet=JSON.stringify({project:"test",parent:old.parent,started:old.started,rev:old.rev,
    confirmed:true,before:newHeading,after:"# 复核稿",prefix:"",suffix:"",reason:"已确认标题"});
  const token=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(packet))),x=>x.toString(16).padStart(2,"0")).join("");
  folders.add(folder+"incoming");
  files.set(folder+"incoming/"+token+".json",packet);
  live().focus();
  await click("检查 AI 修改");
  await wait(1700);
  const received=JSON.parse(files.get(folder+"working.json"));
  check(received.received?.includes(token)&&received.text===text.replace(newHeading,"# 复核稿")&&
    received.cleanBase.includes("# 复核稿")&&received.comments.length===old.comments.length,"delivery + author edits");
  await click("提交本轮");await click("确认提交",()=>button("本轮修改"));
  const {versions,current}=JSON.parse(files.get(folder+"current.json"));
  check(versions.length===3&&versions[2].id===current&&versions[2].parent===versions[1].id,"submit");
  await click("本轮修改",()=>root.querySelector("ins"));check(root.textContent.includes("复查"),"history");
  check(root.textContent.includes("补充连接词"),"published notes in history");
  output.textContent="PASS Word and review UI "+root.clientWidth;
  root.remove();
}
run().catch(e=>output.textContent+=" FAIL "+e.message+" "+e.stack?.slice(0,150));
