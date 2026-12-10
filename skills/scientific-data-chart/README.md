# Scientific Figure Studio (`scientific-figure-studio` v5)

A dual-engine **Scientific Data Chart Generation, Primary-Biology Hybrid Figure Composition, and Forensic Source-Preserving SVG/Script Editing** Skill for reproducible publication-grade workflows (`challenge-1bd90d8a`).

- **Author**: `咕咕嘎嘎`
- **Public GitHub URL**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart
- **Core Goal**: Transform experimental tables, multi-page biological literature PDFs, or existing external SVGs/scripts into **100% editable vector deliverables** (`.svg`, `.pdf`, `>=300 DPI .png`, grayscale print-check `.png`, optional `.pptx`, standalone `reproduce_figure.py`) with **bidirectional element-to-source provenance (`data_provenance.json`)**, **C14N untouched-XML edit proofs (`svg_diff.json`)**, and **6-checkpoint automated QA**.

## Directory Structure

```text
submission/
├── SKILL.md                         # 3-Mode Routing playbook (Mode A/B/C) + 2-Pass Self-Critique
├── README.md                        # Installation, architecture, usage, dependencies, and limits
├── SUBMISSION.md                    # Challenge summary (好任务 / 好作品 / 好效果 + local validation matrix)
├── GITHUB_URL.txt                   # Public GitHub repository link for this Skill
├── assets/
│   ├── journal_presets.json         # 8 journal presets (incl. ACS) + 6 colorblind-safe palettes + node styles
│   ├── figure_spec_schema.json      # Unified declarative JSON schema (19 chart types, secondary_y, brackets)
│   └── qa_checklist.json            # 6-checkpoint QA rules (11 hard blockers incl. COLLATERAL_EDIT_DAMAGE)
├── references/
│   ├── method_and_qa_guide.md       # Typography, baseline/error-bar ethics, and 6-checkpoint QA guide
│   ├── examples_cookbook.md         # Illustrative examples for Chart, Mechanism, Edit, and Mode B sci_style
│   └── benchmark_and_eval_guide.md  # 6 reusable scientific figure benchmark archetypes & rubric matrix
└── scripts/
    ├── common_io.py                 # Multi-format I/O, per-group stats, PDF tables, SVG inventory & C14N diff
    ├── inspect_inputs.py            # Turn-1 forensic inspector (tables, PDF index/tables, SVG DOM, .py/.R)
    ├── chart_engine.py              # Mode A declarative engine (19 types, brackets, secondary_y, stdlib SVG)
    ├── diagram_engine.py            # Layered biological mechanism / pathway / flowchart engine
    ├── sci_style.py                 # Mode B composable publication helpers + ProvenanceRecorder + bundle saver
    ├── edit_engine.py               # Mode C forensic surgical SVG DOM (C14N verified) & Python script editor
    ├── audit_and_package.py         # 6-checkpoint QA, visual_craft_metrics, gold standard & zero-null result.json
    ├── run_pipeline.py              # 1-command orchestrator (Mode A --spec, Mode B/C --audit-existing --starting-svg)
    └── self_check.py                # Zero-side-effect packaging & E2E smoke verifier
```

## Quickstart (3-Mode Routing)

```bash
# Step 1: Turn-1 forensic inspection (tables + grouped stats, full PDF text/tables, external SVG inventory, scripts)
python -B scripts/inspect_inputs.py --input-dir /input --work-dir /app/work --emit-skeleton

# Mode A: Declarative chart or biological diagram spec
python -B scripts/run_pipeline.py --spec /app/work/figure_spec.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# Mode B: Bespoke Matplotlib using scripts/sci_style.py (ProvenanceRecorder + save_editable_bundle) -> audit & package
python -B /app/output/reproduce_figure.py
python -B scripts/run_pipeline.py --audit-existing \
  --script /app/output/reproduce_figure.py --mapping /app/output/data_provenance.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# Mode C: Forensic surgical edit on external SVG/script with C14N untouched-layer proof
python -B scripts/run_pipeline.py --audit-existing \
  --starting-svg /input/source.svg --edited-ids "text_1,legend_1" \
  --script /app/output/reproduce_figure.py \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# Standalone zero-side-effect packaging & E2E smoke check
python -B scripts/self_check.py
```

## Dependencies & Graceful Fallbacks

- **Required**: Python 3.9+ standard library (`csv`, `json`, `xml.etree.ElementTree`, `zipfile`, `hashlib`, `math`, `statistics`, `re`, `subprocess`).
- **Recommended**: `matplotlib` + `numpy` (falls back to pure-stdlib SVG if absent), `Pillow` (visual QA + grayscale print-check PNG), `pymupdf` (`fitz`) / `pypdf` / `pdftotext` (PDF text & table extraction + SVG->PDF/PNG), optional `scipy` (exact Student-t p-values; falls back to Cornish-Fisher approximation), optional `openpyxl` (pure-stdlib ZIP+XML `.xlsx` fallback), optional `python-pptx` (16:9 editable slide export).
- **Fonts**: Auto-discovered via `fc-list` and `matplotlib.font_manager` for Latin & CJK sans-serif with `axes.unicode_minus=False`.
