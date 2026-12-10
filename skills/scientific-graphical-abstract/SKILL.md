---
name: scientific-graphical-abstract
description: Dual-engine scientific Graphical Abstract toolkit (Declarative JSON, Composable ga_kit.py SVG library, and Universal Forensic Surgical SVG Editor) producing layered editable SVG, vector PDF, high-DPI PNG, TOC thumbnail & grayscale previews, provenance maps, and visual-craft QA.
---

# Scientific Graphical Abstract Skill (v5.0)

Produce publication-grade, single-page scientific **Graphical Abstracts** (`Problem -> Mechanism -> Quantitative Result -> Conclusion`) delivering **layered editable SVG**, **vector PDF**, **high-DPI PNG (`>= 300 DPI`)**, **TOC thumbnail & grayscale previews**, **provenance map**, **`qa_report.json`**, **`figure_gold_standard.{json,md}`**, and zero-`null` `result.json`.

## Hard Integrity Rules

1. **Inspect actual `/input` files first** (`case.json`, `task.md`, full PDF text, CSV/TSV/XLSX tables, existing `.svg` DOM). Never invent data from labels.
2. **Source-bound numbers & causal polarity**: Every plotted bar/point/error bar/KPI must trace to `/input`; use solid arrowheads (`->`) for activation, crimson T-bars (`-|`) for inhibition, dashed arrows (`-->`) for indirect/translocation; preserve validity conditions (`pH`, temp, `n`, species).
3. **Zero `null` `output_contract` fields**: Put custom contract keys in `/app/work/extra_contract_fields.json` (auto-loaded in all 3 modes) or `--extra-result-fields`.
4. **Honest `status`**: Exit `0` (`completed`) when `hard_blocker_count == 0`; downgrade to `partial` ONLY for genuine unresolvable blockers (corrupt/encrypted input, unavailable renderer, unresolvable unit/edit error).

## Step 1: Turn-1 Forensic Inspection (Always Run First)

Paths: Skill `/skills/weekly-skill`, inputs `/input`, work `/app/work`, deliverables `/app/output`. Budget: **64 requests / 900 s**.

```bash
python3 -B /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --out /app/work/inspection_summary.json \
  --emit-skeleton /app/work/draft_ga_spec.json
```

Read `/app/work/inspection_summary.json`, `/input/task.md`, and:
- `/app/work/<stem>_indexed_text.txt` (full up-to-100-page PDF text for primary papers),
- `tabular_files` (exact `mean`, `sd`, `sem`, `median`, `n`, `unit` per column),
- `svg_inventory` (every `<g>` layer, `<text>`/`<tspan>` `(x,y)`/font/fill, `<path>`/`<line>`/`<marker>`, `<style>` classes, `viewBox`).

## Step 2: Choose the Right Mode (3-Mode Routing)

### Mode A — Declarative JSON Spec (Fast Structured Creation)
Use when 2–4 panels map cleanly onto built-in motifs (`bio_signaling_cascade`, `cell_membrane`, `cell_organelle`, `protein_complex`, `dna_rna_helix`, `antibody_y`, `vesicle_liposome`, `pathway_chain`, `catalyst_surface`, `nanoparticle_core_shell`, `crystal_lattice`, `benzene_molecule`, `electrode_cell`, `microfluidic_chip`, `sensor_probe`, `spectrometer_beam`, `neural_layers`, `encoder_decoder`, `database_cohort`, `comparison_split`) and CSV-bound/inline mini-charts (`bar`, `grouped_bar`, `line_series`, `scatter`, `heatmap_grid`). Author `/app/work/ga_spec.json` and run:
```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/ga_spec.json --case-json /input/case.json \
  --source-dir /input --out-dir /app/output --work-dir /app/work
```

### Mode B — Composable `ga_kit.py` + `--mode audit-existing` (RECOMMENDED for Primary Biology / Bespoke Storyboards)
Use for rich primary biological papers (`figure03`) or multi-compartment mechanisms where custom spatial layout beats rigid card templates. Write a concise Python script importing `GACanvas` (auto-generates layered SVG, nice rounded ticks, colorblind palettes, and `/app/work/provenance.json`):
```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
from ga_kit import GACanvas
c = GACanvas(preset="elsevier_ga", palette="cell_molecular",
             title="CD44-Targeted Decoy-LNP Blocks NF-kB Cascade", conditions_badge="pH 7.4 | 37 °C | n=6")
ix, iy, iw, ih = c.add_panel("p_mech", 390, c.header_bottom, 510, 392, "2. MECHANISM", "Signaling Blockade", "mechanism")
c.draw_cell_compartment(ix, iy + 88, iw, ih - 92, "Cytoplasm", "cytoplasm")
c.draw_lipid_bilayer(ix + 6, iy + 88, iw - 12, receptor_positions=[0.42], receptor_labels=["CD44 / IL-1R"])
c.draw_protein_node(ix + iw*0.42, iy + 180, "p-IKK Complex", ptm_badges=["P"])
c.draw_protein_node(ix + iw*0.42, iy + 265, "NF-kB RelA", color="#0F766E", bg="#CCFBF1")
c.draw_causal_arrow(ix + iw*0.42, iy + 108, ix + iw*0.42, iy + 155, kind="activation")
c.draw_causal_arrow(ix + iw*0.42, iy + 204, ix + iw*0.42, iy + 240, kind="inhibition", label="Block")
c.draw_mitochondrion(ix + 68, iy + 220, 34, 18, "Mito")
c.draw_nucleus(ix + iw*0.76, iy + 295, 78, 38, "IL-6 Gene")
c.draw_mini_bar_chart(922, c.header_bottom + 72, 372, 230, "Day 7 IL-6", unit="pg/mL",
                      data_file="/input/il6.csv", x_col="cohort", y_col="il6_pg_ml", significance="p < 0.001")
c.add_legend([{"label": "Decoy-LNP", "shape": "swatch"}, {"label": "Inhibition", "shape": "inhibit"}], scale_bar="85 nm", conditions=["pH 7.4", "n=6"])
c.register_provenance("p_mech", "paper.pdf", "Fig. 3", "CD44-mediated RelA inhibition")
c.save("/app/work/custom_ga.svg", provenance_path="/app/work/provenance.json")
```
Then export & audit via:
```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode audit-existing --svg /app/work/custom_ga.svg \
  --case-json /input/case.json --source-dir /input --out-dir /app/output --work-dir /app/work
```

### Mode C — Forensic Surgical Edit + `--starting-svg` (RECOMMENDED for Existing `.svg` Revision)
Use when `/input` provides an existing `.svg` (`figure02`). Read `svg_inventory` from Step 1, then mutate ONLY targeted elements while preserving 100% of untouched XML (verified by C14N SHA-256):
- **Declarative surgery**: Put `edit_plan` (`replace_text`, `set_attribute`, `update_style`, `fix_polarity`/`arrow_to_tbar`, `recolor_palette`, `trim_text`, `remove_elements`, `translate_layer`, `resize_canvas`, `inject_badge`/`inject_scale_bar`/`inject_legend`, `normalize_fonts`; target by `target_id`, `match_text`, `regex_text`, or CSS `selector`) in `/app/work/ga_spec.json` and run Mode A command.
- **Direct Python XML surgery**: Edit `/input/<orig>.svg` into `/app/work/edited.svg`, then run:
```bash
python3 -B /skills/weekly-skill/scripts/run_pipeline.py \
  --mode audit-existing --svg /app/work/edited.svg --starting-svg /input/<orig>.svg \
  --case-json /input/case.json --source-dir /input --out-dir /app/output --work-dir /app/work
```

## Step 3: Mandatory 2-Pass Self-Critique Loop

1. **Pass 1 (Early Verified Build)**: Run `run_pipeline.py` to produce `graphical_abstract.{svg,pdf,png}`, `*_toc_thumb.png`, `*_grayscale.png`, `qa_report.json`, `figure_gold_standard.{json,md}`, and `result.json`.
2. **Inspect & Critique**:
   - Check `qa_report.json` -> `visual_craft_metrics` (`empty_panel_warning`, `min_font_pt`, `toc_legibility_ok`, `nice_axis_ticks_ok`, `text_overlap_pairs`, `untouched_xml_preservation_pct`).
   - Visually inspect `graphical_abstract.png` + `*_toc_thumb.png` and cross-check every entity name, arrow polarity, number, unit, and experimental condition against `/input`.
3. **Pass 2 (Polish & Close Gaps)**: Fix any sparse panel, non-nice ticks, overlap, or `[CONTRACT_GAP]` (via `/app/work/extra_contract_fields.json`), then re-run `run_pipeline.py` until `hard_blocker_count == 0` and `status == "completed"`.

## Journal Presets & Resources

- **Presets**: `elsevier_wide`/`elsevier_ga` (`1328x531`), `elsevier_tall` (`531x1328`), `acs_toc` (`974x526`), `rsc_toc` (`945x472`), `wiley_toc` (`1299x709`), `nature_banner`/`nature_ga` (`1600x900`), `nature_wide` (`1600x800`), `cell_square`/`cell_ga` (`1200x1200`), `custom`.
- **Scripts**: `inspect_case.py`, `ga_kit.py`, `build_ga_svg.py`, `motif_library.py`, `edit_ga_svg.py`, `render_and_audit.py`, `run_pipeline.py`, `ga_common.py`, `self_check.py`.
- **References**: `references/journal_specs.json`, `references/palettes.json`, `references/visual_grammar.md`, `references/benchmark_and_qa_guide.md`.
- **Public GitHub Repository**: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/scientific-graphical-abstract
