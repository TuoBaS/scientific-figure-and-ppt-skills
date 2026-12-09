# Narrative Architecture, Evidence Strength & Slide Layout Guide

## 1. One Slide = One Claim (Anti-Paper-Dump Rule)

Never title a content slide with generic paper headings such as `"Introduction"`, `"Method"`, `"Experiments"`, `"Results"`, `"Discussion"`, or `"实验结果"`.
Instead:
- **`title`**: Actionable claim or analytical question (`<= 16` English words or `<= 26` Chinese characters), e.g.:
  - Good: `"Dual-Gate Filtering Cuts DFT Screening Cost by 4.2x at 94.5% Recall"`
  - Good (ZH): `"双门控筛选在保持 94.5% 召回率下将 DFT 计算成本降低 4.2 倍"`
  - Bad: `"Main Results"` / `"Method Overview"`
- **`single_claim`**: The single sentence the audience should remember 5 minutes after leaving the slide. Every bullet, number, and figure on that slide must directly support `single_claim`.

---

## 2. Calibrated Evidence Strength Ladder

Tag every slide with an honest `evidence_strength` and match your linguistic certainty to it:

| `evidence_strength` | Valid Basis in Source Material | Permitted Claim Phrasing | Forbidden Overclaiming |
|---|---|---|---|
| `title_framing` | Title / section divider slide | Framing the topic, venue, presenter, or transition | Unsupported empirical claims |
| `prior_work_context` | Literature / baseline problem setup | `"Prior methods face..."`, `"Existing benchmarks report..."` (always cite `attribution: "prior_work"`) | Presenting prior benchmarks as this paper's discovery |
| `theoretical_or_derived` | Proof, complexity bound, analytical scaling, architecture schematic | `"Under assumption X, complexity scales as..."`, `"Architecture is designed to..."` | Calling a schematic or derivation `"experimental proof"` |
| `preliminary_or_scoped` | Small-scale test, single dataset, synthetic benchmark, unverified generalization | `"On dataset D under condition C, we observe..."`, `"Preliminary trials suggest..."` | `"proves"`, `"guarantees"`, `"universally outperforms"`, `"彻底解决"`, `"全面最优"` |
| `ablation_or_control` | Controlled ablation / sensitivity / negative control experiment | `"Removing module M drops metric by X under fixed budget..."` | Extrapolating beyond tested parameter ranges |
| `direct_experimental` | Primary measured experiment with explicit condition / metric / error bar | `"Achieves 94.5% ± 0.4% vs 89.1% baseline on Benchmark B (Table 1)"` | Dropping units, sample size, error bars, or experimental conditions |

---

## 3. Ten Native Editable Slide Layout Archetypes

All layouts render as **100% native editable OOXML** inside the supplied template (or clean widescreen academic theme), inheriting master/theme colors and footers while stripping empty `"Click to add text"` placeholders:

1. `title`: Cover slide — title, subtitle (goal/venue/presenter), metadata footer.
2. `bullets`: 3–5 crisp lead-in bullets (`lead` + `text`) + bottom `takeaway` banner.
3. `two_column`: Structured side-by-side contrast (e.g., Bottleneck vs Solution, Prior Art vs Ours, Group Progress vs Risks).
4. `figure_right`: 3–4 concise bullets on left + aspect-ratio-locked extracted figure on right with semantic badge (`[Experimental Data]` / `[Schematic]` / `[Prior Work]`) & caption.
5. `figure_left`: Aspect-ratio-locked figure on left + 3–4 analytical bullets on right.
6. `two_figures`: Side-by-side paired figures (e.g., Main Curve + Ablation) with shared bottom synthesis takeaway.
7. `figure_top`: Wide pipeline/schematic or panoramic spectra on top + 2–3 compact takeaway points below.
8. `table`: Native editable PowerPoint table (`headers`, `rows`, `highlight_rows`) + top/bottom quantitative takeaway. Always prefer native editable tables over rasterized table screenshots when text is legible!
9. `method_flow`: 3–5 native editable numbered workflow cards connected by directional arrows (ideal when the paper lacks a crisp diagram or for interdisciplinary audiences).
10. `takeaways_limitations`: Two-panel synthesis pairing **Verified Contributions** (left) with **Explicit Scope & Limitations** (right) — ensures honest scientific boundaries on stage.
11. `section_divider`: Clean transition divider separating the main deck from `"Q&A & Backup Slides"`.
12. `qa_backup_card`: Dedicated Q&A backup slide pairing the anticipated tough question, crisp data-backed answer, optional supporting table/figure, and explicit boundary disclaimer.

---

## 4. Non-Redundant Speaker Notes Discipline

Speaker notes MUST add delivery value instead of copying slide bullet text verbatim (automated QA flags `jaccard > 0.65` or `notes_in_slide_ratio > 0.72` as `copy_pasted_speaker_notes`):

- **`opening_transition`**: 1 sentence bridging smoothly from the previous slide's takeaway into this slide's question.
- **`talking_points`**: 2–4 natural spoken cues explaining *intuition, why it matters to this audience, and how to read the figure/table* (not word-for-word bullet recitals).
- **`jargon_translations`** *(required for `interdisciplinary` / `industry_or_collaborators` / `grant_or_panel_reviewers` when acronyms appear)*: plain-language glosses to say aloud on first mention.
- **`timing_and_emphasis_cue`**: Target time checkpoint (e.g., `"Target ~55s (cumulative 3:10); pause 3s on red Pareto frontier curve"`).
- **`conditions_and_qa`**: Experimental conditions/caveats to state if asked + pointer to backup slide (`"If asked about OOD generalization, jump to B2"`).

---

## 5. Density & Readability Guardrails

- Main bullet count: **3–5 bullets per slide** (never 7+ bullets).
- Text density: `<= 95` English words or `<= 160` Chinese characters per main slide body.
- Minimum readable font sizes enforced by builder: Body `>= 13 pt`, Table cells `>= 10.5 pt`, Captions/Footers `>= 9.5 pt`.
- Never stretch images (aspect ratio distortion `> 8%` is an `ERROR`).
- Every content slide carries a compact provenance footer (e.g., `Source: Sec. 3.2, p. 4, Fig. 2 | Evidence: Direct Experimental`) for instant verifier traceability.
