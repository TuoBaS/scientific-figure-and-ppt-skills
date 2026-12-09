# Pathway Gold Standard Verification Template

Every completed biological mechanism or signaling pathway run must satisfy all 6 verification pillars recorded in `pathway_gold_standard.json` and `pathway_gold_standard.md`:

## 1. Entity & Nomenclature Fidelity
- [ ] Every biological entity traces to a concrete source file/page/table (`evidence_map.json`) or is explicitly flagged `hypothesized` / `external_context`.
- [ ] Genes use `entity_type: "gene"` and render in *italic*; proteins/kinases/complexes render upright.
- [ ] Synonym collisions (e.g. `AKT1` vs `PKB`) are resolved and recorded in `aliases`.
- [ ] Every PTM badge (`P`, `Ub`, `Ac`, `Me`) and residue site (`Ser473`, `Thr308`, `Tyr705`) matches the source text.

## 2. Causal Polarity & Uncertainty Honesty
- [ ] Activation / phosphorylation / transcription edges use solid lines with filled arrowheads (`▶`).
- [ ] Inhibition / repression / negative feedback edges use crimson lines with perpendicular **T-bars (`⊣`)**.
- [ ] Translocation edges use dashed lines crossing compartment boundaries.
- [ ] Proposed / hypothesized / uncertain links use `evidence_strength: "hypothesized"` (dashed + `?` badge) and are never disguised as confirmed solid arrows.

## 3. Spatial & Subcellular Realism
- [ ] Transmembrane receptors (`receptor_rtk`, `receptor_gpcr`, `receptor_channel`, `receptor`) span `plasma_membrane` (or organelle membrane) cleanly with bilayer cutouts.
- [ ] Upstream-to-downstream signaling flows cleanly (`extracellular -> plasma_membrane -> cytoplasm/organelles -> nucleus -> phenotype`).
- [ ] Feedback loops route cleanly through outer margin gutters without obscuring central cascades.

## 4. Legend & Quantitative Data-Encoding Consistency
- [ ] Every interaction style, entity glyph, color scale, stroke-width scale, and significance symbol drawn on the canvas appears identically in the Legend.
- [ ] All quantitative values (`log2FC`, `p_value`, `FDR`, `IC50`, edge weights) trace verbatim to provided source tables/papers.

## 5. Editable Source & Multi-Format Export Quality
- [ ] Layered editable `.svg` preserves semantic `<g id="layer-...">`, `data-*` attributes, and selectable `<text>` elements.
- [ ] Vector `.pdf` (with extractable text) and high-DPI `.png` preview render cleanly with `hard_blocker_count == 0` and zero major node overlaps or clipped text.
- [ ] In `edit` mode, untouched elements remain intact and every modification is logged in `change_records` and `pathway_diff.json`.

## 6. Harbor Output Contract Compliance
- [ ] `/app/output/result.json` contains `case_id`, honest `status`, `sources`, `uncertainty`, `change_records`, and **zero `null` required `output_contract` fields** (`contract_gaps == []`).
