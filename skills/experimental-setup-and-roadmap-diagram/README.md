# Experimental Setup & Technical Roadmap Diagram Skill (`experimental-setup-and-roadmap-diagram`)

A pure-Python, zero-compiled-dependency scientific diagramming Skill for generating and surgically editing **experimental apparatus schematics**, **numbered process flowcharts**, **material/energy/signal flow diagrams**, and **phased technical roadmaps** as layered, editable SVG + vector PDF + high-DPI PNG with full source traceability and automated engineering QA.

## Key Capabilities

1. **Structured Intermediate Representation (Entity–Connection–Step–Flow IR)**
   - Decouples scientific content extraction from visual rendering via a canonical JSON IR (`zones/phases`, `entities/components`, `flows/channels`, `insets`, `uncertainties`, `source_ref`, `source_facts`) with forgiving shorthand normalization for LLM callers.
2. **34+ Reusable Scientific Apparatus, Wet-Lab Bio & Roadmap Symbols (`scripts/symbols.py`)**
   - Photonics & Optics: `laser`, `lens`, `mirror`, `dichroic`, `beam_splitter`, `prism`, `grating`, `detector`, `spectrometer`.
   - Fluidics, Gas, Chemistry & Electrochemistry: `gas_cylinder`, `mfc`, `pump`, `syringe_pump`, `valve`, `filter`, `reactor`, `sample_stage`, `furnace`, `cryostat`, `electrode_cell`, `microfluidic_chip`, `waste_exhaust`.
   - Electronics & Control: `power_supply`, `oscilloscope`, `daq_pc`.
   - Wet-Lab Biology: `bioreactor`, `incubator`, `centrifuge`, `microscope`, `well_plate`, `chromatography`, `thermocycler`, `sample_vial`.
   - Process & Technical Roadmaps: `process_step`, `decision_gate`, `milestone_card`, `deliverable_card`, `data_store`, `generic_box`.
3. **10 Standardized Colorblind-Safe Flow Modalities**
   - `optical_beam`, `fluid_gas_flow`, `material_sample`, `electrical_power`, `control_data_signal`, `thermal_link`, `mechanical_link`, `workflow_sequence`, `feedback_loop`, `waste_exhaust` — each encoded redundantly by **color + stroke dash pattern + explicit renderer-independent `<polygon>` arrowheads + auto-synchronized Legend**.
4. **Source-Preserving Surgical SVG Editor (`scripts/edit_svg.py`)**
   - Modifies existing `.svg` diagrams (`replace_text`, `update_parameter`, `update_style`, `switch_palette`, `add_entity`, `add_flow`, `reverse_flow`, `translate_element`, `remove_element`), auto-fits pill boxes, syncs the legend, verifies SHA-256 preservation of every untouched `<g>` layer, and emits `change_records.json` + `svg_diff.json`.
5. **Multi-Tier Vector/Raster Export & Engineering/Visual QA (`scripts/render_and_audit.py`)**
   - Deterministic export fallback chain: `rsvg-convert` -> `inkscape` -> `cairosvg` -> headless `chromium`/`chrome`/`msedge` -> `pymupdf` -> honest `renderer_unavailable`.
   - Separates strict `HARD_BLOCKER_CODES` (corrupt XML, non-editable SVG, disconnected flows, numeric/unit mismatch vs `source_facts`, missing modality legend, severe text clipping/overlap, untouched-layer corruption, failed/blank export) from advisory `warnings`.
   - Pure-Pillow PNG visual audit verifies dimensions, pixel variance, ink coverage, and border clipping.
6. **Independent Reproducibility & Gold Standard (`figure_gold_standard.json/.md`)**
   - Documents all six rubric elements (scientific entities, spatial relations, data encoding, legend/annotations, editable source, export formats) plus exact reproduction command and explicit uncertainty disclosure.

## Package Layout

```
.
├── SKILL.md                              # Agent operational instructions (Harbor 3-step loop)
├── README.md                             # Documentation, CLI usage, dependencies, architecture
├── SUBMISSION.md                         # Challenge submission summary (好任务 / 好作品 / 好效果)
├── references/
│   ├── diagram_spec_schema.md            # Entity-Connection-Step-Flow IR schema & aliases
│   ├── symbol_and_modality_guide.md      # Full symbol catalog, modalities, palettes
│   └── qa_rubric_and_failure_modes.md    # Hard blockers vs warnings & exception playbooks
├── examples/
│   ├── minimal_apparatus_spec.json       # Illustrative apparatus IR example (NOT a formal answer)
│   └── minimal_roadmap_spec.json         # Illustrative technical roadmap IR example (NOT a formal answer)
└── scripts/
    ├── __init__.py
    ├── common.py                         # Palettes, modalities, CJK font discovery, IR normalizer, contract resolver
    ├── inspect_case.py                   # Step 1: Parse case.json, task.md, PDFs, SVGs + emit draft skeleton
    ├── symbols.py                        # Pure-Python SVG scientific apparatus & roadmap vector symbol library
    ├── build_diagram.py                  # Layered editable SVG generator + layout & obstacle-aware routing
    ├── edit_svg.py                       # Surgical source-preserving SVG editor + SHA-256 layer diff
    ├── render_and_audit.py               # Multi-tier SVG->PDF/PNG exporter + DOM/physics/Pillow QA
    ├── run_pipeline.py                   # 1-command orchestrator + gold standard + zero-null result.json
    └── self_check.py                     # Zero-side-effect package & smoke verifier
```

## Dependencies & Runtime Requirements

- **Core SVG Generation & Editing**: Python 3.9+ standard library only (`xml.etree.ElementTree`, `json`, `re`, `math`, `hashlib`, `pathlib`). Zero NumPy/matplotlib ABI dependencies.
- **Optional PDF Text Extraction (Step 1)**: `pymupdf` (`fitz`), `pypdf`, or `pdftotext` CLI (gracefully falls back across all three).
- **Optional Vector/Raster Export (Step 3)**: Any one of `rsvg-convert`, `inkscape`, `cairosvg`, headless `chromium`/`chrome`/`msedge`, or `pymupdf`.
- **Optional Visual PNG Audit**: `Pillow` (`PIL`).
- **CJK Font Discovery**: Uses `fc-list` on Linux or OS font directories on Windows, emitting a complete CJK+Latin CSS `font-family` stack.

## Quickstart CLI Examples

```bash
# 1. Verify package integrity (zero side effects)
python -B scripts/self_check.py

# 2. Build an apparatus schematic from the illustrative example IR
python -B scripts/run_pipeline.py \
  --mode build \
  --spec examples/minimal_apparatus_spec.json \
  --out-dir /tmp/demo_apparatus \
  --stem apparatus_demo

# 3. Build a bilingual technical roadmap from the illustrative example IR
python -B scripts/run_pipeline.py \
  --mode build \
  --spec examples/minimal_roadmap_spec.json \
  --out-dir /tmp/demo_roadmap \
  --stem roadmap_demo

# 4. Surgically edit an existing SVG while preserving untouched layers
python -B scripts/run_pipeline.py \
  --mode edit \
  --source-svg /tmp/demo_apparatus/apparatus_demo.svg \
  --edit-ops /tmp/edit_ops.json \
  --out-dir /tmp/demo_edited \
  --stem apparatus_edited
```

## Known Limitations

- Optical reflection geometry uses clean horizontal/vertical/90-degree schematic routing rather than continuous ray-tracing angles.
- If the runtime environment only has `pymupdf` available as a fallback rasterizer (no `rsvg-convert`, `inkscape`, `cairosvg`, or headless Chromium), dashed lines in the PNG preview may appear solid while the editable `.svg` source retains exact `stroke-dasharray` attributes (flagged transparently as advisory warning `FALLBACK_RENDERER_DASH_LIMITATION`).
- Complex hand-crafted third-party SVGs with text pre-converted to `<path>` outlines cannot recover editable text strings automatically (flagged honestly as `NON_EDITABLE_OUTPUT`).

## Author & Version

- **Author**: 咕咕嘎嘎
- **Version**: `1.0.0`
