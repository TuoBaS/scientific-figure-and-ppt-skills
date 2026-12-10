#!/usr/bin/env python3
"""Forensic external SVG surgical editor with 100% untouched C14N XML preservation (Mode C).

Works on ANY external .svg (Matplotlib, BioRender, Inkscape, Illustrator, or hand-coded SVG).
Selects elements by id, exact text, regex text, data-* attribute, or CSS class; mutates ONLY
targeted elements; proves untouched group preservation via canonical XML SHA-256 (svg_diff.json).
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    SVG_NS,
    atomic_write_json,
    atomic_write_text,
    canonical_relation_type,
    canonical_xml_hash,
    read_json,
    resolve_font_family,
    sha256_file,
    strip_ns,
)
from diagram_engine import JOURNAL_PRESETS, _draw_endpoint_marker, _fmt, _is_dashed_relation


def _parse_style(style_str: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in (style_str or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _format_style(d: Dict[str, str]) -> str:
    return ";".join(f"{k}:{v}" for k, v in d.items() if v)


def _set_attr_or_style(elem: ET.Element, key: str, value: str) -> Optional[str]:
    old: Optional[str] = None
    st_raw = elem.attrib.get("style", "")
    st = _parse_style(st_raw)
    lk = key.lower()
    if lk in st:
        old = st[lk]
        st[lk] = value
        elem.set("style", _format_style(st))
    else:
        old = elem.attrib.get(key)
        elem.set(key, value)
    return old


class SurgicalSVGEditor:
    """Non-destructive DOM surgical editor for arbitrary external SVG files."""

    def __init__(self, svg_path: Path | str) -> None:
        self.starting_path = Path(svg_path)
        self.starting_sha = sha256_file(self.starting_path)
        self.raw_xml = self.starting_path.read_text(encoding="utf-8", errors="replace")
        self.root = ET.fromstring(self.raw_xml)
        if strip_ns(self.root.tag) != "svg":
            raise ValueError(f"Expected <svg> root in {self.starting_path}, found <{strip_ns(self.root.tag)}>")
        self.pre_hashes = self._snapshot_groups()
        self.intended_group_ids: List[str] = []
        self.change_records: List[Dict[str, Any]] = []
        self._op_seq = 0

    def _snapshot_groups(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for el in self.root.iter():
            if strip_ns(el.tag) == "g" and el.attrib.get("id"):
                out[el.attrib["id"]] = canonical_xml_hash(el)
        return out

    def _parent_map(self) -> Dict[ET.Element, ET.Element]:
        return {ch: par for par in self.root.iter() for ch in list(par)}

    def _mark_intended(self, elem: Optional[ET.Element]) -> None:
        if elem is None:
            return
        pmap = self._parent_map()
        cur: Optional[ET.Element] = elem
        while cur is not None:
            if strip_ns(cur.tag) == "g" and cur.attrib.get("id"):
                gid = cur.attrib["id"]
                if gid not in self.intended_group_ids:
                    self.intended_group_ids.append(gid)
            cur = pmap.get(cur)

    def _next_op_id(self, op_id: Optional[str]) -> str:
        self._op_seq += 1
        return op_id or f"surg_{self._op_seq:02d}"

    def find_element(self, target_id: str) -> Optional[ET.Element]:
        cands = {target_id, f"node-{target_id}", f"edge-{target_id}", f"zone-{target_id}"}
        for el in self.root.iter():
            if el.attrib.get("id", "") in cands:
                return el
            for attr in ("data-node-id", "data-edge-id", "data-zone-id"):
                if el.attrib.get(attr) == target_id:
                    return el
        return None

    def replace_text(
        self, old_text: str, new_text: str, scope_id: Optional[str] = None,
        regex: bool = False, reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> int:
        scope = self.find_element(scope_id) if scope_id else self.root
        hits = 0
        if scope is not None:
            pat = re.compile(old_text) if regex else None
            for el in scope.iter():
                if strip_ns(el.tag) in ("text", "tspan") and el.text:
                    if regex and pat and pat.search(el.text):
                        el.text = pat.sub(new_text, el.text)
                        self._mark_intended(el)
                        hits += 1
                    elif not regex and old_text in el.text:
                        el.text = el.text.replace(old_text, new_text)
                        self._mark_intended(el)
                        hits += 1
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "replace_text",
            "target_id": scope_id or "document", "before": old_text, "after": new_text,
            "occurrences_replaced": hits, "reason": reason, "source_ref": source_ref,
            "status": "applied" if hits > 0 else "skipped_not_found",
        })
        return hits

    def set_text_by_id(
        self, target_id: str, new_text: str, reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> bool:
        el = self.find_element(target_id)
        if el is None:
            self.change_records.append({
                "op_id": self._next_op_id(op_id), "action": "set_text_by_id",
                "target_id": target_id, "before": None, "after": new_text,
                "reason": reason, "source_ref": source_ref, "status": "skipped_not_found",
            })
            return False
        text_nodes = [el] if strip_ns(el.tag) in ("text", "tspan") else [t for t in el.iter() if strip_ns(t.tag) == "text"]
        if not text_nodes:
            return False
        t0 = text_nodes[0]
        old_val = "".join(t0.itertext()).strip()
        tspans = [ch for ch in list(t0) if strip_ns(ch.tag) == "tspan"]
        if tspans:
            tspans[0].text = new_text
            for extra in tspans[1:]:
                extra.text = ""
        else:
            t0.text = new_text
        self._mark_intended(t0)
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "set_text_by_id",
            "target_id": target_id, "before": old_val, "after": new_text,
            "reason": reason, "source_ref": source_ref, "status": "applied",
        })
        return True

    def set_style(
        self, target_id: str, styles: Dict[str, str],
        reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> bool:
        el = self.find_element(target_id)
        if el is None:
            self.change_records.append({
                "op_id": self._next_op_id(op_id), "action": "set_style",
                "target_id": target_id, "before": None, "after": styles,
                "reason": reason, "source_ref": source_ref, "status": "skipped_not_found",
            })
            return False
        targets = [el] if strip_ns(el.tag) != "g" else (
            [ch for ch in el.iter() if strip_ns(ch.tag) in ("rect", "path", "line", "polygon", "circle", "ellipse", "text")] or [el]
        )
        before: Dict[str, Any] = {}
        for t in targets:
            for k, v in styles.items():
                before[k] = _set_attr_or_style(t, k, str(v))
        self._mark_intended(el)
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "set_style",
            "target_id": target_id, "before": before, "after": styles,
            "reason": reason, "source_ref": source_ref, "status": "applied",
        })
        return True

    def recolor_by_color(
        self, old_hex: str, new_hex: str, scope_id: Optional[str] = None,
        reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> int:
        scope = self.find_element(scope_id) if scope_id else self.root
        hits = 0
        old_l = old_hex.strip().lower()
        if scope is not None:
            marker_clones: Dict[str, str] = {}
            defs_el = next((ch for ch in list(self.root) if strip_ns(ch.tag) == "defs"), None)
            for el in scope.iter():
                changed = False
                for attr in ("fill", "stroke"):
                    if el.attrib.get(attr, "").strip().lower() == old_l:
                        el.set(attr, new_hex)
                        changed = True
                st = _parse_style(el.attrib.get("style", ""))
                st_chg = False
                for attr in ("fill", "stroke"):
                    if st.get(attr, "").strip().lower() == old_l:
                        st[attr] = new_hex
                        st_chg = True
                if st_chg:
                    el.set("style", _format_style(st))
                    changed = True
                # If this recolored element references a <marker> colored with old_hex, clone & recolor the marker safely!
                if changed and defs_el is not None:
                    for m_attr in ("marker-end", "marker-start"):
                        m_val = el.attrib.get(m_attr, "")
                        m_match = re.match(r"url\(#([^)]+)\)", m_val.strip())
                        if m_match:
                            mid = m_match.group(1)
                            if mid not in marker_clones:
                                orig_m = self.find_element(mid)
                                if orig_m is not None:
                                    cloned = copy.deepcopy(orig_m)
                                    c_hit = False
                                    for sub in cloned.iter():
                                        for a in ("fill", "stroke"):
                                            if sub.attrib.get(a, "").strip().lower() == old_l:
                                                sub.set(a, new_hex)
                                                c_hit = True
                                    if c_hit:
                                        new_mid = f"{mid}_recolored_{new_hex.lstrip('#')}"
                                        cloned.set("id", new_mid)
                                        defs_el.append(cloned)
                                        marker_clones[mid] = new_mid
                            if mid in marker_clones:
                                el.set(m_attr, f"url(#{marker_clones[mid]})")
                if changed:
                    self._mark_intended(el)
                    hits += 1
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "recolor_by_color",
            "target_id": scope_id or "document", "before": old_hex, "after": f"{new_hex} ({hits} elements)",
            "reason": reason, "source_ref": source_ref, "status": "applied" if hits > 0 else "skipped_not_found",
        })
        return hits

    def move_element(
        self, target_id: str, dx: float = 0.0, dy: float = 0.0,
        reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> bool:
        el = self.find_element(target_id)
        if el is None:
            return False
        cur = el.attrib.get("transform", "")
        m = re.search(r"translate\(\s*([+-]?\d+(?:\.\d+)?)(?:[\s,]+([+-]?\d+(?:\.\d+)?))?\s*\)", cur)
        ox, oy = (float(m.group(1)), float(m.group(2) or 0.0)) if m else (0.0, 0.0)
        new_tr = f"translate({_fmt(ox + dx)}, {_fmt(oy + dy)})"
        el.set("transform", re.sub(r"translate\([^)]*\)", new_tr, cur, count=1) if m else (f"{cur} {new_tr}".strip()))
        self._mark_intended(el)
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "move_element",
            "target_id": target_id, "before": cur or "none", "after": el.attrib["transform"],
            "reason": reason, "source_ref": source_ref, "status": "applied",
        })
        return True

    def remove_element(
        self, target_id: Optional[str] = None, match_text: Optional[str] = None,
        reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> bool:
        target = self.find_element(target_id) if target_id else None
        if target is None and match_text:
            for el in self.root.iter():
                if strip_ns(el.tag) == "text" and "".join(el.itertext()).strip() == match_text:
                    target = el
                    break
        if target is None:
            return False
        pmap = self._parent_map()
        par = pmap.get(target)
        if par is None:
            return False
        self._mark_intended(par)
        par.remove(target)
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "remove_element",
            "target_id": target_id or match_text or "", "before": target.attrib.get("id", "element"), "after": "removed",
            "reason": reason, "source_ref": source_ref, "status": "applied",
        })
        return True

    def add_label(
        self, elem_id: str, x: float, y: float, text: str,
        font_size: float = 11.0, fill: str = "#16212B", bold: bool = False,
        pill_bg: Optional[str] = None, parent_id: Optional[str] = None,
        reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> ET.Element:
        parent = self.find_element(parent_id) if parent_id else None
        if parent is None:
            parent = next((ch for ch in list(self.root) if strip_ns(ch.tag) == "g" and ch.attrib.get("id") == "layer-annotations"), None)
        if parent is None:
            parent = ET.SubElement(self.root, f"{{{SVG_NS}}}g", {"id": "layer-annotations", "data-layer": "annotations"})
        ff = resolve_font_family(text)
        g = ET.SubElement(parent, f"{{{SVG_NS}}}g", {"id": elem_id, "data-source-ref": source_ref})
        if pill_bg:
            from common_utils import estimate_text_width
            pw = estimate_text_width(text, font_size, bold=bold) + 14.0
            ph = font_size + 8.0
            ET.SubElement(g, f"{{{SVG_NS}}}rect", {
                "x": _fmt(x - 7.0), "y": _fmt(y - font_size * 0.9 - 3.0),
                "width": _fmt(pw), "height": _fmt(ph), "rx": "4",
                "fill": pill_bg, "stroke": "#CBD5E1", "stroke-width": "0.8",
            })
        t = ET.SubElement(g, f"{{{SVG_NS}}}text", {
            "x": _fmt(x), "y": _fmt(y), "font-family": ff, "font-size": _fmt(font_size),
            "font-weight": "700" if bold else "400", "fill": fill,
        })
        t.text = text
        self._mark_intended(g)
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "add_label",
            "target_id": elem_id, "before": None, "after": f"'{text}' at ({x},{y})",
            "reason": reason, "source_ref": source_ref, "status": "applied",
        })
        return g

    def fix_edge_polarity(
        self, target_id: str, new_relation_type: str = "inhibition",
        color: str = "#C62828", reason: str = "", source_ref: str = "", op_id: Optional[str] = None,
    ) -> bool:
        el = self.find_element(target_id)
        if el is None:
            return False
        rel = canonical_relation_type(new_relation_type)
        old_rel = el.attrib.get("data-relation-type", "unknown")
        el.set("data-relation-type", rel)
        self._mark_intended(el)
        path_end_pt: Optional[Tuple[float, float]] = None
        path_end_dir: Optional[Tuple[float, float]] = None
        for ch in list(el):
            tag = strip_ns(ch.tag)
            if tag in ("path", "line"):
                _set_attr_or_style(ch, "stroke", color)
                if _is_dashed_relation(rel):
                    ch.set("stroke-dasharray", "6,4")
                elif "stroke-dasharray" in ch.attrib:
                    del ch.attrib["stroke-dasharray"]
                # Clear legacy external SVG <marker> refs so explicit vector marker controls polarity cleanly
                for ma in ("marker-end", "marker-start"):
                    if ma in ch.attrib:
                        del ch.attrib[ma]
                # Extract geometric endpoint + unit tangent directly from <path> or <line> if needed
                if tag == "line":
                    try:
                        x1, y1 = float(ch.attrib.get("x1", 0)), float(ch.attrib.get("y1", 0))
                        x2, y2 = float(ch.attrib.get("x2", 0)), float(ch.attrib.get("y2", 0))
                        dlen = math.hypot(x2 - x1, y2 - y1) or 1.0
                        path_end_pt = (x2, y2)
                        path_end_dir = ((x2 - x1) / dlen, (y2 - y1) / dlen)
                    except ValueError:
                        pass
                elif tag == "path":
                    nums = [float(n) for n in re.findall(r"[-+]?\d*\.?\d+", ch.attrib.get("d", ""))]
                    if len(nums) >= 4:
                        x1, y1, x2, y2 = nums[-4], nums[-3], nums[-2], nums[-1]
                        dlen = math.hypot(x2 - x1, y2 - y1) or 1.0
                        path_end_pt = (x2, y2)
                        path_end_dir = ((x2 - x1) / dlen, (y2 - y1) / dlen)
            if ch.attrib.get("data-endpoint-marker"):
                el.remove(ch)
        if "," in el.attrib.get("data-end-pt", "") and "," in el.attrib.get("data-end-dir", ""):
            ex, ey = (float(v) for v in el.attrib["data-end-pt"].split(",", 1))
            ux, uy = (float(v) for v in el.attrib["data-end-dir"].split(",", 1))
            _draw_endpoint_marker(el, rel, ex, ey, ux, uy, color, is_start=False)
        elif path_end_pt is not None and path_end_dir is not None:
            _draw_endpoint_marker(el, rel, path_end_pt[0], path_end_pt[1], path_end_dir[0], path_end_dir[1], color, is_start=False)
        self.change_records.append({
            "op_id": self._next_op_id(op_id), "action": "fix_edge_polarity",
            "target_id": target_id, "before": old_rel, "after": rel,
            "reason": reason, "source_ref": source_ref, "status": "applied",
        })
        return True

    def save(
        self, out_svg_path: Path | str, diff_out_path: Optional[Path | str] = None,
        change_records_out_path: Optional[Path | str] = None,
    ) -> Dict[str, Any]:
        out_p = Path(out_svg_path)
        ET.indent(self.root, space="  ")
        xml_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(self.root, encoding="unicode") + "\n"
        atomic_write_text(out_p, xml_text)
        edited_sha = sha256_file(out_p)

        # Re-parse saved file so C14N hash verifies real on-disk XML!
        reparsed = ET.fromstring(out_p.read_text(encoding="utf-8"))
        post_hashes = {el.attrib["id"]: canonical_xml_hash(el) for el in reparsed.iter() if strip_ns(el.tag) == "g" and el.attrib.get("id")}

        intended = set(self.intended_group_ids)
        modified, untouched, added, removed, unexpected = [], [], [], [], []
        for gid, old_h in self.pre_hashes.items():
            if gid not in post_hashes:
                removed.append(gid)
            elif post_hashes[gid] != old_h:
                modified.append(gid)
                if gid not in intended:
                    unexpected.append(gid)
            else:
                untouched.append(gid)
        for gid in post_hashes:
            if gid not in self.pre_hashes:
                added.append(gid)

        non_target_total = max(1, len(self.pre_hashes) - len(intended.intersection(self.pre_hashes.keys())))
        pres_pct = round(100.0 * len(untouched) / non_target_total, 2) if self.pre_hashes else 100.0
        diff_report = {
            "schema_version": "1.0",
            "starting_svg": str(self.starting_path),
            "starting_svg_sha256": self.starting_sha,
            "edited_svg": str(out_p),
            "edited_svg_sha256": edited_sha,
            "operations_total": len(self.change_records),
            "operations_applied": sum(1 for r in self.change_records if r.get("status") == "applied"),
            "intended_target_group_ids": sorted(intended),
            "modified_groups": sorted(modified),
            "added_groups": sorted(added),
            "removed_groups": sorted(removed),
            "untouched_groups": sorted(untouched),
            "untouched_group_count": len(untouched),
            "untouched_xml_preservation_pct": min(100.0, pres_pct),
            "unexpected_mutations": sorted(unexpected),
            "untouched_groups_preserved": len(unexpected) == 0,
            "collateral_damage": len(unexpected) > 0,
            "change_records": self.change_records,
        }
        if diff_out_path:
            atomic_write_json(diff_out_path, diff_report)
        if change_records_out_path:
            atomic_write_json(change_records_out_path, self.change_records)
        return diff_report


def main() -> int:
    parser = argparse.ArgumentParser(description="Forensic surgical editor for external SVGs (Mode C).")
    parser.add_argument("--in-svg", required=True, help="Existing external .svg file")
    parser.add_argument("--out-svg", required=True, help="Output edited .svg file")
    parser.add_argument("--ops-json", required=True, help="JSON list of surgical operations")
    parser.add_argument("--diff-out", default=None, help="Optional svg_diff.json output path")
    parser.add_argument("--change-records-out", default=None, help="Optional change_records.json output path")
    args = parser.parse_args()

    ed = SurgicalSVGEditor(args.in_svg)
    ops = read_json(args.ops_json)
    if isinstance(ops, dict):
        ops = ops.get("operations") or ops.get("edit_operations") or []
    for idx_op, op in enumerate(ops, 1):
        act = str(op.get("action") or op.get("op") or "").lower()
        if act == "replace_text":
            ed.replace_text(
                op.get("old_text", op.get("old", "")),
                op.get("new_text", op.get("new", "")),
                scope_id=op.get("scope_id"), regex=bool(op.get("regex", False)),
                reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"),
            )
        elif act == "set_text_by_id":
            ed.set_text_by_id(
                op["target_id"], op.get("new_text", op.get("new", "")),
                reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"),
            )
        elif act == "set_style":
            ed.set_style(op["target_id"], op.get("styles", {}), reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"))
        elif act == "recolor_by_color":
            ed.recolor_by_color(
                op.get("old_hex", op.get("old_color", "")),
                op.get("new_hex", op.get("new_color", "")),
                scope_id=op.get("scope_id"), reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"),
            )
        elif act == "move_element":
            ed.move_element(op["target_id"], float(op.get("dx", 0)), float(op.get("dy", 0)), reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"))
        elif act == "remove_element":
            ed.remove_element(target_id=op.get("target_id"), match_text=op.get("match_text"), reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"))
        elif act == "add_label":
            fw = str(op.get("font_weight", "")).lower()
            is_bold = bool(op.get("bold", False)) or fw in ("700", "bold", "600", "800")
            ed.add_label(
                op.get("elem_id", op.get("id", f"added_lbl_{idx_op}")),
                float(op.get("x", 40)), float(op.get("y", 40)), op["text"],
                font_size=float(op.get("font_size", 11)), fill=op.get("fill", "#16212B"),
                bold=is_bold, pill_bg=op.get("pill_bg"), parent_id=op.get("parent_id"),
                reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"),
            )
        elif act == "fix_edge_polarity":
            new_rel = op.get("new_relation_type", op.get("new_relation", "inhibition"))
            ed.fix_edge_polarity(
                op["target_id"], new_rel,
                color=op.get("color", "#C62828" if "inhib" in str(new_rel).lower() else "#1565C0"),
                reason=op.get("reason", ""), source_ref=op.get("source_ref", ""), op_id=op.get("op_id"),
            )

    diff = ed.save(args.out_svg, diff_out_path=args.diff_out, change_records_out_path=args.change_records_out)
    print(json.dumps({
        "status": "ok",
        "out_svg": str(args.out_svg),
        "operations_applied": diff["operations_applied"],
        "untouched_group_count": diff["untouched_group_count"],
        "untouched_xml_preservation_pct": diff["untouched_xml_preservation_pct"],
        "collateral_damage": diff["collateral_damage"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
