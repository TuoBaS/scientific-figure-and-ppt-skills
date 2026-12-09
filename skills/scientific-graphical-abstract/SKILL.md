---
name: scientific-graphical-abstract
description: Create or surgically edit source-bound, layered editable scientific Graphical Abstracts (SVG + vector PDF + high-DPI PNG + TOC thumbnail and grayscale print previews) with journal presets, BioRender-style motifs, CSV auto-aggregation, provenance mapping, and visual QA.
---

# Scientific Graphical Abstract Skill

Build publication-grade, single-page scientific **Graphical Abstracts** (`Problem -> Method / Mechanism -> Key Quantitative Result -> Conclusion`) delivering **layered editable SVG**, **vector PDF**, **high-DPI PNG (`>= 300 DPI`)**, **TOC thumbnail & grayscale previews**, **provenance map**, **gold-standard QA**, and zero-`null` `result.json`.

## Scope & Hard Rules

- **In scope**: Visual narrative extraction, bio/materials/AI vector motifs, CSV/source-bound mini-charts & KPIs, journal presets, colorblind/grayscale safety, and source-preserving surgical SVG editing.
- **Out of scope**: Manuscript prose writing, statistical re-modeling, or experimental design.
- **Rules**:
  1. **Read real files first** (`/input/case.json`, `/input/task.md`, indexed PDFs, CSVs, `.svg`). Never invent data from labels.
  2. **Never fabricate metrics, curves, or units.** Bind charts directly to CSVs (`data_file`) or verified source numbers; log gaps in `uncertainty`.
  3. **No mini-poster walls.** Use crisp visual grammar and causal arrows (`activate ->`, `inhibit -|`, `convert`, `indirect -->`) preserving validity conditions (`pH`, temp, `n`, species).
  4. **Zero `null` `output_contract` fields.** Save custom contract fields to `/app/work/extra_contract_fields.json` (auto-loaded) or `--extra-result-fields`.
  5. **Honest `status`**: Exit `0` (`completed`) when `hard_blocker_count == 0`; set `partial` ONLY for genuine unresolvable blockers.

## 3-Step Harbor Execution Loop (Single Golden Path)

Paths: Skill `/skills/weekly-skill`, inputs `/input`, work `/app/work`, output `/app/output`. Budget: **64 requests / 900 s** — deliver a clean verified build early, then polish.

### Step 1: Inspect Inputs & Index Full PDFs (up to 100 pages)

```bash
python3 -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --out /app/work/inspection_summary.json \
  --emit-skeleton /app/work/draft_ga_spec.json
```

Read `/app/work/inspection_summary.json`, `/input/task.md`, and `/app/work/<stem>_indexed_text.txt` (full page-indexed PDF text, critical for multi-page biological sources) to confirm `"create"` vs `"edit"`, journal preset, verified entities/metrics, and `output_contract`.

### Step 2: Author `/app/work/ga_spec.json` (`create` OR `edit`)

- **Create Mode (`"mode": "create"`)** — Turn-1 template (replace strictly from `/input`; supports 2–4 panels):
```json
{
  "mode": "create", "journal_preset": "nature_banner", "palette": "cell_molecular",
  "title": "Targeted Receptor Blockade Suppresses Inflammatory Cascade", "subtitle": "pH 7.4 · 37 °C · n = 6",
  "conditions": ["pH 7.4", "37 °C", "n = 6"], "scale_bar": {"label": "85 nm"},
  "legend": [{"label": "Treatment", "series_index": 0, "shape": "swatch"}, {"label": "Inhibition", "shape": "inhibit"}],
  "panels": [
    {"id": "p1", "role": "problem", "step_badge": "1. CHALLENGE", "title": "Chronic Activation",
     "motif": {"type": "comparison_split", "labels": ["Control", "Decoy"]}, "bullets": ["Sustained signaling"]},
    {"id": "p2", "role": "mechanism", "step_badge": "2. MECHANISM", "title": "Signaling Blockade",
     "motif": {"type": "bio_signaling_cascade",
       "labels": ["Cytokine", "Receptor", "p-IKK", "NF-kB", "IL-6 Gene"],
       "causal_edges": [{"relation": "activate"}, {"relation": "inhibit"}, {"relation": "indirect"}]}},
    {"id": "p3", "role": "result", "step_badge": "3. RESULT", "title": "Verified Efficacy",
     "mini_chart": {"type": "bar", "title": "Serum IL-6", "unit": "pg/mL",
       "data_file": "replicates.csv", "x_col": "group", "y_col": "il6_pg_ml", "aggregate": "mean_sd"},
     "kpis": [{"value": "-83.1", "unit": "%", "label": "IL-6 Drop", "delta": "p < 0.001", "tone": "positive"}]}
  ],
  "sources": [{"id": "S1", "file": "paper.pdf", "location": "Fig. 3 / CSV", "claim": "Verified result", "verified": true}],
  "uncertainty": ["Scope caveat"]
}
```
  - **Motifs (20)**: `bio_signaling_cascade` (bilayer receptor dimer, `(P)` phosphorylation, `->`/`-|`/`-->`, nuclear dome & mito), `cell_membrane`, `cell_organelle`, `protein_complex`, `dna_rna_helix`, `antibody_y`, `vesicle_liposome`, `pathway_chain`, `catalyst_surface`, `nanoparticle_core_shell`, `crystal_lattice`, `benzene_molecule`, `electrode_cell`, `microfluidic_chip`, `sensor_probe`, `spectrometer_beam`, `neural_layers`, `encoder_decoder`, `database_cohort`, `comparison_split`.
  - **Charts (5)**: `bar`, `grouped_bar`, `line_series`, `scatter`, `heatmap_grid` (inline OR CSV-bound `data_file`, `x_col`, `y_col`, `group_col`, `aggregate: "mean_sd"|"mean_sem"|"none"`).
  - **Layouts & Palettes**: `auto`, `three_panel_horizontal`, `four_panel_horizontal`, `quadrant_square`, `vertical_flow`, `two_panel_comparison`; `nature_biomed`, `cell_molecular`, `acs_materials`, `okabe_ito_clean`, `viridis_data`.
- **Surgical Edit Mode (`"mode": "edit"`)**: Populate `edit_plan` (`source_svg`, `target_preset`, `operations`: `replace_text`, `trim_text`, `remove_elements`, `recolor_palette`, `resize_canvas`/`adapt_journal`, `translate_layer`, `set_attribute`, `inject_badge`, `inject_scale_bar`, `inject_legend`) to preserve untouched vector layers and emit `change_records.json` + `svg_diff.json`.

### Step 3: Run 1-Command Pipeline, Inspect & Close Gaps

```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/ga_spec.json --case-json /input/case.json \
  --source-dir /input --out-dir /app/output --work-dir /app/work
```

Outputs in `/app/output/`: `graphical_abstract.{svg,pdf,png}`, `graphical_abstract_toc_thumb.png`, `graphical_abstract_grayscale.png`, `provenance_map.json`, `audit_report.json`, `figure_gold_standard.{json,md}`, `result.json` (+ `change_records.json` & `svg_diff.json` in edit mode).

1. Visually inspect `graphical_abstract.png`, `*_toc_thumb.png`, and `audit_report.json`.
2. Close any `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json` (auto-loaded) or `--extra-result-fields '{...}'` and re-run Step 3.
3. Fix only hard blockers (`SVG_MISSING_OR_CORRUPT`, `NON_EDITABLE_TEXT`, `UNREPLACED_PLACEHOLDER`, `PHYSICAL_UNIT_MISMATCH`, `ASPECT_RATIO_MISMATCH` >30% explicit preset, `MINI_POSTER_TEXT_OVERLOAD` >350w create-only, `TOC_MICRO_FONT_UNREADABLE` <=3.5 px, `SEVERE_OVERLAP_OR_CLIPPING` create-only >60 px, `SOURCE_EDIT_DESTRUCTIVE`, `RENDERER_UNAVAILABLE`, `EXPORT_MISSING`). Advisory `[WARN]` never downgrades `status`.

## Journal Presets & Resources

| Preset | Px @ 300 DPI | Ratio | Layout |
|---|---|---|---|
| `elsevier_wide` / `elsevier_tall` | `1328x531` / `531x1328` | `2.50` / `0.40` | `three_panel_horizontal` / `vertical_flow` |
| `acs_toc` / `rsc_toc` / `wiley_toc` | `974x526` / `945x472` / `1299x709` | `1.85` / `2.00` / `1.83` | `three_panel_horizontal` |
| `nature_banner` / `nature_wide` / `grant_overview` | `1600x900` / `1600x800` / `1600x900` | `1.78` / `2.00` / `1.78` | `three_panel_horizontal` / `four_panel_horizontal` |
| `cell_square` / `custom` | `1200x1200` / exact `canvas` | `1.00` / custom | `quadrant_square` / `auto` |

- `scripts/`: `inspect_case.py`, `build_ga_svg.py`, `motif_library.py`, `edit_ga_svg.py`, `render_and_audit.py`, `run_pipeline.py`, `ga_common.py`, `self_check.py`.
- `references/` & `templates/`: `journal_specs.json`, `palettes.json`, `visual_grammar.md`, `benchmark_and_qa_guide.md`, `ga_spec_schema.json`, `minimal_example_spec.json`.
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
