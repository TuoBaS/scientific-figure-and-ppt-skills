#!/usr/bin/env python3
"""Audience x Duration Pacing Engine & Pre-Build Talk Organization Validator.

Validates talk_plan.json BEFORE building/rendering PPTX so the Agent catches:
  1. Schema & main-vs-backup ordering defects
  2. Exact bilingual speaking-rate pacing overruns / underruns & per-slide timing mismatches
  3. Audience x Narrative Beat share imbalances (setup / method / evidence / closing)
  4. Audience jargon / unexplained acronym overload
  5. Generic non-claim slide headings & Evidence-Strength vs wording overclaims
  6. Incomplete or dangling Cut / Keep / Move-to-Backup triage logs
  7. Phantom Fig./Table/Eq. citations, unverified numbers/units, & out-of-range PDF pages
  8. Missing or copy-pasted speaker notes
  9. Missing 4-axis Q&A readiness or ungrounded Q&A answers

Outputs:
  - <out-json> (default: /app/work/plan_validation.json)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    AUDIENCE_PROFILES,
    BEAT_TO_GROUP,
    MANDATORY_QA_AXES,
    check_numeric_claim_grounding,
    detect_overclaim_phrases,
    estimate_speaking_seconds,
    extract_acronyms,
    extract_citations,
    extract_numeric_claims,
    extract_spoken_script_from_notes,
    find_inline_defined_acronyms,
    flatten_speaker_notes,
    is_generic_slide_heading,
    load_json,
    normalize_talk_plan,
    save_json,
    text_overlap_metrics,
)


def _collect_slide_visible_text(slide: Dict[str, Any]) -> str:
    parts: List[str] = [
        str(slide.get("title", "") or ""),
        str(slide.get("subtitle", "") or ""),
        str(slide.get("takeaway", "") or ""),
    ]
    for kpi in slide.get("kpis") or []:
        if isinstance(kpi, dict):
            parts.append(f"{kpi.get('value', '')} {kpi.get('label', '')} {kpi.get('delta', '')}".strip())
    for b in slide.get("bullets") or []:
        if isinstance(b, dict):
            parts.append(f"{b.get('lead', '')} {b.get('text', '')}".strip())
        else:
            parts.append(str(b))
    for col in slide.get("columns") or []:
        parts.append(str(col.get("heading", "")))
        for b in col.get("bullets") or []:
            parts.append(str(b))
    for step in slide.get("flow_steps") or []:
        parts.append(f"{step.get('title', '')} {step.get('detail', '')}".strip())
    tbl = slide.get("table")
    if isinstance(tbl, dict):
        parts.append(str(tbl.get("caption", "")))
        parts.append(" ".join(str(h) for h in tbl.get("headers") or []))
        for row in tbl.get("rows") or []:
            parts.append(" ".join(str(c) for c in row))
    for fig in slide.get("figures") or []:
        parts.append(f"{fig.get('label', '')} {fig.get('caption', '')}".strip())
    ch = slide.get("chart")
    if isinstance(ch, dict):
        for k in ("title", "caption", "x_label", "y_label"):
            if ch.get(k):
                parts.append(str(ch[k]))
    lp = slide.get("limitations_panel")
    if isinstance(lp, dict):
        for k in ("verified_heading", "limitations_heading"):
            if lp.get(k):
                parts.append(str(lp[k]))
        for k in ("verified_items", "limitations_items"):
            for it in lp.get(k) or []:
                parts.append(str(it))
    qc = slide.get("qa_card")
    if isinstance(qc, dict):
        for k in ("anticipated_question", "concise_answer", "boundary_disclaimer"):
            if qc.get(k):
                parts.append(str(qc[k]))
        for sp in qc.get("supporting_points") or []:
            parts.append(str(sp))
    return "\n".join(p for p in parts if p.strip())


def _extract_source_ground_truth(inspect_report: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    catalog_keys: Set[str] = set()
    numeric_pairs: Set[Tuple[str, str]] = set()
    raw_numbers: Set[str] = set()
    floats_by_unit: Dict[str, List[float]] = {}
    max_pages_by_file: Dict[str, int] = {}
    max_page_global = 0
    triage_candidates: List[Dict[str, Any]] = []
    source_full_text_chunks: List[str] = []

    if not inspect_report:
        return {
            "has_inspect": False,
            "catalog_keys": catalog_keys,
            "numeric_pairs": numeric_pairs,
            "raw_numbers": raw_numbers,
            "floats_by_unit": floats_by_unit,
            "max_pages_by_file": max_pages_by_file,
            "max_page_global": max_page_global,
            "triage_candidates": triage_candidates,
        }

    for doc_list_key in ("papers", "text_documents", "tabular_datasets"):
        for doc in inspect_report.get(doc_list_key) or []:
            if doc.get("status") != "ok":
                continue
            pcount = int(doc.get("page_count") or 0)
            fname = str(doc.get("filename") or "")
            if fname:
                max_pages_by_file[fname.lower()] = pcount
            max_page_global = max(max_page_global, pcount)
            for item in doc.get("figure_table_catalog") or []:
                catalog_keys.add(str(item.get("canonical", "")).lower())
                catalog_keys.add(str(item.get("canonical_base", "")).lower())
            for ni in doc.get("numeric_index") or []:
                u = str(ni.get("unit", "") or "")
                num_variants = {str(ni.get("abs_number", "")), str(ni.get("number", ""))}
                # Exact trailing-.0 equivalence (e.g. 24.0% <-> 24%, 100.0% <-> 100%) without loosening real decimals
                extra_v: Set[str] = set()
                for nv in num_variants:
                    if "." in nv:
                        stripped = nv.rstrip("0").rstrip(".")
                        if stripped:
                            extra_v.add(stripped)
                    elif nv.lstrip("+-").isdigit():
                        extra_v.add(nv + ".0")
                num_variants |= extra_v
                for nv in num_variants:
                    if not nv:
                        continue
                    raw_numbers.add(nv)
                    if u:
                        numeric_pairs.add((nv, u))
                try:
                    fval = abs(float(str(ni.get("abs_number", ""))))
                    floats_by_unit.setdefault(u, []).append(fval)
                except ValueError:
                    pass
            idx_path = doc.get("indexed_text_path")
            if idx_path and Path(idx_path).exists():
                try:
                    source_full_text_chunks.append(Path(idx_path).read_text(encoding="utf-8", errors="replace"))
                except Exception:
                    pass

    triage_candidates = list(inspect_report.get("combined_triage_candidates") or [])
    return {
        "has_inspect": True,
        "catalog_keys": catalog_keys,
        "numeric_pairs": numeric_pairs,
        "raw_numbers": raw_numbers,
        "floats_by_unit": floats_by_unit,
        "max_pages_by_file": max_pages_by_file,
        "max_page_global": max_page_global,
        "triage_candidates": triage_candidates,
        "source_full_text": "\n".join(source_full_text_chunks),
    }


def validate_talk_plan(
    plan: Dict[str, Any],
    inspect_report: Optional[Dict[str, Any]] = None,
    assets_manifest: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    plan = normalize_talk_plan(plan)
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def add_issue(sev: str, code: str, detail: str, **extra: Any) -> None:
        item = {"severity": sev, "code": code, "detail": detail, **extra}
        if sev == "ERROR":
            errors.append(item)
        else:
            warnings.append(item)

    # 1. Schema validation (if jsonschema installed)
    schema_path = SKILL_ROOT / "references" / "talk_plan.schema.json"
    schema_valid = True
    if schema_path.exists():
        try:
            import jsonschema  # type: ignore

            schema = load_json(schema_path)
            validator = jsonschema.Draft202012Validator(schema)
            for err in sorted(validator.iter_errors(plan), key=lambda e: list(e.path)):
                schema_valid = False
                loc = ".".join(str(p) for p in err.path) or "<root>"
                add_issue("ERROR", "schema_violation", f"Schema violation at '{loc}': {err.message}")
        except ImportError:
            pass
        except Exception as exc:
            add_issue("WARNING", "schema_validator_note", f"Schema check skipped: {exc}")

    # Core objects
    audience_profile = plan.get("audience_profile") or {}
    audience_type = str(audience_profile.get("audience_type") or "specialist_peers")
    aud_cfg = AUDIENCE_PROFILES.get(audience_type, AUDIENCE_PROFILES["specialist_peers"])
    jargon_policy = str(audience_profile.get("jargon_policy") or aud_cfg["default_jargon_policy"])

    time_budget = plan.get("time_budget") or {}
    main_min = float(time_budget.get("main_talk_minutes") or time_budget.get("total_duration_minutes") or 10.0)
    qa_min = float(time_budget.get("qa_buffer_minutes") or 0.0)
    total_min = float(time_budget.get("total_duration_minutes") or (main_min + qa_min))
    budget_sec = main_min * 60.0
    wpm = float(time_budget.get("speaking_rate_wpm") or 135.0)
    cpm = float(time_budget.get("speaking_rate_cpm") or 205.0)
    max_main_slides = time_budget.get("max_main_slides")
    min_main_slides = time_budget.get("min_main_slides")
    max_total_slides = time_budget.get("max_total_slides")

    slides: List[Dict[str, Any]] = list(plan.get("slides") or [])
    triage_log: List[Dict[str, Any]] = list(plan.get("triage_log") or [])
    qa_prep: List[Dict[str, Any]] = list(plan.get("qa_preparation") or [])

    # Asset lookup
    asset_lookup: Dict[str, Dict[str, Any]] = {}
    if assets_manifest:
        for a in assets_manifest.get("assets") or []:
            if a.get("asset_id"):
                asset_lookup[str(a["asset_id"])] = a

    gt = _extract_source_ground_truth(inspect_report)

    # 2. Slide ID uniqueness & main-before-backup ordering
    slide_ids: Set[str] = set()
    main_slide_ids: Set[str] = set()
    backup_slide_ids: Set[str] = set()
    seen_backup_section = False

    for idx, sl in enumerate(slides, start=1):
        sid = str(sl.get("slide_id") or f"S{idx}")
        role = str(sl.get("slide_role") or "main")
        if sid in slide_ids:
            add_issue("ERROR", "duplicate_slide_id", f"Duplicate slide_id '{sid}' at slide {idx}.")
        slide_ids.add(sid)
        if role == "main":
            main_slide_ids.add(sid)
            if seen_backup_section:
                add_issue(
                    "ERROR",
                    "main_slide_after_backup",
                    f"Main slide '{sid}' appears after backup_divider/backup slides; keep all main-stage slides contiguous before backup.",
                    slide_id=sid,
                )
        else:
            seen_backup_section = True
            if role == "backup":
                backup_slide_ids.add(sid)

    main_slides = [s for s in slides if s.get("slide_role") == "main"]
    backup_slides = [s for s in slides if s.get("slide_role") == "backup"]

    # Slide count caps
    if max_main_slides is not None and len(main_slides) > int(max_main_slides):
        add_issue(
            "ERROR",
            "exceeds_max_main_slides",
            f"Main deck has {len(main_slides)} slides, exceeding max_main_slides={max_main_slides}. Move secondary material to backup or cut.",
        )
    if min_main_slides is not None and len(main_slides) < int(min_main_slides):
        add_issue(
            "WARNING",
            "below_min_main_slides",
            f"Main deck has {len(main_slides)} slides, below min_main_slides={min_main_slides}.",
        )
    if max_total_slides is not None and len(slides) > int(max_total_slides):
        add_issue(
            "ERROR",
            "exceeds_max_total_slides",
            f"Total deck (main + divider + backup) has {len(slides)} slides, exceeding max_total_slides={max_total_slides}.",
        )

    # Check if constraints themselves contradict (e.g., 2 min / 12 slides)
    if main_min > 0 and len(main_slides) > 0 and (budget_sec / len(main_slides)) < 18.0:
        add_issue(
            "WARNING",
            "tight_seconds_per_slide_density",
            f"Average time per main slide is only {budget_sec/len(main_slides):.1f}s ({len(main_slides)} slides in {main_min} min); consider cutting/merging slides.",
        )

    # 3. Per-slide pacing, narrative beat distribution, jargon, evidence strength, citations, numbers, notes
    total_allocated_sec = 0.0
    total_estimated_sec = 0.0
    beat_seconds: Dict[str, float] = {"setup": 0.0, "method": 0.0, "evidence": 0.0, "closing": 0.0}
    has_limitations_slide = False
    per_slide_pacing: List[Dict[str, Any]] = []

    # Cumulatively defined acronyms
    defined_acronyms: Set[str] = set(str(k).upper() for k in (audience_profile.get("defined_acronyms") or {}).keys())

    for idx, sl in enumerate(slides, start=1):
        sid = str(sl.get("slide_id") or f"S{idx}")
        role = str(sl.get("slide_role") or "main")
        beat = str(sl.get("narrative_beat") or "")
        layout = str(sl.get("layout") or "")
        title = str(sl.get("title") or "")
        claim = str(sl.get("single_claim") or "")
        ev_strength = str(sl.get("evidence_strength") or "")
        alloc_sec = float(sl.get("allocated_seconds") or 0.0)
        vis_text = _collect_slide_visible_text(sl)
        notes_obj = sl.get("speaker_notes")
        notes_flat = flatten_speaker_notes(notes_obj)
        spoken_script = extract_spoken_script_from_notes(notes_obj)

        has_visual = bool(sl.get("figures") or sl.get("table") or sl.get("chart") or layout == "method_flow")
        est = estimate_speaking_seconds(spoken_script, wpm=wpm, cpm=cpm, has_visual=has_visual)
        est_sec = est["estimated_seconds"]

        is_content_slide = role in ("main", "backup") and layout not in ("title", "section_divider") and beat not in ("title", "qa_divider")

        if role == "main":
            total_allocated_sec += alloc_sec
            total_estimated_sec += est_sec
            grp = BEAT_TO_GROUP.get(beat)
            if grp:
                beat_seconds[grp] += est_sec if est_sec > 0 else alloc_sec
            if beat == "limitations_impact" or layout == "takeaways_limitations" or any(
                k in (vis_text + " " + claim).lower() for k in ("limitation", "caveat", "scope", "failure mode", "局限", "边界", "不足")
            ):
                has_limitations_slide = True

            # Per-slide pacing sanity
            if layout != "title" and alloc_sec > 0:
                if abs(est_sec - alloc_sec) > max(22.0, 0.45 * alloc_sec):
                    add_issue(
                        "WARNING",
                        "slide_script_allocation_mismatch",
                        f"Slide {sid}: allocated_seconds={alloc_sec:.0f}s vs estimated spoken script={est_sec:.1f}s ({est['latin_words']} EN words, {est['cjk_chars']} ZH chars).",
                        slide_id=sid,
                    )
                if main_min <= 6.0 and est_sec > 95.0:
                    add_issue(
                        "WARNING",
                        "slide_monologue_risk",
                        f"Slide {sid}: estimated {est_sec:.0f}s exceeds safe single-slide pacing for a {main_min:.0f}-min talk.",
                        slide_id=sid,
                    )

        per_slide_pacing.append(
            {
                "slide_id": sid,
                "slide_role": role,
                "narrative_beat": beat,
                "allocated_seconds": alloc_sec,
                "estimated_seconds": est_sec,
                "latin_words": est["latin_words"],
                "cjk_chars": est["cjk_chars"],
            }
        )

        # Generic heading check
        if is_content_slide and is_generic_slide_heading(title):
            add_issue(
                "WARNING",
                "generic_section_heading",
                f"Slide {sid} title '{title}' is a generic section heading instead of a specific single claim.",
                slide_id=sid,
            )

        # Visible text density check
        vis_units = estimate_speaking_seconds(vis_text, has_visual=False)
        if is_content_slide and (vis_units["latin_words"] > 105 or vis_units["cjk_chars"] > 175):
            add_issue(
                "WARNING",
                "excessive_slide_text",
                f"Slide {sid} body is dense ({vis_units['latin_words']} EN words, {vis_units['cjk_chars']} ZH chars); compress bullets and move prose into speaker_notes.",
                slide_id=sid,
            )

        # Jargon & Acronym calibration (main content slides)
        defined_acronyms.update(find_inline_defined_acronyms(vis_text))
        defined_acronyms.update(find_inline_defined_acronyms(notes_flat))
        if isinstance(notes_obj, dict):
            for jt in notes_obj.get("jargon_translations") or []:
                for a in extract_acronyms(str(jt)):
                    defined_acronyms.add(a)
        if role == "main" and is_content_slide and jargon_policy in ("strict_plain_language", "define_on_first_use"):
            slide_acronyms = extract_acronyms(vis_text)
            unexplained = [a for a in slide_acronyms if a not in defined_acronyms]
            max_allowed = int(aud_cfg["max_unexplained_acronyms_per_slide"])
            if len(unexplained) > max_allowed:
                sev = "ERROR" if (jargon_policy == "strict_plain_language" and len(unexplained) > max_allowed + 1) else "WARNING"
                add_issue(
                    sev,
                    "unexplained_jargon_overload",
                    f"Slide {sid} has {len(unexplained)} unexplained acronym(s) ({', '.join(unexplained)}) exceeding {audience_type}/{jargon_policy} limit ({max_allowed}). Define on first use or add to audience_profile.defined_acronyms / speaker_notes.jargon_translations.",
                    slide_id=sid,
                    unexplained_acronyms=unexplained,
                )

        # Evidence-strength vs overclaim calibration (high-priority advisory warning; never false-blocks status='partial')
        if is_content_slide:
            overclaims = detect_overclaim_phrases(f"{title}\n{claim}\n{vis_text}")
            if overclaims and ev_strength in ("preliminary_or_scoped", "prior_work_context", "theoretical_or_derived"):
                add_issue(
                    "WARNING",
                    "evidence_strength_overclaim",
                    f"Slide {sid} uses strong universal/causal phrasing ({', '.join(overclaims)}) relative to evidence_strength='{ev_strength}'. Consider qualifying the claim.",
                    slide_id=sid,
                )
            # Schematic mislabeling check
            for fig in sl.get("figures") or []:
                aid = str(fig.get("asset_id") or "")
                a_meta = asset_lookup.get(aid, {})
                akind = str(fig.get("asset_kind") or a_meta.get("asset_kind") or "")
                attr = str(fig.get("attribution") or a_meta.get("attribution") or "this_paper")
                if akind == "schematic_diagram" and ev_strength == "direct_experimental" and len(sl.get("figures") or []) == 1 and not sl.get("table"):
                    add_issue(
                        "ERROR",
                        "schematic_mislabeled_as_experimental",
                        f"Slide {sid} only displays a schematic_diagram ('{aid}') but marks evidence_strength='direct_experimental'. Use 'theoretical_or_derived' or attach actual experimental evidence.",
                        slide_id=sid,
                    )
                if attr in ("prior_work", "adapted_from_prior_work"):
                    cap_txt = f"{fig.get('caption', '')} {vis_text}".lower()
                    if not any(k in cap_txt for k in ("prior", "adapted", "baseline", "ref", "from", "前人", "改编", "引自", "对比")):
                        add_issue(
                            "ERROR",
                            "missing_prior_work_attribution",
                            f"Slide {sid} asset '{aid}' has attribution='{attr}' without visible prior-work attribution in slide caption/text.",
                            slide_id=sid,
                        )

        # Evidence mapping & PDF page bounds (edit-mode untouched slides get advisory warning, not hard block)
        ev_list = sl.get("evidence") or []
        is_edit_mode = plan.get("mode") == "edit"
        if is_content_slide and not ev_list:
            add_issue(
                "WARNING" if is_edit_mode else "ERROR",
                "unmapped_content_slide",
                f"Content slide {sid} has zero evidence locators; every content slide should map back to source materials.",
                slide_id=sid,
            )
        if gt["has_inspect"]:
            for ev in ev_list:
                pg = ev.get("page")
                if isinstance(pg, int) and gt["max_page_global"] > 0:
                    src_f = str(ev.get("source_file") or "").lower()
                    cap_pg = gt["max_pages_by_file"].get(src_f, gt["max_page_global"])
                    if pg < 1 or pg > cap_pg:
                        add_issue(
                            "ERROR",
                            "page_out_of_pdf_range",
                            f"Slide {sid} evidence cites page {pg}, outside valid range 1..{cap_pg}.",
                            slide_id=sid,
                        )

            # Citations check
            if gt["catalog_keys"]:
                for cit in extract_citations(vis_text):
                    if cit["canonical_base"].lower() not in gt["catalog_keys"] and cit["canonical"].lower() not in gt["catalog_keys"]:
                        add_issue(
                            "ERROR",
                            "phantom_figure_or_table_citation",
                            f"Slide {sid} cites '{cit['canonical']}', which does not exist in inspected source materials.",
                            slide_id=sid,
                        )

            # Numeric+unit grounding check: ONLY genuine unit_scale_mismatch (e.g. 3.2 s vs 3.2 ms) is a hard ERROR;
            # non-scale unverified values (e.g. table header-units, 95% CI, narrative estimates) are advisory WARNINGs.
            if gt["raw_numbers"]:
                for nc in extract_numeric_claims(vis_text):
                    unit = nc["unit"]
                    if layout == "title" and unit in ("min", "s"):
                        continue
                    g_status, g_reason = check_numeric_claim_grounding(
                        nc, gt["numeric_pairs"], gt["raw_numbers"], gt.get("floats_by_unit")
                    )
                    if g_status in ("exact", "derived_from_source"):
                        continue
                    if g_status == "unit_scale_mismatch":
                        add_issue(
                            "ERROR",
                            "unit_scale_mismatch",
                            f"Slide {sid} has contradictory unit scale: {g_reason or nc['raw']}.",
                            slide_id=sid,
                        )
                    else:
                        add_issue(
                            "WARNING",
                            "unverified_number_or_unit",
                            f"Slide {sid} states '{nc['raw']}' not matched verbatim in source materials (verify header unit or derivation).",
                            slide_id=sid,
                        )

        # Speaker notes completeness & anti-copy-paste (edit-mode untouched baseline slides warn rather than block)
        if is_content_slide:
            if not notes_flat.strip() or len(spoken_script.strip()) < 20:
                add_issue(
                    "WARNING" if is_edit_mode else "ERROR",
                    "missing_speaker_notes",
                    f"Slide {sid} has missing or trivially short speaker notes.",
                    slide_id=sid,
                )
            else:
                ov = text_overlap_metrics(vis_text, spoken_script)
                if ov["jaccard"] > 0.65 or ov["notes_in_slide_ratio"] > 0.72:
                    add_issue(
                        "ERROR",
                        "copy_pasted_speaker_notes",
                        f"Slide {sid} speaker notes copy slide bullets verbatim (jaccard={ov['jaccard']}, notes_in_slide={ov['notes_in_slide_ratio']}). Rewrite with transitions, intuition, and Q&A cues.",
                        slide_id=sid,
                    )

    # 4. Total Talk Time Budget Check (only severe overrun >1.35x is a hard blocker; 1.10x-1.35x is advisory warning)
    pace_ratio_est = total_estimated_sec / max(1.0, budget_sec)
    pace_ratio_alloc = total_allocated_sec / max(1.0, budget_sec)
    if pace_ratio_est > 1.35:
        add_issue(
            "ERROR",
            "time_budget_overrun",
            f"Estimated spoken main talk is {total_estimated_sec:.0f}s ({total_estimated_sec/60:.1f} min) vs strict main_talk_minutes={main_min:.1f} min ({budget_sec:.0f}s; ratio={pace_ratio_est:.2f}x > 1.35x). Tighten scripts or move slides to backup.",
        )
    elif pace_ratio_est > 1.10:
        add_issue(
            "WARNING",
            "time_budget_tight",
            f"Estimated spoken main talk is {total_estimated_sec:.0f}s vs {budget_sec:.0f}s budget (ratio={pace_ratio_est:.2f}x); consider trimming ~{total_estimated_sec - budget_sec:.0f}s.",
        )
    elif pace_ratio_est < 0.65 and main_min >= 3.0:
        add_issue(
            "WARNING",
            "time_budget_underrun",
            f"Estimated spoken main talk is only {total_estimated_sec:.0f}s ({total_estimated_sec/60:.1f} min) for a {main_min:.1f}-min slot (ratio={pace_ratio_est:.2f}x); enrich talking points or evidence intuition.",
        )

    if abs(pace_ratio_alloc - 1.0) > 0.12:
        add_issue(
            "WARNING",
            "allocated_seconds_sum_mismatch",
            f"Sum of main slide allocated_seconds ({total_allocated_sec:.0f}s) differs from main_talk_minutes ({budget_sec:.0f}s).",
        )

    # 5. Audience x Narrative Beat Distribution Check
    beat_total = sum(beat_seconds.values())
    beat_shares: Dict[str, float] = {}
    if beat_total > 0 and len(main_slides) >= 4:
        for grp, sec in beat_seconds.items():
            share = round(sec / beat_total, 3)
            beat_shares[grp] = share
            lo, hi = aud_cfg["allowed_ranges"][grp]
            if share < lo or share > hi:
                add_issue(
                    "WARNING",
                    "narrative_beat_imbalance",
                    f"For audience '{audience_type}', beat group '{grp}' takes {share*100:.0f}% of content time (recommended {lo*100:.0f}%–{hi*100:.0f}%, target {aud_cfg['target_beat_shares'][grp]*100:.0f}%).",
                    beat_group=grp,
                )

    if aud_cfg["require_limitations_on_stage"] and not has_limitations_slide:
        add_issue(
            "WARNING",
            "missing_limitations_on_stage",
            f"Audience '{audience_type}' expects explicit limitations/scope boundaries on stage, but none were detected on main slides.",
        )

    # 6. Triage Log Completeness & Referential Integrity
    qa_ids = {str(q.get("qa_id") or "") for q in qa_prep}
    triage_counts = {"keep_main": 0, "move_to_backup": 0, "merge_into_slide": 0, "cut": 0}
    for t in triage_log:
        dec = str(t.get("decision") or "")
        if dec in triage_counts:
            triage_counts[dec] += 1
        target = t.get("target_slide_id")
        if dec in ("keep_main", "merge_into_slide"):
            if not target or str(target) not in main_slide_ids:
                add_issue(
                    "ERROR",
                    "dangling_triage_target",
                    f"Triage item '{t.get('item_id')}' ({dec}) points to target_slide_id='{target}', which is not a valid main slide ID.",
                )
        elif dec == "move_to_backup":
            if target and str(target) not in backup_slide_ids and str(target) not in qa_ids:
                add_issue(
                    "WARNING",
                    "dangling_backup_triage_target",
                    f"Triage item '{t.get('item_id')}' (move_to_backup) points to '{target}', which is neither a backup slide ID nor a qa_id.",
                )

    if len(triage_log) < 3 and gt["has_inspect"] and len(gt["triage_candidates"]) >= 4:
        add_issue(
            "WARNING",
            "sparse_triage_log",
            f"triage_log only records {len(triage_log)} decisions while {len(gt['triage_candidates'])} source sections/figures/tables were discovered; document explicit cut/keep/backup rationale for auditability.",
        )

    # 7. 4-Axis Q&A Readiness & Consistency Check
    qa_categories = {str(q.get("category") or "") for q in qa_prep}
    min_axes = 3 if main_min <= 4.0 else int(aud_cfg["min_qa_axes"])
    covered_mandatory = [ax for ax in MANDATORY_QA_AXES if ax in qa_categories]
    if len(covered_mandatory) < min_axes:
        missing_axes = [ax for ax in MANDATORY_QA_AXES if ax not in qa_categories]
        add_issue(
            "WARNING",
            "incomplete_qa_axes",
            f"Q&A preparation covers {len(covered_mandatory)}/{min_axes} required defense axes; missing: {', '.join(missing_axes)}.",
        )

    for q in qa_prep:
        qid = str(q.get("qa_id") or "")
        for ms in q.get("linked_main_slides") or []:
            if str(ms) not in main_slide_ids:
                add_issue(
                    "ERROR",
                    "invalid_qa_slide_link",
                    f"Q&A '{qid}' references non-existent main slide '{ms}'.",
                )
        bs = q.get("linked_backup_slide")
        if bs and str(bs) not in backup_slide_ids:
            add_issue(
                "ERROR",
                "invalid_qa_backup_link",
                f"Q&A '{qid}' references non-existent backup slide '{bs}'.",
            )
        if gt["has_inspect"] and gt["raw_numbers"]:
            for nc in extract_numeric_claims(str(q.get("verbal_answer") or "")):
                if not nc["unit"]:
                    continue
                g_status, g_reason = check_numeric_claim_grounding(
                    nc, gt["numeric_pairs"], gt["raw_numbers"], gt.get("floats_by_unit")
                )
                if g_status in ("exact", "derived_from_source"):
                    continue
                if g_status == "unit_scale_mismatch":
                    add_issue(
                        "ERROR",
                        "unit_scale_mismatch",
                        f"Q&A '{qid}' verbal_answer has contradictory unit scale: {g_reason or nc['raw']}.",
                    )
                else:
                    add_issue(
                        "WARNING",
                        "unverified_qa_number_or_unit",
                        f"Q&A '{qid}' verbal_answer cites '{nc['raw']}' not matched verbatim in source materials (verify derivation or condition).",
                    )

    passed = len(errors) == 0
    return {
        "schema_version": "2.0",
        "pass": passed,
        "schema_valid": schema_valid,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "pacing_summary": {
            "audience_type": audience_type,
            "jargon_policy": jargon_policy,
            "total_duration_minutes": total_min,
            "main_talk_minutes": main_min,
            "qa_buffer_minutes": qa_min,
            "main_slide_count": len(main_slides),
            "backup_slide_count": len(backup_slides),
            "total_slide_count": len(slides),
            "main_allocated_seconds": round(total_allocated_sec, 1),
            "main_estimated_spoken_seconds": round(total_estimated_sec, 1),
            "budget_seconds": round(budget_sec, 1),
            "pacing_ratio_estimated": round(pace_ratio_est, 3),
            "beat_time_shares": beat_shares,
            "target_beat_shares": aud_cfg["target_beat_shares"],
            "per_slide_pacing": per_slide_pacing,
        },
        "triage_summary": {
            "total_decisions": len(triage_log),
            **triage_counts,
        },
        "qa_readiness_summary": {
            "total_qa_items": len(qa_prep),
            "covered_mandatory_axes": covered_mandatory,
            "required_min_axes": min_axes,
            "backup_slides_linked": sum(1 for q in qa_prep if q.get("linked_backup_slide")),
        },
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate talk_plan.json for pacing, audience fit, triage, evidence grounding, and Q&A readiness.")
    ap.add_argument("--plan", type=str, required=True, help="Path to talk_plan.json")
    ap.add_argument("--inspect-report", type=str, default=None, help="Optional path to inspection_report.json")
    ap.add_argument("--assets-manifest", type=str, default=None, help="Optional path to assets_manifest.json")
    ap.add_argument("--out-json", type=str, required=True, help="Output path for plan_validation.json")
    args = ap.parse_args()

    plan = load_json(args.plan)
    insp = load_json(args.inspect_report) if args.inspect_report and Path(args.inspect_report).exists() else None
    assets = load_json(args.assets_manifest) if args.assets_manifest and Path(args.assets_manifest).exists() else None

    result = validate_talk_plan(plan, inspect_report=insp, assets_manifest=assets)
    save_json(args.out_json, result)
    print(
        json.dumps(
            {
                "pass": result["pass"],
                "error_count": result["error_count"],
                "warning_count": result["warning_count"],
                "pacing_ratio_estimated": result["pacing_summary"]["pacing_ratio_estimated"],
                "main_estimated_spoken_seconds": result["pacing_summary"]["main_estimated_spoken_seconds"],
                "budget_seconds": result["pacing_summary"]["budget_seconds"],
                "out_json": args.out_json,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
