---
name: scientific-figure-studio
description: "Source-bound scientific data chart generation, primary-source biological mechanism/schematic diagramming, and source-preserving SVG/script figure editing with editable vector export (SVG/PDF/300-DPI PNG), CJK+Latin font resolution, bidirectional primitive-to-source provenance, and 6-checkpoint automated QA."
---

# Scientific Figure Studio (科研数据图表生成与编辑 Skill)

## Scope & Hard Boundaries

- **In scope**:
  1. **Source-bound data charts (`mode: "chart"`)**: Single or multi-panel `(a), (b), (c)` publication charts (`bar`, `grouped_bar`, `stacked_bar`, `line`, `scatter`, `parity`, `box`, `violin`, `heatmap`, `pie`, `donut`, `dual_axis`, `dot_error`) bound strictly to real input tables (`.csv`, `.tsv`, `.xlsx`, `.json`, `.md`).
  2. **Biological mechanism / schematic / flowchart diagrams (`mode: "diagram"`)**: Layered editable pathway, mechanism, or experimental workflow figures grounded in primary biological sources (PDF/text/JSON) with compartments, typed nodes, activation/inhibition (`⊣`) / phosphorylation `(P)` / translocation edges, and per-element source anchors.
  3. **Source-preserving surgical edits (`mode: "edit"`)**: Surgical DOM editing of existing `.svg` files, auditable patching of existing matplotlib `.py` scripts, or spec-diff re-styling while keeping untouched geometry, data bindings, and editable `<text>` intact.
  4. **Publication styling, CJK+Latin font fallback, 6-checkpoint QA, and zero-null Harbor packaging**.
- **Out of scope**: Do NOT invent or alter statistical hypothesis tests (data-analysis scope), do NOT design experiments, and **NEVER fabricate, interpolate, or guess numbers, units, p-values, or biological entities** absent from `/input/` files.

## Harbor Runtime Contract & Budget Discipline

- **Paths**: Skill root `/skills/weekly-skill`, inputs `/input/case.json` + `/input/task.md` + source materials, scratch `/app/work`, final deliverables `/app/output/` (including `/app/output/result.json`).
- **Budget**: 64 model requests / 900 s / 16,384 tokens per turn. **Run Step 1 immediately, produce a valid checkpoint in `/app/output/` by turn 8–12, then inspect and refine.** Always run scripts with `python -B`.

## 3-Step Execution Workflow

### Step 1: Forensic Input Inspection & Draft Skeleton (1 Command)

Read `/input/task.md` and `/input/case.json`, then run the inspector to discover real filenames, SHA-256 digests, exact column names, units, missing values, PDF pages, existing SVG/script defects, available CJK/Latin fonts, and `output_contract` fields:

```bash
python -B /skills/weekly-skill/scripts/inspect_inputs.py \
  --input-dir /input \
  --work-dir /app/work \
  --emit-skeleton
```

Inspect `/app/work/inspection_report.json` and `/app/work/draft_figure_spec.json`. For PDF primary sources, read the actual extracted text/pages instead of assuming content from labels.

### Step 2: Author Verified `/app/work/figure_spec.json`

Edit `/app/work/draft_figure_spec.json` -> `/app/work/figure_spec.json` matching the exact task requirements (schema: `/skills/weekly-skill/assets/figure_spec_schema.json`, presets: `/skills/weekly-skill/assets/journal_presets.json`, cookbook: `/skills/weekly-skill/references/examples_cookbook.md`):

- **For `mode: "chart"`**:
  - Bind every panel to exact `data_file` + exact column names (`x_col`, `y_col`, `group_col`, `yerr_col`, `y_cols`, optional `filters`).
  - Preserve every unit from source headers (`x_unit`, `y_unit`, `x_label`, `y_label`).
  - Set `aggregate` (`none`, `mean_sd`, `mean_sem`, `mean_ci95`, `median_iqr`) and state `error_type` + `n` explicitly in `caption` whenever error bars or bands are plotted.
  - Keep bar charts anchored at `0` unless `baseline_override_justification` is scientifically mandated and visibly disclosed.
  - Use colorblind-safe palettes (`okabe_ito`, `nature_npg`, `science_aaas`, `tol_bright`, `cell_bio`) and perceptually uniform colormaps (`viridis`, `cividis`, `RdBu_r`, `coolwarm`; never `jet`/`rainbow`).
  - Populate `required_entities` with exact scientific names (genes, proteins, species, compounds, experimental groups) from source materials for automated spelling verification.
- **For `mode: "diagram"`**:
  - Define `diagram.compartments`, `diagram.nodes` (with exact entity casing, `type`, `italic` for genes/species), and `diagram.edges` (`activates`, `inhibits`, `phosphorylates`, `modifies`, `binds`, `translocates`, `indirect`, `flow`, `feedback`).
  - Attach `source_anchor: {"source_file": "...", "page": ..., "quote": "..."}` to every node and edge verified in primary sources.
- **For `mode: "edit"`**:
  - Choose `edit.target_type`: `"svg"` (direct XML DOM edits: `replace_text`, `recolor_palette`, `fix_fonts`, `set_element_attr`, `shift_element`, `add_annotation`), `"script"` (auditable `.py` patch + execution), or `"spec"` (structured diff over a `base_spec`).

### Step 3: Run 1-Command Render, 6-Checkpoint QA & Harbor Packaging

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

Outputs generated under `/app/output/`:
- Editable vector `<basename>.svg` (`svg.fonttype='none'`, native `<text>` + semantic `id`s)
- Editable vector `<basename>.pdf` (`pdf.fonttype=42` TrueType fonts)
- Publication raster `<basename>.png` (`>= 300 DPI`)
- Standalone reproducible `plot_reproduce.py` + `<basename>_spec.json`
- Bidirectional provenance `source_data_mapping.json` (+ `change_records.json` in edit mode)
- QA & evidence reports `qa_report.json`, `figure_gold_standard.json`, `figure_gold_standard.md`
- Harbor contract output `/app/output/result.json`

## Post-Run Verification & Zero-Null Rule

1. **Check exit code & hard blockers**: `run_pipeline.py` exits `0` (`status="completed"`) whenever all hard blockers pass; advisory warnings do NOT downgrade `status`. If any `[HARD_BLOCKER:...]` appears, fix `/app/work/figure_spec.json` and re-run.
2. **Check `[CONTRACT_GAP]`**: If `/input/case.json` defines custom `output_contract` keys not auto-mapped, re-run with `--extra-result-fields '{"custom_key": ...}'` (or `@/app/work/extra.json`) so `/app/output/result.json` has **zero `null` fields** and every required contract key populated.
3. **Visual check**: Inspect `/app/output/<basename>.png` (or `qa_report.json` `png_visual` + `svg_forensics`) for label clipping, legend overlap, CJK rendering, and multi-panel alignment. If needed, adjust `figsize`, `x_tick_rotation`, `legend_loc`, or `layout` and re-run.
4. **Honesty on partial results**: If input data are genuinely missing, corrupt, or unsupported, keep `status="partial"`, state the exact limit in `uncertainty`, and never fabricate missing data or software state.

## Failure & Edge-Case Handling

- **Missing optional Python packages**: `.xlsx` falls back to pure-stdlib ZIP+XML; charts/diagrams fall back to pure-stdlib SVG; SVG->PDF/PNG tries `pymupdf` -> `cairosvg` -> `rsvg-convert` -> `inkscape`.
- **Chinese / CJK labels**: Auto-detected across all text; `discover_fonts` resolves installed CJK sans-serif fonts via `fc-list` and `matplotlib.font_manager` and disables `axes.unicode_minus` to prevent tofu boxes (`□□□`).
- **Missing values (`NaN`/`NA`/empty cells)**: Skipped cleanly per-series without fabricating imputations; missing counts are logged in `inspection_report.json` and exact `n` reflects valid observations only.
