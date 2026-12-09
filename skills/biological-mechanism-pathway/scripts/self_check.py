#!/usr/bin/env python3
"""Standalone zero-dependency deliverable verifier for biological-mechanism-pathway.

Independently checks /app/output deliverables:
  - result.json valid UTF-8 JSON with case_id, honest status, and zero-null output_contract keys
  - Editable layered SVG exists, parses cleanly, and retains real selectable <text> nodes
  - PDF & PNG exports exist when status == 'completed'
  - evidence_map.json/.md and pathway_gold_standard.json/.md exist and are non-empty
  - qa_report.json reports hard_blocker_count == 0
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List


def run_self_check(out_dir: Path, case_json: Path | None = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    contract_gaps: List[str] = []

    def rec(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": passed, "detail": detail})

    res_path = out_dir / "result.json"
    if not res_path.exists():
        rec("result_json_exists", False, f"Missing {res_path}")
        return {"self_check_pass": False, "contract_gaps": [], "checks": checks}

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
        rec("result_json_valid", True, f"status={res.get('status')}, case_id={res.get('case_id')}")
    except Exception as e:
        rec("result_json_valid", False, str(e))
        return {"self_check_pass": False, "contract_gaps": [], "checks": checks}

    # Check output_contract zero-null compliance
    if case_json and case_json.exists():
        try:
            cdata = json.loads(case_json.read_text(encoding="utf-8"))
            oc = cdata.get("output_contract") if isinstance(cdata.get("output_contract"), dict) else {}
            for k in oc.keys():
                if k not in res or res[k] is None:
                    contract_gaps.append(k)
            rec("output_contract_zero_null", len(contract_gaps) == 0, f"checked {len(oc)} keys, gaps={contract_gaps}")
        except Exception as e:
            rec("output_contract_zero_null", False, f"Failed reading case.json: {e}")

    # Editable SVG check
    svg_p = Path(str(res.get("editable_source") or out_dir / "pathway_diagram.svg"))
    if svg_p.exists():
        try:
            root = ET.parse(str(svg_p)).getroot()
            tcount = sum(1 for el in root.iter() if el.tag.split("}")[-1] == "text")
            rec("editable_svg_valid", tcount > 0, f"{svg_p.name} editable <text> count={tcount}")
        except Exception as e:
            rec("editable_svg_valid", False, f"Malformed SVG: {e}")
    else:
        rec("editable_svg_valid", False, f"Missing SVG: {svg_p}")

    # Provenance & gold standard files
    for fname in ("evidence_map.json", "evidence_map.md", "pathway_gold_standard.json", "pathway_gold_standard.md", "qa_report.json"):
        fp = out_dir / fname
        rec(f"artifact_{fname}", fp.exists() and fp.stat().st_size > 10, str(fp))

    # QA hard blockers
    qa_p = out_dir / "qa_report.json"
    if qa_p.exists():
        qa = json.loads(qa_p.read_text(encoding="utf-8"))
        hb = int(qa.get("hard_blocker_count", 0))
        rec("qa_zero_hard_blockers", hb == 0, f"hard_blocker_count={hb}, warnings={qa.get('warning_count', 0)}")
        # Check PDF/PNG exist if status == completed
        exports = res.get("exports") or {}
        if res.get("status") == "completed":
            pdf_ok = bool(exports.get("pdf")) and Path(str(exports["pdf"])).exists()
            png_ok = bool(exports.get("png")) and Path(str(exports["png"])).exists()
            rec("completed_has_pdf_png", pdf_ok and png_ok, f"pdf={pdf_ok}, png={png_ok}")
        else:
            has_unc = bool(res.get("uncertainty"))
            rec("partial_discloses_uncertainty", has_unc, f"status={res.get('status')}, uncertainty_items={len(res.get('uncertainty') or [])}")

    passed_all = all(c["passed"] for c in checks) and len(contract_gaps) == 0
    return {
        "self_check_pass": passed_all,
        "status": res.get("status"),
        "contract_gaps": contract_gaps,
        "checks": checks,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Standalone verification of biological-mechanism-pathway deliverables.")
    ap.add_argument("--out-dir", required=True, help="Output directory (/app/output)")
    ap.add_argument("--case-json", help="Optional /input/case.json for output_contract check")
    ap.add_argument("--out", help="Optional path to write self_check_report.json")
    args = ap.parse_args()

    rep = run_self_check(Path(args.out_dir), Path(args.case_json) if args.case_json else None)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(
        f"[SELF_CHECK] self_check_pass={rep['self_check_pass']} status={rep.get('status')} "
        f"passed={sum(1 for c in rep['checks'] if c['passed'])}/{len(rep['checks'])} "
        f"contract_gaps={rep['contract_gaps']}"
    )
    for c in rep["checks"]:
        if not c["passed"]:
            print(f"  [FAIL] {c['check']}: {c['detail']}")
    return 0 if rep["self_check_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
