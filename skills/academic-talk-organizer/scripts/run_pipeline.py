#!/usr/bin/env python3
"""One-command pipeline orchestrator for academic-talk-organizer.

Chains:
  1. plan_and_validate_talk.py (pre-build pacing, audience, triage, Q&A & grounding gate)
  2. build_talk_deliverables.py (editable .pptx + evidence_map + page_gold_standard + talk_organization + speaker_script + qa_prep)
  3. render_and_audit.py (isolated LibreOffice PDF/PNG + 12-point QA + Harbor result.json)
  4. self_check.py (final deliverable & output_contract verification)

Auto-discovers inspection_report.json, assets_manifest.json, template/starting_deck, and case.json
when omitted so Agent workflows run cleanly in a single tool call.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import load_json, save_json


def _run_step(script: str, args: List[str]) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT_DIR / script)] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="1-command academic talk build, render, 12-pt QA, gold-standard & result.json pipeline (Modes A, B & C).")
    ap.add_argument("--plan", "--spec", dest="plan", type=str, default=None, help="Path to talk_plan.json (auto-discovered from work-dir in --audit-existing mode)")
    ap.add_argument("--work-dir", type=str, default="/app/work", help="Working directory containing inspect/, assets/, and Mode B/C TalkPlanRecorder JSONs")
    ap.add_argument("--out-dir", type=str, default="/app/output", help="Final output directory for deliverables and result.json")
    ap.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json (auto-checked if omitted)")
    ap.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json (auto-discovered under work-dir/inspect)")
    ap.add_argument("--assets-manifest", type=str, default=None, help="Path to assets_manifest.json (auto-discovered under work-dir/assets)")
    ap.add_argument("--template", type=str, default=None, help="Optional template .pptx/.potx (auto-discovered from inspection_report.json)")
    ap.add_argument("--starting-deck", "--starting-pptx", dest="starting_deck", type=str, default=None, help="Optional starting_deck.pptx (auto-discovered from inspection_report.json)")
    ap.add_argument("--change-records", type=str, default=None, help="Optional Mode C change_records.json (auto-discovered from work-dir/change_records.json)")
    ap.add_argument("--pptx-name", type=str, default="presentation.pptx", help="Filename for output .pptx under out-dir")
    ap.add_argument("--no-pptx", action="store_true", help="Skip .pptx creation (structured deliverables only)")
    ap.add_argument("--audit-existing", type=str, default=None, help="Mode B/C: audit/render/package an already-built or surgically edited .pptx without overwriting it")
    ap.add_argument("--existing-pdf", type=str, default=None, help="Optional pre-rendered PDF path")
    ap.add_argument("--extra-result-fields", type=str, default=None, help="Optional JSON path or inline JSON object to merge into result.json")
    args = ap.parse_args()

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Resolve --plan/--spec (auto-discover TalkPlanRecorder outputs in Mode B/C --audit-existing)
    plan_path: Optional[str] = args.plan
    if not plan_path:
        cand_plan = work_dir / "talk_plan.json"
        if cand_plan.exists():
            plan_path = str(cand_plan)
        elif args.audit_existing:
            # Synthesize a valid talk_plan from TalkPlanRecorder split JSONs if talk_plan.json wasn't written directly
            ev_p = work_dir / "page_evidence_map.json"
            tr_p = work_dir / "content_triage.json"
            qa_p = work_dir / "qa_defense_pack.json"
            synth: Dict[str, Any] = {
                "schema_version": "2.0",
                "case_id": "academic_talk_case",
                "mode": "edit" if args.starting_deck else "create",
                "slides": (load_json(ev_p).get("slides") if ev_p.exists() else []) or [],
                "triage_log": (load_json(tr_p).get("triage_log") if tr_p.exists() else []) or [],
                "qa_preparation": (load_json(qa_p).get("qa_preparation") if qa_p.exists() else []) or [],
            }
            if ev_p.exists() and load_json(ev_p).get("case_id"):
                synth["case_id"] = load_json(ev_p)["case_id"]
            synth_p = work_dir / "_synthesized_talk_plan.json"
            save_json(synth_p, synth)
            plan_path = str(synth_p)
        else:
            ap.error("--plan/--spec is required unless --audit-existing finds work-dir/talk_plan.json.")

    change_records_path = args.change_records
    if not change_records_path and (work_dir / "change_records.json").exists():
        change_records_path = str(work_dir / "change_records.json")

    # Auto-discover standard paths
    inspect_path = Path(args.inspect_report) if args.inspect_report else (work_dir / "inspect" / "inspection_report.json")
    if not inspect_path.exists():
        inspect_path = None  # type: ignore

    assets_path = Path(args.assets_manifest) if args.assets_manifest else (work_dir / "assets" / "assets_manifest.json")
    if not assets_path.exists():
        assets_path = None  # type: ignore

    case_path = Path(args.case_json) if args.case_json else (Path("/input/case.json") if Path("/input/case.json").exists() else None)
    if case_path and not case_path.exists():
        case_path = None

    template_path = args.template
    starting_deck_path = args.starting_deck
    if inspect_path and inspect_path.exists():
        insp = load_json(inspect_path)
        if not template_path and isinstance(insp.get("template"), dict) and insp["template"].get("status") == "ok":
            template_path = insp["template"].get("path")
        if not starting_deck_path and isinstance(insp.get("starting_deck"), dict) and insp["starting_deck"].get("status") == "ok":
            starting_deck_path = insp["starting_deck"].get("path")

    # Standard deliverable paths (Path B --audit-existing preserves a bespoke pre-built .pptx!)
    audit_existing_path = str(Path(args.audit_existing)) if args.audit_existing else None
    skip_pptx_build = bool(args.no_pptx or audit_existing_path)
    pptx_path = audit_existing_path if audit_existing_path else (None if args.no_pptx else str(out_dir / args.pptx_name))
    pdf_stem = Path(pptx_path).stem if pptx_path else Path(args.pptx_name).stem
    pdf_path = str(out_dir / f"{pdf_stem}.pdf")
    preview_dir = str(out_dir / "previews")
    ev_json = str(out_dir / "evidence_map.json")
    ev_md = str(out_dir / "evidence_map.md")
    gold_json = str(out_dir / "page_gold_standard.json")
    gold_md = str(out_dir / "page_gold_standard.md")
    org_md = str(out_dir / "talk_organization.md")
    triage_md = str(out_dir / "cut_keep_rationale.md")
    script_md = str(out_dir / "speaker_script.md")
    qa_md = str(out_dir / "qa_prep.md")
    qa_json = str(out_dir / "qa_report.json")
    result_json = str(out_dir / "result.json")
    plan_val_json = str(work_dir / "plan_validation.json")
    build_manifest_json = str(work_dir / "build_manifest.json")

    # 1. Pre-build validation
    v_args = ["--plan", str(plan_path), "--out-json", plan_val_json]
    if inspect_path:
        v_args.extend(["--inspect-report", str(inspect_path)])
    if assets_path:
        v_args.extend(["--assets-manifest", str(assets_path)])
    p_val = _run_step("plan_and_validate_talk.py", v_args)
    if p_val.returncode != 0:
        print(p_val.stderr or p_val.stdout, file=sys.stderr)
        return p_val.returncode

    # 2. Build all deliverables (PPTX unless --no-pptx/--audit-existing + evidence_map + page_evidence_map + content_triage + qa_defense_pack + page_gold_standard + org + triage + script + qa_prep)
    b_args = [
        "--plan", str(plan_path),
        "--out-evidence-json", ev_json,
        "--out-evidence-md", ev_md,
        "--out-gold-json", gold_json,
        "--out-gold-md", gold_md,
        "--out-org-md", org_md,
        "--out-triage-md", triage_md,
        "--out-script-md", script_md,
        "--out-qa-md", qa_md,
        "--out-manifest", build_manifest_json,
    ]
    if skip_pptx_build:
        b_args.append("--no-pptx")
    elif pptx_path:
        b_args.extend(["--out-pptx", pptx_path])
    if not skip_pptx_build and starting_deck_path and Path(starting_deck_path).exists():
        b_args.extend(["--starting-deck", starting_deck_path])
    if not skip_pptx_build and template_path and Path(template_path).exists():
        b_args.extend(["--template", template_path])
    if assets_path:
        b_args.extend(["--assets-manifest", str(assets_path)])
    p_bld = _run_step("build_talk_deliverables.py", b_args)
    if p_bld.returncode != 0:
        print(p_bld.stderr or p_bld.stdout, file=sys.stderr)
        return p_bld.returncode

    # 3. Render PDF/PNG, run 12-point + PDF parity + C14N Master/Untouched QA & assemble result.json
    r_args = [
        "--plan", str(plan_path),
        "--evidence-map", ev_json,
        "--evidence-md", ev_md,
        "--gold-json", gold_json,
        "--gold-md", gold_md,
        "--org-md", org_md,
        "--triage-md", triage_md,
        "--script-md", script_md,
        "--qa-md", qa_md,
        "--build-manifest", build_manifest_json,
        "--out-qa", qa_json,
        "--out-result-json", result_json,
    ]
    if pptx_path:
        r_args.extend(["--pptx", pptx_path, "--out-pdf", pdf_path, "--preview-dir", preview_dir])
    if args.existing_pdf:
        r_args.extend(["--existing-pdf", args.existing_pdf])
    if inspect_path:
        r_args.extend(["--inspect-report", str(inspect_path)])
    if assets_path:
        r_args.extend(["--assets-manifest", str(assets_path)])
    if starting_deck_path and Path(starting_deck_path).exists():
        r_args.extend(["--starting-pptx", starting_deck_path])
    if template_path and Path(template_path).exists():
        r_args.extend(["--template", template_path])
    if change_records_path and Path(change_records_path).exists():
        r_args.extend(["--change-records", change_records_path])
    if case_path:
        r_args.extend(["--case-json", str(case_path)])
    # Auto-load work_dir/extra_contract_fields.json if present (merged with optional CLI --extra-result-fields)
    merged_extra: Dict[str, Any] = {}
    auto_extra_path = work_dir / "extra_contract_fields.json"
    if auto_extra_path.exists():
        try:
            loaded_auto = load_json(auto_extra_path)
            if isinstance(loaded_auto, dict):
                merged_extra.update(loaded_auto)
        except Exception:
            pass
    if args.extra_result_fields:
        ef_p = Path(args.extra_result_fields)
        loaded_cli = load_json(ef_p) if ef_p.exists() else json.loads(args.extra_result_fields)
        if isinstance(loaded_cli, dict):
            merged_extra.update(loaded_cli)
    if merged_extra:
        merged_extra_path = work_dir / "_merged_extra_contract_fields.json"
        merged_extra_path.write_text(json.dumps(merged_extra, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        r_args.extend(["--extra-result-fields", str(merged_extra_path)])

    p_ren = _run_step("render_and_audit.py", r_args)
    # Surface any [CONTRACT_GAP] line directly to stdout
    for ln in (p_ren.stdout or "").splitlines():
        if "[CONTRACT_GAP]" in ln:
            print(ln, flush=True)
    if p_ren.returncode != 0:
        print(p_ren.stderr or p_ren.stdout, file=sys.stderr)
        return p_ren.returncode

    # 4. Run standalone self_check.py
    sc_args = ["--out-dir", str(out_dir)]
    if case_path:
        sc_args.extend(["--case-json", str(case_path)])
    p_sc = _run_step("self_check.py", sc_args)

    qa_data = load_json(qa_json)
    res_data = load_json(result_json)
    sc_out: Dict[str, Any] = {}
    try:
        json_lines = [ln for ln in (p_sc.stdout or "").splitlines() if not ln.startswith("[CONTRACT_GAP]")]
        sc_out = json.loads("\n".join(json_lines))
    except Exception:
        sc_out = {"pass": p_sc.returncode == 0}

    summary = {
        "pipeline_status": res_data.get("status"),
        "hard_blocker_count": qa_data["metrics"]["hard_blocker_count"],
        "qa_error_count": qa_data["metrics"]["error_count"],
        "qa_warning_count": qa_data["metrics"]["warning_count"],
        "render_status": qa_data["metrics"]["render_status"],
        "rendered_previews": qa_data["metrics"]["rendered_preview_count"],
        "pacing_ratio": qa_data["pacing_summary"]["pacing_ratio_estimated"],
        "visual_craft_metrics": qa_data.get("visual_craft_metrics"),
        "self_check_pass": sc_out.get("pass"),
        "contract_gaps": sc_out.get("contract_gaps", []),
        "result_json": result_json,
        "page_gold_standard_json": gold_json,
        "qa_report_json": qa_json,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if qa_data["metrics"]["hard_blocker_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
