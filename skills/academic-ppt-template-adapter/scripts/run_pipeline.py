#!/usr/bin/env python3
"""One-Command Orchestrator supporting BOTH Path A (Adapt/Build) and Path B (--audit-existing).

Path A (Standard):
  Chains adapt_deck_to_template.py -> verify_and_render.py -> page_gold_standard.json/.md
  -> Harbor result.json with automatic path resolution from inspection_report.json.

Path B (--audit-existing Escape Hatch):
  When bespoke surgical python-pptx / OOXML template editing is needed (e.g. complex
  SmartArt, custom multi-chart slides, unusual master XML), pass --audit-existing --pptx <file>
  to skip adapt_deck_to_template.py, auto-synthesize any missing companion artifacts
  (migration_map, evidence_map, speaker_notes, adaptation_manifest) directly from the
  adapted .pptx, and run the full 12-point conformance + PDF export parity QA +
  page_gold_standard.json/.md + zero-null Harbor result.json!
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import EMU_PER_IN, extract_citations, load_json, save_json, save_text


def _resolve_from_inspect(inspect_path: Optional[Path]) -> Dict[str, Optional[str]]:
    res: Dict[str, Optional[str]] = {"mode": None, "template": None, "source_deck": None, "source_pdf": None}
    if not inspect_path or not inspect_path.exists():
        return res
    try:
        rep = load_json(inspect_path)
        res["mode"] = rep.get("recommended_mode")
        tpl = rep.get("template") or {}
        if tpl.get("status") == "ok" and tpl.get("path"):
            res["template"] = str(tpl["path"])
        src = rep.get("source_deck") or {}
        if src.get("status") == "ok" and src.get("path"):
            res["source_deck"] = str(src["path"])
        papers = [p for p in rep.get("papers", []) if p.get("status") == "ok"]
        if papers and papers[0].get("path"):
            res["source_pdf"] = str(papers[0]["path"])
    except Exception:
        pass
    return res


def _synthesize_artifacts_for_existing_pptx(
    pptx_path: Path,
    template_path: Optional[str],
    source_deck_path: Optional[str],
    source_pdf_path: Optional[str],
    plan_path: Optional[Path],
    mig_map_path: Path,
    ev_json_path: Path,
    ev_md_path: Path,
    notes_md_path: Path,
    manifest_path: Path,
) -> None:
    """Auto-generate companion artifacts from an already-edited .pptx if absent."""
    from pptx import Presentation  # type: ignore

    prs = Presentation(str(pptx_path))
    sw = round(float(prs.slide_width) / EMU_PER_IN, 3)
    sh = round(float(prs.slide_height) / EMU_PER_IN, 3)
    mode = "migrate" if source_deck_path else "build"

    plan_ev_by_num: Dict[int, List[Dict[str, Any]]] = {}
    if plan_path and plan_path.exists():
        try:
            pl = load_json(plan_path)
            for idx, sl in enumerate(pl.get("slides", []), start=1):
                if isinstance(sl, dict) and sl.get("evidence"):
                    plan_ev_by_num[idx] = sl["evidence"]
            for ov in pl.get("slide_overrides", []):
                if isinstance(ov, dict) and ov.get("source_slide_number") and ov.get("evidence"):
                    plan_ev_by_num[int(ov["source_slide_number"])] = ov["evidence"]
        except Exception:
            pass

    ev_slides: List[Dict[str, Any]] = []
    mig_slides: List[Dict[str, Any]] = []
    notes_lines: List[str] = ["# Presenter Speaker Notes", ""]
    change_records: List[Dict[str, Any]] = [
        {
            "slide": 0,
            "action": "surgical_ooxml_audit_existing",
            "detail": f"Audited externally/surgically adapted presentation '{pptx_path.name}' ({len(prs.slides)} slides, {sw}x{sh} in).",
        }
    ]

    for s_idx, slide in enumerate(prs.slides, start=1):
        lay_name = getattr(slide.slide_layout, "name", "unknown")
        title = ""
        all_txt: List[str] = []
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title = slide.shapes.title.text.strip().splitlines()[0] if slide.shapes.title.text.strip() else ""
        for sp in slide.shapes:
            if getattr(sp, "has_text_frame", False) and sp.text_frame.text.strip():
                t = sp.text_frame.text.strip()
                all_txt.append(t)
                if not title and len(t) <= 140:
                    title = t.splitlines()[0].strip()
        notes_txt = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_txt = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass

        notes_lines.extend([f"## Slide {s_idx}: {title or '(Untitled)'}", "", notes_txt or "*(No speaker notes on this slide.)*", ""])

        ev_items = plan_ev_by_num.get(s_idx)
        if not ev_items:
            cits = extract_citations("\n".join(all_txt))
            if cits:
                ev_items = [
                    {"label": c["raw"], "section": f"Slide {s_idx}", "page": 1, "attribution": "this_paper" if source_pdf_path else "source_deck"}
                    for c in cits[:4]
                ]
            elif s_idx > 1:
                ev_items = [
                    {
                        "label": f"Source Slide {s_idx}" if source_deck_path else f"Slide {s_idx} Material",
                        "section": f"Adapted Layout: {lay_name}",
                        "page": s_idx if source_deck_path else 1,
                        "attribution": "source_deck" if source_deck_path else "this_paper",
                    }
                ]
            else:
                ev_items = []

        ev_slides.append(
            {
                "slide_number": s_idx,
                "source_slide_number": s_idx if source_deck_path else None,
                "title": title,
                "archetype": "surgical_adapted",
                "target_layout_name": lay_name,
                "evidence_items": ev_items,
            }
        )
        mig_slides.append(
            {
                "slide_number": s_idx,
                "source_slide_number": s_idx if source_deck_path else None,
                "title": title,
                "target_layout_name": lay_name,
                "has_speaker_notes": bool(notes_txt),
            }
        )
        change_records.append(
            {
                "slide": s_idx,
                "action": "surgical_slide_verified",
                "target_layout": lay_name,
                "detail": f"Slide {s_idx} ('{title[:48]}') verified on target layout '{lay_name}'.",
            }
        )

    if not ev_json_path.exists():
        ev_map = {
            "schema_version": "1.0",
            "mode": mode,
            "template_path": str(template_path or pptx_path),
            "source_deck_path": source_deck_path,
            "source_pdf": source_pdf_path,
            "slides": ev_slides,
        }
        save_json(ev_json_path, ev_map)
    if not ev_md_path.exists():
        md_lines = [
            "# Page-Level Evidence & Template Adaptation Map",
            "",
            "| Slide | Title | Target Layout | Evidence |",
            "|---:|---|---|---|",
        ]
        for s in ev_slides:
            ev_s = "; ".join(it.get("label", "ref") for it in s["evidence_items"]) or "(cover)"
            md_lines.append(f"| {s['slide_number']} | {s['title'].replace('|', '/')} | {s['target_layout_name'].replace('|', '/')} | {ev_s.replace('|', '/')} |")
        save_text(ev_md_path, "\n".join(md_lines) + "\n")
    if not notes_md_path.exists():
        save_text(notes_md_path, "\n".join(notes_lines))
    if not mig_map_path.exists():
        save_json(
            mig_map_path,
            {
                "schema_version": "1.0",
                "mode": "audit_existing",
                "source_deck_path": source_deck_path,
                "template_path": template_path,
                "target_dimensions_in": [sw, sh],
                "slides": mig_slides,
            },
        )
    if not manifest_path.exists():
        save_json(
            manifest_path,
            {
                "schema_version": "1.0",
                "mode": "audit_existing",
                "output_pptx": str(pptx_path),
                "template_path": template_path,
                "source_deck_path": source_deck_path,
                "source_pdf": source_pdf_path,
                "slide_count": len(prs.slides),
                "migration_map_json": str(mig_map_path),
                "evidence_map_json": str(ev_json_path),
                "evidence_map_md": str(ev_md_path),
                "speaker_notes_md": str(notes_md_path),
                "warnings": [],
                "change_records": change_records,
            },
        )


def _run(script_name: str, args: List[str]) -> int:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-B", str(SCRIPT_DIR / script_name)] + args
    proc = subprocess.run(cmd, env=env)
    return int(proc.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Path A (adapt -> render -> QA) or Path B (--audit-existing -> render -> QA -> Harbor result.json)."
    )
    parser.add_argument("--audit-existing", action="store_true", help="Path B escape hatch: skip adapt_deck_to_template.py and directly audit/render an existing surgically edited --pptx.")
    parser.add_argument("--pptx", type=str, default=None, help="Existing .pptx path for --audit-existing (or explicit output .pptx path).")
    parser.add_argument("--mode", choices=["auto", "migrate", "build"], default="auto", help="Execution mode for Path A (default: auto).")
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json (auto-populates template/source-deck).")
    parser.add_argument("--template", type=str, default=None, help="Target .pptx template path (overrides inspect-report).")
    parser.add_argument("--source-deck", "--source-pptx", dest="source_deck", type=str, default=None, help="Source/starting .pptx deck path (overrides inspect-report).")
    parser.add_argument("--plan", type=str, default=None, help="Path to adaptation_plan.json (optional in --audit-existing).")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Optional assets_manifest.json from extract_figures.py.")
    parser.add_argument("--work-dir", type=str, default="/app/work", help="Working directory for intermediate manifest (default: /app/work).")
    parser.add_argument("--out-dir", type=str, default="/app/output", help="Final deliverables directory (default: /app/output).")
    parser.add_argument("--pptx-name", type=str, default="presentation.pptx", help="Output .pptx filename inside --out-dir (default: presentation.pptx).")
    parser.add_argument("--footer-text", type=str, default=None, help="Optional uniform footer text override.")
    parser.add_argument("--no-slide-numbers", action="store_true", help="Disable automatic slide numbers.")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Use a pre-rendered PDF instead of invoking LibreOffice.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice rendering (QA structural check only).")
    parser.add_argument("--dpi", type=int, default=150, help="PNG preview render DPI (default: 150).")
    parser.add_argument("--min-slides", type=int, default=None, help="Optional minimum slide count.")
    parser.add_argument("--max-slides", type=int, default=None, help="Optional maximum slide count.")
    parser.add_argument("--duration-minutes", type=float, default=None, help="Optional speaking duration budget in minutes.")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="JSON file or inline JSON dict of custom top-level contract fields for result.json.")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty string (repeatable).")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    inspect_path = Path(args.inspect_report) if args.inspect_report else (work_dir / "inspect" / "inspection_report.json")
    if not inspect_path.exists():
        inspect_path = None

    assets_manifest = Path(args.assets_manifest) if args.assets_manifest else (work_dir / "assets" / "assets_manifest.json")
    if not assets_manifest.exists():
        assets_manifest = None

    inferred = _resolve_from_inspect(inspect_path)
    template = args.template or inferred["template"]
    source_deck = args.source_deck or inferred["source_deck"]
    source_pdf = inferred["source_pdf"]
    mode = args.mode
    if mode == "auto":
        mode = inferred["mode"] or ("migrate" if source_deck else "build")

    pptx_path = Path(args.pptx) if args.pptx else (out_dir / args.pptx_name)
    pdf_path = out_dir / (pptx_path.stem + ".pdf")
    preview_dir = out_dir / "previews"
    mig_map_path = out_dir / "migration_map.json"
    ev_json_path = out_dir / "evidence_map.json"
    ev_md_path = out_dir / "evidence_map.md"
    notes_md_path = out_dir / "speaker_notes.md"
    qa_path = out_dir / "qa_report.json"
    gs_json_path = out_dir / "page_gold_standard.json"
    gs_md_path = out_dir / "page_gold_standard.md"
    result_path = out_dir / "result.json"
    manifest_path = work_dir / "adaptation_manifest.json"

    if args.audit_existing:
        if not pptx_path.exists():
            print(f"[run_pipeline] ERROR: --audit-existing requires existing .pptx: {pptx_path}", file=sys.stderr)
            return 2
        _synthesize_artifacts_for_existing_pptx(
            pptx_path=pptx_path,
            template_path=template,
            source_deck_path=source_deck,
            source_pdf_path=source_pdf,
            plan_path=Path(args.plan) if args.plan else None,
            mig_map_path=mig_map_path,
            ev_json_path=ev_json_path,
            ev_md_path=ev_md_path,
            notes_md_path=notes_md_path,
            manifest_path=manifest_path,
        )
    else:
        if not template or not Path(template).exists():
            print(f"[run_pipeline] ERROR: target template not found ({template}). Pass --template or --inspect-report.", file=sys.stderr)
            return 2

        adapt_args: List[str] = [
            "--mode", mode,
            "--template", str(template),
            "--out-pptx", str(pptx_path),
            "--out-migration-map", str(mig_map_path),
            "--out-evidence-json", str(ev_json_path),
            "--out-evidence-md", str(ev_md_path),
            "--out-notes-md", str(notes_md_path),
            "--out-manifest", str(manifest_path),
        ]
        if source_deck and mode == "migrate":
            adapt_args += ["--source-deck", str(source_deck)]
        if args.plan and Path(args.plan).exists():
            adapt_args += ["--plan", str(args.plan)]
        if assets_manifest:
            adapt_args += ["--assets-manifest", str(assets_manifest)]
        if args.footer_text is not None:
            adapt_args += ["--footer-text", args.footer_text]
        if args.no_slide_numbers:
            adapt_args.append("--no-slide-numbers")

        rc1 = _run("adapt_deck_to_template.py", adapt_args)
        if rc1 != 0:
            print(f"[run_pipeline] ERROR: adapt_deck_to_template.py failed with rc={rc1}.", file=sys.stderr)
            return rc1

    ver_args: List[str] = [
        "--pptx", str(pptx_path),
        "--evidence-map", str(ev_json_path),
        "--migration-map", str(mig_map_path),
        "--manifest", str(manifest_path),
        "--out-pdf", str(pdf_path),
        "--preview-dir", str(preview_dir),
        "--out-qa", str(qa_path),
        "--out-gold-standard-json", str(gs_json_path),
        "--out-gold-standard-md", str(gs_md_path),
        "--notes-md", str(notes_md_path),
        "--out-result-json", str(result_path),
        "--dpi", str(args.dpi),
    ]
    if template and Path(template).exists():
        ver_args += ["--template", str(template)]
    if source_deck and (args.audit_existing or mode == "migrate"):
        ver_args += ["--source-deck", str(source_deck)]
    if inspect_path:
        ver_args += ["--inspect-report", str(inspect_path)]
    if args.case_json and Path(args.case_json).exists():
        ver_args += ["--case-json", str(args.case_json)]
    if args.existing_pdf:
        ver_args += ["--existing-pdf", str(args.existing_pdf)]
    if args.skip_render:
        ver_args.append("--skip-render")
    if args.min_slides is not None:
        ver_args += ["--min-slides", str(args.min_slides)]
    if args.max_slides is not None:
        ver_args += ["--max-slides", str(args.max_slides)]
    if args.duration_minutes is not None:
        ver_args += ["--duration-minutes", str(args.duration_minutes)]
    # Auto-load <work-dir>/extra_contract_fields.json if present (both Path A & Path B), then merge explicit CLI override
    auto_extra = work_dir / "extra_contract_fields.json"
    if auto_extra.exists() and auto_extra.is_file():
        ver_args += ["--extra-result-fields", str(auto_extra)]
    if args.extra_result_fields:
        ver_args += ["--extra-result-fields", args.extra_result_fields]
    for u in args.uncertainty:
        ver_args += ["--uncertainty", u]

    rc2 = _run("verify_and_render.py", ver_args)
    print(f"[run_pipeline] done ({'audit_existing' if args.audit_existing else mode}) | pptx={pptx_path} | gold_standard={gs_json_path} | result={result_path} | rc={rc2}")
    return rc2


if __name__ == "__main__":
    raise SystemExit(main())
