#!/usr/bin/env python3
"""Pure-Python layered editable SVG generator & surgical editor for sci-diagram-studio.

Supports:
1. CREATE mode:
   - Biological pathways, mechanism schematics, experimental workflows, architectures
   - Nested compartments / zones with zero-overlap band layout
   - Full scientific relationship grammar (activation, inhibition T-bar, indirect dashed,
     bidirectional, binding diamond, catalysis circle, transport, feedback arc)
   - Explicit renderer-proof vector endpoints (identical in Chromium, rsvg, Inkscape, PyMuPDF)
   - Multi-panel (a)(b)(c) composition including hybrid schematic + data-bound vector charts
   - Pure-Python CSV/TSV/JSON/XLSX vector charts (grouped/stacked/horizontal bar, multi-line,
     scatter/dot-plot, heatmap) with mathematical 1:1 data-to-legend synchronization
2. EDIT mode:
   - Non-destructive surgical edits on sci-diagram-studio SVGs or external SVGs
   - 14 atomic operations (relabel, replace_text, update_style, apply_palette,
     change_relation_type, reverse_edge, add_node, add_edge, remove_element, move_element,
     reflow_labels, update_legend/sync_legend_with_data, add_annotation/update_title,
     normalize_export_compliance)
   - Pre/post canonical XML SHA-256 preservation proofs (svg_diff.json/.md)
3. Provenance & Figure Gold Standard:
   - Emits provenance_map.json/.md and figure_gold_standard.json/.md
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    SVG_NS,
    atomic_write_json,
    atomic_write_text,
    canonical_relation_type,
    canonical_xml_hash,
    ensure_dir,
    estimate_text_width,
    get_palette,
    has_cjk,
    load_tabular_file,
    mix_hex,
    normalize_diagram_spec,
    parse_float_safe,
    pick_legible_text_color,
    read_json,
    resolve_font_family,
    sha256_file,
    strip_ns,
    wrap_text,
)

# ---------------------------------------------------------------------------
# Journal Physical Dimension Presets
# ---------------------------------------------------------------------------

JOURNAL_PRESETS: Dict[str, Dict[str, Any]] = {
    "nature_single_col": {"width_mm": 89.0, "target_dpi": 300, "min_font_px": 9.0, "min_stroke_px": 0.8, "canvas_w": 760},
    "nature_double_col": {"width_mm": 183.0, "target_dpi": 300, "min_font_px": 9.5, "min_stroke_px": 0.9, "canvas_w": 1220},
    "science_full": {"width_mm": 180.0, "target_dpi": 300, "min_font_px": 9.5, "min_stroke_px": 0.9, "canvas_w": 1200},
    "cell_full": {"width_mm": 174.0, "target_dpi": 300, "min_font_px": 9.5, "min_stroke_px": 0.9, "canvas_w": 1160},
    "presentation_16x9": {"width_mm": 338.7, "target_dpi": 200, "min_font_px": 11.0, "min_stroke_px": 1.2, "canvas_w": 1280},
    "default_publication": {"width_mm": 180.0, "target_dpi": 300, "min_font_px": 9.5, "min_stroke_px": 0.9, "canvas_w": 1180},
}

RELATION_DISPLAY_NAMES = {
    "activation": ("Activation / Promotes", "激活 / 促进"),
    "inhibition": ("Inhibition / Represses", "抑制 / 阻断"),
    "indirect_activation": ("Indirect Activation", "间接激活"),
    "indirect_inhibition": ("Indirect / Feedback Inhibition", "间接 / 反馈抑制"),
    "bidirectional": ("Bidirectional / Reversible", "双向 / 可逆作用"),
    "binding": ("Direct Binding / Complex", "直接结合 / 复合物"),
    "catalysis": ("Catalysis / Enzymatic", "催化 / 酶促作用"),
    "transport": ("Transport / Translocation", "转运 / 易位"),
    "flow": ("Workflow / Data Flow", "流程 / 信息流"),
    "feedback": ("Feedback Loop", "反馈回路"),
    "association": ("Association / Reference", "关联 / 参考"),
}

DEFAULT_SHAPE_BY_ROLE = {
    "input": "pill",
    "stimulus": "pill",
    "ligand": "pill",
    "metabolite": "pill",
    "receptor": "hexagon",
    "enzyme": "hexagon",
    "gene": "parallelogram",
    "data": "cylinder",
    "callout": "callout_box",
    "output": "rounded_rect",
    "phenotype": "rounded_rect",
    "regulator": "rounded_rect",
    "inhibitor": "rounded_rect",
    "protein": "rounded_rect",
    "process": "rounded_rect",
    "module": "rounded_rect",
    "highlight": "rounded_rect",
    "neutral": "rounded_rect",
}


def _svg_el(tag: str, attrib: Optional[Dict[str, Any]] = None, text: Optional[str] = None) -> ET.Element:
    clean_attr = {k: str(v) for k, v in (attrib or {}).items() if v is not None}
    el = ET.Element(f"{{{SVG_NS}}}{tag}", clean_attr)
    if text is not None:
        el.text = str(text)
    return el


def _add_el(parent: ET.Element, tag: str, attrib: Optional[Dict[str, Any]] = None, text: Optional[str] = None) -> ET.Element:
    el = _svg_el(tag, attrib, text)
    parent.append(el)
    return el


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") if "." in f"{v:.2f}" else f"{v:.2f}"


# ---------------------------------------------------------------------------
# Vector Shape & Explicit Endpoint Geometry Primitives
# ---------------------------------------------------------------------------

def _draw_node_shape(
    parent: ET.Element,
    shape: str,
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str,
    stroke: str,
    stroke_width: float = 1.8,
) -> ET.Element:
    s = (shape or "rounded_rect").lower()
    if s in ("pill", "capsule", "stadium"):
        r = min(h / 2.0, 26.0)
        return _add_el(parent, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": _fmt(r), "ry": _fmt(r),
            "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
            "data-shape-body": "true",
        })
    if s in ("ellipse", "oval"):
        return _add_el(parent, "ellipse", {
            "cx": _fmt(x + w / 2.0), "cy": _fmt(y + h / 2.0),
            "rx": _fmt(w / 2.0), "ry": _fmt(h / 2.0),
            "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
            "data-shape-body": "true",
        })
    if s == "hexagon":
        dx = min(16.0, w * 0.14)
        pts = [
            (x + dx, y), (x + w - dx, y), (x + w, y + h / 2.0),
            (x + w - dx, y + h), (x + dx, y + h), (x, y + h / 2.0),
        ]
        return _add_el(parent, "polygon", {
            "points": " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in pts),
            "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
            "stroke-linejoin": "round", "data-shape-body": "true",
        })
    if s == "diamond":
        pts = [
            (x + w / 2.0, y), (x + w, y + h / 2.0),
            (x + w / 2.0, y + h), (x, y + h / 2.0),
        ]
        return _add_el(parent, "polygon", {
            "points": " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in pts),
            "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
            "stroke-linejoin": "round", "data-shape-body": "true",
        })
    if s == "parallelogram":
        skew = min(12.0, w * 0.1)
        pts = [
            (x + skew, y), (x + w, y),
            (x + w - skew, y + h), (x, y + h),
        ]
        return _add_el(parent, "polygon", {
            "points": " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in pts),
            "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
            "stroke-linejoin": "round", "data-shape-body": "true",
        })
    if s in ("cylinder", "database"):
        ry = min(9.0, h * 0.18)
        g = _add_el(parent, "g", {"data-shape-body": "true"})
        d_body = (
            f"M {_fmt(x)} {_fmt(y + ry)} "
            f"L {_fmt(x)} {_fmt(y + h - ry)} "
            f"A {_fmt(w / 2.0)} {_fmt(ry)} 0 0 0 {_fmt(x + w)} {_fmt(y + h - ry)} "
            f"L {_fmt(x + w)} {_fmt(y + ry)} Z"
        )
        _add_el(g, "path", {"d": d_body, "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width)})
        _add_el(g, "ellipse", {
            "cx": _fmt(x + w / 2.0), "cy": _fmt(y + ry), "rx": _fmt(w / 2.0), "ry": _fmt(ry),
            "fill": mix_hex(fill, "#FFFFFF", 0.35), "stroke": stroke, "stroke-width": _fmt(stroke_width),
        })
        return g
    if s in ("stacked_cards", "layers"):
        g = _add_el(parent, "g", {"data-shape-body": "true"})
        _add_el(g, "rect", {
            "x": _fmt(x + 5), "y": _fmt(y - 5), "width": _fmt(w), "height": _fmt(h),
            "rx": "8", "ry": "8", "fill": mix_hex(fill, "#FFFFFF", 0.45),
            "stroke": stroke, "stroke-width": _fmt(stroke_width * 0.8),
        })
        _add_el(g, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": "8", "ry": "8", "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
        })
        return g
    if s == "callout_box":
        return _add_el(parent, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": "6", "ry": "6", "fill": fill, "stroke": stroke,
            "stroke-width": _fmt(stroke_width * 0.85), "stroke-dasharray": "5,3",
            "data-shape-body": "true",
        })
    # Default: crisp rounded_rect
    return _add_el(parent, "rect", {
        "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
        "rx": "8", "ry": "8", "fill": fill, "stroke": stroke, "stroke-width": _fmt(stroke_width),
        "data-shape-body": "true",
    })


def _draw_endpoint_marker(
    parent: ET.Element,
    relation_type: str,
    tip_x: float,
    tip_y: float,
    ux: float,
    uy: float,
    color: str,
    is_start: bool = False,
) -> None:
    """Emit explicit renderer-proof vector arrowhead / T-bar / diamond / circle."""
    # Perpendicular unit vector
    px, py = -uy, ux
    rel = canonical_relation_type(relation_type)

    if rel in ("inhibition", "indirect_inhibition") and not is_start:
        # Crisp perpendicular T-bar (-|), pulled cleanly 4px back from node border
        bx = tip_x - ux * 4.2
        by = tip_y - uy * 4.2
        half_bar = 7.2
        _add_el(parent, "line", {
            "x1": _fmt(bx - px * half_bar), "y1": _fmt(by - py * half_bar),
            "x2": _fmt(bx + px * half_bar), "y2": _fmt(by + py * half_bar),
            "stroke": color, "stroke-width": "2.8", "stroke-linecap": "round",
            "data-endpoint-marker": "tbar",
        })
        return

    if rel == "catalysis" and not is_start:
        cx = tip_x - ux * 5.0
        cy = tip_y - uy * 5.0
        _add_el(parent, "circle", {
            "cx": _fmt(cx), "cy": _fmt(cy), "r": "4.5",
            "fill": "#FFFFFF", "stroke": color, "stroke-width": "2.0",
            "data-endpoint-marker": "catalysis_circle",
        })
        return

    if rel == "binding":
        # Rotated diamond at endpoint
        L = 9.5
        W = 4.6
        p0 = (tip_x, tip_y)
        p1 = (tip_x - ux * (L * 0.5) + px * W, tip_y - uy * (L * 0.5) + py * W)
        p2 = (tip_x - ux * L, tip_y - uy * L)
        p3 = (tip_x - ux * (L * 0.5) - px * W, tip_y - uy * (L * 0.5) - py * W)
        _add_el(parent, "polygon", {
            "points": " ".join(f"{_fmt(a)},{_fmt(b)}" for a, b in (p0, p1, p2, p3)),
            "fill": color, "stroke": color, "stroke-width": "0.8",
            "data-endpoint-marker": "binding_diamond",
        })
        return

    if rel == "association":
        return

    # Standard sleek dart arrowhead (activation, indirect_activation, flow, transport, feedback, bidirectional)
    L = 10.0
    W = 4.5
    notch = 2.0
    p0 = (tip_x, tip_y)
    p1 = (tip_x - ux * L + px * W, tip_y - uy * L + py * W)
    p2 = (tip_x - ux * (L - notch), tip_y - uy * (L - notch))
    p3 = (tip_x - ux * L - px * W, tip_y - uy * L - py * W)
    _add_el(parent, "polygon", {
        "points": " ".join(f"{_fmt(a)},{_fmt(b)}" for a, b in (p0, p1, p2, p3)),
        "fill": color, "stroke": "none",
        "data-endpoint-marker": "arrowhead",
    })


def _is_dashed_relation(rel: str) -> bool:
    return canonical_relation_type(rel) in ("indirect_activation", "indirect_inhibition", "feedback", "association")


def _endpoint_trim(rel: str) -> float:
    r = canonical_relation_type(rel)
    if r in ("inhibition", "indirect_inhibition"):
        return 4.8
    if r == "catalysis":
        return 9.2
    if r == "binding":
        return 9.0
    if r == "association":
        return 0.0
    return 7.8


# ---------------------------------------------------------------------------
# Auto-Sizing & Zone-Respecting Layout Engine for Schematics
# ---------------------------------------------------------------------------

def _measure_node_box(node: Dict[str, Any]) -> Dict[str, Any]:
    """Compute crisp auto-sized box dimensions & wrapped lines so text never overflows."""
    label = str(node.get("label", ""))
    subtitle = str(node.get("subtitle", "") or "")
    badge = str(node.get("badge", "") or "")
    shape = node.get("shape") or DEFAULT_SHAPE_BY_ROLE.get(node.get("role", "process"), "rounded_rect")

    fs_main = float(node.get("font_size") or 12.5)
    fs_sub = float(node.get("subtitle_font_size") or 10.2)
    fs_badge = 9.0

    explicit_w = float(node["w"]) if "w" in node and node["w"] is not None else None
    explicit_h = float(node["h"]) if "h" in node and node["h"] is not None else None
    fixed_size = bool(node.get("fixed_size", False))

    pad_x = 18.0 if shape not in ("hexagon", "parallelogram", "diamond") else 26.0
    pad_y = 11.0 if shape != "cylinder" else 16.0
    target_text_w = (explicit_w - 2 * pad_x) if (explicit_w and fixed_size) else min(200.0, max(116.0, estimate_text_width(label, fs_main, bold=True) + 8.0))
    if subtitle:
        target_text_w = max(target_text_w, min(215.0, estimate_text_width(subtitle, fs_sub, bold=False) * 0.72))

    main_lines = wrap_text(label, target_text_w, fs_main, bold=True, max_lines=3)
    sub_lines = wrap_text(subtitle, target_text_w + 10.0, fs_sub, bold=False, max_lines=3) if subtitle else []

    max_line_w = 0.0
    for ln in main_lines:
        max_line_w = max(max_line_w, estimate_text_width(ln, fs_main, bold=True))
    for ln in sub_lines:
        max_line_w = max(max_line_w, estimate_text_width(ln, fs_sub, bold=False))
    if badge:
        max_line_w = max(max_line_w, estimate_text_width(badge, fs_badge, bold=True) + 14.0)

    req_w = max(124.0, max_line_w + 2 * pad_x)
    if shape == "diamond":
        req_w = max(req_w * 1.25, 150.0)

    line_h_main = fs_main * 1.28
    line_h_sub = fs_sub * 1.25
    text_block_h = len(main_lines) * line_h_main
    if sub_lines:
        text_block_h += 4.0 + len(sub_lines) * line_h_sub
    if badge:
        text_block_h += 18.0
    req_h = max(48.0, text_block_h + 2 * pad_y)
    if shape == "diamond":
        req_h = max(req_h * 1.35, 76.0)
    if shape == "cylinder":
        req_h += 10.0

    final_w = explicit_w if (explicit_w is not None and (fixed_size or explicit_w >= req_w)) else req_w
    final_h = explicit_h if (explicit_h is not None and (fixed_size or explicit_h >= req_h)) else req_h

    return {
        "w": round(final_w, 1),
        "h": round(final_h, 1),
        "shape": shape,
        "fs_main": fs_main,
        "fs_sub": fs_sub,
        "main_lines": main_lines,
        "sub_lines": sub_lines,
        "badge": badge,
    }


def _assign_dag_ranks(node_ids: List[str], edges: List[Dict[str, Any]], node_map: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    """Topological longest-path rank assignment ignoring cycles/feedback edges."""
    adj: Dict[str, List[str]] = defaultdict(list)
    indeg: Dict[str, int] = {nid: 0 for nid in node_ids}
    id_set = set(node_ids)

    # Filter out explicit feedback edges first
    forward_edges = []
    for e in edges:
        s, t = e.get("source", ""), e.get("target", "")
        if s not in id_set or t not in id_set or s == t:
            continue
        if e.get("feedback") or e.get("relation_type") in ("feedback", "indirect_inhibition"):
            continue
        forward_edges.append((s, t))

    # Break any remaining cycles via DFS
    visited: Dict[str, int] = {nid: 0 for nid in node_ids}  # 0=unvisited, 1=visiting, 2=done
    dag_edges: List[Tuple[str, str]] = []
    temp_adj: Dict[str, List[str]] = defaultdict(list)
    for s, t in forward_edges:
        temp_adj[s].append(t)

    def dfs(u: str) -> None:
        visited[u] = 1
        for v in temp_adj[u]:
            if visited[v] == 0:
                dag_edges.append((u, v))
                dfs(v)
            elif visited[v] == 2:
                dag_edges.append((u, v))
            # if visited[v] == 1 -> back-edge (cycle), skip
        visited[u] = 2

    for nid in node_ids:
        if visited[nid] == 0:
            dfs(nid)

    for s, t in dag_edges:
        adj[s].append(t)
        indeg[t] += 1

    ranks: Dict[str, int] = {nid: 0 for nid in node_ids}
    q = deque([nid for nid in node_ids if indeg[nid] == 0])
    while q:
        u = q.popleft()
        for v in adj[u]:
            ranks[v] = max(ranks[v], ranks[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)

    # Apply explicit rank/column/layer overrides if provided
    for nid in node_ids:
        nd = node_map[nid]
        for k in ("rank", "column", "layer"):
            if k in nd and nd[k] is not None:
                try:
                    ranks[nid] = int(nd[k])
                except (ValueError, TypeError):
                    pass
    return ranks


def _layout_schematic_panel(
    panel: Dict[str, Any],
    origin_x: float,
    origin_y: float,
) -> Dict[str, Any]:
    """Compute clean, zero-overlap node and zone coordinates for a schematic panel."""
    nodes = panel.get("nodes", [])
    edges = panel.get("edges", [])
    zones = panel.get("zones", [])
    layout_dir = str(panel.get("layout") or "left_to_right").lower()
    is_vertical = layout_dir in ("top_to_bottom", "vertical", "tb", "bio_compartment", "compartment_vertical")

    node_map = {n["id"]: n for n in nodes}
    measured = {n["id"]: _measure_node_box(n) for n in nodes}

    # Check if all nodes already have explicit x & y
    all_explicit = bool(nodes) and all("x" in n and "y" in n and n["x"] is not None and n["y"] is not None for n in nodes)

    node_boxes: Dict[str, Dict[str, float]] = {}
    zone_boxes: Dict[str, Dict[str, Any]] = {}

    pad_panel_x = 30.0
    pad_panel_y = 28.0
    gap_x = 100.0
    gap_y = 54.0
    zone_pad_x = 28.0
    zone_pad_top = 44.0
    zone_pad_bot = 36.0
    zone_gap = 40.0

    if all_explicit:
        min_x = min(float(n["x"]) for n in nodes)
        min_y = min(float(n["y"]) for n in nodes)
        shift_x = origin_x + pad_panel_x - min_x
        shift_y = origin_y + pad_panel_y - min_y
        for n in nodes:
            m = measured[n["id"]]
            node_boxes[n["id"]] = {
                "x": round(float(n["x"]) + shift_x, 1),
                "y": round(float(n["y"]) + shift_y, 1),
                "w": m["w"],
                "h": m["h"],
            }
    elif zones:
        # Zone-band layout: prevents any sibling zone overlap while preserving internal DAG order!
        zone_order = [z["id"] for z in zones]
        zone_lookup = {z["id"]: z for z in zones}
        leaf_zones = [z["id"] for z in zones if not any(oz.get("parent_zone") == z["id"] for oz in zones)]
        grouped: Dict[str, List[str]] = defaultdict(list)
        unassigned: List[str] = []
        for n in nodes:
            zid = n.get("zone_id")
            if zid and zid in zone_lookup:
                grouped[zid].append(n["id"])
            else:
                unassigned.append(n["id"])

        ordered_bands: List[Tuple[Optional[str], List[str]]] = []
        for zid in leaf_zones:
            if grouped.get(zid):
                ordered_bands.append((zid, grouped[zid]))
        # Also include any parent zone that directly holds nodes
        for zid in zone_order:
            if zid not in leaf_zones and grouped.get(zid):
                ordered_bands.append((zid, grouped[zid]))
        if unassigned:
            ordered_bands.append((None, unassigned))

        if not is_vertical:
            # Left-to-right zone bands
            cursor_x = origin_x + pad_panel_x
            band_heights: List[Tuple[Optional[str], List[str], Dict[str, Tuple[float, float]], float, float]] = []
            max_band_h = 0.0

            for zid, nids in ordered_bands:
                local_ranks = _assign_dag_ranks(nids, edges, node_map)
                cols: Dict[int, List[str]] = defaultdict(list)
                for nid in nids:
                    cols[local_ranks[nid]].append(nid)
                col_keys = sorted(cols.keys())
                # Compute internal local coords within band
                local_x = zone_pad_x if zid else 0.0
                col_pos: Dict[str, Tuple[float, float]] = {}
                col_heights: Dict[int, float] = {}
                for ck in col_keys:
                    col_heights[ck] = sum(measured[nid]["h"] for nid in cols[ck]) + gap_y * max(0, len(cols[ck]) - 1)
                inner_max_h = max(col_heights.values()) if col_heights else 60.0
                top_off = zone_pad_top if zid else 0.0
                for ck in col_keys:
                    col_w = max(measured[nid]["w"] for nid in cols[ck])
                    start_y = top_off + (inner_max_h - col_heights[ck]) / 2.0
                    cy = start_y
                    for nid in cols[ck]:
                        mw = measured[nid]["w"]
                        mh = measured[nid]["h"]
                        col_pos[nid] = (local_x + (col_w - mw) / 2.0, cy)
                        cy += mh + gap_y
                    local_x += col_w + gap_x
                band_w = local_x - gap_x + (zone_pad_x if zid else 0.0)
                if zid:
                    z_title_w = estimate_text_width(zone_lookup[zid]["label"], 11.5, bold=True) + 34.0
                    band_w = max(band_w, z_title_w)
                band_h = top_off + inner_max_h + (zone_pad_bot if zid else 0.0)
                max_band_h = max(max_band_h, band_h)
                band_heights.append((zid, nids, col_pos, band_w, band_h))

            for zid, nids, col_pos, band_w, band_h in band_heights:
                y_shift = origin_y + pad_panel_y + (max_band_h - band_h) / 2.0
                for nid in nids:
                    lx, ly = col_pos[nid]
                    node_boxes[nid] = {
                        "x": round(cursor_x + lx, 1),
                        "y": round(y_shift + ly, 1),
                        "w": measured[nid]["w"],
                        "h": measured[nid]["h"],
                    }
                if zid:
                    zone_boxes[zid] = {
                        "x": round(cursor_x, 1),
                        "y": round(origin_y + pad_panel_y, 1),
                        "w": round(band_w, 1),
                        "h": round(max_band_h, 1),
                        "zone": zone_lookup[zid],
                    }
                cursor_x += band_w + zone_gap
        else:
            # Top-to-bottom compartment bands (ideal for bio pathways: Extracellular -> Membrane -> Cytoplasm -> Nucleus!)
            cursor_y = origin_y + pad_panel_y
            band_widths: List[Tuple[Optional[str], List[str], Dict[str, Tuple[float, float]], float, float]] = []
            max_band_w = 0.0

            for zid, nids in ordered_bands:
                local_ranks = _assign_dag_ranks(nids, edges, node_map)
                rows: Dict[int, List[str]] = defaultdict(list)
                for nid in nids:
                    rows[local_ranks[nid]].append(nid)
                row_keys = sorted(rows.keys())
                local_y = zone_pad_top if zid else 0.0
                row_pos: Dict[str, Tuple[float, float]] = {}
                row_widths: Dict[int, float] = {}
                for rk in row_keys:
                    row_widths[rk] = sum(measured[nid]["w"] for nid in rows[rk]) + gap_x * max(0, len(rows[rk]) - 1)
                inner_max_w = max(row_widths.values()) if row_widths else 140.0
                if zid:
                    z_title_w = estimate_text_width(zone_lookup[zid]["label"], 11.5, bold=True) + 28.0
                    inner_max_w = max(inner_max_w, z_title_w)
                side_off = zone_pad_x if zid else 0.0
                for rk in row_keys:
                    row_h = max(measured[nid]["h"] for nid in rows[rk])
                    start_x = side_off + (inner_max_w - row_widths[rk]) / 2.0
                    cx = start_x
                    for nid in rows[rk]:
                        mw = measured[nid]["w"]
                        mh = measured[nid]["h"]
                        row_pos[nid] = (cx, local_y + (row_h - mh) / 2.0)
                        cx += mw + gap_x
                    local_y += row_h + gap_y
                band_w = inner_max_w + 2 * side_off
                band_h = local_y - gap_y + (zone_pad_bot if zid else 0.0)
                max_band_w = max(max_band_w, band_w)
                band_widths.append((zid, nids, row_pos, band_w, band_h))

            for zid, nids, row_pos, band_w, band_h in band_widths:
                x_shift = origin_x + pad_panel_x + (max_band_w - band_w) / 2.0
                for nid in nids:
                    lx, ly = row_pos[nid]
                    node_boxes[nid] = {
                        "x": round(x_shift + lx, 1),
                        "y": round(cursor_y + ly, 1),
                        "w": measured[nid]["w"],
                        "h": measured[nid]["h"],
                    }
                if zid:
                    zone_boxes[zid] = {
                        "x": round(origin_x + pad_panel_x, 1),
                        "y": round(cursor_y, 1),
                        "w": round(max_band_w, 1),
                        "h": round(band_h, 1),
                        "zone": zone_lookup[zid],
                    }
                cursor_y += band_h + zone_gap
    else:
        # Pure DAG layout without zones
        nids = [n["id"] for n in nodes]
        ranks = _assign_dag_ranks(nids, edges, node_map)
        layers: Dict[int, List[str]] = defaultdict(list)
        for nid in nids:
            layers[ranks[nid]].append(nid)
        layer_keys = sorted(layers.keys())

        if not is_vertical:
            col_heights = {
                lk: sum(measured[nid]["h"] for nid in layers[lk]) + gap_y * max(0, len(layers[lk]) - 1)
                for lk in layer_keys
            }
            max_h = max(col_heights.values()) if col_heights else 80.0
            cx = origin_x + pad_panel_x
            for lk in layer_keys:
                col_w = max(measured[nid]["w"] for nid in layers[lk])
                cy = origin_y + pad_panel_y + (max_h - col_heights[lk]) / 2.0
                for nid in layers[lk]:
                    mw, mh = measured[nid]["w"], measured[nid]["h"]
                    node_boxes[nid] = {"x": round(cx + (col_w - mw) / 2.0, 1), "y": round(cy, 1), "w": mw, "h": mh}
                    cy += mh + gap_y
                cx += col_w + gap_x
        else:
            row_widths = {
                lk: sum(measured[nid]["w"] for nid in layers[lk]) + gap_x * max(0, len(layers[lk]) - 1)
                for lk in layer_keys
            }
            max_w = max(row_widths.values()) if row_widths else 160.0
            cy = origin_y + pad_panel_y
            for lk in layer_keys:
                row_h = max(measured[nid]["h"] for nid in layers[lk])
                cx = origin_x + pad_panel_x + (max_w - row_widths[lk]) / 2.0
                for nid in layers[lk]:
                    mw, mh = measured[nid]["w"], measured[nid]["h"]
                    node_boxes[nid] = {"x": round(cx, 1), "y": round(cy + (row_h - mh) / 2.0, 1), "w": mw, "h": mh}
                    cx += mw + gap_x
                cy += row_h + gap_y

    # Compute zone bounding boxes for explicit layouts or nested parent zones
    if zones:
        zone_lookup = {z["id"]: z for z in zones}
        for z in zones:
            zid = z["id"]
            if zid in zone_boxes:
                continue
            member_boxes = [node_boxes[n["id"]] for n in nodes if n.get("zone_id") == zid and n["id"] in node_boxes]
            if member_boxes:
                x0 = min(b["x"] for b in member_boxes) - zone_pad_x
                y0 = min(b["y"] for b in member_boxes) - zone_pad_top
                x1 = max(b["x"] + b["w"] for b in member_boxes) + zone_pad_x
                y1 = max(b["y"] + b["h"] for b in member_boxes) + zone_pad_bot
                zone_boxes[zid] = {"x": round(x0, 1), "y": round(y0, 1), "w": round(x1 - x0, 1), "h": round(y1 - y0, 1), "zone": z}
        # Nested parent zones wrap child zones
        for z in zones:
            zid = z["id"]
            child_zbs = [zone_boxes[oz["id"]] for oz in zones if oz.get("parent_zone") == zid and oz["id"] in zone_boxes]
            if child_zbs:
                x0 = min(b["x"] for b in child_zbs) - 18.0
                y0 = min(b["y"] for b in child_zbs) - 34.0
                x1 = max(b["x"] + b["w"] for b in child_zbs) + 18.0
                y1 = max(b["y"] + b["h"] for b in child_zbs) + 18.0
                zone_boxes[zid] = {"x": round(x0, 1), "y": round(y0, 1), "w": round(x1 - x0, 1), "h": round(y1 - y0, 1), "zone": z, "is_parent": True}

    # Check if feedback edges need extra outer lane clearance (above/below for horizontal, right for vertical)
    has_feedback = any(
        e.get("feedback") or e.get("relation_type") in ("feedback", "indirect_inhibition")
        for e in edges
    )
    extra_fb_y = 52.0 if (has_feedback and not is_vertical) else 14.0
    extra_fb_top = 34.0 if (has_feedback and not is_vertical) else 0.0
    extra_fb_right = 68.0 if (has_feedback and is_vertical) else 0.0

    # Shift everything right/down if nested parent zones or top feedback need headroom
    all_rects = list(node_boxes.values()) + list(zone_boxes.values())
    if all_rects:
        min_rx = min(r["x"] for r in all_rects)
        min_ry = min(r["y"] for r in all_rects)
        dx_fix = max(0.0, (origin_x + pad_panel_x) - min_rx)
        dy_fix = max(0.0, (origin_y + pad_panel_y + extra_fb_top) - min_ry)
        if dx_fix > 0 or dy_fix > 0:
            for b in node_boxes.values():
                b["x"] = round(b["x"] + dx_fix, 1)
                b["y"] = round(b["y"] + dy_fix, 1)
            for zb in zone_boxes.values():
                zb["x"] = round(zb["x"] + dx_fix, 1)
                zb["y"] = round(zb["y"] + dy_fix, 1)
        max_rx = max(r["x"] + r["w"] for r in all_rects)
        max_ry = max(r["y"] + r["h"] for r in all_rects)
        content_w = max_rx - origin_x + pad_panel_x + extra_fb_right
        content_h = max_ry - origin_y + pad_panel_y + extra_fb_y
    else:
        content_w = 420.0
        content_h = 220.0

    return {
        "node_boxes": node_boxes,
        "zone_boxes": zone_boxes,
        "measured": measured,
        "width": round(content_w, 1),
        "height": round(content_h, 1),
        "is_vertical": is_vertical,
    }


# ---------------------------------------------------------------------------
# Obstacle-Aware Edge Routing & Anti-Collision Label Placement
# ---------------------------------------------------------------------------

def _seg_intersects_rect(x1: float, y1: float, x2: float, y2: float, r: Dict[str, float], margin: float = 4.0) -> bool:
    rx0, ry0 = r["x"] - margin, r["y"] - margin
    rx1, ry1 = r["x"] + r["w"] + margin, r["y"] + r["h"] + margin
    if max(x1, x2) < rx0 or min(x1, x2) > rx1 or max(y1, y2) < ry0 or min(y1, y2) > ry1:
        return False
    # Sample 12 points along segment (fast, exact enough for axis/diagonal routing)
    for k in range(1, 12):
        t = k / 12.0
        px = x1 + (x2 - x1) * t
        py = y1 + (y2 - y1) * t
        if rx0 <= px <= rx1 and ry0 <= py <= ry1:
            return True
    return False


def _rect_overlaps(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float], pad: float = 2.0) -> bool:
    return not (a[2] + pad <= b[0] or a[0] >= b[2] + pad or a[3] + pad <= b[1] or a[1] >= b[3] + pad)


def _sample_line(x0: float, y0: float, x1: float, y1: float, steps: int = 16) -> List[Tuple[float, float]]:
    return [(x0 + (x1 - x0) * (k / steps), y0 + (y1 - y0) * (k / steps)) for k in range(steps + 1)]


def _sample_quad(x0: float, y0: float, cx: float, cy: float, x1: float, y1: float, steps: int = 18) -> List[Tuple[float, float]]:
    pts = []
    for k in range(steps + 1):
        t = k / steps
        mt = 1.0 - t
        pts.append((mt * mt * x0 + 2 * mt * t * cx + t * t * x1, mt * mt * y0 + 2 * mt * t * cy + t * t * y1))
    return pts


def _sample_cubic(
    x0: float, y0: float, c1x: float, c1y: float, c2x: float, c2y: float, x1: float, y1: float, steps: int = 20
) -> List[Tuple[float, float]]:
    pts = []
    for k in range(steps + 1):
        t = k / steps
        mt = 1.0 - t
        pts.append((
            mt ** 3 * x0 + 3 * mt ** 2 * t * c1x + 3 * mt * t ** 2 * c2x + t ** 3 * x1,
            mt ** 3 * y0 + 3 * mt ** 2 * t * c1y + 3 * mt * t ** 2 * c2y + t ** 3 * y1,
        ))
    return pts


def _point_in_box(px: float, py: float, box: Tuple[float, float, float, float], pad: float = 4.0) -> bool:
    return (box[0] - pad) <= px <= (box[2] + pad) and (box[1] - pad) <= py <= (box[3] + pad)


def _route_and_draw_edges(
    layer_conn: ET.Element,
    edges: List[Dict[str, Any]],
    node_boxes: Dict[str, Dict[str, float]],
    palette: Dict[str, Any],
    is_vertical: bool,
    panel_bounds: Tuple[float, float, float, float],
    font_family: str,
    zone_boxes: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Route all edges with crossing-free ports, obstacle avoidance, explicit endpoints, and path-aware label repulsion."""
    valid_edges = [
        e for e in edges
        if e.get("source") in node_boxes and e.get("target") in node_boxes and e.get("source") != e.get("target")
    ]
    if not valid_edges:
        return []

    zone_boxes = zone_boxes or {}
    all_hull_boxes = list(node_boxes.values()) + [
        {"x": zb["x"], "y": zb["y"], "w": zb["w"], "h": zb["h"]} for zb in zone_boxes.values()
    ]
    hull_min_x = min(b["x"] for b in all_hull_boxes)
    hull_min_y = min(b["y"] for b in all_hull_boxes)
    hull_max_y = max(b["y"] + b["h"] for b in all_hull_boxes)
    hull_max_x = max(b["x"] + b["w"] for b in all_hull_boxes)

    # Step 1: Determine attach sides and obstacle-aware port ordering (eliminates port X-crossings!)
    edge_sides: List[Tuple[Dict[str, Any], str, str, bool]] = []
    out_ports: Dict[Tuple[str, str], List[Tuple[int, float]]] = defaultdict(list)
    in_ports: Dict[Tuple[str, str], List[Tuple[int, float]]] = defaultdict(list)

    for idx, e in enumerate(valid_edges):
        sb = node_boxes[e["source"]]
        tb = node_boxes[e["target"]]
        scx, scy = sb["x"] + sb["w"] / 2.0, sb["y"] + sb["h"] / 2.0
        tcx, tcy = tb["x"] + tb["w"] / 2.0, tb["y"] + tb["h"] / 2.0
        dx, dy = tcx - scx, tcy - scy

        is_fb = bool(e.get("feedback"))
        if not is_fb:
            if not is_vertical and dx < -20.0 and abs(dy) < max(sb["h"], tb["h"]) * 1.4:
                is_fb = True
            elif is_vertical and dy < -20.0 and abs(dx) < max(sb["w"], tb["w"]) * 1.4:
                is_fb = True

        if is_fb:
            if not is_vertical:
                hull_mid_y = (hull_min_y + hull_max_y) / 2.0
                s_side, t_side = ("N", "N") if tcy < hull_mid_y else ("S", "S")
            else:
                s_side, t_side = "E", "E"
        else:
            if is_vertical and abs(dy) > 36.0:
                s_side, t_side = ("S", "N") if dy >= 0 else ("N", "S")
            elif abs(dx) >= abs(dy) * 0.95:
                s_side, t_side = ("E", "W") if dx >= 0 else ("W", "E")
            else:
                s_side, t_side = ("S", "N") if dy >= 0 else ("N", "S")

        # Preview intermediate obstacles (nodes + zone header pills) to align port sort order with actual detour side!
        eff_tx, eff_ty = tcx, tcy
        eff_sx, eff_sy = scx, scy
        header_rects_obs = [
            zb["header_rect"] for zb in zone_boxes.values()
            if isinstance(zb.get("header_rect"), dict)
        ]
        if not is_fb:
            obs = [b for nid, b in node_boxes.items() if nid not in (e["source"], e["target"])] + header_rects_obs
            obs_hit = [ob for ob in obs if _seg_intersects_rect(scx, scy, tcx, tcy, ob, margin=5.0)]
            if obs_hit:
                if is_vertical:
                    left_x = min(ob["x"] for ob in obs_hit) - 24.0
                    right_x = max(ob["x"] + ob["w"] for ob in obs_hit) + 24.0
                    detour_x = right_x if abs(right_x - (scx + tcx) / 2.0) <= abs(left_x - (scx + tcx) / 2.0) else left_x
                    eff_tx = detour_x
                    eff_sx = detour_x
                else:
                    top_y = min(ob["y"] for ob in obs_hit) - 22.0
                    bot_y = max(ob["y"] + ob["h"] for ob in obs_hit) + 22.0
                    detour_y = top_y if abs(top_y - (scy + tcy) / 2.0) <= abs(bot_y - (scy + tcy) / 2.0) else bot_y
                    eff_ty = detour_y
                    eff_sy = detour_y

        edge_sides.append((e, s_side, t_side, is_fb))
        sort_key_s = eff_ty if s_side in ("E", "W") else eff_tx
        sort_key_t = eff_sy if t_side in ("E", "W") else eff_sx
        out_ports[(e["source"], s_side)].append((idx, sort_key_s))
        in_ports[(e["target"], t_side)].append((idx, sort_key_t))

    # Assign evenly distributed port offsets
    port_coords: Dict[Tuple[int, str], Tuple[float, float]] = {}
    for (nid, side), items in out_ports.items():
        b = node_boxes[nid]
        items.sort(key=lambda it: it[1])
        k = len(items)
        for rank, (eidx, _) in enumerate(items):
            frac = 0.5 if k == 1 else (0.24 + 0.52 * rank / (k - 1))
            if side == "E":
                pt = (b["x"] + b["w"], b["y"] + b["h"] * frac)
            elif side == "W":
                pt = (b["x"], b["y"] + b["h"] * frac)
            elif side == "S":
                pt = (b["x"] + b["w"] * frac, b["y"] + b["h"])
            else:
                pt = (b["x"] + b["w"] * frac, b["y"])
            port_coords[(eidx, "start")] = pt

    for (nid, side), items in in_ports.items():
        b = node_boxes[nid]
        items.sort(key=lambda it: it[1])
        k = len(items)
        for rank, (eidx, _) in enumerate(items):
            frac = 0.5 if k == 1 else (0.24 + 0.52 * rank / (k - 1))
            if side == "E":
                pt = (b["x"] + b["w"], b["y"] + b["h"] * frac)
            elif side == "W":
                pt = (b["x"], b["y"] + b["h"] * frac)
            elif side == "S":
                pt = (b["x"] + b["w"] * frac, b["y"] + b["h"])
            else:
                # If node carries top-right PTM badges, shift N-side arrival ports cleanly left of the badge span
                if node_boxes[nid].get("has_ptm"):
                    ptm_w = float(node_boxes[nid].get("ptm_span_w", 64.0))
                    safe_right = max(0.26, min(0.54, (b["w"] - ptm_w - 14.0) / max(1.0, b["w"])))
                    safe_left = max(0.12, min(0.18, safe_right - 0.12))
                    frac_n = min(0.32, safe_right) if k == 1 else (safe_left + (safe_right - safe_left) * rank / (k - 1))
                else:
                    frac_n = frac
                pt = (b["x"] + b["w"] * frac_n, b["y"])
            port_coords[(eidx, "end")] = pt

    placed_label_boxes: List[Tuple[float, float, float, float]] = []
    node_rects = [(b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]) for b in node_boxes.values()]
    header_safe_obs: List[Dict[str, float]] = []
    # Protect zone title pill boxes from BOTH edge paths AND edge labels!
    for zb in zone_boxes.values():
        hr = zb.get("header_rect")
        if isinstance(hr, dict):
            header_safe_obs.append(hr)
            node_rects.append((hr["x"], hr["y"], hr["x"] + hr["w"], hr["y"] + hr["h"]))
        else:
            z_lbl = str(zb.get("zone", {}).get("label", ""))
            pw_z = min(zb["w"] - 16.0, estimate_text_width(z_lbl, 10.8, bold=True) + 20.0)
            fallback_hr = {"x": zb["x"] + 10.0, "y": zb["y"] + 8.0, "w": pw_z, "h": 22.0}
            header_safe_obs.append(fallback_hr)
            node_rects.append((fallback_hr["x"], fallback_hr["y"], fallback_hr["x"] + fallback_hr["w"], fallback_hr["y"] + fallback_hr["h"]))

    routed_records: List[Dict[str, Any]] = []
    edge_groups: List[ET.Element] = []
    edge_samples: List[List[Tuple[float, float]]] = []
    pending_labels: List[Optional[Dict[str, Any]]] = []
    fb_lane_top = 0
    fb_lane_bot = 0
    fb_lane_right = 0

    # PASS 1: Route & draw all edge paths + explicit vector endpoints and sample geometry
    for idx, (e, s_side, t_side, is_fb) in enumerate(edge_sides):
        sx, sy = port_coords[(idx, "start")]
        ex, ey = port_coords[(idx, "end")]
        rel = canonical_relation_type(e.get("relation_type", "flow"))
        color = str(e.get("color") or palette["relations"].get(rel, palette["ink"]))
        dashed = _is_dashed_relation(rel) or bool(e.get("dashed", False))
        stroke_w = float(e.get("stroke_width") or 2.0)
        trim_end = _endpoint_trim(rel)
        trim_start = _endpoint_trim(rel) if rel in ("bidirectional", "binding") else 0.0

        obstacles = [
            b for nid, b in node_boxes.items()
            if nid not in (e["source"], e["target"])
        ] + header_safe_obs

        path_d = ""
        start_ux, start_uy = 1.0, 0.0
        end_ux, end_uy = 1.0, 0.0
        mid_x, mid_y = (sx + ex) / 2.0, (sy + ey) / 2.0
        pts_sampled: List[Tuple[float, float]] = []

        if is_fb:
            if not is_vertical:
                if s_side == "S":
                    fb_lane_bot += 1
                    bus_y = hull_max_y + 22.0 + (fb_lane_bot - 1) * 24.0
                    end_ux, end_uy = 0.0, -1.0
                    start_ux, start_uy = 0.0, 1.0
                    ey_trim = ey + trim_end
                    sy_trim = sy + trim_start
                    r = 12.0
                    dir_x = 1.0 if ex > sx else -1.0
                    path_d = (
                        f"M {_fmt(sx)} {_fmt(sy_trim)} "
                        f"L {_fmt(sx)} {_fmt(bus_y - r)} "
                        f"Q {_fmt(sx)} {_fmt(bus_y)} {_fmt(sx + dir_x * r)} {_fmt(bus_y)} "
                        f"L {_fmt(ex - dir_x * r)} {_fmt(bus_y)} "
                        f"Q {_fmt(ex)} {_fmt(bus_y)} {_fmt(ex)} {_fmt(bus_y - r)} "
                        f"L {_fmt(ex)} {_fmt(ey_trim)}"
                    )
                    mid_x, mid_y = (sx + ex) / 2.0, bus_y
                    pts_sampled = (
                        _sample_line(sx, sy_trim, sx, bus_y, 6)
                        + _sample_line(sx, bus_y, ex, bus_y, 12)
                        + _sample_line(ex, bus_y, ex, ey_trim, 6)
                    )
                else:
                    fb_lane_top += 1
                    bus_y = hull_min_y - 22.0 - (fb_lane_top - 1) * 24.0
                    hits_hdr_top = any(
                        _seg_intersects_rect(sx, sy, sx, bus_y, hr, margin=2.0)
                        or _seg_intersects_rect(ex, bus_y, ex, ey, hr, margin=2.0)
                        for hr in header_safe_obs
                    )
                    sb_f = node_boxes[e["source"]]
                    tb_f = node_boxes[e["target"]]
                    other_nodes_f = [b for nid, b in node_boxes.items() if nid not in (e["source"], e["target"])]
                    sx_e, sy_e = sb_f["x"] + sb_f["w"], sb_f["y"] + sb_f["h"] * 0.5
                    ex_w, ey_w = tb_f["x"], tb_f["y"] + tb_f["h"] * 0.5
                    rx_out = hull_max_x + 18.0 + (fb_lane_top - 1) * 18.0
                    lx_out = max(panel_bounds[0] + 10.0, hull_min_x - 18.0 - (fb_lane_top - 1) * 18.0)
                    can_outer_wrap = (
                        hits_hdr_top
                        and sb_f["x"] > tb_f["x"]
                        and not any(_seg_intersects_rect(sx_e, sy_e, rx_out, sy_e, ob, margin=2.0) for ob in other_nodes_f)
                        and not any(_seg_intersects_rect(lx_out, ey_w, ex_w, ey_w, ob, margin=2.0) for ob in other_nodes_f)
                    )
                    if can_outer_wrap:
                        sx, sy = sx_e, sy_e
                        ex, ey = ex_w, ey_w
                        end_ux, end_uy = 1.0, 0.0
                        start_ux, start_uy = 1.0, 0.0
                        ex_trim = ex - trim_end
                        sx_trim = sx + trim_start
                        r = 10.0
                        path_d = (
                            f"M {_fmt(sx_trim)} {_fmt(sy)} "
                            f"L {_fmt(rx_out - r)} {_fmt(sy)} "
                            f"Q {_fmt(rx_out)} {_fmt(sy)} {_fmt(rx_out)} {_fmt(sy - r)} "
                            f"L {_fmt(rx_out)} {_fmt(bus_y + r)} "
                            f"Q {_fmt(rx_out)} {_fmt(bus_y)} {_fmt(rx_out - r)} {_fmt(bus_y)} "
                            f"L {_fmt(lx_out + r)} {_fmt(bus_y)} "
                            f"Q {_fmt(lx_out)} {_fmt(bus_y)} {_fmt(lx_out)} {_fmt(bus_y + r)} "
                            f"L {_fmt(lx_out)} {_fmt(ey - r)} "
                            f"Q {_fmt(lx_out)} {_fmt(ey)} {_fmt(lx_out + r)} {_fmt(ey)} "
                            f"L {_fmt(ex_trim)} {_fmt(ey)}"
                        )
                        mid_x, mid_y = (lx_out + rx_out) / 2.0, bus_y
                        pts_sampled = (
                            _sample_line(sx_trim, sy, rx_out, sy, 5)
                            + _sample_line(rx_out, sy, rx_out, bus_y, 8)
                            + _sample_line(rx_out, bus_y, lx_out, bus_y, 14)
                            + _sample_line(lx_out, bus_y, lx_out, ey, 8)
                            + _sample_line(lx_out, ey, ex_trim, ey, 5)
                        )
                    else:
                        end_ux, end_uy = 0.0, 1.0
                        start_ux, start_uy = 0.0, -1.0
                        ey_trim = ey - trim_end
                        sy_trim = sy - trim_start
                        r = 12.0
                        dir_x = 1.0 if ex > sx else -1.0
                        path_d = (
                            f"M {_fmt(sx)} {_fmt(sy_trim)} "
                            f"L {_fmt(sx)} {_fmt(bus_y + r)} "
                            f"Q {_fmt(sx)} {_fmt(bus_y)} {_fmt(sx + dir_x * r)} {_fmt(bus_y)} "
                            f"L {_fmt(ex - dir_x * r)} {_fmt(bus_y)} "
                            f"Q {_fmt(ex)} {_fmt(bus_y)} {_fmt(ex)} {_fmt(bus_y + r)} "
                            f"L {_fmt(ex)} {_fmt(ey_trim)}"
                        )
                        mid_x, mid_y = (sx + ex) / 2.0, bus_y
                        pts_sampled = (
                            _sample_line(sx, sy_trim, sx, bus_y, 6)
                            + _sample_line(sx, bus_y, ex, bus_y, 12)
                            + _sample_line(ex, bus_y, ex, ey_trim, 6)
                        )
            else:
                fb_lane_right += 1
                bus_x = hull_max_x + 22.0 + (fb_lane_right - 1) * 26.0
                end_ux, end_uy = -1.0, 0.0
                start_ux, start_uy = 1.0, 0.0
                ex_trim = ex + trim_end
                sx_trim = sx + trim_start
                r = 12.0
                dir_y = 1.0 if ey > sy else -1.0
                path_d = (
                    f"M {_fmt(sx_trim)} {_fmt(sy)} "
                    f"L {_fmt(bus_x - r)} {_fmt(sy)} "
                    f"Q {_fmt(bus_x)} {_fmt(sy)} {_fmt(bus_x)} {_fmt(sy + dir_y * r)} "
                    f"L {_fmt(bus_x)} {_fmt(ey - dir_y * r)} "
                    f"Q {_fmt(bus_x)} {_fmt(ey)} {_fmt(bus_x - r)} {_fmt(ey)} "
                    f"L {_fmt(ex_trim)} {_fmt(ey)}"
                )
                mid_x, mid_y = bus_x, (sy + ey) / 2.0
                pts_sampled = (
                    _sample_line(sx_trim, sy, bus_x, sy, 6)
                    + _sample_line(bus_x, sy, bus_x, ey, 12)
                    + _sample_line(bus_x, ey, ex_trim, ey, 6)
                )
        else:
            blocked = any(_seg_intersects_rect(sx, sy, ex, ey, ob) for ob in obstacles)
            if not blocked:
                if s_side in ("E", "W") and t_side in ("E", "W"):
                    sign = 1.0 if ex >= sx else -1.0
                    start_ux, start_uy = sign, 0.0
                    end_ux, end_uy = sign, 0.0
                    sx_t = sx + start_ux * trim_start
                    ex_t = ex - end_ux * trim_end
                    if abs(ey - sy) < 4.0:
                        path_d = f"M {_fmt(sx_t)} {_fmt(sy)} L {_fmt(ex_t)} {_fmt(ey)}"
                        pts_sampled = _sample_line(sx_t, sy, ex_t, ey)
                    else:
                        c_dx = max(24.0, abs(ex_t - sx_t) * 0.45)
                        path_d = (
                            f"M {_fmt(sx_t)} {_fmt(sy)} "
                            f"C {_fmt(sx_t + sign * c_dx)} {_fmt(sy)}, "
                            f"{_fmt(ex_t - sign * c_dx)} {_fmt(ey)}, "
                            f"{_fmt(ex_t)} {_fmt(ey)}"
                        )
                        pts_sampled = _sample_cubic(sx_t, sy, sx_t + sign * c_dx, sy, ex_t - sign * c_dx, ey, ex_t, ey)
                    mid_x, mid_y = pts_sampled[len(pts_sampled) // 2]
                elif s_side in ("N", "S") and t_side in ("N", "S"):
                    sign = 1.0 if ey >= sy else -1.0
                    start_ux, start_uy = 0.0, sign
                    end_ux, end_uy = 0.0, sign
                    sy_t = sy + start_uy * trim_start
                    ey_t = ey - end_uy * trim_end
                    if abs(ex - sx) < 4.0:
                        path_d = f"M {_fmt(sx)} {_fmt(sy_t)} L {_fmt(ex)} {_fmt(ey_t)}"
                        pts_sampled = _sample_line(sx, sy_t, ex, ey_t)
                    else:
                        c_dy = max(22.0, abs(ey_t - sy_t) * 0.45)
                        path_d = (
                            f"M {_fmt(sx)} {_fmt(sy_t)} "
                            f"C {_fmt(sx)} {_fmt(sy_t + sign * c_dy)}, "
                            f"{_fmt(ex)} {_fmt(ey_t - sign * c_dy)}, "
                            f"{_fmt(ex)} {_fmt(ey_t)}"
                        )
                        pts_sampled = _sample_cubic(sx, sy_t, sx, sy_t + sign * c_dy, ex, ey_t - sign * c_dy, ex, ey_t)
                    mid_x, mid_y = pts_sampled[len(pts_sampled) // 2]
                else:
                    dx_raw, dy_raw = ex - sx, ey - sy
                    dist = math.hypot(dx_raw, dy_raw) or 1.0
                    if t_side == "W":
                        end_ux, end_uy = 1.0, 0.0
                    elif t_side == "E":
                        end_ux, end_uy = -1.0, 0.0
                    elif t_side == "N":
                        end_ux, end_uy = 0.0, 1.0
                    else:
                        end_ux, end_uy = 0.0, -1.0
                    start_ux, start_uy = dx_raw / dist, dy_raw / dist
                    ex_t = ex - end_ux * trim_end
                    ey_t = ey - end_uy * trim_end
                    sx_t = sx + start_ux * trim_start
                    sy_t = sy + start_uy * trim_start
                    ctrl_x = ex_t if s_side in ("E", "W") else sx_t
                    ctrl_y = sy_t if s_side in ("E", "W") else ey_t
                    path_d = f"M {_fmt(sx_t)} {_fmt(sy_t)} Q {_fmt(ctrl_x)} {_fmt(ctrl_y)} {_fmt(ex_t)} {_fmt(ey_t)}"
                    pts_sampled = _sample_quad(sx_t, sy_t, ctrl_x, ctrl_y, ex_t, ey_t)
                    mid_x, mid_y = pts_sampled[len(pts_sampled) // 2]
            else:
                if not is_vertical:
                    obs_hit = [ob for ob in obstacles if _seg_intersects_rect(sx, sy, ex, ey, ob)]
                    top_y = min(ob["y"] for ob in obs_hit) - 22.0
                    bot_y = max(ob["y"] + ob["h"] for ob in obs_hit) + 22.0
                    detour_y = top_y if abs(top_y - (sy + ey) / 2.0) <= abs(bot_y - (sy + ey) / 2.0) else bot_y
                    sign = 1.0 if ex >= sx else -1.0
                    start_ux, start_uy = sign, 0.0
                    end_ux, end_uy = sign, 0.0
                    sx_t = sx + start_ux * trim_start
                    ex_t = ex - end_ux * trim_end
                    c1x, c1y = sx_t + sign * 28.0, detour_y
                    c2x, c2y = ex_t - sign * 28.0, detour_y
                    path_d = f"M {_fmt(sx_t)} {_fmt(sy)} C {_fmt(c1x)} {_fmt(c1y)}, {_fmt(c2x)} {_fmt(c2y)}, {_fmt(ex_t)} {_fmt(ey)}"
                    pts_sampled = _sample_cubic(sx_t, sy, c1x, c1y, c2x, c2y, ex_t, ey)
                    mid_x, mid_y = pts_sampled[len(pts_sampled) // 2]
                else:
                    obs_hit = [ob for ob in obstacles if _seg_intersects_rect(sx, sy, ex, ey, ob)]
                    left_x = min(ob["x"] for ob in obs_hit) - 24.0
                    right_x = max(ob["x"] + ob["w"] for ob in obs_hit) + 24.0
                    detour_x = right_x if abs(right_x - (sx + ex) / 2.0) <= abs(left_x - (sx + ex) / 2.0) else left_x
                    sign = 1.0 if ey >= sy else -1.0
                    start_ux, start_uy = 0.0, sign
                    end_ux, end_uy = 0.0, sign
                    sy_t = sy + start_uy * trim_start
                    ey_t = ey - end_uy * trim_end
                    c1x, c1y = detour_x, sy_t + sign * 26.0
                    c2x, c2y = detour_x, ey_t - sign * 26.0
                    path_d = f"M {_fmt(sx)} {_fmt(sy_t)} C {_fmt(c1x)} {_fmt(c1y)}, {_fmt(c2x)} {_fmt(c2y)}, {_fmt(ex)} {_fmt(ey_t)}"
                    pts_sampled = _sample_cubic(sx, sy_t, c1x, c1y, c2x, c2y, ex, ey_t)
                    mid_x, mid_y = pts_sampled[len(pts_sampled) // 2]

        eg = _add_el(layer_conn, "g", {
            "id": f"edge-{e['id']}",
            "data-edge-id": e["id"],
            "data-from": e["source"],
            "data-to": e["target"],
            "data-relation-type": rel,
            "data-source-ref": json.dumps(e.get("source_ref", ""), ensure_ascii=False) if isinstance(e.get("source_ref"), dict) else str(e.get("source_ref", "")),
            "data-start-pt": f"{_fmt(sx)},{_fmt(sy)}",
            "data-end-pt": f"{_fmt(ex)},{_fmt(ey)}",
            "data-start-dir": f"{_fmt(start_ux)},{_fmt(start_uy)}",
            "data-end-dir": f"{_fmt(end_ux)},{_fmt(end_uy)}",
        })

        p_attr: Dict[str, Any] = {
            "d": path_d,
            "fill": "none",
            "stroke": color,
            "stroke-width": _fmt(stroke_w),
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
            "data-edge-path": "true",
        }
        if dashed:
            p_attr["stroke-dasharray"] = "6,4"
        _add_el(eg, "path", p_attr)

        _draw_endpoint_marker(eg, rel, ex, ey, end_ux, end_uy, color, is_start=False)
        if rel in ("bidirectional", "binding"):
            _draw_endpoint_marker(eg, rel, sx, sy, -start_ux, -start_uy, color, is_start=True)

        edge_groups.append(eg)
        edge_samples.append(pts_sampled)
        lbl = str(e.get("label") or "").strip()
        pending_labels.append({"edge": e, "label": lbl, "color": color, "is_fb": is_fb, "mid": (mid_x, mid_y)} if lbl else None)

        routed_records.append({
            "edge_id": e["id"],
            "source": e["source"],
            "target": e["target"],
            "relation_type": rel,
            "label": lbl,
            "is_feedback": is_fb,
            "source_ref": e.get("source_ref", ""),
        })

    # PASS 2: Place all edge labels on top of ALL edge paths using full path-vs-label collision scoring
    label_overlay = next((ch for ch in list(layer_conn) if strip_ns(ch.tag) == "g" and ch.attrib.get("id") == "edge-labels-overlay"), None)
    if label_overlay is not None:
        layer_conn.remove(label_overlay)
        layer_conn.append(label_overlay)
    else:
        label_overlay = _add_el(layer_conn, "g", {"id": "edge-labels-overlay", "data-edge-labels-overlay": "true"})
    for idx, pinfo in enumerate(pending_labels):
        if pinfo is None:
            continue
        e = pinfo["edge"]
        lbl = pinfo["label"]
        color = pinfo["color"]
        is_fb = pinfo["is_fb"]
        mid_x, mid_y = pinfo["mid"]
        own_pts = edge_samples[idx] or [(mid_x, mid_y)]
        n_pts = len(own_pts)
        sx0, sy0 = own_pts[0]
        ex0, ey0 = own_pts[-1]
        is_mostly_horiz = (not is_fb) and abs(ex0 - sx0) > abs(ey0 - sy0) * 1.6

        fs_lbl = 9.8
        lw = estimate_text_width(lbl, fs_lbl, bold=False) + 12.0
        lh = fs_lbl + 7.5

        anchor_fracs = [0.50] if is_fb else [0.50, 0.42, 0.58, 0.34, 0.66, 0.28, 0.72]
        if is_fb:
            offsets = [(0.0, 0.0), (0.0, -14.0), (0.0, 14.0)]
        elif is_mostly_horiz:
            # Prefer cleanly ABOVE horizontal strokes so labels never clip pointed hexagon/box tips!
            offsets = [(0.0, -13.5), (0.0, 13.5), (14.0, -13.5), (-14.0, -13.5), (0.0, -24.0), (0.0, 24.0), (0.0, 0.0)]
        else:
            offsets = [(0.0, 0.0), (0.0, -12.0), (0.0, 12.0), (-18.0, 0.0), (18.0, 0.0), (0.0, -22.0), (0.0, 22.0)]

        best_score = float("inf")
        best_pos = (mid_x, mid_y - 13.5 if is_mostly_horiz else mid_y)
        for frac in anchor_fracs:
            ai = max(1, min(n_pts - 2, int(round(frac * (n_pts - 1))))) if n_pts >= 3 else 0
            ax, ay = own_pts[ai]
            for oi, (ox, oy) in enumerate(offsets):
                cx_try = ax + ox
                cy_try = ay + oy
                cand_box = (cx_try - lw / 2.0, cy_try - lh / 2.0, cx_try + lw / 2.0, cy_try + lh / 2.0)
                score = abs(frac - 0.50) * 55.0 + oi * 4.0
                for nr in node_rects:
                    if _rect_overlaps(cand_box, nr, pad=3.0):
                        ox_n = max(0.0, min(cand_box[2], nr[2]) - max(cand_box[0], nr[0]))
                        oy_n = max(0.0, min(cand_box[3], nr[3]) - max(cand_box[1], nr[1]))
                        score += 1200.0 + (ox_n * oy_n) * 4.0
                for pb in placed_label_boxes:
                    if _rect_overlaps(cand_box, pb, pad=3.5):
                        score += 900.0
                for oidx, opts in enumerate(edge_samples):
                    if oidx == idx:
                        continue
                    for opx, opy in opts:
                        if _point_in_box(opx, opy, cand_box, pad=5.0):
                            score += 450.0
                            break
                        if _point_in_box(opx, opy, cand_box, pad=10.0):
                            score += 80.0
                if score < best_score:
                    best_score = score
                    best_pos = (cx_try, cy_try)
                    if score < 5.0:
                        break
            if best_score < 5.0:
                break

        lx, ly = best_pos
        placed_label_boxes.append((lx - lw / 2.0, ly - lh / 2.0, lx + lw / 2.0, ly + lh / 2.0))
        lg = _add_el(label_overlay, "g", {
            "id": f"edge-label-{e['id']}",
            "data-edge-label": "true",
            "data-for-edge-id": e["id"],
        })
        _add_el(lg, "rect", {
            "x": _fmt(lx - lw / 2.0), "y": _fmt(ly - lh / 2.0),
            "width": _fmt(lw), "height": _fmt(lh), "rx": "4", "ry": "4",
            "fill": "#FFFFFF", "fill-opacity": "0.96",
            "stroke": color, "stroke-opacity": "0.35", "stroke-width": "0.85",
        })
        _add_el(lg, "text", {
            "x": _fmt(lx), "y": _fmt(ly + fs_lbl * 0.34),
            "text-anchor": "middle", "font-family": font_family,
            "font-size": _fmt(fs_lbl), "fill": palette["ink"],
        }, lbl)

    return routed_records


# ---------------------------------------------------------------------------
# Pure-Python Source-Data-Bound Vector Chart Engine
# ---------------------------------------------------------------------------

def _nice_ticks(vmin: float, vmax: float, count: int = 5) -> Tuple[float, float, List[float]]:
    if math.isclose(vmin, vmax):
        vmax = vmin + (1.0 if vmin == 0 else abs(vmin) * 0.25)
    raw_step = (vmax - vmin) / max(1, count - 1)
    mag = 10.0 ** math.floor(math.log10(abs(raw_step)))
    norm = raw_step / mag
    if norm <= 1.2:
        step = 1.0 * mag
    elif norm <= 2.5:
        step = 2.0 * mag
    elif norm <= 5.5:
        step = 5.0 * mag
    else:
        step = 10.0 * mag
    lo = math.floor(vmin / step) * step
    hi = math.ceil(vmax / step) * step
    ticks = []
    cur = lo
    for _ in range(20):
        ticks.append(round(cur, 8))
        cur += step
        if cur > hi + step * 1e-6:
            break
    return lo, hi, ticks


def _draw_chart_marker(parent: ET.Element, shape: str, cx: float, cy: float, r: float, color: str) -> None:
    if shape == "square":
        _add_el(parent, "rect", {
            "x": _fmt(cx - r), "y": _fmt(cy - r), "width": _fmt(2 * r), "height": _fmt(2 * r),
            "fill": color, "stroke": "#FFFFFF", "stroke-width": "1.0",
        })
    elif shape == "triangle":
        pts = [(cx, cy - r * 1.25), (cx + r * 1.15, cy + r * 0.95), (cx - r * 1.15, cy + r * 0.95)]
        _add_el(parent, "polygon", {
            "points": " ".join(f"{_fmt(a)},{_fmt(b)}" for a, b in pts),
            "fill": color, "stroke": "#FFFFFF", "stroke-width": "1.0",
        })
    elif shape == "diamond":
        pts = [(cx, cy - r * 1.25), (cx + r * 1.15, cy), (cx, cy + r * 1.25), (cx - r * 1.15, cy)]
        _add_el(parent, "polygon", {
            "points": " ".join(f"{_fmt(a)},{_fmt(b)}" for a, b in pts),
            "fill": color, "stroke": "#FFFFFF", "stroke-width": "1.0",
        })
    else:
        _add_el(parent, "circle", {
            "cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r),
            "fill": color, "stroke": "#FFFFFF", "stroke-width": "1.0",
        })


def _render_chart_panel(
    layer_charts: ET.Element,
    panel: Dict[str, Any],
    origin_x: float,
    origin_y: float,
    panel_w: float,
    panel_h: float,
    palette: Dict[str, Any],
    font_family: str,
) -> Dict[str, Any]:
    """Render a publication-grade editable vector chart directly bound to real CSV/TSV/JSON/XLSX data."""
    cfg = dict(panel.get("chart") or {})
    for k in ("chart_type", "data_source", "data", "x_column", "y_columns", "error_columns", "x_label", "y_label", "x_unit", "y_unit", "show_values"):
        if k in panel and k not in cfg:
            cfg[k] = panel[k]

    chart_type = str(cfg.get("chart_type") or "grouped_bar").lower()
    data_source = cfg.get("data_source")
    rows: List[Dict[str, Any]] = []
    columns: List[str] = []
    col_units: Dict[str, str] = {}
    data_sha = None
    data_status = "ok"

    if data_source:
        tinfo = load_tabular_file(data_source)
        data_status = tinfo["status"]
        if tinfo["status"] == "ok":
            rows = tinfo["rows"]
            columns = tinfo["columns"]
            col_units = tinfo["column_units"]
            data_sha = tinfo["sha256"]
    elif isinstance(cfg.get("data"), list) and cfg["data"]:
        rows = [r for r in cfg["data"] if isinstance(r, dict)]
        columns = list(dict.fromkeys(k for r in rows for k in r.keys()))
        data_source = "inline_verified_data"

    cg = _add_el(layer_charts, "g", {
        "id": f"chart-{panel['id']}",
        "data-panel-id": panel["id"],
        "data-chart-type": chart_type,
        "data-source-file": str(data_source or ""),
        "data-source-sha256": str(data_sha or ""),
    })

    if not rows or len(columns) < 2:
        _add_el(cg, "rect", {
            "x": _fmt(origin_x + 24), "y": _fmt(origin_y + 24),
            "width": _fmt(panel_w - 48), "height": _fmt(panel_h - 48),
            "rx": "8", "fill": "#FFF8E7", "stroke": "#D97706", "stroke-dasharray": "5,3",
        })
        _add_el(cg, "text", {
            "x": _fmt(origin_x + panel_w / 2.0), "y": _fmt(origin_y + panel_h / 2.0),
            "text-anchor": "middle", "font-family": font_family, "font-size": "12", "fill": "#92400E",
        }, f"Missing or unreadable source table ({data_status})")
        return {"status": "missing_data", "data_source": data_source, "legend_entries": []}

    x_col = str(cfg.get("x_column") or columns[0])
    if x_col not in columns:
        x_col = columns[0]
    y_cols = list(cfg.get("y_columns") or [])
    if not y_cols:
        y_cols = [c for c in columns if c != x_col and not any(k in c.lower() for k in ("sd", "sem", "err", "std", "note", "source"))]
    y_cols = [c for c in y_cols if c in columns] or [columns[1]]
    err_cols = cfg.get("error_columns") or {}
    if isinstance(err_cols, list):
        err_cols = {y_cols[i]: err_cols[i] for i in range(min(len(y_cols), len(err_cols)))}

    categories = [str(r.get(x_col, "")) for r in rows]
    series_vals: Dict[str, List[float]] = {}
    series_errs: Dict[str, List[float]] = {}
    for yc in y_cols:
        vals: List[float] = []
        errs: List[float] = []
        ec = err_cols.get(yc) if isinstance(err_cols, dict) else None
        for r in rows:
            raw_v = str(r.get(yc, ""))
            v = parse_float_safe(raw_v)
            vals.append(v if v is not None else 0.0)
            ev = 0.0
            if ec and ec in r:
                ev = parse_float_safe(r.get(ec)) or 0.0
            elif "±" in raw_v:
                ev = parse_float_safe(raw_v.split("±", 1)[1]) or 0.0
            errs.append(ev)
        series_vals[yc] = vals
        series_errs[yc] = errs

    series_colors = palette["chart_series"]
    marker_shapes = ["circle", "square", "triangle", "diamond"]
    legend_entries: List[Dict[str, Any]] = []
    for si, yc in enumerate(y_cols):
        legend_entries.append({
            "kind": "chart_series",
            "panel_id": panel["id"],
            "label": yc,
            "color": series_colors[si % len(series_colors)],
            "marker": marker_shapes[si % len(marker_shapes)] if chart_type in ("line", "multi_line", "scatter", "dot_plot") else "swatch",
            "chart_type": chart_type,
            "unit": col_units.get(yc, cfg.get("y_unit", "")),
        })

    # Detect mixed units or >5x scale ratio across y_columns -> auto Dual Y-Axis (2 series) or Stacked Facets (3+ series)
    col_maxes = [max((series_vals[yc][i] + series_errs[yc][i] for i in range(len(categories))), default=0.0) for yc in y_cols]
    pos_maxes = [m for m in col_maxes if m > 0]
    scale_ratio = (max(pos_maxes) / min(pos_maxes)) if len(pos_maxes) >= 2 else 1.0
    uniq_units = {col_units.get(yc, "") for yc in y_cols if col_units.get(yc, "")}
    all_percent = len(uniq_units) == 1 and next(iter(uniq_units)).strip().lower() in ("%", "percent", "pct")
    dual_pref = str(cfg.get("dual_axis", "auto")).lower()
    is_mixed_scale = (
        dual_pref != "off"
        and len(y_cols) >= 2
        and chart_type in ("bar", "grouped_bar", "line", "multi_line", "scatter", "dot_plot")
        and (dual_pref == "on" or len(uniq_units) > 1 or (scale_ratio > 5.0 and not all_percent))
    )
    axis_mode = "single_axis"
    if is_mixed_scale:
        axis_mode = "dual_y_axis" if len(y_cols) == 2 else "faceted_subplots"
    cg.set("data-axis-mode", axis_mode)

    # Plot area margins (expand right margin cleanly when dual Y-axis is active!)
    ml = 68.0
    mr = 68.0 if axis_mode == "dual_y_axis" else 26.0
    mt, mb = 26.0, 58.0
    px0 = origin_x + ml
    py0 = origin_y + mt
    pw = max(140.0, panel_w - ml - mr)
    ph = max(120.0, panel_h - mt - mb)

    x_label = str(cfg.get("x_label") or x_col)
    inferred_unit = next(iter(uniq_units)) if len(uniq_units) == 1 else ""
    y_unit = str(cfg.get("y_unit") or inferred_unit)
    y_label = str(cfg.get("y_label") or (y_cols[0] if len(y_cols) == 1 else "Value"))
    if y_unit and f"({y_unit})" not in y_label and y_unit not in y_label:
        y_label = f"{y_label} ({y_unit})"
    show_values = bool(cfg.get("show_values", True))

    def _compute_series_axis(yc_list: List[str], label_hint: str = "") -> Tuple[float, float, List[float]]:
        all_lo_s = [series_vals[yc][i] - series_errs[yc][i] for yc in yc_list for i in range(len(categories))]
        all_hi_s = [series_vals[yc][i] + series_errs[yc][i] for yc in yc_list for i in range(len(categories))]
        y_min_s = 0.0 if chart_type in ("bar", "grouped_bar") else min(0.0, min(all_lo_s, default=0.0))
        max_s = max(all_hi_s, default=1.0)
        u_hint = col_units.get(yc_list[0], "") if len(yc_list) == 1 else ""
        is_pct_s = ("%" in label_hint or "%" in yc_list[0] or u_hint == "%") and 0.0 <= y_min_s and max_s <= 100.0
        if is_pct_s:
            return 0.0, 100.0, [0.0, 25.0, 50.0, 75.0, 100.0]
        return _nice_ticks(y_min_s, max_s * 1.16, 5)

    if chart_type == "heatmap":
        all_v = [v for vals in series_vals.values() for v in vals]
        vmin, vmax = (min(all_v), max(all_v)) if all_v else (0.0, 1.0)
        if math.isclose(vmin, vmax):
            vmax = vmin + 1.0
        n_rows = len(categories)
        n_cols = len(y_cols)
        cell_w = pw / max(1, n_cols)
        cell_h = ph / max(1, n_rows)
        for ri, cat in enumerate(categories):
            _add_el(cg, "text", {
                "x": _fmt(px0 - 8), "y": _fmt(py0 + ri * cell_h + cell_h / 2.0 + 4),
                "text-anchor": "end", "font-family": font_family, "font-size": "10.5", "fill": palette["ink"],
            }, cat)
            for ci, yc in enumerate(y_cols):
                v = series_vals[yc][ri]
                t = max(0.0, min(1.0, (v - vmin) / (vmax - vmin)))
                # Colorblind-safe blue-teal-amber ramp
                cell_fill = mix_hex("#EBF4FA", "#0072B2", t) if t < 0.55 else mix_hex("#0072B2", "#D55E00", (t - 0.55) / 0.45)
                cx0 = px0 + ci * cell_w
                cy0 = py0 + ri * cell_h
                _add_el(cg, "rect", {
                    "x": _fmt(cx0), "y": _fmt(cy0), "width": _fmt(cell_w - 2), "height": _fmt(cell_h - 2),
                    "rx": "3", "fill": cell_fill, "stroke": "#FFFFFF", "stroke-width": "1.2",
                })
                _add_el(cg, "text", {
                    "x": _fmt(cx0 + cell_w / 2.0), "y": _fmt(cy0 + cell_h / 2.0 + 4),
                    "text-anchor": "middle", "font-family": font_family, "font-size": "10",
                    "font-weight": "600", "fill": pick_legible_text_color(cell_fill),
                }, f"{v:g}")
        for ci, yc in enumerate(y_cols):
            _add_el(cg, "text", {
                "x": _fmt(px0 + ci * cell_w + cell_w / 2.0), "y": _fmt(py0 + ph + 18),
                "text-anchor": "middle", "font-family": font_family, "font-size": "10.5", "fill": palette["ink"],
            }, yc)
    elif chart_type == "horizontal_bar":
        all_hi = [series_vals[yc][i] + series_errs[yc][i] for yc in y_cols for i in range(len(categories))]
        lo, hi, ticks = _nice_ticks(min(0.0, min(all_hi, default=0.0)), max(all_hi, default=1.0) * 1.12, 5)
        span = max(1e-9, hi - lo)
        # Grid & X ticks
        for tv in ticks:
            tx = px0 + ((tv - lo) / span) * pw
            _add_el(cg, "line", {"x1": _fmt(tx), "y1": _fmt(py0), "x2": _fmt(tx), "y2": _fmt(py0 + ph), "stroke": palette["grid_line"], "stroke-width": "1"})
            _add_el(cg, "text", {"x": _fmt(tx), "y": _fmt(py0 + ph + 16), "text-anchor": "middle", "font-family": font_family, "font-size": "10", "fill": palette["muted_ink"]}, f"{tv:g}")
        _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(py0), "x2": _fmt(px0), "y2": _fmt(py0 + ph), "stroke": palette["ink"], "stroke-width": "1.3"})
        _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(py0 + ph), "x2": _fmt(px0 + pw), "y2": _fmt(py0 + ph), "stroke": palette["ink"], "stroke-width": "1.3"})
        band_h = ph / max(1, len(categories))
        bar_h = min(22.0, (band_h * 0.72) / max(1, len(y_cols)))
        for ci, cat in enumerate(categories):
            cy_mid = py0 + ci * band_h + band_h / 2.0
            _add_el(cg, "text", {"x": _fmt(px0 - 8), "y": _fmt(cy_mid + 3.5), "text-anchor": "end", "font-family": font_family, "font-size": "10.2", "fill": palette["ink"]}, cat)
            group_h = bar_h * len(y_cols)
            for si, yc in enumerate(y_cols):
                v = series_vals[yc][ci]
                bw = max(1.0, ((v - lo) / span) * pw)
                by = cy_mid - group_h / 2.0 + si * bar_h
                col = series_colors[si % len(series_colors)]
                _add_el(cg, "rect", {"x": _fmt(px0), "y": _fmt(by), "width": _fmt(bw), "height": _fmt(max(4.0, bar_h - 2.0)), "rx": "2", "fill": col})
                if show_values:
                    _add_el(cg, "text", {"x": _fmt(px0 + bw + 5), "y": _fmt(by + bar_h * 0.65), "text-anchor": "start", "font-family": font_family, "font-size": "9.5", "fill": palette["ink"]}, f"{v:g}")
    elif axis_mode == "faceted_subplots":
        # Clean vertically stacked mini-facets for 3+ mixed-unit/mixed-scale series!
        n_f = len(y_cols)
        facet_gap = 22.0
        facet_h = max(48.0, (ph - facet_gap * (n_f - 1)) / n_f)
        n_cats = max(1, len(categories))
        slot_w = pw / n_cats
        for si, yc in enumerate(y_cols):
            fy0 = py0 + si * (facet_h + facet_gap)
            col = series_colors[si % len(series_colors)]
            lo_f, hi_f, ticks_f = _compute_series_axis([yc], yc)
            # Keep compact 3 ticks per mini-facet for clarity
            if len(ticks_f) > 4:
                ticks_f = [ticks_f[0], ticks_f[len(ticks_f) // 2], ticks_f[-1]]
            span_f = max(1e-9, hi_f - lo_f)
            def y_px_f(v: float, _fy0: float = fy0, _lo: float = lo_f, _sp: float = span_f) -> float:
                return _fy0 + facet_h - ((v - _lo) / _sp) * facet_h

            for tv in ticks_f:
                ty = y_px_f(tv)
                _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(ty), "x2": _fmt(px0 + pw), "y2": _fmt(ty), "stroke": palette["grid_line"], "stroke-width": "0.9"})
                _add_el(cg, "text", {"x": _fmt(px0 - 7), "y": _fmt(ty + 3.2), "text-anchor": "end", "font-family": font_family, "font-size": "9.2", "fill": col}, f"{tv:g}")
            _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(fy0), "x2": _fmt(px0), "y2": _fmt(fy0 + facet_h), "stroke": col, "stroke-width": "1.3"})
            _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(fy0 + facet_h), "x2": _fmt(px0 + pw), "y2": _fmt(fy0 + facet_h), "stroke": palette["ink"], "stroke-width": "1.1"})
            # Compact facet title on top-left inside facet
            _add_el(cg, "text", {"x": _fmt(px0 + 6), "y": _fmt(fy0 - 4), "font-family": font_family, "font-size": "9.6", "font-weight": "700", "fill": col}, yc)
            if chart_type in ("bar", "grouped_bar"):
                bar_w = min(38.0, slot_w * 0.50)
                y_zero = y_px_f(0.0)
                for ci, cat in enumerate(categories):
                    cx_mid = px0 + ci * slot_w + slot_w / 2.0
                    v, ev = series_vals[yc][ci], series_errs[yc][ci]
                    yv = y_px_f(v)
                    _add_el(cg, "rect", {
                        "x": _fmt(cx_mid - bar_w / 2.0), "y": _fmt(min(yv, y_zero)),
                        "width": _fmt(bar_w), "height": _fmt(max(2.0, abs(y_zero - yv))),
                        "rx": "2", "fill": col, "data-series": yc, "data-category": cat, "data-value": str(v),
                    })
                    if ev > 0:
                        _add_el(cg, "line", {"x1": _fmt(cx_mid), "y1": _fmt(y_px_f(v + ev)), "x2": _fmt(cx_mid), "y2": _fmt(y_px_f(v - ev)), "stroke": palette["ink"], "stroke-width": "1.1"})
                    if show_values:
                        _add_el(cg, "text", {"x": _fmt(cx_mid), "y": _fmt(y_px_f(v + ev) - 4), "text-anchor": "middle", "font-family": font_family, "font-size": "8.8", "fill": palette["ink"]}, f"{v:g}")
            else:
                pts = [(px0 + ci * slot_w + slot_w / 2.0, y_px_f(series_vals[yc][ci])) for ci in range(n_cats)]
                if len(pts) >= 2:
                    _add_el(cg, "path", {"d": "M " + " L ".join(f"{_fmt(a)} {_fmt(b)}" for a, b in pts), "fill": "none", "stroke": col, "stroke-width": "2.0"})
                for ptx, pty in pts:
                    _draw_chart_marker(cg, marker_shapes[si % len(marker_shapes)], ptx, pty, 4.0, col)
        # Shared X category labels on bottom facet
        for ci, cat in enumerate(categories):
            cx_mid = px0 + ci * slot_w + slot_w / 2.0
            for li, cln in enumerate(wrap_text(cat, slot_w * 0.92, 9.8, max_lines=2)):
                _add_el(cg, "text", {"x": _fmt(cx_mid), "y": _fmt(py0 + ph + 15 + li * 11.5), "text-anchor": "middle", "font-family": font_family, "font-size": "9.8", "fill": palette["ink"]}, cln)
        _add_el(cg, "text", {"x": _fmt(px0 + pw / 2.0), "y": _fmt(py0 + ph + 46), "text-anchor": "middle", "font-family": font_family, "font-size": "11", "font-weight": "600", "fill": palette["ink"]}, x_label)
    else:
        # Vertical axes: single axis OR publication-grade Dual Y-Axes (left + right color-matched!)
        is_dual = (axis_mode == "dual_y_axis" and len(y_cols) == 2)
        if is_dual:
            lo_L, hi_L, ticks_L = _compute_series_axis([y_cols[0]], y_cols[0])
            lo_R, hi_R, ticks_R = _compute_series_axis([y_cols[1]], y_cols[1])
            span_L = max(1e-9, hi_L - lo_L)
            span_R = max(1e-9, hi_R - lo_R)
            col_L, col_R = series_colors[0], series_colors[1]

            def y_to_px_for(si: int, v: float) -> float:
                if si == 0:
                    return py0 + ph - ((v - lo_L) / span_L) * ph
                return py0 + ph - ((v - lo_R) / span_R) * ph

            # Gridlines from left ticks + left colored ticks/spine + right colored ticks/spine
            for tv in ticks_L:
                ty = y_to_px_for(0, tv)
                _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(ty), "x2": _fmt(px0 + pw), "y2": _fmt(ty), "stroke": palette["grid_line"], "stroke-width": "0.9"})
                _add_el(cg, "text", {"x": _fmt(px0 - 8), "y": _fmt(ty + 3.5), "text-anchor": "end", "font-family": font_family, "font-size": "10", "font-weight": "600", "fill": col_L}, f"{tv:g}")
            for tv in ticks_R:
                ty = y_to_px_for(1, tv)
                _add_el(cg, "line", {"x1": _fmt(px0 + pw), "y1": _fmt(ty), "x2": _fmt(px0 + pw + 4), "y2": _fmt(ty), "stroke": col_R, "stroke-width": "1.1"})
                _add_el(cg, "text", {"x": _fmt(px0 + pw + 8), "y": _fmt(ty + 3.5), "text-anchor": "start", "font-family": font_family, "font-size": "10", "font-weight": "600", "fill": col_R}, f"{tv:g}")

            _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(py0), "x2": _fmt(px0), "y2": _fmt(py0 + ph), "stroke": col_L, "stroke-width": "1.5"})
            _add_el(cg, "line", {"x1": _fmt(px0 + pw), "y1": _fmt(py0), "x2": _fmt(px0 + pw), "y2": _fmt(py0 + ph), "stroke": col_R, "stroke-width": "1.5"})
            _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(py0 + ph), "x2": _fmt(px0 + pw), "y2": _fmt(py0 + ph), "stroke": palette["ink"], "stroke-width": "1.3"})
        else:
            if chart_type == "stacked_bar":
                totals = [sum(series_vals[yc][i] for yc in y_cols) for i in range(len(categories))]
                lo, hi, ticks = _nice_ticks(0.0, max(totals, default=1.0) * 1.15, 5)
            else:
                lo, hi, ticks = _compute_series_axis(y_cols, y_label)
            span = max(1e-9, hi - lo)

            def y_to_px_for(si: int, v: float) -> float:
                return py0 + ph - ((v - lo) / span) * ph

            for tv in ticks:
                ty = y_to_px_for(0, tv)
                _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(ty), "x2": _fmt(px0 + pw), "y2": _fmt(ty), "stroke": palette["grid_line"], "stroke-width": "1"})
                _add_el(cg, "text", {"x": _fmt(px0 - 8), "y": _fmt(ty + 3.5), "text-anchor": "end", "font-family": font_family, "font-size": "10", "fill": palette["muted_ink"]}, f"{tv:g}")

            _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(py0), "x2": _fmt(px0), "y2": _fmt(py0 + ph), "stroke": palette["ink"], "stroke-width": "1.3"})
            _add_el(cg, "line", {"x1": _fmt(px0), "y1": _fmt(py0 + ph), "x2": _fmt(px0 + pw), "y2": _fmt(py0 + ph), "stroke": palette["ink"], "stroke-width": "1.3"})

        n_cats = max(1, len(categories))
        slot_w = pw / n_cats

        if chart_type in ("bar", "grouped_bar", "stacked_bar"):
            for ci, cat in enumerate(categories):
                cx_mid = px0 + ci * slot_w + slot_w / 2.0
                cat_lines = wrap_text(cat, slot_w * 0.92, 10.0, bold=False, max_lines=2)
                for li, cln in enumerate(cat_lines):
                    _add_el(cg, "text", {
                        "x": _fmt(cx_mid), "y": _fmt(py0 + ph + 15 + li * 12),
                        "text-anchor": "middle", "font-family": font_family, "font-size": "10", "fill": palette["ink"],
                    }, cln)

                if chart_type == "stacked_bar":
                    bar_w = min(46.0, slot_w * 0.56)
                    acc = 0.0
                    for si, yc in enumerate(y_cols):
                        v = series_vals[yc][ci]
                        y_top = y_to_px_for(0, acc + v)
                        y_bot = y_to_px_for(0, acc)
                        col = series_colors[si % len(series_colors)]
                        _add_el(cg, "rect", {
                            "x": _fmt(cx_mid - bar_w / 2.0), "y": _fmt(y_top),
                            "width": _fmt(bar_w), "height": _fmt(max(1.0, y_bot - y_top)),
                            "fill": col, "stroke": "#FFFFFF", "stroke-width": "0.8",
                            "data-series": yc, "data-category": cat, "data-value": str(v),
                        })
                        acc += v
                    if show_values:
                        _add_el(cg, "text", {
                            "x": _fmt(cx_mid), "y": _fmt(y_to_px_for(0, acc) - 5),
                            "text-anchor": "middle", "font-family": font_family, "font-size": "9.5", "fill": palette["ink"],
                        }, f"{acc:g}")
                else:
                    n_ser = len(y_cols)
                    group_w = min(slot_w * 0.74, n_ser * 34.0)
                    bar_w = group_w / max(1, n_ser)
                    gx0 = cx_mid - group_w / 2.0
                    for si, yc in enumerate(y_cols):
                        v = series_vals[yc][ci]
                        ev = series_errs[yc][ci]
                        bx = gx0 + si * bar_w
                        y_zero = y_to_px_for(si, 0.0)
                        yv = y_to_px_for(si, v)
                        bh = max(2.0, abs(y_zero - yv))
                        col = series_colors[si % len(series_colors)]
                        _add_el(cg, "rect", {
                            "x": _fmt(bx + 1.8), "y": _fmt(min(yv, y_zero)),
                            "width": _fmt(max(4.0, bar_w - 3.6)), "height": _fmt(bh),
                            "rx": "2", "fill": col,
                            "data-series": yc, "data-category": cat, "data-value": str(v),
                        })
                        if ev > 0:
                            ye_hi = y_to_px_for(si, v + ev)
                            ye_lo = y_to_px_for(si, v - ev)
                            ex_c = bx + bar_w / 2.0
                            _add_el(cg, "line", {"x1": _fmt(ex_c), "y1": _fmt(ye_hi), "x2": _fmt(ex_c), "y2": _fmt(ye_lo), "stroke": palette["ink"], "stroke-width": "1.2"})
                            _add_el(cg, "line", {"x1": _fmt(ex_c - 3.5), "y1": _fmt(ye_hi), "x2": _fmt(ex_c + 3.5), "y2": _fmt(ye_hi), "stroke": palette["ink"], "stroke-width": "1.2"})
                            _add_el(cg, "line", {"x1": _fmt(ex_c - 3.5), "y1": _fmt(ye_lo), "x2": _fmt(ex_c + 3.5), "y2": _fmt(ye_lo), "stroke": palette["ink"], "stroke-width": "1.2"})
                        if show_values and n_ser <= 3:
                            label_y = y_to_px_for(si, v + ev) - 5 if v >= 0 else y_to_px_for(si, v - ev) + 12
                            _add_el(cg, "text", {
                                "x": _fmt(bx + bar_w / 2.0), "y": _fmt(label_y),
                                "text-anchor": "middle", "font-family": font_family, "font-size": "9.0", "fill": palette["ink"],
                            }, f"{v:g}")
        else:
            xs = [px0 + (slot_w * 0.5 + ci * slot_w) for ci in range(n_cats)]
            for ci, cat in enumerate(categories):
                cat_lines = wrap_text(cat, slot_w * 0.92, 10.0, bold=False, max_lines=2)
                for li, cln in enumerate(cat_lines):
                    _add_el(cg, "text", {
                        "x": _fmt(xs[ci]), "y": _fmt(py0 + ph + 15 + li * 12),
                        "text-anchor": "middle", "font-family": font_family, "font-size": "10", "fill": palette["ink"],
                    }, cln)
            for si, yc in enumerate(y_cols):
                col = series_colors[si % len(series_colors)]
                mshape = marker_shapes[si % len(marker_shapes)]
                pts = [(xs[ci], y_to_px_for(si, series_vals[yc][ci])) for ci in range(n_cats)]
                if chart_type in ("line", "multi_line") and len(pts) >= 2:
                    d_line = "M " + " L ".join(f"{_fmt(px)} {_fmt(py)}" for px, py in pts)
                    _add_el(cg, "path", {
                        "d": d_line, "fill": "none", "stroke": col, "stroke-width": "2.2",
                        "stroke-linecap": "round", "stroke-linejoin": "round",
                        "data-series": yc,
                    })
                for ci, (ptx, pty) in enumerate(pts):
                    ev = series_errs[yc][ci]
                    if ev > 0:
                        v = series_vals[yc][ci]
                        _add_el(cg, "line", {"x1": _fmt(ptx), "y1": _fmt(y_to_px_for(si, v + ev)), "x2": _fmt(ptx), "y2": _fmt(y_to_px_for(si, v - ev)), "stroke": col, "stroke-width": "1.2"})
                    _draw_chart_marker(cg, mshape, ptx, pty, 4.5, col)

        # Axis titles (dual color-matched left+right titles when dual_y_axis!)
        _add_el(cg, "text", {
            "x": _fmt(px0 + pw / 2.0), "y": _fmt(py0 + ph + 46),
            "text-anchor": "middle", "font-family": font_family, "font-size": "11", "font-weight": "600", "fill": palette["ink"],
        }, x_label)
        if is_dual:
            _add_el(cg, "text", {
                "x": _fmt(origin_x + 17), "y": _fmt(py0 + ph / 2.0),
                "text-anchor": "middle", "font-family": font_family, "font-size": "10.5", "font-weight": "700", "fill": series_colors[0],
                "transform": f"rotate(-90 {_fmt(origin_x + 17)} {_fmt(py0 + ph / 2.0)})",
            }, y_cols[0])
            rx_lbl = origin_x + panel_w - 15.0
            _add_el(cg, "text", {
                "x": _fmt(rx_lbl), "y": _fmt(py0 + ph / 2.0),
                "text-anchor": "middle", "font-family": font_family, "font-size": "10.5", "font-weight": "700", "fill": series_colors[1],
                "transform": f"rotate(90 {_fmt(rx_lbl)} {_fmt(py0 + ph / 2.0)})",
            }, y_cols[1])
        else:
            _add_el(cg, "text", {
                "x": _fmt(origin_x + 18), "y": _fmt(py0 + ph / 2.0),
                "text-anchor": "middle", "font-family": font_family, "font-size": "11", "font-weight": "600", "fill": palette["ink"],
                "transform": f"rotate(-90 {_fmt(origin_x + 18)} {_fmt(py0 + ph / 2.0)})",
            }, y_label)

    return {
        "status": "ok",
        "panel_id": panel["id"],
        "chart_type": chart_type,
        "axis_mode": axis_mode,
        "distinct_units": sorted(uniq_units),
        "scale_ratio": round(scale_ratio, 2),
        "data_source": str(data_source),
        "data_source_sha256": data_sha,
        "row_count": len(rows),
        "x_column": x_col,
        "y_columns": y_cols,
        "categories": categories,
        "y_unit": y_unit,
        "legend_entries": legend_entries,
    }


# ---------------------------------------------------------------------------
# Unified Synchronized Legend Renderer
# ---------------------------------------------------------------------------

def _render_legend_bar(
    layer_legend: ET.Element,
    x: float,
    y: float,
    width: float,
    used_relations: List[str],
    chart_legend_entries: List[Dict[str, Any]],
    palette: Dict[str, Any],
    font_family: str,
    use_zh: bool,
) -> float:
    """Render a clean, mathematically synchronized legend bar returning its actual height."""
    items: List[Dict[str, Any]] = []
    for rel in used_relations:
        en_lbl, zh_lbl = RELATION_DISPLAY_NAMES.get(rel, (rel.replace("_", " ").title(), rel))
        items.append({
            "kind": "relation",
            "relation_type": rel,
            "color": palette["relations"].get(rel, palette["ink"]),
            "label": zh_lbl if use_zh else en_lbl,
        })
    for ce in chart_legend_entries:
        items.append(ce)

    if not items:
        return 0.0

    # Measure items and pack neatly into rows
    item_specs = []
    for it in items:
        sym_w = 34.0 if it["kind"] == "relation" else 18.0
        tw = estimate_text_width(it["label"], 10.2, bold=False)
        item_specs.append((it, sym_w + tw + 22.0))

    inner_w = width - 32.0
    rows_packed: List[List[Tuple[Dict[str, Any], float]]] = []
    cur_row: List[Tuple[Dict[str, Any], float]] = []
    cur_w = 0.0
    for sp in item_specs:
        if cur_row and cur_w + sp[1] > inner_w:
            rows_packed.append(cur_row)
            cur_row = [sp]
            cur_w = sp[1]
        else:
            cur_row.append(sp)
            cur_w += sp[1]
    if cur_row:
        rows_packed.append(cur_row)

    row_h = 24.0
    box_h = 28.0 + len(rows_packed) * row_h

    _add_el(layer_legend, "rect", {
        "x": _fmt(x), "y": _fmt(y), "width": _fmt(width), "height": _fmt(box_h),
        "rx": "8", "fill": "#FAFBFD", "stroke": palette["border_subtle"], "stroke-width": "1.0",
    })
    leg_title = "图例 (Legend)" if use_zh else "Legend"
    _add_el(layer_legend, "text", {
        "x": _fmt(x + 14), "y": _fmt(y + 18),
        "font-family": font_family, "font-size": "10.5", "font-weight": "700", "fill": palette["muted_ink"],
    }, leg_title)

    for ri, r_items in enumerate(rows_packed):
        cy = y + 36.0 + ri * row_h
        cx = x + 16.0
        for it, iw in r_items:
            ig = _add_el(layer_legend, "g", {
                "data-legend-kind": it["kind"],
                "data-legend-label": it["label"],
                "data-legend-color": it["color"],
            })
            if it["kind"] == "relation":
                rel = it["relation_type"]
                col = it["color"]
                l_attr: Dict[str, Any] = {
                    "x1": _fmt(cx), "y1": _fmt(cy), "x2": _fmt(cx + 26 - _endpoint_trim(rel) * 0.5), "y2": _fmt(cy),
                    "stroke": col, "stroke-width": "2.0", "stroke-linecap": "round",
                }
                if _is_dashed_relation(rel):
                    l_attr["stroke-dasharray"] = "4,3"
                _add_el(ig, "line", l_attr)
                _draw_endpoint_marker(ig, rel, cx + 28, cy, 1.0, 0.0, col, is_start=False)
                if rel in ("bidirectional", "binding"):
                    _draw_endpoint_marker(ig, rel, cx, cy, -1.0, 0.0, col, is_start=True)
                tx = cx + 35.0
            else:
                col = it["color"]
                m = it.get("marker", "swatch")
                if m == "swatch":
                    _add_el(ig, "rect", {"x": _fmt(cx), "y": _fmt(cy - 6), "width": "12", "height": "12", "rx": "2", "fill": col})
                else:
                    _add_el(ig, "line", {"x1": _fmt(cx - 2), "y1": _fmt(cy), "x2": _fmt(cx + 14), "y2": _fmt(cy), "stroke": col, "stroke-width": "2"})
                    _draw_chart_marker(ig, m, cx + 6, cy, 4.0, col)
                tx = cx + 19.0
            _add_el(ig, "text", {
                "x": _fmt(tx), "y": _fmt(cy + 3.6),
                "font-family": font_family, "font-size": "10.2", "fill": palette["ink"],
            }, it["label"])
            cx += iw

    return box_h


# ---------------------------------------------------------------------------
# CREATE MODE Main Entrypoint
# ---------------------------------------------------------------------------

def _choose_zone_header_rects(
    zone_boxes: Dict[str, Dict[str, Any]],
    node_boxes: Dict[str, Dict[str, float]],
    edges: List[Dict[str, Any]],
) -> None:
    """Pick header pill placement (top-left/top-right/bottom-left/bottom-right) minimizing arrow crossings."""
    segs: List[Tuple[float, float, float, float]] = []
    for e in edges:
        s, t = e.get("source", ""), e.get("target", "")
        if s in node_boxes and t in node_boxes and s != t:
            sb, tb = node_boxes[s], node_boxes[t]
            segs.append((sb["x"] + sb["w"] / 2.0, sb["y"] + sb["h"] / 2.0, tb["x"] + tb["w"] / 2.0, tb["y"] + tb["h"] / 2.0))

    n_rects = list(node_boxes.values())
    for zid, zb in zone_boxes.items():
        z = zb.get("zone", {})
        zstyle = str(z.get("zone_style") or "").lower()
        x, y, w, h = zb["x"], zb["y"], zb["w"], zb["h"]
        z_lbl = str(z.get("label", zid))
        pw = min(w - 24.0, estimate_text_width(z_lbl, 10.6, bold=True) + 20.0)
        ph = 20.5
        top_y = y + 8.0
        bot_y = y + h - (38.0 if zstyle == "membrane_bilayer" else 28.0)
        candidates = [
            ("top_left", 0.0, {"x": x + 12.0, "y": top_y, "w": pw, "h": ph}),
            ("top_right", 0.3, {"x": x + w - pw - 12.0, "y": top_y, "w": pw, "h": ph}),
            ("bottom_left", 0.8, {"x": x + 12.0, "y": bot_y, "w": pw, "h": ph}),
            ("bottom_right", 1.0, {"x": x + w - pw - 12.0, "y": bot_y, "w": pw, "h": ph}),
        ]
        best_rect = candidates[0][2]
        best_score = float("inf")
        for _, pref_pen, rect in candidates:
            sc = pref_pen
            for sx, sy, ex, ey in segs:
                if _seg_intersects_rect(sx, sy, ex, ey, rect, margin=6.0):
                    sc += 100.0
            r_tup = (rect["x"], rect["y"], rect["x"] + rect["w"], rect["y"] + rect["h"])
            for nb in n_rects:
                n_tup = (nb["x"], nb["y"], nb["x"] + nb["w"], nb["y"] + nb["h"])
                if _rect_overlaps(r_tup, n_tup, pad=3.0):
                    sc += 500.0
            if sc < best_score:
                best_score = sc
                best_rect = rect
        zb["header_rect"] = best_rect


def _draw_zone_compartment(
    zg: ET.Element,
    zb: Dict[str, Any],
    z: Dict[str, Any],
    z_pal: Dict[str, str],
    font_family: str,
) -> None:
    """Render a compartment/zone container with publication-grade biological organelles."""
    zstyle = str(z.get("zone_style") or "").lower()
    x, y, w, h = zb["x"], zb["y"], zb["w"], zb["h"]

    bio_defaults = {
        "membrane_bilayer": {"fill": "#FAFBFD", "stroke": "#C68B17", "title_bg": "#FBE8B8", "title_ink": "#6B4400"},
        "nucleus": {"fill": "#F4F0FA", "stroke": "#7358B5", "title_bg": "#E7DEF8", "title_ink": "#3B2870"},
        "mitochondrion": {"fill": "#FDF2F3", "stroke": "#BA4656", "title_bg": "#FADCE0", "title_ink": "#7A1F2E"},
        "extracellular": {"fill": "#F2F8FD", "stroke": "#5B9BD5", "title_bg": "#D9ECF9", "title_ink": "#1A4D7C"},
        "cytoplasm": {"fill": "#F7FAF8", "stroke": "#6EA38B", "title_bg": "#DCF0E6", "title_ink": "#1C543E"},
    }
    pal_eff = bio_defaults.get(zstyle, z_pal)
    z_fill = str(z.get("fill") or pal_eff["fill"])
    z_stroke = str(z.get("stroke") or pal_eff["stroke"])
    z_title_bg = str(z.get("title_bg") or pal_eff["title_bg"])
    z_title_ink = str(z.get("title_ink") or pal_eff["title_ink"])

    if zstyle == "membrane_bilayer":
        # Clean upper compartment + authentic horizontal phospholipid bilayer ribbon along lower boundary!
        strip_h = 18.0
        sy = y + h - strip_h
        _add_el(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h - strip_h / 2.0),
            "rx": "10", "ry": "10", "fill": z_fill, "stroke": "#D8C28B", "stroke-width": "1.1", "stroke-dasharray": "5,3",
        })
        # Horizontal lipid bilayer strip across the compartment boundary
        _add_el(zg, "rect", {
            "x": _fmt(x), "y": _fmt(sy + 2.0), "width": _fmt(w), "height": _fmt(strip_h - 4.0),
            "rx": "5", "fill": "#FDF3D7", "stroke": z_stroke, "stroke-width": "0.9",
        })
        bilayer_g = _add_el(zg, "g", {"data-bio-accent": "phospholipid-bilayer", "opacity": "0.92"})
        mid_by = sy + strip_h / 2.0
        step = 10.0
        px = x + 7.0
        while px <= x + w - 7.0:
            _add_el(bilayer_g, "line", {"x1": _fmt(px - 1.3), "y1": _fmt(sy + 4.5), "x2": _fmt(px - 1.6), "y2": _fmt(mid_by - 0.8), "stroke": z_stroke, "stroke-width": "0.85"})
            _add_el(bilayer_g, "line", {"x1": _fmt(px + 1.3), "y1": _fmt(sy + 4.5), "x2": _fmt(px + 1.6), "y2": _fmt(mid_by - 0.8), "stroke": z_stroke, "stroke-width": "0.85"})
            _add_el(bilayer_g, "circle", {"cx": _fmt(px), "cy": _fmt(sy + 2.8), "r": "2.8", "fill": "#F3C653", "stroke": z_stroke, "stroke-width": "0.7"})
            _add_el(bilayer_g, "line", {"x1": _fmt(px - 1.3), "y1": _fmt(sy + strip_h - 4.5), "x2": _fmt(px - 1.6), "y2": _fmt(mid_by + 0.8), "stroke": z_stroke, "stroke-width": "0.85"})
            _add_el(bilayer_g, "line", {"x1": _fmt(px + 1.3), "y1": _fmt(sy + strip_h - 4.5), "x2": _fmt(px + 1.6), "y2": _fmt(mid_by + 0.8), "stroke": z_stroke, "stroke-width": "0.85"})
            _add_el(bilayer_g, "circle", {"cx": _fmt(px), "cy": _fmt(sy + strip_h - 2.8), "r": "2.8", "fill": "#F3C653", "stroke": z_stroke, "stroke-width": "0.7"})
            px += step
    elif zstyle == "nucleus":
        # True double-membrane nuclear envelope with crisp nuclear pore gaps
        rx_n = min(h * 0.28, 30.0)
        _add_el(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": _fmt(rx_n), "ry": _fmt(rx_n), "fill": z_fill, "stroke": z_stroke,
            "stroke-width": "2.0", "stroke-dasharray": "22,6",
        })
        _add_el(zg, "rect", {
            "x": _fmt(x + 4.8), "y": _fmt(y + 4.8), "width": _fmt(max(10.0, w - 9.6)), "height": _fmt(max(10.0, h - 9.6)),
            "rx": _fmt(max(10.0, rx_n - 4.8)), "ry": _fmt(max(10.0, rx_n - 4.8)), "fill": "none", "stroke": z_stroke,
            "stroke-width": "1.2", "stroke-dasharray": "22,6", "stroke-opacity": "0.78",
            "data-bio-accent": "nuclear-inner-envelope",
        })
    elif zstyle == "mitochondrion":
        # True rounded double-membrane mitochondrion capsule + symmetrical interior cristae folds!
        rx_m = min(h * 0.38, 42.0)
        _add_el(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": _fmt(rx_m), "ry": _fmt(rx_m), "fill": z_fill, "stroke": z_stroke, "stroke-width": "2.0",
        })
        pad = 6.5
        ix, iy, iw, ih = x + pad, y + pad, max(12.0, w - 2 * pad), max(12.0, h - 2 * pad)
        rx_in = max(12.0, rx_m - pad)
        _add_el(zg, "rect", {
            "x": _fmt(ix), "y": _fmt(iy), "width": _fmt(iw), "height": _fmt(ih),
            "rx": _fmt(rx_in), "ry": _fmt(rx_in), "fill": "#FCE7EA", "fill-opacity": "0.48",
            "stroke": z_stroke, "stroke-width": "1.2", "stroke-opacity": "0.70",
            "data-bio-accent": "mitochondrial-inner-membrane",
        })
        cr_parts: List[str] = []
        cy = iy + max(24.0, rx_in * 0.65)
        while cy < iy + ih - max(24.0, rx_in * 0.65) - 10.0:
            cr_parts.append(f"M {_fmt(ix + 1.0)} {_fmt(cy)} C {_fmt(ix + 18.0)} {_fmt(cy + 1.5)}, {_fmt(ix + 18.0)} {_fmt(cy + 10.5)}, {_fmt(ix + 1.0)} {_fmt(cy + 12.0)}")
            cr_parts.append(f"M {_fmt(ix + iw - 1.0)} {_fmt(cy)} C {_fmt(ix + iw - 18.0)} {_fmt(cy + 1.5)}, {_fmt(ix + iw - 18.0)} {_fmt(cy + 10.5)}, {_fmt(ix + iw - 1.0)} {_fmt(cy + 12.0)}")
            cy += 22.0
        if cr_parts:
            _add_el(zg, "path", {
                "d": " ".join(cr_parts), "fill": z_fill, "fill-opacity": "0.70",
                "stroke": z_stroke, "stroke-width": "1.1", "stroke-opacity": "0.52",
                "data-bio-accent": "mitochondrial-cristae",
            })
    else:
        r_attr = {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": "10", "ry": "10", "fill": z_fill, "stroke": z_stroke, "stroke-width": "1.4",
        }
        if z.get("dashed", True):
            r_attr["stroke-dasharray"] = "6,3"
        _add_el(zg, "rect", r_attr)

    # Header pill placed at optimal non-crossing corner computed by _choose_zone_header_rects!
    z_lbl = str(z.get("label", zb.get("zone", {}).get("id", "")))
    hr = zb.get("header_rect") or {
        "x": x + 12.0, "y": y + 8.0,
        "w": min(w - 24.0, estimate_text_width(z_lbl, 10.6, bold=True) + 20.0), "h": 20.5,
    }
    _add_el(zg, "rect", {
        "x": _fmt(hr["x"]), "y": _fmt(hr["y"]),
        "width": _fmt(hr["w"]), "height": _fmt(hr["h"]), "rx": "5",
        "fill": z_title_bg, "stroke": z_stroke, "stroke-width": "0.85",
        "data-zone-header": "true",
    })
    _add_el(zg, "text", {
        "x": _fmt(hr["x"] + hr["w"] / 2.0), "y": _fmt(hr["y"] + 13.8),
        "text-anchor": "middle", "font-family": font_family, "font-size": "10.6", "font-weight": "700", "fill": z_title_ink,
    }, z_lbl)


def _ptm_badges_total_width(ptm_raw: Any) -> float:
    if not ptm_raw:
        return 0.0
    badges = [str(p).strip() for p in (ptm_raw if isinstance(ptm_raw, (list, tuple)) else [ptm_raw]) if str(p).strip()]
    if not badges:
        return 0.0
    total = 4.0
    for btxt in badges[:3]:
        total += max(20.0, estimate_text_width(btxt, 8.8, bold=True) + 11.0) + 4.0
    return total


def _draw_ptm_badges(
    ng: ET.Element,
    ptm_raw: Any,
    box: Dict[str, float],
    font_family: str,
) -> None:
    """Draw BioRender-style floating PTM badges (+P Ser555, Ub, Ac, Me) at top-right of a node."""
    if not ptm_raw:
        return
    badges = [str(p).strip() for p in (ptm_raw if isinstance(ptm_raw, (list, tuple)) else [ptm_raw]) if str(p).strip()]
    if not badges:
        return
    cursor_right = box["x"] + box["w"] - 4.0
    for bi, btxt in enumerate(badges[:3]):
        low = btxt.lower()
        if any(k in low for k in ("+p", "ser", "thr", "tyr", "phos", "磷酸化")) or btxt == "P":
            bg, bd, ink = "#FEF08A", "#B45309", "#713F12"
        elif low.startswith("ub") or "泛素" in low:
            bg, bd, ink = "#E9D5FF", "#7E22CE", "#4C1D95"
        elif low.startswith("ac") or "乙酰" in low:
            bg, bd, ink = "#CCFBF1", "#0F766E", "#134E4A"
        elif low.startswith("me") or "甲基" in low:
            bg, bd, ink = "#FFE4E6", "#BE123C", "#881337"
        else:
            bg, bd, ink = "#E0F2FE", "#0369A1", "#0C4A6E"
        fs = 8.8
        pw = max(20.0, estimate_text_width(btxt, fs, bold=True) + 11.0)
        ph = 15.5
        px = cursor_right - pw
        py = box["y"] - ph * 0.55
        pg = _add_el(ng, "g", {"data-ptm-badge": "true"})
        _add_el(pg, "rect", {
            "x": _fmt(px), "y": _fmt(py), "width": _fmt(pw), "height": _fmt(ph),
            "rx": _fmt(ph / 2.0), "ry": _fmt(ph / 2.0),
            "fill": bg, "stroke": bd, "stroke-width": "1.1",
        })
        _add_el(pg, "text", {
            "x": _fmt(px + pw / 2.0), "y": _fmt(py + 11.0),
            "text-anchor": "middle", "font-family": font_family,
            "font-size": _fmt(fs), "font-weight": "700", "fill": ink,
            "data-ptm-badge": "true",
        }, btxt)
        cursor_right = px - 4.0


def build_svg_from_spec(spec_raw: Dict[str, Any], out_svg_path: Path) -> Dict[str, Any]:
    """Generate a publication-grade layered editable SVG + provenance metadata from spec."""
    spec = normalize_diagram_spec(spec_raw)
    palette = get_palette(spec.get("palette"))
    preset = JOURNAL_PRESETS.get(spec.get("journal_preset", "default_publication"), JOURNAL_PRESETS["default_publication"])

    # Determine font stack & language strictly from VISIBLE diagram text (never file paths!)
    visible_parts = [spec.get("title", ""), spec.get("subtitle", ""), spec.get("source_citation", "")]
    for p in spec.get("panels", []):
        visible_parts.extend([p.get("title", ""), p.get("x_label", ""), p.get("y_label", "")])
        for z in p.get("zones", []):
            visible_parts.append(str(z.get("label", "")))
        for n in p.get("nodes", []):
            visible_parts.extend([str(n.get("label", "")), str(n.get("subtitle", "")), str(n.get("badge", ""))])
        for e in p.get("edges", []):
            visible_parts.append(str(e.get("label", "")))
    spec_text_sample = " ".join(visible_parts)
    use_zh = has_cjk(spec_text_sample)
    font_family = resolve_font_family(spec_text_sample)

    panels = spec.get("panels", [])
    if not panels:
        panels = [{"id": "panel_a", "panel_label": "", "title": "", "kind": "schematic", "nodes": [], "edges": [], "zones": []}]

    # First pass: measure each panel's natural dimensions
    panel_layouts: List[Dict[str, Any]] = []
    for p in panels:
        if p.get("kind") == "chart":
            pw = float(p.get("width") or 460.0)
            ph = float(p.get("height") or 340.0)
            panel_layouts.append({"kind": "chart", "width": pw, "height": ph, "panel": p})
        else:
            lay = _layout_schematic_panel(p, 0.0, 0.0)
            lay["kind"] = "schematic"
            lay["panel"] = p
            panel_layouts.append(lay)

    # Multi-panel placement (horizontal / vertical / grid)
    panel_layout_mode = str(spec.get("panel_layout") or ("horizontal" if len(panels) == 2 else ("vertical" if len(panels) == 1 else "grid"))).lower()
    margin_x = 28.0
    header_h = 68.0 if spec.get("subtitle") else 48.0
    panel_header_h = 30.0
    panel_gap = 22.0

    panel_rects: List[Dict[str, float]] = []
    if len(panels) == 1:
        pl = panel_layouts[0]
        pw = max(pl["width"], 520.0)
        ph = pl["height"] + (panel_header_h if (panels[0].get("title") or panels[0].get("panel_label")) else 0.0)
        panel_rects.append({"x": margin_x, "y": header_h, "w": pw, "h": ph})
        body_w = pw + 2 * margin_x
        body_h = header_h + ph
    elif panel_layout_mode == "horizontal":
        max_ph = max(pl["height"] + panel_header_h for pl in panel_layouts)
        cx = margin_x
        for pl in panel_layouts:
            pw = pl["width"]
            panel_rects.append({"x": cx, "y": header_h, "w": pw, "h": max_ph})
            cx += pw + panel_gap
        body_w = cx - panel_gap + margin_x
        body_h = header_h + max_ph
    elif panel_layout_mode == "vertical":
        max_pw = max(pl["width"] for pl in panel_layouts)
        cy = header_h
        for pl in panel_layouts:
            ph = pl["height"] + panel_header_h
            panel_rects.append({"x": margin_x, "y": cy, "w": max_pw, "h": ph})
            cy += ph + panel_gap
        body_w = max_pw + 2 * margin_x
        body_h = cy - panel_gap
    else:
        # 2-column grid
        cols = int(spec.get("panel_cols") or 2)
        col_ws = [0.0] * cols
        row_hs: Dict[int, float] = defaultdict(float)
        for i, pl in enumerate(panel_layouts):
            c = i % cols
            r = i // cols
            col_ws[c] = max(col_ws[c], pl["width"])
            row_hs[r] = max(row_hs[r], pl["height"] + panel_header_h)
        for i, pl in enumerate(panel_layouts):
            c = i % cols
            r = i // cols
            px = margin_x + sum(col_ws[:c]) + c * panel_gap
            py = header_h + sum(row_hs[rr] for rr in range(r)) + r * panel_gap
            panel_rects.append({"x": px, "y": py, "w": col_ws[c], "h": row_hs[r]})
        body_w = margin_x * 2 + sum(col_ws) + (cols - 1) * panel_gap
        body_h = header_h + sum(row_hs.values()) + max(0, len(row_hs) - 1) * panel_gap

    # Ensure title fits cleanly inside canvas width
    title_w = estimate_text_width(spec["title"], 17.5, bold=True) + 2 * margin_x + 40.0
    canvas_w = round(max(body_w, title_w, 640.0), 1)
    if len(panels) == 1 and canvas_w > body_w:
        panel_rects[0]["w"] = canvas_w - 2 * margin_x

    # Build layered SVG root (xmlns emitted automatically via ET.register_namespace)
    root = _svg_el("svg", {
        "version": "1.1",
        "data-generator": "sci-diagram-studio/1.0",
        "data-palette": palette["name"],
        "data-journal-preset": spec.get("journal_preset", "default_publication"),
        "data-schematic-not-experimental-data": "true" if spec.get("schematic_not_experimental_data", True) else "false",
    })

    # Subtle reusable drop shadow filter (safe fallback if ignored by simple renderers)
    defs = _add_el(root, "defs")
    flt = _add_el(defs, "filter", {"id": "soft-shadow", "x": "-6%", "y": "-6%", "width": "114%", "height": "116%"})
    _add_el(flt, "feDropShadow", {"dx": "0", "dy": "1.5", "stdDeviation": "2.0", "flood-color": "#0F172A", "flood-opacity": "0.08"})

    layer_bg = _add_el(root, "g", {"id": "layer-background", "data-layer": "background"})
    layer_zones = _add_el(root, "g", {"id": "layer-zones", "data-layer": "zones"})
    layer_conn = _add_el(root, "g", {"id": "layer-connectors", "data-layer": "connectors"})
    layer_nodes = _add_el(root, "g", {"id": "layer-nodes", "data-layer": "nodes"})
    layer_charts = _add_el(root, "g", {"id": "layer-charts", "data-layer": "charts"})
    layer_ann = _add_el(root, "g", {"id": "layer-annotations", "data-layer": "annotations"})
    layer_legend = _add_el(root, "g", {"id": "layer-legend", "data-layer": "legend"})
    layer_title = _add_el(root, "g", {"id": "layer-title", "data-layer": "title"})

    # Placeholder background rect (height updated once legend/footer height is finalized)
    bg_rect = _add_el(layer_bg, "rect", {"id": "canvas-bg", "x": "0", "y": "0", "width": _fmt(canvas_w), "height": "600", "fill": palette["canvas"]})

    # Title & Subtitle
    _add_el(layer_title, "text", {
        "id": "figure-title", "x": _fmt(margin_x), "y": "30",
        "font-family": font_family, "font-size": "17.5", "font-weight": "700", "fill": palette["ink"],
    }, spec["title"])
    if spec.get("subtitle"):
        _add_el(layer_title, "text", {
            "id": "figure-subtitle", "x": _fmt(margin_x), "y": "50",
            "font-family": font_family, "font-size": "11.5", "fill": palette["muted_ink"],
        }, spec["subtitle"])
    _add_el(layer_bg, "line", {
        "x1": _fmt(margin_x), "y1": _fmt(header_h - 10),
        "x2": _fmt(canvas_w - margin_x), "y2": _fmt(header_h - 10),
        "stroke": palette["border_subtle"], "stroke-width": "1.0",
    })

    # Render each panel
    used_relations: List[str] = []
    chart_bindings: List[Dict[str, Any]] = []
    all_chart_legend_entries: List[Dict[str, Any]] = []
    provenance_entities: List[Dict[str, Any]] = []
    provenance_edges: List[Dict[str, Any]] = []
    provenance_zones: List[Dict[str, Any]] = []
    node_layout_summary: Dict[str, Dict[str, float]] = {}

    for pi, (p, pr) in enumerate(zip(panels, panel_rects)):
        show_panel_hdr = bool(p.get("title") or p.get("panel_label"))
        p_off_y = panel_header_h if show_panel_hdr else 0.0

        # Panel subtle card frame when multi-panel or titled
        if len(panels) > 1:
            _add_el(layer_bg, "rect", {
                "id": f"panel-frame-{p['id']}",
                "x": _fmt(pr["x"]), "y": _fmt(pr["y"]),
                "width": _fmt(pr["w"]), "height": _fmt(pr["h"]),
                "rx": "10", "fill": "#FFFFFF", "stroke": palette["border_subtle"], "stroke-width": "1.0",
            })

        if show_panel_hdr:
            hdr_x = pr["x"] + (14.0 if len(panels) > 1 else 2.0)
            hdr_y = pr["y"] + 21.0
            if p.get("panel_label"):
                _add_el(layer_title, "text", {
                    "id": f"panel-letter-{p['id']}", "x": _fmt(hdr_x), "y": _fmt(hdr_y),
                    "font-family": font_family, "font-size": "14", "font-weight": "700", "fill": palette["ink"],
                }, p["panel_label"])
                hdr_x += estimate_text_width(p["panel_label"], 14.0, bold=True) + 8.0
            if p.get("title"):
                _add_el(layer_title, "text", {
                    "id": f"panel-title-{p['id']}", "x": _fmt(hdr_x), "y": _fmt(hdr_y),
                    "font-family": font_family, "font-size": "12.5", "font-weight": "600", "fill": palette["ink"],
                }, p["title"])

        if p.get("kind") == "chart":
            cb = _render_chart_panel(
                layer_charts, p,
                pr["x"], pr["y"] + p_off_y, pr["w"], pr["h"] - p_off_y,
                palette, font_family,
            )
            chart_bindings.append(cb)
            all_chart_legend_entries.extend(cb.get("legend_entries", []))
        else:
            # Re-layout cleanly centered inside panel rect
            lay = _layout_schematic_panel(p, pr["x"], pr["y"] + p_off_y)
            extra_x = max(0.0, (pr["w"] - lay["width"]) / 2.0)
            extra_y = max(0.0, (pr["h"] - p_off_y - lay["height"]) / 2.0)
            if extra_x > 1.0 or extra_y > 1.0:
                for b in lay["node_boxes"].values():
                    b["x"] = round(b["x"] + extra_x, 1)
                    b["y"] = round(b["y"] + extra_y, 1)
                for zb in lay["zone_boxes"].values():
                    zb["x"] = round(zb["x"] + extra_x, 1)
                    zb["y"] = round(zb["y"] + extra_y, 1)

            # Choose header-safe zone pill placement BEFORE drawing zones & routing edges!
            _choose_zone_header_rects(lay["zone_boxes"], lay["node_boxes"], p.get("edges", []))

            # Draw zones (parent zones first so child zones sit cleanly on top)
            zone_items = sorted(lay["zone_boxes"].items(), key=lambda kv: (0 if kv[1].get("is_parent") else 1, kv[0]))
            for zi, (zid, zb) in enumerate(zone_items):
                z = zb["zone"]
                z_pal = palette["zones"][zi % len(palette["zones"])]
                zg = _add_el(layer_zones, "g", {
                    "id": f"zone-{zid}",
                    "data-zone-id": zid,
                    "data-zone-style": str(z.get("zone_style", "default")),
                    "data-parent-zone": str(z.get("parent_zone", "")),
                    "data-source-ref": str(z.get("source_ref", "")),
                })
                _draw_zone_compartment(zg, zb, z, z_pal, font_family)
                z_lbl = str(z.get("label", zid))
                provenance_zones.append({
                    "zone_id": zid, "label": z_lbl, "panel_id": p["id"],
                    "zone_style": str(z.get("zone_style", "default")),
                    "parent_zone": z.get("parent_zone", ""),
                    "source_ref": z.get("source_ref", ""),
                })

            # Tag nodes carrying top-right PTM badges so N-side incoming ports avoid badges
            for n in p.get("nodes", []):
                if n.get("ptm_badge") and n["id"] in lay["node_boxes"]:
                    lay["node_boxes"][n["id"]]["has_ptm"] = True
                    lay["node_boxes"][n["id"]]["ptm_span_w"] = _ptm_badges_total_width(n["ptm_badge"])

            # Draw connectors (behind nodes)
            routed = _route_and_draw_edges(
                layer_conn,
                p.get("edges", []),
                lay["node_boxes"],
                palette,
                lay["is_vertical"],
                (pr["x"], pr["y"], pr["x"] + pr["w"], pr["y"] + pr["h"]),
                font_family,
                zone_boxes=lay["zone_boxes"],
            )
            for rr in routed:
                if rr["relation_type"] not in used_relations:
                    used_relations.append(rr["relation_type"])
                rr["panel_id"] = p["id"]
                provenance_edges.append(rr)

            # Draw nodes (on top of zones & connectors)
            for n in p.get("nodes", []):
                nid = n["id"]
                b = lay["node_boxes"][nid]
                m = lay["measured"][nid]
                node_layout_summary[nid] = b
                role = n.get("role", "process")
                r_style = palette["roles"].get(role, palette["roles"]["neutral"])
                fill = str(n.get("fill") or r_style["fill"])
                stroke = str(n.get("stroke") or r_style["stroke"])
                ink = str(n.get("ink") or pick_legible_text_color(fill, dark=r_style["ink"]))

                ng = _add_el(layer_nodes, "g", {
                    "id": f"node-{nid}",
                    "data-node-id": nid,
                    "data-role": role,
                    "data-zone-id": str(n.get("zone_id", "")),
                    "data-panel-id": p["id"],
                    "data-label": n["label"],
                    "data-source-ref": json.dumps(n.get("source_ref", ""), ensure_ascii=False) if isinstance(n.get("source_ref"), dict) else str(n.get("source_ref", "")),
                    "filter": "url(#soft-shadow)",
                })
                _draw_node_shape(ng, m["shape"], b["x"], b["y"], b["w"], b["h"], fill, stroke, stroke_width=1.8)

                # Vertical centering of wrapped main + subtitle + optional badge
                line_h_main = m["fs_main"] * 1.28
                line_h_sub = m["fs_sub"] * 1.24
                total_h = len(m["main_lines"]) * line_h_main
                if m["sub_lines"]:
                    total_h += 4.0 + len(m["sub_lines"]) * line_h_sub
                if m["badge"]:
                    total_h += 17.0
                top_extra = 6.0 if m["shape"] == "cylinder" else 0.0
                cur_y = b["y"] + top_extra + (b["h"] - top_extra - total_h) / 2.0 + m["fs_main"] * 0.85
                cx = b["x"] + b["w"] / 2.0

                for li, ln in enumerate(m["main_lines"]):
                    _add_el(ng, "text", {
                        "id": f"text-{nid}-main-{li}" if li == 0 else f"text-{nid}-main-{li}",
                        "x": _fmt(cx), "y": _fmt(cur_y),
                        "text-anchor": "middle", "font-family": font_family,
                        "font-size": _fmt(m["fs_main"]), "font-weight": "700", "fill": ink,
                        "data-text-role": "node-label",
                    }, ln)
                    cur_y += line_h_main

                if m["sub_lines"]:
                    cur_y += 2.5
                    sub_ink = mix_hex(ink, fill, 0.22)
                    for si_ln, sln in enumerate(m["sub_lines"]):
                        _add_el(ng, "text", {
                            "id": f"text-{nid}-sub-{si_ln}",
                            "x": _fmt(cx), "y": _fmt(cur_y),
                            "text-anchor": "middle", "font-family": font_family,
                            "font-size": _fmt(m["fs_sub"]), "fill": sub_ink,
                            "data-text-role": "node-subtitle",
                        }, sln)
                        cur_y += line_h_sub

                if m["badge"]:
                    bw = min(b["w"] - 16.0, estimate_text_width(m["badge"], 9.0, bold=True) + 12.0)
                    by = b["y"] + b["h"] - 19.0
                    _add_el(ng, "rect", {
                        "x": _fmt(cx - bw / 2.0), "y": _fmt(by),
                        "width": _fmt(bw), "height": "14.5", "rx": "7",
                        "fill": stroke, "fill-opacity": "0.14",
                    })
                    _add_el(ng, "text", {
                        "x": _fmt(cx), "y": _fmt(by + 10.5),
                        "text-anchor": "middle", "font-family": font_family,
                        "font-size": "9.0", "font-weight": "600", "fill": ink,
                    }, m["badge"])

                if n.get("ptm_badge"):
                    _draw_ptm_badges(ng, n["ptm_badge"], b, font_family)

                provenance_entities.append({
                    "node_id": nid,
                    "label": n["label"],
                    "subtitle": n.get("subtitle", ""),
                    "badge": n.get("badge", ""),
                    "role": role,
                    "zone_id": n.get("zone_id", ""),
                    "panel_id": p["id"],
                    "source_ref": n.get("source_ref", ""),
                    "bbox": b,
                })

    # Optional explicit callout annotations
    cur_bottom = body_h + 16.0
    for ai, ann in enumerate(spec.get("annotations", [])):
        if isinstance(ann, str):
            ann = {"text": ann}
        txt = str(ann.get("text", "")).strip()
        if not txt:
            continue
        ax = float(ann.get("x", margin_x))
        ay = float(ann.get("y", cur_bottom))
        aw = float(ann.get("w", canvas_w - 2 * margin_x))
        lines = wrap_text(txt, aw - 22.0, 10.0, bold=False, max_lines=3)
        ah = max(26.0, len(lines) * 14.0 + 12.0)
        ag = _add_el(layer_ann, "g", {"id": f"annotation-{ai + 1}", "data-annotation": "true"})
        _add_el(ag, "rect", {
            "x": _fmt(ax), "y": _fmt(ay), "width": _fmt(aw), "height": _fmt(ah),
            "rx": "6", "fill": "#FFFBEB", "stroke": "#D69E2E", "stroke-width": "1.0",
        })
        for li, ln in enumerate(lines):
            _add_el(ag, "text", {
                "x": _fmt(ax + 12), "y": _fmt(ay + 16 + li * 14),
                "font-family": font_family, "font-size": "10.0", "fill": "#5F3D0B",
            }, ln)
        if "y" not in ann:
            cur_bottom += ah + 10.0

    # Synchronized Legend Bar
    legend_cfg = spec.get("legend")
    show_legend = True if legend_cfg is None else (bool(legend_cfg.get("auto", True)) if isinstance(legend_cfg, dict) else bool(legend_cfg))
    if show_legend and (used_relations or all_chart_legend_entries):
        leg_h = _render_legend_bar(
            layer_legend,
            margin_x, cur_bottom, canvas_w - 2 * margin_x,
            used_relations, all_chart_legend_entries,
            palette, font_family, use_zh,
        )
        cur_bottom += leg_h + 12.0

    # Provenance / Schematic Integrity Footer
    footer_parts: List[str] = []
    if spec.get("schematic_not_experimental_data", True) and not chart_bindings:
        footer_parts.append("示意图声明：概念/机制结构图（非实验原始数据曲线）" if use_zh else "Schematic note: conceptual/mechanism diagram (not raw experimental plot)")
    elif chart_bindings:
        srcs = ", ".join(Path(cb["data_source"]).name for cb in chart_bindings if cb.get("data_source"))
        footer_parts.append(f"数据绑定来源：{srcs}" if use_zh else f"Data-bound source: {srcs}")
    if spec.get("source_citation"):
        footer_parts.append(str(spec["source_citation"]))
    if footer_parts:
        _add_el(layer_ann, "text", {
            "id": "figure-provenance-footer",
            "x": _fmt(margin_x), "y": _fmt(cur_bottom + 12),
            "font-family": font_family, "font-size": "9.2", "fill": palette["muted_ink"],
        }, " | ".join(footer_parts))
        cur_bottom += 24.0

    canvas_h = round(cur_bottom + 12.0, 1)
    bg_rect.set("height", _fmt(canvas_h))

    # Set physical mm dimensions matching journal preset while preserving exact viewBox pixel space!
    phys_w_mm = preset["width_mm"]
    phys_h_mm = round(phys_w_mm * (canvas_h / canvas_w), 2)
    root.set("width", f"{phys_w_mm:.1f}mm")
    root.set("height", f"{phys_h_mm:.1f}mm")
    root.set("viewBox", f"0 0 {_fmt(canvas_w)} {_fmt(canvas_h)}")

    # Serialize pretty XML
    ET.indent(root, space="  ")
    svg_xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    atomic_write_text(out_svg_path, svg_xml)

    return {
        "mode": "create",
        "svg_path": str(out_svg_path),
        "svg_sha256": sha256_file(out_svg_path),
        "viewBox": [0, 0, canvas_w, canvas_h],
        "physical_mm": {"width_mm": phys_w_mm, "height_mm": phys_h_mm},
        "palette": palette["name"],
        "journal_preset": spec.get("journal_preset", "default_publication"),
        "font_family": font_family,
        "schematic_not_experimental_data": spec.get("schematic_not_experimental_data", True),
        "entities": provenance_entities,
        "edges": provenance_edges,
        "zones": provenance_zones,
        "used_relations": used_relations,
        "chart_bindings": chart_bindings,
        "legend_items": [
            {"kind": "relation", "relation_type": r, "color": palette["relations"].get(r, palette["ink"])}
            for r in used_relations
        ] + all_chart_legend_entries,
        "change_records": [
            {
                "op_id": "create_initial",
                "action": "create_editable_svg",
                "target_id": out_svg_path.name,
                "before": None,
                "after": f"{len(provenance_entities)} nodes, {len(provenance_edges)} edges, {len(provenance_zones)} zones, {len(chart_bindings)} charts",
                "reason": "Generated layered editable scientific schematic from verified source spec.",
                "source_ref": spec.get("source_citation", "source_materials"),
                "status": "applied",
            }
        ],
    }


# ---------------------------------------------------------------------------
# EDIT MODE: Non-Destructive Surgical SVG Editor + Preservation Proofs
# ---------------------------------------------------------------------------

def _snapshot_group_hashes(root: ET.Element) -> Dict[str, str]:
    hashes: Dict[str, str] = {}
    for elem in root.iter():
        if strip_ns(elem.tag) == "g" and elem.attrib.get("id"):
            hashes[elem.attrib["id"]] = canonical_xml_hash(elem)
    return hashes


def _find_by_id_or_data(root: ET.Element, target_id: str) -> Optional[ET.Element]:
    if not target_id:
        return None
    candidates = {target_id, f"node-{target_id}", f"edge-{target_id}", f"zone-{target_id}"}
    for elem in root.iter():
        eid = elem.attrib.get("id", "")
        if eid in candidates:
            return elem
        for attr in ("data-node-id", "data-edge-id", "data-zone-id"):
            if elem.attrib.get(attr) == target_id:
                return elem
    return None


def _get_parent_map(root: ET.Element) -> Dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in list(parent)}


def _set_style_attr(elem: ET.Element, key: str, val: str) -> None:
    st = elem.attrib.get("style", "")
    if st and f"{key}:" in st:
        parts = [p.strip() for p in st.split(";") if p.strip()]
        new_parts = []
        replaced = False
        for p in parts:
            if ":" in p and p.split(":", 1)[0].strip().lower() == key.lower():
                new_parts.append(f"{key}:{val}")
                replaced = True
            else:
                new_parts.append(p)
        if not replaced:
            new_parts.append(f"{key}:{val}")
        elem.set("style", ";".join(new_parts))
    else:
        elem.set(key, val)


def _estimate_elem_bbox(elem: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    tag = strip_ns(elem.tag)
    if tag == "rect":
        try:
            x = float(elem.attrib.get("x", 0))
            y = float(elem.attrib.get("y", 0))
            w = float(elem.attrib.get("width", 0))
            h = float(elem.attrib.get("height", 0))
            return (x, y, x + w, y + h)
        except ValueError:
            return None
    if tag == "circle":
        try:
            cx, cy, r = float(elem.attrib.get("cx", 0)), float(elem.attrib.get("cy", 0)), float(elem.attrib.get("r", 0))
            return (cx - r, cy - r, cx + r, cy + r)
        except ValueError:
            return None
    if tag == "ellipse":
        try:
            cx, cy = float(elem.attrib.get("cx", 0)), float(elem.attrib.get("cy", 0))
            rx, ry = float(elem.attrib.get("rx", 0)), float(elem.attrib.get("ry", 0))
            return (cx - rx, cy - ry, cx + rx, cy + ry)
        except ValueError:
            return None
    if tag == "polygon":
        pts_str = elem.attrib.get("points", "")
        nums = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?", pts_str)]
        if len(nums) >= 4:
            xs = nums[0::2]
            ys = nums[1::2]
            return (min(xs), min(ys), max(xs), max(ys))
    if tag == "g":
        boxes = [b for ch in list(elem) if (b := _estimate_elem_bbox(ch)) is not None]
        if boxes:
            return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    return None


def _parse_translate(transform: str) -> Tuple[float, float]:
    m = re.search(r"translate\(\s*([+-]?\d+(?:\.\d+)?)(?:[\s,]+([+-]?\d+(?:\.\d+)?))?\s*\)", transform or "")
    if not m:
        return 0.0, 0.0
    return float(m.group(1)), float(m.group(2) or 0.0)


def _apply_translate(elem: ET.Element, dx: float, dy: float) -> None:
    cur = elem.attrib.get("transform", "")
    ox, oy = _parse_translate(cur)
    nx, ny = ox + dx, oy + dy
    new_tr = f"translate({_fmt(nx)}, {_fmt(ny)})"
    if re.search(r"translate\([^)]*\)", cur):
        elem.set("transform", re.sub(r"translate\([^)]*\)", new_tr, cur, count=1))
    elif cur.strip():
        elem.set("transform", f"{cur.strip()} {new_tr}")
    else:
        elem.set("transform", new_tr)


def _find_or_create_layer(root: ET.Element, layer_id: str, data_layer: str) -> ET.Element:
    for ch in list(root):
        if strip_ns(ch.tag) == "g" and (ch.attrib.get("id") == layer_id or ch.attrib.get("data-layer") == data_layer):
            return ch
    return _add_el(root, "g", {"id": layer_id, "data-layer": data_layer})


def edit_svg_from_spec(spec_raw: Dict[str, Any], out_svg_path: Path) -> Dict[str, Any]:
    """Perform surgical, source-preserving edits on an existing SVG and compute preservation proofs."""
    spec = normalize_diagram_spec(spec_raw)
    starting_svg_str = spec.get("starting_svg")
    if not starting_svg_str or not Path(starting_svg_str).exists():
        raise FileNotFoundError(f"starting_svg not found: {starting_svg_str}")

    starting_path = Path(starting_svg_str)
    starting_sha = sha256_file(starting_path)
    raw_xml = starting_path.read_text(encoding="utf-8", errors="replace")
    root = ET.fromstring(raw_xml)
    if strip_ns(root.tag) != "svg":
        raise ValueError(f"Expected <svg> root in {starting_path}, found <{strip_ns(root.tag)}>")

    pre_hashes = _snapshot_group_hashes(root)
    palette = get_palette(spec.get("palette"))
    font_family = resolve_font_family(raw_xml + json.dumps(spec, ensure_ascii=False))

    intended_targets: List[str] = []
    change_records: List[Dict[str, Any]] = []
    global_ops_used = False

    def _register_intended(elem: Optional[ET.Element]) -> None:
        if elem is None:
            return
        pmap = _get_parent_map(root)
        cur: Optional[ET.Element] = elem
        while cur is not None:
            if strip_ns(cur.tag) == "g" and cur.attrib.get("id"):
                gid = cur.attrib["id"]
                if gid not in intended_targets:
                    intended_targets.append(gid)
            cur = pmap.get(cur)

    for op in spec.get("operations", []):
        action = op.get("action", "")
        op_id = op.get("op_id", "op")
        tid = str(op.get("target_id", "") or "")
        reason = str(op.get("reason", ""))
        src_ref = op.get("source_ref", "")
        rec: Dict[str, Any] = {
            "op_id": op_id,
            "action": action,
            "target_id": tid,
            "before": None,
            "after": None,
            "reason": reason,
            "source_ref": src_ref,
            "status": "applied",
        }

        if action == "relabel_node":
            target = _find_by_id_or_data(root, tid)
            if target is None and op.get("old_value"):
                # Search by matching text
                ov = str(op["old_value"]).strip()
                pmap = _get_parent_map(root)
                for el in root.iter():
                    if strip_ns(el.tag) == "text" and "".join(el.itertext()).strip() == ov:
                        target = pmap.get(el) if strip_ns(pmap.get(el, el).tag) == "g" else el
                        break
            if target is None:
                rec["status"] = "skipped_not_found"
                rec["reason"] = f"Target '{tid}' not found."
                change_records.append(rec)
                continue
            _register_intended(target)
            new_lbl = str(op.get("new_value") or op.get("label") or "")
            new_sub = op.get("subtitle")
            text_els = [el for el in target.iter() if strip_ns(el.tag) == "text"]
            main_els = [el for el in text_els if el.attrib.get("data-text-role") == "node-label"] or text_els[:1]
            sub_els = [el for el in text_els if el.attrib.get("data-text-role") == "node-subtitle"]
            before_txt = " / ".join("".join(e.itertext()).strip() for e in main_els)
            rec["before"] = before_txt
            if main_els and new_lbl:
                fs = float(re.match(r"[\d.]+", main_els[0].attrib.get("font-size", "12.5")).group(0)) if re.match(r"[\d.]+", main_els[0].attrib.get("font-size", "12.5")) else 12.5
                main_els[0].text = new_lbl
                for extra in main_els[1:]:
                    extra.text = ""
                # Auto-expand enclosing rect if new label is wider than box!
                body_rect = next((el for el in target.iter() if strip_ns(el.tag) == "rect" and el.attrib.get("data-shape-body") == "true"), None)
                if body_rect is None:
                    body_rect = next((el for el in target.iter() if strip_ns(el.tag) == "rect"), None)
                if body_rect is not None:
                    cur_w = float(body_rect.attrib.get("width", 120))
                    cur_x = float(body_rect.attrib.get("x", 0))
                    need_w = estimate_text_width(new_lbl, fs, bold=True) + 32.0
                    if need_w > cur_w:
                        delta = need_w - cur_w
                        body_rect.set("x", _fmt(cur_x - delta / 2.0))
                        body_rect.set("width", _fmt(need_w))
            if new_sub is not None and sub_els:
                sub_els[0].text = str(new_sub)
                for extra in sub_els[1:]:
                    extra.text = ""
            if target.attrib.get("data-label") is not None and new_lbl:
                target.set("data-label", new_lbl)
            if src_ref:
                target.set("data-source-ref", str(src_ref))
            rec["after"] = new_lbl + (f" | {new_sub}" if new_sub else "")
            change_records.append(rec)

        elif action == "replace_text":
            old_v = str(op.get("old_value") or "")
            new_v = str(op.get("new_value") or "")
            scope = _find_by_id_or_data(root, tid) if tid else root
            if scope is None:
                rec["status"] = "skipped_not_found"
                change_records.append(rec)
                continue
            hits = 0
            for el in scope.iter():
                if strip_ns(el.tag) in ("text", "tspan") and el.text and old_v in el.text:
                    el.text = el.text.replace(old_v, new_v)
                    _register_intended(el)
                    hits += 1
            rec["before"] = old_v
            rec["after"] = new_v
            rec["occurrences_replaced"] = hits
            if hits == 0:
                rec["status"] = "skipped_not_found"
            change_records.append(rec)

        elif action == "update_style":
            target = _find_by_id_or_data(root, tid)
            if target is None:
                rec["status"] = "skipped_not_found"
                change_records.append(rec)
                continue
            _register_intended(target)
            styles = op.get("styles") or {k: op[k] for k in ("fill", "stroke", "stroke-width", "opacity", "font-size", "font-weight") if k in op}
            before_st = {}
            shape_targets = [el for el in target.iter() if el.attrib.get("data-shape-body") == "true" or el.attrib.get("data-edge-path") == "true"]
            if not shape_targets:
                shape_targets = [el for el in target.iter() if strip_ns(el.tag) in ("rect", "path", "polygon", "circle", "ellipse", "line")] or [target]
            for st_el in shape_targets:
                for k, v in styles.items():
                    before_st[k] = st_el.attrib.get(k)
                    _set_style_attr(st_el, k, str(v))
            # Keep text contrast legible if fill changed
            if "fill" in styles:
                new_ink = pick_legible_text_color(str(styles["fill"]))
                for te in target.iter():
                    if strip_ns(te.tag) == "text":
                        _set_style_attr(te, "fill", new_ink)
            rec["before"] = before_st
            rec["after"] = styles
            change_records.append(rec)

        elif action == "apply_palette":
            pal_name = str(op.get("palette") or op.get("new_value") or "okabe_ito_colorblind")
            pal = get_palette(pal_name)
            global_ops_used = True
            updated_n = 0
            for el in root.iter():
                if strip_ns(el.tag) == "g" and el.attrib.get("data-node-id"):
                    role = el.attrib.get("data-role", "neutral")
                    rs = pal["roles"].get(role, pal["roles"]["neutral"])
                    for ch in el.iter():
                        if ch.attrib.get("data-shape-body") == "true" or strip_ns(ch.tag) in ("rect", "polygon", "ellipse"):
                            if ch.attrib.get("fill") not in (None, "none"):
                                _set_style_attr(ch, "fill", rs["fill"])
                            if ch.attrib.get("stroke") not in (None, "none"):
                                _set_style_attr(ch, "stroke", rs["stroke"])
                        elif strip_ns(ch.tag) == "text":
                            _set_style_attr(ch, "fill", rs["ink"])
                    _register_intended(el)
                    updated_n += 1
                elif strip_ns(el.tag) == "g" and el.attrib.get("data-edge-id"):
                    rel = canonical_relation_type(el.attrib.get("data-relation-type", "flow"))
                    col = pal["relations"].get(rel, pal["ink"])
                    for ch in el.iter():
                        if ch.attrib.get("data-edge-path") == "true" or ch.attrib.get("data-endpoint-marker") == "tbar":
                            _set_style_attr(ch, "stroke", col)
                        elif ch.attrib.get("data-endpoint-marker") in ("arrowhead", "binding_diamond"):
                            _set_style_attr(ch, "fill", col)
                    _register_intended(el)
            root.set("data-palette", pal["name"])
            rec["before"] = spec.get("palette")
            rec["after"] = f"{pal['name']} ({updated_n} nodes re-themed)"
            change_records.append(rec)

        elif action == "change_relation_type":
            target = _find_by_id_or_data(root, tid)
            if target is None:
                rec["status"] = "skipped_not_found"
                change_records.append(rec)
                continue
            _register_intended(target)
            old_rel = target.attrib.get("data-relation-type", "flow")
            new_rel = canonical_relation_type(str(op.get("new_relation_type") or op.get("new_value") or "inhibition"))
            new_col = str(op.get("color") or palette["relations"].get(new_rel, palette["ink"]))
            target.set("data-relation-type", new_rel)

            # Update stroke color and dash on edge path
            for ch in list(target):
                if ch.attrib.get("data-edge-path") == "true" or strip_ns(ch.tag) == "path":
                    _set_style_attr(ch, "stroke", new_col)
                    if _is_dashed_relation(new_rel):
                        ch.set("stroke-dasharray", "6,4")
                    elif "stroke-dasharray" in ch.attrib:
                        del ch.attrib["stroke-dasharray"]
                # Remove old endpoint marker elements
                if ch.attrib.get("data-endpoint-marker"):
                    target.remove(ch)

            # Re-draw exact new endpoint vector marker using saved end coordinates/tangent
            end_pt = target.attrib.get("data-end-pt", "")
            end_dir = target.attrib.get("data-end-dir", "1,0")
            if "," in end_pt and "," in end_dir:
                ex, ey = (float(v) for v in end_pt.split(",", 1))
                ux, uy = (float(v) for v in end_dir.split(",", 1))
                _draw_endpoint_marker(target, new_rel, ex, ey, ux, uy, new_col, is_start=False)
                if new_rel in ("bidirectional", "binding") and "," in target.attrib.get("data-start-pt", ""):
                    sx, sy = (float(v) for v in target.attrib["data-start-pt"].split(",", 1))
                    sux, suy = (float(v) for v in target.attrib.get("data-start-dir", "1,0").split(",", 1))
                    _draw_endpoint_marker(target, new_rel, sx, sy, -sux, -suy, new_col, is_start=True)

            # Update edge label text if supplied (inside edge group OR overlay group)
            if op.get("new_label") or op.get("label"):
                nl = str(op.get("new_label") or op.get("label"))
                lbl_updated = False
                for te in target.iter():
                    if strip_ns(te.tag) == "text":
                        te.text = nl
                        lbl_updated = True
                        break
                if not lbl_updated:
                    eid_key = target.attrib.get("data-edge-id") or tid
                    for el in root.iter():
                        if strip_ns(el.tag) == "g" and el.attrib.get("data-for-edge-id") == eid_key:
                            _register_intended(el)
                            for te in el.iter():
                                if strip_ns(te.tag) == "text":
                                    te.text = nl
                                    break
                            break
            if src_ref:
                target.set("data-source-ref", str(src_ref))
            rec["before"] = old_rel
            rec["after"] = new_rel
            change_records.append(rec)

        elif action == "reverse_edge":
            target = _find_by_id_or_data(root, tid)
            if target is None:
                rec["status"] = "skipped_not_found"
                change_records.append(rec)
                continue
            _register_intended(target)
            old_from, old_to = target.attrib.get("data-from", ""), target.attrib.get("data-to", "")
            target.set("data-from", old_to)
            target.set("data-to", old_from)
            rel = canonical_relation_type(target.attrib.get("data-relation-type", "flow"))
            col = palette["relations"].get(rel, palette["ink"])
            for ch in list(target):
                if ch.attrib.get("data-endpoint-marker"):
                    target.remove(ch)
            sp = target.attrib.get("data-start-pt", "")
            ep = target.attrib.get("data-end-pt", "")
            sd = target.attrib.get("data-start-dir", "1,0")
            ed = target.attrib.get("data-end-dir", "1,0")
            if "," in sp and "," in ep:
                target.set("data-start-pt", ep)
                target.set("data-end-pt", sp)
                sux, suy = (float(v) for v in sd.split(",", 1))
                eux, euy = (float(v) for v in ed.split(",", 1))
                target.set("data-start-dir", f"{_fmt(-eux)},{_fmt(-euy)}")
                target.set("data-end-dir", f"{_fmt(-sux)},{_fmt(-suy)}")
                nx, ny = (float(v) for v in sp.split(",", 1))
                _draw_endpoint_marker(target, rel, nx, ny, -sux, -suy, col, is_start=False)
            rec["before"] = f"{old_from} -> {old_to}"
            rec["after"] = f"{old_to} -> {old_from}"
            change_records.append(rec)

        elif action == "add_node":
            nd = dict(op.get("node") or op)
            nid = str(nd.get("id") or tid or f"added_node_{len(change_records) + 1}")
            lbl = str(nd.get("label") or nd.get("new_value") or nid)
            role = str(nd.get("role") or "process").lower()
            shape = str(nd.get("shape") or DEFAULT_SHAPE_BY_ROLE.get(role, "rounded_rect"))
            m = _measure_node_box({"id": nid, "label": lbl, "subtitle": nd.get("subtitle", ""), "role": role, "shape": shape, "w": nd.get("w"), "h": nd.get("h")})
            x = float(nd.get("x", 60.0))
            y = float(nd.get("y", 60.0))
            rs = palette["roles"].get(role, palette["roles"]["neutral"])
            layer_nodes = _find_or_create_layer(root, "layer-nodes", "nodes")
            ng = _add_el(layer_nodes, "g", {
                "id": f"node-{nid}", "data-node-id": nid, "data-role": role,
                "data-label": lbl, "data-source-ref": str(src_ref or nd.get("source_ref", "")),
            })
            _draw_node_shape(ng, shape, x, y, m["w"], m["h"], str(nd.get("fill") or rs["fill"]), str(nd.get("stroke") or rs["stroke"]), 1.8)
            cy = y + m["h"] / 2.0 + (4.0 if not m["sub_lines"] else -4.0)
            _add_el(ng, "text", {
                "x": _fmt(x + m["w"] / 2.0), "y": _fmt(cy),
                "text-anchor": "middle", "font-family": font_family,
                "font-size": _fmt(m["fs_main"]), "font-weight": "700", "fill": rs["ink"],
                "data-text-role": "node-label",
            }, lbl)
            if nd.get("subtitle"):
                _add_el(ng, "text", {
                    "x": _fmt(x + m["w"] / 2.0), "y": _fmt(cy + 15.0),
                    "text-anchor": "middle", "font-family": font_family,
                    "font-size": _fmt(m["fs_sub"]), "fill": rs["ink"],
                    "data-text-role": "node-subtitle",
                }, str(nd["subtitle"]))
            _register_intended(ng)
            rec["target_id"] = f"node-{nid}"
            rec["after"] = f"Added node '{lbl}' at ({x}, {y})"
            change_records.append(rec)

        elif action == "add_edge":
            ed = dict(op.get("edge") or op)
            src_id = str(ed.get("source") or ed.get("from") or "")
            dst_id = str(ed.get("target") or ed.get("to") or "")
            src_el = _find_by_id_or_data(root, src_id)
            dst_el = _find_by_id_or_data(root, dst_id)
            sb = _estimate_elem_bbox(src_el) if src_el is not None else None
            tb = _estimate_elem_bbox(dst_el) if dst_el is not None else None
            if sb is None or tb is None:
                rec["status"] = "skipped_not_found"
                rec["reason"] = f"Cannot locate source '{src_id}' or target '{dst_id}' bounding box."
                change_records.append(rec)
                continue
            eid = str(ed.get("id") or tid or f"added_edge_{len(change_records) + 1}")
            rel = canonical_relation_type(str(ed.get("relation_type") or ed.get("relation") or "feedback"))
            layer_conn = _find_or_create_layer(root, "layer-connectors", "connectors")
            nboxes = {
                src_id: {"x": sb[0], "y": sb[1], "w": sb[2] - sb[0], "h": sb[3] - sb[1]},
                dst_id: {"x": tb[0], "y": tb[1], "w": tb[2] - tb[0], "h": tb[3] - tb[1]},
            }
            # Include existing nodes and zones as obstacles / hull
            zboxes_edit: Dict[str, Dict[str, Any]] = {}
            for el in root.iter():
                if strip_ns(el.tag) == "g" and el.attrib.get("data-node-id"):
                    nid_k = el.attrib["data-node-id"]
                    if nid_k not in nboxes:
                        nb = _estimate_elem_bbox(el)
                        if nb:
                            nboxes[nid_k] = {"x": nb[0], "y": nb[1], "w": nb[2] - nb[0], "h": nb[3] - nb[1]}
                elif strip_ns(el.tag) == "g" and el.attrib.get("data-zone-id"):
                    zid_k = el.attrib["data-zone-id"]
                    zb = _estimate_elem_bbox(el)
                    if zb:
                        z_hdr = None
                        for sub in el.iter():
                            if strip_ns(sub.tag) == "rect" and sub.attrib.get("data-zone-header") == "true":
                                try:
                                    z_hdr = {
                                        "x": float(sub.attrib.get("x", 0)),
                                        "y": float(sub.attrib.get("y", 0)),
                                        "w": float(sub.attrib.get("width", 0)),
                                        "h": float(sub.attrib.get("height", 0)),
                                    }
                                except ValueError:
                                    pass
                                break
                        zboxes_edit[zid_k] = {
                            "x": zb[0], "y": zb[1], "w": zb[2] - zb[0], "h": zb[3] - zb[1],
                            "zone": {"label": ""}, "header_rect": z_hdr,
                        }
            vb = [float(v) for v in re.split(r"[\s,]+", root.attrib.get("viewBox", "0 0 1000 600").strip())[:4]]
            _route_and_draw_edges(
                layer_conn,
                [{"id": eid, "source": src_id, "target": dst_id, "relation_type": rel, "label": ed.get("label", ""), "feedback": bool(ed.get("feedback", False)), "source_ref": src_ref or ed.get("source_ref", "")}],
                nboxes, palette, False, (vb[0], vb[1], vb[0] + vb[2], vb[1] + vb[3]), font_family,
                zone_boxes=zboxes_edit,
            )
            new_edge_el = _find_by_id_or_data(root, f"edge-{eid}")
            _register_intended(new_edge_el)
            new_lbl_el = _find_by_id_or_data(root, f"edge-label-{eid}")
            if new_lbl_el is not None:
                _register_intended(new_lbl_el)
            rec["target_id"] = f"edge-{eid}"
            rec["after"] = f"Added {rel} edge {src_id} -> {dst_id}"
            change_records.append(rec)

        elif action == "remove_element":
            target = _find_by_id_or_data(root, tid)
            if target is None:
                rec["status"] = "skipped_not_found"
                change_records.append(rec)
                continue
            pmap = _get_parent_map(root)
            parent = pmap.get(target)
            if parent is not None:
                _register_intended(parent)
                rec["before"] = target.attrib.get("id", tid)
                parent.remove(target)
                rec["after"] = "removed"
            change_records.append(rec)

        elif action == "move_element":
            target = _find_by_id_or_data(root, tid)
            if target is None:
                rec["status"] = "skipped_not_found"
                change_records.append(rec)
                continue
            _register_intended(target)
            dx = float(op.get("dx", 0.0))
            dy = float(op.get("dy", 0.0))
            rec["before"] = target.attrib.get("transform", "none")
            _apply_translate(target, dx, dy)
            rec["after"] = target.attrib.get("transform")
            change_records.append(rec)

        elif action == "reflow_labels":
            # Detect overlapping <text> elements and gently separate them vertically
            texts: List[Tuple[ET.Element, float, float, float, float]] = []
            for el in root.iter():
                if strip_ns(el.tag) == "text":
                    txt = "".join(el.itertext()).strip()
                    if not txt:
                        continue
                    try:
                        x = float(el.attrib.get("x", 0))
                        y = float(el.attrib.get("y", 0))
                    except ValueError:
                        continue
                    fs_m = re.match(r"[\d.]+", el.attrib.get("font-size", "12"))
                    fs = float(fs_m.group(0)) if fs_m else 12.0
                    w = estimate_text_width(txt, fs)
                    anc = el.attrib.get("text-anchor", "start")
                    x0 = x - w / 2.0 if anc == "middle" else (x - w if anc == "end" else x)
                    texts.append((el, x0, y - fs * 0.85, x0 + w, y + fs * 0.25))
            moved = []
            for i in range(len(texts)):
                el1, a0, b0, a1, b1 = texts[i]
                for j in range(i + 1, len(texts)):
                    el2, c0, d0, c1, d1 = texts[j]
                    ox = min(a1, c1) - max(a0, c0)
                    oy = min(b1, d1) - max(b0, d0)
                    if ox > 3.0 and oy > 2.5:
                        shift = round(oy + 5.0, 1)
                        old_y = float(el2.attrib.get("y", 0))
                        el2.set("y", _fmt(old_y + shift))
                        texts[j] = (el2, c0, d0 + shift, c1, d1 + shift)
                        _register_intended(el2)
                        moved.append({"id": el2.attrib.get("id", f"text_{j}"), "dy": shift})
            rec["after"] = f"Reflowed {len(moved)} overlapping text labels"
            rec["moved"] = moved
            change_records.append(rec)

        elif action in ("update_legend", "sync_legend_with_data"):
            layer_leg = _find_or_create_layer(root, "layer-legend", "legend")
            _register_intended(layer_leg)
            # Clear & regenerate legend items if entries or data_source provided
            entries = op.get("entries") or []
            if op.get("data_source"):
                tinfo = load_tabular_file(op["data_source"])
                if tinfo["status"] == "ok" and len(tinfo["columns"]) >= 2:
                    y_cols = op.get("y_columns") or tinfo["columns"][1:]
                    entries = [
                        {"kind": "chart_series", "label": yc, "color": palette["chart_series"][i % len(palette["chart_series"])], "marker": "swatch"}
                        for i, yc in enumerate(y_cols)
                    ]
            # Collect current used relations from DOM
            dom_rels = []
            for el in root.iter():
                if strip_ns(el.tag) == "g" and el.attrib.get("data-relation-type"):
                    r = canonical_relation_type(el.attrib["data-relation-type"])
                    if r not in dom_rels:
                        dom_rels.append(r)
            vb_parts = [float(v) for v in re.split(r"[\s,]+", root.attrib.get("viewBox", "0 0 1000 600").strip())[:4]]
            leg_y = vb_parts[3] - 88.0
            for ch in list(layer_leg):
                if strip_ns(ch.tag) == "rect" and ch.attrib.get("y"):
                    leg_y = float(ch.attrib["y"])
                    break
            for ch in list(layer_leg):
                layer_leg.remove(ch)
            vis_text_edit = " ".join("".join(t.itertext()) for t in root.iter() if strip_ns(t.tag) == "text")
            _render_legend_bar(
                layer_leg, 28.0, max(20.0, leg_y), vb_parts[2] - 56.0,
                dom_rels, entries, palette, font_family, has_cjk(vis_text_edit),
            )
            rec["after"] = f"Synchronized legend ({len(dom_rels)} relations, {len(entries)} data series)"
            change_records.append(rec)

        elif action in ("add_annotation", "update_title"):
            if action == "update_title":
                t_el = _find_by_id_or_data(root, "figure-title")
                if t_el is not None:
                    _register_intended(t_el)
                    rec["before"] = "".join(t_el.itertext())
                    t_el.text = str(op.get("new_value") or op.get("title") or "")
                    rec["after"] = t_el.text
                else:
                    lt = _find_or_create_layer(root, "layer-title", "title")
                    _register_intended(lt)
                    _add_el(lt, "text", {
                        "id": "figure-title", "x": "28", "y": "30",
                        "font-family": font_family, "font-size": "17.5", "font-weight": "700", "fill": palette["ink"],
                    }, str(op.get("new_value") or op.get("title") or ""))
                    rec["after"] = str(op.get("new_value") or op.get("title") or "")
            else:
                la = _find_or_create_layer(root, "layer-annotations", "annotations")
                _register_intended(la)
                txt = str(op.get("text") or op.get("new_value") or "")
                ax = float(op.get("x", 28.0))
                ay = float(op.get("y", 52.0))
                ag = _add_el(la, "g", {"id": f"annotation-{op_id}", "data-annotation": "true"})
                aw = estimate_text_width(txt, 10.0) + 22.0
                _add_el(ag, "rect", {"x": _fmt(ax), "y": _fmt(ay), "width": _fmt(aw), "height": "24", "rx": "5", "fill": "#FFFBEB", "stroke": "#D69E2E", "stroke-width": "1"})
                _add_el(ag, "text", {"x": _fmt(ax + 10), "y": _fmt(ay + 15.5), "font-family": font_family, "font-size": "10", "fill": "#5F3D0B"}, txt)
                rec["after"] = f"Added annotation '{txt[:40]}'"
            change_records.append(rec)

        elif action == "normalize_export_compliance":
            preset = JOURNAL_PRESETS.get(str(op.get("journal_preset") or spec.get("journal_preset") or "default_publication"), JOURNAL_PRESETS["default_publication"])
            vb = root.attrib.get("viewBox")
            if not vb:
                w0 = float(re.match(r"[\d.]+", root.attrib.get("width", "960")).group(0)) if re.match(r"[\d.]+", root.attrib.get("width", "960")) else 960.0
                h0 = float(re.match(r"[\d.]+", root.attrib.get("height", "540")).group(0)) if re.match(r"[\d.]+", root.attrib.get("height", "540")) else 540.0
                root.set("viewBox", f"0 0 {_fmt(w0)} {_fmt(h0)}")
            vb_nums = [float(v) for v in re.split(r"[\s,]+", root.attrib["viewBox"].strip())[:4]]
            phys_w = preset["width_mm"]
            phys_h = round(phys_w * (vb_nums[3] / max(1.0, vb_nums[2])), 2)
            root.set("width", f"{phys_w:.1f}mm")
            root.set("height", f"{phys_h:.1f}mm")
            # Normalize font-family only on elements whose font-family is missing or lacks generic fallback
            font_updates = 0
            for el in root.iter():
                if strip_ns(el.tag) == "text":
                    ff = el.attrib.get("font-family", "")
                    if not ff or "sans-serif" not in ff.lower():
                        el.set("font-family", font_family)
                        _register_intended(el)
                        font_updates += 1
                    fs_m = re.match(r"[\d.]+", el.attrib.get("font-size", "12"))
                    if fs_m and float(fs_m.group(0)) < 8.0:
                        el.set("font-size", "8.5")
                        _register_intended(el)
            rec["after"] = f"Normalized viewBox & physical size ({phys_w}x{phys_h}mm); font stack updated on {font_updates} text nodes"
            change_records.append(rec)

        else:
            rec["status"] = "skipped_unknown_action"
            rec["reason"] = f"Unknown edit action: {action}"
            change_records.append(rec)

    # Save edited SVG
    ET.indent(root, space="  ")
    edited_xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    atomic_write_text(out_svg_path, edited_xml)
    edited_sha = sha256_file(out_svg_path)

    # Post-edit preservation proof
    post_hashes = _snapshot_group_hashes(root)
    modified_groups: List[str] = []
    untouched_groups: List[str] = []
    added_groups: List[str] = []
    removed_groups: List[str] = []
    unexpected_mutations: List[str] = []

    intended_set = set(intended_targets)
    for gid, old_h in pre_hashes.items():
        if gid not in post_hashes:
            removed_groups.append(gid)
        elif post_hashes[gid] != old_h:
            modified_groups.append(gid)
            if not global_ops_used and gid not in intended_set:
                unexpected_mutations.append(gid)
        else:
            untouched_groups.append(gid)
    for gid in post_hashes:
        if gid not in pre_hashes:
            added_groups.append(gid)

    vb_parts = [float(v) for v in re.split(r"[\s,]+", root.attrib.get("viewBox", "0 0 1000 600").strip())[:4]]
    diff_report = {
        "schema_version": "1.0",
        "starting_svg": str(starting_path),
        "starting_svg_sha256": starting_sha,
        "edited_svg": str(out_svg_path),
        "edited_svg_sha256": edited_sha,
        "operations_total": len(change_records),
        "operations_applied": sum(1 for r in change_records if r["status"] == "applied"),
        "intended_target_group_ids": sorted(intended_set),
        "modified_groups": sorted(modified_groups),
        "added_groups": sorted(added_groups),
        "removed_groups": sorted(removed_groups),
        "untouched_groups": sorted(untouched_groups),
        "untouched_group_count": len(untouched_groups),
        "unexpected_mutations": sorted(unexpected_mutations),
        "untouched_groups_preserved": len(unexpected_mutations) == 0,
        "collateral_damage": len(unexpected_mutations) > 0,
        "change_records": change_records,
    }

    # Collect post-edit entities/edges for provenance
    entities_post = []
    edges_post = []
    for el in root.iter():
        if strip_ns(el.tag) == "g" and el.attrib.get("data-node-id"):
            entities_post.append({
                "node_id": el.attrib["data-node-id"],
                "label": el.attrib.get("data-label") or " ".join("".join(t.itertext()).strip() for t in el.iter() if strip_ns(t.tag) == "text"),
                "role": el.attrib.get("data-role", ""),
                "zone_id": el.attrib.get("data-zone-id", ""),
                "source_ref": el.attrib.get("data-source-ref", ""),
            })
        elif strip_ns(el.tag) == "g" and el.attrib.get("data-edge-id"):
            edges_post.append({
                "edge_id": el.attrib["data-edge-id"],
                "source": el.attrib.get("data-from", ""),
                "target": el.attrib.get("data-to", ""),
                "relation_type": el.attrib.get("data-relation-type", ""),
                "source_ref": el.attrib.get("data-source-ref", ""),
            })

    return {
        "mode": "edit",
        "svg_path": str(out_svg_path),
        "svg_sha256": edited_sha,
        "viewBox": vb_parts,
        "palette": root.attrib.get("data-palette", palette["name"]),
        "journal_preset": spec.get("journal_preset", "default_publication"),
        "font_family": font_family,
        "entities": entities_post,
        "edges": edges_post,
        "zones": [],
        "chart_bindings": [],
        "svg_diff": diff_report,
        "change_records": change_records,
    }


# ---------------------------------------------------------------------------
# Provenance Map & Figure Gold Standard Writers
# ---------------------------------------------------------------------------

def write_provenance_and_gold_standard(
    build_meta: Dict[str, Any],
    spec: Dict[str, Any],
    out_dir: Path,
) -> Dict[str, str]:
    """Emit provenance_map.json/.md, svg_diff.json/.md (edit mode), and figure_gold_standard.json/.md."""
    ensure_dir(out_dir)
    paths: Dict[str, str] = {}

    prov = {
        "schema_version": "1.0",
        "case_id": spec.get("case_id", "unknown_case"),
        "mode": build_meta["mode"],
        "svg_path": build_meta["svg_path"],
        "svg_sha256": build_meta["svg_sha256"],
        "schematic_not_experimental_data": build_meta.get("schematic_not_experimental_data", True),
        "palette": build_meta.get("palette"),
        "journal_preset": build_meta.get("journal_preset"),
        "entities": build_meta.get("entities", []),
        "edges": build_meta.get("edges", []),
        "zones": build_meta.get("zones", []),
        "chart_bindings": build_meta.get("chart_bindings", []),
        "change_records": build_meta.get("change_records", []),
    }
    prov_json = out_dir / "provenance_map.json"
    atomic_write_json(prov_json, prov)
    paths["provenance_map_json"] = str(prov_json)

    md_lines = [
        f"# Scientific Diagram Provenance Map (`{prov['case_id']}`)",
        "",
        f"- **Mode**: `{prov['mode']}`",
        f"- **Editable SVG**: `{Path(prov['svg_path']).name}` (`SHA-256: {prov['svg_sha256'][:16]}...`)",
        f"- **Palette / Preset**: `{prov['palette']}` / `{prov['journal_preset']}`",
        f"- **Schematic Integrity**: `schematic_not_experimental_data = {prov['schematic_not_experimental_data']}`",
        "",
        "## 1. Scientific Entities (Nodes)",
        "| Node ID | Label | Role | Zone | Source Evidence |",
        "|---|---|---|---|---|",
    ]
    for e in prov["entities"]:
        md_lines.append(f"| `{e.get('node_id')}` | {e.get('label')} | `{e.get('role')}` | `{e.get('zone_id', '')}` | {e.get('source_ref', '')} |")

    md_lines += [
        "",
        "## 2. Scientific Relationships (Edges)",
        "| Edge ID | From -> To | Relation Type | Label | Source Evidence |",
        "|---|---|---|---|---|",
    ]
    for ed in prov["edges"]:
        md_lines.append(f"| `{ed.get('edge_id')}` | `{ed.get('source')}` -> `{ed.get('target')}` | `{ed.get('relation_type')}` | {ed.get('label', '')} | {ed.get('source_ref', '')} |")

    if prov["chart_bindings"]:
        md_lines += [
            "",
            "## 3. Data-Bound Chart & Legend Synchronization",
            "| Panel | Chart Type | Data Source | SHA-256 | Series Mapped |",
            "|---|---|---|---|---|",
        ]
        for cb in prov["chart_bindings"]:
            md_lines.append(f"| `{cb.get('panel_id')}` | `{cb.get('chart_type')}` | `{Path(str(cb.get('data_source'))).name}` | `{str(cb.get('data_source_sha256', ''))[:12]}` | {', '.join(cb.get('y_columns', []))} |")

    md_lines += [
        "",
        "## 4. Change & Version Records",
        "| Op ID | Action | Target | Before | After | Status |",
        "|---|---|---|---|---|---|",
    ]
    for cr in prov["change_records"]:
        md_lines.append(f"| `{cr.get('op_id')}` | `{cr.get('action')}` | `{cr.get('target_id')}` | {cr.get('before')} | {cr.get('after')} | `{cr.get('status')}` |")

    prov_md = out_dir / "provenance_map.md"
    atomic_write_text(prov_md, "\n".join(md_lines) + "\n")
    paths["provenance_map_md"] = str(prov_md)

    # Edit diff artifacts
    if build_meta.get("svg_diff"):
        diff_json = out_dir / "svg_diff.json"
        atomic_write_json(diff_json, build_meta["svg_diff"])
        paths["svg_diff_json"] = str(diff_json)
        d = build_meta["svg_diff"]
        dmd = [
            f"# Surgical SVG Diff Report (`{prov['case_id']}`)",
            "",
            f"- **Starting SVG**: `{Path(d['starting_svg']).name}` (`{d['starting_svg_sha256'][:16]}...`)",
            f"- **Edited SVG**: `{Path(d['edited_svg']).name}` (`{d['edited_svg_sha256'][:16]}...`)",
            f"- **Untouched Groups Preserved**: `{d['untouched_groups_preserved']}` ({d['untouched_group_count']} groups byte-canonically preserved)",
            f"- **Collateral Damage**: `{d['collateral_damage']}`",
            f"- **Modified Groups**: `{', '.join(d['modified_groups']) or 'none'}`",
            f"- **Added Groups**: `{', '.join(d['added_groups']) or 'none'}`",
            f"- **Removed Groups**: `{', '.join(d['removed_groups']) or 'none'}`",
            "",
            "## Change Records",
            "| Op ID | Action | Target | Before | After | Status |",
            "|---|---|---|---|---|---|",
        ]
        for cr in d["change_records"]:
            dmd.append(f"| `{cr.get('op_id')}` | `{cr.get('action')}` | `{cr.get('target_id')}` | {cr.get('before')} | {cr.get('after')} | `{cr.get('status')}` |")
        diff_md = out_dir / "svg_diff.md"
        atomic_write_text(diff_md, "\n".join(dmd) + "\n")
        paths["svg_diff_md"] = str(diff_md)

    # Explicit Figure Gold Standard (图级金标准)
    gold = {
        "schema_version": "1.0",
        "case_id": spec.get("case_id", "unknown_case"),
        "figure_title": spec.get("title", ""),
        "mode": build_meta["mode"],
        "criteria": [
            {
                "dimension": "1_entity_relation_provenance",
                "requirement": "Every scientific entity, interaction polarity, concentration/timepoint/unit traces to primary source materials with zero fabricated entities.",
                "observed_entities": len(prov["entities"]),
                "observed_edges": len(prov["edges"]),
                "entities_with_source_ref": sum(1 for e in prov["entities"] if str(e.get("source_ref", "")).strip()),
                "edges_with_source_ref": sum(1 for e in prov["edges"] if str(e.get("source_ref", "")).strip()),
            },
            {
                "dimension": "2_structural_hierarchy_and_polarity",
                "requirement": "Containment/compartments, upstream-downstream order, and activation (->) vs inhibition (-|) symbols match scientific semantics.",
                "zones_count": len(prov["zones"]),
                "relation_types_used": sorted({e.get("relation_type", "") for e in prov["edges"]}),
            },
            {
                "dimension": "3_spatial_layout_and_legibility",
                "requirement": "Zero severe node/text overlaps, zero text escaping containers/viewBox, legible print font sizes and WCAG contrast.",
                "viewBox": build_meta.get("viewBox"),
                "palette": build_meta.get("palette"),
            },
            {
                "dimension": "4_legend_data_mapping_consistency",
                "requirement": "Legend entries, colors, and markers strictly match plotted relations and source data tables 1:1.",
                "chart_bindings_count": len(prov["chart_bindings"]),
                "legend_item_count": len(build_meta.get("legend_items", [])),
            },
            {
                "dimension": "5_editable_source_and_export_compliance",
                "requirement": "Deliver layered editable SVG with selectable <text> plus vector PDF & high-DPI PNG previews, preserving untouched groups in edit mode.",
                "svg_path": build_meta["svg_path"],
                "untouched_groups_preserved": build_meta.get("svg_diff", {}).get("untouched_groups_preserved", True),
            },
        ],
    }
    gs_json = out_dir / "figure_gold_standard.json"
    atomic_write_json(gs_json, gold)
    paths["figure_gold_standard_json"] = str(gs_json)

    gmd = [
        f"# 图级金标准 (`figure_gold_standard`) — {gold['figure_title']}",
        "",
        "| 维度 | 核心检验标准 | 当前交付状态 |",
        "|---|---|---|",
        f"| 1. 实体关系溯源 | 节点、关系、浓度/时间/单位可追溯至来源材料，零臆造实体 | 实体 {len(prov['entities'])}（溯源 {gold['criteria'][0]['entities_with_source_ref']}），关系 {len(prov['edges'])}（溯源 {gold['criteria'][0]['edges_with_source_ref']}） |",
        f"| 2. 结构层级与极性 | 包含/分区、上下游流向、激活(`->`)与抑制(`-|`)符号准确无误 | 分区 {len(prov['zones'])}，关系类型：`{', '.join(gold['criteria'][1]['relation_types_used']) or 'N/A'}` |",
        f"| 3. 空间布局与可读性 | 无遮挡/溢框/越界，配色色盲友好且满足印刷字号与对比度 | `viewBox={gold['criteria'][2]['viewBox']}`，配色 `{gold['criteria'][2]['palette']}` |",
        f"| 4. 图例与数据映射 | 图例项、颜色、标记与数据表分类/数值严格 1:1 对应 | 绑定数据表 {len(prov['chart_bindings'])}，图例项 {gold['criteria'][3]['legend_item_count']} |",
        f"| 5. 可编辑源与导出合规 | 分层可编辑 SVG（文字可选）+ PDF/PNG 导出；编辑模式零连带损伤 | SVG `{Path(build_meta['svg_path']).name}`，无关组无损 `{gold['criteria'][4]['untouched_groups_preserved']}` |",
    ]
    gs_md = out_dir / "figure_gold_standard.md"
    atomic_write_text(gs_md, "\n".join(gmd) + "\n")
    paths["figure_gold_standard_md"] = str(gs_md)

    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or surgically edit layered scientific SVG diagrams.")
    parser.add_argument("--spec", type=str, required=True, help="Path to diagram_spec.json")
    parser.add_argument("--out-svg", type=str, required=True, help="Output path for editable .svg")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for provenance, diff, and gold standard")
    args = parser.parse_args()

    raw_spec = read_json(args.spec)
    spec = normalize_diagram_spec(raw_spec)
    out_svg = Path(args.out_svg)
    out_dir = Path(args.out_dir)
    ensure_dir(out_dir)

    if spec["mode"] == "edit":
        meta = edit_svg_from_spec(spec, out_svg)
    else:
        meta = build_svg_from_spec(spec, out_svg)

    artifact_paths = write_provenance_and_gold_standard(meta, spec, out_dir)
    meta["artifact_paths"] = artifact_paths
    atomic_write_json(out_dir / "build_metadata.json", meta)

    print(json.dumps({
        "status": "ok",
        "mode": meta["mode"],
        "svg_path": meta["svg_path"],
        "svg_sha256": meta["svg_sha256"],
        "entities": len(meta.get("entities", [])),
        "edges": len(meta.get("edges", [])),
        "chart_bindings": len(meta.get("chart_bindings", [])),
        "artifact_paths": artifact_paths,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
