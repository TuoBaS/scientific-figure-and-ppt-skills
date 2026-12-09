#!/usr/bin/env python3
"""One-command end-to-end pipeline for biological-mechanism-pathway.

Chains:
  1. validate_pathway.py     (biological, compartment, polarity & provenance gate)
  2. build_pathway_svg.py    (layered editable SVG + evidence_map + pathway_gold_standard + diff)
  3. render_and_audit.py     (6-tier PDF/PNG render + SVG DOM & Pillow QA + result.json)
  4. self_check.py           (standalone deliverable & zero-null output_contract verification)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent


def _run(cmd: list[str]) -> int:
    res = subprocess.run(cmd, check=False)
    return res.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="Run full biological-mechanism-pathway pipeline in one command.")
    ap.add_argument("--spec", required=True, help="Path to pathway_spec.json")
    ap.add_argument("--work-dir", required=True, help="Scratch working directory (/app/work)")
    ap.add_argument("--out-dir", required=True, help="Final deliverable output directory (/app/output)")
    ap.add_argument("--case-json", help="Optional path to /input/case.json")
    ap.add_argument("--corpus", help="Optional path to combined_source_corpus.txt (auto-detected under work-dir/inspect if omitted)")
    ap.add_argument("--svg-name", default="pathway_diagram.svg", help="Output SVG filename")
    ap.add_argument("--starting-svg", help="Optional existing .svg path override for edit mode")
    ap.add_argument("--extra-result-fields", help="Optional JSON string or path for custom output_contract keys")
    ap.add_argument("--scale", type=float, default=2.0, help="PNG render scale factor (default 2.0)")
    ap.add_argument("--simulate-no-renderer", action="store_true", help="Force renderer_unavailable fallback (for testing)")
    args = ap.parse_args()

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    py = [sys.executable, "-B"]
    corpus = args.corpus
    if not corpus:
        auto_corpus = work_dir / "inspect" / "combined_source_corpus.txt"
        if auto_corpus.exists():
            corpus = str(auto_corpus)

    norm_spec = work_dir / "normalized_pathway_spec.json"
    val_rep = work_dir / "validation_report.json"

    # Step 1: Validate
    cmd_val = py + [
        str(SCRIPT_DIR / "validate_pathway.py"),
        "--spec", str(args.spec),
        "--out", str(val_rep),
        "--write-normalized", str(norm_spec),
    ]
    if corpus:
        cmd_val.extend(["--corpus", str(corpus)])
    rc_val = _run(cmd_val)
    spec_to_use = norm_spec if norm_spec.exists() else Path(args.spec)

    # Step 2: Build / Edit SVG + Evidence Map + Gold Standard (even if validation found blockers, save honest partial checkpoint!)
    cmd_build = py + [
        str(SCRIPT_DIR / "build_pathway_svg.py"),
        "--spec", str(spec_to_use),
        "--out-dir", str(out_dir),
        "--svg-name", args.svg_name,
    ]
    if args.starting_svg:
        cmd_build.extend(["--starting-svg", str(args.starting_svg)])
    rc_build = _run(cmd_build)
    if rc_build != 0:
        print(f"[PIPELINE_FAIL] build_pathway_svg.py exited with code {rc_build}")
        return rc_build

    # Step 3: Render PDF/PNG + DOM & Visual QA + result.json
    svg_path = out_dir / args.svg_name
    cmd_render = py + [
        str(SCRIPT_DIR / "render_and_audit.py"),
        "--spec", str(spec_to_use),
        "--svg", str(svg_path),
        "--out-dir", str(out_dir),
        "--validation-report", str(val_rep),
        "--build-manifest", str(out_dir / "build_manifest.json"),
        "--scale", str(args.scale),
    ]
    if args.case_json:
        cmd_render.extend(["--case-json", str(args.case_json)])
    if args.extra_result_fields:
        cmd_render.extend(["--extra-result-fields", str(args.extra_result_fields)])
    if args.simulate_no_renderer:
        cmd_render.append("--simulate-no-renderer")
    rc_render = _run(cmd_render)

    # Step 4: Standalone Self-Check
    cmd_check = py + [
        str(SCRIPT_DIR / "self_check.py"),
        "--out-dir", str(out_dir),
        "--out", str(work_dir / "self_check_report.json"),
    ]
    if args.case_json:
        cmd_check.extend(["--case-json", str(args.case_json)])
    rc_check = _run(cmd_check)

    if rc_val != 0 or rc_render != 0 or rc_check != 0:
        print(f"[PIPELINE_ATTENTION] rc_val={rc_val} rc_render={rc_render} rc_check={rc_check}; inspect {out_dir / 'qa_report.json'}")
        return 2
    print(f"[PIPELINE_OK] All deliverables verified under {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
