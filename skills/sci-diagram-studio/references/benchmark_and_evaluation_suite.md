# Reusable Benchmark Archetypes, Evaluation Criteria & Capability Boundaries

This reference provides a reusable 6-archetype verification suite (covering **Mode A**, **Mode B**, and **Mode C**) and gold-standard evaluation rubric for scientific schematic generation and editing, enabling independent researchers and evaluators to benchmark diagram fidelity, visual craft, edit preservation, and export compliance.

---

## 1. Six Reusable Scientific Schematic Benchmark Archetypes

| # | Archetype | Primary Mode & Inputs | Target Deliverable | Gold-Standard Pass Criteria |
|---|---|---|---|---|
| **B1** | **Hybrid Biological Mechanism + Mixed-Unit Source-Data Chart (`figure03`-class)** | Mode A (`diagram_engine.py`): Multi-page paper PDF + quantitative CSV/TSV with mixed units (`fold` vs `%`, or 3+ mixed series) | Multi-panel `(a)(b)` editable `.svg` (organelle compartments + PTM badges + auto dual-axis or faceted subplots), `.pdf`, 300 DPI `.png` | 100% source-traced entities/concentrations/timepoints; red T-bar (`-|`) inhibition; `arrow_through_header_collisions == 0`, `arrow_through_label_collisions == 0`, `mixed_unit_single_axis_warning == False`; chart & legend auto-sync 1:1 on CSV change. |
| **B2** | **Bespoke Composable Bio-Pathway with Transmembrane Receptor Slots** | Mode B (`svg_kit.py` + `--audit-existing`): Primary biological paper with custom spatial topology + quantitative CSV | Custom layered editable `.svg` via `DiagramCanvas` (`draw_bilayer_strip` with receptor slots, `draw_mitochondrion_capsule`, `draw_nucleus_envelope`, `draw_data_subplot`), `.pdf`, 300 DPI `.png`, `provenance_map.json` | Authentic spatial organelle architecture with zero schema rigidity; semantic `<g id="layer-...">` layers preserved; `text_overlap_pairs == 0`; passes full 14-point QA, `figure_gold_standard`, and `self_check.py`. |
| **B3** | **Forensic External SVG Surgical Revision (`figure02`-class)** | Mode C (`inspect_materials.py` `svg_inventory` + `svg_surgical.py` + `--audit-existing --starting-svg`): External Matplotlib/Inkscape/BioRender `.svg` with CSS `<style>`, `<defs><marker>`, `<tspan>`, wrong polarity, unsafe colors | Revised `.svg`, `.pdf`, `.png`, `svg_diff.json/.md`, `change_records.json` | Turn-1 `svg_inventory` maps every group/text/marker/style; targeted edits succeed (including cloned `<marker>` recoloring and geometric `<path>` T-bar polarity conversion); C14N SHA-256 proves `untouched_xml_preservation_pct == 100.0`, `untouched_groups_preserved == true`, `collateral_damage == false`. |
| **B4** | **CJK / Bilingual Mechanism & Kinetics Multi-Line Plot** | Mode A: Chinese/bilingual Markdown protocol + Chinese-header CSV (`温度 (°C)`, `转化率 (%)`) | Bilingual `(a)(b)` editable `.svg` + `.pdf` + `.png` | CJK font stack auto-resolved via `fc-list`; zero box overflow on CJK labels; catalysis (`-o`) & inhibition (`-|`) geometry crisp; 0–100% ticks & Okabe-Ito color+shape markers synchronized 1:1 with legend. |
| **B5** | **Multi-Subsystem Engineering / Physics / ML Architecture & Rollback** | Mode A + `edit_operations` + `--rollback-to`: Architecture manuscript + existing SVG with overlapping notes & missing feedback | Layered architecture `.svg`, `svg_diff.json`, `version_history.json` | Zero node overlap, unobstructed outer-corridor feedback bus, explicit `schematic_not_experimental_data: true` badge, byte-exact SHA-256 rollback verified. |
| **B6** | **Adversarial Integrity, Edge-Case & Degradation Stress** | Encrypted/corrupt/scanned PDFs, broken/raster-only SVGs, 11 injected defects, simulated unavailable renderer | Honest `qa_report.json`, `export_report.json`, `result.json` | 100% interception of real blockers (`unit_mismatch`, `relation_polarity_mismatch`, `legend_data_mismatch`, `collateral_edit_damage`, `phantom_figure_table_ref`) with zero false-positive `status="partial"` on harmless rounding/small icons/supplementary refs; honest `status="partial"` when renderer unavailable. |

---

## 2. Capability Boundaries vs. Alternatives

| Dimension | Raw Freehand LLM SVG | Manual GUI Tools (Illustrator / BioRender) | `sci-diagram-studio` (3-Mode Dual-Engine + Forensic QA) |
|---|---|---|---|
| **Biological Polarity & Organelle Craft** | Frequently confuses inhibition (`-|`) with activation (`->`) and draws boxy compartments | Accurate if drawn manually; no automated source verification | Explicit vector T-bar/arrow/catalysis/binding endpoints + bilayer strips (with receptor slots), double-membrane cristae mitochondrion capsules, nuclear envelopes & PTM badges + polarity QA |
| **Routing, Header Safety & Visual Craft** | Arrows slice through compartment headers, PTM badges, and edge labels | Requires manual dragging per edit | 4-corner header placement + obstacle-aware crossing-free ports + PTM-width port clearance + two-pass Bezier repulsion + measurable `visual_craft_metrics` |
| **Mixed-Unit Data Charts & Legend Sync** | Crushes `fold` and `%` onto one axis; hand-coded bar heights drift on table edits | Manual re-import and legend retyping | Pure-Python CSV/TSV/JSON/XLSX vector charts with auto color-matched Dual Y-Axes (2 mixed series) or stacked facets (3+ mixed series), SHA-256 provenance, and 1:1 legend sync |
| **External SVG Surgical Edits & Auditability** | Rewrites entire SVG, destroying untouched panels/styles and losing change logs | Editable, but lacks automated machine-readable C14N `svg_diff` or rollback proofs | Turn-1 `svg_inventory` + `svg_surgical.py` (works on ANY external SVG) + C14N SHA-256 `untouched_xml_preservation_pct` proof + versioned SHA-256 rollback |
| **Reproducible Headless Export & QA** | Often outputs unrendered SVG or flat raster PNG without font/contract checks | Desktop GUI required; not automatable in headless CI/containers | 6-tier headless PDF/PNG export (`rsvg`/`inkscape`/`chromium`/`cairosvg`/`pymupdf`/`soffice`), `fc-list` font audit, Pillow blank-image check, 14-point QA, zero-`null` `result.json` |

---

## 3. Recommended Local Verification Command

```bash
# 1. Verify deliverables against a case contract
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json

# 2. Verify submission package compliance (zero __pycache__ side effects)
python -B scripts/self_check.py --check-package .
```
