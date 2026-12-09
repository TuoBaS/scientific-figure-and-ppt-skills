# Scientific Figure Studio (`scientific-figure-studio`)

A source-bound **Scientific Data Chart Generation, Biological Mechanism Diagramming, and Source-Preserving Figure Editing** Skill for reproducible publication-grade scientific workflows (`challenge-1bd90d8a`).

- **Author**: `咕咕嘎嘎`
- **Public GitHub URL**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart
- **Core Goal**: Transform experimental tables, primary biological literature PDFs, or existing draft figures into **100% editable vector deliverables** (`.svg`, `.pdf`, `>=300 DPI .png`, optional `.pptx`, and portable `plot_reproduce.py`) with **bidirectional element-to-source provenance** and **6-checkpoint automated QA**.

## Directory Structure

```text
submission/
├── SKILL.md                         # Single Golden Path playbook with Turn-1 inline JSON recipes
├── README.md                        # Installation, architecture, usage, dependencies, and limits
├── SUBMISSION.md                    # Challenge summary (好任务 / 好作品 / 好效果 + 10-suite local table)
├── GITHUB_URL.txt                   # Public GitHub repository link for this Skill
├── assets/
│   ├── journal_presets.json         # 7 journal presets + 6 colorblind-safe palettes + node styles
│   ├── figure_spec_schema.json      # Unified declarative JSON schema (19 chart types / diagram / edit)
│   └── qa_checklist.json            # 6-checkpoint QA rules (10 hard blockers vs 11 advisory warnings)
├── references/
│   ├── method_and_qa_guide.md       # Typography, baseline/error-bar ethics, and 6-checkpoint QA guide
│   ├── examples_cookbook.md         # Illustrative examples for Chart, Biological Mechanism, and Edit
│   └── benchmark_and_eval_guide.md  # 6 reusable scientific figure benchmark archetypes & rubric matrix
└── scripts/
    ├── common_io.py                 # Multi-format I/O (CSV/TSV/XLSX/JSON/PDF/MD/SVG), fonts, stats, PPTX
    ├── inspect_inputs.py            # Step 1 forensic inspector + full PDF page index + draft skeleton
    ├── chart_engine.py              # Publication chart engine (19 chart types + stdlib SVG fallback)
    ├── diagram_engine.py            # Layered biological mechanism / pathway / flowchart engine
    ├── edit_engine.py               # Source-preserving SVG DOM, Python script patch, and spec-diff editor
    ├── sci_style.py                 # Journal rcParams, Okabe-Ito palette & publication export utility
    ├── audit_and_package.py         # 6-checkpoint QA auditor + gold-standard reports + zero-null result.json
    ├── run_pipeline.py              # 1-command orchestrator (--spec, auto extra_contract_fields, --export-pptx)
    └── self_check.py                # Zero-side-effect packaging & E2E smoke verifier
```

## Dependencies & Graceful Fallbacks

- **Required**: Python 3.9+ standard library (`csv`, `json`, `xml.etree.ElementTree`, `zipfile`, `hashlib`, `math`, `statistics`, `re`, `subprocess`).
- **Recommended (preinstalled in standard scientific Python environments)**:
  - `matplotlib` + `numpy`: primary publication vector/raster renderer (`svg.fonttype='none'`, `pdf.fonttype=42`, `dpi>=300`). Falls back to a pure-stdlib SVG renderer if unavailable.
  - `Pillow` (`PIL`): pure-Pillow visual QA (dimensions, DPI, blank-canvas detection, edge-clipping ink check).
  - `pymupdf` (`fitz`) or `pypdf` or `pdftotext`: full multi-page PDF text extraction; `pymupdf` / `cairosvg` / `rsvg-convert` / `inkscape` for SVG-to-PDF/PNG export.
  - `openpyxl` (optional): `.xlsx` reading falls back cleanly to a built-in pure-stdlib ZIP+XML reader.
  - `python-pptx` (optional): enables editable 16:9 `.pptx` slide export (`--export-pptx`); logs an advisory warning if absent.
- **Fonts**: Auto-discovered at runtime via `fc-list` and `matplotlib.font_manager` (`Arial`, `Helvetica`, `Liberation Sans`, `DejaVu Sans`; CJK: `Noto Sans CJK SC`, `Source Han Sans SC`, `WenQuanYi Micro Hei`, `Microsoft YaHei`, `SimHei`, `DengXian`, `PingFang SC`) with `axes.unicode_minus=False`.

## Quickstart

```bash
# 1. Inspect inputs, write full page-indexed PDF text, and emit draft_figure_spec.json
python -B scripts/inspect_inputs.py \
  --input-dir /input --work-dir /app/work --emit-skeleton

# 2. Render/edit deliverables, run 6-checkpoint QA, and package zero-null /app/output/result.json
python -B scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output

# 3. Standalone zero-side-effect self-check
python -B scripts/self_check.py
```

## Scope Limits & Failure Handling

- Does **not** alter statistical hypothesis testing or fabricate missing rows, columns, p-values, or biological relations; missing numeric cells (`NA`, `NaN`, empty) are excluded transparently with exact valid `n` reported.
- Normalizes equivalent scientific unit spellings (`ug/mL` == `μg/mL`, `uM` == `μM`, `degC` == `°C`, `sec` == `s`), ignores non-unit header parentheticals (`(n=3)`, `(raw)`), and exempts dimensionless axes (`Fold Change`, `AUROC`, `Score`, `Normalized`, `Count`) to eliminate false-positive hard blockers.
- Exits `0` (`status="completed"`) whenever `hard_blocker_count == 0`; exits `2` (`status="partial"`) with actionable `[HARD_BLOCKER:...]` diagnostics only for genuine scientific or deliverable failures.
