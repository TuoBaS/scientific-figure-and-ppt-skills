---
name: experimental-setup-and-roadmap-diagram
description: >
  Generate or surgically edit publication-grade, source-traceable experimental apparatus schematics,
  numbered process flowcharts, material/energy/signal flow diagrams, and phased technical roadmaps
  as layered editable SVG + vector PDF + high-DPI PNG with structured Entity-Connection-Step-Flow IR,
  parameter/unit verification, figure_gold_standard documentation, and zero-null Harbor result packaging.
---

# Experimental Setup & Technical Roadmap Diagram Skill

Turn grounded research materials (paper PDFs, equipment BOMs, experimental methods, protocols, or existing `.svg` figures) into **editable, verifiable, publication-ready** apparatus schematics, process flowcharts, and technical roadmaps — preserving strict source traceability, directional fidelity, CJK/Latin typography, and layer-safe editing.

## Scope & Boundaries

- **In Scope**:
  - **Experimental Apparatus / Setup Schematics (`apparatus`)**: optical benches, electrocatalytic/chemical reactors, fluidic/gas manifolds, thermal/cryo rigs, bio/wet-lab setups, DAQ/control loops, local zoom insets.
  - **Process Flowcharts (`process_flow`)**: numbered sequential/parallel steps, decision gates, recycle/feedback loops, waste outlets, 1-to-1 step-to-text correspondence.
  - **Technical Roadmaps (`technical_roadmap`)**: multi-phase research pipelines, horizontal/vertical swimlanes, phase objectives, deliverables/milestones, inter-phase dependencies, closed-loop feedback.
  - **Source-Preserving SVG Editing (`edit`)**: surgical updates to labels, numerical parameters/units, styles/palettes, added/removed apparatus or flows, and label collision nudges while preserving untouched `<g>` layers.
- **Out of Scope**: Statistical data analysis or numerical curve fitting; judging the underlying scientific validity of an experimental protocol; full manuscript LaTeX/Word typesetting.

## 3-Step Harbor Execution Loop

Runtime environment: Skill installed at `/skills/weekly-skill`, inputs under `/input` (`case.json`, `task.md`, source PDFs/text/SVGs), scratch under `/app/work`, final deliverables under `/app/output` (`result.json`, `.svg`, `.pdf`, `.png`, `figure_gold_standard.json/.md`). Budget: **64 requests / 900 s / 16384 tokens**. Always invoke scripts with `python -B` to avoid bytecode artifacts.

### Step 1 — Inspect Case & Extract Source Facts (1 command)

```bash
python -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

1. Read `/app/work/case_manifest.json` and `/app/work/extracted_sources.txt` (actual file contents are the sole ground truth — never infer parameters from labels alone).
2. Review `recommended_mode` (`build` or `edit`), `output_contract_keys`, `extracted_parameters`, and any PDF/SVG warnings.
3. Open `/app/work/draft_diagram_spec.json` (for `build`) or `/app/work/draft_edit_ops.json` (for `edit`).

### Step 2 — Author Verified Structured IR (or Surgical Edit Ops)

- **Build Mode (`/app/work/diagram_spec.json`)**:
  - Refine the **Entity–Connection–Step–Flow IR** (`diagram_type`, `title`, `subtitle`, `palette`, `language`, `zones`, `entities`, `flows`, `insets`, `uncertainties`, `source_materials`, `source_facts`).
  - Select exact apparatus/bio/roadmap symbols from `references/symbol_and_modality_guide.md` (`laser`, `lens`, `mirror`, `dichroic`, `reactor`, `mfc`, `pump`, `valve`, `electrode_cell`, `spectrometer`, `daq_pc`, `bioreactor`, `microscope`, `milestone_card`, `decision_gate`, etc.).
  - Assign distinct physical/logical **modalities** (`optical_beam`, `fluid_gas_flow`, `material_sample`, `electrical_power`, `control_data_signal`, `thermal_link`, `mechanical_link`, `workflow_sequence`, `feedback_loop`, `waste_exhaust`).
  - Verify **every entity name, component count, upstream/downstream arrow direction, step number, and numeric+unit value** against source text. Attach `source_ref` (`{file, location, quote}`).
  - **Anti-Fabrication Rule**: Never invent unmentioned parts, connections, or parameter values. List missing or ambiguous relations in `uncertainties` so they render transparently in the footer and gold standard.
- **Edit Mode (`/app/work/edit_ops.json`)**:
  - Specify declarative surgical operations (`replace_text`, `update_parameter`, `update_style`, `switch_palette`, `add_entity`, `add_flow`, `reverse_flow`, `translate_element`, `remove_element`) referencing exact IDs or text from `case_manifest.json`.
  - Keep `source_facts` populated from the revision instructions so QA verifies updated units and numbers.

### Step 3 — Run 1-Command Pipeline, Inspect Output & Close Contract Gaps

```bash
# Build Mode:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode build \
  --spec /app/work/diagram_spec.json \
  --case-json /input/case.json \
  --out-dir /app/output \
  --stem figure

# Edit Mode:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode edit \
  --source-svg /input/existing_figure.svg \
  --edit-ops /app/work/edit_ops.json \
  --case-json /input/case.json \
  --out-dir /app/output \
  --stem figure
```

This single command generates:
- Editable layered `/app/output/figure.svg` + `/app/output/diagram_ir.json` + `/app/output/traceability_map.json` (or `change_records.json` + `svg_diff.json` in `edit` mode)
- Exported `/app/output/figure.pdf` (vector) and `/app/output/figure.png` (high-DPI raster) via multi-tier renderer (`rsvg-convert` -> `inkscape` -> `cairosvg` -> headless `chromium`/`chrome`/`msedge` -> `pymupdf`)
- Automated DOM + parameter-fidelity + connectivity + legend + Pillow visual audit (`/app/output/audit_report.json`)
- Independent verification dossier (`/app/output/figure_gold_standard.json` & `.md`)
- Contract-complete `/app/output/result.json`

#### Post-Run Verification Checklist
1. **Zero-`null` `output_contract` Rule**: If stdout reports `[CONTRACT_GAP] Unresolved output_contract fields: [...]`, immediately re-run `run_pipeline.py` with `--extra-result-fields '{"<field>": <verified_value>}'` (or a JSON file path) until zero unresolved or `null` contract keys remain.
2. **Hard Blockers vs Advisory Warnings**:
   - Exit code `0` means `hard_blocker_count == 0` (`status: "ok"`). Advisory `warnings` do **not** downgrade status to `"partial"`.
   - Fix any `[HARD_BLOCKER]` (`SVG_MISSING_OR_INVALID_XML`, `NON_EDITABLE_OUTPUT`, `DISCONNECTED_OR_DANGLING_FLOW`, `UNVERIFIED_OR_MISMATCHED_PARAMETER`, `MISSING_MODALITY_LEGEND`, `SEVERE_TEXT_OVERLAP_OR_CLIPPING`, `UNTOUCHED_LAYER_CORRUPTED`, `RENDERER_UNAVAILABLE_OR_EXPORT_FAILED`) and re-run cleanly.
3. **Visual Inspection**: If multimodal image reading is available, inspect `/app/output/figure.png` to confirm zero overlapping labels, legible CJK/Latin text (no tofu boxes), accurate arrow tips, and clean visual balance.
4. **Honest Partial Reporting**: If inputs are corrupt/encrypted or no SVG renderer exists in the runtime container, never fabricate binary files or scientific values — keep `status: "partial"` with concrete `limits` and deliver the verified editable SVG + IR + gold standard.

## References & Examples

- Schema & shorthand normalization: `references/diagram_spec_schema.md`
- 34+ vector symbols, 10 modalities, palettes: `references/symbol_and_modality_guide.md`
- QA hard blockers, warnings, failure handling: `references/qa_rubric_and_failure_modes.md`
- Illustrative examples (non-answer templates): `examples/minimal_apparatus_spec.json`, `examples/minimal_roadmap_spec.json`
- Standalone integrity check: `python -B /skills/weekly-skill/scripts/self_check.py`
