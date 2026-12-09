---
name: sci-diagram-studio
description: Generate and surgically edit verifiable, publication-grade layered editable scientific diagrams (.svg) plus vector PDF and high-DPI PNG exports from papers (PDF), manuscripts (MD/TXT/LaTeX), data tables (CSV/TSV/JSON/XLSX), and existing SVGs. Enforces activation vs inhibition T-bar grammar, compartment hierarchy, 1:1 data-to-legend binding, canonical SHA-256 non-destructive editing, figure gold standards, 14-point QA, Path B bespoke SVG packaging, and zero-null Harbor result.json contracts.
---

# Scientific Diagram Studio (`sci-diagram-studio`)

Generate layered editable scientific schematics & hybrid schematic+chart figures (`create`), surgically edit existing `.svg` diagrams (`edit`), **or** render, audit, and package bespoke SVGs (`--audit-existing`) with provenance maps, `figure_gold_standard.json/.md`, PDF + 300 DPI PNG exports, and zero-`null` Harbor `result.json`.

**Repo**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio  
**Scope**: Pathways, mechanisms, workflows, architectures, compartments, data-bound charts + synchronized legends, surgical SVG edits, export compliance. Not for statistical modeling, poster/cover design, or prose writing.

---

## 1. Non-Negotiable Scientific, Visual & Contract Rules

1. **Primary Sources Only**: Inspect `/input/case.json`, `/input/task.md`, and extracted source text/tables/SVGs first. Never fabricate genes, proteins, concentrations, timepoints, units, or curves.
2. **Polarity & Hierarchy Grammar**: Never draw inhibition/repression (`inhibit`/`block`/`repress`/`抑制`/`阻断`) with an activation arrow—always use `"relation_type": "inhibition"` (`-|` red T-bar) or `"indirect_inhibition"` (`--|` dashed T-bar). Encode containment/compartments via `zones`, never flattened sibling boxes.
3. **Nature/Science Visual Craft (LLM-Judge Quality)**: Ensure generous whitespace, distinct soft compartment tints (`<= 12%` saturation/pastel fills), crisp activation arrows (`->`) vs red T-bar inhibition (`-|`), 1:1 data-bound legends, zero overlapping edge labels, and legible print contrast.
4. **Schematic-vs-Data Integrity**: Set `"schematic_not_experimental_data": true` on conceptual schematics. Bind quantitative panels (`"kind": "chart"`) directly to real CSV/TSV/JSON/XLSX `"data_source"` files so bars/lines, units, and `<g id="layer-legend">` stay 1:1 synchronized.
5. **Non-Destructive Editing**: Modify only intended elements; verify `untouched_groups_preserved == true` and `collateral_damage == false` in `svg_diff.json`.
6. **Zero-`null` Contract & Budget (64 req / 900s)**: Save a valid `--round 1` checkpoint early. If `[CONTRACT_GAP]` prints custom unmapped keys, write them to `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py`) or pass `--extra-result-fields` and re-run.

---

## 2. Fast-Path 3-Command Harbor Loop (`python -B`)

### Step 1 — Preflight Inspection & Safe Skeleton
```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton
```
Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt` (extracts up to 100 PDF pages), and `draft_diagram_spec.json` (`recommended_mode`, `starting_svg`, `tables[]`, `svgs[].diagnostics`, `source_ground_truth`).

### Step 2 — Choose Path A (Declarative Spec) or Path B (Bespoke SVG)

- **Use Path A (default)** for biological pathways, mechanisms, workflows, architectures, multi-panel `(a)(b)` schematic+chart hybrids, and targeted edits on structured SVGs.
- **Use Path B (`--audit-existing`)** for ultra-custom apparatus/biological geometries or intricate external SVGs authored/edited directly via XML/Python—while still getting full 6-tier PDF/PNG rendering, 14-point QA, gold standard, SHA-256 diff, and zero-`null` `result.json`.

#### Path A Inline Spec Reference (`/app/work/diagram_spec.json`)
```json
{
  "mode": "create", "title": "...", "subtitle": "...", "palette": "bio_pathway",
  "journal_preset": "nature_double_col", "panel_layout": "horizontal",
  "schematic_not_experimental_data": true, "source_citation": "Paper Sec. 2.1, Fig. 3",
  "panels": [
    {
      "id": "panel_a", "panel_label": "(a)", "title": "...", "kind": "schematic",
      "layout": "top_to_bottom",
      "zones": [{"id": "z1", "label": "Cytoplasm", "parent_zone": "", "source_ref": "Sec. 2"}],
      "nodes": [{"id": "n1", "label": "AMPK", "subtitle": "2 mM, 24 h", "role": "enzyme",
                 "shape": "hexagon", "zone_id": "z1", "rank": 0, "source_ref": "Fig. 3a"}],
      "edges": [{"id": "e1", "source": "n1", "target": "n2", "relation_type": "inhibition",
                 "label": "blocks", "feedback": false, "source_ref": "Fig. 3a"}]
    },
    {
      "id": "panel_b", "panel_label": "(b)", "title": "...", "kind": "chart",
      "chart_type": "grouped_bar", "data_source": "/input/data.csv",
      "x_column": "Treatment", "y_columns": ["MetricA", "MetricB"],
      "error_columns": {"MetricA": "SD_A"}, "x_label": "...", "y_label": "...", "y_unit": "%"
    }
  ]
}
```
- **Create enums**: `palette`: `nature_clean`|`bio_pathway`|`okabe_ito_colorblind`|`science_slate`|`monochrome_print`; `shape`: `rounded_rect`|`pill`|`hexagon`|`diamond`|`cylinder`|`parallelogram`|`ellipse`|`stacked_cards`|`callout_box`; `relation_type`: `activation`|`inhibition`|`indirect_activation`|`indirect_inhibition`|`bidirectional`|`binding`|`catalysis`|`transport`|`flow`|`feedback`|`association`; `chart_type`: `grouped_bar`|`bar`|`stacked_bar`|`horizontal_bar`|`multi_line`|`scatter`|`heatmap`.
- **Edit mode keys**: `{"mode": "edit", "starting_svg": "/input/fig.svg", "edit_operations": [{"op_id": "op1", "action": "relabel_node|replace_text|update_style|apply_palette|change_relation_type|reverse_edge|add_node|add_edge|remove_element|move_element|reflow_labels|update_legend|sync_legend_with_data|add_annotation|update_title|normalize_export_compliance", "target_id": "...", "new_value": "...", "new_relation_type": "inhibition", "dx": 0, "dy": 0, "reason": "...", "source_ref": "..."}]}`.

```bash
# Path A (Create or Surgical Edit)
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/diagram_spec.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --svg-name diagram.svg --dpi 300 --round 1

# Path B (Bespoke/Custom SVG Escape Hatch)
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --svg /app/output/diagram.svg --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json [--starting-svg /input/orig.svg] --dpi 300 --round 1
```

### Step 3 — Verify, Visually Inspect PNG & Refine
```bash
python -B /skills/weekly-skill/scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
Inspect `/app/output/qa_report.json` and `/app/output/<stem>.png`; fix any `hard_blocker` or `[CONTRACT_GAP]` and re-run `--round 2`. Roll back safely via `--rollback-to v1_edit`.

---

## 3. Exception Quick Table & References

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never fabricate; log status in `uncertainty` and emit honest `partial`/`failed`. |
| **Scanned Low-Text PDF** | Use `--render-pages --ocr-if-scanned`; inspect PNGs/OCR and note OCR uncertainty. |
| **Broken / Raster-Only SVG** | Flag `corrupt_svg_xml`/`raster_only_svg`; never claim raster bitmap was vector-edited. |
| **Missing Fonts / Renderer** | Auto-maps via `fc-list`; if no renderer exists, deliver verified `.svg` + maps + QA (`status: "partial"`). |

**Refs**: `references/diagram_spec.schema.json`, `references/provenance_map.schema.json`, `references/scientific_visual_grammar.md`, `references/journal_presets.json`, `references/figure_gold_standard_template.md`, `references/exception_playbook.md`, `examples/`.
