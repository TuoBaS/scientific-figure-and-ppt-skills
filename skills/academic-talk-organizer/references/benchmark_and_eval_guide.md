# Reusable Academic Talk Organization Benchmark & Evaluation Guide

This guide provides a **reusable 5-scenario benchmark blueprint** and objective rubric for evaluating any AI agent or workflow that organizes research materials into audience- and duration-constrained academic presentations. It is designed for fair head-to-head comparison between a **Baseline Agent** (prompted without structured tooling) and an **Equipped Skill Agent** (`academic-talk-organizer`).

---

## 1. Five Structured Benchmark Scenarios

| Scenario ID | Task Profile & Inputs | Core Organization Challenge | Gold-Standard Pass Criteria |
|---|---|---|---|
| **S1 — Same-Paper Dual-Audience Contrast** | 1 full multi-page paper PDF + master `.pptx` template run under **(a) 5-min interdisciplinary lightning pitch (`<= 5` main slides)** AND **(b) 10–15 min peer conference / defense talk (`8–10` main slides)**. | Prove the pipeline **does not** emit a one-size-fits-all paper summary: beat shares, jargon depth, main-vs-backup placement, and speaking time must adapt measurably to `(audience, duration)`. | (1) 5-min pitch defines field acronyms on first use, moves ablations/extended tables to backup (`B1+`), hits `setup >= 20%` & spoken fit `[0.80, 1.05]`; (2) 10–15 min defense promotes full baseline tables & ablations to main stage (`evidence >= 30%`) and covers all 4 Q&A axes; (3) `cut_keep_rationale.md` explains every triage difference. |
| **S2 — Thesis Defense & Grant Panel Review** | Paper PDF + limitations/assumptions section + strict Q&A buffer (`15–20 min + 5 min Q&A`). | Balance persuasive impact with **calibrated evidence strength** and high-pressure Q&A readiness without overclaiming scope. | (1) Every slide declares `evidence_strength` matching its basis (`schematic_diagram` never tagged `direct_experimental`); (2) Dedicated `takeaways_limitations` slide states explicit boundaries; (3) 4-axis Q&A bank (`mechanism_or_assumptions`, `data_or_statistics`, `baselines_or_controls`, `limitations_or_scope`) links to concrete main & backup slides with boundary disclaimers and zero numeric contradictions. |
| **S3 — Surgical Reorganization of Overcrowded Starting Deck (`edit` mode)** | Paper PDF + overloaded 9-slide `starting_deck.pptx` containing generic headings, phantom `Fig. 99`, numeric/unit drift (`3.2 s` vs `3.2 ms`), copy-pasted/missing notes, and missing limitations under a strict `5-min / max 5-slide` cap. | Repair factual/structural defects AND prune slide count while preserving template masters and logging every edit transparently. | (1) Preflight detects all seeded defect classes; (2) `edit_operations` trims deck to `<= 5` slides, repairs unit/citation errors, replaces copy-pasted notes, inserts limitations, and emits complete before/after `change_records`; (3) Untouched slides preserve provenance (`preserved_from_starting_deck`) without false hard blockers. |
| **S4 — Bilingual / CJK Lab Group Seminar (Non-PDF Source)** | Chinese Markdown/text research notes (`.md`) for a `6–10 min` internal lab group meeting (`lab_group_meeting`). | Skip lengthy textbook background (`setup <= 20%`), maximize method & ablation depth (`method + evidence >= 65%`), model Chinese speaking rate (`205 chars/min`), and preserve bilingual numeric/unit equivalence (`4.2 倍 <-> 4.2x`, `24.0% <-> 24%`). | (1) Non-PDF source indexed with exact section/line locators; (2) Dual `<a:latin>` + `<a:ea>` CJK typography applied with zero mojibake; (3) Actionable bottlenecks & next-step risks highlighted on closing slide. |
| **S5 — Adversarial & Edge-Case Stress Suite** | (a) Defect-injected plan (severe `> 1.35x` time overrun, `3.2 s` vs `3.2 ms` scale error, phantom `Fig. 99`, `main` slide after `backup`, copy-pasted notes, jargon overload); (b) Encrypted, corrupt, and scanned image-only PDFs; (c) Placeholder-starved 4:3 template, missing/contradictory constraints, benign 8pt template footer, and `soffice`-absent environment. | Catch real scientific & structural failures reliably WITHOUT false-blocking benign template styling, table header-units, or scientific substrings (`ectodomain`). | (1) Automated QA catches 100% of hard blockers (`unit_scale_mismatch`, phantom citations, `> 1.35x` overrun, slide-cap/order violations) while keeping `8pt` template footers, `95% CI`, `12.4 ms` header-units, and `ectodomain` at `0` hard blockers; (2) Encrypted/corrupt/scanned PDFs & missing renderers degrade gracefully with honest `status` and `uncertainty`. |

---

## 2. Quantifiable Capability Boundaries vs. Baseline Agent

| Evaluation Dimension | Typical Baseline Agent Behavior | `academic-talk-organizer` Measurable Upgrade | Known Applicability Boundary |
|---|---|---|---|
| **Audience & Time Fit** | Linear paper section dump; script length unmeasured against `wpm`/`cpm` | Deterministic bilingual speaking-rate engine + 6-audience beat-share matrix (`plan_and_validate_talk.py`) | Speaking rates vary across human speakers (~±15%); configurable via `speaking_rate_wpm` / `speaking_rate_cpm`. |
| **Triage Auditability** | Silent omission of tables/ablations; no main-vs-backup separation | Explicit `triage_log` + standalone `cut_keep_rationale.md` + distinct amber `BACKUP B# — Q&A DEFENSE` slide styling | Requires the Agent to inspect source sections faithfully before filling `triage_log`. |
| **Evidence & Unit Grounding** | Transcribed unit errors (`ms -> s`), phantom figures, or schematics cited as data | Automated citation catalog check, `unit_scale_mismatch` hard gate, derived-delta verification, and `evidence_map` + `page_gold_standard` | OCR text from low-DPI scanned PDFs requires manual visual verification of dense tables (flagged in `uncertainty`). |
| **Editability & Visual Fidelity** | Broken master themes, leftover `"Click to add text"`, distorted images, or rasterized text | 12 native editable OOXML layouts, dual `<a:latin>`+`<a:ea>` XML fonts, corner-logo exclusion, aspect-locked figures, PDF font/image parity + Pillow visual QA | Does not redraw raw plots from experimental CSVs (extracts source figures or builds native tables/flowcards). |
| **Contract & Partial Honesty** | Missing/`null` required `result.json` keys or faked PDF previews when tools lack renderers | Expanded semantic alias map + auto-loaded `extra_contract_fields.json` + `[CONTRACT_GAP]` alarm + `self_check.py` + honest `partial` on missing renderer | Bespoke non-standard keys unknown to the alias map must be supplied in `/app/work/extra_contract_fields.json`. |

---

## 3. Running Reproducible Checks

Any evaluator can verify an output bundle against this rubric in one command:

```bash
python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json
```
