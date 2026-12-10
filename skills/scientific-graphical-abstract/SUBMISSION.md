# 作品提交说明：Scientific Graphical Abstract Skill (v5.0.0)

- **作品名称**：`scientific-graphical-abstract`（双引擎可组合科研图形摘要制作与通用 SVG 外科手术编辑 Skill）
- **作者**：`咕咕嘎嘎`
- **公开仓库链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
- **对应赛题**：Graphical Abstract（图形摘要）— 生成图稿，也保留可编辑来源

---

## 一、好任务：直击科研图形摘要的四大真实痛点

Graphical Abstract（图形摘要）是论文投稿、期刊目录（TOC）、基金申请和成果汇报中最容易被快速浏览、也最容易被误读的一页。本作品针对基础 Agent 与传统绘图工作流中的四个核心痛点设计工程解法：

1. **刚性模板与自由手绘的二难困境**：纯模板卡片难以自然表达复杂生物膜/细胞器空间机制（易出现大面积空白卡片），而完全自由手写原始 SVG 又极易缺少语义图层、可读性约束、规范刻度与溯源记录。
2. **外部既有 SVG 难以“零连带损伤”修改**：真实投稿修订常提供 Matplotlib、BioRender、Inkscape 或 Illustrator 导出的 `.svg`，基础 Agent 往往因看不到完整 DOM 结构而整张重写，破坏未修改图层、路径和坐标。
3. **数据编造、刻度不规范与实验条件脱节**：随意绘制“示意曲线”、出现不规整坐标轴刻度（如 `0, 95, 189`）、数值与误差棒碰撞或遗漏 `pH`/温度/`n` 等结论成立条件，评审无法回到原始 CSV/PDF 核对。
4. **缩略图不可读与审校误杀**：缩小至期刊 TOC 目录尺寸或灰度打印时文字模糊/配色混淆，而未经校准的硬规则又容易在合法衍生数据或定制插画上误触发 `partial`。

---

## 二、好作品：双引擎可组合工具箱 + 通用取证式 SVG 手术编辑 + 双轮自检架构

本作品采用 **纯 Python 标准库核心 + 双引擎创作（Mode A 声明式 + Mode B `ga_kit.py` 可组合库）+ Mode C 通用取证式 SVG 手术编辑 + 五级渐进式渲染 + 双轮视觉自检** 的轻量化架构（19 个 UTF-8 文本文件，零 NumPy/matplotlib ABI 依赖）：

1. **Step 1：Turn-1 全景取证检查（`inspect_case.py`）**
   - 最高 **100 页 PDF 全量分页索引**落盘 `<stem>_indexed_text.txt`（深度覆盖复杂生物主源论文）。
   - 解析 CSV/TSV/XLSX 原始表并输出精确统计量（`mean`、`sd`、`sem`、`median`、`min`、`max`、`n` 及表头单位）。
   - **外部 SVG 全量 DOM 取证清单（`svg_inventory`）**：一次提取任意外部 `.svg` 的 `viewBox`、全部 `<g>` 图层（含 `inkscape:label`）、每个 `<text>`/`<tspan>` 文本与坐标/字号/颜色、`<path>`/`<line>`/`<marker>` 及 `<style>` 类名，让 Agent 第一轮即掌握精准 DOM。
2. **Step 2：清晰三模式路由**
   - **Mode A（声明式 JSON 引擎 `build_ga_svg.py` + `motif_library.py`）**：20 类出版级矢量科学图元（含 BioRender 风格 `bio_signaling_cascade` 全宽磷脂双分子层、跨膜受体、金色 `(P)` 磷酸化徽章、`->`/`-|`/`-->` 因果极性、双膜线粒体与核区），原生 CSV/TSV 重复实验 `mean_sd`/`mean_sem` 自动聚合与 `nice_ticks` 规整科学刻度（如 `0, 50, 100, 150, 200`）。
   - **Mode B（可组合出版级 SVG 库 `ga_kit.py` + `--mode audit-existing`）**：专为复杂生物主源论文与定制多区隔故事板打造的零依赖 Python 工具库（`GACanvas` + `ProvenanceTracker`），提供 `draw_lipid_bilayer`、`draw_mitochondrion`、`draw_nucleus`、`draw_cell_compartment`、`draw_protein_node`、`draw_nanoparticle_or_catalyst`、`draw_causal_arrow`、`draw_mini_bar_chart`/`draw_mini_line_chart`（内置 `nice_ticks` 与 CSV 聚合）及 `draw_kpi_card`，不到 80 行代码即可构建 8 层语义可编辑 *Cell/Nature/Elsevier* 级图形摘要并自动导出 `/app/work/provenance.json`。
   - **Mode C（通用外部 SVG 外科手术编辑器 `edit_ga_svg.py` + `--starting-svg`）**：全面兼容 Matplotlib / BioRender / Inkscape / Illustrator 外部 `.svg`，支持 `target_id`、`match_text`、`regex_text` 与 CSS/XPath 风格 `selector`，新增 `update_style`、`fix_polarity`/`arrow_to_tbar`（自动注入绯红 T 形抑制端头）、`normalize_fonts` 等原子手术，并采用 **C14N XML SHA-256 哈希比对**验证未修改图元 **`untouched_xml_preservation_pct == 100%`** 与零连带损伤。
3. **Step 3：五级渲染 + `visual_craft_metrics` 双轮自检（`render_and_audit.py` + `run_pipeline.py`）**
   - **五级渲染链**：`rsvg-convert` → `inkscape` → `cairosvg` → Headless Chromium/Chrome/Edge → `pymupdf` → 诚实 `renderer_unavailable` 降级。
   - **双仿真与非阻断视觉工艺诊断（`qa_report.json`）**：自动导出 300 DPI PNG、可检索矢量 PDF、期刊 TOC 缩略图 `*_toc_thumb.png` 与灰度预览 `*_grayscale.png`，并在 `visual_craft_metrics` 中报告 `empty_panel_warning`、`min_font_pt`、`toc_legibility_ok`、`nice_axis_ticks_ok`、`text_overlap_pairs` 与 `untouched_xml_preservation_pct`，驱动强制 2-Pass 审校抛光；零误杀硬门禁 + 自动加载 `/app/work/extra_contract_fields.json` 确保零 `null` `result.json`。

---

## 三、好效果：本地三模式与消融实测（不含官方评测分）

> **声明**：平台官方 3 案例 × 3 重复测评分数由 Harbor 评测系统独立产生，本文不编造任何官方分数；以下均为独立 `local_test/` 合成测试集上的可复跑本地验证结果与真实 PNG 视觉审阅记录。

### 本地合成测试集消融对照（Naive 基线 vs 本 Skill v5.0.0）

| 验证维度（本地合成用例 BM-01 ~ BM-05） | Naive 原始手写 SVG 基线 | 加载 `scientific-graphical-abstract` v5.0.0 |
|---|---|---|
| **语义分层与活字可编辑性** | 匿名扁平结构为主，返工需重写 | 100% 语义 `<g id="layer-...">` 分层 + 活字 `<text>`，矢量 PDF 文字可检索 |
| **复杂生物机制与空间构图（Mode B）** | 常见简单方框+空白大卡片 | `ga_kit.py` 构建宽幅 *Cell/Elsevier* 故事板，全宽磷脂双分子层、双膜线粒体、核膜 DNA 穹顶与 CSV 柱图均衡饱满 |
| **坐标轴刻度与误差棒可读性** | 常出现 `0, 95, 189` 粗糙刻度及文字压线 | `nice_ticks` 强制规整科学刻度（`0, 50, 100, 150, 200`），数值浮于双帽误差棒上方 `>= 9 px`，`nice_axis_ticks_ok=true` |
| **外部 SVG 外科手术编辑（Mode C）** | 易丢失外部 Inkscape/Matplotlib 未修改图层 | `svg_inventory` 取证 + C14N SHA-256 核验未触及图层 **`untouched_xml_preservation_pct = 100.0%`**、`collateral_damage_count = 0` |
| **TOC 缩略图、灰度打印与零 `null` 契约** | 缺少缩略图/灰度检查，自定义契约易漏填 | 同步产出 TOC 缩略图、灰度预览、`qa_report.json`、`figure_gold_standard.{json,md}` 与零 `null` `result.json` |
