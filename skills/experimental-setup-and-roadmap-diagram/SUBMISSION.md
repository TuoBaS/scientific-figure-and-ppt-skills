# 实验装置图与技术路线图 Skill 提交说明

- **作者**：咕咕嘎嘎
- **Skill 名称**：`experimental-setup-and-roadmap-diagram`
- **版本**：`3.0.0`
- **GitHub 公开作品链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram

---

## 一、好任务：直击科研装置图、生物流程与技术路线图的核心痛点

在撰写实验方法、基金申请、组会汇报与论文配图时，科研人员必须把“**装置怎么搭、实验步骤怎么走、物料/光路/电信号或生物调控信号从哪来到哪去、技术路线分几个阶段、实测源数据与装置如何呼应**”准确无歧义地可视化。这类图稿不是装饰性插图，而是实验条件与研究方案的视觉契约——部件漏画、连接凭空补齐、箭头指反、物理单位错标（如 `532 nm` 错写为 `532 μm`），或实测子图数据偏离源表，都会直接改变原材含义。

通用基础 Agent 在此类任务上普遍暴露出五类高频失效：
1. **实体与来源失锚**：部件名称、数量、实验参数与原论文 PDF/方法文本不一致，或脑补输入未说明的管路与阀门。
2. **多模态流向与生物调控混乱**：光路、气液路、供电、控制信号、尾气排放以及生物信号激活（`->`）/抑制（`-|`）/磷酸化（`+P`）缺乏清晰视觉编码，箭头反向且缺图例核对。
3. **图文双面板割裂**：面对“装置/生物流程 + 真实源数据图表”复合图需求，易退化为失真脚本或手写假数据，缺乏从源 CSV/TSV/JSON 直出的可编辑矢量联动。
4. **不可编辑与中文导出方框**：只交付栅格截图或文字转曲，缺失中文字体回退栈导致导出出现豆腐块（`□□□`）；修改已有 SVG 时易破坏未涉及图层。
5. **自检缺位或误判自损**：缺少自动化物理单位/连接/碰撞质检，或者把次要排版微调误判为严重失败。

本课题聚焦“**实体可溯源、连接与顺序成立、源数据真实映射、分层可编辑且可独立复跑**”，严格守住科研绘图边界（不做数值拟合与方案科学性裁决，不做整篇论文排版），具有清晰的科研实用价值与可复核判据。

---

## 二、好作品：双路径架构（结构化 IR + Path B 定制逃生舱）与校准质检闭环

本作品以纯 Python 标准库为核心引擎（零 NumPy/matplotlib ABI 风险），通过“**Step 1 源材料探查 -> Step 2 双路径成图/保真编辑 -> Step 3 多级渲染、校准质检、金标准与零空值打包**”形成完整工程体系：

### 2.1 基础 Agent vs 加载本 Skill 能力对比

| 能力维度 | 基础 Agent（无 Skill 常见表现） | 加载本 Skill（v2.0 工程机制） |
|---|---|---|
| **源材料与数据探查** | 凭片段记忆或标题推测装置与参数，易遗漏 PDF 深页条件或 CSV 列名 | `inspect_case.py` 支持最高 **100 页全量 PDF 分页索引**（输出 `/app/work/<stem>_indexed_text.txt`）、CSV/TSV 表格与已有 SVG 探查；编辑骨架输出干净的 `"operations": []` 与提示字段，杜绝注入字面 `TODO` 占位符 |
| **结构化中间表示** | 直接手写零散 SVG 坐标，布局易冲突且难以核对 | 采用**实体—连接—步骤—流向**标准 IR（支持宽松别名归一化），将语义溯源与几何布图解耦 |
| **专业图元与多模态表达** | 退化为单调矩形与统一黑线，难区分光/气/电/信号/生物调控 | 内置 **38+ 科研仪器与生物湿实验矢量图元**（含细胞培养皿、磷脂双分子层、蛋白激酶、基因位点）及 **13 种色盲安全多模态线型**（含生物激活 `->`、抑制 T 型头 `-|`、磷酸化 `+P` 徽章）与自动同步图例 |
| **源数据联动子图** | 另开 matplotlib 易遇环境/字体报错，或仅画示意曲线 | 内置纯 Python 可编辑矢量 `data_panel`，直接读取真实 `.csv`/`.tsv`/`.json` 绘制带误差棒与数据标注的柱状/折线/散点 `(b)` 子图，与 `(a)` 装置/流程无缝同画布输出 |
| **已有 SVG 保真编辑** | 整图重绘导致原图布局、配色与未修改层丢失 | `edit_svg.py` 基于 **规范化 XML（`ET.canonicalize`）SHA-256** 校验未涉及 `<g>` 图层，彻底消除属性重排或空白差异导致的误报，并输出 `change_records.json` 与 `svg_diff.json` |
| **极端定制图逃生能力** | 受限于固定模板，复杂生物机制图易表达受阻 | 提供 **Path B `--mode audit-existing`**：允许 Agent 按需直接编写或精修定制 SVG，仍一键享受多级 PDF/PNG 导出、图层差异比对、校准质检、金标准与 `result.json` 封装 |
| **质检与交付契约** | 无自动化核验，或因轻微告警误标 `partial`、`output_contract` 留空 `null` | 精准区分硬阻断项与建议性警告：仅对真正的物理量纲矛盾（`PHYSICAL_UNIT_CONTRADICTION`，如 `mV` vs `mA`）、字面整词占位符（`TODO`/`TBD`）或极端裁切/严重重叠阻断，格式差异与编辑/Path B 定制图例降级为建议告警；自动加载 `/app/work/extra_contract_fields.json` 并在零硬阻断时返回 `status="completed"` |

### 2.2 核心模块与可复用资产

- **`scripts/inspect_case.py`**：探查 `/input` 全部真实文件（PDF/MD/CSV/TSV/JSON/SVG），诚实报告损坏或加密文件而不崩溃，输出 `case_manifest.json` 与 `--emit-skeleton` 预填 IR/编辑草稿。
- **`scripts/symbols.py` + `scripts/build_diagram.py`**：38+ 纯 Python 矢量图元库、9 层语义可编辑 SVG 引擎（文字绝不转曲、`fc-list`/系统字体发现中英回退栈）、障碍物感知正交/直光路由、外置闭环反馈走廊、局部放大插图（Inset）与纯 Python CSV/JSON 源数据子图 `data_panel`。
- **`scripts/edit_svg.py`**：声明式手术级 SVG 编辑器，保留全部未修改 `<g>` 图层的 SHA-256 一致性并记录完整修改日志与差异报告。
- **`scripts/render_and_audit.py` + `scripts/run_pipeline.py`**：多级导出（`rsvg-convert` -> `inkscape` -> `cairosvg` -> 无头 `chromium`/`chrome`/`msedge` -> `pymupdf` -> 诚实 `renderer_unavailable`）、校准 DOM/单位/Pillow 视觉质检、自动生成覆盖六大评分要素的 `figure_gold_standard.json/.md` 以及零 `null` 的 `/app/output/result.json`。
- **`scripts/self_check.py`**：零副作用静态合规、语法编译（临时目录）、YAML frontmatter 与示例烟雾自检脚本。

---

## 三、好效果：全场景本地回归、双面板实图与缺陷注入验证

在独立本地测试目录（未混入提交包）中，通过真实脚本执行、多类缺陷注入及渲染 PNG 人工实图检查完成了 v2 全量回归验证（以下均为本地验证证据，不虚构任何官方平台评测分）：

1. **测试 1（复杂实验装置图 E2E）**：从合成的原位拉曼—电催化 CO₂ 还原论文 PDF 自动抽取 11 项参数并构建 12 部件、6 类物理通道与局部放大插图；实图核验确认全部双语分区标签无截断、避障管路无穿卡、图例与 6 类线型完全一致、`status="completed"`、0 硬阻断。
2. **测试 2（四阶段中英双语技术路线图 E2E）**：构建含步骤编号、阶段目标、决策菱形、阶段产出栏与底部外置闭环反馈总线的四阶段横向泳道图；实图核验中英文混排清晰无方框、反馈回流线全程走外侧通道不遮挡任何卡片与产出框。
3. **测试 3（已有 SVG 手术式保真编辑）**：将激光波长由 `532 nm` 修订为 `785 nm`、新增 `PID Temp Controller (298 K)` 与 `thermal_link` 温控连线并自动复用图例空闲槽位；`svg_diff.json` 证实 5 个未涉及顶层 `<g>` 图层 SHA-256 100% 保持原样，实图无交叉碰撞。
4. **测试 4（负向缺陷注入与极端边界）**：精准拦截同量纲单位错标（`532 μm` vs 原材 `532 nm` -> `UNVERIFIED_OR_MISMATCHED_PARAMETER`）、多模态缺图例（`MISSING_MODALITY_LEGEND`）、悬空连接（`DISCONNECTED_OR_DANGLING_FLOW`）与严重文字重叠（`SEVERE_TEXT_OVERLAP_OR_CLIPPING`）；验证损坏 PDF/破损 SVG 优雅降级、无渲染器时诚实返回 `status="partial"`（不伪造 PNG）、宽松简写 IR 解析以及 `[CONTRACT_GAP]` 告警与 `--extra-result-fields` 零空值闭环。
5. **测试 5（v2 新增：生物实验双面板源数据联动图 + Path B 逃生舱 + 单位与词边界校准）**：
   - 构建 `(a)` 细胞信号转导与湿实验流程（使用 `cell_culture`、`membrane_zone`、`protein_node`、`gene_locus` 及 `activation ->`、`inhibition -|` T 型抑制、`phosphorylation +P` 徽章，含等价单位 `37 degC`、`10 uM`、`5 ug/mL` 与术语 `ectodomain`）+ `(b)` 直接绑定真实 `.csv` 源表的带误差棒双系列柱状图；实图视觉检查确认 `(a)(b)` 对齐清晰、T 型抑制头与 `+P` 徽章醒目、CSV 数据值与误差棒精确对应、`status="completed"` 且对 `ectodomain` 与等价单位零误报。
   - 验证 Path B `--mode audit-existing` 直接接收含嵌套 `transform="translate(...)"` 的定制 SVG 与对照原图，成功完成 PDF/PNG 导出、图层差异报告、金标准与零空值 `result.json` 打包。

整套 Skill 兼顾了声明式 IR 的高确定性与 Path B 定制编辑的灵活性，能够稳定交付来源可核验、层次可编辑、导出可复跑的科研装置与技术路线图稿。
