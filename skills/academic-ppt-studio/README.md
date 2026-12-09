# Academic PPT Studio (`academic-ppt-studio`)

> Bohrium Playground Bohrium AI Product Challenge — Challenge `ppt-6ad93034` (**学术 PPT 生成与编辑**)
> Author: **咕咕嘎嘎**

A self-contained, zero-NumPy Agent Skill for **generating editable academic presentations from research materials** and performing **non-destructive, versioned surgical revisions** on existing `.pptx` decks — featuring pre-wired skeleton generation, 1-command pipeline orchestration, page-level evidence mapping & gold standards (`页级金标准`), a strict chart redraw-vs-quote-original gate, slide-by-slide structural diff + SHA-256 rollback, isolated LibreOffice PDF/PNG rendering, 12-point automated QA, and standalone contract self-checking.

---

## Repository Structure

```text
submission/
├── SKILL.md                                # Concise action-first Harbor execution protocol (<= 8 KB)
├── SUBMISSION.md                           # Challenge submission summary (好任务 / 好作品 / 好效果)
├── README.md                               # Installation, CLI reference, architecture & troubleshooting
├── scripts/
│   ├── common_utils.py                     # Pure-stdlib: OOXML SHA-256 hashing, fc-list fonts, CJK/Latin metrics, numeric+unit+rounding parser
│   ├── inspect_workspace.py                # Unified preflight inspector + --emit-skeleton draft_deck_plan.json generator
│   ├── extract_assets_and_data.py          # PDF figure/equation cropper + CSV/JSON/MD table parser + Redraw-vs-Quote Gate
│   ├── deck_engine.py                      # Dual-mode generator (10 archetypes + native charts), 15 surgical edit ops, tolerant shorthands & page_gold_standard
│   ├── version_diff.py                     # Immutable version snapshots, slide_id-aligned diff, collateral-damage proof & SHA-256 rollback
│   ├── render_and_audit.py                 # Isolated-profile LibreOffice exporter, 12-point QA (hard-blocker vs advisory separation) & zero-null result.json assembler
│   ├── run_pipeline.py                     # 1-command orchestrator chaining deck_engine -> version_diff -> render_and_audit
│   └── self_check.py                       # Standalone /app/output deliverable & output_contract verifier
├── references/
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
- **Recommended Python packages**: `python-pptx`, `Pillow`, `pymupdf` (fallback: `pypdf` / `pdftotext`), optional `jsonschema`.
- **Optional System CLI tools** (graceful degradation; never fabricates outputs): `soffice`/`libreoffice` (invoked with isolated `-env:UserInstallation=...`), `pdftoppm` (fallback: `pymupdf`), `fc-list`, `tesseract`.
- Always invoke scripts with `python -B` (`PYTHONDONTWRITEBYTECODE=1`).

---

## Quick CLI Reference (3-Command Fast Path)

| Step | Command | Outputs |
|---|---|---|
| 1. Preflight & Skeleton | `python -B scripts/inspect_workspace.py --case-json /input/case.json --input-dir /input --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton` | `inspection_report.json`, `*_indexed_text.txt`, `draft_deck_plan.json` |
| 2. Assets & Data Gate | `python -B scripts/extract_assets_and_data.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220` | `assets_manifest.json`, `data_manifest.json`, cropped PNGs |
| 3. Full Pipeline | `python -B scripts/run_pipeline.py --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output --case-json /input/case.json --round 1` | `.pptx`, `.pdf`, `previews/*.png`, `evidence_map.json/.md`, `page_gold_standard.json/.md`, `speaker_notes.md`, `deck_diff.json/.md`, `version_history.json`, `qa_report.json`, `result.json` |
| 4. Deliverable Check | `python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json` | Contract & deliverable `PASS`/`FAIL` verification |
