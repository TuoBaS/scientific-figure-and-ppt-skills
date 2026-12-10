#!/usr/bin/env python3
"""Composable publication-grade SVG library for bespoke Cell/Nature/Elsevier Graphical Abstracts."""

from __future__ import annotations

import csv
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ga_common import (  # noqa: E402
    estimate_text_width,
    format_nice_tick,
    get_font_stack,
    has_cjk,
    nice_ticks,
    resolve_journal_spec,
    resolve_palette,
    slugify,
    wrap_text,
    write_json,
    write_text_lf,
    xml_escape,
)

PRESET_SHORTCUTS = {
    "elsevier_ga": "elsevier_wide",
    "nature_ga": "nature_banner",
    "cell_ga": "cell_square",
    "acs_ga": "acs_toc",
}


class ProvenanceTracker:
    """Tracks element-level source provenance and exports /app/work/provenance.json."""

    def __init__(self, case_id: str = "custom_ga") -> None:
        self.case_id = case_id
        self.elements: List[Dict[str, Any]] = []
        self.sources: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self.uncertainty: List[str] = []

    def register(
        self,
        element_id: str,
        source_file: str,
        locator: str,
        quote_or_value: Any,
        kind: str = "element",
    ) -> None:
        self.elements.append({
            "element_id": str(element_id),
            "kind": kind,
            "source_file": str(source_file),
            "locator": str(locator),
            "quote_or_value": str(quote_or_value),
            "provenance": f"{source_file} ({locator})",
        })
        key = (str(source_file), str(locator))
        if key not in self.sources:
            self.sources[key] = {
                "id": f"S{len(self.sources) + 1}",
                "file": str(source_file),
                "location": str(locator),
                "claim": str(quote_or_value),
                "verified": True,
            }

    def add_uncertainty(self, note: str) -> None:
        if note and note not in self.uncertainty:
            self.uncertainty.append(str(note))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "mode": "composable_ga_kit",
            "sources": list(self.sources.values()),
            "uncertainty": list(self.uncertainty),
            "elements": list(self.elements),
        }

    def export(self, out_path: Path | str) -> Path:
        p = Path(out_path)
        write_json(p, self.to_dict())
        return p


class GACanvas:
    """Layered editable SVG canvas with BioRender-style motifs, nice-tick mini-charts, and provenance tracking."""

    def __init__(
        self,
        width: Optional[int] = None,
        height: Optional[int] = None,
        title: str = "",
        subtitle: str = "",
        conditions_badge: str = "",
        preset: str = "elsevier_ga",
        palette: str = "nature_biomed",
        language: str = "en",
        case_id: str = "custom_ga",
    ) -> None:
        preset_key = PRESET_SHORTCUTS.get(preset.lower(), preset)
        canvas_ov = {"width_px": width, "height_px": height} if (width and height) else None
        self.journal = resolve_journal_spec(preset_key, canvas_ov)
        self.width = int(width or self.journal["width_px"])
        self.height = int(height or self.journal["height_px"])
        self.preset_key = self.journal["preset_key"]
        self.pal = resolve_palette(palette)
        self.title = title
        self.subtitle = subtitle
        self.conditions_badge = conditions_badge
        self.language = language
        self.contains_cjk = has_cjk(f"{title} {subtitle} {conditions_badge}")
        self.font_stack = get_font_stack(language, self.contains_cjk)
        self.provenance = ProvenanceTracker(case_id=case_id)
        self._seq = 0

        self.layers: Dict[str, List[str]] = {
            "layer-background": [],
            "layer-panels": [],
            "layer-footer": [],
            "layer-motifs": [],
            "layer-charts": [],
            "layer-arrows": [],
            "layer-legend": [],
            "layer-annotations": [],
        }
        self._init_backdrop_and_header()

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{slugify(prefix)}_{self._seq}"

    def _sync_fonts(self, text: str) -> str:
        if not self.contains_cjk and has_cjk(text):
            self.contains_cjk = True
            self.font_stack = get_font_stack("bilingual", True)
        return self.font_stack

    def register_provenance(
        self, element_id: str, source_file: str, locator: str, quote_or_value: Any, kind: str = "element"
    ) -> None:
        self.provenance.register(element_id, source_file, locator, quote_or_value, kind=kind)

    def add_uncertainty(self, note: str) -> None:
        self.provenance.add_uncertainty(note)

    def _init_backdrop_and_header(self) -> None:
        w, h = self.width, self.height
        self.layers["layer-background"].append(
            f'<rect id="canvas_bg" x="0" y="0" width="{w}" height="{h}" fill="url(#gk-bg)"/>'
            f'<rect id="canvas_frame" x="1" y="1" width="{w - 2}" height="{h - 2}" rx="8" fill="none" stroke="{self.pal["panel_border"]}" stroke-width="1.2"/>'
        )
        self.header_bottom = 16.0
        if self.title:
            hh = 54.0 if h < 640 else 66.0
            hx, hy, hw = 16.0, 12.0, w - 32.0
            self.layers["layer-background"].append(
                f'<rect id="header_bar" x="{hx:.1f}" y="{hy:.1f}" width="{hw:.1f}" height="{hh:.1f}" rx="9" fill="{self.pal["header_bg"]}"/>'
            )
            badge_w = 0.0
            badge_txt = self.conditions_badge or self.subtitle
            if badge_txt and w >= 920:
                bfs = 13.5 if h < 640 else 15.0
                badge_w = min(hw * 0.36, estimate_text_width(badge_txt, bfs) + 24.0)
                bx = hx + hw - badge_w - 12.0
                by = hy + (hh - 28.0) / 2.0
                self.layers["layer-annotations"].append(
                    f'<rect x="{bx:.1f}" y="{by:.1f}" width="{badge_w:.1f}" height="28" rx="14" fill="#FFFFFF" fill-opacity="0.14" stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="1"/>'
                    f'<text id="header_badge" x="{bx + badge_w / 2:.1f}" y="{by + 18.8:.1f}" text-anchor="middle" '
                    f'font-family="{xml_escape(self._sync_fonts(badge_txt))}" font-size="{bfs:.1f}" font-weight="500" fill="{self.pal["header_text"]}">{xml_escape(badge_txt)}</text>'
                )
            tfs = 21.0 if h < 640 else 25.0
            max_tw = hw - 32.0 - (badge_w + 18.0 if badge_w else 0.0)
            while tfs > 16.0 and estimate_text_width(self.title, tfs, True) > max_tw:
                tfs -= 1.0
            self.layers["layer-annotations"].append(
                f'<text id="header_title" x="{hx + 16.0:.1f}" y="{hy + hh / 2.0 + tfs * 0.35:.1f}" text-anchor="start" '
                f'font-family="{xml_escape(self._sync_fonts(self.title))}" font-size="{tfs:.1f}" font-weight="700" fill="{self.pal["header_text"]}">{xml_escape(self.title)}</text>'
            )
            self.header_bottom = hy + hh + 12.0

    def add_panel(
        self,
        pid: str,
        x: float,
        y: float,
        w: float,
        h: float,
        step: str,
        title: str,
        role: str = "mechanism",
        subtitle: str = "",
    ) -> Tuple[float, float, float, float]:
        """Draw an editorial panel card and return inner usable rect (ix, iy, iw, ih)."""
        role_map = {
            "problem": (self.pal["accent_problem"], self.pal["accent_problem_soft"]),
            "mechanism": (self.pal["accent_method"], self.pal["accent_method_soft"]),
            "method": (self.pal["accent_method"], self.pal["accent_method_soft"]),
            "result": (self.pal["accent_result"], self.pal["accent_result_soft"]),
            "conclusion": (self.pal["accent_conclusion"], self.pal["accent_conclusion_soft"]),
        }
        accent, soft = role_map.get(role.lower(), (self.pal["accent_method"], self.pal["accent_method_soft"]))
        gid = slugify(pid, "panel")
        self.layers["layer-panels"].append(
            f'<g id="{gid}" data-role="{xml_escape(role)}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="{self.pal["panel_bg"]}" stroke="{self.pal["panel_border"]}" stroke-width="1.3"/>'
            f'<rect x="{x + 1:.1f}" y="{y + 1:.1f}" width="{w - 2:.1f}" height="5" rx="3" fill="{accent}"/>'
            f'</g>'
        )
        pad = 14.0 if w >= 280 else 10.0
        ix, cur_y = x + pad, y + 14.0
        iw = w - 2 * pad
        if step:
            sfs = 12.5 if self.height < 640 else 13.5
            bw = min(iw * 0.72, estimate_text_width(step, sfs, True) + 16.0)
            bh = sfs + 8.0
            self.layers["layer-panels"].append(
                f'<rect x="{ix:.1f}" y="{cur_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="4" fill="{soft}" stroke="{accent}" stroke-opacity="0.45" stroke-width="1"/>'
            )
            self.layers["layer-annotations"].append(
                f'<text id="{gid}_step" x="{ix + 8:.1f}" y="{cur_y + bh * 0.72:.1f}" font-family="{xml_escape(self._sync_fonts(step))}" '
                f'font-size="{sfs:.1f}" font-weight="700" fill="{accent}">{xml_escape(step)}</text>'
            )
            cur_y += bh + 6.0
        if title:
            tfs = 16.5 if self.height < 640 else 19.0
            tlines = wrap_text(title, iw, tfs, max_lines=2, bold=True)
            tlh = tfs * 1.18
            tspans = "".join(
                f'<tspan x="{ix:.1f}" dy="{"0" if i == 0 else f"{tlh:.1f}"}">{xml_escape(ln)}</tspan>'
                for i, ln in enumerate(tlines)
            )
            self.layers["layer-annotations"].append(
                f'<text id="{gid}_title" x="{ix:.1f}" y="{cur_y + tfs * 0.85:.1f}" font-family="{xml_escape(self._sync_fonts(title))}" '
                f'font-size="{tfs:.1f}" font-weight="700" fill="{self.pal["text_primary"]}">{tspans}</text>'
            )
            cur_y += len(tlines) * tlh + 6.0
        if subtitle:
            sfs = 12.5 if self.height < 640 else 13.5
            self.layers["layer-annotations"].append(
                f'<text id="{gid}_sub" x="{ix:.1f}" y="{cur_y + sfs * 0.85:.1f}" font-family="{xml_escape(self._sync_fonts(subtitle))}" '
                f'font-size="{sfs:.1f}" font-weight="500" fill="{self.pal["text_muted"]}">{xml_escape(subtitle)}</text>'
            )
            cur_y += sfs * 1.3 + 4.0
        return (ix, cur_y, iw, max(40.0, y + h - cur_y - 10.0))

    def draw_cell_compartment(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        label: str = "",
        kind: str = "cytoplasm",
        id_prefix: str = "comp",
    ) -> str:
        """Draw a subtle biological compartment zone (extracellular, cytoplasm, endosome, nucleus)."""
        gid = self._next_id(id_prefix)
        styles = {
            "extracellular": ("#FFFFFF", "#CBD5E1", "#475569", "none"),
            "cytoplasm": ("#F0F9FF", "#93C5FD", "#0F4C81", "none"),
            "endosome": ("#FEF3C7", "#D97706", "#B45309", "5,3"),
            "nucleus": ("#EDE9FE", "#7C3AED", "#5B21B6", "6,3"),
        }
        bg, stroke, fg, dash = styles.get(kind.lower(), styles["cytoplasm"])
        dash_attr = f' stroke-dasharray="{dash}"' if dash != "none" else ""
        parts = [
            f'<g id="{gid}" data-compartment="{xml_escape(kind)}">',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="{bg}" fill-opacity="0.72" stroke="{stroke}" stroke-width="1.3"{dash_attr}/>',
        ]
        if label:
            parts.append(
                f'<text id="{gid}_lbl" x="{x + 10:.1f}" y="{y + 17:.1f}" font-family="{xml_escape(self._sync_fonts(label))}" '
                f'font-size="12.0" font-weight="700" fill="{fg}" data-role="conditions">{xml_escape(label)}</text>'
            )
        parts.append("</g>")
        self.layers["layer-motifs"].append("".join(parts))
        return gid

    def draw_lipid_bilayer(
        self,
        x: float,
        y: float,
        w: float,
        height: float = 22.0,
        receptor_positions: Optional[Sequence[float]] = None,
        receptor_labels: Optional[Sequence[str]] = None,
        color: Optional[str] = None,
        accent: Optional[str] = None,
        id_prefix: str = "bilayer",
    ) -> str:
        """Draw a full-width phospholipid bilayer with sculpted transmembrane receptor dimers."""
        gid = self._next_id(id_prefix)
        col = color or self.pal["accent_method"]
        acc = accent or self.pal["series"][1]["hex"]
        soft = self.pal["accent_method_soft"]
        rec_xs = [x + w * frac for frac in (receptor_positions or [0.5])]
        rec_lbls = list(receptor_labels or [])

        parts = [
            f'<g id="{gid}" data-motif="lipid_bilayer">',
            f'<rect x="{x:.1f}" y="{y - height / 2:.1f}" width="{w:.1f}" height="{height:.1f}" rx="4" fill="{soft}" fill-opacity="0.75"/>',
        ]
        n_lip = max(12, int(w / 13.0))
        dx = (w - 10.0) / max(1, n_lip - 1)
        for i in range(n_lip):
            lx = x + 5.0 + i * dx
            if any(abs(lx - rx) < 22.0 for rx in rec_xs):
                continue
            parts.append(
                f'<circle cx="{lx:.1f}" cy="{y - height / 2:.1f}" r="3.8" fill="{col}" fill-opacity="0.85"/>'
                f'<circle cx="{lx:.1f}" cy="{y + height / 2:.1f}" r="3.8" fill="{col}" fill-opacity="0.85"/>'
                f'<line x1="{lx - 1.3:.1f}" y1="{y - height / 2 + 3.6:.1f}" x2="{lx - 1.3:.1f}" y2="{y + height / 2 - 3.6:.1f}" stroke="{col}" stroke-width="1.0" stroke-opacity="0.55"/>'
                f'<line x1="{lx + 1.3:.1f}" y1="{y - height / 2 + 3.6:.1f}" x2="{lx + 1.3:.1f}" y2="{y + height / 2 - 3.6:.1f}" stroke="{col}" stroke-width="1.0" stroke-opacity="0.55"/>'
            )
        for ri, rx in enumerate(rec_xs):
            parts.append(
                f'<rect x="{rx - 17:.1f}" y="{y - height * 0.92:.1f}" width="13" height="{height * 1.84:.1f}" rx="6.5" fill="{acc}" stroke="#FFFFFF" stroke-width="1.3"/>'
                f'<rect x="{rx + 4:.1f}" y="{y - height * 0.92:.1f}" width="13" height="{height * 1.84:.1f}" rx="6.5" fill="{acc}" stroke="#FFFFFF" stroke-width="1.3"/>'
                f'<circle cx="{rx:.1f}" cy="{y - height * 1.02:.1f}" r="6.0" fill="{col}" stroke="#FFFFFF" stroke-width="1.3"/>'
            )
            if ri < len(rec_lbls) and rec_lbls[ri]:
                lbl = rec_lbls[ri]
                lw = estimate_text_width(lbl, 12.5, True) + 14.0
                lx_p = min(x + w - lw / 2 - 4, rx + 24 + lw / 2)
                self.layers["layer-annotations"].append(
                    f'<rect x="{lx_p - lw / 2:.1f}" y="{y - 12:.1f}" width="{lw:.1f}" height="24" rx="5" fill="#FEF3C7" stroke="{acc}" stroke-width="1.1"/>'
                    f'<text id="{gid}_rec_{ri}" x="{lx_p:.1f}" y="{y + 4.3:.1f}" text-anchor="middle" '
                    f'font-family="{xml_escape(self._sync_fonts(lbl))}" font-size="12.5" font-weight="700" fill="{self.pal["text_primary"]}">{xml_escape(lbl)}</text>'
                )
        parts.append("</g>")
        self.layers["layer-motifs"].append("".join(parts))
        return gid

    def draw_mitochondrion(
        self, cx: float, cy: float, rx: float = 36.0, ry: float = 19.0, label: str = "", id_prefix: str = "mito"
    ) -> str:
        """Draw a sculpted double-membrane mitochondrion with undulating inner cristae."""
        gid = self._next_id(id_prefix)
        parts = [
            f'<g id="{gid}" data-motif="mitochondrion">',
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="#FFEDD5" stroke="#EA580C" stroke-width="1.8"/>',
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx * 0.84:.1f}" ry="{ry * 0.74:.1f}" fill="#FED7AA" fill-opacity="0.55" stroke="#C2410C" stroke-width="1.1"/>',
            f'<path d="M{cx - rx * 0.65:.1f},{cy:.1f} Q{cx - rx * 0.45:.1f},{cy - ry * 0.55:.1f} {cx - rx * 0.25:.1f},{cy:.1f} '
            f'T{cx + rx * 0.15:.1f},{cy:.1f} T{cx + rx * 0.55:.1f},{cy:.1f}" fill="none" stroke="#C2410C" stroke-width="1.6" stroke-linecap="round"/>',
            "</g>",
        ]
        self.layers["layer-motifs"].append("".join(parts))
        if label:
            self.layers["layer-annotations"].append(
                f'<text id="{gid}_lbl" x="{cx:.1f}" y="{cy + ry + 15:.1f}" text-anchor="middle" '
                f'font-family="{xml_escape(self._sync_fonts(label))}" font-size="12.5" font-weight="600" fill="{self.pal["text_primary"]}">{xml_escape(label)}</text>'
            )
        return gid

    def draw_nucleus(
        self, cx: float, cy: float, rx: float = 82.0, ry: float = 42.0, label: str = "Nucleus", dna_motif: bool = True, id_prefix: str = "nuc"
    ) -> str:
        """Draw a double-envelope dashed nucleus with pores and optional DNA helix wave."""
        gid = self._next_id(id_prefix)
        parts = [
            f'<g id="{gid}" data-motif="nucleus">',
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="#EDE9FE" stroke="#6D28D9" stroke-width="2.0" stroke-dasharray="7,3"/>',
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx - 4.5:.1f}" ry="{ry - 4.5:.1f}" fill="none" stroke="#6D28D9" stroke-opacity="0.45" stroke-width="1.1"/>',
        ]
        if dna_motif:
            dx0, dx1 = cx - rx * 0.52, cx + rx * 0.52
            dy = cy - ry * 0.22
            p1, p2 = [], []
            for i in range(13):
                t = i / 12.0
                px = dx0 + t * (dx1 - dx0)
                ang = t * math.pi * 2.5
                p1.append(f"{px:.1f},{dy + math.sin(ang) * 6.5:.1f}")
                p2.append(f"{px:.1f},{dy - math.sin(ang) * 6.5:.1f}")
            parts.append(
                f'<polyline points="{" ".join(p1)}" fill="none" stroke="#5B21B6" stroke-width="1.8"/>'
                f'<polyline points="{" ".join(p2)}" fill="none" stroke="#0F766E" stroke-width="1.8"/>'
            )
        parts.append("</g>")
        self.layers["layer-motifs"].append("".join(parts))
        if label:
            ly = cy + (ry * 0.34 if dna_motif else 5.0)
            self.layers["layer-annotations"].append(
                f'<text id="{gid}_lbl" x="{cx:.1f}" y="{ly:.1f}" text-anchor="middle" '
                f'font-family="{xml_escape(self._sync_fonts(label))}" font-size="13.5" font-weight="700" fill="#4C1D95">{xml_escape(label)}</text>'
            )
        return gid

    def draw_protein_node(
        self,
        cx: float,
        cy: float,
        label: str,
        sublabel: str = "",
        color: Optional[str] = None,
        bg: str = "#FFFFFF",
        shape: str = "pill",
        ptm_badges: Optional[Sequence[str]] = None,
        max_w: float = 175.0,
        id_prefix: str = "prot",
    ) -> str:
        """Draw a crisp protein/pathway node with optional golden (P)/(Ub)/(Ac) PTM badges."""
        gid = self._next_id(id_prefix)
        col = color or self.pal["accent_method"]
        fs = 13.5
        lines = wrap_text(label, max_w - 18.0, fs, max_lines=2, bold=True)
        tw = max((estimate_text_width(ln, fs, True) for ln in lines), default=40.0)
        if sublabel:
            tw = max(tw, estimate_text_width(sublabel, 11.5))
        pw = min(max_w, max(82.0, tw + 24.0))
        lh = fs * 1.18
        ph = len(lines) * lh + (28.0 if sublabel else 12.0)
        px, py = cx - pw / 2.0, cy - ph / 2.0

        parts = [f'<g id="{gid}" data-motif="protein_node">']
        if shape == "oval":
            parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{pw / 2:.1f}" ry="{ph / 2 + 2:.1f}" fill="{bg}" stroke="{col}" stroke-width="1.8"/>')
        elif shape == "hex":
            hw, hh = pw / 2.0, ph / 2.0 + 2.0
            pts = f"{cx - hw + 10:.1f},{cy - hh:.1f} {cx + hw - 10:.1f},{cy - hh:.1f} {cx + hw:.1f},{cy:.1f} {cx + hw - 10:.1f},{cy + hh:.1f} {cx - hw + 10:.1f},{cy + hh:.1f} {cx - hw:.1f},{cy:.1f}"
            parts.append(f'<polygon points="{pts}" fill="{bg}" stroke="{col}" stroke-width="1.8"/>')
        else:
            parts.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="8" fill="{bg}" stroke="{col}" stroke-width="1.7"/>')
        parts.append("</g>")
        self.layers["layer-motifs"].append("".join(parts))

        ty = py + (18.5 if sublabel else (ph - len(lines) * lh) / 2.0 + fs * 0.85)
        tspans = "".join(
            f'<tspan x="{cx:.1f}" dy="{"0" if i == 0 else f"{lh:.1f}"}">{xml_escape(ln)}</tspan>'
            for i, ln in enumerate(lines)
        )
        ann = [
            f'<text id="{gid}_lbl" x="{cx:.1f}" y="{ty:.1f}" text-anchor="middle" '
            f'font-family="{xml_escape(self._sync_fonts(label))}" font-size="{fs:.1f}" font-weight="700" fill="{self.pal["text_primary"]}">{tspans}</text>'
        ]
        if sublabel:
            ann.append(
                f'<text id="{gid}_sub" x="{cx:.1f}" y="{py + ph - 7.5:.1f}" text-anchor="middle" '
                f'font-family="{xml_escape(self._sync_fonts(sublabel))}" font-size="11.5" font-weight="500" fill="{self.pal["text_muted"]}">{xml_escape(sublabel)}</text>'
            )
        for bi, badge in enumerate(ptm_badges or []):
            bx = px + pw - 2.0 - bi * 21.0
            by = py + 1.0
            ann.append(
                f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="10.0" fill="#F59E0B" stroke="#FFFFFF" stroke-width="1.4"/>'
                f'<text x="{bx:.1f}" y="{by + 4.2:.1f}" text-anchor="middle" font-family="{xml_escape(self.font_stack)}" '
                f'font-size="12.0" font-weight="800" fill="#FFFFFF" data-role="chart_val">{xml_escape(badge)}</text>'
            )
        self.layers["layer-annotations"].append("".join(ann))
        return gid

    def draw_nanoparticle_or_catalyst(
        self,
        cx: float,
        cy: float,
        r: float = 38.0,
        kind: str = "nanoparticle",
        label: str = "",
        id_prefix: str = "nano",
    ) -> str:
        """Draw a core-shell nanoparticle with surface ligands or an ordered catalyst terrace."""
        gid = self._next_id(id_prefix)
        col = self.pal["accent_method"]
        sec = self.pal["series"][1]["hex"]
        ter = self.pal["accent_result"]
        parts = [f'<g id="{gid}" data-motif="{xml_escape(kind)}">']
        if kind == "catalyst_slab":
            sw, sh = r * 3.4, r * 1.15
            sx, sy = cx - sw / 2.0, cy - sh / 2.0
            parts.append(f'<rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="6" fill="{self.pal["accent_method_soft"]}" stroke="{col}" stroke-width="1.5"/>')
            for ci in range(7):
                ax = sx + 18 + ci * ((sw - 36) / 6.0)
                if ci == 4:
                    parts.append(f'<circle cx="{ax:.1f}" cy="{sy + sh * 0.34:.1f}" r="6.5" fill="#FFFFFF" stroke="{sec}" stroke-width="1.6" stroke-dasharray="3,2"/>')
                else:
                    parts.append(f'<circle cx="{ax:.1f}" cy="{sy + sh * 0.34:.1f}" r="6.5" fill="{col}" fill-opacity="0.78"/>')
                parts.append(f'<circle cx="{ax:.1f}" cy="{sy + sh * 0.72:.1f}" r="5.2" fill="{col}" fill-opacity="0.4"/>')
            parts.append(f'<circle cx="{cx:.1f}" cy="{sy - 8:.1f}" r="10.0" fill="{sec}" stroke="#FFFFFF" stroke-width="1.6"/>')
        else:
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{self.pal["accent_result_soft"]}" stroke="{ter}" stroke-width="2.2"/>'
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * 0.62:.1f}" fill="{ter}" fill-opacity="0.26" stroke="{ter}" stroke-width="1.3" stroke-dasharray="4,2"/>'
            )
            for ang in range(0, 360, 45):
                ar = math.radians(ang)
                x1, y1 = cx + math.cos(ar) * r, cy + math.sin(ar) * r
                x2, y2 = cx + math.cos(ar) * (r + 10), cy + math.sin(ar) * (r + 10)
                parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{sec}" stroke-width="1.6"/><circle cx="{x2:.1f}" cy="{y2:.1f}" r="3.4" fill="{sec}"/>')
            for dx, dy in [(-0.22, -0.18), (0.20, -0.15), (0.0, 0.22), (-0.18, 0.16), (0.22, 0.18)]:
                parts.append(f'<circle cx="{cx + dx * r:.1f}" cy="{cy + dy * r:.1f}" r="4.5" fill="{col}"/>')
        parts.append("</g>")
        self.layers["layer-motifs"].append("".join(parts))
        if label:
            ly = cy + (r * 0.85 + 16 if kind == "catalyst_slab" else r + 24)
            self.layers["layer-annotations"].append(
                f'<text id="{gid}_lbl" x="{cx:.1f}" y="{ly:.1f}" text-anchor="middle" '
                f'font-family="{xml_escape(self._sync_fonts(label))}" font-size="13.0" font-weight="700" fill="{self.pal["text_primary"]}">{xml_escape(label)}</text>'
            )
        return gid

    def draw_causal_arrow(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        kind: str = "activation",
        label: str = "",
        curved: bool = False,
        bend: float = -24.0,
        id_prefix: str = "arr",
    ) -> str:
        """Draw a causal connector: activation (->), inhibition (-| crimson T-bar), indirect (-->), or conversion."""
        gid = self._next_id(id_prefix)
        k = kind.lower()
        if k in ("inhibition", "inhibit", "block"):
            col, marker, dash = self.pal["alert_negative"], "url(#gk-tbar)", ""
        elif k in ("indirect", "translocation", "translocate"):
            col, marker, dash = "#6D28D9", "url(#gk-arrow-purple)", ' stroke-dasharray="5,3"'
        elif k in ("conversion", "convert", "positive"):
            col, marker, dash = self.pal["accent_result"], "url(#gk-arrow-result)", ""
        else:
            col, marker, dash = self.pal["arrow_color"], "url(#gk-arrow-primary)", ""

        if curved:
            mx = (x1 + x2) / 2.0
            my = (y1 + y2) / 2.0 + bend
            geom = f'<path id="{gid}" d="M{x1:.1f},{y1:.1f} Q{mx:.1f},{my:.1f} {x2:.1f},{y2:.1f}" fill="none" stroke="{col}" stroke-width="2.4"{dash} marker-end="{marker}"/>'
            lx, ly = mx, my - 6.0
        else:
            geom = f'<line id="{gid}" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-width="2.4"{dash} marker-end="{marker}"/>'
            lx, ly = (x1 + x2) / 2.0, (y1 + y2) / 2.0 - 8.0
        self.layers["layer-arrows"].append(geom)
        if label:
            lw = estimate_text_width(label, 12.0, True) + 12.0
            self.layers["layer-annotations"].append(
                f'<rect x="{lx - lw / 2:.1f}" y="{ly - 12:.1f}" width="{lw:.1f}" height="19" rx="4" fill="#FFFFFF" fill-opacity="0.92" stroke="{col}" stroke-opacity="0.45" stroke-width="0.9"/>'
                f'<text id="{gid}_lbl" x="{lx:.1f}" y="{ly + 1.5:.1f}" text-anchor="middle" '
                f'font-family="{xml_escape(self._sync_fonts(label))}" font-size="12.0" font-weight="600" fill="{col}">{xml_escape(label)}</text>'
            )
        return gid

    def _load_csv_agg(
        self, data_file: str | Path, x_col: str, y_col: str, aggregate: str = "mean_sd"
    ) -> Tuple[List[str], List[float], List[float], List[Dict[str, Any]]]:
        p = Path(data_file)
        delim = "\t" if p.suffix.lower() == ".tsv" else ","
        lines = [ln for ln in p.read_text(encoding="utf-8-sig", errors="replace").splitlines() if ln.strip()]
        reader = csv.DictReader(lines, delimiter=delim)
        order: List[str] = []
        buckets: Dict[str, List[Tuple[int, float]]] = {}
        for rno, row in enumerate(reader, start=2):
            xv = str(row.get(x_col, "")).strip()
            yv_s = str(row.get(y_col, "")).strip()
            if not xv or not yv_s:
                continue
            try:
                yv = float(yv_s)
            except ValueError:
                continue
            if xv not in order:
                order.append(xv)
            buckets.setdefault(xv, []).append((rno, yv))
        vals, errs, prov = [], [], []
        for xv in order:
            items = buckets[xv]
            ys = [v for _, v in items]
            n = len(ys)
            mean_v = sum(ys) / n
            sd_v = statistics.stdev(ys) if n > 1 else 0.0
            err_v = 0.0 if aggregate == "none" else (sd_v / math.sqrt(n) if aggregate == "mean_sem" else sd_v)
            vals.append(round(mean_v, 3))
            errs.append(round(err_v, 3))
            prov.append({"category": xv, "n": n, "mean": round(mean_v, 3), "error": round(err_v, 3), "rows": [r for r, _ in items]})
        return order, vals, errs, prov

    def draw_mini_bar_chart(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        categories: Optional[Sequence[str]] = None,
        values: Optional[Sequence[float]] = None,
        errors: Optional[Sequence[float]] = None,
        unit: str = "",
        colors: Optional[Sequence[str]] = None,
        significance: str = "",
        data_file: Optional[str | Path] = None,
        x_col: str = "",
        y_col: str = "",
        aggregate: str = "mean_sd",
        id_prefix: str = "bar",
    ) -> str:
        """Draw a crisp bar chart with nice rounded scientific ticks, double-capped error bars, and clean value labels."""
        gid = self._next_id(id_prefix)
        cats = list(categories or [])
        vals = [float(v) for v in (values or [])]
        errs = [float(e) for e in (errors or [])]
        if data_file and x_col and y_col:
            cats, vals, errs, prov = self._load_csv_agg(data_file, x_col, y_col, aggregate)
            self.register_provenance(gid, Path(data_file).name, f"{x_col} vs {y_col} ({aggregate})", prov, kind="mini_chart")

        n = len(vals)
        if n == 0:
            return gid
        if not cats:
            cats = [f"G{i + 1}" for i in range(n)]

        max_v = max((vals[i] + (errs[i] if i < len(errs) else 0.0)) for i in range(n))
        _, ymax, yticks = nice_ticks(0.0, max_v * 1.24 if max_v > 0 else 1.0, max_ticks=5)

        title_s = f"{title} ({unit})" if (unit and f"({unit})" not in title) else title
        px, py = x + 46.0, y + 36.0
        pw, ph = max(70.0, w - 60.0), max(60.0, h - 68.0)

        parts = [
            f'<g id="{gid}" data-chart-type="bar">',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="#FFFFFF" stroke="{self.pal["panel_border"]}" stroke-width="1.1"/>',
        ]
        ann = [
            f'<text id="{gid}_title" x="{x + 12:.1f}" y="{y + 21:.1f}" font-family="{xml_escape(self._sync_fonts(title_s))}" '
            f'font-size="14.0" font-weight="700" fill="{self.pal["text_primary"]}">{xml_escape(title_s)}</text>'
        ]
        if significance:
            ann.append(
                f'<text id="{gid}_sig" x="{x + w - 12:.1f}" y="{y + 21:.1f}" text-anchor="end" font-family="{xml_escape(self.font_stack)}" '
                f'font-size="13.0" font-weight="700" fill="{self.pal["alert_positive"]}">{xml_escape(significance)}</text>'
            )

        for ti, tv in enumerate(yticks):
            gy = py + ph - (tv / ymax) * ph
            parts.append(f'<line x1="{px:.1f}" y1="{gy:.1f}" x2="{px + pw:.1f}" y2="{gy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
            ann.append(
                f'<text id="{gid}_yt_{ti}" x="{px - 6:.1f}" y="{gy + 4.2:.1f}" text-anchor="end" font-family="{xml_escape(self.font_stack)}" '
                f'font-size="12.5" font-weight="500" fill="{self.pal["text_secondary"]}" data-role="chart_axis">{format_nice_tick(tv)}</text>'
            )
        parts.append(
            f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py + ph:.1f}" stroke="{self.pal["text_secondary"]}" stroke-width="1.3"/>'
            f'<line x1="{px:.1f}" y1="{py + ph:.1f}" x2="{px + pw:.1f}" y2="{py + ph:.1f}" stroke="{self.pal["text_secondary"]}" stroke-width="1.3"/>'
        )

        ser_pal = [s["hex"] for s in self.pal["series"]]
        gw = pw / n
        bw = min(56.0, max(18.0, gw * 0.56))
        for i, val in enumerate(vals):
            err = errs[i] if i < len(errs) else 0.0
            col = colors[i] if (colors and i < len(colors)) else (ser_pal[0] if i == n - 1 else (ser_pal[1] if i == 0 else ser_pal[4]))
            bh = max(2.0, (val / ymax) * ph)
            bx = px + (i + 0.5) * gw - bw / 2.0
            by = py + ph - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3.5" fill="{col}"/>')
            top_y = by
            if err > 0:
                eh = (err / ymax) * ph
                et = max(py + 14.0, by - eh)
                eb = min(py + ph, by + eh)
                ch = min(5.0, bw * 0.22)
                parts.append(
                    f'<line x1="{bx + bw / 2:.1f}" y1="{et:.1f}" x2="{bx + bw / 2:.1f}" y2="{eb:.1f}" stroke="{self.pal["text_primary"]}" stroke-width="1.4"/>'
                    f'<line x1="{bx + bw / 2 - ch:.1f}" y1="{et:.1f}" x2="{bx + bw / 2 + ch:.1f}" y2="{et:.1f}" stroke="{self.pal["text_primary"]}" stroke-width="1.4"/>'
                    f'<line x1="{bx + bw / 2 - ch:.1f}" y1="{eb:.1f}" x2="{bx + bw / 2 + ch:.1f}" y2="{eb:.1f}" stroke="{self.pal["text_primary"]}" stroke-width="1.2"/>'
                )
                top_y = et
            v_lbl = f"{val:.1f}" if (val < 100 and abs(val - round(val)) > 0.04) else f"{val:.0f}"
            ly = max(py + 11.0, top_y - (9.0 if err > 0 else 7.0))
            ann.append(
                f'<text id="{gid}_v_{i}" x="{bx + bw / 2:.1f}" y="{ly:.1f}" text-anchor="middle" font-family="{xml_escape(self.font_stack)}" '
                f'font-size="13.0" font-weight="700" fill="{self.pal["text_primary"]}" data-role="chart_val">{v_lbl}</text>'
                f'<text id="{gid}_cat_{i}" x="{bx + bw / 2:.1f}" y="{py + ph + 17:.1f}" text-anchor="middle" font-family="{xml_escape(self._sync_fonts(cats[i]))}" '
                f'font-size="12.5" font-weight="600" fill="{self.pal["text_secondary"]}" data-role="chart_axis">{xml_escape(cats[i])}</text>'
            )

        parts.append("</g>")
        self.layers["layer-charts"].append("".join(parts))
        self.layers["layer-annotations"].append("".join(ann))
        return gid

    def draw_mini_line_chart(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        categories: Sequence[str],
        series: Sequence[Dict[str, Any]],
        unit: str = "",
        significance: str = "",
        id_prefix: str = "line",
    ) -> str:
        """Draw a multi-series line chart with nice rounded scientific ticks, dual dash+marker grayscale encoding, and error bars."""
        gid = self._next_id(id_prefix)
        all_y = [float(v) for s in series for v in (s.get("values") or [])]
        if not all_y:
            return gid
        ymin_nice, ymax_nice, yticks = nice_ticks(min(0.0, min(all_y)), max(all_y) * 1.18, max_ticks=5)
        span = max(1e-6, ymax_nice - ymin_nice)
        title_s = f"{title} ({unit})" if (unit and f"({unit})" not in title) else title
        px, py = x + 46.0, y + 36.0
        pw, ph = max(70.0, w - 60.0), max(60.0, h - 68.0)
        x_pad = min(22.0, pw * 0.09)
        inner_w = max(24.0, pw - 2 * x_pad)

        parts = [
            f'<g id="{gid}" data-chart-type="line_series">',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="#FFFFFF" stroke="{self.pal["panel_border"]}" stroke-width="1.1"/>',
        ]
        ann = [
            f'<text id="{gid}_title" x="{x + 12:.1f}" y="{y + 21:.1f}" font-family="{xml_escape(self._sync_fonts(title_s))}" '
            f'font-size="14.0" font-weight="700" fill="{self.pal["text_primary"]}">{xml_escape(title_s)}</text>'
        ]
        if significance:
            ann.append(
                f'<text id="{gid}_sig" x="{x + w - 12:.1f}" y="{y + 21:.1f}" text-anchor="end" font-family="{xml_escape(self.font_stack)}" '
                f'font-size="13.0" font-weight="700" fill="{self.pal["alert_positive"]}">{xml_escape(significance)}</text>'
            )

        for ti, tv in enumerate(yticks):
            gy = py + ph - ((tv - ymin_nice) / span) * ph
            parts.append(f'<line x1="{px:.1f}" y1="{gy:.1f}" x2="{px + pw:.1f}" y2="{gy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
            ann.append(
                f'<text id="{gid}_yt_{ti}" x="{px - 6:.1f}" y="{gy + 4.2:.1f}" text-anchor="end" font-family="{xml_escape(self.font_stack)}" '
                f'font-size="12.5" font-weight="500" fill="{self.pal["text_secondary"]}" data-role="chart_axis">{format_nice_tick(tv)}</text>'
            )
        parts.append(
            f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py + ph:.1f}" stroke="{self.pal["text_secondary"]}" stroke-width="1.3"/>'
            f'<line x1="{px:.1f}" y1="{py + ph:.1f}" x2="{px + pw:.1f}" y2="{py + ph:.1f}" stroke="{self.pal["text_secondary"]}" stroke-width="1.3"/>'
        )

        for si, s in enumerate(series):
            sp = self.pal["series"][si % len(self.pal["series"])]
            col = s.get("color") or sp["hex"]
            dash = sp["dash"]
            vals = [float(v) for v in (s.get("values") or [])]
            errs = [float(e) for e in (s.get("errors") or [])]
            pts = []
            for vi, vy in enumerate(vals):
                sx = px + x_pad + (vi / max(1, len(vals) - 1)) * inner_w if len(vals) > 1 else px + pw / 2.0
                sy = py + ph - ((vy - ymin_nice) / span) * ph
                pts.append((sx, sy))
                if vi < len(errs) and errs[vi] > 0:
                    et = py + ph - ((vy + errs[vi] - ymin_nice) / span) * ph
                    eb = py + ph - ((vy - errs[vi] - ymin_nice) / span) * ph
                    parts.append(f'<line x1="{sx:.1f}" y1="{et:.1f}" x2="{sx:.1f}" y2="{eb:.1f}" stroke="{col}" stroke-width="1.3"/>')
            if len(pts) >= 2:
                dash_attr = f' stroke-dasharray="{dash}"' if dash != "none" else ""
                parts.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" fill="none" stroke="{col}" stroke-width="2.5"{dash_attr}/>')
            for sx, sy in pts:
                if sp["marker"] == "square":
                    parts.append(f'<rect x="{sx - 4:.1f}" y="{sy - 4:.1f}" width="8" height="8" fill="{col}" stroke="#FFFFFF" stroke-width="1.1"/>')
                else:
                    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.5" fill="{col}" stroke="#FFFFFF" stroke-width="1.1"/>')

        for ci, cat in enumerate(categories):
            cx_t = px + x_pad + (ci / max(1, len(categories) - 1)) * inner_w if len(categories) > 1 else px + pw / 2.0
            ann.append(
                f'<text id="{gid}_xt_{ci}" x="{cx_t:.1f}" y="{py + ph + 17:.1f}" text-anchor="middle" font-family="{xml_escape(self._sync_fonts(cat))}" '
                f'font-size="12.5" font-weight="600" fill="{self.pal["text_secondary"]}" data-role="chart_axis">{xml_escape(cat)}</text>'
            )

        parts.append("</g>")
        self.layers["layer-charts"].append("".join(parts))
        self.layers["layer-annotations"].append("".join(ann))
        return gid

    def draw_kpi_card(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: str,
        label: str,
        unit: str = "",
        delta: str = "",
        tone: str = "positive",
        id_prefix: str = "kpi",
    ) -> str:
        """Draw a bold high-contrast quantitative KPI impact badge."""
        gid = self._next_id(id_prefix)
        tone_map = {
            "positive": (self.pal["alert_positive"], self.pal["accent_result_soft"]),
            "negative": (self.pal["alert_negative"], "#FEE2E2"),
            "accent": (self.pal["accent_method"], self.pal["accent_method_soft"]),
            "neutral": (self.pal["accent_conclusion"], self.pal["accent_conclusion_soft"]),
        }
        col, bg = tone_map.get(tone.lower(), tone_map["accent"])
        val_s = f"{value} {unit}".strip() if (unit and unit not in value) else value
        sub_s = f"{label} ({delta})" if delta else label
        vfs = min(26.0, max(16.0, h * 0.40))
        while vfs > 14.0 and estimate_text_width(val_s, vfs, True) > w - 14.0:
            vfs -= 1.0
        lfs = 13.0
        while lfs > 11.0 and estimate_text_width(sub_s, lfs, True) > w - 14.0:
            lfs -= 0.5
        self.layers["layer-charts"].append(
            f'<rect id="{gid}" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{bg}" stroke="{col}" stroke-width="1.5"/>'
        )
        self.layers["layer-annotations"].append(
            f'<text id="{gid}_val" x="{x + w / 2:.1f}" y="{y + h * 0.46:.1f}" text-anchor="middle" '
            f'font-family="{xml_escape(self._sync_fonts(val_s))}" font-size="{vfs:.1f}" font-weight="800" fill="{col}">{xml_escape(val_s)}</text>'
            f'<text id="{gid}_lbl" x="{x + w / 2:.1f}" y="{y + h * 0.80:.1f}" text-anchor="middle" '
            f'font-family="{xml_escape(self._sync_fonts(sub_s))}" font-size="{lfs:.1f}" font-weight="600" fill="{self.pal["text_primary"]}">{xml_escape(sub_s)}</text>'
        )
        return gid

    def add_legend(
        self,
        items: Sequence[Dict[str, Any]],
        scale_bar: Optional[str] = None,
        conditions: Optional[Sequence[str]] = None,
    ) -> None:
        """Draw a crisp bottom footer strip containing legend swatches/arrows, scale bar, and experimental conditions."""
        fh = 36.0 if self.height < 640 else 44.0
        fx, fy, fw = 16.0, self.height - fh - 10.0, self.width - 32.0
        self.layers["layer-footer"].append(
            f'<rect id="footer_strip" x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" rx="7" fill="#F1F5F9" stroke="{self.pal["panel_border"]}" stroke-width="1.1"/>'
        )
        cx, mid_y = fx + 14.0, fy + fh / 2.0
        ffs = 13.0 if self.height < 640 else 14.0
        for idx, it in enumerate(items):
            lbl = str(it.get("label") or f"Item {idx + 1}")
            shape = str(it.get("shape") or "swatch").lower()
            col = str(it.get("color") or self.pal["series"][idx % len(self.pal["series"])]["hex"])
            if shape == "arrow":
                self.layers["layer-legend"].append(f'<line x1="{cx:.1f}" y1="{mid_y:.1f}" x2="{cx + 16:.1f}" y2="{mid_y:.1f}" stroke="{self.pal["arrow_color"]}" stroke-width="2.2" marker-end="url(#gk-arrow-primary)"/>')
                pad = 22.0
            elif shape == "inhibit":
                self.layers["layer-legend"].append(f'<line x1="{cx:.1f}" y1="{mid_y:.1f}" x2="{cx + 16:.1f}" y2="{mid_y:.1f}" stroke="{self.pal["alert_negative"]}" stroke-width="2.2" marker-end="url(#gk-tbar)"/>')
                pad = 22.0
            elif shape == "dashed":
                self.layers["layer-legend"].append(f'<line x1="{cx:.1f}" y1="{mid_y:.1f}" x2="{cx + 16:.1f}" y2="{mid_y:.1f}" stroke="{col}" stroke-width="2.4" stroke-dasharray="4,2"/>')
                pad = 22.0
            else:
                self.layers["layer-legend"].append(f'<rect x="{cx:.1f}" y="{mid_y - 5.5:.1f}" width="12" height="11" rx="2.5" fill="{col}"/>')
                pad = 17.0
            self.layers["layer-annotations"].append(
                f'<text id="legend_{idx}" x="{cx + pad:.1f}" y="{mid_y + ffs * 0.35:.1f}" font-family="{xml_escape(self._sync_fonts(lbl))}" '
                f'font-size="{ffs:.1f}" font-weight="500" fill="{self.pal["text_primary"]}" data-role="legend">{xml_escape(lbl)}</text>'
            )
            cx += pad + estimate_text_width(lbl, ffs) + 16.0
        if scale_bar:
            self.layers["layer-legend"].append(
                f'<line x1="{cx:.1f}" y1="{mid_y + 1:.1f}" x2="{cx + 28:.1f}" y2="{mid_y + 1:.1f}" stroke="{self.pal["text_primary"]}" stroke-width="2.4"/>'
                f'<line x1="{cx:.1f}" y1="{mid_y - 4:.1f}" x2="{cx:.1f}" y2="{mid_y + 6:.1f}" stroke="{self.pal["text_primary"]}" stroke-width="1.6"/>'
                f'<line x1="{cx + 28:.1f}" y1="{mid_y - 4:.1f}" x2="{cx + 28:.1f}" y2="{mid_y + 6:.1f}" stroke="{self.pal["text_primary"]}" stroke-width="1.6"/>'
            )
            self.layers["layer-annotations"].append(
                f'<text id="footer_scale_bar" x="{cx + 34:.1f}" y="{mid_y + ffs * 0.35:.1f}" font-family="{xml_escape(self._sync_fonts(scale_bar))}" '
                f'font-size="{ffs:.1f}" font-weight="600" fill="{self.pal["text_primary"]}" data-role="scale_bar">{xml_escape(scale_bar)}</text>'
            )
        if conditions:
            cond_s = " | ".join(str(c) for c in conditions)
            self.layers["layer-annotations"].append(
                f'<text id="footer_conditions" x="{fx + fw - 12:.1f}" y="{mid_y + ffs * 0.35:.1f}" text-anchor="end" '
                f'font-family="{xml_escape(self._sync_fonts(cond_s))}" font-size="{ffs:.1f}" font-weight="600" fill="{self.pal["accent_method"]}" data-role="conditions">{xml_escape(cond_s)}</text>'
            )

    def to_svg(self) -> str:
        defs = f"""  <defs>
    <linearGradient id="gk-bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{self.pal['canvas_bg']}"/>
      <stop offset="100%" stop-color="#F8FAFC"/>
    </linearGradient>
    <marker id="gk-arrow-primary" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{self.pal['arrow_color']}"/>
    </marker>
    <marker id="gk-arrow-result" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{self.pal['accent_result']}"/>
    </marker>
    <marker id="gk-arrow-purple" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="#6D28D9"/>
    </marker>
    <marker id="gk-tbar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto">
      <line x1="8" y1="1.0" x2="8" y2="9.0" stroke="{self.pal['alert_negative']}" stroke-width="2.4" stroke-linecap="round"/>
    </marker>
  </defs>"""
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}" data-journal-preset="{xml_escape(self.preset_key)}" '
            f'data-palette="{xml_escape(self.pal["palette_key"])}">',
            f'  <title>{xml_escape(self.title or "Scientific Graphical Abstract")}</title>',
            defs,
        ]
        for lname, elems in self.layers.items():
            lines.append(f'  <g id="{lname}">')
            for el in elems:
                lines.append(f"    {el}")
            lines.append("  </g>")
        lines.append("</svg>\n")
        return "\n".join(lines)

    def save(self, svg_path: Path | str, provenance_path: Optional[Path | str] = None) -> Path:
        out = Path(svg_path)
        write_text_lf(out, self.to_svg())
        if provenance_path:
            self.provenance.export(provenance_path)
        return out
