# Diagram Specification Schema (Entity–Connection–Step–Flow IR v4.0)

Defines the canonical JSON IR (`spec.json`) for `scripts/build_diagram.py` / `scripts/run_pipeline.py --mode build`, optional CSV/TSV/JSON `data_panel` binding, quantitative `parameter_table` summary inset, `decision_gate` semantic branch pills, and surgical `edit_ops.json` for `scripts/edit_svg.py`.

## 1. Canonical Build IR (`diagram_spec.json`)

```json
{
  "diagram_type": "apparatus | bio_workflow | process_flow | technical_roadmap | hybrid",
  "title": "Figure Title",
  "subtitle": "Optional concise scope/context subtitle",
  "palette": "okabe_ito | nature_clean | ieee_technical | bio_pastel",
  "language": "bilingual | zh-CN | en",
  "direction": "horizontal | vertical",
  "show_legend": true,
  "zones": [
    {
      "id": "zone_1",
      "label": "Subsystem, Compartment, or Phase Title",
      "phase_number": "1",
      "objective": "Optional phase objective (roadmap mode)",
      "deliverables": ["Deliverable 1"],
      "order": 0
    }
  ],
  "entities": [
    {
      "id": "ent_1",
      "label": "CW Diode Laser",
      "sublabel": "Optional short detail",
      "symbol": "laser",
      "zone_id": "zone_1",
      "step_number": "1",
      "count": 1,
      "row": 0,
      "col": 0,
      "parameters": [
        {"name": "wavelength", "value": "532", "unit": "nm", "raw": "532 nm"}
      ],
      "badges": ["Optional output/tag pill"],
      "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "532 nm laser"}
    }
  ],
  "flows": [
    {
      "id": "flow_1",
      "source": "ent_1",
      "target": "ent_2",
      "modality": "optical_beam | activation | inhibition | phosphorylation | workflow_sequence | feedback_loop | ...",
      "branch": "Optional Pass | Yes | Iterate | No (renders emerald/rose badge on decision_gate branches)",
      "label": "532 nm excitation",
      "bidirectional": false,
      "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "..."}
    }
  ],
  "data_panel": {
    "panel_label": "(b)",
    "main_panel_label": "(a)",
    "title": "Measured Activity vs Condition",
    "chart_type": "bar | line | scatter",
    "source_file": "/input/source_data.csv",
    "x_col": "Condition",
    "y_cols": ["WT_Activity", "Inhibitor_Activity"],
    "err_cols": ["WT_SD", "Inhibitor_SD"],
    "series_labels": ["Control", "+Inhibitor (10 μM)"],
    "x_label": "Treatment",
    "y_label": "Relative Activity",
    "y_unit": "%",
    "position": "right | bottom",
    "show_values": true
  },
  "parameter_table": {
    "title": "关键运行参数表 / Key Operating Parameters",
    "headers": ["Parameter", "Value", "Unit", "Source Ref"],
    "rows": [
      ["Temperature (T)", "298", "K", "paper.pdf p.3"],
      ["Pressure (P)", "101.3", "kPa", "paper.pdf p.3"],
      ["Sample Size (n)", "3", "replicates", "paper.pdf p.4"]
    ],
    "position": "bottom | right"
  },
  "insets": [],
  "uncertainties": [],
  "source_materials": [{"file": "paper.pdf", "role": "Primary Methods"}],
  "source_facts": [{"value": "532", "unit": "nm", "raw": "532 nm"}],
  "notes": "Optional figure footnote"
}
```

### Forgiving Shorthand Aliases

- Root: `type`/`mode`/`kind` -> `diagram_type`; `phases`/`stages`/`swimlanes` -> `zones`; `components`/`nodes`/`steps`/`modules` -> `entities`; `connections`/`edges`/`links`/`arrows` -> `flows`; `chart_panel` -> `data_panel`; `uncertainty`/`unknowns`/`gaps` -> `uncertainties`.
- Entity: `name`/`title` -> `label`; `kind`/`category`/`type` -> `symbol`; `phase_id`/`zone`/`phase` -> `zone_id`; `step` -> `step_number`; `params`/`specs`/`conditions` -> `parameters` (strings like `["37 degC", "10 uM"]` or dicts).
- Flow: `from`/`src` -> `source`; `to`/`dst` -> `target`; `channel`/`type`/`kind` -> `modality`; shorthand arrays `[source, target, modality, label]`.

## 2. Surgical Edit Specification (`edit_ops.json`)

Supported `op` values: `replace_text` (`update_label`, `update_parameter`), `update_style` (`recolor`), `switch_palette`, `add_entity` (`add_node`), `add_flow` (`add_edge`, obstacle-aware routing + automatic legend slot reuse), `reverse_flow`, `translate_element` (`nudge_label`), `remove_element`.

## 3. Contract Auto-Loading (`/app/work/extra_contract_fields.json`)

To populate case-specific `output_contract` keys cleanly without modifying scripts, save a JSON object at `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py` before merging any `--extra-result-fields` override).
