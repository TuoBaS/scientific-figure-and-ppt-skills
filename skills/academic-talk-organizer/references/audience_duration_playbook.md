# Audience × Duration Playbook (`academic-talk-organizer`)

Academic talk organization is **NOT** uniform paper summarization. The exact same research paper must be restructured along completely different narrative ratios, abstraction depths, jargon budgets, content triage rules, and Q&A defenses depending on **(1) Presentation Goal**, **(2) Audience Profile**, and **(3) Strict Speaking Duration**.

---

## 1. Audience Profile Matrix (6 Academic Contexts)

| `audience_type` | Prior Knowledge | Primary Scrutiny / Decision Criterion | Beat Time Share (Hook+Context / Method / Evidence / Limits+Impact) | Jargon Policy | Mandatory Elements |
|---|---|---|---|---|---|
| `specialist_peers` | High in subfield; knows standard baselines & metrics | Technical novelty, fair baseline setup, ablations, reproducibility | **15% / 30% / 40% / 15%** | `domain_standard_allowed` | Key mechanism intuition, strongest quantitative gain vs SOTA, ablation proof, failure mode |
| `defense_committee` | Deep domain/adjacent experts evaluating rigor & authorship | Contribution boundary, methodological validity, statistical/experimental rigor, honest limitations | **15% / 25% / 35% / 25%** | `define_on_first_use` | Clear research gap & contribution claim, method assumptions, controlled evidence, explicit limitations/future work, 2–4 backup Q&A slides |
| `interdisciplinary` | Broad scientific literacy, NOT subfield jargon | Why the problem matters, high-level intuition of the breakthrough, concrete impact & scope | **30% / 20% / 30% / 20%** | `strict_plain_language` (max <= 2 unexplained acronyms/slide; define on first use + translate in notes) | Concrete problem hook, schematic intuition (no raw equation wall), 1–2 intuitive quantitative wins, real-world/cross-field implications |
| `grant_or_panel_reviewers` | Mixed senior reviewers judging evidence strength & risk | Claim-to-evidence strength, feasibility, cost/risks, clear delta over prior art | **22% / 20% / 38% / 20%** | `define_on_first_use` | Measurable goal delta, calibrated evidence strength (no overclaiming), robustness/error bars, explicit risks & mitigation |
| `lab_group_meeting` | Close collaborators & PI knowing local context | Method details, experimental bottlenecks, diagnostic anomalies, next-week action plan | **10% / 40% / 35% / 15%** | `domain_standard_allowed` | Minimal background; deep dive on pipeline/ablation/error analysis, open blockers & concrete next steps |
| `industry_or_collaborators` | Applied engineers / partners focused on utility & constraints | Cost, throughput, latency, scalability, operating boundaries, integration effort | **25% / 18% / 37% / 20%** | `strict_plain_language` | Operational baseline comparison, cost/efficiency numbers with exact units, deployment constraints & failure envelope |

---

## 2. Duration × Slide-Count × Pacing Matrix

Speaking-rate defaults (configurable in `time_budget`):
- **English delivery**: `135 words/min` (`2.25 words/sec`), plus `+5 sec` visual pause per figure/table slide.
- **Chinese delivery**: `205 chars/min` (`3.42 chars/sec`), plus `+5 sec` visual pause per figure/table slide.
- **Total talk fit window**: Estimated spoken main-talk duration must stay within **`[0.80, 1.05] × main_talk_minutes`** (neither rushed overrun nor severely under-delivered).
- **Per-slide pacing guardrails**:
  - Title slide: `15–35 sec`
  - Standard main slide: `35–130 sec` (for lightning talks `<= 5 min`: `25–75 sec`)
  - Never create a 10-second micro-flash content slide or a >180-second monologue wall slide unless `duration >= 25 min` and explicitly justified.

| Duration Tier (`main_talk_minutes`) | Typical Format | Target Main Slides | Target Sec/Slide | Triage Discipline (Cut / Keep / Backup) |
|---|---|---|---|---|
| **Ultra-short (`2–5 min`)** | Lightning pitch / elevator spotlight / 3MT | **3–5 main** (+ 1–3 backup) | `40–70 sec` | **Ruthless cut**: 1 Problem/Gap, 1 Method intuition, 1–2 headline quantitative evidence slides, 1 Takeaway+Scope. Move ALL secondary ablations, extended tables, equations, and related work to `move_to_backup` or `cut`. |
| **Short (`6–12 min`)** | Standard conference oral / short seminar | **6–10 main** (+ 2–4 backup) | `55–85 sec` | **Focused spine**: 1 Title, 1–2 Hook+Gap, 2 Method (architecture + key mechanism), 2–3 Primary Result + 1 Key Ablation, 1 Takeaways+Limitations. Move hyperparameter tables, extra datasets, and proofs to `move_to_backup`. |
| **Medium (`13–20 min`)** | Extended conference talk / lab deep dive / review | **10–15 main** (+ 3–5 backup) | `65–95 sec` | **Full arc**: Add deeper baseline fairness comparison, error/failure analysis, and explicit trade-off curve. Keep raw appendix tables/derivations in backup. |
| **Long (`21–35 min`)** | Thesis defense / invited seminar / committee review | **15–22 main** (+ 4–6 backup) | `75–110 sec` | **Rigorous defense**: Include formal problem formulation, systematic ablations, sensitivity/robustness checks, explicit limitations & scope boundaries, and rich backup Q&A cards. |

*Hard rule*: If `case.json` or `task.md` specifies explicit `min_slides` / `max_slides` / `duration_minutes`, **the explicit task constraints ALWAYS override the table defaults above**. If slide count and duration conflict (e.g., 3 minutes with 15 mandatory slides), flag the contradiction honestly in `uncertainty` and compress per-slide word budgets strictly to stay within time!

---

## 3. Content Triage Decision Protocol (`triage_log`)

Every major element discovered in `inspection_report.json` (each paper section, key figure, key table, and limitation) MUST receive an auditable triage disposition:

1. **`keep_main`**: Essential to establish the core talk goal for this audience within the time budget. Must specify `target_slide_id` (e.g., `"S4"`).
2. **`move_to_backup`**: High scientific/defense value (ablations, hyperparameter details, full baseline tables, derivations, secondary datasets), NOT needed to convey the main narrative on stage, but essential when questioned. Must link to a backup slide (`"B1"`) or Q&A entry (`"QA2"`).
3. **`merge_into_slide`**: Relevant supporting fact compressed into a single bullet, callout strip, or speaker-note caveat inside an existing main slide (`target_slide_id`).
4. **`cut`**: Out of scope for this audience/duration (e.g., lengthy literature survey in a 5-min pitch, implementation boilerplate in an interdisciplinary overview). Must state a concrete rationale referencing `(goal, audience, duration)` — never silently drop core limitations or primary metrics without explanation!

---

## 4. Mandatory 4-Axis Q&A Readiness Checklist (`qa_preparation`)

Every talk plan must anticipate tough questions across at least **4 axes** (minimum 3 axes for `<= 4 min` lightning talks, all 4 axes for `>= 5 min` talks):
1. `mechanism_or_assumptions` — Why does the method work? Which key assumption could break?
2. `data_or_statistics` — Sample size, variance/error bars, data leakage, measurement conditions, or statistical significance?
3. `baselines_or_controls` — Are baseline comparisons fair (same budget/hardware/split)? What did ablations isolate?
4. `limitations_or_scope` — Where does it fail? What cost/generalization boundary did the study NOT test?

Every Q&A entry must provide:
- `linked_main_slides` (valid main slide IDs)
- `linked_backup_slide` (valid backup slide ID if a backup slide is built, else `null`)
- `source_evidence` (exact paper section/page/table/figure)
- `verbal_answer` (consistent with every number and claim in the main deck — zero contradictions!)
- `boundary_disclaimer` (honest statement of what cannot be claimed from current evidence)
