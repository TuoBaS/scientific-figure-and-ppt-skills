---
name: academic-ppt-studio
description: Generate and surgically edit verifiable, template-faithful, fully editable academic presentations (.pptx) from research papers (PDF), outlines/manuscripts (Markdown/TXT/LaTeX), data tables (CSV/TSV/JSON), figures, and optional .pptx templates or starting decks. Supports claim-driven slide planning, audience/language editing, KPI stat cards, dark-header/logo detection, dual-slot Latin+CJK typography, a strict chart redraw-vs-quote-original gate, non-destructive surgical editing with master/theme SHA-256 preservation proofs, versioned snapshots/diff/rollback, Path B bespoke python-pptx audit/packaging, page-level gold standards, real PDF/PNG rendering with PDF font/image parity checks, and a 12-point automated QA + zero-null Harbor output_contract audit.
---

# Academic PPT Studio (`academic-ppt-studio`)

Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-studio

Generate editable academic presentations from scratch (`create`) **or** perform non-destructive surgical revisions on existing `.pptx` decks (`edit`) with page-level evidence mapping, page-level gold standards (`页级金标准`), slide-by-slide diff/rollback, real PDF/PNG previews, and zero-`null` Harbor `result.json` contracts.

---

## 1. Non-Negotiable Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, and extracted source files. Never fabricate metrics or trust labels over actual PDF/CSV content.
2. **One Slide = One Concrete Claim**: Titles must assert a takeaway (`<= 16` EN words / `<= 26` ZH chars), never generic `"Results"` or pasted paragraph walls. Use `kpis` (2–4 headline stat cards) and `takeaway` banners so slides stay balanced and executive.
3. **Exact Precision, Units & Citations**: Keep verbatim numbers & significant figures (never casually round `94.52% -> 95%`), equivalent scientific units (`ms` vs `s`), error bars (`±`), and experimental conditions. Every `Fig. X` / `Table Y` / `Eq. Z` must exist in `inspection_report.json`.
4. **Chart Redraw-vs-Quote Gate**:
   - Native editable OOXML charts (`chart_with_takeaways` / `insert_native_chart`) are permitted **ONLY** with verified tabular data (`data_source_id` / `data_source_ref`).
   - Bitmaps without raw data, microscopy/photos, and schematics MUST use `redraw_policy: "quote_original_only"` (aspect-locked crop; **never fabricate curves**).
   - Never label `schematic_diagram` as experimental data; always mark `prior_work` / `adapted_from_prior_work`.
5. **Non-Destructive Edit Guarantee**: Never corrupt Slide Masters, Themes, Layouts, or untouched slides. Verify `master_preserved == true` and `collateral_damage == false` in `deck_diff.json`.
6. **Non-Redundant Speaker Notes**: Structure notes as `[Transition]`, `[Talking Points]`, `[Conditions & Q&A]` (do not copy-paste slide bullets).
7. **Zero `null` Required Contract Keys & Honest Status**: Check `/input/case.json`'s `output_contract`. Ensure every required key in `/app/output/result.json` is non-`null` (watch `[CONTRACT_GAP]` warnings and pass `--extra-result-fields` for bespoke keys). Downgrade to `status: "partial"` only for missing deliverables, missing renderer, or unresolved hard blockers.

---

## 2. Harbor Execution Protocol (Path A Fast-Path & Path B Bespoke Escape Hatch)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs in `/input/`, scratch in `/app/work/`, deliverables in `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Inspection & Pre-Wired Skeleton
```bash
python -B /skills/weekly-skill/scripts/inspect_workspace.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton
```
Read `/app/work/inspect/inspection_report.json`, `*_indexed_text.txt`, and `/app/work/inspect/draft_deck_plan.json`.

### Step 2 — Extract Tagged Figures & Verified Data Tables
```bash
python -B /skills/weekly-skill/scripts/extract_assets_and_data.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
For multi-panel figures or image equations (`>= 260 DPI`), inspect `pdf_pages/page_XXX.png`, write `bbox_norm` in `/app/work/assets_spec.json`, and rerun with `--spec /app/work/assets_spec.json`.

### Step 3A — Path A: Declarative Plan -> 1-Command Build/Edit Pipeline (Default)
Refine `/app/work/inspect/draft_deck_plan.json` into `/app/work/deck_plan.json` (shorthands like `slide_type`, `points`, `notes`, `ops`, `kpis`, `rewrite_slide` auto-normalize):
- **Archetypes**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart_with_takeaways`, `method_flow`, `takeaways_limitations` (all auto-detect dark institutional headers & corner logos, emit eyebrow tags + two-tone dividers, dual-slot `<a:latin>`/`<a:ea>` fonts, and optional `kpis` stat strip + `takeaway` bar).
- **Surgical Edit Ops**: `update_title`, `update_shape_text`, `find_replace_text`, `compress_or_rewrite_slide`, `update_table_cell`, `replace_table`, `update_chart_data`, `insert_native_chart`, `replace_or_add_figure`, `update_notes`, `add_or_update_provenance_footer`, `fix_layout_defects`, `insert_slide`, `delete_slide`, `reorder_slides`.

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --round 1
```

### Step 3B — Path B: Bespoke `python-pptx` + Standalone Audit/Diff/Package Escape Hatch
If a complex custom template or exotic slide surgery exceeds declarative ops, edit directly with `python-pptx` into `/app/output/presentation.pptx`, then run the full diff, gold-standard, PDF/PNG render, PDF font/image parity audit, QA, and zero-`null` `result.json` packager in one command:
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
1. Review `/app/output/qa_report.json` (`hard_blockers`, `render.pdf_audit`, `contract_gaps`) and inspect `/app/output/previews/slide_*.png` visually when image viewing is supported.
2. Fix any `hard_blocker` or `[CONTRACT_GAP]`, then re-run `run_pipeline.py --round 2`.
3. Roll back safely if an edit regresses:
   ```bash
   python -B /skills/weekly-skill/scripts/version_diff.py rollback \
     --store /app/work/versions --to-version v1_revised \
     --out-pptx /app/output/presentation.pptx --reason "Revert regressed edit" \
     --export-history /app/output/version_history.json
   ```

---

## 3. Exception Quick Table & Reference Index

| Exception | Action (`references/exception_playbook.md`) |
|---|---|
| **Encrypted / Corrupt PDF** | Never guess content; emit honest `status: "failed"` or `"partial"` with `uncertainty`. |
| **Scanned PDF / Bitmap Figure** | Use `--ocr-if-scanned`; keep `redraw_policy: "quote_original_only"` for bitmaps (no fake curves). |
| **Insufficient Placeholders / Missing Fonts** | Preserves master/theme/footers automatically; resolves dual-slot fonts via `fc-list`. |
| **Slide Cap / LibreOffice Unavailable** | Merge secondary slides; set `render_status: "renderer_unavailable"` and `status: "partial"` honestly. |

- `references/deck_plan.schema.json`, `references/evidence_map.schema.json`, `references/page_gold_standard_template.md`
- `references/slide_and_editing_playbook.md`, `references/versioning_and_diff_guide.md`, `references/exception_playbook.md`
- `examples/` — Synthetic illustrative walkthroughs (explicitly non-answer examples).
