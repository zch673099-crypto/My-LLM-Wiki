import { build } from 'esbuild';
import { strict as assert } from 'node:assert';
const out = await build({ entryPoints:['src/word.ts'], bundle:true, write:false, format:'esm', platform:'browser' });
const { exportDocx, importDocx }=await import('data:text/javascript;base64,'+Buffer.from(out.outputFiles[0].contents).toString('base64'));
const comment={id:'C1',start:2,end:6,quote:'研究\n水',author:'作者',date:'2026-01-01',text:'示例<甲>',status:'resolved',replies:[{author:'AI',text:'建议',date:'2026-01-02'}]};
const w={parent:'20261218-01',text:'初稿研究\n水头',comments:[comment]};
const base='初稿说明\n水头';
const bytes=await exportDocx(w,base,'changes');
const xml=Buffer.from(bytes).toString();
for(const token of ['<w:ins ','<w:del ','<w:delText ','<w:trackRevisions','w15:paraIdParent','w15:done="1"','&lt;甲&gt;','<w:commentRangeStart','<w:commentRangeEnd','<w:commentReference','20261218-01']) assert.ok(xml.includes(token),token);
const plain=await exportDocx(w,base,'clean');
assert.doesNotMatch(Buffer.from(plain).toString(),/comments.xml|w:delText|w:ins |建议/);
const detached=[];
const withNote=await exportDocx({...w,comments:[{...comment,orphan:true}]},base,'comments',detached);
assert.ok(Buffer.from(withNote).toString().includes("待定位 C1")&&detached.length===1);
const math="± ≤ $x$ 与 $y=-200\\sim-100$ m\n$$\\frac{h_i^2}{\\sqrt{\\Delta x}}\\tag{1}$$\n|x|y|\n|---|---|\n|1|2|\n$\\unknown{x}$";
const warnings=[];
const science=Buffer.from(await exportDocx({...w,text:math},base,'clean',warnings)).toString();
for(const token of ['<m:oMath>','<m:f>','<m:rad>','<m:sSubSup>','<w:tbl>','∼','−','Δ','(1)','\\unknown']) assert.ok(science.includes(token),token);
assert.equal(warnings.length,1);
await assert.rejects(importDocx(bytes.slice(0,40)));
if(typeof DOMParser!=='undefined'){
  const imported=await importDocx(bytes);
  assert.equal(imported.text,w.text);
  assert.equal(imported.comments[0].quote,comment.quote);
  assert.equal(imported.comments[0].status,'resolved');
  assert.equal(imported.comments[0].replies[0].text,'建议');
}
console.log("Word export, anchors, redlines, clean mode, invalid input: pass. DOM import tested:",typeof DOMParser!=='undefined');
