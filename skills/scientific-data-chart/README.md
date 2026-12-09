# Scientific Figure Studio (`scientific-figure-studio`)

A source-bound **Scientific Data Chart Generation, Biological Mechanism Diagramming, and Source-Preserving Figure Editing** Skill for Bohrium Playground (`challenge-1bd90d8a`) and general scientific publishing workflows.

- **Author**: `咕咕嘎嘎`
- **Core Goal**: Turn raw experimental tables, primary biological literature sources, or existing draft figures into publication-ready, **100% editable vector deliverables** (`.svg`, `.pdf`, `>=300 DPI .png`, standalone `plot_reproduce.py`) with **bidirectional element-to-source provenance** and **6-checkpoint automated QA**.

## Directory Structure

```text
submission/
├── SKILL.md                         # Compact Agent operational playbook (YAML frontmatter + 3-step loop)
├── README.md                        # Installation, architecture, usage, dependencies, and limits
├── SUBMISSION.md                    # Challenge summary (好任务 / 好作品 / 好效果)
├── assets/
│   ├── journal_presets.json         # 7 journal style presets + 6 colorblind-safe palettes + node styles
│   ├── figure_spec_schema.json      # Unified declarative JSON schema (chart / diagram / edit)
│   └── qa_checklist.json            # 6-checkpoint QA rules (11 hard blockers vs 7 advisory warnings)
├── references/
│   ├── method_and_qa_guide.md       # Scientific figure typography, baseline/error-bar ethics, QA rules
│   └── examples_cookbook.md         # Illustrative call examples for Chart, Mechanism Diagram, and Edit
└── scripts/
    ├── common_io.py                 # Multi-format I/O (CSV/TSV/XLSX/JSON/PDF/MD/SVG), font discovery, stats
    ├── inspect_inputs.py            # Step 1 forensic inspector + --emit-skeleton draft_figure_spec.json
    ├── chart_engine.py              # Publication chart engine (matplotlib + stdlib SVG fallback)
    ├── diagram_engine.py            # Layered biological mechanism/pathway/flowchart engine
    ├── edit_engine.py               # Source-preserving SVG DOM, Python script patch, and spec-diff editor
    ├── audit_and_package.py         # 6-checkpoint QA auditor + gold-standard reports + zero-null result.json
    ├── run_pipeline.py              # 1-command end-to-end orchestrator
    └── self_check.py                # Zero-side-effect packaging & E2E smoke verifier
```

## Dependencies & Graceful Fallbacks

- **Required**: Python 3.9+ standard library (`csv`, `json`, `xml.etree.ElementTree`, `zipfile`, `hashlib`, `math`, `statistics`, `re`, `subprocess`).
- **Recommended (preinstalled in Harbor `scientific-python` / `pdf-text-tool` / `font-discovery`)**:
  - `matplotlib` + `numpy`: primary publication vector/raster renderer (`svg.fonttype='none'`, `pdf.fonttype=42`, `dpi>=300`). Falls back to a pure-stdlib SVG renderer if unavailable.
  - `Pillow` (`PIL`): pure-Pillow visual QA (dimensions, DPI, blank-canvas detection, edge-clipping ink check).
  - `pymupdf` (`fitz`) or `pypdf` or `pdftotext`: PDF text extraction; `pymupdf` / `cairosvg` / `rsvg-convert` / `inkscape` for SVG-to-PDF/PNG conversion in SVG DOM edit mode.
  - `openpyxl` (optional): `.xlsx` reading falls back cleanly to a built-in stdlib ZIP+XML reader when `openpyxl` is absent.
  - `python-pptx` (optional): enables `.pptx` slide export when requested; logs an advisory warning if absent.
- **Fonts**: Auto-discovered at runtime via `fc-list` and `matplotlib.font_manager`. Supports Latin sans-serif (`Arial`, `Helvetica`, `Liberation Sans`, `DejaVu Sans`) and CJK sans-serif (`Noto Sans CJK SC`, `Source Han Sans SC`, `WenQuanYi Micro Hei`, `Microsoft YaHei`, `SimHei`, `DengXian`, `PingFang SC`) with `axes.unicode_minus=False`.

## Quickstart

```bash
# 1. Inspect inputs and emit a pre-populated draft spec
python -B scripts/inspect_inputs.py \
  --input-dir /input \
  --work-dir /app/work \
  --emit-skeleton

# 2. Customize /app/work/draft_figure_spec.json -> /app/work/figure_spec.json
#    (verify exact columns, units, error-bar meaning, required_entities, or edit operations)

# 3. Render/edit deliverables, run 6-checkpoint QA, and write /app/output/result.json
python -B scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output

# 4. Standalone zero-side-effect self-check (packaging + temp-dir E2E smoke test)
python -B scripts/self_check.py
```

## Scope Limits & Failure Handling

- Does **not** perform causal/statistical hypothesis selection or invent statistical significance values; significance markers are drawn strictly from user/source-provided values.
- Never fabricates missing rows, missing columns, or missing biological relationships; missing numeric cells (`NA`, `NaN`, empty) are excluded transparently with exact valid `n` reported.
- If a hard blocker triggers (e.g., value mismatch, dropped axis unit, truncated bar baseline without disclosure, missing editable `<text>` in SVG, missing CJK font for Chinese text), `run_pipeline.py` marks `status="partial"`, reports exact `[HARD_BLOCKER:...]` diagnostics, and exits with code `2`.
