---
name: academic-ppt-template-adapter
description: "Adapt existing academic presentations (.pptx/.potx) or research papers (PDF/CSV/materials) into strict institutional or conference templates with bit-for-bit C14N slide-master and theme preservation, 4:3 <-> 16:9 reflow, logo/header/footer exclusion-zone avoidance, WCAG contrast, conditional CJK+Latin typography (<a:latin> + <a:ea>), native Okabe-Ito editable vector charts with bold bar-top labels, KPI callout strips, page-level evidence & gold-standard mapping, LibreOffice PDF/PNG export parity auditing, and Harbor result.json contract validation."
---

# Academic PPT Template & Format Adapter

- **Public Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

Adapt existing `.pptx` decks (`mode: "migrate"`) or compile research papers (`mode: "build"`) directly onto a real `.pptx`/`.potx` template — guaranteeing bit-for-bit C14N Slide Master & Theme preservation (`master_theme_preserved_c14n=true`), dark-header `#FFFFFF` titles, native Okabe-Ito editable vector charts, zero double bullets, 100% factual fidelity, and LibreOffice PDF/PNG export parity.

## Non-Negotiable Rules
1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, `pptx_inventory` in `inspection_report.json`, tabular data summaries, and extracted PDF text (`*_indexed_text.txt`). Never invent numbers, citations, or previews.
2. **True Master Inheritance (`.pptx` & `.potx` Safe)**: Always use **Mode A** (`run_pipeline.py --plan /app/work/adaptation_plan.json`) as the primary workflow so `adapt_deck_to_template.py` builds strictly from the real template (`load_presentation_safe` handles `.potx` automatically, preserves C14N Master/Theme XML, enforces dark-header `#FFFFFF` titles, conditional `<a:ea>` for CJK only so English `±` stays razor-sharp, and universal `•` bullets without `?` tofu).
3. **Calibrated Integrity**: Equivalent units (`degC`/`°C`, `ug/mL`/`μg/mL`, `mA/cm2`/`mA/cm²`, `percent`/`%`, `fold`/`x`), table header units, `95% CI`, exact derived deltas/ratios, and scientific words (`ectodomain`) verify cleanly. Only 12 true structural/factual blockers (`template_dimension_mismatch`, `uninherited_template_layout`, `phantom_figure_or_table_citation`, `unit_scale_mismatch`, `leftover_placeholder_prompt`, `flattened_slide_image`, `blank_rendered_slide`, `page_out_of_pdf_range`, `export_*_mismatch`, slide-cap breach) downgrade `status` to `"partial"`; compression/layout heuristics emit advisory warnings.
4. **Zero `null` Required Contract Fields**: Write custom `output_contract` keys to `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py`) and verify zero `[CONTRACT_GAP]` warnings.

---

## Mode A — Primary Golden Path (Use for 95%+ of Cases)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Forensics (`pptx_inventory` + Tabular Stats + Draft Skeleton)
```bash
python -B /skills/weekly-skill/scripts/inspect_sources_and_template.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass `--template`, `--source-deck`, or `--pdf` when explicitly named. If a PDF provides figures/equations, run `python -B /skills/weekly-skill/scripts/extract_figures.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220`.)*

### Step 2 — Author `/app/work/adaptation_plan.json` (Compact Inline Schema)
Refine the draft plan (shorthand `layout`, `points`, `notes`, `metrics`, string bullets/evidence/kpis supported):
```json
{
  "mode": "migrate | build",
  "source_deck": "/input/source.pptx",
  "source_pdf": "/input/paper.pdf",
  "global_options": { "footer_text": "Venue / Title", "show_slide_number": true },
  "slide_overrides": [
    {
      "source_slide_number": 2, "skip": false, "title": "...", "archetype": "bullets | chart | table",
      "kpis": [{ "value": "96.8%", "label": "Accuracy", "delta": "+8.4%" }],
      "bullets": [{ "lead": "Key", "text": "..." }],
      "chart": { "title": "Benchmark", "chart_type": "column | bar | line | pie", "categories": ["A", "B"], "series": [{ "name": "Ours", "values": [88.4, 96.8] }], "y_label": "Accuracy (%)", "value_format": "0.0" },
      "takeaway": "...", "speaker_notes": { "opening_transition": "...", "talking_points": ["..."], "conditions_and_qa": "..." },
      "evidence": [{ "label": "Fig. 1", "section": "Sec. 3", "page": 4, "attribution": "this_paper" }]
    }
  ],
  "slides": [
    {
      "archetype": "title | section | bullets | two_column | figure_right | figure_left | figure_top | multi_figure | table | chart | method_flow | takeaways_limitations",
      "title": "...", "subtitle": "...", "kpis": [], "bullets": [], "columns": [{ "heading": "...", "bullets": [] }],
      "figure": { "asset_id": "fig_1", "caption": "...", "asset_kind": "experimental_plot", "attribution": "this_paper" },
      "table": { "headers": ["..."], "rows": [["..."]], "highlight_rows": [1] },
      "chart": { "title": "...", "chart_type": "column", "categories": ["..."], "series": [{ "name": "...", "values": [1.0] }], "y_label": "...", "show_data_labels": true },
      "flow_steps": [{ "title": "...", "detail": "..." }], "takeaway": "...", "speaker_notes": {}, "evidence": []
    }
  ]
}
```
*(Use `archetype: "chart"` with native quantitative data to render crisp editable Okabe-Ito vector charts with bold bar-top values instead of static screenshots.)*

### Step 3 — Mandatory 2-Pass Visual Critique Loop & Self-Check
**Pass 1 — Compile, Render PDF/PNG & Audit**:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work --out-dir /app/output --pptx-name presentation.pptx
```
**Pass 2 — Visual Inspection & Final Polish**:
1. Inspect `/app/output/qa_report.json` (`hard_error_count`, `visual_craft_metrics.master_theme_preserved_c14n`, warnings) and visually check `/app/output/previews/slide_*.png` for text clipping, logo overlap, dense wrapping, or chart label crowding.
2. Tighten copy, adjust archetypes/KPIs, write any `[CONTRACT_GAP]` keys to `/app/work/extra_contract_fields.json`, and re-run `run_pipeline.py`.
3. Run standalone self-check before finishing:
```bash
python -B /skills/weekly-skill/scripts/self_check.py --output-dir /app/output --case-json /input/case.json
```

---

## Mode B — Secondary Fallback (ONLY for Exotic `.potx` / Multi-Master Templates)
Use Mode B **only** when a template requires direct `python-pptx` placeholder surgery across multiple custom masters not covered by Mode A:
1. Import `scripts/adapter_kit.py` (`load_presentation_safe`, `clear_demo_slides`, `clean_empty_placeholders`, `add_kpi_strip`, `add_native_vector_chart`, `add_takeaway_banner`, `AdapterProvenanceRecorder`) to edit `/app/output/presentation.pptx` without mutating Master/Theme XML, then call `rec.write_all("/app/output", "/app/work", "/app/output/presentation.pptx")`.
2. Immediately run our full C14N + 12-point QA + PDF/PNG render + `result.json` pipeline:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --pptx /app/output/presentation.pptx --template /input/<template.potx> \
  --case-json /input/case.json --inspect-report /app/work/inspect/inspection_report.json \
  --work-dir /app/work --out-dir /app/output
```
3. Complete the Pass 2 visual PNG check and `self_check.py`.

## Resources
`references/adaptation_plan.schema.json`, `references/evidence_map.schema.json`, `references/template_migration_playbook.md`, `references/template_gold_standard_template.md`, `references/benchmark_and_eval_guide.md`, `references/exception_playbook.md`, `examples/`.
