# QA Rubric, Hard Blockers vs Warnings & Exception Playbooks

## 1. Strict Separation of Hard Blockers and Advisory Warnings

`scripts/render_and_audit.py` and `scripts/run_pipeline.py` exit `0` (`status: "ok"`) whenever `hard_blocker_count == 0`. Advisory warnings are logged for optional refinement and **never** downgrade a valid deliverable to `status: "partial"`.

### Hard Blocker Codes (`status -> "partial"`, exit code `2`)

| Code | Trigger Condition | Remediation |
|---|---|---|
| `SVG_MISSING_OR_INVALID_XML` | Output `.svg` missing or malformed XML | Fix spec/edit op and rebuild SVG |
| `NON_EDITABLE_OUTPUT` | Zero editable `<text>` nodes, raster-only `<image>` wrapper, or missing `<g>` layers | Use native vector SVG generation; never flatten text to paths |
| `DISCONNECTED_OR_DANGLING_FLOW` | Flow `source` or `target` entity ID does not exist, or path geometry is empty | Fix entity ID spelling or remove dangling flow |
| `UNVERIFIED_OR_MISMATCHED_PARAMETER` | SVG numeric+unit parameter contradicts `source_facts` in the same physical dimension (e.g., `532 μm` vs source `532 nm`) | Correct the unit or number to match actual input material |
| `MISSING_MODALITY_LEGEND` | `>= 2` rendered modalities without `<g id="layer-legend">`, or legend omits an active modality | Keep `show_legend: true` or sync legend in edit mode |
| `SEVERE_TEXT_OVERLAP_OR_CLIPPING` | Text clipped outside `viewBox` by `> 12 px`, or two text elements overlap with ratio `> 0.45` | Shorten verbose label, adjust `(row, col)`, or use `translate_element` |
| `UNTOUCHED_LAYER_CORRUPTED` | (Edit mode) A `<g>` layer not targeted by `edit_ops` changed SHA-256 hash | Restrict `edit_ops` to target IDs/layers only |
| `RENDERER_UNAVAILABLE_OR_EXPORT_FAILED` | Requested PDF/PNG export failed, file `< 300 B`, or Pillow detected a blank image | Check available renderer tier; if none installed, report honestly as `partial` |

### Advisory Warning Codes (`status` stays `"ok"`, exit code `0`)

- `LOW_CONTRAST_SECONDARY_TEXT`: Non-white text with WCAG contrast `< 4.5` against white.
- `LONG_LABEL_TEXT`: Single `<text>` line `> 95` characters (consider moving details into `sublabel` or `insets`).
- `UNCERTAINTY_ITEMS_PRESENT`: Reminder that missing source details were explicitly disclosed in footer & metadata.
- `FALLBACK_RENDERER_DASH_LIMITATION`: Rendered via `pymupdf` fallback where dashed lines rasterize solid (the editable `.svg` source retains exact `stroke-dasharray`).
- `CJK_FONT_FALLBACK_USED`: CJK characters detected while font discovery found no verified local CJK font.
- `DENSE_WHITESPACE_IMBALANCE`: Rendered PNG ink coverage ratio `< 1.5%` or `> 72%`.

## 2. Exception & Edge-Case Playbooks

1. **Corrupt or Password-Protected PDF Input**: `inspect_case.py` catches exceptions cleanly, logs `pdfs[].ok = false` + `error`, and continues parsing all remaining files without crashing. If the primary PDF is unreadable, record the exact error in `limits` and `uncertainties` rather than guessing missing parameters.
2. **Missing Component Specs or Ambiguous Connections**: Never fabricate omitted pressures, models, or flow links. Represent only source-supported entities/flows and list every ambiguity in `uncertainties` (rendered in the amber footer strip and `figure_gold_standard.md`).
3. **Conflicting Source Descriptions**: Record both conflicting statements with exact `source_ref` locations in `uncertainties` and state which primary section was depicted.
4. **No SVG Rasterizer Installed**: `render_and_audit.py` exhausts `rsvg-convert -> inkscape -> cairosvg -> headless browser -> pymupdf` and returns `renderer_unavailable` honestly (`status: "partial"`, hard blocker `RENDERER_UNAVAILABLE_OR_EXPORT_FAILED`) while preserving the valid editable `.svg`, `diagram_ir.json`, and `figure_gold_standard.json/.md`.
5. **Custom `output_contract` Fields**: If `run_pipeline.py` prints `[CONTRACT_GAP]`, re-run with `--extra-result-fields` supplying grounded values for the listed field names so `result.json` has zero unresolved or `null` contract keys.
