---
name: academic-talk-organizer
description: Organize research papers, notes, or existing slide decks into audience- and duration-constrained academic presentations with auditable Cut/Keep/Move-to-Backup triage, calibrated evidence strength, timed non-redundant speaker scripts, 4-axis Q&A backup prep, page-level evidence map & gold standard, template-faithful editable .pptx, rendered PDF/PNG previews, and automated 12-point QA. Use when planning, organizing, or reorganizing an academic talk (lightning pitch, group meeting, conference oral, defense, grant/panel review) under audience, time, slide-count, or template constraints.
---

# Academic Talk Organizer (`academic-talk-organizer`)

Turn research papers (PDF), notes (`.md`/`.txt`), or existing draft decks (`.pptx`) into **audience-calibrated, time-disciplined, evidence-traceable academic presentations** where every claim traces to its source, narrative pacing serves the target audience & duration, and every Cut/Keep/Move-to-Backup choice is auditable.

**Hard Boundaries**: Never fabricate missing scientific data or trust filenames/domain labels over actual source files. Do not redraw raw scientific figures from scratch (extract source figures or build native editable tables/flowcards). Report encrypted PDFs, constraint contradictions, or missing renderers honestly in `uncertainty`.

---

## Non-Negotiable Rules

1. **Read Actual Inputs First**: Always inspect `/input/case.json`, `/input/task.md`, and extracted source text before authoring claims.
2. **Audience & Time Drive Narrative**: Adapt beat shares (`setup / method / evidence / closing`), jargon budget, and spoken duration (`[0.80, 1.05] × main_talk_minutes`, EN `135 wpm` / ZH `205 cpm`) per `references/audience_duration_playbook.md`.
3. **Auditable Triage (`triage_log`)**: Record `keep_main`, `move_to_backup`, `merge_into_slide`, or `cut` + rationale for major sections, figures, tables, and limitations.
4. **One Slide = One Claim + Calibrated Evidence Strength**: No generic titles (`"Results"`, `"Method"`). Never pair absolute/causal overclaims (`proves`, `universally`, `彻底解决`) with `preliminary_or_scoped`, `prior_work_context`, or a `schematic_diagram`.
5. **Exact Grounding**: Match verbatim numbers, error bars (`±`), whole-word units (`ms` vs `s`), and real `Fig./Table/Eq.` IDs. Separate `main` slides contiguously before `backup_divider` / `backup`.
6. **Non-Redundant Notes & 4-Axis Q&A**: Notes must add transitions, intuition, jargon glosses, and Q&A links (never copy slide bullets). Cover `mechanism_or_assumptions`, `data_or_statistics`, `baselines_or_controls`, and `limitations_or_scope` with consistent numbers and boundary disclaimers.
7. **Zero `null` Contract Keys & Early Checkpoint**: Save a valid checkpoint in `/app/output/result.json` early (turns 4–6), verify **0 `[CONTRACT_GAP]`** and **0 `null` required `output_contract` fields**, and reserve `status: "partial"` strictly for missing deliverables, missing renderer, or hard factual/structural blockers.

---

## 3-Command Harbor Execution Protocol

Paths: Skill at `/skills/weekly-skill`, inputs at `/input/`, scratch at `/app/work/`, deliverables at `/app/output/`. Always run Python with `python -B`.

### Step 1 — Preflight Inspection + Auto-Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` to confirm `case_id`, `output_contract` keys, audience, duration, slide cap, template, and whether a `starting_deck` exists. Run:

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_talk_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass explicit `--pdf`, `--text`, `--template`, or `--starting-deck` if named outside auto-discovery.)*

Read `/app/work/inspect/inspection_report.json` and `/app/work/inspect/*_indexed_text.txt` (check `papers[].status`, `figure_table_catalog`, `limitations`, `jargon_profile`, `combined_triage_candidates`, `template`, and `starting_deck.diagnostics`).

### Step 2 — Extract PDF Figures (if any) & Complete `/app/work/talk_plan.json`
1. If PDFs contain figures/equations to show on slides:
   ```bash
   python -B /skills/weekly-skill/scripts/extract_figures.py \
     --auto-from-inspect /app/work/inspect/inspection_report.json \
     --out-dir /app/work/assets --dpi 220
   ```
   *(Verify `assets_manifest.json` `asset_kind` & `attribution`. Prefer native editable PPTX tables over raster table screenshots. For equations/multi-panel crops, provide explicit `bbox_norm` via `--spec` at `--dpi 260`.)*
2. Edit `/app/work/draft_talk_plan.json` -> save as `/app/work/talk_plan.json` (replacing every `[FILL: ...]` with grounded content).
   - Layouts (`references/narrative_and_layout_guide.md`): `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `method_flow`, `takeaways_limitations`, `section_divider`, `qa_backup_card`.
   - `mode: "edit"` (when `starting_deck` exists): populate `edit_operations` (`update_slide_text`, `update_table_cell`, `replace_or_add_figure`, `update_notes`, `add_provenance_footer`, `insert_slide`, `delete_slide`, `reorder_slides`) AND the post-edit `slides` array.
   - Tolerant shorthand normalization automatically accepts plain string bullets, plain string `speaker_notes`, and common aliases (`goal`, `audience`, `duration_minutes`, `notes`, `claim`).

### Step 3 — One-Command Validate, Build, Render, 12-Point QA & Self-Check
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/talk_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json
```
*(Optional flags: `--pptx-name <custom.pptx>`, `--template <path>`, `--starting-deck <path>`, `--extra-result-fields <json_or_path>` for bespoke `output_contract` keys.)*

This single command automatically runs:
1. `plan_and_validate_talk.py` — pacing, beat balance, jargon, triage, Q&A & grounding gate
2. `build_talk_deliverables.py` — editable `.pptx` + `evidence_map.json/.md` + `page_gold_standard.json/.md` + `talk_organization.md` + `speaker_script.md` + `qa_prep.md`
3. `render_and_audit.py` — isolated LibreOffice `.pdf` + `.png` previews + 12-point QA + `/app/output/result.json`
4. `self_check.py` — deliverable, gold-standard, hard-blocker & `output_contract` verification

### Step 4 — Closed-Loop Refinement & Final Contract Check
Inspect `/app/output/qa_report.json` (and `/app/output/previews/slide_*.png` if image viewing is enabled):
1. Fix **every** hard blocker (`hard_blocker_count == 0`): `phantom_figure_or_table_citation`, `unverified_number_or_unit`, `unverified_qa_number_or_unit`, `evidence_strength_overclaim`, `exceeds_max_main_slides`, `main_slide_after_backup`, `leftover_placeholder_prompt`, `unmapped_content_slide`, `page_out_of_pdf_range`, `schematic_mislabeled_as_experimental`, `missing_prior_work_attribution`, `blank_rendered_slide`.
2. Fix pacing/notes/jargon issues (`time_budget_overrun`, `copy_pasted_speaker_notes`, `missing_speaker_notes`, `unexplained_jargon_overload`).
3. If stdout reports **`[CONTRACT_GAP]`**, pass `--extra-result-fields /app/work/extra_fields.json` (populating every custom required key in `/input/case.json` with a real non-`null` value) and rerun Step 3 until `self_check_pass == true`, `hard_blocker_count == 0`, and `contract_gaps == []`.

---

## Exception Fallbacks (Quick Reference)

Full procedures in `references/exception_playbook.md`:
- **Encrypted / Corrupt PDF**: Never guess content; emit honest `status: "failed"` (or `"partial"` if readable companion notes exist) with reason in `uncertainty`.
- **Scanned PDF**: Inspect with `--render-pages --ocr-if-scanned`; verify key numbers visually; note OCR caveat in `uncertainty`.
- **Missing / Contradictory Audience or Duration**: Default conservatively (`specialist_peers`, `10 min`, `8 slides`) or obey explicit hard cap while disclosing tension in `uncertainty`.
- **Minimal Template / Missing Fonts**: Preserves master/dimensions/theme, draws safe bounded editable frames, substitutes metric-compatible fonts via `fc-list`, and ignores benign template footer font sizes (`7.5–8.5pt`).
- **LibreOffice Unavailable**: Delivers full editable `.pptx` + all Markdown/JSON artifacts, sets honest `status: "partial"` + `render_status: "renderer_unavailable"` in `uncertainty`.

## References & Examples
- `references/talk_plan.schema.json`, `references/evidence_map.schema.json`
- `references/audience_duration_playbook.md`, `references/narrative_and_layout_guide.md`, `references/talk_gold_standard_template.md`, `references/exception_playbook.md`
- `examples/illustrative_walkthrough.md`, `examples/illustrative_talk_plan.json`, `examples/illustrative_result.json` *(illustrative only)*
