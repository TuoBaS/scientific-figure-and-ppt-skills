---
name: scientific-figure-studio
description: "Source-bound scientific data chart generation (19 publication types), primary-source biological mechanism diagramming, and source-preserving SVG/script figure editing with editable SVG/PDF/300-DPI PNG export, CJK+Latin fonts, bidirectional provenance, and 6-checkpoint QA."
---

# Scientific Figure Studio (科研数据图表生成与编辑 Skill)

## Single Golden Path & Hard Rules

Always run **Step 1 (`inspect_inputs.py`) -> Step 2 (`/app/work/figure_spec.json`) -> Step 3 (`run_pipeline.py --spec ...`)**. Do **not** bypass our publication engines with raw Matplotlib scripts.

- **`chart` (19 types)**: `line`, `bar`, `grouped_bar`, `stacked_bar`, `scatter`, `parity`, `box`, `violin`, `heatmap`, `pie`, `donut`, `dual_axis`, `dot_error`, `volcano`, `roc`, `forest`, `slope`, `step`, `area` — multi-panel `(a),(b),(c)`, `mean_sd`/`mean_sem`/`mean_ci95`/`median_iqr`, `show_points`, `significance`, `regression_line`, `reference_lines`, `direct_labels`, auto-30° long ticks.
- **`diagram`**: Layered biological mechanism/pathway/workflow (`compartments` incl. `membrane` bilayer & `dashed` nucleus, typed italic/upright `nodes`, `edges` w/ `activates`/`inhibits`/`phosphorylates`/`translocates`, per-element `source_anchor`).
- **`edit`**: Source-preserving `.svg` DOM edit (`target_type: "svg"`), `.py` script patch (`target_type: "script"`), or `base_spec` diff (`target_type: "spec"`).
- **Zero fabrication & budget**: Never invent numbers, units, p-values, or entities absent from `/input/`. Paths: `/skills/weekly-skill`, `/input/`, `/app/work`, `/app/output/result.json`. Budget: 64 reqs / 900 s (save checkpoint by turn 8–12). Always run `python -B`.

## Step 1: Forensic Inspection & Draft Skeleton

```bash
python -B /skills/weekly-skill/scripts/inspect_inputs.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

Check `/app/work/inspection_report.json` & `/app/work/draft_figure_spec.json`. For PDF primary sources, read full page-indexed text at `/app/work/<stem>_indexed_text.txt` (`pdf_sources[*].indexed_text_path`). `required_entities` starts as `[]` (`_candidate_entities_hint` lists suggestions) — add ONLY verified domain entities.

## Step 2: Author `/app/work/figure_spec.json` (Turn-1 Inline Recipes)

### Recipe A — Multi-Panel Chart (`mode: "chart"`)

```json
{
  "mode": "chart", "case_id": "<id>", "journal": "nature", "palette": "okabe_ito",
  "title": "Title", "layout": [1, 2], "figsize": [8.6, 4.1],
  "caption": "a: Mean+/-95% CI (n=4, k.csv). b: Mean+/-SD (e.csv); *** p<0.001.",
  "source_files": ["k.csv", "e.csv"], "required_entities": ["Vehicle", "DrugA"],
  "panels": [
    {"panel_id": "a", "title": "Kinetics", "chart_type": "line", "data_file": "k.csv",
     "x_col": "Time (h)", "y_col": "Viability (%)", "group_col": "Condition",
     "aggregate": "mean_ci95", "error_type": "95% CI", "error_style": "band",
     "reference_lines": [{"axis": "y", "value": 50, "label": "IC50"}]},
    {"panel_id": "b", "title": "Endpoint", "chart_type": "grouped_bar", "data_file": "e.csv",
     "x_col": "Line", "y_col": "Activity (U/mg)", "group_col": "Condition",
     "aggregate": "mean_sd", "error_type": "SD", "show_points": true,
     "significance": [{"group1": "HeLa:Vehicle", "group2": "HeLa:DrugA", "label": "***"}]}
  ],
  "export": {"basename": "figure_main", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```
Panel options: `scatter`/`parity` (`"regression_line": true`, `"show_parity": true`), `volcano` (`"y_is_pvalue": true`, `"label_col": "Gene"`, `"fc_threshold": 1.0`, `"p_threshold": 0.05`, `"top_n_labels": 8`), `roc` (`"x_col": "FPR"`, `"y_col": "TPR"`, `"group_col": "Model"`), `forest` (`"ci_low_col"`, `"ci_high_col"`, `"null_value": 1.0`), `heatmap` (`"y_cols"`, `"colormap": "RdBu_r"`/`"viridis"`, `"show_values": true`). Presets: `nature`, `science`, `cell`, `ieee`, `lancet`, `chinese_journal`, `presentation`.

### Recipe B — Biological Mechanism (`mode: "diagram"`)

```json
{
  "mode": "diagram", "case_id": "<id>", "journal": "cell", "figsize": [8.8, 6.0],
  "title": "Pathway", "caption": "From source.pdf (pp. 2-4).",
  "source_files": ["source.pdf"], "required_entities": ["EGFR", "CDKN1A"],
  "diagram": {
    "orientation": "TB", "show_legend": true,
    "compartments": [
      {"id": "cyto", "label": "Cytoplasm", "border_style": "membrane"},
      {"id": "nuc", "label": "Nucleus", "border_style": "dashed"}
    ],
    "nodes": [
      {"id": "egfr", "label": "EGFR", "type": "receptor", "compartment": "cyto", "layer": 0,
       "source_anchor": {"source_file": "source.pdf", "page": 2, "quote": "quote"}},
      {"id": "cdkn1a", "label": "CDKN1A", "type": "gene", "compartment": "nuc", "layer": 1,
       "source_anchor": {"source_file": "source.pdf", "page": 3, "quote": "quote"}}
    ],
    "edges": [
      {"id": "e1", "source": "egfr", "target": "cdkn1a", "relation": "activates", "label": "Signaling",
       "source_anchor": {"source_file": "source.pdf", "page": 3, "quote": "quote"}}
    ]
  },
  "export": {"basename": "figure_main", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```
Relations: `activates`, `inhibits` (`⊣`), `phosphorylates` (`P`), `modifies`, `binds`, `translocates`, `indirect`, `flow`, `feedback`. Types: `protein`, `kinase`, `gene` (italic), `receptor`, `complex`, `compound`, `species` (italic), `process`, `stage`, `decision`.

### Recipe C — Source-Preserving Surgical Edit (`mode: "edit"`)

```json
{
  "mode": "edit", "case_id": "<id>", "journal": "nature", "source_files": ["draft.svg"],
  "edit": {
    "target_type": "svg", "source_svg": "draft.svg",
    "operations": [
      {"op": "replace_text", "old": "TP52", "new": "TP53", "reason": "Fix typo"},
      {"op": "replace_text", "old": "Dose", "new": "Dose (μM)", "reason": "Restore unit"},
      {"op": "recolor_palette", "palette": "okabe_ito", "reason": "Colorblind-safe"},
      {"op": "fix_fonts", "reason": "CJK/Latin stack"},
      {"op": "shift_element", "element_id": "legend_box", "dx": -120, "dy": -10, "reason": "Clear overlap"},
      {"op": "add_annotation", "x": 80, "y": 365, "text": "n = 3", "reason": "Add n"}
    ]
  },
  "export": {"basename": "figure_edited", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```
For `.py` scripts: `"target_type": "script"`, `"source_script": "plot.py"`, ops `"replace_colormap"` / `"replace_code"`.

## Step 3: Render, 6-Checkpoint QA & Zero-Null Packaging

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

- Exits `0` (`status="completed"`) whenever `hard_blocker_count == 0`; fix any `[HARD_BLOCKER:...]` and re-run.
- **Zero-`null` `output_contract`**: If stdout prints `[CONTRACT_GAP]`, write `/app/work/extra_contract_fields.json` (auto-loaded) or pass `--extra-result-fields '{...}'`. Add `--export-pptx` if `.pptx` is needed.
- Visually inspect `/app/output/<basename>.png` & `qa_report.json`; keep `status="partial"` with honest `uncertainty` if inputs are genuinely missing/corrupt.

## Resources

- Public repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart
- Assets & Guides: `assets/{figure_spec_schema,journal_presets,qa_checklist}.json`, `references/{method_and_qa_guide,examples_cookbook,benchmark_and_eval_guide}.md`
