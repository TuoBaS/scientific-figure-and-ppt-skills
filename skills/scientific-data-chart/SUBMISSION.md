# 科研数据图表生成与编辑 Skill（`scientific-figure-studio`）

- **挑战赛题**：Bohrium Playground — `challenge-1bd90d8a`（科研数据图表生成与编辑 Skill）
- **作者**：`咕咕嘎嘎`
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart

---

## 一、好任务（Why This Task Matters）

科研人员最终要交付给论文、项目报告或学术汇报的，不是一段分析摘要，而是一张**数值精准、标注完整、符合目标期刊规范且可继续编辑的科研图稿**。然而，现有通用绘图工具和基础 Agent 在真实科研制图链路中普遍面临四类高隐蔽性失败：

1. **“画得像但不准”**：柱高、点位、误差线或色阶与源数据表脱节，图例与系列错配，或柱状图截断零基线却未披露，表面美观却无法通过同行评议复核。
2. **“画得出但改不动”**：仅输出低分辨率位图或文字被转曲为 `<path>` 的不可编辑矢量，导致返修时无法在 Illustrator / Inkscape / PPT 中修改标签，也无法重跑复现。
3. **“多模态与字体脆弱”**：科研案例横跨多面板数据图表（`source_value_chart`）、基于原始生物文献的机制通路示意图（`figure03`）以及既有 `.svg`/脚本的保源局部返修；中文标注在无头 Linux 容器下更易退化为乱码或豆腐块（`□□□`）。
4. **“源数据与图元断链”**：缺少图元到源文件、字段名、行号或文献页码的双向索引，合作者与审稿人无法核验每根柱子或每个通路节点的确切出处。

本任务直击“**读源数据/文献—出图/编图—期刊样式规则化—六类标注质检—原生可编辑矢量与双向溯源交付**”闭环，具有明确且高复用的科研工程价值。

---

## 二、好作品（What We Built）

我们设计并交付了双路径、三引擎、六维质检的科研绘图 Skill —— `scientific-figure-studio`，全部采用 UTF-8 纯文本与模块化 Python 实现，零私有依赖、纯标准库回退、零数据捏造：

### 1. Path A 声明式三引擎 + Path B 自由定制逃生通道
- **数据图表引擎（`scripts/chart_engine.py`，19 种常用科研图型）**：支持 `line`、`bar`、`grouped_bar`、`stacked_bar`、`scatter`、`parity`、`box`、`violin`、`heatmap`（发散色标自动 0 值居中 + 对比度自适应单元格标注）、`pie`/`donut`、`dual_axis`、`dot_error`，并扩展支持高频科研专用图 **`volcano`（火山图）**、**`roc`（多模型 ROC 与精确梯形 AUC）**、**`forest`（森林图与非对称 CI + 零效应线）**、**`slope`（配对前后坡度图）**、**`step`（Kaplan-Meier/阶梯生存曲线与删失标记）** 和 **`area`（堆叠/半透明面积图）**；支持任意多面板 `(a),(b),(c)` 组合、精确纯 Python 统计量（含 Student-t 95% CI）、原始重复点叠加与显著性括号。
- **生物机制与流程示意图引擎（`scripts/diagram_engine.py`）**：面向原始生物学文献，分层输出细胞区室（含双层膜、虚线核膜、自动避让标题徽章）、生物实体节点（自动区分基因/物种斜体与中英文宽度换行、区室内去重叠排斥）及边界精确裁剪的因果边（激活 `->`、抑制平头 `⊣`、磷酸化 `(P)` 徽章、转运虚线），逐一绑定 `source_anchor` 文献摘录。
- **保源局部编辑引擎（`scripts/edit_engine.py`）**：支持直接修改既有 `.svg` XML DOM（文本替换、实体纠错、彩虹色转 Okabe-Ito、字体栈修复、图例平移、新增标注，并精确统计保留未改图元数）、补丁化重跑既有 Matplotlib `.py` 脚本（记录 unified diff）以及基于 `figure_spec.json` 的字段 diff 重绘。
- **Path B 自由定制逃生通道（`scripts/sci_style.py` + `run_pipeline.py --audit-existing`）**：当复杂案例需要高度定制化布局（如等高线场、雷达图、局部放大插图或数据+机制复合图）时，Agent 可直接编写定制 Matplotlib 脚本并调用 `sci_style.apply_journal_style()` / `save_publication_figure()` / `write_source_mapping()`，再通过 `--audit-existing` 一键接入完整六类检查点质检、金标准报告与零 `null` `result.json` 封装，彻底避免被刚性 JSON 模板卡死。

### 2. 基础 Agent vs 加载本 Skill 的核心能力对比

| 能力维度 | 基础 Agent（无 Skill） | 加载 `scientific-figure-studio` |
|---|---|---|
| 源数据与文献输入解析 | 手工拼读，易漏单位、缺失值或 `.xlsx` 依赖缺失 | `inspect_inputs.py` 一键提取 SHA-256、列单位、缺失统计、PDF 文本、SVG 缺陷并生成预填草案 |
| 图元—源数据双向溯源 | 仅图片输出，难以核对柱高/点位来自哪一行 | 确定性 SVG `id` + `source_data_mapping.json`（含 `by_source_row` 反向索引），独立重读校验误差 `<= 1e-6` |
| 可编辑矢量与导出规范 | 常输出位图、文字转曲或低 DPI 预览 | 强制 `svg.fonttype='none'`、`pdf.fonttype=42`、`>=300 DPI` PNG + 独立 `plot_reproduce.py` |
| 中文与跨平台字体兼容 | Linux 无头环境频繁出现中文豆腐块（`□□□`）与负号异常 | `fc-list` + `font_manager` 自动匹配 CJK+Latin 字体栈并关闭 `unicode_minus`，纯标准库 SVG 兜底 |
| 六类检查点自动化质检 | 依赖肉眼猜测，漏检截断基线、单位丢失或拼写错 | 精确区分 10 项硬阻断项与 8 项建议级告警，内置科学单位等价归一与无量纲豁免，消除误伤 |
| 复杂特异图型与保源编辑 | 易重画破坏原图层，或受限模板无法完成复杂图 | 支持 SVG DOM/脚本保源局部编辑 + 19 种声明式图型 + Path B `sci_style` 与 `--audit-existing` |

### 3. 可复用资源清单
- **样式与规则资产**：`assets/journal_presets.json`（7 套期刊预设 + 6 套色盲友好配色 + 生物节点样式）、`assets/figure_spec_schema.json`、`assets/qa_checklist.json`。
- **可复用脚本**：`scripts/common_io.py`、`scripts/inspect_inputs.py`、`scripts/chart_engine.py`、`scripts/diagram_engine.py`、`scripts/edit_engine.py`、`scripts/sci_style.py`、`scripts/audit_and_package.py`、`scripts/run_pipeline.py`、`scripts/self_check.py`。
- **方法与示例文档**：`references/method_and_qa_guide.md`、`references/examples_cookbook.md`（明确标注为合成示例）。

---

## 三、好效果（Local Verification & Engineering Evidence）

> **诚信说明**：以下测试结果均来自作者在本地隔离目录（`local_test/`）构造的合成实验数据与静态合规检查，用于验证本 Skill 的正确性、鲁棒性与可编辑性；**不含任何伪造的平台官方测评分数或隐藏案例答案**。

1. **8 组本地端到端与边界测试全部通过**：
   - **T1–T3（多面板期刊数据图 / 热图+回归一致性+对数轴 / 三区室生物机制通路图）**：全部 `status="completed"`、`hard_blocker_count=0`，独立重跑 `plot_reproduce.py` 复现成功，经 PNG 视觉逐张核验确认标题、面板标签、误差带/显著性括号、零中心发散色标、抑制平头 `⊣` 与 `(P)` 磷酸化徽章均无重叠、无裁切。
   - **T4–T5（保源 SVG DOM 编辑 + 旧脚本补丁 + 全中文科研图）**：准确修复彩虹色、实体拼写错与缺失轴单位，保留未改图元并生成 `change_records.json`；全中文科研图自动解析本地无衬线中文字体，视觉核验零豆腐块。
   - **T6（负向缺陷注入与边界容错）**：精准拦截篡改数据值（`DATA_VALUE_MISMATCH`）、截断柱基线（`TRUNCATED_BAR_BASELINE`）、丢失物理单位（`MISSING_AXIS_LABEL_OR_UNIT`）、实体拼写错误（`ENTITY_SPELLING_MISMATCH`）；验证无 `openpyxl` 下的纯标准库 `.xlsx` 读取、`NA` 缺失值剔除、简化 JSON 归一化、`[CONTRACT_GAP]` 告警与 `--extra-result-fields` 零 `null` 补齐。
   - **T7（v2 新增高频科研图型多面板测试）**：实测 `volcano`（自动 `-log10(p)` 转换与独立回溯验算）、`roc`（多模型精确梯形 AUC）、`forest`（非对称 95% CI + 零效应线）与 `step`（生存曲线 + 删失标记），经 PNG 视觉核验达到发表级清晰度。
   - **T8（v2 误伤修复与 Path B `--audit-existing` 测试）**：验证等价科学单位（`ug/mL` vs `μg/mL`、`degC` vs `°C`）与无量纲坐标轴（`Fold Change`、`AUROC`）不再误阻断，高像素宽度但缺少 `pHYs` DPI 头的 PNG 不再误降级为 `partial`，定制 Matplotlib 脚本经 `sci_style.py` + `--audit-existing` 顺利通过全部六类检查点并输出零 `null` `result.json`。
2. **双环境零副作用自检通过**：在完整 `matplotlib` 环境与 `matplotlib` 不可用的纯标准库回退环境下分别运行 `python -B scripts/self_check.py`，均输出 `[PACKAGING] PASS` 与 `[SMOKE_E2E] PASS`。
