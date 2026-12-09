# Minimal Runnable Walkthrough (Illustrative Example Only)

> **Illustrative Notice**: All inputs, filenames, and outputs below are minimal synthetic examples demonstrating the CLI interface and full workflow. They are NOT formal organizer test cases or benchmark results.

## Recommended Fast Workflow (`migrate` or `build` Mode)

### 1. Preflight Forensics + Emit Draft Plan Skeleton
```bash
python -B scripts/inspect_sources_and_template.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/adaptation_plan.json \
  --render-pages --ocr-if-scanned
```
Inspect `/app/work/inspect/inspection_report.json` to review `recommended_mode`, `template` (`aspect_label`, `header_tone`, `master_branding_zones`, `font_compatibility`), `source_deck` (`ratio_delta`, `adaptation_gaps`), and `papers[]`.

*(If a source PDF provides figures/equations, run `python -B scripts/extract_figures.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220`.)*

### 2. Refine `/app/work/adaptation_plan.json` (see `examples/minimal_adaptation_plan.json`)
Edit only needed `slide_overrides` (in `migrate` mode) or complete `slides[]` (in `build` mode). Tolerant shorthand (`points`, `notes`, `layout`, plain string bullets/evidence) is supported automatically.

### 3. One-Command Adapt, Render, 12-Point QA, Gold Standard & Harbor `result.json`
```bash
python -B scripts/run_pipeline.py \
  --case-json /input/case.json \
  --inspect-report /app/work/inspect/inspection_report.json \
  --plan /app/work/adaptation_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --pptx-name presentation.pptx
```

### 4. Final Deliverable & Contract Verification
```bash
python -B scripts/self_check.py --output-dir /app/output --case-json /input/case.json
```

See `examples/minimal_result_example.json` for an illustrative `result.json` output structure.
