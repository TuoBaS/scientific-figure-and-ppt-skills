#!/usr/bin/env python3
"""One-Command Orchestrator: Adapt/Build -> Render PDF/PNG -> 12-Point QA -> Gold Standard -> Harbor result.json.

Minimizes Agent tool turns by chaining adapt_deck_to_template.py and verify_and_render.py
with automatic path resolution from inspection_report.json and /input/case.json.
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

from common_utils import load_json


def _resolve_from_inspect(inspect_path: Optional[Path]) -> Dict[str, Optional[str]]:
    res: Dict[str, Optional[str]] = {"mode": None, "template": None, "source_deck": None}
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
    except Exception:
        pass
    return res


def _run(script_name: str, args: List[str]) -> int:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-B", str(SCRIPT_DIR / script_name)] + args
    proc = subprocess.run(cmd, env=env)
    return int(proc.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run end-to-end template adaptation, PDF/PNG rendering, 12-point QA, page gold standard & Harbor result.json."
    )
    parser.add_argument("--mode", choices=["auto", "migrate", "build"], default="auto", help="Execution mode (default: auto).")
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json (auto-populates template/source-deck).")
    parser.add_argument("--template", type=str, default=None, help="Target .pptx template path (overrides inspect-report).")
    parser.add_argument("--source-deck", type=str, default=None, help="Source/starting .pptx deck path (overrides inspect-report).")
    parser.add_argument("--plan", type=str, default=None, help="Path to adaptation_plan.json (or draft_adaptation_plan.json).")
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

    # Auto-locate inspection_report.json and assets_manifest.json inside work_dir if omitted
    inspect_path = Path(args.inspect_report) if args.inspect_report else (work_dir / "inspect" / "inspection_report.json")
    if not inspect_path.exists():
        inspect_path = None

    assets_manifest = Path(args.assets_manifest) if args.assets_manifest else (work_dir / "assets" / "assets_manifest.json")
    if not assets_manifest.exists():
        assets_manifest = None

    inferred = _resolve_from_inspect(inspect_path)
    template = args.template or inferred["template"]
    source_deck = args.source_deck or inferred["source_deck"]
    mode = args.mode
    if mode == "auto":
        mode = inferred["mode"] or ("migrate" if source_deck else "build")

    if not template or not Path(template).exists():
        print(f"[run_pipeline] ERROR: target template not found ({template}). Pass --template or --inspect-report.", file=sys.stderr)
        return 2

    pptx_path = out_dir / args.pptx_name
    pdf_path = out_dir / (Path(args.pptx_name).stem + ".pdf")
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

    # Step 1: Adapt / Build PPTX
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

    # Step 2: Render + 12-Point QA + Gold Standard + Harbor result.json
    ver_args: List[str] = [
        "--pptx", str(pptx_path),
        "--template", str(template),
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
    if source_deck and mode == "migrate":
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
    if args.extra_result_fields:
        ver_args += ["--extra-result-fields", args.extra_result_fields]
    for u in args.uncertainty:
        ver_args += ["--uncertainty", u]

    rc2 = _run("verify_and_render.py", ver_args)
    print(f"[run_pipeline] done | pptx={pptx_path} | gold_standard={gs_json_path} | result={result_path} | rc={rc2}")
    return rc2


if __name__ == "__main__":
    raise SystemExit(main())
