# Paper-to-Academic-PPT Skill (`ppt-c7b80f0d`)

**Author**: 咕咕嘎嘎  
**Challenge**: Bohrium Playground — 论文转学术 PPT（学术汇报：组织页面，也保留证据映射）  
**Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/paper-to-academic-ppt

---

## 1. Overview

`paper-to-academic-ppt` is a reusable Agent Skill and deterministic Python CLI toolchain that transforms a research paper (PDF/materials) plus an optional `.pptx` template or starting deck into:

1. **Claim-Driven, Editable Academic Presentation (`.pptx`)** — built natively on top of the target template's masters, layouts, color scheme, and footers (or surgically repairing an existing starting deck in `edit` mode).
2. **Page-Level Evidence Map & Gold Standard (`evidence_map.json/.md`, `page_gold_standard.json/.md`)** — linking every slide's claim, quantitative metrics, units, conditions, and visuals back to exact paper pages, sections, figures, and tables with per-slide verification status.
3. **Non-Redundant Presenter Speaker Notes** — embedded in `.pptx` `notes_slide` and exported as `speaker_notes.md`, separated into `[Transition]`, `[Talking Points]`, and `[Conditions & Q&A]`.
4. **Rendered Previews & 10-Point QA Audit (`presentation.pdf`, `previews/slide_*.png`, `qa_report.json`)** — verifying editability, citation consistency, numeric/unit fidelity, asset semantics (`experimental_plot` vs `schematic_diagram`), attribution (`this_paper` vs `prior_work`), layout geometry/overflow, PDF embedded font & image parity, visual edge clipping, speaker notes anti-redundancy, and zero-`null` `result.json` contract compliance.

---

## 2. Directory Structure

```text
submission/
├── SKILL.md                             # Core Agent workflow & execution protocol
├── SUBMISSION.md                        # Contest summary (好任务 / 好作品 / 好效果)
├── README.md                            # Usage, dependencies, architecture & self-check guide
├── scripts/
│   ├── common_utils.py                  # Pure-stdlib .potx loader, font resolver, CJK/Latin wrap, citation/unit parsers
│   ├── deck_kit.py                      # Lean Mode B/C helper kit (load_presentation_safe, Okabe-Ito charts, KPIs, surgical edits)
│   ├── inspect_paper_and_template.py    # Unified PDF + .pptx/.potx inventory + tabular stats + draft_deck_plan.json scaffolder
│   ├── extract_figures.py               # Caption-guided & bbox high-DPI figure/equation extractor with semantic tagging
│   ├── build_academic_deck.py           # Dual-mode (create & edit) native OOXML PPTX, KPIs, Okabe-Ito charts & conditional <a:ea>
│   ├── render_and_audit.py              # LibreOffice/pdftoppm renderer, C14N XML preservation, 10-point QA, gold standard & result.json
│   ├── run_pipeline.py                  # One-command runner: Mode A build & Mode B/C --audit-existing -> QA -> result.json
│   └── self_check.py                    # Zero-fixture standalone health & smoke-build verification script
├── references/
│   ├── deck_plan.schema.json             # JSON Schema for declarative deck_plan.json (create & edit modes)
│   ├── evidence_map.schema.json          # JSON Schema for page-level evidence_map.json
│   ├── slide_blueprint_guide.md          # Narrative blueprints by talk duration (5/12/25 min) & audience type
│   ├── page_outline_and_gold_template.md # Reusable page-level outline, evidence table & gold-standard checklist templates
│   ├── benchmark_and_eval_guide.md       # 5-scenario reusable benchmark suite, 8-gate rubric & capability boundaries
│   └── exception_playbook.md             # Edge-case recovery procedures (encrypted/scanned PDF, missing fonts, etc.)
└── examples/
    ├── minimal_example.md               # Illustrative end-to-end CLI walkthrough
    ├── minimal_deck_plan.json           # Illustrative minimal deck_plan.json
    └── minimal_result_example.json      # Illustrative Harbor result.json
```

---

## 3. Dependencies & Fallback Chains

Designed for zero-internet execution inside standard scientific Linux containers (e.g., Harbor) and local Python 3.9+ environments, with zero hard dependency on `numpy` or `matplotlib`.

| Capability | Primary | Fallbacks | Behavior If Absent |
|---|---|---|---|
| **PPTX Generation & Editing** | `python-pptx` | — | Required for `.pptx` creation/editing |
| **PDF Text & BBox Parsing** | `pymupdf` (`fitz`) | `pdfplumber` -> `pypdf` -> `pdftotext` | Reports `unreadable_pdf` honestly |
| **Scanned PDF OCR** | `tesseract` CLI | Vision inspection of rendered PDF pages | Flags `is_likely_scanned: true` + `uncertainty` |
| **Figure Cropping & Trimming** | `pymupdf` + `Pillow` | `pdftoppm` + `Pillow` | Keeps honest placeholder + `uncertainty` |
| **Font Discovery & Mapping** | `fc-list` (`fontconfig`) | Metric-compatible cross-platform defaults | Logs `installed_verified: false` in `font_audit` |
| **PPTX -> PDF -> PNG Export** | `soffice`/`libreoffice` + `pdftoppm` | `pymupdf` for PDF->PNG | Reports `render_status: "renderer_unavailable"` honestly; runs all non-visual QA checks |

Install Python packages locally (optional; preinstalled in Harbor):
```bash
pip install python-pptx pymupdf pypdf pillow
```

---

## 4. Quick-Start CLI Commands

```bash
# 1. Inspect source paper PDF, template (or starting deck), tools/fonts & emit draft_deck_plan.json skeleton
python scripts/inspect_paper_and_template.py \
  --pdf /path/to/paper.pdf \
  --template /path/to/template.pptx \
  --case-json /path/to/case.json \
  --out-dir ./work/inspect \
  --render-pages --ocr-if-scanned

# 2. Extract tagged high-DPI figures (auto caption-guided, or override with --spec assets_spec.json)
python scripts/extract_figures.py \
  --auto-from-inspect ./work/inspect/inspection_report.json \
  --out-dir ./work/assets --dpi 220

# 3. Refine ./work/inspect/draft_deck_plan.json -> ./work/deck_plan.json and run the 1-command pipeline:
python scripts/run_pipeline.py \
  --plan ./work/deck_plan.json \
  --case-json /path/to/case.json \
  --work-dir ./work \
  --out-dir ./output

# Standalone environment & smoke self-check (zero external files required):
python scripts/self_check.py
```

---

## 5. Self-Check & Reproducibility

1. **Syntax & Determinism**:
   ```bash
   python -m py_compile scripts/*.py
   ```
   Running `build_academic_deck.py` twice on the same `deck_plan.json`, template, and assets yields identical slide structure, layout coordinates, typography, speaker notes, and `evidence_map.json`.
2. **10-Point QA Gate**: Check `qa_report.json["metrics"]["pass"] == true`, `error_count == 0`, `evidence_coverage_ratio == 1.0`, `citations_verified == citations_checked`, `numeric_claims_verified == numeric_claims_checked`, and zero `copy_pasted_speaker_notes` / `shape_overlap` / `image_aspect_distorted` errors.
3. **Visual Check**: Inspect rendered PNGs in `previews/slide_*.png` to verify visual balance, crisp figure labels, intact template footers, and clean CJK/Latin font rendering.

---

## 6. Known Limitations & Boundaries

- **Scope Boundary**: Focuses strictly on paper-to-academic-presentation structuring, template-faithful editable PPTX synthesis, evidence provenance, and export/QA verification. Does not perform literature review synthesis, raw scientific figure redesign, or manuscript prose rewriting.
- **Auto-Crop Precision**: Complex multi-column PDFs with overlapping vector annotations may need one manual `bbox_norm` refinement via `assets_spec.json` after inspecting `pdf_pages/page_*.png`.
- **LibreOffice vs PowerPoint Minor Metric Drift**: Even with metric-compatible font substitution (`Carlito` for `Calibri`, `Liberation Sans` for `Arial`, `Noto Sans CJK SC` for `Microsoft YaHei`), line breaks can differ by a few pixels across OS renderers; the builder reserves safety headroom and flags tight text boxes early.
- **OCR Accuracy on Scanned PDFs**: Scanned PDFs relying on Tesseract OCR can misread superscripts, Greek letters, or complex equations; critical formulas should be embedded as high-DPI `equation_image` crops and numbers cross-checked visually.
