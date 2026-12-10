# 作品说明：按听众与时长组织学术汇报的 Skill（`academic-talk-organizer`）

- **赛题 ID**：`challenge-20870c35`（学术汇报内容组织：按听众与时长组织学术汇报的 Skill）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer（已同步写入提交目录根路径 `GITHUB_URL.txt` 第一行，无需登录即可直接访问）

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

学术汇报从来不是把论文从 Abstract 到 Conclusion 线性压缩成 PPT。面对同一份科研材料，**5 分钟跨学科快讲**、**6 分钟课题组内部组会**、**12 分钟学术顶会口头报告**与**15–25 分钟学位答辩/基金评审**，在报告目标、背景铺垫比例、术语解释深度、主副页内容取舍、模板母版继承以及追问防御压力上截然不同。

基础 Agent 在处理这类任务时，反复暴露出 6 类高频硬伤：
1. **千篇一律的目录搬运**：无视听众先验知识与时间预算，直接按论文小节平铺，导致 5 分钟快讲堆满文献综述与推导、答辩报告却缺少局限边界与消融对照。
2. **页数、讲稿语速与汇报时长严重脱节**：页面塞满大段文字或讲稿超长超时，缺乏面向中英文双语语速的逐页时间预算与节奏把控。
3. **内容取舍黑盒、难以独立复核**：哪些图表留在主舞台、哪些下沉至答问备用页、哪些被删减及为何删减没有留痕，评审或合作者无法复核取舍逻辑。
4. **论断越界与事实漂移**：把原理示意图误标为实验数据、把初步/单体系结果拔高为“彻底证明/普遍最优”，或在搬运中篡改精度、物理单位（如 `3.2 ms -> 3.2 s`）或编造不存在的 `Fig. 99`。
5. **术语失配、备注无效与图表低质**：面向跨学科或评审听众堆砌未解释缩略语；演讲备注缺失或机械复读页面要点；直接粘贴低清截图或标签遮挡曲线的粗糙图表。
6. **答问零准备与破坏主办方母版/既有文稿**：讲到致谢戛然而止，缺乏备用页与口径一致的 4 维 Q&A 防御；或在主办方定制模板/已有初稿场景中另起炉灶，破坏母版/主题 XML、误改未涉及页面或残留 `"Click to add text"` 占位符。

本作品严格聚焦赛题边界——**从已有科研材料（PDF / Markdown 研究笔记 / CSV 数据表 / 主办方定制模板 `.pptx`/`.potx` / 已有初稿 `.pptx`）到按听众与时长组织的可讲页面、可复核取舍账本、证据映射、答问防御体系与渲染质检的完整交付**；精准命中赛题三大核心判据：**论断可溯源、叙事合听众与时长、取舍与改稿过程可独立复核**。

---

## 二、好作品：双引擎三模式架构、五大突破闭环与交付契约

本作品采用**“Turn-1 深度预检与母版取证 + 三模式路由（Mode A 声明式 / Mode B 可组合 `deck_kit.py` 定制母版 / Mode C 既有文稿外科手术式改稿）+ 12 项闭环质检与 XML C14N 保真校验”**架构，将 Agent 的科学理解与叙事规划能力，与 Python 工具链的定量节奏计算、原生矢量图表、母版/未改页保真核验和证据审计彻底解耦，完整打通赛题提出的全部五个突破方向（报告目标、听众、叙事顺序、重点信息与证据强度、问答准备）：

### 1. 核心文件与工具链（9 个模块化脚本，零 NumPy 硬依赖）
- `SKILL.md`：精简高密度（`< 8.5 KB`）的 **三模式路由协议 + 强制双轮自检闭环（Pass 1 早期可运行构建 + 视觉审图与指标体检 → Pass 2 精修复验）**，根据 `/input` 实际资产在 Mode A / Mode B / Mode C 间精准路由。
- `scripts/inspect_materials.py`：一键预检多种真实科研输入（PDF 稳定抽取前 100 页带页码索引文本 + 最多 40 页视觉定位图 + 扫描 PDF 可选 OCR + Markdown/纯文本 + **CSV/TSV/JSON 数据表统计与数值索引** + **深度 `.pptx`/`.potx` 模板与初稿取证清单 `pptx_inventory`**，完整列出全部 Slide Master、Theme 配色/字体、Layout 占位符坐标及已有每页 Shape ID/文本/表格/图表/备注，并自动给出 `recommended_workflow` 与 `--emit-skeleton` 预填充骨架）。
- `scripts/deck_kit.py`（**Mode B / Mode C 可组合核心套件**）：提供出版级原生可编辑组件，供 Agent 直接在主办方真实母版模板或既有初稿上安全构建与外科修改：
  - `load_template_or_deck`（兼容 `.pptx`/`.potx` 且 100% 保留 Slide Master 与 Theme XML）、`inspect_slide_layouts`、`clean_empty_placeholders`；
  - `add_kpi_strip`（2–4 栏 *Nature* 风格白底色条量化 KPI 卡）、`add_evidence_badge_and_timing`（累计时间窗 + 证据强度角标 + 醒目琥珀色 `BACKUP B# — Q&A DEFENSE` 标识）、`add_takeaway_banner`、`add_source_footer`；
  - `add_native_or_hq_chart`：**默认生成 100% 原生可编辑 `python-pptx` 矢量图表**（Okabe-Ito 色盲友好色板、单柱高亮、清晰数值坐标轴刻度与网格线、柱顶数据标签、零 NumPy 依赖），同时支持可选 300-DPI 防重叠 Matplotlib 绘图并自动无痛回退；
  - `surgical_update_slide_text` & `set_speaker_notes`：保留既有段落/Run 格式与未改动页面，逐条写入 `change_records`；
  - `TalkPlanRecorder`：一键导出 `talk_plan.json`、`page_evidence_map.json`、`content_triage.json`、`qa_defense_pack.json` 与 `change_records.json`，无缝对接 `run_pipeline.py --audit-existing`。
- `scripts/common_utils.py`：纯 Python 3 标准库核心引擎，内置 6 类学术听众节奏配置矩阵、中英文混合语速计时器（EN `135 wpm` / ZH `205 chars/min` + 图表停顿补偿）、领域缩略语提取器、泛化标题与过度宣称检测器、整词数值+等价单位归一化与原文可推导差值校验引擎（`ug/mL <-> μg/mL`、`degC <-> °C`、`4.2 倍 <-> 4.2x`、`24.0% <-> 24%` 等价映射同时严格拦截 `3.2 s` vs `3.2 ms` 量级矛盾）、宽容简写规范化器 `normalize_talk_plan` 与 `fc-list` 度量兼容字体解析器。
- `scripts/extract_figures.py`：高 DPI（`220–260 DPI`）图注引导裁剪与显式 `bbox_norm` 提取，纯 Pillow 自动裁切白边并标注 `asset_kind` 与 `attribution`。
- `scripts/plan_and_validate_talk.py`（亚秒级预编译门禁）：在编译与渲染 PPTX 前完成 9 大类汇报组织校验，覆盖 PDF、Markdown 与 `tabular_datasets` 全源数值核验。
- `scripts/build_talk_deliverables.py`：支持 **`create`** 与 **`edit`** 双模式，内置 **13 类原生可编辑 OOXML 学术版式**（新增原生矢量 `chart` 版式并在 `figure_right`/`figure_left`/`figure_top`/`qa_backup_card` 支持声明式矢量图表、KPI 指标条、备份徽标、按需双槽 `<a:latin>`+`<a:ea>` 排版消除英文 `±` 字体回退瑕疵），同步产出 `evidence_map.json/.md`、`page_evidence_map.json`、`content_triage.json`、`qa_defense_pack.json`、`page_gold_standard.json/.md`、`talk_organization.md`、`cut_keep_rationale.md`、`speaker_script.md` 与 `qa_prep.md`。
- `scripts/render_and_audit.py`：隔离临时 profile 调用无头 LibreOffice 导出 `.pdf`/`.png` 预览，执行 **12 项自动化质检 + 导出 PDF 嵌字/图片一致性校验 + XML C14N 母版与主题保真验证（`master_theme_preserved`）+ Mode C 未改动页面零附带损伤校验（`untouched_slides_preserved_pct`、`collateral_damage`）**，并输出非阻塞的 **`visual_craft_metrics`**（断言型标题率、备注非复读率、时长拟合度、备用页 Q&A 覆盖率、原生图表数、母版保真度与未改页完整率）；严格区分真实硬阻塞项与建议性告警，支持自动合并 `/app/work/extra_contract_fields.json` 与 `[CONTRACT_GAP]` 显式告警。
- `scripts/run_pipeline.py` 与 `scripts/self_check.py`：1 命令编排 Mode A（`--spec`/`--plan`）与 Mode B/C（`--audit-existing [--template] [--starting-pptx]`，自动加载 `TalkPlanRecorder` JSON 产物），配合零外部依赖的独立交付复核工具 `self_check.py`。
- `references/` 与 `examples/`：提供 Draft-2020-12 JSON Schema、听众×时长手册、叙事与版式规范、可复用页级金标准模板、**6 场景三模式测评与能力边界指南（`benchmark_and_eval_guide.md`）**、异常处理手册及显式标注为示例的最小可运行范例。

### 2. 输入、输出与适用边界
- **输入**：研究论文 PDF（数字版/扫描版）、Markdown/纯文本研究笔记、CSV/TSV/JSON 数据表、可选主办方 `.pptx`/`.potx` 定制模板或已有初稿 `starting_deck.pptx`、任务约束（`case.json` / `task.md`）。
- **输出**：原生可编辑 `.pptx`（含原生矢量图表、主报告页 + 可选 Q&A 备用页 + 内嵌结构化演讲备注）、`evidence_map.json/.md`、`page_evidence_map.json`、`content_triage.json`、`qa_defense_pack.json`、`page_gold_standard.json/.md`、`talk_organization.md`、`cut_keep_rationale.md`、`speaker_script.md`、`qa_prep.md`、渲染导出 `.pdf` 与逐页 `.png` 预览、`qa_report.json`（含 `visual_craft_metrics`、`master_theme_c14n_audit`、`untouched_slides_audit`）、`result.json`。
- **边界与依赖**：全包 23 个纯 UTF-8 文本文件（含 `GITHUB_URL.txt`），零外网调用、零 NumPy 硬依赖；遇加密/损坏 PDF、缺失约束、矛盾约束或无 LibreOffice 环境均优雅降级并诚实披露 `uncertainty`。

---

## 三、好效果：本地可控验证、三模式对照与视觉审图记录

> **诚实声明**：官方 Harbor 基准与基础 Agent 的正式对照得分由平台评测环境独立运行生成，本文**绝不编造任何官方基准分数**。以下仅报告我们在本地构建的可复现测试夹具（5 页合成电催化筛选论文 PDF、CSV 基准表、双语 Markdown 笔记、主办方定制主题母版模板、4:3 极简占位符模板、超载缺陷 9 页初稿、4 页外科改稿初稿及异常 PDF 集）上的实测结果与真实渲染 PNG 人工视觉审查结论。

### 1. 加载本 Skill 相比基础 Agent 的核心可验证增益
| 维度 | 基础 Agent 常见短板 | 加载 `academic-talk-organizer` 后的确定性保障 |
|---|---|---|
| 听众与时长适配 | 5 分钟快讲与 15 分钟答辩结构雷同 | 6 听众×4 时长节拍矩阵 + 双语语速计时门禁 + `visual_craft_metrics` 量化体检 |
| 定制母版与改稿保真 | 另起炉灶破坏主办方母版，或误改未涉及页面 | Turn-1 `pptx_inventory` + Mode B `deck_kit.py` + Mode C 外科编辑 + **XML C14N 母版保真 & 零附带损伤审计** |
| 图表与视觉工艺 | 粗糙截图、标签遮挡曲线、无坐标轴刻度 | **原生可编辑 `python-pptx` 矢量图表**（Okabe-Ito 配色、柱顶数据标签、清晰坐标刻度）+ KPI 卡片 + 醒目备用页徽标 |
| 取舍与事实溯源 | 删减无留痕、单位漂移、示意图冒充实验 | `content_triage.json` + `cut_keep_rationale.md` + `page_evidence_map.json` + `unit_scale_mismatch` 硬拦截 |
| 问答与契约闭环 | 缺少追问预案或 `result.json` 出现 `null` 键 | 主副页分离 + 4 轴 `qa_defense_pack.json` + 自动加载 `extra_contract_fields.json` + 独立 `self_check.py` |

### 2. 本地 14 组全链路、三模式与消融验证矩阵（本地可控夹具实测，非官方榜单分数）

> 下表全部指标来自独立 `local_test/` 合成测试夹具的可复现运行记录（**14/14 组全部通过**）：

| 本地测试编号 | 验证模式 / 消融维度 | 关键可核验指标 | 结论 |
|---|---|---|---|
| **Test 0** | 最小示例端到端 + JSON Schema 校验 | Schema 0 错；QA **0 Error / 0 Warning**；语速比 `0.829`；缺渲染器诚实返回 `partial` | PASS |
| **Test 1A** | **Mode A** 5 分钟跨学科快讲 + **原生矢量柱图** + 真实 PDF/PNG | 抽图 3 张；7 页 PNG 视觉审图验证坐标刻度、柱顶数值（`86.2`/`90.4`/`94.5`/`100`）与 `±` 排版无重叠；Setup `28.6%`；**0 Error**，`completed` | PASS |
| **Test 1B** | 同论文 → 10 分钟答辩委员会（跨听众时长对照） | 主讲页数 `5 -> 9`；Evidence 占比 `23.1% -> 37.9%`；Table 1 & Fig. 3 提拔至主舞台；**0 Error** | PASS |
| **Test 2** | `edit` 模式重构 9 页超载缺陷初稿 | 预检检出 **7/7** 缺陷类；15 条 `change_records` 裁至 5 页并修复全部缺陷；复检 **0 Error** | PASS |
| **Test 3** | 中文 CJK 组会 + Markdown 研究笔记（非 PDF） | CJK 自动识别与双槽字体；`4.2 倍 <-> 4.2x` & `24.0% <-> 24%` 等价核验；**0 Error / 0 Warning** | PASS |
| **Test 4** | 14 类缺陷注入负面拦截消融 | **11/11** 硬/错误类（含 `unit_scale_mismatch`、严重超时）+ **3/3** 建议告警类 100% 精准分层捕获 | PASS |
| **Test 5** | 极端异常与降级边界套件 | 加密/损坏/扫描 PDF 安全识别；4:3 极简模板 & 2 分钟 3 页快讲 **0 Error**；缺失/矛盾约束预警 | PASS |
| **Test 6** | 模板 8.0pt 页脚零误报验证 | 注入 8pt 模板页脚 + 真实 PDF 渲染：`hard_blocker_count=0`，`status="completed"` | PASS |
| **Test 7** | 26 字段 `output_contract` + `[CONTRACT_GAP]` | 25 项映射非空；未映射键精准触发 `[CONTRACT_GAP]`；补齐后零 `null`、零告警 | PASS |
| **Test 8** | `--emit-skeleton` + 简写 JSON + 1 命令管线 + 金标准 | 骨架预填 5 页 & 4 轴 Q&A；简写 JSON 一键产出 `page_gold_standard` & `cut_keep_rationale.md`；`self_check_pass=true` | PASS |
| **Test 9** | 已有定制 `.pptx` 复核 + 推导差值与等价单位校准 | 定制 `.pptx` 字节级无覆写；合法推导差值（`+4.1 pp`/`1.5x`）& `ug/mL`/`degC` 零误报；量级错（`mg/mL`）仍拦截 | PASS |
| **Test 10** | 硬阻塞精准校准回归 | 表头单位 `12.4 ms`、`95% CI`、`2 min` Q&A、`ectodomain`、自动合并 `extra_contract_fields.json` 及未改动基线页均 `0` 硬阻塞；真量级错 `3.2 s` 仍硬阻塞 | PASS |
| **Test 11** | **Mode B** 可组合 `deck_kit.py` + 主办方定制主题母版 + CSV 数据表 | `recommended_workflow="mode_b_composable_template"`；**XML C14N `master_theme_preserved=true`**；原生矢量图 `1` 幅（5 柱 Okabe-Ito 高亮+柱顶数值）；断言标题率 `1.0`、备注非复读率 `1.0`；`hard_blocker_count=0`，`self_check_pass=true`，6 页真实 PNG 审图通过，`completed` | PASS |
| **Test 12** | **Mode C** 既有文稿外科手术式编辑 + 零附带损伤校验 | `recommended_workflow="mode_c_surgical_edit"`；仅精准修改第 2/4 页（修复 `3.2 s -> 3.2 ms`、`95.4% -> 94.5% ± 0.4%` 与过度宣称）；**XML C14N `master_theme_preserved=true`**、**未改页保真率 `100.0%`**、**`collateral_damage=false`**、6 条精准 `change_records`、`self_check_pass=true`，4 页真实 PNG 审图通过，`completed` | PASS |
