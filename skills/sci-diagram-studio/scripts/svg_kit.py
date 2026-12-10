#!/usr/bin/env python3
"""Composable publication-grade SVG schematic & bio-pathway library (Mode B).

Zero NumPy / matplotlib dependencies. Import directly from Python scripts to
author custom biological pathways, organelles, architectures, and dual-axis
CSV/TSV/JSON/XLSX data subplots with semantic <g> layers, explicit vector
arrowheads/T-bars, and automatic provenance tracking ready for:
    run_pipeline.py --audit-existing --svg <out.svg> --provenance-json <prov.json>
"""

from __future__ import annotations

import json
import math
import sys
import xml.etree.ElementTree as ET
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
    estimate_text_width,
    get_palette,
    has_cjk,
    load_tabular_file,
    mix_hex,
    parse_float_safe,
    pick_legible_text_color,
    resolve_font_family,
    sha256_file,
    wrap_text,
)
from diagram_engine import (
    JOURNAL_PRESETS,
    RELATION_DISPLAY_NAMES,
    _draw_chart_marker,
    _draw_endpoint_marker,
    _draw_node_shape,
    _draw_ptm_badges,
    _endpoint_trim,
    _fmt,
    _is_dashed_relation,
    _nice_ticks,
    _render_legend_bar,
)


def _add(parent: ET.Element, tag: str, attrib: Optional[Dict[str, Any]] = None, text: Optional[str] = None) -> ET.Element:
    clean = {k: str(v) for k, v in (attrib or {}).items() if v is not None}
    el = ET.Element(f"{{{SVG_NS}}}{tag}", clean)
    if text is not None:
        el.text = str(text)
    parent.append(el)
    return el


class ProvenanceTracker:
    """Tracks entities, relations, compartments, and data-bound chart bindings."""

    def __init__(self, case_id: str = "custom_case", source_citation: str = "") -> None:
        self.case_id = case_id
        self.source_citation = source_citation
        self.entities: List[Dict[str, Any]] = []
        self.edges: List[Dict[str, Any]] = []
        self.zones: List[Dict[str, Any]] = []
        self.chart_bindings: List[Dict[str, Any]] = []
        self.legend_items: List[Dict[str, Any]] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "source_citation": self.source_citation,
            "entities": self.entities,
            "edges": self.edges,
            "zones": self.zones,
            "chart_bindings": self.chart_bindings,
            "legend_items": self.legend_items,
        }

    def save(self, path: Path | str) -> Path:
        return atomic_write_json(path, self.to_dict())


class DiagramCanvas:
    """Composable layered scientific SVG canvas with BioRender-grade organelles & dual-axis charts."""

    def __init__(
        self,
        width: float = 1180.0,
        height: float = 700.0,
        title: str = "Scientific Schematic",
        subtitle: str = "",
        palette: str = "bio_pathway",
        journal_preset: str = "nature_double_col",
        schematic_not_experimental_data: bool = True,
        source_citation: str = "",
        case_id: str = "custom_case",
    ) -> None:
        self.width = float(width)
        self.height = float(height)
        self.title = title
        self.subtitle = subtitle
        self.palette = get_palette(palette)
        self.journal_preset = journal_preset
        self.preset = JOURNAL_PRESETS.get(journal_preset, JOURNAL_PRESETS["default_publication"])
        self.schematic_not_experimental_data = schematic_not_experimental_data
        self.source_citation = source_citation
        self.use_zh = has_cjk(f"{title} {subtitle} {source_citation}")
        self.font_family = resolve_font_family(f"{title} {subtitle} {source_citation}")
        self.provenance = ProvenanceTracker(case_id=case_id, source_citation=source_citation)
        self.used_relations: List[str] = []
        self.chart_legend_entries: List[Dict[str, Any]] = []

        self.root = ET.Element(f"{{{SVG_NS}}}svg", {
            "version": "1.1",
            "data-generator": "sci-diagram-studio/svg_kit/5.0",
            "data-palette": self.palette["name"],
            "data-journal-preset": journal_preset,
            "data-schematic-not-experimental-data": "true" if schematic_not_experimental_data else "false",
        })
        defs = _add(self.root, "defs")
        flt = _add(defs, "filter", {"id": "soft-shadow", "x": "-6%", "y": "-6%", "width": "114%", "height": "116%"})
        _add(flt, "feDropShadow", {"dx": "0", "dy": "1.5", "stdDeviation": "2.0", "flood-color": "#0F172A", "flood-opacity": "0.08"})

        self.layer_bg = _add(self.root, "g", {"id": "layer-background", "data-layer": "background"})
        self.layer_comp = _add(self.root, "g", {"id": "layer-compartments", "data-layer": "zones"})
        self.layer_edges = _add(self.root, "g", {"id": "layer-edges", "data-layer": "connectors"})
        self.layer_nodes = _add(self.root, "g", {"id": "layer-nodes", "data-layer": "nodes"})
        self.layer_edge_labels = _add(self.root, "g", {"id": "edge-labels-overlay", "data-edge-labels-overlay": "true"})
        self.layer_charts = _add(self.root, "g", {"id": "layer-charts", "data-layer": "charts"})
        self.layer_ann = _add(self.root, "g", {"id": "layer-annotations", "data-layer": "annotations"})
        self.layer_legend = _add(self.root, "g", {"id": "layer-legend", "data-layer": "legend"})
        self.layer_title = _add(self.root, "g", {"id": "layer-title", "data-layer": "title"})
        self.layer_footer = _add(self.root, "g", {"id": "layer-footer", "data-layer": "footer"})

        self.bg_rect = _add(self.layer_bg, "rect", {
            "id": "canvas-bg", "x": "0", "y": "0",
            "width": _fmt(self.width), "height": _fmt(self.height),
            "fill": self.palette["canvas"],
        })

        # Clean publication header
        _add(self.layer_title, "text", {
            "id": "figure-title", "x": "28", "y": "30",
            "font-family": self.font_family, "font-size": "17.5", "font-weight": "700", "fill": self.palette["ink"],
        }, self.title)
        hdr_line_y = 42.0
        if self.subtitle:
            _add(self.layer_title, "text", {
                "id": "figure-subtitle", "x": "28", "y": "50",
                "font-family": self.font_family, "font-size": "11.5", "fill": self.palette["muted_ink"],
            }, self.subtitle)
            hdr_line_y = 60.0
        _add(self.layer_bg, "line", {
            "x1": "28", "y1": _fmt(hdr_line_y), "x2": _fmt(self.width - 28), "y2": _fmt(hdr_line_y),
            "stroke": self.palette["border_subtle"], "stroke-width": "1.0",
        })

    def _font_for(self, text: str) -> str:
        if has_cjk(text):
            self.use_zh = True
            return resolve_font_family(text)
        return self.font_family

    def add_panel_frame(self, panel_id: str, x: float, y: float, w: float, h: float, letter: str = "(a)", title: str = "") -> ET.Element:
        frame = _add(self.layer_bg, "rect", {
            "id": f"panel-frame-{panel_id}", "x": _fmt(x), "y": _fmt(y),
            "width": _fmt(w), "height": _fmt(h), "rx": "10",
            "fill": "#FFFFFF", "stroke": self.palette["border_subtle"], "stroke-width": "1.0",
        })
        ff = self._font_for(title)
        hx = x + 14.0
        hy = y + 22.0
        if letter:
            _add(self.layer_title, "text", {
                "id": f"panel-letter-{panel_id}", "x": _fmt(hx), "y": _fmt(hy),
                "font-family": ff, "font-size": "14", "font-weight": "700", "fill": self.palette["ink"],
            }, letter)
            hx += estimate_text_width(letter, 14.0, bold=True) + 8.0
        if title:
            _add(self.layer_title, "text", {
                "id": f"panel-title-{panel_id}", "x": _fmt(hx), "y": _fmt(hy),
                "font-family": ff, "font-size": "12.5", "font-weight": "600", "fill": self.palette["ink"],
            }, title)
        return frame

    def draw_compartment(
        self, zone_id: str, x: float, y: float, w: float, h: float, label: str,
        style: str = "default", fill: Optional[str] = None, stroke: Optional[str] = None,
        label_align: str = "left", header_pos: Optional[str] = None, source_ref: str = "",
    ) -> ET.Element:
        if header_pos and "right" in str(header_pos).lower():
            label_align = "right"
        elif header_pos and "left" in str(header_pos).lower():
            label_align = "left"
        style_map = {
            "extracellular": ("#F2F8FD", "#6BA3D6", "#DCEDFB", "#1A4D7C"),
            "cytoplasm": ("#F8FBF8", "#7AA891", "#DEF0E7", "#1B523C"),
            "default": ("#F5F7FA", "#8A9BB0", "#E2E8F0", "#1E293B"),
        }
        d_fill, d_stroke, d_tbg, d_tink = style_map.get(style, style_map["default"])
        ff = self._font_for(label)
        zg = _add(self.layer_comp, "g", {
            "id": f"zone-{zone_id}", "data-zone-id": zone_id, "data-zone-style": style, "data-source-ref": source_ref,
        })
        _add(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h), "rx": "10",
            "fill": fill or d_fill, "stroke": stroke or d_stroke, "stroke-width": "1.3", "stroke-dasharray": "6,3",
        })
        pw = min(w - 20.0, estimate_text_width(label, 10.6, bold=True) + 20.0)
        px = (x + w - pw - 10.0) if label_align == "right" else (x + 10.0)
        _add(zg, "rect", {
            "x": _fmt(px), "y": _fmt(y + 8), "width": _fmt(pw), "height": "20", "rx": "5",
            "fill": d_tbg, "stroke": stroke or d_stroke, "stroke-width": "0.8", "data-zone-header": "true",
        })
        _add(zg, "text", {
            "x": _fmt(px + 10.0), "y": _fmt(y + 21.5),
            "font-family": ff, "font-size": "10.6", "font-weight": "700", "fill": d_tink,
        }, label)
        self.provenance.zones.append({"zone_id": zone_id, "label": label, "zone_style": style, "source_ref": source_ref})
        return zg

    def draw_bilayer_strip(
        self, zone_id: str, x: float, y: float, w: float, h: float = 22.0,
        label: str = "Plasma Membrane", slots: Optional[List[Tuple[float, float]]] = None,
        source_ref: str = "", height: Optional[float] = None,
    ) -> ET.Element:
        """Draw an authentic horizontal phospholipid bilayer membrane ribbon with open receptor slots."""
        if height is not None:
            h = float(height)
        ff = self._font_for(label)
        slots = slots or []
        zg = _add(self.layer_comp, "g", {
            "id": f"zone-{zone_id}", "data-zone-id": zone_id, "data-zone-style": "membrane_bilayer", "data-source-ref": source_ref,
        })
        # Hydrophobic interior strip
        _add(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y + 3.0), "width": _fmt(w), "height": _fmt(max(12.0, h - 6.0)),
            "rx": "6", "fill": "#FDF3D7", "stroke": "#D49B2A", "stroke-width": "0.9", "fill-opacity": "0.85",
        })
        lip_g = _add(zg, "g", {"data-bio-accent": "phospholipid-bilayer"})
        r_head = 3.2
        step = 9.5
        mid_y = y + h / 2.0
        px = x + 6.0
        while px <= x + w - 6.0:
            if not any(s0 - 3.0 <= px <= s1 + 3.0 for s0, s1 in slots):
                # Upper leaflet head & inward wavy tails
                _add(lip_g, "line", {"x1": _fmt(px - 1.3), "y1": _fmt(y + r_head * 1.6), "x2": _fmt(px - 1.6), "y2": _fmt(mid_y - 1.2), "stroke": "#B88016", "stroke-width": "0.9"})
                _add(lip_g, "line", {"x1": _fmt(px + 1.3), "y1": _fmt(y + r_head * 1.6), "x2": _fmt(px + 1.6), "y2": _fmt(mid_y - 1.2), "stroke": "#B88016", "stroke-width": "0.9"})
                _add(lip_g, "circle", {"cx": _fmt(px), "cy": _fmt(y + r_head), "r": _fmt(r_head), "fill": "#F2C14E", "stroke": "#9C690C", "stroke-width": "0.75"})
                # Lower leaflet head & inward wavy tails
                _add(lip_g, "line", {"x1": _fmt(px - 1.3), "y1": _fmt(y + h - r_head * 1.6), "x2": _fmt(px - 1.6), "y2": _fmt(mid_y + 1.2), "stroke": "#B88016", "stroke-width": "0.9"})
                _add(lip_g, "line", {"x1": _fmt(px + 1.3), "y1": _fmt(y + h - r_head * 1.6), "x2": _fmt(px + 1.6), "y2": _fmt(mid_y + 1.2), "stroke": "#B88016", "stroke-width": "0.9"})
                _add(lip_g, "circle", {"cx": _fmt(px), "cy": _fmt(y + h - r_head), "r": _fmt(r_head), "fill": "#F2C14E", "stroke": "#9C690C", "stroke-width": "0.75"})
            px += step

        if label:
            pw = estimate_text_width(label, 9.8, bold=True) + 16.0
            _add(zg, "rect", {
                "x": _fmt(x + w - pw - 6.0), "y": _fmt(y - 11.0), "width": _fmt(pw), "height": "17.5", "rx": "4",
                "fill": "#FEF6DC", "stroke": "#B88016", "stroke-width": "0.8", "data-zone-header": "true",
            })
            _add(zg, "text", {
                "x": _fmt(x + w - pw / 2.0 - 6.0), "y": _fmt(y + 1.0),
                "text-anchor": "middle", "font-family": ff, "font-size": "9.8", "font-weight": "700", "fill": "#6B4400",
            }, label)
        self.provenance.zones.append({"zone_id": zone_id, "label": label, "zone_style": "membrane_bilayer", "source_ref": source_ref})
        return zg

    def draw_mitochondrion_capsule(
        self, zone_id: str, x: float, y: float, w: float, h: float,
        label: str = "Mitochondrion", label_align: str = "right", header_pos: Optional[str] = None, source_ref: str = "",
    ) -> ET.Element:
        """Draw a BioRender-grade double-membrane mitochondrion capsule with continuous cristae folds."""
        if header_pos and "left" in str(header_pos).lower():
            label_align = "left"
        elif header_pos and "right" in str(header_pos).lower():
            label_align = "right"
        ff = self._font_for(label)
        zg = _add(self.layer_comp, "g", {
            "id": f"zone-{zone_id}", "data-zone-id": zone_id, "data-zone-style": "mitochondrion", "data-source-ref": source_ref,
        })
        rx_out = min(h * 0.42, 46.0)
        # Outer smooth mitochondrial membrane
        _add(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": _fmt(rx_out), "ry": _fmt(rx_out),
            "fill": "#FDF2F3", "stroke": "#BA4656", "stroke-width": "2.0",
        })
        # Inner membrane with continuous cristae invaginations along left, right, and bottom inner walls
        pad = 6.5
        ix, iy, iw, ih = x + pad, y + pad, w - 2 * pad, h - 2 * pad
        rx_in = max(12.0, rx_out - pad)
        _add(zg, "rect", {
            "x": _fmt(ix), "y": _fmt(iy), "width": _fmt(iw), "height": _fmt(ih),
            "rx": _fmt(rx_in), "ry": _fmt(rx_in),
            "fill": "#FCE7EA", "fill-opacity": "0.52", "stroke": "#C75A69", "stroke-width": "1.2",
            "data-bio-accent": "mitochondrial-inner-membrane",
        })
        # Delicate symmetrical cristae folds on left & right interior margins (clear of central nodes!)
        cr_paths: List[str] = []
        fold_step = 22.0
        cy = iy + rx_in * 0.72
        while cy < iy + ih - rx_in * 0.72 - 12.0:
            # Left crista finger
            cr_paths.append(
                f"M {_fmt(ix + 1.0)} {_fmt(cy)} "
                f"C {_fmt(ix + 20.0)} {_fmt(cy + 1.5)}, {_fmt(ix + 20.0)} {_fmt(cy + 10.5)}, {_fmt(ix + 1.0)} {_fmt(cy + 12.0)}"
            )
            # Right crista finger
            cr_paths.append(
                f"M {_fmt(ix + iw - 1.0)} {_fmt(cy)} "
                f"C {_fmt(ix + iw - 20.0)} {_fmt(cy + 1.5)}, {_fmt(ix + iw - 20.0)} {_fmt(cy + 10.5)}, {_fmt(ix + iw - 1.0)} {_fmt(cy + 12.0)}"
            )
            cy += fold_step
        if cr_paths:
            _add(zg, "path", {
                "d": " ".join(cr_paths), "fill": "#FDF2F3", "fill-opacity": "0.75",
                "stroke": "#C75A69", "stroke-width": "1.1", "stroke-opacity": "0.55",
                "data-bio-accent": "mitochondrial-cristae",
            })

        pw = min(w - 40.0, estimate_text_width(label, 10.5, bold=True) + 20.0)
        px = (x + w - pw - 24.0) if label_align == "right" else (x + 24.0)
        _add(zg, "rect", {
            "x": _fmt(px), "y": _fmt(y - 10.0), "width": _fmt(pw), "height": "20", "rx": "6",
            "fill": "#FADCE0", "stroke": "#BA4656", "stroke-width": "0.9", "data-zone-header": "true",
        })
        _add(zg, "text", {
            "x": _fmt(px + pw / 2.0), "y": _fmt(y + 3.5),
            "text-anchor": "middle", "font-family": ff, "font-size": "10.5", "font-weight": "700", "fill": "#7A1F2E",
        }, label)
        self.provenance.zones.append({"zone_id": zone_id, "label": label, "zone_style": "mitochondrion", "source_ref": source_ref})
        return zg

    def draw_nucleus_envelope(
        self, zone_id: str, x: float, y: float, w: float, h: float,
        label: str = "Nucleus", label_align: str = "right", header_pos: Optional[str] = None, source_ref: str = "",
    ) -> ET.Element:
        """Draw a BioRender-grade double-membrane nuclear envelope with crisp nuclear pore gaps."""
        if header_pos and "left" in str(header_pos).lower():
            label_align = "left"
        elif header_pos and "right" in str(header_pos).lower():
            label_align = "right"
        ff = self._font_for(label)
        zg = _add(self.layer_comp, "g", {
            "id": f"zone-{zone_id}", "data-zone-id": zone_id, "data-zone-style": "nucleus", "data-source-ref": source_ref,
        })
        rx_out = min(h * 0.32, 34.0)
        _add(zg, "rect", {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(w), "height": _fmt(h),
            "rx": _fmt(rx_out), "ry": _fmt(rx_out),
            "fill": "#F4F0FA", "stroke": "#7358B5", "stroke-width": "2.0", "stroke-dasharray": "24,7",
        })
        _add(zg, "rect", {
            "x": _fmt(x + 5.0), "y": _fmt(y + 5.0), "width": _fmt(max(10.0, w - 10.0)), "height": _fmt(max(10.0, h - 10.0)),
            "rx": _fmt(max(10.0, rx_out - 5.0)), "ry": _fmt(max(10.0, rx_out - 5.0)),
            "fill": "none", "stroke": "#7358B5", "stroke-width": "1.2", "stroke-dasharray": "24,7", "stroke-opacity": "0.80",
            "data-bio-accent": "nuclear-inner-envelope",
        })
        pw = min(w - 40.0, estimate_text_width(label, 10.5, bold=True) + 20.0)
        px = (x + w - pw - 22.0) if label_align == "right" else (x + 22.0)
        _add(zg, "rect", {
            "x": _fmt(px), "y": _fmt(y - 10.0), "width": _fmt(pw), "height": "20", "rx": "6",
            "fill": "#E7DEF8", "stroke": "#7358B5", "stroke-width": "0.9", "data-zone-header": "true",
        })
        _add(zg, "text", {
            "x": _fmt(px + pw / 2.0), "y": _fmt(y + 3.5),
            "text-anchor": "middle", "font-family": ff, "font-size": "10.5", "font-weight": "700", "fill": "#3B2870",
        }, label)
        self.provenance.zones.append({"zone_id": zone_id, "label": label, "zone_style": "nucleus", "source_ref": source_ref})
        return zg

    def draw_node(
        self, node_id: str, x: float, y: float, w: float, h: float,
        label: str, subtitle: str = "", role: str = "process", shape: str = "rounded_rect",
        ptm_badges: Any = None, badge: str = "", fill: Optional[str] = None,
        stroke: Optional[str] = None, zone_id: str = "", source_ref: str = "",
    ) -> Dict[str, float]:
        ff = self._font_for(f"{label} {subtitle}")
        rs = self.palette["roles"].get(role, self.palette["roles"]["neutral"])
        f_col = fill or rs["fill"]
        s_col = stroke or rs["stroke"]
        ink = pick_legible_text_color(f_col, dark=rs["ink"])

        fs_main, fs_sub = 12.0, 9.8
        main_lines = wrap_text(label, max(70.0, w - 22.0), fs_main, bold=True, max_lines=3)
        sub_lines = wrap_text(subtitle, max(74.0, w - 18.0), fs_sub, bold=False, max_lines=2) if subtitle else []

        ng = _add(self.layer_nodes, "g", {
            "id": f"node-{node_id}", "data-node-id": node_id, "data-role": role,
            "data-zone-id": zone_id, "data-label": label, "data-source-ref": source_ref,
            "filter": "url(#soft-shadow)",
        })
        _draw_node_shape(ng, shape, x, y, w, h, f_col, s_col, stroke_width=1.8)

        total_h = len(main_lines) * (fs_main * 1.26) + (4.0 + len(sub_lines) * (fs_sub * 1.24) if sub_lines else 0.0)
        cur_y = y + (h - total_h) / 2.0 + fs_main * 0.85
        cx = x + w / 2.0
        for li, ln in enumerate(main_lines):
            _add(ng, "text", {
                "id": f"text-{node_id}-main-{li}", "x": _fmt(cx), "y": _fmt(cur_y),
                "text-anchor": "middle", "font-family": ff, "font-size": _fmt(fs_main),
                "font-weight": "700", "fill": ink, "data-text-role": "node-label",
            }, ln)
            cur_y += fs_main * 1.26
        if sub_lines:
            cur_y += 2.0
            sub_ink = mix_hex(ink, f_col, 0.22)
            for si, sln in enumerate(sub_lines):
                _add(ng, "text", {
                    "id": f"text-{node_id}-sub-{si}", "x": _fmt(cx), "y": _fmt(cur_y),
                    "text-anchor": "middle", "font-family": ff, "font-size": _fmt(fs_sub),
                    "fill": sub_ink, "data-text-role": "node-subtitle",
                }, sln)
                cur_y += fs_sub * 1.24
        if ptm_badges:
            _draw_ptm_badges(ng, ptm_badges, {"x": x, "y": y, "w": w, "h": h}, ff)

        bbox = {"x": x, "y": y, "w": w, "h": h, "cx": cx, "cy": y + h / 2.0}
        self.provenance.entities.append({
            "node_id": node_id, "label": label, "subtitle": subtitle, "role": role,
            "zone_id": zone_id, "source_ref": source_ref, "bbox": bbox,
        })
        return bbox

    def draw_edge(
        self, edge_id: str, x1: float, y1: float, x2: float, y2: float,
        kind: str = "activation", label: str = "", waypoints: Optional[List[Tuple[float, float]]] = None,
        curved: bool = True, color: Optional[str] = None, dashed: Optional[bool] = None,
        label_pos: Optional[Tuple[float, float]] = None, label_offset: Optional[Tuple[float, float]] = None,
        from_id: str = "", to_id: str = "", source_id: str = "", target_id: str = "", source_ref: str = "",
    ) -> ET.Element:
        from_id = from_id or source_id
        to_id = to_id or target_id
        rel = canonical_relation_type(kind)
        if rel not in self.used_relations:
            self.used_relations.append(rel)
        col = color or self.palette["relations"].get(rel, self.palette["ink"])
        is_dash = _is_dashed_relation(rel) if dashed is None else dashed
        trim = _endpoint_trim(rel)

        pts: List[Tuple[float, float]] = [(x1, y1)] + list(waypoints or []) + [(x2, y2)]
        # End tangent vector
        p_prev, p_end = pts[-2], pts[-1]
        dx_e, dy_e = p_end[0] - p_prev[0], p_end[1] - p_prev[1]
        dist_e = math.hypot(dx_e, dy_e) or 1.0
        ux_e, uy_e = dx_e / dist_e, dy_e / dist_e
        end_trim_pt = (p_end[0] - ux_e * trim, p_end[1] - uy_e * trim)

        p0, p1 = pts[0], pts[1]
        dx_s, dy_s = p1[0] - p0[0], p1[1] - p0[1]
        dist_s = math.hypot(dx_s, dy_s) or 1.0
        ux_s, uy_s = dx_s / dist_s, dy_s / dist_s
        trim_s = trim if rel in ("bidirectional", "binding") else 0.0
        start_trim_pt = (p0[0] + ux_s * trim_s, p0[1] + uy_s * trim_s)

        if len(pts) == 2 and curved and abs(x2 - x1) > 10 and abs(y2 - y1) > 10:
            c_dy = (end_trim_pt[1] - start_trim_pt[1]) * 0.45
            path_d = (
                f"M {_fmt(start_trim_pt[0])} {_fmt(start_trim_pt[1])} "
                f"C {_fmt(start_trim_pt[0])} {_fmt(start_trim_pt[1] + c_dy)}, "
                f"{_fmt(end_trim_pt[0])} {_fmt(end_trim_pt[1] - c_dy)}, "
                f"{_fmt(end_trim_pt[0])} {_fmt(end_trim_pt[1])}"
            )
            mid_x, mid_y = (start_trim_pt[0] + end_trim_pt[0]) / 2.0, (start_trim_pt[1] + end_trim_pt[1]) / 2.0
        else:
            # Smooth rounded polyline through waypoints
            draw_pts = [start_trim_pt] + pts[1:-1] + [end_trim_pt]
            if len(draw_pts) == 2:
                path_d = f"M {_fmt(draw_pts[0][0])} {_fmt(draw_pts[0][1])} L {_fmt(draw_pts[1][0])} {_fmt(draw_pts[1][1])}"
                mid_x, mid_y = (draw_pts[0][0] + draw_pts[1][0]) / 2.0, (draw_pts[0][1] + draw_pts[1][1]) / 2.0
            else:
                segs = [f"M {_fmt(draw_pts[0][0])} {_fmt(draw_pts[0][1])}"]
                for i in range(1, len(draw_pts) - 1):
                    a, b, c = draw_pts[i - 1], draw_pts[i], draw_pts[i + 1]
                    d1 = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
                    d2 = math.hypot(c[0] - b[0], c[1] - b[1]) or 1.0
                    r = min(10.0, d1 * 0.35, d2 * 0.35)
                    q0 = (b[0] - (b[0] - a[0]) / d1 * r, b[1] - (b[1] - a[1]) / d1 * r)
                    q1 = (b[0] + (c[0] - b[0]) / d2 * r, b[1] + (c[1] - b[1]) / d2 * r)
                    segs.append(f"L {_fmt(q0[0])} {_fmt(q0[1])} Q {_fmt(b[0])} {_fmt(b[1])} {_fmt(q1[0])} {_fmt(q1[1])}")
                segs.append(f"L {_fmt(draw_pts[-1][0])} {_fmt(draw_pts[-1][1])}")
                path_d = " ".join(segs)
                mi = len(draw_pts) // 2
                mid_x = (draw_pts[mi - 1][0] + draw_pts[mi][0]) / 2.0
                mid_y = (draw_pts[mi - 1][1] + draw_pts[mi][1]) / 2.0

        eg = _add(self.layer_edges, "g", {
            "id": f"edge-{edge_id}", "data-edge-id": edge_id,
            "data-from": from_id, "data-to": to_id, "data-relation-type": rel,
            "data-source-ref": source_ref,
            "data-start-pt": f"{_fmt(x1)},{_fmt(y1)}", "data-end-pt": f"{_fmt(x2)},{_fmt(y2)}",
            "data-start-dir": f"{_fmt(ux_s)},{_fmt(uy_s)}", "data-end-dir": f"{_fmt(ux_e)},{_fmt(uy_e)}",
        })
        pa = {"d": path_d, "fill": "none", "stroke": col, "stroke-width": "2.0", "stroke-linecap": "round", "stroke-linejoin": "round", "data-edge-path": "true"}
        if is_dash:
            pa["stroke-dasharray"] = "6,4"
        _add(eg, "path", pa)
        _draw_endpoint_marker(eg, rel, x2, y2, ux_e, uy_e, col, is_start=False)
        if rel in ("bidirectional", "binding"):
            _draw_endpoint_marker(eg, rel, x1, y1, -ux_s, -uy_s, col, is_start=True)

        if label:
            ff = self._font_for(label)
            if label_pos:
                lx, ly = label_pos
            elif label_offset:
                lx, ly = mid_x + float(label_offset[0]), mid_y + float(label_offset[1])
            else:
                lx, ly = mid_x, mid_y
            fs = 9.6
            lw = estimate_text_width(label, fs) + 12.0
            lh = fs + 7.2
            lg = _add(self.layer_edge_labels, "g", {
                "id": f"edge-label-{edge_id}", "data-edge-label": "true", "data-for-edge-id": edge_id,
            })
            _add(lg, "rect", {
                "x": _fmt(lx - lw / 2.0), "y": _fmt(ly - lh / 2.0), "width": _fmt(lw), "height": _fmt(lh),
                "rx": "4", "fill": "#FFFFFF", "fill-opacity": "0.96", "stroke": col, "stroke-opacity": "0.35", "stroke-width": "0.85",
            })
            _add(lg, "text", {
                "x": _fmt(lx), "y": _fmt(ly + fs * 0.34), "text-anchor": "middle",
                "font-family": ff, "font-size": _fmt(fs), "fill": self.palette["ink"],
            }, label)

        self.provenance.edges.append({
            "edge_id": edge_id, "source": from_id, "target": to_id,
            "relation_type": rel, "label": label, "source_ref": source_ref,
        })
        return eg

    def draw_data_subplot(
        self, panel_id: str, x: float, y: float, w: float, h: float,
        data_source: Path | str = "", x_column: str = "", y_columns: Optional[List[str]] = None,
        chart_type: str = "grouped_bar", error_columns: Optional[Dict[str, str]] = None,
        x_label: str = "", y_label: str = "", show_values: bool = True,
        dual_axis: str = "auto", source_ref: str = "", csv_path: Optional[Path | str] = None,
        panel_label: str = "", title: str = "",
    ) -> Dict[str, Any]:
        """Render a publication-grade CSV/TSV/JSON/XLSX vector chart with auto dual-axis for mixed units."""
        from diagram_engine import _render_chart_panel
        ds = str(data_source or csv_path or "")
        y_cols = list(y_columns or [])
        if panel_label or title:
            self.add_panel_frame(panel_id, x, y, w, h, letter=panel_label, title=title)
            cy, ch = y + 32.0, max(120.0, h - 38.0)
        else:
            cy, ch = y, h
        panel = {
            "id": panel_id, "kind": "chart", "chart_type": chart_type,
            "data_source": ds, "x_column": x_column, "y_columns": y_cols,
            "error_columns": error_columns or {}, "x_label": x_label, "y_label": y_label,
            "show_values": show_values, "dual_axis": dual_axis, "source_ref": source_ref,
        }
        ff = self._font_for(f"{x_label} {y_label} {' '.join(y_cols)}")
        cb = _render_chart_panel(self.layer_charts, panel, x, cy, w, ch, self.palette, ff)
        self.provenance.chart_bindings.append(cb)
        self.chart_legend_entries.extend(cb.get("legend_entries", []))
        return cb

    def draw_legend(self, x: float = 28.0, y: Optional[float] = None, width: Optional[float] = None) -> float:
        w = width if width is not None else (self.width - 56.0)
        ly = y if y is not None else (self.height - 96.0)
        leg_h = _render_legend_bar(
            self.layer_legend, x, ly, w,
            self.used_relations, self.chart_legend_entries,
            self.palette, self.font_family, self.use_zh,
        )
        self.provenance.legend_items = [
            {"kind": "relation", "relation_type": r, "color": self.palette["relations"].get(r, self.palette["ink"])}
            for r in self.used_relations
        ] + list(self.chart_legend_entries)
        return leg_h

    def draw_footer(self, y: Optional[float] = None) -> None:
        parts = []
        if self.schematic_not_experimental_data and not self.provenance.chart_bindings:
            parts.append("示意图声明：概念/机制结构图（非实验原始数据曲线）" if self.use_zh else "Schematic note: conceptual/mechanism diagram (not raw experimental plot)")
        elif self.provenance.chart_bindings:
            srcs = ", ".join(Path(str(cb["data_source"])).name for cb in self.provenance.chart_bindings if cb.get("data_source"))
            parts.append(f"数据绑定来源：{srcs}" if self.use_zh else f"Data-bound source: {srcs}")
        if self.source_citation:
            parts.append(self.source_citation)
        if parts:
            fy = y if y is not None else (self.height - 14.0)
            _add(self.layer_footer, "text", {
                "id": "figure-provenance-footer", "x": "28", "y": _fmt(fy),
                "font-family": self.font_family, "font-size": "9.2", "fill": self.palette["muted_ink"],
            }, " | ".join(parts))

    def save(self, svg_path: Path | str, provenance_path: Optional[Path | str] = None) -> Path:
        p = Path(svg_path)
        self.bg_rect.set("width", _fmt(self.width))
        self.bg_rect.set("height", _fmt(self.height))
        phys_w = self.preset["width_mm"]
        phys_h = round(phys_w * (self.height / max(1.0, self.width)), 2)
        self.root.set("width", f"{phys_w:.1f}mm")
        self.root.set("height", f"{phys_h:.1f}mm")
        self.root.set("viewBox", f"0 0 {_fmt(self.width)} {_fmt(self.height)}")
        ET.indent(self.root, space="  ")
        xml_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(self.root, encoding="unicode") + "\n"
        atomic_write_text(p, xml_text)
        if provenance_path:
            self.provenance.save(provenance_path)
        return p
