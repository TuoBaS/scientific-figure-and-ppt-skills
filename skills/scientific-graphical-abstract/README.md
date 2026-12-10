# Scientific Graphical Abstract Skill (`scientific-graphical-abstract`)

**Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract

A dual-engine, source-bound, pure-Python Skill (v5.0.0) for generating, composing (`ga_kit.py`), and forensically editing **publication-ready scientific Graphical Abstracts** with layered editable SVG sources, vector PDF & high-DPI PNG exports, journal Table-of-Contents (TOC) thumbnail legibility simulation, grayscale print verification, `visual_craft_metrics`, and full element-level provenance auditing.

## Why This Skill Exists

General-purpose LLM plotting or image generation often fails in real scientific workflows:
- **Mini-poster cramming**: copying whole paper paragraphs or shrinking multi-panel figures until fonts become microscopic in journal TOC thumbnails.
- **Unverifiable or hallucinated data**: drawing schematic curves or inventing numbers that cannot be traced back to source PDFs or CSV tables.
- **Uneditable raster dead-ends**: returning a flat PNG/bitmap with no named layers or live text, forcing researchers to redraw from scratch when a journal requests an aspect-ratio change or unit fix.
- **Poor accessibility**: red-green conflicts that collapse in colorblind vision or grayscale journal proofs.

`scientific-graphical-abstract` solves all four with a reproducible vector architecture, strict source-grounding audits, surgical SVG editing, and TOC thumbnail legibility simulation.

## Directory Structure

```text
submission/
├── SKILL.md                           # Agent entry point & 3-step Harbor execution contract (Path A + Path B)
├── README.md                          # Usage, architecture, dependencies, and illustrative example
├── SUBMISSION.md                      # Challenge design report (好任务 / 好作品 / 好效果)
├── GITHUB_URL.txt                     # Public GitHub repository link for open verification
├── references/
│   ├── journal_specs.json             # Verified Elsevier/ACS/Nature/Cell/RSC/Wiley/Grant specs
│   ├── palettes.json                  # Colorblind-safe & grayscale-distinguishable editorial palettes
│   ├── visual_grammar.md              # Visual narrative economy, causal arrows, and edit rules
│   └── benchmark_and_qa_guide.md      # 5-scenario reusable mini-benchmark & capability boundary guide
├── templates/
│   ├── ga_spec_schema.json            # Canonical JSON schema for Create & Surgical Edit modes
│   └── minimal_example_spec.json      # Synthetic illustrative example spec (non-benchmark)
└── scripts/
    ├── ga_common.py                   # Presets, nice_ticks, C14N SHA-256, WCAG/colorblind science, normalizer
    ├── inspect_case.py                # 100-page PDF indexer, CSV/XLSX exact stats, forensic svg_inventory
    ├── ga_kit.py                      # Composable publication SVG library (GACanvas, motifs, nice-tick charts, ProvenanceTracker)
    ├── motif_library.py               # 20 domain motifs (incl. bio_signaling_cascade) + 5 nice-tick mini-chart types
    ├── build_ga_svg.py                # Deterministic layered SVG builder + CSV mean_sd/mean_sem binding
    ├── edit_ga_svg.py                 # Universal external SVG surgical editor + C14N SHA-256 preservation diff
    ├── render_and_audit.py            # 5-tier PDF/PNG renderer, TOC/grayscale simulator & visual_craft_metrics QA
    ├── run_pipeline.py                # 1-command E2E pipeline, qa_report.json & zero-null result.json assembler
    └── self_check.py                  # Packaging hygiene, UTF-8, LF, privacy, and syntax validator
```

## Dependencies & Renderer Chain

- **Core SVG creation, surgical editing, normalization, and QA**: Python `>= 3.9` standard library ONLY (zero NumPy/matplotlib ABI fragility).
- **PDF reading (optional graceful chain)**: `pymupdf` (`fitz`) -> `pypdf` -> `pdftotext`. Encrypted, corrupt, or scanned-empty PDFs are detected and reported honestly.
- **Vector PDF & high-DPI PNG export (automatic multi-tier fallback)**:
  1. `rsvg-convert` (librsvg CLI)
  2. `inkscape` CLI
  3. `cairosvg` Python package
  4. Headless Chromium / Google Chrome / Microsoft Edge / Playwright Chromium (`--headless=new`, full SVG 2.0 + CJK font support)
  5. `pymupdf` (`fitz`) native SVG->PDF & rasterizer
  6. Honest `renderer_unavailable` fallback (marks `status="partial"` without fabricating binary exports)
- **TOC thumbnail & grayscale print previews + DPI metadata**: `Pillow` (`PIL`).

## Quickstart & Minimal Illustrative Example

> **Notice**: `templates/minimal_example_spec.json` is a synthetic illustrative fixture demonstrating the CLI interface and output schema only. Always ground real runs strictly in `/input` case files.

### 1. Inspect Case Inputs & Generate Draft Skeleton

```bash
python3 -B scripts/inspect_case.py \
  --input-dir /input \
  --out /app/work/inspection_summary.json \
  --emit-skeleton /app/work/draft_ga_spec.json
```

### 2. Run Illustrative Create Mode Example

```bash
python3 -B scripts/run_pipeline.py \
  --spec templates/minimal_example_spec.json \
  --out-dir ./demo_out \
  --work-dir ./demo_work
```

Illustrative deliverables produced in `./demo_out/`:
- `graphical_abstract.svg` — Layered editable SVG (`layer-background`, `layer-header`, `layer-panels`, `layer-motifs`, `layer-data-charts`, `layer-kpis`, `layer-connectors`, `layer-legend-footer`, `layer-labels`)
- `graphical_abstract.pdf` — Real single-page vector PDF preserving selectable text
- `graphical_abstract.png` — Crisp high-DPI (`300 DPI`) raster preview
- `graphical_abstract_toc_thumb.png` — Realistic journal Table-of-Contents downscaled legibility preview
- `graphical_abstract_grayscale.png` — Grayscale print verification preview
- `provenance_map.json`, `audit_report.json`, `figure_gold_standard.json`, `figure_gold_standard.md`, `result.json`

### 3. Run Surgical Edit Mode (Source-Preserving Revision)

Prepare an edit spec referencing an existing `.svg`:

```json
{
  "mode": "edit",
  "case_id": "illustrative-edit-001",
  "journal_preset": "acs_toc",
  "edit_plan": {
    "source_svg": "./existing_draft.svg",
    "target_preset": "acs_toc",
    "operations": [
      {"op": "trim_text", "target_id": "verbose_note", "new_text": "pH 7.4, 37 C (n=6)", "reason": "Remove mini-poster prose"},
      {"op": "replace_text", "target_id": "kpi_val", "old_text": "94.5 mV", "new_text": "94.5%", "reason": "Fix unit per Table 2", "provenance": "Table 2"},
      {"op": "recolor_palette", "target_palette": "okabe_ito_clean", "reason": "Improve colorblind safety"},
      {"op": "resize_canvas", "target_preset": "acs_toc", "reason": "Adapt to ACS 8.25x4.45 cm TOC ratio"}
    ]
  }
}
```

Then run `scripts/run_pipeline.py --spec ./edit_spec.json --out-dir ./edit_out --work-dir ./edit_work`. Untouched layers and element IDs remain intact, and `change_records.json` + `svg_diff.json` log exact preservation ratio and word-count delta.

### 4. Run Mode B (`ga_kit.py` + `--mode audit-existing`) for Bespoke Primary-Biology Storyboards

When a study requires bespoke multi-compartment biological artwork or custom spatial composition beyond rigid card layouts, compose the SVG with `scripts/ga_kit.py` (`GACanvas` + `ProvenanceTracker`), then pass it through the full 5-tier rendering, TOC/grayscale simulation, `visual_craft_metrics`, and zero-`null` `result.json` pipeline:

```bash
python3 -B scripts/run_pipeline.py \
  --mode audit-existing \
  --svg ./custom_graphical_abstract.svg \
  --starting-svg ./original_draft.svg \
  --case-json /input/case.json \
  --source-dir /input \
  --out-dir ./audit_out \
  --work-dir ./audit_work
```

## Programmatic QA: Hard Blockers vs Advisory Warnings

- **Hard Blockers** (exit code `2`, `status="partial"`): `SVG_MISSING_OR_CORRUPT`, `NON_EDITABLE_TEXT`, `UNREPLACED_PLACEHOLDER`, `PHYSICAL_UNIT_MISMATCH`, `ASPECT_RATIO_MISMATCH` (>30% vs explicit preset), `MINI_POSTER_TEXT_OVERLOAD` (>350 words, create-only), `TOC_MICRO_FONT_UNREADABLE` (<=3.5 px), `SEVERE_OVERLAP_OR_CLIPPING` (create-only, >60 px), `SOURCE_EDIT_DESTRUCTIVE`, `RENDERER_UNAVAILABLE`, `EXPORT_MISSING`.
- **Advisory Warnings** (exit code `0`, `status="completed"`, logged for refinement): `UNVERIFIED_METRIC_ADVISORY`, `LOW_CONTRAST_ADVISORY`, `WORD_COUNT_SLIGHTLY_HIGH`, `TOC_FONT_SMALL`, `ASPECT_RATIO_NOTICE`, `MODERATE_CONTRAST`, `GRAYSCALE_SERIES_SIMILAR`, `COLORBLIND_PAIR_CLOSE`, `WHITESPACE_TIGHT`, `MINOR_BBOX_PROXIMITY`, `PNG_DPI_METADATA_ABSENT`.

## Self-Check & Hygiene Verification

```bash
python3 -B scripts/self_check.py
```

Verifies YAML frontmatter, file count/size limits, UTF-8 encoding, Unix LF line endings on `.py` files, JSON validity, syntax compilation in a temporary directory (zero `__pycache__` side effects), and absence of binary artifacts or sensitive paths.

## Limitations & Maintenance

- Complex 3D molecular ribbon renderings or custom photographic microscopy insets should be supplied as clean vector inputs or curated separately; this Skill focuses on crisp 2D scientific schematic motifs, causal pathways, and data-bound charts.
- When CJK text is used on minimal Linux containers without CJK system fonts installed, the SVG remains valid UTF-8 with complete CJK font-fallback stacks, while PNG rendering depends on available host fonts (`fc-list` status is reported by `inspect_case.py`).
