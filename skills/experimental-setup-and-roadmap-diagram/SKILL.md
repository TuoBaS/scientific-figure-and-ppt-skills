---
name: experimental-setup-and-roadmap-diagram
description: >
  Generate or surgically edit publication-grade, source-traceable experimental apparatus schematics,
  biological/wet-lab workflow & mechanism diagrams, source-data-bound paired charts (CSV/TSV/JSON),
  numbered process flowcharts, and phased technical roadmaps as layered editable SVG + vector PDF +
  high-DPI PNG with structured Entity-Connection-Step-Flow IR, Path B bespoke SVG audit, calibrated
  QA, figure_gold_standard documentation, and zero-null Harbor result packaging.
---

# Experimental Setup & Technical Roadmap Diagram Skill (v3.0)

Build or surgically edit **layered, editable, source-traceable** scientific apparatus schematics, biological/wet-lab workflows, paired source-data charts, process flowcharts, and technical roadmaps as SVG + vector PDF + high-DPI PNG.

- **In Scope**: Experimental setups (`apparatus`), biological assays/pathways (`bio_workflow` with `cell_culture`, `membrane_zone`, `protein_node`, `gene_locus`, `activation ->`, `inhibition -|`, `phosphorylation +P`), paired CSV/TSV/JSON charts (`data_panel`), process flowcharts (`process_flow`), phased roadmaps (`technical_roadmap`), surgical SVG edits (`edit`), and Path B bespoke SVG audits (`--audit-existing`).
- **Out of Scope**: Statistical curve fitting; judging scientific soundness of protocols; full manuscript LaTeX/Word typesetting.

## 3-Step Harbor Loop (Budget: 64 req / 900 s / 16384 tok — Always use `python -B`)

### Step 1 — Inspect All Inputs & Index Full PDFs (up to 100 pages)

```bash
python -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

Read `/app/work/case_manifest.json` and per-PDF `/app/work/<stem>_indexed_text.txt` (actual input files are the sole ground truth; never fabricate missing parts or values — disclose gaps in `uncertainties`). Check `recommended_mode`, `output_contract_keys`, `data_tables`, and `svgs`.

### Step 2 — Choose Path A (Declarative IR / Surgical Edit) or Path B (Bespoke SVG)

#### Compact Inline Schemas (Eliminates Schema Lookups)

- **Apparatus / Bio Workflow + Optional CSV `data_panel` (`/app/work/diagram_spec.json`)**:
```json
{
  "diagram_type": "apparatus | bio_workflow",
  "title": "...", "subtitle": "...", "palette": "okabe_ito | bio_pastel", "language": "bilingual",
  "zones": [{"id": "z1", "label": "Zone / Compartment", "order": 0}],
  "entities": [{"id": "e1", "zone_id": "z1", "step_number": "1", "symbol": "laser|lens|dichroic|mfc|pump|valve|reactor|electrode_cell|spectrometer|daq_pc|cell_culture|membrane_zone|protein_node|gene_locus", "label": "Name", "row": 0, "col": 0, "parameters": ["532 nm", "20 mW"], "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "..."}}],
  "flows": [{"id": "f1", "source": "e1", "target": "e2", "modality": "optical_beam|fluid_gas_flow|material_sample|electrical_power|control_data_signal|thermal_link|waste_exhaust|activation|inhibition|phosphorylation", "label": "532 nm", "bidirectional": false}],
  "data_panel": {"panel_label": "(b)", "main_panel_label": "(a)", "title": "Measured Data", "chart_type": "bar|line|scatter", "source_file": "/input/data.csv", "x_col": "Cond", "y_cols": ["WT", "Drug"], "err_cols": ["WT_SD", "Drug_SD"], "y_label": "Activity", "y_unit": "%", "position": "right"},
  "uncertainties": [{"item": "...", "reason": "Not stated in source", "impact": "Omitted"}],
  "source_facts": [{"value": "532", "unit": "nm", "raw": "532 nm"}]
}
```

- **Technical Roadmap (`"diagram_type": "technical_roadmap"`)**:
```json
{
  "diagram_type": "technical_roadmap", "title": "...", "palette": "nature_clean", "direction": "horizontal",
  "zones": [{"id": "p1", "phase_number": "1", "label": "Phase 1 Title", "objective": "Goal", "deliverables": ["Output A"], "order": 0}],
  "entities": [{"id": "m1", "zone_id": "p1", "step_number": "1.1", "symbol": "milestone_card|decision_gate|deliverable_card", "label": "Task", "sublabel": "Method", "badges": ["KPI"], "row": 0}],
  "flows": [{"id": "r1", "source": "m1", "target": "m2", "modality": "workflow_sequence|feedback_loop", "label": "Input"}]
}
```

- **Surgical Edit (`/app/work/edit_ops.json` — canonical XML SHA-256 preserves untouched `<g>` layers)**:
```json
{
  "operations": [
    {"op": "replace_text", "target_id": "entity-laser_1", "target_text": "532 nm", "new_text": "785 nm", "reason": "Rev 1"},
    {"op": "add_entity", "near_entity": "daq_1", "dx": 220, "dy": 0, "entity": {"id": "pid_1", "label": "PID", "symbol": "power_supply", "parameters": ["298 K"]}},
    {"op": "add_flow", "flow": {"id": "f_new", "source": "pid_1", "target": "cell_1", "modality": "thermal_link", "label": "298 K"}}
  ],
  "source_facts": [{"value": "785", "unit": "nm", "raw": "785 nm"}]
}
```
Other `op` values: `update_style`, `switch_palette`, `reverse_flow`, `translate_element`, `remove_element`.

- **Path B — Bespoke / Directly Edited SVG (`--audit-existing`)**: When a case requires custom biological illustration or direct XML surgery beyond declarative specs, write/edit the layered editable `.svg` directly (keep `<text>` editable, CJK font stack, semantic `<g>` layers) and pass it to Step 3 with `--audit-existing`.

### Step 3 — 1-Command Build/Edit/Audit, Export & Zero-`null` Result Packaging

```bash
# Path A1 — Build from IR (+ optional CSV data_panel):
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode build --spec /app/work/diagram_spec.json \
  --case-json /input/case.json --work-dir /app/work --out-dir /app/output --stem figure

# Path A2 — Surgical Source-Preserving Edit:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode edit --source-svg /input/existing.svg --edit-ops /app/work/edit_ops.json \
  --case-json /input/case.json --work-dir /app/work --out-dir /app/output --stem figure

# Path B — Audit, Diff, Render & Package Bespoke / Directly Edited SVG:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --svg /app/work/custom.svg [--source-svg /input/original.svg] \
  --case-json /input/case.json --work-dir /app/work --out-dir /app/output --stem figure
```

#### Post-Run Checklist
1. **Zero-`null` Contract**: `run_pipeline.py` auto-loads `/app/work/extra_contract_fields.json` and merges `--extra-result-fields`. If stdout shows `[CONTRACT_GAP]`, write grounded values into `/app/work/extra_contract_fields.json` (or pass `--extra-result-fields`) and re-run until zero unresolved keys remain.
2. **Calibrated QA Verdict**: Exit `0` writes `"status": "completed"` (`hard_blocker_count == 0`). Advisory warnings (`UNVERIFIED_PARAMETER_ADVISORY`, `MINOR_TEXT_TIGHTNESS`, `BORDER_MARGIN_ADVISORY`, `MISSING_MODALITY_LEGEND_ADVISORY` in `edit`/Path B) NEVER downgrade `"completed"` to `"partial"`. Genuine blockers: malformed XML, non-editable SVG, dangling flows, `PHYSICAL_UNIT_CONTRADICTION` (e.g. `50 mV` vs `50 mA`), literal whole-word `TODO`/`TBD`/`FIXME`, untouched-layer corruption, catastrophic Path A overlap (`>48%`) or clipping (`>80px`), or failed export.
3. **Visual Check & Honesty**: Inspect `/app/output/figure.png` when possible. Never fabricate missing parameters or fake binary exports; if blocked by corrupt input or missing renderer, keep `"status": "partial"` with concrete `limits`.

## Resources & Public Repository

- **Public GitHub**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- Detailed docs: `references/diagram_spec_schema.md`, `references/symbol_and_modality_guide.md`, `references/qa_rubric_and_failure_modes.md`
- Illustrative templates: `examples/minimal_apparatus_spec.json`, `examples/minimal_roadmap_spec.json`
- Self-check: `python -B /skills/weekly-skill/scripts/self_check.py`
