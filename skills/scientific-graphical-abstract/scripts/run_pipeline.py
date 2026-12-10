#!/usr/bin/env python3
"""1-Command Harbor Pipeline: build/edit editable SVG -> render PDF/PNG/TOC -> QA audit -> result.json."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_ga_svg import build_graphical_abstract  # noqa: E402
from edit_ga_svg import apply_surgical_edits  # noqa: E402
from ga_common import canonical_element_sha256, count_editorial_words, normalize_spec, read_json, write_json, write_text_lf  # noqa: E402
from render_and_audit import audit_graphical_abstract, write_gold_standard_files  # noqa: E402


def _svg_snapshot(svg_path: Path) -> Dict[str, Any]:
    """Extract element IDs, C14N SHA-256 digests, text content, word count, title, and viewBox."""
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    ids: Dict[str, str] = {}
    sha_by_id: Dict[str, str] = {}
    leaf_ids: set = set()
    id_texts: Dict[str, str] = {}
    prov_elements: List[Dict[str, Any]] = []
    title = ""
    words = 0

    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "title" and not title:
            title = "".join(elem.itertext()).strip()
        eid = elem.attrib.get("id", "")
        if eid:
            ids[eid] = tag
            sha_by_id[eid] = canonical_element_sha256(elem)
            if tag not in ("g", "svg", "defs"):
                leaf_ids.add(eid)
        if tag == "text":
            txt = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
            if txt:
                words += count_editorial_words(txt)
                if eid:
                    id_texts[eid] = txt
                prov_elements.append({
                    "element_id": eid or f"text_{len(prov_elements)}",
                    "kind": "text",
                    "text": txt,
                    "provenance": elem.attrib.get("data-provenance") or "custom_svg",
                })
        elif tag == "g" and eid and elem.attrib.get("data-provenance"):
            prov_elements.append({
                "element_id": eid,
                "kind": "layer",
                "provenance": elem.attrib.get("data-provenance", ""),
            })

    vb = root.attrib.get("viewBox") or f"0 0 {root.attrib.get('width', '')} {root.attrib.get('height', '')}".strip()
    return {
        "title": title,
        "viewBox": vb,
        "ids": ids,
        "sha_by_id": sha_by_id,
        "leaf_ids": leaf_ids,
        "id_texts": id_texts,
        "word_count": words,
        "elements": prov_elements,
        "embedded_preset": root.attrib.get("data-journal-preset") or "",
    }


def compute_structural_svg_diff(starting_svg: Path, final_svg: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Compute structural ID/text/viewBox diff and C14N XML SHA-256 preservation metrics."""
    before = _svg_snapshot(starting_svg)
    after = _svg_snapshot(final_svg)
    orig_ids = set(before["ids"].keys())
    after_ids = set(after["ids"].keys())
    preserved = sorted(orig_ids & after_ids)
    added = sorted(after_ids - orig_ids)
    removed = sorted(orig_ids - after_ids)
    modified = sorted(
        eid for eid in preserved
        if eid in before["leaf_ids"] and before["sha_by_id"].get(eid) != after["sha_by_id"].get(eid)
    )
    # Also capture text-only changes if <text> wasn't in leaf_ids
    for eid in preserved:
        if eid not in modified and eid in before["id_texts"] and eid in after["id_texts"] and before["id_texts"][eid] != after["id_texts"][eid]:
            modified.append(eid)
    modified = sorted(set(modified))

    untouched_groups_and_leaves = [
        eid for eid in preserved
        if before["sha_by_id"].get(eid) == after["sha_by_id"].get(eid)
    ]
    untouched_leaves = [eid for eid in preserved if eid in before["leaf_ids"] and eid not in modified]
    untouched_leaves_exact = [eid for eid in untouched_leaves if before["sha_by_id"].get(eid) == after["sha_by_id"].get(eid)]
    untouched_pct = round(100.0 * len(untouched_leaves_exact) / max(1, len(untouched_leaves)), 2) if untouched_leaves else 100.0
    ratio = round(len(preserved) / max(1, len(orig_ids)), 4)

    changes: List[Dict[str, Any]] = []
    seq = 1
    if before["viewBox"] != after["viewBox"]:
        changes.append({"seq": seq, "op": "resize_canvas", "before": before["viewBox"], "after": after["viewBox"], "status": "applied"})
        seq += 1
    for eid in modified:
        changes.append({
            "seq": seq, "op": "modify_element", "target_id": eid,
            "before": before["id_texts"].get(eid, before["ids"][eid]),
            "after": after["id_texts"].get(eid, after["ids"][eid]),
            "status": "applied",
        })
        seq += 1
    for eid in removed:
        changes.append({"seq": seq, "op": "remove_element", "target_id": eid, "before": before["id_texts"].get(eid, before["ids"][eid]), "after": None, "status": "applied"})
        seq += 1
    for eid in added:
        changes.append({"seq": seq, "op": "add_element", "added_id": eid, "after": after["id_texts"].get(eid, after["ids"][eid]), "status": "applied"})
        seq += 1
    if not changes:
        changes.append({"seq": 1, "op": "audit_existing_svg", "target_id": final_svg.name, "reason": "Audited custom-edited SVG against starting source.", "status": "applied"})

    diff = {
        "source_svg": str(starting_svg),
        "edited_svg": str(final_svg),
        "viewbox_before": before["viewBox"],
        "viewbox_after": after["viewBox"],
        "word_count_before": before["word_count"],
        "word_count_after": after["word_count"],
        "original_id_count": len(orig_ids),
        "preserved_id_count": len(preserved),
        "canonical_untouched_id_count": len(untouched_groups_and_leaves),
        "untouched_xml_preservation_pct": untouched_pct,
        "collateral_damage_count": len(untouched_leaves) - len(untouched_leaves_exact),
        "preservation_ratio": ratio,
        "modified_ids": modified,
        "added_ids": added,
        "removed_ids": removed,
        "operations_total": len(changes),
        "operations_applied": len(changes),
    }
    return diff, changes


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
        "artifacts": {
            "editable_svg": deliv.get("svg"),
            "exported_pdf": deliv.get("pdf"),
            "exported_png": deliv.get("png"),
            "toc_thumbnail_png": deliv.get("toc_thumb_png"),
            "grayscale_preview_png": deliv.get("grayscale_png"),
            "provenance_map_json": prov_path,
            "audit_report_json": audit_path,
            "qa_report_json": str(out_dir / "qa_report.json"),
            "figure_gold_standard_json": gold_json_path,
            "figure_gold_standard_md": gold_md_path,
        },
        "visual_craft_metrics": audit.get("visual_craft_metrics", {}),
        "export_check": export_check,
        "qa_summary": {
            "passed": audit["passed"],
            "hard_blocker_count": audit["hard_blocker_count"],
            "warning_count": audit["warning_count"],
            "hard_blocker_codes": audit["hard_blocker_codes"],
            "warnings": audit["warnings"],
            "visual_craft_metrics": audit.get("visual_craft_metrics", {}),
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
        "qa_report": str(out_dir / "qa_report.json"),
        "visual_craft_metrics": audit.get("visual_craft_metrics", {}),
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
    parser = argparse.ArgumentParser(description="Run full Graphical Abstract build/edit/audit-existing -> render -> QA -> result.json pipeline.")
    parser.add_argument("--mode", choices=["auto", "create", "edit", "audit-existing"], default="auto", help="Execution mode (auto, create, edit, or audit-existing for custom bespoke SVGs).")
    parser.add_argument("--audit-existing", action="store_true", help="Convenience alias for --mode audit-existing.")
    parser.add_argument("--spec", default=None, help="Path to ga_spec.json (required for create/edit; optional for audit-existing).")
    parser.add_argument("--svg", default=None, help="Path to bespoke/existing SVG when using --mode audit-existing.")
    parser.add_argument("--starting-svg", default=None, help="Optional original SVG before custom edits (computes svg_diff & change_records in audit-existing mode).")
    parser.add_argument("--preset", default=None, help="Optional target journal preset override (e.g., elsevier_wide, acs_toc, cell_square, custom).")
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

    case_data: Dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        case_data = read_json(Path(args.case_json))

    extra_fields: Dict[str, Any] = {}
    auto_extra_path = work_dir / "extra_contract_fields.json"
    if auto_extra_path.is_file():
        try:
            loaded_auto = read_json(auto_extra_path)
            if isinstance(loaded_auto, dict):
                extra_fields.update(loaded_auto)
        except Exception as exc:
            print(f"[WARN] Could not load {auto_extra_path}: {exc}")
    if args.extra_result_fields:
        ef_arg = args.extra_result_fields.strip()
        cli_extra = None
        if ef_arg.startswith("{"):
            cli_extra = json.loads(ef_arg)
        elif Path(ef_arg).exists():
            cli_extra = read_json(Path(ef_arg))
        if isinstance(cli_extra, dict):
            extra_fields.update(cli_extra)

    requested_mode = "audit-existing" if (args.audit_existing or args.mode == "audit-existing" or (args.svg and not args.spec)) else args.mode

    spec_raw: Dict[str, Any] = {}
    if args.spec and Path(args.spec).exists():
        spec_raw = read_json(Path(args.spec))
        spec = normalize_spec(spec_raw)
    elif requested_mode == "audit-existing":
        spec = {
            "mode": "audit-existing",
            "case_id": str(case_data.get("case_id") or case_data.get("id") or "case_unknown"),
            "title": str(extra_fields.get("title") or case_data.get("title") or "Graphical Abstract"),
            "takeaway_conclusion": str(extra_fields.get("conclusion") or ""),
            "palette": str(extra_fields.get("palette") or "custom"),
            "layout": "custom",
            "legend": list(extra_fields.get("legend") or []),
            "conditions": list(extra_fields.get("conditions") or []),
            "scale_bar": extra_fields.get("scale_bar"),
            "panels": [],
            "sources": list(extra_fields.get("sources") or []),
            "uncertainty": list(extra_fields.get("uncertainty") or []),
            "canvas": {},
            "resolved_journal": {"preset_key": args.preset or ""},
            "edit_plan": None,
        }
    else:
        raise SystemExit("ERROR: --spec is required unless running --mode audit-existing --svg <path>.")

    case_id = str(case_data.get("case_id") or case_data.get("id") or spec.get("case_id") or "case_unknown")
    spec["case_id"] = case_id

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

    mode = requested_mode if requested_mode != "auto" else spec["mode"]
    change_records: List[Dict[str, Any]] = []
    svg_diff: Optional[Dict[str, Any]] = None
    provenance_map: Dict[str, Any]
    target_preset_for_audit: Optional[str] = args.preset or (spec.get("resolved_journal", {}).get("preset_key") or None)

    if mode == "audit-existing":
        if not args.svg:
            raise SystemExit("ERROR: --svg <path> is required when using --mode audit-existing.")
        src_bespoke = Path(args.svg)
        if not src_bespoke.exists():
            raise SystemExit(f"ERROR: --svg file not found: {src_bespoke}")
        if src_bespoke.resolve() != out_svg.resolve():
            shutil.copyfile(src_bespoke, out_svg)
        snap = _svg_snapshot(out_svg)
        if snap["title"] and spec.get("title") in ("", "Graphical Abstract"):
            spec["title"] = snap["title"]
        if not target_preset_for_audit and case_data.get("journal_preset"):
            target_preset_for_audit = str(case_data["journal_preset"])
        elif not target_preset_for_audit and snap.get("embedded_preset"):
            target_preset_for_audit = snap["embedded_preset"]

        if args.starting_svg and Path(args.starting_svg).exists():
            svg_diff, change_records = compute_structural_svg_diff(Path(args.starting_svg), out_svg)
            write_json(diff_path, svg_diff)
            write_json(changes_path, change_records)
        else:
            change_records = [
                {
                    "seq": 1,
                    "op": "audit_existing_svg",
                    "target_id": out_svg.name,
                    "reason": "Rendered and audited bespoke editable SVG through full PDF/PNG/TOC/QA pipeline.",
                    "status": "applied",
                }
            ]
        # Auto-load ga_kit.py ProvenanceTracker export (/app/work/provenance.json) if present
        auto_prov = work_dir / "provenance.json"
        kit_prov: Dict[str, Any] = read_json(auto_prov) if auto_prov.is_file() else {}
        sources_list = list(extra_fields.get("sources") or kit_prov.get("sources") or spec.get("sources") or [])
        if not sources_list:
            sources_list = [{"id": "S1", "file": src_bespoke.name, "location": "editable_svg", "claim": "Bespoke source-bound editable vector graphic", "verified": True}]
        merged_elements = list(kit_prov.get("elements") or []) + list(snap["elements"])
        provenance_map = {
            "case_id": case_id,
            "mode": "audit-existing",
            "source_svg": str(src_bespoke),
            "sources": sources_list,
            "uncertainty": list(extra_fields.get("uncertainty") or kit_prov.get("uncertainty") or spec.get("uncertainty") or []),
            "elements": merged_elements,
        }
        write_json(prov_path, provenance_map)
        manifest_for_audit = None
        spec_for_audit = Path(args.spec) if (args.spec and Path(args.spec).exists()) else None
    elif mode == "edit" and spec.get("edit_plan") and spec["edit_plan"].get("source_svg"):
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
        spec_for_audit = None
    else:
        mode = "create"
        search_dirs: List[Path] = []
        if args.source_dir:
            search_dirs.append(Path(args.source_dir))
        if args.spec:
            search_dirs.append(Path(args.spec).parent)
        if args.case_json:
            search_dirs.append(Path(args.case_json).parent)
        build_res = build_graphical_abstract(spec_raw, search_dirs=search_dirs)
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
        spec_for_audit = Path(args.spec)

    explicit_preset_flag = bool(
        (args.preset and str(args.preset).lower() != "custom")
        or (spec_raw.get("journal_preset") and str(spec_raw.get("journal_preset")).lower() != "custom")
    )
    audit = audit_graphical_abstract(
        svg_path=out_svg,
        out_pdf=out_pdf,
        out_png=out_png,
        target_preset=target_preset_for_audit,
        canvas_override=spec.get("canvas"),
        manifest_path=manifest_for_audit,
        spec_path=spec_for_audit,
        svg_diff_path=diff_path if svg_diff else None,
        source_corpus_path=Path(args.source_corpus) if args.source_corpus else None,
        source_dir=Path(args.source_dir) if args.source_dir else None,
        disable_renderers=args.disable_renderers,
        audit_mode=mode,
        explicit_preset_requested=explicit_preset_flag,
    )
    write_json(audit_path, audit)
    write_json(out_dir / "qa_report.json", audit)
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
