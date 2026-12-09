# 图级金标准模板 (`figure_gold_standard_template`)

在每次生成或外科手术编辑科研示意图后，`diagram_engine.py` 会自动输出机读版 `figure_gold_standard.json` 与审阅版 `figure_gold_standard.md`，围绕以下 5 个可独立复核的维度核查交付质量：

| 维度编号 | 核查维度 | 必须满足的金标准条件 | 自动检测指标与阻断项 |
|---|---|---|---|
| **D1** | **科学实体与关系溯源** | 图中每一个基因/蛋白/试剂/模块名称、浓度、时间点、单位与参考文献编号均可回溯至输入材料（论文正文、表格或数据文件），零臆造实体、零错误单位、零随手取整。 | `missing_entity_provenance`、`phantom_figure_table_ref`、`unit_mismatch`、`casual_rounding_drift` |
| **D2** | **结构层级与因果极性** | 包含/亚细胞分区用嵌套容器（`zones`）表达而非平铺并列；上下游方向准确；抑制/阻断关系必须使用垂直 T 型末端（`-|`）而非激活箭头（`->`），间接调控使用虚线。 | `relation_polarity_mismatch`、`zones_count`、`relation_types_used` |
| **D3** | **空间布局与图面可读性** | 节点零严重遮挡、文本零溢框、零超出 `viewBox` 裁切、反馈回路沿外侧绕行不穿框；采用色盲友好配色与清晰对比度；多子图包含规范 `(a)/(b)` 编号。 | `severe_node_overlap`、`severe_text_overflow_or_clipping`、`png_visual.is_blank`、`low_contrast_element` |
| **D4** | **图例与数据映射一致** | 图例条目、配色、线型/标记与图中实际关系及所绑定数据表的分类和系列严格 1:1 对应；修改源数据表重跑后图形与图例同步更新；概念示意图明确声明非实验原始数据曲线。 | `legend_data_mismatch`、`chart_bindings[].data_source_sha256`、`schematic_not_experimental_data` |
| **D5** | **可编辑源与导出合规** | 同时交付分层可编辑 `.svg`（文字可选、语义 `<g>` 可拆）以及真实导出的矢量 `.pdf` 与高分辨率 `.png` 预览；编辑模式下未涉及图层保持规范 XML SHA-256 零连带损伤，并留存完整 `change_records` 与版本快照。 | `non_editable_raster_only`、`collateral_edit_damage`、`missing_export_artifact`、`missing_contract_field` |
