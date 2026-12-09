---
name: experimental-setup-and-roadmap-diagram
description: >
  Generate or surgically edit publication-grade, source-traceable experimental apparatus schematics,
  biological/wet-lab workflow & mechanism diagrams, source-data-bound paired charts (CSV/TSV/JSON),
  numbered process flowcharts, and phased technical roadmaps as layered editable SVG + vector PDF +
  high-DPI PNG with structured Entity-Connection-Step-Flow IR, Path B bespoke SVG audit, calibrated
  unit/visual QA, figure_gold_standard documentation, and zero-null Harbor result packaging.
---

# Experimental Setup & Technical Roadmap Diagram Skill (v2.0)

Turn grounded research materials (paper PDFs, equipment BOMs, experimental methods, biological protocols, source CSV/TSV/JSON tables, or existing `.svg` figures) into **editable, source-traceable, publication-ready** apparatus schematics, biological workflows, paired data charts, process flowcharts, and technical roadmaps.

## Scope & Boundaries

- **In Scope**:
  - **Experimental Apparatus & Bio Workflows (`apparatus` / `bio_workflow`)**: optical benches, electrocatalytic/chemical reactors, fluidic/gas manifolds, thermal/cryo rigs, wet-lab & cellular/molecular workflows (`cell_culture`, `membrane_zone`, `protein_node`, `gene_locus`, `activation ->`, `inhibition -|`, `phosphorylation +P`), local zoom insets, and **paired source-data-bound charts (`data_panel` from real `.csv`/`.tsv`/`.json`)**.
  - **Process Flowcharts (`process_flow`) & Technical Roadmaps (`technical_roadmap`)**: numbered sequential/parallel steps, decision gates, multi-phase horizontal/vertical swimlanes, deliverables/milestones, and outer-gutter closed-loop feedback buses.
  - **Source-Preserving SVG Editing (`edit`) & Bespoke SVG Audit (`audit-existing`)**: surgical JSON edits preserving untouched `<g>` layers via SHA-256 verification, OR Path B direct bespoke SVG authoring/editing wrapped by our full render + QA + gold-standard + Harbor `result.json` pipeline.
- **Out of Scope**: Statistical hypothesis testing or regression fitting; judging scientific soundness of experimental protocols; full manuscript LaTeX/Word typesetting.

## 3-Step Harbor Execution Loop

Runtime: Skill at `/skills/weekly-skill`, inputs at `/input` (`case.json`, `task.md`, source PDFs/CSVs/SVGs), scratch at `/app/work`, deliverables at `/app/output` (`result.json`, `.svg`, `.pdf`, `.png`, `figure_gold_standard.json/.md`). Budget: **64 requests / 900 s / 16384 tokens**. Always invoke Python with `python -B`.

### Step 1 — Inspect Case & Extract Grounded Source Facts

```bash
python -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

1. Read `/app/work/case_manifest.json` and `/app/work/extracted_sources.txt` — actual input files are the sole ground truth (never assume content from labels or fabricate missing data).
2. Check `recommended_mode` (`build` or `edit`), `output_contract_keys`, `extracted_parameters`, `data_tables` (discovered `.csv`/`.tsv` columns & rows), and any PDF/SVG warnings.

### Step 2 — Choose Path A (Declarative IR / Surgical Edit) or Path B (Bespoke SVG)

- **Path A1 — Build from IR (`/app/work/diagram_spec.json`)**:
  - Refine the **Entity–Connection–Step–Flow IR** (`diagram_type`, `title`, `subtitle`, `palette`, `language`, `zones`, `entities`, `flows`, `insets`, optional `data_panel` bound to real CSV/TSV/JSON `source_file`, `uncertainties`, `source_materials`, `source_facts`).
  - Pick symbols from `references/symbol_and_modality_guide.md` (38+ apparatus, bio/wet-lab, and roadmap glyphs) and redundant color+dash/cap modalities (`optical_beam`, `fluid_gas_flow`, `material_sample`, `electrical_power`, `control_data_signal`, `thermal_link`, `mechanical_link`, `workflow_sequence`, `feedback_loop`, `waste_exhaust`, `activation`, `inhibition`, `phosphorylation`).
  - Attach `source_ref` (`{file, location, quote}`). Disclose omitted or ambiguous source relations in `uncertainties` rather than guessing.
- **Path A2 — Surgical Edit (`/app/work/edit_ops.json`)**:
  - Apply declarative operations (`replace_text`, `update_parameter`, `update_style`, `switch_palette`, `add_entity`, `add_flow`, `reverse_flow`, `translate_element`, `remove_element`) targeting exact IDs/text while keeping untouched `<g>` layers SHA-256 identical.
- **Path B — Bespoke / Directly Edited SVG Escape Hatch (`--mode audit-existing`)**:
  - When a case demands custom geometry, bespoke biological illustration, or direct XML surgery on a complex input `.svg`, write or edit the clean layered `.svg` directly (preserving editable `<text>`, CJK font stack, and semantic `<g>` groups), then pass it to Step 3 with `--mode audit-existing` so all exports, diffs, gold standards, and `result.json` contracts are generated identically.

### Step 3 — 1-Command Render, Calibrated QA, Gold Standard & Result Packaging

```bash
# Path A1 — Build from IR (supports paired CSV/JSON data_panel):
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode build --spec /app/work/diagram_spec.json \
  --case-json /input/case.json --out-dir /app/output --stem figure

# Path A2 — Surgical Source-Preserving Edit:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode edit --source-svg /input/existing.svg --edit-ops /app/work/edit_ops.json \
  --case-json /input/case.json --out-dir /app/output --stem figure

# Path B — Audit, Render & Package a Bespoke or Directly Edited SVG:
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode audit-existing --svg /app/work/custom_figure.svg \
  [--source-svg /input/original.svg] [--source-facts /app/work/facts.json] \
  --case-json /input/case.json --out-dir /app/output --stem figure
```

#### Post-Run Checklist
1. **Zero-`null` `output_contract` Rule**: If stdout prints `[CONTRACT_GAP] Unresolved output_contract fields: [...]`, immediately re-run with `--extra-result-fields '{"<key>": <grounded_value>}'` (or a JSON file path) until zero unresolved or `null` contract keys remain.
2. **Calibrated Hard Blockers vs Warnings**: Exit code `0` writes `"status": "completed"` (`hard_blocker_count == 0`). Advisory warnings (`MINOR_TEXT_TIGHTNESS`, `LOW_CONTRAST_SECONDARY_TEXT`, `UNCERTAINTY_ITEMS_PRESENT`, etc.) NEVER downgrade `"completed"` to `"partial"`. Fix only genuine `[HARD_BLOCKER]` items (corrupt XML, non-editable SVG, dangling flows, same-dimension unit conflict vs `source_facts`, missing multi-modality legend, severe clipping/overlap, untouched-layer corruption, or failed export).
3. **Visual Inspection**: Inspect `/app/output/figure.png` (if image reading is available) to verify legible CJK/Latin text, crisp arrows/T-bars, accurate data values, and clean visual balance.
4. **Honest Partial Reporting**: Never fabricate missing scientific parameters or fake PDF/PNG binaries. If inputs are unreadable or no renderer is available, keep `"status": "partial"` with concrete `limits`.

## Resources & Public Repository

- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- Schema & shorthand aliases: `references/diagram_spec_schema.md`
- 38+ vector symbols, 13 modalities, palettes: `references/symbol_and_modality_guide.md`
- Calibrated QA rubric & failure playbooks: `references/qa_rubric_and_failure_modes.md`
- Illustrative examples (non-answer templates): `examples/minimal_apparatus_spec.json`, `examples/minimal_roadmap_spec.json`
- Standalone integrity check: `python -B /skills/weekly-skill/scripts/self_check.py`
