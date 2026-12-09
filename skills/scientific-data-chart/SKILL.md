---
name: scientific-figure-studio
description: "Source-bound scientific data chart generation, primary-source biological mechanism/schematic diagramming, and source-preserving SVG/script figure editing with editable vector export (SVG/PDF/300-DPI PNG), CJK+Latin font resolution, bidirectional primitive-to-source provenance, Path A declarative engine, Path B custom Matplotlib QA/packager, and 6-checkpoint automated QA."
---

# Scientific Figure Studio (科研数据图表生成与编辑 Skill)

## Scope & Hard Boundaries

- **In scope**:
  1. **Source-bound data charts (`mode: "chart"`)**: Single or multi-panel `(a), (b), (c)` publication charts (`line`, `bar`, `grouped_bar`, `stacked_bar`, `scatter`, `parity`, `box`, `violin`, `heatmap`, `pie`, `donut`, `dual_axis`, `dot_error`, `volcano`, `roc`, `forest`, `slope`, `step`, `area`) bound strictly to real input tables (`.csv`, `.tsv`, `.xlsx`, `.json`, `.md`).
  2. **Biological mechanism / schematic / flowchart diagrams (`mode: "diagram"`)**: Layered editable pathway, mechanism, or workflow figures grounded in primary biological sources (PDF/text/JSON) with compartments, typed nodes, activation/inhibition (`⊣`)/phosphorylation `(P)`/translocation edges, and per-element `source_anchor` citations.
  3. **Source-preserving surgical edits (`mode: "edit"`)**: Direct `.svg` XML DOM editing, auditable `.py` plot-script patching, or spec-diff re-styling keeping untouched geometry, data bindings, and editable `<text>` intact.
  4. **Custom bespoke figures (Path B `--audit-existing`)**: Full 6-checkpoint QA, gold-standard report, and zero-`null` Harbor packaging for specialized Matplotlib figures styled via `scripts/sci_style.py`.
- **Out of scope**: Do NOT alter statistical hypothesis choices, do NOT design experiments, and **NEVER fabricate, interpolate, or guess numbers, units, p-values, or biological entities** absent from `/input/` files.

## Harbor Runtime Contract & Budget Discipline

- **Paths**: Skill root `/skills/weekly-skill`, inputs `/input/case.json` + `/input/task.md` + source materials, scratch `/app/work`, final deliverables `/app/output/` (including `/app/output/result.json`).
- **Budget**: 64 requests / 900 s / 16,384 tokens per turn. **Run Step 1 immediately, save a valid checkpoint in `/app/output/` by turn 8–12, then inspect and refine.** Always invoke Python with `python -B`.

## Step 1: Forensic Input Inspection & Draft Skeleton (Always First)

Read `/input/task.md` and `/input/case.json`, then run the inspector to discover real filenames, SHA-256 digests, exact column names, units, missing values, PDF pages, existing SVG/script defects, CJK/Latin fonts, and `output_contract` keys:

```bash
python -B /skills/weekly-skill/scripts/inspect_inputs.py \
  --input-dir /input --work-dir /app/work --emit-skeleton
```

Inspect `/app/work/inspection_report.json` and `/app/work/draft_figure_spec.json`. For PDF primary sources, read full page-indexed text at `/app/work/<stem>_indexed_text.txt` (`pdf_sources[*].indexed_text_path`). `required_entities` starts as `[]` (suggestions in `_candidate_entities_hint`) — add ONLY verified domain entities.

## Step 2: Choose Path A (Fast Declarative) or Path B (Custom Bespoke)

### Path A — Declarative Spec (`chart` / `diagram` / `edit`, Recommended Default)

Edit `/app/work/draft_figure_spec.json` -> `/app/work/figure_spec.json` (schema: `/skills/weekly-skill/assets/figure_spec_schema.json`, presets: `/skills/weekly-skill/assets/journal_presets.json`, examples: `/skills/weekly-skill/references/examples_cookbook.md`), then run:

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

Key Path A rules:
- **Chart mode**: Bind exact `data_file` + columns; preserve units; set `aggregate` (`none`, `mean_sd`, `mean_sem`, `mean_ci95`, `median_iqr`) and state `error_type` + `n` in `caption`; keep bar baselines at `0` unless `baseline_override_justification` is disclosed; use colorblind-safe palettes (`okabe_ito`, `nature_npg`, `science_aaas`, `tol_bright`, `cell_bio`) and perceptually uniform colormaps (`viridis`, `cividis`, `RdBu_r`, `coolwarm`).
- **Diagram mode**: Specify `diagram.compartments`, `diagram.nodes` (exact casing, `italic` for genes/species), `diagram.edges` (`activates`, `inhibits`, `phosphorylates`, `modifies`, `binds`, `translocates`, `indirect`, `flow`, `feedback`), and per-element `source_anchor`.
- **Edit mode**: Set `edit.target_type` (`svg`, `script`, or `spec`) and explicit `operations` (`replace_text`, `recolor_palette`, `fix_fonts`, `set_element_attr`, `shift_element`, `add_annotation`, `replace_colormap`, `replace_code`, `set_field`).

### Path B — Custom Bespoke Matplotlib + Standalone QA & Packager

Use Path B when a case requires a highly specialized layout (e.g., contour/2D field, radar, inset zoom, hybrid data+schematic composite) that goes beyond Path A's 19 declarative chart/diagram types — **never fight a rigid schema**:

1. Write `/app/output/plot_reproduce.py` importing `sci_style` from `/skills/weekly-skill/scripts`:
   - Call `ctx = sci_style.apply_journal_style(journal="nature", palette="okabe_ito", need_cjk=...)` (auto-configures `Agg`, `svg.fonttype='none'`, `pdf.fonttype=42`, CJK+Latin fonts, Okabe-Ito cycle).
   - Export via `sci_style.save_publication_figure(fig, "/app/output", "figure_main", dpi=300)` and record bindings via `sci_style.write_source_mapping("/app/output", [...], elements)`.
2. Run your script (`python -B /app/output/plot_reproduce.py`), then audit and package with `--audit-existing`:

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --svg /app/output/figure_main.svg --pdf /app/output/figure_main.pdf \
  --png /app/output/figure_main.png --script /app/output/plot_reproduce.py \
  --mapping /app/output/source_data_mapping.json \
  --title "Exact Title" --caption "Mean +/- SD (n=...)" \
  --required-entities "EntityA,EntityB" \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

## Step 3: Post-Run QA, Zero-Null Contract & Visual Verification

1. **Exit code & blockers**: `run_pipeline.py` exits `0` (`status="completed"`) whenever `hard_blocker_count == 0`; non-blocking advisories never downgrade `status`. Fix any `[HARD_BLOCKER:...]` and re-run.
2. **Zero-`null` `output_contract`**: If stdout shows `[CONTRACT_GAP]`, write `/app/work/extra_contract_fields.json` (auto-loaded) or pass `--extra-result-fields '{"field": value}'` so `/app/output/result.json` has zero `null` values and every contract key populated. Pass `--export-pptx` if a `.pptx` slide deliverable is also requested.
3. **Visual check**: Inspect `/app/output/<basename>.png` and `qa_report.json` (`png_visual`, `svg_forensics`) for clipping, overlap, CJK glyph clarity, and multi-panel alignment.
4. **Honesty**: If source materials are genuinely missing/corrupt, keep `status="partial"` and document exact limits in `uncertainty`.

## Resources & Public Repository

- Public repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-data-chart
- Assets: `assets/journal_presets.json`, `assets/figure_spec_schema.json`, `assets/qa_checklist.json`
- Guides: `references/method_and_qa_guide.md`, `references/examples_cookbook.md`
