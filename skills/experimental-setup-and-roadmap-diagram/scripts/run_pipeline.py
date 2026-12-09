#!/usr/bin/env python3
"""One-command end-to-end pipeline: build or surgically edit SVG -> export PDF/PNG -> QA audit ->
figure_gold_standard.json/.md -> /app/output/result.json (zero-null output_contract)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_diagram import build_diagram
from common import (
    assemble_result_json,
    discover_font_stack,
    read_json,
    sha256_file,
    write_json,
    write_text,
)
from edit_svg import edit_svg
from render_and_audit import audit_diagram, render_svg_outputs


def _load_extra_fields(raw: str) -> Dict[str, Any]:
    if not raw or not raw.strip():
        return {}
    s = raw.strip()
    p = Path(s)
    if p.exists() and p.is_file():
        data = read_json(p)
        return data if isinstance(data, dict) else {}
    try:
        data = json.loads(s)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        raise ValueError(f"Invalid --extra-result-fields JSON or path: {exc}") from exc


def _build_gold_standard(
    case_id: str,
    mode: str,
    diagram_type: str,
    title: str,
    svg_path: Path,
    pdf_path: Path,
    png_path: Path,
    ir_data: Optional[Dict[str, Any]],
    traceability: Optional[Dict[str, Any]],
    change_records: List[Dict[str, Any]],
    svg_diff: Optional[Dict[str, Any]],
    audit: Dict[str, Any],
    repro_cmd: str,
) -> Tuple[Dict[str, Any], str]:
    entities = (traceability or {}).get("entities", [])
    flows = (traceability or {}).get("flows", [])
    zones = (traceability or {}).get("zones", [])
    legend = (traceability or {}).get("legend_entries", [])
    uncertainties = (ir_data or {}).get("uncertainties", [])
    sources = (ir_data or {}).get("source_materials", [])

    gs: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "mode": mode,
        "diagram_type": diagram_type,
        "title": title,
        "six_element_checklist": {
            "1_scientific_entities": {
                "count": len(entities) if entities else audit.get("dom_stats", {}).get("entity_count_in_svg", 0),
                "entities": entities,
            },
            "2_spatial_relations": {
                "zone_count": len(zones),
                "flow_count": len(flows) if flows else audit.get("dom_stats", {}).get("flow_count_in_svg", 0),
                "zones": zones,
                "flows": flows,
            },
            "3_data_encoding": {
                "palette": (ir_data or {}).get("palette", "preserved_from_source"),
                "modalities_rendered": audit.get("dom_stats", {}).get("rendered_modalities", []),
                "parameters_extracted": sum(len(e.get("parameters", [])) for e in entities),
            },
            "4_legend_and_annotations": {
                "has_legend": audit.get("dom_stats", {}).get("has_legend", False),
                "legend_entries": legend,
                "legend_modalities_in_svg": audit.get("dom_stats", {}).get("legend_modalities", []),
            },
            "5_editable_source": {
                "svg_path": str(svg_path),
                "svg_sha256": sha256_file(svg_path) if svg_path.exists() else "",
                "editable_text_count": audit.get("dom_stats", {}).get("text_element_count", 0),
                "top_level_layers": audit.get("dom_stats", {}).get("top_level_groups", 0),
            },
            "6_export_formats": {
                "pdf_path": str(pdf_path) if pdf_path.exists() else "",
                "png_path": str(png_path) if png_path.exists() else "",
                "renderer": audit.get("render", {}).get("renderer", ""),
                "visual_audit": audit.get("visual_audit", {}),
            },
        },
        "sources": sources,
        "uncertainties": uncertainties,
        "change_records": change_records,
        "svg_diff": svg_diff or {},
        "qa_verdict": {
            "status": audit["status"],
            "passed": audit["passed"],
            "hard_blocker_count": audit["hard_blocker_count"],
            "warning_count": audit["warning_count"],
            "hard_blockers": audit["hard_blockers"],
            "warnings": audit["warnings"],
        },
        "reproduction_command": repro_cmd,
    }

    md_lines: List[str] = [
        f"# Figure Gold Standard — {title or case_id}",
        "",
        f"- **Case ID**: `{case_id}`",
        f"- **Mode**: `{mode}` | **Diagram Type**: `{diagram_type}`",
        f"- **QA Verdict**: `{audit['status'].upper()}` (Hard blockers: `{audit['hard_blocker_count']}`, Advisory warnings: `{audit['warning_count']}`)",
        f"- **Renderer**: `{audit.get('render', {}).get('renderer', 'unknown')}`",
        "",
        "## Six Required Elements Verification",
        "",
        f"1. **Scientific Entities**: {gs['six_element_checklist']['1_scientific_entities']['count']} entities",
        f"2. **Spatial & Flow Relations**: {gs['six_element_checklist']['2_spatial_relations']['flow_count']} directional flows across {gs['six_element_checklist']['2_spatial_relations']['zone_count']} zone(s)/phase(s)",
        f"3. **Data & Modality Encoding**: modalities `{', '.join(audit.get('dom_stats', {}).get('rendered_modalities', [])) or 'preserved'}`",
        f"4. **Legend & Annotations**: legend present = `{audit.get('dom_stats', {}).get('has_legend', False)}`",
        f"5. **Editable Source**: `{svg_path.name}` (`{audit.get('dom_stats', {}).get('text_element_count', 0)}` editable `<text>` nodes, `{audit.get('dom_stats', {}).get('top_level_groups', 0)}` `<g>` layers)",
        f"6. **Export Deliverables**: PDF (`{pdf_path.name if pdf_path.exists() else 'missing'}`), PNG (`{png_path.name if png_path.exists() else 'missing'}`)",
        "",
    ]

    if entities:
        md_lines.extend([
            "## Entity & Parameter Traceability",
            "",
            "| ID | Label | Symbol | Step | Parameters | Source Ref |",
            "|---|---|---|---|---|---|",
        ])
        for e in entities:
            p_str = ", ".join(p.get("raw", "") for p in e.get("parameters", [])) or "—"
            sref = e.get("source_ref", {})
            src_str = f"{sref.get('file', '')} {sref.get('location', '')}".strip() or "—"
            md_lines.append(
                f"| `{e['id']}` | {e['label']} | `{e['symbol']}` | {e.get('step_number') or '—'} | {p_str} | {src_str} |"
            )
        md_lines.append("")

    if flows:
        md_lines.extend([
            "## Directional Flow & Sequence Table",
            "",
            "| Flow ID | Source -> Target | Modality | Label | Source Ref |",
            "|---|---|---|---|---|",
        ])
        for fl in flows:
            arrow = "<->" if fl.get("bidirectional") else "->"
            sref = fl.get("source_ref", {})
            src_str = f"{sref.get('file', '')} {sref.get('location', '')}".strip() or "—"
            md_lines.append(
                f"| `{fl['id']}` | `{fl['source']}` {arrow} `{fl['target']}` | `{fl['modality']}` | {fl.get('label') or '—'} | {src_str} |"
            )
        md_lines.append("")

    if change_records:
        md_lines.extend(["## Change Records", ""])
        for cr in change_records:
            md_lines.append(f"- Op #{cr.get('index', '?')} `{cr.get('op', '')}`: status=`{cr.get('status', '')}` — {cr.get('reason', '')}")
        md_lines.append("")

    if uncertainties:
        md_lines.extend(["## Explicit Uncertainties / Unspecified Source Details", ""])
        for u in uncertainties:
            md_lines.append(f"- **{u.get('item', '')}**: {u.get('reason', '')} ({u.get('impact', '')})")
        md_lines.append("")

    if audit["hard_blockers"]:
        md_lines.extend(["## Hard Blockers", ""])
        for hb in audit["hard_blockers"]:
            md_lines.append(f"- `{hb['code']}`: {hb['message']}")
        md_lines.append("")

    if audit["warnings"]:
        md_lines.extend(["## Advisory Warnings", ""])
        for w in audit["warnings"]:
            md_lines.append(f"- `{w['code']}`: {w['message']}")
        md_lines.append("")

    md_lines.extend([
        "## Independent Reproduction Command",
        "",
        "```bash",
        repro_cmd,
        "```",
        "",
    ])
    return gs, "\n".join(md_lines)


def run_pipeline(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    case_data: Dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        try:
            case_data = read_json(args.case_json)
        except Exception:
            case_data = {}

    case_id = args.case_id or case_data.get("case_id") or case_data.get("id") or "diagram_case"
    stem = args.stem or "figure"

    svg_path = out_dir / f"{stem}.svg"
    pdf_path = out_dir / f"{stem}.pdf"
    png_path = out_dir / f"{stem}.png"
    ir_path = out_dir / "diagram_ir.json"
    trace_path = out_dir / "traceability_map.json"
    changes_path = out_dir / "change_records.json"
    diff_path = out_dir / "svg_diff.json"
    audit_path = out_dir / "audit_report.json"
    gs_json_path = out_dir / "figure_gold_standard.json"
    gs_md_path = out_dir / "figure_gold_standard.md"
    result_path = out_dir / "result.json"

    ir_data: Optional[Dict[str, Any]] = None
    traceability: Optional[Dict[str, Any]] = None
    change_records: List[Dict[str, Any]] = []
    svg_diff: Optional[Dict[str, Any]] = None
    diagram_type = "apparatus"
    title = ""
    source_facts: List[Dict[str, Any]] = []

    if args.source_facts and Path(args.source_facts).exists():
        sf_loaded = read_json(args.source_facts)
        if isinstance(sf_loaded, list):
            source_facts.extend(sf_loaded)

    if args.mode == "build":
        if not args.spec:
            raise ValueError("--spec is required in --mode build")
        raw_spec = read_json(args.spec)
        build_res = build_diagram(raw_spec, out_svg=svg_path, out_ir=ir_path, out_trace=trace_path)
        ir_data = build_res["ir"]
        traceability = build_res["traceability"]
        diagram_type = ir_data["diagram_type"]
        title = ir_data["title"]
        change_records = [
            {
                "index": 1,
                "op": "build_from_ir",
                "status": "applied",
                "reason": "Generated layered editable SVG from structured Entity-Connection-Step-Flow IR",
                "details": {
                    "entities": build_res["entity_count"],
                    "flows": build_res["flow_count"],
                    "zones": build_res["zone_count"],
                },
            }
        ]
        write_json(changes_path, change_records)
        repro_cmd = f"python -B scripts/run_pipeline.py --mode build --spec {args.spec} --out-dir {out_dir} --stem {stem}"
    else:
        if not args.source_svg or not args.edit_ops:
            raise ValueError("--source-svg and --edit-ops are required in --mode edit")
        edit_spec = read_json(args.edit_ops)
        if isinstance(edit_spec.get("source_facts"), list):
            source_facts.extend(edit_spec["source_facts"])
        edit_res = edit_svg(
            source_svg=Path(args.source_svg),
            edit_spec=edit_spec,
            out_svg=svg_path,
            out_changes=changes_path,
            out_diff=diff_path,
        )
        change_records = edit_res["change_records"]
        svg_diff = edit_res["svg_diff"]
        diagram_type = "source_preserving_edit"
        title = str(edit_spec.get("title") or Path(args.source_svg).stem)
        repro_cmd = (
            f"python -B scripts/run_pipeline.py --mode edit --source-svg {args.source_svg} "
            f"--edit-ops {args.edit_ops} --out-dir {out_dir} --stem {stem}"
        )

    # Render SVG -> PDF & PNG
    render_info = render_svg_outputs(
        svg_path=svg_path,
        pdf_path=pdf_path,
        png_path=png_path,
        dpi=args.dpi,
        force_renderer=args.force_renderer,
    )

    # Run comprehensive DOM + Physics + Visual QA
    audit = audit_diagram(
        svg_path=svg_path,
        render_info=render_info,
        png_path=png_path,
        ir_data=ir_data,
        source_facts=source_facts,
        svg_diff=svg_diff,
        require_exports=True,
    )
    write_json(audit_path, audit)

    # Write Figure Gold Standard (.json and .md)
    gs_json, gs_md = _build_gold_standard(
        case_id=case_id,
        mode=args.mode,
        diagram_type=diagram_type,
        title=title,
        svg_path=svg_path,
        pdf_path=pdf_path,
        png_path=png_path,
        ir_data=ir_data,
        traceability=traceability,
        change_records=change_records,
        svg_diff=svg_diff,
        audit=audit,
        repro_cmd=repro_cmd,
    )
    write_json(gs_json_path, gs_json)
    write_text(gs_md_path, gs_md)

    # Assemble /app/output/result.json with zero-null output_contract guarantee
    limits: List[str] = []
    for hb in audit["hard_blockers"]:
        limits.append(f"{hb['code']}: {hb['message']}")

    editable_sources = [str(svg_path)]
    if ir_path.exists():
        editable_sources.append(str(ir_path))
    exports_map = {
        "svg": str(svg_path) if svg_path.exists() else "",
        "pdf": str(pdf_path) if pdf_path.exists() else "",
        "png": str(png_path) if png_path.exists() else "",
        "gold_standard_json": str(gs_json_path),
        "gold_standard_md": str(gs_md_path),
        "audit_report": str(audit_path),
    }

    summary = (
        f"Completed {args.mode} ({diagram_type}) for '{title}': "
        f"{audit.get('dom_stats', {}).get('entity_count_in_svg', 0)} entities, "
        f"{audit.get('dom_stats', {}).get('flow_count_in_svg', 0)} directional flows, "
        f"editable layered SVG + PDF/PNG exported via {render_info.get('renderer', 'unknown')}, "
        f"QA status={audit['status']} (hard_blockers={audit['hard_blocker_count']}, warnings={audit['warning_count']})."
    )

    payload: Dict[str, Any] = {
        "case_id": case_id,
        "status": audit["status"],
        "mode": args.mode,
        "diagram_type": diagram_type,
        "title": title,
        "summary": summary,
        "svg_path": str(svg_path),
        "editable_sources": editable_sources,
        "pdf_path": str(pdf_path) if pdf_path.exists() else "",
        "png_path": str(png_path) if png_path.exists() else "",
        "exports": exports_map,
        "ir_path": str(ir_path) if ir_path.exists() else "",
        "traceability_path": str(trace_path) if trace_path.exists() else "",
        "entities": (traceability or {}).get("entities", []),
        "flows": (traceability or {}).get("flows", []),
        "phases_or_steps": (ir_data or {}).get("zones", []),
        "legend": (traceability or {}).get("legend_entries", []),
        "sources": (ir_data or {}).get("source_materials", []),
        "uncertainty": (ir_data or {}).get("uncertainties", []),
        "limits": limits,
        "change_records": change_records,
        "svg_diff": svg_diff or {},
        "gold_standard": {
            "json_path": str(gs_json_path),
            "md_path": str(gs_md_path),
        },
        "export_checks": audit,
        "font_check": discover_font_stack(),
        "version": "1.0.0",
        "methodology": "Structured Entity-Connection-Step-Flow IR -> Pure-Python Layered Editable SVG -> Multi-Tier Vector/Raster Export -> DOM/Parameter/Visual QA",
        "notes": (ir_data or {}).get("notes", ""),
    }

    extra_fields = _load_extra_fields(args.extra_result_fields)
    result_obj, unresolved = assemble_result_json(case_data, payload, extra_fields=extra_fields)
    write_json(result_path, result_obj)

    if unresolved:
        print(f"[CONTRACT_GAP] Unresolved output_contract fields: {unresolved} — pass them via --extra-result-fields")

    print(
        f"[PIPELINE] status={result_obj['status']} svg={svg_path.name} "
        f"pdf={pdf_path.exists()} png={png_path.exists()} "
        f"hard_blockers={audit['hard_blocker_count']} warnings={audit['warning_count']} "
        f"result={result_path}"
    )
    return 0 if audit["hard_blocker_count"] == 0 else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Run end-to-end experimental setup / technical roadmap diagram pipeline.")
    parser.add_argument("--mode", choices=["build", "edit"], default="build", help="Pipeline mode: build or edit.")
    parser.add_argument("--spec", default="", help="Diagram IR JSON spec (required for --mode build).")
    parser.add_argument("--source-svg", default="", help="Existing SVG file (required for --mode edit).")
    parser.add_argument("--edit-ops", default="", help="Edit operations JSON file (required for --mode edit).")
    parser.add_argument("--case-json", default="/input/case.json", help="Optional Harbor case.json path.")
    parser.add_argument("--case-id", default="", help="Override case_id.")
    parser.add_argument("--out-dir", default="/app/output", help="Output directory for deliverables & result.json.")
    parser.add_argument("--stem", default="figure", help="Output filename stem (default: figure -> figure.svg/.pdf/.png).")
    parser.add_argument("--source-facts", default="", help="Optional JSON list of source-verified physical parameters.")
    parser.add_argument("--extra-result-fields", default="", help="JSON object string or file path for custom output_contract fields.")
    parser.add_argument("--dpi", type=int, default=220, help="PNG export DPI (default 220).")
    parser.add_argument("--force-renderer", default="auto", help="Force renderer tier or 'none' for testing.")
    args = parser.parse_args()
    return run_pipeline(args)


if __name__ == "__main__":
    raise SystemExit(main())
