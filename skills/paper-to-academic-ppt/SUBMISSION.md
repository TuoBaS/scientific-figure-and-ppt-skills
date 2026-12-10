# 作品说明：论文转学术 PPT Skill（`paper-to-academic-ppt`）

- **赛题 ID**：`ppt-c7b80f0d`（论文转学术 PPT：学术汇报：组织页面，也保留证据映射）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/paper-to-academic-ppt

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

科研人员准备组会汇报、顶会短讲（5–15 分钟）或学术答辩时，真正的难点并不是“把论文复制进幻灯片”，而是**从连续档案叙述到页级离散论证的结构重写**：

1. **段落切片导致主线失焦**：按论文小节顺序贴入文本框，听众看不到“问题—缺口—方法—定量证据—适用边界”的论证骨架。
2. **事实、图表编号与单位错位**：搬运过程中极易出现不存在的编号（如 `Fig. 99`）、数字抄错（`94.5%` → `95.4%`）、物理单位量级写错（`3.2 ms` → `3.2 s`）、把原理示意图当成实验数据展示，或将前人基线结果当成本研究贡献。
3. **模板破坏与跨机崩版**：覆盖单位/会议模板的深色页眉、角标 Logo 与机构页脚；长句溢出或被缩成极小字号；图片拉变形；Windows 字体在 Linux/LibreOffice 导出 PDF 时缺失导致排版漂移。
4. **讲稿与复核链条缺失**：演讲备注缺失或机械复读页面要点，缺乏“每页主张 → 论文图/表/章节/页码”的证据映射表与页级金标准复核记录，合作者与评审无法快速核验。

本作品严格聚焦“论文主线重构 → 模板约束内原生可编辑排版 → 页级证据映射与页级金标准 → 导出渲染与闭环质检”这条真实科研交付链路，不替代论文精读结论生成、原始科研绘图美学重绘或英文润色，边界清晰且高复用。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

本作品采用**“单黄金主路径：预检脚手架 + 声明式叙事中间层（`deck_plan.json`）+ 一键原生编译与 10 项闭环质检工具链”**架构，将 Agent 擅长的论文理解与叙事提炼，与 Python 工具链擅长的模板继承、视觉层级、双语字体解析、图表语义标注和程序化事实核验 cleanly 解耦。

### 1. 核心组件
- `SKILL.md`（精简高信噪比，`< 8.0 KB`，严格双引号 YAML 元数据）：以 **Mode A（3 步单黄金链路）** 为首选主路径（预检+`pptx_inventory`+自动骨架+抽图 → 填写经核验的 `deck_plan.json` → 一键 `run_pipeline.py` 构建/渲染/质检/装配 `result.json` + 强制 2 轮视觉自检闭环），并在极少数需保留复杂既有 XML 的场景提供精简的 **Mode B/C（`deck_kit.py` + `--audit-existing`）** 外科手术式保真路径。
- `scripts/inspect_paper_and_template.py`：一键预检原论文 PDF（支持 100 页全量文本提取；`pymupdf` → `pdfplumber` → `pypdf` → `pdftotext` 多级回退；识别加密/损坏/纯扫描 PDF 并可选触发 `tesseract` OCR）、`.pptx`/`.potx` 模板与起始稿完整 `pptx_inventory`（母版、主题、版式占位符 `bbox_in`、已有页 `shape_id`/表格/图表/备注）以及配套表格数据（CSV/TSV/JSON/XLSX 统计摘要），并默认输出无 `TODO` 脏占位符的 `draft_deck_plan.json` 骨架。
- `scripts/deck_kit.py`：精简可复用的 Python 助手套件，提供 `.potx`/`.pptx` 安全加载器 `load_presentation_safe`、KPI 指标条、Okabe-Ito 出版级原生矢量图表、结论横幅、非复读备注、样式无损原位修改 `surgical_update_slide_text` 及溯源记录器 `DeckProvenanceRecorder`。
- `scripts/extract_figures.py`：支持**基于图注几何自动定位裁剪**与**显式 `bbox_norm`/内嵌 `xref` 精准提取**，自动白边裁切并打上 `asset_kind`（`experimental_plot` / `schematic_diagram` / `table_image` / `equation_image` / `microscopy_or_photo`）和 `attribution`（`this_paper` / `prior_work` / `adapted_from_prior_work`）语义标签。
- `scripts/build_academic_deck.py`：支持 **`create`（`.pptx`/`.potx` 模板新建）** 与 **`edit`（起始稿外科手术式修复与适配）** 双模式及宽容 JSON 规范化：
  - **模板深度保护**：原生支持 `.potx` 内容类型内存归一化，自动检测深色页眉横幅、角标 Logo 避让区、母版/版式页脚避让区与主题色系，清除未使用空占位符。
  - **出版级视觉层级与字体精密控制**：内置 11 类学术版式原型（含 2–4 张 KPI 指标卡片条、底部左侧彩条结论横幅、采用 Okabe-Ito 色盲友好配色与加粗柱顶数值标签及精细坐标刻度的原生 OOXML 矢量图表、原生表格与方法流程图）；严格按需仅在含中文字符时写入 `<a:ea>`（杜绝英文 `±` 符号异常拉宽），使用跨平台通用项目符号并保护正文 `>= 13 pt` / 表格 `>= 10.5 pt` 可读性下限。
- `scripts/render_and_audit.py` & `scripts/run_pipeline.py`：一键串联编译、页级金标准生成（`page_gold_standard.json/.md`）、隔离 profile 无头 LibreOffice PDF 导出 + `pdftoppm`/PyMuPDF 逐页 PNG 渲染、**C14N XML 母版/主题与未改动页零损核查（`master_theme_preserved_c14n`、`untouched_slides_preserved_pct`、`collateral_damage`）**、非阻断视觉工艺指标（`visual_craft_metrics`）、**10 项质检 + PDF 内嵌字体与图片一致性核查**以及 `/app/output/result.json` 契约装配。
  - 严格区分 **13 项真实事实/结构硬阻断缺陷** 与 **`HIGH_ADVISORY` 高优提示**（将备注缺失/复读及页数略少降级为显著提示供第 2 轮优化，避免合法成品被误判 `status="partial"`）；支持等价科学单位归一化、算术衍生差值/倍率核验与严格非字母边界占位词拦截。
  - 内置 40+ `output_contract` 语义别名映射，支持自动合并 `/app/work/extra_contract_fields.json` 并以 `[CONTRACT_GAP]` 显式提醒缺失键。
- 生态复用资产：`scripts/self_check.py`（零夹具一键自检）、`references/deck_plan.schema.json`、`references/evidence_map.schema.json`、`references/page_outline_and_gold_template.md`、`references/benchmark_and_eval_guide.md`、`references/slide_blueprint_guide.md`、`references/exception_playbook.md` 及明确标示为示例的 `examples/`。

### 2. 输入、输出与适用条件
- **输入**：研究论文 PDF（数字版或扫描版）、可选 `.pptx`/`.potx` 模板或已有起始稿 `starting_deck.pptx`、任务约束（听众、时长、页数上限、语言与 `case.json` 输出契约）。
- **输出**：可编辑 `.pptx`（内嵌非复读演讲备注）、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、导出 `.pdf` 与逐页 `.png` 预览、`qa_report.json`、`result.json`（含 `case_id`、`status`、`sources`、`uncertainty`、`change_records` 及全部必填契约字段）。
- **适用条件与限制**：纯 UTF-8 文本代码包，零外网依赖、零 `numpy`/`matplotlib` 硬依赖；遇加密 PDF 或无渲染器环境时不伪造内容或预览，诚实上报 `partial`/`failed` 与 `uncertainty`。

---

## 三、好效果：本地可控对照消融与回归验证

> **诚实声明**：官方 Harbor 三案例正式对比分数由评测平台统一生成，本说明**不编造任何官方基准分数**。以下对照表与回归记录均来自本地构造的可复现合成测试套件（含 5 页电催化论文、生物动力学短文、会议模板、深色页眉+Logo+8pt 页脚机构模板、极简空白模板、含缺陷起始稿及加密/损坏/纯扫描 PDF 夹具）。

### 1. 本地可控消融对照（原始 `python-pptx` 基线方案 vs. `paper-to-academic-ppt` Skill）

| 验证维度（本地合成基准） | 原始 `python-pptx` 基线流程 | 本 Skill 完整工具链（v5） |
|---|---|---|
| **端到端交互命令步数** | 需手写多段解析/排版/导出/校验脚本，易反复返工 | 固定 3 步单黄金链路（预检自动出骨架 → 填计划 → 1 条 `run_pipeline.py`） |
| **原生可编辑率与模板兼容** | 易残留 `Click to add text`，深色页眉/Logo 易冲突，8pt 页脚易误判 | 7/7 原生可编辑，深色页眉自动反白、Logo/页脚零遮挡、机构 8pt 页脚零误报 |
| **幻觉编号与单位量级拦截** | 无自动核验，易遗漏 `Fig. 99` 或 `3.2 s vs 3.2 ms` | 100% 阻断 `Fig. 99` 与 `unit_mismatch`，同时正确放行 `degC`/`ug/mL`/`+6.3 pp`/`4.1x` |
| **示意图与实验数据区分** | 图注与页面混写，易把架构示意图当实验结果 | 自动分类并渲染 `[Schematic]` / `[Experimental Data]` / `[Prior Work]` 徽标并质检 |
| **演讲备注与页级金标准** | 备注易缺失或复读要点，无页级金标准 | 结构化三段式备注 + 词面复读拦截 + 自动生成 `page_gold_standard.json/.md` |
| **输出契约与异常兜底** | 自定义契约键易缺漏，加密/扫描 PDF 易抛异常中断 | 40+ 别名映射 + `extra_contract_fields.json` + `[CONTRACT_GAP]`；全异常零崩溃诚实降级 |

### 2. 本地 8 组回归测试全部通过记录
- **Test 1（Create 模式一键 `run_pipeline.py` + 真实 PowerPoint 渲染复核）**：自动生成 `draft_deck_plan.json` 并构建 7 页学术汇报（双栏对比、原理示意图、实验曲线、4 KPI 卡片+原生定量表、Okabe-Ito 配色原生 OOXML 柱状图、结论与局限），`7/7` 原生可编辑、`100%` 证据覆盖、`6/6` 图表引用一致、`82/82 (100%)` 定量与衍生差值核验通过、PDF 图片一致性通过、21 个必填契约字段 `0` 个 `null`、`0` Hard Blocker。
- **Test 2（Edit 模式起始稿外科修复）**：预检自动检出 4 类缺陷，`edit` 模式输出 8 条 `change_records` 并 0 Blocker 通过，且验证未改动原稿页不被误阻断。
- **Test 3（缺陷注入与边界异常套件）**：100% 拦截 `phantom_figure_or_table_citation`、`unit_mismatch`（`3.2 s` vs `3.2 ms`）、`copy_pasted_speaker_notes`、`page_out_of_pdf_range`、`exceeds_max_slides` 与溢出风险；空白模板、加密/损坏/扫描 PDF、中文 CJK 汇报全部 0 Blocker 通过。
- **Test 4（深色页眉 + 角标 Logo + 8pt 机构页脚模板 + 宽容简写 + 自定义契约）**：正确反白标题并避让 Logo，8pt 页脚不误降级，`[CONTRACT_GAP]` 告警与 `extra_contract_fields.json` 补齐精准生效，返回 `status="completed"`。
- **Test 5（独立 `scripts/self_check.py`）**：零外部夹具一键自检通过。
- **Test 6（科技术语/等价单位/衍生指标与兼容模式回归）**：`ectodomain`/`cytodomain`/`methodological` 零误报，真实 `TODO` 占位符 100% 阻断；`37 degC`、`12.5 ug/mL`、`4.2 uM`、`94.5 percent`、`+6.3 pp`、`4.1x` 与无 `pHYs` 元数据高清 PNG 全部零误报通过。
- **Test A & B（v5 `.potx` 模板新建 + `deck_kit.py` 外科手术编辑 + 真实 PowerPoint 渲染与 C14N 零损验证）**：真实 `.potx` 主办方模板通过 `load_presentation_safe` 零错加载，生成含 Okabe-Ito 原生矢量图表（加粗柱顶数值+清晰刻度）、KPI 卡片、结论横幅与真实 `±` 符号的学术汇报，`master_theme_preserved_c14n=True`、`hard_blocker_count=0`、`status="completed"`；`deck_kit.py` 外科手术编辑起始稿并经 `--audit-existing --starting-deck` 核验，`master_theme_preserved_c14n=True`、`untouched_slides_preserved_pct=100.0%`、`collateral_damage=False`，真实导出 PNG 视觉复核零重叠、零乱码。
