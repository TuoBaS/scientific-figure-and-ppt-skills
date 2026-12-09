# Calibrated QA Rubric, Hard Blockers vs Warnings & Failure Playbooks (v3.0)

## 1. Strict Separation of Hard Blockers and Advisory Warnings

`scripts/render_and_audit.py` and `scripts/run_pipeline.py` exit `0` and write `"status": "completed"` whenever `hard_blocker_count == 0`. Advisory warnings are logged for optional refinement and **never** downgrade `"completed"` to `"partial"`.

### Hard Blocker Codes (`status -> "partial"`, exit code `2`)

| Code | Trigger Condition | Calibration & Remediation |
|---|---|---|
| `SVG_MISSING_OR_INVALID_XML` | Output `.svg` missing or malformed XML | Fix spec/SVG syntax and re-run |
| `NON_EDITABLE_OUTPUT` | Zero editable `<text>` nodes, raster-only `<image>` wrapper, or zero `<g>` groups | Use editable vector SVG; never convert text to paths |
| `DISCONNECTED_OR_DANGLING_FLOW` | Flow `source` or `target` entity ID missing, or path geometry empty | Fix entity ID spelling or remove dangling flow |
| `PHYSICAL_UNIT_CONTRADICTION` | Genuine physical **dimension contradiction** vs `source_facts` for the same numeric value (e.g., `50 mV` [voltage] vs `50 mA` [current], or `37 nm` [length] vs `37 °C` [temp]) | Formatted counts (`"95% CI"`, `"3 stages"`), equivalent units (`24 h`==`24 hours`, `degC`==`°C`, `uM`==`μM`, `ug/mL`==`μg/mL`), and unmatched scale/concentrations are demoted to advisory `UNVERIFIED_PARAMETER_ADVISORY` |
| `MISSING_MODALITY_LEGEND` | (**Build mode only**) `>= 2` rendered flow modalities without legend `<g>`, or legend omits an active modality | In `edit` and Path B `--audit-existing` modes, custom SVG legends without `id="layer-legend"` emit advisory `MISSING_MODALITY_LEGEND_ADVISORY` only |
| `SEVERE_TEXT_OVERLAP_OR_CLIPPING` | Non-rotated text clipped `> 80 px` outside `viewBox`, OR (**Build mode only**) catastrophic text overlap `> 48%` of smaller box | Rotated text is skipped; tight margins (`<= 80 px`) emit `BORDER_MARGIN_ADVISORY`; `edit` and Path B `--audit-existing` overlaps emit `MINOR_TEXT_TIGHTNESS` only |
| `PLACEHOLDER_TOKEN_DETECTED` | Literal whole-word `\b(TODO|TBD|FIXME|XXX|PLACEHOLDER)\b` in SVG text | Never false-triggers on scientific words (`ectodomain`, `methodological`, `orthodox`) |
| `UNTOUCHED_LAYER_CORRUPTED` | (Edit mode) Untouched `<g>` layer changed canonical XML SHA-256 hash | Uses `ET.canonicalize(..., strip_text=True)` so attribute-order or formatting whitespace re-serialization never causes false positives |
| `RENDERER_UNAVAILABLE_OR_EXPORT_FAILED` | Requested PDF/PNG export failed, `< 300 B`, or Pillow detected blank image | High-pixel PNGs (`>= 1000 px`) without `pHYs` DPI metadata pass cleanly |

### Advisory Warning Codes (`status` remains `"completed"`, exit code `0`)

- `UNVERIFIED_PARAMETER_ADVISORY`: Formatting/scale differences or parameters not listed verbatim in `source_facts`.
- `MISSING_MODALITY_LEGEND_ADVISORY`: Untyped/custom legend in `edit` or Path B `--audit-existing` mode.
- `BORDER_MARGIN_ADVISORY`: Non-rotated text sitting within `18–80 px` of/beyond viewBox border.
- `MINOR_TEXT_TIGHTNESS`: Minor text proximity (`0.32–0.48` in `build`, or existing text proximity in `edit`/Path B).
- `LOW_CONTRAST_SECONDARY_TEXT`, `LONG_LABEL_TEXT`, `UNCERTAINTY_ITEMS_PRESENT`, `FALLBACK_RENDERER_DASH_LIMITATION`, `CJK_FONT_FALLBACK_USED`, `DENSE_WHITESPACE_IMBALANCE`.

## 2. Exception & Edge-Case Playbooks

1. **Multi-Page Primary Papers (up to 100 pages)**: `inspect_case.py` writes full page-indexed text to `/app/work/<stem>_indexed_text.txt` without truncating deep biological methods/supplemental pages.
2. **Custom `output_contract` Fields**: Write grounded values into `/app/work/extra_contract_fields.json` (auto-loaded by `run_pipeline.py` in both Path A and Path B!) or pass `--extra-result-fields`.
3. **Bespoke / Complex Figure Layouts**: Use Path B (`--audit-existing --svg <path> [--source-svg <orig.svg>]`) so custom SVGs receive identical rendering, canonical layer-diff, calibrated QA, `figure_gold_standard.json/.md`, and zero-`null` `result.json` packaging.
