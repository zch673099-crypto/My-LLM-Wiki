import type {App} from "obsidian";
import {reanchor, type Work} from "./review";

type Delivery = {
  project:string; parent:string; started:string; rev:number; confirmed:boolean;
  commentId?:string; commentDigest?:string; quote?:string; reply?:string;
  before?:string; after?:string; reason?:string; prefix?:string; suffix?:string;
};
async function digest(s:string) {
  const b=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s));
  return Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,"0")).join("");
}
function unique(text:string,s:string) {
  const pos=text.indexOf(s);
  return pos>=0&&text.indexOf(s,pos+1)<0?pos:-1;
}
function locate(s:string,d:Delivery) {
  const at=unique(s,d.before!);
  if(at<0)return -1;
  return s.slice(s.lastIndexOf("\n",at-1)+1,at)===d.prefix &&
    s.slice(at+d.before!.length).split("\n",1)[0]===d.suffix?at:-1;
}
function valid(d:Delivery){
  return typeof d.confirmed==="boolean" && Number.isSafeInteger(d.rev) && d.rev>=0 &&
    (d.commentId===undefined||typeof d.commentId==="string") &&
    (d.confirmed ? d.reply===undefined&&d.after!==undefined :
      !!d.commentId&&typeof d.reply==="string"&&!!d.reply.trim()) &&
    (d.after===undefined || (typeof d.before==="string"&&!!d.before &&
      typeof d.after==="string" && !d.after.includes("\r") && d.after!==d.before &&
      typeof d.prefix==="string"&&typeof d.suffix==="string"&&typeof d.reason==="string"&&!!d.reason.trim()));
}

// Immutable local handoffs. Never replace the live editor's in-memory object.
// Receipts and applied edits are persisted in the same revision by ReviewStore.save.
export async function receive(app:App,dir:string,w:Work):Promise<{work:Work,notice:string}|null>{
  if(w.draft||!/^07_Writing\/Manuscripts\/[\w-]+$/.test(dir))return null;
  const adapter=app.vault.adapter, folder=dir+"/reviews/改稿/incoming";
  if(!await adapter.exists(folder))return null;
  const batch:{id:string;data:Delivery}[]=[];
  for(const path of (await adapter.list(folder)).files){
    const id=path.slice(folder.length+1,-5);
    if(!/^[a-f0-9]{64}$/.test(id)||path!==folder+"/"+id+".json"||w.received?.includes(id))continue;
    const raw=await adapter.read(path);
    if(raw.length>1000000||await digest(raw)!==id)continue;
    let data:Delivery;
    try{data=JSON.parse(raw);}catch{continue;}
    if(!data||data.project!==dir.split("/").pop()||data.parent!==w.parent||
       data.started!==(w.started??"")||!valid(data)||data.rev>w.rev)continue;
    batch.push({id,data});
  }
  if(!batch.length)return null;
  const work=structuredClone(w);
  let applied=0,pending=0,conflicts=0,replies=0;
  for(const {id,data:d} of batch.sort((a,b)=>a.data.rev-b.data.rev||a.id.localeCompare(b.id))){
    const c=d.commentId?work.comments.find(c=>c.id===d.commentId):undefined;
    const validThread=!d.commentId||!!(c&&!c.orphan&&c.status!=="resolved"&&
      c.quote===d.quote&&work.text.slice(c.start,c.end)===c.quote&&await digest(c.text)===d.commentDigest);
    if(d.reply&&c&&validThread){
      c.replies.push({author:"AI",text:d.reply,date:new Date().toISOString()});
      replies++;
    }
    if(d.after!==undefined){
      const before=d.before!, after=d.after, start=locate(work.text,d);
      const base=work.cleanBase??w.text;
      const pos=unique(base,before);
      const update=(s:string,i:number)=>s.slice(0,i)+after+s.slice(i+before.length);
      const safe=validThread&&start>=0&&pos>=0&&!!update(work.text,start).trim()&&!!update(base,pos).trim()
        && !work.revisionNotes?.some(n=>n.source>=pos&&n.source<=pos+before.length);
      if(d.confirmed&&safe){
        work.cleanBase=update(base,pos);
        for(const n of work.revisionNotes??[])if(n.source>pos)n.source+=after.length-before.length;
        reanchor(work,update(work.text,start));
        applied++;
      }else{
        const orphan=!validThread||start<0;
        const a=orphan?0:start;
        // A best-effort comparison excerpt, never an editing target.
        const row=pos<0?-1:base.slice(0,pos).split("\n").length-1;
        const conflictText=orphan&&row>=0&&base.split("\n").length===work.text.split("\n").length
          ?work.text.split("\n").slice(row,row+before.split("\n").length).join("\n"):undefined;
        work.suggestions.push({id:"S"+id,commentId:d.commentId,start:a,end:orphan?0:a+before.length,
          before,after,status:"pending",orphan,conflictText,
          reason:(d.confirmed||orphan?"请核对本地修改 · ":"")+d.reason+(d.reply&&!validThread?" · "+d.reply:"")});
        if(d.confirmed||orphan)conflicts++;else pending++;
      }
    }else if(!validThread){
      // A stale reply must not silently disappear or attach to a different comment.
      work.suggestions.push({id:"S"+id,commentId:d.commentId,start:0,end:0,before:d.quote??"",
        after:d.quote??"",reason:"批注已变化 · "+d.reply,status:"pending",orphan:true});
      conflicts++;
    }
    (work.received??=[]).push(id);
  }
  const notice=["已合入 "+applied+" 处",replies&&"回复 "+replies+" 条",pending&&"待采纳 "+pending+" 条",
    conflicts&&"请核对 "+conflicts+" 处"].filter(Boolean).join(" · ");
  return {work,notice};
}
