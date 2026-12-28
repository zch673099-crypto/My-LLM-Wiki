from pathlib import Path
from html import escape
import json
root=Path(__file__).resolve().parents[1]
assets=root/'docs/assets'
rows=json.loads((root/'tools/cases.json').read_bytes())
def put(p,t): p.write_bytes(t.encode())
icons=['M4 17a13 13 0 1 0 26 0a13 13 0 1 0-26 0M27 27l10 10','M4 34V9l10-5 12 5 10-5v25l-10 5-12-5-10 5M14 4v25M26 9v25','M3 8h18M12 4v4M7 12l12 12M18 9Q16 19 4 24M20 35l8-20 8 20M23 29h10','M3 7Q14 4 20 11Q26 4 37 7v25q-9-3-17 2-7-5-17-2ZM20 11v23','M10 5h22v30H6V5h4M12 14h12M12 22l5 5 10-10','M6 15a6 6 0 1 0 0-12 6 6 0 1 0 0 12M32 23a6 6 0 1 0 0-12 6 6 0 1 0 0 12M13 37a6 6 0 1 0 0-12 6 6 0 1 0 0 12M10 14l3 11 14-6M12 10l14 5','M5 35l3-11L28 4l8 8-20 20ZM23 9l8 8M8 24l8 8','M4 7h30v26H4ZM10 18l6 6 12-12','M2 21h9l5-14 7 26 5-12h10']
colors=['#205fbb','#946100','#007764','#007764','#7352bb','#946100','#bd4738','#7352bb','#205fbb']
guide='# VS Code · Skill guide / 技能演练\n\nOpen AI-Demo at START.md. Choose one client and copy a prompt. Results below are expected outputs. Skill access can depend on workspace trust, permissions and installed dependencies. For formal writes use a dedicated local Git root and follow AI_COLLABORATION.md.\n\n请在 AI-Demo 库根目录任选一个客户端。结果是预期示例。只阅读示例无需模型，实际调用需登录，部分检查需 Python。正式入库另需原文、用户确认及工作锁。\n'
for i,row in enumerate(rows):
 k,cn,en,zc,ec,zo,eo=row
 put(assets/(k+'.svg'),f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-3 -3 46 46" width="46" height="46"><rect x="-3" y="-3" width="46" height="46" rx="12" fill="#f3f7fc"/><path d="{icons[i]}" stroke="{colors[i]}" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>')
 guide+=f'\n## {cn} · {en}\n\nCodex `${k}` · Claude Code `/{k}`\n\n'
 for q,end in [(zc+' 只读，不改文件。',zo),(ec+' Read only. Do not edit files.',eo)]:
  guide+=f'```text\n{q}\n```\n\n→ {end}\n\n'
put(root/'vault/00_System/Protocols/skills-guide.md',guide)
for zh in (False,True):
 def t(en,cn):return cn if zh else en
 cards=''
 for i,(k,cn,en,zc,ec,zo,eo) in enumerate(rows):
  q=t(ec+' Read only. Do not edit files.',zc+' 只读，不改文件。')
  cards+=f'<article><img src="assets/{k}.svg" alt=""><h3>{t(en,cn)}</h3><code>{k}</code><p>{q}</p><small>→ {t(eo,zo)}</small><div>'+''.join(f'<button data-prefix="{prefix}">{label}</button>' for label,prefix in [(t("Copy","复制"),""),("Codex","$"+k+" "),("Claude Code","/"+k+" ")])+'</div></article>'
 page=root/'docs'/t('index.html','zh.html')
 block=f'''<section class="wrap block" id="skills"><div class="eyebrow">VS CODE &nbsp; / &nbsp; 09 SKILLS</div><h2>{t("Try a research task","试一次科研任务")}</h2><p>{t("Open AI-Demo in VS Code. Choose an extension and sign in. Copy a read-only request with or without a skill name. Arrows show expected output.","用 VS Code 打开 AI-Demo 根目录，任选一种扩展并登录。复制自然语言或指定客户端的指令。箭头后为预期输出。")}</p><div class="skillgrid">{cards}</div><output aria-live="polite"></output></section>'''
 import re
 put(page,re.sub('<!--skills-->.*?<!--end-->',lambda m:'<!--skills-->'+block+'<!--end-->',page.read_text('utf8'),flags=re.S))
