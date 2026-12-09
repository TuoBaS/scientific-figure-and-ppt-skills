#!/usr/bin/env python3
"""Standalone deliverable, SVG/PDF/PNG, provenance, and zero-null output_contract verifier.

Also supports --check-package <skill_dir> to validate Harbor packaging compliance
(file count <= 50, size limits, UTF-8 text, Unix LF on .py, zero __pycache__/binaries,
and py_compile into a temporary directory with zero side effects).
"""

from __future__ import annotations

import argparse
import json
import os
import py_compile
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import read_json, strip_ns
from render_and_audit import _extract_required_contract_keys, inspect_png_visual


def check_deliverables(out_dir: Path, case_json_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    # 1. result.json existence & parse
    res_path = out_dir / "result.json"
    result_obj: Dict[str, Any] = {}
    if not res_path.exists():
        errors.append("Missing result.json in output directory.")
    else:
        try:
            result_obj = read_json(res_path)
            checks["result_json_valid"] = True
        except Exception as exc:
            errors.append(f"Corrupt result.json: {exc}")

    # 2. Editable SVG verification
    svg_candidates = sorted(out_dir.glob("*.svg"))
    svg_path: Optional[Path] = None
    if result_obj.get("editable_source", {}).get("path"):
        p = Path(result_obj["editable_source"]["path"])
        if p.exists():
            svg_path = p
    if svg_path is None and svg_candidates:
        svg_path = svg_candidates[0]

    if svg_path is None or not svg_path.exists():
        errors.append("Missing editable .svg deliverable.")
    else:
        try:
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            if strip_ns(root.tag) != "svg":
                errors.append(f"SVG root tag is <{strip_ns(root.tag)}>, expected <svg>.")
            texts = [el for el in root.iter() if strip_ns(el.tag) == "text" and "".join(el.itertext()).strip()]
            groups = [ch for ch in list(root) if strip_ns(ch.tag) == "g"]
            checks["svg_filename"] = svg_path.name
            checks["svg_text_count"] = len(texts)
            checks["svg_top_groups"] = len(groups)
            if len(texts) == 0:
                errors.append("SVG contains zero selectable <text> elements.")
        except Exception as exc:
            errors.append(f"Invalid SVG XML in {svg_path.name}: {exc}")

    # 3. Exported PDF & PNG verification
    if svg_path is not None:
        pdf_path = out_dir / f"{svg_path.stem}.pdf"
        png_path = out_dir / f"{svg_path.stem}.png"
        if pdf_path.exists():
            head = pdf_path.read_bytes()[:8]
            checks["pdf_valid_magic"] = head.startswith(b"%PDF")
            if not head.startswith(b"%PDF"):
                errors.append(f"PDF '{pdf_path.name}' lacks valid %PDF magic bytes.")
        else:
            if result_obj.get("status") == "completed":
                errors.append(f"Missing PDF export '{pdf_path.name}' despite status='completed'.")
            else:
                warnings.append(f"PDF export '{pdf_path.name}' absent (status={result_obj.get('status')}).")

        if png_path.exists():
            head = png_path.read_bytes()[:8]
            checks["png_valid_magic"] = head.startswith(b"\x89PNG\r\n\x1a\n")
            if not checks["png_valid_magic"]:
                errors.append(f"PNG '{png_path.name}' lacks valid PNG magic bytes.")
            else:
                vis = inspect_png_visual(png_path)
                checks["png_visual"] = vis
                if vis.get("available") and vis.get("is_blank"):
                    errors.append(f"PNG '{png_path.name}' appears blank (ink_ratio={vis.get('ink_ratio')}).")
        else:
            if result_obj.get("status") == "completed":
                errors.append(f"Missing PNG preview '{png_path.name}' despite status='completed'.")
            else:
                warnings.append(f"PNG preview '{png_path.name}' absent (status={result_obj.get('status')}).")

    # 4. Supporting JSON artifacts
    for req_name in ("provenance_map.json", "figure_gold_standard.json", "qa_report.json", "export_report.json"):
        p = out_dir / req_name
        if not p.exists():
            errors.append(f"Missing required audit artifact: {req_name}")
        else:
            try:
                read_json(p)
            except Exception as exc:
                errors.append(f"Invalid JSON in {req_name}: {exc}")

    # 5. QA blockers check
    qa_path = out_dir / "qa_report.json"
    if qa_path.exists():
        qa = read_json(qa_path)
        checks["qa_hard_blockers"] = qa.get("hard_blocker_count", 0)
        checks["qa_warnings"] = qa.get("warning_count", 0)
        if qa.get("hard_blocker_count", 0) > 0:
            errors.append(f"qa_report.json still has {qa['hard_blocker_count']} unresolved hard blocker(s).")

    # 6. Edit-mode collateral damage check
    diff_path = out_dir / "svg_diff.json"
    if diff_path.exists():
        diff = read_json(diff_path)
        checks["untouched_groups_preserved"] = diff.get("untouched_groups_preserved")
        if diff.get("collateral_damage"):
            errors.append(f"svg_diff.json reports collateral_damage=true: {diff.get('unexpected_mutations')}")

    # 7. Zero-null output_contract verification against case.json
    if case_json_path and case_json_path.exists() and result_obj:
        case_data = read_json(case_json_path)
        req_keys = _extract_required_contract_keys(case_data)
        missing_or_null = [k for k in req_keys if k not in result_obj or result_obj[k] is None]
        checks["contract_required_keys"] = req_keys
        checks["contract_missing_or_null"] = missing_or_null
        if missing_or_null:
            errors.append(f"Missing or null required output_contract key(s) in result.json: {missing_or_null}")
        if result_obj.get("case_id") in (None, "", "unknown_case") and case_data.get("case_id"):
            errors.append("result.json case_id does not match case.json.")

    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def check_package_hygiene(skill_dir: Path) -> Dict[str, Any]:
    """Verify Harbor packaging compliance with zero __pycache__ side effects."""
    errors: List[str] = []
    files_checked: List[Dict[str, Any]] = []
    total_bytes = 0
    forbidden_exts = {".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".pdf", ".pptx", ".docx", ".xlsx", ".zip", ".whl", ".so", ".dll", ".exe"}

    for root_dir, dirs, files in os.walk(skill_dir):
        for d in dirs:
            dp = Path(root_dir) / d
            if dp.is_symlink():
                errors.append(f"Symlink directory forbidden: {dp}")
            if d == "__pycache__" or d.startswith("."):
                errors.append(f"Forbidden directory inside submission: {dp}")
        for fn in sorted(files):
            fp = Path(root_dir) / fn
            rel = str(fp.relative_to(skill_dir)).replace("\\", "/")
            if fp.is_symlink():
                errors.append(f"Symlink file forbidden: {rel}")
                continue
            sz = fp.stat().st_size
            total_bytes += sz
            files_checked.append({"rel": rel, "bytes": sz})
            if sz > 500 * 1024:
                errors.append(f"File exceeds 500 KB limit ({sz} B): {rel}")
            if fp.suffix.lower() in forbidden_exts:
                errors.append(f"Binary/cache artifact forbidden inside submission: {rel}")
            raw = fp.read_bytes()
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                errors.append(f"Non-UTF-8 file: {rel}")
            if fp.suffix.lower() == ".py":
                if b"\r\n" in raw:
                    errors.append(f"CRLF line endings found in Python file (must be Unix LF): {rel}")
                with tempfile.TemporaryDirectory(prefix="sci_pyc_") as td:
                    cfile = Path(td) / (fp.stem + ".pyc")
                    try:
                        py_compile.compile(str(fp), cfile=str(cfile), doraise=True)
                    except py_compile.PyCompileError as exc:
                        errors.append(f"py_compile failed for {rel}: {exc}")

    if len(files_checked) > 50:
        errors.append(f"Too many files in submission ({len(files_checked)} > 50).")
    if total_bytes > 2 * 1024 * 1024:
        errors.append(f"Total submission size exceeds 2 MB ({total_bytes} B).")

    # Required root files + SKILL.md YAML frontmatter check
    for req in ("SKILL.md", "SUBMISSION.md", "README.md"):
        if not (skill_dir / req).exists():
            errors.append(f"Missing required root file: {req}")
    skill_md = skill_dir / "SKILL.md"
    if skill_md.exists():
        txt = skill_md.read_text(encoding="utf-8")
        if not txt.startswith("---\n") or "\nname:" not in txt[:500] or "\ndescription:" not in txt[:800]:
            errors.append("SKILL.md missing valid YAML frontmatter (name + description).")

    return {
        "status": "PASS" if not errors else "FAIL",
        "file_count": len(files_checked),
        "total_bytes": total_bytes,
        "errors": errors,
        "files": files_checked,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify sci-diagram-studio deliverables or submission package hygiene.")
    parser.add_argument("--out-dir", type=str, default=None, help="Output directory to verify (e.g. /app/output)")
    parser.add_argument("--case-json", type=str, default=None, help="Optional /input/case.json for output_contract check")
    parser.add_argument("--check-package", type=str, default=None, help="Optional skill submission directory to verify packaging hygiene")
    args = parser.parse_args()

    out: Dict[str, Any] = {}
    exit_code = 0

    if args.out_dir:
        res = check_deliverables(Path(args.out_dir), Path(args.case_json) if args.case_json else None)
        out["deliverables"] = res
        if res["status"] != "PASS":
            exit_code = 1

    if args.check_package:
        pkg = check_package_hygiene(Path(args.check_package))
        out["package"] = pkg
        if pkg["status"] != "PASS":
            exit_code = 1

    if not out:
        parser.error("Provide --out-dir and/or --check-package.")

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
