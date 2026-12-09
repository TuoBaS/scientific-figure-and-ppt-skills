---
name: biological-mechanism-pathway
description: Create or surgically edit publication-grade, layered editable SVG biological mechanism and signaling pathway diagrams (with vector PDF and high-DPI PNG exports) grounded in source papers, notes, quantitative tables, or existing SVGs. Enforces species gene/protein nomenclature, subcellular compartments (phospholipid bilayer, transmembrane receptors, organelles, nuclear envelope), SBGN activation vs T-bar inhibition vs PTM/translocation/hypothesized semantics, self-consistent legends & data encodings, provenance evidence maps, gold standard checklists, and automated DOM+visual QA. Use when creating, editing, auditing, or exporting biological mechanism or pathway diagrams.
---

# Biological Mechanism & Pathway Diagrammer (`biological-mechanism-pathway`)

Turn papers (PDF), biological notes (`.md`/`.txt`), quantitative tables (`.csv`/`.tsv`/`.json`), or existing `.svg` pathways into **verifiable, BioRender-grade, layered editable SVG mechanism diagrams** (+ vector `.pdf` & high-DPI `.png`) with full source provenance.

- **Public Repo**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/biological-mechanism-pathway
- **Hard Boundaries**: Never fabricate entities, PTMs, or values absent from inputs. Never trust filenames over contents. No statistical reanalysis outside provided data. Disclose uncertain links, source conflicts, corrupt PDFs, or missing renderers honestly in `uncertainty`.

---

## Non-Negotiable Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, extracted source text, tables, and any existing `.svg` before authoring.
2. **Nomenclature & Entities**: Italicize genes (`entity_type: "gene"`, human *CCND1*, mouse *Akt1*); keep proteins/kinases/complexes upright (`AKT1`, `PI3K`). Avoid duplicate synonym nodes (`AKT1` vs `PKB`) in one compartment; record aliases in `aliases`.
3. **Strict SBGN Polarity & Uncertainty**:
   - `activation`/`phosphorylation`/`transcription`: solid + filled triangle (`▶`), PTM badge (`P`/`Ub`/`Ac`/`Me`) + residue (`Ser473`, `Tyr705`).
   - `inhibition`/`repression`/`feedback_negative`: solid crimson + perpendicular **T-bar (`⊣`)** — NEVER draw inhibition as an arrowhead.
   - `catalysis`: open circle (`○`); `binding`: dot pair (`●—●`); `translocation`: dashed teal + chevron across membranes.
   - `hypothesized`/`uncertain`: **MUST** set `evidence_strength: "hypothesized"` (dashed + `?` badge); never draw speculative links solid.
4. **Compartments & Legend**: Place transmembrane receptors on `plasma_membrane` (or organelle membrane) and DNA/genes in `nucleus` (or `mitochondrion`). Keep `legend.auto: true` and selectable `<text>` inside `<g id="layer-...">`.
5. **Zero `null` Contract & Early Checkpoint**: Within 64 requests / 900s, save a valid `/app/output/result.json` early (turns 4–6), verify **0 `[CONTRACT_GAP]`** and **0 `null` `output_contract` fields**, and reserve `status: "partial"` strictly for hard blockers or missing SVG renderers.

---

## 3-Step Harbor Execution Protocol

Paths: Skill `/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always run `python -B`.

### Step 1 — Preflight Inspection + Auto-Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` (`case_id`, `output_contract`, `mode`, species, language), then run:
```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/draft_pathway_spec.json \
  --render-pages --ocr-if-scanned
```
Inspect `/app/work/inspect/inspection_report.json` and `*_indexed_text.txt` (up to 100 PDF pages) for exact symbols, PTMs, polarity, table columns, and existing SVG IDs.

### Step 2 — Author `/app/work/pathway_spec.json` (Create or Surgical Edit)
Refine `draft_pathway_spec.json` -> `/app/work/pathway_spec.json` (replace every `[FILL: ...]`). Compact inline schema:
- **`entities[]`**: `id`, `label`, `subtitle`, `entity_type` (`ligand`|`receptor_rtk`|`receptor_gpcr`|`receptor_channel`|`receptor`|`protein`|`kinase`|`enzyme`|`complex`|`transcription_factor`|`gene`|`mrna`|`metabolite`|`drug`|`cell`|`phenotype`), `compartment` (`extracellular`|`plasma_membrane`|`cytoplasm`|`mitochondrion`|`er`|`golgi`|`endosome`|`lysosome`|`vesicle`|`cell_synapse`|`nucleus`|`phenotype`), `ptms` (`[{"type":"P","site":"Ser473"}]`), `members`, `aliases`, `data`, `evidence_strength` (`verified`|`hypothesized`|`external_context`), `provenance` (`{source_file, locator, quote}`), optional `tier`/`lane`.
- **`interactions[]`**: `id`, `source`, `target`, `interaction` (`activation`|`inhibition`|`phosphorylation`|`dephosphorylation`|`ubiquitination`|`acetylation`|`methylation`|`catalysis`|`binding`|`recruitment`|`translocation`|`transcription`|`cleavage`|`feedback_negative`|`feedback_positive`|`hypothesized`), `ptm_site`, `label`, `evidence_strength` (`verified`|`hypothesized`), `weight`, `provenance` (`{source_file, locator, quote}`).
- **`data_encoding`**: `node_color` (`{field, label, palette, vmin, vmax, source_file}`), `edge_width` (`{field, vmin, vmax}`), `node_significance` (`{field, source_file}`).
- **Edit mode (`mode: "edit"` + `starting_svg`)**: `edit_operations[]` with `op` in `{rename_entity, update_text, recolor_entity, update_ptm, flip_edge_polarity, update_edge_interaction, add_entity, add_edge, remove_edge, remove_entity, update_legend, update_title_or_footer}` + `target_id`, `reason`, `locator` (preserves untouched SVG layers & writes `change_records` + `pathway_diff.json`).
*(Shorthand normalizer accepts `nodes`/`edges`, `from`/`to`, string `ptms`, and CN/EN aliases.)*

### Step 3 — One-Command Validate, Build/Edit, Render PDF/PNG, QA & Self-Check
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/pathway_spec.json --work-dir /app/work \
  --out-dir /app/output --case-json /input/case.json
```
*(Optional: `--svg-name <custom.svg>`, `--starting-svg <path>`, `--scale 2.5`, `--extra-result-fields <json_or_path>`. Auto-loads `/app/work/extra_contract_fields.json` if present.)*

Runs `validate_pathway.py` -> `build_pathway_svg.py` (`.svg` + `evidence_map` + `pathway_gold_standard` + `pathway_diff.json`) -> `render_and_audit.py` (6-tier `.pdf`/`.png` + DOM & Pillow QA + `/app/output/result.json`) -> `self_check.py`.

### Closed-Loop Refinement & Contract Check
Inspect `/app/output/qa_report.json` (and `/app/output/*.png` if vision is available):
1. Fix hard blockers (`hard_blocker_count == 0`): `edge_polarity_contradiction`, `unverified_hypothesized_as_solid`, `missing_legend_entry`, `dangling_edge_reference`, `leftover_placeholder_prompt`, `svg_not_editable`, `blank_or_corrupt_render`, `data_encoding_mismatch`, `major_node_or_label_overlap`, `text_clipped_outside_viewbox`. Review `[HIGH_ADVISORY]` warnings (`unverified_entity_or_ptm`, `unverified_data_value`, `compartment_violation`).
2. On **`[CONTRACT_GAP]`**, write grounded non-`null` values to `/app/work/extra_contract_fields.json` (auto-loaded) and rerun Step 3 until `self_check_pass=True`, `hard_blocker_count=0`, `contract_gaps=[]`.

---

## Fallbacks & References
- `references/exception_playbook.md`: uncertain links -> `hypothesized` dashed `?`; corrupt/encrypted PDF -> honest `partial`/`failed`; missing renderer -> `renderer_unavailable`, `partial`.
- `references/{pathway_spec.schema.json, evidence_map.schema.json, sbgn_and_nomenclature_guide.md, compartment_and_layout_guide.md, pathway_gold_standard_template.md, benchmark_and_eval_guide.md}`, `examples/illustrative_*.{json,md}` *(illustrative only)*.
