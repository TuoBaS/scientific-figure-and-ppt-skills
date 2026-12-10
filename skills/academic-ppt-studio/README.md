# Academic PPT Studio (`academic-ppt-studio`)

> Bohrium Playground — Challenge `ppt-6ad93034` (**学术 PPT 生成与编辑**)
> Author: **咕咕嘎嘎**
> Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-ppt-studio

A self-contained, zero-NumPy Agent Skill (v6.0.0) for **generating editable academic presentations from research materials** and performing **non-destructive, versioned surgical revisions** on existing `.pptx`/`.potx` decks — featuring safe `.potx` loading (`load_presentation_safe`), deep Turn-1 `pptx_inventory` (masters/themes/layouts/shapes/tabular summary stats), Mode A 3-step golden pipeline + lean composable `deck_kit.py` (Mode B/C for exotic `.potx`/custom-master templates or targeted shape-ID surgeries), conditional CJK `<a:ea>` typography (keeping English `±` razor-sharp), Okabe-Ito native OOXML vector charts with bold bar-top values, crisp `#FFFFFF`/`#F8FAFC` elevation cards, executive KPI strips & takeaway banners, redraw-vs-quote figure gating, C14N XML master/theme & 100% untouched-slide preservation proofs, calibrated hard-blocker vs `HIGH_ADVISORY` QA + `visual_craft_metrics`, 2-pass visual critique, and zero-`null` Harbor `result.json` packaging.

---

## Repository Structure

```text
submission/
├── SKILL.md                                # Mode A 3-Step Golden Loop + lean Mode B/C deck_kit.py + 2-Pass Visual Critique (<= 8.0 KB)
├── SUBMISSION.md                           # Challenge submission summary (好任务 / 好作品 / 好效果)
├── README.md                               # Installation, CLI reference, architecture & troubleshooting
├── GITHUB_URL.txt                          # Verified public GitHub repository URL
├── scripts/
│   ├── common_utils.py                     # Pure-stdlib: .potx safe loader, Okabe-Ito palette, C14N XML hashing, fc-list fonts, unit equivalence & derived-metric parser
│   ├── inspect_workspace.py                # Unified preflight inspector + deep pptx_inventory (.pptx/.potx/CSV/TSV/JSON/XLSX) + --emit-skeleton
│   ├── extract_assets_and_data.py          # PDF figure/equation cropper + tabular data parser + Redraw-vs-Quote Gate
│   ├── deck_engine.py                      # Dual-mode generator (10 archetypes, Okabe-Ito vector charts, KPI strip, dark-header/logo aware, conditional <a:ea>), 15 surgical ops & page_gold_standard
│   ├── deck_kit.py                         # Lean composable Mode B/C helper kit (load_presentation_safe, KPI strip, Okabe-Ito vector chart, takeaway banner, surgical text edit, DeckProvenanceRecorder)
│   ├── version_diff.py                     # Immutable snapshots, C14N+semantic master/theme parity, untouched_slides_preserved_pct & SHA-256 rollback
│   ├── render_and_audit.py                 # Isolated LibreOffice exporter, PDF font/image parity audit, calibrated 12-point QA + visual_craft_metrics & zero-null result.json assembler
│   ├── run_pipeline.py                     # 1-command orchestrator (Mode A --plan & Mode B/C --audit-existing with auto deck_kit_provenance.json + extra_contract_fields.json)
│   └── self_check.py                       # Standalone /app/output deliverable & output_contract verifier
├── references/
│   ├── benchmark_and_eval_guide.md         # 5 reusable academic PPT benchmark tasks, gold-standard rubric & comparison matrix
│   ├── deck_plan.schema.json               # JSON Schema for create & edit deck plans
│   ├── evidence_map.schema.json            # JSON Schema for page-level evidence mappings
│   ├── page_gold_standard_template.md      # Reusable page-level gold standard (页级金标准) specification
│   ├── slide_and_editing_playbook.md       # Talk-duration blueprints, audience/language matrix & chart redraw gate
│   ├── versioning_and_diff_guide.md        # Multi-round snapshot/diff/rollback workflow
│   └── exception_playbook.md               # Edge-case recovery procedures
└── examples/
    ├── minimal_walkthrough.md              # Illustrative synthetic CLI walkthrough (not a formal case answer)
    ├── illustrative_create_plan.json       # Illustrative create-mode plan
    ├── illustrative_edit_plan.json         # Illustrative surgical edit-mode plan
    └── illustrative_result.json            # Illustrative Harbor result.json output
```

---

## Dependencies & Runtime Requirements

- **Python**: Python 3.9+ (**zero NumPy / SciPy / matplotlib dependencies**).
- **Recommended Python packages**: `python-pptx`, `Pillow`, `pymupdf` (fallback: `pypdf` / `pdftotext`), optional `openpyxl` (for `.xlsx`), `jsonschema`, `PyYAML`.
- **Optional System CLI tools** (graceful degradation; never fabricates outputs): `soffice`/`libreoffice` (isolated `-env:UserInstallation=...`), `pdftoppm` (fallback: `pymupdf`), `fc-list`, `tesseract`.
- Always invoke scripts with `python -B` (`PYTHONDONTWRITEBYTECODE=1`).

---

## Quick CLI Reference

| Step | Command | Outputs |
|---|---|---|
| 1. Preflight & Inventory | `python -B scripts/inspect_workspace.py --case-json /input/case.json --input-dir /input --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton` | `inspection_report.json` (with `pptx_inventory`), `*_indexed_text.txt`, `draft_deck_plan.json` |
| 2. Assets & Data Gate | `python -B scripts/extract_assets_and_data.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220` | `assets_manifest.json`, `data_manifest.json`, cropped PNGs |
| 3A. Mode A (Primary) | `python -B scripts/run_pipeline.py --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output --case-json /input/case.json --round 1` | `.pptx`, `.pdf`, `previews/*.png`, `evidence_map`, `page_gold_standard`, `deck_diff`, `version_history`, `qa_report`, `result.json` |
| 3B. Mode B/C (`deck_kit.py`) | `python -B scripts/run_pipeline.py --audit-existing --pptx /app/output/presentation.pptx --work-dir /app/work --out-dir /app/output --case-json /input/case.json --round 1` | Full C14N master/untouched diff, gold standard, PDF/PNG previews, `qa_report`, `result.json` |
| 4. Deliverable Self-Check | `python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json` | Contract & deliverable `PASS`/`FAIL` verification |
