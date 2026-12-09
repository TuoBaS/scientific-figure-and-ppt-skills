# 作品提交说明：Scientific Graphical Abstract Skill

- **作品名称**：`scientific-graphical-abstract`（可编辑科研图形摘要生成与源保留手术式编辑 Skill）
- **作者**：`咕咕嘎嘎`
- **公开仓库链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
- **对应赛题**：Graphical Abstract（图形摘要）— 生成图稿，也保留可编辑来源

---

## 一、好任务：直击科研图形摘要的四大真实痛点

Graphical Abstract（图形摘要）是论文投稿、期刊目录（TOC）、基金申请和成果汇报中最容易被快速浏览、也最容易被误读的一页。本作品针对基础 Agent 与传统绘图流程中的四个核心痛点设计工程解法：

1. **“缩微海报”堆砌与视觉主线断裂**：基础 Agent 容易照搬长段正文或把原论文多子图生硬拼贴，导致“问题 → 机制 → 结果 → 结论”阅读秩序不清，缩小到期刊 TOC 目录尺寸（如 ACS `8.25 × 4.45 cm`、Elsevier `1328 × 531 px`）后字迹模糊难辨。
2. **数据编造与实验条件脱节**：随意手绘“示意曲线”或出现与原论文/CSV 表对不上的数值、单位及缺失条件（如 pH、温度、样本量 `n`），评审无法回溯核验。
3. **一次性位图与返工成本高**：输出不可修改的 PNG 或匿名/转曲 SVG，一旦期刊要求改长宽比、修单位或切换色觉安全配色，只能推倒重画。
4. **多学科机制表达乏力与 QA 误杀**：普通流程图盒子无法清晰呈现细胞膜跨膜受体、磷酸化修饰、激活/抑制通路与细胞器分区，而未经校准的规则检查容易因等价单位、CSV 均值或正常术语误触发 `partial`。

---

## 二、好作品：单一黄金路径 + 生物级矢量图元 + 零误杀 QA 架构

本作品采用 **纯 Python 标准库核心 + 五级渐进式渲染 + 零误杀校准 QA** 的轻量化架构（18 个 UTF-8 文本文件，零 NumPy/matplotlib ABI 脆弱依赖），专为 Harbor 与真实科研流程打磨：

1. **三步单一黄金路径（适配 64 请求 / 900 秒预算）**
   - **Step 1（`inspect_case.py --emit-skeleton`）**：直接读取真实输入文件，支持**最高 100 页 PDF 全量分页索引**并落盘 `/app/work/<stem>_indexed_text.txt`（覆盖复杂生物主源论文如 `figure03`），解析 CSV/TSV 原始表、已有 `.svg` 图层/字体与 `/input/case.json` 契约，自动识别新建或编辑模式并生成干净无占位符污染的骨架。
   - **Step 2（`build_ga_svg.py` + `motif_library.py` / `edit_ga_svg.py`）**：
     - **20 类出版级矢量科学图元（含 BioRender 风格 `bio_signaling_cascade`）**：全新生物信号级联图元完整绘制双层磷脂双分子层、跨膜受体二聚体、金色 `(P)` 磷酸化徽章、实心激活箭头（`->`）、绯红抑制 T 形端头（`-|`）、虚线核转位箭头（`-->`）及核膜穹顶/线粒体分区；覆盖生物医学、化学催化、材料晶格、电极电池、微流控传感与神经网络，并支持 3 面板与 4 面板（`four_panel_horizontal` / `2×2 quadrant_square`）清晰编排。
     - **原生 CSV/TSV 重复实验自动聚合迷你图**：`mini_chart` 可直接绑定 `/input/` 下的真实 `.csv`/`.tsv` 文件（`data_file` + `x_col` + `y_col` + 可选 `group_col` + `aggregate: "mean_sd"|"mean_sem"|"none"`），自动计算样本均值、误差棒与重复数 `n`，绘制防遮挡双帽误差棒（数值标签干净浮于误差帽上方 `>= 9 px`），并在 `provenance_map.json` 中记录 1-based CSV 原始行号。
     - **源保留外科手术式编辑（`edit_ga_svg.py`）**：原位解析既有 `.svg`，基于 Canonical XML（`ET.canonicalize`）精准比对未修改图元，避免属性重排拉低保留率；支持文字替换/精简、色盲配色重映射、期刊画幅无损适配与徽章/比例尺注入，完整输出 `change_records.json` 与 `svg_diff.json`。
   - **Step 3（`run_pipeline.py` + `render_and_audit.py`）**：
     - **五级多后端导出**：`rsvg-convert` → `inkscape` → `cairosvg` → Headless Chromium/Chrome/Edge → `pymupdf` → 诚实 `renderer_unavailable` 降级（绝不伪造导出的二进制文件）。
     - **TOC 缩略图 & 灰度打印双仿真**：同步交付 9 层语义可编辑 `.svg`、可检索矢量 `.pdf`、300 DPI `.png`、目标期刊 TOC 缩略图 `*_toc_thumb.png` 与灰度预览 `*_grayscale.png`。
     - **零误杀校准 QA + 自动契约补全**：支持 `<rect>/<circle>/<ellipse>/<polygon>` 形状背景对比度识别、旋转文字豁免、嵌套 `translate/scale/matrix` 与多行 `<tspan>` 几何测量、等价科学单位归一化与自动加载 `/app/work/extra_contract_fields.json`；硬门禁仅拦截真正致命缺陷（SVG 损坏、无活字、未替换占位符 `UNREPLACED_PLACEHOLDER`、物理量纲矛盾 `PHYSICAL_UNIT_MISMATCH`、显式预设超 30% 画幅违约、极端 350+ 词正文墙、<=3.5 px 极小字号、破坏性编辑、渲染缺失），产出独立可复核的 `figure_gold_standard.json/.md` 与零 `null` `result.json`。
2. **可复用生态沉淀（`references/` + `templates/`）**：沉淀 9 套期刊尺寸预设、5 套色觉安全/灰度配色、视觉语法指南、`references/benchmark_and_qa_guide.md`（5 场景可复用合成迷你 Benchmark + 6 项验收检查点 + 能力边界对照表）与 `scripts/self_check.py`。

---

## 三、好效果：本地合成基准消融与多维度验证（不含官方评测分）

> **声明**：平台官方的 3 案例 × 3 重复对比测评分数由 Harbor 评测系统独立产生，本文绝不编造任何官方分数；下表与结果均为独立 `local_test/` 合成测试集上的真实可复跑本地验证记录。

### 本地合成测试集消融对照（Naive 原始手写 SVG 基线 vs 本 Skill）

| 验证维度（本地合成用例 BM-01 ~ BM-05） | Naive 原始手写 SVG 基线（无 Skill 约束） | 加载 `scientific-graphical-abstract` Skill |
|---|---|---|
| **语义分层与活字可编辑性** | 匿名扁平结构为主，局部改字/改画幅需重写代码 | 100% 输出 9 大命名 `<g>` 图层 + 全部活字 `<text>`，同输入确定性复现 |
| **期刊画幅与 TOC 缩略图可读性** | 易溢出或字号偏小，无 TOC 缩略图与灰度打印预览 | 9 套预设 0.0% 比例偏差；自动导出 `*_toc_thumb.png` 与 `*_grayscale.png` 并实图核验 |
| **CSV 重复实验均值/误差棒与溯源** | 依赖人工心算易出错，标签常与误差棒顶帽重叠，无行级溯源 | 自动聚合 `mean_sd`/`mean_sem`（5 重复精确复核），数值距误差帽 `>= 9 px` 零重叠，记录原始 CSV 行号 |
| **生物机制图表达（`bio_signaling_cascade`）** | 常见简单方框+单向箭头，缺少膜区隔与抑制极性 | 完整呈现磷脂双分子层、跨膜受体、`(P)` 磷酸化徽章、`->`/`-|`/`-->` 因果极性与核膜分区 |
| **源保留手术式编辑（16:9 → ACS TOC）** | 往往整张重画，原图核心矢量图层丢失 | 原图核心图元保留率 **`89.5%`**（Canonical XML 核验），同步输出 `change_records.json` + `svg_diff.json` |
| **异常拦截与契约完备性** | 单位错误/占位符易漏网，自定义 `output_contract` 常现 `null` | 精准拦截 `PHYSICAL_UNIT_MISMATCH`（`94.5 mV` vs `94.5%`）与 `UNREPLACED_PLACEHOLDER`；15 页 PDF 全量索引；零 `null` 契约输出 |

### 本地端到端与视觉审阅摘要
- **Test 1（Elsevier 2.5:1 合成催化 PDF+CSV）**：`status="completed"`，`0` 硬阻断；PNG、TOC 缩略图与灰度预览经人工视觉核验无重叠、无截断。
- **Test 2（Cell Press 1:1 中英双语生物通路）**：`status="completed"`，`0` 硬阻断；中文 CJK、跨膜受体、T 形抑制箭头与双系列折线图清晰可读。
- **Test 3（手术式编辑 16:9 → ACS TOC）**：`status="completed"`，`0` 硬阻断，`0` 警告，`preservation_ratio = 0.8947`。
- **Test 4–6（10+ 项负例缺陷注入 + CSV 自动聚合 + 形状对比度 + 190 词生物图 + 15 页 PDF 索引 + 自动 `extra_contract_fields.json`）**：全部按预期精确通过。
- **Test 7（v4 专项：BioRender 风格 `bio_signaling_cascade` + CSV 自动误差棒 + 4 面板 `four_panel_horizontal` 生物图形摘要）**：`status="completed"`，`0` 硬阻断；全尺寸 PNG 与 TOC 缩略图经实图视觉审阅确认细胞膜、磷酸化徽章、抑制 T 形端头、核区与误差棒标签排版清晰无碰撞。
