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
- **`SKILL.md`**：精炼、指令优先的 3 命令极速执行协议（`<= 9 KB`），专为 Harbor / DeepSeek Harness（64 轮 / 900s 预算）降低调用摩擦，明确零 `null` 输出契约核验与诚实降级规范。
- **`scripts/inspect_workspace.py`（统一多源预检 + `--emit-skeleton` 骨架生成）**：一次性解析论文 PDF（`pymupdf -> pypdf -> pdftotext` 多级回退，自动识别加密/损坏/扫描低文本 PDF 并可选调用 `tesseract` OCR）、Markdown/TXT/LaTeX 提纲、CSV/TSV/JSON 数据表（自动绑定列头单位如 `MAE (eV)`/`Recall (%)` 与单元格数值）、独立图片、`.pptx` 模板（提取主题色、母版/版式/主题 XML SHA-256 指纹、`fc-list` 字体兼容矩阵与槽位完整性）以及已有起始稿 `starting_deck.pptx`（全量 `shape_id`/表格/图表/图片清单 + 7 类缺陷预检）；开启 `--emit-skeleton` 自动输出预填 `draft_deck_plan.json` 骨架（新建模式预挂页序与 CSV 数据源，编辑模式直接由缺陷诊断生成初始操作列表），显著减少规划轮次。
- **`scripts/extract_assets_and_data.py`（图表抽取与“可重绘 vs 仅原图引用”闸门）**：
  - 自动按图注几何坐标或显式 `bbox_norm` 裁剪 PDF 图表并纯 Pillow 去除白边；同步解析 CSV/TSV/JSON/Markdown 数据表为保留原始精度的 `data_manifest.json`。
  - 强制为每个视觉资产打标 `asset_kind`、`attribution`（`this_paper` / `prior_work` / `adapted_from_prior_work`）与 `redraw_policy`：仅在存在已核验数据表时允许 `redraw_native_chart` / `redraw_native_table`；位图无源数据、电镜实拍图与原理示意图严格锁定为 `quote_original_only`，从机制上杜绝捏造曲线。
- **`scripts/deck_engine.py`（双模式生成器、非破坏性外科手术编辑器与页级金标准输出）**：
  - 内置宽容 JSON 简写规范化器（自动兼容 `slide_type`/`role`/`points`/`notes` 字符串/`left`/`right`/`kpis`/`ops`/`rewrite_slide`/`edit_cell` 等常见简写），降低 Agent 调用失败率。
  - **高规格学术视觉工艺**：自动检测高校/会议模板深色顶栏与边角 Logo 避让区（深色顶栏自动切白字居中，浅色顶栏自动渲染章节眉标 Eyebrow Tag + 双色细线分割）；支持 2–4 张顶部强调色边条 KPI 指标卡片（`kpis`）与底部 Takeaway 结论横幅；全量文本 run 写入显式 `<a:latin>` + `<a:ea>` 双槽位字体 XML，确保中英混排零乱码。
  - **`create` 模式**：严格继承模板尺寸、母版、主题色系与页脚/页码槽位，自动清除空占位符；支持 10 类原生可编辑学术版式（含绑定已核验 CSV 的原生可编辑 OOXML 图表 `chart_with_takeaways`、原生表格与流程图）；内置中英混排宽度估算、字号可读性下限保护与基于 `fc-list` 的度量兼容字体解析（仅扫描页面正文而非文件路径）。
  - **`edit` 模式**：支持 15 种原子级局部编辑操作，完全不修改未涉及页面及母版/主题 XML，并输出结构化 `change_records`、`intended_modified_slide_ids` 以及机读/Markdown 双格式**页级金标准（`page_gold_standard.json/.md`）**与页级证据映射（`evidence_map.json/.md`）。
- **`scripts/version_diff.py`（多轮版本快照、规范化 XML 指纹与逐页 Diff/回退）**：
  - `snapshot` 保存不可变 `.pptx` 快照，采用 **C14N 规范化 XML 哈希（`ET.canonicalize`）+ 语义母版/主题一致性校验**（`<a:clrScheme>`、`<a:fontScheme>`、母版数与版式名），避免 `python-pptx`/`lxml` 重序列化空白或命名空间导致的误报，维护 `version_history.json` 与 `delivery_version`。
  - `diff` 基于持久 `slide_id` 对齐前后版本，输出 `deck_diff.json/.md`，给出母版/主题/版式无损证明与零连带损伤检测（`collateral_damage == false`）。
  - `rollback` 字节级 SHA-256 校验恢复任意历史快照并保留完整审计轨迹。
- **`scripts/render_and_audit.py`（隔离渲染、PDF 字体/图像一致性审计、硬阻断分级 12 项质检与零 `null` 契约装配）**：
  - 使用独立临时 profile（`-env:UserInstallation=...`）调用无头 LibreOffice 导出 `.pdf` 并经 `pdftoppm`/PyMuPDF 渲染逐页 `.png` 预览，同时执行 **`render.pdf_audit`** 逐页校验导出 PDF 的嵌入字体清单与图像留存一致性；无渲染器时诚实标记 `renderer_unavailable` 与 `status: "partial"`。
  - 严格区分**硬事实/结构阻断（`hard_blockers`）**与**温和建议（`warnings`）**：仅对真正矛盾的物理单位（`unit_mismatch`）、幻觉图表编号、词边界未填占位符（`TODO`/`TBD`/`Click to add text`，不误伤 `ectodomain` 等词）、母版损坏或连带误改执行硬阻断；编辑模式下自动保护未触及基准页不被连坐报错；内置全量 `output_contract` 语义别名映射、自动合并 `/app/work/extra_contract_fields.json` 与 `[CONTRACT_GAP]` 缺口告警，确保所有契约必填键零 `null`。
- **`scripts/run_pipeline.py`（Path A 声明式 + Path B `--audit-existing` 定制 `python-pptx` 双路径编排）与 `scripts/self_check.py`**：既支持标准声明式一键编排，也提供 Path B 逃生通道（直接对定制 `python-pptx` 成品执行快照/Diff、自动提取页级金标准与证据映射、渲染审计与零 `null` 契约装配），配套可复用独立自检脚本与 `references/page_gold_standard_template.md`。

### 2. 输入、输出与适用边界
- **输入**：论文 PDF、Markdown/TXT/LaTeX 提纲、CSV/TSV/JSON 数据表、独立图片、可选 `.pptx` 模板或已有起始演示文稿 `starting_deck.pptx`、任务约束（听众、时长、页数范围、语言与 `output_contract`）。
- **输出**：可编辑 `.pptx`（内嵌结构化备注）、`evidence_map.json/.md`、`speaker_notes.md`、`deck_diff.json/.md`、`version_history.json`、导出 `.pdf` 与 `previews/slide_*.png`、`qa_report.json` 及完整合规的 `result.json`。
- **适用边界与诚实降级**：纯 UTF-8 文本代码包，零外网依赖、零 NumPy 依赖；对缺图、位图无法取数、模板槽位不足、字体缺失、页数超限、加密/损坏/扫描 PDF 与渲染器缺失均有确定性检测与诚实降级输出。

---

## 三、好效果：能力对照与本地可复现验证记录

> **诚实声明**：官方 Harbor 三个固定案例及与基础 Agent 的正式对照分数由平台统一评测生成，本文**不编造任何官方基准分数**。以下仅报告我们在本地可控测试夹具（`local_test/run_all_tests.py`）上实跑通过的端到端、多轮局部编辑、中文双语、缺陷注入与边界异常回归验证结果。

### 1. 与基础 Agent（无 Skill 自由编码）的关键能力对比
| 真实科研痛点 | 基础 Agent 常见失败 | 加载 `academic-ppt-studio` 后的机制保障 |
|---|---|---|
| 图表插入与防伪 | 凭空画假曲线或把示意图当实验数据 | `Redraw-vs-Quote` 闸门：仅已核验 CSV/表格允许生成原生 OOXML 图表；位图/示意图强制原图纵横比锁定嵌入并打语义徽章 |
| 数值与精度保真 | 抄错数字、随手取整（`94.52% -> 95%`）或错单位（`ms -> s`） | 自动解析正文与表格列头单位，精准区分 `casual_rounding_drift` 与 `unverified_number_or_unit` 并阻断交付 |
| 已有稿件局部修改 | 改一页破坏母版配色、错改其他页或无法说清改了什么 | 15 种原子编辑操作 + `version_diff.py` 输出母版/主题 SHA-256 无损证明、逐页 diff 与零连带损伤校验 |
| 多轮迭代与回退 | 改坏后找不到上一版或版本混乱 | 不可变版本快照仓库 + `delivery_version` 标识 + 字节级 SHA-256 校验安全回退 |
| 导出渲染与异常兜底 | 缺字体/缺槽位/加密 PDF/无 LibreOffice 时崩版或静默失败 | `fc-list` 度量兼容字体映射、无占位符模板安全边距回退、12 项闭环质检与诚实 `partial/failed` 上报 |

### 2. 本地 6 大测试套件实跑结果（全部 0 失败通过）
1. **Suite 1（从零生成 E2E + 真实 PDF/PNG 导出视觉核查）**：输入 5 页合成电催化论文 PDF（含架构示意图、无源数据位图曲线、定量表与局限性章节）+ 已核验 CSV 数据表 + 自定义模板，生成 7 页覆盖 7 类版式（含 CSV 绑定的原生可编辑 OOXML 柱状图与位图原图锁定嵌入）的演示文稿。实测结果：原生可编辑 **7/7**、内容页证据覆盖 **100% (6/6)**、图表引用核验 **7/7**、定量数值与单位核验 **47/47**、真实导出 7 页 PDF/PNG 像素视觉质检与人工看图复核均 **0 Blocker / 0 Warning**，`result.json` 完整满足全部 `output_contract` 字段并通过 JSON Schema 校验。
2. **Suite 2（多轮非破坏性局部编辑 + 零连带损伤证明 + 安全回退）**：在含 7 类注入缺陷的 6 页起始稿上，预检 100% 检出全部 7 类缺陷；Round 1 外科手术修复后 **0 Blocker**，`deck_diff.json` 证明 `master_preserved: true`、`theme_preserved: true`、`layouts_preserved: true`、`collateral_damage: false`，未涉及的第 1、2、6 页 100% `unchanged`；Round 2 插页重排后 `slide_id` 精准对齐，随后 `rollback --to-version v1_repaired` 字节级 SHA-256 完全一致恢复并写入审计事件。
3. **Suite 3（中文 CJK 双语演示与 CSV 列头单位绑定）**：从中文 Markdown 提纲与中文表头 CSV 生成 4 页中文答辩 PPT，自动解析 CJK 字体并识别列头单位（`(%)`、`(eV)`、`(ms)`），质检 **0 Blocker / 0 Warning**。
4. **Suite 4（14 类缺陷注入负向拦截测试）**：向质检器集中注入 14 类典型学术/编辑硬错误，`render_and_audit.py` **14/14 全部精准拦截为 `hard_blocker`**。
5. **Suite 5（边界与异常降级回归）**：加密 PDF、损坏 PDF、纯图像扫描 PDF、零占位符极简模板（`insufficient_placeholders: true`）、缺失图片资产与无 LibreOffice 渲染环境均无未捕获异常，诚实输出受限状态与 `uncertainty` 说明。
6. **Suite 6（Harbor v2 工程加固专项）**：实测验证模板自带 8.0pt 页脚绝不误触发 `status="partial"`（保持 `status="completed"` 与 `hard_blocker_count=0`）、17 项自定义 `output_contract` 字段（含 `--extra-result-fields` 注入项）零 `null` 完整填充、`[CONTRACT_GAP]` 缺口告警准确触发、`inspect_workspace.py --emit-skeleton`（新建/编辑双模式骨架）+ 宽容 JSON 简写 + 一键 `run_pipeline.py`（含 `page_gold_standard.json/.md`）+ 独立 `self_check.py` 全链条 `PASS`。
