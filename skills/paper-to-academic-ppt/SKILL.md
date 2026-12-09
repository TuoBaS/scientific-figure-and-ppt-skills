---
name: paper-to-academic-ppt
description: Convert a research paper (PDF/materials) and optional .pptx template or starting deck into a claim-driven, template-faithful, fully editable academic presentation (.pptx) with page-level evidence mapping, page gold standard, non-redundant speaker notes, rendered PDF/PNG previews, and automated QA verification. Use for paper-to-PPT creation or adapting/repairing existing academic slide decks under audience, duration, slide-count, and template constraints.
---

# Paper-to-Academic-PPT Skill

Turn research papers into publication-grade, claim-driven, natively editable `.pptx` presentations where every claim, figure, table, number, and unit traces back to exact paper pages.

## Hard Rules (Non-Negotiable)
1. **Read Actual Source Files First**: Always read `/input/case.json`, `/input/task.md`, `environment/resources.yaml` (if present), and extracted PDF text. Never infer scientific content from folder names or domain labels.
2. **1 Slide = 1 Concrete Claim**: Titles must state an analytical claim (<= 16 words / 26 CJK chars), never raw paragraph dumps or vague headings like "Results".
3. **Zero Fabricated Data or Citations**: Preserve exact numbers, `±` error bars, units, experimental conditions, and `Fig. X`/`Table Y` numbering. Tag schematics as `schematic_diagram`, empirical plots as `experimental_plot`, and prior/adapted visuals with `attribution: "prior_work"` or `"adapted_from_prior_work"`.
4. **Template & Editability Fidelity**: Keep all text, tables, charts, and flow diagrams natively editable OOXML. Preserve template masters, dark/light headers, logos, colors, and footers. Support both fresh builds (`mode: "create"`) and surgical repairs of an existing deck (`mode: "edit"`).
5. **Non-Redundant Speaker Notes**: Never repeat slide bullets verbatim; structure notes into `[Transition]`, `[Talking Points]`, and `[Conditions & Q&A]`.
6. **Zero `null` Required Contract Keys**: Before finishing, verify `/app/output/result.json` has `case_id`, honest `status` (`completed` / `partial` / `failed`), `sources`, `uncertainty`, `change_records`, and **zero `null` required keys** from `/input/case.json`'s `output_contract`.

---

## Fast 3-Step Execution Loop (Harbor Runtime)

Skill root: `SKILL_DIR=/skills/weekly-skill` | Inputs: `/input/` | Workspace: `/app/work/` | Final outputs: `/app/output/`.

### Step 1 — Preflight Inspection, Auto-Skeleton & Figure Extraction
Read `/input/case.json` and `/input/task.md`, then run:

```bash
python /skills/weekly-skill/scripts/inspect_paper_and_template.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --render-pages --ocr-if-scanned
```
*(Pass explicit `--pdf`, `--template`, or `--starting-deck` if named explicitly in `case.json`/`task.md`.)*

This produces:
- `/app/work/inspect/inspection_report.json` (PDF status, sections, ground-truth `figure_table_catalog`, template layouts/fonts, and `starting_deck_diagnostics`)
- `/app/work/inspect/*_indexed_text.txt` (page-indexed full text)
- `/app/work/inspect/draft_deck_plan.json` (pre-scaffolded skeleton with `case_id`, `constraints`, `available_assets_hint`, and slide/edit slots!)

Extract tagged high-DPI figures:
```bash
python /skills/weekly-skill/scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220
```
*(If an auto-crop clips axis labels or an equation is image-only, pass explicit `bbox_norm` via `--spec /app/work/assets_spec.json` after checking `/app/work/inspect/pdf_pages/page_*.png`. Prefer native PPTX tables over raster table screenshots.)*

### Step 2 — Author Verified `/app/work/deck_plan.json`
Start from `/app/work/inspect/draft_deck_plan.json`, replacing every `TODO` with verified claims, exact metrics/units, evidence locators, and non-redundant speaker notes (see `references/deck_plan.schema.json` & `references/slide_blueprint_guide.md`).

- **Available Layout Archetypes**: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `chart`/`chart_right`/`chart_left` (native OOXML bar/column/line charts), `method_flow` (3–5 editable cards+arrows), `takeaways_limitations`.
- **Visual Polish Knobs**: Add `"kpis": [{"value": "94.5%", "label": "Top-1 Acc", "delta": "+6.3 pp"}]` (2–4 stat cards) and/or `"takeaway": "..."` bottom synthesis bar on key slides to avoid sparse dead space.
- **Edit Mode (`"mode": "edit"`)**: When adapting a `starting_deck`, fill `edit_operations` (`update_slide_text`, `update_table_cell`, `replace_or_add_figure`, `update_notes`, `add_provenance_footer`, `insert_slide`, `delete_slide`, `reorder_slides`) AND keep `slides` updated for `evidence_map.json` and `page_gold_standard.json`.
- **Custom Contract Fields**: If `/input/case.json`'s `output_contract` declares bespoke keys not covered by standard aliases, write them to `/app/work/extra_contract_fields.json` (auto-merged by Step 3).

### Step 3 — One-Command Build, Gold Standard, Render, QA & Contract Assembly
**Path A (Default — declarative `deck_plan.json`):**
```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/deck_plan.json \
  --case-json /input/case.json \
  --input-dir /input --work-dir /app/work --out-dir /app/output
```
**Path B (Escape Hatch — bespoke/direct `python-pptx` deck):** If a case requires custom direct `python-pptx` edits beyond declarative JSON, edit `/app/output/presentation.pptx` directly and run:
```bash
python /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --pptx /app/output/presentation.pptx \
  --case-json /input/case.json --input-dir /input --work-dir /app/work --out-dir /app/output
```
Both paths export `presentation.pdf` + `previews/slide_*.png`, run 10-point QA + PDF font/image parity (`qa_report.json`), generate `page_gold_standard.json/.md` + `evidence_map.json/.md` + `speaker_notes.md`, and assemble `/app/output/result.json`.

**Closed-Loop Repair**:
1. Fix every hard blocker (`phantom_figure_or_table_citation`, `unit_mismatch`, `copy_pasted_speaker_notes`, `missing_speaker_notes`, `unmapped_content_slide`, `page_out_of_pdf_range`, `exceeds_max_slides`, `leftover_placeholder_prompt`, `flattened_image_slide`, `blank_rendered_slide`).
2. If stdout flags `[CONTRACT_GAP]`, write missing keys to `/app/work/extra_contract_fields.json` so zero required keys in `/app/output/result.json` are `null`.
3. Inspect `/app/output/previews/slide_*.png` and re-run Step 3 until clean (`status: "completed"`, `blockers=0`).

---

## Exception Playbook (Summary — Details in `references/exception_playbook.md`)
- **Encrypted PDF** (`encrypted == true`): Do NOT guess content; emit honest `status: "failed"`/`"partial"` + `uncertainty`.
- **Scanned PDF** (`is_likely_scanned == true`): Use `--render-pages --ocr-if-scanned`, cross-check key metrics on page PNGs, log OCR uncertainty.
- **Image Formulas**: Crop at `>= 260 DPI` with `asset_kind: "equation_image"` + plain-language variable guide.
- **Insufficient Template Placeholders / Dark Banner / Logos**: Builder automatically respects template dark headers, corner logo exclusion zones, and falls back to safe theme-matched frames.
- **Missing Fonts**: Builder maps via `fc-list` to metric-compatible Linux fonts (`Carlito`, `Liberation Sans`, `Noto Sans CJK SC`) with dual `<a:latin>`/`<a:ea>` XML and logs `font_audit`.
- **Tight Slide Cap**: Keep mandatory 5-part spine (Title -> Motivation/Gap -> Method -> Headline Results -> Limitations/Conclusion); move extra details into `[Conditions & Q&A]` notes.
- **LibreOffice Unavailable**: `run_pipeline.py` honestly records `render_status: "renderer_unavailable"` and `status: "partial"` without fabricating previews.

## References, Repository & Self-Check
- Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/paper-to-academic-ppt
- Schemas & Guides: `references/deck_plan.schema.json`, `references/evidence_map.schema.json`, `references/slide_blueprint_guide.md`, `references/page_outline_and_gold_template.md`, `references/exception_playbook.md`
- Illustrative Examples (non-official): `examples/minimal_example.md`, `examples/minimal_deck_plan.json`, `examples/minimal_result_example.json`
- Smoke Self-Check: `python /skills/weekly-skill/scripts/self_check.py`
