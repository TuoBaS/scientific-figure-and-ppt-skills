# Illustrative Minimal Walkthrough (Synthetic Example — NOT a Formal Case Output)

> **Notice**: All numbers, titles, and paths below are **synthetic illustrative examples** created solely to demonstrate the interface, CLI invocations, and dual-mode (`create` + surgical `edit` + `version_diff`) workflow. They are **not** outputs for any official evaluation case.

---

## Scenario A — From-Scratch Academic Deck Generation (`create` mode)

Suppose `/input/` contains a synthetic paper (`paper.pdf`), a verified benchmark CSV (`table1_metrics.csv`), and an institutional `.pptx` template (`template.pptx`), with a 6-slide cap for a 10-minute group meeting.

```bash
SKILL_DIR=/skills/weekly-skill

# 1. Unified preflight inspection
python -B "$SKILL_DIR/scripts/inspect_workspace.py" \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --render-pages --ocr-if-scanned

# 2. Extract tagged PDF figures + parse verified CSV datasets (Redraw-vs-Quote Gate)
python -B "$SKILL_DIR/scripts/extract_assets_and_data.py" \
  --auto-from-inspect /app/work/inspect/inspection_report.json \
  --out-dir /app/work/assets --dpi 220

# 3. Build editable .pptx, evidence_map, and speaker_notes from deck_plan.json
#    (See examples/illustrative_create_plan.json for structure)
python -B "$SKILL_DIR/scripts/deck_engine.py" \
  --plan /app/work/deck_plan.json \
  --template /input/template.pptx \
  --assets-manifest /app/work/assets/assets_manifest.json \
  --data-manifest /app/work/assets/data_manifest.json \
  --out-pptx /app/output/presentation.pptx \
  --out-evidence-json /app/output/evidence_map.json \
  --out-evidence-md /app/output/evidence_map.md \
  --out-notes-md /app/output/speaker_notes.md \
  --out-manifest /app/work/build_manifest.json

# 4. Snapshot v1_initial in version history
python -B "$SKILL_DIR/scripts/version_diff.py" snapshot \
  --store /app/work/versions \
  --pptx /app/output/presentation.pptx \
  --version-id v1_initial \
  --label "Initial generated deck" \
  --rationale "Generated from paper.pdf and verified table1_metrics.csv" \
  --manifest /app/work/build_manifest.json \
  --mark-delivery \
  --export-history /app/output/version_history.json

# 5. Export PDF/PNG previews, run 12-point QA audit, and emit /app/output/result.json
python -B "$SKILL_DIR/scripts/render_and_audit.py" \
  --pptx /app/output/presentation.pptx \
  --evidence-map /app/output/evidence_map.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --build-manifest /app/work/build_manifest.json \
  --version-history /app/output/version_history.json \
  --template /input/template.pptx \
  --out-pdf /app/output/presentation.pdf \
  --preview-dir /app/output/previews \
  --out-qa /app/output/qa_report.json \
  --case-json /input/case.json \
  --notes-md /app/output/speaker_notes.md \
  --out-result-json /app/output/result.json \
  --max-slides 6 --duration-minutes 10
```

---

## Scenario B — Non-Destructive Surgical Revision & Diff (`edit` mode)

Suppose `/input/starting_deck.pptx` already exists and a reviewer asks to:
1. Fix a casually rounded table cell (`95%` -> `94.52%`) on Slide 4 without touching Slides 1, 2, 3, or the Slide Master;
2. Rewrite Slide 3 bullets for a peer-reviewer audience preserving technical symbols;
3. Replace a distorted bitmap figure on Slide 5 and upgrade copy-pasted speaker notes.

```bash
# 1. Baseline snapshot before any edit
python -B "$SKILL_DIR/scripts/version_diff.py" snapshot \
  --store /app/work/versions \
  --pptx /input/starting_deck.pptx \
  --version-id v0_baseline \
  --label "Starting deck before edits" \
  --rationale "Baseline snapshot for collateral-damage verification"

# 2. Apply surgical edit_plan.json (See examples/illustrative_edit_plan.json)
python -B "$SKILL_DIR/scripts/deck_engine.py" \
  --plan /app/work/edit_plan.json \
  --starting-deck /input/starting_deck.pptx \
  --assets-manifest /app/work/assets/assets_manifest.json \
  --data-manifest /app/work/assets/data_manifest.json \
  --out-pptx /app/output/presentation.pptx \
  --out-evidence-json /app/output/evidence_map.json \
  --out-evidence-md /app/output/evidence_map.md \
  --out-notes-md /app/output/speaker_notes.md \
  --out-manifest /app/work/build_manifest.json \
  --round 1

# 3. Snapshot revised deck and compute slide-by-slide diff + master preservation proof
python -B "$SKILL_DIR/scripts/version_diff.py" snapshot \
  --store /app/work/versions \
  --pptx /app/output/presentation.pptx \
  --version-id v1_revised \
  --label "Round 1 surgical fixes" \
  --rationale "Corrected precision drift, rewrote Slide 3 for reviewers, upgraded notes" \
  --manifest /app/work/build_manifest.json \
  --mark-delivery \
  --export-history /app/output/version_history.json

python -B "$SKILL_DIR/scripts/version_diff.py" diff \
  --store /app/work/versions \
  --from-version v0_baseline \
  --to-version v1_revised \
  --build-manifest /app/work/build_manifest.json \
  --out-json /app/output/deck_diff.json \
  --out-md /app/output/deck_diff.md

# 4. Render previews, verify QA + diff integrity, and emit result.json
python -B "$SKILL_DIR/scripts/render_and_audit.py" \
  --pptx /app/output/presentation.pptx \
  --evidence-map /app/output/evidence_map.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --build-manifest /app/work/build_manifest.json \
  --deck-diff /app/output/deck_diff.json \
  --deck-diff-md /app/output/deck_diff.md \
  --version-history /app/output/version_history.json \
  --template /input/starting_deck.pptx \
  --out-pdf /app/output/presentation.pdf \
  --preview-dir /app/output/previews \
  --out-qa /app/output/qa_report.json \
  --case-json /input/case.json \
  --notes-md /app/output/speaker_notes.md \
  --out-result-json /app/output/result.json
```

See `examples/illustrative_result.json` for a sample structured output contract.
