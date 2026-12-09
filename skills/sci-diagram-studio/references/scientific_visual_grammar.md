# Scientific Visual Grammar & Layout Rules

## 1. Relationship Polarity & Connector Semantics (Non-Negotiable)

| `relation_type` | Line Style | Endpoint Primitive | Scientific Meaning | Common Failure Prevented |
|---|---|---|---|---|
| `activation` | Solid | Filled dart arrowhead (`->`) | Direct promotion, upregulation, phosphorylation activation | Never use for inhibition |
| `inhibition` | Solid | Perpendicular T-bar (`-|`) | Direct repression, blockade, downregulation, antagonism | Prevents the #1 biology bug ("抑制画成激活") |
| `indirect_activation` | Dashed (`6,4`) | Filled dart arrowhead (`-->`) | Multi-step, inferred, or indirect positive regulation | Distinguishes direct vs indirect evidence |
| `indirect_inhibition` | Dashed (`6,4`) | Perpendicular T-bar (`--|`) | Feedback or multi-step repression | Clear negative feedback without crossing main track |
| `bidirectional` | Solid | Double arrowheads (`<->`) | Reversible reaction, equilibrium, reciprocal coupling | Avoids omitting backward flux |
| `binding` | Solid | Rotated diamond (`<>`) | Direct physical binding / protein-ligand complex | Distinguishes binding from enzymatic catalysis |
| `catalysis` | Solid | Open circle (`-o`) | Enzymatic catalysis / co-factor mediation | Clarifies catalytic vs stoichiometric step |
| `transport` / `flow` | Solid | Filled arrowhead (`->`) | Translocation across membranes, data/workflow sequence | Preserves upstream -> downstream order |
| `feedback` | Dashed (`6,4`) | Outer bus detour + arrowhead | Closed-loop control / iterative refinement | Routed outside main lane to eliminate box crossings |
| `association` | Dashed (`6,4`) | No endpoint marker | Non-directional correlation or reference link | Never implies false causality |

## 2. Structural Hierarchy & Compartment Encoding

- **Containment (`zones`)**: Subcellular compartments (Extracellular -> Plasma Membrane -> Cytoplasm -> Nucleus / Mitochondria) or architectural subsystems MUST be encoded via `zones` (with `zone_id` on member nodes and optional `parent_zone` for nesting), never flattened into equal sibling boxes.
- **Orientation**:
  - Use `layout: "top_to_bottom"` (or `"bio_compartment"`) for vertical cellular cascades (ligand outside cell -> membrane receptor -> cytosolic signaling -> nuclear transcription).
  - Use `layout: "left_to_right"` for experimental pipelines, neural/ML architectures, catalytic processes, and chronological workflows.

## 3. Colorblind-Safe Scientific Palettes & Contrast

- All built-in palettes (`nature_clean`, `bio_pathway`, `okabe_ito_colorblind`, `science_slate`, `monochrome_print`) use light pastel node fills paired with saturated borders and dark high-contrast text (WCAG AA `>= 4.5:1`), plus Wong/Okabe-Ito colorblind-safe chart series colors paired with distinct marker shapes (`circle`, `square`, `triangle`, `diamond`).
- Never encode critical polarity solely by red vs green color: `inhibition` ALWAYS pairs color with a distinct geometric T-bar (`-|`), and indirect links ALWAYS use dashed strokes (`6,4`).

## 4. Layered Editable SVG Structure

Every generated SVG preserves 8 semantic top-level `<g>` layers so reviewers or authors can edit individual elements in Inkscape, Adobe Illustrator, Figma, or `diagram_engine.py` without redrawing:
1. `layer-background` — explicit white canvas & panel frames
2. `layer-zones` — compartments / subsystem containers
3. `layer-connectors` — semantic `edge-*` groups with explicit vector endpoints & pill labels
4. `layer-nodes` — semantic `node-*` groups with `data-node-id`, `data-role`, `data-source-ref`
5. `layer-charts` — CSV/TSV/JSON/XLSX data-bound editable vector charts
6. `layer-annotations` — callouts and schematic/source provenance footer
7. `layer-legend` — 1:1 synchronized relation & data-series legend
8. `layer-title` — figure title, subtitle, and `(a)/(b)/(c)` panel headers
