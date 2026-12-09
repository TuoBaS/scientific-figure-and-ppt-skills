#!/usr/bin/env python3
"""One-command Harbor pipeline: Path A (declarative spec) and Path B (--audit-existing custom Matplotlib outputs)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit_and_package import assemble_result_json, audit_figure_outputs, generate_gold_standard_reports
from chart_engine import render_chart_figure
from common_io import discover_fonts, export_figure_pptx, has_cjk, inspect_svg, load_json, normalize_figure_spec, sha256_file
from diagram_engine import render_diagram_figure
from edit_engine import render_edit_figure


def _parse_extra_fields(raw: Optional[str], work_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    merged: Dict[str, Any] = {}
    if work_dir is not None:
        auto_path = Path(work_dir) / "extra_contract_fields.json"
        if auto_path.exists() and auto_path.is_file():
            try:
                loaded = load_json(auto_path)
                if isinstance(loaded, dict):
                    merged.update(loaded)
            except Exception:
                pass
    if raw:
        s = raw.strip()
        if s.startswith("@"):
            obj = load_json(Path(s[1:]))
        elif Path(s).exists() and Path(s).is_file():
            obj = load_json(Path(s))
        else:
            obj = json.loads(s)
        if isinstance(obj, dict):
            merged.update(obj)
    return merged or None


def _parse_list_arg(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    s = raw.strip()
    if s.startswith("["):
        arr = json.loads(s)
        return [str(x).strip() for x in arr if str(x).strip()]
    return [tok.strip() for tok in s.split(",") if tok.strip()]


def _pick_existing(explicit: Optional[str], output_dir: Path, patterns: List[str]) -> Optional[str]:
    if explicit:
        return str(Path(explicit))
    for pat in patterns:
        matches = sorted(output_dir.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)
        for m in matches:
            if m.is_file() and m.stat().st_size > 0:
                return str(m)
    return None


def run_audit_existing(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    svg_path: Optional[str] = None,
    pdf_path: Optional[str] = None,
    png_path: Optional[str] = None,
    script_path: Optional[str] = None,
    mapping_path: Optional[str] = None,
    title: str = "",
    caption: str = "",
    journal: str = "nature",
    required_entities: Optional[List[str]] = None,
    source_files: Optional[List[str]] = None,
    extra_fields: Optional[Dict[str, Any]] = None,
    export_pptx: bool = False,
) -> Dict[str, Any]:
    """Path B: Audit and package custom Matplotlib / bespoke figure deliverables already written to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    svg_sel = _pick_existing(svg_path, output_dir, ["*.svg"])
    pdf_sel = _pick_existing(pdf_path, output_dir, ["*.pdf"])
    png_sel = _pick_existing(png_path, output_dir, ["*.png"])
    script_sel = _pick_existing(script_path, output_dir, ["plot_reproduce.py", "*.py"])
    map_sel = _pick_existing(mapping_path, output_dir, ["source_data_mapping.json", "*mapping*.json"])

    mapping_doc: Dict[str, Any] = {"mode": "custom", "source_files": [], "element_count": 0, "elements": []}
    if map_sel and Path(map_sel).exists():
        try:
            loaded_m = load_json(Path(map_sel))
            if isinstance(loaded_m, dict):
                mapping_doc = loaded_m
                mapping_doc.setdefault("elements", [])
                mapping_doc.setdefault("element_count", len(mapping_doc["elements"]))
                mapping_doc.setdefault("source_files", [])
        except Exception:
            pass

    if not mapping_doc.get("source_files"):
        src_list: List[Dict[str, str]] = []
        cand_files = [Path(f) for f in (source_files or [])]
        if not cand_files and input_dir.exists():
            for p in sorted(input_dir.rglob("*")):
                if p.is_file() and p.name not in {"case.json", "task.md"} and p.suffix.lower() in {".csv", ".tsv", ".xlsx", ".json", ".pdf", ".md", ".svg", ".py"}:
                    cand_files.append(p)
        for p in cand_files:
            rp = p if p.exists() else (input_dir / p)
            if rp.exists() and rp.is_file():
                src_list.append({"filename": rp.name, "sha256": sha256_file(rp)})
        mapping_doc["source_files"] = src_list

    svg_cjk = False
    if svg_sel and Path(svg_sel).exists():
        svg_cjk = bool(inspect_svg(Path(svg_sel)).get("contains_cjk"))
    need_cjk = svg_cjk or has_cjk(title) or has_cjk(caption) or has_cjk(required_entities or [])
    font_info = discover_fonts(preset_name=journal, need_cjk=need_cjk)

    basename = Path(svg_sel).stem if svg_sel else (Path(png_sel).stem if png_sel else "figure_main")
    case_id = ""
    if (input_dir / "case.json").exists():
        try:
            cobj = load_json(input_dir / "case.json")
            case_id = str(cobj.get("case_id") or cobj.get("id") or "")
        except Exception:
            pass

    spec: Dict[str, Any] = {
        "mode": "custom",
        "case_id": case_id or input_dir.name,
        "title": title or basename,
        "caption": caption,
        "journal": journal,
        "palette": "okabe_ito",
        "source_files": [s["filename"] for s in mapping_doc.get("source_files", []) if isinstance(s, dict) and s.get("filename")],
        "required_entities": required_entities or [],
        "export": {"basename": basename, "formats": ["svg", "pdf", "png"], "dpi": 300, "transparent": False, "colorspace": "RGB"},
    }
    render_res: Dict[str, Any] = {
        "backend": "custom_matplotlib",
        "exports": {
            "svg": svg_sel or "",
            "pdf": pdf_sel or "",
            "png": png_sel or "",
            "reproduce_script": script_sel or "",
            "source_data_mapping": map_sel or "",
        },
        "font_info": font_info,
        "panel_audits": [],
        "mapping": mapping_doc,
        "warnings": [],
        "dpi": 300,
    }
    if export_pptx and png_sel and Path(png_sel).exists():
        pp = output_dir / f"{basename}.pptx"
        src_h = {s["filename"]: s.get("sha256", "") for s in mapping_doc.get("source_files", []) if isinstance(s, dict) and s.get("filename")}
        ok_p, msg_p = export_figure_pptx(Path(png_sel), pp, title=spec["title"], caption=caption, source_hashes=src_h)
        if ok_p:
            render_res["exports"]["pptx"] = msg_p
        else:
            render_res["warnings"].append({"code": "OPTIONAL_EXPORT_UNAVAILABLE", "message": f"Optional PPTX export skipped ({msg_p})."})

    qa_report = audit_figure_outputs(spec, render_res, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    gold_paths = generate_gold_standard_reports(spec, render_res, qa_report, output_dir=output_dir)
    result_doc, contract_gaps = assemble_result_json(
        spec=spec,
        render_result=render_res,
        qa_report=qa_report,
        gold_paths=gold_paths,
        input_dir=input_dir,
        output_dir=output_dir,
        extra_fields=extra_fields,
    )
    return {
        "spec": spec,
        "render": render_res,
        "qa": qa_report,
        "gold": gold_paths,
        "result": result_doc,
        "contract_gaps": contract_gaps,
    }


def run_pipeline(
    spec_path: Path,
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    extra_fields: Optional[Dict[str, Any]] = None,
    export_pptx: bool = False,
) -> Dict[str, Any]:
    raw_spec = load_json(spec_path)
    spec = normalize_figure_spec(raw_spec)
    if export_pptx and "pptx" not in spec["export"]["formats"]:
        spec["export"]["formats"].append("pptx")
    mode = spec["mode"]

    if mode == "chart":
        render_res = render_chart_figure(spec, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    elif mode == "diagram":
        render_res = render_diagram_figure(spec, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    elif mode == "edit":
        render_res = render_edit_figure(spec, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    else:
        raise ValueError(f"Unsupported mode: '{mode}'")

    qa_report = audit_figure_outputs(spec, render_res, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
    gold_paths = generate_gold_standard_reports(spec, render_res, qa_report, output_dir=output_dir)
    result_doc, contract_gaps = assemble_result_json(
        spec=spec,
        render_result=render_res,
        qa_report=qa_report,
        gold_paths=gold_paths,
        input_dir=input_dir,
        output_dir=output_dir,
        extra_fields=extra_fields,
    )
    return {
        "spec": spec,
        "render": render_res,
        "qa": qa_report,
        "gold": gold_paths,
        "result": result_doc,
        "contract_gaps": contract_gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run end-to-end scientific figure generation/editing or Path B --audit-existing QA pipeline.")
    parser.add_argument("--spec", default=None, help="Path to figure_spec.json (Path A).")
    parser.add_argument("--audit-existing", action="store_true", help="Path B: audit and package already-generated SVG/PDF/PNG/script outputs.")
    parser.add_argument("--svg", default=None, help="Path B explicit SVG path (auto-discovered in output-dir if omitted).")
    parser.add_argument("--pdf", default=None, help="Path B explicit PDF path (auto-discovered in output-dir if omitted).")
    parser.add_argument("--png", default=None, help="Path B explicit PNG path (auto-discovered in output-dir if omitted).")
    parser.add_argument("--script", default=None, help="Path B explicit reproducible script path (auto-discovered if omitted).")
    parser.add_argument("--mapping", default=None, help="Path B explicit source_data_mapping.json path.")
    parser.add_argument("--title", default="", help="Path B figure title.")
    parser.add_argument("--caption", default="", help="Path B figure caption / provenance note.")
    parser.add_argument("--journal", default="nature", help="Path B journal preset name.")
    parser.add_argument("--required-entities", default=None, help="Path B comma-separated or JSON array of required scientific entity names.")
    parser.add_argument("--source-files", default=None, help="Path B comma-separated list of source data/document paths.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json and source materials.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory.")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory for deliverables and result.json.")
    parser.add_argument("--extra-result-fields", default=None, help="JSON object string or @path.json of extra output_contract fields (also auto-loads work_dir/extra_contract_fields.json).")
    parser.add_argument("--export-pptx", action="store_true", help="Also emit an editable 16:9 PowerPoint slide (.pptx) when python-pptx is available.")
    args = parser.parse_args()

    extra = _parse_extra_fields(args.extra_result_fields, work_dir=Path(args.work_dir))
    if args.audit_existing:
        out = run_audit_existing(
            input_dir=Path(args.input_dir),
            work_dir=Path(args.work_dir),
            output_dir=Path(args.output_dir),
            svg_path=args.svg,
            pdf_path=args.pdf,
            png_path=args.png,
            script_path=args.script,
            mapping_path=args.mapping,
            title=args.title,
            caption=args.caption,
            journal=args.journal,
            required_entities=_parse_list_arg(args.required_entities),
            source_files=_parse_list_arg(args.source_files),
            extra_fields=extra,
            export_pptx=args.export_pptx,
        )
    else:
        if not args.spec:
            parser.error("Provide --spec <figure_spec.json> (Path A) or --audit-existing (Path B).")
        out = run_pipeline(
            spec_path=Path(args.spec),
            input_dir=Path(args.input_dir),
            work_dir=Path(args.work_dir),
            output_dir=Path(args.output_dir),
            extra_fields=extra,
            export_pptx=args.export_pptx,
        )

    qa = out["qa"]
    res = out["result"]
    gaps = out["contract_gaps"]

    print(f"[PIPELINE_{'PASS' if qa['passed'] else 'PARTIAL'}] case_id={res['case_id']} mode={res['mode']} status={res['status']}")
    print(f"  checkpoints={qa['checkpoints']}")
    print(f"  verified_elements={qa['verified_data_elements']}/{qa['total_mapped_elements']} svg_texts={qa['svg_forensics'].get('text_count')} png={qa['png_visual'].get('width_px')}x{qa['png_visual'].get('height_px')}@{qa['png_visual'].get('dpi')}dpi")
    print(f"  svg -> {out['render']['exports'].get('svg')}")
    print(f"  pdf -> {out['render']['exports'].get('pdf')}")
    print(f"  png -> {out['render']['exports'].get('png')}")
    print(f"  gold_md -> {out['gold']['md']}")
    print(f"  result_json -> {Path(args.output_dir) / 'result.json'}")
    for b in qa["hard_blockers"]:
        print(f"  [HARD_BLOCKER:{b['code']}] {b['message']}")
    for w in qa["warnings"]:
        print(f"  [ADVISORY:{w.get('code','WARN')}] {w.get('message','')}")
    if gaps:
        print(f"[CONTRACT_GAP] Unmapped output_contract field(s): {gaps} — pass --extra-result-fields to populate exact values.")

    # Exit 0 whenever hard_blocker_count == 0 (advisory warnings never fail exit code)
    return 0 if qa["hard_blocker_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
