# 作品说明：学术 PPT 生成与编辑 Skill（`academic-ppt-studio`）

- **赛题 ID**：`ppt-6ad93034`（学术 PPT 生成与编辑：学术汇报：组织页面，也保留证据映射）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-studio（已同步写入根目录 `GITHUB_URL.txt`，无需登录即可直接浏览完整作品）

---

## 一、好任务：解决什么真实问题，为什么值得做？

科研人员在组会汇报、开题中期、学位答辩、项目评审与基金申请中，需要反复把同一份论文、实验数据表或提纲“翻译”并多轮迭代为不同听众与时长约束下的学术幻灯片。然而现有通用 Agent 与自动化工具在这一高频科研工作流中存在六大典型失败：

1. **段落照搬与页序失焦**：把论文摘要或长段文字整块塞入文本框，缺乏“一页一主张”的叙事结构与信息密度控制。
2. **数值精度漂移与“按印象取整”**：搬运或改写内容时出现数值抄错（如 `94.52% -> 88.77%`）、随手取整（`94.52% -> 95%`）、物理单位错位（`3.24 ms -> 3.24 s`）或引用不存在的图表编号（`Fig. 99`）。
3. **图表滥用与凭空重绘**：缺乏“哪些图可由真实数据表重绘为原生图表、哪些位图/显微/示意图只能原样引用”的边界控制，容易凭空捏造曲线或把原理示意图错标为实验数据。
4. **模板兼容崩溃与改一页毁全局**：标准 `python-pptx` 遇到主办方 `.potx` 模板直接抛出 `ValueError`；对已有演示文稿做局部编辑时常覆盖母版主题、误改未涉及页面或残留 `"Click to add text"` 空占位符，且多轮修改后无法回溯、比对或安全回退。
5. **跨平台导出崩版与字体漂移**：在无头 Linux/LibreOffice 导出 PDF 时缺失专有字体或对纯英文 `±` 强绑 CJK 字体导致符号间距异常、项目符号变 `?`、文字溢出或图片拉伸变形。
6. **演讲备注与证据链脱节**：备注缺失或机械复读页面要点，且缺少“每页内容 → 论文图/表/章节/页码”的结构化证据映射与可核验运行记录。

本课题聚焦**学术页面生成、受众/语言局部改写、图表数据绑定与原图引用决策、多轮版本迭代与逐页 diff/回退、模板约束（`.pptx`/`.potx`）与双轮视觉闭环质检**这条可复跑、可独立复核的完整链路；问题边界清晰、科研复现价值明确。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

`academic-ppt-studio`（v6.0.0）采用 **“统一多源预检与深度 `pptx_inventory` → 图表重绘/原图决策闸门 → Mode A 声明式双模式引擎 + Mode B/C 轻量可组合 `deck_kit.py` → C14N 版本快照/逐页 Diff/回退 → 隔离渲染、分级 12 项质检与 2-Pass 视觉复核”** 的五阶段工程架构，全部脚本零 NumPy/matplotlib 重依赖，在容器与本地环境均可稳定复跑。

### 1. 核心模块与创新能力
- **`SKILL.md`（`<= 8.0 KB`）**：低认知负担协议设计——以 **Mode A（`deck_plan.json` -> `run_pipeline.py --plan`）** 为唯一快速主路径（含新建/编辑紧凑 JSON 范例），辅以精炼的 **Mode B/C（`deck_kit.py` + `--audit-existing`）** 应对异形 `.potx`/自定义母版或复杂局部手术，并嵌入 **Mandatory 2-Pass Visual Critique Loop**（审查 `visual_craft_metrics`、`high_advisories` 与实拍 `previews/slide_*.png`）。
- **`scripts/common_utils.py`（纯标准库底座 + `.potx` 安全加载器）**：内置内存级 `load_presentation_safe` 自动重写 `.potx`/`.ppsx` `[Content_Types].xml` 为 `.pptx`（零损保留全部母版、版式与主题），集成 Okabe-Ito 学术配色、C14N XML 哈希（`ET.canonicalize`）、`fc-list` 字体解析、等价单位标准化与派生指标校验。
- **`scripts/inspect_workspace.py`（统一多源预检 + Turn-1 深度 `pptx_inventory` + `--emit-skeleton`）**：一次性解析论文 PDF（多级回退 + 加密/损坏/扫描检测 + 可选 OCR）、Markdown/TXT/LaTeX、CSV/TSV/JSON/XLSX（自动输出数值列 `min`/`max`/`mean` 统计与列头单位绑定）、独立图片、`.pptx`/`.potx` 模板（完整输出每个 Slide Master 深色顶栏/Logo 避让、Theme 配色字体与每个 Slide Layout 占位符 `idx`/`type`/`bbox_in`）以及已有起始稿全量 `shape_id`/表格/图表/备注与 7 类缺陷预检。
- **`scripts/extract_assets_and_data.py`（图表抽取与 Redraw-vs-Quote 闸门）**：按图注几何或 `bbox_norm` 高清裁剪 PDF 图表并纯 Pillow 去白边；严格区分 `redraw_native_chart`/`redraw_native_table`（必须绑定核验数据表）与 `quote_original_only`（位图/显微/示意图强制纵横比锁定原图嵌入，杜绝捏造曲线）。
- **`scripts/deck_engine.py`（Mode A 双模式引擎与 *Nature*/Okabe-Ito 视觉工艺）**：
  - 支持 `.pptx`/`.potx` 安全加载、宽容 JSON 简写规范化、浑浊 Office 米黄底色（`#EEECE1`）自动净化为 `#FFFFFF`/`#F8FAFC` 悬浮卡片、深色顶栏白字自动检测与编辑保真、顶部强调色 KPI 卡片（`kpis`）、垂直居中 `#EFF6FF` Takeaway 横幅与通用 WGL4 `•` 项目符号（杜绝 Linux LibreOffice `?` 乱码）。
  - **条件式 `<a:ea>` 排版**：仅对含中文 CJK 字符的文本 run 挂载 `<a:ea typeface="..."/>`，纯英文文本与 `±`/`×`/`°C` 符号保持原生拉丁字体锐利间距。
  - **Okabe-Ito 原生矢量图表**：显式启用柱顶粗体数值标签（`show_value=True`, `OUTSIDE_END`/`ABOVE`）、智能 Y 轴顶部留白（避免标签顶边裁切）、浅灰水平网格线（`#E2E8F0`）与清晰刻度字体。
  - 覆盖 10 类新建版式与 15 种非破坏性外科手术编辑操作，自动输出 `change_records`、`evidence_map.json/.md` 与 `page_gold_standard.json/.md`。
- **`scripts/deck_kit.py`（Mode B/C 轻量可组合助手）**：提供 `load_presentation_safe`、`clear_sample_slides`、`add_kpi_strip`、`add_native_vector_chart`、`add_takeaway_banner`、`add_source_footer`、`set_speaker_notes`、`surgical_update_slide_text`（保留既有字色含深色顶栏白字且未改页 100% C14N 无损）以及 `DeckProvenanceRecorder`（产出 `deck_kit_provenance.json` 由 `run_pipeline.py --audit-existing` 自动无缝接管）。
- **`scripts/version_diff.py`（C14N 母版保真、未改页保真率与 SHA-256 回退）**：支持 `.pptx`/`.potx` 基准快照，基于 C14N 规范化 XML + 语义母版/主题一致性校验输出 `master_preserved`、`theme_preserved`、`untouched_slides_preserved_pct`、`collateral_damage` 与字节级 SHA-256 `rollback`。
- **`scripts/render_and_audit.py`、`scripts/run_pipeline.py` 与 `scripts/self_check.py`**：
  - 隔离 profile 无头 LibreOffice 渲染 + `render.pdf_audit`（PDF 嵌入字体与图像留存一致性审计）。
  - **精准分级质检（零误杀自残）**：仅将 12 类真实结构/事实损坏（幻觉引用、母版损坏、连带误改、整页光栅化、超页数上限、词边界 `TODO`/`TBD`/占位符残留、矛盾 `unit_mismatch`、页码越界、示意图错标实验数据、缺失前人署名、PDF 页数不符、空白渲染页）列为 `HARD_BLOCKER_CODES`；将缺备注、复读备注、低于最低页数、缺显式图表溯源与未映射内容页列为醒目 `HIGH_ADVISORY` 供 Pass 2 完善而不误降 `status="partial"`；新增 `visual_craft_metrics` 量化视觉平衡度。
  - `run_pipeline.py` 自动加载 `deck_kit_provenance.json` 与 `/app/work/extra_contract_fields.json`，并在新建/编辑双模式下自动生成模板或起始稿 C14N Diff；`self_check.py` 提供第三方独立契约与交付核验。

### 2. 输入、输出与适用边界
- **输入**：论文 PDF、Markdown/TXT/LaTeX 提纲、CSV/TSV/JSON/XLSX 数据表、独立图片、可选 `.pptx`/`.potx` 模板或已有起始演示文稿 `starting_deck.pptx`、任务约束（听众、时长、页数范围、语言与 `output_contract`）。
- **输出**：可编辑 `.pptx`（内嵌结构化备注）、`evidence_map.json/.md`、`page_gold_standard.json/.md`、`speaker_notes.md`、`deck_diff.json/.md`、`version_history.json`、导出 `.pdf` 与 `previews/slide_*.png`、`qa_report.json` 及完整零 `null` 的 `result.json`。
- **适用边界与诚实降级**：纯 UTF-8 文本代码包，零外网依赖、零 NumPy 依赖；对缺图、位图无法取数、`.potx` 模板、模板槽位不足、字体缺失、页数超限、加密/损坏/扫描 PDF 与渲染器缺失均有确定性检测与诚实降级输出。

---

## 三、好效果：能力对照与本地可复现验证记录

> **诚实声明**：官方 Harbor 三个固定案例及与基础 Agent 的正式对照分数由平台统一评测生成，本文**不编造任何官方基准分数**。以下仅报告我们在本地可控测试夹具（`local_test/run_all_tests.py`）上实跑通过的 9 大回归套件实测结果。

### 1. 与基础 Agent（自由编写 `python-pptx`）及商用插件的本地可控对照（本地验证，非官方基准分）
| 考察维度 | 基础 Agent（无 Skill 自由编码） | 通用商用 AI 幻灯片插件 | 加载 `academic-ppt-studio` v6 后（本地 9 套件实测验证） |
|---|---|---|---|
| **`.potx`/机构模板保真与视觉工艺** | 遇到 `.potx` 直接崩溃；易继承浑浊米黄底色、钢蓝默认柱图或覆盖深色顶栏白字 | 常丢弃单位/会议母版，回导 `.pptx` 后版式难二次编辑 | `load_presentation_safe` 无缝兼容 `.pptx`/`.potx` 并通过 C14N 证明 `master_preserved=True`；清爽 `#FFFFFF`/`#F8FAFC` 悬浮卡 + Okabe-Ito 柱顶标值矢量图 + 条件式 `<a:ea>` 锐利 `±` |
| **图表重绘与防伪闸门** | 常从位图目测估算画假曲线，或将示意图误标实验数据 | 脱离源数据表生成装饰性假图表 | 二元 **Redraw-vs-Quote** 闸门：仅已核验表格生成原生 OOXML 图表，位图/示意图强制锁定纵横比原图嵌入并打语义徽章 |
| **数值、单位与分级质检** | 易出现单位矛盾（`3.24 s` vs `3.24 ms`）或幻觉编号（`Fig. 99`） | 缺乏正文与表格列头单位交叉核验 | 绑定列头单位 + 等价单位标准化 + 派生差值验证；精准 12 项硬阻断 + `HIGH_ADVISORY` + `visual_craft_metrics` 杜绝误降 `partial` |
| **非破坏性编辑与版本回退** | 改一页易破坏母版/未改页，多轮迭代无法比对与回退 | 无逐页结构化 diff 与 SHA-256 回退机制 | Mode A 15 项原子编辑 + Mode C `deck_kit.py` 外科手术编辑；C14N 母版无损证明 + `untouched_slides_preserved_pct == 100.0%` + SHA-256 回退 |
| **可复核证据链与生态复用** | 缺页级金标准、渲染图像一致性和契约自检 | 闭源黑盒，无法在容器环境独立复跑复核 | 自动产出 `evidence_map`、`page_gold_standard`、`render.pdf_audit`、`self_check.py` 与可复用 5 任务评测规范 `references/benchmark_and_eval_guide.md` |

### 2. 本地 9 大回归测试套件实跑结果（全部 0 失败通过）
1. **Suite 1（从零生成 E2E + 真实 PDF/PNG 视觉核查）**：5 页合成电催化论文 PDF + CSV + 自定义模板 -> 7 页全原生可编辑（7/7）、100% 证据覆盖（6/6）、7/7 引用、47/47 数值单位、真实导出 7 页 PDF/PNG **0 Blocker / 0 Warning**，`status="completed"`。
2. **Suite 2（多轮非破坏性局部编辑 + 零连带损伤证明 + 安全回退）**：7/7 起始稿缺陷全检出；Round 1 仅修复第 3–5 页后 **0 Blocker**，`master_preserved=True`、`theme_preserved=True`、`untouched_slides_preserved_pct=100.0%`、`collateral_damage=False`；Round 2 插页重排后 `slide_id` 精准对齐，`rollback` 字节级 SHA-256 恢复。
3. **Suite 3（中文 CJK 双语演示与 CSV 列头单位绑定）**：4 页中文答辩 PPT，自动挂载条件式 `<a:ea>` 中文字体与列头单位，**0 Blocker / 0 Warning**。
4. **Suite 4（负向缺陷注入与分级质检测试）**：验证全部真实硬阻断（矛盾 `unit_mismatch`、幻觉引用、母版损坏、连带误改、整页光栅、超页数、页码越界、示意图错标、缺失前人署名）严格退出码 `1`，同时验证 5 类 `HIGH_ADVISORY`（缺备注、复读备注、低于最低页数、缺显式图表溯源、未映射内容页）精准预警且不自残降级。
5. **Suite 5（边界与异常降级回归）**：加密/损坏/扫描 PDF、零占位符极简模板、缺图资产与无 LibreOffice 环境均无未捕获异常，诚实降级输出。
6. **Suite 6（Harbor v2 工程加固专项）**：8.0pt 机构页脚不触发误降级（`status="completed"`）、17 项自定义 `output_contract` 零 `null`、`[CONTRACT_GAP]` 告警、`--emit-skeleton`、宽容简写、一键 `run_pipeline.py` 与独立 `self_check.py` 全通过。
7. **Suite 7（视觉工艺、条件式 `<a:ea>`、PDF 字体/图像留存审计）**：验证纯英文 `±` 不强挂 `<a:ea>`（中文页按需挂载）、KPI 卡片/眉标/双色细线、等价单位与派生差值、真实 PDF 嵌入字体清单与 `image_parity_ok=True`。
8. **Suite 8（深色顶栏与 C14N 取证回归）**：深色顶栏新建与编辑均保持 `#FFFFFF` 白字、未改无备注基准页零误阻断、C14N 母版无损证明、自动合并 `extra_contract_fields.json` 及词边界 `TODO` 精准拦截。
9. **Suite 9（v6.0.0 全新 `.potx` + `deck_kit.py` + 真实 PDF/PNG 看图验收）**：
   - **Test A（Mode A + `.potx` 主办方模板新建）**：真实 `.potx` 无缝加载 + Okabe-Ito 柱顶标值矢量图 + KPI 卡片 + Takeaway 横幅 + 英文 `±` -> C14N `master_preserved=True`、`hard_blocker_count=0`、`status="completed"`、`self_check=PASS`，真实 PDF/PNG 逐页看图复核通过。
   - **Test B（Mode B `deck_kit.py` + 自定义 `.potx` 母版 + `--audit-existing`）**：自动接管 `deck_kit_provenance.json` -> C14N `master_preserved=True`、`hard_blocker_count=0`、`status="completed"`、`self_check=PASS`，真实 PDF/PNG 看图复核通过。
   - **Test C（Mode C `deck_kit.py` 外科手术编辑深色顶栏起始稿 + `--audit-existing`）**：`untouched_slides_preserved_pct=100.0%`、`collateral_damage=False`、深色顶栏白字无损、`hard_blocker_count=0`、`status="completed"`、`self_check=PASS`，真实 PDF/PNG 看图复核通过。
