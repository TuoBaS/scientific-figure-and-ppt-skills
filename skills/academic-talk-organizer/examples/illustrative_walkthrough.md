# Illustrative Walkthrough (Synthetic Example — NOT a Formal Test Case Answer)

> **Explicit Notice**: This example uses a synthetic, purely illustrative research scenario (*"ThermoGate: Dual-Stage Surrogate Screening for Electrocatalyst Overpotential"*) to demonstrate the interface, audience/duration adaptation, Cut/Keep/Move-to-Backup triage, and expected outputs of `academic-talk-organizer`. It is **not** a formal benchmark case or pre-baked answer.

---

## 1. How the Same Paper Changes Across Two Audiences & Durations

Suppose we have a 5-page research paper containing:
- Problem statement (slow DFT calculations taking 42 CPU-hours per catalyst candidate)
- Related work (Sec. 2)
- Two-stage screening architecture (`Fig. 1`, schematic)
- Main Pareto accuracy/speed curve (`Fig. 2`, experimental: 94.5% ± 0.4% recall at 4.2× speedup, 3.2 ms inference)
- Benchmark comparison table (`Table 1`: 4 baselines on 12,400 oxide surfaces)
- Component ablation study (`Fig. 3`, experimental: removing physics gate drops recall from 94.5% to 86.2%)
- Limitations & failure modes (Sec. 5: evaluated on binary/ternary oxides only; untested on high-entropy alloys and aqueous pH shifts)

### Adaptation A — 5-Minute Interdisciplinary Lightning Pitch (`audience_type: "interdisciplinary"`, `max_main_slides: 5`)
- **Goal**: Convince broad scientific peers that dual-stage screening safely accelerates catalyst discovery without hiding scope boundaries.
- **Jargon Policy**: `strict_plain_language` — explicitly define `DFT` (*density functional theory*) and `OER` (*oxygen evolution reaction*) on first use.
- **Main Stage (`5 slides`, ~275s spoken)**:
  - `S1` (Title, 25s): Framing + talk objective
  - `S2` (Hook & Gap, 65s): Why quantum simulations stall catalyst discovery (`42 CPU-hours/candidate`)
  - `S3` (Core Method, 60s): Two-stage intuitive workflow (`method_flow` + `Fig. 1` schematic; `theoretical_or_derived`)
  - `S4` (Key Evidence, 70s): `94.5% ± 0.4%` recall at `4.2×` speedup (`Fig. 2`, `direct_experimental`)
  - `S5` (Limits & Impact, 55s): Verified gains vs explicit oxide-only scope (`takeaways_limitations`, `preliminary_or_scoped`)
- **Triage Decisions**:
  - `Table 1` (full 4-baseline table) -> **`move_to_backup` (`B1`)** (too dense for 5-min interdisciplinary stage, ready if asked about fair baselines)
  - `Fig. 3` (ablation) -> **`move_to_backup` (`B2`)** (essential defense evidence if asked why both gates are needed)
  - `Sec. 2` (Related Work survey) -> **`cut`** (outside 5-min pitch scope; 1-sentence gap retained in `S2`)

### Adaptation B — 15-Minute Defense Committee / Specialist Talk (`audience_type: "defense_committee"`, `max_main_slides: 10`)
- **Main Stage (`9 slides`, ~840s spoken)**: Promotes `Table 1` and `Fig. 3` (ablation) onto main stage (`S6`, `S7`), adds explicit assumption analysis (`S4`) and dedicated robustness/scope boundary slide (`S9`), plus 3 backup slides for hyperparameter sensitivity, compute parity, and failure cases.

---

## 2. Minimal CLI Invocation (Using `illustrative_talk_plan.json`)

```bash
# 1. Validate pacing, audience beat balance, jargon, triage, and 4-axis Q&A
python -B scripts/plan_and_validate_talk.py \
  --plan examples/illustrative_talk_plan.json \
  --out-json /tmp/example_run/plan_validation.json

# 2. Build editable .pptx + talk_organization.md + speaker_script.md + qa_prep.md + evidence_map
python -B scripts/build_talk_deliverables.py \
  --plan examples/illustrative_talk_plan.json \
  --out-pptx /tmp/example_run/presentation.pptx \
  --out-evidence-json /tmp/example_run/evidence_map.json \
  --out-evidence-md /tmp/example_run/evidence_map.md \
  --out-org-md /tmp/example_run/talk_organization.md \
  --out-script-md /tmp/example_run/speaker_script.md \
  --out-qa-md /tmp/example_run/qa_prep.md \
  --out-manifest /tmp/example_run/build_manifest.json

# 3. Render PDF/PNG previews (if LibreOffice installed), run 12-point QA & emit result.json
python -B scripts/render_and_audit.py \
  --plan examples/illustrative_talk_plan.json \
  --pptx /tmp/example_run/presentation.pptx \
  --evidence-map /tmp/example_run/evidence_map.json \
  --evidence-md /tmp/example_run/evidence_map.md \
  --org-md /tmp/example_run/talk_organization.md \
  --script-md /tmp/example_run/speaker_script.md \
  --qa-md /tmp/example_run/qa_prep.md \
  --build-manifest /tmp/example_run/build_manifest.json \
  --out-pdf /tmp/example_run/presentation.pdf \
  --preview-dir /tmp/example_run/previews \
  --out-qa /tmp/example_run/qa_report.json \
  --out-result-json /tmp/example_run/result.json
```

See `examples/illustrative_talk_plan.json` and `examples/illustrative_result.json` for exact schema-valid input and illustrative output structures.
