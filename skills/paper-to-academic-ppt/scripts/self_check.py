#!/usr/bin/env python3
"""Standalone self-check utility for the paper-to-academic-ppt Skill.

Runs entirely inside a temporary directory (zero pollution to skill folder):
  1. Verifies Python syntax of all scripts in scripts/
  2. Verifies JSON syntax of all schemas & examples
  3. Reports installed Python packages, CLI tools, and system fonts
  4. Runs a smoke end-to-end build -> gold standard -> QA -> result.json check
     using examples/minimal_deck_plan.json
"""

from __future__ import annotations

import json
import py_compile
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import detect_cli_tools, detect_python_packages, discover_system_fonts


def main() -> int:
    print(f"[self_check] Skill root: {SKILL_ROOT}")

    # 1. Compile all Python scripts into temp dir (keeps submission bytecode-free)
    with tempfile.TemporaryDirectory(prefix="ppt_skill_check_") as tmpdir:
        tmp = Path(tmpdir)
        py_files = sorted(SCRIPT_DIR.glob("*.py"))
        for pyf in py_files:
            py_compile.compile(str(pyf), cfile=str(tmp / (pyf.stem + ".pyc")), doraise=True)
        print(f"  [OK] py_compile passed for {len(py_files)} scripts.")

        # 2. Verify all JSON files parse cleanly
        json_files = sorted(SKILL_ROOT.rglob("*.json"))
        for jf in json_files:
            json.loads(jf.read_text(encoding="utf-8"))
        print(f"  [OK] JSON syntax valid for {len(json_files)} files.")

        # 3. Environment report
        pkgs = detect_python_packages()
        tools = detect_cli_tools()
        fonts = discover_system_fonts()
        print(f"  [ENV] Python pkgs: {pkgs}")
        print(f"  [ENV] CLI tools:   { {k: bool(v) for k, v in tools.items()} }")
        print(f"  [ENV] Fonts:       available={fonts.get('available')} total={fonts.get('total_families', 0)} cjk={len(fonts.get('cjk_families', []))}")

        if not pkgs.get("python_pptx"):
            print("  [WARN] python-pptx not installed; skipping PPTX smoke build.")
            return 0

        # 4. Smoke E2E via run_pipeline.py on illustrative minimal example
        example_plan = SKILL_ROOT / "examples" / "minimal_deck_plan.json"
        if not example_plan.exists():
            print("  [ERROR] examples/minimal_deck_plan.json missing.", file=sys.stderr)
            return 1

        out_dir = tmp / "out"
        work_dir = tmp / "work"
        cmd = [
            sys.executable,
            "-B",
            str(SCRIPT_DIR / "run_pipeline.py"),
            "--plan",
            str(example_plan),
            "--work-dir",
            str(work_dir),
            "--out-dir",
            str(out_dir),
            "--skip-render",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            print("  [FAIL] Smoke pipeline failed:\n" + proc.stdout + "\n" + proc.stderr, file=sys.stderr)
            return proc.returncode

        expected = [
            out_dir / "presentation.pptx",
            out_dir / "evidence_map.json",
            out_dir / "evidence_map.md",
            out_dir / "page_gold_standard.json",
            out_dir / "page_gold_standard.md",
            out_dir / "speaker_notes.md",
            out_dir / "qa_report.json",
            out_dir / "result.json",
        ]
        missing = [str(p.name) for p in expected if not p.exists()]
        if missing:
            print(f"  [FAIL] Missing smoke artifacts: {missing}", file=sys.stderr)
            return 1

        qa = json.loads((out_dir / "qa_report.json").read_text(encoding="utf-8"))
        m = qa["metrics"]
        print(
            f"  [OK] Smoke E2E passed: slides={m['slide_count']}, editable={m['editable_slides']}/{m['slide_count']}, "
            f"evidence={m['evidence_coverage_ratio']:.0%}, blockers={m['hard_blocker_count']}"
        )

    print("[self_check] ALL CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
