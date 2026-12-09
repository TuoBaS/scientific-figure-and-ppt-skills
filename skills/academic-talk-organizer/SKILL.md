---
name: academic-talk-organizer
description: Organize research papers, notes, or draft decks into audience- and time-constrained academic talks with auditable Cut/Keep/Backup triage, calibrated evidence strength, timed non-redundant speaker scripts, 4-axis Q&A prep, evidence map & gold standard, template-faithful editable .pptx, PDF/PNG previews, and 12-point QA. Use for lightning pitches, group meetings, conference orals, defenses, or panel reviews.
---

# Academic Talk Organizer (`academic-talk-organizer`)

Public Repo: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer

Turn papers (PDF), notes (`.md`/`.txt`), or draft decks (`.pptx`) into **audience-calibrated, time-disciplined, evidence-traceable academic talks** with auditable Cut/Keep/Backup triage. Never fabricate scientific data or trust filenames over actual files; report encrypted PDFs, constraint conflicts, or missing renderers honestly in `uncertainty`.

## Core Rules

1. **Read Actual Inputs**: Inspect `/input/case.json`, `/input/task.md`, and `*_indexed_text.txt` before drafting.
2. **Audience & Time Drive Narrative**: Match beat shares (`setup / method / evidence / closing`), jargon depth, and spoken duration (`[0.80, 1.05] × main_talk_minutes`, EN `135 wpm` / ZH `205 cpm`) per `references/audience_duration_playbook.md`.
3. **Auditable Triage (`triage_log`)**: Record `keep_main`, `move_to_backup`, `merge_into_slide`, or `cut` + rationale for key sections/figures/tables/limitations (emits `cut_keep_rationale.md`).
4. **One Slide = One Claim + Main/Backup Split**: Speakable claim titles (no `"Results"`/`"Method"`), calibrated `evidence_strength`, exact units (`ms` vs `s`), valid `Fig./Table/Eq.` IDs, and contiguous `main` slides before `backup_divider`/`backup` (`BACKUP B# — Q&A DEFENSE` badge).
5. **Non-Redundant Notes & 4-Axis Q&A**: Notes add transitions, intuition, jargon glosses, and Q&A links (never copy bullets). Cover `mechanism_or_assumptions`, `data_or_statistics`, `baselines_or_controls`, and `limitations_or_scope` with boundary disclaimers.
6. **Zero `null` Contract Keys**: Write `/app/output/result.json` early (turns 4–6), verify `0` `[CONTRACT_GAP]` and `0` `null` required keys, and clear hard blockers for `status == "completed"`.

---

## 3-Step Single Golden Path (Harbor Runtime)

Paths: Skill `/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always use `python -B`.

### Step 1 — Preflight Inspect & Auto-Skeleton
Read `/input/case.json` and `/input/task.md`, then run:

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json --input-dir /input \
  --out-dir /app/work/inspect --emit-skeleton /app/work/draft_talk_plan.json \
  --render-pages --ocr-if-scanned
```
*(Extract PDF figures/equations if needed: `python -B /skills/weekly-skill/scripts/extract_figures.py --auto-from-inspect /app/work/inspect/inspection_report.json --out-dir /app/work/assets --dpi 220`)*

Inspect `inspection_report.json` & `*_indexed_text.txt` (`papers[].status`, `figure_table_catalog`, `limitations`, `jargon_profile`, `combined_triage_candidates`, `template`, `starting_deck.diagnostics`).

### Step 2 — Author `/app/work/talk_plan.json` (Compact Turn-1 Schema)
Edit `/app/work/draft_talk_plan.json` -> `/app/work/talk_plan.json` (replace `[FILL: ...]`). Layouts: `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `method_flow`, `takeaways_limitations`, `section_divider`, `qa_backup_card`.

```json
{
  "case_id": "<id>", "mode": "create", "audience": "interdisciplinary", "duration_minutes": 5, "max_slides": 5,
  "triage_log": [{"item_id": "T1", "source_unit": "Table 1", "source_locator": "Sec. 4, p. 4", "decision": "keep_main", "target_slide_id": "S4", "rationale": "Core proof."}],
  "slides": [
    {
      "slide_id": "S4", "slide_role": "main", "narrative_beat": "key_evidence", "layout": "figure_right",
      "title": "<Claim title>", "single_claim": "<Takeaway>", "evidence_strength": "direct_experimental", "allocated_seconds": 70,
      "kpis": [{"value": "94.5% ± 0.4%", "label": "Recall", "delta": "+8.3 pp"}],
      "bullets": [{"lead": "Headline", "text": "<Finding + exact unit>"}],
      "figures": [{"asset_id": "<id>", "label": "Fig. 2", "asset_kind": "experimental_plot", "attribution": "this_paper"}],
      "speaker_notes": {"opening_transition": "<Bridge>", "talking_points": ["<Intuition>"], "conditions_and_qa": "<Caveat + B1>"},
      "evidence": [{"label": "Table 1", "section": "Sec. 4", "page": 4, "quote_or_value": "94.5% ± 0.4%"}]
    },
    {
      "slide_id": "B1", "slide_role": "backup", "narrative_beat": "qa_backup", "layout": "qa_backup_card",
      "title": "Backup B1: <Defense>", "single_claim": "<Answer>", "evidence_strength": "ablation_or_control", "allocated_seconds": 45,
      "qa_card": {"anticipated_question": "<Q>", "concise_answer": "<A>", "boundary_disclaimer": "<Limit>"},
      "speaker_notes": "<Cue>", "evidence": [{"label": "Fig. 3", "section": "Sec. 4.2", "page": 4, "quote_or_value": "<Val>"}]
    }
  ],
  "qa_bank": [{"qa_id": "QA1", "category": "mechanism_or_assumptions", "question": "<Q>", "linked_main_slides": ["S4"], "linked_backup_slide": "B1", "source_evidence": "Sec. 4.2, p. 4", "verbal_answer": "<Answer>", "boundary_disclaimer": "<Limit>"}]
}
```
*(In `mode: "edit"`, add concrete `edit_operations` + updated `slides`; untouched baseline slides auto-synthesize `preserved_from_starting_deck`.)*

### Step 3 — One-Command Validate, Build, Render, QA & Self-Check
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/talk_plan.json --work-dir /app/work \
  --out-dir /app/output --case-json /input/case.json
```
*(Optional: `--pptx-name`, `--template`, `--starting-deck`. `/app/work/extra_contract_fields.json` is auto-loaded into `/app/output/result.json`!)*

Inspect `/app/output/qa_report.json` (and `/app/output/previews/slide_*.png` if viewable):
1. Clear **hard blockers** (`hard_blocker_count == 0`): `phantom_figure_or_table_citation`, `unit_scale_mismatch` (`3.2 s` vs `3.2 ms`), `time_budget_overrun` (`> 1.35x`), `exceeds_max_main_slides`, `main_slide_after_backup`, `leftover_placeholder_prompt`, `unmapped_content_slide`, `page_out_of_pdf_range`, `schematic_mislabeled_as_experimental`, `missing_prior_work_attribution`, `non_editable_rasterized_slide`, `blank_rendered_slide`, `template_dimension_mismatch`.
2. Review advisory warnings (`unverified_number_or_unit`, `evidence_strength_overclaim`, `time_budget_tight` `1.10–1.35x`, `copy_pasted_speaker_notes`, `unexplained_jargon_overload`, `pdf_image_parity_mismatch`).
3. If stdout prints **`[CONTRACT_GAP]`**, write custom required keys to `/app/work/extra_contract_fields.json` and rerun Step 3 until `self_check_pass == true`, `hard_blocker_count == 0`, and `contract_gaps == []`.

---

## Fallbacks & References
- **Encrypted/Corrupt/Scanned PDF**: Never guess; report honest `failed`/`partial` + `uncertainty`, or run `--render-pages --ocr-if-scanned`.
- **Constraints/Templates/Fonts/LibreOffice**: Default conservatively (`specialist_peers`, `10 min`, `8 slides`); preserve master/logos/dimensions with `<a:latin>`+`<a:ea>` XML fonts; ignore benign 7.5–8.5pt footers; report honest `partial` + `renderer_unavailable` if LibreOffice is absent.
- Docs: `references/` (`talk_plan.schema.json`, `evidence_map.schema.json`, `audience_duration_playbook.md`, `narrative_and_layout_guide.md`, `talk_gold_standard_template.md`, `benchmark_and_eval_guide.md`, `exception_playbook.md`), `examples/`.
