---
name: academic-ppt-template-adapter
description: Adapt existing academic presentations (.pptx) or research papers (PDF/materials) into strict institutional or conference .pptx templates with true slide-master/layout inheritance, 4:3 <-> 16:9 reflow, logo/header/footer exclusion-zone avoidance, WCAG-checked theme color and CJK+Latin paired typography (<a:latin> + <a:ea>), KPI callout strips, Path B surgical --audit-existing support, page-level evidence & gold-standard mapping, LibreOffice PDF/PNG export parity auditing, and Harbor result.json contract validation.
---

# Academic PPT Template & Format Adapter

- **Public Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-template-adapter

Adapt existing `.pptx` decks (`mode: "migrate"`), compile research papers (`mode: "build"`), or audit bespoke surgical OOXML edits (`--audit-existing`) onto a real target `.pptx` template with verifiable master inheritance, dark-header contrast protection, zero double bullets, 100% factual fidelity, and rendered PDF/PNG export parity.

## Hard Rules
1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, actual template/source `.pptx`, and extracted PDF text (`*_indexed_text.txt`). Never invent numbers, citations, or previews.
2. **True Master Inheritance**: Always build from `template.pptx` (demo slides removed; masters/layouts/logos/theme preserved). Dark institutional headers automatically receive `#FFFFFF` titles; native `BODY` placeholders avoid double bullets (`• ▸`).
3. **Calibrated Factual & Export Integrity**: Equivalent units (`degC`/`°C`, `ug/mL`/`μg/mL`, `mA/cm2`/`mA/cm²`, `percent`/`%`, `fold`/`x`), table header units, `95% CI`, exact derived deltas/ratios, and scientific words (`ectodomain`) are verified cleanly. Only true structural/factual blockers (`template_dimension_mismatch`, `uninherited_template_layout`, `phantom_figure_or_table_citation`, `unit_scale_mismatch`, `leftover_placeholder_prompt`, `flattened_slide_image`, `blank_rendered_slide`, `page_out_of_pdf_range`, `export_*_mismatch`, slide-cap breach) downgrade `status` to `"partial"`; compression/layout heuristics emit advisory warnings.
4. **Zero `null` Required Contract Fields**: Place custom contract keys in `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py` in both Path A & Path B) and verify zero `[CONTRACT_GAP]` warnings before finishing.

---

## Fast Execution Protocol (Harbor Runtime)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, deliverables `/app/output/`. Always run Python with `python -B`.

### Step 1 — Preflight Forensics + Draft Plan Skeleton
```bash
python -B /skills/weekly-skill/scripts/inspect_sources_and_template.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass `--template`, `--source-deck`, or `--pdf` when explicitly named. If a paper PDF exists, extract figures via `python -B /skills/weekly-skill/scripts/extract_figures.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220`.)*

### Step 2A — Path A: Declarative Migration or Paper-to-Template Build (Default)
Refine `/app/work/adaptation_plan.json` using this exact compact schema (tolerant shorthand like `layout`, `points`, `notes`, `metrics`, string bullets/evidence also supported):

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
*(Use `slide_overrides` + optional `extra_slides` in `migrate` mode; use `slides` in `build` mode.)*

Run 1 command to compile, render PDF/PNG, run 12-point QA, emit `page_gold_standard.json/.md` and Harbor `result.json`:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work --out-dir /app/output --pptx-name presentation.pptx
```

### Step 2B — Path B: Surgical OOXML Escape Hatch (`--audit-existing`)
For complex SmartArt, custom multi-chart slides, or unusual master XML requiring direct `python-pptx`/OOXML surgery on `/app/output/presentation.pptx`, run:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --pptx /app/output/presentation.pptx \
  --template /input/<template.pptx> --source-pptx /input/<orig.pptx> \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --work-dir /app/work --out-dir /app/output
```
*(In both Path A and Path B, pass `--min-slides`, `--max-slides`, `--duration-minutes`; any `/app/work/extra_contract_fields.json` is auto-merged into `result.json`.)*

### Step 3 — Visual Refinement & Final Self-Check
1. Review `/app/output/qa_report.json` and `/app/output/previews/slide_*.png`: resolve every hard blocker (`hard_error_count > 0`) and polish high-visibility layout/fidelity warnings (logo overlap, aspect distortion, contrast).
2. If stdout reports any `[CONTRACT_GAP]`, write those keys into `/app/work/extra_contract_fields.json` and re-run `run_pipeline.py`.
3. Run standalone final check before finishing:
```bash
python -B /skills/weekly-skill/scripts/self_check.py --output-dir /app/output --case-json /input/case.json
```
Confirm exit code `0`, zero `null` required contract fields, and honest `status` (`"completed"` when `render_status == "ok"` and `hard_error_count == 0`).

---

## Fallbacks & References
- **Blank template**: Preserves master/logos; places obstacle-free safe frames.
- **Encrypted PDF / corrupted `.pptx` / missing LibreOffice**: Never fabricate data or previews; report honest `failed`/`partial` + `uncertainty`.
- **Docs**: `references/adaptation_plan.schema.json`, `references/evidence_map.schema.json`, `references/template_migration_playbook.md`, `references/template_gold_standard_template.md`, `references/exception_playbook.md`, `examples/`.
