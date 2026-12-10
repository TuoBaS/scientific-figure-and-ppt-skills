# Reusable Benchmark Suite, Gold-Standard Criteria & Capability Boundaries

This guide provides five reusable scientific diagramming benchmark tasks, a six-checkpoint gold-standard evaluation rubric, and explicit capability boundaries comparing this Skill against unassisted base Agents and general-purpose diagramming tools (Mermaid, Draw.io, PowerPoint).

---

## 1. Five Reusable Benchmark Tasks (Covering Modes A, B & C)

| Task ID | Domain & Mode | Input Archetype | Core Verification Focus |
|---|---|---|---|
| **BM-01** | **Multi-Modality Experimental Apparatus** (Mode A `apparatus`) | Multi-page experimental Methods PDF + BOM (`nm`, `mW`, `sccm`, `K`, `V`, `M`) | 1-to-1 entity/parameter traceability, >=4 distinct physical channels (`optical_beam`, `fluid_gas_flow`, `electrical_power`, `control_data_signal`, `waste_exhaust`), directional & bidirectional arrows, local zoom inset, modality-synchronized Legend, explicit disclosure of unspecified valve/model details |
| **BM-02** | **Phased Bilingual Technical Roadmap** (Mode A `technical_roadmap`) | Research proposal / grant draft (Chinese + English) | Multi-phase swimlanes with balanced vertical alignment, stage objectives & deliverables, numbered tasks (`1.1`–`4.2`), explicit `decision_gate` diamond with semantic emerald `Pass` / rose `Iterate` branch pills, outer-gutter closed-loop feedback bus, CJK legibility |
| **BM-03** | **Bespoke Primary Bio Protocol + Source Data** (Mode B `setup_kit.py` + `--audit-existing`) | Primary biological study PDF (`figure03`) + real `.csv`/`.tsv`/`.xlsx` experimental assay table | Composable `SetupCanvas` + `ProvenanceTracker` mixing optical/hardware & wet-lab bio units (`cell_culture`, `thermocycler`, `centrifuge`, `sequencer`, `microfluidic_chip`), signaling modalities (`->`, `-|`, `+P`), pure-Python mini bar chart with `nice_ticks`, 3-line parameter table, and auto-loaded `provenance.json` |
| **BM-04** | **Universal External SVG Surgical Revision** (Mode C `svg_surgical.py`) | Real external Inkscape / Matplotlib / Illustrator `.svg` (`figure02`) + reviewer revision memo | Turn-1 `<stem>_svg_inventory.json` DOM inspection, surgical targeting by `target_id` (incl. `inkscape:label`), `match_text`, `regex_text`, and CSS `selector` preserving inline `style="..."` and XML namespaces, **100.0% C14N XML SHA-256 preservation** (`collateral_damage_count=0`) |
| **BM-05** | **Wet-Lab Synthesis Protocol + Quantitative Operating Table** (Mode A `parameter_table`) | Multi-step synthesis & characterization SOP | Numbered sequential + decision-branch steps paired with an embedded 3-line academic `parameter_table` (`T`, `P`, `λ`, `V`, concentration, `n`, source ref) cross-checked against `source_facts` (`PHYSICAL_UNIT_CONTRADICTION` = 0) |

---

## 2. Six-Checkpoint Gold-Standard Pass Criteria (`figure_gold_standard.json/.md`)

A generated or edited deliverable passes independent review only when **all six checkpoints** hold:

1. **Entity & Count Traceability**: Every rendered instrument, biological node, or roadmap card maps to a concrete `source_ref` (`file`, `location`, `quote`) in `traceability_map.json`; omitted items are disclosed in `uncertainties` rather than invented.
2. **Directional & Structural Integrity**: Zero dangling flows (`source`/`target` exist), upstream/downstream order and step numbers match source text 1-to-1, and `decision_gate` outcomes distinguish `Pass`/`Yes` vs `Iterate`/`No` branches unambiguously.
3. **Physical Unit & Source-Data Fidelity**: Zero `PHYSICAL_UNIT_CONTRADICTION` (e.g., `mV` vs `mA`, `°C` vs `nm`); paired `data_panel` bars/points/error bars and `parameter_table` cells trace verbatim to real input CSV/TSV/JSON or paper tables.
4. **Redundant Modality & Legend Parity**: Every flow channel uses distinct color + dash/cap encoding (`->`, `-|`, `+P`), and the Legend enumerates every active modality rendered on the canvas.
5. **Editable Layered Source & Surgical Preservation**: Output `.svg` contains semantic `<g>` layers and editable `<text>` nodes (never flattened to `<path>` or wrapped raster `<image>`); in `edit` mode, untouched `<g>` layers maintain identical canonical XML (`ET.canonicalize`) SHA-256 hashes.
6. **Verified Multi-Format Export & Reproducibility**: Real vector `.pdf` and high-DPI `.png` rendered cleanly with CJK+Latin font discovery, passing Pillow pixel/blank/clipping audit, paired with a deterministic CLI reproduction command and zero-`null` `result.json`.

---

## 3. Capability Boundaries vs Base Agent & Generic Flowchart Tools

| Dimension | Unassisted Base Agent | Generic Flowchart Tools (Mermaid / Draw.io / PPT) | This Skill (`experimental-setup-and-roadmap-diagram`) |
|---|---|---|---|
| **Source Parsing & Grounding** | Ad-hoc partial reading; prone to hallucinating omitted tubing/units | Manual human entry; no built-in PDF/CSV extraction or provenance | Automated 100-page PDF indexing + CSV discovery + `source_ref` & `uncertainties` enforcement |
| **Scientific Domain Iconography** | Generic rectangles or fragile hand-coded SVG coordinates | Flowchart boxes only; lacks optics, reactors, electrochemistry, wet-lab bio icons & T-bar/`+P` edges | 38+ pure-Python vector apparatus & bio glyphs + 13 colorblind-safe modalities + explicit renderer-independent arrowheads/T-bars |
| **Paired Source Data & Tables** | Separate matplotlib script (prone to font/ABI/layout mismatch) | Not natively data-bound to CSV/TSV source tables | Seamless pure-Python vector `data_panel` (bar/line/scatter + error bars) & three-line `parameter_table` inside one editable SVG |
| **Layer-Safe Editing & QA** | Often rewrites whole file, breaking untouched layers; no self-audit | Manual visual inspection only; no automated unit/connectivity/collision audit | Canonical XML (`ET.canonicalize`) SHA-256 layer diff + calibrated DOM/unit/Pillow QA + `figure_gold_standard.json/.md` |
| **Known Boundaries** | — | Better suited for freeform artistic 3D illustrations | Focuses on 2D schematic clarity & traceability; does not perform statistical regression, protocol validity judgement, or 3D CAD rendering |
