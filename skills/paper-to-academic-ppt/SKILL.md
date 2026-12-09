---
name: paper-to-academic-ppt
description: Convert a research paper (PDF/materials) and optional .pptx template or starting deck into a claim-driven, template-faithful, fully editable academic presentation (.pptx) with page-level evidence mapping, page gold standard, non-redundant speaker notes, rendered PDF/PNG previews, and automated QA verification. Use for paper-to-PPT creation or adapting/repairing existing academic slide decks under audience, duration, slide-count, and template constraints.
---

# Paper-to-Academic-PPT Skill

Turn research papers into publication-grade, claim-driven, natively editable `.pptx` presentations where every claim, figure, table, number, and unit traces back to exact paper pages.

## Hard Rules
1. **Read Actual Sources First**: Inspect `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, and extracted PDF text before drafting. Never infer claims from filenames or domain labels.
2. **1 Slide = 1 Concrete Claim**: Titles state a concise analytical claim (<= 16 words / 26 CJK chars) — never pasted paragraphs or vague headings like "Results".
3. **Strict Quantitative & Visual Honesty**: Preserve exact numbers, `±` error bars, units, conditions, and `Fig. X`/`Table Y` numbering. Tag schematics `schematic_diagram`, empirical plots `experimental_plot`, and prior/adapted visuals `attribution: "prior_work"` or `"adapted_from_prior_work"`.
4. **Template & Editability Fidelity**: Always build/edit via `run_pipeline.py` so every slide stays natively editable OOXML while preserving template dark/light headers, logos, colors, and footers. Support both fresh decks (`mode: "create"`) and surgical edits (`mode: "edit"`).
5. **Non-Redundant Speaker Notes**: Never copy-paste slide bullets into notes; use `[Transition]`, `[Talking Points]`, and `[Conditions & Q&A]`.
6. **Zero `null` Required Contract Keys**: Verify `/app/output/result.json` contains `case_id`, honest `status` (`completed`/`partial`/`failed`), `sources`, `uncertainty`, `change_records`, and zero `null` required keys from `/input/case.json`.

---

## 3-Step Single Golden Loop (Harbor Runtime)

Skill root: `/skills/weekly-skill` | Inputs: `/input/` | Work: `/app/work/` | Outputs: `/app/output/`.

### Step 1 — Preflight Inspection, Auto-Skeleton & Figure Extraction
```bash
python /skills/weekly-skill/scripts/inspect_paper_and_template.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned
python /skills/weekly-skill/scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
*(Pass explicit `--pdf`, `--template`, or `--starting-deck` when explicitly named; refine clipped figures or image equations with `--spec /app/work/assets_spec.json` using `bbox_norm` from `pdf_pages/page_*.png`. Prefer native PPTX tables over table screenshots.)*

Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt`, and `/app/work/inspect/draft_deck_plan.json`.

### Step 2 — Author Verified `/app/work/deck_plan.json`
Refine `draft_deck_plan.json` into `/app/work/deck_plan.json` (replace every placeholder with verified PDF facts).
- **Layouts**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart`/`chart_right`/`chart_left`, `method_flow`, `takeaways_limitations`.
- **Inline Schema Reference (`create` slide + `edit` op)**:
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
*(In `mode: "edit"`, also support `replace_or_add_figure`, `add_provenance_footer`, `insert_slide`, `delete_slide`, `reorder_slides`, and keep `slides` synced for `evidence_map.json`.)*

### Step 3 — One-Command Build, Gold Standard, Render, QA & Contract Assembly
```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json \
  --case-json /input/case.json \
  --input-dir /input --work-dir /app/work --out-dir /app/output
```
This builds `/app/output/presentation.pptx`, `evidence_map.json/.md`, `page_gold_standard.json/.md`, `speaker_notes.md`, renders `presentation.pdf` + `previews/slide_*.png`, runs 10-point QA + PDF font/image parity (`qa_report.json`), and emits `/app/output/result.json` (auto-merging `/app/work/extra_contract_fields.json` if present).

**Closed-Loop Verification**:
1. Fix every hard blocker (`phantom_figure_or_table_citation`, `unit_mismatch`, `copy_pasted_speaker_notes`, `missing_speaker_notes`, `unmapped_content_slide`, `page_out_of_pdf_range`, `exceeds_max_slides`, `leftover_placeholder_prompt`, `flattened_image_slide`, `blank_rendered_slide`).
2. If stdout prints `[CONTRACT_GAP]`, write those custom keys to `/app/work/extra_contract_fields.json` so zero required keys in `/app/output/result.json` are `null`.
3. Inspect `/app/output/previews/slide_*.png` and re-run Step 3 until clean (`status: "completed"`, `blockers=0`).

---

## Exception Fallbacks (Full Guide: `references/exception_playbook.md`)
- **Encrypted / Scanned PDF**: Never guess encrypted content (`status: "failed"`/`"partial"` + `uncertainty`). For scanned PDFs, use `--ocr-if-scanned --render-pages` and verify numbers on page PNGs.
- **Image Formulas**: Crop at `>= 260 DPI` (`asset_kind: "equation_image"`) + plain-language variable summary.
- **Missing Placeholders / Fonts**: Builder respects template dark headers & logos, falls back to safe frames, maps fonts via `fc-list` with dual `<a:latin>`/`<a:ea>` XML, and logs `font_audit`.
- **Tight Slide Cap / Missing LibreOffice**: Preserve core 5-part spine and demote secondary details to `[Conditions & Q&A]` notes. If `soffice` is absent, report `render_status: "renderer_unavailable"` and `status: "partial"` honestly.

## Repository, References & Self-Check
- Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/paper-to-academic-ppt
- Schemas & Guides: `references/deck_plan.schema.json`, `references/evidence_map.schema.json`, `references/slide_blueprint_guide.md`, `references/page_outline_and_gold_template.md`, `references/benchmark_and_eval_guide.md`, `references/exception_playbook.md`
- Illustrative Examples (non-official): `examples/minimal_example.md`, `examples/minimal_deck_plan.json`, `examples/minimal_result_example.json`
- Self-Check: `python /skills/weekly-skill/scripts/self_check.py`
