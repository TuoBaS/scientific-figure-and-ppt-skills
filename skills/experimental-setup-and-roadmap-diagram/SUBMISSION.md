# 实验装置图与技术路线图 Skill 提交说明

- **作者**：咕咕嘎嘎
- **Skill 名称**：`experimental-setup-and-roadmap-diagram`
- **版本**：`5.0.0`（Paradigm 2 三模式融合架构）
- **GitHub 公开作品链接**：https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram

---

## 一、好任务：覆盖科研装置图、原生生物流程与真实外部 SVG 保真修订的全链路痛点

科研人员在撰写实验方法、基金申请、组会汇报与论文配图时，不仅需要从论文 PDF 与实测数据表（CSV/TSV/XLSX/JSON）从零绘制“**装置结构、实验步骤、多模态流向、生物调控通路、阶段技术路线、关键运行参数表与实测子图**”，还常常需要对**既有外部 SVG 图稿**（来自 Inkscape、Matplotlib、Illustrator 或 BioRender）进行评审级手术式修订——精准修改特定标签、数值、线色或箭头方向，同时保证其余未修改图层 100% 保持原样。

通用基础 Agent 在这三类真实场景下存在明显瓶颈：
1. **外部 SVG 结构盲区与连带破坏**：不先盘点外部 SVG 的 `<g>` 图层、`<style>` CSS、`inkscape:label` 与 `<tspan>` 坐标，直接整图重写或暴力正则替换，导致未修改图层损坏、命名空间丢失或样式崩坏。
2. **原生生物实验与复杂多单元装置排版受限**：纯静态 JSON 模板难以灵活表达复杂定制空间布局（如多子单元原生生物实验流程与混合仪器—图表组合），而纯手写裸 SVG 又容易丢掉图例、中文字体栈与溯源元数据。
3. **实体、单位与源数据失锚**：易遗漏长论文深页实验条件、编造未说明阀门或混淆物理量纲（如 `50 mV` vs `50 mA`），或无法从真实表格计算 `mean`/`sd`/`sem`/`median`/`n` 精准成图。
4. **视觉工艺细节粗糙与质检误判**：胶囊边框过紧挤压上标（如 `1.5 mg/cm²`）、不同阶段泳道卡片数量不均造成底部留白失衡、坐标轴刻度出现非整小数、或把格式等价差异误判为严重失败。

本课题聚焦“**实体与数据可溯源、方向与逻辑成立、既有图保真无损、分层可编辑且 300 DPI 可独立复跑**”，严格守住科研绘图边界，价值清晰、判据明确。

---

## 二、好作品：Paradigm 2 三模式融合架构 + Turn-1 法医级探查 + 视觉工艺度量

本作品基于纯 Python 标准库构建零编译依赖引擎，围绕 **Turn-1 法医级探查 -> 三模式智能路由（Mode A/B/C）-> 强制两轮自检闭环（2-Pass Self-Critique）**，精准覆盖从标准模板、定制生物实验协议到真实外部 SVG 手术修订的全部场景：

### 2.1 三模式能力架构与基础 Agent 对比

| 能力维度 | 基础 Agent（无 Skill 常见表现） | 加载本 Skill（v5.0 Paradigm 2 三模式工程体系） |
|---|---|---|
| **Turn-1 法医级输入探查** | 抽样阅读文本，无法掌握外部 SVG 内部 DOM 与表格统计量 | `inspect_case.py` 支持最高 **100 页全量 PDF 分页索引**、CSV/TSV/XLSX/JSON 精确统计（`mean`/`sd`/`sem`/`median`/`n`/`unit`），并输出**外部 SVG DOM 全景清单（`<stem>_svg_inventory.json`）**，首轮即掌握 `viewBox`、CSS 类、字体、`marker`、`<g>`（含 `inkscape:label`）及全部 `<text>`/`<tspan>` 坐标 |
| **Mode A（声明式 IR 成图）** | 坐标手算易碰撞，胶囊文字顶边、泳道留白失衡 | `build_diagram.py` + `symbols.py` 内置 **39+ 科研仪器与生物湿实验矢量图元**（新增测序仪 `sequencer`）、**13 种色盲安全模态**、充裕内边距参数胶囊（`>= 11 px`/侧）、自动均衡垂直分布泳道、增强型 `decision_gate`（翠绿 `Pass` / 玫红 `Iterate` 胶囊）、整洁刻度 `data_panel` 与学术三线 `parameter_table` |
| **Mode B（可组合 `setup_kit.py`）** | 面对复杂定制装置或原生生物实验协议时，脱离工具手写易失规范 | 新增零依赖可组合矢量库 **`scripts/setup_kit.py`**（`SetupCanvas` + `ProvenanceTracker`），提供 `draw_laser_source`、`draw_lens_or_mirror`、`draw_reactor_or_flowcell`、`draw_pump_or_mfc`、`draw_valve`、`draw_sensor_or_detector`、`draw_microscope_or_spectrometer`、`draw_bio_unit`、`draw_phase_lane`、`draw_step_card`、`draw_decision_diamond`、`draw_flow_arrow`、`draw_parameter_table`、`draw_mini_bar_chart` 与 `add_legend`，自动写入 `/app/work/provenance.json` 并由 `run_pipeline.py --audit-existing` 无缝纳入金标准与 `result.json` |
| **Mode C（通用外部 SVG 手术编辑）** | 无法处理 Inkscape `style="..."`、`inkscape:label` 或 Matplotlib 嵌套 `<tspan>`，易改坏未涉及图层 | 新增 **`scripts/svg_surgical.py`**，动态保留源 SVG 全部 XML 命名空间与内联 CSS，支持按 `target_id`、`match_text`、`regex_text` 与 CSS `selector` 执行精准替换、属性/样式修改、箭头反转改色、标注插入、图例注入与中文字体归一化；基于 **C14N XML SHA-256** 量化输出 `untouched_xml_preservation_pct` 与 `collateral_damage_count` |
| **300 DPI 导出、工艺指标与零空值打包** | 无量化视觉工艺指标，易因格式差异误标 `partial` 或契约留空 `null` | 多级 300 DPI 导出 + `qa_report.json` 新增非阻断 **`visual_craft_metrics`**（`nice_axis_ticks_ok`、`text_overlap_pairs`、`pill_clipping_warnings`、`untouched_xml_preservation_pct`、`collateral_damage_count`、`self_check_pass`），硬阻断零假阳性；自动加载 `/app/work/extra_contract_fields.json` 与 `/app/work/provenance.json`，实现零 `null` `result.json` |

---

## 三、好效果：本地九组全模式（Mode A / B / C + 回归 + 缺陷注入）与实图视觉核验

在独立本地测试目录（未混入提交包）中，完成了涵盖 Mode A、Mode B（`setup_kit.py`）、Mode C（外部 Inkscape/Matplotlib 风格 SVG 手术修订）以及 v1–v4 全部回归与缺陷注入的 9 组本地测试，并对渲染的 300 DPI PNG 逐张进行了人工实图视觉检查（以下均为**本地验证结果**，不包含也不虚构任何官方平台评测分）：

| 本地测试套件 | 覆盖模式与核心验证点 | 本地运行与质检指标 | 实图视觉与工程核验结论 |
|---|---|---|---|
| **Test 1（装置图 E2E）** | Mode A：原位拉曼—电催化 PDF -> 12 部件、6 模态、局部放大插图 | `status="completed"`, `hard_blockers=0`, `self_check_pass=True` | 实图确认双语分区标签无截断、避障管路无穿卡、图例与 6 模态一致 |
| **Test 2（双语路线图 E2E）** | Mode A：四阶段横向泳道 + 决策菱形 + 外置闭环总线 | `status="completed"`, `hard_blockers=0`, CJK 零方框 | 实图确认中英混排锐利、闭环总线全程不遮挡卡片与产出框 |
| **Test 3（保真编辑 E2E）** | Mode C（生成图编辑）：波长修订 + 新增 PID 温控与热连线 + 图例槽复用 | `status="completed"`, `untouched_xml_preservation_pct=100.0%`, `collateral_damage_count=0` | `svg_diff.json` 证实 5/5 未改层 C14N SHA-256 100% 一致 |
| **Test 4（缺陷注入与边界）** | 量纲矛盾（`50 mV` vs `50 mA`）、缺图例、断头流向、重叠文字、损坏 PDF/SVG、无渲染器、简写 IR + `[CONTRACT_GAP]` | 4/4 真实缺陷精准拦截；异常文件优雅降级；无渲染器诚实 `partial` | 质检零漏报，异常场景诚实披露局限、不伪造二进制文件 |
| **Test 5（生物双面板 + CSV）** | Mode A：`(a)` 细胞/膜/激酶/基因工作流（`->`/`-|`/`+P`）+ `(b)` 真实 CSV 柱状图 | `status="completed"`, `nice_axis_ticks_ok=True`, `hard_blockers=0` | 实图确认 `0–160` 留白充足、数据标注与误差棒零碰撞、等价单位零误报 |
| **Test 6（校准与 15 页 PDF）** | `95% CI`/`3 stages`/`24 h` vs `24 hours`、属性重排 C14N 比对、15 页 PDF 全索引、`extra_contract_fields.json` 自动加载、字面 `TODO` 拦截 | 7/7 子项全通过，`status="completed"` | 彻底消除属性重排与格式差异假阳性；15 页深页文本完整索引 |
| **Test 7（v4 门控 + 参数表 + v5 视觉精修）** | Mode A：增强 `decision_gate` + 学术三线 `parameter_table` + v5 胶囊加宽与 Phase 3 垂直居中均衡 | `status="completed"`, `pill_clipping_warnings=0`, `text_overlap_pairs=0` | 实图确认 `1.5 mg/cm²` 胶囊四周留白充裕、Phase 3 单卡垂直居中均衡、图例零截断 |
| **Test 8（NEW Mode B `setup_kit.py`）** | Mode B：利用 `SetupCanvas` + `ProvenanceTracker` 组合绘制激光激发—微流控—PCR—测序仪生物实验装置 + 迷你实测柱状图 + 运行参数表，经 `--audit-existing` 打包 | `status="completed"`, `self_check_pass=True`, `nice_axis_ticks_ok=True`, `pill_clipping_warnings=0`, 300 DPI PNG + PDF + `provenance.json` 自动回填 | 实图确认多硬件/生物图元、正交连线、整洁刻度柱状图与三线参数表清晰无重叠，溯源完整进入金标准 |
| **Test 9（NEW Mode C 外部 Inkscape/Matplotlib SVG 手术编辑）** | Turn-1 输出 `<stem>_svg_inventory.json` -> `svg_surgical.py` 按 `inkscape:label`、`match_text`、`regex_text` 与 CSS `selector` 修订内联 `style` 颜色、`<tspan>` 数值、反转箭头、插入标注与中文字体栈 | `status="completed"`, **`untouched_xml_preservation_pct=100.0%`**, **`collateral_damage_count=0`**, `applied=6/6` | 实图与 `svg_diff.json` 双重确认未涉及 Inkscape 图层 C14N XML 100% 保持原样，命名空间无损 |
