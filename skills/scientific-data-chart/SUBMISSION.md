# 科研数据图表生成与编辑 Skill（`scientific-figure-studio`）

- **挑战赛题**：Bohrium Playground — `challenge-1bd90d8a`（科研数据图表生成与编辑 Skill）
- **作者**：`咕咕嘎嘎`
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart

---

## 一、好任务（Why This Task Matters）

科研人员最终要交付给论文、项目报告或学术汇报的，不是一段孤立的文字结论，而是一张**数值精准、标注规范、可继续编辑且能独立复现的科研图稿**。然而，通用绘图工具与基础 Agent 在真实科研制图场景中频繁出现四类高隐蔽性失败：

1. **“画得像但不准”**：柱高、点位、误差线或色阶与源数据表脱节，图例与系列错配，或柱状图截断零基线而未披露。
2. **“画得出但改不动”**：仅输出低分辨率位图或文字被转曲为 `<path>` 的假矢量，返修时无法在 Illustrator / Inkscape / PPT 中编辑，也缺少可重跑复现脚本。
3. **“多模态与字体脆弱”**：真实任务同时覆盖多面板定量数据图（`source_value_chart`）、基于多页原始生物文献的机制通路示意图（`figure03`）以及既有 `.svg`/脚本的保源局部返修；中文标注在无头 Linux 环境下极易退化为豆腐块（`□□□`）。
4. **“源数据与图元断链”**：缺少图元到源文件、字段名、行号或文献页码的双向映射，审稿人与合作者无法核验每个数据点或通路节点的真实来源。

本任务直击“**读源数据/多页文献—规范成图/保源编图—六类标注质检—原生可编辑矢量与双向溯源交付**”全链路，具有极强的真实科研复用价值。

---

## 二、好作品（What We Built）

我们设计并交付了面向单一黄金路径（Single Golden Path）的模块化科研绘图 Skill —— `scientific-figure-studio`，全部采用 UTF-8 纯文本（Unix LF）与纯标准库回退架构，零私有依赖、零数据捏造：

### 1. 统一三引擎 + Turn-1 内联声明式工作流
- **输入取证与全文 PDF 索引（`scripts/inspect_inputs.py`）**：一键提取数据表 SHA-256、列名、单位、缺失统计、既有 SVG/脚本缺陷，并将多页生物文献 PDF 完整逐页索引写入 `/app/work/<stem>_indexed_text.txt`（避免漏读第 7 页之后的机制信息）；输出干净的 `draft_figure_spec.json`（`required_entities` 默认为空 `[]`，实体建议放入 `_candidate_entities_hint`，彻底消除非实体短语误阻断）。
- **19 类发表级数据图表引擎（`scripts/chart_engine.py`）**：覆盖 `line`（支持 `direct_labels` 直接标注与误差带）、`bar`、`grouped_bar`、`stacked_bar`、`scatter`（内置纯 Python OLS `regression_line` 与 `r`/`R²` 统计框）、`parity`、`box`、`violin`、`heatmap`（发散色标自动 0 值居中 + 亮度自适应标注）、`pie`/`donut`、`dual_axis`、`dot_error`、`volcano`（顶部三列无遮挡图例 + 2D 标签排斥 + 自动 `-log10(p)` 验算）、`roc`（精确梯形 AUC）、`forest`（非对称 95% CI + 零效应线）、`slope`、`step`（Kaplan-Meier 删失曲线）与 `area`；长分类标签自动 30° 右对齐旋转防重叠，并支持 `reference_lines`、多面板 `(a),(b),(c)` 与可移植 `plot_reproduce.py`（支持 `--input-dir`/`--output-dir` 与源 SHA-256 校验）。
- **多区室生物机制与流程示意图引擎（`scripts/diagram_engine.py`）**：支持胞外/磷脂双层膜（`membrane`）/胞质/虚线核膜（`dashed`）多区室分层、斜体基因/物种自动排版、区室内去重叠排斥、短水平边标签自动抬升避让（杜绝标签触碰节点边框）、激活/平头 `⊣` 抑制/磷酸化 `(P)`/虚线转运边，以及逐图元 `source_anchor` 文献定位。
- **保源局部编辑与可选 PPTX 交付（`scripts/edit_engine.py` + `scripts/common_io.py`）**：支持直接操作既有 `.svg` XML DOM（文本纠错、补单位、彩虹色转 Okabe-Ito、字体栈修复、图例平移、新增标注并统计保留图元数）、补丁化重跑既有 `.py` 脚本并输出 unified diff；支持 `--export-pptx` 输出 16:9 原生可编辑 PowerPoint 演示页（含独立标题/图注文本框与 SHA-256 溯源演讲者备注）。

### 2. 基础 Agent vs 加载本 Skill 的核心增益对比

| 评分维度 | 基础 Agent（无 Skill） | 加载 `scientific-figure-studio` |
|---|---|---|
| **实际效果（40）** | 易出现数值漂移、文字转曲、低 DPI 位图、缺少复现脚本 | 强制 `svg.fonttype='none'` + `pdf.fonttype=42` + 300 DPI PNG + 可移植 `plot_reproduce.py` + 独立重读数据源校验 |
| **使用增益（25）** | 每轮手写 150+ 行绘图样板并反复排错 | `inspect_inputs.py --emit-skeleton` + `SKILL.md` Turn-1 内联 JSON 配方 + `run_pipeline.py` 一键出图、质检与零 `null` 封装 |
| **创新增益（15）** | 无法从图元回溯源行，机制图易缺文献锚点或标签碰框 | 确定性 SVG `id` + `source_data_mapping.json` 双向索引、磷脂双层膜与短边标签自动避让、无损 SVG DOM 局部返修 |
| **可靠体验（10）** | 无 `openpyxl`/ABI 异常/缺中文字体/空值易崩或误报 `partial` | 纯标准库 `.xlsx` 与 SVG 双兜底、科学单位等价归一、无量纲豁免、宽图无 `pHYs` 头不误阻断、`fc-list` CJK 字体探测 |
| **生态贡献（10）** | 一次性脚本难以复用 | 7 套期刊预设、6 套色盲友好配色、6 类基准评测指南（`references/benchmark_and_eval_guide.md`）、零副作用 `self_check.py` |

---

## 三、好效果（Local 10-Suite Verification & Ablation Evidence）

> **诚信说明**：下表全部数据来自作者在本地隔离环境（`local_test/`）构造的 10 组端到端合成测试、视觉 PNG 核验与静态合规审计，用于验证本 Skill 的正确性、鲁棒性与边界处理；**不包含且不冒充任何平台官方评测分数或隐藏测试案例结果**。

| 本地测试套件 | 覆盖场景与能力边界 | 关键验证指标（本地合成） | 状态 |
|---|---|---|---|
| **T1 多面板期刊数据图** | 动力学 95% CI 误差带 + 分组柱图叠加原始重复点与显著性括号 | `hard_blocker_count=0`，独立重跑 `plot_reproduce.py` 成功，PNG 目视无重叠 | PASS |
| **T2 热图 + 一致性 + 对数轴** | 0 值居中 `RdBu_r` 热图 + 自由能 Parity（$R^2$/RMSE/MAE）+ 对数 IC50 | `46/46` 图元数值独立回溯通过，PNG 目视发表级 | PASS |
| **T3 生物机制通路图** | 胞外/磷脂双层膜/胞质/虚线核膜、斜体 `CDKN1A`、`⊣` 抑制、`(P)` 磷酸化 | `hard_blocker_count=0`，短水平边 `Transcription` 自动抬升离框清晰 | PASS |
| **T4 保源局部编辑（SVG+脚本）** | 修复彩虹色、`TP52->TP53`、缺失单位、图例遮挡；`jet->viridis` 脚本补丁 | 完整保留 7 个未改 SVG 元素，输出 `change_records.json` 与 unified diff | PASS |
| **T5 全中文科研图** | 中文标题/轴单位/图例/图注 + 中文 `output_contract` 字段 | 自动解析无衬线中文字体，PNG 目视零豆腐块（`□□□`） | PASS |
| **T6 负向缺陷注入与边界容错** | 篡改数值、截断柱基线、丢单位、实体拼错、`NA` 剔除、纯 stdlib `.xlsx` | 准确命中全部目标硬阻断器，`[CONTRACT_GAP]` 与 `--extra-result-fields` 正常 | PASS |
| **T7 高频科研图型画廊** | `volcano`（顶部三列图例）+ `roc`（梯形 AUC）+ `forest` + `step` + `slope` + `area` | `45/45` 含 `-log10(p)` 变换独立验算通过，PNG 目视火山图零重叠 | PASS |
| **T8 误伤修复与自定义审计** | `ug/mL`==`μg/mL`、`TNF-alpha`==`TNF-α`、剥离 `pHYs` DPI 头的宽 PNG | `status="completed"`，仅记 `DPI_METADATA_ADVISORY`，零 `null` 字段 | PASS |
| **T9 全文 PDF 与派生统计回归** | 10 页 PDF 全文索引、空 `required_entities`、`pie`+`stacked_bar`+`direct_labels` | 10 页全部索引，`auto_extra_contract` 自动闭合，`4/4` 派生变换验算通过 | PASS |
| **T10 v4 工艺与可移植复现** | `scatter` + `regression_line`（`r`/`R²`）+ `reference_lines` + 6 个长标签自动 30° 旋转 | 便携 `plot_reproduce.py --input-dir ... --output-dir ...` 独立重跑通过，PNG 目视清晰 | PASS |

- **双环境自检（`scripts/self_check.py`）**：在完整 `matplotlib` 环境与纯标准库 SVG 回退环境下均输出 `[PACKAGING] PASS` 与 `[SMOKE_E2E] PASS`。
