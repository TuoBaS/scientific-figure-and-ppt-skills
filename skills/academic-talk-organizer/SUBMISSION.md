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
- `SKILL.md`：精简高密度（`< 8 KB`）的 3 命令 Harbor 标准执行协议（预检+骨架生成 → 必要图表抽取与填充 → 一键编排验证），明确硬阻塞状态判定与零 `null` 契约检查，大幅降低 Agent 调用摩擦。
- `scripts/common_utils.py`：纯 Python 3 标准库核心引擎（零第三方硬依赖、零 NumPy），内置 6 类学术听众节奏配置矩阵、中英文混合语速计时器（EN `135 wpm` / ZH `205 chars/min` + 图表停顿补偿）、领域缩略语与行内定义提取器、泛化标题与过度宣称检测器、整词数值+等价单位归一化引擎（如 `4.2 倍 <-> 4.2x`、`℃ <-> °C`、`24.0% <-> 24%` 同时严格区分 `ms` 与 `s`）、**宽容简写规范化器 `normalize_talk_plan`**（自动兼容纯字符串要点、纯字符串讲稿及常见字段别名，降低执行错误率），以及基于 `fc-list` 的跨平台度量兼容字体解析器。
- `scripts/inspect_materials.py`：一键预检多种真实科研输入并支持 **`--emit-skeleton` 直接生成预填充 `draft_talk_plan.json`**（自动写入 `case_id`、听众×时长节拍预算、高频缩略语表、待取舍候选清单与 4 轴 Q&A 槽位）：
  - 任务约束解析（主动预警缺失约束或矛盾的时长/页数张力）。
  - 论文 PDF 多级解析（`pymupdf -> pypdf -> pdftotext`；安全识别加密、损坏与扫描低文本 PDF，支持 `--ocr-if-scanned` 与页面 PNG 渲染）以及 Markdown/纯文本研究笔记索引。
  - 模板 `.pptx` 母版/版式/占位符/主题色/字体兼容性审计，以及已有初稿 `starting_deck.pptx` 的 7 类缺陷自动诊断。
- `scripts/extract_figures.py`：高 DPI（`220–260 DPI`）图注引导裁剪与显式 `bbox_norm` 提取，纯 Pillow 自动裁切白边并标注 `asset_kind` 与 `attribution`。
- `scripts/plan_and_validate_talk.py`（**核心创新：亚秒级预编译门禁**）：在真正编译与渲染 PPTX 前（`< 0.3s`）拦截 9 大类汇报组织错误：Schema 与主副页排序、双语语速超时/欠时、听众×叙事节拍占比失衡、跨学科未解释缩略语超标、泛化标题与**证据强度越界宣称**、取舍台账悬空引用、幻觉引用/数值单位偏差、复读备注以及 4 轴 Q&A 覆盖与口径一致性。
- `scripts/build_talk_deliverables.py`：支持 **`create`** 与 **`edit`** 双模式，内置 **12 类 100% 原生可编辑 OOXML 学术版式**（含专属 Q&A 备用答辩卡 `qa_backup_card`、2–4 栏 **KPI 量化指标条**、累计时间戳与证据强度角标、醒目 **`BACKUP B# — Q&A DEFENSE`** 备用页标识、模板角标 Logo 避让及双槽 `<a:latin>`+`<a:ea>` 字体 XML），同步自动产出全套可核验产物：`evidence_map.json/.md`、**`page_gold_standard.json/.md`（页级金标准）**、`talk_organization.md`、**`cut_keep_rationale.md`（独立取舍理由台账）**、`speaker_script.md` 与 `qa_prep.md`。
- `scripts/render_and_audit.py`：隔离临时 profile 调用无头 LibreOffice 导出 `.pdf`/`.png` 预览，执行 **12 项自动化质检 + 导出 PDF 嵌字与图片一致度核查（`pdf_audit`）**；严格区分**真实硬阻塞项（`HARD_BLOCKER_CODES`：幻觉引用、矛盾量级单位 `unit_scale_mismatch`、严重超时 `> 1.35x`、超页数/主副页错序、词边界占位符残留、不可编辑/空白页等）**与建议性告警（如表头单位数值、95% CI、措辞强度提示、模板 7.5–8.5pt 页脚、轻微语速浮动 `1.10–1.35x` 及 `edit` 模式未改动基线页），彻底杜绝误将 `status` 降级为 `partial`；完整支持全语义别名映射、自动合并 `/app/work/extra_contract_fields.json`、`--extra-result-fields` 与未映射键 `[CONTRACT_GAP]` 显式告警。
- `scripts/run_pipeline.py` 与 `scripts/self_check.py`：提供 **1 命令全链路编排**（含 Path B **`--audit-existing`** 逃生通道，可在保留定制 `.pptx` 的同时输出全套证据映射/页级金标准/取舍台账/PDF 质检与零 `null` `result.json`），以及零外部依赖的独立交付复核工具 `self_check.py`。
- `references/` 与 `examples/`：提供 `talk_plan.schema.json`、`evidence_map.schema.json`、听众×时长手册、叙事与版式规范、**可复用页级金标准模板（`talk_gold_standard_template.md`）**、异常处理手册及显式标注为示例的最小可运行范例。

### 2. 输入、输出与适用边界
- **输入**：研究论文 PDF（数字版/扫描版）或 Markdown/纯文本研究笔记、可选 `.pptx` 模板或已有初稿 `starting_deck.pptx`、任务约束（`case.json` / `task.md`）。
- **输出**：原生可编辑 `.pptx`（主报告页 + 可选 Q&A 备用页 + 内嵌结构化演讲备注）、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`talk_organization.md`、`cut_keep_rationale.md`、`speaker_script.md`、`qa_prep.md`、渲染导出 `.pdf` 与逐页 `.png` 预览、`qa_report.json`、`result.json`（完整保留 `case_id`、`output_contract` 全部非空字段、`status`、`sources`、`uncertainty` 与 `change_records`）。
- **边界与依赖**：全包 21 个纯 UTF-8 文本文件（含 `GITHUB_URL.txt`），零外网调用、零 NumPy 依赖；遇加密/损坏 PDF、缺失约束、矛盾约束或无 LibreOffice 环境均优雅降级并诚实披露 `uncertainty`。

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

### 2. 本地 12 组全链路与边界回归测试实测记录（全部通过）
在独立 `local_test/` 测试套件中对全部 8 个脚本执行端到端与异常回归验证，**12/12 组测试 100% 通过**：
- **Test 0（最小示例端到端与 Schema 校验）**：`examples/illustrative_talk_plan.json` 与生成的 `evidence_map.json` 均 0 错误通过 JSON Schema 校验；12 项 QA **0 Error / 0 Warning**，预估语速拟合比 `0.829`，无 LibreOffice 环境下诚实返回 `render_status: "renderer_unavailable"` 与 `status: "partial"`。
- **Test 1A（5 分钟跨学科快讲端到端 + KPI 指标条 + 真实 PDF/PNG 渲染与一致度核查）**：自动从 5 页 PDF 提取 3 张高 DPI 标注图，生成含 3 栏 KPI 指标条、累计时间戳角标与 `BACKUP B1 — Q&A DEFENSE` 备用卡的 7 页可编辑文稿及 `cut_keep_rationale.md`，真实导出 PDF 嵌字 4 种且 `image_parity_ok == true`，7 张 PNG 视觉审图清晰无重叠，**0 Error**，`status: "completed"`。
- **Test 1B（同一篇论文 → 10 分钟学位答辩委员会对照测试）**：在完全相同的源论文 PDF 上切换听众与时长，主报告自动扩展为 9 页，证据节拍占比由 `23.1%` 提升至 `37.9%`，将完整 4 基线 `Table 1` 与 `Fig. 3` 消融实验提拔至主舞台，**0 Error**。
- **Test 2（`edit` 模式外科手术式重构超载缺陷初稿）**：预检自动捕获 9 页超载初稿中全部 **7/7 类缺陷**；经 `edit` 模式执行 15 条 `change_records` 裁减至 5 页并修复全部缺陷，复检 **0 Error**。
- **Test 3（中文 CJK 组会报告 + 非 PDF Markdown 研究笔记输入）**：直接解析中文 Markdown 笔记，自动识别 CJK 文本与字体，正确处理中文语速计时及 `4.2 倍 <-> 4.2x`、`24.0% <-> 24%` 精确等价核验，**0 Error / 0 Warning**。
- **Test 4（13 类缺陷注入负面拦截测试）**：一次性注入 13 类汇报组织与事实缺陷——校验器 **13/13 精准拦截（漏报数 = 0）**。
- **Test 5（异常与极端边界测试）**：加密/损坏/纯图像扫描 PDF 均安全识别无崩溃；无正文占位符的 4:3 极简模板与 2 分钟 3 页极限快讲 **0 Error** 通过；缺失约束与“2 分钟 12 页”矛盾约束均准确预警。
- **Test 6（模板 8pt 页脚零误报验证）**：在成品每页注入 8.0pt 模板页脚文字并配合真实 PDF 渲染验证——`hard_blocker_count == 0`、`error_count == 0`、`status == "completed"`，证实良性模板页脚绝不会误触发 `partial` 降级。
- **Test 7（26 字段 `output_contract` 语义映射、`--extra-result-fields` 与 `[CONTRACT_GAP]` 验证）**：25 项内置别名与自定义字段均非 `null` 填充，蓄意未映射键精准触发 `[CONTRACT_GAP]` 标准输出告警；补齐后实现零 `null`、零告警通过。
- **Test 8（`--emit-skeleton` + 宽容简写 JSON + 1 命令 `run_pipeline.py` + `page_gold_standard` + `self_check.py`）**：预检骨架成功预填 5 页主线与 4 轴 Q&A 槽位；纯简写 JSON 经 1 命令编排自动生成 5 页 `page_gold_standard.json/.md`、`cut_keep_rationale.md` 及全套产物，`hard_blocker_count == 0`、`self_check_pass == true`、`status == "completed"`。
- **Test 9（Path B `--audit-existing` 定制 `.pptx` 逃生通道 + 推导差值与等价单位校准）**：在完全不覆写定制 `.pptx` 前提下完成全套证据/金标准/取舍台账/PDF 一致度质检与零 `null` `result.json` 装配；验证合法推导差值（`+4.1 pp`、`-11.9 pp`、`1.5x`）与等价单位（`ug/mL == μg/mL`、`degC == °C`、`4.2-fold == 4.2x`）零误报，同时仍精准拦截量级错误（`10 mg/mL` vs `10 μg/mL`），`hard_blocker_count == 0`、`status == "completed"`。
- **Test 10（v4 硬阻塞精准校准回归）**：验证表头单位数值（`12.4 ms`）、`95% CI`、Q&A 时长口播（`2 min`/`10 min`）、含 `todo` 子串的科研词汇（`ectodomain`/`methodological`）、范围页措辞提示、自动加载 `extra_contract_fields.json` 以及 `edit` 模式未改动基线页均实现 `0` 硬阻塞与 `status == "completed"`；同时真实量级错误（`3.2 s` vs `3.2 ms`）仍 100% 触发 `unit_scale_mismatch` 硬阻塞。
