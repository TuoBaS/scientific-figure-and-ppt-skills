# Minimal Illustrative Walkthrough (Non-Answer Synthetic Example)

> **Note**: All files in `examples/` are synthetic examples illustrating the interface and command workflow only. They are **not** formal test cases or challenge answers.

## 1. Preflight Source Inspection & Pre-Wired Skeleton

```bash
python -B scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --render-pages --ocr-if-scanned --emit-skeleton
```

Inspect `/app/work/inspect/inspection_report.json` and `/app/work/inspect/draft_diagram_spec.json` to confirm:
- `constraints.recommended_mode` (`create` vs `edit`)
- `source_ground_truth` (verified `figure_table_refs`, `numeric_tokens`, `candidate_relations`)
- `tables[]` (real CSV/TSV/JSON/XLSX columns and units)
- `svgs[].diagnostics` (any pre-existing defects in a `starting_svg`)

## 2. Generate or Surgically Edit + Export + 14-Point QA (1 Command)

### Create Mode Example
```bash
python -B scripts/run_pipeline.py \
  --spec examples/illustrative_mechanism_spec.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json \
  --svg-name diagram.svg \
  --dpi 300 \
  --round 1
```

### Surgical Edit Mode Example
```bash
python -B scripts/run_pipeline.py \
  --spec examples/illustrative_edit_spec.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json \
  --svg-name diagram_revised.svg \
  --dpi 300 \
  --round 2
```

## 3. Standalone Deliverable & Zero-`null` Contract Self-Check

```bash
python -B scripts/self_check.py \
  --out-dir /app/output \
  --case-json /input/case.json
```

Expected deliverables in `/app/output/`:
- `diagram.svg` (8 semantic editable `<g>` layers, selectable `<text>`, explicit vector arrowheads/T-bars)
- `diagram.pdf` (vector PDF sized to journal physical mm preset)
- `diagram.png` (high-DPI PNG preview verified non-blank)
- `provenance_map.json` & `provenance_map.md`
- `figure_gold_standard.json` & `figure_gold_standard.md`
- `svg_diff.json` & `svg_diff.md` (in `edit` mode, proving `untouched_groups_preserved: true`)
- `version_history.json`, `export_report.json`, `qa_report.json`, `result.json`
