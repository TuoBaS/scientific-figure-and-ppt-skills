#!/usr/bin/env python3
"""Preflight multi-source material inspector & skeleton generator for sci-diagram-studio.

Reads /input/case.json, /input/task.md, PDFs, Markdown/TXT/LaTeX materials,
CSV/TSV/JSON/XLSX data tables, existing .svg files, and reference images.
Emits inspection_report.json, indexed text files, optional PDF page renders/OCR,
and (with --emit-skeleton) a pre-wired draft_diagram_spec.json.
"""

from __future__ import annotations

import argparse
import json
import os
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

from common_utils import (
    atomic_write_json,
    atomic_write_text,
    canonical_xml_hash,
    detect_polarity_from_text,
    discover_system_fonts,
    ensure_dir,
    estimate_text_width,
    extract_figure_table_refs,
    extract_numeric_tokens,
    extract_pdf_pages,
    has_cjk,
    load_tabular_file,
    parse_float_safe,
    read_json,
    sha256_file,
    strip_ns,
)


def _parse_number_attr(val: Optional[str]) -> Optional[float]:
    if not val:
        return None
    m = re.match(r"^\s*([+-]?\d+(?:\.\d+)?)", str(val))
    return float(m.group(1)) if m else None


def _parse_style_dict(style_str: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in (style_str or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _get_elem_style_or_attr(elem: ET.Element, key: str, default: str = "") -> str:
    if key in elem.attrib:
        return elem.attrib[key]
    st = _parse_style_dict(elem.attrib.get("style", ""))
    return st.get(key.lower(), default)


def _summarize_table_columns(tinfo: Dict[str, Any]) -> Dict[str, Any]:
    """Compute exact numeric summary stats (min/max/mean/count/unit) and mixed-scale alerts."""
    stats: Dict[str, Any] = {}
    maxes: Dict[str, float] = {}
    for col in tinfo.get("columns", []):
        vals = [v for r in tinfo.get("rows", []) if (v := parse_float_safe(r.get(col))) is not None]
        if vals:
            mn, mx = min(vals), max(vals)
            stats[col] = {
                "count": len(vals),
                "min": round(mn, 6),
                "max": round(mx, 6),
                "mean": round(sum(vals) / len(vals), 6),
                "unit": tinfo.get("column_units", {}).get(col, ""),
            }
            if mx > 0 and not any(k in col.lower() for k in ("sd", "sem", "err", "std")):
                maxes[col] = mx
    # Detect incompatible units or >5x scale mismatch across plottable numeric columns (same-unit % shares 0-100% axis)
    units_seen = {tinfo.get("column_units", {}).get(c, "") for c in maxes if tinfo.get("column_units", {}).get(c, "")}
    all_percent = len(units_seen) == 1 and next(iter(units_seen)).strip().lower() in ("%", "percent", "pct")
    scale_ratio = (max(maxes.values()) / min(maxes.values())) if len(maxes) >= 2 and min(maxes.values()) > 0 else 1.0
    return {
        "column_stats": stats,
        "distinct_units": sorted(units_seen),
        "max_scale_ratio": round(scale_ratio, 2),
        "needs_dual_axis_or_facet": len(units_seen) > 1 or (scale_ratio > 5.0 and not all_percent),
    }


def inspect_svg_file(svg_path: Path, out_inventory_path: Optional[Path] = None) -> Dict[str, Any]:
    """Inspect an existing SVG file for full DOM forensic inventory, editability, fingerprints, and defects."""
    info: Dict[str, Any] = {
        "path": str(svg_path),
        "filename": svg_path.name,
        "status": "ok",
        "sha256": None,
        "viewBox": None,
        "width": None,
        "height": None,
        "top_level_groups": [],
        "all_groups": [],
        "text_elements": [],
        "tspan_elements": [],
        "path_and_line_elements": [],
        "markers": [],
        "style_classes": [],
        "node_groups": [],
        "edge_groups": [],
        "element_counts": {},
        "fonts_used": [],
        "diagnostics": [],
        "inventory_file": None,
        "error": None,
    }
    if not svg_path.exists():
        info["status"] = "missing"
        info["error"] = f"SVG not found: {svg_path}"
        if out_inventory_path is not None:
            atomic_write_json(out_inventory_path, info)
            info["inventory_file"] = str(out_inventory_path)
        return info

    info["sha256"] = sha256_file(svg_path)
    try:
        raw = svg_path.read_text(encoding="utf-8", errors="replace")
        root = ET.fromstring(raw)
    except Exception as exc:
        info["status"] = "corrupt"
        info["error"] = f"XML parse error: {exc}"
        info["diagnostics"].append({
            "code": "corrupt_svg_xml",
            "severity": "blocker",
            "detail": str(exc),
        })
        if out_inventory_path is not None:
            atomic_write_json(out_inventory_path, info)
            info["inventory_file"] = str(out_inventory_path)
        return info

    if strip_ns(root.tag) != "svg":
        info["status"] = "corrupt"
        info["error"] = f"Root tag is <{strip_ns(root.tag)}>, expected <svg>"
        if out_inventory_path is not None:
            atomic_write_json(out_inventory_path, info)
            info["inventory_file"] = str(out_inventory_path)
        return info

    vb_str = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    vb_vals: Optional[List[float]] = None
    if vb_str:
        parts = re.split(r"[\s,]+", vb_str.strip())
        if len(parts) == 4:
            try:
                vb_vals = [float(x) for x in parts]
            except ValueError:
                vb_vals = None
    w_attr = _parse_number_attr(root.attrib.get("width"))
    h_attr = _parse_number_attr(root.attrib.get("height"))
    info["viewBox"] = vb_vals
    info["width"] = w_attr if w_attr is not None else (vb_vals[2] if vb_vals else None)
    info["height"] = h_attr if h_attr is not None else (vb_vals[3] if vb_vals else None)

    if vb_vals is None:
        info["diagnostics"].append({
            "code": "missing_viewbox",
            "severity": "warning",
            "detail": "SVG lacks viewBox attribute; scaling across renderers may clip.",
        })

    # Element counts & parent mapping
    counts: Dict[str, int] = {}
    parent_map = {child: parent for parent in root.iter() for child in list(parent)}
    fonts_seen = set()

    for idx, ch in enumerate(list(root)):
        if strip_ns(ch.tag) == "g":
            gid = ch.attrib.get("id") or f"top_group_{idx + 1}"
            info["top_level_groups"].append({
                "id": gid,
                "data_layer": ch.attrib.get("data-layer", ""),
                "child_count": len(list(ch)),
                "canonical_hash": canonical_xml_hash(ch),
            })

    text_boxes: List[Tuple[str, float, float, float, float, str]] = []
    text_idx = 0
    path_idx = 0
    style_classes_seen = set()
    for elem in root.iter():
        tag = strip_ns(elem.tag)
        counts[tag] = counts.get(tag, 0) + 1

        if tag == "style" and (elem.text or "").strip():
            for cm in re.finditer(r"(\.[A-Za-z0-9_-]+)\s*\{([^}]+)\}", elem.text):
                cls_name = cm.group(1)
                if cls_name not in style_classes_seen:
                    style_classes_seen.add(cls_name)
                    info["style_classes"].append({"selector": cls_name, "rules": " ".join(cm.group(2).split())[:180]})

        if tag == "marker":
            info["markers"].append({
                "id": elem.attrib.get("id", ""),
                "viewBox": elem.attrib.get("viewBox", ""),
                "orient": elem.attrib.get("orient", ""),
                "markerWidth": elem.attrib.get("markerWidth", ""),
                "markerHeight": elem.attrib.get("markerHeight", ""),
            })

        if tag == "g":
            gid = elem.attrib.get("id", "")
            if gid:
                par = parent_map.get(elem)
                par_id = par.attrib.get("id", "") if (par is not None and strip_ns(par.tag) == "g") else "root"
                info["all_groups"].append({
                    "id": gid,
                    "parent_id": par_id,
                    "class": elem.attrib.get("class", ""),
                    "transform": elem.attrib.get("transform", ""),
                    "child_count": len(list(elem)),
                    "canonical_hash": canonical_xml_hash(elem),
                })
            if elem.attrib.get("data-node-id") or gid.startswith("node-"):
                info["node_groups"].append({
                    "id": gid,
                    "node_id": elem.attrib.get("data-node-id") or gid,
                    "role": elem.attrib.get("data-role", ""),
                    "zone_id": elem.attrib.get("data-zone-id", ""),
                    "source_ref": elem.attrib.get("data-source-ref", ""),
                    "canonical_hash": canonical_xml_hash(elem),
                })
            if elem.attrib.get("data-edge-id") or gid.startswith("edge-"):
                info["edge_groups"].append({
                    "id": gid,
                    "edge_id": elem.attrib.get("data-edge-id") or gid,
                    "relation_type": elem.attrib.get("data-relation-type", ""),
                    "source": elem.attrib.get("data-from", ""),
                    "target": elem.attrib.get("data-to", ""),
                    "canonical_hash": canonical_xml_hash(elem),
                })

        if tag in ("path", "line", "polyline", "polygon"):
            path_idx += 1
            anc_gid = ""
            cur = parent_map.get(elem)
            while cur is not None:
                if strip_ns(cur.tag) == "g" and cur.attrib.get("id"):
                    anc_gid = cur.attrib["id"]
                    break
                cur = parent_map.get(cur)
            p_rec: Dict[str, Any] = {
                "tag": tag,
                "id": elem.attrib.get("id") or f"{tag}_{path_idx}",
                "parent_group_id": anc_gid,
                "stroke": _get_elem_style_or_attr(elem, "stroke", ""),
                "fill": _get_elem_style_or_attr(elem, "fill", ""),
                "stroke_width": _get_elem_style_or_attr(elem, "stroke-width", ""),
                "stroke_dasharray": _get_elem_style_or_attr(elem, "stroke-dasharray", ""),
                "marker_end": _get_elem_style_or_attr(elem, "marker-end", ""),
                "marker_start": _get_elem_style_or_attr(elem, "marker-start", ""),
            }
            if tag == "path":
                p_rec["d_prefix"] = (elem.attrib.get("d", ""))[:90]
            elif tag == "line":
                p_rec["coords"] = [elem.attrib.get("x1"), elem.attrib.get("y1"), elem.attrib.get("x2"), elem.attrib.get("y2")]
            if len(info["path_and_line_elements"]) < 300:
                info["path_and_line_elements"].append(p_rec)

        if tag == "text":
            text_idx += 1
            txt = "".join(elem.itertext()).strip()
            if not txt:
                continue
            tid = elem.attrib.get("id") or f"text_{text_idx}"
            x = _parse_number_attr(elem.attrib.get("x")) or 0.0
            y = _parse_number_attr(elem.attrib.get("y")) or 0.0
            fs_str = _get_elem_style_or_attr(elem, "font-size", "12")
            fs = _parse_number_attr(fs_str) or 12.0
            ff = _get_elem_style_or_attr(elem, "font-family", "")
            fill_c = _get_elem_style_or_attr(elem, "fill", "")
            if ff:
                for f in ff.split(","):
                    fc = f.strip().strip("'\"")
                    if fc:
                        fonts_seen.add(fc)
            anchor = _get_elem_style_or_attr(elem, "text-anchor", "start")
            bold = _get_elem_style_or_attr(elem, "font-weight", "") in ("bold", "700", "600")
            est_w = estimate_text_width(txt, fs, bold=bold)
            est_h = fs * 1.2
            if anchor == "middle":
                x0, x1 = x - est_w / 2.0, x + est_w / 2.0
            elif anchor == "end":
                x0, x1 = x - est_w, x
            else:
                x0, x1 = x, x + est_w
            y0, y1 = y - fs * 0.9, y + fs * 0.3

            # Find closest ancestor group id
            anc_gid = ""
            cur = parent_map.get(elem)
            while cur is not None:
                if strip_ns(cur.tag) == "g" and cur.attrib.get("id"):
                    anc_gid = cur.attrib["id"]
                    break
                cur = parent_map.get(cur)

            info["text_elements"].append({
                "id": tid,
                "parent_group_id": anc_gid,
                "text": txt,
                "x": round(x, 2),
                "y": round(y, 2),
                "font_size": round(fs, 2),
                "font_family": ff,
                "fill": fill_c,
                "class": elem.attrib.get("class", ""),
                "text_anchor": anchor,
                "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
            })
            for tsi, ts in enumerate(list(elem)):
                if strip_ns(ts.tag) == "tspan" and (ts.text or "").strip():
                    info["tspan_elements"].append({
                        "parent_text_id": tid,
                        "parent_group_id": anc_gid,
                        "index": tsi,
                        "text": (ts.text or "").strip(),
                        "x": ts.attrib.get("x", elem.attrib.get("x", "")),
                        "y": ts.attrib.get("y", elem.attrib.get("y", "")),
                        "dy": ts.attrib.get("dy", ""),
                        "fill": _get_elem_style_or_attr(ts, "fill", fill_c),
                        "font_size": _get_elem_style_or_attr(ts, "font-size", fs_str),
                    })
            text_boxes.append((tid, x0, y0, x1, y1, txt))

            if fs < 7.0:
                info["diagnostics"].append({
                    "code": "tiny_font_size",
                    "severity": "warning",
                    "element_id": tid,
                    "detail": f"Text '{txt[:30]}' has font-size {fs}px (< 7px).",
                })
            if vb_vals is not None:
                vx, vy, vw, vh = vb_vals
                if x0 < vx - 6 or x1 > vx + vw + 6 or y0 < vy - 6 or y1 > vy + vh + 6:
                    info["diagnostics"].append({
                        "code": "text_outside_viewbox",
                        "severity": "warning",
                        "element_id": tid,
                        "detail": f"Text '{txt[:30]}' may extend outside viewBox {vb_vals}.",
                    })

    info["element_counts"] = counts
    info["fonts_used"] = sorted(fonts_seen)

    # Check raster-only SVG
    if counts.get("image", 0) > 0 and counts.get("text", 0) == 0 and (counts.get("rect", 0) + counts.get("path", 0) + counts.get("circle", 0)) <= 2:
        info["diagnostics"].append({
            "code": "raster_only_svg",
            "severity": "blocker",
            "detail": "SVG contains embedded raster <image> without editable text or vector primitives.",
        })

    # Pairwise text overlap check
    for i in range(len(text_boxes)):
        id1, a0, b0, a1, b1, t1 = text_boxes[i]
        for j in range(i + 1, len(text_boxes)):
            id2, c0, d0, c1, d1, t2 = text_boxes[j]
            ox = min(a1, c1) - max(a0, c0)
            oy = min(b1, d1) - max(b0, d0)
            if ox > 3.0 and oy > 2.5:
                info["diagnostics"].append({
                    "code": "overlapping_text_labels",
                    "severity": "warning",
                    "elements": [id1, id2],
                    "detail": f"Text '{t1[:24]}' overlaps with '{t2[:24]}' (overlap {ox:.1f}x{oy:.1f}px).",
                })

    if not info["top_level_groups"]:
        info["diagnostics"].append({
            "code": "flat_unstructured_svg",
            "severity": "warning",
            "detail": "No top-level semantic <g> layers found.",
        })

    if out_inventory_path is not None:
        atomic_write_json(out_inventory_path, info)
        info["inventory_file"] = str(out_inventory_path)

    return info


def extract_candidate_relations(text: str, source_name: str, max_items: int = 40) -> List[Dict[str, Any]]:
    """Scan sentences for scientific interactions/relationships as extraction hints."""
    if not text:
        return []
    rel_kw = re.compile(
        r"\b(activat\w*|inhibit\w*|repress\w*|suppress\w*|block\w*|promot\w*|induc\w*|upregulat\w*|downregulat\w*|"
        r"phosphorylat\w*|catalyz\w*|bind\w*|translocat\w*|transport\w*|contain\w*|localiz\w*|upstream|downstream|"
        r"feedback|converts?|produces?|feeds?\s+into|drives?|leads?\s+to)\b"
        r"|(激活|抑制|阻断|促进|诱导|上调|下调|磷酸化|催化|结合|转运|包含|位于|上游|下游|反馈|转化|驱动)",
        re.IGNORECASE,
    )
    sents = re.split(r"(?<=[。！？.!?])\s+|\n+", text)
    hits: List[Dict[str, Any]] = []
    seen = set()
    for s in sents:
        sc = " ".join(s.split()).strip()
        if len(sc) < 12 or len(sc) > 360:
            continue
        if rel_kw.search(sc):
            key = sc[:80].lower()
            if key in seen:
                continue
            seen.add(key)
            hits.append({
                "source_file": source_name,
                "polarity_hint": detect_polarity_from_text(sc) or "neutral_or_mixed",
                "sentence": sc,
            })
            if len(hits) >= max_items:
                break
    return hits


def render_pdf_pages_and_ocr(
    pdf_path: Path,
    out_dir: Path,
    dpi: int = 160,
    run_ocr: bool = False,
    is_scanned: bool = False,
    max_pages: int = 15,
) -> Dict[str, Any]:
    """Render PDF pages to PNG for visual reading and optionally OCR scanned pages."""
    pages_dir = ensure_dir(out_dir / "pdf_pages" / pdf_path.stem)
    rendered: List[str] = []
    ocr_pages: List[Dict[str, Any]] = []
    method = None

    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        for idx in range(min(len(doc), max_pages)):
            pix = doc[idx].get_pixmap(dpi=dpi)
            img_p = pages_dir / f"page_{idx + 1:03d}.png"
            pix.save(str(img_p))
            rendered.append(str(img_p))
        doc.close()
        method = "pymupdf"
    except Exception:
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            try:
                prefix = pages_dir / "page"
                subprocess.run(
                    [pdftoppm, "-png", "-r", str(dpi), "-l", str(max_pages), str(pdf_path), str(prefix)],
                    capture_output=True,
                    timeout=60,
                )
                rendered = [str(p) for p in sorted(pages_dir.glob("page*.png"))]
                method = "pdftoppm"
            except Exception:
                pass

    tesseract = shutil.which("tesseract") if (run_ocr and is_scanned and rendered) else None
    if tesseract:
        for i, img_str in enumerate(rendered):
            try:
                proc = subprocess.run(
                    [tesseract, img_str, "stdout", "--psm", "6"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    errors="replace",
                )
                if proc.returncode == 0:
                    ocr_pages.append({"page": i + 1, "text": proc.stdout.strip(), "char_count": len(proc.stdout.strip())})
            except Exception:
                pass

    return {
        "render_method": method,
        "rendered_pages": rendered,
        "ocr_used": bool(ocr_pages),
        "ocr_pages": ocr_pages,
    }


def _detect_case_constraints(case_data: Dict[str, Any], task_md_text: str, svgs: List[Dict[str, Any]]) -> Dict[str, Any]:
    joined = json.dumps(case_data, ensure_ascii=False) + "\n" + (task_md_text or "")
    low = joined.lower()

    # Check if an existing SVG is explicitly provided for editing
    starting_svg: Optional[str] = None
    for key in ("starting_svg", "source_svg", "input_svg", "existing_svg", "diagram_svg", "editable_svg"):
        val = case_data.get(key)
        if isinstance(val, str) and val.lower().endswith(".svg"):
            starting_svg = val
            break
    if not starting_svg and svgs:
        # Check if task mentions editing/revising an existing SVG
        edit_cue = any(w in low for w in ("edit", "modify", "revise", "update existing", "fix svg", "编辑", "修改已有", "局部修改", "改动"))
        if edit_cue or len(svgs) == 1:
            starting_svg = svgs[0]["path"]

    recommended_mode = "edit" if starting_svg and any(w in low for w in ("edit", "modify", "revise", "patch", "fix", "编辑", "修改", "修正", "更新")) else ("edit" if starting_svg and not any(w in low for w in ("from scratch", "从零生成", "新建示意图")) else "create")

    # Language detection
    if has_cjk(task_md_text) or any(w in low for w in ("中文", "chinese", "zh-cn")):
        if any(w in low for w in ("bilingual", "双语", "english and chinese")):
            language = "bilingual"
        elif any(w in low for w in ("in english", "英文图", "english labels")):
            language = "en"
        else:
            language = "zh"
    else:
        language = "en"

    # Journal preset
    journal_preset = "default_publication"
    if "nature" in low:
        journal_preset = "nature_single_col" if ("single" in low or "89 mm" in low or "89mm" in low) else "nature_double_col"
    elif "science" in low:
        journal_preset = "science_full"
    elif "cell" in low:
        journal_preset = "cell_full"
    elif any(w in low for w in ("slide", "presentation", "答辩", "ppt")):
        journal_preset = "presentation_16x9"

    # Palette preference
    palette = "nature_clean"
    if any(w in low for w in ("colorblind", "色盲", "okabe")):
        palette = "okabe_ito_colorblind"
    elif any(w in low for w in ("pathway", "gene", "protein", "receptor", "cell", "nucleus", "cytoplasm", "通路", "信号", "抑制", "激活", "基因", "蛋白")):
        palette = "bio_pathway"
    elif any(w in low for w in ("monochrome", "grayscale", "黑白")):
        palette = "monochrome_print"

    # Output contract discovery
    oc = case_data.get("output_contract")
    contract_fields: List[str] = []
    if isinstance(oc, dict):
        if isinstance(oc.get("required_fields"), list):
            contract_fields = [str(k) for k in oc["required_fields"]]
        elif isinstance(oc.get("fields"), list):
            contract_fields = [str(k) for k in oc["fields"]]
        elif isinstance(oc.get("properties"), dict):
            contract_fields = list(oc["properties"].keys())
        else:
            contract_fields = [k for k in oc.keys() if k not in ("format", "schema_version", "description", "notes")]
    elif isinstance(oc, list):
        contract_fields = [str(k) for k in oc]

    return {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or "unknown_case"),
        "recommended_mode": recommended_mode,
        "starting_svg": starting_svg,
        "language": language,
        "journal_preset": journal_preset,
        "palette": palette,
        "output_contract_fields": contract_fields,
        "requested_formats": ["svg", "pdf", "png"],
    }


def build_draft_skeleton(report: Dict[str, Any]) -> Dict[str, Any]:
    """Emit a pre-wired draft_diagram_spec.json to minimize agent planning turns."""
    cons = report["constraints"]
    mode = cons["recommended_mode"]
    case_id = cons["case_id"]
    title = report.get("case_title") or f"Scientific Diagram ({case_id})"

    if mode == "edit" and cons.get("starting_svg"):
        svg_info = next((s for s in report["svgs"] if s["path"] == cons["starting_svg"]), report["svgs"][0] if report["svgs"] else {})
        suggested_repairs: List[Dict[str, Any]] = []
        diag_codes = {d.get("code") for d in svg_info.get("diagnostics", [])}
        if "overlapping_text_labels" in diag_codes:
            suggested_repairs.append({
                "op_id": "op_auto_reflow",
                "action": "reflow_labels",
                "reason": "Resolve overlapping text labels detected during preflight inspection.",
                "source_ref": "preflight_svg_diagnostics",
            })
        if "missing_viewbox" in diag_codes or "tiny_font_size" in diag_codes:
            suggested_repairs.append({
                "op_id": "op_export_norm",
                "action": "normalize_export_compliance",
                "journal_preset": cons["journal_preset"],
                "reason": "Ensure installed font stack, explicit viewBox, and journal-compliant stroke/font floors.",
                "source_ref": "journal_export_standards",
            })
        return {
            "mode": "edit",
            "case_id": case_id,
            "title": title,
            "starting_svg": cons["starting_svg"],
            "palette": cons["palette"],
            "journal_preset": cons["journal_preset"],
            "inspection_report_path": report["report_path"],
            "edit_operations": [],
            "data_sources": [t["path"] for t in report["tables"] if t.get("status") == "ok"],
            "provenance_notes": [
                "Add only targeted, source-verified edit operations to edit_operations; keep untouched groups unmodified."
            ],
            "_suggested_repairs_hint": suggested_repairs,
            "_inventory_hint": {
                "node_groups": [g["id"] for g in svg_info.get("node_groups", [])[:20]],
                "edge_groups": [g["id"] for g in svg_info.get("edge_groups", [])[:20]],
                "sample_texts": [t["text"] for t in svg_info.get("text_elements", [])[:20]],
            },
        }

    # Create mode skeleton (zero literal placeholder trap strings!)
    panels: List[Dict[str, Any]] = []
    panels.append({
        "id": "panel_a",
        "panel_label": "(a)" if report["tables"] else "",
        "title": "Mechanism / Workflow Schematic",
        "kind": "schematic",
        "layout": "left_to_right",
        "zones": [
            {"id": "zone_1", "label": "Stage / Compartment 1"},
            {"id": "zone_2", "label": "Stage / Compartment 2"},
        ],
        "nodes": [
            {
                "id": "n1",
                "label": "Input Entity",
                "subtitle": "Condition / unit from source",
                "role": "input",
                "shape": "pill",
                "zone_id": "zone_1",
                "source_ref": "",
            },
            {
                "id": "n2",
                "label": "Core Mechanism",
                "subtitle": "Verified process",
                "role": "process",
                "shape": "rounded_rect",
                "zone_id": "zone_1",
                "source_ref": "",
            },
            {
                "id": "n3",
                "label": "Output / Phenotype",
                "subtitle": "Observed outcome",
                "role": "output",
                "shape": "rounded_rect",
                "zone_id": "zone_2",
                "source_ref": "",
            },
        ],
        "edges": [
            {
                "id": "e1",
                "source": "n1",
                "target": "n2",
                "relation_type": "activation",
                "label": "activates",
                "source_ref": "",
            },
            {
                "id": "e2",
                "source": "n2",
                "target": "n3",
                "relation_type": "flow",
                "label": "produces",
                "source_ref": "",
            },
        ],
    })

    # If verified tabular data exists, pre-wire Panel B as a data-bound chart!
    valid_tables = [t for t in report["tables"] if t.get("status") == "ok" and t.get("row_count", 0) > 0 and len(t.get("columns", [])) >= 2]
    if valid_tables:
        t0 = valid_tables[0]
        cols = t0["columns"]
        x_col = cols[0]
        y_cols = [c for c in cols[1:] if not any(k in c.lower() for k in ("sd", "sem", "err", "std", "note", "source"))][:4]
        if not y_cols:
            y_cols = cols[1:2]
        panels.append({
            "id": "panel_b",
            "panel_label": "(b)",
            "title": f"Source-Data Quantitative Panel ({t0['filename']})",
            "kind": "chart",
            "chart_type": "grouped_bar",
            "data_source": t0["path"],
            "x_column": x_col,
            "y_columns": y_cols,
            "x_label": x_col,
            "y_label": y_cols[0] if len(y_cols) == 1 else "Measured Value",
            "y_unit": t0["column_units"].get(y_cols[0], ""),
            "show_values": True,
            "source_ref": t0["filename"],
        })

    return {
        "mode": "create",
        "case_id": case_id,
        "title": title,
        "subtitle": "Source-bound editable scientific schematic (replace placeholder nodes with verified source entities)",
        "diagram_kind": "hybrid_schematic_and_chart" if valid_tables else "relationship_schematic",
        "palette": cons["palette"],
        "journal_preset": cons["journal_preset"],
        "schematic_not_experimental_data": not bool(valid_tables),
        "inspection_report_path": report["report_path"],
        "panels": panels,
        "legend": {"auto": True},
        "provenance_notes": [
            "All entities, relationships, polarities, and numeric values must cite exact source sections/pages/tables."
        ],
        "_candidate_relations_hint": report["source_ground_truth"]["candidate_relations"][:12],
    }


def inspect_workspace(
    input_dir: Path,
    out_dir: Path,
    case_json_path: Optional[Path] = None,
    render_pages: bool = False,
    ocr_if_scanned: bool = False,
    emit_skeleton: bool = False,
) -> Dict[str, Any]:
    ensure_dir(out_dir)

    case_data: Dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = read_json(case_json_path)
        except Exception as exc:
            case_data = {"_parse_error": str(exc)}
    elif (input_dir / "case.json").exists():
        case_json_path = input_dir / "case.json"
        try:
            case_data = read_json(case_json_path)
        except Exception as exc:
            case_data = {"_parse_error": str(exc)}

    task_md_path = input_dir / "task.md"
    task_md_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path.exists() else ""

    papers: List[Dict[str, Any]] = []
    text_docs: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    svgs: List[Dict[str, Any]] = []
    images: List[Dict[str, Any]] = []
    warnings: List[str] = []

    all_gt_tokens: List[Dict[str, Any]] = []
    all_gt_refs: List[str] = []
    all_cand_rels: List[Dict[str, Any]] = []

    # Discover files under input_dir (ignore hidden/cache)
    discovered_files: List[Path] = []
    if input_dir.exists():
        for root_dir, dirs, files in os.walk(input_dir):
            dirs[:] = [d for d in sorted(dirs) if not d.startswith(".") and d != "__pycache__"]
            for fn in sorted(files):
                if fn.startswith("."):
                    continue
                discovered_files.append(Path(root_dir) / fn)

    for fp in discovered_files:
        ext = fp.suffix.lower()
        if fp.name in ("case.json", "task.md"):
            continue
        if ext == ".pdf":
            pdf_info = extract_pdf_pages(fp, max_pages=100)
            if pdf_info["status"] == "ok":
                idx_lines = []
                full_text_parts = []
                for pg in pdf_info["pages"]:
                    idx_lines.append(f"=== PAGE {pg['page']} ===")
                    idx_lines.append(pg["text"])
                    full_text_parts.append(pg["text"])
                if render_pages or (ocr_if_scanned and pdf_info["is_likely_scanned"]):
                    ro = render_pdf_pages_and_ocr(
                        fp, out_dir, run_ocr=ocr_if_scanned, is_scanned=pdf_info["is_likely_scanned"]
                    )
                    pdf_info["page_renders"] = ro["rendered_pages"]
                    pdf_info["ocr_used"] = ro["ocr_used"]
                    if ro["ocr_pages"]:
                        for opg in ro["ocr_pages"]:
                            idx_lines.append(f"=== OCR PAGE {opg['page']} ===")
                            idx_lines.append(opg["text"])
                            full_text_parts.append(opg["text"])
                idx_file = out_dir / f"{fp.stem}_indexed_text.txt"
                atomic_write_text(idx_file, "\n".join(idx_lines))
                pdf_info["indexed_text_path"] = str(idx_file)
                joined_txt = "\n".join(full_text_parts)
                all_gt_tokens.extend(extract_numeric_tokens(joined_txt))
                for r in extract_figure_table_refs(joined_txt):
                    if r not in all_gt_refs:
                        all_gt_refs.append(r)
                all_cand_rels.extend(extract_candidate_relations(joined_txt, fp.name))
                # Trim full per-page raw text inside report JSON to keep report compact
                pdf_info["pages_summary"] = [
                    {"page": pg["page"], "char_count": pg["char_count"], "snippet": pg["text"][:160].replace("\n", " ")}
                    for pg in pdf_info["pages"]
                ]
                pdf_info.pop("pages", None)
            else:
                warnings.append(f"PDF '{fp.name}' status={pdf_info['status']}: {pdf_info.get('error')}")
            papers.append(pdf_info)

        elif ext in (".md", ".txt", ".tex", ".rst"):
            txt = fp.read_text(encoding="utf-8", errors="replace")
            idx_file = out_dir / f"{fp.stem}_indexed_text.txt"
            atomic_write_text(idx_file, txt)
            all_gt_tokens.extend(extract_numeric_tokens(txt))
            for r in extract_figure_table_refs(txt):
                if r not in all_gt_refs:
                    all_gt_refs.append(r)
            all_cand_rels.extend(extract_candidate_relations(txt, fp.name))
            text_docs.append({
                "path": str(fp),
                "filename": fp.name,
                "char_count": len(txt),
                "has_cjk": has_cjk(txt),
                "indexed_text_path": str(idx_file),
                "snippet": txt[:240].replace("\n", " "),
            })

        elif ext in (".csv", ".tsv", ".xlsx"):
            tinfo = load_tabular_file(fp)
            if tinfo["status"] == "ok":
                # Add table numeric ground truth (including column header units!)
                for row in tinfo["rows"]:
                    for col, val in row.items():
                        unit = tinfo["column_units"].get(col, "")
                        cell_str = f"{val} {unit}".strip()
                        all_gt_tokens.extend(extract_numeric_tokens(cell_str))
                        all_gt_tokens.extend(extract_numeric_tokens(str(val)))
                # Store compact preview + exact numeric summary stats in report
                tinfo_summary = dict(tinfo)
                tinfo_summary.update(_summarize_table_columns(tinfo))
                tinfo_summary["sample_rows"] = tinfo["rows"][:5]
                tinfo_summary.pop("rows", None)
                tables.append(tinfo_summary)
            else:
                warnings.append(f"Table '{fp.name}' status={tinfo['status']}: {tinfo.get('error')}")
                tables.append(tinfo)

        elif ext == ".json":
            tinfo = load_tabular_file(fp)
            if tinfo["status"] == "ok" and tinfo["row_count"] > 0:
                for row in tinfo["rows"]:
                    for col, val in row.items():
                        unit = tinfo["column_units"].get(col, "")
                        all_gt_tokens.extend(extract_numeric_tokens(f"{val} {unit}".strip()))
                tinfo_summary = dict(tinfo)
                tinfo_summary["sample_rows"] = tinfo["rows"][:5]
                tinfo_summary.pop("rows", None)
                tables.append(tinfo_summary)
            else:
                txt = fp.read_text(encoding="utf-8", errors="replace")
                all_gt_tokens.extend(extract_numeric_tokens(txt))
                text_docs.append({
                    "path": str(fp),
                    "filename": fp.name,
                    "char_count": len(txt),
                    "has_cjk": has_cjk(txt),
                    "snippet": txt[:240].replace("\n", " "),
                })

        elif ext == ".svg":
            inv_path = out_dir / f"{fp.stem}_svg_inventory.json"
            sinfo = inspect_svg_file(fp, out_inventory_path=inv_path)
            if sinfo["status"] != "ok":
                warnings.append(f"SVG '{fp.name}' status={sinfo['status']}: {sinfo.get('error')}")
            svgs.append(sinfo)

        elif ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"):
            img_meta: Dict[str, Any] = {"path": str(fp), "filename": fp.name, "size_bytes": fp.stat().st_size}
            try:
                from PIL import Image  # type: ignore
                with Image.open(fp) as im:
                    img_meta["width"] = im.width
                    img_meta["height"] = im.height
                    img_meta["mode"] = im.mode
            except Exception:
                pass
            images.append(img_meta)

    # Include task.md and case.json in ground truth tokens/refs
    if task_md_text:
        all_gt_tokens.extend(extract_numeric_tokens(task_md_text))
        for r in extract_figure_table_refs(task_md_text):
            if r not in all_gt_refs:
                all_gt_refs.append(r)
        all_cand_rels.extend(extract_candidate_relations(task_md_text, "task.md"))

    # Deduplicate numeric ground truth
    uniq_tokens: List[Dict[str, Any]] = []
    seen_tok = set()
    for t in all_gt_tokens:
        k = (t["value_str"], t["unit"])
        if k not in seen_tok:
            seen_tok.add(k)
            uniq_tokens.append(t)

    constraints = _detect_case_constraints(case_data, task_md_text, svgs)
    fonts_info = discover_system_fonts()
    report_path = str(out_dir / "inspection_report.json")

    report: Dict[str, Any] = {
        "schema_version": "1.0",
        "report_path": report_path,
        "case_id": constraints["case_id"],
        "case_title": case_data.get("title") or case_data.get("task_title") or "",
        "input_dir": str(input_dir),
        "constraints": constraints,
        "fonts": fonts_info,
        "papers": papers,
        "text_docs": text_docs,
        "tables": tables,
        "svgs": svgs,
        "svg_inventory": [
            {
                "filename": s.get("filename"),
                "path": s.get("path"),
                "inventory_file": s.get("inventory_file"),
                "viewBox": s.get("viewBox"),
                "top_level_groups": [g["id"] for g in s.get("top_level_groups", [])],
                "all_group_ids": [g["id"] for g in s.get("all_groups", [])[:80]],
                "text_count": len(s.get("text_elements", [])),
                "tspan_count": len(s.get("tspan_elements", [])),
                "path_line_count": len(s.get("path_and_line_elements", [])),
                "markers": [m["id"] for m in s.get("markers", []) if m.get("id")],
                "style_classes": [c["selector"] for c in s.get("style_classes", [])[:40]],
                "fonts_used": s.get("fonts_used", []),
                "diagnostics": s.get("diagnostics", []),
            }
            for s in svgs
        ],
        "reference_images": images,
        "source_ground_truth": {
            "figure_table_refs": all_gt_refs,
            "numeric_tokens": uniq_tokens[:300],
            "numeric_token_count": len(uniq_tokens),
            "candidate_relations": all_cand_rels[:60],
        },
        "warnings": warnings,
    }
    atomic_write_json(report_path, report)

    if emit_skeleton:
        skeleton = build_draft_skeleton(report)
        skel_path = out_dir / "draft_diagram_spec.json"
        atomic_write_json(skel_path, skeleton)
        report["draft_skeleton_path"] = str(skel_path)
        atomic_write_json(report_path, report)

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect scientific materials and emit pre-wired diagram spec skeleton.")
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json")
    parser.add_argument("--input-dir", type=str, required=True, help="Directory containing source materials")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for inspection artifacts")
    parser.add_argument("--render-pages", action="store_true", help="Render PDF pages to PNG for visual inspection")
    parser.add_argument("--ocr-if-scanned", action="store_true", help="Run tesseract OCR on low-text scanned PDFs")
    parser.add_argument("--emit-skeleton", action="store_true", help="Emit pre-wired draft_diagram_spec.json")
    args = parser.parse_args()

    report = inspect_workspace(
        input_dir=Path(args.input_dir),
        out_dir=Path(args.out_dir),
        case_json_path=Path(args.case_json) if args.case_json else None,
        render_pages=args.render_pages,
        ocr_if_scanned=args.ocr_if_scanned,
        emit_skeleton=args.emit_skeleton,
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "case_id": report["case_id"],
                "recommended_mode": report["constraints"]["recommended_mode"],
                "papers": len(report["papers"]),
                "tables": len(report["tables"]),
                "svgs": len(report["svgs"]),
                "report_path": report["report_path"],
                "draft_skeleton_path": report.get("draft_skeleton_path"),
                "warnings": report["warnings"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
