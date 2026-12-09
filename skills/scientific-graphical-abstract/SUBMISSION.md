# 作品提交说明：Scientific Graphical Abstract Skill

- **作品名称**：`scientific-graphical-abstract`（可编辑科研图形摘要生成、手术式编辑与审校导出 Skill）
- **作者**：`咕咕嘎嘎`
- **公开仓库链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
- **对应赛题**：Graphical Abstract（图形摘要）— 生成图稿，也保留可编辑来源

---

## 一、好任务：直击科研图形摘要的四大真实痛点

Graphical Abstract（图形摘要）是论文投稿、期刊目录（TOC）、基金申请和成果汇报中最容易被快速浏览、也最容易被误读的一页。本作品瞄准基础 Agent 与常规绘图工具在真实科研流程中的四个高频断点：

1. **“缩微海报”堆砌（Mini-Poster Bloat）**：直接照搬正文长段落或强行拼贴正文多子图，导致因果/先后层级不清，缩小到期刊 TOC 尺寸（如 ACS `8.25 × 4.45 cm`、Elsevier `1328 × 531 px`）后字迹模糊不可读。
2. **数据与来源脱节（Unverifiable Claims）**：图中出现随意勾画的“示意曲线”或来历不明的数值/单位，无法回溯至原论文 PDF 或原始 CSV 数据表，且容易遗漏实验成立条件（如温度、pH、样本量 `n`）。
3. **一次性位图死胡同（Non-Editable Dead End）**：仅产出不可修改的 PNG 或把文字转曲为路径；一旦需要适配不同期刊长宽比、修正单位或更换色盲友好配色，只能推倒重画。
4. **复杂场景僵化与审校失准**：纯模板绘图难以应对复杂生物/材料定制机制图，而过于死板的静态规则又容易因等价单位（如 `ug/mL` 与 `μg/mL`）、合法派生倍率（如 `4.2x`）或正常科研词汇误报失败。

---

## 二、好作品：双轨（Path A + Path B）可编辑矢量工程架构

本作品采用 **纯 Python 标准库核心 + 五级渐进式渲染 + 双轨交付 + 校准硬门禁** 的轻量化架构（17 个 UTF-8 文本文件，零 NumPy/matplotlib ABI 脆弱依赖），专为 Harbor 与真实科研投稿流程设计：

1. **三步低摩擦 Harbor 闭环（适配 64 请求 / 900 秒预算）**
   - **Step 1（`inspect_case.py --emit-skeleton`）**：直接读取真实输入文件（PDF、CSV/TSV 原始表、已有 `.svg` 图层与字体、`/input/case.json` 契约），自动识别新建或源保留修改模式、探测期刊尺寸与宿主渲染器/中文字体，并输出严格绑定源数据的 `draft_ga_spec.json` 骨架。
   - **Step 2（双轨创作 — Path A 结构化引擎 + Path B 定制逃生舱）**：
     - **Path A1（结构化新建 `build_ga_svg.py` + `motif_library.py`）**：宽容解析常见 LLM JSON 简写；内置 9 套主流期刊预设（`elsevier_wide/tall`、`acs_toc`、`nature_banner/wide`、`cell_square`、`rsc_toc`、`wiley_toc`、`grant_overview` + `custom`）、5 套色觉安全且灰度可区分配色、19 类跨学科矢量科学图元（含细胞膜受体通道、激活 `->` / 抑制 `-|` T 形通路、催化表面与氧空位、电极、微流控与神经网络等）及 5 类 100% 绑定源数据的迷你图，输出九大语义 `<g>` 图层与全部活字 `<text>`。
     - **Path A2（源保留手术式编辑 `edit_ga_svg.py`）**：原位解析既有 `.svg` 并保留全部未触及图层与 ID，支持 `replace_text`、`trim_text`、`remove_elements`、`recolor_palette`、`resize_canvas/adapt_journal`、`translate_layer`、`inject_badge/scale_bar/legend` 等声明式原子操作，自动记录 `change_records.json` 与 `svg_diff.json`（含图层保留率 `preservation_ratio`）。
     - **Path B（定制 SVG 审校导出逃生舱 `run_pipeline.py --mode audit-existing`）**：当案例需要复杂多器官生物机制或高度定制矢量插画时，Agent 可直接手绘或定制修改 SVG，再一键接入全套五级 PDF/PNG 导出、TOC 缩略图与灰度打印仿真、可选 `--starting-svg` 结构化差异比对、QA 审校、金标准报告与零 `null` `result.json` 装配，兼顾“高稳定性”与“无限表达自由度”。
   - **Step 3（五级渲染 + TOC/灰度双仿真 + 校准 QA `render_and_audit.py`）**：
     - **五级渲染链**：`rsvg-convert` → `inkscape` → `cairosvg` → Headless Chromium/Chrome/Edge → `pymupdf` → 诚实 `renderer_unavailable` 降级（绝不伪造导出的二进制文件）。
     - **TOC 缩略图 & 灰度打印双仿真**：同步输出 300 DPI PNG、矢量 PDF、按目标期刊 TOC 实际网页宽度缩放的 `*_toc_thumb.png` 与 `*_grayscale.png`。
     - **防误杀校准 QA**：支持多级 `<g transform="translate/scale/matrix">` 坐标链与多行 `<tspan>` 精确测量；支持科学等价单位归一化（`ug/mL`=`μg/mL`、`degC`=`°C`、`fold`=`x` 等）与合法派生倍率/百分比差值校验，同时严格拦截真伪造数字与跨量纲单位错误（如 `94.5 mV` 误写自 `94.5%`）；使用严格词边界 `\b(TODO|TBD|FIXME)\b` 避免误杀 `ectodomain` 等生物学术语；仅在真实硬缺陷时触发 `status="partial"`，确保零 `null` `output_contract` 字段交付。

### 基础 Agent vs 加载本 Skill 能力对照

| 维度 | 无 Skill 基础 Agent 常见表现 | 加载 `scientific-graphical-abstract` Skill 后 |
|---|---|---|
| 源文件可编辑性 | 常输出扁平 PNG、无分层匿名 SVG 或转曲路径，返工需整张重画 | 固定语义 `<g id>` 分层 + 活字 `<text>`，支持原位手术式编辑与 `svg_diff` 保留率核验 |
| 复杂场景适应性 | 模板僵化或自由手写缺乏导出/QA 闭环 | **Path A 结构化生成/手术编辑 + Path B `--mode audit-existing` 定制逃生舱**全覆盖 |
| 数据与单位保真 | 易编造示意曲线、混淆单位或遗漏实验条件 | 自动读取真实 PDF/CSV，等价单位与派生倍率智能核验，真伪造数值与量纲冲突强拦截 |
| 期刊画幅与 TOC 可读性 | 易写成缩微海报、小字糊成一片、忽视色盲与灰度打印 | 9 套期刊尺寸预设 + TOC 缩略图 & 灰度打印双仿真 + WCAG/Deuteranopia 自动检查 |
| 交付契约与复核性 | 字段漏填或为 `null`，缺元素溯源与版本日志 | 自动生成 `provenance_map.json`、`figure_gold_standard.json/.md` 与零 `null` `result.json` |

---

## 三、好效果：本地全链路、双轨与缺陷对抗实测（不含官方评测分）

> **声明**：平台官方 3 案例 × 3 重复对比测评分数由 Harbor 评测系统独立产生，本文不编造任何官方分数；以下仅如实报告本地合成用例与真实 PNG/TOC 视觉核验结果。

在独立本地测试目录中，本 Skill 已完成 5 组端到端与 10 项负例缺陷注入验证（全部通过）：
- **Test 1（Elsevier 宽幅 `1328×531`，合成 PDF + CSV）**：自动抽取论文与 CSV 指标生成 3 面板分层 SVG、可检索矢量 PDF、300 DPI PNG、TOC 缩略图与灰度预览；视觉审阅确认结构清晰、误差棒与单位完整、灰度打印区分度良好。
- **Test 2（Cell Press `1200×1200` 中英双语生物通路）**：验证 `quadrant_square` 布局、细胞膜跨膜受体与 T 形抑制通路、中文 CJK 清晰排版及双系列折线图（颜色+虚线+点型双重编码）。
- **Test 3（Path A2 源保留手术式编辑：16:9 冗长草稿 → ACS TOC `974×526`）**：清除缩微海报长段落、修正 `94.5 mV → 94.5%`、切换 Okabe-Ito 色盲安全配色、无损适配 ACS TOC 画幅，原图核心图元图层保留率达 `89.5%`（`0` 硬阻断）。
- **Test 4（10 项负例缺陷注入与边缘鲁棒性）**：全部精准拦截——缩微海报超载、极小字号不可读、伪造未溯源数值、跨量纲单位错误、画幅比例超限、严重重叠/裁切、无活字路径 SVG；同时验证损坏/加密 PDF 诚实告警、无渲染器诚实降级 `partial`、`[CONTRACT_GAP]` 与 `--extra-result-fields` 零 `null` 补全、宽容 LLM 简写解析。
- **Test 5（v2 升级专项：Path B `--mode audit-existing` + 防误杀回归）**：验证手绘定制多图层生物 SVG（含嵌套 `translate/scale`、`ectodomain` 术语、等价单位 `ug/mL`/`degC`/`4.2-fold`、派生 `-83.1%` 降幅、105 词适度丰富标注、`--starting-svg` 结构化差异比对）一键通过全部渲染、TOC/灰度预览、QA 审校与零 `null` `result.json`（`status="completed"`，`0` 硬阻断）。
