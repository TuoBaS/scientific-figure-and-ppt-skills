# 科研数据图表生成与编辑 Skill（`scientific-figure-studio` v5）

- **挑战赛题**：Bohrium Playground — `challenge-1bd90d8a`（科研数据图表生成与编辑 Skill）
- **作者**：`咕咕嘎嘎`
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart

---

## 一、好任务（Why This Task Matters）

真实科研交付物是一张**数值精准、标注完整、符合目标期刊排版规范、保留可编辑矢量源且可独立复现**的科研图稿。本题覆盖三类高度异构却同样关键的真实科研制图场景：
1. **源数据驱动的发表级数据图表（`source_value_chart`）**：既要精确映射实验表中的每一行数据与误差线，又要保留“从图回溯到源行/列、从源列定位到图元”的双向关联。
2. **既有外源 SVG/脚本的保源局部编辑**：在返修既有 Matplotlib / BioRender / Inkscape 图稿时，必须只改动目标标签、配色或图例，严格保护未修改图层不被破坏或转曲。
3. **基于多页原始生物文献的复杂复合图（`figure03`）**：需要通读多页 PDF 原文与表格，同时整合多面板统计图（显著性括号、重复散点、OLS 置信带、生存/剂量响应曲线）与生物机制示意元素。

---

## 二、好作品（What We Built — Paradigm 2 双引擎三模式架构）

围绕上述三类异构场景，我们构建了 **v5 双引擎发表级科研绘图与保源编辑套件**，全部为 UTF-8 纯文本（Unix LF）与纯标准库回退设计，零私有依赖、零数据捏造：

### 1. Turn-1 全知取证（`scripts/inspect_inputs.py` + `scripts/common_io.py`）
- **表格取证**：提取列类型、单位、缺失数，并自动计算分类变量的**分组统计量（`grouped_stats`：`n`、mean、SD、SEM、median、IQR、min/max）**；无 `openpyxl` 时自动降级纯标准库 `.xlsx` 解析。
- **多页 PDF 索引与抽表**：完整逐页索引（`<=100` 页）输出至 `/app/work/<stem>_indexed_text.txt` 并提取 PDF 表格。
- **外源 SVG 全量 DOM 清单（`svg_inventory`）**：完整枚举任意外部 `.svg` 的 `<g>` 图层 ID、嵌套 `<text>`/`<tspan>` 文本与坐标/样式、CSS `<style>`、颜色与 `viewBox`，输出至 `/app/work/<stem>_svg_inventory.json`。
- **源码脚本取证**：扫描既有 `.py` / `.R` 绘图脚本的输入数据、绘图函数、色标、导出调用与缺陷。

### 2. 清晰三模式路由（Mode A / Mode B / Mode C）
- **Mode A — 声明式发表级引擎（`chart_engine.py` + `diagram_engine.py`）**：覆盖 19 类常用科研图型（含 `volcano`、`roc`、`forest`、`step`、`slope`、`area`、`heatmap`、`scatter`/`parity` 等），新增显式 **`significance_brackets`**、自动 y 轴顶部留白防裁切、混合量纲 **`secondary_y`** 双纵轴、OLS 95% 置信带、长分类标签自动 30° 旋转、磷脂双层膜与短水平边标签自动抬升机制图。
- **Mode B — 可组合发表级辅助库（`sci_style.py` + `--audit-existing`）**：专为复杂多面板生物论文图（`figure03`）与混合机制+数据复合图打造；提供 `apply_journal_style`（含 `nature`/`science`/`cell`/`lancet`/`acs`/`ieee`/`chinese_journal` 与自动 `fc-list` CJK 字体、Okabe-Ito 配色及灰度/纹样循环）、`add_panel_labels`、`add_sig_bracket`（自动扩充顶部留白）、`add_sample_size_labels`、`add_ols_callout`（回归线 + 95% CI 带 + `r`/`R²`/`p`/`n` 框）、双向 `ProvenanceRecorder` 与一键 `save_editable_bundle`（`.svg` + `.pdf` + 300 DPI `.png` + 灰度打印核验图 `_grayscale.png`）。
- **Mode C — C14N 校验保源局部编辑（`edit_engine.py` + `--starting-svg`）**：支持对任意外源 Matplotlib / BioRender / Inkscape `.svg` 按 `id`/`parent_g_id`/文本/正则/CSS 样式精确局部修改，并基于规范化 XML（C14N）逐层比对 SHA-256，输出 **`svg_diff.json`**（精确给出 `untouched_xml_preservation_pct` 与 `collateral_damage` 布尔判定）与 **`change_records.json`**。

### 3. 双向溯源、工艺指标与强制可复现封装（`audit_and_package.py` + `run_pipeline.py`）
- **双向 `data_provenance.json`**：同时提供 `by_element`、`by_source_column` 与 `by_source_row` 双向索引，并由质检模块独立重读磁盘源数据核验数值（支持 mean/median/sum/count/min/max/pct/log2/log10/-log10 变换与合理舍入容差）。
- **零误伤六类质检 + `visual_craft_metrics`**：严格区分硬阻断项（含 `COLLATERAL_EDIT_DAMAGE` 防止无意破坏未改 SVG 图层）与非阻断视觉工艺指标（灰度亮度分层数、文本重叠对、边缘留白、双索引计数与 C14N 保留率）；所有模式统一保证产出独立可重跑的 **`/app/output/reproduce_figure.py`** 与零 `null` 的 **`/app/output/result.json`**。

---

## 三、好效果（Local End-to-End Verification & Visual Audit）

> **诚信说明**：以下结果全部来自本地隔离测试目录（`local_test/`）构造的合成测试套件、视觉 PNG 逐张核验与静态合规自检，**不包含且不冒充任何平台官方评测分数或隐藏测试案例结果**。

| 本地验证套件 | 测试目标与模式 | 关键验证结果（本地合成） | 状态 |
|---|---|---|---|
| **T1–T6 基础与负向套件** | 多面板期刊图、热图+一致性+对数轴、生物机制图、SVG/脚本编辑、全中文图、负向缺陷注入与纯 stdlib `.xlsx` | 全部通过；硬阻断器准确拦截篡改数值、截断基线、丢单位与实体拼写错误 | PASS |
| **T7–T10 高频图型与工艺回归** | `volcano`/`roc`/`forest`/`step`/`slope`/`area`、单位与希腊字母归一、10 页 PDF 索引、OLS+长标签 30° 旋转 | 火山图顶部三列图例零遮挡；机制图磷脂双层膜与短边标签清晰无碰框 | PASS |
| **T11 v5 Mode A 声明式升级** | `significance_brackets` + `secondary_y` 双纵轴 + OLS 95% CI + 双向 `data_provenance.json` + 独立重跑 `reproduce_figure.py` | `status="completed"`、`hard_blocker_count=0`，双向 `by_element`/`by_source_column`/`by_source_row` 完备，PNG 目视发表级 | PASS |
| **T12 v5 Mode B 复杂生物复合图** | `sci_style.py` 构建三面板生物论文图（剂量响应 CI + 重复点柱图与显著性括号 + 紧凑机制示意框）+ `ProvenanceRecorder` + `--audit-existing` | `status="completed"`，自动输出灰度打印核验图与 `reproduce_figure.py`，PNG 目视 *Nature* 级 | PASS |
| **T13 v5 Mode C 外源 Matplotlib SVG 手术编辑** | 对真实 Matplotlib 导出 `.svg` 定向修改标题/标签/颜色并运行 C14N 逐层 SHA-256 校验 | `untouched_xml_preservation_pct = 100.0%`，`collateral_damage = False`，`svg_diff.json` 与 `change_records.json` 完整，PNG 目视清晰 | PASS |
| **双环境零副作用自检（`self_check.py`）** | `matplotlib` 环境 + 纯 stdlib SVG 回退环境 | 均输出 `[PACKAGING] PASS` 与 `[SMOKE_E2E] PASS`，零 `__pycache__`、零隐私泄漏 | PASS |
