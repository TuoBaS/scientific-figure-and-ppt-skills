#!/usr/bin/env python3
"""Standalone self-check for the Experimental Setup & Technical Roadmap Skill package.
Runs with zero side effects inside the skill directory (compiles to a temporary directory)."""

from __future__ import annotations

import os
import py_compile
import re
import sys
import tempfile
from pathlib import Path
from typing import List

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from build_diagram import build_diagram
from common import read_json
from render_and_audit import audit_diagram
from setup_kit import SetupCanvas
from svg_surgical import surgical_edit_svg


def check_frontmatter(skill_md: Path) -> List[str]:
    errs: List[str] = []
    text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        errs.append("SKILL.md missing valid Unix-LF YAML frontmatter (--- ... ---).")
        return errs
    fm = m.group(1)
    if not re.search(r"^name:\s*\S+", fm, re.MULTILINE):
        errs.append("SKILL.md YAML frontmatter missing 'name'.")
    if not re.search(r"^description:\s*\S+", fm, re.MULTILINE):
        errs.append("SKILL.md YAML frontmatter missing 'description'.")
    if len(text.encode("utf-8")) > 10240:
        errs.append(f"SKILL.md exceeds 10 KB compact guidance ({len(text.encode('utf-8'))} bytes).")
    return errs


def check_package_hygiene() -> List[str]:
    errs: List[str] = []
    files = [p for p in SKILL_ROOT.rglob("*") if p.is_file()]
    if len(files) > 50:
        errs.append(f"Too many files in submission: {len(files)} > 50")

    total_bytes = 0
    for p in files:
        if p.is_symlink():
            errs.append(f"Symlink prohibited: {p}")
        if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo", ".png", ".pdf", ".jpg", ".jpeg", ".zip", ".exe"):
            errs.append(f"Prohibited binary/cache file in submission: {p.relative_to(SKILL_ROOT)}")
        sz = p.stat().st_size
        total_bytes += sz
        if sz > 500 * 1024:
            errs.append(f"File exceeds 500 KB: {p.relative_to(SKILL_ROOT)} ({sz} bytes)")
        try:
            raw = p.read_bytes()
            raw.decode("utf-8")
            if p.suffix == ".py" and b"\r\n" in raw:
                errs.append(f"CRLF detected in Python script (must be Unix LF): {p.relative_to(SKILL_ROOT)}")
        except UnicodeDecodeError:
            errs.append(f"Non-UTF-8 file detected: {p.relative_to(SKILL_ROOT)}")

    if total_bytes > 2 * 1024 * 1024:
        errs.append(f"Total submission size exceeds 2 MB: {total_bytes} bytes")
    return errs


def check_python_syntax() -> List[str]:
    errs: List[str] = []
    with tempfile.TemporaryDirectory(prefix="skill_pycheck_") as tmpd:
        for idx, pyf in enumerate(sorted(SCRIPTS_DIR.glob("*.py"))):
            cfile = os.path.join(tmpd, f"mod_{idx}.pyc")
            try:
                py_compile.compile(str(pyf), cfile=cfile, doraise=True)
            except Exception as exc:
                errs.append(f"Syntax error in {pyf.name}: {exc}")
    return errs


def check_smoke_examples() -> List[str]:
    errs: List[str] = []
    ex_dir = SKILL_ROOT / "examples"
    if not ex_dir.exists():
        return ["Missing examples/ directory."]
    with tempfile.TemporaryDirectory(prefix="skill_smoke_") as tmpd:
        for ex_json in sorted(ex_dir.glob("*.json")):
            try:
                spec = read_json(ex_json)
                out_svg = Path(tmpd) / f"{ex_json.stem}.svg"
                res = build_diagram(spec, out_svg=out_svg)
                audit = audit_diagram(
                    svg_path=out_svg,
                    render_info={"ok": True, "renderer": "smoke_dom_only", "tier": "skipped"},
                    ir_data=res["ir"],
                    require_exports=False,
                )
                if audit["hard_blocker_count"] > 0:
                    errs.append(f"Example {ex_json.name} failed DOM QA: {audit['hard_blockers']}")
            except Exception as exc:
                errs.append(f"Example {ex_json.name} raised error: {exc}")

        # Mode B setup_kit smoke check (DOM-only, zero side effects)
        try:
            c = SetupCanvas(920, 420, title="Self-Check Mode B Smoke", subtitle="setup_kit.py")
            u1 = c.draw_bio_unit(60, 130, "Culture", kind="cell_culture", step="1", params=["37 °C"])
            u2 = c.draw_bio_unit(340, 130, "Sequencer", kind="sequencer", step="2", params=["150 bp"])
            c.draw_flow_arrow(u1, u2, modality="material", label="RNA")
            c.add_legend(y=340)
            mb_svg = Path(tmpd) / "smoke_mode_b.svg"
            c.save(mb_svg, Path(tmpd) / "smoke_prov.json")
            mb_aud = audit_diagram(svg_path=mb_svg, render_info={"ok": True, "renderer": "smoke_dom_only", "tier": "skipped"}, require_exports=False)
            if mb_aud["hard_blocker_count"] > 0:
                errs.append(f"Mode B setup_kit smoke failed DOM QA: {mb_aud['hard_blockers']}")
        except Exception as exc:
            errs.append(f"Mode B setup_kit smoke raised error: {exc}")

        # Mode C surgical_edit_svg smoke check
        try:
            ext_svg = Path(tmpd) / "smoke_ext.svg"
            ext_out = Path(tmpd) / "smoke_ext_out.svg"
            ext_svg.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="240" viewBox="0 0 600 240">'
                '<g id="layer-untouched"><rect x="0" y="0" width="600" height="240" fill="#FFFFFF"/></g>'
                '<g id="layer-edit"><text id="t1" x="60" y="120" font-size="14" fill="#0F172A">532 nm Beam</text></g></svg>\n',
                encoding="utf-8",
            )
            ed_res = surgical_edit_svg(ext_svg, {"operations": [{"op": "replace_text", "match_text": "532 nm", "new_text": "785 nm"}]}, ext_out)
            ed_diff = ed_res["svg_diff"]
            if ed_diff["untouched_xml_preservation_pct"] != 100.0 or ed_diff["collateral_damage_count"] != 0:
                errs.append(f"Mode C surgical_edit smoke failed preservation check: {ed_diff}")
        except Exception as exc:
            errs.append(f"Mode C surgical_edit smoke raised error: {exc}")
    return errs


def main() -> int:
    errors: List[str] = []
    for req in ("SKILL.md", "README.md", "SUBMISSION.md", "GITHUB_URL.txt"):
        if not (SKILL_ROOT / req).exists():
            errors.append(f"Missing required root file: {req}")

    gh_file = SKILL_ROOT / "GITHUB_URL.txt"
    if gh_file.exists():
        first_line = gh_file.read_text(encoding="utf-8").splitlines()[0].strip() if gh_file.read_text(encoding="utf-8").strip() else ""
        if not first_line.startswith("https://github.com/"):
            errors.append(f"GITHUB_URL.txt line 1 must be a valid https://github.com/ URL, got: {first_line!r}")

    if (SKILL_ROOT / "SKILL.md").exists():
        errors.extend(check_frontmatter(SKILL_ROOT / "SKILL.md"))
    errors.extend(check_package_hygiene())
    errors.extend(check_python_syntax())
    errors.extend(check_smoke_examples())

    if errors:
        print(f"[SELF_CHECK_FAIL] {len(errors)} issue(s):")
        for e in errors:
            print(f"  - {e}")
        return 1

    file_count = sum(1 for p in SKILL_ROOT.rglob("*") if p.is_file())
    total_kb = sum(p.stat().st_size for p in SKILL_ROOT.rglob("*") if p.is_file()) / 1024.0
    print(f"[SELF_CHECK_OK] files={file_count} total_kb={total_kb:.1f} py_compile=clean examples_dom_qa=pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
