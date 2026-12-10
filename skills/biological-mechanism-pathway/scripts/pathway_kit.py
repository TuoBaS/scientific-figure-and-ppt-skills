#!/usr/bin/env python3
"""Composable BioRender-grade SBGN Pathway Library (Mode B).

Pure Python 3 standard library (+ sibling common_utils.py) — zero NumPy/matplotlib.
Import `PathwayCanvas` and `EvidenceTracker` to build bespoke, publication-grade
biological mechanism diagrams (multi-cell immune synapses, CRISPR-Cas9 RNP complexes,
multi-organelle crosstalk, custom topologies + quantitative log2FC colorbars) while
automatically emitting:
  - Semantically layered editable SVG (<g id="layer-...">, live <text>, data-* tags)
  - Species-accurate italic genes vs upright proteins, crisp bold crimson T-bars,
    PTM badges, phospholipid bilayers, cristae mitochondria, nuclear pore envelopes
  - Auto-deduplicated SBGN legend & 24-slice explicit vector colorbars
  - Structured /app/work/provenance.json consumed directly by run_pipeline.py --audit-existing
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (  # noqa: E402
    ENTITY_TYPES,
    INTERACTION_SPECS,
    PTM_BADGE_STYLES,
    SKILL_VERSION,
    build_svg_font_stack,
    canonicalize_entity_type,
    canonicalize_interaction,
    darken_hex,
    discover_system_fonts,
    estimate_text_width,
    has_cjk,
    pick_readable_text_color,
    sample_colormap,
    save_json,
    save_text,
    wrap_label_lines,
    xml_escape,
)


AnchorSpec = Union[str, Tuple[float, float]]


class EvidenceTracker:
    """Tracks every entity, interaction, data encoding, source, and uncertainty for Harbor provenance."""

    def __init__(self, case_id: str, title: str, species: str = "human", language: str = "en") -> None:
        self.case_id = case_id
        self.title = title
        self.species = species
        self.language = language
        self.compartments: List[str] = []
        self.entities: List[Dict[str, Any]] = []
        self.interactions: List[Dict[str, Any]] = []
        self.data_encoding: Dict[str, Any] = {}
        self.legend_items: List[Dict[str, Any]] = []
        self.sources: List[Dict[str, Any]] = []
        self.uncertainty: List[str] = []

    def add_source(self, file_name: str, source_type: str = "pdf", **extra: Any) -> None:
        if not any(s.get("file") == file_name for s in self.sources):
            self.sources.append({"file": file_name, "type": source_type, **extra})

    def add_uncertainty(self, note: str) -> None:
        if note and note not in self.uncertainty:
            self.uncertainty.append(note)

    def record_compartment(self, comp: str) -> None:
        if comp and comp not in self.compartments:
            self.compartments.append(comp)

    def record_entity(
        self,
        entity_id: str,
        label: str,
        entity_type: str,
        compartment: str,
        ptms: Optional[List[Dict[str, str]]] = None,
        members: Optional[Sequence[str]] = None,
        data: Optional[Dict[str, Any]] = None,
        evidence_strength: str = "verified",
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.record_compartment(compartment)
        prov = provenance if isinstance(provenance, dict) else {"locator": str(provenance or ""), "source_file": "", "quote": ""}
        self.entities.append({
            "id": entity_id,
            "label": label,
            "entity_type": canonicalize_entity_type(entity_type),
            "compartment": compartment,
            "ptms": ptms or [],
            "members": list(members or []),
            "data": data or {},
            "evidence_strength": evidence_strength,
            "provenance": {
                "source_file": str(prov.get("source_file") or ""),
                "locator": str(prov.get("locator") or ""),
                "quote": str(prov.get("quote") or ""),
            },
        })

    def record_interaction(
        self,
        edge_id: str,
        source: str,
        target: str,
        interaction: str,
        ptm_site: str = "",
        evidence_strength: str = "verified",
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        itype = canonicalize_interaction(interaction)
        ispec = INTERACTION_SPECS.get(itype, INTERACTION_SPECS["activation"])
        prov = provenance if isinstance(provenance, dict) else {"locator": str(provenance or ""), "source_file": "", "quote": ""}
        self.interactions.append({
            "id": edge_id,
            "source": str(source),
            "target": str(target),
            "interaction": itype,
            "polarity": ispec.get("polarity", "positive"),
            "ptm_site": ptm_site,
            "evidence_strength": evidence_strength,
            "provenance": {
                "source_file": str(prov.get("source_file") or ""),
                "locator": str(prov.get("locator") or ""),
                "quote": str(prov.get("quote") or ""),
            },
        })

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "title": self.title,
            "species": self.species,
            "language": self.language,
            "compartments": self.compartments or ["cytoplasm"],
            "entities": self.entities,
            "interactions": self.interactions,
            "data_encoding": self.data_encoding,
            "legend_items": self.legend_items,
            "sources": self.sources,
            "uncertainty": self.uncertainty,
        }


def _endpoint_glyph_svg(endpoint: str, ex: float, ey: float, angle: float, color: str, stroke_w: float) -> str:
    ca, sa = math.cos(angle), math.sin(angle)
    rot = lambda lx, ly: (ex + lx * ca - ly * sa, ey + lx * sa + ly * ca)
    if endpoint == "tbar":
        p1, p2 = rot(0.0, -8.5), rot(0.0, 8.5)
        return f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" stroke="{color}" stroke-width="{max(3.3, stroke_w+1.1):.1f}" stroke-linecap="round" data-glyph="tbar"/>'
    if endpoint == "open_circle":
        c = rot(-5.5, 0.0)
        return f'<circle cx="{c[0]:.1f}" cy="{c[1]:.1f}" r="5.5" fill="#FFFFFF" stroke="{color}" stroke-width="{max(2.0, stroke_w):.1f}" data-glyph="open_circle"/>'
    if endpoint == "dot_pair":
        c = rot(-3.5, 0.0)
        return f'<circle cx="{c[0]:.1f}" cy="{c[1]:.1f}" r="4.2" fill="{color}" data-glyph="binding_dot"/>'
    if endpoint == "chevron":
        p1, p2, p3 = rot(-10.0, -6.0), rot(0.0, 0.0), rot(-10.0, 6.0)
        return f'<polyline points="{p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}" fill="none" stroke="{color}" stroke-width="{max(2.2, stroke_w):.1f}" stroke-linecap="round" stroke-linejoin="round" data-glyph="chevron"/>'
    tip, b1, b2 = rot(0.0, 0.0), rot(-11.0, -5.5), rot(-11.0, 5.5)
    return f'<polygon points="{tip[0]:.1f},{tip[1]:.1f} {b1[0]:.1f},{b1[1]:.1f} {b2[0]:.1f},{b2[1]:.1f}" fill="{color}" data-glyph="triangle"/>'


def _rect_anchor(box: Dict[str, float], tx: float, ty: float, pad: float = 2.5) -> Tuple[float, float]:
    cx, cy, w, h = box["cx"], box["cy"], box["w"], box["h"]
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return (cx, cy + h / 2.0 + pad)
    hw, hh = w / 2.0 + pad, h / 2.0 + pad
    t = min(hw / abs(dx) if abs(dx) > 1e-6 else 1e9, hh / abs(dy) if abs(dy) > 1e-6 else 1e9)
    return (cx + dx * t, cy + dy * t)


class PathwayCanvas:
    """High-craft composable biological mechanism SVG canvas (Mode B)."""

    def __init__(
        self,
        width: int = 1440,
        height: int = 920,
        case_id: str = "pathway_case",
        title: str = "Biological Mechanism Diagram",
        subtitle: str = "",
        species: str = "human",
        language: str = "en",
    ) -> None:
        self.width = int(width)
        self.height = int(height)
        self.case_id = case_id
        self.title = title
        self.subtitle = subtitle
        self.species = species
        self.language = "zh" if (language.startswith("zh") or has_cjk(title)) else "en"
        self.font_stack = build_svg_font_stack(prefer_cjk=(self.language == "zh"), installed_fonts=discover_system_fonts())
        self.tracker = EvidenceTracker(case_id=case_id, title=title, species=species, language=self.language)
        self.nodes: Dict[str, Dict[str, float]] = {}
        self.used_entity_types: List[str] = []
        self.used_interactions: List[str] = []
        self.layers: Dict[str, List[str]] = {
            "compartments": [],
            "membranes": [],
            "organelles": [],
            "edges": [],
            "nodes": [],
            "ptm-badges": [],
            "annotations": [],
            "legend": [],
        }
        self._footer_text: str = ""
        self._header_badge: str = ""

    def color_for_value(self, value: float, vmin: float = -2.0, vmax: float = 2.0, palette: str = "blue_white_red") -> Tuple[str, str]:
        """Return (fill_hex, stroke_hex) from a colorblind-safe colormap."""
        fill = sample_colormap(value, vmin, vmax, palette)
        return fill, darken_hex(fill, 0.65)

    def set_header(self, title: str, subtitle: str = "", badge: str = "") -> None:
        self.title = title
        self.subtitle = subtitle
        self._header_badge = badge
        self.tracker.title = title

    def set_footer(self, text: str) -> None:
        self._footer_text = text

    def add_raw(self, layer: str, svg_fragment: str) -> None:
        """Escape hatch to append any custom SVG element into a named semantic layer."""
        self.layers.setdefault(layer, []).append(svg_fragment)

    def draw_compartment(
        self,
        comp_id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        label: str,
        fill: str = "#FAFCFE",
        stroke: str = "#CBD5E1",
        label_fill: str = "#EBF2F8",
        label_text: str = "#1E3A5F",
        dashed: bool = False,
        rx: float = 16.0,
    ) -> None:
        self.tracker.record_compartment(comp_id)
        dash = ' stroke-dasharray="6,4"' if dashed else ""
        lw = estimate_text_width(label, 10.5, True) + 20.0
        self.layers["compartments"].append(
            f'<g id="compartment-{xml_escape(comp_id)}" data-compartment="{xml_escape(comp_id)}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>'
            f'<rect x="{x+14:.1f}" y="{y+10:.1f}" width="{lw:.1f}" height="21" rx="10.5" fill="{label_fill}" stroke="{stroke}" stroke-width="1"/>'
            f'<text x="{x+24:.1f}" y="{y+24:.1f}" font-family="{self.font_stack}" font-size="10.5" font-weight="bold" fill="{label_text}">{xml_escape(label)}</text>'
            f'</g>'
        )

    def draw_plasma_membrane_bilayer(
        self,
        x: float,
        y: float,
        w: float,
        h: float = 52.0,
        cutouts: Optional[Sequence[Tuple[float, float]]] = None,
        label: str = "Plasma Membrane",
        vertical: bool = False,
    ) -> None:
        """Draw an authentic phospholipid bilayer (horizontal or vertical for cell-cell interfaces) with receptor cutouts."""
        self.tracker.record_compartment("plasma_membrane")
        cuts = list(cutouts or [])
        parts = ['<g id="compartment-plasma_membrane" data-compartment="plasma_membrane">']
        step = 13.5
        if not vertical:
            parts.append(f'<rect x="{x:.1f}" y="{y+5:.1f}" width="{w:.1f}" height="{h-10:.1f}" fill="#FDF4DF"/>')
            px = x + 10.0
            while px < x + w - 10.0:
                if not any(c0 <= px <= c1 for c0, c1 in cuts):
                    parts.append(
                        f'<path d="M {px-2:.1f} {y+12:.1f} Q {px-3.4:.1f} {y+h*0.36:.1f} {px-1.8:.1f} {y+h/2-2:.1f} '
                        f'M {px+2:.1f} {y+12:.1f} Q {px+3.4:.1f} {y+h*0.36:.1f} {px+1.8:.1f} {y+h/2-2:.1f}" fill="none" stroke="#C89342" stroke-width="1.1"/>'
                        f'<circle cx="{px:.1f}" cy="{y+7.5:.1f}" r="4.7" fill="#F6D082" stroke="#B7791F" stroke-width="1.1"/>'
                        f'<path d="M {px-2:.1f} {y+h-12:.1f} Q {px-3.4:.1f} {y+h*0.64:.1f} {px-1.8:.1f} {y+h/2+2:.1f} '
                        f'M {px+2:.1f} {y+h-12:.1f} Q {px+3.4:.1f} {y+h*0.64:.1f} {px+1.8:.1f} {y+h/2+2:.1f}" fill="none" stroke="#C89342" stroke-width="1.1"/>'
                        f'<circle cx="{px:.1f}" cy="{y+h-7.5:.1f}" r="4.7" fill="#F6D082" stroke="#B7791F" stroke-width="1.1"/>'
                    )
                px += step
            if label:
                lw = estimate_text_width(label, 10.0, True) + 16.0
                parts.append(
                    f'<rect x="{x+w-lw-10:.1f}" y="{y+h/2-10:.1f}" width="{lw:.1f}" height="20" rx="10" fill="#FFFBEB" stroke="#D69E2E" stroke-width="1.1"/>'
                    f'<text x="{x+w-lw/2-10:.1f}" y="{y+h/2+3.5:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="10.0" font-weight="bold" fill="#975A16">{xml_escape(label)}</text>'
                )
        else:
            parts.append(f'<rect x="{x+5:.1f}" y="{y:.1f}" width="{w-10:.1f}" height="{h:.1f}" fill="#FDF4DF"/>')
            py = y + 10.0
            while py < y + h - 10.0:
                if not any(c0 <= py <= c1 for c0, c1 in cuts):
                    parts.append(
                        f'<line x1="{x+12:.1f}" y1="{py-2:.1f}" x2="{x+w/2-2:.1f}" y2="{py-1.8:.1f}" stroke="#C89342" stroke-width="1.1"/>'
                        f'<line x1="{x+12:.1f}" y1="{py+2:.1f}" x2="{x+w/2-2:.1f}" y2="{py+1.8:.1f}" stroke="#C89342" stroke-width="1.1"/>'
                        f'<circle cx="{x+7.5:.1f}" cy="{py:.1f}" r="4.6" fill="#F6D082" stroke="#B7791F" stroke-width="1.1"/>'
                        f'<line x1="{x+w-12:.1f}" y1="{py-2:.1f}" x2="{x+w/2+2:.1f}" y2="{py-1.8:.1f}" stroke="#C89342" stroke-width="1.1"/>'
                        f'<line x1="{x+w-12:.1f}" y1="{py+2:.1f}" x2="{x+w/2+2:.1f}" y2="{py+1.8:.1f}" stroke="#C89342" stroke-width="1.1"/>'
                        f'<circle cx="{x+w-7.5:.1f}" cy="{py:.1f}" r="4.6" fill="#F6D082" stroke="#B7791F" stroke-width="1.1"/>'
                    )
                py += step
        parts.append("</g>")
        self.layers["membranes"].append("".join(parts))

    def draw_mitochondrion(self, x: float, y: float, w: float, h: float, label: str = "Mitochondrion") -> None:
        self.tracker.record_compartment("mitochondrion")
        rx = min(46.0, h * 0.38)
        ix0, ix1, ty, by = x + 14.0, x + w - 14.0, y + 12.0, y + h - 12.0
        n_folds = max(4, int((ix1 - ix0) / 34))
        step_x = (ix1 - ix0) / n_folds
        d = [f"M {ix0:.1f} {y+h/2:.1f} Q {ix0:.1f} {ty:.1f} {ix0+18:.1f} {ty:.1f}"]
        for k in range(n_folds):
            fx = ix0 + 18 + k * step_x * 0.85
            if fx + 16 < ix1 - 14:
                d.append(f"L {fx:.1f} {ty:.1f} Q {fx+5:.1f} {ty+14:.1f} {fx+10:.1f} {ty:.1f}")
        d.append(f"L {ix1-18:.1f} {ty:.1f} Q {ix1:.1f} {ty:.1f} {ix1:.1f} {y+h/2:.1f} Q {ix1:.1f} {by:.1f} {ix1-18:.1f} {by:.1f}")
        for k in range(n_folds - 1, -1, -1):
            fx = ix0 + 18 + k * step_x * 0.85
            if fx + 16 < ix1 - 14:
                d.append(f"L {fx+10:.1f} {by:.1f} Q {fx+5:.1f} {by-14:.1f} {fx:.1f} {by:.1f}")
        d.append(f"L {ix0+18:.1f} {by:.1f} Q {ix0:.1f} {by:.1f} {ix0:.1f} {y+h/2:.1f} Z")
        lw = estimate_text_width(label, 9.8, True) + 20.0
        self.layers["organelles"].append(
            f'<g id="organelle-mitochondrion" data-compartment="mitochondrion">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="#FDECE8" stroke="#C0564B" stroke-width="2.2"/>'
            f'<path d="{" ".join(d)}" fill="#FDF6F4" stroke="#D17B70" stroke-width="1.35"/>'
            f'<rect x="{x+w/2-lw/2:.1f}" y="{y-9:.1f}" width="{lw:.1f}" height="18" rx="9" fill="#FFF5F5" stroke="#C0564B" stroke-width="1.1"/>'
            f'<text x="{x+w/2:.1f}" y="{y+3.2:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.8" font-weight="bold" fill="#9B2C2C">{xml_escape(label)}</text>'
            f'</g>'
        )

    def draw_nucleus(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        label: str = "Nucleus",
        pore_fractions: Sequence[float] = (0.24, 0.44, 0.64, 0.80),
    ) -> None:
        self.tracker.record_compartment("nucleus")
        parts = [
            '<g id="compartment-nucleus" data-compartment="nucleus">',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="36" fill="#F4F1FA" stroke="#6B5B95" stroke-width="2.6"/>',
            f'<rect x="{x+5.5:.1f}" y="{y+5.5:.1f}" width="{w-11:.1f}" height="{h-11:.1f}" rx="31" fill="#F8F6FC" stroke="#9B8CC2" stroke-width="1.4"/>',
        ]
        for frac in pore_fractions:
            px = x + w * frac
            parts.append(
                f'<rect x="{px-10:.1f}" y="{y-2:.1f}" width="20" height="10" fill="#F8F6FC"/>'
                f'<rect x="{px-12:.1f}" y="{y-2.5:.1f}" width="5" height="11" rx="2" fill="#5B4D8A"/>'
                f'<rect x="{px+7:.1f}" y="{y-2.5:.1f}" width="5" height="11" rx="2" fill="#5B4D8A"/>'
            )
        lw = estimate_text_width(label, 10.5, True) + 20.0
        parts.append(
            f'<rect x="{x+24:.1f}" y="{y+14:.1f}" width="{lw:.1f}" height="20" rx="10" fill="#EAE4F7" stroke="#8D7EB5" stroke-width="1"/>'
            f'<text x="{x+34:.1f}" y="{y+27.5:.1f}" font-family="{self.font_stack}" font-size="10.5" font-weight="bold" fill="#4C3A7A">{xml_escape(label)}</text></g>'
        )
        self.layers["compartments"].append("".join(parts))

    def draw_er_or_golgi(self, x: float, y: float, w: float, h: float, kind: str = "er", label: Optional[str] = None) -> None:
        self.tracker.record_compartment(kind)
        lbl = label or ("Endoplasmic Reticulum" if kind == "er" else "Golgi Apparatus")
        fill_c, str_c, txt_c = ("#EDF7F6", "#2C7A7B", "#234E52") if kind == "er" else ("#FEF9EC", "#B7791F", "#744210")
        lw = estimate_text_width(lbl, 9.8, True) + 18.0
        self.layers["organelles"].append(
            f'<g id="organelle-{xml_escape(kind)}" data-compartment="{xml_escape(kind)}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="22" fill="{fill_c}" stroke="{str_c}" stroke-width="2.0"/>'
            f'<rect x="{x+6:.1f}" y="{y+6:.1f}" width="{w-12:.1f}" height="{h-12:.1f}" rx="17" fill="none" stroke="{str_c}" stroke-width="1.1" stroke-dasharray="6,4" opacity="0.65"/>'
            f'<rect x="{x+14:.1f}" y="{y-9:.1f}" width="{lw:.1f}" height="18" rx="9" fill="#FFFFFF" stroke="{str_c}" stroke-width="1.1"/>'
            f'<text x="{x+23:.1f}" y="{y+3.2:.1f}" font-family="{self.font_stack}" font-size="9.8" font-weight="bold" fill="{txt_c}">{xml_escape(lbl)}</text></g>'
        )

    def _register_node(self, entity_id: str, etype: str, cx: float, cy: float, w: float, h: float) -> None:
        self.nodes[entity_id] = {"cx": cx, "cy": cy, "w": w, "h": h, "x": cx - w / 2.0, "y": cy - h / 2.0, "type": etype}
        if etype not in self.used_entity_types:
            self.used_entity_types.append(etype)

    def add_ptm_badge(self, target: AnchorSpec, ptm_type: str = "P", site: str = "", offset: Tuple[float, float] = (0.0, 0.0)) -> None:
        if isinstance(target, str) and target in self.nodes:
            n = self.nodes[target]
            bx = n["x"] + n["w"] - 3.0 + offset[0]
            by = (n["cy"] + 32.0 if n.get("type") == "receptor_rtk" else n["y"] + 2.0) + offset[1]
            bid = f"ptm-{target}-{len(self.layers['ptm-badges'])}"
        else:
            bx, by = target if isinstance(target, tuple) else (100.0, 100.0)
            bx, by = bx + offset[0], by + offset[1]
            bid = f"ptm-pos-{len(self.layers['ptm-badges'])}"
        ps = PTM_BADGE_STYLES.get(ptm_type, PTM_BADGE_STYLES["P"])
        frag = (
            f'<g id="{xml_escape(bid)}" data-ptm-type="{xml_escape(ptm_type)}" data-ptm-site="{xml_escape(site)}">'
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="9.8" fill="{ps["fill"]}" stroke="{ps["stroke"]}" stroke-width="1.5"/>'
            f'<text x="{bx:.1f}" y="{by+3.4:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.4" font-weight="bold" fill="{ps["text"]}">{xml_escape(ptm_type)}</text>'
        )
        if site:
            sw = estimate_text_width(site, 8.8, True) + 9.0
            frag += (
                f'<rect x="{bx+11.5:.1f}" y="{by-7.5:.1f}" width="{sw:.1f}" height="15" rx="4" fill="#FFFBEB" stroke="{ps["stroke"]}" stroke-width="0.9"/>'
                f'<text x="{bx+11.5+sw/2:.1f}" y="{by+3.0:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="8.8" font-weight="bold" fill="#78350F">{xml_escape(site)}</text>'
            )
        frag += "</g>"
        self.layers["ptm-badges"].append(frag)

    def _add_data_badge(self, entity_id: str, x: float, y: float, w: float, text: str, top_right: bool = False) -> None:
        tw = estimate_text_width(text, 8.6, True) + 10.0
        tx = (x + w - tw + 4.0) if top_right else (x - 4.0)
        ty = y - 11.0
        self.layers["ptm-badges"].append(
            f'<g id="databadge-{xml_escape(entity_id)}" data-badge-for="{xml_escape(entity_id)}">'
            f'<rect x="{tx:.1f}" y="{ty:.1f}" width="{tw:.1f}" height="15.5" rx="7" fill="#FFFFFF" stroke="#475569" stroke-width="1.0"/>'
            f'<text x="{tx+tw/2:.1f}" y="{ty+11.0:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="8.6" font-weight="bold" fill="#0F172A">{xml_escape(text)}</text></g>'
        )

    def draw_rtk_dimer(
        self,
        entity_id: str,
        cx: float,
        cy: float,
        label: str,
        fill: str = "#DBEAFE",
        stroke: str = "#1D4ED8",
        ptm: Optional[Tuple[str, str]] = None,
        data_badge: str = "",
        data: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        w, h = max(92.0, estimate_text_width(label, 12.0, True) + 34.0), 98.0
        self._register_node(entity_id, "receptor_rtk", cx, cy, w, h)
        lobe_dx = 16.0
        lw = max(estimate_text_width(label, 12.0, True) + 18.0, 62.0)
        self.layers["nodes"].append(
            f'<g id="node-{xml_escape(entity_id)}" data-entity-id="{xml_escape(entity_id)}" data-entity-type="receptor_rtk" data-compartment="plasma_membrane" data-label="{xml_escape(label)}">'
            f'<ellipse cx="{cx-lobe_dx:.1f}" cy="{cy-33:.1f}" rx="14" ry="17" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>'
            f'<ellipse cx="{cx+lobe_dx:.1f}" cy="{cy-33:.1f}" rx="14" ry="17" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>'
            f'<rect x="{cx-lobe_dx-5.5:.1f}" y="{cy-22:.1f}" width="11" height="46" rx="4" fill="{stroke}" opacity="0.88"/>'
            f'<rect x="{cx+lobe_dx-5.5:.1f}" y="{cy-22:.1f}" width="11" height="46" rx="4" fill="{stroke}" opacity="0.88"/>'
            f'<rect x="{cx-lobe_dx-14:.1f}" y="{cy+18:.1f}" width="28" height="30" rx="11" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>'
            f'<rect x="{cx+lobe_dx-14:.1f}" y="{cy+18:.1f}" width="28" height="30" rx="11" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>'
            f'<rect x="{cx-lw/2:.1f}" y="{cy-11:.1f}" width="{lw:.1f}" height="22" rx="11" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.6"/>'
            f'<text x="{cx:.1f}" y="{cy+4.0:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="12.0" font-weight="bold" fill="{darken_hex(stroke, 0.72)}">{xml_escape(label)}</text></g>'
        )
        ptms = []
        if ptm:
            self.add_ptm_badge(entity_id, ptm[0], ptm[1])
            ptms.append({"type": ptm[0], "site": ptm[1]})
        if data_badge:
            self._add_data_badge(entity_id, cx - w / 2.0, cy - h / 2.0, w, data_badge)
        self.tracker.record_entity(entity_id, label, "receptor_rtk", "plasma_membrane", ptms=ptms, data=data, provenance=provenance)

    def draw_protein_node(
        self,
        entity_id: str,
        cx: float,
        cy: float,
        label: str,
        w: float = 0.0,
        h: float = 46.0,
        subtitle: str = "",
        entity_type: str = "protein",
        compartment: str = "cytoplasm",
        fill: Optional[str] = None,
        stroke: Optional[str] = None,
        ptm: Optional[Tuple[str, str]] = None,
        data_badge: str = "",
        data: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        et = canonicalize_entity_type(entity_type)
        em = ENTITY_TYPES.get(et, ENTITY_TYPES["protein"])
        f_c = fill or em["default_fill"]
        s_c = stroke or em["default_stroke"]
        t_c = pick_readable_text_color(f_c)
        w = w or max(112.0, estimate_text_width(label, 12.5, True) + 34.0, (estimate_text_width(subtitle, 9.6) + 28.0) if subtitle else 0.0)
        h = h if not subtitle else max(h, 54.0)
        x, y = cx - w / 2.0, cy - h / 2.0
        rx = h / 2.0 if et in ("protein", "kinase", "ligand") else 12.0
        self._register_node(entity_id, et, cx, cy, w, h)
        lines = wrap_label_lines(label, w - 20.0, 12.2, bold=True, max_lines=2)
        base_y = cy - (len(lines) - 1) * 7.5 - (5.5 if subtitle else 0.0) + 4.2
        txt_els = "".join(
            f'<text x="{cx:.1f}" y="{base_y + i*15.0:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="12.2" font-weight="bold" fill="{t_c}">{xml_escape(ln)}</text>'
            for i, ln in enumerate(lines)
        )
        sub_el = f'<text x="{cx:.1f}" y="{y+h-7.5:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.5" fill="{t_c}" opacity="0.88">{xml_escape(subtitle)}</text>' if subtitle else ""
        self.layers["nodes"].append(
            f'<g id="node-{xml_escape(entity_id)}" data-entity-id="{xml_escape(entity_id)}" data-entity-type="{xml_escape(et)}" data-compartment="{xml_escape(compartment)}" data-label="{xml_escape(label)}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{f_c}" stroke="{s_c}" stroke-width="2.0"/>'
            f'<rect x="{x+10:.1f}" y="{y+3.5:.1f}" width="{max(10.0, w-20):.1f}" height="4" rx="2" fill="#FFFFFF" opacity="0.36"/>'
            f'{txt_els}{sub_el}</g>'
        )
        ptms = []
        if ptm:
            self.add_ptm_badge(entity_id, ptm[0], ptm[1])
            ptms.append({"type": ptm[0], "site": ptm[1]})
        if data_badge:
            self._add_data_badge(entity_id, x, y, w, data_badge)
        self.tracker.record_entity(entity_id, label, et, compartment, ptms=ptms, data=data, provenance=provenance)

    def draw_gene_node(
        self,
        entity_id: str,
        cx: float,
        cy: float,
        label: str,
        w: float = 0.0,
        h: float = 48.0,
        compartment: str = "nucleus",
        fill: Optional[str] = None,
        stroke: Optional[str] = None,
        data_badge: str = "",
        data: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        em = ENTITY_TYPES["gene"]
        f_c, s_c = fill or em["default_fill"], stroke or em["default_stroke"]
        t_c = pick_readable_text_color(f_c)
        w = w or max(124.0, estimate_text_width(label, 12.5, True) + 48.0)
        x, y = cx - w / 2.0, cy - h / 2.0
        dna_y = cy + 6.0
        px0 = x + 10.0
        self._register_node(entity_id, "gene", cx, cy, w, h)
        self.layers["nodes"].append(
            f'<g id="node-{xml_escape(entity_id)}" data-entity-id="{xml_escape(entity_id)}" data-entity-type="gene" data-compartment="{xml_escape(compartment)}" data-label="{xml_escape(label)}">'
            f'<line x1="{x-14:.1f}" y1="{dna_y-4:.1f}" x2="{x+w+14:.1f}" y2="{dna_y-4:.1f}" stroke="{s_c}" stroke-width="2.2"/>'
            f'<line x1="{x-14:.1f}" y1="{dna_y+4:.1f}" x2="{x+w+14:.1f}" y2="{dna_y+4:.1f}" stroke="{s_c}" stroke-width="2.2"/>'
            f'<path d="M {px0:.1f} {dna_y-4:.1f} L {px0:.1f} {y+2:.1f} L {px0+22:.1f} {y+2:.1f}" fill="none" stroke="{s_c}" stroke-width="2.0" stroke-linecap="round"/>'
            f'<polygon points="{px0+26:.1f},{y+2:.1f} {px0+18:.1f},{y-2.5:.1f} {px0+18:.1f},{y+6.5:.1f}" fill="{s_c}"/>'
            f'<rect x="{x+10:.1f}" y="{dna_y-14:.1f}" width="{w-20:.1f}" height="28" rx="6" fill="{f_c}" stroke="{s_c}" stroke-width="1.8"/>'
            f'<text x="{cx:.1f}" y="{dna_y+4.2:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="12.5" font-weight="bold" font-style="italic" fill="{t_c}">{xml_escape(label)}</text></g>'
        )
        if data_badge:
            self._add_data_badge(entity_id, x, y, w, data_badge, top_right=True)
        self.tracker.record_entity(entity_id, label, "gene", compartment, data=data, provenance=provenance)

    def draw_complex_node(
        self,
        entity_id: str,
        cx: float,
        cy: float,
        label: str,
        members: Sequence[str] = (),
        w: float = 0.0,
        h: float = 56.0,
        compartment: str = "cytoplasm",
        fill: Optional[str] = None,
        stroke: Optional[str] = None,
        ptm: Optional[Tuple[str, str]] = None,
        data_badge: str = "",
        data: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        em = ENTITY_TYPES["complex"]
        f_c, s_c = fill or em["default_fill"], stroke or em["default_stroke"]
        t_c = pick_readable_text_color(f_c)
        sub_txt = " + ".join(members[:4]) if members else ""
        w = w or max(132.0, estimate_text_width(label, 12.5, True) + 34.0, (estimate_text_width(sub_txt, 9.5) + 30.0) if sub_txt else 0.0)
        x, y = cx - w / 2.0, cy - h / 2.0
        self._register_node(entity_id, "complex", cx, cy, w, h)
        sub_el = f'<text x="{cx:.1f}" y="{cy+13.5:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.5" fill="{t_c}" opacity="0.88">({xml_escape(sub_txt)})</text>' if sub_txt else ""
        ty = cy - 3.5 if sub_txt else cy + 4.2
        self.layers["nodes"].append(
            f'<g id="node-{xml_escape(entity_id)}" data-entity-id="{xml_escape(entity_id)}" data-entity-type="complex" data-compartment="{xml_escape(compartment)}" data-label="{xml_escape(label)}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="18" fill="{f_c}" stroke="{s_c}" stroke-width="2.0"/>'
            f'<rect x="{x+4:.1f}" y="{y+4:.1f}" width="{w*0.48:.1f}" height="{h-8:.1f}" rx="14" fill="#FFFFFF" opacity="0.24" stroke="{s_c}" stroke-width="1.0" stroke-dasharray="3,2"/>'
            f'<rect x="{cx-2:.1f}" y="{y+4:.1f}" width="{w*0.48:.1f}" height="{h-8:.1f}" rx="14" fill="#FFFFFF" opacity="0.18" stroke="{s_c}" stroke-width="1.0" stroke-dasharray="3,2"/>'
            f'<text x="{cx:.1f}" y="{ty:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="12.5" font-weight="bold" fill="{t_c}">{xml_escape(label)}</text>{sub_el}</g>'
        )
        ptms = []
        if ptm:
            self.add_ptm_badge(entity_id, ptm[0], ptm[1])
            ptms.append({"type": ptm[0], "site": ptm[1]})
        if data_badge:
            self._add_data_badge(entity_id, x, y, w, data_badge)
        self.tracker.record_entity(entity_id, label, "complex", compartment, ptms=ptms, members=members, data=data, provenance=provenance)

    def draw_metabolite_hex(
        self,
        entity_id: str,
        cx: float,
        cy: float,
        label: str,
        subtitle: str = "",
        w: float = 0.0,
        h: float = 48.0,
        compartment: str = "cytoplasm",
        fill: Optional[str] = None,
        stroke: Optional[str] = None,
        data_badge: str = "",
        data: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        em = ENTITY_TYPES["metabolite"]
        f_c, s_c = fill or em["default_fill"], stroke or em["default_stroke"]
        t_c = pick_readable_text_color(f_c)
        w = w or max(108.0, estimate_text_width(label, 12.0, True) + 38.0)
        x, y = cx - w / 2.0, cy - h / 2.0
        dx = 14.0
        pts = f"{x+dx:.1f},{y:.1f} {x+w-dx:.1f},{y:.1f} {x+w:.1f},{cy:.1f} {x+w-dx:.1f},{y+h:.1f} {x+dx:.1f},{y+h:.1f} {x:.1f},{cy:.1f}"
        self._register_node(entity_id, "metabolite", cx, cy, w, h)
        sub_el = f'<text x="{cx:.1f}" y="{cy+12.5:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.4" fill="{t_c}" opacity="0.86">{xml_escape(subtitle)}</text>' if subtitle else ""
        ty = cy - 2.0 if subtitle else cy + 4.2
        self.layers["nodes"].append(
            f'<g id="node-{xml_escape(entity_id)}" data-entity-id="{xml_escape(entity_id)}" data-entity-type="metabolite" data-compartment="{xml_escape(compartment)}" data-label="{xml_escape(label)}">'
            f'<polygon points="{pts}" fill="{f_c}" stroke="{s_c}" stroke-width="2.0" stroke-linejoin="round"/>'
            f'<text x="{cx:.1f}" y="{ty:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="12.0" font-weight="bold" fill="{t_c}">{xml_escape(label)}</text>{sub_el}</g>'
        )
        if data_badge:
            self._add_data_badge(entity_id, x, y, w, data_badge)
        self.tracker.record_entity(entity_id, label, "metabolite", compartment, data=data, provenance=provenance)

    def draw_drug_node(
        self,
        entity_id: str,
        cx: float,
        cy: float,
        label: str,
        subtitle: str = "",
        w: float = 0.0,
        h: float = 46.0,
        compartment: str = "extracellular",
        fill: Optional[str] = None,
        stroke: Optional[str] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        em = ENTITY_TYPES["drug"]
        f_c, s_c = fill or em["default_fill"], stroke or em["default_stroke"]
        t_c = pick_readable_text_color(f_c)
        w = w or max(116.0, estimate_text_width(label, 12.0, True) + 34.0)
        x, y = cx - w / 2.0, cy - h / 2.0
        self._register_node(entity_id, "drug", cx, cy, w, h)
        sub_el = f'<text x="{cx+4:.1f}" y="{cy+12.5:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.3" fill="{t_c}" opacity="0.88">{xml_escape(subtitle)}</text>' if subtitle else ""
        ty = cy - 2.0 if subtitle else cy + 4.2
        self.layers["nodes"].append(
            f'<g id="node-{xml_escape(entity_id)}" data-entity-id="{xml_escape(entity_id)}" data-entity-type="drug" data-compartment="{xml_escape(compartment)}" data-label="{xml_escape(label)}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{f_c}" stroke="{s_c}" stroke-width="2.2"/>'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="10" height="{h:.1f}" rx="4" fill="{s_c}"/>'
            f'<text x="{cx+4:.1f}" y="{ty:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="12.0" font-weight="bold" fill="{t_c}">{xml_escape(label)}</text>{sub_el}</g>'
        )
        self.tracker.record_entity(entity_id, label, "drug", compartment, provenance=provenance)

    def draw_interaction_arrow(
        self,
        edge_id: str,
        source: AnchorSpec,
        target: AnchorSpec,
        interaction: str = "activation",
        label: str = "",
        ptm_site: str = "",
        evidence_strength: str = "verified",
        curve_dx: float = 0.0,
        curve_dy: float = 0.0,
        stroke_width: Optional[float] = None,
        points: Optional[Sequence[Tuple[float, float]]] = None,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        itype = canonicalize_interaction(interaction)
        ispec = INTERACTION_SPECS.get(itype, INTERACTION_SPECS["activation"])
        is_hyp = (evidence_strength == "hypothesized") or (itype == "hypothesized")
        endpoint = ispec["endpoint"]
        color = "#64748B" if is_hyp else ispec["color"]
        dashed = True if is_hyp else bool(ispec.get("dashed"))
        sw = stroke_width if stroke_width is not None else (2.5 if endpoint == "tbar" else 2.2)

        if itype not in self.used_interactions:
            self.used_interactions.append(itype)
        if is_hyp and "hypothesized" not in self.used_interactions:
            self.used_interactions.append("hypothesized")

        if points and len(points) >= 2:
            pts = list(points)
            sx, sy = pts[0]
            ex, ey = pts[-1]
            px_prev, py_prev = pts[-2]
            angle = math.atan2(ey - py_prev, ex - px_prev)
            trim = 7.0 if endpoint == "triangle" else (5.5 if endpoint == "open_circle" else 1.5)
            pts[-1] = (ex - trim * math.cos(angle), ey - trim * math.sin(angle))
            path_d = "M " + " L ".join(f"{p[0]:.1f} {p[1]:.1f}" for p in pts)
            mid_x, mid_y = pts[len(pts) // 2]
        else:
            tx_c = self.nodes[target]["cx"] if (isinstance(target, str) and target in self.nodes) else target[0]
            ty_c = self.nodes[target]["cy"] if (isinstance(target, str) and target in self.nodes) else target[1]
            sx_c = self.nodes[source]["cx"] if (isinstance(source, str) and source in self.nodes) else source[0]
            sy_c = self.nodes[source]["cy"] if (isinstance(source, str) and source in self.nodes) else source[1]

            sx, sy = _rect_anchor(self.nodes[source], tx_c, ty_c, pad=2.5) if (isinstance(source, str) and source in self.nodes) else source
            ex, ey = _rect_anchor(self.nodes[target], sx_c, sy_c, pad=3.0) if (isinstance(target, str) and target in self.nodes) else target

            cx_m = (sx + ex) / 2.0 + curve_dx
            cy_m = (sy + ey) / 2.0 + curve_dy
            angle = math.atan2(ey - cy_m, ex - cx_m)
            trim = 7.0 if endpoint == "triangle" else (5.5 if endpoint == "open_circle" else 1.5)
            pex, pey = ex - trim * math.cos(angle), ey - trim * math.sin(angle)
            path_d = f"M {sx:.1f} {sy:.1f} Q {cx_m:.1f} {cy_m:.1f} {pex:.1f} {pey:.1f}"
            mid_x = 0.25 * sx + 0.5 * cx_m + 0.25 * ex
            mid_y = 0.25 * sy + 0.5 * cy_m + 0.25 * ey

        dash_attr = ' stroke-dasharray="6,4"' if dashed else ""
        start_g = f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.0" fill="{color}" data-glyph="binding_dot"/>' if endpoint == "dot_pair" else ""
        end_g = _endpoint_glyph_svg(endpoint, ex, ey, angle, color, sw)
        src_s = source if isinstance(source, str) else "pt"
        tgt_s = target if isinstance(target, str) else "pt"

        self.layers["edges"].append(
            f'<g id="edge-{xml_escape(edge_id)}" data-edge-id="{xml_escape(edge_id)}" '
            f'data-source="{xml_escape(src_s)}" data-target="{xml_escape(tgt_s)}" '
            f'data-interaction="{xml_escape(itype)}" data-endpoint="{xml_escape(endpoint)}" '
            f'data-dashed="{str(dashed).lower()}" data-evidence-strength="{xml_escape(evidence_strength)}">'
            f'<path d="{path_d}" fill="none" stroke="{color}" stroke-width="{sw:.2f}" stroke-linecap="round"{dash_attr}/>'
            f'{start_g}{end_g}</g>'
        )

        badge_txt = "?" if is_hyp else ispec.get("ptm_badge")
        lbl_txt = label or ptm_site
        if badge_txt:
            ps = PTM_BADGE_STYLES.get(badge_txt, PTM_BADGE_STYLES["?"])
            self.layers["annotations"].append(
                f'<g id="edge-badge-{xml_escape(edge_id)}">'
                f'<circle cx="{mid_x:.1f}" cy="{mid_y:.1f}" r="9.2" fill="{ps["fill"]}" stroke="{ps["stroke"]}" stroke-width="1.4"/>'
                f'<text x="{mid_x:.1f}" y="{mid_y+3.3:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.2" font-weight="bold" fill="{ps["text"]}">{xml_escape(badge_txt)}</text></g>'
            )
        if lbl_txt:
            tw = estimate_text_width(lbl_txt, 9.2, True) + 12.0
            ox = (mid_x + 13.0) if badge_txt else (mid_x - tw / 2.0)
            self.layers["annotations"].append(
                f'<g id="edge-label-{xml_escape(edge_id)}">'
                f'<rect x="{ox:.1f}" y="{mid_y-8.5:.1f}" width="{tw:.1f}" height="17" rx="5" fill="#FFFFFF" opacity="0.95" stroke="#CBD5E1" stroke-width="0.9"/>'
                f'<text x="{ox+tw/2:.1f}" y="{mid_y+3.2:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.2" font-weight="bold" fill="#334155">{xml_escape(lbl_txt)}</text></g>'
            )
        self.tracker.record_interaction(edge_id, src_s, tgt_s, itype, ptm_site=ptm_site, evidence_strength=evidence_strength, provenance=provenance)

    def draw_colorbar(
        self,
        x: float,
        y: float,
        w: float,
        vmin: float,
        vmax: float,
        label: str = "log2FC",
        palette: str = "blue_white_red",
        source_file: str = "",
        layer: str = "legend",
    ) -> str:
        n_bins = 24
        bw = w / n_bins
        parts = [f'<g data-legend-encoding="node_color" data-field="{xml_escape(label)}">']
        title_s = f"{label} ({source_file})" if source_file else label
        parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{self.font_stack}" font-size="10.0" font-weight="bold" fill="#1E293B">{xml_escape(title_s)}</text>')
        by = y + 7.0
        for i in range(n_bins):
            c = sample_colormap(vmin + (vmax - vmin) * (i + 0.5) / n_bins, vmin, vmax, palette)
            parts.append(f'<rect x="{x + i*bw:.2f}" y="{by:.1f}" width="{bw+0.5:.2f}" height="14" fill="{c}"/>')
        parts.append(f'<rect x="{x:.1f}" y="{by:.1f}" width="{w:.1f}" height="14" fill="none" stroke="#64748B" stroke-width="1"/>')
        mid = (vmin + vmax) / 2.0
        parts.append(f'<text x="{x:.1f}" y="{by+25:.1f}" font-family="{self.font_stack}" font-size="9.2" fill="#334155">{vmin:g}</text>')
        parts.append(f'<text x="{x+w/2:.1f}" y="{by+25:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="9.2" fill="#334155">{mid:g}</text>')
        parts.append(f'<text x="{x+w:.1f}" y="{by+25:.1f}" text-anchor="end" font-family="{self.font_stack}" font-size="9.2" fill="#334155">{vmax:g}</text></g>')
        frag = "".join(parts)
        self.tracker.data_encoding["node_color"] = {"field": label, "vmin": vmin, "vmax": vmax, "palette": palette, "source_file": source_file}
        if layer:
            self.layers[layer].append(frag)
        return frag

    def draw_sbgn_legend(
        self,
        x: float,
        y: float,
        w: float = 310.0,
        h: Optional[float] = None,
        title: str = "Legend (SBGN Notation)",
        colorbar: Optional[Dict[str, Any]] = None,
        significance: bool = False,
    ) -> None:
        """Render an auto-deduplicated SBGN legend matching drawn interactions, entities & colorbar."""
        lang = self.language
        box_h = h or (self.height - y - 54.0)
        els = [
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{box_h:.1f}" rx="12" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.4"/>',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="34" rx="12" fill="#1E3A5F"/>',
            f'<rect x="{x:.1f}" y="{y+20:.1f}" width="{w:.1f}" height="14" fill="#1E3A5F"/>',
            f'<text x="{x+14:.1f}" y="{y+22:.1f}" font-family="{self.font_stack}" font-size="12.2" font-weight="bold" fill="#FFFFFF">{xml_escape(title)}</text>',
        ]
        cy = y + 52.0
        els.append(f'<text x="{x+14:.1f}" y="{cy:.1f}" font-family="{self.font_stack}" font-size="10.6" font-weight="bold" fill="#334155">Interactions &amp; Regulation</text>')
        cy += 18.0

        for itype in self.used_interactions:
            ispec = INTERACTION_SPECS.get(itype, INTERACTION_SPECS["activation"])
            lbl = ispec["label_zh"] if lang == "zh" else ispec["label_en"]
            col, ep = ispec["color"], ispec["endpoint"]
            dash = ' stroke-dasharray="5,3"' if ispec.get("dashed") else ""
            x0, x1 = x + 16.0, x + 62.0
            badge_frag = ""
            if ispec.get("ptm_badge"):
                bt = ispec["ptm_badge"]
                ps = PTM_BADGE_STYLES.get(bt, PTM_BADGE_STYLES["?"])
                badge_frag = (
                    f'<circle cx="{(x0+x1)/2-3:.1f}" cy="{cy:.1f}" r="7.5" fill="{ps["fill"]}" stroke="{ps["stroke"]}" stroke-width="1.2"/>'
                    f'<text x="{(x0+x1)/2-3:.1f}" y="{cy+2.8:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="8.0" font-weight="bold" fill="{ps["text"]}">{xml_escape(bt)}</text>'
                )
            start_dot = f'<circle cx="{x0:.1f}" cy="{cy:.1f}" r="3.6" fill="{col}"/>' if ep == "dot_pair" else ""
            els.append(
                f'<g data-legend-interaction="{xml_escape(itype)}">'
                f'<line x1="{x0:.1f}" y1="{cy:.1f}" x2="{x1 - (6 if ep == "triangle" else 0):.1f}" y2="{cy:.1f}" stroke="{col}" stroke-width="2.3"{dash}/>'
                f'{start_dot}{_endpoint_glyph_svg(ep, x1, cy, 0.0, col, 2.3)}{badge_frag}'
                f'<text x="{x+74:.1f}" y="{cy+3.8:.1f}" font-family="{self.font_stack}" font-size="10.3" fill="#1E293B">{xml_escape(lbl)}</text></g>'
            )
            self.tracker.legend_items.append({"category": "interaction", "key": itype, "label": lbl})
            cy += 24.0

        # Auto-deduplicated entity icons
        cy += 8.0
        els.append(f'<text x="{x+14:.1f}" y="{cy:.1f}" font-family="{self.font_stack}" font-size="10.6" font-weight="bold" fill="#334155">Biological Entities</text>')
        cy += 18.0
        seen_groups: Set[str] = set()
        for et in self.used_entity_types:
            grp = "receptor_grp" if et in ("receptor_rtk", "receptor_gpcr", "receptor_channel", "receptor") else ("prot_grp" if et in ("protein", "kinase") else et)
            if grp in seen_groups:
                continue
            seen_groups.add(grp)
            em = ENTITY_TYPES.get(et, ENTITY_TYPES["protein"])
            lbl = "Transmembrane Receptor" if grp == "receptor_grp" else ("Protein / Kinase" if grp == "prot_grp" else (em["label_zh"] if lang == "zh" else em["label_en"]))
            f_c, s_c = em["default_fill"], em["default_stroke"]
            ix = x + 38.0
            if grp == "receptor_grp":
                icon = f'<rect x="{ix-13:.1f}" y="{cy-7:.1f}" width="7" height="14" rx="3" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/><rect x="{ix+6:.1f}" y="{cy-7:.1f}" width="7" height="14" rx="3" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/><line x1="{ix-19:.1f}" y1="{cy:.1f}" x2="{ix+19:.1f}" y2="{cy:.1f}" stroke="#D69E2E" stroke-width="1.8"/>'
            elif et == "gene":
                icon = f'<rect x="{ix-14:.1f}" y="{cy-6.5:.1f}" width="28" height="13" rx="3" fill="{f_c}" stroke="{s_c}" stroke-width="1.4"/><text x="{ix:.1f}" y="{cy+3:.1f}" text-anchor="middle" font-family="{self.font_stack}" font-size="8.0" font-style="italic" font-weight="bold" fill="{s_c}">Abc</text>'
            elif et == "drug":
                icon = f'<rect x="{ix-16:.1f}" y="{cy-7:.1f}" width="32" height="14" rx="4" fill="{f_c}" stroke="{s_c}" stroke-width="1.6"/><rect x="{ix-16:.1f}" y="{cy-7:.1f}" width="6" height="14" rx="2" fill="{s_c}"/>'
            elif et == "metabolite":
                icon = f'<polygon points="{ix-10:.1f},{cy-7:.1f} {ix+10:.1f},{cy-7:.1f} {ix+16:.1f},{cy:.1f} {ix+10:.1f},{cy+7:.1f} {ix-10:.1f},{cy+7:.1f} {ix-16:.1f},{cy:.1f}" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>'
            else:
                icon = f'<rect x="{ix-16:.1f}" y="{cy-7:.1f}" width="32" height="14" rx="7" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>'
            els.append(f'<g data-legend-entity="{xml_escape(et)}">{icon}<text x="{x+74:.1f}" y="{cy+3.8:.1f}" font-family="{self.font_stack}" font-size="10.2" fill="#1E293B">{xml_escape(lbl)}</text></g>')
            self.tracker.legend_items.append({"category": "entity_type", "key": et, "label": lbl})
            cy += 22.0

        if isinstance(colorbar, dict):
            cy += 12.0
            els.append(self.draw_colorbar(
                x + 14.0, cy, w - 28.0,
                vmin=float(colorbar.get("vmin", -2.0)),
                vmax=float(colorbar.get("vmax", 2.0)),
                label=str(colorbar.get("label", "log2FC")),
                palette=str(colorbar.get("palette", "blue_white_red")),
                source_file=str(colorbar.get("source_file", "")),
                layer="",
            ))
            cy += 44.0
        if significance:
            els.append(f'<text x="{x+14:.1f}" y="{cy:.1f}" font-family="{self.font_stack}" font-size="9.5" font-weight="bold" fill="#334155">* p &lt; 0.05   ** p &lt; 0.01   *** p &lt; 0.001</text>')

        self.layers["legend"].append("".join(els))

    def to_svg(self) -> str:
        cw, ch = self.width, self.height
        badge = self._header_badge or f"Species: {self.species.title()}  |  {len(self.tracker.entities)} Entities · {len(self.tracker.interactions)} Interactions"
        mb_w = estimate_text_width(badge, 10.5, True) + 22.0
        footer = self._footer_text or f"Editable Layered SVG (v{SKILL_VERSION})  |  Case: {self.case_id}"
        header_footer = (
            f'<g id="layer-header-footer" data-layer="header-footer">'
            f'<rect x="0" y="0" width="{cw}" height="5" fill="#1E3A5F"/>'
            f'<text id="diagram-title" x="28" y="37" font-family="{self.font_stack}" font-size="21.0" font-weight="bold" fill="#0F172A">{xml_escape(self.title)}</text>'
            f'<text id="diagram-subtitle" x="28" y="59" font-family="{self.font_stack}" font-size="12.2" fill="#475569">{xml_escape(self.subtitle)}</text>'
            f'<rect x="{cw-mb_w-26:.1f}" y="22" width="{mb_w:.1f}" height="24" rx="12" fill="#EFF6FF" stroke="#BFDBFE" stroke-width="1.1"/>'
            f'<text x="{cw-mb_w/2-26:.1f}" y="37.5" text-anchor="middle" font-family="{self.font_stack}" font-size="10.5" font-weight="bold" fill="#1E40AF">{xml_escape(badge)}</text>'
            f'<line x1="26" y1="74" x2="{cw-26}" y2="74" stroke="#E2E8F0" stroke-width="1.2"/>'
            f'<line x1="26" y1="{ch-40}" x2="{cw-26}" y2="{ch-40}" stroke="#E2E8F0" stroke-width="1.2"/>'
            f'<text id="diagram-footer" x="28" y="{ch-18}" font-family="{self.font_stack}" font-size="10.0" fill="#64748B">{xml_escape(footer)}</text></g>'
        )
        return (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{cw}" height="{ch}" viewBox="0 0 {cw} {ch}" '
            f'data-case-id="{xml_escape(self.case_id)}" data-skill="biological-mechanism-pathway" data-version="{SKILL_VERSION}">\n'
            f'  <rect id="canvas-bg" x="0" y="0" width="{cw}" height="{ch}" fill="#FFFFFF"/>\n'
            f'  {header_footer}\n'
            f'  <g id="layer-compartments" data-layer="compartments">{"".join(self.layers["compartments"])}</g>\n'
            f'  <g id="layer-membranes" data-layer="membranes">{"".join(self.layers["membranes"])}</g>\n'
            f'  <g id="layer-organelles" data-layer="organelles">{"".join(self.layers["organelles"])}</g>\n'
            f'  <g id="layer-edges" data-layer="edges">{"".join(self.layers["edges"])}</g>\n'
            f'  <g id="layer-nodes" data-layer="nodes">{"".join(self.layers["nodes"])}</g>\n'
            f'  <g id="layer-ptm-badges" data-layer="ptm-badges">{"".join(self.layers["ptm-badges"])}</g>\n'
            f'  <g id="layer-annotations" data-layer="annotations">{"".join(self.layers["annotations"])}</g>\n'
            f'  <g id="layer-legend" data-layer="legend">{"".join(self.layers["legend"])}</g>\n'
            f'</svg>\n'
        )

    def save(self, svg_path: Union[str, Path], provenance_path: Optional[Union[str, Path]] = None) -> Path:
        out_p = save_text(svg_path, self.to_svg())
        if provenance_path:
            save_json(provenance_path, self.tracker.to_dict())
        return out_p
