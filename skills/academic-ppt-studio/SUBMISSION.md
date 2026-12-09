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
4. **改一页破坏母版与无关页面**：对已有演示文稿做局部编辑时，常覆盖母版主题、误改前后未涉及页面或残留 `"Click to add text"` 空占位符，且多轮修改后无法回溯、比对或安全回退。
5. **跨平台导出崩版与字体漂移**：在无头 Linux/LibreOffice 导出 PDF 时缺失 Windows/macOS 专有字体导致文字溢出、图片拉伸变形或边缘裁切。
6. **演讲备注与证据链脱节**：备注缺失或机械复读页面要点，且缺少“每页内容 → 论文图/表/章节/页码”的结构化证据映射与可核验运行记录。

本课题聚焦**学术页面生成、受众/语言局部改写、图表数据绑定与原图引用决策、多轮版本迭代与逐页 diff/回退、模板约束与导出质检**这条可复跑、可独立复核的完整链路；不替代论文精读结论生成、科研绘图美学设计或通用学术润色，问题边界清晰、科研复现价值明确。

---

## 二、好作品：Skill 架构、关键流程、输入输出与适用条件

`academic-ppt-studio` 采用 **“统一多源预检 → 图表重绘/原图决策闸门 → 声明式双模式 OOXML 引擎（新建 + 非破坏性局部编辑）→ 版本快照/逐页 Diff/回退 → 隔离渲染与 12 项闭环质检”** 的五阶段工程架构，全部脚本零 NumPy/matplotlib 重依赖，在容器与本地环境均可稳定复跑。

### 1. 核心模块与创新能力
- **`SKILL.md`**：精炼的 **3 步单一黄金闭环协议（`<= 7.5 KB`）**，内置新建与编辑双模式紧凑 JSON 模板，专为 Harbor / DeepSeek Harness（64 轮 / 900s 预算）消除路径分叉与调用摩擦，明确零 `null` 输出契约核验与诚实降级规范。
- **`scripts/inspect_workspace.py`（统一多源预检 + `--emit-skeleton` 骨架生成）**：一次性解析论文 PDF（`pymupdf -> pypdf -> pdftotext` 多级回退，自动识别加密/损坏/扫描低文本 PDF 并可选调用 `tesseract` OCR）、Markdown/TXT/LaTeX 提纲、CSV/TSV/JSON 数据表（自动绑定列头单位如 `MAE (eV)`/`Recall (%)` 与单元格数值）、独立图片、`.pptx` 模板（提取主题色、母版/版式/主题 XML SHA-256 指纹、`fc-list` 字体兼容矩阵与槽位完整性）以及已有起始稿 `starting_deck.pptx`（全量 `shape_id`/表格/图表/图片清单 + 7 类缺陷预检）；开启 `--emit-skeleton` 自动输出预填 `draft_deck_plan.json`（编辑模式保持 `edit_operations: []` 干净无 `TODO` 泄漏，诊断建议归入 `_suggested_repairs_hint`）。
- **`scripts/extract_assets_and_data.py`（图表抽取与“可重绘 vs 仅原图引用”闸门）**：
  - 自动按图注几何坐标或显式 `bbox_norm` 裁剪 PDF 图表并纯 Pillow 去除白边；同步解析 CSV/TSV/JSON/Markdown 数据表为保留原始精度的 `data_manifest.json`。
  - 强制为每个视觉资产打标 `asset_kind`、`attribution`（`this_paper` / `prior_work` / `adapted_from_prior_work`）与 `redraw_policy`：仅在存在已核验数据表时允许 `redraw_native_chart` / `redraw_native_table`；位图无源数据、电镜实拍图与原理示意图严格锁定为 `quote_original_only`，从机制上杜绝捏造曲线。
- **`scripts/deck_engine.py`（双模式生成器、非破坏性外科手术编辑器与 *Nature* 级视觉工艺）**：
  - 内置宽容 JSON 简写规范化器，显著降低 Agent 构造 JSON 失败率；自动识别并替换老旧 Office 主题浑浊米黄底色（`#EEECE1`）与陈旧钢蓝默认柱色，统一采用清爽白/冰灰悬浮卡片（`#FFFFFF`/`#F8FAFC` + `#CBD5E1` `0.75 pt` 细边）、Okabe-Ito/*Nature* 学术配色图表（深藏蓝 `#1B365D`、学术青 `#0F766E`、暖琥珀 `#D97706` + 浅灰网格线 `#E2E8F0` + 粗体数据标签）以及左竖条强调式 Takeaway 结论横幅。
  - 自动检测高校/会议模板深色顶栏与边角 Logo 避让区（深色顶栏自动切白字居中且在编辑模式下完整保留白字属性，浅色顶栏自动渲染章节眉标 Eyebrow Tag + 双色细线分割）；支持 2–4 张顶部强调色边条 KPI 指标卡片（`kpis`）；全量文本 run 写入显式 `<a:latin>` + `<a:ea>` 双槽位字体 XML，原生图表支持自动继承页级 `evidence` 溯源标签。
  - **`create` 模式**覆盖 10 类原生可编辑学术版式；**`edit` 模式**覆盖 15 种原子级局部编辑操作（含全 4 坐标原子 `xfrm` 边界保护与原生 BODY 占位符防双项目符号处理），不修改未涉及页面及母版/主题 XML，并输出 `change_records`、`page_gold_standard.json/.md` 与 `evidence_map.json/.md`。
- **`scripts/version_diff.py`（多轮版本快照、规范化 XML 指纹与逐页 Diff/回退）**：
  - `snapshot` 保存不可变 `.pptx` 快照，采用 **C14N 规范化 XML 哈希（`ET.canonicalize`）+ 语义母版/主题一致性校验**（`<a:clrScheme>`、`<a:fontScheme>`、母版数与版式名），避免 `python-pptx`/`lxml` 重序列化空白或命名空间导致的误报，维护 `version_history.json` 与 `delivery_version`。
  - `diff` 基于持久 `slide_id` 对齐前后版本，输出 `deck_diff.json/.md`，给出母版/主题/版式无损证明与零连带损伤检测（`collateral_damage == false`）。
  - `rollback` 字节级 SHA-256 校验恢复任意历史快照并保留完整审计轨迹。
- **`scripts/render_and_audit.py`（隔离渲染、PDF 字体/图像一致性审计、硬阻断分级 12 项质检与零 `null` 契约装配）**：
  - 使用独立临时 profile（`-env:UserInstallation=...`）调用无头 LibreOffice 导出 `.pdf` 并经 `pdftoppm`/PyMuPDF 渲染逐页 `.png` 预览，同时执行 **`render.pdf_audit`** 逐页校验导出 PDF 的嵌入字体清单与图像留存一致性；无渲染器时诚实标记 `renderer_unavailable` 与 `status: "partial"`。
  - 严格区分**硬事实/结构阻断（`hard_blockers`）**与**温和建议（`warnings`）**：仅对真正矛盾的物理单位（`unit_mismatch`）、幻觉图表编号、词边界未填占位符（`TODO`/`TBD`/`Click to add text`，不误伤 `ectodomain` 等词）、母版损坏或连带误改执行硬阻断；编辑模式下自动保护未触及基准页不被连坐报错；内置全量 `output_contract` 语义别名映射、自动合并 `/app/work/extra_contract_fields.json` 与 `[CONTRACT_GAP]` 缺口告警，确保所有契约必填键零 `null`。
- **`scripts/run_pipeline.py`、`scripts/self_check.py` 与 `references/benchmark_and_eval_guide.md`**：提供一键串联构建/编辑、页级金标准、快照/Diff、渲染审计与零 `null` 契约装配的单一黄金编排器（自动合并 `/app/work/extra_contract_fields.json`），配套可供第三方评审独立复核 `/app/output` 的 `self_check.py`、页级金标准模板与可复用的 5 任务学术 PPT 评测规范。

### 2. 输入、输出与适用边界
- **输入**：论文 PDF、Markdown/TXT/LaTeX 提纲、CSV/TSV/JSON 数据表、独立图片、可选 `.pptx` 模板或已有起始演示文稿 `starting_deck.pptx`、任务约束（听众、时长、页数范围、语言与 `output_contract`）。
- **输出**：可编辑 `.pptx`（内嵌结构化备注）、`evidence_map.json/.md`、`speaker_notes.md`、`deck_diff.json/.md`、`version_history.json`、导出 `.pdf` 与 `previews/slide_*.png`、`qa_report.json` 及完整合规的 `result.json`。
- **适用边界与诚实降级**：纯 UTF-8 文本代码包，零外网依赖、零 NumPy 依赖；对缺图、位图无法取数、模板槽位不足、字体缺失、页数超限、加密/损坏/扫描 PDF 与渲染器缺失均有确定性检测与诚实降级输出。

---

## 三、好效果：能力对照与本地可复现验证记录

> **诚实声明**：官方 Harbor 三个固定案例及与基础 Agent 的正式对照分数由平台统一评测生成，本文**不编造任何官方基准分数**。以下仅报告我们在本地可控测试夹具（`local_test/run_all_tests.py`）上实跑通过的端到端、多轮局部编辑、中文双语、缺陷注入与边界异常回归验证结果。

### 1. 与基础 Agent（自由编写 `python-pptx`）及商用插件的本地可控对照（本地验证，非官方基准分）
| 考察维度 | 基础 Agent（无 Skill 自由编码） | 通用商用 AI 幻灯片插件 | 加载 `academic-ppt-studio` 后（本地 8 套件实测验证） |
|---|---|---|---|
| **视觉工艺与模板保真** | 易继承 Office 浑浊米黄底色、钢蓝默认柱图，或覆盖深色顶栏白字 | 常丢弃单位/会议母版，回导 `.pptx` 后版式难二次编辑 | 自动净化浑浊米黄底色为 `#FFFFFF`/`#F8FAFC` 悬浮卡 + *Nature* 藏蓝/青色图表；深色顶栏白字与 Logo 避让 100% 保持 |
| **图表重绘与防伪闸门** | 常从位图目测估算画假曲线，或将示意图误标实验数据 | 脱离源数据表生成装饰性假图表 | 二元 **Redraw-vs-Quote** 闸门：仅已核验 CSV/表格生成原生 OOXML 图表，位图/示意图强制锁定纵横比原图嵌入并打语义徽章 |
| **数值、单位与精度保真** | 易出现单位矛盾（`3.24 s` vs `3.24 ms`）或幻觉编号（`Fig. 99`） | 缺乏正文与表格列头单位交叉核验 | 绑定列头单位 + 等价单位标准化（`ug/mL==μg/mL`、`percent==%`）+ 派生差值验证，仅对真实矛盾单位 `unit_mismatch` 硬阻断 |
| **非破坏性编辑与版本回退** | 改一页易破坏母版/未改页，多轮迭代无法比对与回退 | 无逐页结构化 diff 与 SHA-256 回退机制 | 15 种原子编辑 + C14N XML/语义母版无损证明 + `slide_id` 逐页 diff + 字节级 SHA-256 安全回退，未改页零连带误报 |
| **可复核证据链与生态复用** | 缺页级金标准、渲染图像一致性和契约自检 | 闭源黑盒，无法在容器环境独立复跑复核 | 自动产出 `evidence_map`、`page_gold_standard`、`render.pdf_audit`、`self_check.py` 与可复用 5 任务评测规范 `references/benchmark_and_eval_guide.md` |

### 2. 本地 8 大回归测试套件实跑结果（全部 0 失败通过）
1. **Suite 1（从零生成 E2E + 真实 PDF/PNG 视觉核查）**：5 页合成电催化论文 PDF + CSV + 自定义模板 -> 7 页全原生可编辑（7/7）、100% 证据覆盖（6/6）、7/7 引用、47/47 数值单位、真实导出 7 页 PDF/PNG **0 Blocker / 0 Warning**，`status="completed"`。
2. **Suite 2（多轮非破坏性局部编辑 + 零连带损伤证明 + 安全回退）**：7/7 起始稿缺陷全检出；Round 1 仅修复第 3–5 页后 **0 Blocker**，`master_preserved=True`、`theme_preserved=True`、`collateral_damage=False`，未改第 1/2/6 页 100% `unchanged`；Round 2 插页重排后 `slide_id` 精准对齐，`rollback` 字节级 SHA-256 完全一致恢复。
3. **Suite 3（中文 CJK 双语演示与 CSV 列头单位绑定）**：4 页中文答辩 PPT（流程图 + 原生图表 + 中文三段式备注），自动解析 CJK 字体与列头单位，**0 Blocker / 0 Warning**。
4. **Suite 4（负向缺陷注入拦截测试）**：集中注入 13 类硬阻断（含矛盾 `unit_mismatch`、幻觉引用、母版损坏、连带误改等）+ 2 类数值建议告警（`casual_rounding_drift`、`unverified_number_or_unit`），全部 100% 精准分级拦截。
5. **Suite 5（边界与异常降级回归）**：加密/损坏/扫描 PDF、零占位符极简模板、缺图资产与无 LibreOffice 环境均无未捕获异常，诚实降级输出。
6. **Suite 6（Harbor v2 工程加固专项）**：8.0pt 机构页脚不触发误降级（`status="completed"`）、17 项自定义 `output_contract` 零 `null`、`[CONTRACT_GAP]` 告警、`--emit-skeleton`（编辑模式无 `TODO` 泄漏）、宽容简写、一键 `run_pipeline.py` 与独立 `self_check.py` 全通过。
7. **Suite 7（v3 视觉工艺、双槽位字体与 PDF 图像留存审计）**：验证 `<a:ea typeface="...">` XML、KPI 卡片/眉标/双色细线、等价单位与派生差值（`+3.37 pp`）、真实 PDF 嵌入字体清单与 `image_parity_ok=True`。
8. **Suite 8（v4/v5 深度取证回归 + *Nature* 级视觉看图验收）**：深色高校顶栏模板新建与局部编辑均保持 `#FFFFFF` 白字清晰对比度、清爽白/冰灰悬浮卡（无浑浊米黄底色）、*Nature* 藏蓝+青色原生柱图（自动继承页级 `evidence` 溯源）、未改无备注基准页零误阻断、XML 重序列化 C14N 母版无损证明、自动合并 `extra_contract_fields.json` 以及词边界 `TODO` 精准拦截（不误伤 `ectodomain`/`methodological`），实拍渲染 PNG 逐页人工视觉复核通过。
