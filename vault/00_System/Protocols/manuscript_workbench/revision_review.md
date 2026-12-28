# Revision and Review

## Locality

### 已有正文的逐处批注

形成完整修订稿时，在 reviews/全稿优化讨论稿.md 按阅读版同名编号标题给出本次送审的完整各节。未列章节沿用阅读版；删空某节须保留标题。文末审阅说明用独立的 `---`、空行和 `### 审阅说明（不入正文）` 隔开。不得覆盖已确认正文。临时对话建议无需反复生成文件。

1. 核对 confirmed-copy 为 PASS，运行 manuscript_workspace.py revision-annotations --project-id <稿件> --json。读取 sources（阅读版、讨论稿和书目指纹）、paragraphs（各节按阅读顺序需要说明的变更段数，含新增书目）和 changes。未生成或指纹不符时退出 3。
2. 对照前后文，逐个变更段给出具体、简短的理由，含标点、措辞、格式、移动、拆分合并、引用、数字、公式、科学边界等；相邻同类微调可共用理由，每处差异必须保留独立编号。类别为语言润色、逻辑与衔接、概念与科学表述、证据与引用或结构调整。新节按新增处理，不虚构原句。若变更涉及科学含义或证据，应指出需重新核查的范围。
3. 仅在 reviews/revision_annotations.json 精确写锁下私下设置 WIKI_WRITER_TOKEN，原命令加 --save，标准输入传 UTF-8 JSON：`{"sources":["阅读版指纹","讨论稿指纹","书目指纹"],"notes":{"2.1":[["语言润色","消除指代歧义。"]]}}`。各节数组按变更段排列；复跑不带 --save 应 PASS。任一版变化须重新比对，不按旧序号套用。查看修改只读，不代表采纳、审定证据或同意结果用途。

Revise only the requested scope. A sentence request does not authorize paragraph,
chapter, outline, evidence-map, or source-binding changes unless those changes are
required and separately presented.

## 同刊微调（整章初稿形成后）

选题、大纲、章节约定、逐段讨论和首次整合仍按原流程进行。已有完整章节（含对话中的整合稿）进入通读或润色时，若有衔接问题，可在本次修订中参考目标期刊同类论文；不另设必经步骤或确认，不因旧稿存在就提前套用。

- 先辨明相邻句的论证关系和主语范围，如总述到实例、条件限制或竞争解释。目标期刊明确时，优先看库内少量同刊、同类型论文中功能相近的原文段落。仅借鉴过渡方式，不照搬措辞，不把个例当作期刊要求。期刊未定或无可核对原文时，按上下文微调，不臆造刊风。
- 仅改必要的连接词、指代、局部语序或过渡短句。保持段序、研究对象、论证强度和引文归属；扩大适用范围或改变科学判断时单列建议，不能当成润色直接替换。按“原片段 → 建议改法 → 理由”简报，不重写整章。
- 仅作行文参照的论文不加入正文引文。实际检索按 literature_discovery.md 登记；另有补证需求时，按 evidence_and_citations.md 单独核对来源能支持的分句。审阅不授权覆盖稿件。

## Audit Dimensions

通读时沿用现有反向提纲，暂时略去作者和年份，看段落之间是否仍有清晰的科学联系。连续出现“逐篇评述—指出不足—回扣本文”时，先找能把证据连起来的共同问题。试去掉段末总结：若会损失必要的概念辨析、推断、条件、反例或承接就保留。不可为求变化删除引文或改写结论。需要跨段重组时，单列建议，不当作同刊微调直接写回。

1. Evidence completeness and precise locators.
2. Argument progression and paragraph function.
3. Claim strength versus evidence strength.
4. Result leakage or past-tense presentation of proposed work.
5. Terminology consistency.
6. Unresolved hard decisions.

Report under:

```text
Must Fix
Can Keep
Needs User Decision
Blocked by Evidence
Reverse Outline
```

An audit is advisory until the user confirms a revision. Do not silently rewrite
accepted sentences while producing a review.

## 专业润色与审查

最小修订，保护证据标记、公式、单位、否定、条件、模态、数字、适用对象及不确定性。先列核心主语和因果强度，检查 may→demonstrates、相关→机制、典型→最难、个案→全领域等升级。没有新证据不得补引或加强。逐段交付原句、改句、必要理由；纯格式变更合并。结果段或图注改变科学表述先走 result_acceptance。模拟审稿、返修与投稿清单见 publication_and_response。
