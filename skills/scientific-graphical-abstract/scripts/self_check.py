#!/usr/bin/env python3
"""Standalone Skill submission hygiene, syntax, UTF-8, LF, privacy, and schema validator (zero side effects)."""

from __future__ import annotations

import argparse
import json
import py_compile
import re
import sys
import tempfile
from pathlib import Path
from typing import List, Tuple

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
FORBIDDEN_EXTS = {".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".pdf", ".svg", ".zip", ".exe", ".dll", ".so"}
PRIVACY_PATTERNS = [
    re.compile(r"[A-Za-z]:\\Users\\", re.IGNORECASE),
    re.compile(r"/Users/[A-Za-z0-9_.-]+/", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
]


def check_submission(root: Path) -> Tuple[bool, List[str], List[str]]:
    errors: List[str] = []
    infos: List[str] = []

    if not root.exists() or not root.is_dir():
        return False, [f"Submission directory not found: {root}"], infos

    files: List[Path] = []
    total_bytes = 0
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            errors.append(f"Symlink forbidden: {p.relative_to(root)}")
            continue
        if "__pycache__" in p.parts:
            errors.append(f"__pycache__ directory forbidden: {p.relative_to(root)}")
            continue
        if p.is_file():
            files.append(p)
            sz = p.stat().st_size
            total_bytes += sz
            rel = str(p.relative_to(root)).replace("\\", "/")
            if p.suffix.lower() in FORBIDDEN_EXTS:
                errors.append(f"Forbidden binary/output file in submission: {rel}")
            if sz > MAX_FILE_BYTES:
                errors.append(f"File exceeds 500 KB ({sz} bytes): {rel}")

    if len(files) > MAX_FILES:
        errors.append(f"Too many files ({len(files)} > {MAX_FILES})")
    if total_bytes > MAX_TOTAL_BYTES:
        errors.append(f"Total size exceeds 2 MB ({total_bytes} bytes)")

    for req in ("SKILL.md", "README.md", "SUBMISSION.md"):
        if not (root / req).is_file():
            errors.append(f"Missing required root file: {req}")

    # Validate SKILL.md YAML frontmatter
    skill_md = root / "SKILL.md"
    if skill_md.is_file():
        stext = skill_md.read_text(encoding="utf-8", errors="strict")
        if not stext.startswith("---\n"):
            errors.append("SKILL.md must start with Unix LF YAML frontmatter '---'.")
        else:
            fm_end = stext.find("\n---\n", 4)
            if fm_end == -1:
                errors.append("SKILL.md YAML frontmatter closing '---' not found.")
            else:
                fm = stext[4:fm_end]
                if not re.search(r"^name:\s*\S+", fm, re.MULTILINE):
                    errors.append("SKILL.md frontmatter missing 'name:' field.")
                if not re.search(r"^description:\s*\S+", fm, re.MULTILINE):
                    errors.append("SKILL.md frontmatter missing 'description:' field.")
        if skill_md.stat().st_size > 10 * 1024:
            infos.append(f"Notice: SKILL.md is {skill_md.stat().st_size} bytes (recommended <= 9 KB).")

    # Validate UTF-8, Unix LF on .py, privacy scan, JSON validity, and temp-dir py_compile
    with tempfile.TemporaryDirectory(prefix="ga_selfcheck_") as tmpd:
        for p in files:
            rel = str(p.relative_to(root)).replace("\\", "/")
            raw = p.read_bytes()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                errors.append(f"Invalid UTF-8 in {rel}: {exc}")
                continue

            if p.suffix.lower() == ".py":
                if b"\r\n" in raw:
                    errors.append(f"CRLF line endings found in Python file (must be LF): {rel}")
                try:
                    cfile = Path(tmpd) / (p.stem + ".pyc")
                    py_compile.compile(str(p), cfile=str(cfile), doraise=True)
                except py_compile.PyCompileError as exc:
                    errors.append(f"Python syntax error in {rel}: {exc}")

            if p.suffix.lower() == ".json":
                try:
                    json.loads(text)
                except Exception as exc:
                    errors.append(f"Invalid JSON in {rel}: {exc}")

            for pat in PRIVACY_PATTERNS:
                if pat.search(text) and p.name != "self_check.py":
                    errors.append(f"Privacy pattern '{pat.pattern}' matched in {rel}")

    infos.append(f"Checked {len(files)} files, {total_bytes:,} bytes total ({total_bytes / 1024:.1f} KB).")
    return len(errors) == 0, errors, infos


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Graphical Abstract Skill submission hygiene.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent), help="Submission root directory.")
    args = parser.parse_args()

    ok, errors, infos = check_submission(Path(args.root))
    for i in infos:
        print(f"[INFO] {i}")
    for e in errors:
        print(f"[FAIL] {e}")
    if ok:
        print("[PASS] Submission hygiene and compilation checks passed cleanly.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
