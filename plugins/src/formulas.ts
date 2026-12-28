import {renderMath,finishRenderMath,loadMathJax,Notice} from "obsidian";
import {EditorView,Decoration,WidgetType,type DecorationSet} from "@codemirror/view";
import {StateField,type EditorState} from "@codemirror/state";

let engine:Promise<void>|undefined;
let notified=false;
function report(){
  if(!notified)new Notice("公式引擎未就绪或表达式无效，部分公式保留原文。");
  notified=true;
}
let flushing=false;
export function finish(){
  if(flushing)return;
  flushing=true;
  queueMicrotask(async()=>{
    flushing=false;
    try{await finishRenderMath();}catch{report();}
  });
}
export function render(el:HTMLElement,raw:string,measure?:()=>void){
  const n=raw.startsWith("$$")?2:1;
  const slot=el.ownerDocument.createElement("span");
  slot.textContent=raw;el.append(slot);
  const source=raw.slice(n,-n).trim();
  engine??=Promise.resolve().then(()=>loadMathJax()).catch(e=>{engine=undefined;throw e;});
  void engine.then(()=>{
    const math=renderMath(source,n===2);
    if(!math)throw Error("math unavailable");
    slot.replaceChildren(math);
    finish();
  }).catch(()=>{
    // Keep simple indexed names legible even if the host's MathJax is unavailable.
    const indexed=/^([A-Za-z])([_^])\{?([0-9A-Za-z]+)\}?$/.exec(source);
    if(indexed){
      const sub=el.ownerDocument.createElement(indexed[2]==="_"?"sub":"sup");
      sub.textContent=indexed[3]!;
      slot.replaceChildren(indexed[1]!,sub);
    }else report();
  }).finally(()=>{if(slot.isConnected)measure?.();});
}
export function mathText(el:HTMLElement,s:string){
  let at=0;
  for(const m of s.matchAll(/(?<!\\)\$\$[\s\S]+?(?<!\\)\$\$|(?<!\\)\$(?:\\.|[^$\n\\])+\$/g)){
    el.appendText(s.slice(at,m.index));
    render(el,m[0]);at=m.index!+m[0].length;
  }
  el.appendText(s.slice(at));
}
export const gapPattern=/^<div class="mlwlt-figure-gap" aria-hidden="true">\s*<br>\s*<br>\s*<\/div>$/;
export const tablePattern=/^\|[^\n]+\|[ \t]*\n\|[ :|-]+\|[ \t]*(?:\n\|[^\n]+\|[ \t]*)+/gm;
export function tableView(el:HTMLElement,raw:string){
  const table=el.ownerDocument.createElement("table");
  table.className="ma-format-table";
  for(const [i,row] of raw.split("\n").entries()){
    if(i===1)continue;
    const tr=table.insertRow();
    for(const cell of row.trim().slice(1,-1).split("|")){
      const td=el.ownerDocument.createElement(i?"td":"th");
      tr.append(td);
      mathText(td,cell.trim());
    }
  }
  el.append(table);
}
class Equation extends WidgetType{
  constructor(readonly raw:string){super();}
  override eq(other:Equation){return this.raw===other.raw;}
  override toDOM(view:EditorView){
    const node=view.dom.ownerDocument.createElement("span");
    node.className="ma-formatted";node.title="点击编辑源码";
    if(this.raw.startsWith("|"))tableView(node,this.raw);
    else if(gapPattern.test(this.raw))node.classList.add("ma-gap");
    else if(this.raw.startsWith("**")){
      const strong=node.ownerDocument.createElement("strong");
      mathText(strong,this.raw.slice(2,-2));node.append(strong);
    }else{
      node.classList.add("ma-equation");
      render(node,this.raw,()=>view.requestMeasure());
    }
    node.onmousedown=e=>{
      e.preventDefault();
      const anchor=view.posAtDOM(node)+1;
      view.dispatch({selection:{anchor}});view.focus();
    };
    return node;
  }
}
function build(state:EditorState){
  const ranges=[];
  const pattern=new RegExp([gapPattern.source,tablePattern.source,/\*\*[^*\n]+\*\*/.source,/(?<!\\)\$\$[\s\S]+?(?<!\\)\$\$|(?<!\\)\$(?:\\.|[^$\n\\])+\$/.source].join("|"),"gm");
  for(const m of state.doc.toString().matchAll(pattern)){
    const from=m.index!,to=from+m[0].length;
    if(state.selection.ranges.some(r=>r.from<=to&&r.to>=from))continue;
    ranges.push(Decoration.replace({widget:new Equation(m[0])}).range(from,to));
  }
  return Decoration.set(ranges);
}
export const equations=StateField.define<DecorationSet>({
  create:build,
  update:(prev,tr)=>tr.docChanged||tr.selection?build(tr.state):prev,
  provide:f=>EditorView.decorations.from(f)
});
