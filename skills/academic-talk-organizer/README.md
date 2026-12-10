# Academic Talk Organizer Skill (`academic-talk-organizer`)

- **Challenge**: Bohrium Playground — `challenge-20870c35` (*学术汇报内容组织：按听众与时长组织学术汇报的 Skill*)
- **Author**: 咕咕嘎嘎
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer
- **Packaging**: Pure UTF-8 text Skill package (`<= 50` files, zero binaries, zero symlinks, zero external network calls, zero NumPy hard dependency).

---

## 1. Purpose & Dual-Engine 3-Mode Architecture

Organizing an academic talk is **not** linearly compressing a paper from Abstract to Conclusion. Given the exact same research material, a **5-minute interdisciplinary pitch**, a **6-minute lab group meeting**, a **12-minute peer conference oral**, and a **15–25-minute thesis defense** require different presentation goals, beat time shares, jargon budgets, main-vs-backup triage, timed non-redundant speaker notes, and 4-axis Q&A defenses.

This Skill combines **three first-class execution modes** backed by a single forensic inspection, native vector charting, XML C14N master preservation, and 12-point QA backbone:
- **Mode A — Declarative Talk Spec (`run_pipeline.py --spec`)**: Rapid paper/notes/CSV -> `talk_plan.json` -> 13 native editable layouts (including native editable `python-pptx` vector charts & KPI strips) + full markdown/JSON governance pack (`page_evidence_map.json`, `content_triage.json`, `qa_defense_pack.json`, `page_gold_standard.json/.md`, `talk_organization.md`, `cut_keep_rationale.md`, `speaker_script.md`, `qa_prep.md`).
- **Mode B — Composable `deck_kit.py` on Organizer Master Templates (`run_pipeline.py --audit-existing`)**: Populates any custom organizer `.pptx`/`.potx` master template using its actual Slide Masters, Layouts, and Theme XML (verified via XML C14N `master_theme_preserved == true`).
- **Mode C — Forensic Surgical Edit of Starting `.pptx` (`run_pipeline.py --audit-existing --starting-pptx`)**: Inspects exact slide shapes/IDs/notes via `pptx_inventory`, surgically edits targeted text/notes while preserving existing run formatting, Master/Theme XML, and untouched slides (`untouched_slides_preserved_pct == 100.0`, `collateral_damage == false`), and logs every edit in `change_records`.

---

## 2. Directory Structure

```text
.
├── GITHUB_URL.txt                            # Verified public GitHub link (Line 1)
├── SKILL.md                                  # 3-Mode Harbor execution protocol & 2-pass self-critique (<= 8.5 KB)
├── SUBMISSION.md                             # Challenge report (好任务 / 好作品 / 好效果)
├── README.md                                 # Dependencies, 3-mode CLI docs, self-check
├── references/
│   ├── talk_plan.schema.json                 # Draft-2020-12 JSON Schema (13 layouts incl. native vector 'chart')
│   ├── evidence_map.schema.json              # Draft-2020-12 JSON Schema for evidence_map.json
│   ├── audience_duration_playbook.md         # 6 Audiences x 4 Duration Tiers calibration matrix
│   ├── narrative_and_layout_guide.md         # Evidence strength ladder, layouts, notes discipline
│   ├── talk_gold_standard_template.md        # Reusable Slide-Level Gold Standard (页级金标准) rubric
│   ├── benchmark_and_eval_guide.md           # Reusable 5-scenario + 3-mode benchmark & capability guide
│   └── exception_playbook.md                 # Edge-case & graceful fallback procedures
├── examples/
│   ├── illustrative_walkthrough.md           # Explicitly marked illustrative multi-audience walkthrough
│   ├── illustrative_talk_plan.json           # Schema-valid minimal talk_plan.json (illustrative)
│   └── illustrative_result.json              # Schema-valid Harbor result.json (illustrative)
└── scripts/
    ├── common_utils.py                       # Pure stdlib: pacing, 6 audiences, jargon/overclaim/numeric+unit, shorthand normalizer, fonts
    ├── deck_kit.py                           # Mode B/C composable slide & native/300-DPI chart kit + surgical text editor + TalkPlanRecorder
    ├── inspect_materials.py                  # 100-page PDF + Markdown + CSV/JSON + forensic PPTX Master/Layout/Shape inventory + --emit-skeleton
    ├── extract_figures.py                    # High-DPI tagged figure/equation extractor (zero NumPy)
    ├── plan_and_validate_talk.py             # Fast pre-build pacing, audience, triage, Q&A & grounding gate
    ├── build_talk_deliverables.py            # Declarative .pptx builder (13 layouts, KPI strip, native vector charts, backup badges) + full doc/JSON bundle
    ├── render_and_audit.py                   # Isolated LibreOffice PDF/PNG + 12-pt QA + C14N Master & untouched-slide check + visual_craft_metrics + result.json
    ├── run_pipeline.py                       # 1-command orchestrator for Mode A (--spec) and Mode B/C (--audit-existing [--starting-pptx])
    └── self_check.py                         # Standalone zero-dep verifier (deliverables, gold standard, hard blockers, [CONTRACT_GAP])
```

---

## 3. Dependencies & Graceful Degradation

- **Python 3.9+** (`common_utils.py`, `plan_and_validate_talk.py`, `self_check.py`, `run_pipeline.py` run with pure Python stdlib).
- **Zero NumPy Hard Dependency**: Image trimming, rendered PNG pixel QA (Pillow), and native editable `python-pptx` vector charts require zero NumPy; optional 300-DPI Matplotlib rendering degrades seamlessly to native vector PPTX charts if unavailable.
- **Optional Container Packages & CLI Tools** (auto-detected with graceful fallbacks): `python-pptx`, `lxml` (for C14N master verification), `pymupdf` (fallback `pypdf` -> `pdftotext`), `Pillow`, `jsonschema`, `soffice`/`libreoffice`, `pdftoppm`, `tesseract`, `fc-list`.

---

## 4. Quick-Start CLI Workflow

Always invoke Python with `python -B` (`PYTHONDONTWRITEBYTECODE=1`).

```bash
# Step 1: Forensic inspect sources/tabular/template/starting_deck & emit draft skeleton
python -B scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/draft_talk_plan.json \
  --render-pages --ocr-if-scanned

# Step 2 (Mode A — Declarative): Build, render, 12-pt QA & self-check in 1 command
python -B scripts/run_pipeline.py \
  --spec /app/work/talk_plan.json --work-dir /app/work \
  --out-dir /app/output --case-json /input/case.json

# Step 2 (Mode B / C — Composable deck_kit.py / Surgical Edit): Audit existing .pptx + verify C14N Master & zero collateral damage
python -B scripts/run_pipeline.py \
  --audit-existing /app/output/presentation.pptx \
  --template /input/template.pptx \
  --starting-pptx /input/starting_deck.pptx \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json

# Standalone verification check
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
