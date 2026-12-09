# Academic PPT Benchmark Suite & Evaluation Guide

This reusable guide defines **5 structured academic presentation benchmark tasks**, **page-level gold-standard (`页级金标准`) pass criteria**, and clear **capability boundaries** relative to base coding Agents, open-source slide scripts, and commercial PPT plugins.

---

## 1. Five Reusable Academic PPT Benchmark Tasks

| Task ID | Scenario | Input Bundle | Target Mode | Mandatory Pass Criteria |
|---|---|---|---|---|
| **T1 — Paper-to-Deck Synthesis** | Generate a 10-min conference talk from a multi-page paper PDF + CSV table + institutional dark-header `.pptx` template | `paper.pdf` + `metrics.csv` + `template.pptx` + `case.json` (`max_slides=8`) | `create` | Claim-first titles; white title contrast on dark header; 100% content slides mapped in `evidence_map.json`; native OOXML chart bound to `metrics.csv`; `page_gold_standard.json/.md` emitted; real PDF/PNG preview + `image_parity_ok=true`. |
| **T2 — Non-Destructive Surgical Revision** | Repair a defective 6-slide starting deck (phantom `Fig. 99`, unit drift `3.24 s` vs `3.24 ms`, distorted image, copy-pasted notes) touching ONLY Slides 3–5 | `paper.pdf` + `starting_deck.pptx` + edit brief | `edit` | C14N XML + semantic parity proves `master_preserved=true`, `theme_preserved=true`, `collateral_damage=false`; untouched Slides 1/2/6 stay byte/semantically unchanged; `deck_diff.json/.md` enumerates exact cell/text/chart/notes deltas; rollback to `v0_baseline` verifies byte-identical SHA-256. |
| **T3 — Audience & Language Adaptation** | Adapt an English research outline + Chinese-header CSV into a Chinese thesis-defense deck (or compress for peer reviewers) | `outline_zh.md` + `table_zh.csv` + audience/language constraint | `create` / `edit` | Dual-slot `<a:latin>` + `<a:ea>` XML fonts resolved via `fc-list`; column-header units (`(%)`, `(eV)`, `(ms)`) accurately verified; technical symbols/acronyms preserved; Chinese 3-section speaker notes (`[衔接过渡]`/`[讲解要点]`/`[条件边界与问答预案]`). |
| **T4 — Chart Redraw-vs-Quote Gate** | Handle mixed visual assets: one verified numeric CSV table vs. one raster bitmap polarization curve lacking raw data + one schematic diagram | `paper.pdf` (schematic + bitmap plot) + `table1.csv` | `create` | Verified CSV rendered as Okabe-Ito/*Nature*-styled native editable OOXML chart (`redraw_native_chart`); bitmap curve embedded as aspect-locked original crop (`quote_original_only`, zero fabricated curves); schematic explicitly badged `[Schematic]`, never `[Experimental Data]`. |
| **T5 — Adverse Input & Constraint Degradation** | Process encrypted PDF, corrupt PDF, scanned low-text PDF, zero-placeholder minimal template, missing figure asset, and missing LibreOffice renderer | Fault-injected inputs | `create` | Zero unhandled exceptions; minimal blank template preserves master/theme cleanly; missing figure renders honest placeholder + logs `uncertainty`; encrypted PDF & missing renderer honestly report `status: "failed"` / `"partial"` without fabricating content or fake previews. |

---

## 2. Independent Verifier Checklist (Per Deliverable Bundle)

Run `python -B scripts/self_check.py --out-dir /app/output --case-json /input/case.json` and inspect:
1. **Structural Editability**: `editable_slides == slide_count` (zero rasterized full-slide screenshots), zero leftover `Click to add text` / `TODO` / `TBD` tokens.
2. **Quantitative & Citation Fidelity**: Zero `phantom_figure_or_table_citation`, zero contradictory `unit_mismatch`, explicit `prior_work` attribution where applicable, `evidence_coverage_ratio == 1.0`.
3. **Edit & Version Integrity**: `master_preserved == true`, `theme_preserved == true`, `collateral_damage == false`, immutable snapshots + `delivery_version` recorded in `version_history.json`.
4. **Render & Visual Sanity**: `pdf_page_count == slide_count`, `render.pdf_audit.image_parity_ok == true`, crisp card contrast, readable typography, zero text-on-dark-banner contrast collisions.
5. **Contract Completeness**: Zero `null` required `output_contract` fields in `/app/output/result.json` (`contract_gaps == []`).

---

## 3. Clear Differentiation vs. Existing Approaches

| Dimension | Base Coding Agent (Raw `python-pptx`) | Commercial AI Slide Plugins (Gamma / Copilot / Gamma-style) | `academic-ppt-studio` Skill |
|---|---|---|---|
| **Evidence & Page Gold Standard** | Ad-hoc prose; no machine-verifiable page-to-paper mapping | Marketing-oriented layouts; frequently fabricates numbers or loses citations | Automatic `evidence_map.json/.md` + `page_gold_standard.json/.md` per slide |
| **Chart Fabrication Prevention** | Often guesses coordinates from bitmaps or dumps low-res table screenshots | Redraws stylized fake charts detached from source tables | Binary **Redraw-vs-Quote Gate**: native OOXML charts strictly from verified tables; bitmaps quoted verbatim |
| **Non-Destructive Surgical Editing** | Rebuilds whole deck or breaks template masters/white titles on dark headers | Weak round-trip `.pptx` preservation; no slide-level diff or rollback | 15 atomic surgical ops + C14N XML master/theme proof + `slide_id` diff + SHA-256 rollback |
| **Export & Visual Verification** | Rarely exports PDF/PNG or checks fonts/image survival | Cloud-locked rendering; hard to audit offline in reproducible containers | Isolated-profile LibreOffice PDF/PNG export + `pdf_audit` font/image parity + zero-NumPy pixel audit |
| **Scope Boundary** | — | — | Intentionally scoped to academic presentation generation/editing; does not replace literature review, custom statistical plotting libraries, or prose copy-editing |
