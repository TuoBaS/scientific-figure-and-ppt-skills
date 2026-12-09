#!/usr/bin/env python3
"""One-command Harbor pipeline runner: build PPTX + evidence map + gold standard + render + QA + result.json.

Auto-discovers inspection_report.json, assets_manifest.json, template/starting_deck,
constraints, and optional extra_contract_fields.json so the calling Agent completes
build -> render -> verify -> result assembly in a single command.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import load_json


def _pick_existing(candidates: List[Optional[str | Path]]) -> Optional[Path]:
    for c in candidates:
        if not c:
            continue
        p = Path(c)
        if p.exists():
            return p
    return None


def _run_step(script_name: str, args: List[str]) -> int:
    cmd = [sys.executable, str(SCRIPT_DIR / script_name)] + args
    proc = subprocess.run(cmd, check=False)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run full build -> page gold standard -> render -> QA -> result.json pipeline in one command."
    )
    parser.add_argument("--plan", type=str, required=True, help="Path to deck_plan.json.")
    parser.add_argument("--case-json", type=str, default=None, help="Path to Harbor /input/case.json.")
    parser.add_argument("--input-dir", type=str, default=None, help="Optional input dir (/input) for auto-discovery.")
    parser.add_argument("--work-dir", type=str, default="/app/work", help="Working dir containing inspect/ & assets/.")
    parser.add_argument("--out-dir", type=str, required=True, help="Final output directory (e.g. /app/output).")
    parser.add_argument("--template", type=str, default=None, help="Explicit .pptx template path override.")
    parser.add_argument("--starting-deck", type=str, default=None, help="Explicit starting .pptx deck path override.")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Explicit assets_manifest.json override.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Explicit inspection_report.json override.")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="Optional custom output_contract overrides JSON.")
    parser.add_argument("--pptx-name", type=str, default="presentation.pptx", help="Output PPTX filename inside --out-dir.")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Optional pre-rendered PDF override.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice rendering (QA structural checks still run).")
    parser.add_argument("--dpi", type=int, default=150, help="Preview PNG render DPI (default: 150).")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty note (repeatable).")
    args = parser.parse_args()

    plan_path = Path(args.plan)
    if not plan_path.exists():
        print(f"[run_pipeline] ERROR: deck_plan.json not found: {plan_path}", file=sys.stderr)
        return 2

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = load_json(plan_path)
    case_path = _pick_existing([args.case_json, Path(args.input_dir) / "case.json" if args.input_dir else None])
    case_data: Dict[str, Any] = load_json(case_path) if case_path else {}

    inspect_path = _pick_existing(
        [
            args.inspect_report,
            work_dir / "inspect" / "inspection_report.json",
            work_dir / "inspection_report.json",
        ]
    )
    inspect_data: Dict[str, Any] = load_json(inspect_path) if inspect_path else {}

    assets_manifest_path = _pick_existing(
        [
            args.assets_manifest,
            work_dir / "assets" / "assets_manifest.json",
            work_dir / "assets_manifest.json",
        ]
    )
    extra_fields_path = _pick_existing(
        [
            args.extra_result_fields,
            work_dir / "extra_contract_fields.json",
        ]
    )

    # Auto-resolve template & starting_deck
    tpl_path = _pick_existing(
        [
            args.template,
            plan.get("template_path"),
            (inspect_data.get("template") or {}).get("path"),
        ]
    )
    start_path = _pick_existing(
        [
            args.starting_deck,
            plan.get("starting_deck_path"),
            (inspect_data.get("starting_deck") or {}).get("path"),
        ]
    )

    if args.input_dir and not tpl_path and not start_path:
        inp = Path(args.input_dir)
        if inp.exists():
            pptxs = sorted(inp.rglob("*.pptx"))
            for p in pptxs:
                low = p.name.lower()
                if any(k in low for k in ("template", "master", "theme", "模板")):
                    tpl_path = tpl_path or p
                elif any(k in low for k in ("draft", "start", "deck", "slide", "原稿", "初稿")):
                    start_path = start_path or p
            if not tpl_path and pptxs and str(plan.get("mode", "create")).lower() != "edit":
                tpl_path = pptxs[0]

    out_pptx = out_dir / args.pptx_name
    out_pdf = out_pptx.with_suffix(".pdf")
    preview_dir = out_dir / "previews"
    out_ev_json = out_dir / "evidence_map.json"
    out_ev_md = out_dir / "evidence_map.md"
    out_gold_json = out_dir / "page_gold_standard.json"
    out_gold_md = out_dir / "page_gold_standard.md"
    out_notes_md = out_dir / "speaker_notes.md"
    out_manifest = work_dir / "build_manifest.json"
    out_qa = out_dir / "qa_report.json"
    out_result = out_dir / "result.json"

    # Step 1: Build editable PPTX + evidence map + speaker notes
    build_args = [
        "--plan", str(plan_path),
        "--out-pptx", str(out_pptx),
        "--out-evidence-json", str(out_ev_json),
        "--out-evidence-md", str(out_ev_md),
        "--out-notes-md", str(out_notes_md),
        "--out-manifest", str(out_manifest),
    ]
    if tpl_path:
        build_args += ["--template", str(tpl_path)]
    if start_path:
        build_args += ["--starting-deck", str(start_path)]
    if assets_manifest_path:
        build_args += ["--assets-manifest", str(assets_manifest_path)]

    rc_build = _run_step("build_academic_deck.py", build_args)
    if rc_build != 0:
        print(f"[run_pipeline] ERROR: build_academic_deck.py exited {rc_build}", file=sys.stderr)
        return rc_build

    # Step 2: Render previews + 10-point QA + page gold standard + result.json
    cons = plan.get("constraints") or {}
    min_sl = cons.get("min_slides") or case_data.get("min_slides")
    max_sl = cons.get("max_slides") or case_data.get("max_slides")
    dur = plan.get("duration_minutes") or case_data.get("duration_minutes")

    audit_args = [
        "--pptx", str(out_pptx),
        "--evidence-map", str(out_ev_json),
        "--build-manifest", str(out_manifest),
        "--out-pdf", str(out_pdf),
        "--preview-dir", str(preview_dir),
        "--out-qa", str(out_qa),
        "--out-gold-json", str(out_gold_json),
        "--out-gold-md", str(out_gold_md),
        "--notes-md", str(out_notes_md),
        "--out-result-json", str(out_result),
        "--dpi", str(args.dpi),
    ]
    if inspect_path:
        audit_args += ["--inspect-report", str(inspect_path)]
    if tpl_path:
        audit_args += ["--template", str(tpl_path)]
    if case_path:
        audit_args += ["--case-json", str(case_path)]
    if extra_fields_path:
        audit_args += ["--extra-result-fields", str(extra_fields_path)]
    if args.existing_pdf:
        audit_args += ["--existing-pdf", args.existing_pdf]
    if args.skip_render:
        audit_args.append("--skip-render")
    if min_sl is not None:
        audit_args += ["--min-slides", str(int(min_sl))]
    if max_sl is not None:
        audit_args += ["--max-slides", str(int(max_sl))]
    if dur is not None:
        audit_args += ["--duration-minutes", str(float(dur))]
    for u in args.uncertainty:
        audit_args += ["--uncertainty", u]

    rc_audit = _run_step("render_and_audit.py", audit_args)
    print(f"[run_pipeline] Done -> {out_result} (exit={rc_audit})")
    return rc_audit


if __name__ == "__main__":
    raise SystemExit(main())
