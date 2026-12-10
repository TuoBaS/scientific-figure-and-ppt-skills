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

本作品采用**“三模式生物机制与通路绘图工作台（Mode A 声明式 JSON 引擎 + Mode B 可组合 `pathway_kit.py` BioRender/SBGN 编程库 + Mode C 通用外部 SVG 外科手术式编辑器）+ 首轮外部 SVG DOM 取证预检 + 6 级跨平台 PDF/PNG 渲染与双重闭环质检”**架构，一次性完整打通赛题提出的全部五大突破方向：

### 1. 五大突破方向落地实现
1. **生物实体与命名规范**：内置物种感知基因/蛋白书写规范（人类基因全大写斜体 *CCND1* / *MYC*，小鼠基因首字母大写斜体 *Akt1*，蛋白/激酶/复合物正体，复合物自动展示亚基如 `PI3K (p85 + p110α)`）、30+ 高频通路同义词消歧表（`AKT1/PKB`、`TP53/p53`、`EGFR/ERBB1` 等）以及 PTM 修饰徽章（`P`、`Ub`、`Ac`、`Me`）与残基位点（`Ser473`、`Thr308`、`Tyr705`、`Tyr1068`）标准化核验。
2. **SBGN 对齐的相互作用与不确定性语义**：支持 16 类标准调控语义，全部以**显式矢量几何图元**绘制端点（不依赖易在跨平台渲染器失效的 `<marker>` 或渐变滤镜）：激活/磷酸化实心三角箭头（`▶`）、抑制/负反馈高对比度猩红垂直 **T 形平头（`⊣`）**、酶促催化空心圆（`○`）、结合圆点对（`●—●`）、入核转运青色虚线折箭（`--->`）、转录激活启动子折箭（`↱`），并强制要求 `evidence_strength: "hypothesized"` 的推测边绘制为**虚线 + `?` 徽章**。
3. **亚细胞区室约束与拓扑布局引擎**：自动按“胞外空间 → 真实双层磷脂双分子层质膜（带自动跨膜受体开槽，支持 RTK 二聚体、7-TM GPCR、离子通道、细胞因子受体）→ 胞质多层级有向无环拓扑分层与重心对齐（外加嵌套细胞器：带折叠嵴线粒体、内质网、高尔基体、内体/囊泡）→ 带核孔复合体的双层核膜与 DNA 双链位点 → 生物学表型结局条”分层排版；负反馈环路自动路由至左右外侧专属回流通道，避免穿过信号级联核心区域。
4. **动态自洽图例与定量数据编码**：右侧 SBGN 图例完全依据图面实际出现的实体图元、边语义与定量映射动态生成，彻底消除“图面与图例不一致”；支持色盲友好的发散/顺序色标（`blue_white_red`、`purple_white_teal`、`sequential_ylorrd`）映射 `log2FC` 等定量列、自动 WCAG AA 文字反色、24 段显式矢量色条与显著性星号（`* / ** / ***`）及边宽权重映射，且逐一核对数据是否来源于真实输入表。
5. **分层可编辑 SVG 源文件、外科手术式编辑与 6 级导出质检**：
   - 输出语义分组清晰的可编辑 `.svg`（`layer-compartments` / `layer-membranes` / `layer-organelles` / `layer-edges` / `layer-nodes` / `layer-ptm-badges` / `layer-annotations` / `layer-legend`），保留全部真实可选中 `<text>` 与 `data-entity-id` / `data-interaction` 属性，可在 Illustrator / Inkscape / Figma / 浏览器中直接改字重导。
   - **Source-Preserving Edit 模式**：直接解析已有 `.svg`，支持 12 类原子编辑操作（改名/斜体、改色、增改 PTM 位点并自动重算标签框宽、翻转激活/抑制端点极性、插入药物抑制剂与 T-bar、增删节点与边、同步图例），完整保留未改动图层并输出 `change_records` 与 `pathway_diff.json`。
   - **6 级跨平台导出与双重 QA**：按 `rsvg-convert -> inkscape -> cairosvg -> headless chromium/edge/playwright -> pymupdf -> 诚实 renderer_unavailable 降级` 导出真矢量 PDF（保留可提取文字）与 2x 高清 PNG；同步执行 SVG DOM 语义审计（核验抑制边确实含 `data-glyph="tbar"`、假说边确实含 `stroke-dasharray`、节点无严重重叠、无越界裁切）与纯 Pillow 零 NumPy 视觉空白/黑屏检查。

### 2. 核心脚本与资源清单（全包 23 个纯 UTF-8 文本文件）
- `SKILL.md`（`< 8.5 KB`）：清晰高密度的 **3 模式 Harbor 路由协议**（Mode A 声明式 JSON、Mode B 可组合 `pathway_kit.py` 附精简 15 行范例、Mode C 外部 SVG 外科手术式编辑）与**强制 2 轮视觉自省闭环**，内联完整核心字段与零 `null` 契约规范。
- `GITHUB_URL.txt`：内置免登录可访问的公开 GitHub 作品直达链接。
- `scripts/common_utils.py`：纯 Python 3 标准库核心（零 NumPy / matplotlib 依赖），内置生物学本体、同义词与希腊字母/单位等价归一化器（`NF-κB <-> NF-kappaB`、`μM <-> uM`、`μg/mL <-> ug/mL`、`°C <-> degC`、`p-AKT <-> AKT1`）、严格词边界占位符检测（避免 `ectodomain` / `cytodomain` 误触发 `TODO`）、色盲友好色标、中英文字宽换行计算及宽容简写 JSON 规范化器 `normalize_pathway_spec`。
- `scripts/inspect_materials.py`：支持多页 PDF 全量索引（最高 100 页）、定量表描述统计（`mean`/`sd`/`n`/`min`/`max`/`unit`）以及 **Turn-1 外部 SVG DOM 全量取证清单（`<stem>_svg_inventory.json`）**，完整提取任意外部 SVG 的 `viewBox`、CSS `<style>` 类、字体、`<marker>`、`inkscape:label` 图层、`<text>`/`<tspan>` 坐标与矢量路径。
- `scripts/validate_pathway.py`：亚秒级预编译生物学与溯源门禁，严格分离硬阻塞项与高优先级建议告警，杜绝假阳性误中止出图。
- `scripts/build_pathway_svg.py`（**Mode A**）：BioRender 级声明式分层 SVG 引擎，支持自动去重 SBGN 图例、加粗高对比度猩红 T-bar、贴合受体真实轮廓的箭头锚点与数据徽章避让，同步产出 `evidence_map.json/.md`、`pathway_gold_standard.json/.md` 与 `pathway_diff.json`。
- `scripts/pathway_kit.py`（**Mode B**）：零第三方依赖的可组合 BioRender/SBGN 编程库（`PathwayCanvas` + `EvidenceTracker`），面向复杂一手生物学论文图（如双细胞免疫突触、CRISPR 核糖核蛋白复合物、多细胞器交互与定量 `log2FC` 色条），提供水平/垂直磷脂双分子层、折叠嵴线粒体、核孔双层核膜、内质网/高尔基体、RTK 二聚体、斜体 DNA 基因位点、自动去重图例并一键导出 `/app/work/provenance.json`。
- `scripts/svg_surgical.py`（**Mode C**）：通用外部 SVG 外科手术式编辑器（兼容 BioRender、Inkscape、Illustrator、Matplotlib 及手写 SVG），支持按 `target_id` / `inkscape:label` / `match_text` / `regex_text` / CSS `selector` 精准定位，执行改字、改色（含内联 `style`）、极性翻转（自动注入/绘制猩红 T-bar）、叠加 PTM 徽章、补加图例与字体归一，并基于规范化 XML（`ET.canonicalize`）SHA-256 精确计算未改动图层无损率 `untouched_xml_preservation_pct` 与 `collateral_damage_count`。
- `scripts/render_and_audit.py`、`scripts/run_pipeline.py`、`scripts/self_check.py`：6 级 PDF/PNG 导出、新增非阻塞视觉工艺指标 `visual_craft_metrics`（`duplicate_legend_entries` / `edge_badge_collisions` / `text_overlap_pairs` / `untouched_xml_preservation_pct`）、自动加载 `provenance.json` / `pathway_diff.json` / `extra_contract_fields.json`、40+ 语义别名零 `null` 装配与独立零依赖自检工具。
- `references/`（7 份可复用 Schema、绘图规范、异常处理与 **6 场景机制图基准评测指南 `benchmark_and_eval_guide.md`**）与 `examples/`（3 份显式标注为示例的最小可运行范例）。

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

### 2. 本地 9 大组全链路、三模式验证、视觉审图与缺陷回归实测结果（100% 通过）
在独立 `local_test/run_all_tests.py` 套件（对应 `references/benchmark_and_eval_guide.md` 评测矩阵）中完成全部 **9/9 组**自动化与人工逐图 PNG 视觉核验：

| 本地测试套件（非官方评测） | 考察核心能力 | 关键可核验指标 | 实测结果 |
|---|---|---|---|
| **Test 0（最小示例 + 无渲染器降级）** | 端到端闭环与缺失渲染器诚实降级 | 正常出图 `status="completed"`；无渲染器 `render_status="renderer_unavailable"`, `status="partial"` | **PASS** |
| **Test 1（Mode A 多区室 RTK/PI3K/AKT/线粒体/核 + `log2FC`）** | 跨膜开槽、折叠嵴、核孔转运、定量色条、14 项契约零 `null` | SVG `1480×1282`、PNG `2960×2564`、1 页矢量 PDF、14/14 契约非空、`hard_blocker_count=0` | **PASS**（PNG 人工审图确认） |
| **Test 2（Mode A `edit` 局部改图）** | 5 项原子修改 + `ET.canonicalize` 未改动图层无损校验 | `5/5` 编辑生效、**55/56** 未改动 `<g>` 规范化 XML 完全一致、`pathway_diff.json` 完整 | **PASS**（PNG 人工审图确认） |
| **Test 3（Mode A 中英双语 CJK 炎症耐药机制）** | CJK 字体栈、基因斜体（*MYC*/*BCL2*）、中文 SBGN 图例 | 零乱码、零重叠、`SOCS3` 负反馈 T-bar 与假说 `?` 边清晰、`status="completed"` | **PASS**（PNG 人工审图确认） |
| **Test 4（缺陷注入 + DOM 篡改 + 异常 PDF + 契约缺口）** | 极性反转/篡改拦截、加密/损坏 PDF 安全诊断、简写 JSON、`[CONTRACT_GAP]` | 4/4 硬阻塞 + 3/3 高优告警全捕获、DOM 篡改 3/3 捕获、加密/损坏 PDF 零崩溃、20/20 契约非空 | **PASS** |
| **Test 5（等价符号/单位 + 手写定制 SVG 审计 + 无 `pHYs` PNG）** | `ectodomain` 零误报、希腊/SI 单位等价、定制双细胞突触 SVG、无 `pHYs` 高清 PNG | `ectodomain`/`TGF-β1`/`NF-κB`/`uM`/`degC` 0 误报，真实 `TODO` 仍拦截；2400×1440 无 `pHYs` PNG 0 错 | **PASS**（PNG 人工审图确认） |
| **Test 6（Mode A 视觉修复 + 格式化标签/核转位 + 18 页 PDF）** | 去重图例、加粗猩红 T-bar 徽章避让、受体轮廓贴合、18 页索引、自动加载 `extra_contract_fields.json` | `duplicate_legend_entries=0`、18/18 页索引、`hard_blocker_count=0`, `status="completed"`、极性反转仍硬拦截 | **PASS**（PNG 人工审图确认） |
| **Test 7（Mode B 可组合 `pathway_kit.py` 免疫检查点图）** | 双垂直磷脂膜、肿瘤–T 细胞免疫突触、折叠嵴线粒体、`log2FC` 色条、自动加载 `provenance.json` | PNG `2880×1760`、`hard_blocker_count=0`、`duplicate_legend_entries=0`、`edge_badge_collisions=0`、`text_overlap_pairs=0` | **PASS**（PNG 人工审图确认） |
| **Test 8（Mode C 通用外部 Inkscape/BioRender SVG 手术编辑）** | 首轮 DOM 取证清单 + 按 `match_text`/`target_id`/`inkscape:label` 执行 5 项原子改图 + C14N SHA-256 校验 | `5/5` 生效、**`untouched_xml_preservation_pct=100.0%`**、**`collateral_damage=False`**、`hard_blocker_count=0` | **PASS**（PNG 人工审图确认） |

#### 本地设计消融对比（仅限本地测试夹具，不代表官方分数）
- **显式矢量端点 vs. `<marker>` + `<linearGradient>`**：早期在 PyMuPDF 兜底渲染测试中发现 `<linearGradient>` 会变黑、`<marker>` 箭头会消失；改为显式矢量 `<polygon>`/`<line>`/`<circle>` 与 24 段矢量色条后，跨 Chrome / rsvg / Inkscape / PyMuPDF 渲染一致性达到 100%。
- **词边界正则 + 高优先级非中止告警 vs. 严格全硬阻塞**：引入 `\b(TODO|TBD)\b` 与等价生物符号归一化，并将格式化显示名、取整数值与跨区室转位降级为高优先级告警后，Test 5/6 本地假阳性中止率由 100% 降至 **0%**，同时 Test 4B/6B 真实因果极性反转拦截率保持 **100%**。
- **规范化 XML 校验（`ET.canonicalize`）vs. 原始字符串哈希**：消除 `ET.tostring` 属性重排引发的编辑误报，Test 2 精确验证 **55/56** 未改动分组位级等价。
