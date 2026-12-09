# Subcellular Compartments, Layout Topology & Data Encoding Guide

## 1. Biological Compartment Hierarchy (Top-to-Bottom)

`build_pathway_svg.py` automatically arranges compartments in canonical upstream-to-downstream spatial order:

1. **`extracellular`**: Soft sky tint (`#EEF7FC`). Hosts `ligand`, `cytokine`, extracellular `drug`/antibodies, and adjacent `cell` nodes.
2. **`plasma_membrane`**: Authentic **phospholipid bilayer** (opposing hydrophilic polar head rows + dual wavy hydrophobic tails) with automatic clean cutouts punched around transmembrane receptors:
   - `receptor_rtk`: Paired extracellular Y-lobes + twin transmembrane helices + paired intracellular kinase domains.
   - `receptor_gpcr`: Serpentine 7-TM transmembrane helix bundle.
   - `receptor_channel`: Paired transmembrane pore staves with central ion channel axis.
   - `receptor`: Generic/cytokine transmembrane cup receptor.
3. **`cytoplasm`**: Clean porcelain intracellular arena (`#FAFCFE`) with automatic topological tiering (`tier 0` near membrane -> downstream tiers) and barycenter horizontal alignment to minimize edge crossings.
4. **Nested Organelles (auto-placed cleanly inside right cytoplasm panel when referenced)**:
   - `mitochondrion`: Double-membrane capsule with authentic folded inner **cristae** invaginations.
   - `er` / `golgi`: Stacked concentric cisternae.
   - `endosome` / `lysosome` / `vesicle`: Double-rimmed lipid vesicle.
5. **`nucleus`**: Curved **double-membrane nuclear envelope** with **nuclear pore complexes (NPCs)** along the upper arc, hosting `transcription_factor` nodes above `gene` loci (rendered on a stylized **DNA double-helix strand** with italicized gene label and bent promoter arrow `↱`) and optional `mrna`.
6. **`phenotype`**: Clean bottom outcome strip (`#F8FAFC`) summarizing downstream biological/pathological outcomes (e.g., proliferation, survival, apoptosis, autophagy, drug resistance).

## 2. Feedback Loop & Obstacle-Avoidance Routing

- **Outer Feedback Channels**: Left and right margins (`46px` gutters) are reserved for `feedback_negative`, `feedback_positive`, and any upward-pointing edge (`target_y < source_y`), keeping the central signaling cascade completely readable.
- **Tier-Skipping Bowing**: Forward edges spanning multiple tiers automatically bow gently around intermediate nodes.
- **Layout Overrides**: Auto-layout requires zero manual coordinates, but you may optionally supply `tier` (integer row within compartment) or `lane` (numeric left-to-right order) on any entity to enforce a preferred parallel branch order.

## 3. Quantitative Data Encoding & Colorblind-Safe Palettes

Bind quantitative source tables (`.csv`/`.tsv`/`.json`) directly via `data_encoding`:
- **`node_color`**: Maps a numeric entity field (e.g. `log2fc`, `zscore`, `expression`) to fill color with automatic WCAG AA (`>= 4.5:1`) dark/light text contrast selection and an auto-generated segmented vector **Colorbar** in the Legend:
  - `blue_white_red`: ColorBrewer RdBu diverging (colorblind-safe; ideal for `log2FC` centered at 0).
  - `purple_white_teal`: Diverging PRGn-inspired palette.
  - `sequential_ylorrd` / `sequential_blues`: Sequential palettes for non-negative scores or abundance.
- **`edge_width`**: Maps numeric edge `weight` / `confidence` to `[1.6px, 4.6px]` with exact width scale ticks in the Legend.
- **`node_significance`**: Reads `p_value` / `fdr` on entities and displays `*` (`p<0.05`), `**` (`p<0.01`), `***` (`p<0.001`) badges paired with the Legend key.
