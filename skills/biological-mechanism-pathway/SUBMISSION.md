# 作品说明：生物机制图与通路图绘制 Skill（`biological-mechanism-pathway`）

- **赛题 ID**：`challenge-83d4f050`（生物机制图与通路图：生物机制与通路图绘制 Skill）
- **作者**：咕咕嘎嘎
- **GitHub 公开链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/biological-mechanism-pathway

---

## 一、好任务：解决什么真实科研痛点，为什么值得做？

生物机制图与信号通路图绝非装饰性插画，而是科研论文中**每一条箭头、每一个定位都可被逐条质疑的机制陈述**。读者会依据一张通路图直接判断：参与分子的实体身份（基因、蛋白、激酶、复合物、小分子药物或细胞类型）是否准确、上下游调控极性（激活、抑制、磷酸化、催化、转运、转录）是否可区分、跨膜与亚细胞区室定位是否符合细胞生物学事实、图面色彩/线宽/星号所编码的定量数据是否与原始实验数据表一致、以及哪些连接是实验已证实、哪些只是假说推测。

现有基础 Agent 或通用绘图脚本在绘制生物机制图时，普遍存在 6 类高频硬伤：
1. **激活与抑制混画、因果极性颠倒**：所有边都画成同一种普通箭头，不区分激活三角箭头（`▶`）与抑制 T 形平头（`⊣`），甚至将文献中的抑制关系反画为激活。
2. **亚细胞区室错位与命名混乱**：把跨膜受体（RTK / GPCR）画在胞质或细胞核内，把基因名与蛋白名混排而不遵循物种斜体规范，或将同义词（如 `AKT1` 与 `PKB`）重复画成两个孤立节点。
3. **证实机制与假说推测不加区分**：把论文中带有“may / putative / 推测 / 尚待验证”措辞的假说分支画成实线确认箭头，误导读者。
4. **图例缺失或与数据编码脱节**：画了颜色或线宽却无图例，或图面 `log2FC` / 显著性星号无法追溯到真实源数据表。
5. **只出位图、无法局部修改**：仅生成一张不可编辑的位图截图或无语义分层的路径堆砌，科研人员无法打开源文件修改一个残基位点或补加一个抑制剂后重新导出。
6. **缺乏可复核追溯链与异常处理**：图面实体与边找不到原论文页码/表格依据，遇损坏/加密 PDF 或缺失渲染器时盲目编造或崩溃。

本作品严格聚焦赛题边界——**从真实科研材料（论文 PDF、中英文机制笔记、定量源数据表 `.csv/.tsv/.json` 或已有 `.svg` 图稿）到分层可编辑 SVG 源文件、矢量 PDF / 高清 PNG 导出件与全要素可核验追溯链的完整闭环**；不越界承担统计分析或论文写作润色，精准命中赛题三大核心判据：**实体与边可溯源、图例/数据映射自洽、他人可直接打开源文件改字改边并重新导出**。

---

## 二、好作品：Skill 架构、五大突破方向与工程创新

本作品采用**“声明式生物通路中间表示（`pathway_spec.json`）+ 预编译生物学语义与溯源门禁 + 纯 Python 零 NumPy BioRender 级分层矢量 SVG 引擎（支持新建与外科手术式编辑）+ 6 级跨平台 PDF/PNG 渲染与 DOM+视觉双闭环质检”**架构，一次性完整打通赛题提出的全部五大突破方向：

### 1. 五大突破方向落地实现
1. **生物实体与命名规范**：内置物种感知基因/蛋白书写规范（人类基因全大写斜体 *CCND1* / *MYC*，小鼠基因首字母大写斜体 *Akt1*，蛋白/激酶/复合物正体，复合物自动展示亚基如 `PI3K (p85 + p110α)`）、30+ 高频通路同义词消歧表（`AKT1/PKB`、`TP53/p53`、`EGFR/ERBB1` 等）以及 PTM 修饰徽章（`P`、`Ub`、`Ac`、`Me`）与残基位点（`Ser473`、`Thr308`、`Tyr705`、`Tyr1068`）标准化核验。
2. **SBGN 对齐的相互作用与不确定性语义**：支持 16 类标准调控语义，全部以**显式矢量几何图元**绘制端点（不依赖易在跨平台渲染器失效的 `<marker>` 或渐变滤镜）：激活/磷酸化实心三角箭头（`▶`）、抑制/负反馈高对比度猩红垂直 **T 形平头（`⊣`）**、酶促催化空心圆（`○`）、结合圆点对（`●—●`）、入核转运青色虚线折箭（`--->`）、转录激活启动子折箭（`↱`），并强制要求 `evidence_strength: "hypothesized"` 的推测边绘制为**虚线 + `?` 徽章**。
3. **亚细胞区室约束与拓扑布局引擎**：自动按“胞外空间 → 真实双层磷脂双分子层质膜（带自动跨膜受体开槽，支持 RTK 二聚体、7-TM GPCR、离子通道、细胞因子受体）→ 胞质多层级有向无环拓扑分层与重心对齐（外加嵌套细胞器：带折叠嵴线粒体、内质网、高尔基体、内体/囊泡）→ 带核孔复合体的双层核膜与 DNA 双链位点 → 生物学表型结局条”分层排版；负反馈环路自动路由至左右外侧专属回流通道，避免穿过信号级联核心区域。
4. **动态自洽图例与定量数据编码**：右侧 SBGN 图例完全依据图面实际出现的实体图元、边语义与定量映射动态生成，彻底消除“图面与图例不一致”；支持色盲友好的发散/顺序色标（`blue_white_red`、`purple_white_teal`、`sequential_ylorrd`）映射 `log2FC` 等定量列、自动 WCAG AA 文字反色、24 段显式矢量色条与显著性星号（`* / ** / ***`）及边宽权重映射，且逐一核对数据是否来源于真实输入表。
5. **分层可编辑 SVG 源文件、外科手术式编辑与 6 级导出质检**：
   - 输出语义分组清晰的可编辑 `.svg`（`layer-compartments` / `layer-membranes` / `layer-organelles` / `layer-edges` / `layer-nodes` / `layer-ptm-badges` / `layer-annotations` / `layer-legend`），保留全部真实可选中 `<text>` 与 `data-entity-id` / `data-interaction` 属性，可在 Illustrator / Inkscape / Figma / 浏览器中直接改字重导。
   - **Source-Preserving Edit 模式**：直接解析已有 `.svg`，支持 12 类原子编辑操作（改名/斜体、改色、增改 PTM 位点并自动重算标签框宽、翻转激活/抑制端点极性、插入药物抑制剂与 T-bar、增删节点与边、同步图例），完整保留未改动图层并输出 `change_records` 与 `pathway_diff.json`。
   - **6 级跨平台导出与双重 QA**：按 `rsvg-convert -> inkscape -> cairosvg -> headless chromium/edge/playwright -> pymupdf -> 诚实 renderer_unavailable 降级` 导出真矢量 PDF（保留可提取文字）与 2x 高清 PNG；同步执行 SVG DOM 语义审计（核验抑制边确实含 `data-glyph="tbar"`、假说边确实含 `stroke-dasharray`、节点无严重重叠、无越界裁切）与纯 Pillow 零 NumPy 视觉空白/黑屏检查。

### 2. 核心脚本与资源清单（全包 20 个纯 UTF-8 文本文件）
- `SKILL.md`（`< 8.5 KB`）：精简高效的 Harbor 标准执行协议，同时支持 **Path A（声明式新建/编辑）** 与 **Path B（`--audit-existing` 定制/直接编辑 SVG 逃生通道）**，明确硬阻塞项与零 `null` 契约规范。
- `GITHUB_URL.txt`：内置免登录可访问的公开 GitHub 作品直达链接。
- `scripts/common_utils.py`：纯 Python 3 标准库核心（零 NumPy / matplotlib 依赖），内置生物学本体、同义词与希腊字母/单位等价归一化器（`NF-κB <-> NF-kappaB`、`μM <-> uM`、`μg/mL <-> ug/mL`、`°C <-> degC`、`p-AKT <-> AKT1`）、严格词边界占位符检测（避免 `ectodomain` / `cytodomain` 误触发 `TODO`）、色盲友好色标、中英文字宽换行计算及宽容简写 JSON 规范化器 `normalize_pathway_spec`。
- `scripts/inspect_materials.py`：支持 PDF（`pymupdf -> pypdf -> pdftotext` + 加密/损坏/扫描识别）、Markdown/文本、CSV/TSV/JSON 定量表与已有 `.svg` 全量预检，并提供 `--emit-skeleton` 一键生成预填充 `draft_pathway_spec.json`。
- `scripts/validate_pathway.py`：亚秒级预编译生物学与溯源门禁，严格区分 `HARD_BLOCKER_CODES` 与建议性告警。
- `scripts/build_pathway_svg.py`：BioRender 级新建与外科手术式编辑 SVG 引擎，同步产出 `evidence_map.json/.md`、`pathway_gold_standard.json/.md` 与 `pathway_diff.json`。
- `scripts/render_and_audit.py`、`scripts/run_pipeline.py`、`scripts/self_check.py`：6 级导出、支持 SVG `transform` 感知与高像素 PNG 无 `pHYs` 零误报的 DOM+视觉 QA、Path B `--audit-existing` 定制 SVG 审计与自动文本差分、支持 40+ 语义别名与 `--extra-result-fields` / `[CONTRACT_GAP]` 告警的 `result.json` 装配、1 命令全链路编排与独立零依赖自检工具。
- `references/`（6 份 Schema 与规范文档）与 `examples/`（3 份显式标注为示例的最小可运行范例）。

---

## 三、好效果：本地全链路实测、视觉审图与缺陷拦截记录

> **诚实声明**：官方 Harbor 三个固定案例与基础 Agent 的正式对照得分由平台评测系统独立运行生成，本文**绝不编造任何官方基准分数**。以下仅报告我们在本地独立夹具（`local_test/`，不随提交包上传）上的真实端到端测试、PNG 逐图人工视觉核验与负面缺陷注入拦截实测记录。

### 1. 加载本 Skill 相比基础 Agent 的核心可验证增益
| 维度 | 基础 Agent 常见短板 | 加载 `biological-mechanism-pathway` 后的确定性保障 |
|---|---|---|
| 实体与区室准确性 | 跨膜受体画进核内/胞质、基因未斜体、同义词重复 | 物理区室硬门禁 + 物种斜体规范 + 同义词消歧 + 磷脂双分子层自动开槽跨膜绘制 |
| 调控语义与不确定性 | 激活与抑制同用箭头、假说画成实线 | SBGN 显式矢量 T-bar (`⊣`) vs 三角箭头 (`▶`) + 假说边强制虚线与 `?` 徽章 + 引文极性一致性校验 |
| 定量编码与图例自洽 | 图例缺失、色彩数值与源表不一致 | 源数据表数值逐项溯源 + 动态生成与图面 1:1 对应的 SBGN 图例与 24 段矢量色条 |
| 可编辑性与局部改稿 | 只给位图或整图重画破坏原版式 | 语义分层可编辑 SVG + `edit` 模式原子修改 + `change_records` 与 `pathway_diff.json` 留痕 |
| 导出可靠性与契约完整性 | 无渲染器崩溃、必填契约字段返回 `null` | 6 级跨平台 PDF/PNG 导出与诚实 `partial` 降级 + 40+ 别名映射与 `[CONTRACT_GAP]` 零 `null` 校验 |

### 2. 本地 6 大组全链路、视觉审图与缺陷回归实测结果（100% 通过）
在独立 `local_test/run_all_tests.py` 套件中完成全部 6 组自动化与人工逐图 PNG 视觉核验：
- **Test 0（最小示例端到端 + 无渲染器诚实降级验证）**：`examples/illustrative_pathway_spec.json` 一键跑通生成可编辑 SVG、矢量 PDF 与 2x PNG，`hard_blocker_count=0`、`status="completed"`；开启 `--simulate-no-renderer` 后诚实输出 `render_status="renderer_unavailable"` 与 `status="partial"` 并在 `uncertainty` 披露原因。
- **Test 1（多区室 RTK / PI3K / AKT / 线粒体 / 细胞核 + 定量蛋白质组学 `log2FC` 编码全链路 + PNG 视觉审图）**：从 3 页合成论文 PDF 与 10 行 `diff_expr.csv` 自动预检并挖掘 17 个候选实体与 `Tyr1068 / Ser473 / Thr308 / Tyr705` PTM 位点；生成 `1480×1282` 分层 SVG、`1` 页真矢量 PDF 与 `2960×2564` 高清 PNG；人工审图确认磷脂双分子层 EGFR 开槽、带折叠嵴线粒体 BCL-2、核孔 STAT3 虚线入核、斜体 *CCND1* 基因折箭、S6K1 左侧外通道 T-bar 负反馈、发散红蓝色条与显著性星号全部清晰无遮挡，14 项 `output_contract` 字段零 `null`，`status="completed"`。
- **Test 2（`edit` 模式外科手术式修改已有通路 SVG + PNG 视觉审图）**：在 Test 1 成品 `.svg` 基础上执行 5 项原子编辑（新增小分子抑制剂 `Alpelisib (IC50 = 5 nM)`、补加猩红 T-bar 抑制边 `Alpelisib ⊣ PI3K`、将 `AKT1` PTM 标签由 `Ser473` 修订为 `Thr308/Ser473` 并自动加宽标签框、更新标题并同步图例）；`5/5` 编辑生效并写入 `pathway_diff.json`，未改动区室与节点 100% 完好保留，人工审图无溢出重叠，`status="completed"`。
- **Test 3（中英双语 CJK 炎症耐药机制通路图 + PNG 视觉审图）**：直接解析中文机制 Markdown（`IL-6 / IL-6R / JAK2 / STAT3 (Tyr705) / NF-κB (p50+p65) / SOCS3 负反馈 / *MYC* & *BCL2* 转录 / 线粒体代谢重编程假说分支`），渲染全中文图例与中英混排标签，人工审图确认零乱码、零重叠、中文清晰锐利，`status="completed"`。
- **Test 4（负面缺陷注入、SVG 篡改审计、异常 PDF、简写 JSON 与 `[CONTRACT_GAP]` 契约回归）**：
  - **4A**：一次性注入 7 类生物学与契约硬缺陷（极性反转、跨膜受体误入核内、基因误入胞外、幻觉实体 `FAKEGENE99`、幻觉位点 `Ser999`、幻觉数值 `9.99`、占位符残留、悬空边、手动图例漏项）——校验器 **7/7 全部精准拦截**。
  - **4B**：直接篡改 SVG XML（抑制边改为三角箭头、假说边移除虚线、制造重叠节点）——SVG DOM 审计 **3/3 全部捕获**。
  - **4C**：密码加密 PDF 与损坏 PDF 均安全识别为 `encrypted` / `corrupt_or_unreadable`，零崩溃。
  - **4D**：宽容简写 JSON（`nodes`/`edges`/`from`/`to`/字符串 `ptm`）无摩擦通过；20 字段自定义 `output_contract` 缺省定制键精准打印 `[CONTRACT_GAP]`，补全 `--extra-result-fields` 后 20/20 非空零告警通过。
- **Test 5（v2 零误报增强、Path B `--audit-existing` 定制 SVG 逃生通道与无 `pHYs` 高清 PNG 验证）**：
  - **5A+5B**：含 `ectodomain` / `cytodomain` / `autodomain` 生物学词汇与等价符号/单位（`TGF-β1 <-> TGF-beta1`、`NF-κB <-> NF-kappaB`、`p-AKT (S473) <-> AKT1 (Ser473)`、`uM <-> μM`、`ug/mL <-> μg/mL`、`degC <-> °C`、`−1.85 <-> -1.85`）的通路 **0 误报通过**（`status="completed"`），同时真实独立 `TODO` 仍 100% 拦截。
  - **5C**：直接手绘含 `<g transform="translate(...)">` 的双细胞免疫突触定制 SVG（`Tumor Cell ↔ CD8+ T Cell`）经 `run_pipeline.py --audit-existing` 一键产出矢量 PDF、2400×1440 高清 PNG（经人工审图确认清晰）、`evidence_map`、`pathway_gold_standard` 与 10/10 非空 `result.json`；配合 `--starting-svg` 自动检测直接改图差异并生成 `pathway_diff.json`。
  - **5D**：剥离 `pHYs` DPI 元数据的 `2400×1440` 高分辨率 PNG 经视觉质检 **0 错误通过**。
