from pathlib import Path
import fitz
base=Path(__file__).resolve().parents[1]/'docs/assets'
base.mkdir(exist_ok=True,parents=True)
def svg(inside,w=108,h=108):
 return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">{inside}</svg>'
def save(name,s,px=0):
 (base/(name+'.svg')).write_bytes(s.encode())
 if px:
  doc=fitz.open(stream=s.encode(),filetype='svg')
  page=doc[0];zoom=px/page.rect.width
  page.get_pixmap(matrix=fitz.Matrix(zoom,zoom),alpha=True).save(str(base/(name+'.png')))
navy='#102442';blue='#427fec';teal='#18b591';yellow='#ffbc3d';red='#ed6554';purple='#8668d7'
def mark(b=blue,t=teal,y=yellow,k=navy,extra=''):
 return f'''<g stroke="{k}" stroke-width="4.6" stroke-linecap="round" stroke-linejoin="round">
 <path d="M17 41V12Q43 15 54 39Q65 15 91 12V41" fill="{y}"/>
 <path d="M6 25Q33 27 54 43Q75 27 102 25L77 93L54 74L31 93Z" fill="#fff"/>
 <path d="M6 25L29 44L31 93L8 76Z M102 25L79 44L77 93L100 76Z" fill="{b}"/>
 <path d="M29 44L54 50L79 44L77 93L54 74L31 93Z" fill="{t}"/>
 <path d="M54 51V74"/><circle cx="54" cy="47" r="8.5" fill="{y}"/></g>{extra}'''
save('logo',svg(mark()),512)
save('dark',svg(mark('#2863b4','#008477',yellow,'#e7f2fc')))
save('mono',svg('<path d="M7 24 28 88 54 59 80 88 101 24 54 43Z" fill="none" stroke="currentColor" stroke-width="9" stroke-linejoin="round"/><circle cx="54" cy="43" r="10" fill="currentColor"/>'))
save('favicon',svg(mark()),64)
def txt(x,y,size,s,c=navy,weight=500):
 return f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" fill="{c}" font-weight="{weight}">{s}</text>'
def group(x,y,z,s):return f'<g transform="translate({x} {y}) scale({z})">{s}</g>'
def dot(x,y,c,r=6):return f'<circle cx="{x}" cy="{y}" fill="{c}" r="{r}"/>'
def line(path,c=navy):return f'<path d="{path}" stroke="{c}" stroke-width="3.5" fill="none" stroke-linecap="round"/>'
def box(x,y,w,h,c,r=12):return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{c}"/>'
for i,(b,t,y,s) in enumerate([(blue,teal,yellow,''),(blue,'#86b8fb',yellow,line('M74 6v21l6-4 6 4V6',red)),(teal,'#9bdbbb',blue,line('M23 16L54 6 83 16')+dot(23,16,red)+dot(54,6,yellow)+dot(83,16,blue)),(purple,blue,yellow,dot(54,10,purple)+line('M54 15V23')),('#2b96b7',teal,red,line('M16 15 32 8 43 15 70 5 90 14',blue)),(red,'#ff975b',yellow,line('M78 28 98 6',purple)),('#ec5844','#cd3b4f',yellow,dot(54,9,yellow,8)+dot(39,6,red,3)+dot(69,6,red,3))]):
 save('theme-'+str(i),svg(mark(b,t,y,extra=s)))
banner=box(0,0,1280,640,'#f4f8fd',0)+txt(86,123,22,'OPEN RESEARCH WORKSPACE','#3363ac')+txt(80,288,98,'My LLM Wiki',navy,700)+txt(86,363,35,'Your library. Your questions. Your writing.')+txt(87,416,28,'One local workspace for research with AI.','#456082')
for i,c in enumerate([blue,teal,yellow,red]):banner+=box(88+i*49,510,43,9,c,4)
for i,(x,y,c) in enumerate([(902,86,blue),(1160,135,teal),(1230,375,yellow),(1060,554,red),(821,480,purple),(756,224,yellow)]):
 banner+=line(f'M994 320 L{x} {y}','#cfdced')+dot(x,y,c,12+i)
banner+=group(818,146,3.24,mark())
save('social-preview',svg(banner,1280,640),1280)
save('wordmark',svg(group(3,4,.88,mark())+txt(117,69,50,'My LLM Wiki',navy,700),452,108))
# Architecture diagrams are standalone editable SVG files. Preserve official icons.
for i,(label,c) in enumerate([('MIT',navy),('Obsidian Desktop','#6443a4'),('Claude Code','#a94325'),('Codex','#155abc'),('9 Skills','#06755c'),('Docs EN / ZH','#284870')]):
 width=round(len(label)*7.1+28)
 save('badge-'+str(i),svg(box(0,0,width,26,c,6)+txt(12,18,13,label,'white',600),width,26))
