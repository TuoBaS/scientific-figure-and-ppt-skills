# Scientific Figure Studio (`scientific-figure-studio`)

A source-bound **Scientific Data Chart Generation, Biological Mechanism Diagramming, and Source-Preserving Figure Editing** Skill for reproducible publication-grade scientific workflows (`challenge-1bd90d8a`).

- **Author**: `咕咕嘎嘎`
- **Public GitHub URL**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart
- **Core Goal**: Transform experimental tables, primary biological sources, or existing draft figures into **100% editable vector deliverables** (`.svg`, `.pdf`, `>=300 DPI .png`, standalone `plot_reproduce.py`) with **bidirectional element-to-source provenance**, **Path A declarative + Path B custom Matplotlib flexibility**, and **6-checkpoint automated QA**.

## Directory Structure

```text
submission/
├── SKILL.md                         # Compact Agent operational playbook (Path A + Path B)
├── README.md                        # Installation, architecture, usage, dependencies, and limits
├── SUBMISSION.md                    # Challenge summary (好任务 / 好作品 / 好效果)
├── GITHUB_URL.txt                   # Public GitHub repository link for this Skill
├── assets/
│   ├── journal_presets.json         # 7 journal presets + 6 colorblind-safe palettes + node styles
│   ├── figure_spec_schema.json      # Unified declarative JSON schema (19 chart types / diagram / edit)
│   └── qa_checklist.json            # 6-checkpoint QA rules (10 hard blockers vs 8 advisory warnings)
├── references/
│   ├── method_and_qa_guide.md       # Typography, baseline/error-bar ethics, and 6-checkpoint QA guide
│   └── examples_cookbook.md         # Illustrative examples for Path A (Chart/Diagram/Edit) & Path B
└── scripts/
    ├── common_io.py                 # Multi-format I/O (CSV/TSV/XLSX/JSON/PDF/MD/SVG), fonts, stats
    ├── inspect_inputs.py            # Step 1 forensic inspector + --emit-skeleton draft_figure_spec.json
    ├── chart_engine.py              # Publication chart engine (19 chart types + stdlib SVG fallback)
    ├── diagram_engine.py            # Layered biological mechanism / pathway / flowchart engine
    ├── edit_engine.py               # Source-preserving SVG DOM, Python script patch, and spec-diff editor
    ├── sci_style.py                 # Path B lightweight journal rcParams, palette & export helper
    ├── audit_and_package.py         # 6-checkpoint QA auditor + gold-standard reports + zero-null result.json
    ├── run_pipeline.py              # 1-command orchestrator (Path A --spec & Path B --audit-existing)
    └── self_check.py                # Zero-side-effect packaging & E2E smoke verifier
```

## Dependencies & Graceful Fallbacks

- **Required**: Python 3.9+ standard library (`csv`, `json`, `xml.etree.ElementTree`, `zipfile`, `hashlib`, `math`, `statistics`, `re`, `subprocess`).
- **Recommended (preinstalled in standard scientific Python environments)**:
  - `matplotlib` + `numpy`: primary publication vector/raster renderer (`svg.fonttype='none'`, `pdf.fonttype=42`, `dpi>=300`). Falls back to a pure-stdlib SVG renderer if unavailable.
  - `Pillow` (`PIL`): pure-Pillow visual QA (dimensions, DPI, blank-canvas detection, edge-clipping ink check).
  - `pymupdf` (`fitz`) or `pypdf` or `pdftotext`: PDF text extraction; `pymupdf` / `cairosvg` / `rsvg-convert` / `inkscape` for SVG-to-PDF/PNG export.
  - `openpyxl` (optional): `.xlsx` reading falls back cleanly to a built-in pure-stdlib ZIP+XML reader.
  - `python-pptx` (optional): enables `.pptx` slide export when requested; logs an advisory warning if absent.
- **Fonts**: Auto-discovered at runtime via `fc-list` and `matplotlib.font_manager` (`Arial`, `Helvetica`, `Liberation Sans`, `DejaVu Sans`; CJK: `Noto Sans CJK SC`, `Source Han Sans SC`, `WenQuanYi Micro Hei`, `Microsoft YaHei`, `SimHei`, `DengXian`, `PingFang SC`) with `axes.unicode_minus=False`.

## Quickstart

```bash
# 1. Inspect inputs and emit a pre-populated draft spec
python -B scripts/inspect_inputs.py \
  --input-dir /input --work-dir /app/work --emit-skeleton

# 2A. Fast Path A: declarative chart, biological mechanism diagram, or surgical edit
python -B scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 2B. Custom Path B: bespoke Matplotlib script using scripts/sci_style.py + standalone QA/packager
python -B scripts/run_pipeline.py --audit-existing \
  --svg /app/output/figure_main.svg --pdf /app/output/figure_main.pdf \
  --png /app/output/figure_main.png --script /app/output/plot_reproduce.py \
  --mapping /app/output/source_data_mapping.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 3. Standalone zero-side-effect self-check
python -B scripts/self_check.py
```

## Scope Limits & Failure Handling

- Does **not** alter statistical hypothesis testing or fabricate missing rows, columns, p-values, or biological relations; missing numeric cells (`NA`, `NaN`, empty) are excluded transparently with valid `n` reported.
- Normalizes equivalent scientific unit spellings (`ug/mL` == `μg/mL`, `uM` == `μM`, `degC` == `°C`, `sec` == `s`) and exempts dimensionless axes (`Fold Change`, `AUROC`, `Score`, `Normalized`, `Count`) to eliminate false-positive hard blockers.
- Exits `0` (`status="completed"`) whenever `hard_blocker_count == 0`; exits `2` (`status="partial"`) with actionable `[HARD_BLOCKER:...]` diagnostics only for genuine scientific or deliverable failures.
