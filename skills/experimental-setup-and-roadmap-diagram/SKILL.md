---
name: experimental-setup-and-roadmap-diagram
description: >
  Generate or surgically edit publication-grade, source-traceable experimental apparatus schematics,
  biological/wet-lab workflows, CSV/JSON source-data paired charts, quantitative parameter tables,
  process flowcharts, and phased technical roadmaps as layered editable SVG + vector PDF + high-DPI
  PNG with Entity-Connection-Step-Flow IR, calibrated QA, figure_gold_standard, and zero-null result.json.
---

# Experimental Setup & Technical Roadmap Diagram Skill (v4.0)

Produce **layered, editable, source-traceable** apparatus schematics, biological workflows, paired source-data charts, quantitative parameter tables, process flowcharts, and technical roadmaps as SVG + vector PDF + high-DPI PNG.

- **In Scope**: `apparatus`, `bio_workflow` (`cell_culture`, `membrane_zone`, `protein_node`, `gene_locus`, `activation ->`, `inhibition -|`, `phosphorylation +P`), paired CSV/TSV/JSON `data_panel`, quantitative `parameter_table`, `process_flow`, `technical_roadmap` (`decision_gate` `Pass`/`Iterate` pills), and source-preserving surgical SVG `edit`.
- **Out of Scope**: Statistical curve fitting; judging scientific soundness of protocols; full manuscript LaTeX/Word typesetting.

## 3-Step Single Golden Path (Budget: 64 req / 900 s / 16384 tok — Always use `python -B`)

### Step 1 — Inspect Inputs & Index Full PDFs (up to 100 pages)

```bash
python -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

Read `/app/work/case_manifest.json` and `/app/work/<stem>_indexed_text.txt` (actual input files are ground truth; never fabricate omitted components or values — log gaps in `uncertainties`). Check `recommended_mode` (`build`|`edit`), `output_contract_keys`, `data_tables`, and `svgs`.

### Step 2 — Refine Draft Skeleton into Verified IR (`spec.json`) or `edit_ops.json`

#### Compact Inline Schemas

- **Apparatus / Bio Workflow + Optional CSV `data_panel` & `parameter_table` (`/app/work/spec.json`)**:
```json
{
  "diagram_type": "apparatus | bio_workflow", "title": "...", "subtitle": "...", "palette": "okabe_ito | bio_pastel", "language": "bilingual",
  "zones": [{"id": "z1", "label": "Subsystem / Compartment", "order": 0}],
  "entities": [{"id": "e1", "zone_id": "z1", "step_number": "1", "symbol": "laser|lens|dichroic|mfc|pump|valve|reactor|electrode_cell|spectrometer|daq_pc|cell_culture|membrane_zone|protein_node|gene_locus", "label": "Name", "row": 0, "col": 0, "parameters": ["532 nm", "20 mW"], "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "..."}}],
  "flows": [{"id": "f1", "source": "e1", "target": "e2", "modality": "optical_beam|fluid_gas_flow|material_sample|electrical_power|control_data_signal|thermal_link|waste_exhaust|activation|inhibition|phosphorylation", "label": "532 nm", "bidirectional": false}],
  "data_panel": {"panel_label": "(b)", "main_panel_label": "(a)", "title": "Measured Data", "chart_type": "bar|line|scatter", "source_file": "/input/data.csv", "x_col": "Cond", "y_cols": ["WT", "Drug"], "err_cols": ["WT_SD", "Drug_SD"], "y_label": "Activity", "y_unit": "%", "position": "right"},
  "parameter_table": {"title": "Key Operating Parameters", "headers": ["Parameter", "Value", "Unit", "Source"], "rows": [["Wavelength (λ)", "532", "nm", "paper.pdf p.3"]], "position": "bottom"},
  "uncertainties": [{"item": "...", "reason": "Not stated in source", "impact": "Omitted"}],
  "source_facts": [{"value": "532", "unit": "nm", "raw": "532 nm"}]
}
```

- **Technical Roadmap / Process Flow with `decision_gate` (`"diagram_type": "technical_roadmap"`)**:
```json
{
  "diagram_type": "technical_roadmap", "title": "...", "palette": "nature_clean", "direction": "horizontal",
  "zones": [{"id": "p1", "phase_number": "1", "label": "Phase 1", "objective": "Goal", "deliverables": ["Output A"], "order": 0}],
  "entities": [
    {"id": "m1", "zone_id": "p1", "step_number": "1.1", "symbol": "milestone_card|deliverable_card", "label": "Task", "sublabel": "Method", "badges": ["KPI"], "row": 0},
    {"id": "g1", "zone_id": "p1", "step_number": "1.2", "symbol": "decision_gate", "label": "Yield >= 85%?", "row": 1}
  ],
  "flows": [
    {"id": "r1", "source": "g1", "target": "m2", "modality": "workflow_sequence", "branch": "Pass", "label": "Scale-up"},
    {"id": "r2", "source": "g1", "target": "m1", "modality": "feedback_loop", "branch": "Iterate", "label": "Retune"}
  ]
}
```

- **Surgical SVG Edit (`/app/work/edit_ops.json` — canonical XML SHA-256 preserves untouched `<g>` layers)**:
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
Other ops: `update_parameter`, `update_style`, `switch_palette`, `reverse_flow`, `translate_element`, `remove_element`.

### Step 3 — 1-Command Build/Edit, Export, QA & Zero-`null` Result Packaging

```bash
# Build Mode:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode build --spec /app/work/spec.json \
  --case-json /input/case.json --work-dir /app/work --out-dir /app/output --stem figure

# Edit Mode:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode edit --source-svg /input/existing.svg --edit-ops /app/work/edit_ops.json \
  --case-json /input/case.json --work-dir /app/work --out-dir /app/output --stem figure
```

#### Post-Run Checklist
1. **Zero-`null` Contract**: `run_pipeline.py` auto-loads `/app/work/extra_contract_fields.json` + merges `--extra-result-fields`. If stdout reports `[CONTRACT_GAP]`, write grounded values into `/app/work/extra_contract_fields.json` and re-run cleanly.
2. **Calibrated Verdict**: Exit `0` writes `"status": "completed"` (`hard_blocker_count == 0`). Advisory warnings never downgrade `"completed"` to `"partial"`. Fix only genuine blockers (`SVG_MISSING_OR_INVALID_XML`, `NON_EDITABLE_OUTPUT`, `DISCONNECTED_OR_DANGLING_FLOW`, `PHYSICAL_UNIT_CONTRADICTION`, `PLACEHOLDER_TOKEN_DETECTED`, `UNTOUCHED_LAYER_CORRUPTED`, severe `build` overlap/clipping, or export failure).
3. **Visual & Integrity Check**: Inspect `/app/output/figure.png` when available; never fabricate missing parameters or fake binary exports (keep `"status": "partial"` with honest `limits` if blocked). Optional check: `python -B /skills/weekly-skill/scripts/self_check.py`.

## Resources & Public Repository

- **Public GitHub**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- References: `references/diagram_spec_schema.md`, `references/symbol_and_modality_guide.md`, `references/qa_rubric_and_failure_modes.md`, `references/benchmark_and_eval_guide.md`
- Illustrative templates: `examples/minimal_apparatus_spec.json`, `examples/minimal_roadmap_spec.json`
