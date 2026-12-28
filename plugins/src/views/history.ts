import {plates,plate} from "../reviewImages";
import {mathText,gapPattern,tablePattern,tableView} from "../formulas";
import {type App, ItemView, Notice, type ViewStateResult, type WorkspaceLeaf} from "obsidian";
import {diff, ReviewStore,recoveryKey} from "../review";
import {openRevision} from "./revision";
import {openAuthor, AUTHOR} from "./author";
import {wordMenu} from "../wordUI";

export const HISTORY="mlwlt-history";
export async function openHistory(app:App,dir:string) {
  const ws=app.workspace;
  const leaf=ws.getLeavesOfType(HISTORY).find(l=>l.getViewState().state?.dir===dir)??ws.getLeaf("tab");
  await leaf.setViewState({type:HISTORY,state:{dir},active:true});
  await ws.revealLeaf(leaf);
}
function action(el:HTMLElement,text:string,run:()=>unknown) {
  const b=el.createEl("button",{text});
  b.onclick=()=>void Promise.resolve().then(run).catch(e=>new Notice(String(e)));
  return b;
}
export class HistoryView extends ItemView {
  private dir="";
  constructor(leaf:WorkspaceLeaf,private lang:()=>string){ super(leaf); }
  override getViewType(){return HISTORY;}
  override getDisplayText(){return this.lang()==="zh"?"稿件版本":"Versions";}
  override getIcon(){return "history";}
  override getState(){return {dir:this.dir};}
  override async setState(state:Record<string,unknown>,result:ViewStateResult){
    await super.setState(state,result);
    if(typeof state.dir!=="string"||!/^07_Writing\/Manuscripts\/[a-z0-9_-]+$/i.test(state.dir))return;
    this.dir=state.dir;
    try{await this.show();}catch(e){this.contentEl.setText(String(e));}
  }
  private async show(tree=false){
    const dir=this.dir,app=this.app,store=new ReviewStore(app,dir);
    const root=this.contentEl;
    root.addClass("mlwlt-history");
    root.empty();
    root.createEl("h2",{text:this.getDisplayText()});
    await store.init();
    const {versions,current}=await store.list();
    const work=await store.load();
    const parked=await store.parkedIds();
    const head=root.createDiv("mlwlt-toolbar");
    action(head,"刷新",()=>this.show(tree));
    if(work&&work.parent!==current)action(head,"继续暂存 · "+work.parent,async()=>{
      if((await store.load())?.parent!==work.parent){await this.show(tree);return;}
      await openAuthor(app,dir);
    });
    const pinned=root.createDiv();
    const history=root.createEl("details");
    history.open=tree;
    history.createEl("summary",{text:"历史稿件与比较 · "+Math.max(0,versions.length-1)});
    const toolbar=history.createDiv("mlwlt-toolbar");
    action(toolbar,tree?"按日期":"来源关系",()=>this.show(!tree));
    action(toolbar,"旧稿 · 查看修改",()=>openRevision(app,dir));
    // Import can create both baselines within one clock tick. Later entries win ties.
    const ordered=versions.slice().reverse().sort((x,y)=>y.date.localeCompare(x.date));
    const choose=(label:string)=>{
      const s=toolbar.createEl("select",{attr:{"aria-label":label}});
      for(const v of ordered)s.createEl("option",{value:v.id,text:v.id});
      return s;
    };
    const left=choose("来源版本"),right=choose("目标版本");
    right.value=current;
    left.value=versions.find(v=>v.id===current)?.parent||current;
    const showDetail=async(id:string,from?:string)=>{
      const data=await store.read(id);
      const images=await plates(app,dir,id);
      const old=from?await store.read(from):null;
      root.empty();
      root.scrollTop=0;
      const nav=root.createDiv("mlwlt-reading-nav");
      action(nav,"← 稿件版本",()=>this.show(tree));
      const toc=nav.createEl("select");
      toc.setAttribute("aria-label","稿件目录");
      toc.createEl("option",{text:"目录"});
      const targets:HTMLElement[]=[];
      const entry=(el:HTMLElement,label:string,level=1)=>{
        targets.push(el);
        toc.createEl("option",{text:"　".repeat(level-1)+label});
      };
      toc.onchange=()=>{
        const el=targets[toc.selectedIndex-1];
        toc.selectedIndex=0;
        if(!el)return;
        root.scrollTop+=el.getBoundingClientRect().top-root.getBoundingClientRect().top-nav.offsetHeight-12;
      };
      toc.hidden=!!old;
      root.createEl("h3",{text:from?from+" → "+id:id});
      const article=root.createDiv("markdown-rendered");
      if(old){
        article.style.whiteSpace="pre-wrap";
        for(const x of diff(old.text,data.text)){
          if(x.old===x.new) article.appendText(x.old);
          else {
            if(x.old)article.createEl("del",{text:x.old});
            if(x.new)article.createEl("ins",{text:x.new});
          }
        }
      } else {
        // Imported text must never trigger embedded notes, remote images or code blocks.
        article.style.whiteSpace="pre-wrap";
        const chunks=new RegExp(tablePattern.source+"|"+/(?:\$\$[\s\S]*?\$\$|[^\n])*(?:\n|$)/.source,"gm");
        for(const line of data.text.match(chunks)??[]){
          const num=/^(?:\*\*)?图(\d+)[ \u3000]/.exec(line)?.[1];
          const caption=/^(?:\*\*)?((?:图|表)\d+[ \u3000]+[^。*\n]+)/.exec(line);
          if(caption){
            const anchor=article.createSpan();
            entry(anchor,caption[1]!,3);
          }
          if(num&&images.has(num))article.append(plate(article.ownerDocument,images.get(num)!,num));
          if(gapPattern.test(line.trim())){article.createDiv("ma-gap");continue;}
          if(line.startsWith("|")&&line.includes("\n|")){tableView(article,line);continue;}
          if(/^\*\*[^*\n]+\*\*\s*$/.test(line)){mathText(article.createEl("strong"),line.trim().slice(2,-2));article.appendText("\n");continue;}
          const heading=/^(#{1,6})\s+(.+)/.exec(line);
          if(heading){
            const level=heading[1]!.length;
            const el=article.createEl(("h"+level) as "h1",{text:heading[2]});
            entry(el,heading[2]!,level);
          }
          else mathText(article,line);
        }
      }
      for(const note of data.revisionNotes??[]){
        const row=root.createDiv("mlwlt-history-row");
        row.createEl("strong",{text:(note.deleted?"删除":"插入")+" · "+(note.published?"已发布":"未发布")});
        row.createEl("blockquote",{text:note.value});
        row.createEl("p",{text:note.note});
      }
      const comments=root.createEl("h3",{text:"批注 · "+data.comments.length});
      if(data.comments.length)entry(comments,"批注 · "+data.comments.length);
      toc.hidden=!!old||targets.length===0;
      for(const c of data.comments){
        const row=root.createDiv("mlwlt-history-row");
        row.createEl("strong",{text:c.id+" · "+c.author+" · "+c.status});
        row.createEl("blockquote",{text:c.quote});
        row.createEl("p",{text:c.text});
        for(const r of c.replies)row.createEl("p",{text:r.author+" · "+r.text});
      }
      for(const s of data.suggestions){
        const row=root.createDiv("mlwlt-history-row");
        row.createEl("strong",{text:(s.commentId||s.id)+" · "+s.status});
        row.createEl("p",{text:s.before+" → "+s.after});
        row.createEl("p",{text:s.reason});
      }
    };
    action(toolbar,"比较",()=>showDetail(right.value,left.value));
    const render=(v:typeof versions[number],depth:number)=>{
      const currentRow=v.id===current;
      const row=(currentRow?pinned:history).createDiv("mlwlt-history-row");
      row.style.marginLeft=(currentRow?0:Math.min(depth,5)*14)+"px";
      const resumable=parked.has(v.id)||work?.parent===v.id;
      const recovery=app.loadLocalStorage?.(recoveryKey(dir,v.id));
      row.createEl("strong",{text:v.id+(v.parent?" ← "+v.parent:" · 初始稿")+(currentRow?"   · 当前稿":"")+
        (resumable?" · 有暂存":"")+(recovery?" · 有未保存输入":"")});
      row.createEl("p",{text:v.title+"  "+v.summary});
      const bar=row.createDiv("mlwlt-toolbar");
      action(bar,"阅读",()=>showDetail(v.id));
      if(v.parent)action(bar,"本轮修改",()=>showDetail(v.id,v.parent));
      action(bar,resumable?"继续批注":"开始批注",async()=>{
        const w=await store.load();
        if(w?.parent!==v.id){
          if(app.workspace.getLeavesOfType(AUTHOR).some(l=>l.getViewState().state?.dir===dir))
            throw Error("请先在批注窗口点「暂存退出」，切换后仍可继续原稿。");
          await store.start(v.id);
        }
        await this.show(tree);
        await openAuthor(app,dir);
      });
      if(v.id!==current)action(bar,"设为当前稿",async()=>{
        if(window.confirm("切换为 "+v.id+"？不改变已有暂存稿。")){
          await store.setCurrent(v.id);
          await this.show(tree);
        }
      });
      action(bar,"Word",async()=>wordMenu(app,dir,await store.read(v.id),v.parent?(await store.read(v.parent)).text:""));
    };
    const seen=new Set<string>();
    const visit=(parent:string,depth:number)=>{
      for(const v of ordered)if((v.parent||"")===parent&&!seen.has(v.id)){
        seen.add(v.id);render(v,depth);visit(v.id,depth+1);
      }
    };
    if(tree)visit("",0);
    for(const v of ordered)if(!seen.has(v.id))render(v,0);
  }
}
