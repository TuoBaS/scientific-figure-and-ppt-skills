---
name: scientific-graphical-abstract
description: Create or surgically edit source-bound, layered editable scientific Graphical Abstracts (SVG + vector PDF + high-DPI PNG + TOC thumbnail and grayscale print previews) with journal dimension presets, provenance mapping, and programmatic visual QA.
---

# Scientific Graphical Abstract Skill

Produce publication-grade, single-page scientific **Graphical Abstracts** (`Problem -> Method / Mechanism -> Key Quantitative Result -> Conclusion`) as **layered editable SVG** plus verified **vector PDF**, **high-DPI PNG (`>= 300 DPI`)**, **TOC thumbnail preview**, **grayscale print preview**, **provenance map**, and **gold-standard QA record**.

## Scope & Hard Rules

- **In scope**: Visual narrative extraction, domain scientific motifs, strictly source-bound vector mini-charts & KPI callouts, journal aspect-ratio formatting, colorblind/grayscale accessibility, source-preserving surgical SVG editing, and export QA.
- **Out of scope**: Full manuscript prose writing, new statistical modeling, or experimental protocol design.
- **Non-negotiable integrity rules**:
  1. **Read actual input files first** (`/input/case.json`, `/input/task.md`, PDFs, CSV/TSV/JSON tables, existing `.svg`). Never infer or fabricate data from topic labels.
  2. **Never invent metrics, curves, units, or error bars.** Every plotted number and KPI must trace to inspected sources or be explicitly omitted with an uncertainty note.
  3. **No mini-poster cramming.** Condense prose into clean visual grammar, short phrases, and clear spatial/causal arrows (`activate ->`, `inhibit -|`, `convert`, `indirect -->`) while preserving key validity conditions (e.g., pH, temperature, `n`, species, dataset).
  4. **Zero `null` `output_contract` fields.** Resolve every required contract field reported by `[CONTRACT_GAP]` via `--extra-result-fields`.
  5. **Honest `status` discipline**: Exit `0` (`status="completed"`) when `hard_blocker_count == 0`. Downgrade to `status="partial"` ONLY for genuine unresolvable blockers (e.g., encrypted/unreadable PDF, missing source data, unavailable renderer) and clearly document limitations.

## 3-Step Harbor Execution Loop

Runtime paths: Skill at `/skills/weekly-skill`, inputs at `/input`, scratch at `/app/work`, final deliverables at `/app/output`. Budget: **64 requests / 900 s** — save a working verified deliverable early, then refine if needed.

### Step 1: Inspect Materials & Emit Draft Skeleton

```bash
python3 -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input \
  --out /app/work/inspection_summary.json \
  --emit-skeleton /app/work/draft_ga_spec.json
```

Read `/app/work/inspection_summary.json` (and `/input/task.md`, plus full PDF/CSV extracts if needed) to verify:
- Mode: **`create`** (from papers/tables/descriptions) vs **`edit`** (existing `.svg` requires source-preserving revision).
- Target journal preset or custom `width x height` & DPI.
- Exact scientific entities, causal/spatial relationships, real numeric values/units, and validity conditions.
- Required `output_contract` fields in `/input/case.json`.

### Step 2: Author Verified `/app/work/ga_spec.json`

Refine `/app/work/draft_ga_spec.json` into `/app/work/ga_spec.json` (replace ALL `[PLACEHOLDER]` markers; consult `references/visual_grammar.md`, `references/journal_specs.json`, `references/palettes.json`, and `templates/ga_spec_schema.json`).

- **Create Mode (`"mode": "create"`)**:
  - Pick matching `journal_preset` (or `"custom"` with exact `canvas.width_px`/`height_px`/`unit`/`target_dpi`), `palette` (`nature_biomed`, `cell_molecular`, `acs_materials`, `okabe_ito_clean`, `viridis_data`), and `language` (`en`, `zh`, `bilingual`).
  - Define 2-4 crisp panels (`problem`, `mechanism`/`method`, `result`, optional `conclusion`), assigning strongest width weight to the core mechanism (`~0.41` in 3-panel wide layouts).
  - Choose domain motifs (`cell_membrane`, `cell_organelle`, `protein_complex`, `dna_rna_helix`, `antibody_y`, `vesicle_liposome`, `pathway_chain`, `catalyst_surface`, `nanoparticle_core_shell`, `crystal_lattice`, `benzene_molecule`, `electrode_cell`, `microfluidic_chip`, `sensor_probe`, `spectrometer_beam`, `neural_layers`, `encoder_decoder`, `database_cohort`, `comparison_split`) and strictly source-bound `mini_chart` (`bar`, `grouped_bar`, `line_series`, `scatter`, `heatmap_grid`) + headline `kpis`.
  - Include `legend`, `conditions` (experimental scope), optional `scale_bar`, `sources`, and honest `uncertainty`.
- **Surgical Edit Mode (`"mode": "edit"`)**:
  - Set `"edit_plan": {"source_svg": "/input/...", "target_preset": "...", "operations": [...]}` to edit existing `.svg` **without flattening or destroying untouched layers**.
  - Supported surgical ops: `replace_text`, `trim_text`, `remove_elements`, `recolor_palette`, `resize_canvas` / `adapt_journal`, `translate_layer`, `set_attribute`, `inject_badge`, `inject_scale_bar`, `inject_legend`.

### Step 3: Run 1-Command Pipeline, Inspect Previews & Close Gaps

```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/ga_spec.json \
  --case-json /input/case.json \
  --source-dir /input \
  --out-dir /app/output \
  --work-dir /app/work
```

Outputs written to `/app/output/`:
- `graphical_abstract.svg` (layered editable source, live `<text>`, semantic `<g id="layer-...">`)
- `graphical_abstract.pdf` (vector PDF) & `graphical_abstract.png` (high-DPI `>= 300 DPI`)
- `graphical_abstract_toc_thumb.png` (journal TOC legibility simulation) & `graphical_abstract_grayscale.png` (grayscale print check)
- `provenance_map.json`, `audit_report.json`, `figure_gold_standard.json`, `figure_gold_standard.md`, `result.json` (plus `change_records.json` & `svg_diff.json` in edit mode)

**Verification & Fast Fix Loop**:
1. Check stdout for `[BLOCKER]` or `[CONTRACT_GAP]`.
2. Visually inspect `graphical_abstract.png` and `graphical_abstract_toc_thumb.png` (if image viewing is available) or verify `figure_gold_standard.md` for overlap, truncation, entity accuracy, and TOC readability.
3. If any `[CONTRACT_GAP]` appears for a custom field in `/input/case.json`, re-run `run_pipeline.py` with `--extra-result-fields '{"custom_field": "..."}'` (or JSON file path) until zero gaps remain.
4. Only fix genuine hard blockers (`SVG_MISSING_OR_CORRUPT`, `NON_EDITABLE_TEXT`, `ASPECT_RATIO_MISMATCH`, `MINI_POSTER_TEXT_OVERLOAD`, `TOC_MICRO_FONT_UNREADABLE`, `SEVERE_OVERLAP_OR_CLIPPING`, `UNVERIFIED_OR_FABRICATED_METRIC`, `LOW_CONTRAST_UNREADABLE`, `SOURCE_EDIT_DESTRUCTIVE`, `RENDERER_UNAVAILABLE`). Advisory `[WARN]` items do not require downgrading `status`.

## Journal Preset Reference

| Preset | Dimensions (px @ 300 DPI) | Physical Print | Ratio | Rec. Words | Default Layout |
|---|---|---|---|---|---|
| `elsevier_wide` | `1328 x 531` | `112.4 x 45.0 mm` | `2.50:1` | `<= 95` | `three_panel_horizontal` |
| `elsevier_tall` | `531 x 1328` | `45.0 x 112.4 mm` | `0.40:1` | `<= 95` | `vertical_flow` |
| `acs_toc` | `974 x 526` | `82.5 x 44.5 mm` | `1.85:1` | `<= 80` | `three_panel_horizontal` |
| `nature_banner` | `1600 x 900` | `180.0 x 101.3 mm` | `1.78:1` | `<= 110` | `three_panel_horizontal` |
| `nature_wide` | `1600 x 800` | `180.0 x 90.0 mm` | `2.00:1` | `<= 100` | `three_panel_horizontal` |
| `cell_square` | `1200 x 1200` | `101.6 x 101.6 mm` | `1.00:1` | `<= 115` | `quadrant_square` |
| `rsc_toc` | `945 x 472` | `80.0 x 40.0 mm` | `2.00:1` | `<= 75` | `three_panel_horizontal` |
| `wiley_toc` | `1299 x 709` | `110.0 x 60.0 mm` | `1.83:1` | `<= 95` | `three_panel_horizontal` |
| `grant_overview` | `1600 x 900` | `210.0 x 118.1 mm` | `1.78:1` | `<= 115` | `three_panel_horizontal` |

## Package Resources

- `scripts/inspect_case.py` — Input PDF/CSV/SVG/contract inspector & draft skeleton emitter.
- `scripts/build_ga_svg.py` + `scripts/motif_library.py` — Pure-Python layered editable SVG & verified mini-chart builder.
- `scripts/edit_ga_svg.py` — Source-preserving surgical SVG editor + `change_records.json` / `svg_diff.json`.
- `scripts/render_and_audit.py` — Multi-backend PDF/PNG renderer, TOC thumbnail & grayscale simulator, and QA auditor.
- `scripts/run_pipeline.py` — End-to-end orchestrator & zero-`null` `result.json` assembler.
- `scripts/self_check.py` — Package hygiene and syntax validator.
- `references/` & `templates/` — `journal_specs.json`, `palettes.json`, `visual_grammar.md`, `ga_spec_schema.json`, `minimal_example_spec.json`.
