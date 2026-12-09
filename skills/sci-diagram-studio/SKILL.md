---
name: sci-diagram-studio
description: Generate and surgically edit verifiable, publication-grade layered editable scientific diagrams (.svg) plus vector PDF and high-DPI PNG exports from research papers (PDF), manuscripts (Markdown/TXT/LaTeX), verified data tables (CSV/TSV/JSON/XLSX), and existing SVGs. Enforces biological/physical relationship grammar (activation arrowheads vs inhibition T-bars, containment compartments, upstream-downstream hierarchy), 1:1 source-data-to-legend binding, source-preserving surgical editing with SHA-256 untouched-group preservation proofs, figure-level gold standards, 14-point programmatic + visual QA, and zero-null Harbor output_contract verification.
---

# Scientific Diagram Studio (`sci-diagram-studio`)

Generate layered editable scientific schematics & hybrid schematic+chart figures from scratch (`create`), **or** perform non-destructive surgical edits on existing `.svg` diagrams (`edit`), with entity-relation provenance, `figure_gold_standard.json/.md`, vector PDF + 300 DPI PNG exports, and zero-`null` Harbor `result.json` contracts.

**Scope**: Scientific workflows, biological/chemical mechanisms, architectural schematics, compartment hierarchies, source-data-bound vector charts with synchronized legends, surgical SVG editing, and journal export compliance. Does **not** cover statistical hypothesis testing, poster/cover graphic design, artistic illustration, or manuscript prose writing.

---

## 1. Non-Negotiable Rules

1. **Read Actual Primary Sources First**: Always inspect `/input/case.json`, `/input/task.md`, and extracted source files (`*_indexed_text.txt`, tables, existing `.svg`). Never fabricate gene/protein names, concentrations, timepoints, units, or facts from labels alone.
2. **Exact Relationship Grammar & Polarity**:
   - Never draw inhibition/repression (`inhibit`, `block`, `repress`, `抑制`, `阻断`) with an activation arrowhead. Use `"relation_type": "inhibition"` (`-|` T-bar) or `"indirect_inhibition"` (`--|` dashed T-bar).
   - Preserve upstream -> downstream causality and containment (`zones` / nested compartments) instead of flattening compartments into sibling boxes.
3. **Schematic-vs-Data Integrity & 1:1 Legend Sync**:
   - Mark conceptual/mechanism figures `"schematic_not_experimental_data": true`; never invent experimental curves.
   - Bind chart panels (`"kind": "chart"`) directly to real CSV/TSV/JSON/XLSX `"data_source"` files so geometry, axis units, and `<g id="layer-legend">` stay 1:1 synchronized and auto-update when data changes.
4. **Verbatim Precision & Valid Citations**: Keep exact values/units (`50 nM`, `24 h`, `3.24 ms` vs `s`) and source-verified citations (`Fig. 3`, `Table 1`) matching `inspection_report.json`.
5. **Non-Destructive Surgical Editing**: In `edit` mode, modify only targeted IDs; preserve untouched semantic `<g>` layers (`untouched_groups_preserved == true`, `collateral_damage == false` in `svg_diff.json`).
6. **Zero `null` `output_contract` Keys & Honest Status**: Ensure every required key in `/input/case.json`'s `output_contract` is non-`null` in `/app/output/result.json` (watch `[CONTRACT_GAP]` and pass `--extra-result-fields` for custom keys). Use `status: "partial"`/`"failed"` only for genuine missing/corrupt deliverables, unavailable renderers, or unresolved hard blockers.
7. **Budget Discipline (64 Requests / 900s)**: Save a valid checkpoint early (`--round 1`), then inspect QA & PNG preview before refining (`--round 2`).

---

## 2. Fast-Path 3-Command Harbor Execution Protocol

Assume `SKILL_DIR=/skills/weekly-skill`, inputs in `/input/`, scratch in `/app/work/`, deliverables in `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Inspection & Pre-Wired Skeleton
```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --render-pages --ocr-if-scanned --emit-skeleton
```
Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt`, and `/app/work/inspect/draft_diagram_spec.json` to check `constraints.recommended_mode` (`create`/`edit`), `starting_svg`, `palette`, `journal_preset`, `output_contract_fields`, `papers[].status`, `tables[]`, `svgs[].diagnostics`, and `source_ground_truth`.

### Step 2 — Author Verified Spec & Run 1-Command End-to-End Pipeline
Refine `/app/work/inspect/draft_diagram_spec.json` into `/app/work/diagram_spec.json` (tolerant shorthand keys `entities`/`relations`/`compartments`/`ops`/`from`/`to`/`activates`/`inhibits` auto-normalize):
- **Create mode**: Multi-panel `(a)(b)(c)` (`horizontal`/`vertical`/`grid`), `left_to_right`/`top_to_bottom`/explicit layouts, nested `zones`, shapes (`rounded_rect`, `pill`, `hexagon`, `diamond`, `cylinder`, `parallelogram`, `ellipse`, `stacked_cards`, `callout_box`), relations (`activation`, `inhibition`, `indirect_activation`, `indirect_inhibition`, `bidirectional`, `binding`, `catalysis`, `transport`, `flow`, `feedback`, `association`), palettes (`nature_clean`, `bio_pathway`, `okabe_ito_colorblind`, `science_slate`, `monochrome_print`), and CSV/TSV/JSON/XLSX vector charts (`grouped_bar`, `bar`, `stacked_bar`, `horizontal_bar`, `multi_line`, `scatter`, `heatmap`).
- **Edit mode (14 surgical ops)**: `relabel_node`, `replace_text`, `update_style`, `apply_palette`, `change_relation_type`, `reverse_edge`, `add_node`, `add_edge`, `remove_element`, `move_element`, `reflow_labels`, `update_legend`, `sync_legend_with_data`, `add_annotation`, `update_title`, `normalize_export_compliance`.

Run the unified orchestrator (builds/edits layered `.svg`, writes `provenance_map.json/.md` + `figure_gold_standard.json/.md` + `svg_diff.json/.md` + `version_history.json`, exports vector `.pdf` + 300 DPI `.png`, runs 14-point QA, and writes `/app/output/result.json`):

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/diagram_spec.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json \
  --svg-name diagram.svg \
  --dpi 300 \
  --round 1
```
*(Match `--svg-name` to any requested filename; pass `--extra-result-fields /app/work/extra_fields.json` if `[CONTRACT_GAP]` flags custom contract keys.)*

### Step 3 — Verify Deliverables, Visually Inspect PNG & Refine
```bash
python -B /skills/weekly-skill/scripts/self_check.py \
  --out-dir /app/output \
  --case-json /input/case.json
```
1. Inspect `/app/output/qa_report.json` (`hard_blockers`, `warnings`), `/app/output/provenance_map.md`, and `/app/output/<stem>.png` when image viewing is available.
2. Fix any `hard_blocker` or `[CONTRACT_GAP]` and re-run `run_pipeline.py --round 2`.
3. Roll back safely if needed:
   ```bash
   python -B /skills/weekly-skill/scripts/run_pipeline.py \
     --work-dir /app/work --out-dir /app/output \
     --svg-name diagram.svg --rollback-to v1_edit --rollback-reason "Revert regressed edit"
   ```

---

## 3. Exception Quick Table & Reference Index

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never fabricate entities; record exact PDF status in `uncertainty` and emit honest `partial`/`failed`. |
| **Scanned Low-Text PDF** | Run `--render-pages --ocr-if-scanned`; inspect page PNGs/OCR and document OCR uncertainty. |
| **Broken / Raster-Only SVG** | Flag `corrupt_svg_xml`/`raster_only_svg`; never claim raster bitmap was edited as editable vector. |
| **Missing / Mismatched Table** | Never invent values; bind exact `data_source` columns so legend matches 1:1. |
| **Missing Fonts / Renderer** | Auto-maps via `fc-list`; if no renderer exists, deliver verified `.svg` + maps + QA with honest `status: "partial"`. |

**References & Examples**: `references/diagram_spec.schema.json`, `references/provenance_map.schema.json`, `references/scientific_visual_grammar.md`, `references/journal_presets.json`, `references/figure_gold_standard_template.md`, `references/exception_playbook.md`, and `examples/` (illustrative non-answer walkthroughs).
