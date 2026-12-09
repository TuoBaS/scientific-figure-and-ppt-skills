# Academic Talk Organizer Skill (`academic-talk-organizer`)

- **Challenge**: Bohrium Playground — `challenge-20870c35` (*学术汇报内容组织：按听众与时长组织学术汇报的 Skill*)
- **Author**: 咕咕嘎嘎
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer
- **Packaging**: Pure UTF-8 text Skill package (`<= 50` files, zero binaries, zero symlinks, zero external network calls, zero NumPy dependency).

---

## 1. Purpose & Core Value

Organizing an academic talk is **not** linearly compressing a paper from Abstract to Conclusion. Given the exact same research material, a **5-minute interdisciplinary pitch**, a **6-minute lab group meeting**, a **12-minute peer conference oral**, and a **15–25-minute thesis defense** require different:
- **Presentation goals & claim-strength ceilings**
- **Narrative beat time shares** (`setup` / `method` / `evidence` / `closing`)
- **Jargon / acronym explanation budgets**
- **Auditable Cut / Keep / Move-to-Backup triage decisions**
- **Timed non-redundant speaking scripts** and **4-axis Q&A defense banks**
- **Template-faithful editable `.pptx` slides**, **page-level evidence map**, **Slide-Level Gold Standard (`page_gold_standard.json/.md`)**, and **rendered PDF/PNG visual verification**.

---

## 2. Directory Structure

```text
.
├── SKILL.md                                  # Action-first Harbor execution protocol (<= 8 KB)
├── SUBMISSION.md                             # Challenge report (好任务 / 好作品 / 好效果)
├── README.md                                 # Dependencies, 1-command & modular CLI docs, self-check
├── references/
│   ├── talk_plan.schema.json                 # Draft-2020-12 JSON Schema for talk_plan.json
│   ├── evidence_map.schema.json              # Draft-2020-12 JSON Schema for evidence_map.json
│   ├── audience_duration_playbook.md         # 6 Audiences x 4 Duration Tiers calibration matrix
│   ├── narrative_and_layout_guide.md         # Evidence strength ladder, 12 layouts, notes discipline
│   ├── talk_gold_standard_template.md        # Reusable Slide-Level Gold Standard (页级金标准) rubric
│   ├── benchmark_and_eval_guide.md           # Reusable 5-scenario benchmark & capability-boundary guide
│   └── exception_playbook.md                 # Edge-case & graceful fallback procedures
├── examples/
│   ├── illustrative_walkthrough.md           # Explicitly marked illustrative multi-audience walkthrough
│   ├── illustrative_talk_plan.json           # Schema-valid minimal talk_plan.json (illustrative)
│   └── illustrative_result.json              # Schema-valid Harbor result.json (illustrative)
└── scripts/
    ├── common_utils.py                       # Pure stdlib: pacing, 6 audiences, jargon/overclaim/numeric+unit, tolerant shorthand normalizer, fonts
    ├── inspect_materials.py                  # Multi-format inspector + --emit-skeleton draft_talk_plan.json generator
    ├── extract_figures.py                    # High-DPI tagged figure/equation extractor (zero NumPy)
    ├── plan_and_validate_talk.py             # Fast pre-build pacing, audience, triage, Q&A & grounding gate
    ├── build_talk_deliverables.py            # Editable .pptx (KPI strip, backup badges, <a:latin>+<a:ea>) + evidence_map + page_gold_standard + talk_org + cut_keep_rationale + script + qa_prep
    ├── render_and_audit.py                   # Isolated LibreOffice PDF/PNG + 12-pt & PDF parity QA + hard-blocker status + contract-safe result.json
    ├── run_pipeline.py                       # 1-command orchestrator (validate -> build -> render/audit -> self_check)
    └── self_check.py                         # Standalone zero-dep verifier (deliverables, gold standard, hard blockers, [CONTRACT_GAP])
```

---

## 3. Dependencies & Graceful Degradation

- **Python 3.9+** (`common_utils.py`, `plan_and_validate_talk.py`, `self_check.py`, `run_pipeline.py` run with pure Python stdlib).
- **Zero NumPy**: All image border trimming and rendered PNG pixel QA use pure **Pillow** (`PIL`).
- **Optional Container Packages & CLI Tools** (auto-detected with graceful fallbacks): `python-pptx`, `pymupdf` (fallback `pypdf` -> `pdftotext`), `Pillow`, `jsonschema`, `soffice`/`libreoffice`, `pdftoppm`, `tesseract`, `fc-list`.

---

## 4. Quick-Start CLI Workflow (3 Commands)

Always invoke Python with `python -B` (`PYTHONDONTWRITEBYTECODE=1`).

```bash
# 1. Inspect sources/template/starting_deck and emit pre-populated draft_talk_plan.json
python -B scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_talk_plan.json \
  --render-pages --ocr-if-scanned

# 2. Extract high-DPI tagged figures (when PDFs contain visual figures)
python -B scripts/extract_figures.py \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220

# 3. After filling /app/work/talk_plan.json, run the complete 1-command pipeline
python -B scripts/run_pipeline.py \
  --plan /app/work/talk_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json
```

For bespoke `output_contract` fields in `/input/case.json`, pass `--extra-result-fields /app/work/extra_fields.json`. To re-verify any output directory independently, run:

```bash
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
