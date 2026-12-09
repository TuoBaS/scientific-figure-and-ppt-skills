# Experimental Setup & Technical Roadmap Diagram Skill (`experimental-setup-and-roadmap-diagram`)

- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- **Author**: 咕咕嘎嘎
- **Version**: `3.0.0`

A pure-Python, zero-compiled-dependency scientific diagramming Skill for generating, surgically editing, and auditing **experimental apparatus schematics**, **biological/wet-lab mechanism & assay workflows**, **source-data-bound paired charts (CSV/TSV/JSON)**, **numbered process flowcharts**, and **phased technical roadmaps** as layered, editable SVG + vector PDF + high-DPI PNG with full source traceability and calibrated engineering QA.

## Key Capabilities (v3.0)

1. **Structured Intermediate Representation (Entity–Connection–Step–Flow IR)**
   - Decouples grounded source extraction from visual rendering via canonical JSON IR (`zones/phases`, `entities`, `flows`, `insets`, optional `data_panel`, `uncertainties`, `source_ref`, `source_facts`) with forgiving shorthand normalization.
2. **38+ Reusable Scientific Apparatus, Biological Workflow & Roadmap Symbols (`scripts/symbols.py`)**
   - **Optics & Photonics**: `laser`, `lens`, `mirror`, `dichroic`, `beam_splitter`, `prism`, `grating`, `detector`, `spectrometer`.
   - **Fluidics, Gas, Chemistry & Electrochemistry**: `gas_cylinder`, `mfc`, `pump`, `syringe_pump`, `valve`, `filter`, `reactor`, `sample_stage`, `furnace`, `cryostat`, `electrode_cell`, `microfluidic_chip`, `waste_exhaust`.
   - **Electronics & DAQ**: `power_supply`, `oscilloscope`, `daq_pc`.
   - **Wet-Lab Biology & Signaling**: `bioreactor`, `incubator`, `centrifuge`, `microscope`, `well_plate`, `chromatography`, `thermocycler`, `sample_vial`, `cell_culture`, `membrane_zone`, `protein_node`, `gene_locus`.
   - **Process & Technical Roadmaps**: `process_step`, `decision_gate`, `milestone_card`, `deliverable_card`, `data_store`, `generic_box`.
3. **13 Standardized Colorblind-Safe Flow Modalities (Including Bio Signaling)**
   - `optical_beam`, `fluid_gas_flow`, `material_sample`, `electrical_power`, `control_data_signal`, `thermal_link`, `mechanical_link`, `workflow_sequence`, `feedback_loop`, `waste_exhaust`, plus biological `activation` (`->`), `inhibition` (perpendicular T-bar `-|`), and `phosphorylation` (`+P` circular edge badge) — all redundantly coded and auto-synchronized in the Legend.
4. **Pure-Python Source-Data-Bound Chart Subpanel (`data_panel`)**
   - Binds directly to actual `.csv`, `.tsv`, or `.json` datasets (`bar`, `line`, or `scatter` charts with error bars, data labels, axis units, and synchronized series legend) to compose publication-grade 2-panel `(a) Schematic/Workflow + (b) Measured Data` editable SVGs with zero NumPy/matplotlib fragility.
5. **Dual-Path Workflow: Declarative IR / Surgical Edit (Path A) + Bespoke SVG Audit (Path B)**
   - **Path A (`--mode build` / `--mode edit`)**: Deterministic layout + obstacle-aware routing + surgical layer-preserving SVG editing with SHA-256 verification of untouched `<g>` groups (`change_records.json` + `svg_diff.json`).
   - **Path B (`--mode audit-existing`)**: Allows Agents to author or directly edit bespoke SVGs for complex custom layouts while still running the complete multi-tier PDF/PNG renderer, layer-diff comparator, calibrated DOM/unit/Pillow QA, `figure_gold_standard.json/.md`, and zero-`null` Harbor `result.json` packager.
6. **Calibrated Multi-Tier Export & QA (`scripts/render_and_audit.py`)**
   - Renderer chain: `rsvg-convert` -> `inkscape` -> `cairosvg` -> headless `chromium`/`chrome`/`msedge` -> `pymupdf` -> honest `renderer_unavailable`.
   - Emits `"status": "completed"` on `hard_blocker_count == 0`; uses canonical XML hashing (`ET.canonicalize`) for untouched-layer verification; hard-blocks only genuine physical dimension contradictions (`PHYSICAL_UNIT_CONTRADICTION`, e.g., `50 mV` vs `50 mA`), whole-word literal placeholders (`TODO`/`TBD`/`FIXME`), extreme clipping (`>80 px`), or catastrophic Path A overlaps (`>48%`), while demoting formatting/scale variations and custom Path B/edit legends to advisory warnings; auto-loads `/app/work/extra_contract_fields.json` and indexes PDFs up to 100 pages into `/app/work/<stem>_indexed_text.txt`.

## Package Layout

```
.
├── GITHUB_URL.txt                        # Verified live public GitHub URL (Line 1)
├── SKILL.md                              # Compact Agent operational instructions (Path A + Path B)
├── README.md                             # Documentation, CLI usage, dependencies, architecture
├── SUBMISSION.md                         # Challenge submission summary (好任务 / 好作品 / 好效果)
├── references/
│   ├── diagram_spec_schema.md            # Entity-Connection-Step-Flow IR + data_panel + edit_ops schema
│   ├── symbol_and_modality_guide.md      # 38+ symbols, 13 modalities (incl. bio T-bar/+P), palettes
│   └── qa_rubric_and_failure_modes.md    # Calibrated hard blockers vs warnings & exception playbooks
├── examples/
│   ├── minimal_apparatus_spec.json       # Illustrative apparatus IR example (NOT a formal answer)
│   └── minimal_roadmap_spec.json         # Illustrative technical roadmap IR example (NOT a formal answer)
└── scripts/
    ├── __init__.py
    ├── common.py                         # Palettes, modalities, unit equivalence, CSV loader, contract resolver
    ├── inspect_case.py                   # Step 1: Parse case.json, task.md, PDFs, CSVs, SVGs + emit skeleton
    ├── symbols.py                        # 38+ pure-Python SVG apparatus, bio-workflow & roadmap glyphs
    ├── build_diagram.py                  # Layered editable SVG + bio edges + CSV-bound data_panel engine
    ├── edit_svg.py                       # Surgical source-preserving SVG editor + SHA-256 layer diff
    ├── render_and_audit.py               # Multi-tier SVG->PDF/PNG exporter + calibrated DOM/unit/Pillow QA
    ├── run_pipeline.py                   # 1-command orchestrator (build / edit / audit-existing) + result.json
    └── self_check.py                     # Zero-side-effect package & smoke verifier
```

## Quickstart CLI Examples

```bash
# 1. Verify package integrity (zero side effects)
python -B scripts/self_check.py

# 2. Path A1: Build apparatus or 2-panel (a) schematic + (b) CSV chart from IR
python -B scripts/run_pipeline.py \
  --mode build --spec examples/minimal_apparatus_spec.json \
  --out-dir /tmp/demo_apparatus --stem apparatus_demo

# 3. Path A2: Surgically edit an existing SVG preserving untouched layers
python -B scripts/run_pipeline.py \
  --mode edit --source-svg /tmp/demo_apparatus/apparatus_demo.svg \
  --edit-ops /tmp/edit_ops.json --out-dir /tmp/demo_edited --stem apparatus_edited

# 4. Path B: Render, audit, diff & package a bespoke or directly edited SVG
python -B scripts/run_pipeline.py \
  --mode audit-existing --svg /tmp/custom.svg --source-svg /tmp/original.svg \
  --out-dir /tmp/demo_pathb --stem custom_figure
```

## Dependencies & Runtime Notes

- **Core SVG, CSV/TSV/JSON Data Chart & Surgical Editing**: Python 3.9+ standard library only (`xml.etree.ElementTree`, `csv`, `json`, `re`, `math`, `hashlib`).
- **Optional PDF Extraction**: `pymupdf` (`fitz`), `pypdf`, or `pdftotext` CLI.
- **Optional Vector/Raster Export**: `rsvg-convert`, `inkscape`, `cairosvg`, headless `chromium`/`chrome`/`msedge`, or `pymupdf`.
- **Optional Visual PNG Audit**: `Pillow` (`PIL`).
- **CJK Font Discovery**: Uses `fc-list` (Linux) or OS font directories (Windows) to emit a robust CJK+Latin CSS `font-family` stack.
