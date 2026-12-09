# Multi-Round Versioning, Structural Diff & Rollback Protocol

One of the most frequent failures in iterative academic slide editing is **collateral damage** — editing Slide 3 silently alters Slide Master styling, shifts layouts on Slide 5, or loses track of which file is the approved delivery version. This Skill solves that via `scripts/version_diff.py`.

---

## 1. Standard Multi-Round Revision Lifecycle

```text
[starting_deck.pptx]
   │
   ├── 1. snapshot v0_baseline   (immutable backup + Master/Theme/Slide SHA-256)
   │
   ├── 2. Round 1 edit (deck_engine.py --mode edit --round 1) -> v1_revised.pptx
   │      ├── snapshot v1_revised
   │      └── diff v0_baseline -> v1_revised (verify master_preserved & collateral_damage == false)
   │
   ├── 3. Round 2 edit (e.g., audience adaptation / compression) -> v2_final.pptx
   │      ├── snapshot v2_final --mark-delivery
   │      └── diff v0_baseline -> v2_final (emit /app/output/deck_diff.json & deck_diff.md)
   │
   └── 4. (If Round 2 regresses QA or over-compresses)
          rollback --to-version v1_revised --out-pptx /app/output/presentation.pptx
          (byte-identical SHA-256 restore; full rollback event logged in version_history.json)
```

---

## 2. How Collateral-Damage Proof Works

1. **OOXML Part Hashing**: Before and after each edit, `version_diff.py` hashes every `ppt/slideMasters/slideMaster*.xml`, `ppt/slideLayouts/slideLayout*.xml`, and `ppt/theme/theme*.xml` archive entry.
   - `master_preserved: true` and `theme_preserved: true` mathematically guarantee the template master and theme were untouched.
2. **Slide-ID Alignment**: PowerPoint assigns a persistent integer `slide_id` to each slide. Even if you insert a slide at position 2 or reorder slides 4 and 5, `version_diff.py` tracks each slide by `slide_id` rather than fragile 1-based index position.
3. **Intended-Edit Scope Check**: `deck_engine.py` writes `intended_modified_slide_ids` into `build_manifest.json`. Passing `--build-manifest` to `version_diff.py diff` verifies that EVERY slide modified in the output belongs to `intended_modified_slide_ids`:
   - `unintended_slide_modifications: []` -> `collateral_damage: false`.
   - Any unexpected change outside the edit plan triggers `unintended_collateral_slide_edit` (`ERROR`) in `render_and_audit.py`.

---

## 3. CLI Quick Reference

### Save Snapshot
```bash
python /skills/weekly-skill/scripts/version_diff.py snapshot \
  --store /app/work/versions \
  --pptx /input/starting_deck.pptx \
  --version-id v0_baseline \
  --label "Original starting deck" \
  --rationale "Baseline snapshot before Round 1 surgical fixes" \
  --export-history /app/output/version_history.json
```

### Generate Slide-by-Slide Diff (JSON + Markdown)
```bash
python /skills/weekly-skill/scripts/version_diff.py diff \
  --store /app/work/versions \
  --from-version v0_baseline \
  --to-version v1_revised \
  --build-manifest /app/work/build_manifest.json \
  --out-json /app/output/deck_diff.json \
  --out-md /app/output/deck_diff.md
```

### Rollback to a Verified Earlier Version
```bash
python /skills/weekly-skill/scripts/version_diff.py rollback \
  --store /app/work/versions \
  --to-version v1_revised \
  --out-pptx /app/output/presentation.pptx \
  --reason "Round 2 exceeded density threshold; reverting to verified v1_revised" \
  --export-history /app/output/version_history.json
```

### Inspect Version Timeline
```bash
python /skills/weekly-skill/scripts/version_diff.py status --store /app/work/versions
```
