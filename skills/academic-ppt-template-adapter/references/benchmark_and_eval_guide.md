# Template Adaptation Benchmark & Evaluation Guide (Reusable Reference)

A structured, reproducible evaluation protocol for benchmarking academic PPT template adaptation tools, Skills, and manual workflows across five canonical failure-prone scenarios.

---

## 1. Five Canonical Benchmark Cases

| Case | Scenario | Core Adaptation Stress Points | Mandatory Pass Criteria (Gold Standard) |
|---|---|---|---|
| **B1. Widescreen Migration (`4:3 -> 16:9`)** | Legacy `4:3` academic deck with mixed fonts, hardcoded colors, cropped/stretched plots, multi-figure slide, `5×5` table, native chart & notes -> strict `16:9` institutional template with dark header banner, top-right crest logo, footer bar & 2 demo slides | Real master/layout inheritance; demo-slide cleanup; aspect-ratio reflow without stretching; dark-header white title contrast; semantic highlight preservation; native chart legend & theme recoloring; whole-deck consistency | Dimensions `13.333×7.5 in` (`±0.03`); `0` demo slides left; `0` logo/header collisions; `0%` image distortion; `100%` slide/image/table-cell/chart/notes preservation; title alignment spread `<= 0.15 in`; footer & page numbers on all content slides `2..N`; PDF page & image parity |
| **B2. Reverse Compact Reflow (`16:9 -> 4:3`)** | Widescreen deck containing a `2.8:1` panoramic pipeline graphic and wide `4`-column table -> strict `4:3` conference template with dark header and bottom-left emblem | Horizontal compression (`-25%` width) without microscopic fonts or right-edge clipping; automatic switch to top-figure layout for panoramic schematics; proportional table column redistribution; bottom-left emblem avoidance | Dimensions `10.0×7.5 in`; panoramic graphic intact (`<= 8%` distortion); table font `>= 9.5 pt`; `0` bottom-left emblem occlusions; `0` hard blockers |
| **B3. Dark-Header Logo Exclusion + Slide Condensation (`10 -> 6` slides)** | Verbose 10-slide draft deck with table header units (`Latency (ms)` + `12.4`), `95% CI`, biological terms (`ectodomain`), leading bullet glyphs (`• `, `▸ `) -> strict 6-slide cap (`--max-slides 6`) on dark-header template | Intentional slide merging/skipping without false `status="partial"` sabotage; table header-unit proximity resolution; no double bullets (`• ▸`) on native `BODY` placeholders; `#FFFFFF` contrast on dark header; auto-loaded custom contract fields | Exactly `6` slides (`<= max_slides`); `hard_error_count == 0` & `status == "completed"`; advisory `dropped_slides_during_migration` logged transparently; zero double bullets; zero `null` required `output_contract` fields |
| **B4. Bilingual CJK + English Paper-to-Template Build** | Multi-page bilingual research PDF with schematics, experimental curves, quantitative table & Limitations section -> institutional `16:9` template | High-DPI caption-guided figure cropping; semantic `[Schematic]` vs `[Experimental Data]` labeling; dual-slot OOXML `<a:latin>` + `<a:ea>` font assignment; KPI callout strips & left-stripe takeaway banners matching target `clrScheme`; page-level evidence mapping | Explicit `<a:ea>` XML slot written on CJK runs; `100%` content-slide evidence coverage; `100%` citation & numeric+unit verification (incl. `%`, `degC`/`°C`, `ug/mL`/`μg/mL`, `mA/cm2`/`mA/cm²`, exact derived deltas); zero phantom citations |
| **B5. Adversarial Negative & Edge-Case Suite** | Blank-only minimal template (`insufficient_placeholders`); corrupted `.pptx`; AES-256 encrypted PDF; real contradictory scale bug (`3.2 s` vs `3.2 ms`); injected phantom citation (`Fig. 99`), `TODO:` prompt, stretched figure, logo overlap, low contrast, missing PDF image & font substitution | Honest graceful degradation without crashes or fabrication; accurate hard-blocker interception vs advisory warning separation; exported PDF font-substitution detection | Blank template compiles cleanly (`0` hard errors); corrupted `.pptx` / encrypted PDF report honest diagnostic status without crash; real `unit_scale_mismatch`, `phantom_figure_or_table_citation`, and `leftover_placeholder_prompt` exit `1` (`status="partial"`); stylistic/compression checks emit advisory warnings without false `partial` |

---

## 2. Capability & Boundary Comparison Matrix

| Dimension | Manual PowerPoint Copy-Paste | Unassisted Base Agent (Ad-Hoc Script) | `academic-ppt-template-adapter` Skill |
|---|---|---|---|
| **Master & Layout Inheritance** | Manual layout re-selection per slide; easy to leave stale layouts on slides `4..N` | Frequently resizes old deck or recreates blank slides without template master | Always builds from real `template.pptx` base package; cleans demo slides; maps real layouts & placeholders |
| **Branding & Dark-Header Protection** | Manual trial-and-error moving titles away from logos | Often writes dark text onto dark banners or places figures over corner crests | Automatic master/layout zone forensics (`header_banner`, `corner_logo_*`, `footer_bar`, sidebars) + `#FFFFFF` dark-header contrast |
| **Aspect-Ratio & Chart Reflow** | Manual resizing risks distorting plots and breaking multi-column alignment | Stretches bounding boxes linearly (`1.33x`) or drops native charts | Crop-baked aspect-locked images (`0%` distortion), panoramic auto-top reflow, proportional table columns, themed native chart reconstruction |
| **CJK + Latin Cross-Platform Export** | Breaks unpredictably when moving Windows `.pptx` to Linux LibreOffice | Sets only `run.font.name` (`<a:latin>`), omitting `<a:ea>` and ignoring `fc-list` | `fc-list` metric-compatible resolution + dual `<a:latin>` & `<a:ea>` XML slots + real exported PDF embedded-font & image-parity inspection |
| **Factual Calibration & Reproducibility** | No automated numeric/unit check or page-level evidence map | Either skips numeric verification or triggers false `partial` on `degC`/`95% CI`/`ectodomain` | Equivalent-unit normalization, proximity header-unit lookup, exact derived delta check, strict 12 hard blockers vs advisory warnings, plus `page_gold_standard.json/.md` & `self_check.py` |
| **Known Boundaries (Honest Scope)** | Full manual visual control over bespoke SmartArt/illustrations | Unpredictable quality; no repeatable audit trail | Complex SmartArt XML & exotic secondary-axis combo charts degrade to clean extracted text / lossless native tables with explicit `change_records` |

---

## 3. Reproducible Verification Commands

```bash
# 1. Inspect & emit draft adaptation plan
python -B scripts/inspect_sources_and_template.py \
  --case-json <case.json> --input-dir <input_dir> \
  --out-dir <work_dir>/inspect --emit-skeleton <work_dir>/adaptation_plan.json

# 2. Run deterministic compile -> LibreOffice PDF/PNG -> 12-point QA -> page gold standard -> result.json
python -B scripts/run_pipeline.py \
  --case-json <case.json> --inspect-report <work_dir>/inspect/inspection_report.json \
  --plan <work_dir>/adaptation_plan.json --work-dir <work_dir> --out-dir <out_dir>

# 3. Independently verify deliverables & zero-null contract compliance
python -B scripts/self_check.py --output-dir <out_dir> --case-json <case.json>
```
