---
name: sci-diagram-studio
description: "Generate and surgically edit verifiable, publication-grade layered editable scientific diagrams (.svg) plus vector PDF and high-DPI PNG exports from papers (PDF), manuscripts (MD/TXT/LaTeX), data tables (CSV/TSV/JSON/XLSX), and existing SVGs. Combines a declarative schematic+dual-axis chart engine (Mode A), a composable BioRender-grade Python SVG kit (Mode B: svg_kit.py), and a forensic external SVG surgical editor with 100% C14N untouched-group preservation (Mode C: svg_surgical.py), backed by Turn-1 DOM/data inspection, visual craft diagnostics, figure gold standards, and zero-null Harbor result.json contracts."
---

# Scientific Diagram Studio (`sci-diagram-studio`)

Dual-engine publication scientific diagram toolkit delivering layered editable `.svg`, vector `.pdf`, 300 DPI `.png`, provenance maps, `figure_gold_standard.json/.md`, C14N `svg_diff.json/.md`, and zero-`null` Harbor `result.json`.

**Repo**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/sci-diagram-studio  
**Scope**: Biological pathways, cellular compartments, experimental workflows, architectures, source-data-bound dual-axis/faceted vector charts with 1:1 legends, and surgical edits on external `.svg` files. Not for statistical modeling, poster/cover design, or prose writing.

---

## 1. Scientific & Visual Craft Rules (Non-Negotiable)

1. **Primary Sources Only**: Read `/input/case.json`, `/input/task.md`, `inspection_report.json`, `*_indexed_text.txt`, CSV stats, and `*_svg_inventory.json` first. Never fabricate genes, proteins, concentrations, units, or data curves.
2. **Exact Polarity & Compartment Grammar**: Never draw inhibition/repression (`inhibit`/`block`/`repress`/`抑制`/`阻断`) with an activation arrow—ALWAYS use `inhibition` (`-|` red T-bar) or `indirect_inhibition` (`--|` dashed T-bar). Encode organelles/containment cleanly (bilayer ribbon, double-membrane mitochondrion/nucleus, nested `zones`).
3. **Header-Safe Routing & Mixed-Unit Chart Integrity**: Never route arrows through compartment header badges or other edge labels. Never plot incompatible units (e.g. `fold` vs `%`) or `> 5x` scales on one y-axis—use automatic **dual y-axes** (left/right color-matched) or **faceted subplots** bound 1:1 to real CSV/TSV/JSON/XLSX files.
4. **Source-Preserving Edits**: When revising an existing `.svg`, mutate ONLY target elements; verify `untouched_groups_preserved == true`, `collateral_damage == false`, and `untouched_xml_preservation_pct == 100` in `svg_diff.json`.
5. **Zero-`null` Contract & 2-Pass Loop (64 req / 900s)**: Complete Pass 1 early, inspect `qa_report.json` (`visual_craft_metrics`) and rendered `.png`, close any `[CONTRACT_GAP]` via `/app/work/extra_contract_fields.json` (auto-loaded), and polish in Pass 2.

---

## 2. Step 1 — Turn-1 Forensic Inspection (Always Run First, `python -B`)

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --render-pages --ocr-if-scanned --emit-skeleton
```
Inspect `/app/work/inspect/inspection_report.json`:
- `papers[]` & `*_indexed_text.txt` (up to 100 PDF pages extracted)
- `tables[]` (`column_stats`, `distinct_units`, `needs_dual_axis_or_facet`)
- `svg_inventory[]` & `*_svg_inventory.json` (every `<g>` id/hash, `<text>`/`<tspan>` coords/fill, `<path>`/`<line>`/`<marker>`, `<style>` classes)

---

## 3. Step 2 — Choose Mode A, Mode B, or Mode C

### Mode A — Declarative JSON Spec (Fast Structured Schematics & Data-Bound Charts)
Refine `draft_diagram_spec.json` -> `/app/work/diagram_spec.json` (supports `panels[]`, `zones[]` with `zone_style`: `extracellular`|`membrane_bilayer`|`cytoplasm`|`nucleus`|`mitochondrion`, `nodes[]` with `ptm_badge`, `edges[]` with header-safe routing, and `kind: "chart"` with auto dual-axis/faceted mixed-unit protection), then run:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/diagram_spec.json --work-dir /app/work --out-dir /app/output \
  --case-json /input/case.json --svg-name diagram.svg --dpi 300 --round 1
```

### Mode B — Composable `svg_kit.py` + `--audit-existing` (**RECOMMENDED for Complex Bio Papers / `figure03` / Custom Layouts**)
Import `svg_kit.py` directly in a short `/app/work/build_figure.py` for exact publication layout control with authentic organelles, custom waypoints, dual-axis CSV subplots, and automatic provenance:
```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
from svg_kit import DiagramCanvas
c = DiagramCanvas(1160, 680, title="...", subtitle="...", palette="bio_pathway", source_citation="Paper Fig. 3")
c.add_panel_frame("a", 28, 72, 610, 500, "(a)", "Signaling Mechanism")
c.draw_bilayer_strip("mem", 48, 175, 570, 20, "Plasma Membrane", slots=[(140, 220)], source_ref="Sec. 2.1")
c.draw_mitochondrion_capsule("mito", 48, 225, 570, 155, "Mitochondrion", label_align="right", source_ref="Sec. 2.2")
c.draw_nucleus_envelope("nuc", 48, 405, 570, 145, "Nucleus", label_align="right", source_ref="Sec. 2.3")
n1 = c.draw_node("pink1", 90, 275, 165, 62, "PINK1 / Parkin", "E3 ligase", role="process", ptm_badges=["+P Ser65", "Ub"], source_ref="Fig. 3")
n2 = c.draw_node("usp30", 345, 275, 165, 62, "USP30", "Deubiquitinase", role="inhibitor", shape="pill", source_ref="Fig. 3")
c.draw_edge("e1", n2["x"], n2["cy"], n1["x"]+n1["w"], n1["cy"], kind="inhibition", label="inhibits Ub", from_id="usp30", to_id="pink1", source_ref="Fig. 3")
c.add_panel_frame("b", 660, 72, 472, 500, "(b)", "Source-Data Quantification")
c.draw_data_subplot("b", 668, 108, 456, 452, "/input/data.csv", "Condition", ["Index (fold)", "Translocation (%)"], error_columns={"Index (fold)": "SD1"}, dual_axis="auto")
c.draw_legend(28, 586); c.draw_footer(664); c.save("/app/output/diagram.svg", "/app/work/prov.json")
```
Then render, audit, and package with full QA + gold standard + zero-`null` `result.json`:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --svg /app/output/diagram.svg --provenance-json /app/work/prov.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json --dpi 300 --round 1
```

### Mode C — Forensic External SVG Surgical Edit (**RECOMMENDED for Existing Organizer `.svg` Edits / `figure02`**)
Use `svg_inventory` from Step 1 to target exact element IDs/texts/colors with `svg_surgical.py` (Python API `SurgicalSVGEditor` or CLI `--ops-json`), preserving 100% untouched XML:
```bash
python -B /skills/weekly-skill/scripts/svg_surgical.py \
  --in-svg /input/source.svg --out-svg /app/output/diagram.svg \
  --ops-json /app/work/ops.json --diff-out /app/work/svg_diff.json --change-records-out /app/work/changes.json
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --audit-existing --svg /app/output/diagram.svg --starting-svg /input/source.svg \
  --svg-diff-json /app/work/svg_diff.json --change-records-json /app/work/changes.json \
  --work-dir /app/work --out-dir /app/output --case-json /input/case.json --dpi 300 --round 1
```

---

## 4. Step 3 — Mandatory 2-Pass Self-Critique & Final Verification

```bash
python -B /skills/weekly-skill/scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
1. **Check `qa_report.json`**: Confirm `hard_blocker_count == 0` AND inspect `visual_craft_metrics` (`arrow_through_header_collisions == 0`, `arrow_through_label_collisions == 0`, `mixed_unit_single_axis_warning == false`, `text_overlap_pairs == 0`, `untouched_xml_preservation_pct == 100`).
2. **Inspect rendered `/app/output/<stem>.png`** & cross-check every entity, arrow polarity, unit, and number against `/input`.
3. **Pass 2 Polish**: Fix any visual craft defect or `[CONTRACT_GAP]` (via `/app/work/extra_contract_fields.json`) and re-run `--round 2` until `self_check.py` returns `PASS`.

**Exception Handling (`references/exception_playbook.md`)**: Encrypted/corrupt PDF or unavailable renderer -> never fabricate data/exports; emit honest `partial`/`failed` with exact `uncertainty`.  
**References**: `references/diagram_spec.schema.json`, `references/provenance_map.schema.json`, `references/scientific_visual_grammar.md`, `references/journal_presets.json`, `references/figure_gold_standard_template.md`, `references/benchmark_and_evaluation_suite.md`, `examples/`.
