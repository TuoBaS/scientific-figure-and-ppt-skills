# `sci-diagram-studio` — Scientific Schematic Generation & Surgical Editing Skill

Author: **咕咕嘎嘎** | Target Challenge: `challenge-98e5a474` (科研示意图生成与编辑)
Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio

## Overview

`sci-diagram-studio` is a pure-Python, zero-NumPy/matplotlib-dependency Agent Skill for creating and surgically editing verifiable, publication-grade scientific diagrams with a **3-Mode Dual-Engine Architecture**:
- **Turn-1 Forensic Omniscience (`inspect_materials.py`)**: Parses full multi-page papers (<=100 pages via `pymupdf -> pypdf -> pdftotext` + optional OCR), Markdown/TXT/LaTeX, CSV/TSV/JSON/XLSX tables (computing per-column min/max/mean/units, scale ratio, and mixed-unit `needs_dual_axis_or_facet` alerts), AND emits a complete **external SVG DOM forensic inventory** (`svg_inventory` + `*_svg_inventory.json` capturing every `<g>` C14N hash, `<text>`/`<tspan>` coordinates, `<path>`/`<line>` strokes/markers, and `<style>` CSS classes).
- **Mode A — Declarative Engine (`diagram_engine.py` + `run_pipeline.py --spec`)**: Fast structured multi-panel `(a)(b)(c)` creation with authentic organelle compartments (`membrane_bilayer` ribbon, double-membrane `mitochondrion` capsule with bilateral cristae, double-envelope `nucleus` with pores), PTM badges, **header-safe crossing-free routing**, and **mixed-unit auto-split vector charts** (color-matched Dual Y-Axes for 2 mixed-unit/high-ratio series, stacked faceted mini-subplots for 3+ mixed series, 1:1 synchronized legends).
- **Mode B — Composable Publication Library (`svg_kit.py` + `run_pipeline.py --audit-existing`)**: Clean Python helper API (`DiagramCanvas`, `ProvenanceTracker`, `draw_bilayer_strip` with open transmembrane receptor slots, `draw_mitochondrion_capsule`, `draw_nucleus_envelope`, `draw_node`, `draw_edge`, `draw_data_subplot`) for complex primary biological pathways and custom spatial scientific layouts with guaranteed layered editable SVG and full QA/export packaging.
- **Mode C — Forensic External SVG Surgical Editor (`svg_surgical.py` + `run_pipeline.py --audit-existing --starting-svg`)**: Surgically edits ANY external `.svg` (Matplotlib, BioRender, Inkscape, Illustrator, or hand-coded SVG) by `id`, exact/regex text, CSS scope, or hex color (including cloned `<marker>` recoloring and geometric endpoint tangent extraction for external `<path>` polarity fixes), proving **100% untouched C14N XML preservation** (`svg_diff.json/.md` + `change_records`).
- **Multi-Tier Vector Export, 14-Point QA & Visual Craft Metrics (`render_and_audit.py`)**: Exports vector `.pdf` and high-DPI `.png` previews (`rsvg-convert -> inkscape -> headless chromium/chrome/msedge -> cairosvg -> pymupdf -> soffice`), audits strict hard blockers alongside non-blocking `visual_craft_metrics` (`arrow_through_header_collisions`, `arrow_through_label_collisions`, `mixed_unit_single_axis_warning`, `text_overlap_pairs`, `untouched_xml_preservation_pct`), emits `figure_gold_standard.json/.md`, and assembles zero-`null` `result.json`.

## Directory Structure

```text
submission/
├── SKILL.md                                   # 3-Mode Routing + 2-Pass Self-Critique Protocol
├── SUBMISSION.md                              # Challenge report (好任务 / 好作品 / 好效果)
├── README.md                                  # Usage, dependencies, architecture & self-check
├── GITHUB_URL.txt                             # Verified public GitHub repository link
├── references/
│   ├── diagram_spec.schema.json               # Formal JSON Schema for create & edit specs
│   ├── provenance_map.schema.json             # Formal JSON Schema for provenance records
│   ├── scientific_visual_grammar.md           # Polarity symbols, compartments & palettes
│   ├── journal_presets.json                   # Nature/Science/Cell/Presentation presets
│   ├── figure_gold_standard_template.md       # Reusable figure-level gold standard (图级金标准)
│   ├── benchmark_and_evaluation_suite.md      # 6 reusable benchmark archetypes (Modes A/B/C)
│   └── exception_playbook.md                  # Edge cases & honest degradation guide
├── examples/
│   ├── illustrative_mechanism_spec.json       # Synthetic create example (non-answer)
│   ├── illustrative_edit_spec.json            # Synthetic edit example (non-answer)
│   ├── illustrative_result.json               # Synthetic result.json example (non-answer)
│   └── minimal_walkthrough.md                 # End-to-end CLI walkthrough
└── scripts/
    ├── common_utils.py                        # Text measurement, WCAG contrast, fonts, palettes, C14N hashes
    ├── inspect_materials.py                   # Turn-1 forensic inspector (PDF, tables, external SVG DOM)
    ├── diagram_engine.py                      # Mode A declarative layered SVG builder, dual-axis/facet charts
    ├── svg_kit.py                             # Mode B composable Python publication schematic & organelle library
    ├── svg_surgical.py                        # Mode C forensic surgical editor for ANY external .svg
    ├── render_and_audit.py                    # 6-tier PDF/PNG export, 14-point QA & visual_craft_metrics
    ├── run_pipeline.py                        # 1-command orchestrator (--spec & --audit-existing + rollback)
    └── self_check.py                          # Standalone deliverable & package hygiene verifier
```

## Dependencies & Font Setup

- **Core engine**: Python 3.9+ standard library only (zero NumPy/matplotlib ABI fragility).
- **Optional PDF/image helpers**: `pymupdf` (`fitz`) or `pypdf` or `pdftotext` for PDF text; `Pillow` (`PIL`) for PNG visual QA; `openpyxl` optional (pure-stdlib XLSX fallback included).
- **SVG -> PDF/PNG renderers** (auto-selected in priority order): `rsvg-convert`, `inkscape`, headless `chromium`/`chrome`/`msedge` (including Playwright cache), `cairosvg`, `pymupdf`, or `soffice`.
- **Fonts**: Automatically discovers installed Latin & CJK fonts via `fc-list` (Linux/macOS) or Windows font directory and builds safe fallback stacks. For Linux Chinese rendering, install `fonts-noto-cjk` or `fonts-wqy-microhei`.

## Quickstart & Self-Check

```bash
# 1. Turn-1 Forensic Inspection (PDFs, CSV/XLSX mixed-unit check, external SVG DOM inventory)
python -B scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton

# 2A. Mode A (Declarative Spec -> Editable SVG + PDF/PNG + QA + result.json)
python -B scripts/run_pipeline.py \
  --spec /app/work/diagram_spec.json --work-dir /app/work \
  --out-dir /app/output --case-json /input/case.json --round 1

# 2B. Mode B (Custom svg_kit.py composition -> Full Export + QA + result.json)
python -B scripts/run_pipeline.py \
  --audit-existing --svg /app/work/custom.svg --provenance-json /app/work/provenance.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json --round 1

# 2C. Mode C (External SVG Surgical Edit -> C14N Diff + Export + QA + result.json)
python -B scripts/svg_surgical.py \
  --in-svg /input/original.svg --out-svg /app/work/edited.svg \
  --ops-json /app/work/ops.json --diff-out /app/work/svg_diff.json \
  --change-records-out /app/work/change_records.json
python -B scripts/run_pipeline.py \
  --audit-existing --svg /app/work/edited.svg --starting-svg /input/original.svg \
  --svg-diff-json /app/work/svg_diff.json --change-records-json /app/work/change_records.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json --round 1

# 3. Deliverable & Package Hygiene Verification (zero __pycache__ side effects)
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json
python -B scripts/self_check.py --check-package .
```

## Scope & Honest Limitations

- Covers scientific mechanism/pathway/workflow/architecture schematics, organelle compartments, source-data-bound editable vector charts (including mixed-unit dual-axis and faceted subplots), forensic external SVG surgical editing, and journal export compliance.
- Does not perform statistical hypothesis testing, poster/cover graphic design, or manuscript writing.
- When PDFs are encrypted/corrupt or no local SVG renderer is installed, scripts never fabricate data or exports and honestly report `partial`/`failed` status with detailed `uncertainty` logs.
