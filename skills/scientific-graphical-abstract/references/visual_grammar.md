# Scientific Graphical Abstract Visual Grammar & Design Rules

A Graphical Abstract is **NOT** a shrunken paper figure and **NOT** a cluttered mini-poster. It is a single-page visual narrative that communicates **Problem -> Method / Mechanism -> Key Quantitative Result -> Conclusion (with conditions)** at a glance while preserving full source traceability and editability.

## 1. Visual Narrative Economy (What Goes ON the Figure vs Caption)

| Keep ON the Graphical Abstract | Move to Caption / Provenance Notes |
|---|---|
| 1 concise headline or none on compact TOC canvases | Full paper title, author list, affiliations, grants |
| Core scientific entities (exact names & spatial compartments) | Minor reagents, buffer recipes, instrument serial numbers |
| Causal/mechanistic flow arrows (`activation ->`, `inhibition -|`, `transport =>`) | Full step-by-step experimental protocol prose |
| 1-3 verified headline KPIs with exact units and comparison baseline | Full statistical tables with 20+ rows |
| 1 compact source-bound mini-chart (bar, line, scatter, or heatmap) | Multi-panel subplots crammed with tiny 5 pt axes |
| Essential scope/condition tag (e.g., `pH 7.4, 37 C, n=6`, `in vivo`) | Detailed caveats, hyperparameters, supplementary derivations |

**Word Budget Discipline** (excluding pure numeric chart ticks/values):
- Compact TOC (`acs_toc`, `rsc_toc`): target `<= 75-80` words (hard ceiling `130-135`).
- Wide banners (`elsevier_wide`, `wiley_toc`): target `<= 95` words (hard ceiling `165`).
- Full-page / 16:9 / 1:1 (`nature_banner`, `cell_square`, `grant_overview`): target `<= 110-115` words (hard ceiling `190-195`).
- Avoid paragraph walls: keep every single text callout to `<= 12-16` words (hard ceiling `25` words/block; short noun phrases or metric badges, never multi-sentence abstracts).

## 2. Scientific Entity & Spatial Fidelity

- **Never mislabel or swap entities**: Copy exact gene, protein, ligand, catalyst, material formula, or algorithm module names from the primary source files.
- **Respect spatial containment and hierarchy**:
  - Biology: `Extracellular -> Plasma Membrane (Receptor/Channel) -> Cytoplasm -> Organelle/Nucleus`.
  - Chemistry/Electrochemistry: `Substrate/Reactant -> Active Catalytic Site / Interface -> Intermediate -> Product`; `Anode | Electrolyte/Separator | Cathode`.
  - Devices/Sensing: `Target Analyte -> Recognition Layer -> Transducer -> Readout Signal`.
  - Computational/AI: `Raw Input/Cohort -> Representation/Encoder -> Core Model/Mechanism -> Validated Output`.
- **Respect causal direction**:
  - Use solid arrowhead (`->`) for activation, conversion, transport, or workflow progression.
  - Use flat T-bar (`-|`) for biological inhibition, suppression, or blocking.
  - Use dashed arrow (`-->`) for indirect, feedback, or putative regulation — never present speculative links as confirmed direct mechanisms.

## 3. Data Encoding, Colorblind Safety & Grayscale Print Rules

- **Strict Source Binding**: Every number, bar height, line coordinate, error bar (`+/- SD/SEM`), p-value badge, and unit plotted MUST trace directly to an inspected CSV/TSV/JSON table or verbatim paper text. **Never fabricate schematic curves or invent error bars.**
- **Double Encoding for Accessibility**:
  - Pair distinct hues from colorblind-safe palettes (`nature_biomed`, `cell_molecular`, `acs_materials`, `okabe_ito_clean`, `viridis_data`) with distinct **luminance, line dash style, marker shape, or fill pattern** so grayscale prints remain 100% unambiguous.
  - Maintain WCAG contrast `>= 4.5:1` for body text and `>= 3.0:1` for large headers/badges.
- **Complete Scientific Annotations**:
  - Always include physical units (`%`, `mV`, `uM`, `mA cm^-2`, `ms`, `nm`, `fold`) on data axes and KPI callouts.
  - Include a compact legend whenever 2+ color/shape encodings appear.
  - Include a labeled scale bar or spatial scope cue when depicting microscopic/nanoscale entities and the source provides a physical scale.
  - Preserve key experimental/inference **validity conditions** (e.g., temperature, pH, cohort size `n`, model dataset, species) so condensing the abstract does not overclaim generality.

## 4. Layout & TOC Thumbnail Legibility

- **Reading Order**: Strictly left-to-right (`1 -> 2 -> 3` or `1 -> 2 -> 3 -> 4`) on landscape canvases, top-to-bottom on tall canvases, and clockwise/2-tier top-to-bottom on 1:1 square canvases.
- **Focal Hierarchy**: Give the core innovation / mechanism panel the strongest visual weight (~40-46% width in a 3-panel landscape layout), flanked by concise Problem/Context on the left (~25-28%) and Verified Result/Conclusion on the right (~28-32%).
- **TOC Print Survivability**: Journal tables of contents shrink figures down to `8.0-11.2 cm` physical width (~`300-420 px` on web). Ensure minimum content font scales to `>= 6.0-6.5 pt` at print size and stays crisply legible in the simulated `*_toc_thumb.png` preview.

## 5. Editable Source & Source-Preserving Edit Discipline

- **Always deliver layered editable SVG** with semantic `<g id="layer-...">` groups and live `<text>` elements (never outline/flatten text to `<path>`).
- **Deterministic Reproducibility**: Same `ga_spec.json` produces structurally identical, byte-consistent SVG output.
- **Surgical Edit Mode (`edit_ga_svg.py`)**:
  - When asked to revise or adapt an existing `.svg`, preserve all untouched layers, element IDs, vector motifs, and transforms.
  - Apply minimal targeted operations (`replace_text`, `recolor_palette`, `resize_canvas`, `trim_text`, `translate_layer`, `inject_badge`, etc.) and emit `change_records.json` + `svg_diff.json` documenting exact before/after state and preservation ratio.
