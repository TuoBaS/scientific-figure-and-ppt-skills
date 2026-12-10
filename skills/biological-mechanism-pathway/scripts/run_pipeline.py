#!/usr/bin/env python3
"""One-command end-to-end pipeline for biological-mechanism-pathway.

Supports two execution paths:
  - Path A (Declarative Create/Edit, default):
      --spec pathway_spec.json
      Chains: validate_pathway.py -> build_pathway_svg.py -> render_and_audit.py -> self_check.py
  - Path B (Bespoke SVG Escape Hatch):
      --audit-existing --svg <custom_or_edited.svg>
      [--starting-svg <orig.svg>] [--provenance-json <prov.json>] [--change-records-json <changes.json>]
      Directly audits a custom handcrafted or directly edited SVG, writes evidence_map.json/.md,
      pathway_gold_standard.json/.md (and pathway_diff.json when editing), runs 6-tier PDF/PNG
      rendering + SVG DOM & Pillow visual QA + zero-null Harbor result.json + self_check.py.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_pathway_svg import write_provenance_and_gold_standard  # noqa: E402
from common_utils import load_json, normalize_pathway_spec, save_json  # noqa: E402


def _run(cmd: list[str]) -> int:
    res = subprocess.run(cmd, check=False)
    return res.returncode


def _extract_svg_metadata(svg_path: Path) -> Dict[str, Any]:
    """Parse an existing bespoke SVG to extract dimensions, text labels, semantic nodes/edges, and compartments."""
    root = ET.parse(str(svg_path)).getroot()
    vb = root.attrib.get("viewBox", "")
    w, h = 1440, 900
    if vb:
        parts = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
            w, h = int(round(parts[2])), int(round(parts[3]))
    else:
        w = int(round(float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "1440")) or 1440)))
        h = int(round(float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "900")) or 900)))

    texts: List[str] = []
    title_text = ""
    entities: List[Dict[str, Any]] = []
    interactions: List[Dict[str, Any]] = []
    compartments: List[str] = []

    for el in root.iter():
        tag = el.tag.split("}")[-1]
        eid = el.attrib.get("id", "")
        if tag == "text":
            t = "".join(el.itertext()).strip()
            if t:
                texts.append(t)
                if eid == "diagram-title" and not title_text:
                    title_text = t
        elif tag == "title" and not title_text:
            t = "".join(el.itertext()).strip()
            if t:
                title_text = t
        elif tag == "g":
            comp = el.attrib.get("data-compartment")
            if comp and comp not in compartments:
                compartments.append(comp)
            if el.attrib.get("data-entity-id") and not eid.startswith(("databadge-", "databage-", "ptm-")):
                g_texts = ["".join(te.itertext()).strip() for te in el.iter() if te.tag.split("}")[-1] == "text"]
                lbl = el.attrib.get("data-label") or (g_texts[0] if g_texts else el.attrib["data-entity-id"])
                entities.append({
                    "id": el.attrib["data-entity-id"],
                    "label": lbl,
                    "entity_type": el.attrib.get("data-entity-type") or "protein",
                    "compartment": el.attrib.get("data-compartment") or "cytoplasm",
                    "evidence_strength": el.attrib.get("data-evidence-strength") or "verified",
                    "provenance": {"source_file": svg_path.name, "locator": f"svg#{eid or el.attrib['data-entity-id']}", "quote": ""},
                })
            elif el.attrib.get("data-interaction"):
                interactions.append({
                    "id": el.attrib.get("data-edge-id") or eid or f"edge_{len(interactions)+1}",
                    "source": el.attrib.get("data-source") or "source",
                    "target": el.attrib.get("data-target") or "target",
                    "interaction": el.attrib["data-interaction"],
                    "polarity": el.attrib.get("data-polarity") or "",
                    "evidence_strength": el.attrib.get("data-evidence-strength") or "verified",
                    "provenance": {"source_file": svg_path.name, "locator": f"svg#{eid}", "quote": ""},
                })

    if not title_text and texts:
        title_text = texts[0]

    return {
        "width": w,
        "height": h,
        "title": title_text or svg_path.stem.replace("_", " ").title(),
        "texts": texts,
        "entities": entities,
        "interactions": interactions,
        "compartments": compartments,
    }


def _compute_svg_text_diff(orig_svg: Path, edited_svg: Path) -> List[Dict[str, Any]]:
    """Compute automatic label-level change_records when --starting-svg is given without explicit change records."""
    try:
        orig_meta = _extract_svg_metadata(orig_svg)
        edit_meta = _extract_svg_metadata(edited_svg)
    except Exception:
        return []
    orig_set = set(orig_meta["texts"])
    edit_set = set(edit_meta["texts"])
    added = sorted(edit_set - orig_set)
    removed = sorted(orig_set - edit_set)
    records: List[Dict[str, Any]] = []
    idx = 1
    for lbl in added:
        records.append({
            "index": idx, "op": "svg_direct_add_text", "target": lbl,
            "before": "absent", "after": lbl, "applied": True,
            "reason": "Direct SVG revision (detected via diff against starting_svg)", "locator": edited_svg.name,
        })
        idx += 1
    for lbl in removed:
        records.append({
            "index": idx, "op": "svg_direct_remove_text", "target": lbl,
            "before": lbl, "after": "removed", "applied": True,
            "reason": "Direct SVG revision (detected via diff against starting_svg)", "locator": orig_svg.name,
        })
        idx += 1
    if not records and orig_svg.read_bytes() != edited_svg.read_bytes():
        records.append({
            "index": 1, "op": "svg_direct_geometry_edit", "target": edited_svg.name,
            "before": orig_svg.name, "after": edited_svg.name, "applied": True,
            "reason": "Direct SVG geometry/style modification (text labels unchanged)", "locator": edited_svg.name,
        })
    return records


def _resolve_extra_result_fields(work_dir: Path, cli_extra: Optional[str]) -> Optional[str]:
    """Auto-load work_dir/extra_contract_fields.json and merge CLI --extra-result-fields if provided."""
    merged: Dict[str, Any] = {}
    auto_path = work_dir / "extra_contract_fields.json"
    if auto_path.exists():
        try:
            loaded = load_json(auto_path)
            if isinstance(loaded, dict):
                merged.update(loaded)
        except Exception:
            pass
    if cli_extra:
        raw = cli_extra.strip()
        try:
            extra_obj = load_json(raw) if Path(raw).exists() else json.loads(raw)
            if isinstance(extra_obj, dict):
                merged.update(extra_obj)
        except Exception:
            return cli_extra
    if not merged:
        return None
    merged_path = work_dir / "_merged_extra_result_fields.json"
    save_json(merged_path, merged)
    return str(merged_path)


def run_audit_existing_mode(args: argparse.Namespace, work_dir: Path, out_dir: Path, py: List[str]) -> int:
    """Path B: Audit, render, generate provenance/gold-standard, and assemble result.json for a bespoke SVG."""
    if not args.svg or not Path(args.svg).exists():
        print(f"[PIPELINE_FAIL] --audit-existing requires an existing --svg file (got: {args.svg!r})")
        return 2

    src_svg = Path(args.svg).resolve()
    target_svg = out_dir / (args.svg_name if args.svg_name != "pathway_diagram.svg" else src_svg.name)
    if src_svg != target_svg.resolve():
        shutil.copy2(str(src_svg), str(target_svg))

    svg_meta = _extract_svg_metadata(target_svg)

    # Load optional case_json, spec, provenance_json (auto-loaded from work_dir/provenance.json!), change_records_json
    case_data = load_json(args.case_json) if (args.case_json and Path(args.case_json).exists()) else {}
    raw_spec: Dict[str, Any] = load_json(args.spec) if (args.spec and Path(args.spec).exists()) else {}
    prov_path = Path(args.provenance_json) if args.provenance_json else (work_dir / "provenance.json")
    prov_data: Dict[str, Any] = load_json(prov_path) if prov_path.exists() else {}

    change_records: List[Dict[str, Any]] = []
    surgical_diff_meta: Dict[str, Any] = {}
    cr_path = Path(args.change_records_json) if args.change_records_json else None
    if not cr_path:
        for cand in (work_dir / "pathway_diff.json", work_dir / "change_records.json"):
            if cand.exists():
                cr_path = cand
                break
    if cr_path and cr_path.exists():
        cr_raw = load_json(cr_path)
        if isinstance(cr_raw, list):
            change_records = cr_raw
        elif isinstance(cr_raw, dict):
            change_records = list(cr_raw.get("change_records") or cr_raw.get("changes") or [])
            for mk in ("untouched_xml_preservation_pct", "collateral_damage_count", "collateral_damage", "untouched_groups_total", "untouched_groups_preserved"):
                if mk in cr_raw:
                    surgical_diff_meta[mk] = cr_raw[mk]
    elif args.starting_svg and Path(args.starting_svg).exists():
        change_records = _compute_svg_text_diff(Path(args.starting_svg), target_svg)

    # Merge spec + provenance + extracted SVG metadata cleanly
    mode = "edit" if (args.starting_svg or change_records or raw_spec.get("mode") == "edit") else "create"
    merged: Dict[str, Any] = {
        "case_id": prov_data.get("case_id") or raw_spec.get("case_id") or case_data.get("case_id") or "bio_pathway_case",
        "mode": mode,
        "title": prov_data.get("title") or raw_spec.get("title") or svg_meta["title"],
        "subtitle": prov_data.get("subtitle") or raw_spec.get("subtitle") or "Direct editable SVG audited via biological-mechanism-pathway Path B",
        "species": prov_data.get("species") or raw_spec.get("species") or "human",
        "language": prov_data.get("language") or raw_spec.get("language") or "en",
        "compartments": prov_data.get("compartments") or raw_spec.get("compartments") or svg_meta["compartments"] or ["cytoplasm"],
        "entities": prov_data.get("entities") or raw_spec.get("entities") or svg_meta["entities"],
        "interactions": prov_data.get("interactions") or raw_spec.get("interactions") or svg_meta["interactions"],
        "data_encoding": prov_data.get("data_encoding") or raw_spec.get("data_encoding") or {},
        "sources": prov_data.get("sources") or raw_spec.get("sources") or [{"file": target_svg.name, "type": "svg", "status": "ok"}],
        "uncertainty": prov_data.get("uncertainty") or raw_spec.get("uncertainty") or [],
    }
    if args.starting_svg:
        merged["starting_svg"] = str(args.starting_svg)
    spec = normalize_pathway_spec(merged)

    norm_spec_path = work_dir / "audited_pathway_spec.json"
    save_json(norm_spec_path, spec)

    build_meta: Dict[str, Any] = {
        "mode": mode,
        "audit_existing": True,
        "svg_path": str(target_svg),
        "starting_svg": str(args.starting_svg) if args.starting_svg else "",
        "width": svg_meta["width"],
        "height": svg_meta["height"],
        "legend_records": prov_data.get("legend_items") or [],
        "change_records": change_records,
    }
    prov_paths = write_provenance_and_gold_standard(spec, build_meta, out_dir)
    # Enrich pathway_diff.json with C14N XML SHA-256 preservation metrics if present
    if prov_paths.get("pathway_diff_json") and Path(prov_paths["pathway_diff_json"]).exists():
        diff_obj = load_json(prov_paths["pathway_diff_json"])
        if surgical_diff_meta:
            diff_obj.update(surgical_diff_meta)
        elif args.starting_svg and Path(args.starting_svg).exists():
            from render_and_audit import _compare_untouched_svg_groups  # noqa: E402
            ep = _compare_untouched_svg_groups(Path(args.starting_svg), target_svg, change_records=change_records)
            if ep.get("checked"):
                for mk in ("untouched_xml_preservation_pct", "collateral_damage_count", "collateral_damage", "untouched_groups_total", "untouched_groups_preserved"):
                    if mk in ep:
                        diff_obj[mk] = ep[mk]
        save_json(prov_paths["pathway_diff_json"], diff_obj)
    manifest = {**build_meta, "artifacts": prov_paths}
    manifest_p = out_dir / "build_manifest.json"
    save_json(manifest_p, manifest)

    # Empty pre-validation report (DOM + visual audit runs in render_and_audit.py)
    val_rep = work_dir / "validation_report.json"
    save_json(val_rep, {"valid": True, "mode": mode, "audit_existing": True, "errors": [], "warnings": []})

    cmd_render = py + [
        str(SCRIPT_DIR / "render_and_audit.py"),
        "--spec", str(norm_spec_path),
        "--svg", str(target_svg),
        "--out-dir", str(out_dir),
        "--validation-report", str(val_rep),
        "--build-manifest", str(manifest_p),
        "--scale", str(args.scale),
    ]
    if args.case_json:
        cmd_render.extend(["--case-json", str(args.case_json)])
    extra_arg = _resolve_extra_result_fields(work_dir, args.extra_result_fields)
    if extra_arg:
        cmd_render.extend(["--extra-result-fields", extra_arg])
    if args.simulate_no_renderer:
        cmd_render.append("--simulate-no-renderer")
    rc_render = _run(cmd_render)

    cmd_check = py + [
        str(SCRIPT_DIR / "self_check.py"),
        "--out-dir", str(out_dir),
        "--out", str(work_dir / "self_check_report.json"),
    ]
    if args.case_json:
        cmd_check.extend(["--case-json", str(args.case_json)])
    rc_check = _run(cmd_check)

    if rc_render != 0 or rc_check != 0:
        print(f"[PIPELINE_ATTENTION] audit_existing rc_render={rc_render} rc_check={rc_check}; inspect {out_dir / 'qa_report.json'}")
        return 2
    print(f"[PIPELINE_OK] Path B --audit-existing verified under {out_dir}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Run full biological-mechanism-pathway pipeline (Path A declarative or Path B --audit-existing).")
    ap.add_argument("--spec", help="Path to pathway_spec.json (required for Path A; optional metadata for Path B)")
    ap.add_argument("--audit-existing", action="store_true", help="Mode B/C: audit, render & package a pathway_kit.py bespoke SVG or surgically edited SVG")
    ap.add_argument("--svg", help="Path to existing bespoke/edited SVG (for --audit-existing)")
    ap.add_argument("--surgical-ops", help="Mode C shortcut: JSON file of surgical ops to apply to --starting-svg via svg_surgical.py before auditing")
    ap.add_argument("--provenance-json", help="Optional provenance JSON (auto-loads work-dir/provenance.json if omitted)")
    ap.add_argument("--change-records-json", help="Optional change_records/pathway_diff JSON (auto-loads work-dir/pathway_diff.json if omitted)")
    ap.add_argument("--work-dir", required=True, help="Scratch working directory (/app/work)")
    ap.add_argument("--out-dir", required=True, help="Final deliverable output directory (/app/output)")
    ap.add_argument("--case-json", help="Optional path to /input/case.json")
    ap.add_argument("--corpus", help="Optional path to combined_source_corpus.txt (auto-detected under work-dir/inspect if omitted)")
    ap.add_argument("--svg-name", default="pathway_diagram.svg", help="Output SVG filename")
    ap.add_argument("--starting-svg", help="Optional existing .svg path override for edit mode or diffing")
    ap.add_argument("--extra-result-fields", help="Optional JSON string or path for custom output_contract keys")
    ap.add_argument("--scale", type=float, default=2.0, help="PNG render scale factor (default 2.0)")
    ap.add_argument("--simulate-no-renderer", action="store_true", help="Force renderer_unavailable fallback (for testing)")
    args = ap.parse_args()

    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    py = [sys.executable, "-B"]

    if args.surgical_ops:
        if not args.starting_svg or not Path(args.starting_svg).exists():
            print(f"[PIPELINE_FAIL] --surgical-ops requires an existing --starting-svg (got: {args.starting_svg!r})")
            return 2
        edited_svg = out_dir / args.svg_name
        diff_work = work_dir / "pathway_diff.json"
        ch_work = work_dir / "change_records.json"
        rc_surg = _run(py + [
            str(SCRIPT_DIR / "svg_surgical.py"),
            "--starting-svg", str(args.starting_svg),
            "--ops", str(args.surgical_ops),
            "--out-svg", str(edited_svg),
            "--out-diff", str(diff_work),
            "--out-changes", str(ch_work),
        ])
        if rc_surg != 0:
            print(f"[PIPELINE_FAIL] svg_surgical.py exited with code {rc_surg}")
            return rc_surg
        args.svg = str(edited_svg)
        args.change_records_json = str(diff_work)
        return run_audit_existing_mode(args, work_dir, out_dir, py)

    if args.audit_existing:
        return run_audit_existing_mode(args, work_dir, out_dir, py)

    if not args.spec:
        print("[PIPELINE_FAIL] Provide --spec <pathway_spec.json> (Path A) or --audit-existing --svg <path> (Path B).")
        return 2

    corpus = args.corpus
    if not corpus:
        auto_corpus = work_dir / "inspect" / "combined_source_corpus.txt"
        if auto_corpus.exists():
            corpus = str(auto_corpus)

    norm_spec = work_dir / "normalized_pathway_spec.json"
    val_rep = work_dir / "validation_report.json"

    # Step 1: Validate
    cmd_val = py + [
        str(SCRIPT_DIR / "validate_pathway.py"),
        "--spec", str(args.spec),
        "--out", str(val_rep),
        "--write-normalized", str(norm_spec),
    ]
    if corpus:
        cmd_val.extend(["--corpus", str(corpus)])
    rc_val = _run(cmd_val)
    spec_to_use = norm_spec if norm_spec.exists() else Path(args.spec)

    # Step 2: Build / Edit SVG + Evidence Map + Gold Standard (even if validation found blockers, save honest partial checkpoint!)
    cmd_build = py + [
        str(SCRIPT_DIR / "build_pathway_svg.py"),
        "--spec", str(spec_to_use),
        "--out-dir", str(out_dir),
        "--svg-name", args.svg_name,
    ]
    if args.starting_svg:
        cmd_build.extend(["--starting-svg", str(args.starting_svg)])
    rc_build = _run(cmd_build)
    if rc_build != 0:
        print(f"[PIPELINE_FAIL] build_pathway_svg.py exited with code {rc_build}")
        return rc_build

    # Step 3: Render PDF/PNG + DOM & Visual QA + result.json
    svg_path = out_dir / args.svg_name
    cmd_render = py + [
        str(SCRIPT_DIR / "render_and_audit.py"),
        "--spec", str(spec_to_use),
        "--svg", str(svg_path),
        "--out-dir", str(out_dir),
        "--validation-report", str(val_rep),
        "--build-manifest", str(out_dir / "build_manifest.json"),
        "--scale", str(args.scale),
    ]
    if args.case_json:
        cmd_render.extend(["--case-json", str(args.case_json)])
    extra_arg = _resolve_extra_result_fields(work_dir, args.extra_result_fields)
    if extra_arg:
        cmd_render.extend(["--extra-result-fields", extra_arg])
    if args.simulate_no_renderer:
        cmd_render.append("--simulate-no-renderer")
    rc_render = _run(cmd_render)

    # Step 4: Standalone Self-Check
    cmd_check = py + [
        str(SCRIPT_DIR / "self_check.py"),
        "--out-dir", str(out_dir),
        "--out", str(work_dir / "self_check_report.json"),
    ]
    if args.case_json:
        cmd_check.extend(["--case-json", str(args.case_json)])
    rc_check = _run(cmd_check)

    if rc_val != 0 or rc_render != 0 or rc_check != 0:
        print(f"[PIPELINE_ATTENTION] rc_val={rc_val} rc_render={rc_render} rc_check={rc_check}; inspect {out_dir / 'qa_report.json'}")
        return 2
    print(f"[PIPELINE_OK] All deliverables verified under {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
