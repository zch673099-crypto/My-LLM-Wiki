# 分批接受结果｜一份预览，只批准列出的用途

## 1. 拟议

外部研究端负责执行、研究结论及资格判定。此处只处理研究者同意带入稿件的特定表述。先核验研究者确认的结论、版本、条件、实际运行的确定性输出、适用范围、反证与使用许可。不能从技术成功、资格通过、相关性或空字段推断科学接受。未批准保持占位；`results_authorized` 无论 true/false 都不能替代分项决定。

在 figures_and_tables 的示例基础上，冻结数据与提交、核查说明与回执，补一项声明（假设性示例，非实际研究结果）：

```json
{"RES-001":{"claim_id":"CLM-014","metric":"mae","statement":"模拟样例的平均绝对误差为 0.21 m。",
"strength":"medium","limits":"限模拟样例，4/5 条记录有效。",
"targets":["draft/06_results_placeholder.md"],"assets":["table:TAB-001#row-mae"]}}
```

放入 manifest 的 results。六列 claim_map 增加同文的 `research_result`，证据格 `result:RES-001#mae;table:TAB-001#row-mae`（图件为 `figure:FIG-001#panel-a`），状态先 blocked_result。不得用定性示意图证明定量结果。稿件 ID、研究项目、输入提交与哈希、计算口径、图注、章节、目标文件、证据位置与强度都须明确。原文/代码说明和用户推断不能充当本研究实证。

## 2. 一次确认

- 执行器使用 `manuscript_workspace.py result-preview --project-id example --result RES-001 --json`，多项重复 --result。预览会按需重读已登记的指定输入，验证冻结、可共享且可重算；不探测其他来源。逐项展示原句、统计定义、数值与证据核对结果、版本、用途、限制和未涵盖项。用户确认的是清单；剔除一项后重新生成缩小清单，不复用原预览。
- 接受时同一清单改用 `result-accept` 并附 `--preview-id <预览摘要> --confirm-user`。执行器在精确 decisions.md 写锁内私下传递令牌。预览变动拒绝，追加 R 系列决定，不改全局标志、论断状态或正文。撤销先 result-preview 加 --revoke，再 result-revoke 配相同参数；来源暂停/失效仍可撤销，不要求重开来源。
- 按已确认范围另锁具体 claim_map 和正文执行已批准的写作。若只批准用途未要求写入则停在决定。确认已有手工科学核验、声明与表格数字吻合、未出现硬分歧后才将对应行更新为 ready。一个结果段只放一个精确表述，例如：

```markdown
<!-- claim: CLM-014 -->
<!-- result: RES-001 -->
模拟样例的平均绝对误差为 0.21 m。
```

结果、讨论、结论、摘要、图表说明、汇报与投稿文字分别用明确目标（draft、presentation、submission 下直属 Markdown）。多个不同措辞分项提出，可同批确认。只改样式要重导出和审图，科学内容未变不重复要结果授权。新数据、声明、口径、强度、用途、面板等变化重新预览；不得直接修改既有决定掩盖变化。

## 3. 复查

日常 check 只按本库检查，不声称外部最新；重新使用或投稿前明确授权运行 `submission-check --verify-inputs`。拒绝读取或输入变动即停止，说明受影响的结果、论断、段落和其他载体，恢复占位须先取得修稿授权。系统并不验证每个自然语言数值的科学含义，不能替代独立审读。用户确认不得转移到投稿、外发、付款或更改研究项目。
