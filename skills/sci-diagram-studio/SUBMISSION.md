# 作品说明：科研示意图生成与编辑 Skill（`sci-diagram-studio`）

- **赛题 ID**：`challenge-98e5a474`（科研示意图生成与编辑：科研绘图：生成图稿，也保留可编辑来源）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio

---

## 一、好任务：解决什么真实问题，为什么值得做？

科研人员在论文投稿、组会答辩与基金申请中，高频需要将实验机制、生物信号通路、装置架构、实验流程与配套定量数据整理为“读者一眼可读、审稿人挑不出科学错误、后续还能局部修改”的科研示意图。然而现有通用 Agent 与图像生成工具在这一核心科研环节存在五类高频失败形态：

1. **把“机制图”画成“配图”，科学语义与因果极性频频出错**：抑制关系错画成激活箭头（`-|` 画成 `->`）、上下游因果颠倒、亚细胞/子系统包含关系被压扁为简单方框，或在图中凭空编造原材料中不存在的基因名、浓度、时间点与物理单位。
2. **混合量纲数据压扁在同一纵轴、图例与底层数据表脱节**：不同量纲或量级相差数倍的指标（如 `fold` 1–4 与 `%` 10–70）被硬塞在同一条 Y 轴上导致小量级柱条压成细线；更新实验数据表后，图例、柱高与数据源无法同步重绘。
3. **仅输出不可编辑位图，或“改一个外部 SVG 局部标签就破坏整张图”**：交付只有 PNG/JPG 栅格图，文字不可选、图层不可拆；面对外部 Matplotlib / Inkscape / BioRender 导出的已有 `.svg` 时，直接让模型重写整份 XML 极易造成无关子图与样式连带损毁，且缺乏规范 XML 级无损证明与安全回退能力。
4. **连线穿越分区标题/标注与跨平台导出崩版**：连线斜穿亚细胞室标题徽章或遮挡边标签与 PTM 徽章、文字溢框/越界；在无头 Linux 容器中缺失字体或渲染器时出现乱码豆腐块或静默失败。
5. **概念示意图与实验数据边界模糊，缺乏可复核证据链**：缺少“图中每个实体/关系/数据点 → 论文原文/表格/数据文件”的结构化溯源记录与导出前期刊合规检查。

本课题明确聚焦**科研流程、生物/物理机制、结构关系示意图与数据绑定混合图的从零生成、定制生物通路组合绘制、任意外部 SVG 的非破坏性外科手术编辑、图例数据同步、分层可编辑源文件组织与多级导出合规质检**这条完整、可复跑、可独立复核的工程链路；不越界承担统计方法选择/假设检验、海报封面美学设计与论文正文写作，问题边界清晰、直接服务真实科研投稿刚需。

---

## 二、好作品：双引擎三模式架构、关键流程与适用边界

`sci-diagram-studio` 采用 **“首轮全量取证（PDF + 数据表混合量纲诊断 + 外部 SVG 全量 DOM 清单）→ 三模式精准路由（Mode A 声明式引擎 / Mode B 可组合 `svg_kit.py` / Mode C 外部 SVG 外科手术编辑器 `svg_surgical.py`）→ 6 级矢量导出（PDF/PNG）与 14 项分层质检 + `visual_craft_metrics` 视觉工艺闭环 → 零 `null` 契约装配”** 的双引擎架构，全部核心脚本零 NumPy / matplotlib ABI 依赖，在无头容器与桌面环境均可稳定运行。

### 1. 核心模块与技术创新
- **`SKILL.md`（三模式精准路由 + 强制 2 轮视觉自检协议，`~7.8 KB`）**：在首轮全量取证后，根据任务形态清晰分流至 **Mode A（声明式 JSON 规格快速构建）**、**Mode B（复杂原始生物机制论文与定制空间布局首选 `svg_kit.py` + `--audit-existing`）** 或 **Mode C（已有外部 `.svg` 局部修订首选 `svg_surgical.py` + `--audit-existing --starting-svg`）**，并在 Pass 1 后强制核查 `qa_report.json`（含 `visual_craft_metrics`）与导出 PNG 预览，再执行 Pass 2 精修。
- **`scripts/inspect_materials.py`（首轮全量取证器 + `--emit-skeleton`）**：
  - 一次性索引全本论文 PDF（最高 100 页，`pymupdf -> pypdf -> pdftotext` 三级回退，精准识别加密/损坏/纯扫描 PDF 并可选页图渲染与 OCR）、Markdown/TXT/LaTeX 与 CSV/TSV/JSON/XLSX 数据表（自动统计每列最小/最大/均值与单位，并在出现多单位或最大量级比 `> 5x` 时自动标记 `needs_dual_axis_or_facet: true`）。
  - **外部 SVG 全量 DOM 取证清单（`svg_inventory`）**：对输入目录中的任意 `.svg` 导出所有 `<g>` 图层及规范 XML SHA-256 指纹、全部 `<text>`/`<tspan>` 精确内容与坐标/字号/颜色、`<path>`/`<line>` 线型与箭头标记引用、`<marker>` 与 `<style>` CSS 类规则，保存为 `*_svg_inventory.json`，让模型在 Turn 1 即可精确锁定修改目标。
- **`scripts/diagram_engine.py`（Mode A：纯 Python 声明式 8 层可编辑 SVG 引擎）**：
  - **分区标题避让与零交叉布线**：内置 4 角候选评估器 `_choose_zone_header_rects`，根据跨区连线自动将分区标题徽章安置在无连线走廊一侧，并将全部标题框注册为真实连线障碍物；同时基于节点 PTM 徽章宽度动态偏移 N 侧入边端口，配合两阶段 Bezier 采样斥力与顶层 `edge-labels-overlay`，彻底消除箭头穿标题、穿节点与撞 PTM 徽章问题。
  - **真·亚细胞室几何与 PTM 徽章**：`membrane_bilayer` 绘制沿膜边界延展的水平磷脂双分子层丝带，`mitochondrion` 绘制双层圆润胶囊与双侧对称嵴内褶，`nucleus` 绘制带核孔间隔的双层核膜，节点支持 `+P Ser555`/`Ub`/`Ac`/`Me` 等多徽章渲染。
  - **混合量纲/大跨度量级自动保护（双 Y 轴 / 堆叠分面子图）**：纯 Python 矢量图表引擎直接绑定真实 CSV/TSV/JSON/XLSX；当检测到不同单位（如 `fold` 与 `%`）或量级比 `> 5x` 时，2 个系列自动渲染**左右配色严格对应的双 Y 轴**（`axis_mode: "dual_y_axis"`），3 个及以上混合系列自动拆分为**共用 X 轴的堆叠分面微子图**（`axis_mode: "faceted_subplots"`），并保持图例与数据源 1:1 严格同步。
- **`scripts/svg_kit.py`（Mode B：可组合出版级科研绘图 Python 库）**：
  - 零外部依赖的模块化 SVG 组合工具箱（`DiagramCanvas` + `ProvenanceTracker`），提供跨膜受体开口磷脂双分子层（`draw_bilayer_strip(..., slots=[...])`）、双膜线粒体胶囊（`draw_mitochondrion_capsule`）、核孔双层核膜（`draw_nucleus_envelope`）、带 PTM 徽章节点（`draw_node`）、显式矢量箭头/红 T 型抑制末端连线（`draw_edge`）与自动双轴/分面数据子图（`draw_data_subplot`），天然保留标准语义 `<g id="layer-...">` 图层与溯源 JSON，无缝接入 `run_pipeline.py --audit-existing` 完成 PDF/PNG 导出与全量质检。
- **`scripts/svg_surgical.py`（Mode C：任意外部 SVG 外科手术编辑器）**：
  - 直接作用于任意外部 `.svg`（Matplotlib、BioRender、Inkscape、Illustrator 或手写 SVG），支持 `replace_text`、`set_text_by_id`、`set_style`、`recolor_by_color`（含 `<defs><marker>` 自动克隆改色以保护未涉及图层）、`move_element`、`remove_element`、`add_label` 与 `fix_edge_polarity`（可从任意外部 `<path>`/`<line>` 几何末端自动提取切向量并替换为清晰矢量红 T 杠或激活箭头）；保存后重新解析磁盘 XML 计算规范 C14N SHA-256 指纹，输出 `svg_diff.json`（含 `untouched_xml_preservation_pct`、`untouched_groups_preserved`、`collateral_damage`）与 `change_records.json`。
- **`scripts/render_and_audit.py`、`scripts/run_pipeline.py` 与 `scripts/self_check.py`**：
  - 6 级自动回退导出（`rsvg-convert -> inkscape -> 无头 chromium/chrome/msedge/Playwright -> cairosvg -> pymupdf -> soffice`），无渲染器时诚实报告 `renderer_unavailable` 与 `status: "partial"`。
  - 严格区分**零误报硬阻断项（`HARD_BLOCKER_CODES`）**与**非阻断视觉工艺诊断指标（`visual_craft_metrics`：`arrow_through_header_collisions`、`arrow_through_label_collisions`、`mixed_unit_single_axis_warning`、`text_overlap_pairs`、`untouched_xml_preservation_pct`）**，仅在真实交付损坏或硬科学错误时降级，同时自动合并 `/app/work/extra_contract_fields.json` 并输出 `[CONTRACT_GAP]` 缺口告警确保契约零 `null`。

### 2. 输入、输出与适用边界
- **输入**：论文 PDF、Markdown/TXT/LaTeX 科学文本、CSV/TSV/JSON/XLSX 实验数据表、可选任意外部 `.svg` 图稿、`case.json` 约束与 `output_contract`。
- **输出**：分层可编辑 `.svg`、矢量 `.pdf`、高分辨率 `.png` 预览、`provenance_map.json/.md`、`figure_gold_standard.json/.md`、`svg_diff.json/.md`（编辑模式）、`version_history.json`、`export_report.json`、`qa_report.json`（含 `visual_craft_metrics`）与零 `null` 的 `result.json`。
- **适用边界与诚实降级**：纯 UTF-8 文本技能包，零外网调用、零 NumPy/matplotlib 依赖；面对加密/损坏/纯扫描 PDF、损坏 SVG、缺失数据表、缺字体或无本地渲染器均不编造数据与伪造导出，确定性输出诚实受限状态与 `uncertainty` 记录。

---

## 三、好效果：机制对照与本地 11 套件可复现验证记录

> **诚实声明**：官方平台固定案例及与基础 Agent 的正式对照评分均由平台统一评测生成，本说明**不编造任何官方基准分数**。以下仅报告我们在本地独立测试夹具（`local_test/run_all_tests.py`）上真实运行并逐张人工看图复核导出 PNG 预览的结果。

### 1. 本地可控消融与机制对照（Raw Freehand SVG vs `sci-diagram-studio`，非官方平台评分）
| 可核验评测维度（本地对照夹具） | 自由手写原始 SVG（无 Skill） | 加载 `sci-diagram-studio` 后（本地实测） |
|---|---|---|
| 复杂生物机制与跨膜亚细胞语法 | 易将抑制画成激活箭头，双分子层/线粒体/核膜常退化为生硬矩形框 | Mode A/B 原生提供显式矢量红 T 杠（`-|`）、带跨膜受体开口的磷脂双分子层、双膜嵴内褶线粒体胶囊、核孔双层核膜与 PTM 徽章 |
| 连线避让分区标题与边标签 | 连线斜穿标题徽章、遮挡 PTM 徽章或边标签互相叠压 | 4 角标题避让 + 障碍物感知零交叉端口 + PTM 宽度避让 + 两阶段斥力，`visual_craft_metrics` 实测全部 0 碰撞 |
| 混合量纲 CSV 图表与图例同步 | 不同量纲（`fold` vs `%`）压在同一 Y 轴，改表后图例脱节 | 自动检测混合单位/高量级比并启用左右配色对应双 Y 轴或堆叠分面子图，1:1 同步图例与 `data_source_sha256` |
| 外部 Matplotlib/Inkscape SVG 局部编辑 | 重写整份 SVG 造成无关子图样式破坏，难以证明未损毁 | Turn-1 `svg_inventory` 精确取证 + `svg_surgical.py` 局部变更（含 `<marker>` 克隆改色与几何 T 杠转换）+ C14N SHA-256 证明 **100.0%** 无关组零损毁 |
| 导出合规、质检防误报与契约兜底 | 缺渲染器静默失败、轻微样式误降级或遗漏契约字段 | 6 级 PDF/PNG 导出 + 14 项分层 QA（11/11 真缺陷拦截 + 0 误报降级）+ `visual_craft_metrics` + 零 `null` 契约校验 |

### 2. 本地 11 大测试套件实跑与 PNG 视觉复核结果（全部 0 失败通过）
1. **Suite 1（Mode A 生物机制 + CSV 双子图 `(a)(b)` + 混合量纲双 Y 轴与 3 指标堆叠分面同步重绘）**：输入 2 页合成 AMPK–mTORC1 论文 PDF 与 `autophagy_flux.csv`，Round 1 自动以左右双 Y 轴绘制 `LC3-II/LC3-I Ratio (fold)` 与 `Autophagosome Puncta (count/cell)`；Round 2 新增第 3 指标 `Lysosome Index (a.u.)` 后自动切换为 3 行堆叠分面子图并同步图例与 `data_source_sha256`，前后 PNG 人工看图确认零重叠、**0 Hard Blocker / 0 Warning**。
2. **Suite 2（Mode A 非破坏性外科手术编辑 + 17 组规范 XML 无损证明 + SHA-256 回退）**：修复预置 4 类缺陷草图后 **0 Hard Blocker**，`svg_diff.json` 证明 **17 个无关语义组 100% 规范 XML 无损保留**；执行 `--rollback-to v1_edit` 实现字节级 SHA-256 完全恢复。
3. **Suite 3（中文 CJK 催化机理与 0–100% 多系列折线图双子图）**：中文字形清晰、零溢框、酶促圆环（`-o`）与抑制红 T 杠（`-|`）清晰，**0 Hard Blocker**。
4. **Suite 4（11 类负向缺陷注入拦截验证）**：向 QA 引擎注入 11 类典型硬错误（损坏 XML、纯位图伪 SVG、模板占位符残留、极性错配、幽灵图表引用、单位错配、随手取整、图例与数据列失配、节点严重重叠、文字严重溢框、编辑连带损伤），**11/11 全部精准拦截**。
5. **Suite 5（边界异常与诚实降级回归）**：加密 PDF、损坏截断 PDF、纯扫描 PDF、损坏 SVG 与无本地渲染器（`--simulate-no-renderer`）全部零崩溃并诚实输出受限状态与 `uncertainty`。
6. **Suite 6（Harbor v2 契约加固与非自伤告警验证）**：14 项自定义 `output_contract` 缺口精准输出 `[CONTRACT_GAP]`，补齐后全部零 `null` 且 `self_check.py` `PASS`；轻量字体建议警告不触发 `status: "partial"`。
7. **Suite 7（`--audit-existing` 通道 + 零误报压力测试）**：验证嵌套 `<g transform>`、多行 `<tspan>`、生物术语（`ectodomain`/`cytodomain`）、等价单位（`ug/mL`≈`μg/mL`、`℃`≈`°C`、`2.5x`≈`2.5-fold`）与子图编号（`Fig. 3a`）均 **0 误报 Hard Blocker**。
8. **Suite 8（v3 误报校准、规范 XML Diff 与边界布局回归）**：验证 `casual_rounding_drift` 降为建议警告、小图标（`< 65px`）不误报溢框、属性重排/空白重序列化下的 C14N SHA-256 无损、自动加载 `/app/work/extra_contract_fields.json`、`Fig. S1`/`Extended Data Fig. 2` 引用通过，以及空分区/单节点/自环边无崩溃。
9. **Suite 9（v5 Mode A BioRender 级亚细胞室 + PTM 避让 + 标题避让 + 双 Y 轴 CSV 图表视觉复核）**：`biorender_mitophagy.png` 人工看图确认：水平磷脂双分子层、双膜对称嵴线粒体胶囊、核孔双层核膜完整呈现；`Mitochondrion` 标题自动避让至左下角；红 T 杠准确落于 `Ub` 与 `+P Ser65` 徽章左侧无遮挡；右侧 Panel (b) 自动启用蓝/橙双 Y 轴（`axis_mode: "dual_y_axis"`）；`visual_craft_metrics` 全部为 **0 碰撞**（`arrow_through_header_collisions=0`、`arrow_through_label_collisions=0`、`mixed_unit_single_axis_warning=False`、`text_overlap_pairs=0`），**0 Hard Blocker / 0 Warning**。
10. **Suite 10（v5 Mode B 可组合 `svg_kit.py` 定制生物通路 + 跨膜受体开口 + 双 Y 轴 CSV 子图 + `--audit-existing`）**：通过 `DiagramCanvas` 组合绘制胰岛素–mTORC1 与 AMPK–ULK1 双通路图（`INSR` 嵌入磷脂双分子层开口槽、线粒体胶囊、双层核膜、正交红 T 杠与双 Y 轴柱图）并经 `--audit-existing` 导出与质检；`mode_b_insulin_autophagy.png` 看图复核无瑕疵，`visual_craft_metrics` 全部 **0 碰撞**，**0 Hard Blocker / 0 Warning**，`self_check.py` `PASS`。
11. **Suite 11（v5 Mode C 外部 Matplotlib/Inkscape 风格 `.svg` 首轮 DOM 取证 + `svg_surgical.py` 外科手术编辑）**：`inspect_materials.py` 完整提取 11 个 `<g>`、`<tspan>`、`<marker>` 与 CSS 类；`svg_surgical.py` 精确完成 5 项修订（`<tspan>` 改名、图例修订、`axes_1` 内 `#00FF00 -> #0072B2` 含 `<marker>` 克隆改色、外部 `<path>` 激活箭头改为矢量红 T 杠、添加修订角标）并接入 `--audit-existing --starting-svg`；前后 PNG 视觉复核确认局部修订准确且未改动面板 `(b)` 与其余无关组达到 **`untouched_xml_preservation_pct = 100.0%`**、`collateral_damage = False`、**0 Hard Blocker**，`self_check.py` `PASS`。
