---
name: sci-diagram-studio
description: Generate and surgically edit verifiable, publication-grade layered editable scientific diagrams (.svg) plus vector PDF and high-DPI PNG exports from papers (PDF), manuscripts (MD/TXT/LaTeX), data tables (CSV/TSV/JSON/XLSX), and existing SVGs. Enforces activation vs red inhibition T-bar grammar, BioRender-grade compartments & PTM badges, 1:1 data-to-legend binding, crossing-free routing, canonical SHA-256 non-destructive editing, figure gold standards, 14-point QA, and zero-null Harbor result.json contracts.
---

# Scientific Diagram Studio (`sci-diagram-studio`)

Generate layered editable scientific schematics & hybrid schematic+chart figures (`create`) **or** perform non-destructive surgical edits on existing `.svg` diagrams (`edit`) with provenance maps, `figure_gold_standard.json/.md`, vector PDF + 300 DPI PNG exports, and zero-`null` Harbor `result.json`.

**Repo**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio  
**Scope**: Biological pathways, mechanisms, workflows, architectures, nested compartments, data-bound charts + synchronized legends, surgical SVG edits, export compliance. Not for statistical modeling, poster/cover design, or prose writing.

---

## 1. Non-Negotiable Scientific, Visual & Contract Rules

1. **Primary Sources Only**: Inspect `/input/case.json`, `/input/task.md`, and extracted text/tables/SVGs first. Never fabricate genes, proteins, concentrations, timepoints, units, or data curves.
2. **Exact Polarity & Hierarchy**: Never draw inhibition/repression (`inhibit`/`block`/`repress`/`抑制`/`阻断`) with an activation arrow—always use `"relation_type": "inhibition"` (`-|` red T-bar) or `"indirect_inhibition"` (`--|` dashed T-bar). Encode containment/compartments via `zones`, never flattened sibling boxes.
3. **Nature / BioRender Visual Craft**: Maintain generous whitespace, soft compartment tints (`zone_style`: `membrane_bilayer`, `nucleus`, `mitochondrion`, `extracellular`, `cytoplasm`), node `ptm_badge` (`"+P Ser555"`, `"Ub"`), crisp activation arrows (`->`) vs red T-bars (`-|`), 1:1 data-bound legends, zero overlapping edge labels, and high contrast.
4. **Schematic-vs-Data Integrity**: Set `"schematic_not_experimental_data": true` on conceptual schematics. Bind quantitative panels (`"kind": "chart"`) directly to real CSV/TSV/JSON/XLSX `"data_source"` files so geometry, axis units, and `<g id="layer-legend">` stay 1:1 synchronized.
5. **Non-Destructive Editing**: In `edit` mode, modify only intended elements; verify `untouched_groups_preserved == true` and `collateral_damage == false` in `svg_diff.json`.
6. **Zero-`null` Contract & Budget (64 req / 900s)**: Run the 3-command golden pipeline below to save a valid `--round 1` checkpoint early. Close any `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py`) and re-run `--round 2`.

---

## 2. Single Golden Path: 3-Command Harbor Protocol (`python -B`)

### Step 1 — Preflight Inspection & Pre-Wired Skeleton
```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton
```
Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt` (up to 100 PDF pages), and `draft_diagram_spec.json` (`recommended_mode`, `starting_svg`, `tables[]`, `svgs[].diagnostics`, `source_ground_truth`).

### Step 2 — Author Verified Spec & Run 1-Command Pipeline
Refine `/app/work/inspect/draft_diagram_spec.json` into `/app/work/diagram_spec.json`:

```json
{
  "mode": "create", "title": "...", "subtitle": "...", "palette": "bio_pathway",
  "journal_preset": "nature_double_col", "panel_layout": "horizontal",
  "schematic_not_experimental_data": false, "source_citation": "Paper Sec. 2.1, Fig. 3",
  "panels": [
    {
      "id": "panel_a", "panel_label": "(a)", "title": "Signaling Mechanism", "kind": "schematic",
      "layout": "top_to_bottom",
      "zones": [
        {"id": "z_mem", "label": "Plasma Membrane", "zone_style": "membrane_bilayer", "source_ref": "Sec. 2.1"},
        {"id": "z_nuc", "label": "Nucleus", "zone_style": "nucleus", "source_ref": "Sec. 2.2"}
      ],
      "nodes": [
        {"id": "n1", "label": "AMPKα", "subtitle": "2 mM, 24 h", "role": "enzyme",
         "shape": "hexagon", "zone_id": "z_mem", "ptm_badge": "+P Thr172", "rank": 0, "source_ref": "Fig. 3a"}
      ],
      "edges": [
        {"id": "e1", "source": "n1", "target": "n2", "relation_type": "inhibition",
         "label": "blocks", "feedback": false, "source_ref": "Fig. 3a"}
      ]
    },
    {
      "id": "panel_b", "panel_label": "(b)", "title": "Measured Readout", "kind": "chart",
      "chart_type": "grouped_bar", "data_source": "/input/data.csv",
      "x_column": "Treatment", "y_columns": ["MetricA", "MetricB"],
      "error_columns": {"MetricA": "SD_A"}, "x_label": "...", "y_label": "...", "y_unit": "%"
    }
  ]
}
```
- **Enums**: `palette`: `nature_clean`|`bio_pathway`|`okabe_ito_colorblind`|`science_slate`|`monochrome_print`; `zone_style`: `default`|`extracellular`|`membrane_bilayer`|`cytoplasm`|`nucleus`|`mitochondrion`; `shape`: `rounded_rect`|`pill`|`hexagon`|`diamond`|`cylinder`|`parallelogram`|`ellipse`|`stacked_cards`|`callout_box`; `relation_type`: `activation`|`inhibition`|`indirect_activation`|`indirect_inhibition`|`bidirectional`|`binding`|`catalysis`|`transport`|`flow`|`feedback`|`association`; `chart_type`: `grouped_bar`|`bar`|`stacked_bar`|`horizontal_bar`|`multi_line`|`scatter`|`heatmap`.
- **Edit mode**: `{"mode": "edit", "starting_svg": "/input/fig.svg", "edit_operations": [{"op_id": "op1", "action": "relabel_node|replace_text|update_style|apply_palette|change_relation_type|reverse_edge|add_node|add_edge|remove_element|move_element|reflow_labels|update_legend|sync_legend_with_data|add_annotation|update_title|normalize_export_compliance", "target_id": "...", "new_value": "...", "new_relation_type": "inhibition", "dx": 0, "dy": 0, "reason": "...", "source_ref": "..."}]}`.

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/diagram_spec.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --svg-name diagram.svg --dpi 300 --round 1
```

### Step 3 — Verify Deliverables, Inspect PNG & Refine
```bash
python -B /skills/weekly-skill/scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
Inspect `/app/output/qa_report.json` and `/app/output/<stem>.png`; close `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json`, fix any `hard_blocker`, and re-run `--round 2`. Roll back regressed edits via `--rollback-to v1_edit`.

---

## 3. Exception Quick Table & References

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never fabricate; log status in `uncertainty`, emit honest `partial`/`failed`. |
| **Scanned Low-Text PDF** | Run `--render-pages --ocr-if-scanned`; inspect PNGs/OCR and note OCR uncertainty. |
| **Broken / Raster-Only SVG** | Flag `corrupt_svg_xml`/`raster_only_svg`; never claim raster bitmap was vector-edited. |
| **Missing Fonts / Renderer** | Auto-maps via `fc-list`; if no renderer exists, deliver verified `.svg` + maps + QA (`status: "partial"`). |

**Refs**: `references/diagram_spec.schema.json`, `references/provenance_map.schema.json`, `references/scientific_visual_grammar.md`, `references/journal_presets.json`, `references/figure_gold_standard_template.md`, `references/benchmark_and_evaluation_suite.md`, `references/exception_playbook.md`, `examples/`.
