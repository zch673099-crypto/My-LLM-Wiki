import type { App } from "obsidian";

type Post = { author:string; text:string; date:string };
type Anchor = {id:string; start:number; end:number; orphan?:boolean};
export type Comment = Post & Anchor & {
  quote:string; status:"open"|"resolved"|"deferred"; replies:Post[]; kind?:string;
  section?:string; prefix?:string; suffix?:string;
};
export type Suggestion = Anchor & {
  before:string; after:string; reason:string; conflictText?:string; status:"pending"|"accepted"|"rejected"; commentId?:string;
};
export type EditSpan = [number,number,number,number]; // parent from/to, draft from/to
export type Work = {
  cleanBase?:string; received?:string[];
  editSpans?:EditSpan[];
  revisionNotes?:{source:number;deleted:boolean;value:string;note:string;published:boolean}[];
  parent:string; text:string; comments:Comment[]; suggestions:Suggestion[]; rev:number;
  scroll:number; draft?:string; started?:string;
};
export const recoveryKey=(dir:string,parent:string)=>'ma-unsaved:'+dir+':'+parent;
export type Version = {id:string; parent:string; title:string; date:string; summary:string};
type Entry = Version & {folder:string; hash:string; uid:string; sourceRev:number};
type Shelf = {current:string; versions:Entry[]};

function ensure(value:unknown, why = "版本内容或索引异常"): asserts value {
  if (!value) throw Error(why);
}
async function hash(s:string) {
  const bytes = await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s));
  return Array.from(new Uint8Array(bytes), x => x.toString(16).padStart(2,"0")).join("");
}

// Bound LCS cost for long replacements; retain both originals even on coarse fallback.
type Chunk = {old:string; new:string};
export function diff(a:string,b:string): Chunk[] {
  const out:Chunk[] = [];
  function add(left:string,right:string) {
    if (!left && !right) return;
    const last = out[out.length-1];
    if (last && (last.old===last.new)===(left===right)) {
      last.old+=left; last.new+=right;
    } else out.push({old:left,new:right});
  }
  function walk(x:string[],y:string[],lines:boolean) {
    // Trim identical spans before allocating the LCS table. A single keystroke
    // in a long manuscript must not mark the entire manuscript as replaced.
    const min=Math.min(x.length,y.length);
    let head=0,tail=0;
    while(head<min&&x[head]===y[head])head++;
    while(tail<min-head&&x[x.length-tail-1]===y[y.length-tail-1])tail++;
    if(head||tail){
      const prefix=x.slice(0,head).join(""),suffix=x.slice(x.length-tail).join("");
      add(prefix,prefix);
      walk(x.slice(head,x.length-tail),y.slice(head,y.length-tail),lines);
      add(suffix,suffix);
      return;
    }
    const n=x.length, m=y.length;
    if (!n || !m || (n+1)*(m+1)>1500000) { add(x.join(""),y.join("")); return; }
    const w=m+1, t=new Uint32Array((n+1)*w);
    for(let i=n-1;i>=0;i--) for(let j=m-1;j>=0;j--) {
      const k=i*w+j;
      t[k]=x[i]===y[j]?t[k+w+1]!+1:Math.max(t[k+w]!,t[k+1]!);
    }
    let i=0,j=0;
    while (i<n || j<m) {
      if(i<n && j<m && x[i]===y[j]) { add(x[i++]!,y[j++]!); continue; }
      const p=i,q=j;
      while ((i<n || j<m) && x[i]!==y[j]) {
        const k=i*w+j;
        if(i<n && (j===m || t[k+w]!>=t[k+1]!)) i++; else j++;
      }
      const left=x.slice(p,i).join(""), right=y.slice(q,j).join("");
      if (lines && left && right) walk(Array.from(left),Array.from(right),false);
      else add(left,right);
    }
  }
  if(a===b) add(a,b);
  else walk(a.match(/[^\n]*\n|[^\n]+$/g)??[],b.match(/[^\n]*\n|[^\n]+$/g)??[],true);
  return out;
}

// JS selection indices are UTF-16 offsets into the canonical Markdown string.
export function reanchor(w:Work,text:string) {
  const old=w.text;
  if(old===text) return;
  let head=0,tail=0;
  const min=Math.min(old.length,text.length);
  while (head<min && old[head]===text[head]) head++;
  while (tail<min-head && old[old.length-tail-1]===text[text.length-tail-1]) tail++;
  for (const item of [...w.comments,...w.suggestions]) {
    if (item.orphan) continue;
    const {start,end}=item;
    const quote="quote" in item?item.quote:item.before;
    if(old.slice(start,end)!==quote) { item.orphan=true; continue; }
    let pos=-1;
    if (end<=head) pos=start;
    else if (start>=old.length-tail) pos=start+text.length-old.length;
    else if (quote && old.indexOf(quote)===old.lastIndexOf(quote) &&
      text.indexOf(quote)===text.lastIndexOf(quote)) pos=text.indexOf(quote);
    else {
      const prefix=old.slice(Math.max(0,start-24),start);
      const context=prefix+quote+old.slice(end,end+24);
      const at=text.indexOf(context);
      if(at>=0 && at===text.lastIndexOf(context)) pos=at+prefix.length;
    }
    if(pos<0 || text.slice(pos,pos+quote.length)!==quote) item.orphan=true;
    else { item.start=pos; item.end=pos+quote.length; }
  }
  delete w.editSpans;
  w.text=text;
}

export function expandDraft(dir:string,article:string,draft:string) {
  const sections=new Map<string,string>();
  for (const part of article.split(/^## /m).slice(1)) {
    const title=part.split("\n")[0]!.trim();
    ensure(!sections.has(title));
    sections.set(title,"## "+part.trim());
  }
  return draft.split(/\n---\n\s*### 审阅说明（不入正文）/)[0]!
    .replace(/^> \[!note\] 内部通读版[^\n]*\n(?:>[^\n]*\n)*/m,"")
    .replace(/!\[\[([^#\]]+)#([^\]]+)\]\]/g,(_,path,title)=>{
      ensure(path===dir+"/reading/已确认稿" && sections.has(title),"嵌入章节来源不匹配");
      return sections.get(title)!;
    }).trim()+"\n";
}

function notes(w:Work,parent:Work) {
  const changes=diff(parent.text,w.text).filter(x=>x.old!==x.new);
  const previous=new Map(parent.comments.map(c=>[c.id,JSON.stringify(c)]));
  const lines=[changes.length?"正文变更 "+changes.length+" 处":"正文未变化"];
  for(const c of w.comments) {
    if(previous.get(c.id)!==JSON.stringify(c)) lines.push(c.id+" "+(previous.has(c.id)?"更新":"新增")+" · "+c.status);
    previous.delete(c.id);
  }
  for(const id of previous.keys()) lines.push(id+" 删除");
  const summary=lines[0]+" · "+w.comments.length+" 条批注 · "+w.comments.filter(c=>c.status!=="resolved").length+" 条待处理";
  for(const s of w.suggestions.filter(s=>s.status==="accepted")) lines.push(s.id+" "+(s.commentId??"")+" "+s.reason);
  changes.forEach((c,i)=>lines.push("### M"+(i+1)+"\n\n    − "+JSON.stringify(c.old)+"\n    + "+JSON.stringify(c.new)));
  return {summary,md:lines.join("\n\n")+"\n"};
}

const conflict="工作稿已变化，请先保留输入并重新载入";
const empty=(parent="",text="",rev=0):Work=>({parent,text,rev,comments:[],suggestions:[],scroll:0});
const idOk=(id:string)=>/^\d{8}-\d{2,}$/.test(id);
function folder(id:string,parent:string){
  ensure(idOk(id) && (!parent || idOk(parent)));
  return id+(parent?"_from_"+parent:"_initial");
}
export function nextId(ids:string[],now=Date.now()) {
  const day=new Date(now+8*3600000).toISOString().slice(0,10).replace(/-/g,"");
  const n=ids.reduce((max,id)=>id.startsWith(day+"-")?Math.max(max,Number(id.slice(9))):max,0);
  return day+"-"+String(n+1).padStart(2,"0");
}
export class ReviewStore {
  private root:string;
  private seen=0;
  constructor(private app:App, private dir:string){
    ensure(/^07_Writing\/Manuscripts\/[a-zA-Z0-9][\w-]*$/.test(dir),"稿件路径异常");
    this.root=dir+"/reviews/改稿";
  }
  private get vault(){return this.app.vault;}
  private async writable(){
    for (const lock of [".ai-lock.json",".ai-lock.guard"]) {
      ensure(!await this.vault.adapter.exists(lock),"写作锁占用，稍后重试");
    }
  }
  private async replace(name:string,previous:string,next:string) {
    await this.writable();
    const path=this.root+"/"+name;
    const file=this.vault.getFileByPath(path);
    ensure(file,conflict);
    await this.vault.process(file,current=>{
      ensure(current===previous && file.path===path,conflict);
      return next;
    });
  }
  private async shelf() {
    const raw=await this.vault.adapter.read(this.root+"/current.json");
    const data:Shelf=JSON.parse(raw);
    ensure(Array.isArray(data.versions) && (!data.versions.length || data.versions.some(v=>v.id===data.current)));
    const ids=new Set<string>();
    for (const v of data.versions) {
      ensure(!ids.has(v.id) && (!v.parent || ids.has(v.parent)) && folder(v.id,v.parent)===v.folder);
      ids.add(v.id);
    }
    return {raw,data};
  }
  async list():Promise<{current:string;versions:Version[]}>{return (await this.shelf()).data;}
  async init() {
    const a=this.vault.adapter;
    const mkdir=async(path:string)=>{
      if(!await a.exists(path)){await this.writable();await this.vault.createFolder(path);}
    };
    const current=this.root+"/current.json", working=this.root+"/working.json";
    if(!await a.exists(current)){
      ensure(await a.exists(this.dir+"/reading/已确认稿.md"),"尚无阅读基线");
      await mkdir(this.dir+"/reviews");
      await mkdir(this.root);
      await this.writable();
      ensure(!(await a.list(this.root)).folders.length,"版本索引缺失，请恢复");
      if(!await a.exists(working)) await this.vault.create(working,JSON.stringify({closed:true,rev:0}));
      await this.vault.create(current,JSON.stringify({current:"",versions:[],seeding:true}));
    }
    const {raw,data}=await this.shelf();
    if (!JSON.parse(raw).seeding) return;
    const path=this.dir+"/reviews/基础初稿.md";
    let id=data.current;
    if(!id) {
      const source=(await a.read(this.dir+"/reading/已确认稿.md")).replace(/\r\n/g,"\n");
      const marker=source.match(/<!-- accepted-copy:([a-f0-9]{64}) -->\n?$/);
      ensure(marker && await hash(source.slice(0,marker.index))===marker[1],"已确认稿校验失败");
      const body=source.slice(0,marker.index).replace(/^---\naccepted_through:[^\n]+\n---\n+/,"");
      id=await this.commit(empty("",body),"最初已确认稿",true);
    }
    if(await a.exists(path)){
      const draft=(await a.read(path)).replace(/\r\n/g,"\n");
      const text=expandDraft(this.dir,(await this.read(id)).text,draft);
      await this.commit(empty(id,text),"基础初稿 · 审阅用，保留原节状态与现场空位",false);
    }else{
      const s=await this.shelf();
      await this.replace("current.json",s.raw,JSON.stringify({...s.data,seeding:false}));
    }
  }
  async read(id:string):Promise<Work>{
    const v=(await this.shelf()).data.versions.find(v=>v.id===id);
    ensure(v,"找不到稿件版本");
    const get=(name:string)=>this.vault.adapter.read(this.root+"/"+v.folder+"/"+name);
    const [manifest,text,comments,md]=await Promise.all(["manifest.json","稿件.md","批注.json","修改说明.md"].map(get));
    ensure(manifest && text!==undefined && comments && md && await hash(manifest)===v.hash);
    const m=JSON.parse(manifest);
    ensure(m.uid===v.uid && m.id===id && m.parent===v.parent && m.text===await hash(text) &&
      m.comments===await hash(comments) && m.changes===await hash(md),"历史稿指纹不符");
    const details=JSON.parse(comments);
    return {...empty(id,text),comments:details.comments,suggestions:details.suggestions,revisionNotes:details.revisionNotes??[]};
  }
  private async active(){
    const raw=await this.vault.adapter.read(this.root+"/working.json");
    // Keep parked drafts outside the editor (clipboard, undo, Word and AI).
    // Switching the active draft is a single compare-and-swap on working.json.
    const {parked={},...w}=JSON.parse(raw);
    ensure(parked && typeof parked==="object"&&!Array.isArray(parked));
    for(const [id,d] of Object.entries(parked as Record<string,Work>)){
      ensure(idOk(id)&&d.parent===id&&typeof d.text==="string"&&Array.isArray(d.comments)
        &&Array.isArray(d.suggestions)&&!('parked' in d)&&id!==w.parent);
    }
    ensure(Number.isSafeInteger(w.rev) && w.rev>=0 && (w.closed || (idOk(w.parent) && typeof w.text==="string"
      && Array.isArray(w.comments) && Array.isArray(w.suggestions))));
    return {raw,w,parked:parked as Record<string,Work>};
  }
  async parkedIds(){
    return new Set(Object.keys((await this.active()).parked));
  }
  async load():Promise<Work|null>{
    const {w}=await this.active();
    this.seen=w.rev;
    if(w.closed) return null;
    const {data}=await this.shelf();
    if(data.versions.some(v=>v.sourceRev===w.rev && v.parent===w.parent))return null;
    ensure(data.versions.some(v=>v.id===w.parent));
    return w;
  }
  async start(id:string):Promise<Work>{
    const base=await this.read(id);
    const {raw,w,parked}=await this.active();
    ensure(w.closed || w.rev===this.seen,conflict);
    if(!w.closed){
      const {data}=await this.shelf();
      ensure(data.versions.some(v=>v.id===w.parent));
      if(!data.versions.some(v=>v.sourceRev===w.rev&&v.parent===w.parent)){
        if(w.parent===id)return w as Work;
        parked[w.parent]=w as Work;
      }
    }
    const next=parked[id]?{...parked[id]!,rev:w.rev+1}:{...base,revisionNotes:[],rev:w.rev+1,started:new Date().toISOString(),
      suggestions:base.suggestions.filter(s=>s.status==="pending")};
    delete parked[id];
    await this.replace("working.json",raw,JSON.stringify({...next,parked}));
    this.seen=next.rev;
    return next;
  }
  async save(work:Work):Promise<number>{
    const {raw,w,parked}=await this.active();
    ensure(!w.closed && w.rev===work.rev && w.parent===work.parent,conflict);
    const rev=w.rev+1;
    await this.replace("working.json",raw,JSON.stringify({...work,rev,parked}));
    this.seen=rev;
    return rev;
  }
  async setCurrent(id:string) {
    const {raw,data}=await this.shelf();
    await this.read(id);
    await this.replace("current.json",raw,JSON.stringify({...data,current:id}));
  }
  async submit(work:Work,title:string):Promise<string>{
    const {raw,w,parked}=await this.active();
    ensure(!work.draft,"请先发布或取消草稿");
    ensure(!w.closed && w.parent===work.parent && w.rev===work.rev,conflict);
    const id=await this.commit(work,title,false,raw);
    // The catalog is the commit point. load() ignores a leftover matching working record.
    await this.replace("working.json",raw,JSON.stringify({rev:work.rev+1,closed:true,parked})).catch(()=>undefined);
    return id;
  }
  private async commit(w:Work,title:string,seeding:boolean,expected?:string):Promise<string>{
    const {raw,data}=await this.shelf();
    const prior=data.versions.find(v=>w.rev>0 && v.sourceRev===w.rev && v.parent===w.parent);
    if(prior) return prior.id;
    const parent=w.parent?await this.read(w.parent):empty();
    const {summary,md}=notes(w,parent);
    const ids=data.versions.map(v=>v.id);
    const a=this.vault.adapter;
    for(const dir of (await a.list(this.root)).folders) {
      const match=dir.match(/\/(\d{8}-\d{2,})_/);
      if(match)ids.push(match[1]!);
    }
    const id=nextId(ids);
    const v={id,parent:w.parent,title,date:new Date().toISOString(),summary,uid:crypto.randomUUID(),
      folder:folder(id,w.parent),sourceRev:w.rev};
    const path=this.root+"/"+v.folder;
    const comments=JSON.stringify({comments:w.comments,suggestions:w.suggestions,revisionNotes:w.revisionNotes??[]});
    const manifest=JSON.stringify({...v,started:w.started,text:await hash(w.text),comments:await hash(comments),changes:await hash(md)});
    await this.writable();
    await this.vault.createFolder(path);
    for(const [name,value] of [["稿件.md",w.text],["批注.json",comments],["修改说明.md",md],["manifest.json",manifest]] as const) {
      await this.writable();
      await this.vault.create(path+"/"+name,value);
      ensure(await a.read(path+"/"+name)===value,"版本写入核验失败");
    }
    // Reuse the parent's plate directory. Never duplicate large PNGs.
    const transfer=this.root+"/交接/";
    if(w.parent&&await a.exists(transfer+w.parent+".figures.json")){
      const source=await a.read(transfer+w.parent+".figures.json");
      const info=JSON.parse(source);
      ensure(/^Fig\d+_R\d+$/.test(info.folder)&&Array.isArray(info.ids));
      const captions=(s:string)=>Array.from(s.matchAll(/^(?:\*\*)?图(\d+)[ \u3000]/gm),m=>m[1]).join(",");
      ensure(captions(w.text)===captions(parent.text),"图号顺序已变化，请先核对配图与图注");
      await this.writable();
      await this.vault.create(transfer+id+".figures.json",source);
      ensure(await a.read(transfer+id+".figures.json")===source,"图件映射核验失败");
    }
    data.versions.push({...v,hash:await hash(manifest)});
    if(data.current===w.parent)data.current=id;
    if(expected!==undefined) ensure((await this.active()).raw===expected,conflict);
    await this.replace("current.json",raw,JSON.stringify({...data,seeding}));
    return id;
  }
}
