---
name: scientific-graphical-abstract
description: Create, surgically edit, or audit-and-export bespoke source-bound scientific Graphical Abstracts (layered editable SVG + vector PDF + high-DPI PNG + TOC thumbnail and grayscale print previews) with journal presets, CSV auto-aggregation, provenance mapping, and visual QA.
---

# Scientific Graphical Abstract Skill

Build publication-grade, single-page scientific **Graphical Abstracts** (`Problem -> Method / Mechanism -> Key Quantitative Result -> Conclusion`) delivering **layered editable SVG**, **vector PDF**, **high-DPI PNG (`>= 300 DPI`)**, **TOC thumbnail & grayscale previews**, **provenance map**, **gold-standard QA**, and zero-`null` `result.json`.

## Scope & Integrity Rules

- **In scope**: Visual narrative synthesis, domain motifs, source/CSV-bound mini-charts & KPIs, journal presets, colorblind/grayscale safety, source-preserving SVG editing, bespoke SVG audit-and-export.
- **Out of scope**: Manuscript prose writing, new statistical modeling, experimental design.
- **Hard rules**:
  1. **Read real files first** (`/input/case.json`, `/input/task.md`, indexed PDFs, CSVs, existing `.svg`). Never fabricate data from labels.
  2. **Never invent metrics, curves, or units.** Bind charts directly to CSVs (`data_file`) or verified source numbers; record missing data honestly in `uncertainty`.
  3. **No mini-poster walls.** Use crisp visual grammar and causal arrows (`activate ->`, `inhibit -|`, `convert`, `indirect -->`) while preserving validity conditions (`pH`, temp, `n`, species).
  4. **Zero `null` `output_contract` fields.** Put bespoke fields in `/app/work/extra_contract_fields.json` (auto-loaded!) or `--extra-result-fields`.
  5. **Honest `status`**: Exit `0` (`status="completed"`) when `hard_blocker_count == 0`; set `status="partial"` ONLY for unresolvable blockers.

## 3-Step Harbor Execution Loop

Paths: Skill `/skills/weekly-skill`, inputs `/input`, work `/app/work`, output `/app/output`. Budget: **64 requests / 900 s** — deliver a clean verified build early, then polish.

### Step 1: Inspect Materials & Index Full PDFs (up to 100 pages)

```bash
python3 -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input \
  --out /app/work/inspection_summary.json \
  --emit-skeleton /app/work/draft_ga_spec.json
```

Read `/app/work/inspection_summary.json`, `/input/task.md`, and `/app/work/<stem>_indexed_text.txt` (full page-indexed PDF extract!) to choose **Path A** (Create / Surgical Edit) or **Path B** (Bespoke SVG + `--mode audit-existing`).

### Step 2: Author `/app/work/ga_spec.json` (Path A) OR Craft/Edit Bespoke SVG (Path B)

- **Path A1 — Structured Create (`"mode": "create"`)** — compact Turn-1 template (replace all values strictly from `/input`):
```json
{
  "mode": "create", "journal_preset": "elsevier_wide", "palette": "nature_biomed",
  "title": "Concise Mechanism Headline", "subtitle": "Key Method / Assay",
  "conditions": ["pH 7.4", "37 °C", "n = 6"], "scale_bar": {"label": "50 nm"},
  "legend": [{"label": "This work", "series_index": 0, "shape": "swatch"}, {"label": "Inhibition", "shape": "inhibit"}],
  "panels": [
    {"id": "p1", "role": "problem", "step_badge": "1. CHALLENGE", "title": "Bottleneck",
     "motif": {"type": "comparison_split", "labels": ["Control", "Ours"]}, "bullets": ["Key limitation"]},
    {"id": "p2", "role": "mechanism", "step_badge": "2. MECHANISM", "title": "Core Pathway",
     "motif": {"type": "cell_membrane", "labels": ["Ligand", "Receptor", "Cascade"]}, "bullets": ["Causal step"]},
    {"id": "p3", "role": "result", "step_badge": "3. RESULT", "title": "Verified Outcome",
     "mini_chart": {"type": "bar", "title": "Response", "unit": "s",
       "data_file": "replicates.csv", "x_col": "group", "y_col": "t90_s", "aggregate": "mean_sd"},
     "kpis": [{"value": "6.8", "unit": "s", "label": "t90", "delta": "4.2x faster", "tone": "positive"}]}
  ],
  "sources": [{"id": "S1", "file": "paper.pdf", "location": "Table 1", "claim": "Verified result", "verified": true}],
  "uncertainty": ["Scope caveat"]
}
```
  - **Motifs**: `cell_membrane`, `cell_organelle`, `protein_complex`, `dna_rna_helix`, `antibody_y`, `vesicle_liposome`, `pathway_chain`, `catalyst_surface`, `nanoparticle_core_shell`, `crystal_lattice`, `benzene_molecule`, `electrode_cell`, `microfluidic_chip`, `sensor_probe`, `spectrometer_beam`, `neural_layers`, `encoder_decoder`, `database_cohort`, `comparison_split`.
  - **Charts**: `bar`, `grouped_bar`, `line_series`, `scatter`, `heatmap_grid` (inline `categories`/`series` OR direct CSV/TSV binding via `data_file`, `x_col`, `y_col`, optional `group_col`, `aggregate: "mean_sd"|"mean_sem"|"none"`).
  - **Palettes**: `nature_biomed`, `cell_molecular`, `acs_materials`, `okabe_ito_clean`, `viridis_data`.
- **Path A2 — Surgical Edit (`"mode": "edit"`)**: Populate `edit_plan.operations` (`replace_text`, `trim_text`, `remove_elements`, `recolor_palette`, `resize_canvas`/`adapt_journal`, `translate_layer`, `set_attribute`, `inject_badge`, `inject_scale_bar`, `inject_legend`) to preserve untouched vector layers & log `svg_diff.json`.
- **Path B — Bespoke Custom SVG (`--mode audit-existing`)**: For specialized biological/structural artwork or custom SVG surgery, write/edit a clean layered SVG to `/app/work/custom.svg` and run Step 3 with `--mode audit-existing --svg /app/work/custom.svg` (plus `--starting-svg /input/orig.svg` if editing).

### Step 3: Run 1-Command Pipeline, Inspect Previews & Close Contract Gaps

```bash
# Path A (Create / Surgical Edit):
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/ga_spec.json --case-json /input/case.json \
  --source-dir /input --out-dir /app/output --work-dir /app/work

# Path B (Bespoke / Custom-Edited SVG):
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode audit-existing --svg /app/work/custom.svg \
  [--starting-svg /input/orig.svg] [--preset nature_banner] \
  --case-json /input/case.json --source-dir /input --out-dir /app/output --work-dir /app/work
```

- **Auto-loaded extra fields**: Write any bespoke `output_contract` values to `/app/work/extra_contract_fields.json` (merged automatically in both Path A & Path B) or pass `--extra-result-fields '{...}'` whenever `[CONTRACT_GAP]` appears.
- **Calibrated Hard Blockers (exit 2 -> `status="partial"`)**: `SVG_MISSING_OR_CORRUPT`, `NON_EDITABLE_TEXT`, `UNREPLACED_PLACEHOLDER`, `PHYSICAL_UNIT_MISMATCH`, `ASPECT_RATIO_MISMATCH` (>30% vs explicit preset), `MINI_POSTER_TEXT_OVERLOAD` (>350 words, create-only), `TOC_MICRO_FONT_UNREADABLE` (<=3.5 px), `SEVERE_OVERLAP_OR_CLIPPING` (create-only, >60 px), `SOURCE_EDIT_DESTRUCTIVE`, `RENDERER_UNAVAILABLE`, `EXPORT_MISSING`.
- All stylistic/metric checks (`UNVERIFIED_METRIC_ADVISORY`, `LOW_CONTRAST_ADVISORY`, `WORD_COUNT_SLIGHTLY_HIGH`, `TOC_FONT_SMALL`, `ASPECT_RATIO_NOTICE`, `MINOR_BBOX_PROXIMITY`) emit advisory `[WARN]` without forcing `partial`.

## Journal Presets & Resources

| Preset | Px @ 300 DPI | Ratio | Layout |
|---|---|---|---|
| `elsevier_wide` / `elsevier_tall` | `1328x531` / `531x1328` | `2.50:1` / `0.40:1` | `three_panel_horizontal` / `vertical_flow` |
| `acs_toc` / `rsc_toc` / `wiley_toc` | `974x526` / `945x472` / `1299x709` | `1.85` / `2.00` / `1.83` | `three_panel_horizontal` |
| `nature_banner` / `nature_wide` / `grant_overview` | `1600x900` / `1600x800` / `1600x900` | `1.78` / `2.00` / `1.78` | `three_panel_horizontal` |
| `cell_square` / `custom` | `1200x1200` / exact `canvas` | `1.00:1` / custom | `quadrant_square` / `auto` |

- `scripts/`: `inspect_case.py`, `build_ga_svg.py`, `motif_library.py`, `edit_ga_svg.py`, `render_and_audit.py`, `run_pipeline.py`, `ga_common.py`, `self_check.py`.
- `references/` & `templates/`: `journal_specs.json`, `palettes.json`, `visual_grammar.md`, `ga_spec_schema.json`, `minimal_example_spec.json`.
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
