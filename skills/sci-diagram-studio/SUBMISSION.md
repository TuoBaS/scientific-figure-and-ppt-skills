# 作品说明：科研示意图生成与编辑 Skill（`sci-diagram-studio`）

- **赛题 ID**：`challenge-98e5a474`（科研示意图生成与编辑：科研绘图：生成图稿，也保留可编辑来源）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio

---

## 一、好任务：解决什么真实问题，为什么值得做？

科研人员在论文投稿、组会答辩与基金申请中，高频需要将实验机制、生物信号通路、装置架构、实验流程与配套定量数据整理为“读者一眼可读、审稿人挑不出科学错误、后续还能局部修改”的科研示意图。然而现有通用 Agent 与图像生成工具在这一核心科研环节存在五类致命失败形态：

1. **把“机制图”画成“配图”，科学语义与因果极性频频出错**：抑制关系错画成激活箭头（`-|` 画成 `->`）、上下游因果颠倒、亚细胞/子系统包含关系被压扁为平铺并列框，或在图中凭空编造原材料中不存在的基因名、浓度、时间点与物理单位。
2. **图例、配色与底层数据表脱节**：图表系列数、图例标签、颜色/标记形状与真实 CSV/TSV/XLSX 数据表对不上；一旦更新实验数据表，无法同步重绘图形与图例。
3. **仅输出不可编辑位图，“改一个标签就要整张重画”**：交付只有 PNG/JPG 栅格图，文字不可选、图层不可拆；即便输出 SVG，修改局部标签或箭头时也常破坏无关图层、缺乏修改审计与安全回退能力。
4. **空间布局拥挤与跨平台导出崩版**：节点/标注重叠、文字溢出容器或超出 `viewBox` 裁切、反馈回路斜穿中间模块；在无头 Linux 环境中缺失字体或渲染器时出现乱码豆腐块或静默失败。
5. **概念示意图与实验数据边界模糊，缺乏可复核证据链**：缺少“图中每个实体/关系/数据点 → 论文原文/表格/数据文件”的结构化溯源记录与导出前期刊合规检查。

本课题明确聚焦**科研流程、生物/物理机制、结构关系示意图与数据绑定混合图的从零生成、非破坏性局部编辑、图例数据同步、分层可编辑源文件组织与多级导出合规质检**这条完整、可复跑、可独立复核的工程链路；不越界承担统计方法选择/假设检验、海报封面美学设计与论文正文写作，问题边界清晰、直接服务真实科研投稿刚需。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

`sci-diagram-studio` 采用 **“多源预检与骨架预填 → 纯 Python 分层可编辑 SVG 生成/外科手术编辑引擎 → 渲染器无关矢量端点与数据表 1:1 绑定 → 多级矢量导出（PDF/PNG）与 14 项科学/视觉闭环质检 → 零 `null` Harbor 契约装配”** 的端到端架构，全部核心脚本零 NumPy / matplotlib ABI 脆弱依赖，在容器与本地跨平台环境中均可稳定运行。

### 1. 核心模块与技术创新
- **`SKILL.md`（Harbor v2 精炼执行协议，`<= 8 KB`）**：指令优先的 3 命令极速执行闭环，针对 DeepSeek Harness（64 轮请求 / 900s 预算）降低规划摩擦，强制声明激活/抑制极性纪律、概念图与实验数据隔离边界、零 `null` `output_contract` 核验与诚实降级规范。
- **`scripts/inspect_materials.py`（统一多源预检 + `--emit-skeleton` 骨架生成）**：
  - 一次性解析论文 PDF（`pymupdf -> pypdf -> pdftotext` 三级回退，精准识别加密/损坏/纯扫描低文本 PDF 并可选渲染页图与 `tesseract` OCR）、Markdown/TXT/LaTeX 材料、CSV/TSV/JSON/XLSX 数据表（自动提取列头单位与数值真值，内置纯标准库 XLSX 回退）、已有 `.svg`（全量 `<g>` 规范 XML SHA-256 指纹、`<text>` 坐标清单与重叠/无 `viewBox`/纯位图等缺陷诊断）与参考图。
  - 开启 `--emit-skeleton` 自动输出预填 `draft_diagram_spec.json`：新建模式自动预挂已核验数据表作为图表子图；编辑模式自动把预检发现的重叠标注与导出合规缺陷转为初始编辑操作清单。
- **`scripts/diagram_engine.py`（纯 Python 8 层可编辑 SVG 引擎 + BioRender 级生物分区/PTM 徽章 + 14 种外科手术编辑 + 数据绑定矢量图表）**：
  - **严格语义图层与渲染器无关矢量端点**：固定输出 8 个语义顶层 `<g>` 图层（`layer-background` / `layer-zones` / `layer-connectors` / `layer-nodes` / `layer-charts` / `layer-annotations` / `layer-legend` / `layer-title`）；所有激活箭头（`->`）、抑制垂直 T 型末端（`-|`）、间接虚线（`-->`/`--|`）、双向箭头（`<->`）、结合菱形、酶促圆环（`-o`）均以显式矢量几何图元生成，彻底规避不同 SVG 渲染器对 `<marker>` 的兼容差异。
  - **BioRender 级生物亚细胞室与翻译后修饰（PTM）徽章**：原生支持 `zone_style` 生物分区语法（`membrane_bilayer` 磷脂双分子层亲水头/疏水尾边框、`nucleus` 双层核膜与核孔间隔、`mitochondrion` 双膜与嵴内褶、`extracellular`、`cytoplasm`）及节点右上角浮动 PTM 徽章（`ptm_badge` 如 `+P Ser555` / `Ub` / `Ac` / `Me`，按生化修饰自动配色），同时保持工程/物理/算法架构图的简洁出版风。
  - **零交叉端口排序、两阶段边标签斥力与外侧反馈绕行**：内置中英混排宽度估算与自动撑盒；通过障碍物感知端口排序消除同侧出边交叉，并以两阶段 Bezier 曲线采样斥力引擎配合顶层 `edge-labels-overlay` 确保边标签不与节点、分区标题或其他连线碰撞；反馈回路沿所有分区外侧走廊绕行。
  - **纯 Python 源数据绑定矢量图表与 1:1 图例同步**：无需 matplotlib/NumPy，直接绑定真实 CSV/TSV/JSON/XLSX 渲染分组柱状图（含误差棒与数值标签）、堆叠柱图、水平柱图、多系列折线图（Okabe-Ito 色盲友好色板 + 差异化标记形状）、散点图与热力图，并自动生成与数据列严格 1:1 一致的统一图例；更新源数据文件后一键重跑即可同步更新图形与图例。
  - **非破坏性外科手术编辑与规范 XML SHA-256 零连带损伤证明**：支持 14 种原子编辑操作，编辑前后通过 `ET.canonicalize(..., strip_text=True)` 逐组计算规范 XML SHA-256 指纹并输出 `svg_diff.json/.md`，证明未涉及图层 `untouched_groups_preserved == true` 与 `collateral_damage == false`。
  - **宽容 JSON 简写规范化 & 图级金标准**：自动兼容 `entities`/`relations`/`compartments`/`edit_operations`/`from`/`to`/`activates`/`inhibits`/`ops` 等常见 Agent 简写，并同步输出 `provenance_map.json/.md` 与 `figure_gold_standard.json/.md`。
- **`scripts/render_and_audit.py`（多级矢量导出 + 14 项科学/视觉质检 + 零 `null` 契约装配）**：
  - 自动探测并按优先级回退执行 SVG -> 矢量 PDF 与高分辨率 PNG 导出（`rsvg-convert -> inkscape -> 无头 chromium/chrome/msedge/Playwright -> cairosvg -> pymupdf -> LibreOffice Draw`，超高画布自动从矢量 PDF 光栅化防止视口裁切；无渲染器时诚实报告 `renderer_unavailable` 与 `status: "partial"`）。
  - 严格区分**硬阻断项（`HARD_BLOCKER_CODES`）**与**建议项（`warnings`）**：覆盖 XML 损坏、纯位图伪 SVG、残留模板占位符、实体溯源缺失、幽灵图表编号引用、单位冲突、随手取整漂移、**激活/抑制极性错配**、图例与数据表不一致、节点严重重叠、文字溢框/越界、编辑连带损伤、空白渲染图与 `output_contract` 缺失字段；仅在 `hard_blocker_count == 0` 时返回退出码 `0` 与 `status: "completed"`，绝不因轻量风格建议误判降级。
  - 内置全量 `output_contract` 语义别名映射、`--extra-result-fields` 自定义键合并与 `[CONTRACT_GAP]` 缺口告警，确保所有契约必填字段零 `null`。
- **`scripts/run_pipeline.py`、`scripts/self_check.py` 与 `references/benchmark_and_evaluation_suite.md`**：提供一键串联生成/编辑、自动合并 `/app/work/extra_contract_fields.json`、不可变版本快照（支持 SHA-256 校验安全回退 `--rollback-to`）、导出渲染、质检与契约装配的统一黄金路径入口；配套无 `__pycache__` 副作用的独立交付物与打包合规核验脚本 `self_check.py`，以及可复用的 5 类科研示意图评测基准与能力边界参考文档 `references/benchmark_and_evaluation_suite.md`。

### 2. 输入、输出与适用边界
- **输入**：论文 PDF、Markdown/TXT/LaTeX 科学文本、CSV/TSV/JSON/XLSX 实验数据表、可选已有 `.svg` 图稿、`case.json` 约束与 `output_contract`。
- **输出**：分层可编辑 `.svg`、矢量 `.pdf`、高分辨率 `.png` 预览、`provenance_map.json/.md`、`figure_gold_standard.json/.md`、`svg_diff.json/.md`（编辑模式）、`version_history.json`、`export_report.json`、`qa_report.json` 与零 `null` 的 `result.json`。
- **适用边界与诚实降级**：纯 UTF-8 文本技能包，零外网调用、零 NumPy/matplotlib 依赖；面对加密/损坏/纯扫描 PDF、损坏 SVG、缺失数据表、缺字体或无本地渲染器均不编造数据与伪造导出，确定性输出诚实受限状态与 `uncertainty` 记录。

---

## 三、好效果：机制对照与本地可复现验证记录

> **诚实声明**：官方 Harbor 三个固定案例及与基础 Agent 的正式对照评分均由平台统一评测生成，本说明**不编造任何官方基准分数**。以下仅报告我们在本地独立测试夹具（`local_test/run_all_tests.py`）上真实运行并逐张人工复核导出 PNG 预览的结果。

### 1. 本地可控消融与机制对照（Raw Freehand SVG vs `sci-diagram-studio`，非官方平台评分）
| 可核验评测指标（本地对照夹具） | 自由手写原始 SVG（无 Skill） | 加载 `sci-diagram-studio` 后（本地实测） |
|---|---|---|
| 抑制/激活极性与亚细胞室语法 | 易将抑制错画为激活箭头、缺少双层膜/核膜与 PTM 语义 | 显式矢量 T 型抑制末端（`-|`）+ BioRender 级 `membrane_bilayer`/`nucleus`/`mitochondrion`/PTM 徽章 + 极性自动硬拦截 |
| 连线交叉与边标签可读性 | 直线斜穿框体、多条边标签相互遮挡或被框体裁切 | 障碍物感知零交叉端口排序 + 两阶段 Bezier 斥力与顶层 `edge-labels-overlay`，视觉复核 0 遮挡 |
| CSV/TSV 数据表与图例同步 | 手工写死柱高，改表后图例与数据列失配 | 纯 Python 直驱 CSV/TSV/JSON/XLSX 矢量图表，1:1 绑定图例并在改表重跑后同步更新 `data_source_sha256` |
| 已有图稿局部修改与回退 | 局部修改常连带重写无关元素，难以核验改了什么 | 14 种原子编辑 + 规范 XML SHA-256 `svg_diff.json`（本地实测 17 组 100% 无损）+ SHA-256 校验版本回退 |
| 导出合规与异常/契约兜底 | 缺字体乱码、无渲染器静默失败或遗漏 `output_contract` 字段 | 6 级 PDF/PNG 导出 + `fc-list` 字体回退 + 14 项分层 QA（11/11 缺陷拦截 + 0 误报降级）+ 零 `null` 契约校验 |

### 2. 本地 9 大测试套件实跑与 PNG 视觉复核结果（全部 0 失败通过）
1. **Suite 1（从零新建混合生物通路 + CSV 数据绑定双子图 `(a)(b)` + 改表同步重绘 + 真实 PNG 复核）**：输入 2 页合成 AMPK–mTORC1 自噬调控论文 PDF 与 `autophagy_flux.csv`，成功输出含 3 层亚细胞分区、4 处抑制 T 型末端、外侧虚线反馈回路的机制子图 `(a)` 与带误差棒的分组柱状图 `(b)`；真实导出矢量 PDF 与 300 DPI PNG 经人工视觉复核确认零遮挡、零溢框、图例与柱组 1:1 对应，QA **0 Hard Blocker / 0 Warning**，`self_check.py` `PASS`；随后向 CSV 新增第 3 组指标（`Lysosome Index`）并修改数值重跑 Round 2，SVG 柱组、图例项与 `data_source_sha256` 自动完成 1:1 同步更新。
2. **Suite 2（非破坏性外科手术编辑 + 零连带损伤证明 + SHA-256 安全回退 + 前后 PNG 复核）**：在预置 4 处典型缺陷（旧模块名、极性错误箭头、缺失反馈回路、重叠标注）的催化架构草图 SVG 上，预检准确推荐 `edit` 模式并捕获文本重叠；Round 1 经 6 项原子编辑修复后 **0 Hard Blocker**，`svg_diff.json` 证明 **17 个无关语义组 100% 规范 XML 无损保留**（`untouched_groups_preserved: true`、`collateral_damage: false`），视觉复核确认修订后反馈回路沿外侧顶部走廊绕行不穿分区标题、红 T 型抑制末端清晰；Round 2 切换色盲色板后执行 `--rollback-to v1_edit` 实现字节级 SHA-256 完全一致恢复。
3. **Suite 3（中文 CJK 催化机理与多系列折线图双子图 + 真实 PNG 复核）**：从中文 Markdown 方案与中文表头 CSV 生成双子图（含酶促圆环 `-o`、疏水界面抑制 T 型末端 `-|` 与 0–100% 刻度多系列折线图），视觉复核确认中文字形清晰、零溢框、图例标记形状与折线严格对应，QA **0 Hard Blocker**。
4. **Suite 4（11 类负向缺陷注入拦截验证）**：向 QA 引擎注入 11 类典型硬错误（损坏 XML、纯位图 SVG、模板占位符残留、抑制画成激活极性错配、幽灵 `Fig. 99` 引用、`nM->mM` 单位错配、`94.52%->95%` 随手取整、图例与数据列不匹配、节点严重重叠、文字严重溢框、编辑连带损伤），**11/11 全部精准拦截为 `hard_blocker`**。
5. **Suite 5（边界异常与诚实降级回归）**：加密 PDF、损坏截断 PDF、纯图像扫描 PDF、损坏输入 SVG 及无本地渲染器（`--simulate-no-renderer`）全部零未捕获异常，诚实输出有效 `.svg`、`render_status: "renderer_unavailable"` 与 `status: "partial"`。
6. **Suite 6（Harbor v2 工程加固专项）**：实测验证 14 项自定义 `output_contract` 字段缺失时精准打印 `[CONTRACT_GAP]`、注入 `--extra-result-fields` 后全部零 `null` 且 `self_check.py` `PASS`；验证宽容简写 JSON（`entities`/`relations`/`compartments`/`activates`/`inhibits`）无缝规范化；验证仅触发轻量 `small_print_font` 建议警告时仍保持 `status: "completed"` 与退出码 `0`，杜绝自伤降级。
7. **Suite 7（Path B `--audit-existing` 逃生通道 + 零误报质检压力测试）**：针对含嵌套 `<g transform="translate">`、多行 `<tspan>`、生物术语（`ectodomain`/`cytodomain`）、等价单位变体（`ug/mL`≈`μg/mL`、`℃`≈`°C`、`2.5x`≈`2.5-fold`）、跨量纲同数值（`2 h` vs `2 mM`）、子图引用（`Fig. 3a` 匹配 `Figure 3`）及基准 `100%` 的自定义手绘 SVG，执行 `--audit-existing --starting-svg` 完整走通矢量导出、14 项 QA、SHA-256 Diff、图级金标准与零 `null` 契约装配，**0 误报 Hard Blocker**，`self_check.py` `PASS`。
8. **Suite 8（v3 误报校准、规范 XML Diff 与边界布局回归）**：实测验证 `casual_rounding_drift` 仅触发建议警告且保持 `status: "completed"`、小图标/圆节点（`< 65px`）文本不误报硬阻断、属性重排与缩进空白重序列化下的规范 XML SHA-256 零连带损伤（`collateral_damage: false`）、自动加载 `/app/work/extra_contract_fields.json` 实现零 `null` 契约、`Fig. S1`/`Extended Data Fig. 2`/`Table S1`/`Scheme 1`/`Panel A` 引用正常通过、编辑模式骨架 `edit_operations: []` 零占位符泄漏，以及空分区/单节点/自环边安全无崩溃渲染。
9. **Suite 9（v4 BioRender 级生物亚细胞室 + PTM 徽章 + CSV 图表双子图视觉复核）**：构建含 `extracellular`、`membrane_bilayer`（磷脂双分子层亲水头/疏水尾）、`cytoplasm`、`mitochondrion`（双膜与嵴内褶）与 `nucleus`（双层核膜核孔）亚细胞分区、节点 PTM 徽章（`+P Thr172`、`+P Ser555`、`Ub`）及 CSV 绑定分组柱图的生物机制双子图，**0 Hard Blocker / 0 Warning**，`status: "completed"`，`self_check.py` `PASS`，经真实导出 PNG 人工看图复核确认亚细胞结构、PTM 徽章、红色 T 型抑制末端与图例均清晰无遮挡。
