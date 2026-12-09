# Exception & Failure Recovery Playbook

How to detect, handle, and honestly report edge cases during template adaptation without fabricating content or silently producing broken slides.

---

## 1. Template Only Contains Blank / Minimal Layouts (`insufficient_placeholders == true`)
- **Detection**: `inspection_report.json["template"]["insufficient_placeholders"] == true` (e.g., template has only a `Blank` layout or lacks `TITLE`/`BODY` placeholders).
- **Recovery**:
  - Do NOT abandon the target template! Keep `template.pptx` as the base `Presentation` so its slide dimensions, master background, theme XML, logos, and branding strips remain genuinely inherited.
  - `adapt_deck_to_template.py` automatically falls back to obstacle-free native textboxes positioned at `title_box_in` and `safe_content_box_in`, keeping batch-consistent title alignment, footers, and slide numbers across all slides.

## 2. Corrupted / Unreadable Input `.pptx`
- **Detection**: `inspection_report.json["source_deck"]["status"] == "corrupted"` or `template.status == "corrupted"`.
- **Recovery**:
  - Never invent slide content from filenames.
  - If `source_deck` is corrupted but a readable source paper PDF exists, explain the source-deck failure in `uncertainty` and check if `task.md` permits switching to `build` mode from the paper PDF.
  - If the required input file itself is unreadable with no fallback source, emit `result.json` with `status: "failed"`, exact error message in `uncertainty`, and zero fabricated deliverables.

## 3. Encrypted or Password-Protected Source PDF
- **Detection**: `inspection_report.json["papers"][i]["encrypted"] == true`.
- **Recovery**:
  - Do NOT guess scientific results or extrapolate from titles/labels.
  - Emit `status: "failed"` (or `"partial"` if migrating an unencrypted source `.pptx` that does not depend on the PDF) and record password protection transparently in `uncertainty`.

## 4. Scanned / Image-Only PDF (`is_likely_scanned == true`)
- **Detection**: Average extracted text `< 65 chars/page` with `page_count > 0`.
- **Recovery**:
  - Re-run `inspect_sources_and_template.py --render-pages --ocr-if-scanned`.
  - Verify critical numbers, decimal precision, units, and equations visually against `/app/work/inspect/pdf_pages/*/page_*.png`.
  - For complex equations or unreadable tables, extract tight high-DPI crops (`>= 260 DPI`, `asset_kind: "equation_image"`) via `extract_figures.py --spec`.
  - Record OCR usage and any low-confidence strings in `result.json["uncertainty"]`.

## 5. Missing System Fonts & LibreOffice Export Font Substitution
- **Detection**:
  - Preflight: `template.font_compatibility[].substituted == true` or `source_deck.consistency_audit.uninstalled_source_fonts` non-empty.
  - Post-render: `qa_report.json["pdf_export_audit"]["unmatched_pptx_fonts"]` non-empty.
- **Recovery**:
  - Let `adapt_deck_to_template.py` map missing fonts to `fc-list` metric-compatible families (`Calibri -> Carlito/Liberation Sans`, `Times New Roman -> Liberation Serif`, `Microsoft YaHei -> Noto Sans CJK SC/WenQuanYi Micro Hei`).
  - Always set both `<a:latin>` and `<a:ea>` XML slots for CJK/bilingual decks.
  - Log exact substitutions in `adaptation_manifest.json["font_audit"]` and `result.json["render_record"]`.

## 6. Dense Text Overflow or Oversized Table After `16:9 -> 4:3` Migration
- **Detection**: `adapt_deck_to_template.py` emits `overflow_warning` or `verify_and_render.py` flags `text_overflow_risk` / `microscopic_font`.
- **Recovery**:
  - Never compress body font below `12.5 pt` or table font below `9.5 pt`.
  - First tighten verbose phrasing in `slide_overrides` while keeping every quantitative claim and unit intact.
  - If still dense and within `max_slides`, split the slide cleanly into Part 1 + Part 2 using `slide_overrides` + `extra_slides`, preserving source provenance on both slides.

## 7. Cropped or Stretched Source Images / Export PDF Image Loss
- **Detection**: Source audit flags `distorted_images > 0`, or post-render audit flags `image_aspect_distorted` / `exported_pdf_image_missing`.
- **Recovery**:
  - `adapt_deck_to_template.py` bakes OOXML crops into clean RGB PNG blobs via Pillow and places every image via `fit_rect_preserve_aspect` (locking natural aspect ratio with `0.0%` distortion).
  - If an exotic image format (e.g., EMF/WMF/CMYK TIFF) vanishes in LibreOffice PDF export (`exported_pdf_image_missing`), convert it to standard RGB PNG and re-inject via `slide_overrides[].figures`.

## 8. Unsupported Native Chart Type During Migration
- **Detection**: `adaptation_manifest.json` records `table_fallback_from_chart`.
- **Recovery**:
  - Standard Column, Bar, Line, and Pie charts are recreated as native editable target-themed charts.
  - Exotic charts (e.g., 3D surface, stock, combo secondary-axis) automatically degrade into a lossless native editable table preserving 100% of numeric series and categories, with an explicit `change_record` and `uncertainty` note.

## 9. LibreOffice (`soffice`) Unavailable in Execution Environment
- **Detection**: `qa_report.json["render"]["render_status"] == "renderer_unavailable"`.
- **Recovery**:
  - Never fabricate a dummy PDF or fake PNGs.
  - Deliver the complete verified editable `.pptx`, `migration_map.json`, `evidence_map.json/.md`, `speaker_notes.md`, and structural `qa_report.json`.
  - `verify_and_render.py` automatically sets `result.json["status"] = "partial"` and records the missing renderer honestly in `uncertainty`.
