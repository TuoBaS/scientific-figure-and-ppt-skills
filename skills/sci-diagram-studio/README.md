# `sci-diagram-studio` — Scientific Schematic Generation & Surgical Editing Skill

Author: **咕咕嘎嘎** | Target Challenge: `challenge-98e5a474` (科研示意图生成与编辑)
Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio

## Overview

`sci-diagram-studio` is a pure-Python, zero-NumPy/matplotlib-dependency Agent Skill for creating and surgically editing verifiable, publication-grade scientific diagrams:
- **Source-Grounded Creation (`create`)**: Converts primary papers (PDF), manuscripts (Markdown/TXT/LaTeX), and verified data tables (CSV/TSV/JSON/XLSX) into 8-layer editable `.svg` diagrams supporting biological pathways, mechanism cascades, nested compartments, experimental workflows, system architectures, multi-panel `(a)(b)(c)` figures, and source-data-bound vector charts with 1:1 synchronized legends.
- **Non-Destructive Surgical Editing (`edit`)**: Modifies targeted nodes, labels, styles, palettes, edge polarities (e.g., fixing activation arrowheads to inhibition T-bars), layout overlaps, or data-bound legends in existing `.svg` files while preserving untouched `<g>` groups byte-canonically (`svg_diff.json/.md` SHA-256 preservation proofs) and maintaining rollbackable version snapshots.
- **Multi-Tier Vector Export & 14-Point QA**: Exports vector `.pdf` and high-DPI `.png` previews via auto-detected tiers (`rsvg-convert` -> `inkscape` -> headless `chromium`/`chrome`/`msedge` -> `cairosvg` -> `pymupdf` -> `soffice`), runs programmatic + scientific + visual QA, outputs `figure_gold_standard.json/.md`, and assembles zero-`null` Harbor `result.json`.

## Directory Structure

```text
submission/
├── SKILL.md                                   # Harbor v2 Single Golden Path protocol
├── SUBMISSION.md                              # Challenge report (好任务 / 好作品 / 好效果)
├── README.md                                  # Usage, dependencies, architecture & self-check
├── GITHUB_URL.txt                             # Verified public GitHub repository link
├── references/
│   ├── diagram_spec.schema.json               # Formal JSON Schema for create & edit specs
│   ├── provenance_map.schema.json             # Formal JSON Schema for provenance records
│   ├── scientific_visual_grammar.md           # Polarity symbols, compartments & palettes
│   ├── journal_presets.json                   # Nature/Science/Cell/Presentation presets
│   ├── figure_gold_standard_template.md       # Reusable figure-level gold standard (图级金标准)
│   ├── benchmark_and_evaluation_suite.md      # 5 reusable benchmark archetypes & capability boundaries
│   └── exception_playbook.md                  # Edge cases & honest degradation guide
├── examples/
│   ├── illustrative_mechanism_spec.json       # Synthetic create example (non-answer)
│   ├── illustrative_edit_spec.json            # Synthetic edit example (non-answer)
│   ├── illustrative_result.json               # Synthetic result.json example (non-answer)
│   └── minimal_walkthrough.md                 # End-to-end CLI walkthrough
└── scripts/
    ├── common_utils.py                        # Text measurement, WCAG contrast, fonts, palettes, normalizer
    ├── inspect_materials.py                   # Preflight multi-source inspector + --emit-skeleton
    ├── diagram_engine.py                      # Pure-Python layered SVG builder, chart engine & surgical editor
    ├── render_and_audit.py                    # Multi-tier PDF/PNG renderer, 14-point QA & result.json assembler
    ├── run_pipeline.py                        # 1-command orchestrator + version snapshots/rollback
    └── self_check.py                          # Standalone deliverable & package hygiene verifier
```

## Dependencies & Font Setup

- **Core engine**: Python 3.9+ standard library only (zero NumPy/matplotlib ABI fragility).
- **Optional PDF/image helpers**: `pymupdf` (`fitz`) or `pypdf` or `pdftotext` for PDF text; `Pillow` (`PIL`) for PNG visual QA; `openpyxl` optional (pure-stdlib XLSX fallback included).
- **SVG -> PDF/PNG renderers** (auto-selected in priority order): `rsvg-convert`, `inkscape`, headless `chromium`/`chrome`/`msedge` (including Playwright cache), `cairosvg`, `pymupdf`, or `soffice`.
- **Fonts**: Automatically discovers installed Latin & CJK fonts via `fc-list` (Linux/macOS) or Windows font directory and builds safe fallback stacks. For Linux Chinese rendering, install `fonts-noto-cjk` or `fonts-wqy-microhei`.

## Quickstart & Self-Check

```bash
# 1. Inspect source materials & emit pre-wired skeleton
python -B scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton

# 2. Run 1-command create/edit -> export PDF/PNG -> QA -> result.json pipeline
python -B scripts/run_pipeline.py \
  --spec /app/work/diagram_spec.json --work-dir /app/work \
  --out-dir /app/output --case-json /input/case.json --round 1

# 3. Verify deliverables and zero-null output_contract compliance
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json

# 4. Verify skill package hygiene (zero __pycache__ side effects)
python -B scripts/self_check.py --check-package .
```

## Scope & Honest Limitations

- Covers scientific mechanism/pathway/workflow/architecture schematics, nested compartments, source-data-bound editable vector charts, surgical SVG editing, and journal export compliance.
- Does not perform statistical hypothesis testing, poster/cover graphic design, or manuscript writing.
- When PDFs are encrypted/corrupt or no local SVG renderer is installed, scripts never fabricate data or exports and honestly report `partial`/`failed` status with detailed `uncertainty` logs.
