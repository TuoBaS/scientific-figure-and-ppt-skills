#!/usr/bin/env python3
"""Composable Mode B Pure-Python SVG Library (SetupCanvas + ProvenanceTracker) for bespoke
experimental apparatus schematics, wet-lab biological protocols, workflows, and paired charts."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_diagram import (
    _arrow_polygon,
    _nice_axis_max,
    _polyline_to_svg_path,
    _render_data_panel_svg,
    _render_parameter_table_svg,
    _shorten_segment_end,
    _tbar_endpoints,
)
from common import (
    FLOW_MODALITIES,
    PALETTES,
    discover_font_stack,
    estimate_text_width,
    normalize_modality,
    wrap_text,
    write_json,
    write_text,
    xml_escape,
)
from symbols import default_symbol_size, render_entity_svg, resolve_symbol


KIT_MODALITY_MAP: Dict[str, str] = {
    "material": "material_sample",
    "energy": "optical_beam",
    "control_data": "control_data_signal",
    "process_step": "workflow_sequence",
    "feedback_recycle": "feedback_loop",
    "waste_exhaust": "waste_exhaust",
}


class ProvenanceTracker:
    """Tracks every entity, flow, table, chart, source citation, and uncertainty into provenance.json."""

    def __init__(self, path: Union[str, Path] = "/app/work/provenance.json") -> None:
        self.path = Path(path)
        self.entities: List[Dict[str, Any]] = []
        self.flows: List[Dict[str, Any]] = []
        self.zones: List[Dict[str, Any]] = []
        self.sources: List[Dict[str, Any]] = []
        self.source_facts: List[Dict[str, Any]] = []
        self.uncertainties: List[Dict[str, str]] = []
        self.data_panels: List[Dict[str, Any]] = []
        self.parameter_tables: List[Dict[str, Any]] = []
        self._seen_sources: set = set()

    def add_source(self, file_name: str, role: str = "Primary source") -> None:
        key = (file_name, role)
        if file_name and key not in self._seen_sources:
            self._seen_sources.add(key)
            self.sources.append({"file": file_name, "role": role})

    def add_source_fact(self, value: Union[str, float, int], unit: str, raw: str = "") -> None:
        self.source_facts.append({"value": str(value), "unit": str(unit), "raw": raw or f"{value} {unit}"})

    def add_uncertainty(self, item: str, reason: str = "Not stated in source", impact: str = "Explicitly disclosed") -> None:
        self.uncertainties.append({"item": item, "reason": reason, "impact": impact})

    def record_entity(self, eid: str, label: str, symbol: str, params: List[Dict[str, str]], step: str, source_ref: Any) -> None:
        sref = source_ref if isinstance(source_ref, dict) else {"file": str(source_ref or ""), "location": "", "quote": ""}
        if sref.get("file"):
            self.add_source(sref["file"])
        self.entities.append({
            "id": eid, "svg_id": f"entity-{eid}", "label": label, "symbol": symbol,
            "step_number": step, "parameters": params, "source_ref": sref,
        })

    def record_flow(self, fid: str, src: str, tgt: str, modality: str, label: str, bidirectional: bool, source_ref: Any) -> None:
        sref = source_ref if isinstance(source_ref, dict) else {"file": str(source_ref or ""), "location": "", "quote": ""}
        if sref.get("file"):
            self.add_source(sref["file"])
        self.flows.append({
            "id": fid, "svg_id": f"flow-{fid}", "source": src, "target": tgt,
            "modality": modality, "label": label, "bidirectional": bidirectional, "source_ref": sref,
        })

    def to_dict(self, title: str = "", diagram_type: str = "bespoke_setup_kit", svg_path: str = "") -> Dict[str, Any]:
        return {
            "schema_version": "5.0.0",
            "title": title,
            "diagram_type": diagram_type,
            "svg_file": svg_path,
            "zones": self.zones,
            "entities": self.entities,
            "flows": self.flows,
            "sources": self.sources,
            "source_facts": self.source_facts,
            "uncertainties": self.uncertainties,
            "data_panels": self.data_panels,
            "parameter_tables": self.parameter_tables,
        }

    def save(self, out_path: Optional[Union[str, Path]] = None, **meta: Any) -> Path:
        target = Path(out_path) if out_path else self.path
        write_json(target, self.to_dict(**meta))
        return target


class SetupCanvas:
    """Composable publication-grade SVG canvas with semantic <g> layers and ProvenanceTracker."""

    def __init__(
        self,
        width: float = 1280,
        height: float = 760,
        title: str = "Experimental Setup & Workflow",
        subtitle: str = "",
        palette: str = "okabe_ito",
        language: str = "bilingual",
        provenance_path: Union[str, Path] = "/app/work/provenance.json",
        source_files: Optional[Sequence[Any]] = None,
        source_materials: Optional[Sequence[Any]] = None,
    ) -> None:
        self.width = float(width)
        self.height = float(height)
        self.title = title
        self.subtitle = subtitle
        self.palette_key = palette if palette in PALETTES else "okabe_ito"
        self.palette = PALETTES[self.palette_key]
        self.language = language
        self.fonts = discover_font_stack()
        self.provenance = ProvenanceTracker(provenance_path)
        for sf in (source_files or []) or (source_materials or []):
            if isinstance(sf, dict):
                self.provenance.add_source(str(sf.get("file") or sf.get("path") or ""), str(sf.get("role") or "Primary source"))
            elif sf:
                self.provenance.add_source(str(sf))

        self._zones: List[str] = []
        self._flows: List[str] = []
        self._entities: List[str] = []
        self._flow_labels: List[str] = []
        self._charts: List[str] = []
        self._tables: List[str] = []
        self._legend: List[str] = []
        self._footer: List[str] = []

        self._ports: Dict[str, Dict[str, Tuple[float, float]]] = {}
        self._bboxes: Dict[str, Tuple[float, float, float, float]] = {}
        self._symbols: Dict[str, str] = {}
        self._active_modalities: List[str] = []
        self._auto_idx = 0

    def _next_id(self, prefix: str) -> str:
        self._auto_idx += 1
        return f"{prefix}_{self._auto_idx}"

    def _norm_params(self, params: Optional[Sequence[Any]]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for p in (params or []):
            if isinstance(p, dict):
                raw_s = str(p.get("raw") or f"{p.get('value', '')} {p.get('unit', '')}".strip())
                out.append({"name": str(p.get("name", "")), "value": str(p.get("value", "")), "unit": str(p.get("unit", "")), "raw": raw_s})
            elif str(p).strip():
                out.append({"name": "", "value": str(p).strip(), "unit": "", "raw": str(p).strip()})
        return out

    def _add_entity(
        self,
        symbol: str,
        x: float,
        y: float,
        label: str,
        w: Optional[float] = None,
        h: Optional[float] = None,
        sublabel: str = "",
        step: str = "",
        params: Optional[Sequence[Any]] = None,
        badges: Optional[Sequence[str]] = None,
        count: int = 1,
        color: str = "",
        id: str = "",
        source_ref: Any = "",
    ) -> str:
        eid = id or self._next_id(symbol)
        sym = resolve_symbol(symbol)
        p_norm = self._norm_params(params)
        ent = {
            "id": eid, "label": label, "sublabel": sublabel, "symbol": sym,
            "step_number": str(step or ""), "count": max(1, int(count)),
            "parameters": p_norm, "badges": [str(b) for b in (badges or [])], "color": color,
        }
        dw, dh = default_symbol_size(sym, ent)
        ew, eh = float(w or dw), float(h or dh)
        markup, ports = render_entity_svg(ent, float(x), float(y), ew, eh, self.palette, accent_color=color)
        self._entities.append(markup)
        self._ports[eid] = ports
        self._bboxes[eid] = (float(x), float(y), ew, eh)
        self._symbols[eid] = sym
        self.provenance.record_entity(eid, label, sym, p_norm, str(step or ""), source_ref)
        return eid

    # --- Apparatus & Lab-Hardware Vector Symbols ---

    def port(self, eid: str, side: str = "center") -> Tuple[float, float]:
        """Return (x, y) coordinates of an entity's anchor port (left/right/top/bottom/center)."""
        ports = self._ports.get(eid, {})
        if side in ports:
            return ports[side]
        bx, by, bw, bh = self._bboxes.get(eid, (0.0, 0.0, 0.0, 0.0))
        return (bx + bw / 2.0, by + bh / 2.0)

    def draw_laser_source(self, x: float, y: float, label: str, **kw: Any) -> str:
        return self._add_entity("laser", x, y, label, **kw)

    def draw_lens_or_mirror(self, x: float, y: float, label: str, kind: str = "lens", **kw: Any) -> str:
        sym = kind if kind in ("lens", "mirror", "dichroic", "beam_splitter", "prism", "grating") else "lens"
        return self._add_entity(sym, x, y, label, **kw)

    def draw_reactor_or_flowcell(self, x: float, y: float, label: str, kind: str = "reactor", **kw: Any) -> str:
        sym = kind if kind in ("reactor", "electrode_cell", "furnace", "cryostat", "sample_stage") else "reactor"
        return self._add_entity(sym, x, y, label, **kw)

    def draw_pump_or_mfc(self, x: float, y: float, label: str, kind: str = "mfc", **kw: Any) -> str:
        sym = kind if kind in ("pump", "mfc", "syringe_pump", "gas_cylinder", "filter", "waste_exhaust") else "mfc"
        return self._add_entity(sym, x, y, label, **kw)

    def draw_valve(self, x: float, y: float, label: str, **kw: Any) -> str:
        return self._add_entity("valve", x, y, label, **kw)

    def draw_sensor_or_detector(self, x: float, y: float, label: str, kind: str = "detector", **kw: Any) -> str:
        sym = kind if kind in ("detector", "oscilloscope", "daq_pc", "power_supply") else "detector"
        return self._add_entity(sym, x, y, label, **kw)

    def draw_microscope_or_spectrometer(self, x: float, y: float, label: str, kind: str = "spectrometer", **kw: Any) -> str:
        sym = kind if kind in ("microscope", "spectrometer", "chromatography") else "spectrometer"
        return self._add_entity(sym, x, y, label, **kw)

    def draw_bio_unit(self, x: float, y: float, label: str, kind: str = "cell_culture", **kw: Any) -> str:
        valid = (
            "cell_culture", "thermocycler", "centrifuge", "sequencer", "microfluidic_chip",
            "bioreactor", "incubator", "well_plate", "sample_vial", "membrane_zone", "protein_node", "gene_locus",
        )
        sym = kind if kind in valid else resolve_symbol(kind)
        return self._add_entity(sym, x, y, label, **kw)

    # --- Roadmap, Workflow, Tables, Mini-Charts & Legend ---

    def draw_zone(self, x: float, y: float, w: float, h: float, label: str, color: str = "", fill: str = "", id: str = "") -> str:
        zid = id or self._next_id("zone")
        idx = len(self._zones)
        z_fill = fill or self.palette["zone_fills"][idx % len(self.palette["zone_fills"])]
        z_stroke = color or self.palette["zone_strokes"][idx % len(self.palette["zone_strokes"])]
        hdr_bg = color or self.palette["phase_headers"][idx % len(self.palette["phase_headers"])]
        pill_w = min(w - 16.0, estimate_text_width(label, 10.2, bold=True) + 22.0)
        lbl_fit = wrap_text(label, pill_w - 14.0, 10.2, bold=True, max_lines=1)[0]
        self._zones.append(
            f'    <g id="zone-{xml_escape(zid)}" class="diagram-zone" data-zone-id="{xml_escape(zid)}">\n'
            f'      <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="{z_fill}" stroke="{z_stroke}" stroke-width="1.4" stroke-dasharray="6,3"/>\n'
            f'      <rect x="{x + 10:.1f}" y="{y - 11:.1f}" width="{pill_w:.1f}" height="22" rx="11" fill="{hdr_bg}"/>\n'
            f'      <text x="{x + 10 + pill_w / 2:.1f}" y="{y + 3.6:.1f}" text-anchor="middle" font-size="10.2" font-weight="700" fill="#FFFFFF">{xml_escape(lbl_fit)}</text>\n'
            f'    </g>'
        )
        self.provenance.zones.append({"id": zid, "label": label})
        return zid

    def draw_phase_lane(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        phase_num: Union[str, int],
        title: str,
        objective: str = "",
        deliverables: Optional[Sequence[str]] = None,
        color: str = "",
        id: str = "",
    ) -> str:
        zid = id or self._next_id("phase")
        idx = len(self._zones)
        z_fill = self.palette["zone_fills"][idx % len(self.palette["zone_fills"])]
        z_stroke = color or self.palette["zone_strokes"][idx % len(self.palette["zone_strokes"])]
        hdr_bg = color or self.palette["phase_headers"][idx % len(self.palette["phase_headers"])]
        parts = [
            f'    <g id="zone-{xml_escape(zid)}" class="diagram-zone" data-zone-id="{xml_escape(zid)}">',
            f'      <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="{z_fill}" stroke="{z_stroke}" stroke-width="1.4" stroke-opacity="0.65"/>',
            f'      <path d="M {x:.1f} {y + 10:.1f} Q {x:.1f} {y:.1f} {x + 10:.1f} {y:.1f} L {x + w - 10:.1f} {y:.1f} Q {x + w:.1f} {y:.1f} {x + w:.1f} {y + 10:.1f} L {x + w:.1f} {y + 54:.1f} L {x:.1f} {y + 54:.1f} Z" fill="{hdr_bg}"/>',
            f'      <text x="{x + 14:.1f}" y="{y + 19:.1f}" font-size="9.8" font-weight="700" fill="#E2E8F0">Phase {xml_escape(phase_num)}</text>',
            f'      <text x="{x + 14:.1f}" y="{y + 38:.1f}" font-size="12.2" font-weight="700" fill="#FFFFFF">{xml_escape(wrap_text(title, w - 26.0, 12.2, bold=True, max_lines=1)[0])}</text>',
        ]
        if objective:
            parts.append(f'      <text x="{x + 14:.1f}" y="{y + 50:.1f}" font-size="8.8" fill="#F1F5F9">{xml_escape(wrap_text(objective, w - 24.0, 8.8, max_lines=1)[0])}</text>')
        if deliverables:
            d_list = list(deliverables)
            d_h = 24.0 + len(d_list) * 16.0
            d_y = y + h - d_h - 10.0
            parts.append(f'      <rect x="{x + 12:.1f}" y="{d_y:.1f}" width="{w - 24:.1f}" height="{d_h:.1f}" rx="6" fill="#FFFFFF" stroke="{z_stroke}" stroke-width="1.0" stroke-dasharray="4,2"/>')
            parts.append(f'      <text x="{x + 20:.1f}" y="{d_y + 15:.1f}" font-size="9.4" font-weight="700" fill="{hdr_bg}">阶段产出 / Deliverables</text>')
            for di, dtxt in enumerate(d_list):
                parts.append(f'      <text x="{x + 20:.1f}" y="{d_y + 30 + di * 15.5:.1f}" font-size="9.2" fill="{self.palette["text_secondary"]}">{xml_escape(wrap_text("• " + dtxt, w - 38.0, 9.2, max_lines=1)[0])}</text>')
        parts.append("    </g>")
        self._zones.append("\n".join(parts))
        self.provenance.zones.append({"id": zid, "label": title, "phase_number": str(phase_num)})
        return zid

    def draw_step_card(self, x: float, y: float, w: float, h: float, title: str, **kw: Any) -> str:
        return self._add_entity("milestone_card", x, y, title, w=w, h=h, **kw)

    def draw_decision_diamond(self, x: float, y: float, w: float, h: float, label: str, **kw: Any) -> str:
        return self._add_entity("decision_gate", x, y, label, w=w, h=h, **kw)

    def _resolve_endpoint(
        self, ref: Union[str, Tuple[float, float]], other: Union[str, Tuple[float, float]], port: str = ""
    ) -> Tuple[Tuple[float, float], str]:
        if isinstance(ref, (tuple, list)):
            return (float(ref[0]), float(ref[1])), ""
        eid = str(ref)
        if eid not in self._ports:
            raise KeyError(f"Unknown entity id in draw_flow_arrow: {eid!r}")
        if port and port in self._ports[eid]:
            return self._ports[eid][port], eid
        # Auto-select nearest side toward other endpoint
        b = self._bboxes[eid]
        cx, cy = b[0] + b[2] / 2.0, b[1] + b[3] / 2.0
        if isinstance(other, (tuple, list)):
            ox, oy = float(other[0]), float(other[1])
        elif str(other) in self._bboxes:
            ob = self._bboxes[str(other)]
            ox, oy = ob[0] + ob[2] / 2.0, ob[1] + ob[3] / 2.0
        else:
            ox, oy = cx + 100.0, cy
        dx, dy = ox - cx, oy - cy
        if abs(dx) >= abs(dy) * 0.85:
            p = "right" if dx >= 0 else "left"
        else:
            p = "bottom" if dy >= 0 else "top"
        return self._ports[eid][p], eid

    def draw_flow_arrow(
        self,
        source: Union[str, Tuple[float, float]],
        target: Union[str, Tuple[float, float]],
        modality: str = "process_step",
        label: str = "",
        branch: str = "",
        source_port: str = "",
        target_port: str = "",
        waypoints: Optional[Sequence[Tuple[float, float]]] = None,
        source_offset: Tuple[float, float] = (0.0, 0.0),
        target_offset: Tuple[float, float] = (0.0, 0.0),
        bidirectional: bool = False,
        id: str = "",
        source_ref: Any = "",
    ) -> str:
        fid = id or self._next_id("flow")
        mod_key = KIT_MODALITY_MAP.get(modality, normalize_modality(modality))
        if mod_key not in self._active_modalities:
            self._active_modalities.append(mod_key)
        mcfg = FLOW_MODALITIES.get(mod_key, FLOW_MODALITIES["workflow_sequence"])

        p1, src_id = self._resolve_endpoint(source, target, source_port)
        p2, tgt_id = self._resolve_endpoint(target, source, target_port)
        p1 = (p1[0] + float(source_offset[0]), p1[1] + float(source_offset[1]))
        p2 = (p2[0] + float(target_offset[0]), p2[1] + float(target_offset[1]))
        if waypoints:
            pts = [p1] + [(float(wx), float(wy)) for wx, wy in waypoints] + [p2]
        elif abs(p1[0] - p2[0]) <= 3.0 or abs(p1[1] - p2[1]) <= 3.0:
            pts = [p1, p2]
        else:
            mid_x = (p1[0] + p2[0]) / 2.0
            pts = [p1, (mid_x, p1[1]), (mid_x, p2[1]), p2]

        draw_pts = list(pts)
        draw_pts[-1] = _shorten_segment_end(draw_pts[-2], draw_pts[-1], trim=7.5)
        if bidirectional and len(draw_pts) >= 2:
            draw_pts[0] = _shorten_segment_end(draw_pts[1], draw_pts[0], trim=7.5)

        stroke_c = mcfg["color"]
        stroke_w = mcfg["width"]
        dash_attr = f' stroke-dasharray="{mcfg["dasharray"]}"' if mcfg.get("dasharray") else ""
        path_d = _polyline_to_svg_path(draw_pts, corner_r=0.0 if mcfg.get("routing") == "optical" else 6.0)

        fg = [
            f'    <g id="flow-{xml_escape(fid)}" class="diagram-flow" data-flow-id="{xml_escape(fid)}" '
            f'data-source="{xml_escape(src_id)}" data-target="{xml_escape(tgt_id)}" data-modality="{xml_escape(mod_key)}">'
        ]
        if mcfg.get("halo"):
            fg.append(f'      <path d="{path_d}" fill="none" stroke="{mcfg["halo"]}" stroke-width="{stroke_w + 4.4:.1f}" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.65"/>')
        fg.append(f'      <path d="{path_d}" fill="none" stroke="{stroke_c}" stroke-width="{stroke_w:.1f}"{dash_attr} stroke-linecap="round" stroke-linejoin="round"/>')
        if mcfg.get("end_cap") == "t_bar":
            tb1, tb2 = _tbar_endpoints(pts[-1], pts[-2], half_w=6.8)
            fg.append(f'      <line x1="{tb1[0]:.1f}" y1="{tb1[1]:.1f}" x2="{tb2[0]:.1f}" y2="{tb2[1]:.1f}" stroke="{stroke_c}" stroke-width="2.6" stroke-linecap="round"/>')
        else:
            fg.append(f'      <polygon points="{_arrow_polygon(pts[-1], pts[-2])}" fill="{stroke_c}"/>')
        if bidirectional:
            fg.append(f'      <polygon points="{_arrow_polygon(pts[0], pts[1])}" fill="{stroke_c}"/>')
        if mcfg.get("edge_badge"):
            bx = (pts[-2][0] + pts[-1][0] * 2.0) / 3.0
            by = (pts[-2][1] + pts[-1][1] * 2.0) / 3.0 - 12.0
            fg.append(f'      <circle cx="{bx:.1f}" cy="{by:.1f}" r="9.5" fill="#FEF3C7" stroke="{stroke_c}" stroke-width="1.3"/>')
            fg.append(f'      <text x="{bx:.1f}" y="{by + 3.3:.1f}" text-anchor="middle" font-size="8.6" font-weight="700" fill="{stroke_c}">{xml_escape(mcfg["edge_badge"])}</text>')
        fg.append("    </g>")
        self._flows.append("\n".join(fg))

        disp = f"{branch}: {label}" if (branch and label and branch.lower() not in label.lower()) else (branch or label)
        if disp:
            best_i = max(range(len(pts) - 1), key=lambda i: math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]))
            sa, sb = pts[best_i], pts[best_i + 1]
            mx, my = (sa[0] + sb[0]) / 2.0, (sa[1] + sb[1]) / 2.0 - 11.0
            lw = estimate_text_width(disp, 9.5, bold=True) + 18.0
            pill_fill, pill_stroke, pill_tc = "#FFFFFF", stroke_c, self.palette["text_primary"]
            is_gate = bool(branch) or (src_id in self._symbols and self._symbols[src_id] == "decision_gate")
            if is_gate:
                low = disp.lower()
                if any(k in low for k in ("no", "fail", "iterate", "未达标", "反馈")):
                    pill_fill, pill_stroke, pill_tc = "#FFF1F2", "#BE123C", "#9F1239"
                elif any(k in low for k in ("yes", "pass", "ok", "达标", "通过")):
                    pill_fill, pill_stroke, pill_tc = "#ECFDF5", "#047857", "#065F46"
            self._flow_labels.append(
                f'    <g id="flow-label-{xml_escape(fid)}" class="flow-label" data-flow-id="{xml_escape(fid)}">\n'
                f'      <rect x="{mx - lw / 2:.1f}" y="{my - 9:.1f}" width="{lw:.1f}" height="18.5" rx="4.5" fill="{pill_fill}" fill-opacity="0.96" stroke="{pill_stroke}" stroke-width="1.0"/>\n'
                f'      <text x="{mx:.1f}" y="{my + 3.5:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="{pill_tc}">{xml_escape(disp)}</text>\n'
                f'    </g>'
            )

        self.provenance.record_flow(fid, src_id, tgt_id, mod_key, disp, bidirectional, source_ref)
        return fid

    def draw_parameter_table(
        self, x: float, y: float, w: float, title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]], source_ref: Any = ""
    ) -> None:
        h_list = [str(h) for h in headers]
        r_list = [[str(c) for c in r] for r in rows]
        pt_h = 28.0 + 24.0 + len(r_list) * 22.0 + 12.0
        pt_dict = {"title": title, "headers": h_list, "rows": r_list}
        self._tables.append(_render_parameter_table_svg(pt_dict, (float(x), float(y), float(w), pt_h), self.palette))
        self.provenance.parameter_tables.append({"title": title, "headers": h_list, "rows": r_list, "source_ref": source_ref})

    def draw_mini_bar_chart(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        categories: Sequence[str],
        series_dict: Optional[Dict[str, Sequence[float]]] = None,
        err_dict: Optional[Dict[str, Sequence[float]]] = None,
        x_label: str = "",
        y_label: str = "",
        y_unit: str = "",
        source_file: str = "",
        panel_label: str = "(b)",
        series: Optional[Dict[str, Sequence[float]]] = None,
        errors: Optional[Dict[str, Sequence[float]]] = None,
        source_ref: str = "",
    ) -> None:
        s_map = series_dict if series_dict is not None else (series or {})
        e_map = err_dict if err_dict is not None else errors
        src_f = source_file or source_ref
        s_names = list(s_map.keys())
        rows: List[Dict[str, Any]] = []
        err_cols: List[str] = []
        for sn in s_names:
            if e_map and sn in e_map:
                err_cols.append(f"{sn}__err")
        for idx, cat in enumerate(categories):
            row: Dict[str, Any] = {"_x": str(cat)}
            for sn in s_names:
                vals = s_map[sn]
                row[sn] = vals[idx] if idx < len(vals) else 0.0
                if e_map and sn in e_map:
                    ev = e_map[sn]
                    row[f"{sn}__err"] = ev[idx] if idx < len(ev) else 0.0
            rows.append(row)
        dp = {
            "panel_label": panel_label, "title": title, "chart_type": "bar",
            "source_file": src_f, "data": rows, "x_col": "_x",
            "y_cols": s_names, "err_cols": err_cols, "series_labels": s_names,
            "x_label": x_label or "Condition", "y_label": y_label or "Value",
            "y_unit": y_unit, "show_values": True,
        }
        markup, meta = _render_data_panel_svg(dp, (float(x), float(y), float(w), float(h)), self.palette)
        self._charts.append(markup)
        self.provenance.data_panels.append(meta)
        if src_f:
            self.provenance.add_source(Path(src_f).name, "Chart source data")

    def add_legend(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        w: Optional[float] = None,
        title: str = "图例 / Legend",
        modalities: Optional[Sequence[str]] = None,
    ) -> None:
        mods = [KIT_MODALITY_MAP.get(m, normalize_modality(m)) for m in modalities] if modalities else list(self._active_modalities)
        if not mods:
            return
        lx = float(x if x is not None else 36.0)
        lw = float(w if w is not None else self.width - 72.0)
        max_cols = max(2, min(4, int((lw - 28.0) // 255.0)))
        cols = min(max_cols, len(mods))
        n_rows = math.ceil(len(mods) / max(1, cols))
        lh = 34.0 + n_rows * 24.0 + 10.0
        ly = float(y if y is not None else self.height - lh - 56.0)
        col_w = (lw - 28.0) / max(1, cols)

        parts = [
            f'    <rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="8" fill="#F8FAFC" stroke="{self.palette["canvas_border"]}" stroke-width="1.2"/>',
            f'    <text x="{lx + 14:.1f}" y="{ly + 20:.1f}" font-size="10.8" font-weight="700" fill="{self.palette["text_primary"]}">{xml_escape(title)}</text>',
        ]
        for idx, mod in enumerate(mods):
            mcfg = FLOW_MODALITIES.get(mod, FLOW_MODALITIES["workflow_sequence"])
            r_i, c_i = idx // cols, idx % cols
            ix, iy = lx + 14.0 + c_i * col_w, ly + 40.0 + r_i * 24.0
            dash_attr = f' stroke-dasharray="{mcfg["dasharray"]}"' if mcfg.get("dasharray") else ""
            lbl = mcfg["label_en"] if self.language == "en" else (mcfg["label_zh"] if self.language.startswith("zh") else f'{mcfg["label_zh"]} ({mcfg["label_en"]})')
            lbl_fit = wrap_text(lbl, col_w - 50.0, 9.8, max_lines=1)[0]
            parts.append(f'    <g class="legend-item" data-modality="{xml_escape(mod)}">')
            parts.append(f'      <line x1="{ix:.1f}" y1="{iy - 3:.1f}" x2="{ix + 26:.1f}" y2="{iy - 3:.1f}" stroke="{mcfg["color"]}" stroke-width="{mcfg["width"]:.1f}"{dash_attr}/>')
            if mcfg.get("end_cap") == "t_bar":
                parts.append(f'      <line x1="{ix + 29:.1f}" y1="{iy - 8.5:.1f}" x2="{ix + 29:.1f}" y2="{iy + 2.5:.1f}" stroke="{mcfg["color"]}" stroke-width="2.4" stroke-linecap="round"/>')
            else:
                parts.append(f'      <polygon points="{ix + 33:.1f},{iy - 3:.1f} {ix + 25:.1f},{iy - 6.8:.1f} {ix + 25:.1f},{iy + 0.8:.1f}" fill="{mcfg["color"]}"/>')
            parts.append(f'      <text x="{ix + 40:.1f}" y="{iy + 0.8:.1f}" font-size="9.8" fill="{self.palette["text_secondary"]}">{xml_escape(lbl_fit)}</text>')
            parts.append("    </g>")
        self._legend = parts

    def add_footer(self, notes: str = "", uncertainties: Optional[Sequence[str]] = None) -> None:
        fy = self.height - 34.0
        if uncertainties:
            fy = self.height - 54.0
        if notes:
            fit_n = wrap_text(notes, self.width - 76.0, 9.4, max_lines=1)[0]
            self._footer.append(f'    <text x="38" y="{fy:.1f}" font-size="9.4" fill="{self.palette["text_muted"]}">{xml_escape(fit_n)}</text>')
            fy += 18.0
        if uncertainties:
            for u in uncertainties:
                self.provenance.add_uncertainty(str(u))
            u_txt = "未在原材说明 / Unspecified in source: " + "; ".join(str(u) for u in uncertainties[:3])
            fit_u = wrap_text(u_txt, self.width - 88.0, 9.2, max_lines=1)[0]
            self._footer.append(f'    <rect x="36" y="{fy - 4:.1f}" width="{self.width - 72:.1f}" height="21" rx="4" fill="#FFFBEB" stroke="#F59E0B" stroke-width="0.9"/>')
            self._footer.append(f'    <text x="44" y="{fy + 10.0:.1f}" font-size="9.2" font-weight="600" fill="#92400E">{xml_escape(fit_u)}</text>')

    def to_svg(self) -> str:
        header_h = 66.0 if self.subtitle else 46.0
        out = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width:.0f}" height="{self.height:.0f}" '
            f'viewBox="0 0 {self.width:.0f} {self.height:.0f}" data-schema-version="5.0.0" data-palette="{xml_escape(self.palette_key)}">',
            "  <defs><style><![CDATA[",
            f'    text {{ font-family: {self.fonts["font_family"]}; }}',
            "  ]]></style></defs>",
            '  <g id="layer-background">',
            f'    <rect x="0" y="0" width="{self.width:.1f}" height="{self.height:.1f}" fill="{self.palette["bg"]}"/>',
            f'    <rect x="6" y="6" width="{self.width - 12:.1f}" height="{self.height - 12:.1f}" rx="10" fill="none" stroke="{self.palette["canvas_border"]}" stroke-width="1.2"/>',
            "  </g>",
            '  <g id="layer-header">',
            f'    <text id="diagram-title" x="36" y="42" font-size="18.5" font-weight="700" fill="{self.palette["title"]}">{xml_escape(self.title)}</text>',
        ]
        if self.subtitle:
            out.append(f'    <text id="diagram-subtitle" x="36" y="62" font-size="11.5" fill="{self.palette["subtitle"]}">{xml_escape(self.subtitle)}</text>')
        out.append(f'    <line x1="36" y1="{22 + header_h:.1f}" x2="{self.width - 36:.1f}" y2="{22 + header_h:.1f}" stroke="{self.palette["canvas_border"]}" stroke-width="1.2"/>')
        out.append("  </g>")
        if self._zones:
            out.extend(['  <g id="layer-zones">'] + self._zones + ["  </g>"])
        if self._flows:
            out.extend(['  <g id="layer-flows">'] + self._flows + ["  </g>"])
        if self._entities:
            out.extend(['  <g id="layer-entities">'] + self._entities + ["  </g>"])
        if self._flow_labels:
            out.extend(['  <g id="layer-flow-labels">'] + self._flow_labels + ["  </g>"])
        if self._charts:
            out.extend(['  <g id="layer-charts">'] + self._charts + ["  </g>"])
        if self._tables:
            out.extend(['  <g id="layer-tables">'] + self._tables + ["  </g>"])
        if self._legend:
            out.extend(['  <g id="layer-legend" data-legend="true">'] + self._legend + ["  </g>"])
        if self._footer:
            out.extend(['  <g id="layer-footer">'] + self._footer + ["  </g>"])
        out.append("</svg>\n")
        return "\n".join(out)

    def save(self, svg_path: Union[str, Path], provenance_path: Optional[Union[str, Path]] = None) -> Tuple[Path, Path]:
        sp = Path(svg_path)
        write_text(sp, self.to_svg())
        pp = self.provenance.save(provenance_path, title=self.title, diagram_type="bespoke_setup_kit", svg_path=str(sp))
        return sp, pp
