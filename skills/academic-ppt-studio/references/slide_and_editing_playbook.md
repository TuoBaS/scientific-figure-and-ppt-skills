# Academic Slide Design, Audience Editing & Chart Policy Playbook

This playbook guides narrative selection, slide archetypes, audience/language rewrites, and the mandatory **Redraw-vs-Quote Chart Gate**.

---

## 1. Narrative Spine Blueprints by Talk Duration

Target speaking pace: **~1.0–1.5 min per content slide** (~110–145 spoken words/min in English; ~180–220 characters/min in Chinese).

### A. Lightning / 5-Minute Talk (5–6 slides)
1. `title` — Paper title, framing, venue/audience tag.
2. `two_column` (`motivation_gap`) — Bottleneck in prior methods vs. our core insight.
3. `method_flow` or `figure_top` (`method_overview`) — Compact pipeline (3–4 steps or clean architecture schematic).
4. `chart_with_takeaways` or `table` (`main_results`) — Primary quantitative comparison with exact units/error bars.
5. `takeaways_limitations` (`limitations_future`) — Verified contribution + key conditions/limitations.

### B. Conference / Group Meeting / 10–15 Minute Talk (8–11 slides)
1. `title`
2. `two_column` (`motivation_gap`) — Problem, failure modes of baselines, exact research question.
3. `figure_top` or `method_flow` (`method_overview`) — End-to-end architecture + key design mechanism.
4. `figure_right` (`method_detail`) — Core formulation, training objective, or experimental protocol.
5. `table` (`main_results`) — Primary benchmark/experimental table (native editable table, highlight ours).
6. `chart_with_takeaways` or `figure_right` (`main_results`) — Primary curve/scaling/pareto plot with verified data or original crop.
7. `two_figures` or `figure_left` (`ablation_analysis`) — Ablation / sensitivity / mechanism proof.
8. `figure_right` or `bullets` (`case_study`) — Representative qualitative or physical case study.
9. `takeaways_limitations` (`limitations_future`) — Verified gains paired explicitly with scope, conditions, and limitations.

### C. Defense / Proposal / Grant Review / 20–30 Minute Talk (12–16 slides)
Expand section-level depth (literature positioning table, theoretical assumptions, multi-dataset validation, failure analysis, roadmap/milestones) while keeping **one concrete claim per slide** and <= 5 bullets per frame.

---

## 2. Audience & Language Adaptation Matrix (Surgical Content Editing)

When editing an existing deck via `compress_or_rewrite_slide` or `update_shape_text`:

| Target Audience | Emphasis | What to Trim | Invariants (NEVER Change) |
|---|---|---|---|
| **导师 / 组会 (Advisor / Lab Meeting)** | Technical bottlenecks, ablation diagnostics, error bars, failure cases, next-week experiments | Generic background motivation | Exact numbers, units, equations, sample sizes `n`, citations |
| **论文/项目评审 (Reviewer / Panel)** | Positioning vs. strongest baselines, fair experimental conditions, statistical significance, explicit limitations | Internal lab jargon, unverified speculation | Terminology, symbols (`η10`, `ΔG*`, `F1`), exact table precision |
| **学术同行 (Conference Peer)** | High-level claim-first narrative, crisp visual takeaway per slide, clean architecture intuition | Dense derivation blocks (move to speaker notes) | Method names, dataset splits, figure/table numbers |
| **答辩 / 基金申请 (Defense / Grant)** | Problem significance, verifiable novelty, quantitative milestones, risk mitigation & boundaries | Excessive implementation minutiae | Verified metrics, prior-work attributions, units |

**Cross-Language Rewrite Rules (`ZH <-> EN`)**:
- Keep canonical technical acronyms (`DFT`, `HER`, `LoRA`, `mAP`), chemical formulas (`Pt/C`, `CO₂`), mathematical symbols (`η`, `ΔG`, `±`), and citation anchors (`Fig. 2` / `图 2`) strictly consistent with the paper.
- Never casually round decimals during translation or compression (e.g., keep `94.52%`, never rewrite as `~95%`).
- Re-check font resolution (`fc-list`) when switching to Chinese so CJK glyphs use installed CJK fonts (`Noto Sans CJK SC` / `Microsoft YaHei`) rather than tofu boxes.

---

## 3. Chart & Figure Decision Gate: Redraw vs. Quote Original

Every visual element on a slide MUST pass this binary gate before insertion:

1. **`redraw_native_chart` (Native Editable OOXML Chart)** — Permitted **ONLY** when:
   - Verified raw numeric values exist in an input CSV/TSV/JSON table OR cleanly parsed paper table (`data_manifest.json`), AND
   - Exact units, categories, and series names match the source table verbatim (`data_source_id` / `data_source_ref` attached).
   - Benefit: 100% vector crispness, natively editable in PowerPoint/LibreOffice, theme-matched palette, zero data fabrication.

2. **`redraw_native_table` (Native Editable OOXML Table)** — Preferred whenever:
   - Paper/material contains a structured numeric comparison table with readable text.
   - Preserve exact significant figures, `±` uncertainty, and header units; highlight best/ours rows cleanly.

3. **`quote_original_only` (Aspect-Ratio-Locked Original Figure Crop)** — **MANDATORY** when:
   - The source figure is a **bitmap image without raw numeric data** (`bitmap_no_extractable_data`),
   - Microscopy / SEM / TEM / optical photo (`microscopy_or_photo`),
   - Architecture / mechanism schematic (`schematic_diagram`),
   - Complex multi-panel scientific plot (spectra, heatmaps, scatter clouds, phase diagrams) where digitizing pixels would introduce approximation error.
   - **Hard Rule**: NEVER fabricate synthetic curves or visually guess bar heights from a bitmap! Always embed the aspect-locked original crop with its semantic badge (`[Experimental Data]` vs `[Schematic]` vs `[Prior Work]`) and exact caption.

---

## 4. Anti-Failure Layout Checklist

- **Title**: Assertion/takeaway <= 16 English words or <= 26 Chinese characters (never generic `"Results"`).
- **Density**: <= 5 bullets per zone, <= 18 words / <= 30 Chinese chars per bullet, total body < 140 words / < 220 CJK chars.
- **Typography**: Body >= 12.5 pt, Table >= 10.5 pt, Title >= 18 pt.
- **Whitespace & Geometry**: >= 0.50 in margins; zero overlap; zero `"Click to add text"` placeholders; picture aspect drift <= 8%.
- **Speaker Notes**: Separate `[Transition]`, `[Talking Points]`, `[Conditions & Q&A]`; lexical overlap (Jaccard) with slide bullets < 0.60.
