# Experimental Setup & Technical Roadmap Diagram Skill (`experimental-setup-and-roadmap-diagram`)

- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/experimental-setup-and-roadmap-diagram
- **Author**: 咕咕嘎嘎
- **Version**: `5.0.0` (Paradigm 2 — 3-Mode Architecture)

A pure-Python, zero-compiled-dependency scientific diagramming Skill for generating and surgically editing **experimental apparatus schematics**, **primary biological/wet-lab experimental protocols**, **source-data-bound paired charts (CSV/TSV/XLSX/JSON)**, **quantitative operating parameter tables**, **numbered process flowcharts**, and **phased technical roadmaps** as layered editable SVG + vector PDF + 300 DPI PNG with forensic external SVG DOM inventory, composable `setup_kit.py`, C14N XML layer preservation, and calibrated QA + `visual_craft_metrics`.

## Key Capabilities (v5.0 — Paradigm 2)

1. **Turn-1 Forensic Input Inspector (`scripts/inspect_case.py`)**
   - Full PDF page indexing (up to **100 pages** -> `/app/work/<stem>_indexed_text.txt`).
   - Tabular CSV/TSV/XLSX/JSON discovery with exact numerical summary statistics (`mean`, `sd`, `sem`, `median`, `min`, `max`, `n`, `unit`).
   - **Full External SVG DOM Inventory** (`<stem>_svg_inventory.json` + `manifest["svg_inventory"]`): extracts `viewBox`, `<style>` CSS classes, fonts, markers, every `<g>` layer (`id`/`inkscape:label`/`transform`/C14N hash), every `<text>`/`<tspan>` `(x, y, abs_x, abs_y, font_size, fill, parent_g_id)`, and `<path>`/`<line>` vector primitives.
2. **Mode A — Declarative JSON IR Engine (`scripts/build_diagram.py` + `scripts/symbols.py`)**
   - 39+ pure-Python vector symbols (optics, fluidics/gas, electrochemistry, electronics/DAQ, wet-lab biology including `cell_culture`, `thermocycler`, `centrifuge`, `sequencer`, `microfluidic_chip`, `membrane_zone`, `protein_node`, `gene_locus`, plus `milestone_card` & enhanced `decision_gate`), 13 colorblind-safe modalities (incl. `activation ->`, `inhibition -|`, `phosphorylation +P`), generously padded parameter pills, vertically balanced phase columns, pure-Python CSV `data_panel` with `nice_ticks`, and 3-line academic `parameter_table`.
3. **Mode B — Composable Apparatus & Bio-Workflow Library (`scripts/setup_kit.py`)**
   - First-class zero-dependency `SetupCanvas` + `ProvenanceTracker` for bespoke multi-unit apparatus and primary biological experimental protocols (`draw_laser_source`, `draw_lens_or_mirror`, `draw_reactor_or_flowcell`, `draw_pump_or_mfc`, `draw_valve`, `draw_sensor_or_detector`, `draw_microscope_or_spectrometer`, `draw_bio_unit`, `draw_phase_lane`, `draw_step_card`, `draw_decision_diamond`, `draw_flow_arrow`, `draw_parameter_table`, `draw_mini_bar_chart`, `add_legend`, `add_footer`), emitting `/app/work/provenance.json` auto-loaded by `run_pipeline.py --audit-existing`.
4. **Mode C — Universal External SVG Surgical Editor (`scripts/svg_surgical.py`)**
   - Operates safely on **any external `.svg`** (Inkscape, Matplotlib, Illustrator, BioRender, hand-coded SVG) preserving all XML namespaces (`inkscape:`, `sodipodi:`, `xlink:`), inline `style="..."` rules, and `<tspan>` layouts.
   - Targets via `target_id` (incl. `inkscape:label`), `match_text`, `regex_text`, or CSS `selector` (`replace_text`, `set_attribute`, `update_style`, `reverse_arrow_or_recolor`, `add_annotation`, `inject_legend`, `normalize_fonts`), verifying `100.0%` C14N XML SHA-256 preservation of untouched `<g>` layers (`untouched_xml_preservation_pct`, `collateral_damage_count`, `change_records.json`, `svg_diff.json`).
5. **Calibrated Multi-Tier Export, `visual_craft_metrics` & Zero-`null` Packaging (`scripts/render_and_audit.py` + `scripts/run_pipeline.py`)**
   - Deterministic export fallback (`rsvg-convert` -> `inkscape` -> `cairosvg` -> headless `chromium`/`chrome`/`msedge` -> `pymupdf` -> honest `renderer_unavailable`) at **300 DPI**.
   - Emits `qa_report.json` + `audit_report.json` with non-blocking `visual_craft_metrics` (`nice_axis_ticks_ok`, `text_overlap_pairs`, `pill_clipping_warnings`, `untouched_xml_preservation_pct`, `collateral_damage_count`, `self_check_pass`), auto-loads `/app/work/extra_contract_fields.json` & `/app/work/provenance.json`, and writes `figure_gold_standard.json/.md` + zero-`null` `result.json`.

## Package Layout

```
.
├── GITHUB_URL.txt                        # Verified live public GitHub URL (Line 1)
├── SKILL.md                              # 3-Mode Paradigm 2 Agent instructions (<= 8.5 KB)
├── README.md                             # Documentation, CLI usage, dependencies, architecture
├── SUBMISSION.md                         # Challenge submission summary (好任务 / 好作品 / 好效果 + local ablation)
├── references/
│   ├── diagram_spec_schema.md            # Entity-Connection-Step-Flow IR + data_panel + parameter_table + edit schema
│   ├── symbol_and_modality_guide.md      # 39+ symbols, 13 modalities (incl. bio T-bar/+P), palettes
│   ├── qa_rubric_and_failure_modes.md    # Calibrated hard blockers vs warnings & visual_craft_metrics
│   └── benchmark_and_eval_guide.md       # 5 reusable benchmark tasks, 6-checkpoint rubric & capability boundaries
├── examples/
│   ├── minimal_apparatus_spec.json       # Illustrative apparatus IR template (NOT a formal answer)
│   └── minimal_roadmap_spec.json         # Illustrative technical roadmap IR template (NOT a formal answer)
└── scripts/
    ├── __init__.py
    ├── common.py                         # Palettes, modalities, C14N XML hash, unit equivalence, CSV loader, contract resolver
    ├── inspect_case.py                   # Turn-1 forensic PDF (100p), CSV/TSV/XLSX/JSON stats & external SVG DOM inventory
    ├── symbols.py                        # 39+ pure-Python SVG apparatus, bio-workflow & roadmap glyphs
    ├── build_diagram.py                  # Mode A declarative layered SVG + data_panel + parameter_table engine
    ├── setup_kit.py                      # Mode B composable SetupCanvas + ProvenanceTracker SVG library
    ├── svg_surgical.py                   # Mode C universal external SVG surgical editor + C14N SHA-256 layer diff
    ├── edit_svg.py                       # Declarative structural SVG editor helpers
    ├── render_and_audit.py               # Multi-tier 300 DPI exporter + calibrated QA + visual_craft_metrics
    ├── run_pipeline.py                   # 1-command 3-mode orchestrator + gold standard + zero-null result.json
    └── self_check.py                     # Zero-side-effect package & smoke verifier
```

## Quickstart CLI Examples

```bash
# 1. Verify package integrity (zero side effects)
python -B scripts/self_check.py

# 2. Mode A — Build apparatus, roadmap, bio workflow, paired CSV chart, or parameter table
python -B scripts/run_pipeline.py --mode build --spec examples/minimal_apparatus_spec.json --out-dir /tmp/demo_a --stem fig_a

# 3. Mode B — Audit, render & package a setup_kit.py bespoke figure (+ auto-loaded provenance.json)
python -B scripts/run_pipeline.py --audit-existing --svg /tmp/custom.svg --work-dir /tmp --out-dir /tmp/demo_b --stem fig_b

# 4. Mode C — Surgically edit any external SVG with 100% C14N untouched-layer verification
python -B scripts/run_pipeline.py --mode edit --source-svg /tmp/external.svg --edit-ops /tmp/ops.json --out-dir /tmp/demo_c --stem fig_c
```
