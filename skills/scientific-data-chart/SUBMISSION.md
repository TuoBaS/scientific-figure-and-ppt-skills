# 科研数据图表生成与编辑 Skill（`scientific-figure-studio`）

- **挑战赛题**：Bohrium Playground Bohrium AI Product Challenge — `challenge-1bd90d8a`（科研数据图表生成与编辑 Skill）
- **作者**：`咕咕嘎嘎`

---

## 一、好任务（Why This Task Matters）

科研人员最终需要交付的不是一段孤立的统计描述，而是一张能直接进入论文、基金申报或学术汇报的**可核验、可编辑、符合期刊规范的科研图稿**。然而，现有通用绘图工具与基础 Agent 在真实科研制图场景中面临四类高度隐蔽且致命的痛点：

1. **“画得像但不准”**：柱高、点位、误差线或色阶与源数据表对不上，甚至图例与系列错配、截断柱状图零基线而不披露，表面美观却埋下学术不端隐患。
2. **“画得出但改不动”**：仅导出低分辨率位图或文字被转曲为 `<path>` 的“假矢量”，导致返修时无法在 Illustrator / Inkscape / PPT 中编辑标签或复现。
3. **“跨场景与字体脆弱”**：科研案例既涵盖多面板实验数据图（`source_value_chart`），也涵盖基于原始文献的生物机制/通路示意图（`figure03`），还常要求在保留原有图层与数据关系前提下对既有 `.svg` 或脚本做局部返修；中文标注则极易在无头 Linux 环境下出现乱码或豆腐块（`□□□`）。
4. **“源数据与图元断链”**：缺乏图元到源数据文件、字段名、行号或文献页码的双向映射，审稿人或合作者无法快速复核“每根柱子/每个节点究竟来自哪里”。

本任务直击科研绘图“**数据保真—样式规范—标注核验—源数据双向关联—可编辑矢量交付**”全链路，具有极高的真实科研复用价值。

---

## 二、好作品（What We Built）

我们设计并实现了面向 Harbor 评测与真实科研工作流的统一可编辑科研制图 Skill——`scientific-figure-studio`，核心由 **3 个可复用资产 + 8 个模块化 Python 脚本 + 2 份方法与示例参考文档**组成，严格遵循零外部私有依赖、纯标准库回退与零数据捏造原则：

### 1. 统一三模科研绘图引擎（`chart` + `diagram` + `edit`）
- **数据图表引擎（`scripts/chart_engine.py`）**：支持 `line`、`bar`、`grouped_bar`、`stacked_bar`、`scatter`、`parity`、`box`、`violin`、`heatmap`、`pie`/`donut`、`dual_axis`、`dot_error` 及任意网格多面板 `(a), (b), (c)` 组合；内置精确纯 Python 统计量（`mean/SD/SEM/95% CI` 含精确 Student-t 临界值、`median/IQR`、OLS 回归 $R^2$/RMSE/MAE）、叠加原始重复散点（确定性抖动防遮挡）、显著性括号与样本量 `n` 标注；内置 7 套可复用期刊样式预设（`nature`、`science`、`cell`、`ieee`、`lancet`、`chinese_journal`、`presentation`）与 Okabe-Ito / NPG / AAAS / Tol 色盲友好配色方案。
- **生物机制与流程示意图引擎（`scripts/diagram_engine.py`）**：面向原始生物学文献材料，自动分层渲染细胞区室/流程阶段（`layer-compartments`）、生物实体节点（蛋白/激酶/基因/受体/复合物/化合物/物种/过程/决策，自动处理基因与物种斜体及中英文防溢出换行）、以及严格裁剪至边界的因果关系边（激活箭头 `->`、抑制平头 T-bar `⊣`、磷酸化 `(P)` 徽章、转运/间接虚线箭头），支持拓扑自动布局与去重叠排斥，并为每个节点和边绑定 `source_anchor` 文献溯源。
- **保源局部编辑引擎（`scripts/edit_engine.py`）**：支持三种真实返修模式——① 直接操作既有 `.svg` XML DOM（文本替换、实体拼写修正、彩虹色转色盲友好配色、字体栈修复、图例/标签平移、新增标注）并精确统计保留未改图元数量；② 对既有 Matplotlib `.py` 脚本做可审计补丁并无头重跑输出 unified diff；③ 基于既有 `figure_spec.json` 做字段级 diff 重绘；所有编辑均输出 `change_records.json` 与可重放的 `plot_reproduce.py`。

### 2. 双向源数据—图元映射与原生可编辑交付
- 强制开启 `svg.fonttype='none'` 与 `pdf.fonttype=42`，确保 `.svg` 中所有文字保留为原生 `<text>`、`.pdf` 嵌入 TrueType 字体而非转曲，同时导出 `>= 300 DPI` `.png` 与独立可重跑的 `plot_reproduce.py`。
- 为每个数据图元与机制节点/边赋予确定性 SVG `id`（`el_p0_s0_i0`、`node_TP53`、`edge_1`），写入 `source_data_mapping.json`（含源文件 SHA-256、列名、1-based 行号、原始值、统计量及 `by_source_row` 反向索引），实现“从图元查源行”和“从源行定位图元”的双向可追溯。

### 3. 六类检查点自动质检 + 跨平台无乱码字体回退 + 零 `null` 契约封装
- **跨平台 CJK+Latin 字体探测（`scripts/common_io.py`）**：联合探测 `fc-list` 与 `matplotlib.font_manager`，自动识别中文内容并优先配置真实已安装的 CJK 无衬线字体与 `axes.unicode_minus=False`，杜绝中文豆腐块与负号缺失。
- **六类检查点自动质检（`scripts/audit_and_package.py`）**：独立重读源数据文件校验每个图元数值误差（容差 `<= 1e-6`），并联合检查科学实体拼写、空间关系与纯 Pillow 图像留白/裁切/空白检测、数据编码与零基线合规、图例与误差线定义、SVG `<text>` 可编辑性以及 DPI/字体导出规范；严格区分 **11 项硬阻断项（`HARD_BLOCKER_CODES`）** 与 **7 项建议级告警（`warnings`）**，避免轻微排版提示误将有效交付降级为 `partial`。
- **低摩擦两步 Harbor 工作流**：`inspect_inputs.py --emit-skeleton` 一次输出字段/单位/缺失值/PDF 文本/SVG 缺陷和预填草案 `draft_figure_spec.json`；`run_pipeline.py` 一键完成渲染/编辑、六类质检、`figure_gold_standard.json/.md` 以及零 `null` 的 `/app/output/result.json`（内置中英文语义别名表、`--extra-result-fields` 与 `[CONTRACT_GAP]` 告警）。

---

## 三、好效果（Local Verification & Engineering Evidence）

> **诚信说明**：以下结果均来自作者在本地隔离测试环境（`local_test/`）构造的合成测试套件与静态合规检查，用于验证 Skill 自身逻辑正确性、可编辑性与鲁棒性；**不包含且不冒充任何平台官方评测分数或隐藏案例结果**。

1. **多场景端到端合成测试全部通过**：
   - **测试 1（多面板实验数据图）**：基于真实结构的实验重复 CSV，一键生成 `(a)` 动力学折线误差带图 + `(b)` 分组柱状图叠加原始重复散点、显著性括号与 `n` 标注，输出 `.svg` / `.pdf` / 300 DPI `.png` / `plot_reproduce.py`，经人工目视检查渲染 PNG 与独立重读数据源校验，全部映射图元 100% 数值一致、`hard_blocker_count=0`。
   - **测试 2（热图 + 回归一致性图 + 对数坐标）**：验证 `viridis` 色标、对比度自适应单元格标注、$R^2$/RMSE/MAE 统计框、对数轴渲染与零重叠布局。
   - **测试 3（生物机制通路示意图）**：从合成文献摘录构建含细胞外/胞质/细胞核三区室、激活箭头、`⊣` 抑制平头、`P` 磷酸化徽章、斜体基因名与文献 `source_anchor` 的可编辑 SVG/PDF/PNG 机制图，目视确认无文字溢出与重叠。
   - **测试 4（保源局部编辑）**：对含彩虹色、缺失轴单位、实体拼写错误与图例错位的既有 `.svg` 执行无损 DOM 局部编辑，验证 `change_records.json` 精准记录前后变更、未改图元完整保留，并成功导出 300 DPI PNG 与矢量 PDF 预览。
   - **测试 5（中文科研图表）**：生成全中文标题/轴标签/图例/图注科研图，自动解析本地中文字体并目视确认零豆腐块（`□□□`）。
   - **测试 6（负向缺陷注入与边界测试）**：对篡改数据值、缺失轴单位、截断柱基线未说明、缺少误差线定义、实体拼写错误、缺失值/NaN、自定义 `output_contract` 缺口与简化 JSON 别名逐一注入验证，确认全部硬阻断器准确命中并输出清晰诊断，且独立运行 `scripts/self_check.py` 通过全部打包合规与临时目录冒烟测试。
2. **交付包合规与可复用性**：提交目录全部为 UTF-8 文本文件（Unix LF），零 `__pycache__`、零二进制输出文件、零符号链接、零预制答案，所有样式预设、QA 规则、调用示例和独立复现脚本均可被其他研究者与 Agent 直接复用。
