# Exception, Edge-Case & Graceful Fallback Playbook

When real academic inputs or runtime environments are imperfect, **never fabricate scientific facts, never silently hide omissions, and never crash with an unhandled traceback**. Follow these exact detection and recovery protocols.

---

## 1. Source Material Exceptions

| Exception | Detection Signal | Required Action |
|---|---|---|
| **Encrypted / Password-Protected PDF** | `inspection_report.papers[].encrypted == true` | Stop guessing content immediately. Do NOT infer claims from filenames or folder labels. Emit honest `status: "failed"` (or `"partial"` if other readable materials exist) in `/app/output/result.json` explaining encryption in `uncertainty`. |
| **Corrupted / Unreadable File** | `inspection_report.papers[].status == "error"` | Log exact file and error in `uncertainty`. If complementary readable sources (`.md`/`.txt`/`.pptx`) exist, build strictly from verified readable sources and mark `status: "partial"`. |
| **Scanned / Image-Only PDF** | `is_likely_scanned == true` (`avg_chars_per_page < 120`) | Re-run `inspect_materials.py` with `--render-pages --ocr-if-scanned`. Cross-check critical numbers/units visually against `pdf_pages/page_*.png`. Log `"OCR-extracted text; verify dense numerical tables visually"` in `uncertainty`. |
| **Non-PDF Source Inputs (`.md`, `.txt`, `.json`, `.pptx`)** | No `.pdf` in `/input`, only notes/drafts/existing deck | `inspect_materials.py` automatically indexes Markdown headings, plain-text paragraphs, numeric+unit claims, citations, and existing `.pptx` slides into the exact same canonical inventory! Map `evidence[].page` to line/section/slide index (e.g., `"line 42"` or `"slide 3"`). |
| **Missing Figures / No Visual Assets** | Paper has no extractable figures or figure resolution is too low (`< 240 px` wide) | Do NOT fabricate fake plots. Use native editable `method_flow`, `table`, `two_column`, or `takeaways_limitations` layouts instead, and log missing/low-res visuals honestly in `uncertainty`. |
| **Broken / Garbled Formulas** | Extracted math text has mojibake or missing Greek/subscript glyphs | Crop the equation tightly from the PDF page at `>= 260 DPI` via `extract_figures.py` (`asset_kind: "equation_image"`), embed aspect-ratio-locked, and explain the intuition in plain language in bullets & speaker notes. |

---

## 2. Audience, Duration & Constraint Exceptions

| Exception | Detection Signal | Required Action |
|---|---|---|
| **Missing Audience or Duration in Input** | `case.json` / `task.md` omits explicit audience or time budget | Infer the safest conservative default (`audience_type: "specialist_peers"`, `main_talk_minutes: 10`, `max_main_slides: 8`), state the assumption explicitly in `goal_contract`, `talk_organization.md`, and `result.json["uncertainty"]`. |
| **Contradictory Constraints (e.g. 2 min with 12 slides, or 30 min with max 3 slides)** | `main_talk_minutes * 60 / max_main_slides < 20s` OR `> 300s` | Flag `constraint_contradiction` in `plan_validation.json` and `result.json["uncertainty"]`. Strictly honor the explicit hard slide cap AND keep spoken script within the strict time cap by tightening spoken cues (for short time) or expanding structured Q&A/discussion cues (for long time). |
| **Ultra-Tight Duration (`<= 3 min`) or Slide Cap (`<= 4 slides`)** | `main_talk_minutes <= 3` or `max_main_slides <= 4` | Collapse to the **Minimal High-Impact Spine** (`Title/Hook -> Problem+Method -> Headline Quantitative Proof -> Takeaway+Scope`). Move ALL ablations, baseline breakdowns, and derivations to `move_to_backup` (recorded in `triage_log` + `qa_prep.md`, and placed in backup slides only if `max_total_slides` permits). |
| **Overloaded Starting Deck (`mode: "edit"`)** | `starting_deck_diagnostics` shows `slide_count > max_main_slides`, pacing overrun, phantom citations, numeric drift, or copy-pasted notes | Execute surgical `edit_operations`: delete or move non-core detail slides to backup, rewrite generic headings to single claims, fix every numeric/citation error against the verified source inventory, replace copy-pasted notes with timed structured scripts, and record every change in `change_records`. |

---

## 3. Template, Font & Rendering Exceptions

| Exception | Detection Signal | Required Action |
|---|---|---|
| **Template Lacks Content Placeholders** | `template.insufficient_placeholders == true` | `build_talk_deliverables.py` preserves template masters, slide dimensions, theme colors, logos, and footers, and renders safe margin-bounded editable frames automatically. |
| **Missing Template Fonts on Linux/LibreOffice** | `font_compatibility[].substituted == true` | Automatically substitute metric-compatible installed fonts via `fc-list` (`Calibri -> Carlito/Liberation Sans`, `Microsoft YaHei -> Noto Sans CJK SC`, `Times New Roman -> Liberation Serif`) and record every mapping in `font_audit`. |
| **LibreOffice (`soffice`) Unavailable or Export Timeout** | `render_status == "renderer_unavailable"` or `"render_failed"` | Deliver ALL editable artifacts (`.pptx`, `talk_organization.md`, `speaker_script.md`, `qa_prep.md`, `evidence_map.json/.md`, `qa_report.json`). Set `result.json["status"] = "partial"` (never fake PDF/PNG previews!) and explain the renderer limitation honestly in `uncertainty`. |
| **Approaching Budget Cap (64 turns / 900s)** | Elapsed > 650s or > 48 model turns | Always write an honest, contract-valid checkpoint to `/app/output/result.json` immediately after the first build+audit pass (Step 4), then iterate cleanly within remaining budget. |
