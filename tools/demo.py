"""Build the teaching overlay from public bibliographic metadata and original exercises."""
from pathlib import Path
import json, yaml, sys, subprocess, hashlib
src=Path(__file__).resolve().parents[1]
D=src/'examples'
def put(p,t):
 p=D/p
 p.parent.mkdir(exist_ok=True,parents=True)
 p.write_text(t,encoding='utf8',newline='\n')
def fm(d):return '---\n'+yaml.safe_dump(d,allow_unicode=True,sort_keys=False)+'---\n\n'
def dump(p,d):put(p,json.dumps(d,ensure_ascii=False,indent=2)+'\n')
project='07_Writing/Manuscripts/agent-lab/'
refs="""1706.03762|Vaswani|Attention Is All You Need|注意力与机器翻译|Compare translation tasks before extending the claim to agents.
1810.04805|Devlin|BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding|双向预训练与语言理解|Distinguish pre-training from task-specific fine-tuning.
2005.14165|Brown|Language Models are Few-Shot Learners|上下文中的少样本学习|Track the effect of examples while weights stay fixed.
2005.11401|Lewis|Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks|检索增强生成|Which retrieved passage actually supports the answer?
2210.03629|Yao|ReAct: Synergizing Reasoning and Acting in Language Models|交替推理与行动|Locate the external observation that changes the plan.
2201.11903|Wei|Chain-of-Thought Prompting Elicits Reasoning in Large Language Models|中间推理示例|Which task types benefit from demonstrations?
2303.11366|Shinn|Reflexion: Language Agents with Verbal Reinforcement Learning|文字反馈与反思|Look for the memory reused on the next attempt.
2302.04761|Schick|Toolformer: Language Models Can Teach Themselves to Use Tools|工具调用的自监督学习|Separate choosing a tool from validating the returned value.
2308.11432|Wang|A Survey on Large Language Model based Autonomous Agents|自主智能体综述|Map the roles of profile, memory, planning and action.
2304.03442|Park|Generative Agents: Interactive Simulacra of Human Behavior|生成式智能体|Trace how a memory influences behaviour in a simulated town.
2310.11511|Asai|Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection|自我检索与评价|Can an independent reader verify the self-critique?
2211.09110|Liang|Holistic Evaluation of Language Models|语言模型的多维评价|Compare capability, robustness and the cost of evaluation.""".splitlines()
topics="""Attention|注意力|注意力权重决定当前表示从哪些位置聚合信息。|Which tokens contribute to the current representation?|1
Transformer|变换器|注意力层和前馈层共同变换序列表示。|Trace a token through one layer.|1
Pretraining|预训练|先用通用语料学习表示，再适配具体任务。|Which parameters change in adaptation?|2
LLM|大语言模型|文本续写可以借助上下文中的任务示范。|What if the same problem is rephrased?|3
Context|上下文学习|改变提示中的例子可能改变同一模型的输出。|Vary examples while keeping the task fixed.|3
Retrieval|信息检索|相关性排序决定进入上下文的候选材料。|Check what the retriever missed.|4
RAG|检索增强生成|生成模型结合外部检索片段作答。检索命中后还需检查原句。|Identify the precise supporting sentence.|4
Memory|记忆|持久记录可让后续行动参考较早的观察。|How old is the retrieved observation?|10
Planning|规划|目标分解产生可执行步骤，反馈可以调整顺序。|What observation would change the plan?|9
Action|行动|工具调用让智能体获得环境返回的信息。|Save both the request and the response.|5
Observation|观察|外部观察能约束下一步行动的选择。|Which observation rules out the first guess?|5
Tool Use|工具使用|工具的选择、参数和返回值各有不同的错误来源。|Which part of the call failed?|8
Reflection|反思|失败反馈可被转写为下一轮可调取的经验。|Can a stored critique be wrong?|7
Agent|智能体|从任务目标出发，依据观察选择下一步行动。|Where does the human intervene?|9
Evaluation|评价|不同评价场景需要分别报告指标及条件。|Which test setting does the result cover?|12
Evidence|证据|评估一条结论需核对其所依赖的材料和适用范围。|Could an independent reader repeat the check?|11
Prompting|示例提示|固定任务与模型，只改变提示中的中间步骤示范。|Hold the task constant and vary examples.|6
ReAct|推理与行动|按时间记录行动前预期、工具返回与下一步选择。|Mark where the plan changes.|5
Tool selection|工具选择|比较无调用、正确调用和参数错误三种条件。|Compare correct and malformed inputs.|8
Memory retrieval|记忆检索|比较取回相关经历与省略经历后的行动。|Remove one memory and repeat.|10
Reflexion|语言反馈|固定评价条件，比较加入文字反思前后的重试。|Inspect a retry under the same conditions.|7
Self-RAG|检索与自评|分别记录是否检索、材料相关性和结论支持程度。|Separate relevance from support.|11
Verification|独立核查|逐项匹配原文、数值和结论，标记无法核定的部分。|What independent check is possible?|12
Benchmarking|基准评测|按任务列出分母、成功条件与失败种类。|Report the denominator for each task.|12
Retrieval and support|检索与证据|相关段落可能只解释背景，检查句子能否支持具体结论。|Find a relevant passage that does not support the answer.|4
Agent feedback|反馈与决策|比较工具反馈和自我反思，区分新增观察与已有信息重组。|Which step adds new evidence?|7
Research agents|科研智能体|分开验证程序执行、证据定位与科学解释。|Could correct execution still yield a weak claim?|9
Do sources agree|来源是否一致|如果两段资料的时间区间不同，应该怎样比较？|Check dates before combining evidence.|4
When to retry|何时重试|重试成本超过信息价值时怎样停止？|Specify one stopping condition.|5
Can tools err|工具会出错吗|工具成功返回了错误单位的数值，如何发现？|Change the units and repeat.|8
What generalizes|能否推广|怎样区分记住示例与迁移能力？|Change the setting while preserving the task.|12""".splitlines()
catalog={};ids=[];groups=['concepts']*16+['methods']*8+['synthesis']*3+['questions']*4
names=[g+'/'+r.split('|')[0] for g,r in zip(groups,topics)]
links=lambda seq:' · '.join('[['+names[i]+']]' for i in seq)
put('index.md','# AI Atlas · 智能体知识导览\n\n'+''.join('## '+g.title()+'\n\n'+''.join('| [['+n+']] | '+r.split('|')[1]+' | 2026-01-01 |\n' for n,r,group in zip(names,topics,groups) if group==g)+'\n' for g in ('concepts','methods','synthesis')))
for i,line in enumerate(refs,1):
 ar,author,title,zh,question=line.split('|');sid='demo_%02d'%i;ids.append(sid)
 url='https://arxiv.org/abs/'+ar
 related=[k for k,l in enumerate(topics) if int(l.split('|')[-1])==i]
 note='04_Source_Notes/Reading_Notes/'+sid+'.md' if i in (1,4,5,9,11) else None
 base=dict(title=title,year=2000+int(ar[:2]),authors=[author+' et al.'],source_type='paper',source_group=['AI'],url=url)
 catalog[sid]=base
 rec=dict(base,type='literature_progress',record_schema_version=1,source_id=sid,registry_ref=sid,zh_title=zh,metadata_status='partial',registry_status='linked',raw_status='external',conversion_status='not_started',conversion_quality='unchecked',translation_status='not_started',reading_status='abstract' if note else 'unread',reading_note=note,reading_note_status='present' if note else 'missing',deep_read_status='not_started',audit_status='not_started',source_note_status='missing',wiki_status='candidate',priority='high' if note else 'medium',wiki_pages=[names[k]+'.md' for k in related],added_date='2026-01-01',last_updated='2026-01-01')
 put('_meta/literature_records/'+sid+'.md',fm(rec)+f'# {title}\n\n[{author} et al. · arXiv {ar}]({url})\n\n{zh} · {question}\n\n'+links(related)+'\n')
 if note:put(note,fm(dict(source_id=sid,type='reading_note'))+f'# {zh} · Reading prompt\n\n[Public abstract]({url})\n\n{question}\n\n练习 · 核对摘要中的任务、对照与适用范围。写下一个能推翻初步判断的观察。\n\n'+links(related)+'\n')
put('_meta/source_registry.yml',yaml.safe_dump(dict(schema_version=1,sources=catalog),allow_unicode=True))
for i,line in enumerate(topics):
 en,zh,body,prompt,no=line.split('|');no=int(no)
 put(names[i]+'.md',fm(dict(type=groups[i],domain='AI',evidence_strength='unverified',sources=[ids[no-1]]))+f'# {en} · {zh}\n\n{body}\n\n**Exercise**  {prompt}\n\n'+links([(i-1)%31,(i+1)%31,(i+9)%31])+'\\n\\n'.replace('\\n','\n')+f'延伸阅读 / Further reading · [[_meta/literature_records/{ids[no-1]}|{refs[no-1].split("|")[1]} et al.]] · Teaching note, not a verified claim.\n')
for i,(title,parts) in enumerate([
 ('Retrieval', [('A hit','搜索返回一篇讨论电池容量的文章。问题是续航多久。','A search hit mentions capacity. The question asks about runtime.'),('A check','圈出单位。毫安时与小时之间还差哪项观测？','Mark the units. Which measurement would turn capacity into hours?')]),
 ('Agent', [('Plan','先登记预期和一项可推翻它的观察。','Write down one prediction and a possible refutation.'),('Observe','保存工具输入和返回值。检查新增证据是否改变行动。','Log tool inputs and observations. Would the next action change?')]),
 ('Evaluation', [('Test','把六条陈述及其依据分列两栏。','List six claims alongside their excerpts.'),('Audit','记录不一致和无法核实的陈述，并保留分母。','Separate mismatches from missing evidence. Report the denominator.')])]):
 sid='demo_lesson'+str(i+1)
 path=f'03_Raw_Sources/Converted/Papers/{sid}.md'
 zh=path.replace('/Papers/','/Translations/').replace('.md','_zh.md')
 for loc,k in [(path,2),(zh,1)]:
  put(loc,fm(dict(source_id=sid,source_role='reading_aid' if k==1 else 'teaching',title=title,language='zh' if k==1 else 'en'))+'# Tutorial · '+title+'\n\n'+'\n\n'.join(f'## §{n+1} {z[0]}\n\n{z[k]}' for n,z in enumerate(parts))+'\n')
 lesson=dict(rec,source_id=sid,registry_ref=sid,title='Lab · '+title,zh_title=['检索命中之后','调查与观察','核查分母'][i],authors=['My LLM Wiki'],year=2026,source_type='paper',raw_status='unknown',converted_file=path,conversion_status='checked',conversion_quality='A',translation_file=zh,translation_date='2026-01-01',translation_status='checked',wiki_pages=[],reading_status='unread',reading_note=None)
 lesson.pop('url')
 catalog[sid]={k:lesson[k] for k in ('title','year','authors','source_type','source_group')}
 if i==0:
  note='04_Source_Notes/Reading_Notes/demo_lesson1.md'
  lesson.update(deep_read_status='in_progress',reading_note=note,reading_note_status='present')
  put(note,fm(dict(source_id=sid,type='reading_note'))+'# Practice · 练习\n\n§1 检索命中只提供线索。\n\n§2 请计算 3000 mAh 电池在 500 mA 恒定负载下的理想续航。\n')
  dump('_meta/reading_state/'+sid+'.json',dict(schema_version=1,source_id=sid,current_chapter='§2',phase='chapter_presented',awaiting_user=True,updated_at='2026-01-02T12:00:00Z',workflow_mode='standalone_paper'))
 put('_meta/literature_records/'+sid+'.md',fm(lesson)+f'# Tutorial · {title}\n\nOriginal exercise. No empirical results.\n')
put('_meta/source_registry.yml',yaml.safe_dump(dict(schema_version=1,sources=catalog),allow_unicode=True))
put('_meta/reading_events.jsonl',''.join(json.dumps(dict(source_id='demo_lesson'+str(i),event='translated',date='2026-01-01',event_id='demo-event-'+str(i)))+'\n' for i in [1,2,3]))
for k,nums in enumerate(((1,4,11),(9,5,7)),1):
 route='R1.L'+str(k)
 candidates=['cand_AI%02d'%n for n in nums]
 for name,n in zip(candidates,nums):
  sid=ids[n-1]
  put(project+'literature/candidates/'+name+'.md',fm(dict(type='literature_candidate',project_id='agent-lab',candidate_id=name,route_ids=[route],source_id=sid,evidence_role='none',title=catalog[sid]['title']))+'# '+catalog[sid]['title']+'\n\nReading sequence · '+' → '.join('[['+c+']]' for c in candidates if c!=name)+'\n\n- 发现来源：[['+route+']]\n- 正式记录：[[_meta/literature_records/'+sid+']]\n\n## 学术谱系\n\n仅示范阅读次序，不推断引用关系。\n')
 put(project+'literature/routes/'+route+'.md',fm(dict(type='literature_route',schema_version=2,project_id='agent-lab',route_id=route,route_kind='mainline',parent_route_id=None,locked_until_route_id=None))+'# '+route+'\n\n## 路线定位\n\n'+['Retrieval','Agency'][k-1]+'\n\n## 阅读顺序\n\n'+'\n'.join(f'{h+1}. [[{a}|{catalog[ids[nums[h]-1]]["title"]}]]' for h,a in enumerate(candidates))+'\n\n## 学术谱系\n\n教学建议顺序。\n\n## 解锁条件\n\nOpen\n\n## 稿件用途\n\nDiscussion\n')
put('30_Projects/Registry/agent-lab.md',fm(dict(type='research_project',research_project_id='agent-lab',title='Agent verification · 教学项目',status='active',sync_mode='manual_import',manuscripts=['agent-lab'],sources=[]))+'# Verification lab\n\n[[Agent evidence]] · [[R1.L1]] · [[R1.L2]]\n')
put('30_Projects/项目总览.md','# Projects\n\n[[30_Projects/Registry/agent-lab]]\n')
dump(project+'workspace.json',dict(schema_version=1,project_id='agent-lab',title='From retrieval to evidence',status='planning',source_bindings={},results_authorized=False,current_version=0,confirmed_sections=[],draft_language='zh-CN',genre='journal_neutral_research_article'))
put(project+'claim_map.md','# Claim map\n\n| ID | Claim | Ref | Role | Status | Section |\n|---|---|---|---|---|---|\n| CLM-001 | A hit alone cannot establish support | demo_04 | paper_evidence | needs_revalidation | Discussion |\n')
data=[('A','yes','yes'),('B','yes','no'),('C','yes','yes'),('D','yes','yes'),('E','yes','no'),('F','no','no')]
put('30_Projects/AgentLab/synthetic.csv','item,retrieved,supported\n'+''.join(','.join(row)+'\n' for row in data))
art='# From retrieval to evidence · 从检索到证据\n\n*Teaching example · 合成数据，禁止用作实证。*\n\n## Question · 问题\n\nCan we count every retrieved passage as support? 检索命中能否直接作为论据？\n\n## Method · 方法\n\nScore each of six fictional claims for retrieval and direct support. Only count a match if the excerpt addresses the claim and units. 对六条虚构陈述核查对象和单位。\n\n## Results · 结果\n\nFive claims had a hit. Three had support. 检索命中五条，其中三条得到支持。\n\n## Discussion · 讨论\n\nInspect B and E before generalizing. 核对原句后再写入结论。延伸阅读 [Lewis et al.](https://arxiv.org/abs/2005.11401)。\n'
for k,(title,rows) in enumerate([('Retrieval',[('Hits',5),('Misses',1)]),('Support',[('Supported',3),('No support',3)]),('Among 5 hits',[('Direct',3),('Off target',2)]),('Audit',[('Yes',3),('Mismatch',2),('Missing',1)])],1):
 svg='<svg xmlns="http://www.w3.org/2000/svg" width="500" height="212"><rect width="500" height="212" fill="#f5f8fd"/><g fill="#152b49" font-family="sans-serif" font-size="18"><text x="20" y="30">'+title+' / Synthetic counts</text>'
 for j,(t,n) in enumerate(rows):
  y=62+j*51
  svg+=f'<text x="20" y="{y+14}">{t}</text><rect x="146" y="{y-4}" width="{n*49}" height="23" fill="{["#2666b4","#cd633e","#694ec0"][j]}"/><text x="{158+n*49}" y="{y+14}">{n}</text>'
 put(f'30_Projects/AgentLab/f{k}.svg',svg+'</g></svg>')
 art+=f'\n![{title}](../../30_Projects/AgentLab/f{k}.svg)\n'
put('30_Projects/AgentLab/Agent evidence.md',art+'\n[Six teaching cases](synthetic.csv)\n')
put('START.md','''# From LLMs to AI Agents
**Teaching vault · 教学演示库**   All reading events, comments and counts are synthetic. All paper links refer to public bibliographic records.

1. Review and enable the bundled plugin. Command Palette → Open research desk. 审查并启用随附插件，从命令面板打开「科研工作台」。
2. [[03_Raw_Sources/Converted/Papers/demo_lesson1|Read the exercise]] · [[03_Raw_Sources/Converted/Translations/demo_lesson1_zh|中文对读]] · [[04_Source_Notes/Reading_Notes/demo_lesson1|Resume §2]]
3. [[index|Explore the atlas]] → [[RAG]] → [[Verification]] → [[Research agents]] · 从检索走向验证。
4. [[R1.L1|Retrieval papers]] · [[R1.L2|Agent papers]] · [[Agent evidence|See four figures]].
5. Open Writing → Versions. Compare drafts and add a comment to the third. 写作 → 稿件版本 → 选择第三稿并批注。

Start your own research in a separate Starter vault. 请另开空白库保存自己的研究。

## VS Code · Optional / 可选

Open this same folder in VS Code. Review the workspace, choose Codex or Claude Code from the extension recommendations and sign in separately. In a new local chat try the read-only prompt below. Check the project skill list using $ in Codex or / in Claude Code. No CLI is required for the offline tour.

用 VS Code 打开本页所在的库根目录，审查项目后任选 Codex 或 Claude Code 扩展并登录。用新会话尝试下方指令。独立命令行检测不能判断扩展是否正常。使用外部模型前确认材料许可，同时只让一个助手写入。

```text
Read the project instructions and list the nine local workflows. Point out missing dependencies. Do not edit or upload files.
```
```text
只读核对本库入口和九项技能，区分已发现的文件与实际可调用的功能。告诉我从哪里开始，不修改文件，不主动上传资料。
```

[9 skill examples · 九项技能案例](00_System/Protocols/skills-guide.md)
''')

import tempfile
sys.path.insert(0,str(src/'vault/00_System/Scripts'))
from manuscript_workspace import ManuscriptWorkspace
with tempfile.TemporaryDirectory() as folder:
 root=Path(folder)
 ManuscriptWorkspace(root).init('agent-lab','From retrieval to evidence','research-article')
 for p in (root/project).rglob('*.md'):
  dest=p.relative_to(root)
  if p.name!='claim_map.md':
   put(dest,p.read_text(encoding='utf8').replace('Example','From retrieval to evidence'))

from wiki_core.confirmed_copy import fingerprint, clean
unit=art.split('## Results')[0].strip()+'\n\n## Exercise · 练习\n\nFive claims return a passage in this fictional task. How many pass the unit check? State both denominators. 请分开报告命中比例和通过复核的比例。'
put(project+'draft/04_methods.md',unit+'\n')
put(project+'outline.md','# Outline\n\n## O04 Evidence audit\n')
put(project+'decisions.md','# Synthetic acceptance · 教学演示\n\n## S001\n- status: accepted\n- scope: Classroom exercise only\n\n## C001\n- status: accepted\n- level: reading_map\n- reading: 4/S001/'+fingerprint(unit)+'\n')
article='---\naccepted_through: "4"\n---\n\n# From retrieval to evidence\n\n## Abstract\n\n## Keywords\n\n## 4. Evidence audit\n\n'+clean(unit,layout=True)+'\n'
put(project+'reading/已确认稿.md',article+'<!-- accepted-copy:'+fingerprint(article)+' -->\n')
