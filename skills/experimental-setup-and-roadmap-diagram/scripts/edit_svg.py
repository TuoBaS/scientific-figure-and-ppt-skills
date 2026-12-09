#!/usr/bin/env python3
"""Surgical Source-Preserving SVG Editor with layer-integrity SHA-256 verification and structured diff/change logs."""

from __future__ import annotations

import argparse
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (
    FLOW_MODALITIES,
    PALETTES,
    canonical_xml_hash,
    estimate_text_width,
    normalize_modality,
    read_json,
    sha256_text,
    write_json,
    write_text,
    xml_escape,
)
from symbols import default_symbol_size, render_entity_svg

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def _local_tag(el: ET.Element) -> str:
    return el.tag.split("}")[-1] if "}" in el.tag else el.tag


def _svg_tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def _canonical_el_hash(el: ET.Element) -> str:
    """Canonical XML SHA-256 invariant to attribute reordering and formatting whitespace."""
    return canonical_xml_hash(el)


def _parse_viewbox(root: ET.Element) -> Tuple[float, float, float, float]:
    vb = root.attrib.get("viewBox", "")
    parts = [p for p in re.split(r"[\s,]+", vb.strip()) if p]
    if len(parts) == 4:
        try:
            return tuple(float(x) for x in parts)  # type: ignore
        except Exception:
            pass
    w = float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "1000") or "1000") or 1000)
    h = float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "600") or "600") or 600)
    return (0.0, 0.0, w, h)


def _set_viewbox(root: ET.Element, x: float, y: float, w: float, h: float) -> None:
    root.attrib["viewBox"] = f"{x:.0f} {y:.0f} {w:.0f} {h:.0f}"
    root.attrib["width"] = f"{w:.0f}"
    root.attrib["height"] = f"{h:.0f}"


def _top_level_layer_of(root: ET.Element, target: ET.Element) -> Optional[str]:
    for idx, child in enumerate(root):
        if _local_tag(child) == "g":
            lid = child.attrib.get("id") or f"__anon_g_{idx}"
            if child is target:
                return lid
            for desc in child.iter():
                if desc is target:
                    return lid
    return None


def _find_by_id_or_attr(root: ET.Element, target_id: str) -> Optional[ET.Element]:
    if not target_id:
        return None
    for el in root.iter():
        if el.attrib.get("id") == target_id:
            return el
    for el in root.iter():
        if el.attrib.get("data-entity-id") == target_id or el.attrib.get("data-flow-id") == target_id:
            return el
    for prefix in ("entity-", "flow-", "flow-label-", "zone-"):
        cand = prefix + target_id
        for el in root.iter():
            if el.attrib.get("id") == cand:
                return el
    return None


def _entity_bbox_from_el(el: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    bb = el.attrib.get("data-bbox", "")
    if bb:
        parts = [p.strip() for p in bb.split(",")]
        if len(parts) == 4:
            try:
                return tuple(float(x) for x in parts)  # type: ignore
            except Exception:
                pass
    for child in el:
        if _local_tag(child) == "rect":
            try:
                return (
                    float(child.attrib.get("x", 0)),
                    float(child.attrib.get("y", 0)),
                    float(child.attrib.get("width", 120)),
                    float(child.attrib.get("height", 80)),
                )
            except Exception:
                pass
    return None


def _parse_svg_fragment(markup: str) -> ET.Element:
    wrapped = f'<svg xmlns="{SVG_NS}">{markup}</svg>'
    frag_root = ET.fromstring(wrapped)
    return list(frag_root)[0]


def _arrow_polygon_str(tip: Tuple[float, float], prev: Tuple[float, float], length: float = 9.5, half_w: float = 4.5) -> str:
    dx, dy = tip[0] - prev[0], tip[1] - prev[1]
    dist = math.hypot(dx, dy) or 1.0
    ux, uy = dx / dist, dy / dist
    bx, by = tip[0] - ux * length, tip[1] - uy * length
    px, py = -uy * half_w, ux * half_w
    return f"{tip[0]:.1f},{tip[1]:.1f} {bx + px:.1f},{by + py:.1f} {bx - px:.1f},{by - py:.1f}"


def _ensure_layer(root: ET.Element, layer_id: str) -> ET.Element:
    for child in root:
        if _local_tag(child) == "g" and child.attrib.get("id") == layer_id:
            return child
    g = ET.SubElement(root, _svg_tag("g"), {"id": layer_id})
    return g


def _extract_path_endpoints(d: str) -> Optional[Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]]]:
    nums = [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", d or "")]
    if len(nums) < 4:
        return None
    pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
    if len(pts) < 2:
        return None
    return pts[0], pts[1], pts[-2], pts[-1]


def edit_svg(
    source_svg: Path,
    edit_spec: Dict[str, Any],
    out_svg: Path,
    out_changes: Optional[Path] = None,
    out_diff: Optional[Path] = None,
) -> Dict[str, Any]:
    raw_before = source_svg.read_text(encoding="utf-8")
    tree = ET.parse(str(source_svg))
    root = tree.getroot()

    before_vb = _parse_viewbox(root)
    before_layers: Dict[str, str] = {}
    for idx, child in enumerate(root):
        if _local_tag(child) == "g":
            lid = child.attrib.get("id") or f"__anon_g_{idx}"
            before_layers[lid] = _canonical_el_hash(child)

    ops = edit_spec.get("edit_ops") or edit_spec.get("operations") or edit_spec.get("ops") or edit_spec.get("edits") or []
    if not isinstance(ops, list):
        ops = [ops]

    palette_key = root.attrib.get("data-palette", "okabe_ito")
    if palette_key not in PALETTES:
        palette_key = "okabe_ito"
    palette = PALETTES[palette_key]

    touched_layers: set = set()
    change_records: List[Dict[str, Any]] = []
    added_ids: List[str] = []
    removed_ids: List[str] = []
    modified_ids: List[str] = []

    for idx, raw_op in enumerate(ops):
        if not isinstance(raw_op, dict):
            continue
        op_type = str(raw_op.get("op") or raw_op.get("action") or raw_op.get("type") or "").strip().lower()
        reason = str(raw_op.get("reason") or raw_op.get("note") or "").strip()
        src_ref = raw_op.get("source_ref") or raw_op.get("source") or {}
        rec: Dict[str, Any] = {
            "index": idx + 1,
            "op": op_type,
            "status": "not_applied",
            "reason": reason,
            "source_ref": src_ref,
            "details": {},
        }

        if op_type in ("replace_text", "update_label", "update_parameter", "update_text"):
            target_id = str(raw_op.get("target_id") or raw_op.get("element_id") or raw_op.get("entity_id") or raw_op.get("id") or "").strip()
            old_text = str(raw_op.get("target_text") or raw_op.get("old_text") or raw_op.get("find") or "").strip()
            new_text = str(raw_op.get("new_text") or raw_op.get("value") or raw_op.get("replace") or "").strip()
            auto_fit = bool(raw_op.get("auto_fit_box", True))

            candidates: List[ET.Element] = []
            if target_id:
                container = _find_by_id_or_attr(root, target_id)
                if container is not None:
                    if _local_tag(container) == "text":
                        candidates = [container]
                    else:
                        candidates = [el for el in container.iter() if _local_tag(el) == "text"]
            else:
                candidates = [el for el in root.iter() if _local_tag(el) == "text"]

            matched_count = 0
            before_vals: List[str] = []
            for tel in candidates:
                full_t = "".join(tel.itertext())
                if old_text:
                    if old_text not in full_t:
                        continue
                    updated = full_t.replace(old_text, new_text)
                else:
                    if not target_id:
                        continue
                    updated = new_text
                before_vals.append(full_t)
                # Update cleanly (clear tspans if flattening single-line update, else replace direct text)
                if list(tel):
                    for ch in list(tel):
                        tel.remove(ch)
                tel.text = updated
                matched_count += 1
                lid = _top_level_layer_of(root, tel)
                if lid:
                    touched_layers.add(lid)
                modified_ids.append(target_id or tel.attrib.get("id") or "text_node")

                # Auto-widen sibling background pill rect if present directly before this <text>
                if auto_fit:
                    for parent in root.iter():
                        children = list(parent)
                        if tel in children:
                            pos = children.index(tel)
                            if pos > 0 and _local_tag(children[pos - 1]) == "rect":
                                rect = children[pos - 1]
                                try:
                                    fsize = float(tel.attrib.get("font-size", "10"))
                                    need_w = estimate_text_width(updated, fsize, bold=True) + 14.0
                                    cur_w = float(rect.attrib.get("width", "0"))
                                    cur_h = float(rect.attrib.get("height", "0"))
                                    if cur_h <= 26.0 and need_w > cur_w:
                                        cur_x = float(rect.attrib.get("x", "0"))
                                        dx_expand = (need_w - cur_w) / 2.0
                                        rect.attrib["x"] = f"{cur_x - dx_expand:.1f}"
                                        rect.attrib["width"] = f"{need_w:.1f}"
                                except Exception:
                                    pass
                            break
                if target_id and not old_text:
                    break

            if matched_count > 0:
                rec["status"] = "applied"
                rec["details"] = {"matched_count": matched_count, "before": before_vals, "after": new_text, "target_id": target_id}
            else:
                rec["status"] = "not_found"
                rec["details"] = {"target_id": target_id, "old_text": old_text}

        elif op_type in ("update_style", "recolor"):
            target_id = str(raw_op.get("target_id") or raw_op.get("element_id") or raw_op.get("id") or "").strip()
            el = _find_by_id_or_attr(root, target_id)
            if el is not None:
                style_attrs = {
                    k: str(raw_op[k])
                    for k in ("fill", "stroke", "stroke-width", "stroke-dasharray", "opacity")
                    if k in raw_op and raw_op[k] is not None
                }
                targets = [el] if _local_tag(el) != "g" else [c for c in el.iter() if _local_tag(c) in ("rect", "path", "line", "polygon", "circle", "ellipse", "text")]
                changed = 0
                for t in targets:
                    for k, v in style_attrs.items():
                        if k == "fill" and t.attrib.get("fill") == "none":
                            continue
                        t.attrib[k] = v
                        changed += 1
                lid = _top_level_layer_of(root, el)
                if lid:
                    touched_layers.add(lid)
                modified_ids.append(target_id)
                rec["status"] = "applied"
                rec["details"] = {"target_id": target_id, "attrs": style_attrs, "updates": changed}
            else:
                rec["status"] = "not_found"

        elif op_type == "switch_palette":
            # Remap harsh RGB/non-colorblind colors to Okabe-Ito colorblind-safe colors
            remap = {
                "#ff0000": "#D55E00", "red": "#D55E00",
                "#00ff00": "#009E73", "green": "#009E73", "#008000": "#009E73",
                "#0000ff": "#0072B2", "blue": "#0072B2",
                "#ffff00": "#E69F00", "yellow": "#E69F00",
                "#ff00ff": "#CC79A7", "magenta": "#CC79A7",
            }
            custom_map = raw_op.get("color_map")
            if isinstance(custom_map, dict):
                for k, v in custom_map.items():
                    remap[str(k).lower()] = str(v)
            replaced = 0
            for el in root.iter():
                for attr in ("fill", "stroke"):
                    val = el.attrib.get(attr, "").strip()
                    if val.lower() in remap:
                        el.attrib[attr] = remap[val.lower()]
                        replaced += 1
                        lid = _top_level_layer_of(root, el)
                        if lid:
                            touched_layers.add(lid)
            root.attrib["data-palette"] = "okabe_ito"
            rec["status"] = "applied"
            rec["details"] = {"colors_remapped": replaced, "palette": "okabe_ito"}

        elif op_type in ("add_entity", "add_node"):
            ent = raw_op.get("entity") if isinstance(raw_op.get("entity"), dict) else raw_op
            eid = str(ent.get("id") or f"added_ent_{idx + 1}").strip()
            norm_ent = {
                "id": eid,
                "label": str(ent.get("label") or ent.get("name") or eid).strip(),
                "sublabel": str(ent.get("sublabel") or "").strip(),
                "symbol": str(ent.get("symbol") or "generic_box").strip(),
                "step_number": str(ent.get("step_number") or "").strip(),
                "count": int(ent.get("count") or 1),
                "parameters": [
                    p if isinstance(p, dict) else {"name": "", "value": str(p), "unit": "", "raw": str(p)}
                    for p in (ent.get("parameters") or [])
                ],
                "badges": ent.get("badges") or [],
                "color": str(ent.get("color") or ""),
            }
            dw, dh = default_symbol_size(norm_ent["symbol"], norm_ent)
            w = float(ent.get("width") or dw)
            h = float(ent.get("height") or dh)

            vb_x, vb_y, vb_w, vb_h = _parse_viewbox(root)
            x_val, y_val = ent.get("x"), ent.get("y")
            if x_val is None or y_val is None:
                near = str(raw_op.get("near_entity") or "").strip()
                dx = float(raw_op.get("dx") or 210.0)
                dy = float(raw_op.get("dy") or 0.0)
                anchor_el = _find_by_id_or_attr(root, near) if near else None
                anchor_bb = _entity_bbox_from_el(anchor_el) if anchor_el is not None else None
                if anchor_bb:
                    x_val = anchor_bb[0] + dx
                    y_val = anchor_bb[1] + dy
                else:
                    x_val = vb_w - w - 40.0
                    y_val = 110.0
            x_f, y_f = float(x_val), float(y_val)

            # Expand viewBox cleanly if added node sits near/beyond right or bottom border
            need_w = max(vb_w, x_f + w + 42.0)
            need_h = max(vb_h, y_f + h + 42.0)
            if need_w > vb_w or need_h > vb_h:
                _set_viewbox(root, vb_x, vb_y, need_w, need_h)
                bg_layer = _find_by_id_or_attr(root, "layer-background")
                if bg_layer is not None:
                    rects = [c for c in bg_layer if _local_tag(c) == "rect"]
                    if len(rects) >= 1:
                        rects[0].attrib["width"] = f"{need_w:.1f}"
                        rects[0].attrib["height"] = f"{need_h:.1f}"
                    if len(rects) >= 2:
                        rects[1].attrib["width"] = f"{need_w - 12:.1f}"
                        rects[1].attrib["height"] = f"{need_h - 12:.1f}"
                    touched_layers.add("layer-background")

            markup, _ports = render_entity_svg(norm_ent, x_f, y_f, w, h, palette)
            new_el = _parse_svg_fragment(markup)
            ent_layer = _ensure_layer(root, "layer-entities")
            ent_layer.append(new_el)
            touched_layers.add("layer-entities")
            added_ids.append(f"entity-{eid}")
            rec["status"] = "applied"
            rec["details"] = {"entity_id": eid, "bbox": [round(x_f, 1), round(y_f, 1), round(w, 1), round(h, 1)]}

        elif op_type in ("add_flow", "add_edge"):
            fl = raw_op.get("flow") if isinstance(raw_op.get("flow"), dict) else raw_op
            fid = str(fl.get("id") or f"added_flow_{idx + 1}").strip()
            src = str(fl.get("source") or fl.get("from") or "").strip()
            tgt = str(fl.get("target") or fl.get("to") or "").strip()
            mod = normalize_modality(fl.get("modality") or fl.get("type") or "control_data_signal")
            mcfg = FLOW_MODALITIES[mod]
            label = str(fl.get("label") or "").strip()

            p1 = None
            p2 = None
            if fl.get("x1") is not None and fl.get("y1") is not None and fl.get("x2") is not None and fl.get("y2") is not None:
                p1 = (float(fl["x1"]), float(fl["y1"]))
                p2 = (float(fl["x2"]), float(fl["y2"]))
            else:
                sel = _find_by_id_or_attr(root, src)
                tel = _find_by_id_or_attr(root, tgt)
                sbb = _entity_bbox_from_el(sel) if sel is not None else None
                tbb = _entity_bbox_from_el(tel) if tel is not None else None
                if sbb and tbb:
                    scx, scy = sbb[0] + sbb[2] / 2.0, sbb[1] + sbb[3] / 2.0
                    tcx, tcy = tbb[0] + tbb[2] / 2.0, tbb[1] + tbb[3] / 2.0
                    if abs(tcx - scx) >= abs(tcy - scy):
                        p1 = (sbb[0] + sbb[2], scy) if tcx >= scx else (sbb[0], scy)
                        p2 = (tbb[0], tcy) if tcx >= scx else (tbb[0] + tbb[2], tcy)
                    else:
                        p1 = (scx, sbb[1] + sbb[3]) if tcy >= scy else (scx, sbb[1])
                        p2 = (tcx, tbb[1]) if tcy >= scy else (tcx, tbb[1] + tbb[3])

            if p1 and p2:
                # Gather all other entity bounding boxes for obstacle-free orthogonal routing
                obs_boxes: List[Tuple[float, float, float, float]] = []
                for el_c in root.iter():
                    if _local_tag(el_c) == "g" and el_c.attrib.get("data-entity-id"):
                        eid_c = el_c.attrib["data-entity-id"]
                        if eid_c not in (src, tgt):
                            bb_c = _entity_bbox_from_el(el_c)
                            if bb_c:
                                obs_boxes.append(bb_c)

                def _seg_hits(a: Tuple[float, float], b: Tuple[float, float], r: Tuple[float, float, float, float]) -> bool:
                    rx, ry, rw, rh = r
                    pad = 4.0
                    if max(a[0], b[0]) < rx - pad or min(a[0], b[0]) > rx + rw + pad:
                        return False
                    if max(a[1], b[1]) < ry - pad or min(a[1], b[1]) > ry + rh + pad:
                        return False
                    return True

                def _hits(path_pts: List[Tuple[float, float]]) -> int:
                    return sum(1 for i in range(len(path_pts) - 1) for ob in obs_boxes if _seg_hits(path_pts[i], path_pts[i + 1], ob))

                def _plen(path_pts: List[Tuple[float, float]]) -> float:
                    return sum(math.hypot(path_pts[i + 1][0] - path_pts[i][0], path_pts[i + 1][1] - path_pts[i][1]) for i in range(len(path_pts) - 1))

                mid_x = (p1[0] + p2[0]) / 2.0
                max_ob_y = max([ob[1] + ob[3] for ob in obs_boxes], default=max(p1[1], p2[1])) + 24.0
                min_ob_y = min([ob[1] for ob in obs_boxes], default=min(p1[1], p2[1])) - 24.0
                cands: List[List[Tuple[float, float]]] = [
                    [p1, p2],
                    [p1, (mid_x, p1[1]), (mid_x, p2[1]), p2],
                    [p1, (p1[0], max_ob_y), (p2[0], max_ob_y), p2],
                    [p1, (p1[0], min_ob_y), (p2[0], min_ob_y), p2],
                ]
                # Prefer bottom-port-to-bottom-port detour if straight/Z-bend hits obstacles
                sel_e = _find_by_id_or_attr(root, src)
                tel_e = _find_by_id_or_attr(root, tgt)
                sbb_e = _entity_bbox_from_el(sel_e) if sel_e is not None else None
                tbb_e = _entity_bbox_from_el(tel_e) if tel_e is not None else None
                if sbb_e and tbb_e:
                    sp_bot = (sbb_e[0] + sbb_e[2] / 2.0, sbb_e[1] + sbb_e[3])
                    tp_bot = (tbb_e[0] + tbb_e[2] / 2.0, tbb_e[1] + tbb_e[3])
                    gutter_y = max(sp_bot[1], tp_bot[1], max_ob_y) + 14.0
                    cands.append([sp_bot, (sp_bot[0], gutter_y), (tp_bot[0], gutter_y), tp_bot])
                    # Also try going via horizontal gap between rows if target is higher
                    gap_y = tbb_e[1] + tbb_e[3] + 22.0
                    cands.append([(sbb_e[0], sbb_e[1] + sbb_e[3] / 2.0), (sbb_e[0] - 20.0, sbb_e[1] + sbb_e[3] / 2.0), (sbb_e[0] - 20.0, gap_y), (tp_bot[0], gap_y), tp_bot])

                pts = min(cands, key=lambda c: (_hits(c), round(_plen(c), 1)))
                # Trim end for arrow
                dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
                dist = math.hypot(dx, dy) or 1.0
                trim_end = (pts[-2][0] + dx * max(0.0, dist - 7.5) / dist, pts[-2][1] + dy * max(0.0, dist - 7.5) / dist)
                d_cmds = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"] + [f"L {pt[0]:.1f} {pt[1]:.1f}" for pt in pts[1:-1]] + [f"L {trim_end[0]:.1f} {trim_end[1]:.1f}"]
                dash_attr = f' stroke-dasharray="{mcfg["dasharray"]}"' if mcfg.get("dasharray") else ""
                arr = _arrow_polygon_str(pts[-1], pts[-2])
                frag = (
                    f'<g id="flow-{xml_escape(fid)}" class="diagram-flow" data-flow-id="{xml_escape(fid)}" '
                    f'data-source="{xml_escape(src)}" data-target="{xml_escape(tgt)}" data-modality="{xml_escape(mod)}">'
                    f'<path d="{" ".join(d_cmds)}" fill="none" stroke="{mcfg["color"]}" stroke-width="{mcfg["width"]:.1f}"{dash_attr} stroke-linecap="round" stroke-linejoin="round"/>'
                    f'<polygon points="{arr}" fill="{mcfg["color"]}"/></g>'
                )
                fl_layer = _ensure_layer(root, "layer-flows")
                fl_layer.append(_parse_svg_fragment(frag))
                touched_layers.add("layer-flows")
                added_ids.append(f"flow-{fid}")

                if label:
                    # Place label cleanly on the longest segment of the chosen obstacle-free path
                    best_seg = max(range(len(pts) - 1), key=lambda i: math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]))
                    sa, sb = pts[best_seg], pts[best_seg + 1]
                    mx = (sa[0] + sb[0]) / 2.0
                    my = (sa[1] + sb[1]) / 2.0 - 11.0
                    lw = estimate_text_width(label, 9.6, bold=True) + 12.0
                    lbl_frag = (
                        f'<g id="flow-label-{xml_escape(fid)}" class="flow-label" data-flow-id="{xml_escape(fid)}">'
                        f'<rect x="{mx - lw / 2:.1f}" y="{my - 9:.1f}" width="{lw:.1f}" height="18" rx="4" fill="#FFFFFF" fill-opacity="0.95" stroke="{mcfg["color"]}" stroke-width="0.9"/>'
                        f'<text x="{mx:.1f}" y="{my + 3.4:.1f}" text-anchor="middle" font-size="9.6" font-weight="600" fill="#0F172A">{xml_escape(label)}</text></g>'
                    )
                    lbl_layer = _ensure_layer(root, "layer-flow-labels")
                    lbl_layer.append(_parse_svg_fragment(lbl_frag))
                    touched_layers.add("layer-flow-labels")

                # Sync legend cleanly: reuse an empty horizontal column slot on the last row before expanding height!
                leg = _find_by_id_or_attr(root, "layer-legend")
                if leg is not None:
                    existing_items = [el for el in leg if _local_tag(el) == "g" and el.attrib.get("data-modality")]
                    existing_mods = {el.attrib.get("data-modality") for el in existing_items}
                    if mod not in existing_mods:
                        leg_rect = next((c for c in leg if _local_tag(c) == "rect"), None)
                        if leg_rect is not None:
                            lx = float(leg_rect.attrib.get("x", 36))
                            ly = float(leg_rect.attrib.get("y", 400))
                            lw_leg = float(leg_rect.attrib.get("width", 700))
                            lh = float(leg_rect.attrib.get("height", 60))
                            cols_per_row = 4 if lw_leg >= 800 else 3
                            col_w = (lw_leg - 28.0) / cols_per_row
                            slot_idx = len(existing_items)
                            r_i = slot_idx // cols_per_row
                            c_i = slot_idx % cols_per_row
                            item_x = lx + 14.0 + c_i * col_w
                            item_y = ly + 40.0 + r_i * 24.0
                            need_h = 34.0 + (r_i + 1) * 24.0 + 10.0
                            if need_h > lh:
                                delta_h = need_h - lh
                                leg_rect.attrib["height"] = f"{need_h:.1f}"
                                # Shift footer down cleanly and expand canvas height so nothing collides
                                foot = _find_by_id_or_attr(root, "layer-footer")
                                if foot is not None:
                                    cur_tr = foot.attrib.get("transform", "").strip()
                                    foot.attrib["transform"] = f"{cur_tr} translate(0,{delta_h:.1f})".strip()
                                    touched_layers.add("layer-footer")
                                vbx, vby, vbw, vbh = _parse_viewbox(root)
                                _set_viewbox(root, vbx, vby, vbw, vbh + delta_h)
                            leg_frag = (
                                f'<g class="legend-item" data-modality="{xml_escape(mod)}">'
                                f'<line x1="{item_x:.1f}" y1="{item_y - 3:.1f}" x2="{item_x + 26:.1f}" y2="{item_y - 3:.1f}" stroke="{mcfg["color"]}" stroke-width="{mcfg["width"]:.1f}"{dash_attr}/>'
                                f'<polygon points="{item_x + 33:.1f},{item_y - 3:.1f} {item_x + 25:.1f},{item_y - 6.8:.1f} {item_x + 25:.1f},{item_y + 0.8:.1f}" fill="{mcfg["color"]}"/>'
                                f'<text x="{item_x + 40:.1f}" y="{item_y + 0.8:.1f}" font-size="9.8" fill="#334155">{xml_escape(mcfg["label_zh"] + " (" + mcfg["label_en"] + ")")}</text></g>'
                            )
                            leg.append(_parse_svg_fragment(leg_frag))
                            touched_layers.add("layer-legend")

                rec["status"] = "applied"
                rec["details"] = {"flow_id": fid, "source": src, "target": tgt, "modality": mod}
            else:
                rec["status"] = "not_found"
                rec["details"] = {"source": src, "target": tgt}

        elif op_type == "reverse_flow":
            target_id = str(raw_op.get("target_id") or raw_op.get("flow_id") or "").strip()
            fg = _find_by_id_or_attr(root, target_id)
            if fg is not None:
                path_el = next((c for c in fg if _local_tag(c) == "path"), None)
                poly_el = next((c for c in fg if _local_tag(c) == "polygon"), None)
                if path_el is not None and poly_el is not None:
                    ep = _extract_path_endpoints(path_el.attrib.get("d", ""))
                    if ep:
                        p0, p1, _pm2, _pm1 = ep
                        poly_el.attrib["points"] = _arrow_polygon_str(p0, p1)
                        old_s = fg.attrib.get("data-source", "")
                        old_t = fg.attrib.get("data-target", "")
                        if old_s and old_t:
                            fg.attrib["data-source"] = old_t
                            fg.attrib["data-target"] = old_s
                        lid = _top_level_layer_of(root, fg)
                        if lid:
                            touched_layers.add(lid)
                        modified_ids.append(target_id)
                        rec["status"] = "applied"
                        rec["details"] = {"flow_id": target_id, "new_source": old_t, "new_target": old_s}
            if rec["status"] != "applied":
                rec["status"] = "not_found"

        elif op_type in ("translate_element", "nudge_label", "move_element"):
            target_id = str(raw_op.get("target_id") or raw_op.get("element_id") or raw_op.get("id") or "").strip()
            dx = float(raw_op.get("dx") or 0.0)
            dy = float(raw_op.get("dy") or 0.0)
            el = _find_by_id_or_attr(root, target_id)
            if el is not None:
                cur_tr = el.attrib.get("transform", "").strip()
                new_tr = f"{cur_tr} translate({dx:.1f},{dy:.1f})".strip()
                el.attrib["transform"] = new_tr
                lid = _top_level_layer_of(root, el)
                if lid:
                    touched_layers.add(lid)
                modified_ids.append(target_id)
                rec["status"] = "applied"
                rec["details"] = {"target_id": target_id, "dx": dx, "dy": dy}
            else:
                rec["status"] = "not_found"

        elif op_type == "remove_element":
            target_id = str(raw_op.get("target_id") or raw_op.get("element_id") or raw_op.get("id") or "").strip()
            target = _find_by_id_or_attr(root, target_id)
            if target is not None:
                lid = _top_level_layer_of(root, target)
                for parent in root.iter():
                    if target in list(parent):
                        parent.remove(target)
                        if lid:
                            touched_layers.add(lid)
                        removed_ids.append(target_id)
                        rec["status"] = "applied"
                        rec["details"] = {"removed_id": target_id}
                        break
            else:
                rec["status"] = "not_found"

        else:
            rec["status"] = "unsupported_op"
            rec["details"] = {"op": op_type}

        change_records.append(rec)

    # Serialize edited SVG cleanly
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    xml_out = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    write_text(out_svg, xml_out)

    # Compute after-layer SHA-256 fingerprints & verify untouched-layer integrity
    after_vb = _parse_viewbox(root)
    after_layers: Dict[str, str] = {}
    for idx, child in enumerate(root):
        if _local_tag(child) == "g":
            lid = child.attrib.get("id") or f"__anon_g_{idx}"
            after_layers[lid] = _canonical_el_hash(child)

    untouched_preserved: List[str] = []
    untouched_corrupted: List[str] = []
    for lid, bhash in before_layers.items():
        if lid in touched_layers:
            continue
        if after_layers.get(lid) == bhash:
            untouched_preserved.append(lid)
        else:
            untouched_corrupted.append(lid)

    svg_diff = {
        "source_svg": str(source_svg),
        "edited_svg": str(out_svg),
        "source_sha256": sha256_text(raw_before),
        "edited_sha256": sha256_text(xml_out),
        "viewBox_before": list(before_vb),
        "viewBox_after": list(after_vb),
        "touched_layers": sorted(touched_layers),
        "untouched_layers_preserved": sorted(untouched_preserved),
        "untouched_layers_corrupted": sorted(untouched_corrupted),
        "untouched_integrity_ok": len(untouched_corrupted) == 0,
        "added_ids": added_ids,
        "removed_ids": removed_ids,
        "modified_ids": sorted(set(modified_ids)),
        "applied_count": sum(1 for r in change_records if r["status"] == "applied"),
        "total_ops": len(change_records),
    }

    if out_changes:
        write_json(out_changes, change_records)
    if out_diff:
        write_json(out_diff, svg_diff)

    return {
        "edited_svg": str(out_svg),
        "change_records": change_records,
        "svg_diff": svg_diff,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Surgically edit an existing SVG while preserving untouched layers.")
    parser.add_argument("--source-svg", required=True, help="Existing source .svg path.")
    parser.add_argument("--edit-ops", required=True, help="JSON file containing edit_ops.")
    parser.add_argument("--out-svg", required=True, help="Output edited .svg path.")
    parser.add_argument("--out-changes", default="", help="Optional change_records.json output path.")
    parser.add_argument("--out-diff", default="", help="Optional svg_diff.json output path.")
    args = parser.parse_args()

    spec = read_json(args.edit_ops)
    res = edit_svg(
        source_svg=Path(args.source_svg),
        edit_spec=spec,
        out_svg=Path(args.out_svg),
        out_changes=Path(args.out_changes) if args.out_changes else None,
        out_diff=Path(args.out_diff) if args.out_diff else None,
    )
    diff = res["svg_diff"]
    print(
        f"[EDIT_OK] {res['edited_svg']} applied={diff['applied_count']}/{diff['total_ops']} "
        f"touched={diff['touched_layers']} untouched_preserved={len(diff['untouched_layers_preserved'])} "
        f"corrupted={len(diff['untouched_layers_corrupted'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
