---
name: academic-talk-organizer
description: Organize papers, notes, tabular data, or draft decks into audience- and time-constrained academic talks with auditable Cut/Keep/Backup triage, calibrated evidence strength, crisp native vector charts, non-redundant speaker notes, 4-axis Q&A defense, template-faithful editable .pptx (Modes A/B/C), C14N master preservation, PDF/PNG previews, and 12-point QA.
---

# Academic Talk Organizer (`academic-talk-organizer`)

Public Repo: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer

Dual-Engine Evidence-Backed Talk Organization Suite (**Mode A Declarative** + **Mode B Composable `deck_kit.py` on Organizer Master Template** + **Mode C Forensic Surgical Edit of Starting `.pptx`**). Never fabricate data/citations; report unreadable PDFs, constraint conflicts, or missing renderers honestly in `uncertainty`.

## Core Rules

1. **Read Actual Inputs**: Inspect `/input/case.json`, `/input/task.md`, `*_indexed_text.txt`, `tabular_datasets`, and `pptx_inventory`.
2. **Audience & Duration Fit**: Match beat shares (`setup/method/evidence/closing`), jargon depth, and spoken duration (`[0.80, 1.05] × main_talk_minutes`, EN `135 wpm` / ZH `205 cpm`) per `references/audience_duration_playbook.md`.
3. **Auditable Triage**: Log `keep_main`, `move_to_backup`, `merge_into_slide`, or `cut` + locator & rationale (`content_triage.json`, `cut_keep_rationale.md`).
4. **Assertion Title + Calibrated Evidence + Main/Backup Split**: One claim per title (no `"Results"`/`"Methods"`), explicit `evidence_strength` + source footer + clock window (`mm:ss–mm:ss`), exact units (`ms` vs `s`), and `main` slides before `backup_divider`/`backup` (`BACKUP B# — Q&A DEFENSE`).
5. **Non-Redundant Notes & 4-Axis Q&A**: Notes give transitions, intuition, and timing cues (never copy bullets). Cover `mechanism_or_assumptions`, `data_or_statistics`, `baselines_or_controls`, and `limitations_or_scope` linked to backup slides & locators.
6. **Crisp Vector Charts**: Prefer native editable `python-pptx` charts (`chart` or `deck_kit.add_native_or_hq_chart`) with numeric ticks, bar labels, and Okabe-Ito colors.

---

## Step 1 — Turn-1 Forensic Preflight & 3-Mode Routing

Paths: Skill `/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always use `python -B`.

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/draft_talk_plan.json --render-pages --ocr-if-scanned
```
*(Optional PDF figure crops: `extract_figures.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220`)*

Check `inspection_report.json` (`recommended_workflow`, `pptx_inventory`, `figure_table_catalog`, `limitations`, `tabular_datasets`) and route:

| `/input` Assets | Mode | Engine & Verification |
|---|---|---|
| Papers / notes / CSV only | **Mode A — Declarative Spec** | Author `/app/work/talk_plan.json` -> `run_pipeline.py --spec` |
| Organizer `.pptx`/`.potx` master | **Mode B — Composable `deck_kit.py`** | Preserve 100% Master/Layout/Theme XML (C14N verified) -> `run_pipeline.py --audit-existing` |
| Starting `.pptx` to revise | **Mode C — Forensic Surgical Edit** | Edit targeted shapes via `pptx_inventory`, keep untouched slides intact (`collateral_damage == false`) -> `run_pipeline.py --audit-existing --starting-pptx` |

---

## Step 2 — Execute Chosen Mode

### Mode A — Declarative Spec (`run_pipeline.py --spec`)
Fill `/app/work/draft_talk_plan.json` -> `/app/work/talk_plan.json`. Layouts: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `chart`, `table`, `method_flow`, `takeaways_limitations`, `section_divider`, `qa_backup_card`.

```json
{
  "case_id": "<id>", "mode": "create", "audience": "interdisciplinary", "duration_minutes": 5, "max_slides": 5,
  "triage_log": [{"item_id": "T1", "source_unit": "Table 1", "source_locator": "Sec. 4, p. 4", "decision": "keep_main", "target_slide_id": "S4", "rationale": "Core proof."}],
  "slides": [{
    "slide_id": "S4", "slide_role": "main", "narrative_beat": "key_evidence", "layout": "chart",
    "title": "<Assertion headline>", "single_claim": "<Takeaway>", "evidence_strength": "direct_experimental", "allocated_seconds": 70,
    "kpis": [{"value": "94.5% ± 0.4%", "label": "Recall", "delta": "+8.3 pp"}],
    "bullets": [{"lead": "Headline", "text": "<Finding + unit>"}],
    "chart": {"chart_type": "column", "title": "Recall (%)", "categories": ["Base", "Ours"], "y_min": 80, "y_max": 100, "show_data_labels": true, "series": [{"name": "Recall", "values": [86.2, 94.5]}]},
    "speaker_notes": {"opening_transition": "<Bridge>", "talking_points": ["<Intuition>"], "conditions_and_qa": "<Caveat + B1>"},
    "evidence": [{"label": "Table 1", "section": "Sec. 4", "page": 4, "quote_or_value": "94.5% ± 0.4%"}]
  }],
  "qa_bank": [{"qa_id": "QA1", "category": "mechanism_or_assumptions", "question": "<Q>", "linked_main_slides": ["S4"], "linked_backup_slide": "B1", "source_evidence": "Sec. 4.2, p. 4", "verbal_answer": "<Answer>", "boundary_disclaimer": "<Limit>"}]
}
```
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --spec /app/work/talk_plan.json --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```

### Mode B — Composable `deck_kit.py` on Organizer Master Template (Recommended for Custom Masters)
Use `pptx_inventory.template` (exact layout indices, placeholders, theme colors). In `/app/work/build_deck.py`:
- `dk.load_template_or_deck("/input/template.pptx", clear_slides=True)` + add slides on organizer layouts + `dk.clean_empty_placeholders`.
- Compose via `dk.add_evidence_badge_and_timing`, `dk.add_kpi_strip`, `dk.add_native_or_hq_chart`, `dk.add_takeaway_banner`, `dk.add_source_footer`, `dk.set_speaker_notes`.
- Record provenance/triage/Q&A with `rec = dk.TalkPlanRecorder(case_id, mode="create")` -> `prs.save("/app/output/presentation.pptx")` + `rec.export("/app/work", "/app/output")`, then audit:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing /app/output/presentation.pptx --template /input/template.pptx --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```

### Mode C — Forensic Surgical Edit of Starting `.pptx` (Recommended for Deck Revision)
Read `pptx_inventory.starting_deck` (`shape_id`, `name`, `text_preview`, `notes_preview`). Open `dk.load_template_or_deck("/input/starting_deck.pptx", clear_slides=False)`, update ONLY target slides via `dk.surgical_update_slide_text(sl, shape_name_or_idx, ..., recorder=rec, slide_index=i, reason=...)` & `dk.set_speaker_notes(...)`, export `rec.export("/app/work", "/app/output")`, and audit:
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py --audit-existing /app/output/presentation.pptx --starting-pptx /input/starting_deck.pptx --work-dir /app/work --out-dir /app/output --case-json /input/case.json
```

---

## Step 3 — Mandatory 2-Pass Self-Critique Loop

1. **Pass 1 (Early Build)**: Complete runnable build + `/app/output/result.json` by turns 4–6.
2. **Visual & QA Audit**: Inspect `/app/output/previews/slide_*.png` (ticks, bar labels, zero overlaps/clipping, backup badges) and `/app/output/qa_report.json`:
   - Clear all **hard blockers** (`hard_blocker_count == 0`): `phantom_figure_or_table_citation`, `unit_scale_mismatch`, `time_budget_overrun` (`> 1.35x`), `exceeds_max_main_slides`, `main_slide_after_backup`, `leftover_placeholder_prompt`, `unmapped_content_slide`, `page_out_of_pdf_range`, `schematic_mislabeled_as_experimental`, `missing_prior_work_attribution`, `non_editable_rasterized_slide`, `blank_rendered_slide`, `template_dimension_mismatch`.
   - Check `visual_craft_metrics` (`assertion_headline_ratio`, `notes_non_duplication_ratio`, `time_budget_match`, `master_theme_preserved`, `collateral_damage == false`).
   - On **`[CONTRACT_GAP]`**, write custom keys to `/app/work/extra_contract_fields.json` (auto-merged).
3. **Pass 2 (Polish)**: Fix any layout, pacing, chart, or contract defect until `self_check_pass == true`, `hard_blocker_count == 0`, and `contract_gaps == []`.

## Fallbacks & References
- **Unreadable PDFs / Missing LibreOffice**: Report honest `partial`/`failed` + `uncertainty`.
- **Docs**: `references/` (`talk_plan.schema.json`, `evidence_map.schema.json`, `audience_duration_playbook.md`, `narrative_and_layout_guide.md`, `talk_gold_standard_template.md`, `benchmark_and_eval_guide.md`, `exception_playbook.md`), `examples/`.
