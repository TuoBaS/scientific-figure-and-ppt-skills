#!/usr/bin/env python3
"""Standalone Deliverable Self-Check & Contract Verifier (academic-ppt-studio).

Independently verifies an output directory (/app/output) against /input/case.json:
  1. result.json exists, is valid UTF-8 JSON, contains case_id & honest status
  2. ZERO null/missing required output_contract fields
  3. Deliverable files exist & open cleanly (.pptx, evidence_map, page_gold_standard,
     speaker_notes, version_history, qa_report, optional deck_diff & PDF/PNG previews)
  4. Hard QA blockers == 0 and edit-mode collateral_damage == false (when deck_diff exists)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import load_json


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    contract = case_data.get("output_contract")
    keys: List[str] = []
    if isinstance(contract, dict):
        for list_k in ("required_fields", "required"):
            if isinstance(contract.get(list_k), list):
                keys.extend(str(k) for k in contract[list_k])
        if isinstance(contract.get("fields"), dict):
            keys.extend(str(k) for k in contract["fields"].keys())
        elif isinstance(contract.get("fields"), list):
            keys.extend(str(k) for k in contract["fields"])
        if isinstance(contract.get("properties"), dict):
            keys.extend(str(k) for k in contract["properties"].keys())
        for k in contract.keys():
            if k not in ("required_fields", "required", "fields", "properties", "schema", "description", "notes", "type"):
                keys.append(str(k))
    elif isinstance(contract, list):
        keys.extend(str(k) for k in contract)
    seen: Set[str] = set()
    uniq: List[str] = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    return uniq


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify /app/output deliverables and output_contract completeness.")
    parser.add_argument("--out-dir", type=str, default="/app/output", help="Deliverables directory (default: /app/output).")
    parser.add_argument("--case-json", type=str, default=None, help="Optional /input/case.json to verify output_contract.")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    issues: List[str] = []
    advisories: List[str] = []

    result_path = out_dir / "result.json"
    if not result_path.exists():
        print(f"[self_check] FAIL: Missing {result_path}", file=sys.stderr)
        return 1

    res = load_json(result_path)
    for core_k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if core_k not in res or res[core_k] is None:
            issues.append(f"Core field '{core_k}' missing or null in result.json")

    if args.case_json and Path(args.case_json).exists():
        case_data = load_json(args.case_json)
        for req_k in _extract_contract_keys(case_data):
            if req_k not in res or res[req_k] is None:
                issues.append(f"Required output_contract key '{req_k}' is missing or null in result.json")

    # Verify editable .pptx opens cleanly
    deliv = res.get("deliverables") or {}
    pptx_str = deliv.get("editable_pptx") or res.get("pptx_path")
    if not pptx_str or not Path(pptx_str).exists():
        issues.append(f"Editable .pptx missing: {pptx_str}")
    else:
        try:
            from pptx import Presentation  # type: ignore

            n_slides = len(Presentation(str(pptx_str)).slides)
            if n_slides < 1:
                issues.append("Editable .pptx contains 0 slides")
        except Exception as exc:
            issues.append(f"Editable .pptx failed to open: {exc}")

    # Verify structured evidence & gold-standard files
    for label, key in (
        ("evidence_map_json", "evidence_map_json"),
        ("page_gold_standard_json", "page_gold_standard_json"),
        ("speaker_notes_md", "speaker_notes_md"),
        ("qa_report_json", "qa_report_json"),
    ):
        p_str = deliv.get(key)
        if not p_str or not Path(p_str).exists():
            advisories.append(f"Missing {label}: {p_str}")

    # Check QA hard blockers & diff integrity
    qa_p = Path(deliv["qa_report_json"]) if deliv.get("qa_report_json") else (out_dir / "qa_report.json")
    if qa_p.exists():
        qa = load_json(qa_p)
        blockers = int((qa.get("metrics") or {}).get("hard_blocker_count", 0))
        if blockers > 0:
            issues.append(f"qa_report.json still has {blockers} unresolved hard blocker(s)")
        integ = qa.get("diff_integrity")
        if isinstance(integ, dict) and integ.get("collateral_damage") is True:
            issues.append("deck_diff reports collateral_damage=true (master/theme/untouched slides altered)")

    # Check rendered previews consistency
    rrec = res.get("render_record") or {}
    if rrec.get("render_status") == "ok":
        pngs = rrec.get("preview_pngs") or []
        missing_pngs = [p for p in pngs if not Path(p).exists()]
        if missing_pngs:
            issues.append(f"Missing rendered preview PNGs: {missing_pngs[:3]}")
    else:
        advisories.append(f"Render status is '{rrec.get('render_status')}' (acceptable only when renderer is genuinely unavailable)")

    status_tag = "PASS" if not issues else "FAIL"
    print(
        f"[self_check] {status_tag} | result.status={res.get('status')} | "
        f"issues={len(issues)} | advisories={len(advisories)}"
    )
    for x in issues:
        print(f"  ISSUE   : {x}")
    for x in advisories:
        print(f"  ADVISORY: {x}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
