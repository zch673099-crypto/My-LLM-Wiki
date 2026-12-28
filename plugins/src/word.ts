// Offline Word exchange. No relationship targets are fetched or files extracted.
const enc = new TextEncoder();
const dec = new TextDecoder("utf-8", {fatal:true});
const limit = 16 * 1024 * 1024;
function check(test: unknown): asserts test {
  if (!test) throw Error("DOCX 文件损坏、超限或格式不支持");
}
function crc(bytes: Uint8Array) {
  let c = -1;
  for (const byte of bytes) {
    c ^= byte;
    for (let i=0;i<8;i++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
  }
  return ~c >>> 0;
}
function zip(parts:Record<string,string>) {
  const entries = Object.entries(parts).map(([name,value])=>({key:enc.encode(name),data:enc.encode(value)}));
  const length = entries.reduce((n,e)=>n+76+2*e.key.length+e.data.length,22);
  check(length<=limit);
  const bytes=new Uint8Array(length), view=new DataView(bytes.buffer);
  let pos=0;
  const word=(v:number)=>{view.setUint16(pos,v,true);pos+=2;};
  const long=(v:number)=>{view.setUint32(pos,v,true);pos+=4;};
  const put=(v:Uint8Array)=>{bytes.set(v,pos);pos+=v.length;};
  const records = entries.map(({key,data})=>{
    const offset=pos, sum=crc(data);
    const header=()=>{
      word(20); word(0); word(0); word(0); word(33);
      long(sum); long(data.length); long(data.length); word(key.length); word(0);
    };
    long(0x04034b50); header(); put(key); put(data);
    return ()=>{
      long(0x02014b50);word(20);header();word(0);word(0);word(0);long(0);long(offset);put(key);
    };
  });
  const start=pos;
  records.forEach(write=>write());
  const size=pos-start;
  long(0x06054b50);word(0);word(0);word(entries.length);word(entries.length);long(size);long(start);word(0);
  return bytes.buffer;
}
async function unzip(buffer:ArrayBuffer) {
  check(buffer.byteLength<=limit);
  const view=new DataView(buffer);
  const word=(p:number)=>view.getUint16(p,true),long=(p:number)=>view.getUint32(p,true);
  let end=buffer.byteLength-22;
  while(end>=0 && long(end)!==0x06054b50) end--;
  check(end>=0 && !long(end+4) && word(end+10)<512);
  let pos=long(end+16), remaining=limit;
  const parts=new Map<string,string>();
  for(let i=0;i<word(end+10);i++) {
    check(long(pos)===0x02014b50 && !(word(pos+8)&1));
    const name=dec.decode(buffer.slice(pos+46,pos+46+word(pos+28)));
    check(!name.includes("..") && !/vbaProject|activeX|embeddings/i.test(name));
    const method=word(pos+10),len=long(pos+20),size=long(pos+24),sum=long(pos+16),local=long(pos+42);
    pos+=46+word(pos+28)+word(pos+30)+word(pos+32);
    if(!/^word\/(document|comments|commentsExtended)\.xml$|^docProps\/custom\.xml$/.test(name)) continue;
    remaining-=size;
    check(remaining>=0 && !parts.has(name) && long(local)===0x04034b50);
    const p=local+30+word(local+26)+word(local+28);
    check((method===0 || method===8) && p+len<=end);
    let bytes=new Uint8Array(buffer.slice(p,p+len));
    if(method===8) {
      const reader=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
      bytes=new Uint8Array(size);
      let n=0;
      try {
        while(true) {
          const {value,done}=await reader.read();
          if(done) break;
          check(n+value.length<=size);
          bytes.set(value,n);n+=value.length;
        }
        check(n===size);
      } finally { await reader.cancel(); }
    }
    check(bytes.length===size && crc(bytes)===sum);
    parts.set(name,dec.decode(bytes));
  }
  check(parts.has("word/document.xml"));
  return parts;
}
import type {Work, Comment} from "./review";
import {objects} from "./officeMath";
import {diff} from "./review";

const wns="http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const ext="http://schemas.microsoft.com/office/word/2012/wordml";
const rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships/";
const decl='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
const ns='xmlns:w="'+wns+'" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" xmlns:w15="'+ext+'"';
function esc(s:string) {
  check(!/\p{Cc}/u.test(s.replace(/[\n\r\t]/g,"")));
  return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}
function relations(list:string[][]) {
  return decl+'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+list.map(([type,target],i)=>
    '<Relationship Id="rId'+(1+i)+'" Type="'+type+'" Target="'+target+'"/>').join("")+'</Relationships>';
}
function stamp(date:string) {return Number.isFinite(Date.parse(date))?new Date(date).toISOString():new Date().toISOString();}
function run(text:string,del=false) {
  const name=del?'w:delText':'w:t';
  return '<w:r><'+name+' xml:space="preserve">'+esc(text).replace(/\n/g,'</'+name+'><w:br/><'+name+' xml:space="preserve">')+'</'+name+'></w:r>';
}
export async function exportDocx(w:Work,base:string,mode:"clean"|"comments"|"changes",warnings:string[]=[],locations:number[]=[]):Promise<Uint8Array> {
  const markers=new Map<number,string>();
  const add=(at:number,x:string)=>markers.set(at,(markers.get(at)??"")+x);
  const notes:string[]=[],extension:string[]=[];
  const ids:Record<string,string[]>={};
  let detached=0;
  if(mode!=="clean") for(const c of w.comments) {
    const linked=!c.orphan&&Number.isSafeInteger(c.start)&&Number.isSafeInteger(c.end)&&
      c.start>=0&&c.start<=c.end&&c.end<=w.text.length&&c.quote===w.text.slice(c.start,c.end);
    const i=notes.length,ref=' w:id="'+i+'"/>';
    if(linked){
      add(c.start,'<w:commentRangeStart'+ref);
      add(c.end,'<w:commentRangeEnd'+ref);
    }else detached++;
    add(linked?c.end:w.text.length,'<w:r><w:commentReference'+ref+'</w:r>');
    const pid=(k:number)=>(65536+k).toString(16).padStart(8,'0').toUpperCase();
    ids[pid(i)]=[c.id,c.status,c.kind??""];
    const prefix=linked?"":"【待定位 "+c.id+"】原摘录："+c.quote+"\n";
    if(!linked)ids[pid(i)]!.push(c.quote);
    for(const n of [c,...c.replies]) {
      const j=notes.length;
      notes.push('<w:comment w:id="'+j+'" w:author="'+esc(n.author)+'" w:date="'+stamp(n.date)+'"><w:p w14:paraId="'+pid(j)+'">'+run((i===j?prefix:"")+n.text)+'</w:p></w:comment>');
      extension.push('<w15:commentEx w15:paraId="'+pid(j)+'" w15:done="'+(c.status==='resolved'?1:0)+'"'+(i===j?'':' w15:paraIdParent="'+pid(i)+'"')+'/>');
    }
  }
  if(detached)warnings.push(detached+" 条批注原文已变化，按待定位批注附在文末，含原摘录。");
  let pos=0,seq=0,line="",body="",afterTable=false;
  let heading=0;
  const items=objects(w.text,run);
  const native=new Map(items.map(o=>[o.start,o]));
  locations.length=0;
  const now=new Date().toISOString();
  const attrs=()=> ' w:id="'+(++seq)+'" w:author="Author" w:date="'+now+'"';
  const flush=(op:string)=>{
    if(afterTable&&!line&&!op){afterTable=false;return;}
    afterTable=false;
    const props=op?'<w:pPr><w:rPr><w:'+op+attrs()+'/></w:rPr></w:pPr>':
      heading?'<w:pPr><w:keepNext/><w:outlineLvl w:val="'+(heading-1)+'"/></w:pPr>':'';
    heading=0;
    body+='<w:p>'+props+line+'</w:p>';
    line="";
  };
  const emit=(s:string,op:string)=>{
    let piece="";
    const push=()=>{
      if(piece){
        const content=run(piece,op==="del");
        line+=op?'<w:'+op+attrs()+'>'+content+'</w:'+op+'>':
          heading?content.replace("<w:r>","<w:r><w:rPr><w:b/></w:rPr>"):content;
      }
      piece="";
    };
    for(let i=0;i<s.length;i++) {
      if(op!=="del" && markers.has(pos)) {push();line+=markers.get(pos);markers.delete(pos);}
      // Keep heading characters addressable for comments; hide just the Markdown prefix.
      if(!op&&s[i]==="#"&&(!pos||w.text[pos-1]==="\n")){
        const prefix=/^#{1,6} /.exec(s.slice(i,i+7))?.[0];
        if(prefix&&![...markers.keys()].some(k=>k>pos&&k<pos+prefix.length)){
          push();heading=prefix.length-1;
          line+=run(prefix).replace("<w:r>","<w:r><w:rPr><w:vanish/></w:rPr>");
          i+=prefix.length-1;pos+=prefix.length;continue;
        }
      }
      const item=op==="del"?undefined:native.get(pos);
      if(item){
        const {raw,xml,block}=item;
        const inside=[...markers.keys()].some(k=>k>pos&&k<pos+raw.length);
        if(xml&&!inside&&s.startsWith(raw,i)&&(!block||(!op&&!line&&!piece&&!markers.has(pos+raw.length)))){
          push();locations.push(pos);
          if(block){body+=xml;afterTable=true;}
          else line+=op?"<w:ins"+attrs()+">"+xml+"</w:ins>":xml;
          i+=raw.length-1;pos+=raw.length;continue;
        }
        warnings.push("第 "+(pos+1)+" 字符处"+(block?"表格":raw.startsWith("$")?"公式":"排版标记")+"含内部批注、修订或不支持的语法，保留源码");
      }
      if(s[i]==="\n"){push();flush(op);}
      else piece+=s[i];
      if(op!=="del") pos++;
    }
    push();
  };
  if(mode==="changes"){
    const edits=diff(base,w.text);
    check(edits.map(e=>e.old).join("")===base && edits.map(e=>e.new).join("")===w.text);
    for(const e of edits) {
      if(e.old===e.new) emit(e.new,"");
      else { emit(e.old,"del");emit(e.new,"ins"); }
    }
  } else emit(w.text,"");
  line+=markers.get(pos)??"";flush("");
  const types:Record<string,string>={"word/document.xml":"wordprocessingml.document.main","docProps/custom.xml":"custom-properties"};
  const docRels:string[][]=[];
  const files:Record<string,string>={
    "_rels/.rels":relations([[rel+"officeDocument","word/document.xml"],[rel+"custom-properties","docProps/custom.xml"]]),
    "word/document.xml":decl+'<w:document xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '+ns+'><w:body>'+body+'<w:sectPr/></w:body></w:document>',
    "docProps/custom.xml":decl+'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="ExchangeParent"><vt:lpwstr>'+esc(w.parent)+'</vt:lpwstr></property><property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="3" name="ExchangeComments"><vt:lpwstr>'+esc(JSON.stringify(ids))+'</vt:lpwstr></property></Properties>',
  };
  if(locations.length)files["docProps/custom.xml"]=files["docProps/custom.xml"]!.replace("</Properties>",
    '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="4" name="ExchangeObjects"><vt:lpwstr>'+locations.join(",")+'</vt:lpwstr></property></Properties>');
  if(notes.length){
    files["word/comments.xml"]=decl+'<w:comments '+ns+'>'+notes.join("")+'</w:comments>';
    files["word/commentsExtended.xml"]=decl+'<w15:commentsEx '+ns+'>'+extension.join("")+'</w15:commentsEx>';
    types["word/comments.xml"]="wordprocessingml.comments";
    types["word/commentsExtended.xml"]="extended";
    docRels.push([rel+"comments","comments.xml"],["http://schemas.microsoft.com/office/2011/relationships/commentsExtended","commentsExtended.xml"]);
  }
  if(mode==="changes"){
    files["word/settings.xml"]=decl+'<w:settings '+ns+'><w:trackRevisions/></w:settings>';
    types["word/settings.xml"]="wordprocessingml.settings";
    docRels.push([rel+"settings","settings.xml"]);
  }
  files["word/_rels/document.xml.rels"]=relations(docRels);
  files["[Content_Types].xml"]=decl+'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'+Object.entries(types).map(([name,type])=>'<Override PartName="/'+name+'" ContentType="application/vnd.'+(type==="extended"?"ms-word.commentsExtended":"openxmlformats-officedocument."+type)+'+xml"/>').join("")+'</Types>';
  return new Uint8Array(zip(files));
}
function attr(el:Element,key:string){
  return Array.from(el.attributes).find(a=>a.localName===key)?.value??"";
}
function tags(el:Element|Document,name:string){
  return Array.from(el.getElementsByTagNameNS("*",name));
}
export async function importDocx(bytes:Uint8Array,baseline?:string,expectedLocations?:string){
  const files=await unzip(new Uint8Array(bytes).buffer);
  const warnings:string[]=[];
  function xml(key:string){
    const src=files.get(key)??'<empty/>';
    check(!/<!DOCTYPE|<!ENTITY/i.test(src));
    const doc=new DOMParser().parseFromString(src,"application/xml");
    check(!doc.querySelector("parsererror"));
    return doc;
  }
  const doc=xml("word/document.xml"), props=xml("docProps/custom.xml");
  const property=(name:string)=>tags(props,'property').find(p=>attr(p,'name')===name)?.textContent;
  const parent=property("ExchangeParent")||undefined;
  if(!parent) warnings.push("未找到稿件基线，请手动核对");
  const ids=JSON.parse(property("ExchangeComments")||"{}");
  check(ids && typeof ids==='object');
  const originals=new Map(objects(baseline??"",run).map(o=>[o.start,o]));
  const positions=property("ExchangeObjects")?.split(",").map(Number)??[];
  let index=0;
  let blocked=['drawing','pict','instrText','hyperlink','altChunk','footnoteReference'].some(t=>tags(doc,t).length>0);
  if(tags(doc,'ins').length || tags(doc,'del').length) warnings.push("按接受修订后的文字预览，请核对后采纳");
  let text="";
  const starts=new Map<string,number>(),ends=new Map<string,number>();
  function visit(el:Element,depth=0){
    check(depth<128);
    const id=attr(el,"id");
    switch(el.localName){
      case 'sdt':case 'oMath':case 'tbl':{
        if(el.localName==="sdt"&&!tags(el,"tag").some(t=>attr(t,"val")==="review-layout"))break;
        const item=originals.get(positions[index++]!);
        if(item?.xml){
          const wrapped='<root '+ns+' xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'+item.xml+'</root>';
          const expected=new DOMParser().parseFromString(wrapped,"application/xml").documentElement.firstElementChild;
          if(expected?.isEqualNode(el)){
            text+=item.raw+(item.block?"\n":"");return;
          }
        }
        blocked=true;
        text+=el.localName==="tbl"?"【表格待核】\n":el.localName==="sdt"?"【排版待核】":"【公式待核】";return;
      }
      case 'del':case 'moveFrom':case 'pPr':case 'rPr':case 'drawing':return;
      case 't':text+=el.textContent;return;
      case 'br':case 'cr':text+='\n';return;
      case 'tab':text+='\t';return;
      case 'commentRangeStart':starts.set(id,text.length);return;
      case 'commentRangeEnd':ends.set(id,text.length);return;
      case 'commentReference':if(!starts.has(id)){starts.set(id,text.length);ends.set(id,text.length);}return;
    }
    for(const child of Array.from(el.children)) visit(child,depth+1);
    if(el.localName==="p" && !Array.from(el.children).some(child=>child.localName==="pPr" && tags(child,"del").length)) text+='\n';
  }
  check(doc.documentElement.localName==="document");
  visit(doc.documentElement);
  if(index!==positions.length||(expectedLocations!==undefined&&expectedLocations!==positions.join(",")))blocked=true;
  if(blocked)warnings.push("公式、表格或其他对象无法无损还原，禁用正文合并；请保留 Word 原件并人工核对");
  text=text.replace(/\n$/,"");
  const extInfo=new Map(tags(xml("word/commentsExtended.xml"),"commentEx").map(e=>[attr(e,"paraId"),e]));
  const comments:Comment[]=[],threads=new Map<string,Comment>();
  const replies:{ref:string;comment:Comment}[]=[];
  for(const el of tags(xml("word/comments.xml"),"comment")){
    const paragraphs=tags(el,"p");
    const pid=paragraphs.length?attr(paragraphs[paragraphs.length-1]!,"paraId"):"";
    const meta=extInfo.get(pid), ref=meta?attr(meta,"paraIdParent"):"";
    const key=attr(el,'id'),start=starts.get(key)??-1,end=ends.get(key)??-1;
    const record=ids[pid];
    if(record!==undefined) check(Array.isArray(record) && record.every(x=>typeof x==='string'));
    const orphan=start<0 || end<start || end>text.length;
    const c:Comment={
      id:record?.[0]||"W-"+crypto.randomUUID(),date:attr(el,"date"),author:attr(el,"author"),
      text:paragraphs.map(p=>tags(p,"*").map(t=>t.localName==="t"?t.textContent:t.localName==="br"?"\n":t.localName==="tab"?"\t":"").join("")).join("\n"),
      status:meta && /^(true|1|on)$/.test(attr(meta,"done"))?"resolved":record?.[1]==="deferred"?"deferred":"open",
      quote:orphan?"":text.slice(start,end),start,end,orphan,kind:record?.[2],replies:[]
    };
    if(record?.[3]!==undefined){
      c.orphan=true;c.start=c.end=-1;c.quote=record[3];
      const prefix="【待定位 "+c.id+"】原摘录："+c.quote+"\n";
      if(c.text.startsWith(prefix))c.text=c.text.slice(prefix.length);
    }
    if(ref) replies.push({ref,comment:c});
    else { comments.push(c); if(pid) threads.set(pid,c); }
  }
  for(const {ref,comment} of replies){
    const target=threads.get(ref);
    if(target) target.replies.push({text:comment.text,date:comment.date,author:comment.author});
    else {comment.orphan=true;comments.push(comment);}
  }
  if(comments.some(c=>c.orphan)) warnings.push("存在待定位批注");
  return {text,comments,parent,warnings,blocked};
}
