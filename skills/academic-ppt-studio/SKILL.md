---
name: academic-ppt-studio
description: Generate and surgically edit verifiable, template-faithful, fully editable academic presentations (.pptx) from research papers (PDF), outlines/manuscripts (Markdown/TXT/LaTeX), data tables (CSV/TSV/JSON), figures, and optional .pptx templates or starting decks. Supports claim-driven slide planning, audience/language editing, KPI stat cards, dark-header/logo detection, dual-slot Latin+CJK typography, a strict chart redraw-vs-quote-original gate, non-destructive surgical editing with canonical XML + semantic master/theme preservation proofs, versioned snapshots/diff/rollback, Path B bespoke python-pptx audit/packaging, page-level gold standards, real PDF/PNG rendering with PDF font/image parity checks, and a 12-point automated QA + zero-null Harbor output_contract audit.
---

# Academic PPT Studio (`academic-ppt-studio`)

Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-studio

Generate editable academic presentations from scratch (`create`) **or** perform non-destructive surgical revisions on existing `.pptx` decks (`edit`) with page-level evidence mapping, page-level gold standards (`页级金标准`), slide-by-slide diff/rollback, real PDF/PNG previews, and zero-`null` Harbor `result.json` contracts.

---

## 1. Non-Negotiable Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, and extracted source files. Never fabricate metrics or trust labels over actual PDF/CSV content.
2. **One Slide = One Concrete Claim**: Titles must assert a takeaway (`<= 16` EN words / `<= 26` ZH chars), never generic `"Results"` or pasted paragraph walls. Use `kpis` (2–4 stat cards) and `takeaway` banners so slides stay balanced and executive.
3. **Exact Precision, Units & Citations**: Keep verbatim numbers, equivalent scientific units (`ms` vs `s`; contradictory units trigger `unit_mismatch`), error bars (`±`), and experimental conditions. Every `Fig. X` / `Table Y` / `Eq. Z` must exist in `inspection_report.json`. Never leave unfilled `TODO`/`TBD`/`Click to add text` tokens.
4. **Chart Redraw-vs-Quote Gate**:
   - Native editable OOXML charts (`chart_with_takeaways` / `insert_native_chart`) bind to verified tabular data (`data_source_id`, `data_source_ref`, or automatically inherit slide `evidence` labels).
   - Bitmaps without raw data, microscopy/photos, and schematics MUST use `redraw_policy: "quote_original_only"` (aspect-locked crop; **never fabricate curves**).
   - Never label `schematic_diagram` as experimental data; always mark `prior_work` / `adapted_from_prior_work`.
5. **Non-Destructive Surgical Editing**: Only target requested slides in `edit_operations`; untouched baseline slides stay unmodified (`master_preserved == true`, `theme_preserved == true`, `collateral_damage == false` verified via canonical XML + semantic parity) and never cause false untouched-slide blockers.
6. **Non-Redundant Speaker Notes**: Structure notes on created/edited slides as `[Transition]`, `[Talking Points]`, `[Conditions & Q&A]` (do not copy-paste slide bullets).
7. **Zero `null` Required Contract Keys & Honest Status**: Check `/input/case.json`'s `output_contract`. For any bespoke contract key, write `/app/work/extra_contract_fields.json` (auto-merged by `run_pipeline.py`) or pass `--extra-result-fields` so ZERO `[CONTRACT_GAP]` warnings remain. Report `status: "partial"` only for missing deliverables, missing renderer, or genuine hard blockers.

---

## 2. Harbor Execution Protocol (Path A Fast-Path & Path B Bespoke Escape Hatch)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs in `/input/`, scratch in `/app/work/`, deliverables in `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Inspection & Clean Skeleton
```bash
python -B /skills/weekly-skill/scripts/inspect_workspace.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton
```
Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt`, and `/app/work/inspect/draft_deck_plan.json` (in `edit` mode, `edit_operations` starts cleanly as `[]` with diagnostic hints under `_suggested_repairs_hint` so zero literal `TODO` stubs leak into untouched slides).

### Step 2 — Extract Tagged Figures & Verified Data Tables
```bash
python -B /skills/weekly-skill/scripts/extract_assets_and_data.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
For multi-panel figures or image equations (`>= 260 DPI`), inspect `pdf_pages/page_XXX.png`, write `bbox_norm` in `/app/work/assets_spec.json`, and rerun with `--spec /app/work/assets_spec.json`.

### Step 3A — Path A: Declarative Plan -> 1-Command Build/Edit Pipeline (Default)
Refine `/app/work/inspect/draft_deck_plan.json` into `/app/work/deck_plan.json` (shorthands like `slide_type`, `points`, `notes`, `ops`, `kpis`, `rewrite_slide` auto-normalize):
- **Archetypes**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart_with_takeaways`, `method_flow`, `takeaways_limitations` (dark-header/logo aware, eyebrow tags + two-tone dividers, dual-slot `<a:latin>`/`<a:ea>` fonts, optional `kpis` strip + `takeaway` bar).
- **Surgical Edit Ops**: `update_title`, `update_shape_text`, `find_replace_text`, `compress_or_rewrite_slide`, `update_table_cell`, `replace_table`, `update_chart_data`, `insert_native_chart`, `replace_or_add_figure`, `update_notes`, `add_or_update_provenance_footer`, `fix_layout_defects`, `insert_slide`, `delete_slide`, `reorder_slides` (preserves dark-header title colors & dual-slot fonts).

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --round 1
```
*(Automatically merges `/app/work/extra_contract_fields.json` if present.)*

### Step 3B — Path B: Bespoke `python-pptx` + Standalone Audit/Diff/Package Escape Hatch
When bespoke `python-pptx` edits are needed, save directly to `/app/output/presentation.pptx`, then run the full snapshot/diff, gold-standard, PDF/PNG render, PDF parity audit, QA, and zero-`null` `result.json` packager:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --pptx /app/output/presentation.pptx \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json --round 1
```

### Step 4 — Verify Deliverables & Refine Until Zero Hard Blockers
```bash
python -B /skills/weekly-skill/scripts/self_check.py \
  --out-dir /app/output --case-json /input/case.json
```
1. Inspect `/app/output/qa_report.json` (`hard_blockers`, `render.pdf_audit`, `contract_gaps`) and `/app/output/previews/slide_*.png`.
2. Fix any `hard_blocker` or `[CONTRACT_GAP]`, then re-run `run_pipeline.py --round 2`.
3. Roll back safely if an edit regresses (`version_diff.py rollback --store /app/work/versions --to-version v1_revised --out-pptx /app/output/presentation.pptx --export-history /app/output/version_history.json`).

---

## 3. Exception Quick Table & Reference Index

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never guess content; emit honest `status: "failed"` or `"partial"` with `uncertainty`. |
| **Scanned PDF / Bitmap Figure** | Use `--ocr-if-scanned`; keep `redraw_policy: "quote_original_only"` for bitmaps. |
| **Insufficient Placeholders / Missing Fonts** | Preserves master/theme/footers automatically; resolves dual-slot fonts via `fc-list`. |
| **Slide Cap / LibreOffice Unavailable** | Merge secondary slides; set `render_status: "renderer_unavailable"` and `status: "partial"`. |

- `references/deck_plan.schema.json`, `references/evidence_map.schema.json`, `references/page_gold_standard_template.md`
- `references/slide_and_editing_playbook.md`, `references/versioning_and_diff_guide.md`, `references/exception_playbook.md`
- `examples/` — Synthetic illustrative walkthroughs (explicitly non-answer examples).
