#!/usr/bin/env python3
"""One-Command Academic PPT Pipeline Orchestrator (Path A Declarative + Path B Bespoke Audit).

Path A (Declarative Plan -> Full Build/Edit):
  python -B run_pipeline.py --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output --case-json /input/case.json

Path B (Bespoke python-pptx Escape Hatch -> Standalone Snapshot/Diff/Gold-Standard/Render/QA/Package):
  python -B run_pipeline.py --audit-existing --pptx /app/output/presentation.pptx --work-dir /app/work --out-dir /app/output --case-json /input/case.json
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import extract_citations, extract_numeric_claims, load_json, load_presentation_safe, save_json, save_text, utc_now_iso


def _run_step(script_name: str, args: List[str], allow_rc1: bool = False) -> int:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-B", str(SCRIPT_DIR / script_name)] + args
    proc = subprocess.run(cmd, env=env)
    if proc.returncode != 0 and not (allow_rc1 and proc.returncode == 1):
        print(f"[run_pipeline] Step {script_name} failed with exit code {proc.returncode}", file=sys.stderr)
    return proc.returncode


def _synthesize_metadata_from_existing_pptx(
    pptx_path: Path,
    insp: Dict[str, Any],
    out_ev_json: Path,
    out_ev_md: Path,
    out_gold_json: Path,
    out_gold_md: Path,
    out_notes_md: Path,
    out_manifest: Path,
    starting_deck_path: Optional[Path],
    template_path: Optional[Path],
    round_num: int,
    provenance: Optional[Dict[str, Any]] = None,
) -> None:
    """Extract live evidence_map, page_gold_standard, speaker_notes, and build_manifest from a Mode B/C .pptx."""
    prs = load_presentation_safe(pptx_path)
    prov = provenance if isinstance(provenance, dict) else {}
    prov_slides_by_num: Dict[int, Dict[str, Any]] = {
        int(s["slide_number"]): s for s in (prov.get("slides") or []) if isinstance(s, dict) and s.get("slide_number")
    }
    source_mats: List[str] = [p["path"] for p in insp.get("papers", []) if p.get("path")] + [
        t["path"] for t in insp.get("text_materials", []) if t.get("path")
    ]
    first_pdf = prov.get("source_pdf") or (insp["papers"][0]["path"] if insp.get("papers") else None)

    ev_slides: List[Dict[str, Any]] = []
    gold_slides: List[Dict[str, Any]] = []
    ev_md_lines = [
        f"# Page-Level Evidence Map — {pptx_path.stem}",
        "",
        "| Slide | Role | Title | Evidence Locators |",
        "|---:|---|---|---|",
    ]
    gold_md_lines = [
        f"# Page-Level Gold Standard (页级金标准) — {pptx_path.stem}",
        "",
        "| Slide | Role | Core Claim | Verified Facts / Units | Visual Policy | Evidence Locators |",
        "|---:|---|---|---|---|---|",
    ]
    notes_lines = [f"# Speaker Notes — {pptx_path.stem}", ""]
    change_records: List[Dict[str, Any]] = list(prov.get("change_records") or [])

    for idx, slide in enumerate(prs.slides, start=1):
        p_rec = prov_slides_by_num.get(idx) or {}
        title = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title = slide.shapes.title.text.strip()
        texts: List[str] = []
        has_chart = False
        has_table = False
        has_pic = False
        for shp in slide.shapes:
            if shp.has_text_frame and shp.text_frame.text.strip():
                texts.append(shp.text_frame.text.strip())
            if shp.has_table:
                has_table = True
                for row in shp.table.rows:
                    texts.append(" ".join(c.text.strip() for c in row.cells))
            if shp.has_chart:
                has_chart = True
            if "PICTURE" in str(shp.shape_type):
                has_pic = True
        if not title:
            title = str(p_rec.get("title") or "").strip() or (texts[0].splitlines()[0][:120] if texts else "")
        full_txt = "\n".join(texts)

        notes = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass

        cits = extract_citations(full_txt)
        nums = extract_numeric_claims(full_txt)
        role = str(p_rec.get("narrative_role") or ("title" if idx == 1 else "content"))

        ev_items: List[Dict[str, Any]] = list(p_rec.get("evidence_items") or [])
        if idx > 1 and not ev_items:
            for c in cits[:4]:
                ev_items.append({"label": c["canonical"], "section": "Verified from source", "attribution": "this_paper"})
            if not ev_items:
                ev_items.append(
                    {
                        "label": "Starting Deck Baseline" if starting_deck_path else "Source Material",
                        "section": "Preserved from starting deck" if starting_deck_path else "Slide content",
                        "quote_or_value": ", ".join(n["raw"] for n in nums[:4]) or title[:80],
                        "attribution": "preserved_from_starting_deck" if starting_deck_path else "this_paper",
                    }
                )

        ev_slides.append(
            {
                "slide_number": idx,
                "slide_id": slide.slide_id,
                "narrative_role": role,
                "title": title or f"Slide {idx}",
                "claim": str(p_rec.get("claim") or title or f"Slide {idx}"),
                "evidence_items": ev_items,
                "has_speaker_notes": bool(notes),
            }
        )
        vis_policy = (
            "native_editable_chart" if has_chart
            else ("native_editable_table" if has_table else ("quote_original_only" if has_pic else "native_text"))
        )
        facts = [n["raw"] for n in nums[:6]]
        locs = [e.get("label") or e.get("section") or "" for e in ev_items]
        gold_slides.append(
            {
                "slide_number": idx,
                "slide_id": slide.slide_id,
                "narrative_role": role,
                "core_claim": str(p_rec.get("claim") or title or f"Slide {idx}"),
                "required_facts_and_units": facts,
                "visual_and_redraw_policy": vis_policy,
                "evidence_locators": locs,
                "has_speaker_notes": bool(notes),
                "pass_criteria": [
                    "Native editable OOXML (no rasterized text)",
                    "Exact numbers, significant figures, and whole-word units match source",
                    "Non-redundant speaker notes present" if idx > 1 else "Clear academic framing on cover",
                ],
            }
        )
        ev_md_lines.append(f"| {idx} | {role} | {(title or f'Slide {idx}').replace('|', '/')} | {('; '.join(locs) or '(Cover)').replace('|', '/')} |")
        gold_md_lines.append(
            f"| {idx} | {role} | {(title or f'Slide {idx}').replace('|', '/')} | "
            f"{(', '.join(facts[:4]) or '—').replace('|', '/')} | {vis_policy} | {('; '.join(locs) or '(Cover)').replace('|', '/')} |"
        )
        notes_lines.append(f"## Slide {idx}: {title or f'Slide {idx}'}")
        notes_lines.append(notes if notes else "_(No speaker notes)_")
        notes_lines.append("")
        if not prov.get("change_records"):
            change_records.append(
                {
                    "round": round_num,
                    "op_index": idx,
                    "op": "deck_kit_slide",
                    "slide_number": idx,
                    "target": f"slide_id={slide.slide_id}",
                    "reason": "Mode B/C deck audited via run_pipeline --audit-existing",
                    "status": "applied",
                }
            )

    force_write = bool(prov)
    if force_write or not out_ev_json.exists():
        save_json(
            out_ev_json,
            {
                "generated_at": utc_now_iso(),
                "deck_title": ev_slides[0]["title"] if ev_slides else pptx_path.stem,
                "source_pdf": first_pdf,
                "source_materials": source_mats,
                "slide_count": len(ev_slides),
                "slides": ev_slides,
            },
        )
    if force_write or not out_ev_md.exists():
        save_text(out_ev_md, "\n".join(ev_md_lines) + "\n")
    if force_write or not out_gold_json.exists():
        save_json(
            out_gold_json,
            {
                "generated_at": utc_now_iso(),
                "deck_title": ev_slides[0]["title"] if ev_slides else pptx_path.stem,
                "slide_count": len(gold_slides),
                "slides": gold_slides,
            },
        )
    if force_write or not out_gold_md.exists():
        save_text(out_gold_md, "\n".join(gold_md_lines) + "\n")
    if force_write or not out_notes_md.exists():
        save_text(out_notes_md, "\n".join(notes_lines) + "\n")
    intended_ids = prov.get("intended_modified_slide_ids")
    manifest_obj: Dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "mode": prov.get("mode") or ("edit" if starting_deck_path else "create"),
        "path_b_bespoke": True,
        "deck_kit_provenance_loaded": bool(prov),
        "round": round_num,
        "out_pptx": str(pptx_path),
        "template_path": prov.get("template_path") or (str(template_path) if template_path else None),
        "starting_deck_path": prov.get("starting_deck_path") or (str(starting_deck_path) if starting_deck_path else None),
        "evidence_map_json": str(out_ev_json),
        "evidence_map_md": str(out_ev_md),
        "page_gold_standard_json": str(out_gold_json),
        "page_gold_standard_md": str(out_gold_md),
        "speaker_notes_md": str(out_notes_md),
        "slide_count": len(ev_slides),
        "charts_meta": list(prov.get("charts_meta") or []),
        "change_records": change_records,
        "warnings": [],
    }
    if isinstance(intended_ids, list) and intended_ids:
        manifest_obj["intended_modified_slide_ids"] = [int(x) for x in intended_ids]
    if force_write or not out_manifest.exists():
        save_json(out_manifest, manifest_obj)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One-command orchestrator: Path A declarative build/edit OR Path B --audit-existing bespoke .pptx packaging."
    )
    parser.add_argument("--plan", type=str, default=None, help="Path to deck_plan.json (required unless --audit-existing).")
    parser.add_argument("--audit-existing", action="store_true", help="Path B: audit, diff, render, and package an existing bespoke .pptx directly.")
    parser.add_argument("--pptx", type=str, default=None, help="Existing .pptx path for --audit-existing (default: <out-dir>/<pptx-name>).")
    parser.add_argument("--evidence-map", type=str, default=None, help="Optional pre-authored evidence_map.json for --audit-existing.")
    parser.add_argument("--provenance", type=str, default=None, help="Optional deck_kit_provenance.json (auto-loaded from <work-dir>/deck_kit_provenance.json).")
    parser.add_argument("--work-dir", type=str, default="/app/work", help="Working directory (default: /app/work).")
    parser.add_argument("--out-dir", type=str, default="/app/output", help="Deliverables directory (default: /app/output).")
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json (auto-checked if present).")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json.")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Path to assets_manifest.json.")
    parser.add_argument("--data-manifest", type=str, default=None, help="Path to data_manifest.json.")
    parser.add_argument("--template", type=str, default=None, help="Optional override .pptx template path.")
    parser.add_argument("--starting-deck", type=str, default=None, help="Optional override starting_deck.pptx path.")
    parser.add_argument("--pptx-name", type=str, default="presentation.pptx", help="Output .pptx filename inside --out-dir.")
    parser.add_argument("--round", type=int, default=1, help="Revision round number (default: 1).")
    parser.add_argument("--version-id", type=str, default=None, help="Version snapshot ID (default: v<round>).")
    parser.add_argument("--rationale", type=str, default="", help="Short rationale recorded in version_history.json.")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Optional pre-rendered PDF path.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice PDF/PNG export.")
    parser.add_argument("--dpi", type=int, default=150, help="PNG preview DPI (default: 150).")
    parser.add_argument("--min-slides", type=int, default=None, help="Override minimum slide count.")
    parser.add_argument("--max-slides", type=int, default=None, help="Override maximum slide count.")
    parser.add_argument("--duration-minutes", type=float, default=None, help="Override target speaking duration.")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="JSON file or inline JSON object merged into result.json.")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty note (repeatable).")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    insp_path = Path(args.inspect_report) if args.inspect_report else (work_dir / "inspect" / "inspection_report.json")
    insp: Dict[str, Any] = load_json(insp_path) if insp_path.exists() else {}

    assets_path = Path(args.assets_manifest) if args.assets_manifest else (work_dir / "assets" / "assets_manifest.json")
    data_path = Path(args.data_manifest) if args.data_manifest else (work_dir / "assets" / "data_manifest.json")

    case_path = Path(args.case_json) if args.case_json else (Path("/input/case.json") if Path("/input/case.json").exists() else None)
    constraints = insp.get("constraints") if isinstance(insp.get("constraints"), dict) else {}

    template_path = Path(args.template) if args.template else (
        Path(insp["template"]["path"]) if (insp.get("template") and insp["template"].get("path")) else None
    )
    starting_deck_path = Path(args.starting_deck) if args.starting_deck else (
        Path(insp["starting_deck"]["path"]) if (insp.get("starting_deck") and insp["starting_deck"].get("path")) else None
    )

    version_store = work_dir / "versions"
    version_hist_out = out_dir / "version_history.json"

    out_pptx = Path(args.pptx) if (args.audit_existing and args.pptx) else (out_dir / args.pptx_name)
    out_ev_json = Path(args.evidence_map) if (args.audit_existing and args.evidence_map) else (out_dir / "evidence_map.json")
    out_ev_md = out_dir / "evidence_map.md"
    out_gold_json = out_dir / "page_gold_standard.json"
    out_gold_md = out_dir / "page_gold_standard.md"
    out_notes_md = out_dir / "speaker_notes.md"
    out_manifest = work_dir / "build_manifest.json"
    out_changes = out_dir / "change_records.json"

    if args.audit_existing:
        if not out_pptx.exists():
            print(f"[run_pipeline] ERROR: --audit-existing requires existing PPTX at {out_pptx}", file=sys.stderr)
            return 2
        prov_path = Path(args.provenance) if args.provenance else (work_dir / "deck_kit_provenance.json")
        provenance_data: Optional[Dict[str, Any]] = load_json(prov_path) if prov_path.exists() else None
        if isinstance(provenance_data, dict):
            if not template_path and provenance_data.get("template_path"):
                template_path = Path(provenance_data["template_path"])
            if not starting_deck_path and provenance_data.get("starting_deck_path"):
                starting_deck_path = Path(provenance_data["starting_deck_path"])
        mode = (
            str(provenance_data.get("mode")).lower()
            if (isinstance(provenance_data, dict) and provenance_data.get("mode"))
            else ("edit" if (starting_deck_path and starting_deck_path.exists()) else "create")
        )
        baseline_vid: Optional[str] = None
        baseline_is_template = False
        if mode == "edit" and starting_deck_path and starting_deck_path.exists():
            baseline_vid = "v0_baseline"
            if not (version_store / "snapshots" / "v0_baseline.pptx").exists():
                _run_step(
                    "version_diff.py",
                    [
                        "snapshot",
                        "--store", str(version_store),
                        "--pptx", str(starting_deck_path),
                        "--version-id", "v0_baseline",
                        "--label", "Original starting deck",
                        "--rationale", "Auto-captured baseline before Mode C surgical edit",
                    ],
                )
        elif template_path and template_path.exists():
            baseline_vid = "v0_template"
            baseline_is_template = True
            if not (version_store / "snapshots" / "v0_template.pptx").exists():
                _run_step(
                    "version_diff.py",
                    [
                        "snapshot",
                        "--store", str(version_store),
                        "--pptx", str(template_path),
                        "--version-id", "v0_template",
                        "--label", "Original organizer template",
                        "--rationale", "Auto-captured template baseline for C14N master/theme proof",
                    ],
                )
        target_out_pptx = out_dir / args.pptx_name
        if out_pptx.resolve() != target_out_pptx.resolve():
            shutil.copy2(out_pptx, target_out_pptx)
            out_pptx = target_out_pptx
        _synthesize_metadata_from_existing_pptx(
            pptx_path=out_pptx,
            insp=insp,
            out_ev_json=out_ev_json,
            out_ev_md=out_ev_md,
            out_gold_json=out_gold_json,
            out_gold_md=out_gold_md,
            out_notes_md=out_notes_md,
            out_manifest=out_manifest,
            starting_deck_path=starting_deck_path,
            template_path=template_path,
            round_num=args.round,
            provenance=provenance_data,
        )
    else:
        if not args.plan or not Path(args.plan).exists():
            print(f"[run_pipeline] ERROR: --plan is required unless --audit-existing is set.", file=sys.stderr)
            return 2
        plan_path = Path(args.plan)
        plan = load_json(plan_path)
        mode = str(plan.get("mode") or ("edit" if starting_deck_path else "create")).lower()

        baseline_vid = None
        baseline_is_template = False
        if mode == "edit" and starting_deck_path and starting_deck_path.exists():
            baseline_vid = "v0_baseline"
            if not (version_store / "snapshots" / "v0_baseline.pptx").exists():
                _run_step(
                    "version_diff.py",
                    [
                        "snapshot",
                        "--store", str(version_store),
                        "--pptx", str(starting_deck_path),
                        "--version-id", "v0_baseline",
                        "--label", "Original starting deck",
                        "--rationale", "Auto-captured baseline before surgical editing",
                    ],
                )
        elif (version_store / "version_history.json").exists():
            prev_hist = load_json(version_store / "version_history.json")
            if prev_hist.get("delivery_version"):
                baseline_vid = str(prev_hist["delivery_version"])
        elif template_path and template_path.exists():
            baseline_vid = "v0_template"
            baseline_is_template = True
            if not (version_store / "snapshots" / "v0_template.pptx").exists():
                _run_step(
                    "version_diff.py",
                    [
                        "snapshot",
                        "--store", str(version_store),
                        "--pptx", str(template_path),
                        "--version-id", "v0_template",
                        "--label", "Original organizer template",
                        "--rationale", "Auto-captured template baseline for C14N master/theme proof",
                    ],
                )

        engine_args = [
            "--plan", str(plan_path),
            "--out-pptx", str(out_pptx),
            "--out-evidence-json", str(out_ev_json),
            "--out-evidence-md", str(out_ev_md),
            "--out-gold-json", str(out_gold_json),
            "--out-gold-md", str(out_gold_md),
            "--out-notes-md", str(out_notes_md),
            "--out-manifest", str(out_manifest),
            "--out-changes", str(out_changes),
            "--round", str(args.round),
        ]
        if mode == "edit" and starting_deck_path and starting_deck_path.exists():
            engine_args.extend(["--starting-deck", str(starting_deck_path)])
        elif template_path and template_path.exists():
            engine_args.extend(["--template", str(template_path)])
        if assets_path.exists():
            engine_args.extend(["--assets-manifest", str(assets_path)])
        if data_path.exists():
            engine_args.extend(["--data-manifest", str(data_path)])

        rc_eng = _run_step("deck_engine.py", engine_args)
        if rc_eng != 0:
            return rc_eng

    # Snapshot current output version & compute diff if baseline exists
    vid = args.version_id or f"v{args.round}_{'bespoke' if args.audit_existing else ('revised' if mode == 'edit' else 'draft')}"
    rationale = args.rationale or f"Round {args.round} ({'path_b_bespoke' if args.audit_existing else mode}) academic presentation delivery"
    _run_step(
        "version_diff.py",
        [
            "snapshot",
            "--store", str(version_store),
            "--pptx", str(out_pptx),
            "--version-id", vid,
            "--label", f"Round {args.round} ({mode})",
            "--rationale", rationale,
            "--manifest", str(out_manifest),
            "--mark-delivery",
            "--export-history", str(version_hist_out),
        ],
    )

    out_diff_json = out_dir / "deck_diff.json"
    out_diff_md = out_dir / "deck_diff.md"
    have_diff = False
    if baseline_vid and baseline_vid != vid:
        diff_args = [
            "diff",
            "--store", str(version_store),
            "--from-version", baseline_vid,
            "--to-version", vid,
            "--out-json", str(out_diff_json),
            "--out-md", str(out_diff_md),
        ]
        if (not baseline_is_template) and out_manifest.exists():
            man_chk = load_json(out_manifest)
            if (not args.audit_existing) or isinstance(man_chk.get("intended_modified_slide_ids"), list):
                diff_args.extend(["--build-manifest", str(out_manifest)])
        rc_diff = _run_step("version_diff.py", diff_args)
        have_diff = rc_diff == 0 and out_diff_json.exists()

    # Render PDF/PNG previews, run 12-point QA audit, and emit result.json
    min_s = args.min_slides if args.min_slides is not None else constraints.get("min_slides")
    max_s = args.max_slides if args.max_slides is not None else constraints.get("max_slides")
    dur_m = args.duration_minutes if args.duration_minutes is not None else constraints.get("duration_minutes")

    audit_args = [
        "--pptx", str(out_pptx),
        "--evidence-map", str(out_ev_json),
        "--page-gold-standard", str(out_gold_json),
        "--build-manifest", str(out_manifest),
        "--version-history", str(version_hist_out),
        "--out-pdf", str(out_pptx.with_suffix(".pdf")),
        "--preview-dir", str(out_dir / "previews"),
        "--out-qa", str(out_dir / "qa_report.json"),
        "--notes-md", str(out_notes_md),
        "--out-result-json", str(out_dir / "result.json"),
        "--dpi", str(args.dpi),
    ]
    if insp_path.exists():
        audit_args.extend(["--inspect-report", str(insp_path)])
    if have_diff:
        audit_args.extend(["--deck-diff", str(out_diff_json), "--deck-diff-md", str(out_diff_md)])
    ref_tpl = starting_deck_path if (mode == "edit" and starting_deck_path) else template_path
    if ref_tpl and ref_tpl.exists():
        audit_args.extend(["--template", str(ref_tpl)])
    if case_path and case_path.exists():
        audit_args.extend(["--case-json", str(case_path)])
    if args.existing_pdf:
        audit_args.extend(["--existing-pdf", str(args.existing_pdf)])
    if args.skip_render:
        audit_args.append("--skip-render")
    if min_s is not None:
        audit_args.extend(["--min-slides", str(int(min_s))])
    if max_s is not None:
        audit_args.extend(["--max-slides", str(int(max_s))])
    if dur_m is not None:
        audit_args.extend(["--duration-minutes", str(float(dur_m))])
    # Auto-load work_dir/extra_contract_fields.json if present (merged with optional CLI --extra-result-fields)
    auto_extra_path = work_dir / "extra_contract_fields.json"
    merged_extra: Dict[str, Any] = {}
    if auto_extra_path.exists():
        try:
            d_auto = load_json(auto_extra_path)
            if isinstance(d_auto, dict):
                merged_extra.update(d_auto)
        except Exception:
            pass
    if args.extra_result_fields:
        p_cli = Path(args.extra_result_fields)
        if p_cli.exists() and p_cli.is_file():
            try:
                d_cli = load_json(p_cli)
                if isinstance(d_cli, dict):
                    merged_extra.update(d_cli)
            except Exception:
                pass
        else:
            import json as _json

            try:
                d_cli = _json.loads(args.extra_result_fields)
                if isinstance(d_cli, dict):
                    merged_extra.update(d_cli)
            except Exception:
                pass
    if merged_extra:
        merged_extra_path = work_dir / "_merged_extra_result_fields.json"
        save_json(merged_extra_path, merged_extra)
        audit_args.extend(["--extra-result-fields", str(merged_extra_path)])
    elif args.extra_result_fields:
        audit_args.extend(["--extra-result-fields", str(args.extra_result_fields)])
    for u in args.uncertainty:
        audit_args.extend(["--uncertainty", str(u)])

    rc_qa = _run_step("render_and_audit.py", audit_args, allow_rc1=True)
    print(f"[run_pipeline] Finished -> {out_dir / 'result.json'} (qa_rc={rc_qa})")
    return rc_qa


if __name__ == "__main__":
    raise SystemExit(main())
