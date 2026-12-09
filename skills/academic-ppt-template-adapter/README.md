# Academic PPT Template & Format Adapter Skill (`academic-ppt-template-adapter`)

- **Challenge**: `ppt-710fbc72` (学术 PPT 模板与格式适配)
- **Author**: 咕咕嘎嘎
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

A self-contained, zero-NumPy, UTF-8 text Agent Skill for migrating existing academic `.pptx` decks or compiling research papers (PDF/materials) into strict institutional or conference `.pptx` templates with verifiable master/layout inheritance, dark-header contrast protection, branding-zone preservation, CJK+Latin paired typography (`<a:latin>` + `<a:ea>`), template-themed KPI callout strips & takeaway banners, calibrated factual preservation, page-level gold standards (`page_gold_standard.json/.md`), and LibreOffice PDF/PNG export conformance auditing.

---

## Directory Structure

```text
.
├── SKILL.md                                  # Concise 3-step single golden path protocol (<= 7.2 KB)
├── SUBMISSION.md                             # Challenge report (好任务 / 好作品 / 好效果 + local ablation)
├── GITHUB_URL.txt                            # Verified public GitHub repository URL
├── README.md                                 # Installation, CLI reference, limits & self-check guide
├── scripts/
│   ├── common_utils.py                       # Pure-stdlib utilities: OOXML theme, WCAG contrast, a:latin+a:ea, unit equivalences & scale conflict
│   ├── inspect_sources_and_template.py       # Deep template, source-deck & 100p PDF forensics + clean --emit-skeleton draft plan
│   ├── extract_figures.py                    # High-DPI caption-guided & explicit-bbox figure/equation extraction
│   ├── adapt_deck_to_template.py             # Deterministic migration (`migrate`) & build (`build`) engine + KPI strip + shorthand normalizer
│   ├── verify_and_render.py                  # Isolated LibreOffice PDF/PNG render + 12 calibrated hard blockers + gold standard + result.json
│   ├── run_pipeline.py                       # 1-command orchestrator chaining adapt -> render -> QA -> gold standard -> result.json
│   └── self_check.py                         # Reusable Skill packaging & output contract compliance verifier
├── references/
│   ├── adaptation_plan.schema.json           # JSON Schema for adaptation_plan.json (incl. kpis)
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
- **Recommended Python packages** (graceful fallback if absent): `Pillow`, `pymupdf`, `pypdf`, `jsonschema`.
- **Recommended System CLI Tools** (preinstalled in Harbor; graceful fallback if absent): `soffice`/`libreoffice`, `pdftoppm`, `fc-list`, `tesseract`, `pdftotext`, `pdffonts`.

---

## Quick Start (3-Step Single Golden Path)

Always invoke with `python -B` (`PYTHONDONTWRITEBYTECODE=1`) to avoid creating `__pycache__`.

### 1. Forensics + Emit Clean Draft Plan Skeleton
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

### 3. One-Command Adapt + Render + 12-Point QA + Gold Standard + Harbor `result.json`
```bash
python -B scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --pptx-name presentation.pptx
```
*(Any custom `output_contract` keys saved to `/app/work/extra_contract_fields.json` are automatically merged into `/app/output/result.json`.)*

### 4. Standalone Deliverable & Skill Compliance Self-Check
```bash
python -B scripts/self_check.py --output-dir /app/output --case-json /input/case.json
python -B scripts/self_check.py --skill-dir .
```

---

## Template Guidelines & Known Limitations

- **Supported templates**: Standard `.pptx` templates with slide masters, layouts, theme XML (`clrScheme`/`fontScheme`), dark/light header banners, footer bars, sidebars, corner logos, or blank-only layouts (`insufficient_placeholders` fallback). Template's own small `7.5–9 pt` footers/slide-numbers and decorative stripes never trigger `status: "partial"`.
- **Calibrated scientific verification**: Equivalent unit spellings (`ug/mL == μg/mL`, `degC == °C`, `percent == %`, `fold == x`, `mA/cm2 == mA/cm²`), table header units (`Latency (ms)` + `12.4`), `95% CI`, and arithmetically exact derived deltas/ratios verify cleanly; word-boundary placeholder checks prevent false positives on scientific terms such as `ectodomain`. Only genuine contradictory physical scale mistakes (e.g., `3.2 s` vs `3.2 ms`) trigger hard blocker `unit_scale_mismatch`.
- **Fonts**: Resolves missing proprietary fonts to `fc-list` metric-compatible open fonts, writes both `<a:latin>` and `<a:ea>` XML slots, and audits actual PDF embedded fonts.
- **Limitations**: SmartArt XML and exotic secondary-axis combo charts degrade cleanly to extracted text / lossless native tables with explicit `change_records`. If LibreOffice (`soffice`) is unavailable, `verify_and_render.py` honestly emits `render_status: "renderer_unavailable"` and `status: "partial"`.
