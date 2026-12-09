---
name: academic-ppt-studio
description: Generate and surgically edit verifiable, template-faithful, editable academic presentations (.pptx) from papers (PDF), outlines (Markdown/TXT/LaTeX), data tables (CSV/TSV/JSON), figures, and .pptx templates/decks. Supports claim-driven planning, KPI cards, dark-header/logo detection, Latin+CJK typography, Okabe-Ito/Nature native charts, redraw-vs-quote figure gating, C14N XML master/theme-preserving edits, diff/rollback, page-level gold standards, PDF/PNG previews, and zero-null Harbor result.json.
---

# Academic PPT Studio (`academic-ppt-studio`)

Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-studio

Create publication-grade academic decks (`mode: "create"`) or surgically revise existing `.pptx` decks (`mode: "edit"`) with page-level evidence maps, `页级金标准`, diff/rollback, PDF/PNG previews, and zero-`null` Harbor `result.json`.

---

## 1. Core Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, and extracted text/tables. Never invent metrics or trust folder labels over files.
2. **One Slide = One Claim**: Titles state a concrete takeaway (`<= 16` EN words / `<= 26` ZH chars), never generic `"Results"` or paragraphs. Pair `kpis` (2–4 stat cards) + `takeaway` banners for executive visual balance.
3. **Exact Precision & Citations**: Preserve verbatim numbers, valid scientific units (contradictions fail `unit_mismatch`), `±` bounds, and conditions. Every `Fig. X`/`Table Y`/`Eq. Z` must exist in `inspection_report.json`. Never leave `TODO`/`TBD`/`Click to add text`.
4. **Redraw-vs-Quote Gate**: Native OOXML charts bind to verified tabular data (`data_source_id`, `data_source_ref`, or inherited slide `evidence`). Bitmaps without raw data, photos, and schematics MUST use `redraw_policy: "quote_original_only"` (aspect-locked crop; **never fabricate curves**). Never label `schematic_diagram` as experimental data; tag `prior_work`/`adapted_from_prior_work`.
5. **Non-Destructive Surgical Editing**: Target ONLY requested slides in `edit_operations`. Untouched slides stay intact (`master_preserved`/`theme_preserved == true`, `collateral_damage == false` via C14N XML) with dark-header white titles preserved.
6. **Structured Speaker Notes**: Fill `[Transition]`, `[Talking Points]`, `[Conditions & Q&A]` on created/edited slides (never copy-paste bullets).
7. **Zero `null` Contract Keys**: Save bespoke `case.json` `output_contract` values to `/app/work/extra_contract_fields.json` (auto-merged by `run_pipeline.py`) until zero `[CONTRACT_GAP]` warnings remain.

---

## 2. Three-Step Golden Loop (Harbor Runtime)

Paths: `/skills/weekly-skill`, `/input/`, `/app/work/`, `/app/output/`. Always invoke `python -B`.

### Step 1 — Preflight Inspect, Skeleton & Asset/Data Extraction
```bash
python -B /skills/weekly-skill/scripts/inspect_workspace.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton

# When PDFs have figures or CSV/JSON/Markdown tables exist:
python -B /skills/weekly-skill/scripts/extract_assets_and_data.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
Inspect `inspection_report.json`, `*_indexed_text.txt`, `draft_deck_plan.json`, and `assets/{assets,data}_manifest.json`. For multi-panel figures or equations (`>= 260 DPI`), inspect `pdf_pages/page_XXX.png`, set `bbox_norm` in `/app/work/assets_spec.json`, and rerun with `--spec`.

### Step 2 — Refine `/app/work/deck_plan.json` (`create` OR `edit`)
Edit `draft_deck_plan.json` -> `/app/work/deck_plan.json` (shorthands `slide_type`, `role`, `points`, `notes`, `ops`, `rewrite_slide`, `edit_cell` auto-normalize):
- **Layouts**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart_with_takeaways`, `method_flow`, `takeaways_limitations`.
- **15 Edit Ops**: `update_title`, `update_shape_text`, `find_replace_text`, `compress_or_rewrite_slide`, `update_table_cell`, `replace_table`, `update_chart_data`, `insert_native_chart`, `replace_or_add_figure`, `update_notes`, `add_or_update_provenance_footer`, `fix_layout_defects`, `insert_slide`, `delete_slide`, `reorder_slides`.

Compact **`create`** pattern:
```json
{
  "mode": "create", "deck_title": "<Claim Title>", "source_pdf": "/input/paper.pdf", "language": "en",
  "slides": [{
    "slide_number": 2, "narrative_role": "main_results", "layout": "chart_with_takeaways",
    "title": "<Concrete Quantitative Claim>",
    "kpis": [{"value": "94.52%", "label": "Top-50 Recall", "delta": "+3.37 pp vs Baseline"}],
    "chart": {"chart_type": "column_clustered", "data_source_id": "table1_csv", "y_axis_label": "Recall (%)"},
    "bullets": [{"lead": "Key gain", "text": "Verified metric with exact unit (Table 1)."}],
    "takeaway": "<One-line executive synthesis>",
    "evidence": [{"label": "Table 1", "section": "4. Results", "page": 4, "attribution": "this_paper"}],
    "speaker_notes": {"opening_transition": "...", "talking_points": ["..."], "conditions_and_qa": ["..."]}
  }]
}
```
Compact **`edit`** pattern (target ONLY slides requiring revision):
```json
{
  "mode": "edit", "deck_title": "<Deck Title>", "source_pdf": "/input/paper.pdf",
  "edit_operations": [
    {"op": "update_table_cell", "slide": 4, "row": 3, "col": 1, "value": "94.52%", "reason": "Match Table 1"},
    {"op": "compress_or_rewrite_slide", "slide": 2, "title": "<New Title>", "bullets": [{"lead": "Core", "text": "..."}], "reason": "Adapt audience"},
    {"op": "update_notes", "slide": 4, "speaker_notes": {"opening_transition": "...", "talking_points": ["..."]}, "reason": "Fix copy-pasted notes"}
  ],
  "slides": [{"slide_number": 4, "narrative_role": "main_results", "title": "<Slide 4 Title>", "evidence": [{"label": "Table 1", "page": 4, "attribution": "this_paper"}]}]
}
```

### Step 3 — Run 1-Command Pipeline, Verify Previews & Close Gaps
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --round 1
python -B /skills/weekly-skill/scripts/self_check.py \
  --out-dir /app/output --case-json /input/case.json
```
1. Inspect `/app/output/qa_report.json` (`hard_blockers`, `render.pdf_audit`, `contract_gaps`) and `/app/output/previews/slide_*.png`.
2. Close any `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json`, fix any `hard_blocker`, and re-run `--round 2`.
3. Roll back safely: `version_diff.py rollback --store /app/work/versions --to-version v1_revised --out-pptx /app/output/presentation.pptx --export-history /app/output/version_history.json`.

---

## 3. Exceptions & References

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never guess; emit `status: "failed"`/`"partial"` + `uncertainty`. |
| **Scanned PDF / Bitmap Figure** | Use `--ocr-if-scanned`; enforce `redraw_policy: "quote_original_only"`. |
| **Minimal Template / Missing Fonts** | Preserves master/theme/footers; resolves dual-slot fonts via `fc-list`. |
| **Slide Cap / No LibreOffice** | Merge secondary slides; emit `render_status: "renderer_unavailable"` + `status: "partial"`. |

- `references/`: `deck_plan.schema.json`, `evidence_map.schema.json`, `page_gold_standard_template.md`, `benchmark_and_eval_guide.md`, `slide_and_editing_playbook.md`, `versioning_and_diff_guide.md`, `exception_playbook.md`; `examples/`: illustrative synthetic walkthroughs.
