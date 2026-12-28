import type {App} from "obsidian";
import {StateField,type EditorState} from "@codemirror/state";
import {Decoration,EditorView,WidgetType,type DecorationSet} from "@codemirror/view";

export type Plates=Map<string,string>;
export async function plates(app:App,dir:string,id:string):Promise<Plates>{
  const result:Plates=new Map();
  if(!/^07_Writing\/Manuscripts\/[a-z0-9_-]+$/i.test(dir)||!/^\d{8}-\d{2,}$/.test(id))return result;
  const folder=dir+"/reviews/改稿/交接/";
  try{
    const info=JSON.parse(await app.vault.adapter.read(folder+id+".figures.json"));
    if(!/^Fig\d+_R\d+$/.test(info.folder)||!Array.isArray(info.ids))return result;
    for(const n of info.ids){
      if(!Number.isInteger(n)||n<1||n>99)continue;
      const file=app.vault.getFileByPath(folder+info.folder+"/Fig"+String(n).padStart(2,"0")+".png");
      if(file&&file.stat.size<8000000)result.set(String(n),app.vault.getResourcePath(file));
    }
  }catch{/* The local review overlay is optional. Never load embedded document URLs. */}
  return result;
}
export function plate(doc:Document,url:string,n:string){
  const box=doc.createElement("div"),img=doc.createElement("img");
  box.contentEditable="false";
  img.alt="图"+n+" · 内部审阅";img.title="点击放大";img.src=url;
  img.style.cssText="display:block;width:100%;height:auto;cursor:zoom-in;background:white";
  img.onclick=()=>{
    const dlg=doc.createElement("dialog"),big=doc.createElement("img");
    dlg.style.cssText="max-width:96vw;max-height:94vh;padding:8px;overflow:auto;background:white;cursor:zoom-out";
    big.src=url;big.alt=img.alt;big.style.cssText="display:block;max-width:none;width:max(90vw,1200px)";
    dlg.append(big);dlg.onclick=()=>dlg.close();dlg.onclose=()=>dlg.remove();
    doc.body.append(dlg);dlg.showModal();
  };
  box.append(img);return box;
}
class Picture extends WidgetType{
  constructor(readonly url:string,readonly n:string){super();}
  override eq(other:Picture){return this.url===other.url;}
  override toDOM(view:EditorView){
    const el=plate(view.dom.ownerDocument,this.url,this.n);
    el.querySelector("img")!.onload=()=>view.requestMeasure();
    return el;
  }
}
export function imageBlocks(images?:Plates){
  if(!images?.size)return [];
  function build(state:EditorState){
    const ranges=[];
    for(const m of state.doc.toString().matchAll(/^(?:\*\*)?图(\d+)[ \u3000]/gm)){
      const n=m[1]!,url=images!.get(n);
      if(url)ranges.push(Decoration.widget({widget:new Picture(url,n),block:true,side:-1}).range(m.index!));
    }
    return Decoration.set(ranges);
  }
  return StateField.define<DecorationSet>({
    create:build,update:(prev,tr)=>tr.docChanged?build(tr.state):prev,
    provide:f=>EditorView.decorations.from(f)
  });
}
