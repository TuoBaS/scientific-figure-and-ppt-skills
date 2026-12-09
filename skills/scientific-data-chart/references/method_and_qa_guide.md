# Scientific Figure Design, Biological Typography, and 6-Checkpoint QA Guide

## 1. Six Mandatory Verification Checkpoints

Every rendered or edited figure is audited across six rubric-aligned dimensions (`assets/qa_checklist.json`):

1. **Scientific Entities (`scientific_entities`)**
   - Preserve exact spelling, Greek letters (`α`, `β`, `γ`, `μ`, `Δ`), subscripts/superscripts, and casing of genes, proteins, compounds, species, and experimental groups from authoritative source files.
   - Biological typography convention: italicize gene symbols (e.g., *TP53*, *BRCA1*) and Latin species binomials (e.g., *Escherichia coli*, *Arabidopsis thaliana*); keep protein symbols upright (`TP53`, `p53`, `MAPK1`, `TNF-α`).
   - Populate `required_entities` in `figure_spec.json` so `audit_and_package.py` verifies every critical entity verbatim inside the exported SVG `<text>` tree.

2. **Spatial Relations (`spatial_relations`)**
   - Multi-panel figures use aligned GridSpec slots with bold upper-left panel tags (`a`, `b`, `c` for Nature; `A`, `B`, `C` for Science/Cell; `(a)`, `(b)` for IEEE/Chinese journals).
   - Mechanism diagrams respect subcellular containment (`Extracellular`, `Plasma Membrane`, `Cytoplasm`, `Nucleus`, `Mitochondrion`) and clip directed connectors strictly to node boundaries so arrowheads and inhibition T-bars (`⊣`) never collide with text.
   - Pure-Pillow edge checks and SVG `<text>` proximity checks flag tight margins or potential label collisions.

3. **Data Encoding (`data_encoding`)**
   - Zero-fabrication strict binding: every plotted bar, curve point, scatter dot, box summary, or heatmap cell binds directly to exact source file(s), column(s), and 1-based `row_indices` in `source_data_mapping.json`.
   - Bar charts MUST anchor their y-axis baseline at `0`. Starting above `0` triggers hard blocker `TRUNCATED_BAR_BASELINE` unless `baseline_override_justification` is provided and visibly annotated.
   - Use colorblind-safe discrete palettes (`okabe_ito`, `nature_npg`, `science_aaas`, `tol_bright`, `cell_bio`) and perceptually uniform continuous colormaps (`viridis`, `cividis`, `RdBu_r`, `coolwarm`). Avoid `jet`/`rainbow`.

4. **Legend & Annotations (`legend_annotations`)**
   - Every coordinate axis must display a clear physical/biological quantity AND measurement unit (e.g., `Concentration (μM)`, `Time (h)`). Dropping a unit present in the source table column triggers `MISSING_AXIS_LABEL_OR_UNIT`.
   - Multi-series figures must maintain strict 1-to-1 correspondence between legend labels and plotted series (`LEGEND_SERIES_MISMATCH`).
   - Whenever error bars or shaded bands appear, explicitly declare their meaning (`SD`, `SEM`, `95% CI`, `IQR`) and sample size `n` in the caption or panel annotation (`MISSING_ERROR_BAR_DEFINITION`).

5. **Editable Source (`editable_source`)**
   - Always configure `svg.fonttype='none'` and `pdf.fonttype=42` so text remains natively selectable and editable in Inkscape, Adobe Illustrator, CorelDRAW, and PowerPoint.
   - Deliver layered `.svg`, vector `.pdf`, `figure_spec.json`, `source_data_mapping.json`, and standalone `plot_reproduce.py`.

6. **Export Format (`export_format`)**
   - Raster previews (`.png`) must be rendered at `>= 300 DPI` with non-blank visual verification.
   - Any CJK text triggers automatic CJK font resolution (`fc-list` + `matplotlib.font_manager`) and `axes.unicode_minus=False`; if no CJK font exists in the container, `CJK_FONT_MISSING_TOFU_RISK` alerts honestly instead of silently shipping tofu boxes (`□□□`).

## 2. Hard Blockers vs. Advisory Warnings

- **Hard blockers** (`status="partial"`, exit code `2`): genuine scientific or deliverable failures (`MISSING_DELIVERABLE`, `NON_EDITABLE_VECTOR`, `LOW_DPI_RASTER`, `DATA_VALUE_MISMATCH`, `MISSING_AXIS_LABEL_OR_UNIT`, `LEGEND_SERIES_MISMATCH`, `TRUNCATED_BAR_BASELINE`, `MISSING_ERROR_BAR_DEFINITION`, `ENTITY_SPELLING_MISMATCH`, `BLANK_OR_CORRUPT_IMAGE`).
  - Equivalent scientific unit spellings (`ug/mL` == `μg/mL`, `uM` == `μM`, `degC` == `°C`, `sec` == `s`) and Greek/hyphen variants (`alpha` == `α`, `–` == `-`) are normalized automatically; dimensionless axes (`Fold Change`, `AUROC`, `Score`, `Normalized`, `Count`) are never false-blocked.
  - Wide raster PNGs (`width >= 1000 px`) lacking `pHYs` DPI metadata emit `DPI_METADATA_ADVISORY` rather than a hard blocker.
- **Advisory warnings** (`status="completed"`, exit code `0`): non-fatal craftsmanship hints (`RAINBOW_COLORMAP_ADVISORY`, `EDGE_CLIP_MARGIN_TIGHT`, `TEXT_OVERLAP_SUSPECT`, `SMALL_FONT_SIZE`, `MISSING_SAMPLE_SIZE_N`, `UNANCHORED_DIAGRAM_ELEMENT`, `CJK_FONT_MISSING_TOFU_RISK` when non-blank PNG rendered, `DPI_METADATA_ADVISORY`, `OPTIONAL_EXPORT_UNAVAILABLE`). Review and refine within budget without blocking valid deliverables.
