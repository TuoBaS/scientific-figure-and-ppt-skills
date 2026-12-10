# Academic PPT Template & Format Adapter Skill (`academic-ppt-template-adapter`)

- **Challenge**: `ppt-710fbc72` (学术 PPT 模板与格式适配)
- **Author**: 咕咕嘎嘎
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

A self-contained, zero-NumPy, UTF-8 text Agent Skill for adapting existing academic `.pptx` decks or compiling research papers (PDF/CSV/TSV/JSON/XLSX) into strict institutional or conference `.pptx`/`.potx` templates with **bit-for-bit C14N Slide Master & Theme preservation**, dark-header contrast protection, branding-zone avoidance, conditional CJK+Latin typography (`<a:latin>` + `<a:ea>`), native Okabe-Ito editable vector charts with bold bar-top values, KPI callout strips, page-level gold standards (`page_gold_standard.json/.md`), and LibreOffice PDF/PNG export conformance auditing.

---

## Directory Structure

```text
.
├── SKILL.md                                  # Mode A primary + concise Mode B fallback (<= 8.0 KB, quoted YAML)
├── SUBMISSION.md                             # Challenge report (好任务 / 好作品 / 好效果 + local verification)
├── GITHUB_URL.txt                            # Verified public GitHub repository URL
├── README.md                                 # Installation, CLI reference, limits & self-check guide
├── scripts/
│   ├── common_utils.py                       # Pure-stdlib utilities: load_presentation_safe (.potx), C14N SHA-256, Okabe-Ito, conditional a:ea, unit calibration
│   ├── inspect_sources_and_template.py       # Deep forensics (.pptx/.potx), pptx_inventory, tabular stats (CSV/TSV/JSON/XLSX), 100p PDF + skeleton
│   ├── extract_figures.py                    # High-DPI caption-guided & explicit-bbox figure/equation extraction
│   ├── adapt_deck_to_template.py             # Mode A migration & build engine (.potx-safe, Okabe-Ito vector charts, KPI strip, takeaway, universal bullets)
│   ├── adapter_kit.py                        # Lean Mode B OOXML helper kit for exotic .potx / multi-master templates
│   ├── verify_and_render.py                  # Isolated LibreOffice PDF/PNG render + C14N proof + visual_craft_metrics + 12 hard blockers + result.json
│   ├── run_pipeline.py                       # 1-command orchestrator (Mode A & Mode B --audit-existing + auto extra_contract_fields.json)
│   └── self_check.py                         # Reusable Skill packaging & output contract compliance verifier
├── references/
│   ├── adaptation_plan.schema.json           # JSON Schema for adaptation_plan.json (incl. chart & kpis)
│   ├── evidence_map.schema.json              # JSON Schema for evidence_map.json
│   ├── template_migration_playbook.md        # 4:3<->16:9, dark/light theme, CJK+Latin, exclusion zones, batch consistency
│   ├── template_gold_standard_template.md    # Reusable page-level gold standard criteria & independent verification rubric
│   ├── benchmark_and_eval_guide.md           # 5 canonical template-adaptation benchmark cases & capability boundary matrix
│   └── exception_playbook.md                 # Edge-case detection & honest fallback rules
└── examples/
    ├── minimal_example.md                    # Illustrative end-to-end walkthrough
    ├── minimal_adaptation_plan.json          # Illustrative migrate-mode plan with overrides
    └── minimal_result_example.json           # Illustrative Harbor result.json
```

---

## Requirements & Dependencies

- **Python**: Python 3.9+ (**zero NumPy dependency**).
- **Required Python packages**: `python-pptx` (with `lxml`).
- **Recommended Python packages** (graceful fallback if absent): `Pillow`, `pymupdf`, `pypdf`, `openpyxl`, `jsonschema`, `PyYAML`.
- **Recommended System CLI Tools** (preinstalled in Harbor; graceful fallback if absent): `soffice`/`libreoffice`, `pdftoppm`, `fc-list`, `tesseract`, `pdftotext`, `pdffonts`.

---

## Quick Start (Mode A Primary Workflow)

Always invoke with `python -B` (`PYTHONDONTWRITEBYTECODE=1`) to avoid creating `__pycache__`.

### 1. Forensics (`pptx_inventory` + Tabular Stats) & Clean Draft Skeleton
```bash
python -B scripts/inspect_sources_and_template.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```

### 2. Optional Figure Extraction (when Paper PDF Provided)
```bash
python -B scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```

### 3. One-Command Adapt + Render + C14N & 12-Point QA + Gold Standard + Harbor `result.json`
```bash
python -B scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --pptx-name presentation.pptx
```
*(For exotic `.potx` / multi-master templates edited directly via `scripts/adapter_kit.py`, pass `--audit-existing --pptx /app/output/presentation.pptx --template /input/<template.potx>`.)*

### 4. Standalone Deliverable & Skill Compliance Self-Check
```bash
python -B scripts/self_check.py --output-dir /app/output --case-json /input/case.json
python -B scripts/self_check.py --skill-dir .
```

---

## Template Guidelines & Known Limitations

- **`.pptx` & `.potx` templates**: `load_presentation_safe` normalizes `.potx` template main content-types in memory while keeping Slide Master & Theme XML bit-for-bit intact (`master_theme_preserved_c14n=true`).
- **Native charts & typography**: Native editable OOXML vector charts use colorblind-safe Okabe-Ito colors, bold bar-top data labels, crisp numeric ticks, and subtle horizontal gridlines; `<a:ea>` is tagged conditionally only on runs containing CJK characters so English symbols (`±`, `×`, `°C`) render cleanly, and universal `•` bullets avoid `?` tofu glyphs.
- **Limitations**: Complex SmartArt XML and exotic secondary-axis combo charts degrade cleanly to extracted text / lossless native tables with explicit `change_records`. If LibreOffice (`soffice`) is unavailable, `verify_and_render.py` honestly emits `render_status: "renderer_unavailable"` and `status: "partial"`.
