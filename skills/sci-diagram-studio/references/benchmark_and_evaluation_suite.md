# Reusable Benchmark Archetypes, Evaluation Criteria & Capability Boundaries

This reference provides a reusable 5-archetype verification suite and gold-standard evaluation rubric for scientific schematic generation and editing, enabling independent researchers and evaluators to benchmark diagram fidelity, edit preservation, and export compliance.

---

## 1. Five Reusable Scientific Schematic Benchmark Archetypes

| # | Archetype | Primary Inputs | Target Deliverable | Gold-Standard Pass Criteria |
|---|---|---|---|---|
| **B1** | **Hybrid Biological Mechanism + Source-Data Chart (`figure03`-class)** | Multi-page biological paper PDF + quantitative CSV/TSV table (`± SD`) | Multi-panel `(a)(b)` editable `.svg` (compartmentalized pathway with `membrane_bilayer`/`nucleus`/`mitochondrion` + PTM badges + CSV-bound grouped bar chart), `.pdf`, 300 DPI `.png` | 100% source-traced genes/concentrations/timepoints; inhibition drawn strictly with red T-bar (`-|`); 0 port crossings/label collisions; chart & legend auto-sync 1:1 when CSV changes (`data_source_sha256` updated). |
| **B2** | **Non-Destructive Surgical SVG Edit & Rollback** | Existing `.svg` containing outdated labels, inverted polarity, overlapping notes, and missing feedback loop | Revised `.svg`, `.pdf`, `.png`, `svg_diff.json/.md`, `version_history.json` | Targeted nodes/edges fixed (`activation -> inhibition` T-bar, outer-corridor feedback added, overlaps reflowed); canonical XML SHA-256 proves `untouched_groups_preserved == true` & `collateral_damage == false`; byte-exact SHA-256 rollback verified. |
| **B3** | **CJK / Bilingual Mechanism & Kinetics Multi-Line Plot** | Chinese/bilingual Markdown protocol + Chinese-header CSV (`温度 (°C)`, `转化率 (%)`) | Bilingual `(a)(b)` editable `.svg` + `.pdf` + `.png` | CJK font stack auto-resolved via `fc-list`; zero box overflow on CJK labels; catalysis (`-o`) & inhibition (`-|`) geometry crisp; 0–100% percentage ticks & Okabe-Ito color+shape markers synchronized 1:1 with legend. |
| **B4** | **Multi-Subsystem Engineering / Physics / ML Architecture** | Technical manuscript + architecture constraints | Layered horizontal architecture `.svg` with nested `zones`, `cylinder`/`stacked_cards`/`hexagon` primitives, outer-corridor feedback | Zero node overlap, distributed multi-port entries, unobstructed outer feedback bus, explicit `schematic_not_experimental_data: true` integrity badge. |
| **B5** | **Adversarial Integrity, Edge-Case & Degradation Stress** | Encrypted/corrupt/scanned PDFs, broken/raster-only SVGs, injected polarity/unit/phantom-ref/legend-mismatch bugs, simulated unavailable renderer | Honest `qa_report.json`, `export_report.json`, `result.json` | 100% interception of real scientific/structural blockers (`unit_mismatch`, `relation_polarity_mismatch`, `legend_data_mismatch`, `collateral_edit_damage`, `phantom_figure_table_ref`) with zero false-positive `status="partial"` on harmless rounding/small icons/supplementary refs; honest `status="partial"` when renderer unavailable. |

---

## 2. Capability Boundaries vs. Alternatives

| Dimension | Raw Freehand LLM SVG | Manual GUI Tools (Illustrator / BioRender) | `sci-diagram-studio` (Declarative + Surgical Engine) |
|---|---|---|---|
| **Biological Polarity & Compartment Grammar** | Frequently confuses inhibition (`-|`) with activation (`->`) and flattens compartments | Accurate if drawn manually; no automated source verification | Enforces explicit vector T-bar/arrow/catalysis/binding endpoints + BioRender-style `membrane_bilayer`/`nucleus`/`mitochondrion` compartments & PTM badges + automated polarity QA |
| **Arrow Routing & Label Collision** | Straight lines slash through boxes and labels frequently collide | Requires manual dragging per edit | Obstacle-aware crossing-free port ordering + two-pass Bezier path-vs-label repulsion + top `edge-labels-overlay` |
| **Source-Data Chart & Legend Sync** | Hand-coded bar heights drift from tables; must redraw on data edits | Manual re-import and legend retyping | Pure-Python CSV/TSV/JSON/XLSX vector charts with SHA-256 provenance and mathematical 1:1 legend auto-sync |
| **Local Surgical Edits & Auditability** | Rewrites entire SVG, breaking untouched layers and losing edit history | Editable, but lacks automated machine-readable `svg_diff` or rollback proofs | 14 atomic surgical ops + canonical XML SHA-256 `svg_diff.json/.md` zero-collateral-damage proof + versioned SHA-256 rollback |
| **Reproducible Headless Export & QA** | Often outputs unrendered SVG or flat raster PNG without font/contract checks | Desktop GUI required; not automatable in headless CI/containers | 6-tier headless PDF/PNG export (`rsvg`/`inkscape`/`chromium`/`cairosvg`/`pymupdf`/`soffice`), `fc-list` font audit, Pillow blank-image check, 14-point QA, zero-`null` `result.json` |

---

## 3. Recommended Local Verification Command

```bash
# 1. Verify deliverables against a case contract
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json

# 2. Verify submission package compliance (zero __pycache__ side effects)
python -B scripts/self_check.py --check-package .
```
