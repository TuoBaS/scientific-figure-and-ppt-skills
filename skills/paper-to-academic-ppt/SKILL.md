---
name: paper-to-academic-ppt
description: "Convert a research paper (PDF/materials) and optional .pptx/.potx template or starting deck into a claim-driven, template-faithful, fully editable academic presentation (.pptx) with page-level evidence mapping, page gold standard, non-redundant speaker notes, rendered PDF/PNG previews, C14N master/untouched-slide verification, and automated QA."
---

# Paper-to-Academic-PPT Skill

Turn research papers into publication-grade, claim-driven, natively editable `.pptx` presentations where every claim, figure, table, number, and unit traces back to exact paper pages.

## Hard Rules
1. **Read Actual Sources First**: Inspect `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, `pptx_inventory`, `tabular_data_summary`, and extracted PDF text before drafting. Never infer claims from filenames or domain labels.
2. **1 Slide = 1 Assertion Claim**: Titles state a concise analytical claim (<= 16 words / 26 CJK chars) — never pasted paragraphs or generic headings like "Results".
3. **Strict Quantitative & Visual Honesty**: Preserve exact numbers, `±` error bars, units, conditions, and `Fig. X`/`Table Y` numbering. Tag schematics `schematic_diagram`, empirical plots `experimental_plot`, and prior/adapted visuals `attribution: "prior_work"` or `"adapted_from_prior_work"`.
4. **Template & Editability Fidelity**: Keep all text, tables, native Okabe-Ito vector charts, and diagrams natively editable OOXML. Preserve `.pptx`/`.potx` masters, dark/light headers, logos, colors, and footers (verified via C14N XML check).
5. **Non-Redundant Speaker Notes**: Never repeat slide bullets verbatim; structure into `[Transition]`, `[Talking Points]`, and `[Conditions & Q&A]`.
6. **Zero `null` Required Contract Keys**: Verify `/app/output/result.json` contains `case_id`, honest `status` (`completed`/`partial`/`failed`), `sources`, `uncertainty`, `change_records`, and zero `null` required keys from `/input/case.json`.

---

## Mode A — Primary Fast Path (Use First for 95% of Cases!)

Skill root: `/skills/weekly-skill` | Inputs: `/input/` | Work: `/app/work/` | Outputs: `/app/output/`.

### Step 1 — Preflight Inspection, Inventory, Auto-Skeleton & Figure Extraction
```bash
python /skills/weekly-skill/scripts/inspect_paper_and_template.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned
python /skills/weekly-skill/scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
*(Pass explicit `--pdf`, `--template` [`.pptx` or `.potx`], or `--starting-deck` when explicitly named; refine clipped figures or image equations via `--spec /app/work/assets_spec.json` using `bbox_norm` from `pdf_pages/page_*.png`. Prefer native tables/charts over raster screenshots.)*

Read `/app/work/inspect/inspection_report.json` (`pptx_inventory`, `tabular_data_summary`, `figure_table_catalog`), `*_indexed_text.txt`, and `/app/work/inspect/draft_deck_plan.json`.

### Step 2 — Author Verified `/app/work/deck_plan.json`
Refine `draft_deck_plan.json` into `/app/work/deck_plan.json` (replace every placeholder with verified PDF/data facts).
- **Layouts**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart`/`chart_right`/`chart_left` (Okabe-Ito vector charts with bold bar-top labels), `method_flow`, `takeaways_limitations`.
- **Inline Schema Reference (`create` + `edit`)**:
```json
{
  "mode": "create",
  "slides": [{
    "slide_id": "S04", "narrative_role": "main_result", "layout": "table",
    "title": "Method Achieves 94.5% Accuracy at 4.1x Speedup",
    "kpis": [{"value": "94.5%", "label": "Top-1 Acc", "delta": "+6.3 pp vs Baseline"}],
    "table": {"headers": ["Method","Acc","Latency"], "rows": [["Ours","94.5%","3.2 ms"]], "highlight_rows": [0]},
    "chart": {"chart_type": "column", "title": "Ablation (%)", "categories": ["Full","Base"], "series": [{"name": "Acc", "values": [94.5,88.2]}]},
    "takeaway": "Dominates accuracy-latency frontier at batch=1 FP16 (Table 1, p. 3).",
    "evidence": [{"source_type": "table", "label": "Table 1", "section": "Sec. 3", "page": 3, "quote_or_value": "94.5%, 3.2 ms"}],
    "speaker_notes": {"opening_transition": "Turning to Table 1...", "talking_points": ["Highlight row 1"], "conditions_and_qa": "n=5 runs, p. 3."}
  }],
  "edit_operations": [
    {"action": "update_slide_text", "slide_number": 2, "replace_text_pairs": [{"old": "Fig. 99", "new": "Fig. 2"}], "reason": "Fix citation"},
    {"action": "update_table_cell", "slide_number": 3, "table_index": 0, "row": 2, "col": 2, "new_value": "3.2 ms", "reason": "Fix latency"},
    {"action": "update_notes", "slide_number": 2, "speaker_notes": {"opening_transition": "...", "talking_points": ["..."], "conditions_and_qa": "..."}, "reason": "Non-redundant notes"}
  ]
}
```

### Step 3 — One-Command Build, Render, QA & Mandatory 2-Pass Visual Self-Critique Loop
```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json --case-json /input/case.json \
  --input-dir /input --work-dir /app/work --out-dir /app/output
```
**Mandatory 2-Pass Visual & Audit Loop**:
1. **Pass 1 Audit**: Check stdout for `blockers=0`, `HIGH_ADVISORY` warnings (e.g. missing/redundant notes, `below_min_slides`), `[CONTRACT_GAP]`, and `visual_craft_metrics` (`master_theme_preserved_c14n`, `collateral_damage`).
2. **Pass 1 Visual Inspection**: Inspect rendered `/app/output/previews/slide_*.png` for text overflow, clipped labels, dead whitespace, or misaligned figures; resolve any `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json`.
3. **Pass 2 Polish**: Fix EVERY hard blocker and high-value visual/advisory finding in `/app/work/deck_plan.json`, then re-run Step 3 once to verify `status: "completed"`, `blockers=0`, and crisp rendered PNGs.

---

## Mode B/C — Surgical `deck_kit.py` Fallback (ONLY for Complex Existing-Deck XML Edits)
Only when a starting `.pptx` has intricate custom shapes/animations that must stay 100% untouched XML-wise, import `scripts/deck_kit.py` (`load_presentation_safe`, `surgical_update_slide_text`, `add_kpi_strip`, `add_native_vector_chart`, `add_takeaway_banner`, `set_speaker_notes`, `DeckProvenanceRecorder`), save `build_manifest.json` + `evidence_map.json` via `recorder.save_artifacts(...)`, and run:
```bash
python /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --pptx /app/output/presentation.pptx --starting-deck /input/<orig.pptx> \
  --case-json /input/case.json --input-dir /input --work-dir /app/work --out-dir /app/output
```
This verifies `master_theme_preserved_c14n=True`, `untouched_slides_preserved_pct=100%`, and `collateral_damage=False`.

---

## Exception Fallbacks (`references/exception_playbook.md`)
- **Encrypted / Scanned PDF**: Never guess encrypted content (`status: "failed"`/`"partial"` + `uncertainty`). For scanned PDFs use `--ocr-if-scanned --render-pages`.
- **Image Formulas / `.potx` / Fonts**: Crop equations `>= 260 DPI` (`equation_image`). `.potx` templates normalize automatically. Conditional `<a:ea>` keeps Latin `±` crisp while mapping CJK/Latin fonts via `fc-list`.
- **Missing LibreOffice**: Reports `render_status: "renderer_unavailable"` and `status: "partial"` honestly without faking previews.

## Repository, References & Self-Check
- Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/paper-to-academic-ppt
- Guides: `references/deck_plan.schema.json`, `references/evidence_map.schema.json`, `references/slide_blueprint_guide.md`, `references/page_outline_and_gold_template.md`, `references/benchmark_and_eval_guide.md`, `references/exception_playbook.md`
- Examples (non-official): `examples/minimal_example.md`, `examples/minimal_deck_plan.json`, `examples/minimal_result_example.json`
- Self-Check: `python /skills/weekly-skill/scripts/self_check.py`
