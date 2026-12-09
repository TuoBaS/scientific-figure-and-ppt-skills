# Reusable Slide-Level Gold Standard Template (`页级金标准` Specification)

This reusable specification defines the **page-level verification contract (`page_gold_standard.json/.md`)** automatically emitted by `build_talk_deliverables.py` and audited by `self_check.py`. Any researcher, instructor, or automated evaluator can adopt this template to audit whether an academic presentation faithfully serves its audience, time budget, and source evidence.

---

## 1. Per-Slide Gold Standard Card Schema

Every slide (`main` and `backup`) is evaluated against 8 objective verification fields:

| Field | Verification Question | Pass Criterion |
|---|---|---|
| `slide_role` & `narrative_beat` | Does this slide belong on the main stage or in Q&A backup, and what narrative beat does it advance? | All `main` slides appear contiguously before `backup_divider` / `backup`; beat time shares fit the target audience profile. |
| `target_seconds` vs `estimated_spoken_seconds` | Can a human speaker actually deliver this slide naturally within its allocated slot? | Bilingual speech time (EN `135 wpm`, ZH `205 cpm` + `5s` visual pause) aligns with `allocated_seconds`, and total main talk fits `[0.80, 1.05] × main_talk_minutes`. |
| `must_establish_claim` | Does the slide establish ONE clear, speakable takeaway rather than dumping a paper section? | Specific claim title (`<= 16` EN words / `<= 26` ZH chars); zero generic headings (`"Results"`, `"Method"`, `"引言"`). |
| `evidence_strength_ceiling` | Does wording match the actual empirical basis of the source material? | No universal/causal overclaiming (`proves`, `universally`, `彻底解决`) on `preliminary_or_scoped`, `prior_work_context`, or `schematic_diagram` slides. |
| `mandatory_facts_and_numbers` | Are all numbers, decimals, error bars (`±`), and physical units exact? | 100% verbatim numeric+unit match against inspected source materials (catches `95.4% vs 94.5%` and `3.2 s vs 3.2 ms`). |
| `mandatory_citations` & `source_locators` | Can an independent reviewer jump directly to the backing figure, table, section, and page? | Zero phantom citations (`Fig. 99`), PDF page bounds verified, and `this_paper` vs `prior_work` attribution preserved. |
| `audience_jargon_checks` | Are domain acronyms appropriate for this audience's prior knowledge? | `strict_plain_language` and `define_on_first_use` audiences define acronyms on first use or in `jargon_translations`. |
| `linked_qa_defenses` & `anti_failure_checks` | Are presenter notes non-redundant and linked to 4-axis Q&A preparation? | Notes add transitions, intuition, and Q&A pointers (never copy-pasted bullets) and connect cleanly to `qa_prep.md` / backup slides. |

---

## 2. Reusable Markdown Card Example (Blank Template)

```markdown
## Slide <N> — `<S_ID>` (`main|backup` | `<narrative_beat>` | Target <T>s / Est. <E>s)
- **Must Establish Claim**: <Single sentence the audience must remember>
- **Evidence-Strength Ceiling**: `direct_experimental | ablation_or_control | theoretical_or_derived | preliminary_or_scoped | prior_work_context`
- **Mandatory Verified Numbers/Units**: `<val1 unit1>`, `<val2 ± err unit2>`
- **Mandatory Citations**: `<Fig. X>`, `<Table Y>`
- **Source Locators**: `<Label (Sec. Z, p. P)>`
- **Audience Jargon Check**: `<Acronyms defined on first use or translated aloud>`
- **Linked Q&A Defenses**: `<QA1, QA3 -> Backup B1>`
- **Anti-Failure Checks**:
  - [ ] Non-generic single-claim title
  - [ ] Non-redundant speaker notes (transition + intuition + caveat)
  - [ ] Verbatim numbers/units & valid figure/table attribution
  - [ ] Native editable OOXML with zero leftover placeholders
```

---

## 3. Standalone Audit Usage

Run `self_check.py` against any generated output directory to validate gold-standard completeness, hard blockers, and `output_contract` coverage in `< 0.1s`:

```bash
python -B /skills/weekly-skill/scripts/self_check.py \
  --out-dir /app/output \
  --case-json /input/case.json
```
