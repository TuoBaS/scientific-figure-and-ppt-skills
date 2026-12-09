# 作品说明：学术 PPT 模板与格式适配 Skill（`academic-ppt-template-adapter`）

- **赛题 ID**：`ppt-710fbc72`（学术 PPT 模板与格式适配：学术汇报：组织页面，也保留证据映射）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

科研人员准备组会报告、顶会短讲、结题汇报或答辩演示时，经常需要将**已有旧版演示稿（如 `4:3` 讲稿、杂乱初稿）或研究论文材料**迁入**单位/会议指定的严格 `.pptx` 模板**。真实科研场景下的“模板与格式适配”绝不只是换一套配色，而是涉及母版继承、比例重排、品牌避让、跨平台字体与导出一致性的系统工程：

1. **假套模板与母版继承断裂**：只改背景色或硬拽画布尺寸，并未基于目标模板真实母版（`slide_master`）与版式（`slide_layout`）重建页面，导致主题色/主题字体失效、校徽与页眉横幅被正文遮挡。
2. **跨比例重排变形与整册失衡**：`4:3 ↔ 16:9` 迁移时拉伸图表坐标轴、挤爆窄栏或将字号压到不可读；仅修好前 3 页，第 4 页以后标题跳动、缺页码、残留 `"Click to add text"` 占位符。
3. **中英字体漂移与导出不可复核**：深色页眉落上黑字对比度失守；漏写 OOXML `<a:ea>` 东亚字体槽导致中文在 Linux/LibreOffice 导出 PDF 时回退错位，或导出后悄然丢图。
4. **迁移丢数与交付契约缺口**：重排过程丢失表格单元格、图注、数值单位（如 `4.1 ms` 错成 `4.1 s`）、原有演讲备注，且缺乏逐页金标准（`page_gold_standard`）与自动化自检工具，合作者与评审无法独立复跑验证。

本 Skill 聚焦**“模板/源稿/论文深度取证 → 真实母版继承与安全重排 → 中英双槽字体与整册批量一致 → 导出核验与页级金标准闭环”**，直接覆盖赛题五大突破方向与导出渲染横切要求。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

本作品采用**“两命令低摩擦流水线 + 可复用质检与页级金标准资源包”**设计，既大幅减少 Agent 执行轮次与 JSON 容错成本，又保证每页结果均可机读、可独立复跑核验：

### 1. 核心组件
- `SKILL.md`（精简动作优先指令，`~8 KB`）：面向 Harbor / DeepSeek Harness 的 4 步标准协议（预检+自动生成草案计划 → 可选图抽取与微调 → 一键编译渲染质检 → 契约零 `null` 自检）。
- `scripts/common_utils.py`：零第三方强依赖（纯标准库 + 延迟 OOXML 辅助），实现原子 UTF-8 I/O、`fc-list` 度量兼容字体解析、**`<a:latin>` + `<a:ea>` + `<a:cs>` 双语字体槽写入**、主题 XML（`a:clrScheme`/`a:fontScheme`）解析、母版继承几何回溯、WCAG 2.1 对比度求解、语义强调色识别与 CJK+Latin 宽度估算。
- `scripts/inspect_sources_and_template.py`：深度取证分析器 + **`--emit-skeleton` 草案计划生成器**：
  - 自动解析目标模板母版、版式、继承占位符、画布/页眉明暗基调与**页眉横幅/页脚条/侧边栏/角标 Logo 禁区（`obstacle_rects`）**；审计源 `.pptx`（解包 `GROUP` 组合形状、计算 `4:3 ↔ 16:9` 比例差与保留基线）；多级解析原论文 PDF（`pymupdf → pypdf → pdftotext`，识别加密/损坏/扫描件并支持 `--ocr-if-scanned`）。
  - 一键生成可直接运行或微调的 `draft_adaptation_plan.json`，显著降低 Agent 规划开销。
- `scripts/extract_figures.py`：高 DPI 论文图表/公式提取器（图注几何自动定位 + 显式 `bbox_norm`），纯 Pillow 去白边，自动标注 `asset_kind` 与 `attribution`。
- `scripts/adapt_deck_to_template.py`：统一支持 **`migrate`（源稿跨模板迁移 + 可选覆写）** 与 **`build`（论文材料结构化编译）** 双模式，并内置**容错简写规范化器（`_normalize_plan_shorthand`）**（兼容纯字符串要点/备注/引用、`layout`/`points`/`notes`/`steps`/`left-right` 等常见简写）：
  - 始终基于真实 `template.pptx` 重建（清除模板自带示例页而保留母版、版式、主题与校徽），复用真实占位符并彻底清除空占位符。
  - 禁区避让 + 跨比例重排（`4:3 → 16:9` 展开左右栏、`16:9 → 4:3` 或全景图切换上下栏）、图片裁剪烘焙与 0% 纵横比畸变、原生表格列宽重分配与主题着色、原生图表主题重建（含自动图例及异形图表无损降级为数据表）、深色页眉自动反白、全册统一标题坐标/字号阶梯/页脚页码。
- `scripts/verify_and_render.py`：隔离 profile 无头 LibreOffice PDF + `pdftoppm`/PyMuPDF PNG 渲染 + **实际导出 PDF 嵌入字体表与每页图片数核验** + 纯 Pillow（零 NumPy）像素级视觉检查 + **12 项分层质检**（严格区分真实硬阻塞与模板自带 `7.5–9 pt` 页脚/装饰线等良性提示，避免误判 `status="partial"`），自动输出 **`page_gold_standard.json/.md`** 与 Harbor `/app/output/result.json`（覆盖全部常见 `output_contract` 语义别名、支持 `--extra-result-fields` 合并并在 stdout 输出 `[CONTRACT_GAP]` 告警，杜绝必填字段为 `null`）。
- `scripts/run_pipeline.py`：一键串联 `adapt_deck_to_template.py` + `verify_and_render.py` + `page_gold_standard.json/.md` + `result.json`，自动衔接预检路径。
- `scripts/self_check.py`：可独立复用的交付与技能包合规检查器（支持 `--skill-dir` 包规范核验与 `--output-dir --case-json` 交付件完整性及零 `null` 契约核验）。
- `references/` 与 `examples/`：提供 `adaptation_plan.schema.json`、`evidence_map.schema.json`、`template_migration_playbook.md`、`template_gold_standard_template.md`（可复用页级金标准规范）、`exception_playbook.md` 以及明确标示为示例的最小可运行范例。

### 2. 输入、输出与适用条件
- **输入**：目标 `.pptx` 模板 + 已有源 `.pptx` 演示稿（`migrate`）和/或科研论文 PDF/文本/图表材料（`build` 或混合模式）+ `/input/case.json`。
- **输出**：可编辑 `.pptx`（内嵌备注）、导出 `.pdf` 与逐页 `.png` 预览、`migration_map.json`、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、`qa_report.json`、`result.json`。
- **适用条件与边界**：纯 UTF-8 文本包（18 文件、`< 365 KB`），零 NumPy、零外网依赖；对极简空白模板自动回退安全版心；遇加密 PDF、损坏 `.pptx` 或无 LibreOffice 环境时诚实输出 `partial/failed` 与 `uncertainty`，绝不伪造数据或预览。

---

## 三、好效果：本地可控验证与能力对照

> **诚实声明**：官方 Harbor 三案例最终测评与白板对比分数由平台统一运行生成，本说明**不编造任何官方基准分数**，仅如实报告本地构造的 5 组合成科研夹具与缺陷注入回归套件上的实测结果。

### 1. 与基础 Agent（无 Skill 自由编写脚本）的核心能力对照
| 考察痛点 | 基础 Agent 常见失败模式 | 加载本 Skill 后的工程保障 |
|---|---|---|
| 模板套用与品牌避让 | 仅改配色或硬拽画布，正文遮挡校徽/页眉，深色页眉配黑字 | 真实母版新建 + 自动识别页眉/页脚/Logo 禁区 + WCAG 自动反色 |
| 跨比例重排与图表适配 | `4:3 ↔ 16:9` 拉伸图表、表格挤爆、原生图表丢失 | 锁自然纵横比 + 裁剪烘焙 + 自适应布局 + 表格列宽重分配 + 原生图表主题重建 |
| 中英字体与导出一致性 | 漏写 `<a:ea>` 导致中文漂移；PDF 字体替换与丢图无感知 | `fc-list` 预检 + `<a:latin>/<a:ea>` 双槽写入 + 导出 PDF 嵌入字体与图片数核验 |
| 整册一致性与契约完整 | 只修前 3 页、残留占位符、误标 `partial` 或 `output_contract` 出现 `null` | 全册统一坐标/页脚页码 + 硬阻塞分层防误判 + 全别名映射/`[CONTRACT_GAP]`/`self_check.py` |
| 可复核与生态复用 | 缺少逐页金标准、变更日志与一键复跑工具 | 自动输出 `page_gold_standard.json/.md`、`migration_map.json`、`change_records` 与独立 `self_check.py` |

### 2. 本地 5 组端到端、视觉检查与异常回归测试记录
在 `local_test/` 中构造 5 组完整套件并全量运行，**全部通过（0 失败）**：
- **Case 1（`4:3` 杂乱源稿 → 严格 `16:9` 深色页眉+校徽大学模板，`migrate` 模式）**：识别深色页眉、右上角校徽、2 页待清示例页、`4:3→16:9` 差值与拉伸图片；产出 6 页 `13.333×7.5 in` 可编辑稿，0 校徽/页眉遮挡、0 图片畸变、0 残留占位符；100% 保留 6/6 页、3/3 图、25/25 表格单元格、1/1 主题化原生柱图（含底图例）、6/6 备注及全部数值/引用；全册标题对齐抖动 `0.000 in`、页脚页码 `5/5`；经真实 PowerPoint PDF/PNG 导出与逐页视觉检查 **0 Hard Error**。
- **Case 2（逆向 `16:9` → `4:3` 深色页眉+左下角会徽模板，`migrate` 模式）**：`2.8:1` 全景图自动切换上下布局（0% 拉伸）、4 列宽表按 `4:3` 重分配列宽、左下角会徽零遮挡、16/16 表格单元格与数值 100% 保真，**0 Hard Error**。
- **Case 3（中英双语论文 PDF + 机构模板，`build` 模式）**：自动解析 3 页双语论文与图注、高 DPI 裁剪实验图，生成 5 页双语演示；验证 OOXML 显式写入 `<a:ea>`、图表引用 `4/4`、数值+单位 `17/17`、页级证据 `100%`、JSON Schema 校验与真实导出视觉 QA **0 Hard Error**。
- **Case 4（边界异常与 9 类缺陷注入负面审计）**：空白极简模板回退 **0 Hard Error**；损坏 `.pptx` 与 AES-256 加密 PDF 安全拦截无崩溃；缺陷注入套件 **100% 精准拦截全部 9 类注入错误**（`logo_or_branding_occlusion`、`leftover_placeholder_prompt`、`image_aspect_distorted`、`low_text_contrast`、`phantom_figure_or_table_citation`、`unverified_number_or_unit`、`dropped_table_cells`、`dropped_numeric_claim_during_migration`、`exported_pdf_image_missing`）及 `pdf_export_font_substitution` 告警。
- **Case 5（Harbor v2 健壮性与低摩擦验证）**：
  - 模板自带 `8.0 pt` 底部页脚与细装饰线不再误降级为 `status="partial"`（保持 `status="completed"`, `rc=0`）。
  - 22 字段 `output_contract` 中 21 个标准/别名字段全部自动非 `null` 填充，未映射自定义字段精准输出 `[CONTRACT_GAP]`，经 `--extra-result-fields` 补齐后 `self_check.py --output-dir` 0 缺口通过。
  - `--emit-skeleton`（双模式）+ 一键 `run_pipeline.py` + `page_gold_standard.json/.md` + 容错简写 JSON 计划均 0 硬错通过，`self_check.py --skill-dir` 包规范 100% 通过。
