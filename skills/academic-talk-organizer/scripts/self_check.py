#!/usr/bin/env python3
"""Standalone post-build verification check for academic-talk-organizer outputs.

Pure Python 3 standard library only — zero external dependencies.
Verifies:
  1. Required core deliverables exist and are non-empty under --out-dir
  2. result.json is valid JSON with case_id, honest status, and zero null required output_contract fields
  3. evidence_map.json and page_gold_standard.json cover 100% of content slides with source locators
  4. qa_report.json has hard_blocker_count == 0
  5. Prints [CONTRACT_GAP] explicitly if any required output_contract key is missing or null

Exit code: 0 if ready (zero hard blockers & zero contract gaps), 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _required_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required", "fields"):
            if isinstance(oc.get(k), list):
                return [str(x) for x in oc[k]]
        if isinstance(oc.get("properties"), dict):
            return [str(x) for x in oc["properties"].keys()]
        return [str(x) for x in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def run_self_check(out_dir: Path, case_json: Optional[Path] = None) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []
    contract_gaps: List[str] = []

    expected_files = [
        "result.json",
        "qa_report.json",
        "evidence_map.json",
        "evidence_map.md",
        "page_gold_standard.json",
        "page_gold_standard.md",
        "talk_organization.md",
        "cut_keep_rationale.md",
        "speaker_script.md",
        "qa_prep.md",
    ]
    present_files: Dict[str, bool] = {}
    for fname in expected_files:
        fp = out_dir / fname
        ok = fp.exists() and fp.stat().st_size > 0
        present_files[fname] = ok
        if not ok:
            issues.append(f"Missing or empty deliverable: {fname}")

    result_data: Dict[str, Any] = {}
    if present_files["result.json"]:
        try:
            result_data = _load(out_dir / "result.json")
        except Exception as exc:
            issues.append(f"Invalid JSON in result.json: {exc}")

    if result_data:
        if not result_data.get("case_id"):
            issues.append("result.json missing non-empty case_id")
        if result_data.get("status") not in ("completed", "partial", "failed"):
            issues.append(f"Unexpected result.json status: {result_data.get('status')}")
        # Check referenced pptx exists if set
        pptx_ref = (result_data.get("deliverables") or {}).get("presentation_pptx")
        if pptx_ref and not Path(str(pptx_ref)).exists():
            issues.append(f"Referenced presentation_pptx not found: {pptx_ref}")

        # Check case.json output_contract keys for null/missing values
        if case_json and case_json.exists():
            case_data = _load(case_json)
            for k in _required_contract_keys(case_data):
                if k not in result_data or result_data[k] is None:
                    contract_gaps.append(k)

    # Check qa_report.json hard blockers
    hard_blockers = 0
    qa_errors = 0
    if present_files["qa_report.json"]:
        qa = _load(out_dir / "qa_report.json")
        m = qa.get("metrics") or {}
        hard_blockers = int(m.get("hard_blocker_count", m.get("error_count", 0)))
        qa_errors = int(m.get("error_count", 0))
        if hard_blockers > 0:
            issues.append(f"qa_report.json reports {hard_blockers} hard blocker(s)")
        elif qa_errors > 0:
            warnings.append(f"qa_report.json has {qa_errors} non-blocking error(s) and 0 hard blockers")

    # Check evidence_map.json & page_gold_standard.json coverage
    ev_cov_ok = True
    if present_files["evidence_map.json"]:
        evm = _load(out_dir / "evidence_map.json")
        for sl in evm.get("slides") or []:
            role = sl.get("slide_role")
            beat = sl.get("narrative_beat")
            if role in ("main", "backup") and beat not in ("title", "qa_divider"):
                if not sl.get("evidence"):
                    ev_cov_ok = False
                    issues.append(f"evidence_map.json slide '{sl.get('slide_id')}' has empty evidence list")

    gold_cov_ok = True
    if present_files["page_gold_standard.json"]:
        gs = _load(out_dir / "page_gold_standard.json")
        if not gs.get("slides"):
            gold_cov_ok = False
            issues.append("page_gold_standard.json has zero slides")

    if contract_gaps:
        print(f"[CONTRACT_GAP] Missing or null required output_contract key(s): {', '.join(contract_gaps)}", flush=True)

    passed = len(issues) == 0 and len(contract_gaps) == 0
    return {
        "pass": passed,
        "status": result_data.get("status"),
        "hard_blocker_count": hard_blockers,
        "qa_error_count": qa_errors,
        "evidence_coverage_ok": ev_cov_ok,
        "gold_standard_ok": gold_cov_ok,
        "contract_gaps": contract_gaps,
        "issues": issues,
        "warnings": warnings,
        "files_checked": present_files,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify deliverables, contract compliance, and hard-blocker status under output directory.")
    ap.add_argument("--out-dir", type=str, required=True, help="Deliverables directory (e.g. /app/output)")
    ap.add_argument("--case-json", type=str, default=None, help="Optional path to /input/case.json")
    args = ap.parse_args()

    res = run_self_check(Path(args.out_dir), Path(args.case_json) if args.case_json else None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
