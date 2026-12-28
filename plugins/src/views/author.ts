import {inlineEditor, refreshComments, restoreDeletion, type Revision} from '../inlineEditor';
import {EditorView} from '@codemirror/view';
import { ItemView, Menu, Notice, type WorkspaceLeaf, type ViewStateResult, type App } from 'obsidian';
import {plates,plate,type Plates} from '../reviewImages';
import {render,gapPattern} from '../formulas';
import { ReviewStore, reanchor, type Work, type Comment, type Suggestion } from '../review';
import { openHistory } from './history';
import { wordMenu } from '../wordUI';
import {receive} from '../collab';
import {recoveryKey} from '../review';

export const AUTHOR = 'mlwlt-author';
// Keep unsaved work alive across view closures within this Obsidian session.
const recovery = new Map<string, Work>();
type Thread = Comment & { liked?: boolean; task?: string };
type Draft = { start:number; end:number; quote:string; reply?:string; edit?:string; replyIndex?:number; text:string; kind?:string };
type Position = {start:number; end:number};
const now = () => new Date().toISOString();
function enterPublishes(input:HTMLTextAreaElement,publish:HTMLButtonElement){
  input.onkeydown=e=>{
    if(e.key!=='Enter'||e.shiftKey||e.isComposing||e.keyCode===229)return;
    e.preventDefault();e.stopPropagation();
    if(!e.repeat)publish.click();
  };
}
const btn = (el:HTMLElement, label:string, run:()=>unknown) => {
  const b = el.createEl('button',{text:label});
  b.onmousedown = e => e.preventDefault();
  b.onclick = () => { void Promise.resolve().then(run).catch(e => new Notice(String(e))); };
  return b;
};
const choose = (el:HTMLElement, labels:string[], run:(i:number)=>void) => {
  const s = el.createEl('select');
  labels.forEach(text=>s.createEl('option',{text}));
  s.onchange=()=>run(s.selectedIndex);
  return s;
};

export async function openAuthor(app:App,dir:string) {
  const ws = app.workspace;
  const leaf = ws.getLeavesOfType(AUTHOR).find(l=>l.getViewState().state?.dir===dir) ?? ws.getLeaf('tab');
  await leaf.setViewState({type:AUTHOR,state:{dir},active:true});
  await ws.revealLeaf(leaf);
}

export class AuthorView extends ItemView {
  private dir='';
  private images:Plates=new Map();
  private db!: ReviewStore;
  private w!: Work;
  private base='';
  private root!: HTMLElement;
  private body!: HTMLElement;
  private paper!: HTMLElement;
  private side!: HTMLElement;
  private stateLabel!: HTMLElement;
  private float!: HTMLElement;
  private active='';
  private query='';
  private filter=0;
  private lines=3;
  private revisionsVisible=false;
  private original='';
  private syncTimer=0;
  private editGeneration=0;private syncing=false;
  private incoming=false;
  private retry=0;
  private persistent=false;
  private mode=0;
  private caret=0;
  private editor?:ReturnType<typeof inlineEditor>;
  private revisions:Revision[]=[];
  private stopEditor(){
    this.editor?.destroy();this.editor=undefined;
  }
  private focusRange?:Position;
  private ro?: ResizeObserver;
  private frame=0;
  private tick=0;
  private pending=false;
  private queue:Promise<boolean>=Promise.resolve(true);
  private undo:Work[]=[];
  private redo:Work[]=[];
  private busy=false;
  private epoch=0;
  constructor(leaf:WorkspaceLeaf,private lang:()=>string){ super(leaf); }
  override async onOpen(){
    const changed=(file:{path:string})=>{
      if(file.path.startsWith(this.dir+'/reviews/改稿/incoming/'))this.requestSync();
    };
    for(const event of ['create','modify'] as const){
      this.registerEvent(event==='create'?this.app.vault.on('create',changed):this.app.vault.on('modify',changed));
    }
    this.registerEvent(this.app.vault.on('rename',changed));
    this.registerDomEvent(this.containerEl.ownerDocument.defaultView??window,'focus',()=>this.requestSync());
  }
  private requestSync(){
    this.incoming=true;
    window.clearTimeout(this.syncTimer);
    this.syncTimer=window.setTimeout(()=>void this.sync(),700);
  }
  private async sync(){
    if(!this.w||!this.root||!this.incoming||this.syncing)return;
    const pause=()=>this.pending||this.busy||this.w.draft||this.editor?.composing||
      this.root.querySelector('.ma-submit, textarea:focus, input:focus, select:focus, details[open]');
    if(pause())return;
    this.incoming=false;
    this.syncing=true;
    const n=this.epoch,w=this.w,rev=w.rev,generation=this.editGeneration;
    try{
      if(!await this.flush())return;
      const result=await receive(this.app,this.dir,{...w,cleanBase:this.base});
      if(n!==this.epoch||!result)return;
      if(pause()||this.w!==w||rev!==w.rev||generation!==this.editGeneration){this.requestSync();return;}
      const hadFocus=this.editor?.hasFocus,at=this.editor?.state.selection.main.head??0;
      const right=w.text.slice(at,at+40),left=w.text.slice(Math.max(0,at-40),at);
      this.w=result.work;delete this.w.editSpans;this.change();
      const match=this.w.text.indexOf(left+right);
      this.base=this.w.cleanBase??this.original;
      this.undo=[];this.redo=[];
      this.draw();
      if(hadFocus&&this.editor){
        this.editor.dispatch({selection:{anchor:match>=0&&match===this.w.text.lastIndexOf(left+right)?
          match+left.length:Math.min(at,this.w.text.length)}});
        this.editor.focus();
      }
      if(await this.flush())new Notice(result.notice);
    }catch(e){new Notice('AI 修改暂未同步 · '+String(e));}
    finally{this.syncing=false;if(this.incoming&&n===this.epoch)this.requestSync();}
  }
  private recover(key:string){
    const current=recovery.get(key);
    if(current)return current;
    try{
      const saved=this.app.loadLocalStorage?.(key) as Work|null;
      if(saved&&typeof saved.text==='string'&&Array.isArray(saved.comments)&&
        Array.isArray(saved.suggestions)&&recoveryKey(this.dir,saved.parent)===key)return saved;
    }catch{throw Error('本地恢复记录无法读取，请保留现有暂存。');}
  }
  override getViewType(){return AUTHOR;}
  override getDisplayText(){return this.lang()==='en'?'Annotate & revise':'批注与改稿';}
  override getIcon(){return 'message-square';}
  override getState(){return {dir:this.dir};}
  override async setState(state:Record<string,unknown>,result:ViewStateResult) {
    await super.setState(state,result);
    if(typeof state.dir!=='string'||this.busy||!await this.flush())return;
    this.dir=state.dir;
    await this.readWork();
  }
  private async readWork(){
    const n=++this.epoch;
    this.busy=true;
    try{
      const db=new ReviewStore(this.app,this.dir);
      await db.init();
      const disk=await db.load();
      const id=disk?.parent??(await db.list()).current;
      const local=this.recover(recoveryKey(this.dir,id));
      const w=local??disk??await db.start(id);
      const base=await db.read(w.parent);
      const pictures=await plates(this.app,this.dir,w.parent);
      if(n!==this.epoch)return;
      this.images=pictures;
      this.db=db; this.w=w; this.original=base.text;this.base=w.cleanBase??base.text;
      this.pending=!!local; this.undo=[]; this.redo=[];
      this.draw();
      if(local){
        this.stateLabel.setText('本地恢复稿 · 待保存');
        new Notice('已恢复未存输入，保存时将核对版本。');
      }
      this.requestSync();
    }catch(e){this.contentEl.setText('无法打开批注稿：'+String(e));}
    finally{this.busy=false;}
  }
  private change(){
    this.editGeneration++;
    if(this.busy)return;
    this.pending=true;
    this.stateLabel.setText('尚未保存');
    window.clearTimeout(this.tick);
    this.tick=window.setTimeout(()=>void this.flush(),500);
  }
  private flush(){
    window.clearTimeout(this.tick);
    this.queue=this.queue.then(async()=>{
      if(!this.pending)return true;
      const key=recoveryKey(this.dir,this.w.parent);
      this.pending=false;
      try{
        const rev=await this.db.save(structuredClone(this.w));
        this.w.rev=rev;
        recovery.delete(key);
        this.retry=0;
        try{this.app.saveLocalStorage?.(key,null);}catch{new Notice('请核对未清除的本机恢复副本');}
        if(!this.pending)this.stateLabel.setText('已自动保存');
        if(this.incoming)this.requestSync();
        return true;
      }catch(e){
        this.pending=true;
        recovery.set(key,this.w);
        this.persistent=false;
        try{
          this.app.saveLocalStorage(key,structuredClone(this.w));
          this.persistent=true;
        }catch{/* Memory copy remains available if browser storage is full. */}
        if(String(e).includes('写作锁占用')&&this.retry<5){
          this.tick=window.setTimeout(()=>void this.flush(),1000*2**this.retry++);
        }
        this.stateLabel.setText('未保存 · '+String(e));
        return false;
      }
    });
    return this.queue;
  }
  override async onClose(){
    this.epoch++;this.stopEditor();this.incoming=false;this.retry=5;
    window.clearTimeout(this.syncTimer);
    this.ro?.disconnect();
    window.cancelAnimationFrame(this.frame);
    if(!await this.flush())new Notice(this.persistent?'批注尚未写入稿件，已在本机保留恢复副本。':'仅本次应用会话可恢复。请在退出 Obsidian 前重开批注页复制未存稿。',0);
  }
  private checkpoint(){
    this.undo.push(structuredClone(this.w));
    if(this.undo.length>25)this.undo.shift();
    this.redo=[];
  }
  private step(from:Work[],to:Work[]){
    const prior=from.pop();
    if(!prior)return;
    to.push(this.w); prior.rev=this.w.rev; this.w=prior;
    this.change(); this.draw();this.go(this.caret);
  }
  private async submit(){
    if(this.w.draft)throw Error('请先发布或取消草稿');
    this.root.querySelector('.ma-submit')?.remove();
    const bar=this.root.createDiv('ma-submit');
    const input=bar.createEl('input',{placeholder:'本轮修改说明'});
    bar.createSpan({text:'未解决 '+this.w.comments.filter(c=>c.status!=='resolved').length+' · 待采纳 '+this.w.suggestions.filter(s=>s.status==='pending').length});
    btn(bar,'取消',()=>bar.remove());
    btn(bar,'确认提交',async()=>{
      if(this.busy)return;
      this.root.inert=true;this.busy=true;
      try{
        if(!await this.flush())return;
        if(this.syncing||await receive(this.app,this.dir,{...this.w,cleanBase:this.base})){
          bar.remove();this.requestSync();
          new Notice('收到新的 AI 修改，核对后再提交本轮。');return;
        }
        const id=await this.db.submit(this.w,input.value.trim()||'作者审阅');
        new Notice('已归档 '+id); this.contentEl.empty(); this.leaf.detach();
        await openHistory(this.app,this.dir);
      }finally{this.busy=false;this.root.inert=false;}
    });
    input.focus();
  }
  private draw(){
    this.stopEditor();
    this.ro?.disconnect();
    this.focusRange=undefined;
    this.contentEl.empty();
    this.root=this.contentEl.createDiv('ma-review');
    const bar=this.root.createDiv('ma-bar');
    bar.createEl('strong',{text:this.w.parent});
    const menu=bar.createEl('details',{cls:'ma-options'});
    menu.createEl('summary',{text:'更多'});
    const options=menu.createDiv('ma-options-body');
    menu.onclick=e=>{if((e.target as Element).closest('button'))menu.open=false;};
    this.root.addEventListener('focusout',()=>{if(this.incoming)this.requestSync();});
    this.root.onpointerdown=e=>{if(!menu.contains(e.target as Node))menu.open=false;};
    const toc=bar.createEl("select");
    toc.setAttribute("aria-label","稿件目录");
    let indexed:string|undefined;
    const updateToc=()=>{
      const text=this.mode===2?this.base:this.w.text;
      if(text===indexed)return;
      indexed=text;
      toc.empty();
      toc.createEl("option",{text:"目录",value:""});
      for(const h of text.matchAll(/^(#{1,6}) (.+)$|^(?:\*\*)?((?:图|表)\d+[ \u3000]+[^。*\n]+)/gm)){
        const level=h[1]?.length??3;
        toc.createEl("option",{text:"　".repeat(level-1)+(h[2]??h[3]),value:String(h.index)});
      }
    };
    updateToc();
    toc.onfocus=updateToc;
    toc.onpointerdown=updateToc;
    toc.onchange=()=>{
      const at=toc.value;
      toc.selectedIndex=0;
      if(at)this.go(Number(at));
    };
    const display=choose(bar,['正文','修订','清稿预览','原稿'],i=>{
      this.mode=Math.max(0,i-1);this.revisionsVisible=i===1;this.draw();
    });
    display.selectedIndex=this.mode?this.mode+1:Number(this.revisionsVisible);
    display.setAttribute('aria-label','稿件视图');
    if(!this.mode)btn(options,'＋批注',()=>this.compose());
    btn(options,'撤销',()=>this.step(this.undo,this.redo));
    btn(options,'重做',()=>this.step(this.redo,this.undo));
    btn(options,'查找替换',()=>this.find());
    choose(options,['全部引线','仅当前','隐藏批注','无引线'],i=>{this.lines=i;this.draw();}).selectedIndex=this.lines;
    btn(options,'Word',async()=>{
      if(!await this.flush())return;
      const expected=this.w.rev;
      await wordMenu(this.app,this.dir,this.w,this.base,async (next:Work)=>{
        if(this.pending||expected!==this.w.rev)throw Error('稿件已变化');
        this.checkpoint(); this.w=next; this.change(); this.draw(); await this.flush();
      });
    });
    btn(options,'重读',async()=>{
      if(await this.flush())await this.readWork();
      else {
        const conflict=this.root.createDiv('ma-submit');
        conflict.createSpan({text:'保存冲突。请先复制暂存内容，或保留本窗口。'});
        btn(conflict,'保留',()=>conflict.remove());
        btn(conflict,'复制本地暂存并重新读取磁盘版',async()=>{
          await navigator.clipboard.writeText(JSON.stringify(this.w));
          const key=recoveryKey(this.dir,this.w.parent);
          this.app.saveLocalStorage(key,null);
          this.pending=false; recovery.delete(key); await this.readWork();
        });
      }
    });
    btn(options,'复制暂存',async()=>{
      await navigator.clipboard.writeText(JSON.stringify(this.w));
      new Notice('已复制包含正文和私人批注的暂存 JSON，请妥善保管。');
    }).title='保存冲突时可复制完整私人工作稿，包含未发布批注';
    this.stateLabel=bar.createSpan({text:this.pending?'未保存':'已保存',cls:'ma-state'});
    this.stateLabel.onclick=()=>{if(this.pending)menu.open=true;};
    btn(options,'检查 AI 修改',()=>this.requestSync());
    btn(options,'暂存退出',async()=>{if(await this.flush()&&!this.pending)this.leaf.detach();});
    btn(bar,'提交本轮',()=>this.submit());
    bar.append(menu);
    this.body=this.root.createDiv('ma-body');
    this.body.toggleClass('clean',this.lines===2||this.mode!==0);
    this.paper=this.body.createDiv('ma-paper');
    this.side=this.body.createDiv('ma-side');
    this.float=btn(this.root,'＋批注',()=>this.compose());
    this.float.addClass('ma-float');this.float.hidden=true;
    this.paper.onmouseup=e=>{
      this.focusRange=this.selection()??this.focusRange;
      this.float.hidden=!this.focusRange||this.mode!==0||this.focusRange.start===this.focusRange.end;
      this.float.style.left=Math.min(e.clientX,window.innerWidth-100)+'px';
      this.float.style.top=Math.max(0,e.clientY-45)+'px';
    };
    this.root.tabIndex=0;
    this.root.onkeydown=e=>{
      if(e.ctrlKey&&e.altKey&&e.code==='KeyM'){e.preventDefault();this.compose();}
    };
    this.paper.oncontextmenu=e=>{
      if(this.mode)return;
      e.preventDefault();
      this.focusRange=this.selection()??this.focusRange;
      new Menu().addItem(i=>i.setTitle('添加批注').onClick(()=>this.compose())).showAtMouseEvent(e);
    };
    this.renderPaper(); this.cards();
    if(this.mode)this.paper.scrollTop=this.w.scroll;
    this.paper.onscroll=()=>{
      this.float.hidden=true; this.schedule();
      // Scrolling alone must not compete with an AI reply written on disk.
      if(!this.mode&&!this.busy)this.w.scroll=this.paper.scrollTop;
    };
    this.side.onscroll=()=>this.schedule();
    this.ro=new ResizeObserver(()=>this.schedule());
    this.ro.observe(this.body);this.ro.observe(this.paper);
    this.schedule();
  }
  private find(){
    this.root.querySelector('.ma-submit')?.remove();
    const row=this.root.createDiv('ma-submit');
    const q=row.createEl('input',{placeholder:'查找'}),r=row.createEl('input',{placeholder:'替换为'});
    let at=-1;
    btn(row,'下一个',()=>{
      if(!q.value)return;
      at=this.w.text.indexOf(q.value,at+1);
      if(at<0)new Notice('已到末尾');else this.go(at);
    });
    btn(row,'替换',()=>{
      if(at>=0&&q.value&&this.w.text.startsWith(q.value,at)){
        this.replace(at,at+q.value.length,r.value);this.go(at);
      }
    });
    btn(row,'关闭',()=>row.remove());
  }
  private replace(a:number,b:number,s:string){
    this.checkpoint();
    reanchor(this.w,this.w.text.slice(0,a)+s+this.w.text.slice(b));
    this.mode=0;this.change();this.draw();
  }
  private linkCard(card:HTMLElement,id:string,at:number,orphan=false){
    const jump=()=>{
      if(orphan){new Notice('原文位置已变化，请先重新定位。');return;}
      if(this.mode===2&&this.base!==this.w.text){
        new Notice('原稿与当前稿位置不同，请切换到修订中或清稿预览。');return;
      }
      this.active=id;
      this.side.querySelectorAll<HTMLElement>('.ma-jump').forEach(e=>e.toggleClass('ma-active',e===card));
      // Scroll only the paper. Rebuilding cards loses checked threads and draft focus.
      if(this.editor){
        this.editor.dispatch({effects:EditorView.scrollIntoView(at,{y:'center'})});
      }else this.go(at);
      this.schedule();
    };
    card.classList.add('ma-jump');
    card.title=orphan?'批注待重新定位':'点击定位正文';
    card.onclick=e=>{
      if((e.target as Element).closest('button, input, textarea, select, a, details, [contenteditable]'))return;
      jump();
    };
    return jump;
  }
  private go(at:number){
    if(this.editor){
      const anchor=Math.max(0,Math.min(this.editor.state.doc.length,at));
      this.editor.dispatch({selection:{anchor},scrollIntoView:true});
      this.editor.focus();return;
    }
    const row=Array.from(this.paper.querySelectorAll<HTMLElement>('[data-row]')).reverse().find(e=>Number(e.dataset.row)<=at);
    row?.scrollIntoView({block:'center'});
  }
  private selection(){
    const range=this.editor?.state.selection.main;
    if(range)return {start:range.from,end:range.to};
  }
  private pick(id:string){
    this.active=id;this.query='';this.cards();
    const card=this.side.querySelector<HTMLElement>('[data-note].ma-active');
    // Never scroll the manuscript or Obsidian's outer pane to reveal a card.
    if(card){
      const bounds=this.side.getBoundingClientRect(), pos=card.getBoundingClientRect();
      if(pos.top<bounds.top||pos.height>bounds.height)this.side.scrollTop+=pos.top-bounds.top;
      else if(pos.bottom>bounds.bottom)this.side.scrollTop+=pos.bottom-bounds.bottom;
    }
    this.schedule();
  }
  private renderPaper(){
    this.stopEditor();
    const paper=this.paper; paper.empty();
    paper.toggleClass('ma-live',this.mode===0);
    this.revisions=[];
    if(!this.mode){
      const ed=inlineEditor(paper,{
        plates:this.images,showRevisions:this.revisionsVisible,
        text:this.w.text,base:this.base,
        notes:()=>this.lines===2?[]:this.w.comments.filter(c=>c.status!=='resolved'||this.filter===1||this.filter===2||c.id===this.active),
        selection:(start,end)=>{this.caret=end;this.focusRange={start,end};this.float.hidden=true;},
        spans:this.w.editSpans,
        edit:(text,spans,restored)=>{
          this.checkpoint();
          if(restored!==undefined){
            const old=this.revisions.find(r=>r.deleted&&r.source===restored);
            const paired=this.w.revisionNotes?.find(n=>!n.deleted&&n.source===restored);
            if(old&&paired)paired.source+=old.value.length;
          }
          reanchor(this.w,text);this.w.editSpans=spans;this.change();
        },
        revisions:items=>{
          this.revisions=items;
          // Compare against the frozen parent, not transient display numbers.
          this.w.revisionNotes=this.w.revisionNotes?.filter(n=>items.some(r=>
            r.source===n.source&&r.deleted===n.deleted&&r.value===n.value));
          queueMicrotask(()=>{if(this.revisions===items&&this.editor)this.revisionCards();});
        },
        undo:redo=>redo?this.step(this.redo,this.undo):this.step(this.undo,this.redo),
        pick:id=>this.pick(id),schedule:()=>this.schedule()
      });
      this.editor=ed;
      ed.scrollDOM.scrollTop=this.w.scroll;
      ed.scrollDOM.onscroll=()=>{
        if(this.editor!==ed)return;
        this.w.scroll=ed.scrollDOM.scrollTop;this.float.hidden=true;this.schedule();
      };
      return;
    }
    const text=this.mode===2?this.base:this.w.text;
    const paint=(el:HTMLElement,a:number,b:number,math=false)=>{
      const value=text.slice(a,b);
      if(math){
        render(el,value);return;
      }
      el.createSpan({text:value});
    };
    const inline=(el:HTMLElement,start:number,s:string)=>{
      let k=0;
      for(const m of s.matchAll(/\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\)/g)){
        const i=m.index!;
        if(i>k)paint(el,start+k,start+i);
        k=i+m[0].length;
        if(m[0][0]==='$')paint(el,start+i,start+k,true);
        else if(m[0][0]==='*')paint(el.createEl('strong'),start+i+2,start+k-2);
        else paint(el.createSpan('ma-cite'),start+i+1,start+i+m[0].indexOf(']'));
      }
      if(k<s.length)paint(el,start+k,start+s.length);
    };
    for(const m of text.matchAll(/[^\n]+(?:\n[^\n]+)*/g)){
      const s=m[0],start=m.index!;
      const num=/^(?:\*\*)?图(\d+)[ \u3000]/.exec(s)?.[1];
      if(num&&this.images.has(num))paper.append(plate(paper.ownerDocument,this.images.get(num)!,num));
      const row=paper.createDiv('ma-row');row.dataset.row=String(start);
      if(gapPattern.test(s)){row.classList.add("ma-gap");continue;}
      const heading=s.match(/^(#{1,6}) /);
      if(heading)inline(row.createEl(('h'+heading[1]!.length) as 'h1'),start+heading[0].length,s.slice(heading[0].length));
      else if(s.startsWith('|')){
        const table=row.createEl('table');
        for(const line of s.matchAll(/[^\n]+/g)){
          if(/^\|[ |:-]+$/.test(line[0]))continue;
          const tr=table.createEl('tr');
          for(const cell of line[0].matchAll(/\|([^|]+)/g))inline(tr.createEl(line.index?'td':'th'),start+line.index!+cell.index!+1,cell[1]!);
        }
      }else if(!/^<!--|^<br>/.test(s))inline(row,start,s);
    }
  }
  private compose(reply?:Thread,edit=false,replyIndex?:number){
    if(this.mode)return;
    if(!this.w.draft){
      const p=reply??this.selection()??this.focusRange??{start:0,end:0};
      this.w.draft=JSON.stringify({start:p.start,end:p.end,quote:this.w.text.slice(p.start,p.end),
        text:edit?(replyIndex===undefined?reply!.text:reply!.replies[replyIndex]!.text):'',replyIndex,reply:reply?.id,edit:edit?reply?.id:undefined,kind:reply?.kind});
      this.change();
    }
    if(this.lines===2){this.lines=3;this.draw();}
    else this.cards();
    this.float.hidden=true;
    this.side.scrollTop=0;
    this.side.querySelector('textarea')?.focus({preventScroll:true});
  }
  private revisionCards(){
    const area=this.side.querySelector<HTMLElement>('.ma-revisions');
    if(!area)return;
    area.empty();
    if(!this.revisionsVisible)return;
    for(const r of this.revisions){
      const card=area.createDiv('ma-card ma-revision');
      card.dataset.note=r.id;
      btn(card,r.deleted?'删除了内容':'插入了内容',this.linkCard(card,r.id,r.at));
      card.createEl(r.deleted?'del':'ins',{text:r.value.replace(/\n/g,'↵')});
      const notes=this.w.revisionNotes??=[];
      const existing=notes.find(n=>n.source===r.source&&n.deleted===r.deleted&&n.value===r.value);
      const note=existing??{source:r.source,deleted:r.deleted,value:r.value,note:'',published:false};
      const current=()=>card.isConnected&&this.revisions.includes(r);
      if(note.published){
        card.createEl('small',{text:'作者 · 已发布'});
        if(note.note)card.createEl('p',{cls:'ma-note',text:note.note});
        btn(card,'编辑说明',()=>{
          if(!current())return;
          this.checkpoint();note.published=false;this.change();this.revisionCards();
        });
        continue;
      }
      const input=card.createEl('textarea',{placeholder:'修订说明（可选）· Enter 发布'});
      input.value=note.note;
      const save=()=>{
        if(!notes.includes(note))notes.push(note);
        note.note=input.value;this.change();
      };
      input.oninput=()=>{if(current())save();};
      const publish=btn(card,'发布',()=>{
        if(!current())return;
        this.checkpoint();note.published=true;save();this.revisionCards();
      });
      publish.addClass('mod-cta');
      enterPublishes(input,publish);
      btn(card,'取消',()=>{
        const ed=this.editor;
        if(!current()||!ed||ed.state.doc.toString()!==this.w.text)return;
        const to=r.at+(r.deleted?0:r.value.length);
        if(!r.deleted&&ed.state.sliceDoc(r.at,to)!==r.value)return;
        ed.dispatch({changes:{from:r.at,to,insert:r.deleted?r.value:''},
          effects:r.deleted?restoreDeletion.of(r.source):[],
          selection:{anchor:r.at},scrollIntoView:true});
        ed.focus();
      }).title=r.deleted?'恢复这处被删除的文字':'撤销这处新增文字';
    }
    this.schedule();
  }
  private refreshNotes(){
    // Preserve CodeMirror's measured line heights, selection and scroll anchor.
    this.editor?.dispatch({effects:refreshComments.of(null)});
    this.cards();
  }
  private async discuss(threads:Thread[]){
    const ids=threads.map(c=>c.id);
    const work=this.w;
    if(!ids.length)return;
    if(!await this.flush()||this.pending||this.w!==work)throw Error('请先保存当前批注稿');
    const instruction='请讨论 '+this.dir.split('/').pop()+' 基于 '+work.parent+' 的活动稿批注 '+ids.join('、');
    await navigator.clipboard.writeText(instruction+(ids.length===1?'，结合原文给出建议。':'，仅讨论所选批注，按编号结合原文逐项给出建议，暂不改稿。'));
    new Notice('已复制 '+ids.length+' 条批注的讨论指令');
  }
  private cards(){
    const panel=this.side;panel.empty();
    const tools=panel.createDiv('ma-bar');
    const filter=choose(tools,['未解决','全部','已解决','延期','待定位'],i=>{this.filter=i;this.refreshNotes();});
    filter.selectedIndex=this.filter;
    const search=tools.createEl('input',{placeholder:'筛选正文、作者、类型…'});
    search.value=this.query;
    search.onchange=()=>{this.query=search.value;this.cards();};
    const save=()=>{this.change();this.refreshNotes();};
    const list:Thread[]=this.w.comments.filter(c=>([c.status!=='resolved',true,c.status==='resolved',c.status==='deferred',c.orphan][this.filter]||c.id===this.active)&&
      JSON.stringify(c).toLowerCase().includes(this.query.toLowerCase())).sort((a,b)=>a.start-b.start);
    const jump=(c:Thread)=>{this.pick(c.id);if(!c.orphan)this.go(c.start);};
    for(const dir of [-1,1])btn(tools,dir<0?'‹':'›',()=>{
      if(list.length)jump(list[(list.findIndex(c=>c.id===this.active)+dir+list.length)%list.length]!);
    });
    if(this.w.draft){
      const d:Draft=JSON.parse(this.w.draft);
      const box=panel.createDiv('ma-card ma-active');
      box.createEl('small',{text:(d.edit?'编辑':d.reply?'回复 '+d.reply:'新批注')+' · '+(d.quote.slice(0,55)||'全文')});
      const kinds=['普通','科学问题','证据核查','文献补充','语言修改','图表建议','延期确认'];
      const update=()=>{this.w.draft=JSON.stringify(d);this.change();};
      const sel=choose(box,kinds,i=>{d.kind=kinds[i];update();});
      sel.selectedIndex=Math.max(0,kinds.indexOf(d.kind??''));
      const input=box.createEl('textarea',{placeholder:'Enter 发布 · Shift+Enter 换行'});
      input.value=d.text;input.oninput=()=>{d.text=input.value;update();};
      const publish=btn(box,'发布',()=>{
        if(!d.text.trim())return;
        this.checkpoint();
        const c=this.w.comments.find(x=>x.id===d.reply);
        const entry={author:'作者',date:now(),text:d.text};
        if(c){
          if(d.edit){
            if(d.replyIndex!==undefined)c.replies[d.replyIndex]!.text=d.text;
            else {c.text=d.text;c.kind=d.kind;}
          }else c.replies.push(entry);
          this.active=c.id;
        }else{
          const id='C'+crypto.randomUUID().slice(0,8);
          const {start,end,quote,kind}=d;
          this.w.comments.push({id,start,end,quote,kind,...entry,status:'open',replies:[],orphan:this.w.text.slice(start,end)!==quote});
          this.active=id;
        }
        delete this.w.draft;this.query='';this.filter=0;save();this.pick(this.active);
      });
      enterPublishes(input,publish);
      btn(box,'取消',()=>{this.checkpoint();delete this.w.draft;save();});
    }
    const suggestions=this.w.suggestions.filter(s=>s.status==='pending');
    const decide=(items:Suggestion[],accept:boolean)=>{
      this.checkpoint();
      for(const s of [...items].sort((a,b)=>b.start-a.start)){
        if(!accept){s.status='rejected';continue;}
        if(s.orphan||this.w.text.slice(s.start,s.end)!==s.before){new Notice('定位变化，请核对 '+s.id);continue;}
        s.status='accepted';
        reanchor(this.w,this.w.text.slice(0,s.start)+s.after+this.w.text.slice(s.end));
      }
      this.change();this.renderPaper();this.cards();
    };
    if(suggestions.length){
      const actions=tools.createEl('details');
      actions.createEl('summary',{text:'建议 '+suggestions.length});
      btn(actions,'全部采纳',()=>decide(suggestions,true));
      btn(actions,'全部拒绝',()=>decide(suggestions,false));
    }
    for(const s of suggestions){
      const box=panel.createDiv('ma-card');
      this.linkCard(box,s.commentId??s.id,s.start,s.orphan||this.w.text.slice(s.start,s.end)!==s.before);
      box.createEl('small',{text:s.reason});box.createEl('del',{text:s.before});box.createEl('ins',{text:s.after});
      if(s.orphan||this.w.text.slice(s.start,s.end)!==s.before){
        box.createEl('p',{text:s.conflictText!==undefined?'收件时同一行（仅供对照） · '+s.conflictText:s.end>s.start?'现稿片段 · '+this.w.text.slice(s.start,s.end):'需人工核对原文位置'});
      }else btn(box,'采纳',()=>decide([s],true));
      btn(box,'拒绝',()=>decide([s],false));
    }
    const selected=new Set<Thread>();
    const batch=tools.createDiv('ma-batch');batch.hidden=true;
    const discuss=btn(batch,'批量与 AI 讨论',()=>this.discuss(list.filter(c=>selected.has(c))));
    discuss.disabled=true;
    discuss.title='勾选批注后复制讨论指令，仅含稿件标识、基准版本和所选编号';
    for(const [label,status] of [['解决','resolved'],['重开','open'],['删除','delete']] as const){
      btn(batch,'批量'+label,()=>{
        if(!selected.size)return;
        if(status==='delete'&&!window.confirm('删除所选 '+selected.size+' 条批注及回复？'))return;
        this.checkpoint();
        if(status==='delete')this.w.comments=this.w.comments.filter(x=>!selected.has(x));
        else selected.forEach(c=>c.status=status);
        this.active='';save();
      });
    }
    tools.createSpan({text:list.length+' 条'});
    panel.createDiv('ma-revisions');this.revisionCards();
    for(const c of list){
      const box=panel.createDiv('ma-card');
      box.dataset.note=c.id;box.toggleClass('ma-active',this.active===c.id);
      const cb=box.createEl('input',{type:'checkbox'});
      cb.onchange=()=>{
        if(cb.checked)selected.add(c);else selected.delete(c);
        batch.hidden=!selected.size;
        discuss.disabled=!selected.size;
        discuss.textContent='批量与 AI 讨论'+(selected.size?' ('+selected.size+')':'');
      };
      btn(box,c.id,this.linkCard(box,c.id,c.start,c.orphan));
      box.createEl('small',{text:' '+(c.kind??'普通')+' · '+(c.orphan?'待定位':c.status==='resolved'?'已解决':c.status==='deferred'?'延期':'待处理')});
      box.createEl('blockquote',{text:c.quote.slice(0,85)||'全文 / 插入点'});
      for(const [index,item] of [c,...c.replies].entries()){
        box.createEl('small',{text:item.author+' · '+new Date(item.date).toLocaleString()});
        box.createEl('p',{text:item.text,cls:item.author==='AI'?'ma-ai':''});
        if(index>0&&item.author==='作者'){
          btn(box,'编辑回复',()=>this.compose(c,true,index-1));
          btn(box,'删除回复',()=>{this.checkpoint();c.replies.splice(index-1,1);save();});
        }
      }
      btn(box,'回复',()=>this.compose(c));
      btn(box,c.status==='resolved'?'重开':'解决',()=>{this.checkpoint();c.status=c.status==='resolved'?'open':'resolved';this.active='';save();});
      btn(box,'与 AI 讨论',()=>this.discuss([c]));
      const more=box.createEl('details');more.createEl('summary',{text:'更多'});
      if(c.author==='作者')btn(more,'编辑',()=>this.compose(c,true));
      const task=more.createEl('input',{placeholder:'待办 / 负责人（仅本地）'});
      task.value=c.task??'';
      task.onchange=()=>{this.checkpoint();c.task=task.value;this.change();};
      btn(more,c.liked?'取消赞':'赞',()=>{this.checkpoint();c.liked=!c.liked;save();});
      btn(more,'延期',()=>{this.checkpoint();c.status='deferred';save();});
      btn(more,'关联当前选区',()=>{
        if(!this.focusRange)return;
        this.checkpoint();Object.assign(c,this.focusRange);
        c.quote=this.w.text.slice(c.start,c.end);c.orphan=false;save();
      });
      btn(more,'删除',()=>{if(!window.confirm('删除该批注及回复？'))return;this.checkpoint();this.w.comments=this.w.comments.filter(x=>x!==c);save();});
    }
    this.schedule();
  }
  private schedule(){
    window.cancelAnimationFrame(this.frame);
    this.frame=window.requestAnimationFrame(()=>this.connect());
  }
  private connect(){
    this.body.querySelector('svg.ma-wire')?.remove();
    if(this.mode)return;
    const drawLines=this.lines<2&&this.body.clientWidth>=760;
    if(!drawLines&&!this.active){
      this.paper.querySelectorAll('.ma-focus').forEach(e=>e.classList.remove('ma-focus'));
      return;
    }
    const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
    svg.classList.add('ma-wire');if(drawLines)this.body.append(svg);
    const outer=this.body.getBoundingClientRect();
    const cards=drawLines?new Map(Array.from(this.side.querySelectorAll<HTMLElement>('[data-note]'),e=>[e.dataset.note,e])):new Map<string,HTMLElement>();
    for(const el of Array.from(this.paper.querySelectorAll<HTMLElement>('.ma-anchor'))){
      const ids:string[]=JSON.parse(el.dataset.notes!);
      el.toggleClass('ma-focus',ids.includes(this.active));
      if(!drawLines)continue;
      const rect=el.getBoundingClientRect();
      if(rect.bottom<outer.top||rect.top>outer.bottom)continue;
      for(const id of ids){
        const card=cards.get(id);
        if(!card||this.lines===1&&id!==this.active)continue;
        cards.delete(id);
        const pos=card.getBoundingClientRect();
        const x=rect.right-outer.left,y=rect.bottom-outer.top,u=pos.left-outer.left,v=Math.max(6,Math.min(outer.height-6,pos.top+20-outer.top));
        const path=document.createElementNS(ns,'path');
        path.setAttribute('d','M'+x+' '+y+' H'+(u-38)+' L'+(u-6)+' '+v+' H'+u);
        path.setAttribute('class',(id===this.active?'ma-focus ':'')+(id.startsWith('R')?
          (el.classList.contains('ma-added')?'ma-blueline':'ma-redline'):''));
        path.onclick=()=>this.pick(id);svg.append(path);
      }
    }
  }
}
