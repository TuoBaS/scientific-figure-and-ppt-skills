---
name: biological-mechanism-pathway
description: "Create or surgically edit publication-grade, layered editable SVG biological mechanism and signaling pathway diagrams (with vector PDF and high-DPI PNG exports) grounded in papers, notes, quantitative tables, or external SVGs. Supports 3 modes — Mode A declarative BioRender JSON builder, Mode B composable pathway_kit.py studio for bespoke primary biology (immune synapses, CRISPR, multi-organelle topologies), and Mode C universal external SVG surgical editor with C14N XML SHA-256 preservation. Enforces gene/protein nomenclature, SBGN activation vs T-bar inhibition, deduplicated legends, provenance maps, and 2-pass visual QA."
---

# Biological Mechanism & Pathway Studio (`biological-mechanism-pathway`)

Turn papers (PDF), biological notes (`.md`/`.txt`), quantitative tables (`.csv`/`.tsv`/`.json`), or external `.svg` diagrams into **verifiable, BioRender-grade, layered editable SVG figures** (+ vector `.pdf` & high-DPI `.png`) with full source provenance.

- **Public Repo**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/biological-mechanism-pathway
- **Hard Boundaries**: Never fabricate entities, PTMs, or numeric values absent from inputs. Never trust filenames over file contents. No statistical reanalysis outside provided data. Disclose uncertain links, conflicts, corrupt PDFs, or missing renderers honestly in `uncertainty`.

---

## Core Scientific Rules (All 3 Modes)

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, extracted PDF text (<= 100 pages), table stats (`mean`/`sd`/`n`/`log2FC`), and `*_svg_inventory.json` before drawing/editing.
2. **Nomenclature**: Italicize genes (`font-style="italic"`, human *CCND1*, mouse *Akt1*); keep proteins/kinases/complexes upright (`AKT1`, `PI3K`). Avoid duplicate synonyms (`AKT1` vs `PKB`); record aliases.
3. **Strict SBGN Polarity & Uncertainty**: `activation`/`phosphorylation`/`transcription` -> solid + filled triangle (`▶`) + PTM badge (`P`/`Ub`/`Ac`/`Me` + site); `inhibition`/`repression`/`feedback_negative` -> bold crimson solid + perpendicular **T-bar (`⊣`)**; `translocation` -> dashed teal + chevron; `hypothesized`/`uncertain` -> **dashed + `?` badge** (never solid).
4. **Compartments, Deduplicated Legend & Editability**: Span transmembrane receptors across bilayers; place DNA/genes in nucleus; keep deduplicated 1:1 legends & selectable `<text>` inside semantic `<g id="layer-...">`.
5. **Zero `null` Contract & Early Checkpoint**: Within 64 requests / 900s, save valid `/app/output/result.json` early (turns 4–6), verify **0 `[CONTRACT_GAP]`**, and use `status: "partial"` strictly for hard blockers or missing renderers.

---

## Step 1 — Turn-1 Preflight & Forensic SVG Inventory (All Modes)

Paths: Skill `/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always run `python -B`.

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_pathway_spec.json --render-pages --ocr-if-scanned
```
Read `inspection_report.json`, `*_indexed_text.txt` (<=100p), and `*_svg_inventory.json` (exact `viewBox`, CSS, fonts, markers, layers, `<text>` & vectors for external SVGs).

---

## Step 2 — 3-Mode Routing (Mode A / Mode B / Mode C)

| Case Type | Mode | Command |
|---|---|---|
| Standard signaling cascade / quantitative `log2FC` pathway | **Mode A** | `pathway_spec.json` -> `run_pipeline.py --spec ...` |
| Complex bespoke biology (`figure03`: immune synapse, CRISPR RNP, multi-cell/custom organelles) | **Mode B** | `pathway_kit.py` script -> `run_pipeline.py --audit-existing` |
| Edit ANY external `.svg` (`figure02`, BioRender, Inkscape, Illustrator, Matplotlib) | **Mode C** | `run_pipeline.py --starting-svg /input/<orig>.svg --surgical-ops /app/work/ops.json` |

### Mode A — Declarative BioRender JSON Builder (`pathway_spec.json`)
Refine `draft_pathway_spec.json` -> `/app/work/pathway_spec.json` (replace `[FILL: ...]`). Inline keys:
- `entities[]`: `id`, `label`, `subtitle`, `entity_type` (`ligand`|`receptor_rtk`|`receptor_gpcr`|`receptor_channel`|`receptor`|`protein`|`kinase`|`enzyme`|`complex`|`transcription_factor`|`gene`|`mrna`|`metabolite`|`drug`|`cell`|`phenotype`), `compartment` (`extracellular`|`plasma_membrane`|`cytoplasm`|`mitochondrion`|`er`|`golgi`|`endosome`|`lysosome`|`vesicle`|`cell_synapse`|`nucleus`|`phenotype`), `ptms` (`[{"type":"P","site":"Ser473"}]`), `members`, `aliases`, `data`, `evidence_strength`, `provenance` (`{source_file, locator, quote}`), `tier`/`lane`.
- `interactions[]`: `id`, `source`, `target`, `interaction` (`activation`|`inhibition`|`phosphorylation`|`dephosphorylation`|`ubiquitination`|`acetylation`|`methylation`|`catalysis`|`binding`|`recruitment`|`translocation`|`transcription`|`cleavage`|`feedback_negative`|`feedback_positive`|`hypothesized`), `ptm_site`, `label`, `evidence_strength`, `weight`, `provenance`.
- `data_encoding`: `node_color` (`{field, label, palette, vmin, vmax, source_file}`), `edge_width`, `node_significance`.
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/pathway_spec.json --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```

### Mode B — Composable `pathway_kit.py` Studio + `--audit-existing`
Write `/app/work/draw_bio.py` importing `PathwayCanvas` (auto-writes SVG + `/app/work/provenance.json`):
```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
from pathway_kit import PathwayCanvas
c = PathwayCanvas(1440, 860, case_id="case_03", title="Immune Checkpoint Blockade", species="human")
c.tracker.add_source("paper.pdf", "pdf", pages=6)
c.draw_compartment("tumor", 36, 94, 420, 680, "Tumor Cell", fill="#FEF2F2", stroke="#DC2626")
c.draw_plasma_membrane_bilayer(456, 120, 44, 620, cutouts=[(230, 290), (410, 470)], vertical=True)
c.draw_compartment("tcell", 560, 94, 500, 680, "CD8+ T Cell", fill="#EFF6FF", stroke="#2563EB")
c.draw_nucleus(610, 520, 400, 220, "T-Cell Nucleus")
c.draw_protein_node("pdl1", 425, 440, "PD-L1", entity_type="ligand", provenance={"locator": "Fig. 3"})
c.draw_protein_node("pd1", 625, 440, "PD-1", entity_type="receptor", provenance={"locator": "Fig. 3"})
c.draw_drug_node("mab", 525, 330, "Anti-PD-1 mAb", provenance={"locator": "p.4"})
c.draw_gene_node("ifng", 810, 650, "IFNG", provenance={"locator": "Fig. 3"})
c.draw_interaction_arrow("e1", "pdl1", "pd1", "inhibition", provenance={"locator": "Fig. 3"})
c.draw_interaction_arrow("e2", "mab", "pd1", "inhibition", label="Blocks", provenance={"locator": "p.4"})
c.draw_sbgn_legend(1090, 94, 320, colorbar={"label": "log2FC", "vmin": -2, "vmax": 2})
c.save("/app/output/pathway_diagram.svg", provenance_path="/app/work/provenance.json")
```
```bash
python -B /app/work/draw_bio.py && python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --svg /app/output/pathway_diagram.svg --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```

### Mode C — Forensic External SVG Surgical Edit (`svg_surgical.py`)
Use `*_svg_inventory.json` to write `/app/work/ops.json` (`op`: `replace_text`, `rename_entity`, `recolor_entity`, `flip_polarity`, `add_ptm_badge`, `add_legend_item`, `normalize_fonts`, `remove_element`; match `target_id`/`inkscape:label`/`match_text`/`regex_text`/`selector` + `reason`, `locator`):
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --starting-svg /input/original.svg --surgical-ops /app/work/ops.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```
*(Computes exact C14N XML SHA-256 `untouched_xml_preservation_pct` & `pathway_diff.json`.)*

---

## Step 3 — Mandatory 2-Pass Visual Self-Critique & Contract Closure

1. **Pass 1**: Read `qa_report.json` (`hard_blocker_count`, `visual_craft_metrics`: `duplicate_legend_entries`, `edge_badge_collisions`, `text_overlap_pairs`, `untouched_xml_preservation_pct`) + visually inspect `/app/output/*.png`.
2. **Pass 2**: Fix EVERY hard blocker (`hard_blocker_count == 0`) and visual collision; on **`[CONTRACT_GAP]`**, write grounded non-`null` values to `/app/work/extra_contract_fields.json` (auto-loaded!) and rerun until `self_check_pass=True`, `hard_blocker_count=0`, `contract_gaps=[]`.

## References & Examples
`references/{pathway_spec.schema.json, evidence_map.schema.json, sbgn_and_nomenclature_guide.md, compartment_and_layout_guide.md, pathway_gold_standard_template.md, benchmark_and_eval_guide.md, exception_playbook.md}`, `examples/illustrative_*.{json,md}` *(illustrative)*.
