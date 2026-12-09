# Exception & Edge-Case Recovery Playbook

This playbook defines exact detection signals and honest recovery actions for every high-frequency failure mode in academic PPT generation and editing.

---

## 1. Missing Figures in Paper / Broken Asset Paths
- **Detection**: `inspection_report.papers[].figure_table_catalog` lacks an expected figure, OR `extract_assets_and_data.py` sets `status: "failed"` for an asset.
- **Recovery**:
  1. Re-run `inspect_workspace.py --render-pages` and inspect `/app/work/inspect/pdf_pages/page_XXX.png` to locate the figure manually.
  2. Supply explicit `bbox_norm: [x0, y0, x1, y1]` in `/app/work/assets_spec.json` and rerun `extract_assets_and_data.py --spec`.
  3. If the figure genuinely does not exist in the provided source files, **NEVER synthesize or hallucinate a fake plot**. Either switch the slide to a verified native table/workflow layout (`table` / `method_flow`) or let `deck_engine.py` insert an honest `[Figure Asset Unavailable]` notice and document the gap in `result.json["uncertainty"]`.

## 2. Bitmap Image Without Extractable Numeric Data (`图片为位图无法取数`)
- **Detection**: `assets_manifest.json` flags `has_raster_images_in_crop: true` and `redraw_policy: "quote_original_only"` (`redraw_reason: "bitmap_no_extractable_data"`).
- **Recovery**:
  - **DO NOT** visually eyeball bar heights or curve coordinates to build a fake native chart.
  - Embed the cropped original figure cleanly with aspect-ratio lock (`figure_right` / `figure_left` / `two_figures` / `figure_top`), attach semantic badge `[Experimental Data]` or `[Microscopy / Photo]`, quote only exact numbers stated verbatim in the paper text/caption, and record `"Bitmap figure embedded verbatim (no raw numeric table available for native redraw)"` in `uncertainty` if native redraw was requested.

## 3. Insufficient Template Placeholders (`模板槽位不足`)
- **Detection**: `inspection_report.template.insufficient_placeholders == true` (e.g., blank-only template or custom institutional master with only a title slot).
- **Recovery**:
  - `deck_engine.py` preserves the template's slide dimensions, `slideMaster`, `theme` colors, logos, and footer/slide-number placeholders, and automatically places bounded, margin-safe native editable text frames, tables, and charts inside the safe content zone (`top >= 1.24 in`, `bottom <= slide_h - 0.50 in`).

## 4. Missing System Fonts (`字体缺失`)
- **Detection**: `inspection_report.template.font_compatibility[].substituted == true` or `qa_report.warnings` reports `uninstalled_font_in_deck`.
- **Recovery**:
  - `deck_engine.py` automatically queries `fc-list` and maps unavailable fonts to metric-compatible installed equivalents (`Calibri -> Carlito / Liberation Sans`, `Arial -> Liberation Sans`, `Times New Roman -> Liberation Serif`, `Microsoft YaHei / SimHei -> Noto Sans CJK SC / WenQuanYi Micro Hei`), logging every substitution transparently in `build_manifest.json["font_audit"]`.
  - In `edit` mode on an existing deck with broken font portability, run `{"op": "fix_layout_defects", "normalize_fonts": true, "reason": "..."}` on targeted slides.

## 5. Slide Count Over Cap (`页数超限`)
- **Detection**: `inspection_report.starting_deck.diagnostics.exceeds_max_slides == true` or `qa_report.errors` reports `exceeds_max_slides`.
- **Recovery**:
  - Preserve the mandatory academic spine: **Title -> Problem/Gap -> Method -> Key Quantitative Results -> Limitations/Conclusion**.
  - Merge secondary ablations or related-work details using `two_figures` / `two_column`, move non-essential implementation details into speaker notes `[Conditions & Q&A]`, and use `delete_slide` + `reorder_slides` in `edit` mode to meet `max_slides` cleanly without truncating core evidence.

## 6. Encrypted, Corrupt, or Scanned PDFs
- **Encrypted (`papers[].encrypted == true`)**: Never guess paper contents from filenames or labels. Emit an honest `/app/output/result.json` with `status: "failed"` (or `"partial"` if valid non-PDF materials exist) and explicitly state password protection in `uncertainty`.
- **Corrupt (`status == "corrupt_or_unreadable"`)**: Report exact backend failures in `uncertainty`; fall back to any readable `.md`/`.txt`/`.csv` materials if present, otherwise emit honest `status: "failed"`.
- **Scanned Low-Text (`is_likely_scanned == true`)**: Run `inspect_workspace.py --render-pages --ocr-if-scanned`. Cross-check critical metrics and equations visually against `pdf_pages/page_XXX.png`; crop image equations at >= 260 DPI (`asset_kind: "equation_image"`); disclose OCR uncertainty in `result.json["uncertainty"]`.

## 7. LibreOffice Export Failure / Renderer Unavailable (`导出失败`)
- **Detection**: `qa_report.render.render_status` is `"renderer_unavailable"`, `"pdf_export_failed"`, or `"pdf_export_error"`.
- **Recovery**:
  - `render_and_audit.py` always isolates the LibreOffice profile (`-env:UserInstallation=file://... --norestore --nolockcheck`) to avoid lockfile collisions.
  - If LibreOffice is genuinely missing or crashes on a corrupted external object, **NEVER fabricate fake PDF/PNG previews**. Deliver the verified editable `.pptx`, `evidence_map`, `speaker_notes.md`, `deck_diff`, `version_history.json`, and `qa_report.json`, set `status: "partial"` in `result.json`, and include the exact renderer diagnostic in `uncertainty`.
