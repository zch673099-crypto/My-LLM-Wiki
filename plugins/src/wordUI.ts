import {type App,Modal,Notice} from "obsidian";
import {diff,reanchor,type Work,type Comment} from "./review";
import {exportDocx,importDocx} from "./word";

// Map incoming patches through unchanged regions only, never guess at conflicts.
function edits(base:string,text:string){
  let at=0;
  return diff(base,text).flatMap(x=>{
    const start=at;
    at+=x.old.length;
    return x.old===x.new?[]:[{start,end:at,after:x.new}];
  });
}
export function mergeText(base:string,local:string,remote:string){
  if(local===remote||remote===base)return local;
  if(local===base)return remote;
  const mine=edits(base,local), merged=mine.slice();
  for(const x of edits(base,remote)){
    if(mine.some(y=>x.start===y.start&&x.end===y.end&&x.after===y.after))continue;
    if(mine.some(y=>y.start<=x.end&&x.start<=y.end))return null;
    merged.push(x);
  }
  for(const x of merged.sort((x,y)=>y.start-x.start))
    base=base.slice(0,x.start)+x.after+base.slice(x.end);
  return base;
}
function mergeThreads(w:Work,incoming:Comment[],baseline:Comment[],trusted:boolean){
  for(const c of incoming){
    const same=(x:Comment)=>x.text===c.text&&x.author===c.author&&x.quote===c.quote&&x.start===c.start;
    const prev=w.comments.find(x=>(trusted&&x.id===c.id)||same(x));
    if(!prev){
      if(!trusted||w.comments.some(x=>x.id===c.id))c.id="C"+crypto.randomUUID().slice(0,8);
      w.comments.push(c);
      continue;
    }
    const original=baseline.find(x=>x.id===prev.id);
    for(const k of ["status","text"] as const){
      if(!original||c[k]===original[k]||prev[k]===c[k])continue;
      if(prev[k]===original[k]){
        if(k==="text")prev.text=c.text;
        else prev.status=c.status;
      }else{
        prev.status="open";
        const text="Word 冲突 · "+c[k];
        if(!prev.replies.some(r=>r.text===text))
          prev.replies.push({author:c.author,date:c.date,text});
      }
    }
    for(const r of c.replies)
      if(!prev.replies.some(x=>x.text===r.text&&x.author===r.author&&x.date===r.date))prev.replies.push(r);
  }
}
export async function wordMenu(app:App,dir:string,work:Work,base:string,apply?:(next:Work)=>Promise<void>){
  const w=structuredClone(work);
  const modal=new Modal(app);
  const el=modal.contentEl;
  modal.titleEl.setText("Word · "+w.parent);
  const folder=dir+"/reviews/改稿/Word";
  const adapter=app.vault.adapter;
  const unlocked=async()=>{
    if(await adapter.exists(".ai-lock.json")||await adapter.exists(".ai-lock.guard"))throw Error("写锁占用，请稍后重试");
  };
  const button=(label:string,run:()=>Promise<void>)=>{
    const b=el.createEl("button",{text:label});
    b.onclick=async()=>{b.disabled=true;try{await run();}catch(e){new Notice(String(e));}finally{b.disabled=false;}};
    return b;
  };
  el.createEl("p",{text:"离线交流稿 · 常用公式与规则表格转为 Word 原生对象，无法转换时提示并保留源码。修订对比来源版，不含未采纳建议。DOCX 及回导基线保存在改稿/Word。"});
  for(const mode of ["clean","comments","changes"] as const){
    button({clean:"清洁稿",comments:"带批注",changes:"批注与修订"}[mode],async()=>{
      await unlocked();
      const key=w.parent+"_"+crypto.randomUUID();
      const warnings:string[]=[];
      const locations:number[]=[];
      const bytes=await exportDocx({...w,parent:key},base,mode,warnings,locations);
      if(!await adapter.exists(folder))await app.vault.createFolder(folder);
      await unlocked();
      const path=folder+"/"+key;
      await app.vault.create(path+".json",JSON.stringify({parent:w.parent,text:w.text,locations:locations.join(","),comments:mode==="clean"?[]:w.comments}));
      await app.vault.createBinary(path+".docx",new Uint8Array(bytes).buffer);
      if(warnings.length)el.createEl("p",{text:warnings.join("；")});
      el.createEl("p",{text:"已导出："+path+".docx"});
      new Notice("Word 已导出："+path+".docx"+(warnings.length?"\n"+warnings[0]:""),9000);
    });
  }
  if(!apply)el.createEl("p",{text:"如需回导，请从本版开始批注，进入 A → Word。"});
  else {
    el.createEl("h4",{text:"从 Word 回导"});
    const input=el.createEl("input",{type:"file"});
    input.accept=".docx";
    input.onchange=async()=>{
      const file=input.files?.[0];
      if(!file)return;
      input.disabled=true;
      try{
        if(file.size>16*1024*1024||!file.name.toLowerCase().endsWith(".docx"))throw Error("请选择 16 MiB 内 DOCX");
        const bytes=new Uint8Array(await file.arrayBuffer());
        let incoming=await importDocx(bytes);
        const key=incoming.parent??"";
        const path=folder+"/"+key+".json";
        const known=/^\d{8}-\d{2,}_[\da-f-]{36}$/.test(key)&&await adapter.exists(path);
        const snapshot=known?JSON.parse(await adapter.read(path)):null;
        if(snapshot?.parent===w.parent)incoming=await importDocx(bytes,snapshot.text,snapshot.locations);
        const trusted=snapshot?.parent===w.parent&&!incoming.blocked;
        const target=trusted?mergeText(snapshot.text,w.text,incoming.text):null;
        el.empty();
        el.createEl("p",{text:"回导预览：按接受 Word 修订后的文本比较；缺失的批注不会自动删除。"+incoming.warnings.join("；")});
        if(target===null)el.createEl("strong",{text:"基线不符或两端修改冲突。请人工对照正文，只能导入批注。"});
        const box=el.createDiv("mlwlt-word-preview");
        for(const x of diff(w.text,target??incoming.text)){
          if(x.old===x.new)box.appendText(x.old);
          else{
            if(x.old)box.createEl("del",{text:x.old});
            if(x.new)box.createEl("ins",{text:x.new});
          }
        }
        const list=el.createEl("details");
        list.createEl("summary",{text:"Word 批注 · "+incoming.comments.length});
        for(const c of incoming.comments)list.createEl("p",{text:[c.author,c.quote,c.text,...c.replies.map(r=>r.text)].join(" · ")});
        const commit=async(text:string)=>{
          const next=structuredClone(w);
          reanchor(next,text);
          const remote={...next,text:incoming.text,comments:structuredClone(incoming.comments),suggestions:[]};
          reanchor(remote,text);
          if(!trusted)for(const c of remote.comments)c.orphan=true;
          mergeThreads(next,remote.comments,snapshot?.comments??[],trusted);
          await apply(next);
          modal.close();
        };
        if(target!==null&&target!==w.text)button("合并正文与批注",()=>commit(target));
        button("只导入批注",()=>commit(w.text));
      }catch(e){new Notice(String(e));input.disabled=false;}
    };
  }
  modal.open();
}
