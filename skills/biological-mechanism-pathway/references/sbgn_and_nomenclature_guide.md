# SBGN Interaction Semantics & Biological Nomenclature Guide

## 1. Species-Aware Gene vs. Protein Nomenclature

| Species | Gene / DNA Locus (`entity_type: "gene"`) | Protein / Kinase (`protein`, `kinase`, `transcription_factor`) | Example |
|---|---|---|---|
| **Human** | ALL-CAPS *Italic* | ALL-CAPS Upright | *TP53* / *CCND1* (gene) vs. TP53 / CCND1 (protein) |
| **Mouse / Rat** | Title-case *Italic* | ALL-CAPS Upright (or Title-case per journal) | *Trp53* / *Akt1* (gene) vs. TRP53 / AKT1 (protein) |
| **Protein Complexes** | N/A | Upright complex name + constituent subunits in `members` | `PI3K` (`members: ["p85", "p110"]`), `mTORC1`, `NF-κB` (`p50`, `p65`) |
| **Phospho- / Modified Forms** | N/A | Upright protein + explicit PTM badge & verified residue | `AKT` + `ptms: [{"type": "P", "site": "Ser473"}]` |

### Synonym & Homonym Disambiguation
- Record legacy aliases in `aliases` (e.g. `AKT1` with `aliases: ["PKB", "AKT"]`; `TP53` with `aliases: ["p53"]`; `MAPK1` with `aliases: ["ERK2"]`) so the validator both matches source text mentions and alerts you if two synonymous nodes are accidentally drawn separately in the same compartment.
- When both a **gene** (e.g. *MYC* in `nucleus`) and its **protein** product (MYC in `cytoplasm`/`nucleus`) appear in the same mechanism, assign distinct `entity_type` (`"gene"` vs `"transcription_factor"` / `"protein"`) and distinct `id`s (`myc_gene` vs `myc_protein`).
- Only populate `canonical_id` (HGNC, UniProt, KEGG, ChEBI) when verified from the input materials or standard curated reference; never fabricate IDs.

## 2. Canonical SBGN-Aligned Interaction Semantics

| `interaction` Value | Polarity | Line Style | Endpoint Glyph | PTM / Badge | Biological Meaning |
|---|---|---|---|---|---|
| `activation` | positive | Solid `#1E3A5F` | Filled triangle (`▶`) | None | Stimulation, activation, induction |
| `inhibition` | negative | Solid `#C53030` | Perpendicular **T-bar (`⊣`)** | None | Repression, blockade, antagonism |
| `phosphorylation` | positive | Solid `#1E3A5F` | Filled triangle (`▶`) | Amber `P` (+ site) | Kinase phosphorylation (e.g. `Ser473`, `Tyr705`) |
| `dephosphorylation` | negative | Solid `#B83280` | T-bar (`⊣`) | Rose `-P` | Phosphatase removal of phosphate group |
| `ubiquitination` | negative | Solid `#6B46C1` | Filled triangle (`▶`) | Violet `Ub` | Poly-/mono-ubiquitination tagging |
| `acetylation` | positive | Solid `#0F766E` | Filled triangle (`▶`) | Teal `Ac` | Lysine acetylation |
| `methylation` | neutral | Solid `#9D174D` | Filled triangle (`▶`) | Rose `Me` | Histone or protein methylation |
| `catalysis` | positive | Solid `#047857` | **Open circle (`○`)** | None | Enzymatic conversion (e.g. PIP2 → PIP3) |
| `binding` | neutral | Solid `#4338CA` | Dot pair (`●—●`) | None | Physical binding / dimerization / complex assembly |
| `recruitment` | positive | Solid `#2563EB` | Open chevron (`>`) | None | Membrane or scaffold docking / recruitment |
| `translocation` | neutral | **Dashed** `#0D7377` | Open chevron (`>`) | None | Subcellular transport (e.g. cytoplasm → nucleus) |
| `transcription` | positive | Solid `#4F46E5` | Filled triangle (`▶`) | Gene promoter `↱` | Transcriptional activation of target gene |
| `cleavage` | negative | **Dashed** `#9B2C2C` | Cross + arrow (`✕▶`) | None | Proteolytic cleavage or proteasomal degradation |
| `feedback_negative` | negative | Solid `#C53030` | **T-bar (`⊣`)** (outer loop) | None | Negative feedback loop routed cleanly along margin |
| `feedback_positive` | positive | Solid `#0F766E` | Triangle (`▶`) (outer loop) | None | Positive feedback loop routed cleanly along margin |
| `hypothesized` | uncertain | **Dashed** `#64748B` | Triangle or T-bar per `polarity` | Slate `?` | Proposed, putative, or direction-uncertain link |

### Evidence Calibration Rule
- **Verified (`evidence_strength: "verified"`)**: Directly demonstrated or explicitly stated as established in the source materials -> rendered solid (or dashed teal for verified translocation).
- **Hypothesized (`evidence_strength: "hypothesized"`)**: Described with hedging language (`may`, `putative`, `hypothesized`, `proposed`, `可能`, `推测`, `尚待验证`) -> **MUST** be rendered dashed with `?` badge.
