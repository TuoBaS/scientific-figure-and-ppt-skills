# Diagram Specification Schema (Entity–Connection–Step–Flow IR)

This document defines the canonical JSON Intermediate Representation (`diagram_spec.json`) consumed by `scripts/build_diagram.py` and `scripts/run_pipeline.py --mode build`, plus the surgical edit schema (`edit_ops.json`) consumed by `scripts/edit_svg.py`.

## 1. Canonical Build IR (`diagram_spec.json`)

```json
{
  "diagram_type": "apparatus | process_flow | technical_roadmap | hybrid",
  "title": "Figure Title",
  "subtitle": "Optional concise scope/context subtitle",
  "palette": "okabe_ito | nature_clean | ieee_technical | bio_pastel",
  "language": "bilingual | zh-CN | en",
  "direction": "horizontal | vertical",
  "show_legend": true,
  "legend_title": "图例 / Legend",
  "zones": [
    {
      "id": "zone_1",
      "label": "Subsystem or Phase Title",
      "phase_number": "1",
      "objective": "Optional phase objective (roadmap mode)",
      "deliverables": ["Deliverable 1", "Deliverable 2"],
      "order": 0,
      "source_ref": {"file": "paper.pdf", "location": "Section 2.1", "quote": "..."}
    }
  ],
  "entities": [
    {
      "id": "laser_1",
      "label": "CW Diode Laser",
      "sublabel": "Optional short model/detail",
      "symbol": "laser",
      "zone_id": "zone_1",
      "step_number": "1",
      "count": 1,
      "row": 0,
      "col": 0,
      "parameters": [
        {"name": "wavelength", "value": "532", "unit": "nm", "raw": "532 nm"},
        {"name": "power", "value": "20", "unit": "mW", "raw": "20 mW"}
      ],
      "badges": ["Optional output/tag pill (roadmap cards)"],
      "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "532 nm CW laser at 20 mW"}
    }
  ],
  "flows": [
    {
      "id": "flow_1",
      "source": "laser_1",
      "target": "lens_1",
      "source_port": "right",
      "target_port": "left",
      "modality": "optical_beam",
      "label": "532 nm excitation",
      "bidirectional": false,
      "step_order": 1,
      "source_ref": {"file": "paper.pdf", "location": "p.3", "quote": "focused onto sample"}
    }
  ],
  "insets": [
    {
      "id": "inset_1",
      "target_entity": "cell_1",
      "title": "Zoom: Catalyst Interface",
      "items": ["Cu-Ag GDE (1 cm^2)", "0.1 M KHCO3 electrolyte"]
    }
  ],
  "uncertainties": [
    {
      "item": "Exact purge valve model",
      "reason": "Not stated in source Methods",
      "impact": "Rendered as generic valve without invented model code"
    }
  ],
  "source_materials": [{"file": "paper.pdf", "role": "Primary Methods"}],
  "source_facts": [
    {"value": "532", "unit": "nm", "raw": "532 nm"},
    {"value": "20", "unit": "mW", "raw": "20 mW"}
  ],
  "notes": "Optional figure footnote / provenance summary"
}
```

### Forgiving Shorthand Aliases Supported Automatically

- Root keys: `type`/`mode`/`kind` -> `diagram_type`; `phases`/`stages`/`swimlanes` -> `zones`; `components`/`nodes`/`steps`/`modules` -> `entities`; `connections`/`edges`/`links`/`arrows` -> `flows`; `uncertainty`/`unknowns`/`gaps` -> `uncertainties`.
- Entity fields: `name`/`title` -> `label`; `kind`/`category`/`type` -> `symbol`; `phase_id`/`zone`/`phase` -> `zone_id`; `step` -> `step_number`; `params`/`specs`/`conditions` -> `parameters` (accepts strings like `["532 nm", "20 mW"]` or dicts!).
- Flow fields: `from`/`src` -> `source`; `to`/`dst` -> `target`; `channel`/`type`/`kind` -> `modality`; `annotation`/`condition` -> `label`; shorthand 2–4 element arrays `[source, target, modality, label]` also accepted.
- Positioning: omit `row`/`col`/`x`/`y` to let the topological/swimlane engine place nodes automatically; supply `(row, col)` for crisp apparatus grid control!

## 2. Surgical Edit Specification (`edit_ops.json`)

```json
{
  "title": "Revised Apparatus Schematic",
  "source_facts": [{"value": "785", "unit": "nm", "raw": "785 nm"}],
  "edit_ops": [
    {
      "op": "replace_text",
      "target_id": "entity-laser_1",
      "target_text": "532 nm",
      "new_text": "785 nm",
      "reason": "Switch excitation source per revision instruction",
      "source_ref": {"file": "task.md", "location": "Rev 1"}
    },
    {
      "op": "add_entity",
      "near_entity": "daq_1",
      "dx": 0,
      "dy": 150,
      "entity": {
        "id": "pid_1",
        "label": "PID Temp Controller",
        "symbol": "power_supply",
        "parameters": ["298 K"]
      },
      "reason": "Add closed-loop temperature controller"
    },
    {
      "op": "add_flow",
      "flow": {
        "id": "flow_temp",
        "source": "pid_1",
        "target": "reactor_1",
        "modality": "thermal_link",
        "label": "298 K PID"
      },
      "reason": "Connect thermal control loop"
    }
  ]
}
```

Supported `op` values: `replace_text` (`update_label`, `update_parameter`), `update_style` (`recolor`), `switch_palette`, `add_entity` (`add_node`), `add_flow` (`add_edge`), `reverse_flow`, `translate_element` (`nudge_label`), `remove_element`.
