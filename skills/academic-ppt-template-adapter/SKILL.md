---
name: academic-ppt-template-adapter
description: Adapt existing academic presentations (.pptx) or research papers (PDF/materials) into strict institutional or conference .pptx templates with true slide-master/layout inheritance, 4:3 <-> 16:9 reflow, logo/header/footer exclusion-zone avoidance, WCAG-checked theme color and CJK+Latin paired typography (<a:latin> + <a:ea>), aspect-ratio-locked figure/table/chart adaptation, whole-deck batch consistency, page-level evidence & gold-standard mapping, LibreOffice PDF/PNG export parity auditing, and Harbor result.json contract validation.
---

# Academic PPT Template & Format Adapter

Migrate existing `.pptx` decks (`mode: "migrate"`) or compile research papers (`mode: "build"`) onto a real target `.pptx` template with verifiable master inheritance, zero branding occlusion, 100% factual preservation, and rendered PDF/PNG export parity.

## Hard Rules (Non-Negotiable)
1. **Read Real Files First**: Inspect `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, actual template/source `.pptx`, and extracted PDF text. Never fabricate numbers, citations, or previews.
2. **True Master Inheritance**: Build strictly from `template.pptx` (demo slides removed; masters/layouts/logos/theme preserved). Never resize an old deck and call it adapted.
3. **Zero Branding Occlusion & Whole-Deck Consistency**: Respect detected corner logos, header banners, sidebars, and footer bars on EVERY slide `2..N`. Remove unused placeholders so `"Click to add text"` never survives.
4. **100% Content, Quantitative & Citation Fidelity**: Preserve all slides (unless explicitly consolidated), table cells, figures, native charts, numeric+unit claims, citations, and speaker notes. Distinguish `[Schematic]` vs `[Experimental Data]` and `[Prior Work]` vs `this_paper`.
5. **Readable Dual-Slot Typography & Contrast**: Always write both `<a:latin>` and `<a:ea>` font slots via `fc-list` metric-compatible resolution. Enforce readable floors (`body >= 12.5 pt`, `table >= 9.5 pt`) and WCAG contrast (`>= 4.5:1` body, `>= 4.2:1` headers).
6. **Zero `null` Required Contract Fields**: Inspect every required field declared in `/input/case.json`'s `output_contract` and verify zero `[CONTRACT_GAP]` warnings before finishing.
7. **Honest Early Checkpoint**: Run `run_pipeline.py` early (within turns 4–6) to save a valid `/app/output/result.json`, then iterate until `hard_error_count == 0` and visuals are clean.

---

## Fast 4-Step Execution Protocol (Harbor Runtime)

Assume `SKILL_DIR=/skills/weekly-skill`, inputs at `/input/`, scratch at `/app/work/`, deliverables at `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Forensics + Draft Plan Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` first (confirm `case_id`, exact `output_contract` fields/filenames, slide-count/time caps), then run:

```bash
python -B /skills/weekly-skill/scripts/inspect_sources_and_template.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass explicit `--template`, `--source-deck`, or `--pdf` when paths are named in `case.json`/`task.md`.)*

Check `/app/work/inspect/inspection_report.json`:
- `recommended_mode` (`migrate` vs `build`), `template` (`aspect_label`, `header_tone`, `master_branding_zones`, `insufficient_placeholders`, `font_compatibility`).
- `source_deck` (`ratio_delta`, `adaptation_gaps`, preservation baselines) and/or `papers[]` (`status`, `encrypted`, `is_likely_scanned`, `figure_table_catalog`, `*_indexed_text.txt`).

### Step 2 — Extract PDF Figures (if Paper Provided) & Refine `/app/work/adaptation_plan.json`
1. If a readable paper PDF exists, extract tagged figures/equations:
   ```bash
   python -B /skills/weekly-skill/scripts/extract_figures.py \
     --auto-from-inspect /app/work/inspect/inspection_report.json \
     --out-dir /app/work/assets --dpi 220
   ```
   *(For multi-panel figures or image equations, pass `--spec /app/work/assets_spec.json` with verified `bbox_norm` at `--dpi 260`.)*
2. Edit the emitted `/app/work/adaptation_plan.json` (tolerant shorthand supported: plain string bullets/notes/evidence, `layout`/`points`/`notes` aliases, etc.; schema in `references/adaptation_plan.schema.json`):
   - **`migrate` mode**: Keep baseline migration lossless; use `slide_overrides` (keyed by `source_slide_number`) only where needed to tighten dense text, switch archetype (`two_column`, `figure_right`, `figure_top`), attach paper `evidence`, or upgrade speaker notes.
   - **`build` mode**: Replace all `TODO:` placeholders in `slides[]` with verified claim titles, crisp bullets/tables/figures/flows, non-redundant speaker notes, and exact paper `evidence` locators.

### Step 3 — One-Command Compile, Render, 12-Point QA & Gold Standard
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --pptx-name presentation.pptx
```
*(Match `--pptx-name` to `case.json` if a specific filename is requested; pass `--min-slides`, `--max-slides`, `--duration-minutes`, and `--extra-result-fields /app/work/extra_fields.json` for any custom `output_contract` keys.)*

This produces in `/app/output/`: `presentation.pptx`, `presentation.pdf`, `previews/slide_*.png`, `migration_map.json`, `evidence_map.json/.md`, `page_gold_standard.json/.md`, `speaker_notes.md`, `qa_report.json`, and `result.json`.

### Step 4 — Closed-Loop Fix & Final Contract Self-Check
1. Inspect stdout and `/app/output/qa_report.json` (plus `/app/output/previews/slide_*.png` if image viewing is enabled):
   - Fix every **hard blocker** (`hard_error_count > 0`): `logo_or_branding_occlusion`, `header_footer_collision`, `dropped_*`, `phantom_figure_or_table_citation`, `unverified_number_or_unit`, `image_aspect_distorted`, `leftover_placeholder_prompt`, `low_text_contrast`, `exported_pdf_image_missing`, `shape_out_of_bounds`.
   - If stdout printed any `[CONTRACT_GAP]`, populate the missing custom keys in `/app/work/extra_fields.json` and re-run Step 3 with `--extra-result-fields /app/work/extra_fields.json`.
2. Run final deliverable verification before finishing:
   ```bash
   python -B /skills/weekly-skill/scripts/self_check.py \
     --output-dir /app/output --case-json /input/case.json
   ```
   Confirm exit code `0`, zero `null` required keys in `/app/output/result.json`, and honest `status` (`"completed"` when `render_status == "ok"` and `hard_error_count == 0`; `"partial"` only for missing renderer or unresolvable hard blockers).

---

## Exception Fallbacks (Quick Reference)
Full playbooks in `references/template_migration_playbook.md` and `references/exception_playbook.md`:
- **Blank-only template** (`insufficient_placeholders: true`): Keep master/logos; engine places obstacle-free safe frames automatically.
- **Dark header / dark canvas**: Engine auto-selects WCAG-safe light ink; template's own 7.5–9 pt footers are never penalized.
- **Encrypted PDF / corrupted `.pptx`**: Do NOT guess content; report honest `status: "failed"` or `"partial"` with exact error in `uncertainty`.
- **Scanned PDF** (`is_likely_scanned: true`): Use `--ocr-if-scanned --render-pages`; verify numbers against rendered pages and note OCR limits in `uncertainty`.
- **LibreOffice unavailable**: Deliver full verified `.pptx` + gold standard + QA; `verify_and_render.py` honestly emits `status: "partial"`.

## Supporting Resources
- `references/adaptation_plan.schema.json` & `references/evidence_map.schema.json` — Strict JSON Schemas.
- `references/template_migration_playbook.md` — `4:3<->16:9`, dark/light theme, CJK+Latin, exclusion zones, batch consistency.
- `references/template_gold_standard_template.md` — Reusable page-level gold standard criteria & tolerances.
- `references/exception_playbook.md` — Detailed edge-case recovery steps.
- `examples/minimal_example.md`, `minimal_adaptation_plan.json`, `minimal_result_example.json` — Illustrative walkthroughs.
