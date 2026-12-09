---
name: academic-ppt-template-adapter
description: Adapt existing academic presentations (.pptx) or research papers (PDF/materials) into strict institutional or conference .pptx templates with true slide-master/layout inheritance, 4:3 <-> 16:9 reflow, logo/header/footer exclusion-zone avoidance, WCAG contrast, CJK+Latin paired typography (<a:latin> + <a:ea>), KPI callout strips, aspect-ratio-locked figures/tables/charts, page-level evidence & gold-standard mapping, LibreOffice PDF/PNG export parity auditing, and Harbor result.json contract validation.
---

# Academic PPT Template & Format Adapter

- **Public Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

Adapt an existing `.pptx` deck (`mode: "migrate"`) or compile research papers (`mode: "build"`) onto a real target `.pptx` template through one deterministic 3-step pipeline — guaranteeing master/layout inheritance, dark-header `#FFFFFF` titles, zero double bullets, 100% factual fidelity, and LibreOffice PDF/PNG export parity.

## Non-Negotiable Rules
1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, template/source `.pptx`, and extracted PDF text (`*_indexed_text.txt`). Never invent numbers, citations, or previews.
2. **Always Compile via `run_pipeline.py`**: Generate the final `.pptx` strictly via `run_pipeline.py --plan /app/work/adaptation_plan.json` so `adapt_deck_to_template.py` inherits `template.pptx` masters, layouts, logos, theme `clrScheme`, dark-header `#FFFFFF` titles, dual `<a:latin>`+`<a:ea>` fonts, and clean single bullets automatically. Never hand-code an ad-hoc `.pptx` script.
3. **Calibrated Integrity**: Equivalent units (`degC`/`°C`, `ug/mL`/`μg/mL`, `mA/cm2`/`mA/cm²`, `percent`/`%`, `fold`/`x`), table header units, `95% CI`, exact derived deltas/ratios, and scientific terms (`ectodomain`) verify cleanly. Only 12 true structural/factual blockers (`template_dimension_mismatch`, `uninherited_template_layout`, `phantom_figure_or_table_citation`, `unit_scale_mismatch`, `leftover_placeholder_prompt`, `flattened_slide_image`, `blank_rendered_slide`, `page_out_of_pdf_range`, `export_*_mismatch`, slide-cap breach) downgrade `status` to `"partial"`; compression/layout heuristics emit advisory warnings.
4. **Zero `null` Required Contract Fields**: Save any custom `output_contract` keys to `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py`) and verify zero `[CONTRACT_GAP]` warnings.

---

## Single Golden Path (3-Step Execution Protocol)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always run Python with `python -B`.

### Step 1 — Preflight Forensics & Draft Skeleton
Read `/input/case.json` and `/input/task.md`, then run:
```bash
python -B /skills/weekly-skill/scripts/inspect_sources_and_template.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass `--template`, `--source-deck`, or `--pdf` when explicitly named. If a paper PDF has figures/equations, run `python -B /skills/weekly-skill/scripts/extract_figures.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220`, or `--spec /app/work/assets_spec.json --dpi 260` for tight crops.)*

Check `/app/work/inspect/inspection_report.json` (`recommended_mode`, `template`, `source_deck.ratio_delta`, `papers[].figure_table_catalog`).

### Step 2 — Refine `/app/work/adaptation_plan.json` (Inline Schema)
Edit the emitted draft plan (shorthand `layout`, `points`, `notes`, `metrics`, string bullets/evidence/kpis also supported):
```json
{
  "mode": "migrate | build",
  "source_deck": "/input/source.pptx",
  "source_pdf": "/input/paper.pdf",
  "global_options": { "footer_text": "Venue / Title", "show_slide_number": true },
  "slide_overrides": [
    {
      "source_slide_number": 2, "skip": false, "title": "...", "archetype": "bullets",
      "kpis": [{ "value": "96.8%", "label": "Accuracy", "delta": "+8.4%" }],
      "bullets": [{ "lead": "Key", "text": "..." }], "takeaway": "...",
      "speaker_notes": { "opening_transition": "...", "talking_points": ["..."], "conditions_and_qa": "..." },
      "evidence": [{ "label": "Fig. 1", "section": "Sec. 3", "page": 4, "attribution": "this_paper" }]
    }
  ],
  "slides": [
    {
      "archetype": "title | section | bullets | two_column | figure_right | figure_left | figure_top | multi_figure | table | method_flow | takeaways_limitations",
      "title": "...", "subtitle": "...", "kpis": [], "bullets": [], "columns": [{ "heading": "...", "bullets": [] }],
      "figure": { "asset_id": "fig_1", "caption": "...", "asset_kind": "experimental_plot", "attribution": "this_paper" },
      "table": { "headers": ["..."], "rows": [["..."]], "highlight_rows": [1] },
      "flow_steps": [{ "title": "...", "detail": "..." }], "takeaway": "...", "speaker_notes": {}, "evidence": []
    }
  ]
}
```
*(`migrate`: use `slide_overrides` + optional `extra_slides`; set `"skip": true` to compress within `--max-slides`. `build`: fill `slides[]` with verified claims, figures, tables, structured notes, and exact `evidence` locators.)*

### Step 3 — One-Command Compile, Render, QA & Contract Self-Check
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work --out-dir /app/output --pptx-name presentation.pptx
```
*(Pass `--min-slides`, `--max-slides`, `--duration-minutes` when constrained.)*

Then verify and polish:
1. Inspect `/app/output/qa_report.json` and `/app/output/previews/slide_*.png`; resolve every hard blocker (`hard_error_count > 0`) and polish visual warnings (`logo_or_branding_occlusion`, `text_overflow_risk`, `image_aspect_distorted`).
2. If stdout prints `[CONTRACT_GAP]`, write those keys to `/app/work/extra_contract_fields.json` and re-run `run_pipeline.py`.
3. Run final self-check before finishing:
```bash
python -B /skills/weekly-skill/scripts/self_check.py --output-dir /app/output --case-json /input/case.json
```
Confirm exit code `0`, zero `null` required fields in `/app/output/result.json`, and honest `status` (`"completed"` when `render_status == "ok"` and `hard_error_count == 0`).

---

## Fallbacks & References
- **Blank template / dark header / encrypted PDF / missing LibreOffice**: Keeps master & safe bounds; auto `#FFFFFF` on dark headers; never fabricates previews or data (`partial`/`failed` + `uncertainty`).
- **Docs**: `references/adaptation_plan.schema.json`, `references/evidence_map.schema.json`, `references/template_migration_playbook.md`, `references/template_gold_standard_template.md`, `references/benchmark_and_eval_guide.md`, `references/exception_playbook.md`, `examples/`.
