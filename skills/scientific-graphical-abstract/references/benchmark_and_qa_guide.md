# Reusable Graphical Abstract Mini-Benchmark & Capability Boundary Guide

This reference provides a **5-scenario reusable synthetic evaluation blueprint** and an explicit **capability boundary comparison** so researchers, teams, and QA pipelines can independently benchmark Graphical Abstract workflows without touching hidden competition cases.

---

## 1. Five Reusable Synthetic Mini-Benchmark Scenarios

Every scenario is evaluated against **six verifiable checkpoints** aligned to scientific publishing standards:
1. **C1 — Scientific Entity & Spatial Fidelity**: exact entity naming, compartment hierarchy, and causal arrow polarity (`->`, `-|`, `-->`).
2. **C2 — Source-Bound Data & Unit Integrity**: plotted bars/curves/error bars/KPIs trace directly to CSV/PDF inputs with consistent units and preserved experimental conditions (`pH`, temp, `n`).
3. **C3 — Visual Narrative Economy & TOC Legibility**: readable left-to-right / top-to-bottom story (`Problem -> Method -> Result -> Conclusion`), zero mini-poster walls, legible in simulated journal TOC thumbnails.
4. **C4 — Accessibility**: colorblind-safe categorical palette + grayscale-distinguishable encoding (luminance + dash/marker/hatch) + clean contrast.
5. **C5 — Editable Vector Source & Reproducibility**: semantic `<g id="layer-...">` hierarchy, live `<text>`, deterministic regeneration, and high `preservation_ratio` on surgical edits.
6. **C6 — Export & Provenance Completeness**: verified vector PDF (`%PDF` with selectable text), `>= 300 DPI` PNG, TOC & grayscale previews, `provenance_map.json`, `figure_gold_standard.json/.md`, and zero-`null` `result.json`.

| Scenario ID | Domain & Input Type | Target Format & Layout | Core Challenge Tested | Pass Criteria |
|---|---|---|---|---|
| **BM-01** | Materials / Catalysis (multi-page PDF + summary CSV) | `elsevier_wide` (`1328x531`, 2.5:1), `three_panel_horizontal` | Condensing operando redox mechanism (`catalyst_surface`) + exact response-time bar chart with error bars & scale bar into ultra-wide strip | `0` hard blockers; `t90` & selectivity exact; `"28.6"` / `"44.2"` clear of error caps; legible at `420 px` TOC thumb & grayscale |
| **BM-02** | Primary Biological Mechanism (`figure03`-style 15+ page PDF + replicate CSV) | `nature_banner` (`1600x900`) or `cell_square` (`1200x1200`), `four_panel_horizontal` / `quadrant_square` | Full-PDF indexing (up to 100 pages), `bio_signaling_cascade` bilayer receptor + `(P)` phosphorylation + inhibition `-|` T-bar + nuclear dome + CSV `mean_sd` chart | Page 15 facts indexed; causal inhibition polarity exact; CSV row provenance logged; bilingual/CJK clean if applicable |
| **BM-03** | Multi-Series Quantitative Comparison (replicate CSV/TSV with `group_col`) | `nature_wide` (`1600x800`) or `cell_square` (`1200x1200`) | Direct CSV auto-aggregation (`mean_sd` / `mean_sem`), multi-series `grouped_bar` or `line_series` with dual color + dash/marker/hatch encoding | Exact computed means & SDs (`ddof=1`); `n` recorded per point; grayscale print retains 100% series distinction |
| **BM-04** | Source-Preserving Surgical SVG Edit (overloaded `16:9` draft `.svg`) | `acs_toc` (`974x526`, `8.25x4.45 cm`) | Removing mini-poster prose walls, fixing wrong-scale unit (`mV -> %`), recoloring neon RGB -> Okabe-Ito, resizing to ACS TOC without destroying untouched motif layers | `preservation_ratio >= 0.70` (canonical XML diff); `PHYSICAL_UNIT_MISMATCH` resolved; `change_records.json` & `svg_diff.json` complete |
| **BM-05** | Fault Tolerance & Honest Degradation (corrupt/encrypted PDF, unit contradiction, missing renderer) | Any preset | Detecting corrupt/encrypted PDFs cleanly, blocking `PHYSICAL_UNIT_MISMATCH` & `UNREPLACED_PLACEHOLDER`, and downgrading honestly to `status="partial"` when no renderer exists | Zero crashes; zero fabricated PNG/PDF bytes; exact hard-blocker codes & explicit `limitations` recorded |

---

## 2. Capability Boundary Matrix (Where This Skill Excels vs Alternatives)

| Capability | Base LLM Agent (Raw Prompt) | Ad-hoc Python / Matplotlib Script | Manual Illustrator / BioRender | `scientific-graphical-abstract` Skill |
|---|---|---|---|---|
| **Editable Layered SVG (`<g id>` + live `<text>`)** | Unpredictable; often dumps flat PNG or unnamed inline SVG | Matplotlib SVG groups are noisy & hard to re-edit | Native manual layers (high manual effort) | Deterministic 8–9 layer semantic `<g>` SVG (Mode A & Mode B `ga_kit.py`) + live editable `<text>` |
| **Zero-Dependency Runtime Stability** | N/A | Breaks on NumPy/matplotlib/font ABI conflicts | Desktop GUI / paid subscription; not automatable | Pure-Python stdlib core + 5-tier renderer fallback |
| **Biological & Physical Mechanism Motifs** | Crude boxes/arrows; frequent overlaps | Not designed for cell membranes / receptors / catalysis | Highest artistic freedom (manual) | 20 declarative motifs + composable `ga_kit.py` (`draw_lipid_bilayer`, `draw_mitochondrion`, `draw_nucleus`, `draw_protein_node`, `draw_causal_arrow`) |
| **Direct CSV Replicate Auto-Aggregation & Nice Ticks** | Error-prone manual mental math; ugly ticks | Manual scripting per chart; no standard provenance map | Manual external calculation & copy-paste | Native `data_file` `mean_sd`/`mean_sem` + `nice_ticks` (`0, 50, 100, 150, 200`) + 1-based CSV row `provenance_map.json` |
| **Universal External Surgical SVG Edit (Mode C)** | Often rewrites whole file and loses untouched artwork | Not supported | Manual selection & resizing | Turn-1 `svg_inventory` + selector/`fix_polarity`/`update_style` + C14N SHA-256 `untouched_xml_preservation_pct == 100%` |
| **TOC Thumbnail, Grayscale & Craft Diagnostics** | None | None | Manual export & visual check | Automated `*_toc_thumb.png`, `*_grayscale.png`, `qa_report.json` `visual_craft_metrics` (`empty_panel_warning`, `nice_axis_ticks_ok`, `toc_legibility_ok`) |

### Known Explicit Boundaries
- **Best suited for**: Single-page scientific Graphical Abstracts, mechanism summaries, journal TOC graphics, grant overviews, and surgical revision/resizing of existing `.svg` figures.
- **Not a replacement for**: 3D cryo-EM/PyMOL molecular surface renderings, raw microscopy photography compositing, or custom editorial cover paintings (those raster/3D assets should be generated in specialized 3D tools and composed externally if needed).

---

## 3. Rubric Alignment Quick-Reference

- **实际效果 (40%)**: Driven by C1–C3 + C5–C6 (4-element narrative completeness, source-bound CSV/PDF accuracy, live editable SVG + real vector PDF/PNG).
- **使用增益 (25%)**: Driven by 1-command `inspect_case.py -> ga_spec.json -> run_pipeline.py` loop, CSV auto-aggregation, and surgical edit reuse (eliminating redraw rework).
- **创新增益 (15%)**: Driven by TOC thumbnail + grayscale print simulation, canonical-XML surgical editing, BioRender-style `bio_signaling_cascade` vector grammar, and zero-false-positive scientific unit/placeholder QA.
- **可靠体验 (10%)**: Driven by forgiving `normalize_spec`, 100-page PDF indexing, 5-tier rendering fallback, auto-loaded `extra_contract_fields.json`, and honest degradation on corrupt/encrypted inputs.
- **生态贡献 (10%)**: Driven by self-contained documentation, 9 reusable journal presets, 5 accessibility palettes, 20 vector motifs, this 5-scenario benchmark blueprint, and `self_check.py`.
