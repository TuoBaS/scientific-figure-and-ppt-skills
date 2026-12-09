# 作品说明：学术 PPT 模板与格式适配 Skill（`academic-ppt-template-adapter`）

- **赛题 ID**：`ppt-710fbc72`（学术 PPT 模板与格式适配：学术汇报：组织页面，也保留证据映射）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

科研人员准备组会报告、顶会短讲、结题汇报或答辩演示时，经常需要将**已有旧版演示稿（如 `4:3` 讲稿、多页初稿）或研究论文材料**迁入**单位/会议指定的严格 `.pptx` 模板**。真实科研场景下的“模板与格式适配”绝不只是换一套配色，而是涉及母版继承、比例重排、品牌避让、跨平台字体、页数压缩与导出一致性的系统工程：

1. **假套模板与母版继承断裂**：仅改背景色或硬拽画布尺寸，未基于目标模板真实母版（`slide_master`）与版式（`slide_layout`）重建，导致主题色/字体失效、校徽与深色页眉横幅被正文遮挡或出现深底黑字。
2. **跨比例重排变形与整册失衡**：`4:3 ↔ 16:9` 迁移时拉伸图表坐标轴、挤爆窄栏或将字号压到不可读；原生占位符出现双重项目符号（`• ▸`）；仅修好前 3 页，第 4 页以后标题跳动、缺页码或残留 `"Click to add text"`。
3. **中英字体漂移与导出不可复核**：漏写 OOXML `<a:ea>` 东亚字体槽导致中文在 Linux/LibreOffice 导出 PDF 时回退错位，或导出后悄然丢图且无记录。
4. **误报自伤与交付契约缺口**：常规质检脚本常因合法缩页（如 10 页压缩到 6 页）、表头带单位（`Latency (ms)` + `12.4`）、`95% CI`、等价单位写法（`ug/mL` vs `μg/mL`、`degC` vs `°C`）或生物术语（如 `ectodomain` 误中 `todo`）触发虚假 `status="partial"`，且缺乏可复用的页级金标准与自动化契约自检。

本 Skill 聚焦**“模板/源稿/论文深度取证 → 单一确定性黄金路径真实母版适配 → 12 项校准质检与页级金标准闭环”**，完整覆盖赛题五大突破方向与导出渲染横切要求。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

本作品围绕**“三步单一确定性黄金路径 + 可复用金标准与评测生态资源包”**构建，将 Agent 擅长的语义梳理与 Python 工具链擅长的母版继承、几何避让、字体槽控制和导出核验彻底解耦，避免 Agent 临时手写脆弱脚本：

### 1. 核心组件
- `SKILL.md`（精简单一黄金路径指令，`<= 7.2 KB`）：内置紧凑 `adaptation_plan.json` Schema，引导 Agent 稳定走完“取证+草案生成 → 计划微调 → 一键编译渲染质检与零 `null` 契约自检”三步流程。
- `scripts/common_utils.py`：零第三方强依赖，实现原子 UTF-8 I/O、`fc-list` 度量兼容字体解析、**`<a:latin>` + `<a:ea>` + `<a:cs>` 双语字体槽写入**、主题 XML（`a:clrScheme`/`a:fontScheme`）解析、母版继承几何回溯、WCAG 2.1 对比度求解、**等价科学单位归一**（`ug/mL==μg/mL`、`degC==°C`、`percent==%`、`fold==x`、`mA/cm2==mA/cm²`）、**表头邻域单位检索与物理量纲冲突判定（`units_have_scale_conflict`）**、**算术精确派生差值/倍数核验**与**严格整词边界占位符检测**（杜绝 `ectodomain` 误报）。
- `scripts/inspect_sources_and_template.py`：深度取证分析器 + 无 `TODO` 陷阱的 `--emit-skeleton` 草案计划生成器：解析目标模板母版/版式/明暗基调与页眉横幅/页脚条/侧边栏/角标 Logo 禁区（`obstacle_rects`）、源稿比例差与保留基线、原论文 PDF 全文（最高 100 页）与图表目录。
- `scripts/extract_figures.py`：高 DPI 论文图表/公式提取器（图注几何自动定位 + 显式 `bbox_norm`），纯 Pillow 去白边并标注 `asset_kind` 与 `attribution`。
- `scripts/adapt_deck_to_template.py`：统一支持 `migrate` 与 `build` 双模式，内置容错简写规范化器：
  - 始终基于真实 `template.pptx` 重建（清除模板示例页、保留母版/版式/主题与 Logo），深色页眉横幅强制 `#FFFFFF` 标题对比度，复用原生 `BODY` 占位符时自动消除双重项目符号（`• ▸`）并清理全部未用空占位符。
  - 禁区避让 + 跨比例重排（`4:3 ↔ 16:9`）、图片裁剪烘焙与 0% 畸变、原生表格列宽重分配与主题着色、原生图表主题重建（含底图例与无损数据表回退）、基于目标 `clrScheme` 自适应配色的 **KPI 指标卡片条（`kpis`）** 与 **左色条结论横幅（`takeaway`）**，以及全册统一标题坐标与页脚页码。
- `scripts/verify_and_render.py`：隔离 profile 无头 LibreOffice PDF + `pdftoppm`/PyMuPDF PNG 渲染 + 导出 PDF 实际嵌入字体表与每页图片数核验 + 纯 Pillow（零 NumPy）像素级视觉检查 + **精准校准的 12 类硬阻塞与高可见度建议告警分层**（仅真实结构/事实/量纲冲突/导出致命项触发 `partial`，合法缩页与模板自带 `7.5–9 pt` 页脚/装饰线绝不自伤），自动产出 **`page_gold_standard.json/.md`** 与 Harbor `/app/output/result.json`（全语义别名覆盖 + `[CONTRACT_GAP]` 告警）。
- `scripts/run_pipeline.py` 与 `scripts/self_check.py`：一键编排器（自动加载合并 `/app/work/extra_contract_fields.json`，杜绝必填契约字段为 `null`）及可独立复用的技能包与交付件自检脚本。
- `references/` 与 `examples/`：提供双 JSON Schema、`template_migration_playbook.md`、`template_gold_standard_template.md`、**`benchmark_and_eval_guide.md`（5 类可复用基准案例与能力边界对照）**、`exception_playbook.md` 及标明为示例的最小范例。

### 2. 输入、输出与适用条件
- **输入**：目标 `.pptx` 模板 + 已有源 `.pptx` 演示稿和/或科研论文 PDF/文本/图表材料 + `/input/case.json`。
- **输出**：可编辑 `.pptx`（内嵌备注）、导出 `.pdf` 与逐页 `.png` 预览、`migration_map.json`、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、`qa_report.json`、`result.json`。
- **适用条件与边界**：纯 UTF-8 文本包（20 文件、`< 400 KB`），零 NumPy、零外网依赖；对极简空白模板自动回退安全版心；遇加密 PDF、损坏 `.pptx` 或缺失 LibreOffice 时诚实输出 `partial/failed` 与 `uncertainty`。

---

## 三、好效果：本地可控验证与消融对照

> **诚实声明**：官方 Harbor 最终对比评分由平台统一运行评测生成，本说明**不编造任何官方基准分数**，以下仅如实报告我们在 `local_test/` 构造的 7 组可复现本地验证夹具与内部工程消融测试结果（均为本地验证数据）。

### 1. 本地 7 组全流程与消融对照表（Local Verification Only）
| 本地测试套件 | 考察维度 / 对照消融点 | 关键本地实测指标 | 结论 |
|---|---|---|---|
| **Case 1** (`4:3` 杂乱稿 → `16:9` 校徽深色页眉模板) | 真实母版继承、demo 页清理、跨比例重排、原生图表主题重建、真实导出视觉检查 | 6/6 可编辑；0 校徽/页眉遮挡；0 畸变；25/25 表单元 & 3/3 图 & 6/6 备注 100% 保留；标题抖动 `0.000 in`；页码 `5/5`；真实 PDF/PNG 0 硬错 | PASS |
| **Case 2** (`16:9` → `4:3` 左下角会徽模板) | 逆向缩窄重排、`2.8:1` 全景图上下自适应、4 列宽表重分配 | `10.0×7.5 in` 精准匹配；0% 拉伸；16/16 表单元保真；0 会徽遮挡；0 硬错 | PASS |
| **Case 3** (中英双语 PDF → 机构模板 `build`) | 图注高 DPI 裁剪、`<a:ea>` 东亚字体槽、论文真值与 Schema 核验 | 显式写入 `<a:ea>`；引用 `4/4`、数值+单位 `17/17`；证据覆盖 `100%`；真实导出 0 硬错 | PASS |
| **Case 4** (极简空白模板 / 损坏稿 / 加密 PDF / 缺陷注入) | 异常优雅降级 + 硬阻塞与建议告警精准分层 | 空白模板 0 硬错；损坏/加密安全拦截无崩溃；精准分层拦截 3/3 真硬错（`leftover_placeholder_prompt`、`phantom_figure_or_table_citation`、`unit_scale_mismatch`）与 7/7 建议告警 | PASS |
| **Case 5** (`8.0 pt` 页脚 / 22 字段契约 / 简写 JSON) | 防误判 `partial`、零 `null` 契约、`--emit-skeleton` 与一键编排 | 8pt 页脚保持 `status="completed"` (`rc=0`)；21/21 标准别名自动非 `null` + `[CONTRACT_GAP]` 精准定位 + `--extra-result-fields` 补全；简写计划 0 硬错 | PASS |
| **Case 6** (等价单位 / 派生差值 / `ectodomain` / KPI 视觉抛光) | 科学单位归一、精确派生核验、整词占位符防误报、模板自适应 KPI 卡片条 | `degC`/`ug/mL`/`mA/cm2`/`+8.4%`/`2.3 fold` 9/9 通过；`ectodomain` 0 误报；KPI 卡片与左色条结论横幅真实渲染视觉抽查无重叠、对比度合规 | PASS |
| **Case 7** (10 页压缩至 6 页 + 表头单位 + 自动合并契约 + `3.2 s vs 3.2 ms`) | 合法缩页防自伤、`extra_contract_fields.json` 自动加载、双重项目符号消除、真量纲冲突拦截 | 10→6 缩页保持 `status="completed"` (`hard_error_count=0`)；表头 `Latency (ms)`+`12.4` 与 `95% CI` 通过；自动合并自定义字段零 `null`；视觉抽查白字深眉无双符号；而真实量纲错写 `3.2 s` 仍被 `unit_scale_mismatch` 拦截 (`rc=1`) | PASS |

### 2. 相对基础 Agent 与常规模板方案的创新与生态价值
- **单一确定性编译链路**：通过 `SKILL.md` 内联紧凑 Schema + `--emit-skeleton` + `run_pipeline.py`，彻底消除 Agent 临时编写不稳定 `.pptx` 代码带来的格式崩坏与轮次浪费。
- **校准式事实与导出闭环**：结合实际导出 PDF 的嵌入字体/图片核验与物理量纲冲突判定，既杜绝真实科学错误（如 `ms` 误写 `s`、幻觉图号），又避免合法压缩、等价单位或科学词汇触发误报自伤。
- **开箱即用的可复用生态资产**：沉淀了 `template_gold_standard_template.md`、`benchmark_and_eval_guide.md`、`template_migration_playbook.md` 与独立可运行的 `self_check.py`，支持团队与评审者直接复用与独立复跑。
