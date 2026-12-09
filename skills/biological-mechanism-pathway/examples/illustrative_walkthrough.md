# Illustrative End-to-End Walkthrough (Example Only)

> **Notice**: This walkthrough uses a synthetic canonical EGF -> EGFR -> PI3K/AKT/mTOR example (`illustrative_pathway_spec.json`) solely to demonstrate invocation, schema, and deliverable structure. It is **not** a formal benchmark answer.

## 1. Inspect Input Materials & Emit Auto-Skeleton

```bash
python -B scripts/inspect_materials.py \
  --case-json /input/case.json \
  --input-dir /input \
  --out-dir /app/work/inspect \
  --emit-skeleton /app/work/draft_pathway_spec.json
```

This discovers PDFs, Markdown/text notes, CSV/TSV quantitative tables, and existing `.svg` diagrams, writes page-indexed source text (`*_indexed_text.txt` + `combined_source_corpus.txt`), and pre-populates `/app/work/draft_pathway_spec.json`.

## 2. Review & Refine `pathway_spec.json`

Verify every mined entity, PTM residue, subcellular compartment, causal edge polarity (`activation` vs `inhibition` T-bar vs `hypothesized` dashed + `?`), and provenance locator. See `examples/illustrative_pathway_spec.json` for a complete create-mode spec.

## 3. Run One-Command Validate + Build + Render + QA + Self-Check

```bash
python -B scripts/run_pipeline.py \
  --spec examples/illustrative_pathway_spec.json \
  --work-dir /app/work \
  --out-dir /app/output \
  --case-json /input/case.json
```

Expected deliverables under `/app/output/`:
- `pathway_diagram.svg` — Layered, semantically grouped editable vector SVG (`layer-compartments`, `layer-membranes`, `layer-organelles`, `layer-edges`, `layer-nodes`, `layer-ptm-badges`, `layer-annotations`, `layer-legend`) with real selectable `<text>` elements.
- `pathway_diagram.pdf` & `pathway_diagram.png` — Vector PDF (with extractable text) and high-DPI PNG preview.
- `evidence_map.json` & `evidence_map.md` — Entity-by-entity and edge-by-edge provenance table linking every visual element back to source pages/tables.
- `pathway_gold_standard.json` & `pathway_gold_standard.md` — Structured biological verification checklist.
- `qa_report.json` & `result.json` — Automated DOM + Pillow visual QA report and Harbor-compliant result summary (illustrative schema in `examples/illustrative_result.json`).
