import {imageBlocks,type Plates} from './reviewImages';
import {equations} from './formulas';
import {EditorView, Decoration, WidgetType, keymap, ViewPlugin, type ViewUpdate} from '@codemirror/view';
import {ChangeSet, StateEffect, type Range, type Text} from '@codemirror/state';
import {diff, type Comment, type EditSpan} from './review';

export type Revision={id:string; at:number; source:number; value:string; deleted:boolean};
type Hooks={
  plates?:Plates;
  showRevisions?:boolean;
  base:string; text:string; notes:()=>Comment[];
  spans?:EditSpan[]; edit:(text:string,spans:EditSpan[],restored?:number)=>void; revisions:(list:Revision[])=>void;
  selection:(start:number,end:number)=>void; pick:(id:string)=>void;
  undo:(redo:boolean)=>void; schedule:()=>void;
};

class Removed extends WidgetType {
  constructor(readonly item:Revision){super();}
  override eq(other:Removed){return other.item.id===this.item.id&&other.item.value===this.item.value;}
  override toDOM(view:EditorView){
    const el=view.dom.ownerDocument.createElement('del');
    el.className='ma-anchor ma-removed';
    el.dataset.notes=JSON.stringify([this.item.id]);
    el.textContent=this.item.value.replace(/\n/g,'↵');
    el.title='删除的内容';
    return el;
  }
  override ignoreEvent(){return false;}
}

// Old drafts lack operation boundaries. Only infer them once, never on each keystroke.
function initialSpans(h:Hooks):EditSpan[]{
  const out:EditSpan[]=[];
  let a=0,b=0;
  if(h.spans && h.spans.every(([i,j,k,l])=>{
    const ok=[i,j,k,l].every(Number.isSafeInteger)&&a<=i&&i<=j&&j<=h.base.length&&
      b<=k&&k<=l&&l<=h.text.length&&h.base.slice(a,i)===h.text.slice(b,k);
    a=j;b=l;return ok;
  })&&h.base.slice(a)===h.text.slice(b))return h.spans;
  a=b=0;
  for(const part of diff(h.base,h.text)){
    if(part.old!==part.new)out.push([a,a+part.old.length,b,b+part.new.length]);
    a+=part.old.length;b+=part.new.length;
  }
  return out;
}

function decorate(doc:Text,h:Hooks,spans:EditSpan[]) {
  const ranges:Range<Decoration>[]=[], items:Revision[]=[];
  const text=doc.toString();
  for(const [source,end,at,to] of spans){
      const part={old:h.base.slice(source,end),new:text.slice(at,to)};
      for(const deleted of [true,false]){
        const value=deleted?part.old:part.new;
        if(!value)continue;
        const id='R'+(items.length+1),item={id,at,source,value,deleted};
        items.push(item);
        if(h.showRevisions===false)continue;
        if(deleted){
          ranges.push(Decoration.widget({widget:new Removed(item),side:-1}).range(at));
        }else{
          ranges.push(Decoration.mark({tagName:'ins',class:'ma-anchor ma-added',
            attributes:{'data-notes':JSON.stringify([id])}}).range(at,at+value.length));
          for(const newline of value.matchAll(/\n/g)){
            const pos=at+newline.index!;
            ranges.push(Decoration.line({class:'ma-enter'}).range(doc.lineAt(pos).from));
          }
        }
      }
  }
  for(const c of h.notes()){
    if(c.orphan||c.start<0||c.end>doc.length||c.end<=c.start)continue;
    ranges.push(Decoration.mark({class:'ma-anchor ma-comment',
      attributes:{'data-notes':JSON.stringify([c.id])}}).range(c.start,c.end));
  }
  for(const m of text.matchAll(/^(#{1,6}) /gm)){
    const pos=m.index!;
    ranges.push(Decoration.line({class:'ma-heading ma-level-'+m[1]!.length}).range(pos));
    ranges.push(Decoration.mark({class:'ma-prefix'}).range(pos,pos+m[0].length));
  }
  h.revisions(items);
  return Decoration.set(ranges,true);
}

export const refreshComments=StateEffect.define<null>();
export const restoreDeletion=StateEffect.define<number>();

export function inlineEditor(parent:HTMLElement,h:Hooks){
  const marks=ViewPlugin.fromClass(class {
    decorations;
    spans=initialSpans(h);
    constructor(view:EditorView){this.decorations=decorate(view.state.doc,h,this.spans);}
    update(u:ViewUpdate){
      if(u.docChanged){
        const text=u.state.doc.toString(),next:EditSpan[]=[];
        const restore=u.transactions.flatMap(t=>t.effects).find(e=>e.is(restoreDeletion));
        // Compose actual edits. Adjacent delete + paste stays one replacement,
        // even if both paragraphs share words, punctuation or entire sentences.
        const prior=ChangeSet.of(this.spans.map(([from,to,k,l])=>({
          from,to,insert:u.startState.doc.slice(k,l)
        })),h.base.length);
        prior.compose(u.changes).iterChanges((a,b,k,l)=>{
          if(restore?.value===a){k+=b-a;a=b;}
          if(h.base.slice(a,b)!==text.slice(k,l))next.push([a,b,k,l]);
        });
        this.spans=text===h.base?[]:next;
        h.edit(text,this.spans,restore?.value);
      }
      if(u.docChanged||u.transactions.some(t=>t.effects.some(e=>e.is(refreshComments)))){
        this.decorations=decorate(u.state.doc,h,this.spans);
      }
      const {from,to}=u.state.selection.main;
      if(u.selectionSet||u.docChanged)h.selection(from,to);
      h.schedule();
    }
  },{decorations:p=>p.decorations});
  const act=(redo:boolean)=>{queueMicrotask(()=>h.undo(redo));return true;};
  return new EditorView({parent,doc:h.text,extensions:[
    marks,equations,imageBlocks(h.plates),EditorView.lineWrapping,
    EditorView.contentAttributes.of({'aria-label':'稿件正文，直接输入并跟踪修订',spellcheck:'false'}),
    keymap.of([
      {key:'Enter',run:v=>{v.dispatch(v.state.replaceSelection('\n'));return true;}},
      {key:'Mod-z',run:()=>act(false),shift:()=>act(true)},
      {key:'Mod-y',run:()=>act(true)}
    ]),
    EditorView.domEventHandlers({
      click(e){
        const el=(e.target as Element)?.closest<HTMLElement>('[data-notes]');
        if(el?.dataset.notes)h.pick(JSON.parse(el.dataset.notes)[0]);
        return false;
      }
    })
  ]});
}

