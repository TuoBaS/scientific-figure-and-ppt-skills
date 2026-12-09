---
name: academic-talk-organizer
description: Organize research papers, notes, or draft decks into audience- and time-constrained academic talks with auditable Cut/Keep/Backup triage, calibrated evidence strength, timed non-redundant speaker scripts, 4-axis Q&A prep, evidence map & gold standard, template-faithful editable .pptx, PDF/PNG previews, and 12-point QA. Use for lightning pitches, group meetings, conference orals, defenses, or panel reviews.
---

# Academic Talk Organizer (`academic-talk-organizer`)

Public Repository: https://github.com/TuoBaS/scientific-figure-and-ppt-skills/tree/main/skills/academic-talk-organizer

Turn research papers (PDF), notes (`.md`/`.txt`), or existing draft decks (`.pptx`) into **audience-calibrated, time-disciplined, evidence-traceable academic presentations** where every claim traces to its source, pacing serves the target audience & duration, and every Cut/Keep/Move-to-Backup decision is auditable.

**Hard Boundaries**: Never fabricate scientific data or trust filenames/domain labels over source files. Extract source figures or build editable tables/flowcards instead of redrawing plots. Report encrypted PDFs, constraint conflicts, or missing renderers honestly in `uncertainty`.

---

## Non-Negotiable Rules

1. **Read Actual Inputs First**: Inspect `/input/case.json`, `/input/task.md`, and extracted source text before authoring claims.
2. **Audience & Time Drive Narrative**: Adapt beat shares (`setup / method / evidence / closing`), jargon budget, and spoken pace (`[0.80, 1.05] × main_talk_minutes`, EN `135 wpm` / ZH `205 cpm`) per `references/audience_duration_playbook.md`.
3. **Auditable Triage (`triage_log`)**: Log `keep_main`, `move_to_backup`, `merge_into_slide`, or `cut` + rationale for major sections, figures, tables, and limitations (emits standalone `cut_keep_rationale.md`).
4. **One Slide = One Claim + Evidence Calibration**: Replace generic headings (`"Results"`, `"Method"`) with concise speakable claims and calibrated `evidence_strength`.
5. **Exact Grounding & Main/Backup Separation**: Keep exact units (`ms` vs `s`), valid `Fig./Table/Eq.` IDs, and contiguous `main` slides before `backup_divider` / `backup` (backup slides show an amber `BACKUP B# — Q&A DEFENSE` header badge).
6. **Non-Redundant Notes & 4-Axis Q&A**: Notes add transitions, intuition, jargon glosses, and Q&A links (never copy slide bullets). Cover `mechanism_or_assumptions`, `data_or_statistics`, `baselines_or_controls`, and `limitations_or_scope` with boundary disclaimers.
7. **Zero `null` Contract Keys & Early Checkpoint**: Write `/app/output/result.json` early (turns 4–6), verify **0 `[CONTRACT_GAP]`** and **0 `null` required `output_contract` fields**, and keep `status: "completed"` whenever deliverables, previews, and hard blockers pass.

---

## 3-Command Harbor Execution Protocol

Paths: Skill `/skills/weekly-skill`, inputs `/input/`, scratch `/app/work/`, outputs `/app/output/`. Always invoke Python with `python -B`.

### Step 1 — Preflight Inspection + Auto-Skeleton (1 command)
Read `/input/case.json` and `/input/task.md` (`case_id`, `output_contract`, audience, duration, slide cap, template, `starting_deck`), then run:

```bash
python -B /skills/weekly-skill/scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_talk_plan.json \
  --render-pages --ocr-if-scanned
```
*(Pass `--pdf`, `--text`, `--template`, or `--starting-deck` explicitly if needed.)*

Check `/app/work/inspect/inspection_report.json` and `*_indexed_text.txt` for `papers[].status`, `figure_table_catalog`, `limitations`, `jargon_profile`, `combined_triage_candidates`, `template`, and `starting_deck.diagnostics`.

### Step 2 — Extract PDF Figures (if any) & Author `/app/work/talk_plan.json`
1. If PDFs contain figures/equations to show on slides:
   ```bash
   python -B /skills/weekly-skill/scripts/extract_figures.py \
     --auto-from-inspect /app/work/inspect/inspection_report.json \
     --out-dir /app/work/assets --dpi 220
   ```
   *(Verify `asset_kind` & `attribution` in `assets_manifest.json`. Prefer native editable tables over table screenshots; use `--spec` at `--dpi 260` for tight equation/multi-panel crops.)*
2. Edit `/app/work/draft_talk_plan.json` -> `/app/work/talk_plan.json` (replace all `[FILL: ...]`).
   - Layouts (`references/narrative_and_layout_guide.md`): `title`, `bullets`, `two_column`, `figure_right`, `figure_left`, `two_figures`, `figure_top`, `table`, `method_flow`, `takeaways_limitations`, `section_divider`, `qa_backup_card`. Optional `kpis: [{"value", "label", "delta"}]` draws 2–4 executive stat cards.
   - `mode: "edit"` (`starting_deck` present): supply `edit_operations` + updated `slides`; untouched baseline slides safely auto-synthesize `preserved_from_starting_deck` provenance without false blocking.
   - Shorthand normalization transparently accepts plain string bullets, plain string `speaker_notes`/`notes`, and common aliases (`goal`, `audience`, `duration_minutes`, `claim`).

### Step 3 — One-Command Validate, Build, Render, 12-Point QA & Self-Check
```bash
python -B /skills/weekly-skill/scripts/run_pipeline.py \
  --plan /app/work/talk_plan.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json
```
*(Optional: `--pptx-name <custom.pptx>`, `--template <path>`, `--starting-deck <path>`, `--extra-result-fields <json_or_path>`. If `/app/work/extra_contract_fields.json` exists, `run_pipeline.py` auto-loads and merges it into `/app/output/result.json` automatically!)*

**Path B Escape Hatch (`--audit-existing`)**: For bespoke decks built outside declarative layouts, pass `--audit-existing /app/output/custom.pptx` to `run_pipeline.py` — preserves your `.pptx` while emitting all Markdown/JSON deliverables, PDF/PNG renders, 12-point + PDF parity QA, and zero-`null` `/app/output/result.json`.

### Step 4 — Closed-Loop Refinement & Final Contract Check
Inspect `/app/output/qa_report.json` (and `/app/output/previews/slide_*.png` if viewable):
1. Resolve **every hard blocker** (`hard_blocker_count == 0`): `phantom_figure_or_table_citation`, `unit_scale_mismatch` (contradictory unit scale like `3.2 s` vs `3.2 ms`), `time_budget_overrun` (`> 1.35x`), `exceeds_max_main_slides`, `main_slide_after_backup`, `leftover_placeholder_prompt`, `unmapped_content_slide`, `page_out_of_pdf_range`, `schematic_mislabeled_as_experimental`, `missing_prior_work_attribution`, `non_editable_rasterized_slide`, `blank_rendered_slide`, `template_dimension_mismatch`.
2. Review advisory warnings (`unverified_number_or_unit`, `evidence_strength_overclaim`, `time_budget_tight` `1.10–1.35x`, `copy_pasted_speaker_notes`, `unexplained_jargon_overload`, `pdf_image_parity_mismatch`).
3. If stdout shows **`[CONTRACT_GAP]`**, write bespoke required keys to `/app/work/extra_contract_fields.json` (or pass `--extra-result-fields`) and rerun Step 3 until `self_check_pass == true`, `hard_blocker_count == 0`, and `contract_gaps == []`.

---

## Exception Fallbacks & References
- **Encrypted/Corrupt/Scanned PDF**: Never guess; report honest `failed`/`partial` + `uncertainty`, or use `--render-pages --ocr-if-scanned`.
- **Missing/Contradictory Constraints**: Default conservatively (`specialist_peers`, `10 min`, `8 slides`) or honor hard caps while noting tension in `uncertainty`.
- **Templates / Fonts / Missing LibreOffice**: Preserves master/logos/dimensions, writes dual `<a:latin>`+`<a:ea>` XML fonts, ignores benign 7.5–8.5pt template footers, and honestly reports `status: "partial"` + `render_status: "renderer_unavailable"` if headless Office is absent.
- See `references/` (`talk_plan.schema.json`, `evidence_map.schema.json`, `audience_duration_playbook.md`, `narrative_and_layout_guide.md`, `talk_gold_standard_template.md`, `exception_playbook.md`) and `examples/` *(illustrative only)*.
