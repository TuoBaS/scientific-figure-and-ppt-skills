---
name: experimental-setup-and-roadmap-diagram
description: >
  Paradigm-2 scientific diagramming Skill (Modes A/B/C) to build or surgically edit layered
  editable experimental setups, primary biological protocols, paired CSV/XLSX charts, parameter
  tables, and phased roadmaps as SVG + PDF + 300 DPI PNG with external SVG DOM inventory,
  composable setup_kit.py, C14N XML diff preservation, calibrated QA, and zero-null result.json.
---

# Experimental Setup & Technical Roadmap Diagram Skill (v5.0 — Paradigm 2)

Build or surgically edit **layered, editable, source-traceable** apparatus schematics, biological/wet-lab protocols, paired source-data charts, parameter tables, and phased roadmaps as SVG + vector PDF + 300 DPI PNG.

- **In Scope**: Apparatus (`apparatus`), biological protocols (`bio_workflow`), CSV/TSV/XLSX/JSON charts (`data_panel`), 3-line tables (`parameter_table`), phased roadmaps (`technical_roadmap` + `decision_gate`), composable bespoke layouts (`setup_kit.py`), and external SVG surgical editing (`svg_surgical.py`).
- **Out of Scope**: Statistical curve fitting; judging scientific soundness of protocols; manuscript typesetting.

## Step 1 — Turn-1 Forensic Input Inspection (Run First with `python -B`)

```bash
python -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

Read `/app/work/case_manifest.json` plus:
- Per-PDF full text (<= 100 pages): `/app/work/<stem>_indexed_text.txt`
- Tabular CSV/TSV/XLSX/JSON exact stats (`mean`, `sd`, `sem`, `median`, `n`, `unit`) in `data_tables`
- **External SVG DOM Inventory**: `/app/work/<stem>_svg_inventory.json` (`viewBox`, CSS classes, fonts, markers, `<g>` layers + `inkscape:label`, every `<text>`/`<tspan>` `(x, y, fill, parent_g_id)`, and `<path>`/`<line>` vectors)

Input files are the sole ground truth — never invent omitted parts, values, or data; log gaps in `uncertainties`.

## Step 2 — Clear 3-Mode Routing (Budget: 64 req / 900 s / 16384 tok)

| Mode | When to Use | Authoring Entry Point | Pipeline Command |
|---|---|---|---|
| **Mode A: Declarative JSON IR** | Standard apparatus schematics, 3–4 phase roadmaps (`decision_gate` + `parameter_table`), or paired CSV charts | Refine `/app/work/spec.json` | `run_pipeline.py --mode build --spec /app/work/spec.json` |
| **Mode B: Composable `setup_kit.py`** | Bespoke multi-unit apparatus, primary bio protocols (`figure03`), or custom spatial layouts | Write Python script with `SetupCanvas` -> saves `.svg` + `/app/work/provenance.json` | `run_pipeline.py --audit-existing --svg /app/work/custom.svg` |
| **Mode C: External SVG Surgical Edit** | Revising **any external `.svg`** (`figure02`: Inkscape, Matplotlib, Illustrator, BioRender) | Write `/app/work/edit_ops.json` using `<stem>_svg_inventory.json` | `run_pipeline.py --mode edit --source-svg /input/orig.svg --edit-ops /app/work/edit_ops.json` (or `--audit-existing --svg /app/work/edited.svg --starting-svg /input/orig.svg`) |

### Mode A — Compact Inline JSON IR (`/app/work/spec.json`)

```json
{
  "diagram_type": "apparatus | bio_workflow | technical_roadmap", "title": "...", "palette": "okabe_ito | bio_pastel | nature_clean", "language": "bilingual",
  "zones": [{"id": "z1", "phase_number": "1", "label": "Zone / Phase", "objective": "Goal", "deliverables": ["Out A"], "order": 0}],
  "entities": [{"id": "e1", "zone_id": "z1", "step_number": "1", "symbol": "laser|lens|dichroic|mfc|pump|valve|reactor|electrode_cell|spectrometer|daq_pc|cell_culture|thermocycler|centrifuge|sequencer|microfluidic_chip|membrane_zone|protein_node|gene_locus|milestone_card|decision_gate", "label": "Name", "row": 0, "col": 0, "parameters": ["532 nm", "20 mW"], "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "..."}}],
  "flows": [{"id": "f1", "source": "e1", "target": "e2", "modality": "optical_beam|fluid_gas_flow|material_sample|electrical_power|control_data_signal|thermal_link|workflow_sequence|feedback_loop|waste_exhaust|activation|inhibition|phosphorylation", "branch": "Pass|Iterate", "label": "532 nm"}],
  "data_panel": {"panel_label": "(b)", "main_panel_label": "(a)", "title": "Measured Data", "chart_type": "bar|line|scatter", "source_file": "/input/data.csv", "x_col": "Cond", "y_cols": ["WT", "Drug"], "err_cols": ["WT_SD", "Drug_SD"], "y_label": "Activity", "y_unit": "%", "position": "right"},
  "parameter_table": {"title": "Key Operating Parameters", "headers": ["Parameter", "Value", "Unit", "Source"], "rows": [["T", "298", "K", "p.3"]], "position": "bottom"},
  "source_facts": [{"value": "532", "unit": "nm", "raw": "532 nm"}]
}
```

### Mode B — Composable `setup_kit.py` Snippet (15-Line Bespoke Protocol + Provenance)

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
from setup_kit import SetupCanvas
c = SetupCanvas(1320, 740, title="Primary Bio Assay & Readout", subtitle="Source-bound workflow", palette="bio_pastel")
c.draw_zone(36, 112, 760, 400, "湿实验样本制备与光学读出 / Wet-Lab & Optical Assay")
e1 = c.draw_bio_unit(60, 145, "Cell Culture", kind="cell_culture", step="1", params=["37 °C"], source_ref="paper.pdf p.4")
e2 = c.draw_bio_unit(300, 145, "PCR Thermal Cycler", kind="thermocycler", step="2", params=["35 cycles"], source_ref="paper.pdf p.4")
e3 = c.draw_bio_unit(540, 145, "NGS Sequencer", kind="sequencer", step="3", params=["150 bp"], source_ref="paper.pdf p.5")
c.draw_flow_arrow(e1, e2, modality="material", label="Extracted RNA", source_ref="paper.pdf p.4")
c.draw_flow_arrow(e2, e3, modality="process_step", label="cDNA Library", source_ref="paper.pdf p.5")
c.draw_mini_bar_chart(830, 112, 450, 390, "QC Yield", ["Ctrl", "Treated"], {"Yield": [42.0, 88.5]}, {"Yield": [3.1, 4.4]}, y_label="Yield", y_unit="ng/uL")
c.draw_parameter_table(36, 530, 1244, "Operating Conditions", ["Step", "Param", "Value", "Source"], [["1", "Temp", "37 °C", "p.4"]])
c.add_legend(y=640); c.add_footer("Grounded in paper.pdf"); c.provenance.add_source_fact("37", "°C")
c.save("/app/work/custom.svg", "/app/work/provenance.json")
```
Then run: `python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing --svg /app/work/custom.svg --case-json /input/case.json --work-dir /app/work --out-dir /app/output --stem figure`

### Mode C — Forensic External SVG Surgical Edit (`/app/work/edit_ops.json`)

```json
{
  "operations": [
    {"op": "replace_text", "target_id": "layer-labels", "match_text": "532 nm", "new_text": "785 nm", "reason": "Rev 1"},
    {"op": "update_style", "selector": "path.beam_old", "stroke": "#D55E00", "stroke-width": "2.4", "reason": "Colorblind-safe"},
    {"op": "reverse_arrow_or_recolor", "target_id": "arrow_3", "reverse": true, "stroke": "#0072B2"},
    {"op": "add_annotation", "x": 620, "y": 84, "text": "298 K PID", "color": "#C0392B"},
    {"op": "normalize_fonts"}
  ]
}
```
Supported ops: `replace_text` (`match_text`/`regex_text`), `set_attribute`, `update_style`, `reverse_arrow_or_recolor`, `add_annotation`, `inject_legend`, `normalize_fonts`, `add_entity`, `add_flow`, `translate_element`, `remove_element`. Target via `target_id` (incl. `inkscape:label`), `selector`, `match_text`, or `regex_text`. Untouched `<g>` layers are verified via C14N XML SHA-256 (`untouched_xml_preservation_pct=100.0%`, `collateral_damage_count=0`).

## Step 3 — Mandatory 2-Pass Self-Critique Loop & Zero-`null` Delivery

1. **Pass 1 (Execute & Audit)**: Run `run_pipeline.py` (produces `.svg`, `.pdf`, 300 DPI `.png`, `qa_report.json`, `figure_gold_standard.json/.md`, `svg_diff.json`, `result.json`).
2. **Pass 2 (Critique & Polish)**:
   - Check `/app/output/qa_report.json` (`hard_blockers`, `visual_craft_metrics`: `nice_axis_ticks_ok`, `text_overlap_pairs`, `pill_clipping_warnings`, `untouched_xml_preservation_pct`) and visually inspect `/app/output/figure.png`.
   - On `[CONTRACT_GAP]`, write grounded values into `/app/work/extra_contract_fields.json` (auto-loaded in all 3 modes) and re-run once so zero `null` fields remain and `status="completed"`, `self_check_pass=True`.
   - Never fabricate missing data or fake PDF/PNG binaries; if input is corrupt or renderer missing, keep `status="partial"` with concrete `limits`.

## Resources & Public Repository

- **Public GitHub**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- References: `references/diagram_spec_schema.md`, `references/symbol_and_modality_guide.md`, `references/qa_rubric_and_failure_modes.md`, `references/benchmark_and_eval_guide.md`
- Self-check: `python -B /skills/weekly-skill/scripts/self_check.py`
