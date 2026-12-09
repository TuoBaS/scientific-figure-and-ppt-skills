#!/usr/bin/env python3
"""Zero-side-effect packaging compliance and E2E pipeline smoke self-checker."""

from __future__ import annotations

import json
import os
import py_compile
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".pdf", ".gif", ".bmp", ".ico", ".pyc", ".pyo", ".so", ".dll", ".exe", ".zip", ".ttf", ".otf", ".woff", ".woff2"}


def check_packaging() -> Tuple[bool, List[str]]:
    issues: List[str] = []
    files: List[Path] = []
    total_bytes = 0

    for p in sorted(SKILL_ROOT.rglob("*")):
        if "__pycache__" in p.parts:
            issues.append(f"Forbidden __pycache__ path found: {p}")
            continue
        if p.is_symlink():
            issues.append(f"Forbidden symlink found: {p}")
            continue
        if p.is_file():
            files.append(p)
            sz = p.stat().st_size
            total_bytes += sz
            if sz > 500 * 1024:
                issues.append(f"File exceeds 500 KB ({sz} bytes): {p.relative_to(SKILL_ROOT)}")
            if p.suffix.lower() in BINARY_EXTS:
                issues.append(f"Forbidden binary file in submission: {p.relative_to(SKILL_ROOT)}")
            raw = p.read_bytes()
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                issues.append(f"Non-UTF-8 file: {p.relative_to(SKILL_ROOT)}")
            if p.suffix.lower() == ".py" and b"\r\n" in raw:
                issues.append(f"CRLF line endings found in Python file: {p.relative_to(SKILL_ROOT)}")

    if len(files) > 50:
        issues.append(f"File count {len(files)} exceeds limit of 50")
    if total_bytes > 2 * 1024 * 1024:
        issues.append(f"Total size {total_bytes} bytes exceeds 2 MB limit")

    # Verify required root files, GITHUB_URL.txt, and SKILL.md YAML frontmatter
    for req in ("SKILL.md", "README.md", "SUBMISSION.md", "GITHUB_URL.txt"):
        if not (SKILL_ROOT / req).exists():
            issues.append(f"Missing required root file: {req}")

    gh_file = SKILL_ROOT / "GITHUB_URL.txt"
    if gh_file.exists():
        first_line = gh_file.read_text(encoding="utf-8").strip().splitlines()[0].strip() if gh_file.read_text(encoding="utf-8").strip() else ""
        if not first_line.startswith("https://github.com/"):
            issues.append(f"GITHUB_URL.txt first line must be a valid https://github.com/ URL (got: {first_line!r})")

    skill_md = SKILL_ROOT / "SKILL.md"
    if skill_md.exists():
        txt = skill_md.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", txt, re.S)
        if not m:
            issues.append("SKILL.md missing valid YAML frontmatter (--- ... ---)")
        else:
            fm = m.group(1)
            if "name:" not in fm or "description:" not in fm:
                issues.append("SKILL.md YAML frontmatter missing 'name:' or 'description:'")

    # Validate all JSON assets
    for jp in (SKILL_ROOT / "assets").glob("*.json"):
        try:
            json.loads(jp.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"Invalid JSON in {jp.name}: {exc}")

    # Compile all Python scripts into a temporary directory (zero side effects in submission/)
    with tempfile.TemporaryDirectory() as tmpd:
        for pyf in sorted((SKILL_ROOT / "scripts").glob("*.py")):
            try:
                py_compile.compile(str(pyf), cfile=str(Path(tmpd) / f"{pyf.stem}.pyc"), doraise=True)
            except Exception as exc:
                issues.append(f"Syntax error in {pyf.name}: {exc}")

    return len(issues) == 0, issues


def run_temp_e2e_smoke() -> Tuple[bool, str]:
    """Run a synthetic chart + diagram + edit smoke pipeline purely inside a temporary directory."""
    with tempfile.TemporaryDirectory() as tmpd:
        tmp = Path(tmpd)
        inp = tmp / "input"
        wrk = tmp / "work"
        out = tmp / "output"
        inp.mkdir()

        (inp / "case.json").write_text(
            json.dumps({
                "case_id": "self_check_smoke",
                "output_contract": ["case_id", "status", "editable_source", "exports", "sources", "change_records", "uncertainty"],
            }),
            encoding="utf-8",
        )
        (inp / "sample.csv").write_text(
            "Group,Activity (U/mg)\nControl,10.2\nControl,10.8\nControl,10.5\nTreated,18.4\nTreated,19.1\nTreated,18.7\n",
            encoding="utf-8",
        )

        # Step 1: inspect_inputs --emit-skeleton
        p1 = subprocess.run(
            [sys.executable, "-B", str(SKILL_ROOT / "scripts" / "inspect_inputs.py"),
             "--input-dir", str(inp), "--work-dir", str(wrk), "--emit-skeleton"],
            capture_output=True, text=True, check=False,
        )
        if p1.returncode != 0:
            return False, f"inspect_inputs failed: {p1.stderr}"

        # Patch draft spec title/caption cleanly and run pipeline
        spec = json.loads((wrk / "draft_figure_spec.json").read_text(encoding="utf-8"))
        spec["title"] = "Self-Check Enzyme Activity"
        spec["caption"] = "Mean +/- SD (n = 3 replicates per group) from sample.csv."
        spec["required_entities"] = ["Control", "Treated"]
        spec_path = wrk / "figure_spec.json"
        spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

        p2 = subprocess.run(
            [sys.executable, "-B", str(SKILL_ROOT / "scripts" / "run_pipeline.py"),
             "--spec", str(spec_path), "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)],
            capture_output=True, text=True, check=False,
        )
        if p2.returncode != 0:
            return False, f"run_pipeline failed (rc={p2.returncode}): {p2.stdout}\n{p2.stderr}"

        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        if res.get("status") != "completed":
            return False, f"Expected status='completed', got {res.get('status')}"
        null_keys = [k for k, v in res.items() if v is None]
        if null_keys:
            return False, f"result.json has null keys: {null_keys}"
        return True, f"Smoke E2E passed (status={res['status']}, svg_texts={res['editable_source']['svg_text_count']})"


def main() -> int:
    ok_pkg, pkg_issues = check_packaging()
    print(f"[PACKAGING] {'PASS' if ok_pkg else 'FAIL'}")
    for iss in pkg_issues:
        print(f"  - {iss}")

    ok_e2e, e2e_msg = run_temp_e2e_smoke()
    print(f"[SMOKE_E2E] {'PASS' if ok_e2e else 'FAIL'}: {e2e_msg}")

    return 0 if (ok_pkg and ok_e2e) else 1


if __name__ == "__main__":
    raise SystemExit(main())
