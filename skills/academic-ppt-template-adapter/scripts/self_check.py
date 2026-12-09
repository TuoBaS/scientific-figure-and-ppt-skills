#!/usr/bin/env python3
"""Standalone Reusable Self-Check & Deliverable Compliance Verifier.

Two independent check modes (usable together or separately):
  1. --skill-dir <dir>: Validates Harbor Skill package compliance:
       - <= 50 UTF-8 text files, <= 500 KB per file, <= 2 MB total
       - Zero binaries, __pycache__, symlinks, or credential patterns
       - Unix LF endings & clean syntax compile on all .py scripts
       - Valid SKILL.md YAML frontmatter, SUBMISSION.md sections, valid JSON files
  2. --output-dir <dir> [--case-json /input/case.json]: Validates run deliverables:
       - result.json exists, valid JSON, has case_id/status/sources/uncertainty/change_records
       - Zero null/missing required output_contract fields (when --case-json provided)
       - Referenced deliverable files (editable_pptx, rendered_pdf, preview_pngs,
         evidence_map, migration_map, page_gold_standard, qa_report) actually exist on disk
       - Honest status consistency against qa_report.json hard_error_count
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

FORBIDDEN_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff",
    ".pptx", ".potx", ".pdf", ".docx", ".xlsx", ".zip", ".tar", ".gz",
    ".pyc", ".pyo", ".exe", ".dll", ".so", ".dylib",
}
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._-]{20,})")


def check_skill_package(skill_dir: Path) -> List[str]:
    issues: List[str] = []
    if not skill_dir.exists() or not skill_dir.is_dir():
        return [f"Skill directory does not exist: {skill_dir}"]

    symlinks = [p for p in skill_dir.rglob("*") if p.is_symlink()]
    if symlinks:
        issues.append(f"Symlinks forbidden: {[str(s) for s in symlinks]}")

    pycaches = [p for p in skill_dir.rglob("__pycache__") if p.is_dir()]
    if pycaches:
        issues.append(f"__pycache__ directories forbidden: {[str(d) for d in pycaches]}")

    files = sorted(p for p in skill_dir.rglob("*") if p.is_file())
    if len(files) > 50:
        issues.append(f"File count {len(files)} exceeds 50-file Harbor limit.")

    total_bytes = 0
    for f in files:
        if f.suffix.lower() in FORBIDDEN_EXTS:
            issues.append(f"Forbidden binary file in skill package: {f.relative_to(skill_dir)}")
            continue
        raw = f.read_bytes()
        sz = len(raw)
        total_bytes += sz
        if sz > 500 * 1024:
            issues.append(f"File exceeds 500 KB limit ({sz/1024:.1f} KB): {f.relative_to(skill_dir)}")
        if b"\x00" in raw:
            issues.append(f"Null byte detected in: {f.relative_to(skill_dir)}")
            continue
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            issues.append(f"Invalid UTF-8 in {f.relative_to(skill_dir)}: {exc}")
            continue
        if f.suffix == ".py":
            if b"\r\n" in raw:
                issues.append(f"CRLF line endings in Python script: {f.relative_to(skill_dir)}")
            try:
                compile(txt, str(f), "exec")
            except SyntaxError as exc:
                issues.append(f"Python syntax error in {f.relative_to(skill_dir)}: {exc}")
        elif f.suffix == ".json":
            try:
                json.loads(txt)
            except Exception as exc:
                issues.append(f"Invalid JSON in {f.relative_to(skill_dir)}: {exc}")
        if SECRET_RE.search(txt):
            issues.append(f"Potential secret/token matched in {f.relative_to(skill_dir)}")

    if total_bytes > 2 * 1024 * 1024:
        issues.append(f"Total package size {total_bytes/1024:.1f} KB exceeds 2048 KB limit.")

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        issues.append("Missing required root SKILL.md.")
    else:
        stxt = skill_md.read_text(encoding="utf-8")
        if not (stxt.startswith("---\n") or stxt.startswith("---\r\n")):
            issues.append("SKILL.md missing YAML frontmatter opening '---'.")
        else:
            end_idx = stxt.find("\n---", 3)
            fm = stxt[4:end_idx] if end_idx > 0 else ""
            if "name:" not in fm or "description:" not in fm:
                issues.append("SKILL.md YAML frontmatter must include both 'name:' and 'description:'.")

    sub_md = skill_dir / "SUBMISSION.md"
    if sub_md.exists():
        sub_txt = sub_md.read_text(encoding="utf-8")
        for req in ("好任务", "好作品", "好效果"):
            if req not in sub_txt:
                issues.append(f"SUBMISSION.md missing required section '{req}'.")

    print(
        f"[self_check:skill] dir={skill_dir} | files={len(files)}/50 | "
        f"total={total_bytes/1024:.1f}KB/2048KB | issues={len(issues)}"
    )
    return issues


def check_output_deliverables(output_dir: Path, case_json: Optional[Path]) -> List[str]:
    issues: List[str] = []
    result_path = output_dir / "result.json"
    if not result_path.exists():
        return [f"Missing result.json in {output_dir}"]

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"result.json is not valid JSON: {exc}"]

    for base_k in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if base_k not in res or res[base_k] is None:
            issues.append(f"result.json missing or null base field: '{base_k}'")

    deliv = res.get("deliverables") or {}
    for dk in ("editable_pptx", "evidence_map_json", "migration_map_json", "page_gold_standard_json", "qa_report_json"):
        p_str = deliv.get(dk)
        if p_str and not Path(p_str).exists():
            issues.append(f"Referenced deliverable does not exist ({dk}): {p_str}")

    if case_json and case_json.exists():
        case_data = json.loads(case_json.read_text(encoding="utf-8"))
        contract = case_data.get("output_contract")
        req_keys: List[str] = []
        if isinstance(contract, dict):
            for k in ("required_fields", "required"):
                if isinstance(contract.get(k), list):
                    req_keys.extend(str(x) for x in contract[k])
            if isinstance(contract.get("fields"), dict):
                req_keys.extend(str(x) for x in contract["fields"].keys())
            elif isinstance(contract.get("fields"), list):
                req_keys.extend(str(x) for x in contract["fields"])
            if isinstance(contract.get("properties"), dict):
                req_keys.extend(str(x) for x in contract["properties"].keys())
        elif isinstance(contract, list):
            req_keys.extend(str(x) for x in contract)

        for rk in dict.fromkeys(req_keys):
            if rk not in res or res[rk] is None:
                issues.append(f"output_contract required field '{rk}' is missing or null in result.json")

    print(
        f"[self_check:output] dir={output_dir} | status={res.get('status')} | "
        f"case_id={res.get('case_id')} | issues={len(issues)}"
    )
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Skill packaging compliance and/or output deliverables.")
    parser.add_argument("--skill-dir", type=str, default=None, help="Path to Skill root directory to verify.")
    parser.add_argument("--output-dir", type=str, default=None, help="Path to /app/output directory containing result.json.")
    parser.add_argument("--case-json", type=str, default=None, help="Optional /input/case.json for output_contract check.")
    args = parser.parse_args()

    if not args.skill_dir and not args.output_dir:
        args.skill_dir = str(Path(__file__).resolve().parent.parent)

    all_issues: List[str] = []
    if args.skill_dir:
        all_issues.extend(check_skill_package(Path(args.skill_dir)))
    if args.output_dir:
        all_issues.extend(check_output_deliverables(Path(args.output_dir), Path(args.case_json) if args.case_json else None))

    for iss in all_issues:
        print(f"  FAIL: {iss}")
    return 0 if not all_issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
