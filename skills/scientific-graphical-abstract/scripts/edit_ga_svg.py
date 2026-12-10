#!/usr/bin/env python3
"""Source-preserving surgical SVG editor with change_records and structural svg_diff logging."""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ga_common import (  # noqa: E402
    canonical_element_sha256,
    count_editorial_words,
    estimate_text_width,
    get_font_stack,
    has_cjk,
    read_json,
    resolve_journal_spec,
    resolve_palette,
    slugify,
    wrap_text,
    write_json,
    write_text_lf,
)

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
SODIPODI_NS = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
ET.register_namespace("inkscape", INKSCAPE_NS)
ET.register_namespace("sodipodi", SODIPODI_NS)


def _tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _parse_dim(val: Optional[str]) -> Optional[float]:
    if not val:
        return None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", str(val))
    return float(m.group(1)) if m else None


def _get_viewbox(root: ET.Element) -> Tuple[float, float, float, float]:
    vb = root.attrib.get("viewBox")
    if vb:
        nums = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(nums) == 4:
            return (nums[0], nums[1], nums[2], nums[3])
    w = _parse_dim(root.attrib.get("width")) or 1200.0
    h = _parse_dim(root.attrib.get("height")) or 600.0
    return (0.0, 0.0, w, h)


def _canonical_xml(elem: ET.Element) -> str:
    """Return canonicalized XML string so attribute reordering never looks like a mutation."""
    raw = ET.tostring(elem, encoding="unicode")
    try:
        return ET.canonicalize(raw, strip_text=True)
    except Exception:
        return re.sub(r"\s+", " ", raw).strip()


def _collect_snapshot(root: ET.Element) -> Dict[str, Any]:
    ids: Dict[str, str] = {}
    sha_by_id: Dict[str, str] = {}
    words = 0
    for elem in root.iter():
        eid = elem.attrib.get("id")
        if eid:
            ids[eid] = _local(elem.tag)
            sha_by_id[eid] = canonical_element_sha256(elem)
        if _local(elem.tag) == "text":
            txt = "".join(elem.itertext()).strip()
            words += count_editorial_words(txt)
    vx, vy, vw, vh = _get_viewbox(root)
    return {
        "ids": ids,
        "sha_by_id": sha_by_id,
        "word_count": words,
        "viewBox": f"{vx:g} {vy:g} {vw:g} {vh:g}",
        "width": vw,
        "height": vh,
    }


def _update_inline_style(elem: ET.Element, prop: str, val: str) -> None:
    """Update a CSS property inside inline style='...' cleanly without disturbing sibling properties."""
    style = elem.attrib.get("style", "").strip()
    pairs: List[Tuple[str, str]] = []
    found = False
    for chunk in style.split(";"):
        if ":" not in chunk:
            continue
        k, v = chunk.split(":", 1)
        ks, vs = k.strip(), v.strip()
        if not ks:
            continue
        if ks.lower() == prop.lower():
            pairs.append((ks, val))
            found = True
        else:
            pairs.append((ks, vs))
    if not found:
        pairs.append((prop, val))
    elem.attrib["style"] = ";".join(f"{k}:{v}" for k, v in pairs)


def _match_simple_token(elem: ET.Element, token: str) -> bool:
    """Match a simple CSS-like selector token: tag, #id, .class, tag#id, tag.class, [attr='val']."""
    tok = token.strip()
    if not tok or tok == "*":
        return True
    # Extract [attr='val'] predicates
    attr_preds = re.findall(r"\[\s*([A-Za-z0-9_:-]+)\s*=\s*['\"]?([^'\"\]]+)['\"]?\s*\]", tok)
    base = re.sub(r"\[[^\]]+\]", "", tok).strip()
    tag_part = ""
    id_part = ""
    cls_part = ""
    m = re.match(r"^([A-Za-z0-9_-]*)(?:#([A-Za-z0-9_:-]+))?(?:\.([A-Za-z0-9_-]+))?$", base)
    if m:
        tag_part, id_part, cls_part = m.group(1) or "", m.group(2) or "", m.group(3) or ""
    if tag_part and _local(elem.tag) != tag_part:
        return False
    if id_part and elem.attrib.get("id", "") != id_part:
        return False
    if cls_part and cls_part not in elem.attrib.get("class", "").split():
        return False
    for ak, av in attr_preds:
        matched_attr = False
        for ek, ev in elem.attrib.items():
            if (ek == ak or ek.endswith("}" + ak.split(":")[-1])) and ev == av:
                matched_attr = True
                break
        if not matched_attr and ak in ("stroke", "fill", "font-size", "marker-end"):
            st = elem.attrib.get("style", "")
            ms = re.search(rf"(?:^|;)\s*{re.escape(ak)}\s*:\s*([^;]+)", st)
            if ms and ms.group(1).strip().lower() == av.lower():
                matched_attr = True
        if not matched_attr:
            return False
    return True


def _select_elements(root: ET.Element, selector: str) -> List[ET.Element]:
    """Support simple descendant CSS/XPath-like selectors (e.g., 'g#layer text', '.label', 'path[stroke=\"#ff0000\"]')."""
    parts = [p for p in re.split(r"\s+", selector.strip().lstrip("/").replace("/", " ")) if p]
    if not parts:
        return []
    pmap = _parent_map(root)
    matches: List[ET.Element] = []
    for elem in root.iter():
        if not _match_simple_token(elem, parts[-1]):
            continue
        if len(parts) == 1:
            matches.append(elem)
            continue
        # Verify ancestor chain matches remaining parts in reverse order
        cur = pmap.get(elem)
        idx = len(parts) - 2
        while cur is not None and idx >= 0:
            if _match_simple_token(cur, parts[idx]):
                idx -= 1
            cur = pmap.get(cur)
        if idx < 0:
            matches.append(elem)
    return matches


def _match_targets(root: ET.Element, op: Dict[str, Any], default_text_only: bool = False) -> List[ET.Element]:
    """Universal matcher supporting target_id, selector, regex_text, and match_text/old_text."""
    tid = str(op.get("target_id") or op.get("id") or "").strip()
    if tid:
        el = _find_by_id(root, tid)
        return [el] if el is not None else []
    sel = str(op.get("selector") or "").strip()
    if sel:
        return _select_elements(root, sel)
    rx = str(op.get("regex_text") or "").strip()
    if rx:
        pat = re.compile(rx)
        out = []
        for elem in root.iter():
            if _local(elem.tag) == "text" and pat.search("".join(elem.itertext()).strip()):
                out.append(elem)
        return out
    mt = str(op.get("match_text") or op.get("old_text") or "").strip()
    if mt:
        out = []
        for elem in root.iter():
            if _local(elem.tag) == "text" and mt in "".join(elem.itertext()).strip():
                out.append(elem)
                if not op.get("match_all", False):
                    break
        return out
    if default_text_only:
        return [e for e in root.iter() if _local(e.tag) == "text"]
    return []


def _ensure_polarity_marker(root: ET.Element, kind: str, color: str) -> str:
    """Inject a clean inhibition T-bar or activation arrowhead <marker> into <defs> if missing."""
    defs = next((c for c in list(root) if _local(c.tag) == "defs"), None)
    if defs is None:
        defs = ET.Element(_tag("defs"), {"id": "ga-edit-defs"})
        root.insert(0, defs)
    mid = "ga-edit-inhibit-tbar" if kind == "inhibition" else "ga-edit-activate-arrow"
    existing = _find_by_id(defs, mid)
    if existing is None:
        if kind == "inhibition":
            mk = ET.SubElement(defs, _tag("marker"), {
                "id": mid, "viewBox": "0 0 10 10", "refX": "8", "refY": "5",
                "markerWidth": "7.5", "markerHeight": "7.5", "orient": "auto",
            })
            ET.SubElement(mk, _tag("line"), {
                "x1": "8", "y1": "1", "x2": "8", "y2": "9",
                "stroke": color, "stroke-width": "2.4", "stroke-linecap": "round",
            })
        else:
            mk = ET.SubElement(defs, _tag("marker"), {
                "id": mid, "viewBox": "0 0 10 10", "refX": "8", "refY": "5",
                "markerWidth": "6.5", "markerHeight": "6.5", "orient": "auto-start-reverse",
            })
            ET.SubElement(mk, _tag("path"), {"d": "M 1 1.5 L 9 5 L 1 8.5 z", "fill": color})
    return mid


def _find_by_id(root: ET.Element, target_id: str) -> Optional[ET.Element]:
    for elem in root.iter():
        if elem.attrib.get("id") == target_id:
            return elem
    return None


def _parent_map(root: ET.Element) -> Dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def _set_text_content(elem: ET.Element, new_text: str) -> None:
    """Update a <text> element cleanly while preserving font styling and coordinates."""
    tspans = [c for c in list(elem) if _local(c.tag) == "tspan"]
    if "\n" in new_text:
        lines = [ln.strip() for ln in new_text.splitlines() if ln.strip()]
        x_val = elem.attrib.get("x", "0")
        fs = _parse_dim(elem.attrib.get("font-size")) or 14.0
        for child in list(elem):
            elem.remove(child)
        elem.text = None
        for i, ln in enumerate(lines):
            ts = ET.SubElement(elem, _tag("tspan"))
            ts.attrib["x"] = x_val
            ts.attrib["dy"] = "0" if i == 0 else f"{fs * 1.2:.1f}"
            ts.text = ln
    elif tspans:
        tspans[0].text = new_text
        for extra in tspans[1:]:
            elem.remove(extra)
        elem.text = None
    else:
        elem.text = new_text


def apply_surgical_edits(source_svg: Path, edit_plan: Dict[str, Any]) -> Dict[str, Any]:
    """Apply declarative source-preserving surgical operations to an existing SVG."""
    tree = ET.parse(str(source_svg))
    root = tree.getroot()
    before = _collect_snapshot(root)

    operations = list(edit_plan.get("operations") or [])
    change_records: List[Dict[str, Any]] = []
    modified_ids: List[str] = []
    added_ids: List[str] = []
    removed_ids: List[str] = []

    for idx, op in enumerate(operations):
        if not isinstance(op, dict):
            continue
        kind = str(op.get("op") or op.get("type") or op.get("action") or "").strip().lower()
        reason = str(op.get("reason") or "").strip()
        prov = str(op.get("provenance") or op.get("source") or "").strip()

        if kind == "replace_text":
            old_t = str(op.get("old_text") or op.get("match_text") or "")
            rx_t = str(op.get("regex_text") or "")
            new_t = str(op.get("new_text") or "")
            targets = _match_targets(root, op)
            if not targets:
                change_records.append({
                    "seq": idx + 1, "op": kind, "target_id": str(op.get("target_id") or op.get("selector") or old_t or rx_t),
                    "status": "not_found", "reason": reason,
                })
            for elem in targets:
                prev = "".join(elem.itertext()).strip()
                if rx_t:
                    updated = re.sub(rx_t, new_t, prev)
                elif old_t and old_t in prev:
                    updated = prev.replace(old_t, new_t)
                else:
                    updated = new_t
                _set_text_content(elem, updated)
                if op.get("font_size"):
                    elem.attrib["font-size"] = str(op["font_size"])
                if prov:
                    elem.attrib["data-provenance"] = prov
                eid = elem.attrib.get("id", f"anon_text_{idx}")
                modified_ids.append(eid)
                change_records.append({
                    "seq": idx + 1, "op": kind, "target_id": eid,
                    "before": prev, "after": updated, "reason": reason, "provenance": prov, "status": "applied",
                })

        elif kind in ("remove_elements", "remove_element"):
            targets_elems: List[ET.Element] = []
            for tid in list(op.get("target_ids") or []):
                el = _find_by_id(root, str(tid))
                if el is not None:
                    targets_elems.append(el)
            if op.get("target_id") or op.get("selector") or op.get("match_text") or op.get("regex_text"):
                for el in _match_targets(root, op):
                    if el not in targets_elems:
                        targets_elems.append(el)
            pmap = _parent_map(root)
            for elem in targets_elems:
                if elem in pmap:
                    eid = elem.attrib.get("id", f"removed_{idx}")
                    prev_txt = "".join(elem.itertext()).strip()[:120]
                    parent = pmap[elem]
                    while parent is not None:
                        pid = parent.attrib.get("id")
                        if pid:
                            modified_ids.append(pid)
                        parent = pmap.get(parent)
                    pmap[elem].remove(elem)
                    removed_ids.append(eid)
                    change_records.append({
                        "seq": idx + 1, "op": "remove_element", "target_id": eid,
                        "before": prev_txt, "after": None, "reason": reason, "provenance": prov, "status": "applied",
                    })

        elif kind == "trim_text":
            max_words = int(op.get("max_words", 14))
            tid = str(op.get("target_id") or "").strip()
            candidates = [_find_by_id(root, tid)] if tid else [e for e in root.iter() if _local(e.tag) == "text"]
            for elem in candidates:
                if elem is None:
                    continue
                prev = "".join(elem.itertext()).strip()
                if count_editorial_words(prev) > max_words:
                    replacement = op.get("new_text")
                    if replacement:
                        trimmed = str(replacement)
                    else:
                        words_tok = prev.split()
                        trimmed = " ".join(words_tok[:max_words]).rstrip(",;:") + "..."
                    _set_text_content(elem, trimmed)
                    eid = elem.attrib.get("id", f"trim_{idx}")
                    modified_ids.append(eid)
                    change_records.append({
                        "seq": idx + 1, "op": kind, "target_id": eid,
                        "before": prev, "after": trimmed, "reason": reason or f"Trimmed text > {max_words} words", "status": "applied",
                    })

        elif kind in ("recolor_palette", "replace_colors"):
            cmap = {k.upper(): v for k, v in (op.get("color_map") or {}).items()}
            if not cmap and op.get("target_palette"):
                # Default recolor mapping for common non-accessible red/green/cyan colors
                pal = resolve_palette(op["target_palette"])
                cmap = {
                    "#FF0000": pal["alert_negative"],
                    "#00FF00": pal["alert_positive"],
                    "#0000FF": pal["accent_method"],
                    "#FF00FF": pal["accent_conclusion"],
                    "#00FFFF": pal["accent_result"],
                }
            recolored = 0
            for elem in root.iter():
                eid = elem.attrib.get("id", "")
                changed_here = False
                for attr in ("fill", "stroke", "stop-color"):
                    val = elem.attrib.get(attr, "")
                    if val.upper() in cmap:
                        elem.attrib[attr] = cmap[val.upper()]
                        changed_here = True
                style = elem.attrib.get("style", "")
                if style:
                    new_style = style
                    for old_c, new_c in cmap.items():
                        new_style = re.sub(re.escape(old_c), new_c, new_style, flags=re.IGNORECASE)
                    if new_style != style:
                        elem.attrib["style"] = new_style
                        changed_here = True
                if changed_here:
                    recolored += 1
                    if eid:
                        modified_ids.append(eid)
            change_records.append({
                "seq": idx + 1, "op": kind, "color_map": cmap,
                "elements_recolored": recolored, "reason": reason, "status": "applied",
            })

        elif kind in ("set_attribute", "update_style", "translate_layer"):
            targets = _match_targets(root, op)
            if not targets:
                change_records.append({
                    "seq": idx + 1, "op": kind, "target_id": str(op.get("target_id") or op.get("selector") or ""),
                    "status": "not_found", "reason": reason,
                })
            for elem in targets:
                eid = elem.attrib.get("id", f"elem_{idx}")
                if kind == "translate_layer":
                    dx = float(op.get("dx", 0.0))
                    dy = float(op.get("dy", 0.0))
                    prev_tr = elem.attrib.get("transform", "").strip()
                    add_tr = f"translate({dx:g}, {dy:g})"
                    elem.attrib["transform"] = f"{add_tr} {prev_tr}".strip()
                    modified_ids.append(eid)
                    change_records.append({
                        "seq": idx + 1, "op": kind, "target_id": eid,
                        "before": prev_tr, "after": elem.attrib["transform"], "reason": reason, "status": "applied",
                    })
                else:
                    attrs = dict(op.get("attributes") or op.get("styles") or {})
                    if op.get("attribute") and "value" in op:
                        attrs[str(op["attribute"])] = str(op["value"])
                    prev_vals = {k: elem.attrib.get(k) for k in attrs}
                    use_inline = kind == "update_style" or ("style" in elem.attrib and any(k in elem.attrib["style"] for k in attrs))
                    for k, v in attrs.items():
                        if use_inline and k in ("fill", "stroke", "stroke-width", "opacity", "font-size", "font-family", "marker-end", "stroke-dasharray"):
                            _update_inline_style(elem, k, str(v))
                        else:
                            elem.attrib[k] = str(v)
                    modified_ids.append(eid)
                    change_records.append({
                        "seq": idx + 1, "op": kind, "target_id": eid,
                        "before": prev_vals, "after": attrs, "reason": reason, "status": "applied",
                    })

        elif kind in ("fix_polarity", "arrow_to_tbar", "tbar_to_arrow"):
            pol = "activation" if (kind == "tbar_to_arrow" or str(op.get("polarity", "")).lower() in ("activate", "activation", "arrow")) else "inhibition"
            color = str(op.get("color") or ("#B91C1C" if pol == "inhibition" else "#0F4C81"))
            mid = _ensure_polarity_marker(root, pol, color)
            added_ids.append(mid)
            targets = _match_targets(root, op)
            if not targets:
                change_records.append({
                    "seq": idx + 1, "op": kind, "target_id": str(op.get("target_id") or op.get("selector") or ""),
                    "status": "not_found", "reason": reason,
                })
            for elem in targets:
                eid = elem.attrib.get("id", f"edge_{idx}")
                prev_m = elem.attrib.get("marker-end") or elem.attrib.get("style", "")
                if "style" in elem.attrib and "marker-end" in elem.attrib["style"]:
                    _update_inline_style(elem, "marker-end", f"url(#{mid})")
                    _update_inline_style(elem, "stroke", color)
                else:
                    elem.attrib["marker-end"] = f"url(#{mid})"
                    if "style" in elem.attrib and "stroke:" in elem.attrib["style"]:
                        _update_inline_style(elem, "stroke", color)
                    else:
                        elem.attrib["stroke"] = color
                modified_ids.append(eid)
                change_records.append({
                    "seq": idx + 1, "op": kind, "target_id": eid, "polarity": pol,
                    "before": prev_m, "after": f"url(#{mid})", "reason": reason, "provenance": prov, "status": "applied",
                })

        elif kind == "normalize_fonts":
            ff = str(op.get("font_family") or get_font_stack("en", False))
            min_fs = float(op.get("min_font_size", 0.0))
            targets = _match_targets(root, op, default_text_only=True)
            cnt = 0
            for elem in targets:
                if _local(elem.tag) != "text":
                    continue
                if "style" in elem.attrib and "font-family:" in elem.attrib["style"]:
                    _update_inline_style(elem, "font-family", ff)
                else:
                    elem.attrib["font-family"] = ff
                if min_fs > 0:
                    cur_fs = _parse_dim(elem.attrib.get("font-size"))
                    if cur_fs and cur_fs < min_fs:
                        elem.attrib["font-size"] = f"{min_fs:g}"
                eid = elem.attrib.get("id", "")
                if eid:
                    modified_ids.append(eid)
                cnt += 1
            change_records.append({
                "seq": idx + 1, "op": kind, "updated_text_nodes": cnt, "font_family": ff, "reason": reason, "status": "applied",
            })

        elif kind in ("resize_canvas", "adapt_journal"):
            preset = op.get("target_preset") or edit_plan.get("target_preset")
            canvas_ov = op.get("canvas") or {}
            if op.get("width_px") and op.get("height_px"):
                canvas_ov = {"width_px": op["width_px"], "height_px": op["height_px"]}
            jspec = resolve_journal_spec(preset, canvas_ov)
            tw, th = float(jspec["width_px"]), float(jspec["height_px"])
            vx, vy, ow, oh = _get_viewbox(root)
            pad = float(op.get("padding_px", 10.0))
            sx = (tw - 2 * pad) / max(1.0, ow)
            sy = (th - 2 * pad) / max(1.0, oh)
            fit_scale = min(sx, sy)
            tx = (tw - ow * fit_scale) / 2.0 - vx * fit_scale
            ty = (th - oh * fit_scale) / 2.0 - vy * fit_scale

            # Preserve <defs> and <title> at root, wrap all drawable children in a clean preserved <g>
            drawable = []
            for child in list(root):
                if _local(child.tag) not in ("defs", "title", "desc", "metadata", "style"):
                    drawable.append(child)
            for child in drawable:
                root.remove(child)

            bg_rect = ET.Element(_tag("rect"), {
                "id": "edit-adapted-backdrop",
                "x": "0", "y": "0", "width": f"{tw:g}", "height": f"{th:g}",
                "fill": str(op.get("background_fill") or "#FFFFFF"),
            })
            wrapper = ET.Element(_tag("g"), {
                "id": "preserved-source-content",
                "transform": f"translate({tx:.2f}, {ty:.2f}) scale({fit_scale:.4f})",
            })
            for child in drawable:
                wrapper.append(child)
            root.append(bg_rect)
            root.append(wrapper)
            root.attrib["width"] = f"{int(round(tw))}"
            root.attrib["height"] = f"{int(round(th))}"
            root.attrib["viewBox"] = f"0 0 {int(round(tw))} {int(round(th))}"
            root.attrib["data-journal-preset"] = jspec["preset_key"]
            added_ids.extend(["edit-adapted-backdrop", "preserved-source-content"])
            change_records.append({
                "seq": idx + 1, "op": kind,
                "before": f"{ow:g}x{oh:g}", "after": f"{int(round(tw))}x{int(round(th))}",
                "scale": round(fit_scale, 4), "target_preset": jspec["preset_key"], "reason": reason, "status": "applied",
            })

        elif kind in ("inject_badge", "inject_scale_bar", "inject_legend"):
            _, _, cw, ch = _get_viewbox(root)
            overlay_id = str(op.get("id") or f"edit_overlay_{kind}_{idx + 1}")
            g = ET.SubElement(root, _tag("g"), {"id": overlay_id, "data-edit-added": "true", "data-provenance": prov})
            text_sample = str(op.get("value", "")) + str(op.get("label", ""))
            fstack = get_font_stack("bilingual" if has_cjk(text_sample) else "en", has_cjk(text_sample))

            if kind == "inject_badge":
                bx = float(op.get("x", cw - 220))
                by = float(op.get("y", ch - 68))
                bw = float(op.get("width", 200))
                bh = float(op.get("height", 52))
                col = str(op.get("color") or "#0F766E")
                bg = str(op.get("bg_color") or "#CCFBF1")
                ET.SubElement(g, _tag("rect"), {
                    "x": f"{bx:.1f}", "y": f"{by:.1f}", "width": f"{bw:.1f}", "height": f"{bh:.1f}",
                    "rx": "7", "fill": bg, "stroke": col, "stroke-width": "1.5",
                })
                val_el = ET.SubElement(g, _tag("text"), {
                    "id": f"{overlay_id}_val", "x": f"{bx + bw / 2:.1f}", "y": f"{by + bh * 0.45:.1f}",
                    "text-anchor": "middle", "font-family": fstack, "font-size": "16", "font-weight": "700", "fill": col,
                })
                val_el.text = str(op.get("value") or "")
                lbl_el = ET.SubElement(g, _tag("text"), {
                    "id": f"{overlay_id}_lbl", "x": f"{bx + bw / 2:.1f}", "y": f"{by + bh * 0.80:.1f}",
                    "text-anchor": "middle", "font-family": fstack, "font-size": "12.5", "font-weight": "600", "fill": "#0F172A",
                })
                lbl_el.text = str(op.get("label") or "")
            elif kind == "inject_scale_bar":
                bx = float(op.get("x", 24))
                by = float(op.get("y", ch - 24))
                bar_len = float(op.get("bar_px", 48))
                ET.SubElement(g, _tag("line"), {"x1": f"{bx:.1f}", "y1": f"{by:.1f}", "x2": f"{bx + bar_len:.1f}", "y2": f"{by:.1f}", "stroke": "#0F172A", "stroke-width": "2.6"})
                lbl_el = ET.SubElement(g, _tag("text"), {
                    "id": f"{overlay_id}_lbl", "x": f"{bx + bar_len + 8:.1f}", "y": f"{by + 4:.1f}",
                    "text-anchor": "start", "font-family": fstack, "font-size": "13", "font-weight": "600", "fill": "#0F172A",
                })
                lbl_el.text = str(op.get("label") or "100 nm")
            else:
                items = list(op.get("items") or [])
                bx = float(op.get("x", 20))
                by = float(op.get("y", ch - 30))
                cx = bx
                for li, item in enumerate(items):
                    col = str(item.get("color") or "#0F4C81")
                    lbl = str(item.get("label") or f"Item {li + 1}")
                    ET.SubElement(g, _tag("rect"), {"x": f"{cx:.1f}", "y": f"{by - 9:.1f}", "width": "12", "height": "11", "rx": "2", "fill": col})
                    tel = ET.SubElement(g, _tag("text"), {
                        "id": f"{overlay_id}_i{li}", "x": f"{cx + 16:.1f}", "y": f"{by + 1:.1f}",
                        "font-family": fstack, "font-size": "12.5", "font-weight": "500", "fill": "#0F172A",
                    })
                    tel.text = lbl
                    cx += 26.0 + estimate_text_width(lbl, 12.5)

            added_ids.append(overlay_id)
            change_records.append({
                "seq": idx + 1, "op": kind, "added_id": overlay_id, "reason": reason, "provenance": prov, "status": "applied",
            })

    after = _collect_snapshot(root)
    orig_ids = set(before["ids"].keys())
    after_ids = set(after["ids"].keys())
    preserved_ids = sorted(orig_ids & after_ids)

    # Identify all ancestor IDs of modified/removed/added nodes so parent <g>/<defs> wrappers aren't miscounted as collateral damage
    pmap_after = _parent_map(root)
    mod_and_ancestors = set(modified_ids) | set(removed_ids) | set(added_ids)
    for mid_item in list(modified_ids) + list(added_ids):
        el_m = _find_by_id(root, mid_item)
        cur = pmap_after.get(el_m) if el_m is not None else None
        while cur is not None:
            cid = cur.attrib.get("id")
            if cid:
                mod_and_ancestors.add(cid)
            cur = pmap_after.get(cur)

    untouched_expected = [eid for eid in preserved_ids if eid not in mod_and_ancestors]
    untouched_sha_exact = [
        eid for eid in untouched_expected
        if before["sha_by_id"].get(eid) == after["sha_by_id"].get(eid)
    ]
    untouched_xml_preservation_pct = round(
        100.0 * len(untouched_sha_exact) / max(1, len(untouched_expected)), 2
    ) if untouched_expected else 100.0
    collateral_damage_count = len(untouched_expected) - len(untouched_sha_exact)
    preservation_ratio = round(len(preserved_ids) / max(1, len(orig_ids)), 4)

    svg_str = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    svg_diff = {
        "source_svg": str(source_svg),
        "viewbox_before": before["viewBox"],
        "viewbox_after": after["viewBox"],
        "word_count_before": before["word_count"],
        "word_count_after": after["word_count"],
        "original_id_count": len(orig_ids),
        "preserved_id_count": len(preserved_ids),
        "canonical_untouched_id_count": len(untouched_sha_exact),
        "untouched_expected_count": len(untouched_expected),
        "untouched_xml_preservation_pct": untouched_xml_preservation_pct,
        "collateral_damage_count": collateral_damage_count,
        "preservation_ratio": preservation_ratio,
        "modified_ids": sorted(set(modified_ids)),
        "added_ids": sorted(set(added_ids)),
        "removed_ids": sorted(set(removed_ids)),
        "operations_total": len(operations),
        "operations_applied": sum(1 for r in change_records if r.get("status") == "applied"),
    }

    return {
        "svg": svg_str,
        "change_records": change_records,
        "svg_diff": svg_diff,
        "width_px": int(round(after["width"])),
        "height_px": int(round(after["height"])),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Surgically edit an existing SVG Graphical Abstract while preserving untouched layers.")
    parser.add_argument("--source-svg", required=True, help="Path to existing source SVG.")
    parser.add_argument("--edit-plan", required=True, help="Path to JSON edit plan (or ga_spec.json containing edit_plan).")
    parser.add_argument("--out-svg", required=True, help="Path to write edited SVG.")
    parser.add_argument("--out-changes", default=None, help="Output change_records.json path.")
    parser.add_argument("--out-diff", default=None, help="Output svg_diff.json path.")
    args = parser.parse_args()

    plan_raw = read_json(Path(args.edit_plan))
    plan = plan_raw.get("edit_plan") if isinstance(plan_raw, dict) and "edit_plan" in plan_raw else plan_raw
    res = apply_surgical_edits(Path(args.source_svg), plan)

    write_text_lf(Path(args.out_svg), res["svg"])
    if args.out_changes:
        write_json(Path(args.out_changes), res["change_records"])
    if args.out_diff:
        write_json(Path(args.out_diff), res["svg_diff"])

    d = res["svg_diff"]
    print(
        f"[EDIT] out={args.out_svg} applied={d['operations_applied']}/{d['operations_total']} "
        f"preserved={d['preserved_id_count']}/{d['original_id_count']} ({d['preservation_ratio'] * 100:.1f}%) "
        f"words={d['word_count_before']}->{d['word_count_after']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
