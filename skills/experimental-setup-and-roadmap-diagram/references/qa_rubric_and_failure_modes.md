# Calibrated QA Rubric, Hard Blockers vs Warnings & Failure Playbooks (v2.0)

## 1. Strict Separation of Hard Blockers and Advisory Warnings

`scripts/render_and_audit.py` and `scripts/run_pipeline.py` exit `0` and write `"status": "completed"` whenever `hard_blocker_count == 0`. Advisory warnings are recorded for optional polish and **never** downgrade `"completed"` to `"partial"`.

### Hard Blocker Codes (`status -> "partial"`, exit code `2`)

| Code | Trigger Condition | Calibration & Remediation |
|---|---|---|
| `SVG_MISSING_OR_INVALID_XML` | Output `.svg` missing or malformed XML | Fix spec/SVG syntax and re-run |
| `NON_EDITABLE_OUTPUT` | Zero editable `<text>` nodes, raster-only `<image>` wrapper, or zero `<g>` groups | Use editable vector SVG; never convert text to paths |
| `DISCONNECTED_OR_DANGLING_FLOW` | Flow `source` or `target` entity ID missing, or path geometry empty | Fix entity ID spelling or remove dangling flow |
| `UNVERIFIED_OR_MISMATCHED_PARAMETER` | SVG numeric+unit parameter contradicts `source_facts` in the **same physical dimension** (e.g., `532 μm` vs source `532 nm`) | Equivalent units (`degC`/`℃`==`°C`, `uM`==`μM`, `ug/mL`==`μg/mL`, `um`==`μm`, `sec`==`s`, `hr`==`h`, `fold`/`×`==`x`, `percent`==`%`) and arithmetically derived ratios/deltas pass cleanly |
| `MISSING_MODALITY_LEGEND` | `>= 2` rendered flow modalities without legend `<g>`, or legend omits an active modality | Keep `show_legend: true` or sync legend in edit mode |
| `SEVERE_TEXT_OVERLAP_OR_CLIPPING` | Text clipped outside `viewBox` by `> 18 px` (after accumulating nested `<g transform>` & rotated text bboxes), or overlap ratio `> 0.55` | Minor tight spacing (`0.35–0.55`) emits advisory `MINOR_TEXT_TIGHTNESS` only |
| `UNTOUCHED_LAYER_CORRUPTED` | (Edit mode) A `<g>` layer not targeted by `edit_ops` changed SHA-256 hash | Restrict `edit_ops` to target IDs/layers only |
| `RENDERER_UNAVAILABLE_OR_EXPORT_FAILED` | Requested PDF/PNG export failed, `< 300 B`, or Pillow detected blank image | High-pixel PNGs (`>= 1000 px`) without `pHYs` DPI metadata pass cleanly; if no renderer exists, report `partial` honestly |

### Advisory Warning Codes (`status` remains `"completed"`, exit code `0`)

- `MINOR_TEXT_TIGHTNESS`: Tight text pair (`0.35 < overlap <= 0.55`).
- `PLACEHOLDER_TOKEN_DETECTED`: Whole-word `\b(TODO|TBD|FIXME|XXX|PLACEHOLDER)\b` token in SVG text (never triggers on scientific terms like `ectodomain` or `methodological`).
- `LOW_CONTRAST_SECONDARY_TEXT`, `LONG_LABEL_TEXT`, `UNCERTAINTY_ITEMS_PRESENT`, `FALLBACK_RENDERER_DASH_LIMITATION`, `CJK_FONT_FALLBACK_USED`, `DENSE_WHITESPACE_IMBALANCE`.

## 2. Exception & Edge-Case Playbooks

1. **Corrupt or Password-Protected PDF**: `inspect_case.py` logs `pdfs[].ok = false` + warning without crashing; disclose limits transparently.
2. **Missing Component Specs / Ambiguous Connections**: Never fabricate omitted specs; record them in `uncertainties`.
3. **Bespoke / Complex Figure Layouts**: Use Path B (`--mode audit-existing --svg <path> [--source-svg <orig.svg>]`) so custom SVGs receive identical rendering, layer-diff, calibrated QA, `figure_gold_standard.json/.md`, and zero-`null` `result.json` packaging.
4. **Custom `output_contract` Fields**: Whenever `[CONTRACT_GAP]` appears on stdout, re-run with `--extra-result-fields` supplying grounded values for those keys.
