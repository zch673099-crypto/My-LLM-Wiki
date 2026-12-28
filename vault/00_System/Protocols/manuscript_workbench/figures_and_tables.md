# 图件与表格｜一份声明，多种导出

新图默认使用下述 craft 2；先读 [设计与审图判断](figure_craft.md)。已有无 craft 的配方仍走旧引擎，旧图不自动重画、改名或续权。以下「最小配方」与独立定标说明为 v1 兼容示例。

## Matplotlib 与可复现的 Python 制图

**选择。** 新作实测与模拟过程、多条同单位曲线、降雨柱和残差分面、理论曲线优先评估 Matplotlib。保留图形中必要的变量、单位、样本、图例和基准，把长问题、证据边界与结论放到图注或正文。矩阵、配对、分布、流程等继续用原 SVG 引擎。选图先按[原图与论证](figure_craft.md)判断。两种引擎沿用同一个 manifest、授权、版本和检查命令，旧图无需迁移。

**实际执行。** 由助手检查已有 Python 环境的 matplotlib、numpy、fitz、PIL 及项目依赖。使用本地实际验证过的绘图环境。

```powershell
$env:PYTHONPATH='00_System/Scripts'
$env:MPLBACKEND='Agg'
python -B -c "from wiki_core.figure_matplotlib import example; from wiki_core.figures import render_artifacts; from wiki_core.figure_audit import audit; s,d=example(); out=render_artifacts(s,d); print(sorted(out),audit(s,out['pdf'])['status'])"
```

**配置。** 在原 craft 2 图中增加顶层 `"renderer":"matplotlib"`。保留 question、population、caption、limitations、design、获准 input 或 inputs 和 style。下面是两个面板的局部配置，请用实际获准字段。一个面板内的多条线须同源、同单位、同一时间定义，按原始记录区分实测、模拟和派生量。

```json
{
  "craft": 2, "renderer": "matplotlib", "align_x": true,
  "panels": [
    {"id":"a","title":"日降雨","kind":"series","calendar":true,"bars":true,
     "x":"Date","x_unit":"day","y":"Rain","unit":"mm",
     "mark":"日总量","comparison":"同日观测","resolution":"日"},
    {"id":"b","title":"水位日变化","kind":"series","calendar":true,
     "x":"Date","x_unit":"day","y":"Observed","overlay":["Model"],"ylabel":"变化量","unit":"mm",
     "mark":"同井日差","comparison":"实测与固定解","resolution":"日"}
  ]
}
```

- series 支持主列加至多三条 overlay 线，bars 单列非负柱。calendar 按逐日 YYYY-MM-DD 核查，缺测要有日期行，空值断线，雨量空值标 ×，零值保留。数值横轴严格递增，固定采样可声明 step。不拼接不连续监测段。align_x 只对相同横轴单位及日历类型的过程面板统一范围，不替代按日期配对。纵轴各自定标。
- scatter 用数值 x/y，等单位可用 reference 为 identity。水平参考用数值。曲线关系先根据获准数据计算并核对横纵坐标，按横轴有序作 series。只允许已登记的列。图例数字为该列有效行数 / 输入行数。颜色和线型按列顺序，系列语义在全文保持一致。需要 group、share_y、zoom 或自定义语义色时使用支持它们的 SVG 配方。两种引擎均沿用单源 2 万行上限。超限先按科学问题取得允许的分表，不能静默抽样。
- 原生矢量 PDF 与可编辑 SVG 同次生成，另导出面板 SVG，PNG 与 TIFF 从 PDF 生成。figure-check 复核文件摘要并从 PDF 重建位图，冻结复核从登记输入重绘全部文件。回执记录 Python、包版本和渲染模块摘要。跨环境字体与包版本可影响输出，保留原回执。

**允许自主设计和迭代。** 当通用图型损失关键对照时，按问题自主编写短 Python 实现，先用标明模拟的小例验证缺失、符号、单位和反例。能用现有接口就复用。定制算法先作为独立、可审阅的代码，在现有稿件 reviews 下按图号与版本留存获准的代码、参数和复现说明。代码只接收允许的数据对象，不嵌入原表、绝对路径和敏感信息。受限输入仍须通过原有登记、读取和披露检查。需要新图型进正式流水线时，在受审查的本地模块中实现并补测试，不从清单、PDF、图库或研究包动态执行代码。未接入的试图标为审阅用途，不伪造正式回执。

实际查看获准成图，检查峰值是否被图例遮住、缺口是否连线、图轴与分母、中文字形、灰度和出版尺寸。发现问题就修改、重绘、重看。记录数据版本、处理顺序、图型取舍及脚本入口。无法看到图面时明确未视觉核验。

## 2.2 从设计到终稿

沿用 outputs/manifest.json 的 schema_version 1。下例是 figures 下的一项，文件和字段仅示意；将逻辑来源替换为本次已批准的登记项。单输入仍用 input，面板不写 source。纯概念图不需要 input。多输入使用 inputs 并对每个定量面板写 source，不允许与 input 混用。严禁复制原表入库。

```json
{
  "FIG-004": {
    "craft": 2,
    "question": "校准与独立期的水头残差幅度相近吗？",
    "population": "同一组模型和匹配事件，未通过项另列",
    "caption": "逐事件残差（模拟减观测），统一零点和色标；NA 为缺失。",
    "limitations": "只比较大小和方向，不推断结构缺陷。",
    "design": {
      "position": "主文结果",
      "message": "比较相同模型在两阶段的误差幅度",
      "counterevidence": "两阶段的相对大小也可能因事件组成而逆转"
    },
    "inputs": {
      "fit": {"project":"demo","source":"Study","file":"runs/fit.csv"},
      "eval": {"project":"demo","source":"Study","file":"runs/eval.csv"}
    },
    "style": {"width":"double","layout":[[0,0,1,1],[1,0,1,1]],"font_pt":8,"dpi":300},
    "panels": [
      {"id":"a","title":"Calibration","source":"fit","kind":"heatmap","intent":"comparison",
       "mark":"模型 × 事件","comparison":"校准与独立期","resolution":"事件",
       "x":"event","x_unit":"id","y":"model","value":"error","unit":"m","scale":"shared","group":"head"},
      {"id":"b","title":"Independent","source":"eval","kind":"heatmap","intent":"comparison",
       "mark":"模型 × 事件","comparison":"校准与独立期","resolution":"事件",
       "x":"event","x_unit":"id","y":"model","value":"error","unit":"m","scale":"shared","group":"head"}
    ]
  }
}
```

**运行顺序。** 只有在用户明确点名数据且获准时，给 research_projects.py 的 profile-data 增加 --for-figure。它仅返回字段、计数和批准的统计线索，不是通用探索授权。额外本地规则 figure_stats:true 才开放获准数值列的中位数、不同值数量和有序性；figure_scales:[["error","basin","station"]] 对批准的两级分组分别算组均值极差，不输出组名；组样本不足则抑制。未指定不猜测组别和单位。禁止用探索读取封存目标。

下列命令均接在 python 00_System/Scripts/manuscript_workspace.py 后：

```text
figure-design --project-id example --question "同一对象在两种条件下如何变化" --intent comparison --paired --json
figure-design --project-id example --asset FIG-004 --json
figure-plan --project-id example --asset FIG-004 --json
figure-render --project-id example --asset FIG-004 --json
figure-check --project-id example --asset FIG-004 --json
figure-audit --project-id example --asset FIG-004 --json
figure-set-check --project-id example --json
```

设计草案先在会话完成。design 复核已有配方的意图、尺度、候选和反例，plan 列举写锁目标，均不读外部或证明数据存在。render 仍需授权；保存后 check 验每个文件与重导出，audit 量取实际 PDF；set-check 在库内对照图注顺序、重复问题、语义色和单位。命令无法理解所有自然语言，必须再按设计协议冷读。TECHNICAL_ONLY、UNVERIFIED 或 PASS 均不表示结果获批。

**面板。** 在旧字段外，定量图要求 mark、comparison、resolution；intent 用设计页九类英文键。group 锁定同型、同单位和兼容分箱的坐标、类别顺序及幅度；比较相同物理量须主动同组。share_y 替代 group，仅共享 y 轴，适用于配对+分布、过程+终点。以下字段属于科学定义，修改须重审：

- heatmap 必选 scale:shared 加 group，或仅看形态时 local 并在图注说明。palette:signed 以零为中心；sequential 仅适合非负量。qualification 仍单列六种状态。
- density 需 bins:[12,8] 之类的数据空间格数，末格含右端，圆面积代表频数。同组共享范围与最大频数。box 须线默认 range，可选 whiskers:tukey（1.5 IQR，显示离群点须点级许可）。paired 的两单位相同。
- scatter、series、interval 可给数值 reference；等量纲散点可给 identity。散点放大面板用 overview:"a" 和 zoom:[xmin,xmax,ymin,ymax] 指向同源全图；保留全图窗口和局部计数。schematic 可设 parallel:true，首尾是共同节点，中间是假设分支。

**版式。** style.layout 按面板顺序给 [列,行,跨列,跨行]，零起点、不重叠；默认按 columns 排列。width_mm、height_mm 指实际画布；字号默认 9 pt，标签过长先换版式。style.colours 是本图所用角色到十六进制颜色的映射，与系列、区间、散点或密度的 semantic 对应；同稿保持稳定。图例和各面板自动输出独立 SVG，整图内分 data 和 annotations 组。style.journal 如存在须给 source（公开指南 HTTPS 链接）、checked（核对日期）、width_mm、height_mm（上限）、min_pt、max_pt、min_dpi、max_mb；配置只提供比较目标，不替代人工查刊，也不改变实际画布。超出现有能力就报告。

**无配方先选图。** 上面第一条无需已有图型或数据，只用可公开的问题及意图，可选 --paired 或 --group-n（已核实的每组数量）；不要在命令行放私密内容。样本量仅用于提示遮挡或平滑风险，不剔除任何记录。第二条审查已有配方。候选不一定能直接绘制，看 directly_supported。

**交付。** 采用原有版本化文件名前缀，面板后缀 panel-a.svg，图例 legend.svg。每个输入都必须单独获准、冻结和复算，整图执行最严限制；私有目标目录须各来源一致且仅由用户本机导出。改变数据、统计定义或面板内容必须重新预览；纯版式变更需重导出及视觉审查。synthetic:true 标注演示，不可作结果。外部手工编辑不能继承回执。

## 选择表达

离线范例：下方两种 figure-design 用法均可追加 `--examples`。模板见 `00_System/Scripts/wiki_core/figure_templates.py` 的 example("T01") 至 T06：配对、等值与阈值、共轴分面、共享色标、区间、横向构成。只取构图思路和字段结构；改用获准数据、真实单位与经过确认的判据，重走原配方检查。用户明确要求扩库时，可保存允许下载的原图与源码文本，记录出处、许可及摘要。原图与模拟预览分列；先读匹配图和关键函数，提炼短实现，不自动运行外部代码。明确禁止下载或许可不明只留链接。新增范例维护 catalog.jsonl，按 figure_examples.page() 同步 gallery.md；预览总计 ≤1.5 MiB，整套优先 ≤2 MiB，本批可放宽至 5 MiB。

T06 仅用于已核实互斥且穷尽的计数。craft=2，kind=stacked，x 为唯一组名，y 为逐组分母字段，parts 按图例顺序列 2–6 个非负整数列，exclusive=true，unit 为 count 或 %。保留未知、失败、弃权等实际类别；缺项不得填零，分母不闭合或类别重叠改用表格。小色块未注数时附完整计数表。

先说清一幅图要回答什么，而非先选样式。每个面板只承担一个比较，单位、尺度、误差方向、缺测与分母随图可读。跨面板一致的颜色含义；用线型、符号或文字冗余编码，缩至目标栏宽检查色弱/灰度。静态图独立可读；交互探索不是投稿证据。地图要有坐标基准、比例尺、方向、来源和脱敏许可；未适配地理数据先做概念图，不臆造场地边界、管道或点位。

用图前执行 research_inspection 与 statistics_and_integrity。表格只发聚合结果。按[主图与科学论证](figure_argument.md)组织图件。诊断研究可从问题及对照引出响应的判别力；无论次序如何，都要交代未通过的工况及证据边界。没有真实数据时交付图意、所需字段、设计草图与图注占位，不合成“像真的”研究结果。

## 最小配方

写在稿件的 `outputs/manifest.json`（现有稿件不强制创建）。只允许逻辑来源、获准的字段和文字、项目相对输入名，不填原表行、个人标识、机器路径或凭证。示意配方如下，使用虚构项目；正式用途在 input 增加 `commit`（非 Git 明写 null）和 `sha256`，分别取同次 inspect 的版本和文件摘要。多表 xlsx、npz 用 sheet，优先在本地授权固定成员。

```json
{
  "schema_version":1, "project_id":"example",
  "figures":{
    "FIG-001":{
      "input":{"project":"demo","source":"Study","file":"runs/series.csv"},
      "question":"误差随事件过程如何变化？", "population":"全部计划时点",
      "limitations":"仅描述已记录时点，非归因", "caption":"时序误差，断点表示缺测",
      "style":{"width":"double","columns":1,"font_pt":8,"dpi":300},
      "panels":[{"id":"a","kind":"series","title":"Signed error","x":"day","x_unit":"d","y":"error","unit":"m"}]
    }
  },
  "tables":{
    "TAB-001":{
      "input":{"project":"demo","source":"Study","file":"runs/series.csv"},
      "question":"平均误差幅度多大？","population":"全部计划时点",
      "limitations":"有效子集，未插补","caption":"平均绝对误差及分母",
      "rows":[{"id":"mae","label":"Absolute error","field":"error","stat":"mean_absolute","unit":"m"}]
    }
  },
  "results":{}
}
```

- scatter 散点；density 固定网格、圆面积表示频数；series 递增数值时间，显式缺失断线。未记录的时点不能自动推知，须研究端提供完整时间轴。
- paired：x/y 同单位的两种条件，加唯一 pair；interval：加 lower、upper、interval（range/confidence/prediction/credible）、definition，使用现有上下界，不自动推断区间。
- box/violin：x 分组，y 数值。箱线为上下半样本中位数、总中位数和全距；小提琴为观测范围内的高斯核示意，带宽 0.15×全距，各组独立按峰值缩放。必须在图注注明，不代替统计比较。
- heatmap、qualification 加 value，必须逐格完整、唯一（最多 12 列 × 10 行）。资格状态为 qualified、not_qualified、failed、unknown、not_started、missing，空值按缺失 NA。图脚分别计数，不把记录数当成资格通过数。通过代表资格通过，不等于机制成立。热图颜色以 0 为中心，各图独立对称定标；比较时读格内数值。
- schematic：无数据输入的概念流程用 id/kind/title/steps（2–6 步），不得作结果证据。需要复杂机制图先给可编辑分层布局、事实/假说线型和原理审查；不调用外部生成服务。
- table 的 stat 可为 mean、mean_absolute、median、count、zeros。输入为 CSV/TSV、单工作表无公式 xlsx、平坦记录 JSON 数组/JSONL、数值 NPY/NPZ 一二维矩阵（c0 起）。限制单文件 32 MiB、解包 64 MiB、100 万单元格，制图最多 2 万行，超出由研究项目给出可审查汇总，不私自降采样。

### 资格矩阵面板示例

将上例的 panels 替换如下；对应输入字段改为 case、model、status 并逐一授权。图宽用 double、单面板、短类别名。共享要求同时明确 allow_labels、allow_points；未登记类别标签不得直接放出。内存校验仅返回元数据，不是可视预览。单一面板“资格通过”不支持“模型更正确”。

```json
[{"id":"a","kind":"qualification","title":"Eligibility","x":"case","x_unit":"ID","y":"model","unit":"class","value":"status"}]
```

## 运行与复核

在 `python 00_System/Scripts/manuscript_workspace.py` 后用 `figure-plan / figure-render / figure-check --project-id example --asset FIG-001 --json`，表用 table-* 和 TAB-001。plan 只读规格列出可能的输出路径；render 才读取已授权输入，默认内存。规则需 `plot:true` 和 columns；允许入库另需 `display:"shareable"`，点级图含密度及矩阵须 allow_points，类别图须 allow_labels，表须 summaries。经确认且持有精确路径锁和 WIKI_WRITER_TOKEN 后加 `--save`；不会覆盖已有版本。新规格生成新名称。check 仅核对入库导出与回执，不访问研究目录。

私有导出不是 AI 的库内写权限。仅用户本人在本机独立运行 `--save-private`，在 research 中另登记 `private_export`：approved=true、non_synced=true、manuscript、directory。目的地须已存在、经本人确认不被同步、有本机访问保护，在库与所有研究项目之外；无授权就停在内存。不能由 Git 忽略推断不被同步。禁止在共享 Markdown 或 Obsidian 插入私图、受限数值及路径。

输出为可编辑 SVG、矢量 PDF、PNG、TIFF 或 Markdown 聚合表，以及校验回执。机械校验后在实际出版尺寸打开检查字形、标注重叠、图例、颜色、单位、有效样本、缺失和基线；以目标期刊当期指南为准，89/183 mm、7–11 pt、300/600 dpi 只是本地预设。图件审查给出必须修正、可以保留与证据不足，图件技术通过不能代替结果确认。
