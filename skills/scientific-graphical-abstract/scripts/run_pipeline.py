#!/usr/bin/env python3
"""1-Command Harbor Pipeline: build/edit editable SVG -> render PDF/PNG/TOC -> QA audit -> result.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_ga_svg import build_graphical_abstract  # noqa: E402
from edit_ga_svg import apply_surgical_edits  # noqa: E402
from ga_common import normalize_spec, read_json, write_json, write_text_lf  # noqa: E402
from render_and_audit import audit_graphical_abstract, write_gold_standard_files  # noqa: E402


def _extract_contract_fields(case_data: Dict[str, Any]) -> List[str]:
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        if isinstance(oc.get("required_fields"), list):
            return [str(x) for x in oc["required_fields"]]
        if isinstance(oc.get("fields"), list):
            return [str(x) for x in oc["fields"]]
        if isinstance(oc.get("fields"), dict):
            return list(oc["fields"].keys())
        if isinstance(oc.get("properties"), dict):
            return list(oc["properties"].keys())
        return [k for k in oc.keys() if k not in ("schema_version", "description", "format")]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def assemble_result_json(
    case_id: str,
    mode: str,
    spec: Dict[str, Any],
    audit: Dict[str, Any],
    provenance_map: Dict[str, Any],
    change_records: List[Dict[str, Any]],
    svg_diff: Optional[Dict[str, Any]],
    out_dir: Path,
    case_data: Optional[Dict[str, Any]] = None,
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Assemble Harbor result.json ensuring ZERO null required output_contract fields."""
    deliv = audit["deliverables"]
    m = audit.get("metrics", {})
    sources = list(provenance_map.get("sources") or spec.get("sources") or [])
    uncertainty = list(provenance_map.get("uncertainty") or spec.get("uncertainty") or [])
    limitations = [f"{b['code']}: {b['message']}" for b in audit.get("hard_blockers", [])]
    if not uncertainty and limitations:
        uncertainty = list(limitations)

    gold_json_path = str(out_dir / "figure_gold_standard.json")
    gold_md_path = str(out_dir / "figure_gold_standard.md")
    prov_path = str(out_dir / "provenance_map.json")
    audit_path = str(out_dir / "audit_report.json")

    summary_text = (
        f"Graphical Abstract ({mode} mode, preset={audit['journal_preset']}) "
        f"{'passed all hard QA gates' if audit['passed'] else 'completed partially with blockers'}: "
        f"{m.get('editable_text_count', 0)} editable text nodes, {m.get('named_layer_count', 0)} named layers, "
        f"{m.get('total_editorial_words', 0)} editorial words, renderer={audit['render'].get('backend')}."
    )

    artifacts_dict = {
        "editable_svg": deliv.get("svg"),
        "exported_pdf": deliv.get("pdf"),
        "exported_png": deliv.get("png"),
        "toc_thumbnail_png": deliv.get("toc_thumb_png"),
        "grayscale_preview_png": deliv.get("grayscale_png"),
        "provenance_map_json": prov_path,
        "audit_report_json": audit_path,
        "figure_gold_standard_json": gold_json_path,
        "figure_gold_standard_md": gold_md_path,
    }
    if svg_diff:
        artifacts_dict["svg_diff_json"] = str(out_dir / "svg_diff.json")
        artifacts_dict["change_records_json"] = str(out_dir / "change_records.json")

    # Clean list of existing artifact paths
    artifact_list = [v for v in artifacts_dict.values() if v]

    export_check = {
        "backend": audit["render"].get("backend"),
        "pdf_ok": audit["render"].get("pdf_ok"),
        "png_ok": audit["render"].get("png_ok"),
        "png_width_px": audit["render"].get("png_width_px"),
        "png_height_px": audit["render"].get("png_height_px"),
        "target_dpi": audit["render"].get("target_dpi"),
        "aspect_ratio": m.get("actual_aspect_ratio"),
        "toc_min_font_px": m.get("effective_toc_min_font_px"),
        "accessibility": m.get("accessibility"),
    }

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": audit["status"],
        "mode": mode,
        "title": spec.get("title") or "Graphical Abstract",
        "summary": summary_text,
        "journal_preset": audit["journal_preset"],
        "editable_source": deliv.get("svg") or "",
        "exported_pdf": deliv.get("pdf") or "",
        "exported_png": deliv.get("png") or "",
        "toc_thumbnail_png": deliv.get("toc_thumb_png") or "",
        "grayscale_preview_png": deliv.get("grayscale_png") or "",
        "artifacts": artifacts_dict,
        "export_check": export_check,
        "qa_summary": {
            "passed": audit["passed"],
            "hard_blocker_count": audit["hard_blocker_count"],
            "warning_count": audit["warning_count"],
            "hard_blocker_codes": audit["hard_blocker_codes"],
            "warnings": audit["warnings"],
        },
        "figure_gold_standard": gold_json_path,
        "provenance_map": prov_path,
        "sources": sources,
        "uncertainty": uncertainty,
        "limitations": limitations,
        "change_records": change_records,
        "svg_diff": svg_diff or {"mode": "create", "note": "Created fresh layered SVG from source materials."},
        "version": "1.0.0",
    }

    # Semantic alias map for dynamic Harbor output_contract keys
    alias_map: Dict[str, Any] = {
        "id": case_id,
        "case_id": case_id,
        "status": audit["status"],
        "run_status": audit["status"],
        "mode": mode,
        "summary": summary_text,
        "main_result": summary_text,
        "result": summary_text,
        "conclusion": spec.get("takeaway_conclusion") or summary_text,
        "editable_source": deliv.get("svg") or "",
        "editable_svg": deliv.get("svg") or "",
        "source_svg": deliv.get("svg") or "",
        "svg_path": deliv.get("svg") or "",
        "svg_file": deliv.get("svg") or "",
        "source_file": deliv.get("svg") or "",
        "exported_pdf": deliv.get("pdf") or "",
        "pdf_path": deliv.get("pdf") or "",
        "pdf_file": deliv.get("pdf") or "",
        "exported_png": deliv.get("png") or "",
        "png_path": deliv.get("png") or "",
        "png_file": deliv.get("png") or "",
        "preview_png": deliv.get("png") or "",
        "toc_preview": deliv.get("toc_thumb_png") or "",
        "toc_thumbnail": deliv.get("toc_thumb_png") or "",
        "grayscale_preview": deliv.get("grayscale_png") or "",
        "artifacts": artifacts_dict,
        "deliverables": artifacts_dict,
        "output_files": artifact_list,
        "exported_files": artifact_list,
        "exports": export_check,
        "export_check": export_check,
        "export_report": export_check,
        "export_verification": export_check,
        "qa_report": audit_path,
        "qa_summary": result["qa_summary"],
        "quality_checks": result["qa_summary"],
        "gold_standard": gold_json_path,
        "figure_gold_standard": gold_json_path,
        "sources": sources,
        "evidence": sources,
        "provenance": provenance_map.get("elements", []),
        "provenance_map": prov_path,
        "element_sources": provenance_map.get("elements", []),
        "data_mapping": [e for e in provenance_map.get("elements", []) if e.get("kind") in ("mini_chart", "kpi")],
        "visual_encoding": {
            "palette": spec.get("palette", "nature_biomed"),
            "layout": m.get("layout", spec.get("layout", "auto")),
            "legend": spec.get("legend", []),
            "conditions": spec.get("conditions", []),
            "scale_bar": spec.get("scale_bar") or {},
        },
        "entities": [
            {"panel": p["id"], "title": p["title"], "motif": (p.get("motif") or {}).get("labels", [])}
            for p in spec.get("panels", [])
        ],
        "change_records": change_records,
        "edit_log": change_records,
        "modification_records": change_records,
        "svg_diff": result["svg_diff"],
        "uncertainty": uncertainty,
        "uncertainties": uncertainty,
        "limitations": limitations,
        "warnings": audit["warnings"],
        "hard_blockers": audit["hard_blockers"],
        "version": "1.0.0",
        "dimensions": {"width_px": m.get("svg_width_px"), "height_px": m.get("svg_height_px"), "dpi": audit["render"].get("target_dpi")},
        "journal_preset": audit["journal_preset"],
    }

    if isinstance(extra_fields, dict):
        for k, v in extra_fields.items():
            if v is not None:
                result[k] = v
                alias_map[k] = v

    contract_fields = _extract_contract_fields(case_data or {})
    gaps: List[str] = []
    for field in contract_fields:
        if field in result and result[field] is not None:
            continue
        norm_f = field.strip().lower().replace("-", "_").replace(" ", "_")
        if field in alias_map and alias_map[field] is not None:
            result[field] = alias_map[field]
        elif norm_f in alias_map and alias_map[norm_f] is not None:
            result[field] = alias_map[norm_f]
        else:
            gaps.append(field)

    return result, gaps


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full Graphical Abstract build/edit -> render -> QA -> result.json pipeline.")
    parser.add_argument("--spec", required=True, help="Path to ga_spec.json (create or edit mode).")
    parser.add_argument("--out-dir", default="/app/output", help="Output directory for editable SVG, PDF, PNG, QA reports, and result.json.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory for intermediate manifests.")
    parser.add_argument("--case-json", default=None, help="Optional /input/case.json for case_id and output_contract alignment.")
    parser.add_argument("--source-dir", default=None, help="Optional input source directory for numeric metric grounding check.")
    parser.add_argument("--source-corpus", default=None, help="Optional extracted text corpus file for metric verification.")
    parser.add_argument("--stem", default="graphical_abstract", help="Output filename stem (default: graphical_abstract).")
    parser.add_argument("--extra-result-fields", default=None, help="JSON object string or JSON file path with extra output_contract fields.")
    parser.add_argument("--disable-renderers", action="store_true", help="Simulate unavailable renderers for fallback testing.")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    work_dir = Path(args.work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    spec_raw = read_json(Path(args.spec))
    spec = normalize_spec(spec_raw)

    case_data: Dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        case_data = read_json(Path(args.case_json))
    case_id = str(case_data.get("case_id") or case_data.get("id") or spec.get("case_id") or "case_unknown")
    spec["case_id"] = case_id

    extra_fields: Dict[str, Any] = {}
    if args.extra_result_fields:
        ef_arg = args.extra_result_fields.strip()
        if ef_arg.startswith("{"):
            extra_fields = json.loads(ef_arg)
        elif Path(ef_arg).exists():
            extra_fields = read_json(Path(ef_arg))

    out_svg = out_dir / f"{args.stem}.svg"
    out_pdf = out_dir / f"{args.stem}.pdf"
    out_png = out_dir / f"{args.stem}.png"
    manifest_path = work_dir / "layout_manifest.json"
    prov_path = out_dir / "provenance_map.json"
    audit_path = out_dir / "audit_report.json"
    gold_json_path = out_dir / "figure_gold_standard.json"
    gold_md_path = out_dir / "figure_gold_standard.md"
    diff_path = out_dir / "svg_diff.json"
    changes_path = out_dir / "change_records.json"

    mode = spec["mode"]
    change_records: List[Dict[str, Any]] = []
    svg_diff: Optional[Dict[str, Any]] = None
    provenance_map: Dict[str, Any]

    if mode == "edit" and spec.get("edit_plan") and spec["edit_plan"].get("source_svg"):
        src_svg = Path(spec["edit_plan"]["source_svg"])
        edit_res = apply_surgical_edits(src_svg, spec["edit_plan"])
        write_text_lf(out_svg, edit_res["svg"])
        change_records = edit_res["change_records"]
        svg_diff = edit_res["svg_diff"]
        write_json(changes_path, change_records)
        write_json(diff_path, svg_diff)
        provenance_map = {
            "case_id": case_id,
            "mode": "edit",
            "source_svg": str(src_svg),
            "sources": spec.get("sources", []),
            "uncertainty": spec.get("uncertainty", []),
            "elements": [
                {"element_id": r.get("target_id") or r.get("added_id") or f"op_{r.get('seq')}", "kind": r.get("op"), "provenance": r.get("provenance") or "edit_plan"}
                for r in change_records
            ],
        }
        write_json(prov_path, provenance_map)
        manifest_for_audit = None
    else:
        mode = "create"
        build_res = build_graphical_abstract(spec_raw)
        write_text_lf(out_svg, build_res["svg"])
        write_json(manifest_path, build_res["manifest"])
        provenance_map = build_res["provenance_map"]
        write_json(prov_path, provenance_map)
        change_records = [
            {
                "seq": 1,
                "op": "create_graphical_abstract",
                "target_id": str(out_svg.name),
                "reason": "Generated layered editable SVG Graphical Abstract from verified source specification.",
                "status": "applied",
            }
        ]
        manifest_for_audit = manifest_path

    audit = audit_graphical_abstract(
        svg_path=out_svg,
        out_pdf=out_pdf,
        out_png=out_png,
        target_preset=spec["resolved_journal"]["preset_key"],
        canvas_override=spec.get("canvas"),
        manifest_path=manifest_for_audit,
        spec_path=Path(args.spec) if mode == "create" else None,
        svg_diff_path=diff_path if svg_diff else None,
        source_corpus_path=Path(args.source_corpus) if args.source_corpus else None,
        source_dir=Path(args.source_dir) if args.source_dir else None,
        disable_renderers=args.disable_renderers,
    )
    write_json(audit_path, audit)
    write_gold_standard_files(audit, provenance_map, svg_diff, gold_json_path, gold_md_path)

    result_obj, gaps = assemble_result_json(
        case_id=case_id,
        mode=mode,
        spec=spec,
        audit=audit,
        provenance_map=provenance_map,
        change_records=change_records,
        svg_diff=svg_diff,
        out_dir=out_dir,
        case_data=case_data,
        extra_fields=extra_fields,
    )
    result_path = out_dir / "result.json"
    write_json(result_path, result_obj)

    print(
        f"[PIPELINE] case_id={case_id} mode={mode} status={audit['status']} "
        f"blockers={audit['hard_blocker_count']} warnings={audit['warning_count']} "
        f"backend={audit['render'].get('backend')} out={result_path}"
    )
    for b in audit["hard_blockers"]:
        print(f"[BLOCKER] {b['code']}: {b['message']}")
    for w in audit["warnings"]:
        print(f"[WARN] {w['code']}: {w['message']}")
    for g in gaps:
        print(f"[CONTRACT_GAP] missing output_contract field '{g}' -- pass via --extra-result-fields")

    return 0 if audit["hard_blocker_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
