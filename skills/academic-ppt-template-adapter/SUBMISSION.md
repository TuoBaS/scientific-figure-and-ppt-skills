# 作品说明：学术 PPT 模板与格式适配 Skill（`academic-ppt-template-adapter`）

- **赛题 ID**：`ppt-710fbc72`（学术 PPT 模板与格式适配：学术汇报：组织页面，也保留证据映射）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

科研人员准备组会报告、顶会短讲、结题汇报或答辩演示时，经常需要将**已有旧版演示稿（如 `4:3` 讲稿、多页初稿）或研究论文材料**迁入**单位/会议指定的严格 `.pptx` / `.potx` 模板**。真实科研场景下的“模板与格式适配”绝不只是换一套配色，而是涉及母版真继承、比例重排、品牌避让、矢量图表、跨平台字体与导出一致性的系统工程：

1. **假套模板与 `.potx` 崩溃**：常见脚本直接调 `Presentation("template.potx")` 会因 `presentationml.template.main+xml` 报错崩溃，或者只改背景色、硬拽画布尺寸，未真正继承目标模板的 Slide Master、Theme XML 与布局占位符，导致深色页眉出现黑字、校徽被正文遮挡。
2. **跨比例重排变形与图表可读性差**：`4:3 ↔ 16:9` 迁移时拉伸图表坐标轴、丢掉原生矢量图表或把数据糊成模糊截图；原生 `BODY` 占位符出现双重项目符号（`• ▸`）或特殊符号在 Linux LibreOffice 中渲染为 `?`；第 4 页以后标题跳动、缺页码或残留 `"Click to add text"`。
3. **中英混排符号偏移与导出不可复核**：无差别给纯英文公式/符号（如 `±`）打上 CJK `<a:ea>` 字体槽导致拉宽偏移，或漏写中文 `<a:ea>` 导致导出 PDF 回退错位；导出环节字体替换与丢图缺乏可复核记录。
4. **误报自伤与交付契约缺口**：常规质检脚本常因合法缩页（如 10 页压缩到 6 页）、表头带单位（`Latency (ms)` + `12.4`）、`95% CI`、等价单位写法（`ug/mL` vs `μg/mL`、`degC` vs `°C`）或生物术语（如 `ectodomain` 误中 `todo`）触发虚假 `status="partial"`，且缺乏可验证的 C14N XML 母版保真证明与页级金标准。

本 Skill 聚焦**“模板/源稿/论文与表格数据深度取证 → Mode A 主黄金路径（+ 异形 `.potx` 多母版 Mode B 工具包兜底）→ C14N 母版保真与 12 项校准质检闭环”**，完整覆盖赛题五大突破方向与导出渲染横切要求。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

本作品以 **Mode A（声明式 `adaptation_plan.json` → `run_pipeline.py`）为主黄金路径**，并配以精简可复用的 **`scripts/adapter_kit.py`** 服务极少数多母版异形 `.potx` 模板，同时构建了**2-Pass 视觉自检闭环**与 **C14N XML SHA-256 母版/主题保真证明**：

### 1. 核心组件
- `SKILL.md`（精简双引号 YAML frontmatter，`<= 8.0 KB`）：主推 Mode A 确定性黄金路径（含紧凑内联 Schema、原生 `chart` 矢量图、KPI 卡片条、2-Pass 视觉自检循环），并在末尾提供 8 行精简 Mode B 兜底路由。
- `scripts/common_utils.py`：纯标准库 + 延迟 OOXML 辅助，提供：
  - **`load_presentation_safe`**：内存级无损兼容 `.pptx` / `.potx` / `.ppsx` / `.potm` 模板。
  - **`compute_pptx_master_theme_c14n` & `compare_master_theme_c14n`**：对 `slideMaster*.xml`、`theme*.xml`、`slideLayout*.xml` 计算规范化 XML（C14N）SHA-256 哈希，数学证明母版与主题零篡改。
  - **条件式 `<a:ea>` 双槽字体写入**：仅在含 CJK 字符的 run 上写入 `<a:ea>`，确保英文 `±`、`×`、`°C` 保持拉丁字体锐利排版；搭配 `fc-list` 度量兼容字体替换与 WCAG 2.1 对比度求解。
  - **科学单位校准**：等价单位归一（`ug/mL==μg/mL`、`degC==°C`、`percent==%`、`fold==x`、`mA/cm2==mA/cm²`）、表头邻域单位检索、物理量纲冲突判定（`units_have_scale_conflict`）、算术派生差值/倍数核验与严格整词边界占位符检测。
- `scripts/inspect_sources_and_template.py`：深度取证分析器，完整输出 **`pptx_inventory`**（母版名、Theme `clrScheme`/字体、C14N 哈希、全部版式占位符几何与 Logo/页眉/页脚禁区、源稿逐页 `shape_id`/表/图/备注清单）、**`tabular_data_summary`**（CSV/TSV/JSON/XLSX 统计摘要）、最高 100 页 PDF 全文索引及无 `TODO` 陷阱的 `--emit-skeleton` 草案计划。
- `scripts/extract_figures.py`：高 DPI 论文图表/公式提取器（图注几何定位 + 显式 `bbox_norm`），纯 Pillow 去白边并标注 `asset_kind` 与 `attribution`。
- `scripts/adapt_deck_to_template.py`（Mode A 核心引擎）：统一支持 `migrate` 与 `build` 双模式，兼容 `.potx` 模板，自动清除示例页、强制深色页眉 `#FFFFFF` 标题、使用通用 `•` 项目符号（杜绝 `?` 缺字及原生占位符双符号）、支持**色盲友好 Okabe-Ito 原生可编辑 OOXML 矢量图表**（带加粗柱顶数据标签 `show_value=True`、清晰数值刻度、18% 顶部余量与柔和水平网格线）、主题自适应 **KPI 指标卡片条**与**左色条结论横幅**。
- `scripts/adapter_kit.py`（Mode B 精简工具包，~240 行）：提供 `load_presentation_safe`、`clear_demo_slides`、`clean_empty_placeholders`、`add_kpi_strip`、`add_native_vector_chart`、`add_takeaway_banner` 与 `AdapterProvenanceRecorder`，服务极少数多母版异形 `.potx` 直接操作。
- `scripts/verify_and_render.py`、`scripts/run_pipeline.py`、`scripts/self_check.py`：隔离 profile 无头 LibreOffice PDF/PNG 导出、导出 PDF 实际嵌入字体与图片一致性核验、纯 Pillow 像素质检、**C14N 母版保真证明 + 非阻塞 `visual_craft_metrics`**、12 类精准硬阻塞分层、自动加载 `/app/work/extra_contract_fields.json`、自动产出 `page_gold_standard.json/.md` 与零 `null` Harbor `result.json`。
- `references/` 与 `examples/`：含双 JSON Schema、`template_migration_playbook.md`、`template_gold_standard_template.md`、`benchmark_and_eval_guide.md`、`exception_playbook.md` 及最小示意范例。

### 2. 输入、输出与适用条件
- **输入**：目标 `.pptx` / `.potx` 模板 + 已有源 `.pptx` 演示稿和/或科研论文 PDF、CSV/TSV/JSON/XLSX 与图表材料 + `/input/case.json`。
- **输出**：可编辑 `.pptx`（内嵌备注）、导出 `.pdf` 与逐页 `.png` 预览、`migration_map.json`、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、`qa_report.json`（含 `c14n_master_theme_audit` 与 `visual_craft_metrics`）、`result.json`。
- **适用条件与边界**：纯 UTF-8 文本包（21 文件、`< 450 KB`），零 NumPy、零外网依赖；对极简空白模板自动回退安全版心；遇加密 PDF、损坏 `.pptx` 或缺失 LibreOffice 时诚实输出 `partial/failed` 与 `uncertainty`。

---

## 三、好效果：本地可控验证与消融对照

> **诚实声明**：官方 Harbor 最终评分由平台统一运行评测生成，本说明**不编造任何官方基准分数**，以下仅如实报告我们在 `local_test/` 构造的 9 组端到端、`.potx` 模板、原生矢量图与缺陷注入本地验证套件实测结果（均为本地验证数据）。

### 1. 本地 9 组全流程与消融对照表（Local Verification Only）
| 本地测试套件 | 考察维度 / 对照消融点 | 关键本地实测指标 | 结论 |
|---|---|---|---|
| **Case 1** (`4:3` 杂乱稿 → `16:9` 校徽深色页眉模板) | 真实母版继承、demo 页清理、跨比例重排、原生图表主题重建、真实导出视觉检查 | 6/6 可编辑；0 校徽/页眉遮挡；0 畸变；25/25 表单元 & 3/3 图 & 6/6 备注 100% 保留；标题抖动 `0.000 in`；真实 PDF/PNG 0 硬错 | PASS |
| **Case 2** (`16:9` → `4:3` 左下角会徽模板) | 逆向缩窄重排、`2.8:1` 全景图上下自适应、4 列宽表重分配 | `10.0×7.5 in` 匹配；0% 拉伸；16/16 表单元保真；0 会徽遮挡；0 硬错 | PASS |
| **Case 3** (中英双语 PDF → 机构模板 `build`) | 图注高 DPI 裁剪、条件式 `<a:ea>`、论文真值与 Schema 核验 | 显式写入 `<a:ea>`；引用 `4/4`、数值+单位 `17/17`；证据覆盖 `100%`；真实导出 0 硬错 | PASS |
| **Case 4** (空白模板 / 损坏稿 / 加密 PDF / 缺陷注入) | 异常优雅降级 + 12 硬阻塞与建议告警分层 | 空白模板 0 硬错；损坏/加密安全拦截；精准分层 3/3 真硬错与 7/7 建议告警 | PASS |
| **Case 5** (`8.0 pt` 页脚 / 22 字段契约 / 简写 JSON) | 防误判 `partial`、零 `null` 契约、`--emit-skeleton` 与一键编排 | 8pt 页脚保持 `status="completed"` (`rc=0`)；21/21 标准别名非 `null` + `[CONTRACT_GAP]`；简写 0 硬错 | PASS |
| **Case 6** (等价单位 / 派生差值 / `ectodomain` / KPI 视觉) | 科学单位归一、精确派生核验、整词占位符、模板自适应 KPI 卡片条 | `degC`/`ug/mL`/`mA/cm2`/`+8.4%`/`2.3 fold` 9/9 通过；`ectodomain` 0 误报；真实导出视觉无重叠 | PASS |
| **Case 7** (10→6 缩页 + 表头单位 + 自动合并契约 + `3.2 s`) | 合法缩页防自伤、`extra_contract_fields.json` 自动加载、消除双符号、真量纲冲突拦截 | 10→6 保持 `status="completed"` (`hard_error_count=0`)；表头 `Latency (ms)`+`12.4` 与 `95% CI` 通过；真错写 `3.2 s` 拦截 (`rc=1`) | PASS |
| **Case 8 (v6 Test A)** (Mode A 真实 `.potx` 深色页眉模板 + Okabe-Ito 原生矢量 `chart` + KPI + Takeaway + `±` 符号 + CSV 取证) | `.potx` 零崩溃加载、C14N 母版/主题 SHA-256 100% 一致、原生矢量图柱顶数值、英文 `±` 锐利渲染与零 `?` 项目符号 | `.potx` 正常加载；`master_theme_preserved_c14n=True` (`100%`)；`native_charts_count=1`；`dark_header_contrast_ok=True`；`hard_error_count=0`；`status="completed"`；`self_check` PASS；PNG 人工目视确认 | PASS |
| **Case 9 (v6 Test B)** (Mode B `adapter_kit.py` 操作自定义 `.potx` 母版 + `--audit-existing`) | 异形 `.potx` 多母版 Mode B 兜底流程与 C14N 证明 | `master_theme_preserved_c14n=True`；`native_charts_count=1`；`hard_error_count=0`；`status="completed"`；`self_check` PASS；PNG 人工目视确认 | PASS |
