# Page-Level Gold Standard Template (页级金标准模板)

`deck_engine.py` and `run_pipeline.py` automatically emit **`page_gold_standard.json`** and **`page_gold_standard.md`** alongside `evidence_map.json/.md` so any human reviewer or automated verifier can independently audit every slide's scientific and structural pass criteria.

---

## Required Fields per Slide (`page_gold_standard.json`)

| Field | Purpose | Pass Standard |
|---|---|---|
| `slide_number` & `slide_id` | Stable slide address across revisions | Matches actual `.pptx` slide order & persistent OOXML `slide_id` |
| `narrative_role` | Storyline function (`motivation_gap`, `method_overview`, `main_results`, `ablation_analysis`, `limitations_future`, etc.) | Forms an explicit, non-redundant problem -> method -> evidence -> boundary arc |
| `core_claim` | One-sentence concrete takeaway of the slide | Specific analytical assertion, not a generic heading (`"Results"`) |
| `required_facts_and_units` | Exact numbers, error bars (`±`), units, and experimental conditions that MUST appear verbatim | Zero casual rounding (`94.52%` stays `94.52%`), zero unit drift (`ms` vs `s`) |
| `visual_and_redraw_policy` | Visual asset type + explicit `redraw_native_chart` / `redraw_native_table` / `quote_original_only` decision | Native charts strictly bound to verified CSV/table data; bitmaps/schematics quoted verbatim |
| `evidence_locators` | Source paper `Fig. X` / `Table Y` / `Sec. Z` / `p. N` + attribution (`this_paper` vs `prior_work`) | Every citation exists in inspected source catalog; PDF pages within valid bounds |
| `has_speaker_notes` | Non-redundant presenter guidance present (`[Transition]` / `[Talking Points]` / `[Conditions & Q&A]`) | `true` for all content slides; Jaccard overlap with slide text `< 0.60` |
| `pass_criteria` | Explicit per-slide verification checklist | Independently verifiable by `scripts/render_and_audit.py` and `scripts/self_check.py` |

---

## Independent Reviewer Verification Command

```bash
python -B /skills/weekly-skill/scripts/self_check.py \
  --out-dir /app/output \
  --case-json /input/case.json
```
