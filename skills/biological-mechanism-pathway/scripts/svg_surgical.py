#!/usr/bin/env python3
"""Universal External SVG Surgical Editor with C14N XML SHA-256 Preservation (Mode C).

Works on ANY external .svg (BioRender, Inkscape, Illustrator, Matplotlib, hand-coded
SVG, or internally generated SVGs). Matches targets by target_id (id / data-entity-id /
inkscape:label), exact match_text, regex_text, or CSS selector, applies zero-collateral
atomic operations, and computes exact C14N XML SHA-256 preservation across all
untouched <g> layers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (  # noqa: E402
    INTERACTION_SPECS,
    PTM_BADGE_STYLES,
    build_svg_font_stack,
    canonicalize_interaction,
    discover_system_fonts,
    estimate_text_width,
    load_json,
    pick_readable_text_color,
    save_json,
    save_text,
    xml_escape,
)


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


# ---------------------------------------------------------------------------
# C14N XML SHA-256 Fingerprinting & Style Helpers
# ---------------------------------------------------------------------------
def canonical_xml_sha256(el: ET.Element) -> str:
    """Compute SHA-256 of canonicalized XML subtree (immune to attribute-order noise)."""
    raw = ET.tostring(el, encoding="unicode")
    try:
        canon = ET.canonicalize(raw, strip_text=True)
    except Exception:
        canon = re.sub(r"\s+", " ", raw).strip()
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _get_label(el: ET.Element) -> str:
    for k, v in el.attrib.items():
        if k.endswith("}label") or k == "inkscape:label":
            return v
    return ""


def _group_key(el: ET.Element) -> str:
    return el.attrib.get("id") or _get_label(el) or ""


def _parse_style(style_str: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in (style_str or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _dump_style(style_map: Dict[str, str]) -> str:
    return ";".join(f"{k}:{v}" for k, v in style_map.items() if v)


def _set_paint_prop(el: ET.Element, prop: str, value: str) -> None:
    """Update fill/stroke/marker-end in inline CSS style if present, else as XML attribute."""
    if "style" in el.attrib and el.attrib["style"].strip():
        sm = _parse_style(el.attrib["style"])
        if prop in sm or prop in ("fill", "stroke", "stroke-width", "stroke-dasharray", "marker-end", "font-style", "font-family"):
            sm[prop] = value
            el.attrib["style"] = _dump_style(sm)
            if prop in el.attrib:
                el.attrib[prop] = value
            return
    el.attrib[prop] = value


def _get_paint_prop(el: ET.Element, prop: str) -> str:
    sm = _parse_style(el.attrib.get("style", ""))
    return sm.get(prop) or el.attrib.get(prop, "")


def _parse_svg_fragment(frag: str) -> ET.Element:
    return ET.fromstring(f'<svg xmlns="{SVG_NS}">{frag}</svg>')[0]


def _ensure_defs(root: ET.Element) -> ET.Element:
    for ch in root:
        if ch.tag.split("}")[-1] == "defs":
            return ch
    defs = ET.Element(f"{{{SVG_NS}}}defs")
    root.insert(0, defs)
    return defs


def _ensure_surgical_marker(root: ET.Element, polarity: str) -> str:
    """Ensure crisp crimson T-bar or navy activation arrow <marker> exists in <defs>."""
    defs = _ensure_defs(root)
    if polarity == "negative":
        mid = "surgical-tbar-crimson"
        if not any(el.attrib.get("id") == mid for el in defs):
            frag = (
                f'<marker id="{mid}" viewBox="0 0 12 20" refX="9" refY="10" '
                f'markerWidth="10" markerHeight="16" orient="auto" markerUnits="strokeWidth">'
                f'<line x1="9" y1="2" x2="9" y2="18" stroke="#C53030" stroke-width="2.6" stroke-linecap="round"/>'
                f'</marker>'
            )
            defs.append(_parse_svg_fragment(frag))
        return mid
    mid = "surgical-arrow-navy"
    if not any(el.attrib.get("id") == mid for el in defs):
        frag = (
            f'<marker id="{mid}" viewBox="0 0 12 12" refX="10" refY="6" '
            f'markerWidth="9" markerHeight="9" orient="auto" markerUnits="strokeWidth">'
            f'<path d="M 1 1 L 11 6 L 1 11 z" fill="#1E3A5F"/>'
            f'</marker>'
        )
        defs.append(_parse_svg_fragment(frag))
    return mid


def _estimate_bbox(el: ET.Element) -> Tuple[float, float, float, float]:
    """Estimate (x, y, w, h) bounding box of an element or <g> (accounting for translate transforms)."""
    tx, ty = 0.0, 0.0
    tf = el.attrib.get("transform", "")
    m_tr = re.search(r"translate\(\s*([-+]?\d+(?:\.\d+)?)(?:[\s,]+([-+]?\d+(?:\.\d+)?))?\s*\)", tf)
    if m_tr:
        tx = float(m_tr.group(1))
        ty = float(m_tr.group(2) or 0.0)
    xs: List[float] = []
    ys: List[float] = []
    for sub in el.iter():
        for ak in ("x", "cx", "x1", "x2"):
            if ak in sub.attrib:
                try:
                    v = float(re.sub(r"[^0-9.+-]", "", sub.attrib[ak])) + tx
                    xs.append(v)
                    if ak == "x" and "width" in sub.attrib:
                        xs.append(v + float(re.sub(r"[^0-9.+-]", "", sub.attrib["width"])))
                except ValueError:
                    pass
        for ak in ("y", "cy", "y1", "y2"):
            if ak in sub.attrib:
                try:
                    v = float(re.sub(r"[^0-9.+-]", "", sub.attrib[ak])) + ty
                    ys.append(v)
                    if ak == "y" and "height" in sub.attrib:
                        ys.append(v + float(re.sub(r"[^0-9.+-]", "", sub.attrib["height"])))
                except ValueError:
                    pass
    if not xs or not ys:
        return (200.0, 200.0, 120.0, 44.0)
    return (min(xs), min(ys), max(30.0, max(xs) - min(xs)), max(22.0, max(ys) - min(ys)))


# ---------------------------------------------------------------------------
# Universal Target Matcher (target_id / match_text / regex_text / CSS selector)
# ---------------------------------------------------------------------------
def _find_targets(root: ET.Element, op: Dict[str, Any]) -> List[ET.Element]:
    target_id = str(op.get("target_id") or op.get("id") or "").strip()
    match_text = str(op.get("match_text") or op.get("old_text") or "").strip()
    regex_text = str(op.get("regex_text") or "").strip()
    selector = str(op.get("selector") or "").strip()

    found: List[ET.Element] = []
    if target_id:
        clean_id = target_id.lstrip("#")
        for el in root.iter():
            if (
                el.attrib.get("id") in (clean_id, f"node-{clean_id}", f"edge-{clean_id}")
                or el.attrib.get("data-entity-id") == clean_id
                or el.attrib.get("data-edge-id") == clean_id
                or _get_label(el) == clean_id
            ):
                found.append(el)
        if found:
            return found

    if selector:
        # Support #id, .class, tag#id, tag.class, tag[attr="val"], tag
        m_attr = re.match(r"^([a-zA-Z0-9_*]+)?\[([a-zA-Z0-9_:-]+)=['\"]?([^'\"\]]+)['\"]?\]$", selector)
        if m_attr:
            want_tag, ak, av = m_attr.group(1), m_attr.group(2), m_attr.group(3)
            for el in root.iter():
                tag = el.tag.split("}")[-1]
                if (not want_tag or want_tag == "*" or tag == want_tag) and el.attrib.get(ak) == av:
                    found.append(el)
        elif selector.startswith("#"):
            sid = selector[1:]
            for el in root.iter():
                if el.attrib.get("id") == sid:
                    found.append(el)
        elif selector.startswith("."):
            cls = selector[1:]
            for el in root.iter():
                if cls in el.attrib.get("class", "").split():
                    found.append(el)
        elif "#" in selector:
            t_want, sid = selector.split("#", 1)
            for el in root.iter():
                if el.tag.split("}")[-1] == t_want and el.attrib.get("id") == sid:
                    found.append(el)
        elif "." in selector:
            t_want, cls = selector.split(".", 1)
            for el in root.iter():
                if el.tag.split("}")[-1] == t_want and cls in el.attrib.get("class", "").split():
                    found.append(el)
        else:
            for el in root.iter():
                if el.tag.split("}")[-1] == selector:
                    found.append(el)
        if found:
            return found

    if match_text:
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag in ("text", "tspan"):
                txt = "".join(el.itertext()).strip()
                if txt == match_text:
                    found.append(el)
        if found:
            return found

    if regex_text:
        pat = re.compile(regex_text)
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag in ("text", "tspan"):
                txt = "".join(el.itertext()).strip()
                if pat.search(txt):
                    found.append(el)
    return found


def _collect_ancestor_group_keys(el: ET.Element, parent_map: Dict[ET.Element, ET.Element]) -> Set[str]:
    keys: Set[str] = set()
    cur: Optional[ET.Element] = el
    while cur is not None:
        if cur.tag.split("}")[-1] == "g":
            gk = _group_key(cur)
            if gk:
                keys.add(gk)
        cur = parent_map.get(cur)
    return keys


def _get_or_create_overlay_layer(root: ET.Element, layer_id: str) -> ET.Element:
    for ch in root:
        if ch.attrib.get("id") == layer_id:
            return ch
    g = ET.SubElement(root, f"{{{SVG_NS}}}g", {"id": layer_id, "data-layer": layer_id.replace("layer-", "")})
    return g


# ---------------------------------------------------------------------------
# Main Surgical Engine
# ---------------------------------------------------------------------------
def apply_surgical_edits(
    starting_svg: Path,
    out_svg: Path,
    operations: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Apply surgical edits to ANY external SVG and compute C14N XML SHA-256 preservation."""
    tree = ET.parse(str(starting_svg))
    root = tree.getroot()
    parent_map = {child: parent for parent in root.iter() for child in parent}
    font_stack = build_svg_font_stack(prefer_cjk=False, installed_fonts=discover_system_fonts())

    # Snapshot canonicalized XML SHA-256 hashes of all existing named <g> groups BEFORE editing
    before_hashes: Dict[str, str] = {}
    for el in root.iter():
        if el.tag.split("}")[-1] == "g":
            gk = _group_key(el)
            if gk and gk not in before_hashes:
                before_hashes[gk] = canonical_xml_sha256(el)

    targeted_group_keys: Set[str] = set()
    change_records: List[Dict[str, Any]] = []

    for idx, op in enumerate(operations):
        op_type = str(op.get("op") or "").strip().lower()
        reason = str(op.get("reason") or "Source-grounded surgical SVG edit").strip()
        locator = str(op.get("locator") or "").strip()

        if op_type in ("replace_text", "rename_entity", "update_text"):
            new_text = str(op.get("new_text") or "")
            old_text = str(op.get("match_text") or op.get("old_text") or "")
            regex_text = str(op.get("regex_text") or "")
            targets = _find_targets(root, op)
            applied = False
            before_val = old_text
            for t in targets:
                tag = t.tag.split("}")[-1]
                text_nodes = [t] if tag in ("text", "tspan") else [x for x in t.iter() if x.tag.split("}")[-1] == "text"]
                for tn in text_nodes:
                    cur = "".join(tn.itertext()).strip()
                    if regex_text:
                        updated_txt = re.sub(regex_text, new_text, cur)
                        if updated_txt == cur:
                            continue
                    elif old_text and cur != old_text:
                        continue
                    else:
                        updated_txt = new_text
                    before_val = cur
                    # Preserve single child <tspan> if present to keep exact baseline/style
                    tspans = [ch for ch in tn if ch.tag.split("}")[-1] == "tspan"]
                    if len(tspans) == 1:
                        tspans[0].text = updated_txt
                    else:
                        tn.text = updated_txt
                        for ch in list(tn):
                            tn.remove(ch)
                    if op.get("italic") is True:
                        _set_paint_prop(tn, "font-style", "italic")
                    elif op.get("italic") is False:
                        _set_paint_prop(tn, "font-style", "normal")
                    targeted_group_keys |= _collect_ancestor_group_keys(tn, parent_map)
                    applied = True
                    if not op.get("replace_all"):
                        break
                if applied and not op.get("replace_all"):
                    break
            change_records.append({
                "index": idx + 1, "op": op_type, "target": op.get("target_id") or old_text or regex_text or op.get("selector", ""),
                "before": before_val, "after": new_text, "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type == "recolor_entity":
            targets = _find_targets(root, op)
            new_fill = op.get("fill")
            new_stroke = op.get("stroke")
            applied = False
            before_val = ""
            for t in targets:
                shapes = [t] if t.tag.split("}")[-1] in ("rect", "circle", "ellipse", "polygon", "path") else [
                    x for x in t.iter() if x.tag.split("}")[-1] in ("rect", "circle", "ellipse", "polygon", "path")
                ]
                for sh in shapes:
                    cur_fill = _get_paint_prop(sh, "fill")
                    if new_fill and cur_fill not in ("none", ""):
                        before_val = cur_fill
                        _set_paint_prop(sh, "fill", str(new_fill))
                        applied = True
                    if new_stroke:
                        _set_paint_prop(sh, "stroke", str(new_stroke))
                        applied = True
                    if applied and op.get("first_shape_only", True):
                        break
                if applied and new_fill and op.get("auto_text_contrast", True):
                    txt_col = pick_readable_text_color(str(new_fill))
                    for tel in t.iter():
                        if tel.tag.split("}")[-1] in ("text", "tspan"):
                            _set_paint_prop(tel, "fill", txt_col)
                if applied:
                    targeted_group_keys |= _collect_ancestor_group_keys(t, parent_map)
            change_records.append({
                "index": idx + 1, "op": op_type, "target": op.get("target_id") or op.get("selector", ""),
                "before": before_val, "after": f"fill={new_fill}, stroke={new_stroke}",
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type in ("flip_polarity", "flip_edge_polarity", "update_edge_interaction"):
            targets = _find_targets(root, op)
            new_int = canonicalize_interaction(op.get("new_interaction") or op.get("interaction") or "inhibition")
            ispec = INTERACTION_SPECS.get(new_int, INTERACTION_SPECS["inhibition"])
            pol = ispec["polarity"]
            new_col = str(op.get("color") or ispec["color"])
            new_sw = str(op.get("stroke_width") or ("2.6" if pol == "negative" else "2.3"))
            applied = False
            before_val = ""
            marker_id = _ensure_surgical_marker(root, "negative" if pol == "negative" else "positive")

            for t in targets:
                before_val = t.attrib.get("data-interaction") or _get_paint_prop(t, "marker-end") or _get_paint_prop(t, "stroke")
                # Update semantic metadata if present
                if t.tag.split("}")[-1] == "g":
                    t.attrib["data-interaction"] = new_int
                    t.attrib["data-polarity"] = pol
                    t.attrib["data-endpoint"] = ispec["endpoint"]
                    # Remove any existing explicit data-glyph children
                    for ch in list(t):
                        if ch.attrib.get("data-glyph"):
                            t.remove(ch)

                line_els = [t] if t.tag.split("}")[-1] in ("path", "line", "polyline") else [
                    x for x in t.iter() if x.tag.split("}")[-1] in ("path", "line", "polyline")
                ]
                for le in line_els:
                    _set_paint_prop(le, "stroke", new_col)
                    _set_paint_prop(le, "stroke-width", new_sw)
                    if ispec.get("dashed") or op.get("evidence_strength") == "hypothesized":
                        _set_paint_prop(le, "stroke-dasharray", "6,4")
                    _set_paint_prop(le, "marker-end", f"url(#{marker_id})")
                    # Also add explicit vector glyph inside <g> if coordinates are extractable (for PyMuPDF fallback!)
                    parent_g = t if t.tag.split("}")[-1] == "g" else parent_map.get(le)
                    if parent_g is not None:
                        coords: List[float] = []
                        if le.tag.split("}")[-1] == "line":
                            try:
                                coords = [float(le.attrib["x1"]), float(le.attrib["y1"]), float(le.attrib["x2"]), float(le.attrib["y2"])]
                            except Exception:
                                coords = []
                        elif le.tag.split("}")[-1] == "path":
                            coords = [float(v) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", le.attrib.get("d", ""))]
                        if len(coords) >= 4:
                            ex, ey = coords[-2], coords[-1]
                            px, py = coords[-4], coords[-3]
                            ang = math.atan2(ey - py, ex - px)
                            ca, sa = math.cos(ang), math.sin(ang)
                            if pol == "negative":
                                x1, y1 = ex + 8.5 * sa, ey - 8.5 * ca
                                x2, y2 = ex - 8.5 * sa, ey + 8.5 * ca
                                g_el = _parse_svg_fragment(
                                    f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                                    f'stroke="{new_col}" stroke-width="3.3" stroke-linecap="round" data-glyph="tbar"/>'
                                )
                            else:
                                b1x, b1y = ex - 11.0 * ca + 5.5 * sa, ey - 11.0 * sa - 5.5 * ca
                                b2x, b2y = ex - 11.0 * ca - 5.5 * sa, ey - 11.0 * sa + 5.5 * ca
                                g_el = _parse_svg_fragment(
                                    f'<polygon points="{ex:.1f},{ey:.1f} {b1x:.1f},{b1y:.1f} {b2x:.1f},{b2y:.1f}" '
                                    f'fill="{new_col}" data-glyph="triangle"/>'
                                )
                            # Clear marker-end when explicit glyph drawn cleanly so there is no double-cap!
                            if "marker-end" in le.attrib:
                                del le.attrib["marker-end"]
                            sm = _parse_style(le.attrib.get("style", ""))
                            if "marker-end" in sm:
                                del sm["marker-end"]
                                le.attrib["style"] = _dump_style(sm)
                            parent_g.append(g_el)
                    applied = True
                if applied:
                    targeted_group_keys |= _collect_ancestor_group_keys(t, parent_map)
            change_records.append({
                "index": idx + 1, "op": op_type, "target": op.get("target_id") or op.get("selector", ""),
                "before": before_val, "after": new_int, "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type in ("add_ptm_badge", "update_ptm"):
            ptype = str(op.get("ptm_type") or op.get("type") or "P")
            site = str(op.get("site") or op.get("new_site") or "")
            pstyle = PTM_BADGE_STYLES.get(ptype, PTM_BADGE_STYLES["P"])
            if op.get("x") is not None and op.get("y") is not None:
                bx, by = float(op["x"]), float(op["y"])
                applied = True
            else:
                targets = _find_targets(root, op)
                if targets:
                    gx, gy, gw, gh = _estimate_bbox(targets[0])
                    bx = gx + gw + float(op.get("offset_dx", 2.0))
                    by = gy + float(op.get("offset_dy", 2.0))
                    applied = True
                else:
                    bx, by, applied = 120.0, 120.0, False
            if applied:
                overlay = _get_or_create_overlay_layer(root, "layer-surgical-additions")
                sw = estimate_text_width(site, 8.8, True) + 10.0 if site else 0.0
                frag = (
                    f'<g id="surgical-ptm-{idx+1}" data-ptm-type="{xml_escape(ptype)}" data-ptm-site="{xml_escape(site)}">'
                    f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="10.0" fill="{pstyle["fill"]}" stroke="{pstyle["stroke"]}" stroke-width="1.5"/>'
                    f'<text x="{bx:.1f}" y="{by+3.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" font-weight="bold" fill="{pstyle["text"]}">{xml_escape(ptype)}</text>'
                )
                if site:
                    frag += (
                        f'<rect x="{bx+11.5:.1f}" y="{by-7.5:.1f}" width="{sw:.1f}" height="15" rx="4" fill="#FFFBEB" stroke="{pstyle["stroke"]}" stroke-width="0.9"/>'
                        f'<text x="{bx+11.5+sw/2:.1f}" y="{by+3.0:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="8.8" font-weight="bold" fill="#78350F">{xml_escape(site)}</text>'
                    )
                frag += "</g>"
                overlay.append(_parse_svg_fragment(frag))
            change_records.append({
                "index": idx + 1, "op": op_type, "target": op.get("target_id") or op.get("match_text") or f"({bx:.0f},{by:.0f})",
                "before": "absent", "after": f"{ptype}:{site}", "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type in ("add_legend_item", "update_legend"):
            lkey = str(op.get("key") or op.get("interaction") or "inhibition")
            llbl = str(op.get("label") or lkey)
            lx = float(op.get("x", 40.0))
            ly = float(op.get("y", 40.0))
            overlay = _get_or_create_overlay_layer(root, "layer-surgical-legend")
            ispec = INTERACTION_SPECS.get(lkey)
            tw = estimate_text_width(llbl, 10.5, False) + 86.0
            if ispec:
                col = ispec["color"]
                dash = ' stroke-dasharray="5,3"' if ispec.get("dashed") else ""
                cap = (
                    f'<line x1="{lx+56:.1f}" y1="{ly-7:.1f}" x2="{lx+56:.1f}" y2="{ly+7:.1f}" stroke="{col}" stroke-width="3.2" stroke-linecap="round"/>'
                    if ispec["endpoint"] == "tbar"
                    else f'<polygon points="{lx+60:.1f},{ly:.1f} {lx+50:.1f},{ly-5:.1f} {lx+50:.1f},{ly+5:.1f}" fill="{col}"/>'
                )
                frag = (
                    f'<g id="surgical-legend-{idx+1}" data-legend-interaction="{xml_escape(lkey)}">'
                    f'<rect x="{lx:.1f}" y="{ly-14:.1f}" width="{tw:.1f}" height="28" rx="6" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>'
                    f'<line x1="{lx+12:.1f}" y1="{ly:.1f}" x2="{lx+55:.1f}" y2="{ly:.1f}" stroke="{col}" stroke-width="2.4"{dash}/>'
                    f'{cap}<text x="{lx+68:.1f}" y="{ly+4:.1f}" font-family="{font_stack}" font-size="10.5" fill="#1E293B">{xml_escape(llbl)}</text></g>'
                )
            else:
                frag = (
                    f'<g id="surgical-legend-{idx+1}" data-legend-entity="{xml_escape(lkey)}">'
                    f'<rect x="{lx:.1f}" y="{ly-14:.1f}" width="{tw:.1f}" height="28" rx="6" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>'
                    f'<rect x="{lx+14:.1f}" y="{ly-6:.1f}" width="26" height="12" rx="4" fill="#FEE2E2" stroke="#B91C1C" stroke-width="1.5"/>'
                    f'<text x="{lx+50:.1f}" y="{ly+4:.1f}" font-family="{font_stack}" font-size="10.5" fill="#1E293B">{xml_escape(llbl)}</text></g>'
                )
            overlay.append(_parse_svg_fragment(frag))
            change_records.append({
                "index": idx + 1, "op": op_type, "target": f"legend:{lkey}",
                "before": "absent", "after": llbl, "applied": True, "reason": reason, "locator": locator,
            })

        elif op_type == "normalize_fonts":
            bad_fonts = {"arialmt", "helveticaneue", "helvetica neue", "calibri", "pingfangsc", "pingfang sc", "myriadpro-regular", "myriad pro"}
            replaced_cnt = 0
            for el in root.iter():
                ff = _get_paint_prop(el, "font-family")
                if ff and any(bf in ff.lower() for bf in bad_fonts):
                    _set_paint_prop(el, "font-family", font_stack)
                    targeted_group_keys |= _collect_ancestor_group_keys(el, parent_map)
                    replaced_cnt += 1
            change_records.append({
                "index": idx + 1, "op": op_type, "target": "fonts",
                "before": f"{replaced_cnt} proprietary font declarations", "after": font_stack,
                "applied": True, "reason": reason, "locator": locator,
            })

        elif op_type == "remove_element":
            targets = _find_targets(root, op)
            applied = False
            for t in targets:
                p = parent_map.get(t)
                if p is not None:
                    targeted_group_keys |= _collect_ancestor_group_keys(t, parent_map)
                    p.remove(t)
                    applied = True
            change_records.append({
                "index": idx + 1, "op": op_type, "target": op.get("target_id") or op.get("selector", ""),
                "before": "present", "after": "removed", "applied": applied, "reason": reason, "locator": locator,
            })

    # Write surgically edited SVG
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    save_text(out_svg, xml_bytes.decode("utf-8"))

    # Re-hash all originally present <g> groups to verify 100.0% C14N XML SHA-256 preservation on untouched groups!
    after_hashes: Dict[str, str] = {}
    for el in root.iter():
        if el.tag.split("}")[-1] == "g":
            gk = _group_key(el)
            if gk and gk not in after_hashes:
                after_hashes[gk] = canonical_xml_sha256(el)

    untouched_keys = [gk for gk in before_hashes if gk not in targeted_group_keys]
    preserved_keys = [gk for gk in untouched_keys if after_hashes.get(gk) == before_hashes[gk]]
    collateral_keys = [gk for gk in untouched_keys if after_hashes.get(gk) != before_hashes[gk]]
    preservation_pct = round(100.0 * len(preserved_keys) / len(untouched_keys), 2) if untouched_keys else 100.0

    return {
        "starting_svg": str(starting_svg),
        "edited_svg": str(out_svg),
        "total_operations": len(change_records),
        "applied_operations": sum(1 for c in change_records if c.get("applied")),
        "original_named_groups": len(before_hashes),
        "targeted_groups": sorted(targeted_group_keys),
        "untouched_groups_total": len(untouched_keys),
        "untouched_groups_preserved": len(preserved_keys),
        "untouched_xml_preservation_pct": preservation_pct,
        "collateral_damage_count": len(collateral_keys),
        "collateral_damage": len(collateral_keys) > 0,
        "collateral_group_ids": collateral_keys,
        "change_records": change_records,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Universal external SVG surgical editor with C14N XML SHA-256 preservation.")
    ap.add_argument("--starting-svg", required=True, help="Input external or existing .svg file")
    ap.add_argument("--ops", required=True, help="JSON file (list of operations or dict with 'edit_operations'/'operations')")
    ap.add_argument("--out-svg", required=True, help="Output edited .svg path")
    ap.add_argument("--out-diff", help="Optional path to write pathway_diff.json")
    ap.add_argument("--out-changes", help="Optional path to write change_records.json")
    args = ap.parse_args()

    raw_ops = load_json(args.ops)
    ops = raw_ops if isinstance(raw_ops, list) else (raw_ops.get("edit_operations") or raw_ops.get("operations") or [])

    result = apply_surgical_edits(Path(args.starting_svg), Path(args.out_svg), ops)
    if args.out_diff:
        save_json(args.out_diff, result)
    if args.out_changes:
        save_json(args.out_changes, result["change_records"])

    print(
        f"[SURGICAL_OK] applied={result['applied_operations']}/{result['total_operations']} "
        f"untouched_xml_preservation_pct={result['untouched_xml_preservation_pct']}% "
        f"collateral_damage_count={result['collateral_damage_count']}"
    )
    return 0 if result["applied_operations"] == result["total_operations"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
