# Experimental Setup & Technical Roadmap Diagram Skill (`experimental-setup-and-roadmap-diagram`)

- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- **Author**: 咕咕嘎嘎
- **Version**: `4.0.0`

A pure-Python, zero-compiled-dependency scientific diagramming Skill for generating and surgically editing **experimental apparatus schematics**, **biological/wet-lab workflow diagrams**, **source-data-bound paired charts (CSV/TSV/JSON)**, **quantitative operating parameter tables**, **numbered process flowcharts**, and **phased technical roadmaps** as layered editable SVG + vector PDF + high-DPI PNG with full source traceability and calibrated engineering QA.

## Key Capabilities (v4.0)

1. **Single Golden Path 3-Step Workflow**
   - Step 1 (`scripts/inspect_case.py`): Parses `/input/case.json`, `task.md`, full PDFs up to **100 pages** (`/app/work/<stem>_indexed_text.txt`), CSV/TSV datasets, and existing SVGs, emitting clean draft IR or zero-`TODO` edit skeletons (`operations: []`).
   - Step 2: Refine verified **Entity–Connection–Step–Flow IR** (`spec.json`) or declarative surgical operations (`edit_ops.json`) using inline schemas in `SKILL.md`.
   - Step 3 (`scripts/run_pipeline.py`): 1-command build/edit -> multi-tier PDF/PNG export -> calibrated DOM/unit/Pillow QA -> `figure_gold_standard.json/.md` -> zero-`null` `result.json` (auto-loading `/app/work/extra_contract_fields.json`).
2. **38+ Pure-Python Apparatus, Bio-Lab & Roadmap Vector Symbols (`scripts/symbols.py`)**
   - Optics/Photonics (`laser`, `lens`, `mirror`, `dichroic`, `beam_splitter`, `prism`, `grating`, `detector`, `spectrometer`), Fluidics/Chemistry/Electrochemistry (`gas_cylinder`, `mfc`, `pump`, `syringe_pump`, `valve`, `filter`, `reactor`, `sample_stage`, `furnace`, `cryostat`, `electrode_cell`, `microfluidic_chip`, `waste_exhaust`), Electronics/DAQ (`power_supply`, `oscilloscope`, `daq_pc`), Wet-Lab Biology (`bioreactor`, `incubator`, `centrifuge`, `microscope`, `well_plate`, `chromatography`, `thermocycler`, `sample_vial`, `cell_culture`, `membrane_zone`, `protein_node`, `gene_locus`), and Roadmap/Process primitives (`process_step`, enhanced `decision_gate`, `milestone_card`, `deliverable_card`, `data_store`).
3. **13 Colorblind-Safe Modalities + Semantic Decision Branch Pills**
   - 10 engineering/workflow channels plus biological `activation` (`->`), `inhibition` (`-|` T-bar), and `phosphorylation` (`+P` circular badge); outgoing flows from `decision_gate` nodes automatically render emerald `Pass`/`Yes` and rose `Iterate`/`No` branch pills.
4. **Pure-Python Source-Data Chart (`data_panel`) & Academic Parameter Table (`parameter_table`)**
   - `data_panel` binds directly to `.csv`/`.tsv`/`.json` for bar/line/scatter `(b)` panels with generous error-bar headroom; `parameter_table` renders a crisp publication-style three-line summary table (`T`, `P`, `λ`, `V`, concentration, `n`, source ref) directly inside the editable SVG.
5. **Canonical XML Layer-Preserving Surgical SVG Editor (`scripts/edit_svg.py`)**
   - Uses `ET.canonicalize(..., strip_text=True)` SHA-256 verification so untouched `<g>` layers remain 100% preserved invariant to attribute reordering or formatting whitespace, logging `change_records.json` and `svg_diff.json`.
6. **Calibrated Multi-Tier Export & QA (`scripts/render_and_audit.py`)**
   - Renderer fallback: `rsvg-convert` -> `inkscape` -> `cairosvg` -> headless `chromium`/`chrome`/`msedge` -> `pymupdf` -> honest `renderer_unavailable`.
   - Returns `"status": "completed"` when `hard_blocker_count == 0`, hard-blocking only genuine physical dimension contradictions (`PHYSICAL_UNIT_CONTRADICTION`), whole-word literal placeholders (`TODO`/`TBD`/`FIXME`), dangling flows, non-editable/corrupt SVG, untouched-layer corruption, catastrophic Path A overlaps/extreme clipping, or export failure.

## Package Layout

```
.
├── GITHUB_URL.txt                        # Verified live public GitHub URL (Line 1)
├── SKILL.md                              # Compact Single Golden Path Agent instructions (<= 7.5 KB)
├── README.md                             # Documentation, CLI usage, dependencies, architecture
├── SUBMISSION.md                         # Challenge submission summary (好任务 / 好作品 / 好效果 + local ablation)
├── references/
│   ├── diagram_spec_schema.md            # Entity-Connection-Step-Flow IR + data_panel + parameter_table + edit schema
│   ├── symbol_and_modality_guide.md      # 38+ symbols, 13 modalities (incl. bio T-bar/+P), palettes
│   ├── qa_rubric_and_failure_modes.md    # Calibrated hard blockers vs warnings & exception playbooks
│   └── benchmark_and_eval_guide.md       # 5 reusable benchmark tasks, 6-checkpoint rubric & capability boundaries
├── examples/
│   ├── minimal_apparatus_spec.json       # Illustrative apparatus IR template (NOT a formal answer)
│   └── minimal_roadmap_spec.json         # Illustrative technical roadmap IR template (NOT a formal answer)
└── scripts/
    ├── __init__.py
    ├── common.py                         # Palettes, modalities, C14N XML hash, unit equivalence, CSV loader, contract resolver
    ├── inspect_case.py                   # Step 1: 100-page PDF indexing, CSV/SVG discovery + clean skeleton emitter
    ├── symbols.py                        # 38+ pure-Python SVG apparatus, bio-workflow & roadmap glyphs
    ├── build_diagram.py                  # Layered editable SVG + bio edges + data_panel + parameter_table engine
    ├── edit_svg.py                       # Surgical source-preserving SVG editor + canonical SHA-256 layer diff
    ├── render_and_audit.py               # Multi-tier SVG->PDF/PNG exporter + calibrated DOM/unit/Pillow QA
    ├── run_pipeline.py                   # 1-command orchestrator + gold standard + auto-loaded extra_contract_fields
    └── self_check.py                     # Zero-side-effect package & smoke verifier
```

## Quickstart CLI Examples

```bash
# 1. Verify package integrity (zero side effects)
python -B scripts/self_check.py

# 2. Build an apparatus, roadmap, bio workflow, paired CSV chart, or parameter-table figure
python -B scripts/run_pipeline.py \
  --mode build --spec examples/minimal_apparatus_spec.json \
  --out-dir /tmp/demo_apparatus --stem apparatus_demo

# 3. Surgically edit an existing SVG preserving untouched layers
python -B scripts/run_pipeline.py \
  --mode edit --source-svg /tmp/demo_apparatus/apparatus_demo.svg \
  --edit-ops /tmp/edit_ops.json --out-dir /tmp/demo_edited --stem apparatus_edited
```
