# Reusable Academic Paper-to-PPT Benchmark & Evaluation Guide

This guide defines a reusable **5-scenario evaluation suite**, **page-level gold-standard pass criteria**, and **explicit capability boundaries** for verifying any paper-to-academic-PPT workflow.

---

## 1. Five Reusable Benchmark Scenarios

| # | Scenario | Representative Inputs | Key Risks Probed | Required Pass Gates |
|---|---|---|---|---|
| **B1** | **Experimental Paper + Institutional Dark-Header Template** | Multi-page paper PDF with schematic + experimental curves + quantitative table; 16:9 template featuring dark top header banner, corner logo, and 8pt institutional footer | Occluding institutional logo, unreadable dark-on-dark title, false `microscopic_font` errors on 8pt footer, conflating schematic (`Fig. 1`) with empirical data (`Fig. 2`) | White high-contrast title inside dark banner; logo untouched; 8pt footer preserved without status downgrade; `[Schematic]` vs `[Experimental Data]` badges accurate; `status="completed"`, `0` hard blockers |
| **B2** | **Multi-Panel Figure & Image-Equation Extraction** | Dense 2-column PDF containing multi-panel vector plots (`Fig. 2a–d`) and rasterized/outlined equations (`Eq. 1`) | Clipped axis ticks/legends in naive crops, garbled Unicode math transcription, stretched aspect ratios | High-DPI (`>= 220–260 DPI`) crops with clean margin trimming; `0%` aspect distortion; equations embedded as `equation_image` paired with variable intuition; PDF image parity verified |
| **B3** | **Quantitative Table & Native Data-Bound Chart** | Paper reporting multi-baseline metrics across heterogeneous scientific units (`%`, `ms`, `mV/dec`, `mA/cm²`, `μg/mL`, `°C`) + derived gains (`+6.3 pp`, `4.1x`) | Silent digit transposition (`94.5%` -> `95.4%`), SI scale drift (`3.2 ms` -> `3.2 s`), false alarms on equivalent notations (`degC` vs `°C`, `ug/mL` vs `μg/mL`) or exact derived deltas | Native editable OOXML table + colorblind-safe *Nature*/Okabe-Ito chart; `100%` citation & numeric/unit fidelity; `unit_mismatch` strictly blocked while equivalent units & exact derived deltas pass cleanly |
| **B4** | **Surgical Edit & Adaptation of Starting Deck** | Existing draft `.pptx` containing a phantom citation (`Fig. 99`), stale table latency (`4.8 ms` -> `3.2 ms`), copy-pasted notes, and untouched baseline reference slides | Destroying existing deck theme/slides, missing audit trail, false blocking on untouched baseline slides | `mode: "edit"` updates targeted text/cells/notes/footers non-destructively; complete before/after `change_records`; untouched baseline slides not hard-blocked; `0` blockers post-repair |
| **B5** | **Degraded Inputs & Tight-Cap Resilience** | Encrypted PDF, corrupted PDF, scanned image-only PDF, blank-only minimal template (`insufficient_placeholders: true`), tight `max_slides` cap, or missing LibreOffice renderer | Unhandled exceptions, fabricated data from labels, dropped slides/crashes, silent `null` contract keys, dishonest `"completed"` status without rendered previews | Structured zero-crash diagnostics; honest `status="partial"`/`"failed"` + `uncertainty` when encrypted or renderer absent; blank-only template builds cleanly; `0` `null` keys in `result.json` |

---

## 2. Page-Level Gold-Standard Verification Rubric (8 Gates)

Every content slide in `page_gold_standard.json` / `page_gold_standard.md` is evaluated against 8 objective gates:
1. **Claim-Driven Structure**: One distinct claim aligned with paper's narrative spine (no raw paragraph slicing).
2. **Exact Source Traceability**: Valid `(page, section, label)` locator within `[1, PDF_pages]`.
3. **Citation Consistency**: Every cited `Fig. X` / `Table Y` / `Eq. (Z)` exists in paper's ground-truth catalog.
4. **Numeric & Unit Fidelity**: Verbatim values, equivalent SI spellings, exact derived deltas/ratios verified; SI unit-scale mismatches (`ms` vs `s`) blocked.
5. **Semantic & Attribution Honesty**: Schematics vs empirical data and `this_paper` vs `prior_work` explicitly distinguished.
6. **Non-Redundant Speaker Notes**: Distinct `[Transition]`, `[Talking Points]`, and `[Conditions & Q&A]` (`notes_in_slide_ratio < 0.72`).
7. **Native Editability & Template Hygiene**: 100% native OOXML text/tables/charts, template geometry/colors/footers preserved, zero leftover `Click to add` / `TODO` placeholders.
8. **Render & Export Parity**: PDF page count equals PPTX slide count, embedded fonts/images survive PDF export, rendered PNGs have zero blank slides or edge clipping.

---

## 3. Capability Boundaries vs. Alternatives

| Dimension | Generic Commercial PPT Generators | Base Coding Agent (Raw `python-pptx`) | `paper-to-academic-ppt` Skill |
|---|---|---|---|
| **Paper-to-Slide Narrative Restructuring** | Summarizes paragraphs generically; often loses technical nuance | Prone to section-order text dumps or verbose trial-and-error | Pre-scaffolded claim-driven spine (`draft_deck_plan.json`) + 11 academic archetypes |
| **Evidence & Citation Verification** | None; frequent hallucinated figure numbers or swapped units | Manual ad-hoc checks; misses subtle unit or citation drift | Automated ground-truth catalog + 10-point QA blocking phantom citations & `unit_mismatch` |
| **Template & Starting-Deck Fidelity** | Uses proprietary locked themes; cannot surgically edit custom `.pptx` | Often overwrites colors/logos or leaves `"Click to add text"` | Preserves dark/light headers, corner logos, 8pt footers, theme XML & supports `mode: "edit"` with `change_records` |
| **Cross-Machine / Linux Portability** | Cloud-only rendering; local font drift common | Hardcodes missing Windows fonts causing LibreOffice reflow | `fc-list` metric-compatible font resolution + dual `<a:latin>`/`<a:ea>` XML + isolated LibreOffice export |
| **Explicit Non-Goals** | — | — | Does **not** fabricate unreported data, redraw raw scientific plots from scratch, or replace full manuscript peer review |
