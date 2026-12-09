#!/usr/bin/env python3
"""One-Command Academic PPT Pipeline Orchestrator (academic-ppt-studio).

Chains in a single call (slashing agent turns on Harbor DeepSeek Harness):
  1. Auto-discovers template / starting_deck / constraints from inspection_report.json & case.json
  2. Auto-snapshots v0_baseline before first edit in 'edit' mode
  3. Runs deck_engine.py -> editable .pptx, evidence_map.json/.md, page_gold_standard.json/.md,
     speaker_notes.md, change_records.json, build_manifest.json
  4. Runs version_diff.py snapshot (+ slide-by-slide diff -> deck_diff.json/.md if baseline/prior exists)
  5. Runs render_and_audit.py -> exported .pdf, previews/slide_*.png, qa_report.json, result.json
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


def _run_step(script_name: str, args: List[str], allow_rc1: bool = False) -> int:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-B", str(SCRIPT_DIR / script_name)] + args
    proc = subprocess.run(cmd, env=env)
    if proc.returncode != 0 and not (allow_rc1 and proc.returncode == 1):
        print(f"[run_pipeline] Step {script_name} failed with exit code {proc.returncode}", file=sys.stderr)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One-command orchestrator: build/edit PPTX -> page gold standard -> snapshot/diff -> render & QA -> result.json."
    )
    parser.add_argument("--plan", type=str, required=True, help="Path to deck_plan.json (create or edit mode).")
    parser.add_argument("--work-dir", type=str, default="/app/work", help="Working directory (default: /app/work).")
    parser.add_argument("--out-dir", type=str, default="/app/output", help="Deliverables directory (default: /app/output).")
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json (auto-checked if present).")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json (default: <work-dir>/inspect/inspection_report.json).")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Path to assets_manifest.json (default: <work-dir>/assets/assets_manifest.json).")
    parser.add_argument("--data-manifest", type=str, default=None, help="Path to data_manifest.json (default: <work-dir>/assets/data_manifest.json).")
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

    plan_path = Path(args.plan)
    if not plan_path.exists():
        print(f"[run_pipeline] ERROR: Plan not found: {plan_path}", file=sys.stderr)
        return 2
    plan = load_json(plan_path)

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

    mode = str(plan.get("mode") or ("edit" if starting_deck_path else "create")).lower()
    version_store = work_dir / "versions"
    version_hist_out = out_dir / "version_history.json"

    # 1. Auto-snapshot v0_baseline in edit mode if not yet snapshotted
    baseline_vid: Optional[str] = None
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

    # 2. Build / surgically edit deck + emit evidence_map & page_gold_standard
    out_pptx = out_dir / args.pptx_name
    out_ev_json = out_dir / "evidence_map.json"
    out_ev_md = out_dir / "evidence_map.md"
    out_gold_json = out_dir / "page_gold_standard.json"
    out_gold_md = out_dir / "page_gold_standard.md"
    out_notes_md = out_dir / "speaker_notes.md"
    out_manifest = work_dir / "build_manifest.json"
    out_changes = out_dir / "change_records.json"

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

    # 3. Snapshot current output version & compute diff if baseline exists
    vid = args.version_id or f"v{args.round}_{'revised' if mode == 'edit' else 'draft'}"
    rationale = args.rationale or f"Round {args.round} ({mode}) academic presentation delivery"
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
        rc_diff = _run_step(
            "version_diff.py",
            [
                "diff",
                "--store", str(version_store),
                "--from-version", baseline_vid,
                "--to-version", vid,
                "--build-manifest", str(out_manifest),
                "--out-json", str(out_diff_json),
                "--out-md", str(out_diff_md),
            ],
        )
        have_diff = rc_diff == 0 and out_diff_json.exists()

    # 4. Render PDF/PNG previews, run 12-point QA audit, and emit result.json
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
    if args.extra_result_fields:
        audit_args.extend(["--extra-result-fields", str(args.extra_result_fields)])
    for u in args.uncertainty:
        audit_args.extend(["--uncertainty", str(u)])

    rc_qa = _run_step("render_and_audit.py", audit_args, allow_rc1=True)
    print(f"[run_pipeline] Finished -> {out_dir / 'result.json'} (qa_rc={rc_qa})")
    return rc_qa


if __name__ == "__main__":
    raise SystemExit(main())
