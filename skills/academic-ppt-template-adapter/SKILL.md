---
name: academic-ppt-template-adapter
description: Adapt existing academic presentations (.pptx) or research papers (PDF/materials) into strict institutional or conference .pptx templates with true slide-master/layout inheritance, 4:3 <-> 16:9 reflow, logo/header/footer exclusion-zone avoidance, WCAG-checked theme color and CJK+Latin paired typography (<a:latin> + <a:ea>), KPI callout strips, aspect-ratio-locked figure/table/chart adaptation, Path B surgical --audit-existing support, page-level evidence & gold-standard mapping, LibreOffice PDF/PNG export parity auditing, and Harbor result.json contract validation.
---

# Academic PPT Template & Format Adapter

- **Public Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

Adapt existing `.pptx` decks (`mode: "migrate"`), compile papers (`mode: "build"`), or audit bespoke surgical OOXML edits (`--audit-existing`) onto a real target `.pptx` template with verifiable master inheritance, zero branding occlusion, 100% factual fidelity, and rendered PDF/PNG export parity.

## Hard Rules (Non-Negotiable)
1. **Read Real Files First**: Inspect `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, actual template/source `.pptx`, and extracted PDF text. Never fabricate numbers, citations, or previews.
2. **True Master Inheritance**: Build strictly from `template.pptx` (demo slides removed; masters/layouts/logos/theme preserved). Never resize an old deck and call it adapted.
3. **Zero Branding Occlusion & Whole-Deck Consistency**: Respect detected corner logos, header banners, sidebars, and footer bars on EVERY slide `2..N`. Clean all unused placeholders so `"Click to add text"` never appears.
4. **100% Content, Quantitative & Citation Fidelity**: Preserve slides, table cells, figures, native charts, numeric+unit claims (equivalent units like `degC`/`°C`, `ug/mL`/`μg/mL`, `mA/cm2`/`mA/cm²` & exact derived deltas/ratios supported), citations, and speaker notes.
5. **Dual-Slot Typography & Contrast**: Set both `<a:latin>` and `<a:ea>` font slots via `fc-list` metric-compatible resolution. Enforce readable floors (`body >= 12.5 pt`, `table >= 9.5 pt`) and WCAG contrast (`>= 4.5:1` body, `>= 4.2:1` headers).
6. **Zero `null` Required Contract Fields**: Verify zero `[CONTRACT_GAP]` warnings and zero `null` required keys in `/app/output/result.json`.
7. **Honest Early Checkpoint**: Save a valid `/app/output/result.json` early (turns 4–6), then refine until `hard_error_count == 0` and visual PNGs are crisp.

---

## Fast Execution Protocol (Path A Standard & Path B Surgical)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs at `/input/`, scratch at `/app/work/`, deliverables at `/app/output/`. Always run Python with `python -B`.

### Step 1 — Preflight Forensics + Draft Plan Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` first, then run:
```bash
python -B /skills/weekly-skill/scripts/inspect_sources_and_template.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass explicit `--template`, `--source-deck`, or `--pdf` when paths are named in `case.json`/`task.md`.)*

Check `/app/work/inspect/inspection_report.json`: `recommended_mode`, `template` (`aspect_label`, `header_tone`, `master_branding_zones`, `font_compatibility`), `source_deck` (`ratio_delta`, `adaptation_gaps`), and `papers[]` (`figure_table_catalog`, `*_indexed_text.txt`).

### Step 2 — Extract PDF Figures (if Paper Provided) & Choose Execution Path
If a readable paper PDF exists, extract tagged figures/equations:
```bash
python -B /skills/weekly-skill/scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
*(For multi-panel figures or image equations, pass `--spec /app/work/assets_spec.json` with verified `bbox_norm` at `--dpi 260`.)*

#### Path A — Standard Declarative Migration / Build (Recommended Default)
Refine `/app/work/adaptation_plan.json` (tolerant shorthand supported: plain string bullets/notes/evidence/kpis, `layout`/`points`/`notes`/`metrics` aliases; add optional `kpis` callout strips and `takeaway` banners styled automatically from the target template's `clrScheme`), then run 1 command:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --pptx-name presentation.pptx
```

#### Path B — Surgical OOXML Escape Hatch (`--audit-existing`)
When a case requires bespoke direct `python-pptx`/OOXML surgery (e.g., complex SmartArt, custom multi-chart slides, unusual master XML), perform surgical edits directly on `/app/output/presentation.pptx`, then run our full 12-point conformance + PDF export parity QA + `migration_map` + `page_gold_standard` + Harbor `result.json` pipeline:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing \
  --pptx /app/output/presentation.pptx \
  --template /input/<template.pptx> \
  --source-pptx /input/<orig.pptx> \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --work-dir /app/work \
  --out-dir /app/output
```
*(In both Path A and Path B, pass `--min-slides`, `--max-slides`, `--duration-minutes`, and `--extra-result-fields /app/work/extra_fields.json` for any custom `output_contract` keys.)*

### Step 3 — Closed-Loop Visual Fix & Final Contract Self-Check
1. Review stdout, `/app/output/qa_report.json`, and `/app/output/previews/slide_*.png`:
   - Fix every **hard blocker** (`hard_error_count > 0`): `logo_or_branding_occlusion`, `header_footer_collision`, `dropped_*`, `phantom_figure_or_table_citation`, `unverified_number_or_unit`, `image_aspect_distorted`, `leftover_placeholder_prompt`, `low_text_contrast`, `exported_pdf_image_missing`, `shape_out_of_bounds`.
   - Resolve any `[CONTRACT_GAP]` by passing custom keys via `--extra-result-fields`.
2. Run standalone final verification before finishing:
   ```bash
   python -B /skills/weekly-skill/scripts/self_check.py \
     --output-dir /app/output --case-json /input/case.json
   ```
   Confirm exit code `0`, zero `null` required fields in `/app/output/result.json`, and honest `status` (`"completed"` when `render_status == "ok"` and `hard_error_count == 0`).

---

## Exception Fallbacks & Supporting Resources
- **Blank-only template** (`insufficient_placeholders: true`): Master/logos preserved; obstacle-free safe frames placed automatically.
- **Dark header/canvas & 7.5–9 pt template footers**: Auto WCAG contrast; benign template footers/rules never downgrade `status`.
- **Encrypted PDF / corrupted `.pptx` / missing LibreOffice**: Never fabricate data or previews; emit honest `failed`/`partial` + `uncertainty`.
- **References**: `references/adaptation_plan.schema.json`, `references/evidence_map.schema.json`, `references/template_migration_playbook.md`, `references/template_gold_standard_template.md`, `references/exception_playbook.md`, `examples/`.
