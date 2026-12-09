# Academic PPT Template & Format Adapter Skill (`academic-ppt-template-adapter`)

- **Challenge**: `ppt-710fbc72` (学术 PPT 模板与格式适配)
- **Author**: 咕咕嘎嘎
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

A self-contained, zero-NumPy, UTF-8 text Agent Skill for migrating existing academic `.pptx` decks, compiling research papers (PDF/materials), or auditing bespoke surgical OOXML decks (`--audit-existing`) onto strict institutional or conference `.pptx` templates with verifiable master/layout inheritance, branding-zone preservation, CJK+Latin paired typography (`<a:latin>` + `<a:ea>`), template-themed KPI callout strips & takeaway banners, 100% content/numeric preservation, page-level gold standards (`page_gold_standard.json/.md`), and LibreOffice PDF/PNG export conformance auditing.

---

## Directory Structure

```text
.
├── SKILL.md                                  # Action-first Harbor protocol with inline schema (<= 8.0 KB)
├── SUBMISSION.md                             # Challenge report (好任务 / 好作品 / 好效果)
├── GITHUB_URL.txt                            # Verified public GitHub repository URL
├── README.md                                 # Installation, CLI reference, limits & self-check guide
├── scripts/
│   ├── common_utils.py                       # Pure-stdlib utilities: OOXML theme, WCAG contrast, a:latin+a:ea, unit equivalences, derived deltas
│   ├── inspect_sources_and_template.py       # Deep template, source-deck & PDF forensics + --emit-skeleton draft plan
│   ├── extract_figures.py                    # High-DPI caption-guided & explicit-bbox figure/equation extraction
│   ├── adapt_deck_to_template.py             # Core migration (`migrate`) & build (`build`) engine + KPI strip + shorthand normalizer
│   ├── verify_and_render.py                  # Isolated LibreOffice PDF/PNG render + 12-point QA + gold standard + result.json
│   ├── run_pipeline.py                       # 1-command orchestrator supporting Path A (adapt/build) & Path B (--audit-existing)
│   └── self_check.py                         # Reusable Skill packaging & output contract compliance verifier
├── references/
│   ├── adaptation_plan.schema.json           # JSON Schema for adaptation_plan.json (incl. kpis)
│   ├── evidence_map.schema.json              # JSON Schema for evidence_map.json
│   ├── template_migration_playbook.md        # 4:3<->16:9, dark/light theme, CJK+Latin, exclusion zones, batch consistency
│   ├── template_gold_standard_template.md    # Reusable page-level gold standard criteria & independent verification rubric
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
- **Recommended Python packages** (graceful fallback if absent): `Pillow`, `pymupdf`, `pypdf`, `jsonschema`.
- **Recommended System CLI Tools** (preinstalled in Harbor; graceful fallback if absent): `soffice`/`libreoffice`, `pdftoppm`, `fc-list`, `tesseract`, `pdftotext`, `pdffonts`.

---

## Quick Start (Path A Standard & Path B Surgical)

Always invoke with `python -B` (`PYTHONDONTWRITEBYTECODE=1`) to avoid creating `__pycache__`.

### 1. Forensics + Emit Ready-to-Edit Draft Plan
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

### 3A. Path A — One-Command Adapt + Render + 12-Point QA + Gold Standard + Harbor `result.json`
```bash
python -B scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --pptx-name presentation.pptx
```

### 3B. Path B — Surgical OOXML Escape Hatch (`--audit-existing`)
When bespoke direct `python-pptx`/OOXML edits are performed directly on `/app/output/presentation.pptx`:
```bash
python -B scripts/run_pipeline.py \
  --audit-existing \
  --pptx /app/output/presentation.pptx \
  --template /input/template.pptx \
  --source-pptx /input/source.pptx \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --work-dir /app/work \
  --out-dir /app/output
```

### 4. Standalone Deliverable & Skill Compliance Self-Check
```bash
python -B scripts/self_check.py --output-dir /app/output --case-json /input/case.json
python -B scripts/self_check.py --skill-dir .
```

---

## Template Guidelines & Known Limitations

- **Supported templates**: Standard `.pptx` templates with slide masters, layouts, theme XML (`clrScheme`/`fontScheme`), header/footer bars, sidebars, corner logos, light or dark canvases, or blank-only layouts (`insufficient_placeholders` fallback). Template's own small `7.5–9 pt` footers/slide-numbers and decorative accent stripes never falsely trigger `status: "partial"`.
- **Scientific unit calibration**: Equivalent unit spellings (`ug/mL` == `μg/mL`, `degC` == `°C`, `percent` == `%`, `fold` == `x`, `mA/cm2` == `mA/cm²`) and arithmetically exact derived deltas/ratios are automatically recognized; word-boundary placeholder detection prevents false positives on scientific terms such as `ectodomain`.
- **Fonts**: Resolves missing proprietary fonts to `fc-list` metric-compatible open fonts, writes both `<a:latin>` and `<a:ea>` XML slots, and audits actual PDF embedded fonts.
- **Limitations**: Complex SmartArt XML or unusual master layouts are best handled via Path B surgical OOXML edits followed by `run_pipeline.py --audit-existing`. If LibreOffice (`soffice`) is unavailable, `verify_and_render.py` honestly emits `render_status: "renderer_unavailable"` and `status: "partial"`.
