# `biological-mechanism-pathway` — Biological Mechanism & Signaling Pathway Skill

A self-contained, zero-NumPy Agent Skill for creating and surgically editing **publication-grade, layered editable SVG biological mechanism and signaling pathway diagrams** (with vector PDF and high-DPI PNG exports) strictly grounded in research papers, notes, quantitative source data tables, or existing SVG diagrams.

- **Challenge**: Bohrium Playground `challenge-83d4f050` (生物机制图与通路图)
- **Author**: 咕咕嘎嘎
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/biological-mechanism-pathway
- **Architecture**: 3-Mode BioRender-Grade Pathway Studio (Mode A Declarative JSON Builder, Mode B Composable `pathway_kit.py` Python Studio, Mode C Universal External SVG Surgical Editor with C14N XML SHA-256 Preservation).
- **License / Reusability**: Modular pure-Python standard library core (optional `pymupdf` / `pypdf` / `Pillow` / `rsvg-convert` / `inkscape` / `cairosvg` / `chromium` for PDF/PNG rendering).

## Package Layout

```text
.
├── SKILL.md                                  # 3-Mode Harbor execution protocol (<= 8.5 KB)
├── SUBMISSION.md                             # Challenge submission writeup (好任务 / 好作品 / 好效果)
├── README.md                                 # Usage, architecture, dependencies & limits
├── GITHUB_URL.txt                            # Verified public GitHub link (+5 bonus)
├── references/
│   ├── pathway_spec.schema.json              # Declarative pathway IR schema (create & edit modes)
│   ├── evidence_map.schema.json              # Entity/edge/data provenance ledger schema
│   ├── sbgn_and_nomenclature_guide.md        # Gene/protein naming, SBGN endpoints, PTM & uncertainty rules
│   ├── compartment_and_layout_guide.md       # Subcellular compartments, membranes, organelles & colormaps
│   ├── pathway_gold_standard_template.md     # Reusable 6-pillar verification checklist
│   ├── benchmark_and_eval_guide.md           # Reusable 6-scenario benchmark suite & capability boundaries
│   └── exception_playbook.md                 # Handling missing direction, conflicts, corrupt PDFs & render fallback
├── examples/
│   ├── illustrative_walkthrough.md           # Minimal end-to-end invocation guide (illustrative only)
│   ├── illustrative_pathway_spec.json        # Minimal runnable RTK -> PI3K/AKT/mTOR example
│   └── illustrative_result.json              # Illustrative Harbor result.json
└── scripts/
    ├── common_utils.py                       # Pure stdlib biological ontology, palettes, normalizer & text metrics
    ├── inspect_materials.py                  # PDF (<=100p), MD, CSV stats & Turn-1 forensic SVG DOM inventory
    ├── validate_pathway.py                   # Sub-second biological, compartment, polarity & provenance validator
    ├── build_pathway_svg.py                  # Mode A BioRender-grade layered SVG engine (deduplicated legend + crisp T-bars)
    ├── pathway_kit.py                        # Mode B composable Python BioRender/SBGN studio + EvidenceTracker
    ├── svg_surgical.py                       # Mode C universal external SVG surgical editor (C14N XML SHA-256)
    ├── render_and_audit.py                   # 6-tier PDF/PNG export + DOM/visual_craft_metrics QA + result.json assembler
    ├── run_pipeline.py                       # 1-command orchestrator for Mode A, Mode B (--audit-existing) & Mode C (--surgical-ops)
    └── self_check.py                         # Zero-dependency standalone deliverable & output_contract verifier
```

## Quick Start

```bash
# 1. Inspect inputs & emit draft skeleton
python -B scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_pathway_spec.json

# 2. Refine /app/work/draft_pathway_spec.json -> /app/work/pathway_spec.json

# 2A. Mode A (Declarative JSON):
python -B scripts/run_pipeline.py \
  --spec /app/work/pathway_spec.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json

# 2B. Mode B (Composable pathway_kit.py Studio for bespoke biology):
python -B /app/work/draw_bio.py && python -B scripts/run_pipeline.py \
  --audit-existing --svg /app/output/pathway_diagram.svg \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json

# 2C. Mode C (Universal External SVG Surgical Edit with C14N XML SHA-256 preservation):
python -B scripts/run_pipeline.py \
  --starting-svg /input/original.svg --surgical-ops /app/work/ops.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```
*(Automatically loads `/app/work/provenance.json`, `/app/work/pathway_diff.json`, and `/app/work/extra_contract_fields.json` when present.)*

## Runtime Dependencies & Graceful Fallbacks

- **Core SVG engine, validator, normalizer, and `self_check.py`**: Python 3.9+ standard library only (zero NumPy/matplotlib dependency).
- **PDF reading**: Auto-cascades `pymupdf` → `pypdf` → `pdftotext` (optional `tesseract` OCR for scanned PDFs).
- **SVG → PDF & PNG export**: Auto-cascades `rsvg-convert` → `inkscape` → `cairosvg` → headless `chromium`/`chrome`/`msedge`/`playwright` → `pymupdf` → honest `render_status: "renderer_unavailable"` (`status: "partial"`).
- **PNG pixel inspection**: Optional `Pillow` (pure-Pillow zero-NumPy checks).

## Scope & Known Limitations

- **In Scope**: Biological mechanism & signaling pathway synthesis and surgical SVG editing, species-aware gene/protein typography, subcellular compartment placement, SBGN interaction semantics, quantitative node-color / edge-width / significance data encoding, legend self-consistency, and full provenance traceability.
- **Out of Scope**: Performing de novo statistical hypothesis testing, differential expression computation, wet-lab experimental design, or manuscript copyediting.
- **Very large networks (>22 entities)**: Automatically triggers a `high_node_density` advisory recommending complex grouping or multi-panel splitting to preserve legibility.
