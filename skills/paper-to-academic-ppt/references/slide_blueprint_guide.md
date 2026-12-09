# Academic Slide Blueprint & Narrative Restructuring Guide

A research paper is a **linear archive**; an academic talk is a **claim-driven visual argument**. Never slice paragraphs in section order — reconstruct the paper around its core contribution, audience expertise, and time/slide budget.

---

## 1. Narrative Blueprints by Talk Duration

### A. Lightning / Spotlight Talk (3–5 minutes | 5–7 slides)
| Slide | Role | Layout | Content Focus |
|---|---|---|---|
| 1 | `title` | `title` | Title, authors, venue, 1-line problem framing |
| 2 | `motivation` / `gap` | `two_column` or `bullets` | Core bottleneck in prior work (with exact citation/attribution) |
| 3 | `method_overview` | `figure_right` or `method_flow` | Key mechanism (tag schematic as `schematic_diagram`) |
| 4 | `main_result` | `figure_right` or `table` | Headline quantitative gain + exact conditions & units |
| 5 | `ablation_or_analysis` | `figure_left` or `two_figures` | Why it works (1 decisive ablation or physical mechanism plot) |
| 6 | `conclusion` / `limitations` | `takeaways_limitations` | 2–3 verified takeaways + honest scope/limitations |

### B. Standard Conference Talk (10–15 minutes | 10–13 slides)
1. **Title** (`title`): Paper title, authors, venue, talk context.
2. **Problem & Motivation** (`motivation`, `bullets` or `figure_right`): Why the problem matters + concrete failure mode of prior work (prior work explicitly attributed!).
3. **Research Gap & Core Insight** (`gap`, `two_column`): Existing trade-off vs. this paper's central hypothesis.
4. **Method Overview** (`method_overview`, `figure_top` or `method_flow`): End-to-end architecture/workflow (`[Schematic]`).
5. **Key Technical Component** (`method_detail`, `figure_right` or `two_column`): Critical algorithm, synthesis step, or equation (`equation_image` if complex math).
6. **Experimental Setup & Evaluation Protocol** (`setup`, `two_column` or `bullets`): Datasets/materials, baselines, metrics, exact operating conditions (`n`, temperature, hardware, units).
7. **Main Quantitative Result** (`main_result`, `table` or `figure_right`): Primary comparison table/plot highlighting `Ours` with exact error bars & units.
8. **Secondary Result / Cross-Domain Generalization** (`main_result`, `figure_left` or `two_figures`): Scaling, transfer, or stability curve (`[Experimental Data]`).
9. **Mechanism / Ablation Analysis** (`ablation_or_analysis`, `figure_right` or `table`): Isolating which component drives the gain.
10. **Limitations, Failure Modes & Boundaries** (`limitations`, `two_column` or `bullets`): Honest boundary conditions, computational/experimental costs, negative cases.
11. **Takeaways & Future Impact** (`conclusion`, `takeaways_limitations`): 3 concise verified takeaways linked back to headline numbers.

### C. Group Seminar / Defense / Deep Dive (20–30 minutes | 15–20 slides)
Expand the Conference blueprint with:
- Explicit **Agenda / Roadmap** slide (slide 2).
- Dedicated **Prior Work Taxonomy** table (strictly tagged `prior_work`).
- 2–3 **Method Detail** slides (assumptions, mathematical formulation, implementation details).
- Dedicated **Error / Failure Case Analysis** slide.
- **Reproducibility & Open Artifacts** summary (code/data/conditions).

---

## 2. Adaptation by Audience Type

| Audience | What to Emphasize | What to Trim to Speaker Notes |
|---|---|---|
| **Domain Specialists / Conference** | Precise novelty delta vs SOTA, ablations, exact statistical/experimental conditions, failure cases | Basic textbook background |
| **Interdisciplinary / Committee / General Science** | Plain-language problem intuition, visual mechanism diagram, physical/real-world significance of metrics | Hyperparameter grids, minor baseline variants |
| **Lab Group Meeting / Reproducibility Review** | Exact protocol, hyperparameters/synthesis conditions, negative results, diagnostic curves, limitations | High-level motivational hype |

---

## 3. Anti-Failure Density & Clarity Rules

1. **Claim-Driven Titles**:
   - Bad: `Experimental Results` / `实验结果`
   - Good: `Sparse Routing Cuts Inference Latency by 2.4x at Equal Accuracy` / `稀疏路由在精度持平前提下将推理延迟降低 2.4 倍`
2. **Slide Density Ceiling**:
   - Aim for **<= 4–5 bullets per slide** and **<= 16–20 words (or <= 32 Chinese characters) per bullet**.
   - Use bold lead-in phrases (`"lead": "Low Overhead", "text": "Adds 1.2 ms at batch=1 (Table 2, p. 6)."`).
   - Keep body font **>= 13 pt** and table font **>= 10.5 pt**. If text does not fit, condense or move detail to speaker notes — never shrink to 8 pt.
3. **Visual Honesty**:
   - Always distinguish `[Schematic]` (conceptual diagram, pipeline, framework) from `[Experimental Data]` (measured curves, spectra, benchmark plots).
   - Always label `[Prior Work / Adapted]` when showing baseline schematics or cited external figures.
   - Prefer **native editable tables** over low-resolution cropped table screenshots; summarize to the 4–7 most informative rows and state `"Selected rows from Table X (p. Y); full table in paper"` in notes.
4. **Non-Redundant Speaker Notes**:
   - Never copy-paste bullets into notes.
   - Include: (a) **Transition** from previous slide, (b) **Spoken explanation** of *why* or *how* to read the figure axes/curves, (c) **Conditions & Q&A backup** (exact sample size, hyperparameters, secondary numbers ready for audience questions).
