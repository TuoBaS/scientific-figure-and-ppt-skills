# Reusable Page-Level Outline, Evidence Map & Gold-Standard Template

Use these reusable templates when converting any research paper into an auditable academic presentation, or when evaluating a generated slide deck against source paper truth.

---

## 1. Page-Level Academic Outline Template (页级大纲模板)

| Slide | Narrative Role | Target Claim (<= 16 words / 26 CJK chars) | Recommended Layout | Visual / Data Anchor | Speaker Note Goal |
|---:|---|---|---|---|---|
| 1 | `title` | Headline contribution + paper title | `title` | Abstract (p. 1) | 20-sec hook + talk roadmap |
| 2 | `motivation` / `gap` | Concrete bottleneck of prior work vs our insight | `two_column` | Sec. 1–2 + Prior Refs | Explain why prior trade-off fails |
| 3 | `method_overview` | How our core mechanism solves the gap | `figure_right` or `method_flow` | `[Schematic]` Fig. 1 (p. ?) | Clarify diagram is schematic, walk data flow |
| 4 | `method_detail` | Key formulation / algorithmic / experimental design | `figure_top` or `bullets` | Eq. (1) / Sec. 2 (p. ?) | Intuitive explanation of parameters/assumptions |
| 5 | `main_result` | Headline quantitative gain + exact unit & condition | `table` (+ `kpis`) | Table 1 (p. ?) | Highlight `Ours` row & experimental conditions |
| 6 | `main_result` | Scaling / generalization / curve evidence | `figure_left` or `chart_right` | `[Experimental Data]` Fig. 2 (p. ?) | Walk axes, error bars (`n=`), baseline gap |
| 7 | `ablation_or_analysis` | Component isolation proving why the gain happens | `figure_right` or `two_figures` | `[Experimental Data]` Fig. 3 (p. ?) | Quantify individual component deltas |
| 8 | `limitations` | Verified takeaways paired with explicit boundaries | `takeaways_limitations` | Sec. 5 / Conclusion (p. ?) | Honest failure modes & Q&A anchor |

---

## 2. Page-Level Evidence Mapping Table Template (页级证据映射表)

```markdown
| Slide | Role | Main Claim | Source Locators (Page / Section / Fig / Table) | Verbatim Value / Unit / Condition | Attribution |
|---:|---|---|---|---|---|
| 1 | title | <claim> | Title & Abstract, p. 1 | <headline metric + unit> | this_paper |
| 2 | motivation | <claim> | Sec. 1, p. 2 | <baseline metric + Ref.> | prior_work |
| 3 | method_overview | <claim> | Sec. 2, Fig. 1, p. 3 | <schematic pipeline + cost> | this_paper |
| 4 | main_result | <claim> | Sec. 3, Table 1, p. 5 | <exact value +- err, unit, n, dataset> | this_paper |
| 5 | limitations | <claim> | Sec. 5, p. 7 | <failure regime / compute cost> | this_paper |
```

---

## 3. Page-Level Gold Standard Checklist (页级金标准复核表)

Generated automatically as `page_gold_standard.json` and `page_gold_standard.md` by `scripts/run_pipeline.py` (or `scripts/render_and_audit.py`).

For every content slide $i$, verify all 8 gold-standard gates:

1. **Narrative Spine**: Slide advances one distinct claim aligned with paper's actual contribution (no raw paragraph slicing).
2. **Source Traceability**: At least one valid `(page, section, label)` locator inside `[1, PDF_pages]`.
3. **Citation Integrity**: Every `Fig. X` / `Table Y` / `Eq. (Z)` on slide exists in the paper's ground-truth catalog.
4. **Quantitative & Unit Fidelity**: Every reported number, decimal, error bar (`±`), and physical unit matches the source PDF (no silent `ms -> s` or digit swap).
5. **Visual Semantic & Attribution Honesty**: Schematics tagged `[Schematic]`, empirical plots tagged `[Experimental Data]`, prior/adapted visuals explicitly attributed `[Prior Work / Adapted]`.
6. **Non-Redundant Speaker Notes**: Notes exist and supply `[Transition]`, spoken emphasis, and `[Conditions & Q&A]` rather than repeating on-slide bullets (`notes_in_slide_ratio < 0.72`).
7. **Template & Editability Integrity**: Native editable OOXML text/tables/charts, template dimensions/masters/logos/footers preserved, zero leftover `"Click to add"` prompts, readable fonts (`>= 13 pt` body, `>= 10.5 pt` table).
8. **Export Render Parity**: Exported `.pdf` page count matches `.pptx` slide count, every `.pptx` figure survives PDF export, and rendered `.png` previews show zero blank slides or clipped text.
