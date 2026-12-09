# 作品说明：按听众与时长组织学术汇报的 Skill（`academic-talk-organizer`）

- **赛题 ID**：`challenge-20870c35`（学术汇报内容组织：按听众与时长组织学术汇报的 Skill）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer（已同步写入提交目录根路径 `GITHUB_URL.txt` 第一行，无需登录即可直接访问）

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

学术汇报从来不是把论文从 Abstract 到 Conclusion 线性压缩成 PPT。面对同一份科研材料，**5 分钟跨学科快讲**、**6 分钟课题组内部组会**、**12 分钟学术顶会口头报告**与**15–25 分钟学位答辩/基金评审**，在报告目标、背景铺垫比例、术语解释深度、主副页内容取舍以及追问防御压力上截然不同。

基础 Agent 在处理这类任务时，反复暴露出 6 类高频硬伤：
1. **千篇一律的目录搬运**：无视听众先验知识与时间预算，直接按论文小节平铺，导致 5 分钟快讲堆满文献综述与推导、答辩报告却缺少局限边界与消融对照。
2. **页数、讲稿语速与汇报时长严重脱节**：页面塞满大段文字或讲稿超长超时，缺乏面向中英文双语语速的逐页时间预算与节奏把控。
3. **内容取舍黑盒、难以独立复核**：哪些图表留在主舞台、哪些下沉至答问备用页、哪些被删减及为何删减没有留痕，评审或合作者无法复核取舍逻辑。
4. **论断越界与事实漂移**：把原理示意图误标为实验数据、把初步/单体系结果拔高为“彻底证明/普遍最优”，或在搬运中篡改精度、物理单位（如 `3.2 ms -> 3.2 s`）或编造不存在的 `Fig. 99`。
5. **术语失配与备注无效**：面向跨学科或评审听众堆砌未解释缩略语；演讲备注缺失或机械复读页面要点。
6. **答问零准备与模板/渲染失控**：讲到致谢戛然而止，缺乏备用页与口径一致的 4 维 Q&A 防御；破坏单位模板母版/字体或残留 `"Click to add text"` 占位符。

本作品严格聚焦赛题边界——**从已有科研材料（PDF / Markdown 研究笔记 / 已有初稿 `.pptx`）到按听众与时长组织的可讲页面、可复核取舍账本、证据映射与答问防御体系的完整交付**；不越界承担论文精读替代、学术写作润色或原始科研绘图重绘，精准命中赛题三大核心判据：**论断可溯源、叙事合听众与时长、取舍过程可独立复核**。

---

## 二、好作品：Skill 架构、五大突破闭环与交付契约

本作品采用**“声明式汇报组织中间层（`talk_plan.json`）+ 预编译节奏/听众校验门禁 + 确定性 OOXML 编译与 12 项闭环质检工具链”**架构，将 Agent 的科学理解与叙事规划能力，与 Python 工具链的定量节奏计算、术语分析、证据核验、模板继承和视觉渲染审计彻底解耦，完整打通赛题提出的全部五个突破方向（报告目标、听众、叙事顺序、重点信息与证据强度、问答准备）：

### 1. 核心文件与工具链
- `SKILL.md`：精简高密度（`< 7.5 KB`）的 **3 步单一黄金路径** Harbor 执行协议（预检+骨架生成 → 内联 Schema 填充 → 一键编排验证），内置 Turn-1 最小 JSON 范式、精确硬阻塞判定与零 `null` 契约检查，杜绝中途跳出核心引擎。
- `scripts/common_utils.py`：纯 Python 3 标准库核心引擎（零第三方硬依赖、零 NumPy），内置 6 类学术听众节奏配置矩阵、中英文混合语速计时器（EN `135 wpm` / ZH `205 chars/min` + 图表停顿补偿）、领域缩略语与行内定义提取器、泛化标题与过度宣称检测器、整词数值+等价单位归一化与原文可推导差值校验引擎（`ug/mL <-> μg/mL`、`degC <-> °C`、`4.2 倍 <-> 4.2x`、`24.0% <-> 24%` 等价映射同时严格拦截 `3.2 s` vs `3.2 ms` 量级矛盾）、**宽容简写规范化器 `normalize_talk_plan`**，以及基于 `fc-list` 的跨平台度量兼容字体解析器。
- `scripts/inspect_materials.py`：一键预检多种真实科研输入（PDF 稳定抽取前 100 页带页码索引文本 + 最多 40 页视觉定位图 + 扫描 PDF 可选 OCR + Markdown/纯文本研究笔记 + 模板 `.pptx` + 初稿 7 类缺陷诊断），并支持 **`--emit-skeleton` 直接生成干净的预填充 `draft_talk_plan.json`**（`edit` 模式下输出空 `edit_operations: []`，杜绝未改操作残留 `[FILL:]`）。
- `scripts/extract_figures.py`：高 DPI（`220–260 DPI`）图注引导裁剪与显式 `bbox_norm` 提取，纯 Pillow 自动裁切白边并标注 `asset_kind` 与 `attribution`。
- `scripts/plan_and_validate_talk.py`（**核心创新：亚秒级预编译门禁**）：在真正编译与渲染 PPTX 前（`< 0.3s`）完成 9 大类汇报组织校验，清晰分层硬阻塞与建议告警。
- `scripts/build_talk_deliverables.py`：支持 **`create`** 与 **`edit`** 双模式，内置 **12 类 100% 原生可编辑 OOXML 学术版式**（含专属 Q&A 备用答辩卡 `qa_backup_card`、2–4 栏 **KPI 量化指标条**、累计时间戳与证据强度角标、醒目 **`BACKUP B# — Q&A DEFENSE`** 备用页标识、模板角标 Logo 避让、双槽 `<a:latin>`+`<a:ea>` 字体 XML 及 `edit` 模式未改动页自动生成 `preserved_from_starting_deck` 溯源），同步自动产出全套可核验产物：`evidence_map.json/.md`、**`page_gold_standard.json/.md`（页级金标准）**、`talk_organization.md`、**`cut_keep_rationale.md`（独立取舍理由台账）**、`speaker_script.md` 与 `qa_prep.md`。
- `scripts/render_and_audit.py`：隔离临时 profile 调用无头 LibreOffice 导出 `.pdf`/`.png` 预览，执行 **12 项自动化质检 + 导出 PDF 嵌字与图片一致度核查（`pdf_audit`）**；严格区分**真实硬阻塞项（`HARD_BLOCKER_CODES`：幻觉引用、矛盾量级单位 `unit_scale_mismatch`、严重超时 `> 1.35x`、超页数/主副页错序、词边界占位符残留、不可编辑/空白页等）**与建议性告警（如表头单位数值、95% CI、措辞强度提示、模板 7.5–8.5pt 页脚、轻微语速浮动 `1.10–1.35x` 及 `edit` 模式未改动基线页），彻底杜绝误将 `status` 降级为 `partial`；完整支持全语义别名映射、自动合并 `/app/work/extra_contract_fields.json`、`--extra-result-fields` 与未映射键 `[CONTRACT_GAP]` 显式告警。
- `scripts/run_pipeline.py` 与 `scripts/self_check.py`：提供 **1 命令全链路编排**（校验 → 编译全套演示与文档 → 渲染质检与 `result.json` 装配 → 独立自检），以及零外部依赖的独立交付复核工具 `self_check.py`。
- `references/` 与 `examples/`：提供 `talk_plan.schema.json`、`evidence_map.schema.json`、听众×时长手册、叙事与版式规范、**可复用页级金标准模板（`talk_gold_standard_template.md`）**、**可复用 5 场景测评与能力边界指南（`benchmark_and_eval_guide.md`）**、异常处理手册及显式标注为示例的最小可运行范例。

### 2. 输入、输出与适用边界
- **输入**：研究论文 PDF（数字版/扫描版）或 Markdown/纯文本研究笔记、可选 `.pptx` 模板或已有初稿 `starting_deck.pptx`、任务约束（`case.json` / `task.md`）。
- **输出**：原生可编辑 `.pptx`（主报告页 + 可选 Q&A 备用页 + 内嵌结构化演讲备注）、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`talk_organization.md`、`cut_keep_rationale.md`、`speaker_script.md`、`qa_prep.md`、渲染导出 `.pdf` 与逐页 `.png` 预览、`qa_report.json`、`result.json`（完整保留 `case_id`、`output_contract` 全部非空字段、`status`、`sources`、`uncertainty` 与 `change_records`）。
- **边界与依赖**：全包 22 个纯 UTF-8 文本文件（含 `GITHUB_URL.txt`），零外网调用、零 NumPy 依赖；遇加密/损坏 PDF、缺失约束、矛盾约束或无 LibreOffice 环境均优雅降级并诚实披露 `uncertainty`。

---

## 三、好效果：本地可控验证、跨听众对照与缺陷拦截记录

> **诚实声明**：官方 Harbor 三案例与基础 Agent 的正式对照得分由平台评测环境独立运行生成，本文**绝不编造任何官方基准分数**。以下仅报告我们在本地构建的可复现测试夹具（5 页合成电催化筛选论文 PDF、双语 Markdown 笔记、定制模板、占位符极简 4:3 模板、超载缺陷 9 页初稿及多类异常 PDF）上的实测结果。

### 1. 加载本 Skill 相比基础 Agent 的核心可验证增益
| 维度 | 基础 Agent 常见短板 | 加载 `academic-talk-organizer` 后的确定性保障 |
|---|---|---|
| 听众与时长适配 | 5 分钟快讲与 15 分钟答辩结构雷同 | 6 听众×4 时长节拍矩阵 + 双语语速计时门禁，自动核验节拍占比与总时长拟合度 |
| 取舍透明度 | 删减或挪动论文内容无记录、不可复核 | 强制生成 `triage_log`（`keep_main` / `move_to_backup` / `merge_into_slide` / `cut`）及逐项理由 |
| 事实与证据强度 | 数值/单位漂移、示意图冒充实验、口吻过满 | 整词数值+等价单位核验、图表语义标签、证据强度与过度宣称词自动拦截 |
| 问答与备用页闭环 | 缺少追问预案或备用页混入主讲页数 | 主副页分离 + 4 轴 Q&A 防御库（绑定主/备用页、原文依据、一致口径与诚实边界声明） |
| 改稿与导出可靠性 | 破坏母版、残留占位符、缺渲染器崩溃 | 支持 `edit` 模式输出 `change_records`、纯 Pillow 视觉质检与缺失渲染器诚实 `partial` 降级 |

### 2. 本地 12 组全链路与消融验证矩阵（本地可控夹具实测，非官方榜单分数）

> 下表全部指标来自独立 `local_test/` 合成测试夹具的可复现运行记录（**12/12 组全部通过**），用于独立验证各核心模块（听众节奏引擎、外科改稿、双语核验、缺陷拦截、契约装配与硬阻塞校准）的实际增益与无回归性：

| 本地测试编号 | 验证场景 / 消融维度 | 关键可核验指标 | 结论 |
|---|---|---|---|
| **Test 0** | 最小示例端到端 + JSON Schema 校验 | Schema 0 错；QA **0 Error / 0 Warning**；语速比 `0.829`；缺渲染器诚实返回 `partial` | PASS |
| **Test 1A** | 5 分钟跨学科快讲（PDF + 模板 + KPI 条 + 真实 PDF/PNG） | 抽图 3 张；7 页 PNG 视觉审图无重叠；PDF 嵌字 4 种 & `image_parity_ok=true`；Setup `28.6%`；**0 Error**，`completed` | PASS |
| **Test 1B** | 同论文 → 10 分钟答辩委员会（跨听众时长对照） | 主讲页数 `5 -> 9`；Evidence 占比 `23.1% -> 37.9%`；Table 1 & Fig. 3 提拔至主舞台；**0 Error** | PASS |
| **Test 2** | `edit` 模式重构 9 页超载缺陷初稿 | 预检检出 **7/7** 缺陷类；15 条 `change_records` 裁至 5 页并修复全部缺陷；复检 **0 Error** | PASS |
| **Test 3** | 中文 CJK 组会 + Markdown 研究笔记（非 PDF） | CJK 自动识别与双槽字体；`4.2 倍 <-> 4.2x` & `24.0% <-> 24%` 等价核验；**0 Error / 0 Warning** | PASS |
| **Test 4** | 14 类缺陷注入负面拦截消融 | **11/11** 硬/错误类（含 `unit_scale_mismatch`、严重超时）+ **3/3** 建议告警类 100% 精准分层捕获 | PASS |
| **Test 5** | 极端异常与降级边界套件 | 加密/损坏/扫描 PDF 安全识别；4:3 极简模板 & 2 分钟 3 页快讲 **0 Error**；缺失/矛盾约束预警 | PASS |
| **Test 6** | 模板 8.0pt 页脚零误报验证 | 注入 8pt 模板页脚 + 真实 PDF 渲染：`hard_blocker_count=0`，`status="completed"` | PASS |
| **Test 7** | 26 字段 `output_contract` + `[CONTRACT_GAP]` | 25 项映射非空；未映射键精准触发 `[CONTRACT_GAP]`；补齐后零 `null`、零告警 | PASS |
| **Test 8** | `--emit-skeleton` + 简写 JSON + 1 命令管线 + 金标准 | 骨架预填 5 页 & 4 轴 Q&A；简写 JSON 一键产出 `page_gold_standard` & `cut_keep_rationale.md`；`self_check_pass=true` | PASS |
| **Test 9** | 已有定制 `.pptx` 复核 + 推导差值与等价单位校准 | 定制 `.pptx` 字节级无覆写；合法推导差值（`+4.1 pp`/`1.5x`）& `ug/mL`/`degC` 零误报；量级错（`mg/mL`）仍拦截 | PASS |
| **Test 10** | v4 硬阻塞精准校准回归 | 表头单位 `12.4 ms`、`95% CI`、`2 min` Q&A、`ectodomain`、自动合并 `extra_contract_fields.json` 及未改动基线页均 `0` 硬阻塞；真量级错 `3.2 s` 仍硬阻塞 | PASS |
