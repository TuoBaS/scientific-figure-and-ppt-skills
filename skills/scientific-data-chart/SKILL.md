---
name: scientific-figure-studio
description: "Dual-engine scientific data figure suite (v5): declarative Nature-grade chart/mechanism engines (Mode A), composable Matplotlib publication helpers with sci_style.py + ProvenanceRecorder (Mode B for complex primary-biology/hybrid figures), and forensic C14N-verified surgical SVG/script editing (Mode C), exporting editable SVG/PDF/300-DPI PNG, grayscale check, reproduce_figure.py, bidirectional data_provenance.json, and zero-null Harbor result.json."
---

# Scientific Figure Studio (科研数据图表生成与编辑 Skill — v5)

## Core Contract & Budget Discipline

- **Paths**: Skill `/skills/weekly-skill`, input `/input/` (`case.json`, `task.md`, data/PDF/SVG/scripts), work `/app/work`, deliverables `/app/output/` (`result.json`, editable `.svg`/`.pdf`, `300 DPI .png`, grayscale check, `reproduce_figure.py`, `data_provenance.json`).
- **Zero Fabrication**: Read real `/input/` files. Never invent numbers, units, p-values, `n`, or biological entities. Never alter statistical hypothesis choices.
- **Budget**: 64 requests / 900 s / 16,384 tokens per turn. Always run Python with `python -B`. Save a verified Pass-1 checkpoint by turn 8–12, then polish in Pass 2.

## Step 1: Turn-1 Forensic Input Inspection (Always First)

```bash
python -B /skills/weekly-skill/scripts/inspect_inputs.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

Read `/app/work/inspection_report.json` and `/app/work/draft_figure_spec.json`:
- **Tables (CSV/TSV/XLSX/JSON)**: exact column names, inferred units, missing counts, and **per-group `n`, mean, SD, SEM, median, IQR, min/max** (`grouped_stats`).
- **PDF Primary Sources**: full page-indexed text (`<=100` pages) at `/app/work/<stem>_indexed_text.txt` (`pdf_sources[*].indexed_text_path`) + extracted `tables`.
- **External SVGs**: complete DOM inventory at `/app/work/<stem>_svg_inventory.json` (`<g>` layer IDs, every `<text>`/`<tspan>` string + `(x,y)` + style, `<style>` CSS, colors, `viewBox`).
- **Existing Scripts (`.py`/`.R`)**: referenced input files, plot calls, colormaps, exports, and detected defects.
- `required_entities` starts as `[]` (`_candidate_entities_hint` lists suggestions) — add ONLY verified domain entities.

## Step 2: Choose the Best Mode (Clear 3-Mode Routing)

### Mode A — Declarative Publication Engine (`run_pipeline.py --spec`)
Use for standard quantitative charts (19 types: `line`, `bar`, `grouped_bar`, `stacked_bar`, `scatter`, `parity`, `box`, `violin`, `heatmap`, `pie`, `donut`, `dual_axis`, `dot_error`, `volcano`, `roc`, `forest`, `slope`, `step`, `area`), multi-panel `(a),(b),(c)`, `significance_brackets`, `secondary_y`, OLS `regression_line` + 95% CI, or structured `mode: "diagram"` pathways:

```json
{
  "mode": "chart", "case_id": "<id>", "journal": "nature", "palette": "okabe_ito",
  "title": "Concise Title", "layout": [1, 2], "figsize": [8.8, 4.1],
  "caption": "a: Mean+/-95% CI (n=4, k.csv). b: Mean+/-SD + replicates (e.csv); *** p<0.001.",
  "source_files": ["k.csv", "e.csv"], "required_entities": ["Vehicle", "DrugA"],
  "panels": [
    {"panel_id": "a", "title": "Kinetics", "chart_type": "line", "data_file": "k.csv",
     "x_col": "Time (h)", "y_col": "Viability (%)", "group_col": "Condition",
     "aggregate": "mean_ci95", "error_type": "95% CI", "error_style": "band",
     "secondary_y": {"col": "Temp (°C)", "label": "Temperature", "unit": "°C"}},
    {"panel_id": "b", "title": "Endpoint", "chart_type": "grouped_bar", "data_file": "e.csv",
     "x_col": "Line", "y_col": "Activity (U/mg)", "group_col": "Condition",
     "aggregate": "mean_sd", "error_type": "SD", "show_points": true,
     "significance_brackets": [{"x1": "HeLa:Vehicle", "x2": "HeLa:DrugA", "label": "***"}]}
  ],
  "export": {"basename": "figure_main", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```
Run: `python -B /skills/weekly-skill/scripts/run_pipeline.py --spec /app/work/figure_spec.json --input-dir /input --work-dir /app/work --output-dir /app/output`

### Mode B — Bespoke Matplotlib + `sci_style.py` + `--audit-existing` (**RECOMMENDED for Complex Primary-Biology / Hybrid Figures**)
Use for multi-panel biological paper figures (`figure03`), custom statistical plots (KM/ROC/forest/broken-axis/violin+swarm+brackets), or hybrid mechanism+data layouts that exceed fixed JSON templates. Write `/app/output/reproduce_figure.py` in ~50–80 lines using `sci_style.py`:

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import matplotlib.pyplot as plt, sci_style
ctx = sci_style.apply_journal_style(preset="nature", cjk="auto")
fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.9), constrained_layout=True)
sci_style.add_panel_labels(axes, style="lowercase_bold")
# ... plot real data from /input on axes[0], axes[1] ...
sci_style.add_sig_bracket(axes[1], 0, 1, text="*** (p < 0.001)")
sci_style.add_sample_size_labels(axes[1], [0, 1], [6, 6], mode="below_xticks")
sci_style.add_ols_callout(axes[0], x_vals, y_vals, show_ci=True, loc="upper left")
prov = sci_style.ProvenanceRecorder(journal="nature", mode="custom")
prov.record("panel_b_bars", "/input/data.csv", ["Group", "Val"], [2,3,4], summary_stats={"mean": 12.4}, panel_id="b")
prov.export("/app/output", work_dir="/app/work")
sci_style.save_editable_bundle(fig, "/app/output", stem="figure_main", dpi=300)
```
Run script, then audit & package:
```bash
python -B /app/output/reproduce_figure.py
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --script /app/output/reproduce_figure.py --mapping /app/output/data_provenance.json \
  --title "Exact Title" --caption "Mean +/- SD (n=...)" --required-entities "EntityA,EntityB" \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

### Mode C — Forensic Surgical Edit (**RECOMMENDED for External `.svg` / Script Edits**)
Inspect `/app/work/<stem>_svg_inventory.json` first! Mutate **ONLY** requested targets so 100% of untouched XML layers remain byte-identical under C14N SHA-256:
- **Option C1 (Declarative `edit_engine.py`)**: Write `figure_spec.json` with `"mode": "edit"`, `"target_type": "svg"|"script"`, and explicit `operations` (`replace_text`, `set_element_attr`, `recolor_palette`, `fix_fonts`, `shift_element`, `add_annotation`, `remove_element`, `update_style_css`, `replace_colormap`, `replace_code`), then run `run_pipeline.py --spec ...` (auto-generates `svg_diff.json` + `change_records.json` + `reproduce_figure.py`).
- **Option C2 (Custom Python XML/script edit)**: Edit the SVG/script cleanly in `/app/output/reproduce_figure.py`, then audit with C14N verification:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --starting-svg /input/source.svg --edited-ids "text_1,legend_1" \
  --svg /app/output/figure_edited.svg --pdf /app/output/figure_edited.pdf \
  --png /app/output/figure_edited.png --script /app/output/reproduce_figure.py \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

## Step 3: Mandatory 2-Pass Self-Critique & Zero-Null Contract

1. **Pass 1 (Early Checkpoint)**: Produce all editable exports (`.svg`, `.pdf`, `300 DPI .png`, grayscale check, `reproduce_figure.py`, `data_provenance.json`, `result.json`) and confirm `hard_blocker_count == 0` (exit `0`, `status="completed"`).
2. **Pass 2 (Self-Critique & Polish)**: Inspect `/app/output/qa_report.json` (`visual_craft_metrics`: `grayscale_luminance_bins`, `svg_text_overlap_pairs`, `edge_tight`, `bidirectional_provenance`, `untouched_xml_preservation_pct`) and visually inspect `/app/output/<stem>.png`. Cross-check **every number, axis unit, legend-to-series match, `n`, significance mark, and entity spelling** against `/input/`. Fix any visual crowding or discrepancy and re-run cleanly.
3. **Zero-`null` `output_contract`**: If stdout prints `[CONTRACT_GAP]`, write `/app/work/extra_contract_fields.json` (auto-loaded) or pass `--extra-result-fields '{...}'`. Add `--export-pptx` if `.pptx` is needed. Keep `status="partial"` with honest `uncertainty` if inputs are genuinely missing/corrupt.

## Resources

- Public repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart
- Assets & Guides: `assets/{figure_spec_schema,journal_presets,qa_checklist}.json`, `references/{method_and_qa_guide,examples_cookbook,benchmark_and_eval_guide}.md`
