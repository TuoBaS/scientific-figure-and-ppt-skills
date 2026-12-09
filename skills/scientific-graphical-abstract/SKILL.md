---
name: scientific-graphical-abstract
description: Create, surgically edit, or audit-and-export bespoke source-bound scientific Graphical Abstracts (layered editable SVG + vector PDF + high-DPI PNG + TOC thumbnail and grayscale print previews) with journal presets, provenance mapping, and visual QA.
---

# Scientific Graphical Abstract Skill

Produce publication-grade, single-page scientific **Graphical Abstracts** (`Problem -> Method / Mechanism -> Key Quantitative Result -> Conclusion`) as **layered editable SVG** plus verified **vector PDF**, **high-DPI PNG (`>= 300 DPI`)**, **TOC thumbnail preview**, **grayscale print preview**, **provenance map**, and **gold-standard QA record**.

## Scope & Hard Rules

- **In scope**: Visual narrative extraction, domain motifs, source-bound mini-charts & KPIs, journal aspect-ratio presets, colorblind/grayscale safety, source-preserving surgical SVG editing, bespoke SVG audit-and-export, and QA.
- **Out of scope**: Full manuscript prose writing, new statistical modeling, or experimental design.
- **Non-negotiable rules**:
  1. **Read actual input files first** (`/input/case.json`, `/input/task.md`, PDFs, CSV/TSV/JSON tables, existing `.svg`). Never invent data from labels.
  2. **Never fabricate metrics, curves, units, or error bars.** Equivalent units (`ug/mL`=`μg/mL`, `degC`=`°C`, `fold`=`x`) and exact derived ratios/deltas are verified against sources; omit missing data with an uncertainty note.
  3. **No mini-poster walls.** Use crisp visual grammar and causal arrows (`activate ->`, `inhibit -|`, `convert`, `indirect -->`) while preserving validity conditions (`pH`, temp, `n`, species, dataset).
  4. **Zero `null` `output_contract` fields.** Close every `[CONTRACT_GAP]` via `--extra-result-fields`.
  5. **Honest `status`**: Exit `0` (`status="completed"`) when `hard_blocker_count == 0`. Set `status="partial"` ONLY for genuine unresolvable blockers (encrypted/corrupt PDF, missing source data, unavailable renderer).

## 3-Step Harbor Execution Loop

Paths: Skill `/skills/weekly-skill`, inputs `/input`, work `/app/work`, deliverables `/app/output`. Budget: **64 requests / 900 s** — deliver a verified build early, then refine.

### Step 1: Inspect Materials & Emit Draft Skeleton

```bash
python3 -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input \
  --out /app/work/inspection_summary.json \
  --emit-skeleton /app/work/draft_ga_spec.json
```

Read `/app/work/inspection_summary.json` and `/input/task.md` to confirm:
- **Path A (Structured Create / Surgical Edit)** vs **Path B (Bespoke Custom SVG + `--mode audit-existing`)**.
- Target journal preset (or custom `width x height` & DPI), exact entities/relations/numbers, and `output_contract` fields.

### Step 2: Author `/app/work/ga_spec.json` (Path A) OR Craft/Edit Bespoke SVG (Path B)

- **Path A1 — Structured Create (`"mode": "create"`)**:
  - Refine `/app/work/draft_ga_spec.json` into `/app/work/ga_spec.json` (replace ALL `[PLACEHOLDER]` markers; see `references/visual_grammar.md`, `references/journal_specs.json`, `references/palettes.json`, `templates/ga_spec_schema.json`).
  - Define 2–4 panels (`problem`, `mechanism`/`method`, `result`, optional `conclusion`), domain motifs (`cell_membrane`, `cell_organelle`, `protein_complex`, `dna_rna_helix`, `antibody_y`, `vesicle_liposome`, `pathway_chain`, `catalyst_surface`, `nanoparticle_core_shell`, `crystal_lattice`, `benzene_molecule`, `electrode_cell`, `microfluidic_chip`, `sensor_probe`, `spectrometer_beam`, `neural_layers`, `encoder_decoder`, `database_cohort`, `comparison_split`), source-bound `mini_chart` (`bar`, `grouped_bar`, `line_series`, `scatter`, `heatmap_grid`), `kpis`, `legend`, `conditions`, optional `scale_bar`, `sources`, and `uncertainty`.
- **Path A2 — Surgical Edit (`"mode": "edit"`)**:
  - Set `"edit_plan": {"source_svg": "/input/...", "target_preset": "...", "operations": [...]}` to revise existing `.svg` **without destroying untouched layers** (`replace_text`, `trim_text`, `remove_elements`, `recolor_palette`, `resize_canvas`/`adapt_journal`, `translate_layer`, `set_attribute`, `inject_badge`, `inject_scale_bar`, `inject_legend`).
- **Path B — Bespoke Custom SVG Escape Hatch (`--mode audit-existing`)**:
  - When a case requires specialized custom biological/structural artwork or bespoke SVG surgery beyond template motifs, write/edit a clean layered SVG (semantic `<g id>`, live `<text>`, `data-provenance` tags, colorblind-safe palette) to `/app/work/custom.svg`, then pass it directly to Step 3 with `--mode audit-existing --svg /app/work/custom.svg` (plus `--starting-svg /input/orig.svg` if editing an existing file!).

### Step 3: Run 1-Command Pipeline, Inspect Previews & Close Gaps

**Path A (Create / Surgical Edit)**:
```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/ga_spec.json \
  --case-json /input/case.json \
  --source-dir /input \
  --out-dir /app/output \
  --work-dir /app/work
```

**Path B (Bespoke / Custom-Edited SVG Audit & Export)**:
```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode audit-existing \
  --svg /app/work/custom.svg \
  [--starting-svg /input/original.svg] \
  [--preset nature_banner] \
  --case-json /input/case.json \
  --source-dir /input \
  --out-dir /app/output \
  --work-dir /app/work
```

Outputs in `/app/output/`: `graphical_abstract.svg`, `graphical_abstract.pdf`, `graphical_abstract.png` (`>= 300 DPI`), `graphical_abstract_toc_thumb.png`, `graphical_abstract_grayscale.png`, `provenance_map.json`, `audit_report.json`, `figure_gold_standard.json/.md`, `result.json` (+ `change_records.json` & `svg_diff.json` when editing).

**Fast Fix Loop**:
1. Inspect PNG + `*_toc_thumb.png` + `figure_gold_standard.md` and check stdout for `[BLOCKER]` or `[CONTRACT_GAP]`.
2. Fill any `[CONTRACT_GAP]` custom key via `--extra-result-fields '{"key": "..."}'` until zero gaps remain.
3. Resolve genuine hard blockers only (`SVG_MISSING_OR_CORRUPT`, `NON_EDITABLE_TEXT`, `ASPECT_RATIO_MISMATCH` >±12%, `MINI_POSTER_TEXT_OVERLOAD`, `TOC_MICRO_FONT_UNREADABLE`, `SEVERE_OVERLAP_OR_CLIPPING`, `UNVERIFIED_OR_FABRICATED_METRIC`, `LOW_CONTRAST_UNREADABLE`, `SOURCE_EDIT_DESTRUCTIVE`, `RENDERER_UNAVAILABLE`). Advisory `[WARN]` notes do not downgrade `status`.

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

## Package Resources & Public Repository

- `scripts/`: `inspect_case.py`, `build_ga_svg.py`, `motif_library.py`, `edit_ga_svg.py`, `render_and_audit.py`, `run_pipeline.py`, `ga_common.py`, `self_check.py`.
- `references/` & `templates/`: `journal_specs.json`, `palettes.json`, `visual_grammar.md`, `ga_spec_schema.json`, `minimal_example_spec.json`.
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
