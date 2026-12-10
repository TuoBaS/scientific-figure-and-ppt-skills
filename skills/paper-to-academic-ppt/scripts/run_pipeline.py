#!/usr/bin/env python3
"""One-command Harbor pipeline runner (Path A declarative build & Path B --audit-existing).

Path A (default):
  --plan /app/work/deck_plan.json -> build_academic_deck.py -> render_and_audit.py
  (produces .pptx, evidence_map, page_gold_standard, speaker_notes, PDF/PNGs, qa_report, result.json)

Path B (direct python-pptx escape hatch):
  --audit-existing --pptx /app/output/presentation.pptx
  Skips declarative build and runs the full render + 10-point QA + PDF font/image parity +
  page_gold_standard + zero-null result.json assembly on any custom/hand-edited .pptx deck.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import extract_citations, load_json, load_presentation_safe, save_json, save_text

EMU_PER_IN = 914400.0


def _pick_existing(candidates: List[Optional[str | Path]]) -> Optional[Path]:
    for c in candidates:
        if not c:
            continue
        p = Path(c)
        if p.exists():
            return p
    return None


def _run_step(script_name: str, args: List[str]) -> int:
    cmd = [sys.executable, str(SCRIPT_DIR / script_name)] + args
    proc = subprocess.run(cmd, check=False)
    return proc.returncode


def _bootstrap_existing_deck_metadata(
    pptx_path: Path,
    inspect_data: Dict[str, Any],
    tpl_path: Optional[Path],
    start_path: Optional[Path],
    out_ev_json: Path,
    out_ev_md: Path,
    out_notes_md: Path,
    out_manifest: Path,
) -> None:
    """For Path B (--audit-existing), ensure speaker_notes.md, build_manifest.json, and evidence_map exist."""
    prs = load_presentation_safe(pptx_path)
    n_slides = len(prs.slides)

    # 1. Extract speaker_notes.md directly from the PPTX if missing
    if not out_notes_md.exists():
        lines = [f"# Speaker Notes ({pptx_path.name})", ""]
        for idx, slide in enumerate(prs.slides, start=1):
            title = slide.shapes.title.text.strip() if slide.shapes.title else f"Slide {idx}"
            notes = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            lines.append(f"## Slide {idx}: {title}")
            lines.append("")
            lines.append(notes if notes else "_(No speaker notes)_")
            lines.append("")
        save_text(out_notes_md, "\n".join(lines))

    # 2. Build a truthful build_manifest.json if missing
    if not out_manifest.exists():
        manifest = {
            "mode": "audit_existing",
            "output_pptx": str(pptx_path),
            "evidence_map_json": str(out_ev_json) if out_ev_json.exists() else None,
            "evidence_map_md": str(out_ev_md) if out_ev_md.exists() else None,
            "speaker_notes_md": str(out_notes_md),
            "template_path": str(tpl_path) if tpl_path else None,
            "starting_deck_path": str(start_path) if start_path else None,
            "slide_count": n_slides,
            "slide_width_in": round(prs.slide_width / EMU_PER_IN, 3),
            "slide_height_in": round(prs.slide_height / EMU_PER_IN, 3),
            "built_slides": [
                {
                    "slide_number": idx,
                    "title": slide.shapes.title.text.strip() if slide.shapes.title else f"Slide {idx}",
                    "layout_used": slide.slide_layout.name if slide.slide_layout else None,
                    "figures": [],
                }
                for idx, slide in enumerate(prs.slides, start=1)
            ],
            "change_records": [
                {
                    "slide_number": None,
                    "action": "direct_pptx_edit_or_build",
                    "before": str(start_path or tpl_path or "custom_pptx"),
                    "after": f"{n_slides} editable slides verified via --audit-existing",
                    "reason": "Direct python-pptx authoring/adaptation audited through full render + 10-point QA pipeline.",
                }
            ],
            "warnings": [],
        }
        save_json(out_manifest, manifest)

    # 3. If evidence_map.json is still missing, synthesize from slide citations + p. X cues + paper catalog
    if not out_ev_json.exists():
        papers = inspect_data.get("papers") or []
        p0 = papers[0] if papers else {}
        cat_page = {
            c["canonical_base"].lower(): c["page"]
            for c in p0.get("figure_table_catalog", [])
            if c.get("canonical_base") and c.get("page")
        }
        ev_slides: List[Dict[str, Any]] = []
        for idx, slide in enumerate(prs.slides, start=1):
            title = slide.shapes.title.text.strip() if slide.shapes.title else f"Slide {idx}"
            texts = []
            for sh in slide.shapes:
                if sh.has_text_frame and sh.text_frame.text.strip():
                    texts.append(sh.text_frame.text.strip())
                elif sh.has_table:
                    for row in sh.table.rows:
                        texts.append(" ".join(c.text.strip() for c in row.cells))
            notes = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            combined = "\n".join(texts) + "\n" + notes

            items: List[Dict[str, Any]] = []
            seen = set()
            for cit in extract_citations(combined):
                pg = cat_page.get(cit["canonical_base"].lower())
                key = (cit["canonical"].lower(), pg)
                if key not in seen:
                    seen.add(key)
                    it: Dict[str, Any] = {
                        "source_type": "table" if "Table" in cit["kind"] else "figure",
                        "label": cit["canonical"],
                        "attribution": "this_paper",
                    }
                    if pg is not None:
                        it["page"] = pg
                    items.append(it)
            for pg_m in re.finditer(r"(?:\bpp?\.|page|第)\s*(\d+)", combined, re.IGNORECASE):
                pg_i = int(pg_m.group(1))
                max_p = int(p0.get("page_count") or 0)
                if max_p == 0 or 1 <= pg_i <= max_p:
                    key = ("page", pg_i)
                    if key not in seen:
                        seen.add(key)
                        items.append({"source_type": "section", "page": pg_i, "attribution": "this_paper"})
            ev_slides.append(
                {
                    "slide_number": idx,
                    "slide_id": f"S{idx:02d}",
                    "narrative_role": "title" if idx == 1 else "content",
                    "claim": title,
                    "layout": slide.slide_layout.name if slide.slide_layout else "custom",
                    "evidence_items": items,
                    "uncertainty_or_conditions": "",
                }
            )
        ev_doc = {
            "paper_title": (p0.get("metadata") or {}).get("title") or pptx_path.stem,
            "source_pdf": p0.get("path") or "",
            "total_slides": n_slides,
            "slides": ev_slides,
        }
        save_json(out_ev_json, ev_doc)
        md_lines = [
            f"# Page-Level Evidence Map ({pptx_path.name})",
            "",
            "| Slide | Claim | Source Locators |",
            "|---:|---|---|",
        ]
        for s in ev_slides:
            locs = "; ".join(
                ", ".join(p for p in [it.get("label"), f"p. {it['page']}" if it.get("page") else None] if p)
                for it in s["evidence_items"]
            ) or "(unmapped)"
            md_lines.append(f"| {s['slide_number']} | {s['claim'].replace('|', '/')} | {locs.replace('|', '/')} |")
        save_text(out_ev_md, "\n".join(md_lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run full build -> gold standard -> render -> QA -> result.json pipeline (Path A) or audit an existing PPTX (Path B --audit-existing)."
    )
    parser.add_argument("--plan", type=str, default=None, help="Path to deck_plan.json (required unless --audit-existing).")
    parser.add_argument("--audit-existing", action="store_true", help="Path B: skip build_academic_deck.py and audit/render/package an existing .pptx.")
    parser.add_argument("--pptx", type=str, default=None, help="Path to existing .pptx (required with --audit-existing).")
    parser.add_argument("--evidence-map", type=str, default=None, help="Optional explicit evidence_map.json (used with --audit-existing).")
    parser.add_argument("--build-manifest", type=str, default=None, help="Optional explicit build_manifest.json (used with --audit-existing).")
    parser.add_argument("--notes-md", type=str, default=None, help="Optional explicit speaker_notes.md (used with --audit-existing).")
    parser.add_argument("--case-json", type=str, default=None, help="Path to Harbor /input/case.json.")
    parser.add_argument("--input-dir", type=str, default=None, help="Optional input dir (/input) for auto-discovery.")
    parser.add_argument("--work-dir", type=str, default="/app/work", help="Working dir containing inspect/ & assets/.")
    parser.add_argument("--out-dir", type=str, required=True, help="Final output directory (e.g. /app/output).")
    parser.add_argument("--template", type=str, default=None, help="Explicit .pptx template path override.")
    parser.add_argument("--starting-deck", type=str, default=None, help="Explicit starting .pptx deck path override.")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Explicit assets_manifest.json override.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Explicit inspection_report.json override.")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="Optional custom output_contract overrides JSON.")
    parser.add_argument("--pptx-name", type=str, default="presentation.pptx", help="Output PPTX filename inside --out-dir (Path A).")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Optional pre-rendered PDF override.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice rendering (QA structural checks still run).")
    parser.add_argument("--dpi", type=int, default=150, help="Preview PNG render DPI (default: 150).")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty note (repeatable).")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    plan_path = Path(args.plan) if args.plan else None
    if not args.audit_existing:
        if not plan_path or not plan_path.exists():
            print(f"[run_pipeline] ERROR: --plan deck_plan.json is required unless --audit-existing is set.", file=sys.stderr)
            return 2

    plan: Dict[str, Any] = load_json(plan_path) if (plan_path and plan_path.exists()) else {}
    case_path = _pick_existing([args.case_json, Path(args.input_dir) / "case.json" if args.input_dir else None])
    case_data: Dict[str, Any] = load_json(case_path) if case_path else {}

    inspect_path = _pick_existing(
        [
            args.inspect_report,
            work_dir / "inspect" / "inspection_report.json",
            work_dir / "inspection_report.json",
        ]
    )
    inspect_data: Dict[str, Any] = load_json(inspect_path) if inspect_path else {}

    assets_manifest_path = _pick_existing(
        [
            args.assets_manifest,
            work_dir / "assets" / "assets_manifest.json",
            work_dir / "assets_manifest.json",
        ]
    )
    extra_fields_path = _pick_existing(
        [
            args.extra_result_fields,
            work_dir / "extra_contract_fields.json",
        ]
    )

    # Auto-resolve template & starting_deck
    tpl_path = _pick_existing(
        [
            args.template,
            plan.get("template_path"),
            (inspect_data.get("template") or {}).get("path"),
        ]
    )
    start_path = _pick_existing(
        [
            args.starting_deck,
            plan.get("starting_deck_path"),
            (inspect_data.get("starting_deck") or {}).get("path"),
        ]
    )

    if args.input_dir and not tpl_path and not start_path:
        inp = Path(args.input_dir)
        if inp.exists():
            pptxs = sorted(list(inp.rglob("*.pptx")) + list(inp.rglob("*.potx")))
            for p in pptxs:
                low = p.name.lower()
                if any(k in low for k in ("template", "master", "theme", "模板")):
                    tpl_path = tpl_path or p
                elif any(k in low for k in ("draft", "start", "deck", "slide", "原稿", "初稿")):
                    start_path = start_path or p
            if not tpl_path and pptxs and str(plan.get("mode", "create")).lower() != "edit":
                tpl_path = pptxs[0]

    out_gold_json = out_dir / "page_gold_standard.json"
    out_gold_md = out_dir / "page_gold_standard.md"
    out_qa = out_dir / "qa_report.json"
    out_result = out_dir / "result.json"
    preview_dir = out_dir / "previews"

    if args.audit_existing:
        existing_pptx = _pick_existing([args.pptx, out_dir / args.pptx_name])
        if not existing_pptx:
            print("[run_pipeline] ERROR: --audit-existing requires an existing --pptx file.", file=sys.stderr)
            return 2
        out_pptx = existing_pptx
        out_pdf = out_dir / (out_pptx.stem + ".pdf")
        out_ev_json = _pick_existing([args.evidence_map, out_dir / "evidence_map.json", work_dir / "evidence_map.json"]) or (out_dir / "evidence_map.json")
        out_ev_md = out_ev_json.with_suffix(".md")
        out_notes_md = _pick_existing([args.notes_md, out_dir / "speaker_notes.md"]) or (out_dir / "speaker_notes.md")
        out_manifest = _pick_existing([args.build_manifest, work_dir / "build_manifest.json"]) or (work_dir / "build_manifest.json")

        _bootstrap_existing_deck_metadata(
            pptx_path=out_pptx,
            inspect_data=inspect_data,
            tpl_path=tpl_path,
            start_path=start_path,
            out_ev_json=out_ev_json,
            out_ev_md=out_ev_md,
            out_notes_md=out_notes_md,
            out_manifest=out_manifest,
        )
    else:
        assert plan_path is not None
        out_pptx = out_dir / args.pptx_name
        out_pdf = out_pptx.with_suffix(".pdf")
        out_ev_json = out_dir / "evidence_map.json"
        out_ev_md = out_dir / "evidence_map.md"
        out_notes_md = out_dir / "speaker_notes.md"
        out_manifest = work_dir / "build_manifest.json"

        build_args = [
            "--plan", str(plan_path),
            "--out-pptx", str(out_pptx),
            "--out-evidence-json", str(out_ev_json),
            "--out-evidence-md", str(out_ev_md),
            "--out-notes-md", str(out_notes_md),
            "--out-manifest", str(out_manifest),
        ]
        if tpl_path:
            build_args += ["--template", str(tpl_path)]
        if start_path:
            build_args += ["--starting-deck", str(start_path)]
        if assets_manifest_path:
            build_args += ["--assets-manifest", str(assets_manifest_path)]

        rc_build = _run_step("build_academic_deck.py", build_args)
        if rc_build != 0:
            print(f"[run_pipeline] ERROR: build_academic_deck.py exited {rc_build}", file=sys.stderr)
            return rc_build

    # Render previews + 10-point QA + page gold standard + result.json
    cons = plan.get("constraints") or {}
    min_sl = cons.get("min_slides") or case_data.get("min_slides")
    max_sl = cons.get("max_slides") or case_data.get("max_slides")
    dur = plan.get("duration_minutes") or case_data.get("duration_minutes")

    audit_args = [
        "--pptx", str(out_pptx),
        "--evidence-map", str(out_ev_json),
        "--build-manifest", str(out_manifest),
        "--out-pdf", str(out_pdf),
        "--preview-dir", str(preview_dir),
        "--out-qa", str(out_qa),
        "--out-gold-json", str(out_gold_json),
        "--out-gold-md", str(out_gold_md),
        "--notes-md", str(out_notes_md),
        "--out-result-json", str(out_result),
        "--dpi", str(args.dpi),
    ]
    if inspect_path:
        audit_args += ["--inspect-report", str(inspect_path)]
    if tpl_path:
        audit_args += ["--template", str(tpl_path)]
    if start_path:
        audit_args += ["--starting-deck", str(start_path)]
    if case_path:
        audit_args += ["--case-json", str(case_path)]
    if extra_fields_path:
        audit_args += ["--extra-result-fields", str(extra_fields_path)]
    if args.existing_pdf:
        audit_args += ["--existing-pdf", args.existing_pdf]
    if args.skip_render:
        audit_args.append("--skip-render")
    if min_sl is not None:
        audit_args += ["--min-slides", str(int(min_sl))]
    if max_sl is not None:
        audit_args += ["--max-slides", str(int(max_sl))]
    if dur is not None:
        audit_args += ["--duration-minutes", str(float(dur))]
    for u in args.uncertainty:
        audit_args += ["--uncertainty", u]

    rc_audit = _run_step("render_and_audit.py", audit_args)
    print(f"[run_pipeline] Done -> {out_result} (exit={rc_audit})")
    return rc_audit


if __name__ == "__main__":
    raise SystemExit(main())
