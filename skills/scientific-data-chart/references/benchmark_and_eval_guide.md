# Scientific Figure Benchmark Archetypes & Evaluation Reference

> **Purpose**: Reusable benchmark design, 6-checkpoint gold-standard rubric, and comparative boundary guide for independent verification of `scientific-figure-studio` across scientific plotting, primary-source biological diagramming, and source-preserving editing workflows. All benchmark archetypes below are **illustrative synthetic validation patterns**, not hidden evaluation cases.

---

## 1. Six Reusable Scientific Figure Benchmark Archetypes

| Archetype | Task Scope | Primary Input Types | Key Scientific Risks Caught |
|---|---|---|---|
| **A1. Multi-Panel Quantitative Journal Figure (`source_value_chart`)** | Kinetics curves (`mean_ci95` band) + grouped bar with raw replicate dots, SD error bars, and significance brackets | Multi-file replicate CSV/TSV/XLSX | Value drift vs source rows, missing error-bar meaning or `n`, truncated bar baseline, suptitle/caption overlap |
| **A2. Biomedical Analytical Gallery** | `volcano` (`-log10(p)`), `roc` (trapezoidal AUC), `forest` (asymmetric 95% CI + null line), `step` (Kaplan-Meier), `heatmap` (0-centered diverging), `scatter`/`parity` (`regression_line` OLS `r`/`R²`), `slope`, `area` | Wide & tidy CSV/JSON tables | Rainbow/`jet` colormaps, legend collision on volcano corners, cramped rotated x-ticks, rounded derived-value false alarms |
| **A3. Primary-Source Biological Mechanism (`figure03`)** | Multi-compartment pathway (`Extracellular`, phospholipid `membrane`, `dashed` `Nucleus`) with typed italic/upright entities and causal edges (`->`, `⊣`, `(P)`, dashed translocation) | Multi-page primary PDF / Markdown literature excerpts | Unread late PDF pages (fixed via `<stem>_indexed_text.txt`), hallucinated entities, gene/species italicization errors, edge-label/box collisions |
| **A4. Source-Preserving Surgical Edit** | Direct `.svg` XML DOM editing (typo fix, unit restoration, rainbow->Okabe-Ito recolor, font repair, legend shift) & `.py` Matplotlib script patching with unified diff | Existing draft `.svg` or legacy `.py` script | Outlined non-editable `<path>` text, destructive full redraws losing untouched geometry, missing before/after `change_records.json` |
| **A5. Bilingual / CJK Publication Figure** | Chinese titles, axis labels with units (`温度 (°C)`, `转化率 (%)`), legends, captions, and Chinese `output_contract` fields | UTF-8/GBK CSV with CJK labels | Tofu boxes (`□□□`), broken Unicode minus signs, thin/unreadable CJK font weights |
| **A6. Adversarial Defect & Robustness Suite** | Tampered `plotted_value`, dropped physical unit, undisclosed truncated bar baseline, entity typos (`TP52` vs `TP53`), `NA`/empty rows, empty CSV, stripped `pHYs` DPI metadata, missing `matplotlib`/`openpyxl` | Synthetic defective specs & edge-case files | Silent scientific errors passing QA vs false-positive `partial` downgrades on valid dimensionless axes or equivalent units (`ug/mL` == `μg/mL`) |

---

## 2. Six-Checkpoint Gold-Standard Scoring Matrix

Every pipeline run writes `figure_gold_standard.json`, `figure_gold_standard.md`, `qa_report.json`, and `source_data_mapping.json`:

| Checkpoint | Automated Verification Criterion | Hard Blocker vs Advisory Boundary |
|---|---|---|
| `scientific_entities` | Exact entity spelling check with Greek/hyphen normalization (`alpha` == `α`) + per-element `source_anchor` tracking | Hard-blocks curated domain entity typos (`TP52` vs `TP53`); demotes boilerplate English phrases to advisory |
| `spatial_relations` | GridSpec alignment, compartment clamping, short horizontal edge-label lift, volcano top-legend separation, auto-30° long x-tick rotation, pure-Pillow 2 px border ink check | Advisories (`EDGE_CLIP_MARGIN_TIGHT`, `TEXT_OVERLAP_SUSPECT`) trigger layout polish without self-sabotaging valid deliverables |
| `data_encoding` | Independent source file re-read (`mean`, `median`, `sum`, `count`, `min`, `max`, `pct`, `log2`, `log10`, `neg_log10`, `1e-3` rel. tol.) + zero-baseline bar enforcement | Hard-blocks genuine value mismatches (`DATA_VALUE_MISMATCH`) and undisclosed truncated bar baselines (`TRUNCATED_BAR_BASELINE`) |
| `legend_annotations` | Unit preservation with scientific equivalence (`ug/mL` == `μg/mL`, `degC` == `°C`) + dimensionless exemption + legend-series parity + error-bar meaning check across caption & SVG text | Hard-blocks dropped physical units, contradictory legends, and unexplained error bars; allows Tufte direct-labeled curves |
| `editable_source` | `svg.fonttype='none'` (`<text>` count > 0, valid XML), `pdf.fonttype=42`, deterministic SVG `id`s, portable `plot_reproduce.py` with SHA-256 digest verification | Hard-blocks malformed SVG or outlined-to-path text (`NON_EDITABLE_VECTOR`) |
| `export_format` | `.svg`, `.pdf`, `>=300 DPI .png` (plus optional `.pptx` 16:9 editable slide), pure-Pillow readability & non-blank ratio check, CJK+Latin font resolution | Hard-blocks missing files, blank renders, or truly low-res PNG (`<600 px`); demotes missing `pHYs` header on wide PNGs (`>=1000 px`) to advisory |

---

## 3. Capability Boundary vs. Base Agent & Raw Matplotlib Scripts

| Dimension | Base Agent / Ad-Hoc Matplotlib | `scientific-figure-studio` (Single Golden Path) |
|---|---|---|
| **Turn-1 Readiness** | Must inspect files manually, write 100–200 lines of plotting boilerplate, debug layout collisions over multiple rounds | `inspect_inputs.py` extracts grouped stats, full PDF text/tables, external `svg_inventory`, and script summaries + Clear 3-Mode Routing (Mode A declarative, Mode B `sci_style.py` composable helpers, Mode C C14N surgical edit) |
| **Source-to-Primitive Traceability** | None — plotted bars/points have no verifiable link back to source CSV rows or PDF pages | Deterministic SVG `id`s + bidirectional `data_provenance.json` (`by_element`, `by_source_column`, `by_source_row`) independently re-verified against disk |
| **Editability & Reproducibility** | Often exports raster-only PNG, outlines text to paths, or breaks untouched SVG layers during revision | Native `<text>` SVG + TrueType PDF + 300 DPI PNG + grayscale print-check PNG + standalone `reproduce_figure.py` + C14N `svg_diff.json` (`100%` untouched XML preservation) |
| **Failure Resilience** | Crashes on missing `openpyxl`, NumPy/Matplotlib ABI errors, missing CJK fonts, or `NA` strings | Pure-stdlib `.xlsx` & SVG fallbacks, `fc-list` CJK+Latin auto-discovery, clean `NA` exclusion with exact valid `n` |
