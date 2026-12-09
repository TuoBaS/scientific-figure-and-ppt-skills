---
name: biological-mechanism-pathway
description: Create or surgically edit publication-grade, layered editable SVG biological mechanism and signaling pathway diagrams (with vector PDF and high-DPI PNG exports) strictly grounded in source papers, notes, quantitative tables, or existing SVGs. Enforces species-aware gene/protein nomenclature, authentic subcellular compartments (phospholipid bilayer, transmembrane receptors, organelles, double-membrane nuclear envelope), SBGN activation vs T-bar inhibition vs PTM/translocation/hypothesized semantics, self-consistent legends & data encodings, provenance evidence maps, gold standard checklists, Path B bespoke SVG auditing (--audit-existing), and automated DOM+visual QA. Use when creating, editing, auditing, or exporting biological mechanism or signaling pathway diagrams from research materials.
---

# Biological Mechanism & Pathway Diagrammer (`biological-mechanism-pathway`)

Turn research papers (PDF), biological notes (`.md`/`.txt`), quantitative tables (`.csv`/`.tsv`/`.json`), or existing pathway `.svg` files into **verifiable, BioRender-grade, layered editable SVG mechanism diagrams** (+ vector `.pdf` and high-DPI `.png` previews) where every entity, PTM site, compartment, arrow, data encoding, and legend entry traces directly to source evidence.

- **Public Repo**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/biological-mechanism-pathway
- **Hard Boundaries**: Never fabricate entities, PTMs, or quantitative values absent from actual inputs. Never trust filenames over file contents. Do not run statistical reanalysis outside provided data. Disclose uncertain links, source conflicts, corrupt PDFs, or missing renderers honestly in `uncertainty`.

---

## Non-Negotiable Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, extracted text, tables, and existing `.svg` before authoring.
2. **Nomenclature & Entities**: Italicize genes (`entity_type: "gene"`, human *CCND1*, mouse *Akt1*); keep proteins/kinases/complexes upright (`AKT1`, `PI3K`). Avoid duplicate synonym nodes (`AKT1` vs `PKB`) in one compartment; record legacy names in `aliases`.
3. **Strict SBGN Polarity & Uncertainty**:
   - `activation`/`phosphorylation`/`transcription`: solid + filled triangle (`▶`), PTM badge (`P`/`Ub`/`Ac`/`Me`) + residue (`Ser473`, `Tyr705`).
   - `inhibition`/`repression`/`feedback_negative`: solid crimson + perpendicular **T-bar (`⊣`)** — NEVER use an arrowhead for inhibition.
   - `catalysis`: open circle (`○`); `binding`: dot pair (`●—●`); `translocation`: dashed teal + chevron across membranes.
   - `hypothesized`/`uncertain`: **MUST** set `evidence_strength: "hypothesized"` (dashed + `?` badge); never draw speculative links solid.
4. **Compartments & Legend**: Place transmembrane receptors on `plasma_membrane` (or organelle membrane) and DNA/genes in `nucleus` (or `mitochondrion`). Keep `legend.auto: true` and selectable `<text>` inside `<g id="layer-...">`.
5. **Zero `null` Contract & Early Checkpoint**: Within 64 requests / 900s, save a valid `/app/output/result.json` early (turns 4–6), ensure **0 `[CONTRACT_GAP]`** and **0 `null` `output_contract` fields**, and reserve `status: "partial"` strictly for genuine hard blockers or missing SVG renderers.

---

## Harbor Execution Protocol (Path A Default + Path B Bespoke SVG)

Paths: Skill `/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always run `python -B`.

### Step 1 — Preflight Inspection + Auto-Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` (`case_id`, `output_contract`, `mode`, species, language). Run:
```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/draft_pathway_spec.json \
  --render-pages --ocr-if-scanned
```
Inspect `/app/work/inspect/inspection_report.json` and `*_indexed_text.txt` (indexes up to 100 PDF pages) for exact symbols, PTMs, polarity, table columns, and SVG IDs.

### Step 2 — Choose Path A (Declarative) or Path B (`--audit-existing` Bespoke SVG)

**Path A (`pathway_spec.json` — Create or Structured Edit)**:
Refine `draft_pathway_spec.json` -> `/app/work/pathway_spec.json` (replace every `[FILL: ...]`). Inline schema keys:
- `entities[]`: `id`, `label`, `subtitle`, `entity_type` (`ligand`|`receptor_rtk`|`receptor_gpcr`|`receptor_channel`|`receptor`|`protein`|`kinase`|`enzyme`|`complex`|`transcription_factor`|`gene`|`mrna`|`metabolite`|`drug`|`cell`|`phenotype`), `compartment` (`extracellular`|`plasma_membrane`|`cytoplasm`|`mitochondrion`|`er`|`golgi`|`endosome`|`lysosome`|`vesicle`|`cell_synapse`|`nucleus`|`phenotype`), `ptms` (`[{"type":"P","site":"Ser473"}]`), `members`, `aliases`, `data`, `evidence_strength`, `provenance` (`{source_file, locator, quote}`), optional `tier`/`lane`.
- `interactions[]`: `id`, `source`, `target`, `interaction` (`activation`|`inhibition`|`phosphorylation`|`dephosphorylation`|`ubiquitination`|`acetylation`|`methylation`|`catalysis`|`binding`|`recruitment`|`translocation`|`transcription`|`cleavage`|`feedback_negative`|`feedback_positive`|`hypothesized`), `ptm_site`, `label`, `evidence_strength` (`verified`|`hypothesized`), `weight`, `provenance` (`{source_file, locator, quote}`).
- `data_encoding`: `node_color` (`{field, label, palette, vmin, vmax, source_file}`), `edge_width` (`{field, vmin, vmax}`), `node_significance` (`{field, source_file}`).
- `mode: "edit"` + `starting_svg` + `edit_operations[]`: `op` in `{rename_entity, update_text, recolor_entity, update_ptm, flip_edge_polarity, update_edge_interaction, add_entity, add_edge, remove_edge, remove_entity, update_legend, update_title_or_footer}` + `target_id`, `reason`, `locator`.
*(Shorthand normalizer also accepts `nodes`/`edges`, `from`/`to`, string `ptms`, CN/EN aliases.)*

```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/pathway_spec.json --work-dir /app/work \
  --out-dir /app/output --case-json /input/case.json
```

**Path B (`--audit-existing` — Bespoke Anatomy or Direct Complex SVG Edit)**:
For bespoke illustrations (CRISPR complex, multi-cell immune synapse, custom organelles, or direct XML editing of a complex `.svg`), author/edit `/app/output/pathway_diagram.svg` (retaining selectable `<text>` & `<g>` layers) and run:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --svg /app/output/pathway_diagram.svg \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json \
  --provenance-json /app/work/provenance.json
```
*(Optional: `--starting-svg <orig.svg>`, `--change-records-json`, `--extra-result-fields`, `--scale 2.5`. Auto-loads `/app/work/extra_contract_fields.json` if present!)*

### Step 3 — Closed-Loop QA & Zero-`null` Contract Check
Inspect `/app/output/qa_report.json` (and `/app/output/*.png` if vision is enabled):
1. Fix every hard blocker (`hard_blocker_count == 0`): `edge_polarity_contradiction`, `unverified_hypothesized_as_solid`, `missing_legend_entry`, `dangling_edge_reference`, `leftover_placeholder_prompt`, `svg_not_editable`, `blank_or_corrupt_render`, `data_encoding_mismatch`, `major_node_or_label_overlap`, `text_clipped_outside_viewbox`. Review `[HIGH_ADVISORY]` warnings (`unverified_entity_or_ptm`, `unverified_data_value`, `compartment_violation`).
2. On **`[CONTRACT_GAP]`**, write grounded non-`null` values to `/app/work/extra_contract_fields.json` (auto-loaded) and rerun Step 2 until `self_check_pass=True`, `hard_blocker_count=0`, `contract_gaps=[]`.

---

## Fallbacks & References
See `references/exception_playbook.md` (`hypothesized` dashed `?`; corrupt/encrypted PDF -> honest `partial`/`failed`; missing renderer -> `renderer_unavailable`, `partial`).
Refs: `references/pathway_spec.schema.json`, `references/evidence_map.schema.json`, `references/sbgn_and_nomenclature_guide.md`, `references/compartment_and_layout_guide.md`, `references/pathway_gold_standard_template.md`, `examples/illustrative_*.{json,md}` *(illustrative only)*.
