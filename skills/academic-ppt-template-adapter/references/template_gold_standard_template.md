# 页级金标准核验规范与复用模板 (Page-Level Gold Standard Template)

本模板用于科研演示文稿在**模板套用、跨比例迁移与导出渲染**后的独立逐页复核，与 `scripts/verify_and_render.py` 自动生成的 `page_gold_standard.json` / `page_gold_standard.md` 保持一一对应，可直接复用于组会模板验收、顶会口头汇报审查或团队质检流水线。

---

## 1. 六大硬性验收维度与可接受公差范围

| 核验维度 | 金标准要求 | 可接受公差 | 判定级别 |
|---|---|---|---|
| **1. 母版与版式继承** | 画布尺寸与目标模板完全一致；每页源自目标模板真实 `slide_layout` | 尺寸偏差 `<= ±0.03 in` | 硬阻塞 (`ERROR`) |
| **2. 品牌禁区无遮挡** | 正文/图表/标题不遮挡校徽/Logo、页眉横幅、侧边栏与页脚条 | 交集面积 `<= 0.04 sq in` | 硬阻塞 (`ERROR`) |
| **3. 内容与数据保真** | 迁移模式 100% 保留页数、图片数、表格单元格、备注与数值+单位；论文模式图表编号与数值+单位可追溯 | 丢失/错改数 `= 0` | 硬阻塞 (`ERROR`) |
| **4. 图表比例与清晰度** | 所有位图/矢量截图锁定自然纵横比；导出 PDF 不丢图 | 纵横比畸变 `<= 8.0%` | 硬阻塞 (`ERROR`) |
| **5. 字体、对比度与可编辑性** | 原生可编辑 OOXML（非整页贴图）；零残留 `"Click to add text"`；双槽写入 `<a:latin>` + `<a:ea>`；对比度可读 | 正文 `>= 12.5 pt`、表格 `>= 9.5 pt`、正文对比度 `>= 4.5:1`（模板自带 `7.5–9 pt` 页脚豁免） | 极低对比度/残留占位符为硬阻塞 |
| **6. 整册一致性与导出一致** | 第 `2..N` 页标题坐标、字号阶梯、页脚页码统一；`pptx` 页数 `== PDF` 页数 `== PNG` 张数；记录导出 PDF 字体替换 | 标题坐标抖动 `<= 0.30 in`；页数偏差 `= 0` | 页数不一致/空白页为硬阻塞 |

---

## 2. 页级金标准记录字段结构 (`page_gold_standard.json`)

每页对象包含以下可机读核验字段：
- `slide_number` / `source_slide_number`：输出页码与源稿页码映射。
- `title` / `target_layout_name` / `layout_inherited_from_template`：继承版式核验。
- `editable` / `logo_occlusions` / `distorted_images` / `image_aspect_ratios`：原生可编辑性、品牌无遮挡与纵横比记录。
- `table_cells` / `charts_count` / `citations` / `numeric_claims`：定量与图表要素清单。
- `fonts_used` / `has_cjk_ea_font_slot` / `min_body_font_pt` / `has_footer_or_slide_number`：字体与整册一致性指标。
- `evidence_items`：对应原论文图/表/章节/页码或源稿定位。
- `pdf_page_images` / `visual_png` (`fg_ratio`, `inner_dark_ink_ratio`, `right_edge_fg_ratio`, `bottom_edge_fg_ratio`)：导出渲染客观量化指标。
- `hard_errors` / `slide_pass`：单页硬阻塞判定结论。

---

## 3. 独立复跑核验步骤

任何第三方复核者均可按以下两步对任意交付目录进行独立验证：

```bash
# 1. 对成品 .pptx 重新渲染并复算 12 项 QA 与页级金标准
python -B scripts/verify_and_render.py \
  --pptx /app/output/presentation.pptx \
  --template /input/<template.pptx> \
  --source-deck /input/<source_deck.pptx> \
  --evidence-map /app/output/evidence_map.json \
  --migration-map /app/output/migration_map.json \
  --out-qa /app/work/recheck_qa.json \
  --out-gold-standard-json /app/work/recheck_gold.json \
  --out-gold-standard-md /app/work/recheck_gold.md

# 2. 校验结果契约完整（无 null 必填项、无断链交付件）
python -B scripts/self_check.py --output-dir /app/output --case-json /input/case.json
```
