# Exception & Edge-Case Recovery Playbook

Use this decision tree whenever inputs deviate from clean digital PDFs or standard multi-layout `.pptx` templates. Never fail silently or fabricate missing facts.

---

## 1. Encrypted / Password-Protected PDF
- **Detection**: `inspection_report.json` reports `papers[].encrypted == true` and `status == "encrypted_pdf"`.
- **Action**:
  1. Do NOT attempt password cracking or infer paper claims from filenames/metadata.
  2. Check if another unencrypted text/markdown/HTML source file is provided in `/input/`. If yes, build from that verified source and explicitly note the unreadable PDF in `uncertainty`.
  3. If no readable source exists, emit `/app/output/result.json` with `status: "failed"`, clear explanation in `uncertainty`, and `change_records` documenting the inspection attempt.

## 2. Scanned / Image-Only PDF (Low Extractable Text)
- **Detection**: `papers[].is_likely_scanned == true` (average < 80 chars/page).
- **Action**:
  1. Re-run `inspect_paper_and_template.py` with `--render-pages --ocr-if-scanned`.
  2. If `tesseract` OCR succeeds (`ocr_applied == true`), cross-check critical numbers, units, table entries, and mathematical symbols against `/app/work/inspect/pdf_pages/page_*.png`.
  3. If `tesseract` is unavailable, inspect rendered page PNGs directly (if vision is supported) or report `status: "partial"` honestly.
  4. Always record an explicit entry in `result.json["uncertainty"]`: e.g. `"Source PDF was image-scanned; text extracted via Tesseract OCR and visually checked on key figures/tables."`

## 3. Equations Stored as Raster Images or Broken Math Glyphs
- **Detection**: Extracted PDF text contains garbled Unicode glyphs (`cid:`, broken Greek/integral symbols, missing superscripts/subscripts).
- **Action**:
  1. Do NOT retype broken guesses.
  2. Use `extract_figures.py` with explicit `bbox_norm` and `--dpi 260` + `asset_kind: "equation_image"` to embed the crisp original equation from the PDF.
  3. Pair the equation image with plain-language intuitive bullet points defining key variables and physical/algorithmic meaning, citing `Eq. (N) (p. X)`.

## 4. Figure Extraction Fails or Auto-Crop Clips Labels
- **Detection**: `assets_manifest.json` shows `status: "failed"`, tiny dimensions (`< 150px`), or PNG visual inspection shows clipped axis titles/legends.
- **Action**:
  1. Inspect `/app/work/inspect/pdf_pages/page_XXX.png` to locate exact visual boundaries.
  2. Write explicit normalized coordinates `bbox_norm: [x0, y0, x1, y1]` (giving 1–2% extra margin around axis ticks and legends) in `assets_spec.json` and re-run `extract_figures.py --spec assets_spec.json --dpi 240`.
  3. If a figure truly cannot be extracted (e.g., corrupted stream), allow `build_academic_deck.py`'s honest placeholder box, explain the key quantitative finding in text/table, and log the extraction failure in `result.json["uncertainty"]`.

## 5. Template Has Insufficient or Non-Standard Placeholders
- **Detection**: `inspection_report.json` reports `template.insufficient_placeholders == true` (e.g., only a `Blank` layout, or narrow decorative title areas).
- **Action**:
  1. Keep passing `--template <template.pptx>` to `build_academic_deck.py` so slide dimensions, slide masters, theme palette, logos, and footers are preserved.
  2. `build_academic_deck.py` automatically falls back to safe theme-matched bounded text frames, clears unused empty placeholders, and checks footer/slide-number zones so content never collides with branding elements.
  3. After rendering, inspect `qa_report.json` (`geometry` and `visual_render` checks) to ensure zero overlap with template header/footer graphics.

## 6. Missing Template Fonts (Cross-Machine / Linux LibreOffice Portability)
- **Detection**: `inspection_report.json` shows `font_compatibility[].substituted == true`, or `qa_report.json` flags `uninstalled_font_in_deck`.
- **Action**:
  1. Let `build_academic_deck.py` resolve fonts automatically against `fc-list` metric-compatible chains (`Calibri -> Carlito/Liberation Sans`, `Arial -> Liberation Sans`, `Times New Roman -> Liberation Serif`, `Microsoft YaHei / SimHei -> Noto Sans CJK SC / WenQuanYi Micro Hei`).
  2. Confirm `build_manifest.json["font_audit"]` shows `installed_verified: true`.
  3. Record exact font substitutions in `result.json["presentation"]["font_audit"]` and `uncertainty` (if template brand font was substituted for Linux rendering portability).

## 7. Tight Slide-Count Cap or Strict Time Limit
- **Detection**: Paper has 12+ pages / 8+ figures, but `case.json` or `task.md` caps slides (e.g., `max_slides: 8` or `5 minutes`).
- **Action**:
  1. Preserve the **mandatory 5-part spine**: Title -> Problem/Gap -> Core Method -> Headline Verified Results -> Limitations & Conclusion.
  2. Consolidate secondary ablations into a single compact comparative table or `two_figures` slide.
  3. Move non-essential hyperparameter tables, extended baselines, and implementation minutiae into speaker notes `[Conditions & Q&A]` with exact page/table references.
  4. Pass `--max-slides <N> --duration-minutes <M>` to `render_and_audit.py` to verify strict compliance.

## 8. Dense / Wide Source Tables
- **Detection**: Paper table has > 8 rows or > 7 columns.
- **Action**:
  1. Never cram 15 microscopic rows onto a slide (`< 10pt`).
  2. Select the most informative baselines (strongest prior SOTA, key ablation, and `Ours`) plus primary metrics (<= 6–7 rows, <= 5–6 columns), preserving exact verbatim numbers, units, and error bars.
  3. Explicitly note `"Key rows from Table X (p. Y); full comparison in paper"` in the subtitle/footnote and speaker notes.

## 9. Starting-Deck Edit / Adaptation Tasks
- **Detection**: Case supplies an existing draft `.pptx` (`starting_deck`) to repair or adapt.
- **Action**:
  1. Run `inspect_paper_and_template.py --starting-deck <draft.pptx> --pdf <paper.pdf>` and inspect `starting_deck_diagnostics`.
  2. Use `"mode": "edit"` in `deck_plan.json` with targeted `edit_operations` (`update_slide_text`, `update_table_cell`, `replace_or_add_figure`, `update_notes`, `add_provenance_footer`, `insert_slide`, `delete_slide`, `reorder_slides`).
  3. Keep `slides` updated in `deck_plan.json` so `evidence_map.json` reflects the final repaired slide order, and confirm `change_records` accurately logs every modification.

## 10. Office Renderer (`soffice` / `libreoffice`) Unavailable
- **Detection**: `render_and_audit.py` reports `render_status: "renderer_unavailable"`.
- **Action**:
  1. Do NOT fabricate PDF or PNG previews.
  2. Still run `render_and_audit.py` so all structural, evidence, citation, numeric, geometry, typography, and speaker-notes checks execute and populate `qa_report.json`.
  3. Set `result.json["status"] = "partial"` (handled automatically by `assemble_result_json`) and clearly document the missing renderer in `uncertainty`.
