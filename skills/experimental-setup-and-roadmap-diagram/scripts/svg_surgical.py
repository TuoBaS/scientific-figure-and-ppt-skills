#!/usr/bin/env python3
"""Universal External SVG Surgical Editor (Mode C): safely edits ANY external SVG (Matplotlib,
Inkscape, Illustrator, BioRender, hand-coded SVG) by target_id, match_text, regex_text, or CSS
selector while verifying 100% C14N XML SHA-256 preservation of all untouched <g> layers."""

from __future__ import annotations

import argparse
import io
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
    canonical_xml_hash,
    discover_font_stack,
    estimate_text_width,
    normalize_modality,
    read_json,
    sha256_text,
    write_json,
    write_text,
    xml_escape,
)
from edit_svg import edit_svg as _legacy_edit_svg

SVG_NS = "http://www.w3.org/2000/svg"
LEGACY_ONLY_OPS = {"add_entity", "add_node", "add_flow", "add_edge", "switch_palette", "reverse_flow", "translate_element", "nudge_label", "move_element", "remove_element"}


def _local_tag(el: ET.Element) -> str:
    return el.tag.split("}")[-1] if "}" in el.tag else el.tag


def _svg_tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def _inkscape_label(el: ET.Element) -> str:
    for k, v in el.attrib.items():
        if k.endswith("}label") or k == "inkscape:label":
            return v
    return ""


def _register_source_namespaces(svg_text: str) -> None:
    ET.register_namespace("", SVG_NS)
    try:
        for _ev, (prefix, uri) in ET.iterparse(io.StringIO(svg_text), events=["start-ns"]):
            if uri == SVG_NS:
                ET.register_namespace("", uri)
            elif prefix:
                ET.register_namespace(prefix, uri)
    except Exception:
        pass


def _parse_style(style_str: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for item in (style_str or "").split(";"):
        if ":" in item:
            k, v = item.split(":", 1)
            if k.strip():
                out[k.strip()] = v.strip()
    return out


def _serialize_style(style_map: Dict[str, str]) -> str:
    return ";".join(f"{k}:{v}" for k, v in style_map.items() if v != "")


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


def _top_layer_id(root: ET.Element, target: ET.Element) -> Optional[str]:
    for idx, child in enumerate(root):
        if _local_tag(child) == "g":
            lid = child.attrib.get("id") or _inkscape_label(child) or f"__anon_g_{idx}"
            if child is target:
                return lid
            for desc in child.iter():
                if desc is target:
                    return lid
    return None


def _match_simple_selector(el: ET.Element, token: str) -> bool:
    tok = token.strip()
    if not tok or tok == "*":
        return True
    # Support tag, #id, .class, tag.class, tag[attr="val"]
    attr_m = re.search(r"\[([A-Za-z0-9_:\-]+)\s*=\s*['\"]?([^'\"\]]+)['\"]?\]", tok)
    if attr_m:
        ak, av = attr_m.group(1), attr_m.group(2)
        tok = tok[:attr_m.start()] + tok[attr_m.end():]
        matched_attr = (el.attrib.get(ak) == av) or any(k.endswith(f"}}{ak.split(':')[-1]}") and v == av for k, v in el.attrib.items())
        if not matched_attr:
            return False
    if "#" in tok:
        tag_part, id_part = tok.split("#", 1)
        if tag_part and _local_tag(el) != tag_part:
            return False
        return el.attrib.get("id") == id_part or _inkscape_label(el) == id_part
    if "." in tok:
        tag_part, cls_part = tok.split(".", 1)
        if tag_part and _local_tag(el) != tag_part:
            return False
        classes = set((el.attrib.get("class") or "").split())
        return cls_part in classes
    return _local_tag(el) == tok


def _select_elements(root: ET.Element, raw_op: Dict[str, Any]) -> List[ET.Element]:
    """Resolve elements by target_id, selector, match_text, or regex_text."""
    tid = str(raw_op.get("target_id") or raw_op.get("element_id") or raw_op.get("entity_id") or raw_op.get("id") or "").strip()
    sel = str(raw_op.get("selector") or "").strip()

    if tid:
        found: List[ET.Element] = []
        for el in root.iter():
            if (
                el.attrib.get("id") == tid
                or _inkscape_label(el) == tid
                or el.attrib.get("data-entity-id") == tid
                or el.attrib.get("data-flow-id") == tid
                or el.attrib.get("id") in (f"entity-{tid}", f"flow-{tid}", f"flow-label-{tid}", f"zone-{tid}")
            ):
                found.append(el)
        return found

    if sel:
        parts = [p for p in sel.split() if p]
        if len(parts) == 1:
            return [el for el in root.iter() if _match_simple_selector(el, parts[0])]
        # Descendant selector: ancestor descendant
        ancestors = [el for el in root.iter() if _match_simple_selector(el, parts[0])]
        matched: List[ET.Element] = []
        seen = set()
        for anc in ancestors:
            for desc in anc.iter():
                if desc is anc:
                    continue
                if _match_simple_selector(desc, parts[-1]) and id(desc) not in seen:
                    seen.add(id(desc))
                    matched.append(desc)
        return matched

    return []


def _parse_fragment(markup: str) -> ET.Element:
    frag = ET.fromstring(f'<svg xmlns="{SVG_NS}">{markup}</svg>')
    return list(frag)[0]


def _ensure_new_layer(root: ET.Element, layer_id: str) -> ET.Element:
    for ch in root:
        if _local_tag(ch) == "g" and ch.attrib.get("id") == layer_id:
            return ch
    return ET.SubElement(root, _svg_tag("g"), {"id": layer_id})


def _apply_style_updates(el: ET.Element, updates: Dict[str, str]) -> int:
    changed = 0
    has_style = "style" in el.attrib
    smap = _parse_style(el.attrib.get("style", ""))
    for k, v in updates.items():
        if v is None:
            continue
        vs = str(v)
        if k == "fill" and (el.attrib.get("fill") == "none" or smap.get("fill") == "none"):
            continue
        if has_style or k in smap:
            smap[k] = vs
            changed += 1
        if (not has_style) or (k in el.attrib):
            el.attrib[k] = vs
            changed += 1
    if has_style:
        el.attrib["style"] = _serialize_style(smap)
    return changed


def _reverse_path_or_line(el: ET.Element) -> bool:
    t = _local_tag(el)
    if t == "line":
        x1, y1, x2, y2 = el.attrib.get("x1"), el.attrib.get("y1"), el.attrib.get("x2"), el.attrib.get("y2")
        if None not in (x1, y1, x2, y2):
            el.attrib["x1"], el.attrib["y1"], el.attrib["x2"], el.attrib["y2"] = str(x2), str(y2), str(x1), str(y1)
            return True
    elif t == "path":
        d = el.attrib.get("d", "")
        # Cleanly reverse simple M/L polyline paths; swap marker-end/marker-start for curves
        nums = [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", d)]
        if re.fullmatch(r"[\sMLml0-9.,\-+]+", d.strip()) and len(nums) >= 4 and len(nums) % 2 == 0:
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums), 2)]
            pts.reverse()
            el.attrib["d"] = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"L {x:.1f} {y:.1f}" for x, y in pts[1:])
            return True
    # Swap marker-end <-> marker-start if present
    smap = _parse_style(el.attrib.get("style", ""))
    me = el.attrib.get("marker-end") or smap.get("marker-end")
    ms = el.attrib.get("marker-start") or smap.get("marker-start")
    if me or ms:
        if "style" in el.attrib:
            if me:
                smap["marker-start"] = me
                smap.pop("marker-end", None)
            elif ms:
                smap["marker-end"] = ms
                smap.pop("marker-start", None)
            el.attrib["style"] = _serialize_style(smap)
        else:
            if me:
                el.attrib["marker-start"] = me
                el.attrib.pop("marker-end", None)
            elif ms:
                el.attrib["marker-end"] = ms
                el.attrib.pop("marker-start", None)
        return True
    return False


def surgical_edit_svg(
    source_svg: Path,
    edit_spec: Dict[str, Any],
    out_svg: Path,
    out_changes: Optional[Path] = None,
    out_diff: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute universal surgical edits on ANY external or generated SVG with C14N untouched-layer audit."""
    ops = edit_spec.get("operations") or edit_spec.get("edit_ops") or edit_spec.get("ops") or edit_spec.get("edits") or []
    if not isinstance(ops, list):
        ops = [ops]

    # If all ops are legacy generator ops (add_entity/add_flow/etc.), delegate cleanly to edit_svg.py and enrich diff stats
    op_names = {str(o.get("op") or o.get("action") or o.get("type") or "").strip().lower() for o in ops if isinstance(o, dict)}
    if ops and op_names & LEGACY_ONLY_OPS and not (op_names - LEGACY_ONLY_OPS - {"replace_text", "update_label", "update_parameter", "update_style", "recolor"}):
        res = _legacy_edit_svg(source_svg, edit_spec, out_svg, out_changes=out_changes, out_diff=out_diff)
        diff = res["svg_diff"]
        n_pres = len(diff.get("untouched_layers_preserved", []))
        n_corr = len(diff.get("untouched_layers_corrupted", []))
        diff["untouched_xml_preservation_pct"] = round(100.0 * n_pres / max(1, n_pres + n_corr), 2)
        diff["collateral_damage_count"] = n_corr
        diff["collateral_damage"] = n_corr > 0
        if out_diff:
            write_json(out_diff, diff)
        return res

    raw_before = source_svg.read_text(encoding="utf-8", errors="replace")
    _register_source_namespaces(raw_before)
    root = ET.fromstring(raw_before)
    before_vb = _parse_viewbox(root)

    before_layers: Dict[str, str] = {}
    for idx, ch in enumerate(root):
        if _local_tag(ch) == "g":
            lid = ch.attrib.get("id") or _inkscape_label(ch) or f"__anon_g_{idx}"
            before_layers[lid] = canonical_xml_hash(ch)

    touched_layers: set = set()
    change_records: List[Dict[str, Any]] = []
    modified_ids: List[str] = []
    added_ids: List[str] = []

    for idx, raw_op in enumerate(ops):
        if not isinstance(raw_op, dict):
            continue
        op_type = str(raw_op.get("op") or raw_op.get("action") or raw_op.get("type") or "").strip().lower()
        reason = str(raw_op.get("reason") or raw_op.get("note") or "").strip()
        src_ref = raw_op.get("source_ref") or raw_op.get("source") or {}
        rec: Dict[str, Any] = {
            "index": idx + 1, "op": op_type, "status": "not_applied",
            "reason": reason, "source_ref": src_ref, "details": {},
        }

        if op_type in ("replace_text", "update_label", "update_parameter", "update_text"):
            match_text = str(raw_op.get("match_text") or raw_op.get("target_text") or raw_op.get("old_text") or raw_op.get("find") or "").strip()
            regex_text = str(raw_op.get("regex_text") or "").strip()
            new_text = str(raw_op.get("new_text") or raw_op.get("value") or raw_op.get("replace") or "")

            scoped = _select_elements(root, raw_op)
            if scoped:
                text_nodes: List[ET.Element] = []
                for sc in scoped:
                    if _local_tag(sc) in ("text", "tspan"):
                        text_nodes.append(sc)
                    else:
                        text_nodes.extend([el for el in sc.iter() if _local_tag(el) == "text"])
            else:
                text_nodes = [el for el in root.iter() if _local_tag(el) == "text"]

            count = 0
            before_list: List[str] = []
            for tel in text_nodes:
                # Preserve <tspan> geometry/styles by editing leaf tspans first when matching text/regex
                tspans = [c for c in tel.iter() if _local_tag(c) == "tspan"] if _local_tag(tel) == "text" else []
                applied_here = False
                for tsp in tspans:
                    cur = tsp.text or ""
                    if regex_text and re.search(regex_text, cur):
                        before_list.append(cur)
                        tsp.text = re.sub(regex_text, new_text, cur)
                        applied_here = True
                    elif match_text and match_text in cur:
                        before_list.append(cur)
                        tsp.text = cur.replace(match_text, new_text)
                        applied_here = True
                    elif (not match_text and not regex_text) and scoped and cur.strip():
                        before_list.append(cur)
                        tsp.text = new_text
                        applied_here = True
                        break
                if not applied_here:
                    full_t = "".join(tel.itertext())
                    if regex_text and re.search(regex_text, full_t):
                        before_list.append(full_t)
                        updated = re.sub(regex_text, new_text, full_t)
                        for ch in list(tel):
                            tel.remove(ch)
                        tel.text = updated
                        applied_here = True
                    elif match_text and match_text in full_t:
                        before_list.append(full_t)
                        updated = full_t.replace(match_text, new_text)
                        for ch in list(tel):
                            tel.remove(ch)
                        tel.text = updated
                        applied_here = True
                    elif (not match_text and not regex_text) and scoped:
                        before_list.append(full_t)
                        for ch in list(tel):
                            tel.remove(ch)
                        tel.text = new_text
                        applied_here = True

                if applied_here:
                    count += 1
                    lid = _top_layer_id(root, tel)
                    if lid:
                        touched_layers.add(lid)
                    modified_ids.append(tel.attrib.get("id") or "text_node")
                    if raw_op.get("first_only"):
                        break

            rec["status"] = "applied" if count > 0 else "not_found"
            rec["details"] = {"matched_count": count, "before": before_list[:10], "after": new_text}

        elif op_type == "set_attribute":
            targets = _select_elements(root, raw_op)
            attrs = raw_op.get("attributes") if isinstance(raw_op.get("attributes"), dict) else {}
            if raw_op.get("attr") and raw_op.get("value") is not None:
                attrs[str(raw_op["attr"])] = str(raw_op["value"])
            style_props = {"fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-size", "font-weight", "font-family"}
            cnt = 0
            for el in targets:
                has_inline_style = "style" in el.attrib
                for k, v in attrs.items():
                    ks = str(k)
                    if has_inline_style and ks in style_props:
                        cnt += _apply_style_updates(el, {ks: str(v)})
                    else:
                        el.attrib[ks] = str(v)
                        cnt += 1
                lid = _top_layer_id(root, el)
                if lid:
                    touched_layers.add(lid)
                modified_ids.append(el.attrib.get("id") or _local_tag(el))
            rec["status"] = "applied" if cnt > 0 else "not_found"
            rec["details"] = {"targets": len(targets), "updates": cnt, "attributes": attrs}

        elif op_type in ("update_style", "recolor"):
            targets = _select_elements(root, raw_op)
            updates = dict(raw_op.get("style") if isinstance(raw_op.get("style"), dict) else {})
            style_alias = {
                "fill": "fill", "stroke": "stroke", "opacity": "opacity",
                "stroke-width": "stroke-width", "stroke_width": "stroke-width",
                "stroke-dasharray": "stroke-dasharray", "stroke_dasharray": "stroke-dasharray", "dasharray": "stroke-dasharray",
                "font-size": "font-size", "font_size": "font-size",
                "font-weight": "font-weight", "font_weight": "font-weight",
                "font-family": "font-family", "font_family": "font-family",
            }
            for src_k, dst_k in style_alias.items():
                if src_k in raw_op and raw_op[src_k] is not None:
                    updates[dst_k] = str(raw_op[src_k])
            cnt = 0
            for el in targets:
                sub = [el] if _local_tag(el) != "g" else [c for c in el.iter() if _local_tag(c) in ("path", "line", "rect", "circle", "ellipse", "polygon", "polyline", "text", "tspan")]
                for t_el in sub:
                    cnt += _apply_style_updates(t_el, updates)
                lid = _top_layer_id(root, el)
                if lid:
                    touched_layers.add(lid)
                modified_ids.append(el.attrib.get("id") or _local_tag(el))
            rec["status"] = "applied" if cnt > 0 else "not_found"
            rec["details"] = {"targets": len(targets), "style_updates": cnt, "updates": updates}

        elif op_type == "reverse_arrow_or_recolor":
            targets = _select_elements(root, raw_op)
            do_rev = bool(raw_op.get("reverse", True))
            rev_alias = {
                "stroke": "stroke", "fill": "fill",
                "stroke-width": "stroke-width", "stroke_width": "stroke-width",
                "stroke-dasharray": "stroke-dasharray", "stroke_dasharray": "stroke-dasharray", "dasharray": "stroke-dasharray",
            }
            updates = {dst_k: str(raw_op[src_k]) for src_k, dst_k in rev_alias.items() if src_k in raw_op and raw_op[src_k] is not None}
            cnt = 0
            reversed_cnt = 0
            for el in targets:
                sub = [el] if _local_tag(el) != "g" else [c for c in el.iter() if _local_tag(c) in ("path", "line", "polyline", "polygon")]
                for t_el in sub:
                    if updates:
                        cnt += _apply_style_updates(t_el, updates)
                    if do_rev and _reverse_path_or_line(t_el):
                        reversed_cnt += 1
                lid = _top_layer_id(root, el)
                if lid:
                    touched_layers.add(lid)
                modified_ids.append(el.attrib.get("id") or _local_tag(el))
            rec["status"] = "applied" if (cnt > 0 or reversed_cnt > 0) else "not_found"
            rec["details"] = {"targets": len(targets), "style_updates": cnt, "reversed": reversed_cnt}

        elif op_type == "add_annotation":
            x = float(raw_op.get("x") or 40.0)
            y = float(raw_op.get("y") or 40.0)
            text = str(raw_op.get("text") or raw_op.get("label") or "").strip()
            color = str(raw_op.get("color") or "#0072B2")
            bg = str(raw_op.get("bg") or "#FFFFFF")
            fsize = float(raw_op.get("font_size") or 10.5)
            aid = str(raw_op.get("id") or f"ann_{idx + 1}")
            if text:
                pw = estimate_text_width(text, fsize, bold=True) + 18.0
                ph = fsize + 10.0
                frag = (
                    f'<g id="{xml_escape(aid)}" class="surgical-annotation">'
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="4" fill="{bg}" fill-opacity="0.95" stroke="{color}" stroke-width="1.2"/>'
                    f'<text x="{x + pw / 2:.1f}" y="{y + ph * 0.7:.1f}" text-anchor="middle" font-size="{fsize:.1f}" font-weight="700" fill="{color}">{xml_escape(text)}</text></g>'
                )
                layer = _ensure_new_layer(root, "layer-surgical-annotations")
                layer.append(_parse_fragment(frag))
                touched_layers.add("layer-surgical-annotations")
                added_ids.append(aid)
                rec["status"] = "applied"
                rec["details"] = {"id": aid, "x": x, "y": y, "text": text}

        elif op_type == "inject_legend":
            items = raw_op.get("items") or raw_op.get("modalities") or []
            title = str(raw_op.get("title") or "Legend / 图例")
            vbx, vby, vbw, vbh = _parse_viewbox(root)
            lx = float(raw_op.get("x") if raw_op.get("x") is not None else vbx + 24.0)
            right_pad = max(24.0, lx - vbx)
            default_lw = max(260.0, (vbx + vbw) - lx - right_pad)
            lw = float(raw_op.get("width") if raw_op.get("width") is not None else default_lw)
            lw = min(lw, max(160.0, (vbx + vbw) - lx - 18.0))
            norm_items: List[Tuple[str, str, str, str]] = []
            for it in items:
                if isinstance(it, str):
                    mk = normalize_modality(it)
                    mc = FLOW_MODALITIES[mk]
                    norm_items.append((mk, f"{mc['label_zh']} ({mc['label_en']})", mc["color"], mc.get("dasharray", "")))
                elif isinstance(it, dict):
                    norm_items.append((
                        str(it.get("modality") or it.get("id") or "custom"),
                        str(it.get("label") or "Series"),
                        str(it.get("color") or "#0072B2"),
                        str(it.get("dasharray") or ""),
                    ))
            if norm_items:
                cols = min(3, max(1, len(norm_items)))
                nrows = math.ceil(len(norm_items) / cols)
                lh = 32.0 + nrows * 22.0 + 8.0
                ly = float(raw_op.get("y") if raw_op.get("y") is not None else vby + vbh + 12.0)
                if ly + lh + 12.0 > vby + vbh:
                    new_h = ly + lh + 16.0 - vby
                    root.attrib["viewBox"] = f"{vbx:.0f} {vby:.0f} {vbw:.0f} {new_h:.0f}"
                    root.attrib["height"] = f"{new_h:.0f}"
                col_w = (lw - 24.0) / cols
                parts = [
                    f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="6" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.1"/>',
                    f'<text x="{lx + 12:.1f}" y="{ly + 19:.1f}" font-size="10.5" font-weight="700" fill="#0F172A">{xml_escape(title)}</text>',
                ]
                for ii, (mk, lbl, col_c, dsh) in enumerate(norm_items):
                    ri, ci = ii // cols, ii % cols
                    ix, iy = lx + 12.0 + ci * col_w, ly + 38.0 + ri * 22.0
                    da = f' stroke-dasharray="{dsh}"' if dsh else ""
                    parts.append(
                        f'<g class="legend-item" data-modality="{xml_escape(mk)}">'
                        f'<line x1="{ix:.1f}" y1="{iy - 3:.1f}" x2="{ix + 24:.1f}" y2="{iy - 3:.1f}" stroke="{col_c}" stroke-width="2.2"{da}/>'
                        f'<polygon points="{ix + 30:.1f},{iy - 3:.1f} {ix + 23:.1f},{iy - 6.5:.1f} {ix + 23:.1f},{iy + 0.5:.1f}" fill="{col_c}"/>'
                        f'<text x="{ix + 36:.1f}" y="{iy + 0.5:.1f}" font-size="9.5" fill="#334155">{xml_escape(lbl)}</text></g>'
                    )
                leg_layer = _ensure_new_layer(root, "layer-legend")
                leg_layer.attrib["data-legend"] = "true"
                for p_s in parts:
                    leg_layer.append(_parse_fragment(p_s))
                touched_layers.add("layer-legend")
                added_ids.append("layer-legend")
                rec["status"] = "applied"
                rec["details"] = {"items_injected": len(norm_items)}

        elif op_type == "normalize_fonts":
            fstack = discover_font_stack()["font_family"]
            css_rule = f"text, tspan {{ font-family: {fstack}; }}"
            defs = next((c for c in root if _local_tag(c) == "defs"), None)
            if defs is None:
                defs = ET.Element(_svg_tag("defs"))
                root.insert(0, defs)
            st_el = ET.SubElement(defs, _svg_tag("style"))
            st_el.text = css_rule
            rec["status"] = "applied"
            rec["details"] = {"font_family": fstack, "injected_in": "defs/style"}

        else:
            rec["status"] = "unsupported_op"
            rec["details"] = {"op": op_type}

        change_records.append(rec)

    out_svg.parent.mkdir(parents=True, exist_ok=True)
    xml_out = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    write_text(out_svg, xml_out)

    # Re-parse written SVG and verify C14N XML SHA-256 preservation of every untouched top-level <g>
    root_after = ET.fromstring(xml_out)
    after_vb = _parse_viewbox(root_after)
    after_layers: Dict[str, str] = {}
    for idx, ch in enumerate(root_after):
        if _local_tag(ch) == "g":
            lid = ch.attrib.get("id") or _inkscape_label(ch) or f"__anon_g_{idx}"
            after_layers[lid] = canonical_xml_hash(ch)

    untouched_preserved: List[str] = []
    untouched_corrupted: List[str] = []
    for lid, bhash in before_layers.items():
        if lid in touched_layers:
            continue
        if after_layers.get(lid) == bhash:
            untouched_preserved.append(lid)
        else:
            untouched_corrupted.append(lid)

    n_untouched_total = len(untouched_preserved) + len(untouched_corrupted)
    pres_pct = round(100.0 * len(untouched_preserved) / max(1, n_untouched_total), 2) if n_untouched_total > 0 else 100.0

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
        "untouched_xml_preservation_pct": pres_pct,
        "collateral_damage_count": len(untouched_corrupted),
        "collateral_damage": len(untouched_corrupted) > 0,
        "untouched_integrity_ok": len(untouched_corrupted) == 0,
        "added_ids": added_ids,
        "removed_ids": [],
        "modified_ids": sorted(set(modified_ids)),
        "applied_count": sum(1 for r in change_records if r["status"] == "applied"),
        "total_ops": len(change_records),
    }

    if out_changes:
        write_json(out_changes, change_records)
    if out_diff:
        write_json(out_diff, svg_diff)

    return {"edited_svg": str(out_svg), "change_records": change_records, "svg_diff": svg_diff}


def main() -> int:
    parser = argparse.ArgumentParser(description="Universal surgical SVG editor preserving untouched layers via C14N SHA-256.")
    parser.add_argument("--source-svg", required=True, help="Input external or generated .svg path.")
    parser.add_argument("--edit-ops", required=True, help="JSON file containing operations.")
    parser.add_argument("--out-svg", required=True, help="Output surgically edited .svg path.")
    parser.add_argument("--out-changes", default="", help="Optional change_records.json output path.")
    parser.add_argument("--out-diff", default="", help="Optional svg_diff.json output path.")
    args = parser.parse_args()

    spec = read_json(args.edit_ops)
    res = surgical_edit_svg(
        source_svg=Path(args.source_svg),
        edit_spec=spec,
        out_svg=Path(args.out_svg),
        out_changes=Path(args.out_changes) if args.out_changes else None,
        out_diff=Path(args.out_diff) if args.out_diff else None,
    )
    diff = res["svg_diff"]
    print(
        f"[SURGICAL_EDIT_OK] {res['edited_svg']} applied={diff['applied_count']}/{diff['total_ops']} "
        f"untouched_xml_preservation_pct={diff['untouched_xml_preservation_pct']}% "
        f"collateral_damage={diff['collateral_damage']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
