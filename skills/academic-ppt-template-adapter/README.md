# Academic PPT Template & Format Adapter Skill (`academic-ppt-template-adapter`)

**Challenge**: `ppt-710fbc72` (学术 PPT 模板与格式适配)  
**Author**: 咕咕嘎嘎

A self-contained, zero-NumPy, UTF-8 text Agent Skill for migrating existing academic `.pptx` decks — or compiling research papers (PDF/materials) — into strict institutional or conference `.pptx` templates with verifiable OOXML master/layout inheritance, branding-zone preservation, CJK+Latin paired typography (`<a:latin>` + `<a:ea>`), 100% content/numeric preservation, page-level gold standards (`page_gold_standard.json/.md`), and LibreOffice PDF/PNG export conformance auditing.

---

## Directory Structure

```text
.
├── SKILL.md                                  # Concise action-first Harbor protocol (~8 KB)
├── SUBMISSION.md                             # Challenge report (好任务 / 好作品 / 好效果)
├── README.md                                 # Installation, CLI reference, limits & self-check guide
├── scripts/
│   ├── common_utils.py                       # Pure-stdlib utilities: OOXML theme, WCAG contrast, a:latin+a:ea, CJK metrics
│   ├── inspect_sources_and_template.py       # Deep template, source-deck & PDF forensics + --emit-skeleton draft plan
│   ├── extract_figures.py                    # High-DPI caption-guided & explicit-bbox figure/equation extraction
│   ├── adapt_deck_to_template.py             # Core migration (`migrate`) & build (`build`) engine + shorthand normalizer
│   ├── verify_and_render.py                  # Isolated LibreOffice PDF/PNG render + 12-point QA + gold standard + result.json
│   ├── run_pipeline.py                       # 1-command orchestrator chaining adapt -> render -> QA -> gold standard -> result.json
│   └── self_check.py                         # Reusable Skill packaging & output contract compliance verifier
├── references/
│   ├── adaptation_plan.schema.json           # JSON Schema for adaptation_plan.json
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

## Quick Start (Recommended 2-Command Workflow)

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
*(Pass `--extra-result-fields /app/work/extra_fields.json` to merge any custom `output_contract` fields reported by `[CONTRACT_GAP]`.)*

### 4. Standalone Deliverable & Skill Compliance Self-Check
```bash
# Check final Harbor deliverables & zero-null output_contract fields
python -B scripts/self_check.py --output-dir /app/output --case-json /input/case.json

# Check Skill package compliance (<= 50 UTF-8 text files, LF endings, zero binaries/secrets)
python -B scripts/self_check.py --skill-dir .
```

---

## Template Guidelines & Known Limitations

- **Supported templates**: Standard `.pptx` templates with slide masters, layouts, theme XML (`clrScheme`/`fontScheme`), header/footer bars, sidebars, corner logos, light or dark canvases, or blank-only layouts (`insufficient_placeholders` fallback). Template's own small `7.5–9 pt` footers/slide-numbers are respected and never falsely trigger `status: "partial"`.
- **Fonts**: Resolves missing Windows/macOS fonts (`Calibri`, `Microsoft YaHei`, `PingFang SC`) to `fc-list` metric-compatible open fonts (`Carlito`, `Liberation Sans`, `Noto Sans CJK SC`, `WenQuanYi Micro Hei`), writes both `<a:latin>` and `<a:ea>` XML slots, and audits actual PDF embedded fonts.
- **Limitations**:
  - SmartArt XML and complex freeform vector graphics are preserved via extracted text or raster fallback rather than full SmartArt synthesis.
  - Exotic chart types unsupported by `python-pptx` degrade losslessly into theme-styled native editable tables with explicit `change_records`.
  - If LibreOffice (`soffice`) is unavailable, `verify_and_render.py` honestly emits `render_status: "renderer_unavailable"` and `status: "partial"`.
