---
name: academic-ppt-studio
description: Generate and surgically edit verifiable, template-faithful, fully editable academic presentations (.pptx) from research papers (PDF), outlines/manuscripts (Markdown/TXT/LaTeX), data tables (CSV/TSV/JSON), figures, and optional .pptx templates or starting decks. Supports claim-driven slide planning, audience/language editing, a strict chart redraw-vs-quote-original gate, non-destructive surgical editing with master/theme SHA-256 preservation proofs, versioned snapshots/diff/rollback, page-level gold standards, real PDF/PNG rendering, and a 12-point automated QA + Harbor output_contract audit.
---

# Academic PPT Studio (`academic-ppt-studio`)

Generate editable academic presentations from scratch (`create`) **or** perform non-destructive surgical revisions on existing `.pptx` decks (`edit`) with page-level evidence mapping, page-level gold standards (`页级金标准`), slide-by-slide diff/rollback, real PDF/PNG previews, and zero-`null` Harbor `result.json` contracts.

---

## 1. Non-Negotiable Rules

1. **Read Actual Inputs First**: Always inspect `/input/case.json`, `/input/task.md`, and extracted source files. Never fabricate metrics or trust domain labels over actual PDF/CSV content.
2. **One Slide = One Concrete Claim**: Titles must assert a takeaway (`<= 16` EN words / `<= 26` ZH chars), never generic `"Results"` or pasted paragraph walls.
3. **Exact Precision, Units & Citations**: Keep verbatim numbers & significant figures (never round `94.52% -> 95%`), whole-word units (`ms` vs `s`), error bars (`±`), and experimental conditions. Every `Fig. X` / `Table Y` / `Eq. Z` must exist in `inspection_report.json`.
4. **Chart Redraw-vs-Quote Gate**:
   - Native editable OOXML charts (`chart_with_takeaways` / `insert_native_chart`) are permitted **ONLY** with verified tabular data (`data_source_id` / `data_source_ref`).
   - Bitmaps without raw numeric tables, microscopy/photos, and schematics MUST use `redraw_policy: "quote_original_only"` (aspect-locked original crop; **never fabricate curves**).
   - Never label a `schematic_diagram` as experimental data; always mark `prior_work` / `adapted_from_prior_work`.
5. **Non-Destructive Edit Guarantee**: Never corrupt Slide Masters, Themes, Layouts, or untouched slides. Verify `master_preserved == true` and `collateral_damage == false` in `deck_diff.json`.
6. **Non-Redundant Speaker Notes**: Structure notes as `[Transition]`, `[Talking Points]`, `[Conditions & Q&A]` (do not copy-paste slide bullets).
7. **Zero `null` Required Contract Keys & Honest Status**: Check `/input/case.json`'s `output_contract`. Ensure **every** required key in `/app/output/result.json` is non-`null` (watch `[CONTRACT_GAP]` warnings and pass `--extra-result-fields` when custom keys exist). Only report `status: "partial"` or `"failed"` for genuinely missing/corrupt deliverables, missing renderer, or unresolved hard factual/structural blockers.

---

## 2. Fast-Path 3-Command Harbor Execution Protocol

Assume `SKILL_DIR=/skills/weekly-skill`, inputs in `/input/`, scratch in `/app/work/`, deliverables in `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Inspection & Pre-Wired Skeleton (1 command)
```bash
python -B /skills/weekly-skill/scripts/inspect_workspace.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --render-pages --ocr-if-scanned --emit-skeleton
```
Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt`, and `/app/work/inspect/draft_deck_plan.json`:
- Check `recommended_mode` (`create` vs `edit`), `constraints` (`min_slides`, `max_slides`, `duration_minutes`, `audience`, `language`), `papers[].status` (`encrypted`/`is_likely_scanned`), `source_ground_truth`, and `starting_deck.diagnostics`.

### Step 2 — Extract Tagged Figures & Verified Data Tables (1 command)
```bash
python -B /skills/weekly-skill/scripts/extract_assets_and_data.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
- Review `/app/work/assets/assets_manifest.json` (respect `redraw_policy`) and `/app/work/assets/data_manifest.json`.
- For multi-panel figures or image-based equations (`>= 260 DPI`), inspect `/app/work/inspect/pdf_pages/page_XXX.png`, supply exact `bbox_norm` in `/app/work/assets_spec.json`, and rerun with `--spec /app/work/assets_spec.json`.

### Step 3 — Edit Skeleton & Run 1-Command End-to-End Pipeline (1 command)
Refine `/app/work/inspect/draft_deck_plan.json` into `/app/work/deck_plan.json` (tolerant shorthand keys like `slide_type`, `points`, `notes`, `ops`, `rewrite_slide` are auto-normalized):
- **Create mode archetypes**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart_with_takeaways`, `method_flow`, `takeaways_limitations`.
- **Edit mode surgical ops**: `update_title`, `update_shape_text`, `find_replace_text`, `compress_or_rewrite_slide`, `update_table_cell`, `replace_table`, `update_chart_data`, `insert_native_chart`, `replace_or_add_figure`, `update_notes`, `add_or_update_provenance_footer`, `fix_layout_defects`, `insert_slide`, `delete_slide`, `reorder_slides`.

Run the unified orchestrator (builds/edits `.pptx`, emits `evidence_map.json/.md` + `page_gold_standard.json/.md` + `speaker_notes.md`, snapshots versions & computes `deck_diff.json/.md`, exports `.pdf` + `previews/slide_*.png`, runs 12-point QA, and writes `/app/output/result.json`):

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json \
  --round 1
```
*(Match `--pptx-name` to any custom filename requested in `case.json`; pass `--extra-result-fields /app/work/extra_fields.json` if `case.json` declares bespoke `output_contract` fields.)*

### Step 4 — Verify Deliverables & Refine Until Zero Hard Blockers
Run the standalone deliverable & contract verifier:
```bash
python -B /skills/weekly-skill/scripts/self_check.py \
  --out-dir /app/output \
  --case-json /input/case.json
```
1. Inspect `/app/output/qa_report.json` (`hard_blockers`, `warnings`, `contract_gaps`) and visually check `/app/output/previews/slide_*.png` when image viewing is available.
2. Fix every `hard_blocker` (phantom citations, casual rounding, unit mismatch, unbacked charts, leftover placeholder prompts, missing/copy-pasted notes, unmapped slides, collateral edits) and any `[CONTRACT_GAP]`, then re-run `run_pipeline.py --round 2`.
3. If an experimental revision regresses, roll back cleanly with byte-level SHA-256 verification:
   ```bash
   python -B /skills/weekly-skill/scripts/version_diff.py rollback \
     --store /app/work/versions --to-version v1_revised \
     --out-pptx /app/output/presentation.pptx \
     --reason "Revert regressed edit" --export-history /app/output/version_history.json
   ```

---

## 3. Exception Handling Quick Table

| Exception | Action (See `references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never guess content; emit honest `status: "failed"` or `"partial"` with reason in `uncertainty`. |
| **Scanned PDF** | Use `--render-pages --ocr-if-scanned`; verify key numbers visually; note OCR uncertainty. |
| **Bitmap Without Raw Data** | Keep `redraw_policy: "quote_original_only"`; embed aspect-locked crop (never invent curves). |
| **Missing Figure Asset** | Re-crop with explicit `bbox_norm`; if absent in source, keep honest placeholder + log in `uncertainty`. |
| **Insufficient Placeholders** | Preserves template master/theme/footers automatically and uses safe bounded frames. |
| **Missing Fonts / Slide Over Cap** | Auto-maps via `fc-list` (`font_audit`); merge secondary slides (`two_figures`/`two_column`) and move details to notes. |
| **LibreOffice Unavailable** | Deliver verified `.pptx` + maps + QA; set `render_status: "renderer_unavailable"` and `status: "partial"` honestly. |

---

## 4. Reference & Example Index

- `references/deck_plan.schema.json` & `references/evidence_map.schema.json` — Formal JSON Schemas.
- `references/slide_and_editing_playbook.md` — Duration blueprints, audience/language matrix, Redraw-vs-Quote Gate.
- `references/versioning_and_diff_guide.md` — Multi-round snapshot, slide-ID diff & rollback protocol.
- `references/page_gold_standard_template.md` — Reusable page-level gold standard (`页级金标准`) specification.
- `references/exception_playbook.md` — Detailed recovery steps for edge cases.
- `examples/` — Synthetic illustrative walkthroughs (explicitly non-answer examples).
