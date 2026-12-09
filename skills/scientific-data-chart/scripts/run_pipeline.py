#!/usr/bin/env python3
"""One-command end-to-end Harbor pipeline: normalize -> render/edit -> 6-checkpoint QA -> gold standard -> result.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit_and_package import assemble_result_json, audit_figure_outputs, generate_gold_standard_reports
from chart_engine import render_chart_figure
from common_io import load_json, normalize_figure_spec
from diagram_engine import render_diagram_figure
from edit_engine import render_edit_figure


def _parse_extra_fields(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    s = raw.strip()
    if s.startswith("@"):
        return load_json(Path(s[1:]))
    if Path(s).exists() and Path(s).is_file():
        return load_json(Path(s))
    return json.loads(s)


def run_pipeline(
    spec_path: Path,
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    raw_spec = load_json(spec_path)
    spec = normalize_figure_spec(raw_spec)
    mode = spec["mode"]

    if mode == "chart":
        render_res = render_chart_figure(spec, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    elif mode == "diagram":
        render_res = render_diagram_figure(spec, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    elif mode == "edit":
        render_res = render_edit_figure(spec, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    else:
        raise ValueError(f"Unsupported mode: '{mode}'")

    qa_report = audit_figure_outputs(spec, render_res, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    gold_paths = generate_gold_standard_reports(spec, render_res, qa_report, output_dir=output_dir)
    result_doc, contract_gaps = assemble_result_json(
        spec=spec,
        render_result=render_res,
        qa_report=qa_report,
        gold_paths=gold_paths,
        input_dir=input_dir,
        output_dir=output_dir,
        extra_fields=extra_fields,
    )
    return {
        "spec": spec,
        "render": render_res,
        "qa": qa_report,
        "gold": gold_paths,
        "result": result_doc,
        "contract_gaps": contract_gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run end-to-end scientific figure generation/editing and QA pipeline.")
    parser.add_argument("--spec", required=True, help="Path to figure_spec.json.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json and source materials.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory.")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory for deliverables and result.json.")
    parser.add_argument("--extra-result-fields", default=None, help="JSON object string or @path.json of extra output_contract fields.")
    args = parser.parse_args()

    extra = _parse_extra_fields(args.extra_result_fields)
    out = run_pipeline(
        spec_path=Path(args.spec),
        input_dir=Path(args.input_dir),
        work_dir=Path(args.work_dir),
        output_dir=Path(args.output_dir),
        extra_fields=extra,
    )

    qa = out["qa"]
    res = out["result"]
    gaps = out["contract_gaps"]

    print(f"[PIPELINE_{'PASS' if qa['passed'] else 'PARTIAL'}] case_id={res['case_id']} mode={res['mode']} status={res['status']}")
    print(f"  checkpoints={qa['checkpoints']}")
    print(f"  verified_elements={qa['verified_data_elements']}/{qa['total_mapped_elements']} svg_texts={qa['svg_forensics'].get('text_count')} png={qa['png_visual'].get('width_px')}x{qa['png_visual'].get('height_px')}@{qa['png_visual'].get('dpi')}dpi")
    print(f"  svg -> {out['render']['exports'].get('svg')}")
    print(f"  pdf -> {out['render']['exports'].get('pdf')}")
    print(f"  png -> {out['render']['exports'].get('png')}")
    print(f"  gold_md -> {out['gold']['md']}")
    print(f"  result_json -> {Path(args.output_dir) / 'result.json'}")
    for b in qa["hard_blockers"]:
        print(f"  [HARD_BLOCKER:{b['code']}] {b['message']}")
    for w in qa["warnings"]:
        print(f"  [ADVISORY:{w.get('code','WARN')}] {w.get('message','')}")
    if gaps:
        print(f"[CONTRACT_GAP] Unmapped output_contract field(s): {gaps} — pass --extra-result-fields to populate exact values.")

    # Exit 0 whenever hard_blocker_count == 0 (advisory warnings never fail exit code)
    return 0 if qa["hard_blocker_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
