---
name: biological-mechanism-pathway
description: Create or surgically edit publication-grade, layered editable SVG biological mechanism and signaling pathway diagrams (with vector PDF and high-DPI PNG exports) strictly grounded in source papers, notes, quantitative source tables, or existing SVG diagrams. Enforces species-correct gene/protein nomenclature, authentic subcellular compartments (phospholipid bilayer, transmembrane receptors, organelles, double-membrane nuclear envelope with DNA loci), SBGN-aligned activation vs T-bar inhibition vs PTM/translocation/hypothesized semantics, self-consistent legends & data encodings, provenance evidence maps, pathway gold standard checklists, Path B bespoke SVG auditing (--audit-existing), and automated DOM+visual QA. Use when creating, editing, auditing, or exporting biological mechanism or signaling pathway diagrams from research materials.
---

# Biological Mechanism & Pathway Diagrammer (`biological-mechanism-pathway`)

Convert research papers (PDF), biological notes (`.md`/`.txt`), quantitative source tables (`.csv`/`.tsv`/`.json`), or existing pathway `.svg` files into **verifiable, BioRender-grade, layered editable SVG mechanism diagrams** (+ vector `.pdf` and high-DPI `.png` previews) where every entity, PTM site, compartment, causal arrow, data encoding, and legend entry traces directly to source evidence.

- **Public Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/biological-mechanism-pathway
- **Hard Boundaries**: Never fabricate genes, proteins, PTM sites, or quantitative values (`log2FC`, `p-value`, `IC50`) absent from actual inputs. Never trust filenames over file content. Do not run statistical reanalysis or experimental design outside provided materials. Disclose missing directionality, source contradictions, corrupt PDFs, or missing renderers honestly in `uncertainty`.

---

## Non-Negotiable Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, extracted source text, tables, and any existing `.svg` before authoring entities or edges.
2. **Nomenclature & Entity Fidelity**: Italicize genes (`entity_type: "gene"`, human *CCND1*, mouse *Akt1*); keep proteins/kinases/complexes upright (`AKT1`, `PI3K`). Avoid duplicate synonym nodes (`AKT1` vs `PKB`) in the same compartment; record aliases in `aliases`.
3. **Strict SBGN Polarity & Uncertainty**:
   - `activation` / `phosphorylation` / `transcription`: solid line + filled triangle (`▶`), with PTM badge (`P`, `Ub`, `Ac`, `Me`) and verified residue (`Ser473`, `Tyr705`).
   - `inhibition` / `repression` / `feedback_negative`: solid crimson line + perpendicular **T-bar (`⊣`)** — NEVER draw inhibition as an arrowhead.
   - `catalysis`: open circle (`○`); `binding`: dot pair (`●—●`); `translocation`: dashed teal path + chevron crossing membranes.
   - `hypothesized` / `uncertain`: **MUST** set `evidence_strength: "hypothesized"` (dashed + `?` badge). Never draw proposed/speculative mechanisms as solid confirmed arrows.
4. **Physical Compartment Realism**: Place transmembrane receptors (`receptor_rtk`, `receptor_gpcr`, `receptor_channel`, `receptor`) on `plasma_membrane` (or organelle membrane) — NEVER floating in `nucleus` or `extracellular`. Place DNA/genes inside `nucleus` (or `mitochondrion`).
5. **Legend, Data & Editability Consistency**: Keep `legend.auto: true` so drawn symbols and data colorbars (`log2FC`, stars, edge weights) match the canvas 1:1. Always retain selectable `<text>` nodes in semantic `<g id="layer-...">` layers.
6. **Zero `null` Contract Keys & Early Checkpoint**: Within Harbor's 64-request / 900s budget, save a valid checkpoint in `/app/output/result.json` early (turns 4–6), verify **0 `[CONTRACT_GAP]`** and **0 `null` required `output_contract` fields**, and use `status: "partial"` strictly for genuine hard blockers or missing SVG renderers.

---

## Harbor Execution Protocol (Path A Default + Path B Bespoke SVG)

Paths: Skill at `/skills/weekly-skill`, inputs at `/input/`, scratch at `/app/work/`, outputs at `/app/output/`. Always run Python with `python -B`.

### Step 1 — Preflight Inspection + Auto-Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` to confirm `case_id`, `output_contract` keys, mode (`create` vs `edit`), species, and language. Run:

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_pathway_spec.json \
  --render-pages --ocr-if-scanned
```
*(Pass `--pdf`, `--text`, `--table`, or `--starting-svg` if files live outside `/input`.)*

Read `/app/work/inspect/inspection_report.json` and `/app/work/inspect/*_indexed_text.txt` to confirm exact symbols, PTMs, causal verbs, compartments, table columns, and existing SVG IDs.

### Step 2 — Choose Path A (Declarative, Default) or Path B (Bespoke/Direct SVG)

- **Path A (Standard Signaling / Mechanism Pathways & Structured SVG Edits)**:
  Refine `/app/work/draft_pathway_spec.json` -> `/app/work/pathway_spec.json` (replace every `[FILL: ...]`). Populate `entities`, `interactions` (with `provenance.locator` & `quote`), optional `data_encoding`, or `mode: "edit"` + `starting_svg` + `edit_operations`. Run:
  ```bash
  python -B /skills/weekly-skill/scripts/run_pipeline.py \
    --spec /app/work/pathway_spec.json \
    --work-dir /app/work \
    --out-dir /app/output \
    --case-json /input/case.json
  ```
- **Path B (`--audit-existing` Escape Hatch — Bespoke Anatomy or Direct Complex SVG Edit)**:
  When a case requires custom biological illustrations beyond declarative node-edge JSON (e.g., CRISPR ribonucleoprotein anatomy, multi-cell immune synapse, custom organelle architecture, or direct XML editing of a complex journal `.svg`), author or directly edit `/app/output/pathway_diagram.svg` (preserving editable `<text>` & semantic `<g>` layers) and run:
  ```bash
  python -B /skills/weekly-skill/scripts/run_pipeline.py \
    --audit-existing \
    --svg /app/output/pathway_diagram.svg \
    --work-dir /app/work \
    --out-dir /app/output \
    --case-json /input/case.json \
    --provenance-json /app/work/provenance.json
  ```
  *(Optional: `--starting-svg <orig.svg>`, `--change-records-json <changes.json>`, `--extra-result-fields <json_or_path>`, `--scale 2.5`.)*

Both paths automatically execute 6-tier `.pdf`/`.png` rendering (`rsvg-convert -> inkscape -> cairosvg -> chromium/playwright -> pymupdf`), SVG DOM + Pillow visual QA, `evidence_map.json/.md`, `pathway_gold_standard.json/.md`, `pathway_diff.json` (when editing), `/app/output/result.json`, and `self_check.py`.

### Step 3 — Closed-Loop Refinement & Zero-`null` Contract Check
Inspect `/app/output/qa_report.json` (and `/app/output/*.png` if vision is enabled):
1. Fix **every** hard blocker (`hard_blocker_count == 0`): `edge_polarity_contradiction`, `compartment_violation`, `unverified_entity_or_ptm`, `unverified_data_value`, `unverified_hypothesized_as_solid`, `missing_legend_entry`, `dangling_edge_reference`, `leftover_placeholder_prompt`, `major_node_or_label_overlap`, `text_clipped_outside_viewbox`, `svg_not_editable`, `blank_or_corrupt_render`, `data_encoding_mismatch`.
2. If stdout prints **`[CONTRACT_GAP]`**, pass `--extra-result-fields /app/work/extra_fields.json` with grounded non-`null` values and rerun Step 2 until `self_check_pass=True`, `hard_blocker_count=0`, and `contract_gaps=[]`.

---

## Exception Fallbacks & References
See `references/exception_playbook.md`:
- **Uncertain Direction**: Use `interaction: "hypothesized"` (`evidence_strength: "hypothesized"`, dashed + `?`) + `uncertainty`.
- **Corrupt / Encrypted PDF**: Never guess; emit `"partial"` (with companion notes) or `"failed"` with reason in `uncertainty`.
- **No SVG Renderer**: Deliver full editable `.svg` + provenance; honestly outputs `render_status: "renderer_unavailable"`, `status: "partial"`.
- **Refs & Examples**: `references/pathway_spec.schema.json`, `references/evidence_map.schema.json`, `references/sbgn_and_nomenclature_guide.md`, `references/compartment_and_layout_guide.md`, `references/pathway_gold_standard_template.md`, `examples/illustrative_*.{json,md}` *(illustrative only)*.
