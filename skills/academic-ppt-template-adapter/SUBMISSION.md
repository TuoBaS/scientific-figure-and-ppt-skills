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
4. **迁移丢数、误报自伤与交付契约缺口**：重排过程丢失表格单元格、图注、数值单位或演讲备注；同时常规检查脚本常因等价单位写法（`ug/mL` vs `μg/mL`、`degC` vs `°C`）、合理派生差值/倍数或子串误匹配（如生物术语 `ectodomain` 误中 `todo`）触发虚假报错，且缺乏逐页金标准（`page_gold_standard`）与独立自检脚本。

本 Skill 聚焦**“模板/源稿/论文深度取证 → 真实母版继承与双路径（声明式 + 外科手术式）适配 → 导出核验与页级金标准闭环”**，直接覆盖赛题五大突破方向与导出渲染横切要求。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

本作品采用**“双路径执行（Path A 声明式适配 + Path B `--audit-existing` 外科手术兜底）+ 12 项校准质检与页级金标准”**设计，兼顾低轮次高效率与复杂异形模板的完全可控性：

### 1. 核心组件
- `SKILL.md`（精简动作优先指令，`<= 8.0 KB`）：内联精简 Path A Schema，清晰给出 Path A（标准 `migrate`/`build`）、Path B（`--audit-existing` 外科手术逃生通道）与 `/app/work/extra_contract_fields.json` 自动合并流程。
- `scripts/common_utils.py`：零第三方强依赖，实现原子 UTF-8 I/O、`fc-list` 度量兼容字体解析、**`<a:latin>` + `<a:ea>` + `<a:cs>` 双语字体槽写入**、主题 XML（`a:clrScheme`/`a:fontScheme`）解析、母版继承几何回溯、WCAG 2.1 对比度求解、**等价科学单位归一**（`ug/mL==μg/mL`、`degC==°C`、`percent==%`、`fold==x`、`mA/cm2==mA/cm²`）、**算术精确派生差值/倍数核验**与**整词边界占位符检测**（杜绝 `ectodomain` 误报）。
- `scripts/inspect_sources_and_template.py`：深度取证分析器 + **`--emit-skeleton` 草案计划生成器**：自动解析目标模板母版/版式/明暗基调与页眉/页脚/侧边栏/角标 Logo 禁区（`obstacle_rects`）、源稿比例差与保留基线、原论文 PDF 图表目录与数值索引，一键生成可直接运行或微调的草案计划。
- `scripts/extract_figures.py`：高 DPI 论文图表/公式提取器（图注几何自动定位 + 显式 `bbox_norm`），纯 Pillow 去白边并标注 `asset_kind` 与 `attribution`。
- `scripts/adapt_deck_to_template.py`：统一支持 `migrate` 与 `build` 双模式，内置容错简写规范化器（兼容字符串要点/备注/引用、`layout`/`points`/`notes`/`metrics` 等简写）：
  - 始终基于真实 `template.pptx` 重建（清除模板自带示例页而保留母版、版式、主题与 Logo），复用真实占位符并彻底清除空占位符。
  - 禁区避让 + 跨比例重排（`4:3 ↔ 16:9`）、图片裁剪烘焙与 0% 畸变、原生表格列宽重分配与主题着色、原生图表主题重建（含底图例与异形图表无损降级为数据表）、深色页眉自动反白、全册统一标题坐标与页脚页码。
  - 支持基于目标模板 `clrScheme` 动态自适应配色的 **KPI 指标卡片条（`kpis`/`metrics`）** 与 **左色条底部结论横幅（`takeaway`）**，在不破坏机构品牌的前提下显著提升学术汇报视觉清晰度。
- `scripts/verify_and_render.py`：隔离 profile 无头 LibreOffice PDF + `pdftoppm`/PyMuPDF PNG 渲染 + **导出 PDF 实际嵌入字体表与每页图片数核验** + 纯 Pillow（零 NumPy）像素级视觉检查 + **12 项分层质检**（严格将硬阻塞收敛至 12 类真实结构/事实/导出致命项，包括基于物理量纲冲突与表头邻域检索校准的 `unit_scale_mismatch`；将压缩精简与几何启发式提示作为高可见度 advisory `warnings`，杜绝合法缩页或模板装饰引发 `status="partial"` 自伤），自动输出 **`page_gold_standard.json/.md`** 与 Harbor `/app/output/result.json`（全语义别名覆盖 + 自动加载 `/app/work/extra_contract_fields.json` + `[CONTRACT_GAP]` 告警）。
- `scripts/run_pipeline.py`：一键编排器，同时支持 **Path A**（自动串联编译→渲染→质检→金标准→`result.json`）与 **Path B（`--audit-existing`）**（针对复杂 SmartArt、多图混合或特殊母版 XML 场景，对 Agent 直接通过 `python-pptx` 外科手术编辑好的 `.pptx` 自动补齐 `migration_map`/`evidence_map`/`speaker_notes`/`manifest` 并执行完整 12 项质检、PDF 字体与图片一致性审计与零 `null` 契约输出）。
- `scripts/self_check.py`：独立复用的交付件与技能包合规校验器（`--skill-dir` 与 `--output-dir --case-json` 双模式）。
- `references/` 与 `examples/`：提供 `adaptation_plan.schema.json`、`evidence_map.schema.json`、`template_migration_playbook.md`、`template_gold_standard_template.md`、`exception_playbook.md` 与最小示意范例。

### 2. 输入、输出与适用条件
- **输入**：目标 `.pptx` 模板 + 已有源 `.pptx` 演示稿和/或科研论文 PDF/文本/图表材料 + `/input/case.json`。
- **输出**：可编辑 `.pptx`（内嵌备注）、导出 `.pdf` 与逐页 `.png` 预览、`migration_map.json`、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、`qa_report.json`、`result.json`。
- **适用条件与边界**：纯 UTF-8 文本包（19 文件、`< 385 KB`），零 NumPy、零外网依赖；对极简空白模板自动回退安全版心；遇加密 PDF、损坏 `.pptx` 或缺失 LibreOffice 时诚实输出 `partial/failed` 与 `uncertainty`。

---

## 三、好效果：本地可控验证与能力对照

> **诚实声明**：官方 Harbor 最终对比评分由平台统一运行评测生成，本说明**不编造任何官方基准分数**，仅如实报告本地构造的 6 组端到端、视觉抽检与缺陷注入回归套件上的实测结果。

### 1. 与基础 Agent（无 Skill 自由编写脚本）的核心能力对照
| 考察痛点 | 基础 Agent 常见失败模式 | 加载本 Skill 后的工程保障 |
|---|---|---|
| 模板套用与品牌避让 | 仅改配色或硬拽画布，正文遮挡校徽/页眉，深色页眉配黑字 | 真实母版新建 + 自动识别页眉/页脚/Logo 禁区 + WCAG 自动反色 |
| 跨比例重排与视觉表达 | `4:3 ↔ 16:9` 拉伸图表、表格挤爆、缺少指标层次 | 锁自然纵横比 + 裁剪烘焙 + 表格/图表主题重建 + 模板自适应 KPI 卡片条与结论横幅 |
| 中英字体与导出一致性 | 漏写 `<a:ea>` 导致中文漂移；PDF 字体替换与丢图无感知 | `fc-list` 预检 + `<a:latin>/<a:ea>` 双槽写入 + 导出 PDF 实际嵌入字体与图片数核验 |
| 误报自伤与特殊模板兜底 | 等价单位、`ectodomain` 或模板 8pt 页脚误判 `partial`；异形母版卡死 | 等价单位归一/精确派生核验/整词占位符检测 + Path B `--audit-existing` 外科兜底 |
| 可复核与契约零缺口 | 缺少逐页金标准、`output_contract` 出现 `null` | 自动产出 `page_gold_standard.json/.md`、`migration_map`、全别名映射与 `self_check.py` |

### 2. 本地 6 组端到端、视觉检查与异常回归测试记录
在 `local_test/` 中构造 6 组完整套件并全量运行，**全部通过（0 失败）**：
- **Case 1（`4:3` 杂乱源稿 → 严格 `16:9` 深色页眉+校徽模板，`migrate` 模式）**：6/6 页原生可编辑，0 校徽/页眉遮挡，0 图片畸变，0 残留占位符；100% 保留 6/6 页、3/3 图、25/25 表格单元格、1/1 主题化原生柱图（含底图例）、6/6 备注及全部数值/引用；全册标题对齐抖动 `0.000 in`、页脚页码 `5/5`；真实 PowerPoint PDF/PNG 导出与逐页视觉检查 **0 Hard Error**。
- **Case 2（逆向 `16:9` → `4:3` 深色页眉+左下角会徽模板，`migrate` 模式）**：`2.8:1` 全景图自动切换上下布局（0% 拉伸）、4 列宽表按 `4:3` 重分配列宽、左下角会徽零遮挡、16/16 表格单元格与数值 100% 保真，**0 Hard Error**。
- **Case 3（中英双语论文 PDF + 机构模板，`build` 模式）**：自动提取图注与实验图，生成 5 页双语演示；验证 OOXML 显式写入 `<a:ea>`、图表引用 `4/4`、数值+单位 `17/17`、页级证据 `100%`、JSON Schema 校验与真实导出视觉 QA **0 Hard Error**。
- **Case 4（边界异常与 9 类缺陷注入负面审计）**：空白极简模板回退 **0 Hard Error**；损坏 `.pptx` 与 AES-256 加密 PDF 安全拦截无崩溃；缺陷注入套件 **100% 精准拦截全部 9 类注入错误**及 `pdf_export_font_substitution` 告警。
- **Case 5（v2 健壮性与零 `null` 契约验证）**：模板自带 `8.0 pt` 页脚与装饰线保持 `status="completed"` (`rc=0`)；22 字段 `output_contract` 全自动解析 + `[CONTRACT_GAP]` + `--extra-result-fields` 零 `null` 通过；`--emit-skeleton` + `run_pipeline.py` + `page_gold_standard` + 容错简写 JSON + `self_check.py` 全部通过。
- **Case 6（v3 Path B `--audit-existing`、单位/派生校准与 KPI 视觉抛光验证）**：
  - 直接对外科手术修改的 `.pptx` 运行 `run_pipeline.py --audit-existing`，自动补全 `migration_map`/`evidence_map`/`speaker_notes`/`page_gold_standard` 并产出 `status="completed"` 的零 `null` `result.json`（`self_check.py` 0 问题）。
  - 等价单位（`degC` vs `°C`、`ug/mL` vs `μg/mL`、`mA/cm2` vs `mA/cm²`、`percent` vs `%`、`fold` vs `x`）、精确派生差值/倍数（`+8.4%`、`2.3x`）以及生物术语 `ectodomain` 均 **0 误报**（而真正的 `TODO:` 仍被准确拦截）。
  - 模板自适应 **KPI 指标卡片条** + **左色条底部结论横幅** 经真实导出 PNG 视觉检查无重叠、高对比度、严格符合目标模板配色体系，**0 Hard Error**。
