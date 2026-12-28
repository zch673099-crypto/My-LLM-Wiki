// Bounded, offline TeX subset. Reject unknown commands rather than guessing.
const symbols:Record<string,string>={
  sim:"∼",times:"×",cdot:"⋅",pm:"±",leq:"≤",geq:"≥",le:"≤",ge:"≥",neq:"≠",approx:"≈",
  infty:"∞",partial:"∂",nabla:"∇",to:"→",in:"∈",qquad:"  ",quad:" ",",":" "," ":" ","%":"%",
  "{":"{","}":"}","_":"_",circ:"∘",ldots:"…",cdots:"⋯",vert:"|",mid:"∣",varepsilon:"ε",epsilon:"ϵ"
};
"alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega".split(" ").forEach((name,i)=>{
  const s=Array.from("αβγδεζηθικλμνξοπρστυφχψω")[i]!;
  if(name!=="epsilon")symbols[name]=s;
  symbols[name[0]!.toUpperCase()+name.slice(1)]=s.toUpperCase();
});
function escapeText(s:string){return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");}
function mathRun(s:string,style:string){
  return '<m:r>'+(style?'<m:rPr><m:sty m:val="'+style+'"/></m:rPr>':'')+
    '<m:t xml:space="preserve">'+escapeText(s)+'</m:t></m:r>';
}
function parse(src:string){
  const tokens=src.match(/\\[A-Za-z]+|\\.|[\s\S]/gu)??[];
  let i=0;
  function fail():never{throw Error("不支持或不完整的公式");}
  function peek(){while(/\s/.test(tokens[i]??""))i++;return tokens[i];}
  function take(){return peek()?(tokens[i++]!):fail();}
  function atom(style:string,depth:number):string{
    if(depth>64)fail();
    const t=take();
    if(t==="{")return list(style,depth+1,true);
    if(["}","_","^","&"].includes(t))fail();
    if(!t.startsWith("\\"))return mathRun(t==="-"?"−":t,style);
    const cmd=t.slice(1),arg=()=>atom(style,depth+1);
    if(cmd==="frac"||cmd==="dfrac")return "<m:f><m:num>"+arg()+"</m:num><m:den>"+arg()+"</m:den></m:f>";
    if(cmd==="sqrt"){
      if(peek()==="[")fail();
      return '<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>'+arg()+'</m:e></m:rad>';
    }
    if(cmd==="overline")return '<m:bar><m:barPr><m:pos m:val="top"/></m:barPr><m:e>'+arg()+'</m:e></m:bar>';
    if(cmd==="mathrm"||cmd==="mathbf"||cmd==="boldsymbol")return atom(cmd==="mathrm"?"p":cmd==="mathbf"?"b":"bi",depth+1);
    if(cmd==="sum")return mathRun("∑","p");
    if(cmd==="left"||cmd==="right")return arg();
    if(Object.prototype.hasOwnProperty.call(symbols,cmd))return mathRun(symbols[cmd]!,style);
    return fail();
  }
  function list(style:string,depth:number,group:boolean):string{
    let out="";
    while(peek()&&peek()!=="}"){
      const base=atom(style,depth);
      let sub="",sup="";
      while(peek()==="_"||peek()==="^"){
        const low=take()==="_";
        if(low?sub:sup)fail();
        const arg=atom(style,depth+1);
        if(low)sub="<m:sub>"+arg+"</m:sub>";else sup="<m:sup>"+arg+"</m:sup>";
      }
      const kind=sub&&sup?"sSubSup":sub?"sSub":"sSup";
      out+=sub||sup?"<m:"+kind+"><m:e>"+base+"</m:e>"+sub+sup+"</m:"+kind+">":base;
    }
    if(group&&take()!=="}")fail();
    return out;
  }
  const result=list("",0,false);
  if(i!==tokens.length)fail();
  return result;
}
export function equation(raw:string){
  const n=raw.startsWith("$$")?2:1;
  const source=raw.slice(n,-n).trim();
  if(!source||source.length>4096)throw Error("公式为空或过长");
  const tag=source.match(/\\tag\{([\d.a-zA-Z-]+)\}\s*$/);
  const body=source.slice(0,tag?.index??source.length).trim();
  const env=body.match(/^\\begin\{(aligned|matrix|pmatrix|bmatrix)\}([\s\S]+)\\end\{\1\}$/);
  let result="";
  if(env){
    const rows=env[2]!.trim().split(/\\\\/);
    if(env[1]==="aligned"){
      result="<m:eqArr>"+rows.map(r=>"<m:e>"+parse(r.replace(/&/g,""))+"</m:e>").join("")+"</m:eqArr>";
    }else{
      const cells=rows.map(r=>r.split("&"));
      if(cells.some(row=>row.length!==cells[0]!.length))throw Error("矩阵列数不一致");
      result="<m:m>"+cells.map(row=>"<m:mr>"+row.map(c=>"<m:e>"+parse(c)+"</m:e>").join("")+"</m:mr>").join("")+"</m:m>";
      if(env[1]!=="matrix"){
        const b=env[1]==="bmatrix";
        result='<m:d><m:dPr><m:begChr m:val="'+(b?"[":"(")+'"/><m:endChr m:val="'+(b?"]":")")+'"/></m:dPr><m:e>'+result+'</m:e></m:d>';
      }
    }
  }else result=parse(body);
  return "<m:oMath>"+result+(tag?mathRun("  ("+tag[1]+")","p"):"")+"</m:oMath>";
}
export const mathPattern=/(?<!\\)\$\$[\s\S]+?(?<!\\)\$\$|(?<!\\)\$(?:\\.|[^$\n\\])+\$/g;
function table(raw:string,run:(s:string)=>string){
  const rows=raw.split("\n").map(line=>line.trim().slice(1,-1).split("|").map(x=>x.trim()));
  if(rows.some(row=>row.length!==rows[0]!.length)||!rows[1]?.every(cell=>/^:?-+:?$/.test(cell)))throw Error("表格格式");
  rows.splice(1,1);
  const cell=(s:string)=>{
    let at=0,xml="";
    for(const m of s.matchAll(mathPattern)){
      xml+=run(s.slice(at,m.index))+equation(m[0]);at=m.index!+m[0].length;
    }
    return "<w:tc><w:p>"+xml+run(s.slice(at))+"</w:p></w:tc>";
  };
  const borders=["top","bottom","insideH"].map(k=>'<w:'+k+' w:val="single" w:sz="4" w:color="888888"/>').join("");
  return "<w:tbl><w:tblPr><w:tblBorders>"+borders+"</w:tblBorders></w:tblPr><w:tblGrid>"+
    rows[0]!.map(()=>"<w:gridCol/>").join("")+"</w:tblGrid>"+
    rows.map(row=>"<w:tr>"+row.map(cell).join("")+"</w:tr>").join("")+"</w:tbl>";
}
export function objects(text:string,run:(s:string)=>string){
  const items:{start:number;raw:string;xml:string;block:boolean}[]=[];
  const layout=/^<div class="mlwlt-figure-gap" aria-hidden="true">[ \t]*<br>[ \t]*<br>[ \t]*<\/div>$|^\*\*[^$\n*]+\*\*$/;
  const pattern=new RegExp("^\\|[^\\n]+\\|[ \\t]*(?:\\n\\|[^\\n]+\\|[ \\t]*)+|"+layout.source+"|"+mathPattern.source,"gm");
  for(const m of text.matchAll(pattern)){
    const raw=m[0],block=raw.startsWith("|");
    let xml="";
    try{
      if(block)xml=table(raw,run);
      else if(raw.startsWith("$"))xml=equation(raw);
      else{
        const value=raw.slice(2,-2);
        const content=raw.startsWith("<")?"<w:r><w:br/></w:r>":run(value).replace("<w:r>","<w:r><w:rPr><w:b/></w:rPr>");
        xml='<w:sdt><w:sdtPr><w:tag w:val="review-layout"/></w:sdtPr><w:sdtContent>'+content+'</w:sdtContent></w:sdt>';
      }
    }catch{ /* report source fallback */ }
    items.push({start:m.index!,raw,xml,block});
  }
  return items;
}
