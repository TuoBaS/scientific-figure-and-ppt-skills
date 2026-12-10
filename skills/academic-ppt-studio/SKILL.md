---
name: academic-ppt-studio
description: "Generate and surgically edit verifiable, template-faithful academic presentations (.pptx/.potx) from papers (PDF), outlines (Markdown/TXT/LaTeX), data tables (CSV/TSV/JSON/XLSX), figures, and organizer templates/decks. Supports pptx_inventory, KPI cards, dark-header/logo detection, conditional CJK <a:ea>, Okabe-Ito vector charts with bar-top values, redraw-vs-quote gating, C14N master/theme-preserving edits, lean deck_kit.py, diff/rollback, 2-pass visual critique, and zero-null Harbor result.json."
---

# Academic PPT Studio (`academic-ppt-studio`)

Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-studio

Build publication-grade academic decks (`create`) or surgically revise `.pptx` decks (`edit`) from `.pptx`/`.potx` templates with evidence maps, `页级金标准`, C14N master proofs, 2-pass visual critique, and zero-`null` `result.json`.

---

## 1. Core Rules

1. **Inspect First**: Read `/input/case.json`, `/input/task.md`, `inspection_report.json` (`pptx_inventory` + `tabular_summaries`), and indexed text. Never invent numbers.
2. **One Slide = One Claim**: Titles state takeaways (`<= 16` EN words / `<= 26` ZH chars), never `"Results"` or paragraphs. Combine white `kpis` cards + `#EFF6FF` `takeaway` bars.
3. **Exact Precision & Citations**: Keep verbatim numbers, valid units (contradictions fail `unit_mismatch`), `±` bounds, and conditions. Every `Fig. X`/`Table Y`/`Eq. Z` must exist in `inspection_report.json`. No `TODO`/`TBD`/`Click to add text`.
4. **Redraw-vs-Quote Gate**: Native OOXML charts bind verified tabular data (`data_source_id`/`data_source_ref`/inherited `evidence`) in Okabe-Ito palette with bar-top values. Bitmaps without raw data, photos, and schematics MUST use `redraw_policy: "quote_original_only"` (**never fabricate curves**). Never label `schematic_diagram` as experimental data; tag `prior_work`.
5. **Non-Destructive Editing**: Target ONLY requested slides. Untouched slides stay 100% intact (`master_preserved`, `theme_preserved`, `untouched_slides_preserved_pct == 100.0`, `collateral_damage == false`) with dark-header white titles preserved.
6. **Zero `null` Contract Keys**: Save bespoke `output_contract` values to `/app/work/extra_contract_fields.json` (auto-merged by `run_pipeline.py`) until zero `[CONTRACT_GAP]` remain.

---

## 2. Mode A — Primary 3-Step Golden Loop (Default Fast Path)

Paths: `/skills/weekly-skill`, `/input/`, `/app/work/`, `/app/output/`. Always invoke `python -B`.

### Step 1 — Preflight `pptx_inventory`, Skeleton & Asset/Data Extraction
```bash
python -B /skills/weekly-skill/scripts/inspect_workspace.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton

# When PDFs have figures or CSV/TSV/JSON/XLSX data tables exist:
python -B /skills/weekly-skill/scripts/extract_assets_and_data.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
Inspect `inspection_report.json` (`pptx_inventory`, `source_ground_truth`), `*_indexed_text.txt`, `draft_deck_plan.json`, and `assets/*_manifest.json`. For multi-panel figures/equations (`>= 260 DPI`), inspect `pdf_pages/page_XXX.png`, set `bbox_norm` in `/app/work/assets_spec.json`, and rerun with `--spec`.

### Step 2 — Refine `/app/work/deck_plan.json` (`create` OR `edit`)
Edit `draft_deck_plan.json` -> `/app/work/deck_plan.json` (`.pptx`/`.potx` auto-loaded; shorthands `slide_type`, `role`, `points`, `notes`, `ops`, `rewrite_slide`, `edit_cell` normalize):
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
    "bullets": [{"lead": "Key gain", "text": "Verified 94.52 ± 0.18% recall (Table 1)."}],
    "takeaway": "<One-line executive synthesis>",
    "evidence": [{"label": "Table 1", "section": "4. Results", "page": 4, "attribution": "this_paper"}],
    "speaker_notes": {"opening_transition": "...", "talking_points": ["..."], "conditions_and_qa": ["..."]}
  }]
}
```
Compact **`edit`** pattern (target ONLY requested slides):
```json
{
  "mode": "edit", "deck_title": "<Deck Title>", "source_pdf": "/input/paper.pdf",
  "edit_operations": [
    {"op": "update_table_cell", "slide": 4, "row": 3, "col": 1, "value": "94.52%", "reason": "Match Table 1"},
    {"op": "compress_or_rewrite_slide", "slide": 2, "title": "<New Title>", "bullets": [{"lead": "Core", "text": "..."}], "reason": "Adapt audience"},
    {"op": "update_notes", "slide": 4, "speaker_notes": {"opening_transition": "...", "talking_points": ["..."]}, "reason": "Structured notes"}
  ],
  "slides": [{"slide_number": 4, "narrative_role": "main_results", "title": "<Slide 4 Title>", "evidence": [{"label": "Table 1", "page": 4, "attribution": "this_paper"}]}]
}
```

### Step 3 — Run Pipeline & Mandatory 2-Pass Visual Critique Loop
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --round 1
python -B /skills/weekly-skill/scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
- **Pass 1 -> Pass 2 Critique**: (1) Check `qa_report.json`: `hard_blockers == []`, fix `high_advisories` (notes/evidence/chart refs), verify `visual_craft_metrics` (`overlap_pair_count == 0`, `blank_slides == []`, `master_preserved == true`, `untouched_slides_preserved_pct == 100.0`). (2) Inspect `/app/output/previews/slide_*.png` for overflow, contrast, chart ticks/labels, and whitespace. (3) Close `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json`, polish, and re-run `--round 2` (or `version_diff.py rollback`).

---

## 3. Mode B/C — `deck_kit.py` (Only for Exotic `.potx` Masters or Complex Surgeries)

For bespoke custom-master `.potx` templates or targeted shape-ID surgeries beyond Mode A's 15 ops, import `scripts/deck_kit.py` (`load_presentation_safe`, `clear_sample_slides`, `add_kpi_strip`, `add_native_vector_chart`, `add_takeaway_banner`, `add_source_footer`, `set_speaker_notes`, `surgical_update_slide_text`, `DeckProvenanceRecorder`), write `rec.save(prs)` -> `/app/work/deck_kit_provenance.json`, then run:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --pptx /app/output/presentation.pptx --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --round 1
```

---

## 4. Exceptions & References

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt / Scanned PDF** | Never guess; use `--ocr-if-scanned` or emit `status: "failed"`/`"partial"` + `uncertainty`. |
| **`.potx` / Minimal Template / Fonts** | `load_presentation_safe` + C14N master preservation + `fc-list` font resolution. |
| **Slide Cap / No LibreOffice** | Merge secondary slides; report `render_status: "renderer_unavailable"` + `status: "partial"`. |

- `references/`: `deck_plan.schema.json`, `evidence_map.schema.json`, `page_gold_standard_template.md`, `benchmark_and_eval_guide.md`, `slide_and_editing_playbook.md`, `versioning_and_diff_guide.md`, `exception_playbook.md`; `examples/`: illustrative synthetic walkthroughs.
