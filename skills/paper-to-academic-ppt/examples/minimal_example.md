# Minimal End-to-End Usage Example (Illustrative Only)

> **Important Notice**: This document, `minimal_deck_plan.json`, and `minimal_result_example.json` are **illustrative minimal examples** using a synthetic paper scenario to demonstrate the exact CLI interface and data contracts. They are **NOT** official benchmark test cases or pre-baked answers.

---

## Inputs
Suppose your workspace receives:
- Source paper: `/input/paper.pdf`
- Conference template: `/input/template.pptx` (optional; works cleanly without one too)
- Case specification: `/input/case.json` (containing `case_id`, constraints, and `output_contract`)

## Step 1 — Preflight Inspection
```bash
python scripts/inspect_paper_and_template.py \
  --pdf /input/paper.pdf \
  --template /input/template.pptx \
  --case-json /input/case.json \
  --out-dir /app/work/inspect \
  --render-pages --ocr-if-scanned
```
Inspect `/app/work/inspect/inspection_report.json` to review:
- Detected sections and page numbers
- Ground-truth `figure_table_catalog` (`Fig. 1`, `Table 1`, etc.) with `suggested_asset_kind`
- Template layouts, placeholders, theme colors, and `font_compatibility`

## Step 2 — Extract Tagged Figures
```bash
python scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets \
  --dpi 220
```
Check `/app/work/assets/assets_manifest.json` (and refine any figure bbox via `--spec assets_spec.json` if needed).

## Step 3 — Build Editable PPTX + Evidence Map + Speaker Notes
Author `/app/work/deck_plan.json` (see `examples/minimal_deck_plan.json` for schema structure), then run:
```bash
python scripts/build_academic_deck.py \
  --plan examples/minimal_deck_plan.json \
  --template /input/template.pptx \
  --assets-manifest /app/work/assets/assets_manifest.json \
  --out-pptx /app/output/presentation.pptx \
  --out-evidence-json /app/output/evidence_map.json \
  --out-evidence-md /app/output/evidence_map.md \
  --out-notes-md /app/output/speaker_notes.md \
  --out-manifest /app/work/build_manifest.json
```

## Step 4 — Render Previews, Run 10-Point QA & Emit `result.json`
```bash
python scripts/render_and_audit.py \
  --pptx /app/output/presentation.pptx \
  --evidence-map /app/output/evidence_map.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --build-manifest /app/work/build_manifest.json \
  --template /input/template.pptx \
  --out-pdf /app/output/presentation.pdf \
  --preview-dir /app/output/previews \
  --out-qa /app/output/qa_report.json \
  --case-json /input/case.json \
  --notes-md /app/output/speaker_notes.md \
  --out-result-json /app/output/result.json \
  --max-slides 6 --duration-minutes 5
```

## Expected Illustrative Output Structure
See `examples/minimal_result_example.json` for the complete schema-compliant `result.json` output, linking:
- `/app/output/presentation.pptx` (100% native editable OOXML slides + embedded speaker notes)
- `/app/output/presentation.pdf` + `/app/output/previews/slide_*.png` (real LibreOffice/pdftoppm renders)
- `/app/output/evidence_map.json` & `/app/output/evidence_map.md`
- `/app/output/speaker_notes.md`
- `/app/output/qa_report.json` (`pass: true`, zero phantom citations, zero unmatched numbers/units, zero overlapping shapes, zero copy-pasted notes)
