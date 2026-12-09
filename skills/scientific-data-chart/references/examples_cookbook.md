# Illustrative Usage Cookbook (最小调用示例)

> **Note**: All inputs and outputs below are **illustrative synthetic examples (示例)** demonstrating interface contracts across the three supported modes (`chart`, `diagram`, `edit`). They do not represent any hidden evaluation case.

---

## Example 1: Multi-Panel Source-Bound Scientific Data Chart (`mode: "chart"`)

### Illustrative Input CSV (`kinetics.csv` & `endpoint.csv`)
```csv
Time (h),Group,Viability (%)
0,Control,100.0
0,Control,99.2
12,Control,97.5
12,Control,98.1
0,DrugA,100.0
0,DrugA,99.5
12,DrugA,62.4
12,DrugA,64.8
```

### Illustrative `figure_spec.json`
```json
{
  "mode": "chart",
  "case_id": "example_chart_01",
  "title": "Illustrative Dose-Time Response",
  "caption": "Data show mean +/- SD (n = 2-3 replicates) bound strictly to kinetics.csv and endpoint.csv.",
  "journal": "nature",
  "palette": "okabe_ito",
  "layout": [1, 2],
  "source_files": ["kinetics.csv", "endpoint.csv"],
  "required_entities": ["Control", "DrugA"],
  "panels": [
    {
      "panel_id": "panel_a",
      "title": "Time-Course Viability",
      "chart_type": "line",
      "data_file": "kinetics.csv",
      "x_col": "Time (h)",
      "y_col": "Viability (%)",
      "group_col": "Group",
      "aggregate": "mean_sd",
      "error_type": "SD",
      "error_style": "band"
    },
    {
      "panel_id": "panel_b",
      "title": "Endpoint Enzyme Activity",
      "chart_type": "bar",
      "data_file": "endpoint.csv",
      "x_col": "Group",
      "y_col": "Activity (U/mg)",
      "aggregate": "mean_sd",
      "error_type": "SD",
      "show_points": true,
      "show_n": true,
      "significance": [{"group1": "Control", "group2": "DrugA", "label": "*** (p < 0.001)"}]
    }
  ],
  "export": {"basename": "fig_example_chart", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```

### Command
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --spec /app/work/figure_spec.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

---

## Example 2: Primary-Source Biological Mechanism Diagram (`mode: "diagram"`)

### Illustrative `figure_spec.json`
```json
{
  "mode": "diagram",
  "case_id": "example_mechanism_01",
  "title": "Illustrative DNA Damage-Induced TP53 Signaling Pathway",
  "caption": "Schematic compiled strictly from primary_source.pdf (pages 2-3). Arrows: activation; T-bar: inhibition.",
  "journal": "cell",
  "source_files": ["primary_source.pdf"],
  "required_entities": ["ATM", "MDM2", "TP53", "CDKN1A"],
  "diagram": {
    "orientation": "TB",
    "show_legend": true,
    "compartments": [
      {"id": "cyto", "label": "Cytoplasm", "border_style": "solid"},
      {"id": "nuc", "label": "Nucleus", "border_style": "dashed"}
    ],
    "nodes": [
      {"id": "atm", "label": "ATM", "sublabel": "DNA damage sensor", "type": "kinase", "compartment": "cyto", "layer": 0,
       "source_anchor": {"source_file": "primary_source.pdf", "page": 2, "quote": "DNA double-strand breaks activate ATM kinase."}},
      {"id": "mdm2", "label": "MDM2", "sublabel": "E3 ubiquitin ligase", "type": "protein", "compartment": "nuc", "layer": 0,
       "source_anchor": {"source_file": "primary_source.pdf", "page": 2, "quote": "MDM2 negatively regulates TP53 stability."}},
      {"id": "tp53", "label": "TP53", "sublabel": "Transcription factor", "type": "protein", "compartment": "nuc", "layer": 1,
       "source_anchor": {"source_file": "primary_source.pdf", "page": 2, "quote": "ATM phosphorylates TP53 at Ser15."}},
      {"id": "cdkn1a", "label": "CDKN1A", "sublabel": "p21 cell-cycle arrest", "type": "gene", "compartment": "nuc", "layer": 2,
       "source_anchor": {"source_file": "primary_source.pdf", "page": 3, "quote": "Stabilized TP53 induces CDKN1A transcription."}}
    ],
    "edges": [
      {"id": "e1", "source": "atm", "target": "tp53", "relation": "phosphorylates", "badge": "P", "label": "Ser15",
       "source_anchor": {"source_file": "primary_source.pdf", "page": 2, "quote": "ATM phosphorylates TP53 at Ser15."}},
      {"id": "e2", "source": "mdm2", "target": "tp53", "relation": "inhibits", "label": "Ub-degradation",
       "source_anchor": {"source_file": "primary_source.pdf", "page": 2, "quote": "MDM2 negatively regulates TP53."}},
      {"id": "e3", "source": "tp53", "target": "cdkn1a", "relation": "activates", "label": "Transcription",
       "source_anchor": {"source_file": "primary_source.pdf", "page": 3, "quote": "TP53 induces CDKN1A transcription."}}
    ]
  },
  "export": {"basename": "fig_example_mechanism", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```

---

## Example 3: Source-Preserving Surgical SVG Edit (`mode: "edit"`)

### Illustrative `figure_spec.json`
```json
{
  "mode": "edit",
  "case_id": "example_edit_01",
  "title": "Corrected Publication Figure",
  "journal": "nature",
  "source_files": ["draft_chart.svg"],
  "required_entities": ["TP53", "Concentration (μM)"],
  "edit": {
    "target_type": "svg",
    "source_svg": "draft_chart.svg",
    "operations": [
      {"op": "replace_text", "old": "TP52", "new": "TP53", "reason": "Fix misspelled gene/protein symbol"},
      {"op": "replace_text", "old": "Concentration", "new": "Concentration (μM)", "reason": "Restore missing physical unit"},
      {"op": "recolor_palette", "palette": "okabe_ito", "reason": "Replace non-colorblind-safe rainbow colors"},
      {"op": "fix_fonts", "min_font_size": 8, "reason": "Enforce publication-grade sans-serif font stack"},
      {"op": "shift_element", "element_id": "legend_box", "dx": 28, "dy": -12, "reason": "Eliminate legend overlap with data bars"}
    ]
  },
  "export": {"basename": "fig_example_edited", "formats": ["svg", "pdf", "png"], "dpi": 300}
}
```

### Illustrative Output Summary (`result.json` excerpt)
```json
{
  "case_id": "example_edit_01",
  "status": "completed",
  "mode": "edit",
  "editable_source": {"svg": "/app/output/fig_example_edited.svg", "text_editable_in_svg": true},
  "qa_checks": {"passed": true, "hard_blocker_count": 0, "warning_count": 0}
}
```

---

## Example 4: Path B Custom Bespoke Matplotlib + `--audit-existing`

Use Path B when a case requires specialized plotting (e.g., contour fields, inset zooms, custom composite panels) outside Path A's 19 declarative chart types.

### Illustrative Custom Script (`/app/output/plot_reproduce.py`)
```python
import sys
from pathlib import Path
sys.path.insert(0, "/skills/weekly-skill/scripts")
import matplotlib.pyplot as plt
import sci_style

ctx = sci_style.apply_journal_style(journal="nature", palette="okabe_ito", need_cjk=False)
fig, ax = plt.subplots(figsize=(5.2, 3.6))
ax.plot([0, 1, 2, 3], [1.0, 2.4, 3.9, 5.1], marker="o", color=ctx["colors"][0], label="Measured")
sci_style.despine(ax)
ax.set_xlabel("Time (h)")
ax.set_ylabel("Concentration (μg/mL)")
ax.set_title("Custom Bespoke Response Curve")
ax.legend(frameon=False)

sci_style.save_publication_figure(fig, "/app/output", "figure_main", dpi=300)
sci_style.write_source_mapping("/app/output", ["/input/data.csv"], elements=[])
```

### Audit & Package Command
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing \
  --svg /app/output/figure_main.svg --pdf /app/output/figure_main.pdf \
  --png /app/output/figure_main.png --script /app/output/plot_reproduce.py \
  --mapping /app/output/source_data_mapping.json \
  --title "Custom Bespoke Response Curve" \
  --required-entities "Measured" \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

