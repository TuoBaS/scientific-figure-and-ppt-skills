# 作品说明：论文转学术 PPT Skill（`paper-to-academic-ppt`）

- **赛题 ID**：`ppt-c7b80f0d`（论文转学术 PPT：学术汇报：组织页面，也保留证据映射）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/paper-to-academic-ppt

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

科研人员准备组会报告、顶会短讲（5–15 分钟）或答辩演示时，面对的核心难点并不是“把论文复制进 PPT”，而是**从连续叙事到页级离散论证的结构重写**：

1. **段落搬运导致主线失焦**：直接按论文小节切片贴入文本框，听众看不到“问题—缺口—方法—证据—局限”的推进逻辑。
2. **事实与图表引用错位**：搬运过程中极易出现编号错乱（如引用不存在的 `Fig. 99`）、数值或单位改写（如 `94.5%` 写成 `95.4%`、`3.2 ms` 错成 `3.2 s`）、将原理示意图当成实验数据展示，或把前人基线结果当成本研究贡献。
3. **模板破坏与跨机崩版**：覆盖单位/会议模板的母版、深色标题横幅、角标 Logo 与页脚；长句塞进窄框溢出或被缩成无法阅读的小字号；图片拉变形；Windows 字体在 Linux/LibreOffice 导出 PDF 时缺失导致排版整体漂移。
4. **讲稿备注形同虚设与难以复核**：备注缺失或机械复读页面要点，且成品缺乏“每页结论 → 论文图/表/章节/页码”的证据回溯链与页级金标准复核记录，评审和合作者难以核对。

本课题聚焦“论文主线重构 → 模板约束内原生可编辑排版 → 页级证据映射与页级金标准 → 导出渲染与闭环质检”这条真实科研交付链路，不替代论文精读结论生成、科研绘图美学重绘或英文润色，边界清晰、直接服务高频科研汇报场景。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

本作品采用**“预检脚手架 + 声明式叙事中间层（`deck_plan.json`）+ 一键原生编译与 10 项闭环质检工具链”**的设计，将 Agent 擅长的论文理解与叙事提炼，与 Python 脚本擅长的模板继承、视觉层级、双语字体解析、图表语义标注和程序化事实核验 cleanly 解耦。

### 1. 核心组件
- `SKILL.md`：精简高信噪比的 **3 步标准执行环**（预检+自动骨架+抽图 → 填写经核验的叙事与证据 → 一键 `run_pipeline.py` 构建/渲染/质检/装配 `result.json`），明确零 `null` 契约字段自检规则，最大化 DeepSeek Harness 轮次与时间利用率。
- `scripts/inspect_paper_and_template.py`：一键预检原论文 PDF（`pymupdf` → `pdfplumber` → `pypdf` → `pdftotext` 多级回退；自动识别加密 PDF、损坏 PDF、扫描低文本 PDF 并可选触发 `tesseract` OCR；生成页码索引文本、章节结构、图表目录与数值+单位索引）、目标 `.pptx` 模板（母版/版式/占位符/主题色/字体与 `fc-list` 兼容性）以及已有起始稿 `starting_deck`（自动诊断幻觉图表引用、数值偏差、缺失/复读备注），并默认自动输出预填好的 `draft_deck_plan.json` 骨架，大幅减少 Agent 样板 JSON 编写负担。
- `scripts/extract_figures.py`：支持**基于图注几何自动定位裁剪**与**显式 `bbox_norm`/内嵌 `xref` 精准提取**，自动白边裁切并打上 `asset_kind`（`experimental_plot` / `schematic_diagram` / `table_image` / `equation_image` / `microscopy_or_photo`）和 `attribution`（`this_paper` / `prior_work` / `adapted_from_prior_work`）语义标签。
- `scripts/build_academic_deck.py`：支持 **`create`（基于模板新建）** 与 **`edit`（对已有起始稿外科手术式修复与适配）** 双模式，并内置宽容 JSON 规范化层（自动兼容常见 LLM 字段别名与简写）：
  - **模板深度兼容**：自动识别单位/会议模板的深色页眉横幅（自动切换白字并跳过冗余分割线）、角标 Logo 避让区、母版/版式页脚避让区与主题色系，清除未使用的空白占位符。
  - **出版级视觉层级**：内置 11 类学术版式原型（封面、要点主张、双栏对比、左图右文/右图左文带左侧锚定卡片、双图并列、宽图上下、原生可编辑表格、原生数据绑定 OOXML 柱状/条形/折线图、原生可编辑方法流程图、结论与局限对照），支持章节眉标（Eyebrow）、双色细分割线、2–4 张关键指标 KPI 卡片条以及底部左侧彩条结论横幅。
  - **双语排版与可读性保障**：显式写入 `<a:latin>` + `<a:ea>` 双槽字体 XML，配合 `fc-list` 度量兼容替换与 CJK/Latin 字符宽度建模，保护正文 `>= 13 pt`、表格 `>= 10.5 pt` 可读性下限并锁定图片纵横比。
- `scripts/render_and_audit.py` & `scripts/run_pipeline.py`：一键串联编译、页级金标准生成（`page_gold_standard.json/.md`）、隔离 profile 无头 LibreOffice PDF 导出 + `pdftoppm`/PyMuPDF 逐页 PNG 渲染、**10 项质检 + PDF 内嵌字体与图片一致性核查**以及 `/app/output/result.json` 契约装配；同时提供 **Path B（`--audit-existing`）逃生通道**，支持对直接用 `python-pptx` 精修的定制演示文稿执行完整渲染、质检、金标准与契约封装。
  - 严格区分**硬性阻断缺陷（Hard Blockers）**与非阻断提示（Warnings/Info）：豁免机构模板 8pt 页脚与装饰元素；占位符检测采用严格词边界（不误伤 `ectodomain`、`methodological` 等科技术语）；支持等价科学单位归一化（如 `ug/mL == μg/mL`、`degC == °C`、`percent == %`）与可算术核验的衍生差值/倍率（如 `+6.3 pp`、`4.1x`），同时严格拦截真实量级错误（如 `3.2 s` vs `3.2 ms`）。
  - 内置 40+ `output_contract` 语义别名映射，支持 `--extra-result-fields` 合并自定义字段，并在缺失必填键时打印 `[CONTRACT_GAP]` 明确提示。
- `scripts/self_check.py`、`references/` 与 `examples/`：提供零外部夹具一键自检脚本、`deck_plan.schema.json`、`evidence_map.schema.json`、可复用的《页级大纲、证据映射与金标准模板》、叙事蓝图指南、异常恢复手册及标明为示例的最小可运行范例。

### 2. 输入、输出与适用条件
- **输入**：研究论文 PDF（数字版或扫描版）、可选 `.pptx` 模板或已有起始演示文稿 `starting_deck.pptx`、任务约束（听众、时长、页数范围、语言及 `case.json` 输出契约）。
- **输出**：可编辑 `.pptx`（内嵌结构化演讲备注）、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、渲染导出 `.pdf` 与逐页 `.png` 预览、`qa_report.json`、`result.json`（含 `case_id`、`status`、`sources`、`uncertainty`、`change_records` 及全部契约字段）。
- **适用条件与边界**：纯文本 UTF-8 代码包，零外网依赖，零 `numpy`/`matplotlib` 硬依赖；遇加密 PDF 或无渲染器环境时不伪造内容或预览，诚实输出受限状态与原因。

---

## 三、好效果：本地可控验证与能力对照

> **诚实声明**：官方 Harbor 三案例正式对比分数由平台统一评测生成，本说明**不编造任何官方基准分数**，以下仅报告我们在本地可控合成科研论文及多类真实模板/异常夹具上的可复现自测结果。

### 1. 与基础 Agent（无 Skill 自由编写脚本）的核心能力对照
| 考察痛点 | 基础 Agent 常见失败模式 | 加载本 Skill 后的工程保障 |
|---|---|---|
| 叙事结构与视觉层级 | 逐节抄写长段、页面留白失衡或纯白单调 | 自动骨架 + 11 类学术版式 + Eyebrow/KPI 指标卡/底部结论条/原生 OOXML 图表 |
| 图表引用与语义区分 | 出现不存在编号或把示意图当实验数据 | 先建论文图表真值目录，渲染 `[Schematic]` / `[Experimental Data]` 标签，拦截幻觉编号 |
| 数值与单位保真 | 抄写改写精度或漏改单位（如 `ms -> s`） | 整词单位边界比对 PDF 原文，精准拦截 `unit_mismatch` 硬缺陷 |
| 机构模板与起始稿适配 | 覆盖深色页眉/Logo、残留占位符或 8pt 页脚误报错 | 自动识别深色页眉与 Logo 避让区、支持 `edit` 模式与 `change_records`、豁免机构页脚 |
| 页级可核验与契约交付 | 缺少页级金标准、自定义契约键静默输出 `null` | 自动产出 `page_gold_standard.json/.md`、40+ 契约别名映射与 `[CONTRACT_GAP]` 显式告警 |
| 异常与渲染兜底 | 遇加密/扫描 PDF、少占位符模板或无 LibreOffice 崩溃 | 全链路多级回退 + PDF 内嵌字体/图片一致性检查 + 诚实上报 `partial/failed` |

### 2. 本地端到端、模板兼容与异常回归测试记录
在本地测试夹具上执行全流程回归测试（`create` 模式、`edit` 模式、中文 CJK 模式、大学深色页眉+Logo+8pt 页脚模板、宽容简写 JSON、自定义 `output_contract`、真实 PowerPoint PDF/PNG 导出视觉复核及 8 类异常注入测试），全部通过：
- **Test 1（Create 模式一键 `run_pipeline.py` + 真实 PowerPoint 渲染复核）**：自动生成 `draft_deck_plan.json` 骨架并编译 7 页学术汇报（覆盖双栏对比、原理示意图、实验曲线、KPI 卡片+原生定量表、原生 OOXML 消融柱状图、结论与局限），100% 原生可编辑（7/7）、100% 证据映射（6/6）、100% 页级金标准通过、图表引用 6/6、真实导出 PDF 图片一致性通过且 **0 Hard Blocker / 0 Error**，21 个必填 `output_contract` 字段 **0 个 `null`**。
- **Test 2（Edit 模式起始稿修复）**：预检检出起始稿全部 4 类缺陷（幻觉 `Fig. 99`、错误数值 `95.4%`/`4.8 ms`、复读备注、缺失备注），经 `edit` 模式修复输出 8 条 `change_records`，复检 0 Blocker 通过。
- **Test 3（缺陷注入与边界异常套件）**：100% 精准拦截 `phantom_figure_or_table_citation`、`unit_mismatch`（`3.2 s` vs `3.2 ms`）、`copy_pasted_speaker_notes`、`page_out_of_pdf_range`、`exceeds_max_slides` 与溢出告警；仅含空白版式的极简模板、加密/损坏/纯扫描 PDF、中文 CJK 学术汇报均 0 Blocker 通过。
- **Test 4（大学深色页眉 + 角标 Logo + 8pt 机构页脚模板 + 宽容简写 + 自定义契约）**：正确识别深色页眉自动反白标题并避让角标 Logo，8pt 机构页脚未触发误判，准确告警 `[CONTRACT_GAP]` 并在注入 `extra_contract_fields.json` 后清零，最终输出 `status="completed"`、0 Blocker。
- **Test 5（独立 `scripts/self_check.py`）**：零外部夹具一键自检通过。
- **Test 6（Path B `--audit-existing` + 科学术语/等价单位/衍生差值精密回归）**：直接用 `python-pptx` 编辑含 `ectodomain` / `cytodomain` / `methodological`、等价单位（`degC` vs `°C`、`ug/mL` vs `μg/mL`、`percent` vs `%`）与衍生差值（`+6.3 pp`）的定制演示文稿，经 `--audit-existing` 完整产出 PDF/PNG 预览、`page_gold_standard.json/.md`、`evidence_map.json`、`qa_report.json` 与零 `null` 的 `result.json`（`status="completed"`，0 Blocker，0 误报），同时对真实 `TODO` 占位词与 `3.2 s vs 3.2 ms` 量级错位保持 100% 精准拦截。
