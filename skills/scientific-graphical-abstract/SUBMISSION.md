# 作品提交说明：Scientific Graphical Abstract Skill

- **作品名称**：`scientific-graphical-abstract`（制作与外科手术式编辑可编辑科研图形摘要的 Agent Skill）
- **作者**：`咕咕嘎嘎`
- **对应赛题**：Graphical Abstract（图形摘要）— 生成图稿，也保留可编辑来源

---

## 一、好任务：直击科研图形摘要的四大真实痛点

Graphical Abstract（图形摘要）是论文投稿、期刊目录（TOC）、基金申请和学术汇报中曝光度最高、却最容易“看似花哨实则不可用”的一页图。结合科研投稿与 Agent 实操场景，本任务瞄准四个长期困扰研究者与基础 Agent 的核心断点：

1. **“缩微海报”堆砌（Mini-Poster Bloat）**：基础 Agent 常把正文段落或原论文多子图硬塞进画布，造成阅读主线断裂、因果方向含糊，一缩小到期刊 TOC 目录缩略图（如 ACS `8.25 × 4.45 cm`、Elsevier `1328 × 531 px`）文字即糊成一片。
2. **数据与来源脱节（Unverifiable Claims）**：图形中出现随意绘制的“示意曲线”或来历不明的百分比/单位，审稿人或作者无法核对图中数字与原论文、CSV 实验表的对应关系，也容易丢失实验成立条件（如温度、pH、样本量 `n`）。
3. **一次性位图死胡同（Non-Editable Dead End）**：许多绘图工作流只输出一张扁平 PNG 或把文字转曲为路径；一旦需要改期刊长宽比（如 16:9 转 Cell 1:1 或 ACS TOC）、改单位或调色盲友好配色，只能整张推倒重画。
4. **跨环境导出脆弱与缺少复核金标准**：不同期刊尺寸/DPI/灰度打印/色盲辨识要求各异，基础 Agent 缺少可复跑的自动化版式检查与结构化交付清单。

---

## 二、好作品：可编辑、可溯源、可手术修改的工程化 Skill 架构

本作品采用 **纯 Python 标准库核心 + 渐进式多后端渲染 + 严格质量门禁** 的轻量化架构（共 16 个 UTF-8 文本文件，零 NumPy/matplotlib ABI 脆弱依赖），专为 Harbor 与真实科研工作流设计：

1. **三步低摩擦 Harbor 闭环（适配 64 请求 / 900 秒预算）**
   - **Step 1（`inspect_case.py --emit-skeleton`）**：直接读取真实输入文件（PDF、CSV/TSV 原始数据表、已有 `.svg` 图层与字体、`/input/case.json` 契约），自动识别新建（Create）还是保留源图修改（Surgical Edit）模式，探测期刊画幅约束与宿主渲染器/中文字体，并生成严格绑定源数据的 `draft_ga_spec.json` 骨架，显著降低 Agent 反复试错与幻觉风险。
   - **Step 2（标准化与宽容解析 `ga_common.py` + `build_ga_svg.py` / `edit_ga_svg.py`）**：宽容兼容常见 LLM JSON 简写变体，避免格式小差异引发崩溃；支持 9 套主流期刊/场景预设（`elsevier_wide`、`elsevier_tall`、`acs_toc`、`nature_banner`、`nature_wide`、`cell_square`、`rsc_toc`、`wiley_toc`、`grant_overview` + `custom`）及中英文双语精准换行测量。
   - **Step 3（一键流水线 `run_pipeline.py`）**：串联构图/修改 → 多后端矢量 PDF 与 300 DPI PNG 导出 → TOC 缩略图与灰度打印仿真 → 自动化 QA 与金标准报告 → 零 `null` `output_contract` 装配的 `result.json`。

2. **面向出版级的矢量视觉引擎（`motif_library.py` + `build_ga_svg.py`）**
   - **语义分层可编辑 SVG**：固定输出 `layer-background`、`layer-header`、`layer-panels`、`layer-motifs`、`layer-data-charts`、`layer-kpis`、`layer-connectors`、`layer-legend-footer`、`layer-labels` 九大语义 `<g>` 图层与全部活字 `<text>`，可在 Illustrator / Inkscape / 浏览器中直接二次编辑，同输入确定性复现。
   - **19 类跨学科矢量科学图元 + 5 类数据绑定迷你图**：覆盖生物医学（细胞膜/受体通道、细胞器、蛋白复合体、DNA/RNA 双螺旋、抗体、脂质体囊泡、含激活 `->` / 抑制 `-|` T 形箭头通路）、化学材料（催化表面与氧空位、核壳纳米颗粒、晶格、苯环、电极电池）、微流控/传感光学器件与 AI/计算队列架构；以及 100% 绑定源数值的柱状图、分组柱状图（含误差棒/显著性/灰度斜线纹理）、多系列折线图（色觉安全+虚线+点型双重编码）、散点图和热力矩阵。
   - **TOC 缩略图生存字号算法**：根据目标期刊 TOC 显示宽度自动设定最小画布字号下限，并采用“问题 → 核心机制（最大视觉权重）→ 量化结果与条件结论”动态垂直空间分配，避免图元、图表与文字相互遮挡。

3. **真正的“源保留外科手术式编辑”（`edit_ga_svg.py`）**
   - 对既有 `.svg` 原位解析并保留命名空间与所有未触及图层/ID，支持 `replace_text`、`trim_text`、`remove_elements`、`recolor_palette`、`resize_canvas / adapt_journal`、`translate_layer`、`set_attribute`、`inject_badge`、`inject_scale_bar`、`inject_legend` 等声明式原子操作，自动产出 `change_records.json` 与 `svg_diff.json`（含 `preservation_ratio` 图层保留率与字数变化量）。

4. **核心创新：期刊 TOC 缩略图与灰度打印仿真 + 严格硬门禁 QA（`render_and_audit.py`）**
   - **五级多后端渲染链**：`rsvg-convert` → `inkscape` → `cairosvg` → Headless Chromium/Chrome/Edge → `pymupdf`，若无可用渲染器则诚实降级为 `status="partial"` 与 `RENDERER_UNAVAILABLE`，绝不伪造导出的二进制文件。
   - **TOC 缩略图 & 灰度打印双仿真**：在导出 300 DPI PNG 和矢量 PDF 之外，自动生成按目标期刊 TOC 实际网页宽度等比缩放的 `*_toc_thumb.png` 以及 `*_grayscale.png`，并计算 TOC 等效最小字号、WCAG 对比度、Deuteranopia 色盲近似距离与灰度亮度差。
   - **硬阻断与建议项清晰分离**：仅在存在真实硬缺陷（SVG 损坏、文字转曲不可编辑、画幅比例偏差 >8%、缩微海报字数超载、TOC 极小字号不可读、严重重叠/裁切、未核验/伪造指标、严重低对比度、破坏性编辑、渲染失败）时触发硬阻断（退出码 `2`、`status="partial"`），避免把温和风格建议误判为失败；同时输出可独立复核的 `figure_gold_standard.json/.md` 与 `provenance_map.json`。

---

## 三、好效果：本地端到端与缺陷对抗验证（不含官方评测分）

> **声明**：平台官方的 3 案例 × 3 重复对比测评分数由 Harbor 评测系统独立产生，本文不编造任何官方分数。以下仅如实报告本地合成测试集与视觉审阅结果。

在独立本地测试目录中，本 Skill 已通过全链路端到端实测与真实 PNG/TOC 缩略图视觉核验：
- **多期刊画幅与双语生成实测**：
  - Elsevier 宽幅 `2.5:1`（`1328 × 531` @ 300 DPI）催化传感论文合成 PDF + CSV 案例：成功提取真实指标并生成 3 面板分层 SVG、可检索矢量 PDF、高分辨率 PNG、TOC 缩略图及灰度预览；视觉检查确认机制清晰、数值与误差棒对齐、TOC 缩略图仍一眼可读。
  - Cell Press `1:1` 方形（`1200 × 1200`）中英双语生物信号通路案例：验证了 `quadrant_square` 2+1 布局、细胞膜跨膜受体与抑制通路、中文 CJK 换行与清晰渲染、色觉安全图例与条件标注。
  - ACS TOC 紧凑画幅（`974 × 526`，`8.25 × 4.45 cm`）与自定义画幅验证：确认紧凑布局下零重叠、高对比度与可读字号。
- **源保留外科手术式编辑实测**：
  - 将一份冗长超载（缩微海报式长段落 + 单位错误 + 非色盲安全高饱和红绿 + 16:9 比例）的既有 `.svg` 图形摘要，通过 `edit_ga_svg.py` 手术精简文字、修正指标单位、切换 Okabe-Ito 配色、无损适配至 `acs_toc` 画幅并注入核验徽章，成功保留未修改核心图元图层，完整输出 `change_records.json` 与 `svg_diff.json`，并通过全部 QA 硬门禁。
- **负例缺陷注入与边缘鲁棒性测试**：
  - 全部准确拦截：缩微海报文字超载（`MINI_POSTER_TEXT_OVERLOAD`）、极小字号（`TOC_MICRO_FONT_UNREADABLE`）、伪造未溯源数值（`UNVERIFIED_OR_FABRICATED_METRIC`）、画幅比例违约（`ASPECT_RATIO_MISMATCH`）、文字重叠/画布裁切（`SEVERE_OVERLAP_OR_CLIPPING`）、无活字路径化 SVG（`NON_EDITABLE_TEXT`）、损坏 PDF 诚实告警、无渲染器诚实降级 `status="partial"`（`RENDERER_UNAVAILABLE`）、自定义 `output_contract` 零 `null` 映射及 `[CONTRACT_GAP]` 提示、宽容 JSON 简写解析，以及 `self_check.py` 打包合规零副作用检查。
