#!/usr/bin/env python3
"""Pure-Python publication-grade vector scientific motifs and source-bound mini-charts."""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from ga_common import (
    estimate_text_width,
    format_nice_tick,
    nice_ticks,
    slugify,
    wcag_contrast_ratio,
    wrap_text,
    xml_escape,
)


def _pick_fg(bg_hex: str) -> str:
    return "#FFFFFF" if wcag_contrast_ratio("#FFFFFF", bg_hex) >= wcag_contrast_ratio("#0F172A", bg_hex) else "#0F172A"


def _label(labels: List[str], idx: int, fallback: str) -> str:
    if idx < len(labels) and str(labels[idx]).strip():
        return str(labels[idx]).strip()
    return fallback


def _pill_label(
    cx: float,
    cy: float,
    text: str,
    font_size: float,
    font_stack: str,
    bg_hex: str,
    border_hex: str,
    fg_hex: str,
    max_w: float,
    elem_id: str,
    provenance: str,
    text_boxes: List[Dict[str, Any]],
    bold: bool = False,
) -> str:
    lines = wrap_text(text, max(font_size * 3.0, max_w - 14), font_size, max_lines=2, bold=bold)
    if not lines:
        return ""
    line_h = font_size * 1.18
    tw = max(estimate_text_width(ln, font_size, bold) for ln in lines)
    pw = min(max_w, tw + 14.0)
    ph = len(lines) * line_h + 7.0
    px = cx - pw / 2.0
    py = cy - ph / 2.0
    weight = "600" if bold else "500"

    parts = [
        f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="5" '
        f'fill="{bg_hex}" stroke="{border_hex}" stroke-width="1.1"/>'
    ]
    start_y = py + (ph - len(lines) * line_h) / 2.0 + font_size * 0.86
    parts.append(
        f'<text id="{elem_id}" x="{cx:.1f}" y="{start_y:.1f}" text-anchor="middle" '
        f'font-family="{xml_escape(font_stack)}" font-size="{font_size:.1f}" font-weight="{weight}" '
        f'fill="{fg_hex}" data-role="motif_label" data-provenance="{xml_escape(provenance)}">'
    )
    for li, ln in enumerate(lines):
        dy = "0" if li == 0 else f"{line_h:.1f}"
        parts.append(f'<tspan x="{cx:.1f}" dy="{dy}">{xml_escape(ln)}</tspan>')
    parts.append("</text>")

    text_boxes.append({
        "id": elem_id,
        "text": " ".join(lines),
        "x": round(px + 4, 1),
        "y": round(py + 2, 1),
        "w": round(max(10.0, pw - 8), 1),
        "h": round(max(10.0, ph - 4), 1),
        "font_size": round(font_size, 2),
        "fg": fg_hex,
        "bg": bg_hex,
        "role": "motif_label",
        "provenance": provenance,
    })
    return "".join(parts)


def _plain_text(
    x: float,
    y: float,
    text: str,
    font_size: float,
    font_stack: str,
    fg_hex: str,
    bg_hex: str,
    anchor: str,
    elem_id: str,
    role: str,
    provenance: str,
    text_boxes: List[Dict[str, Any]],
    bold: bool = False,
    max_w: Optional[float] = None,
) -> str:
    txt = str(text or "").strip()
    if not txt:
        return ""
    if max_w is not None:
        lines = wrap_text(txt, max_w, font_size, max_lines=1, bold=bold)
        txt = lines[0] if lines else txt
    tw = estimate_text_width(txt, font_size, bold)
    th = font_size * 1.15
    bx = x - tw / 2.0 if anchor == "middle" else (x - tw if anchor == "end" else x)
    by = y - font_size * 0.88
    weight = "700" if bold else "500"
    text_boxes.append({
        "id": elem_id,
        "text": txt,
        "x": round(bx, 1),
        "y": round(by, 1),
        "w": round(max(6.0, tw), 1),
        "h": round(th, 1),
        "font_size": round(font_size, 2),
        "fg": fg_hex,
        "bg": bg_hex,
        "role": role,
        "provenance": provenance,
    })
    return (
        f'<text id="{elem_id}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
        f'font-family="{xml_escape(font_stack)}" font-size="{font_size:.1f}" font-weight="{weight}" '
        f'fill="{fg_hex}" data-role="{role}" data-provenance="{xml_escape(provenance)}">{xml_escape(txt)}</text>'
    )


def render_motif(
    motif: Dict[str, Any],
    box: Tuple[float, float, float, float],
    palette: Dict[str, Any],
    font_stack: str,
    base_font: float,
    panel_id: str,
    panel_accent: str,
    panel_soft: str,
) -> Dict[str, Any]:
    """Render a crisp, domain-adaptable vector scientific motif inside box (x, y, w, h)."""
    x, y, w, h = box
    mtype = str(motif.get("type") or "pathway_chain").lower()
    labels = list(motif.get("labels") or [])
    caption = str(motif.get("caption") or "").strip()
    provenance = str(motif.get("provenance") or "").strip()
    edges = list(motif.get("causal_edges") or [])

    text_boxes: List[Dict[str, Any]] = []
    prov_entries: List[Dict[str, Any]] = []
    gid = f"motif_{slugify(panel_id)}_{slugify(mtype)}"
    fs = max(13.5, min(17.5, base_font * 0.94))
    cap_h = (fs * 1.42) if caption else 0.0
    vh = max(48.0, h - cap_h - 4.0)
    cx = x + w / 2.0
    cy = y + vh / 2.0

    primary = panel_accent
    soft = panel_soft
    sec = palette["series"][1]["hex"] if len(palette.get("series", [])) > 1 else "#D97706"
    ter = palette["series"][2]["hex"] if len(palette.get("series", [])) > 2 else "#0F766E"
    txt_dark = palette["text_primary"]
    txt_muted = palette["text_secondary"]
    card_bg = "#FFFFFF"
    border = palette["panel_border"]

    parts: List[str] = [
        f'<g id="{gid}" data-motif="{xml_escape(mtype)}" data-provenance="{xml_escape(provenance)}">',
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{vh:.1f}" rx="8" fill="{card_bg}" stroke="{border}" stroke-width="1"/>',
    ]

    if mtype == "comparison_split":
        gap = 10.0
        col_w = (w - 24.0 - gap) / 2.0
        lx = x + 12.0
        rx_pos = lx + col_w + gap
        # Keep card visually balanced (avoid huge empty vertical slabs on tall 4-panel cards)
        max_card_h = max(140.0, min(vh - 20.0, col_w * 2.15))
        inner_y = y + (vh - max_card_h) / 2.0
        inner_h = max_card_h
        neg = palette.get("alert_negative", "#B91C1C")
        pos = palette.get("alert_positive", "#0F766E")
        pos_bg = palette.get("accent_result_soft", "#ECFDF5")
        hdr_h = min(32.0, inner_h * 0.22)
        parts.append(
            f'<rect x="{lx:.1f}" y="{inner_y:.1f}" width="{col_w:.1f}" height="{inner_h:.1f}" rx="7" fill="#FEF2F2" stroke="{neg}" stroke-opacity="0.45" stroke-width="1.3"/>'
            f'<rect x="{lx:.1f}" y="{inner_y:.1f}" width="{col_w:.1f}" height="{hdr_h:.1f}" rx="7" fill="{neg}" fill-opacity="0.12"/>'
            f'<rect x="{rx_pos:.1f}" y="{inner_y:.1f}" width="{col_w:.1f}" height="{inner_h:.1f}" rx="7" fill="{pos_bg}" stroke="{pos}" stroke-opacity="0.55" stroke-width="1.4"/>'
            f'<rect x="{rx_pos:.1f}" y="{inner_y:.1f}" width="{col_w:.1f}" height="{hdr_h:.1f}" rx="7" fill="{pos}" fill-opacity="0.14"/>'
        )
        # Left red X emblem & Right green check emblem
        em_y = inner_y + hdr_h / 2.0
        r_em = min(10.5, hdr_h * 0.36)
        parts.append(
            f'<circle cx="{lx + col_w / 2:.1f}" cy="{em_y:.1f}" r="{r_em:.1f}" fill="{neg}"/>'
            f'<path d="M{lx + col_w / 2 - 4.2:.1f},{em_y - 4.2:.1f} L{lx + col_w / 2 + 4.2:.1f},{em_y + 4.2:.1f} '
            f'M{lx + col_w / 2 + 4.2:.1f},{em_y - 4.2:.1f} L{lx + col_w / 2 - 4.2:.1f},{em_y + 4.2:.1f}" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"/>'
            f'<circle cx="{rx_pos + col_w / 2:.1f}" cy="{em_y:.1f}" r="{r_em:.1f}" fill="{pos}"/>'
            f'<path d="M{rx_pos + col_w / 2 - 4.6:.1f},{em_y:.1f} L{rx_pos + col_w / 2 - 1.2:.1f},{em_y + 3.8:.1f} L{rx_pos + col_w / 2 + 5.2:.1f},{em_y - 3.8:.1f}" fill="none" stroke="#FFFFFF" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        # Subtle visual iconography when tall enough (spiking instability bars vs smooth stabilized curve)
        if inner_h >= 165.0:
            gy = inner_y + hdr_h + (inner_h - hdr_h) * 0.25
            gw_i = min(col_w * 0.68, 76.0)
            # Left: jagged instability / high-burden spike waveform
            gx0 = lx + (col_w - gw_i) / 2.0
            pts_bad = f"{gx0:.1f},{gy + 12:.1f} {gx0 + gw_i * 0.22:.1f},{gy - 14:.1f} {gx0 + gw_i * 0.45:.1f},{gy + 8:.1f} {gx0 + gw_i * 0.72:.1f},{gy - 18:.1f} {gx0 + gw_i:.1f},{gy - 6:.1f}"
            parts.append(
                f'<rect x="{gx0 - 6:.1f}" y="{gy - 22:.1f}" width="{gw_i + 12:.1f}" height="40" rx="5" fill="#FFFFFF" fill-opacity="0.72" stroke="{neg}" stroke-opacity="0.22"/>'
                f'<polyline points="{pts_bad}" fill="none" stroke="{neg}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
            )
            # Right: smooth stabilized attenuation curve
            gx1 = rx_pos + (col_w - gw_i) / 2.0
            parts.append(
                f'<rect x="{gx1 - 6:.1f}" y="{gy - 22:.1f}" width="{gw_i + 12:.1f}" height="40" rx="5" fill="#FFFFFF" fill-opacity="0.78" stroke="{pos}" stroke-opacity="0.28"/>'
                f'<path d="M{gx1:.1f},{gy - 12:.1f} C{gx1 + gw_i * 0.35:.1f},{gy - 10:.1f} {gx1 + gw_i * 0.55:.1f},{gy + 10:.1f} {gx1 + gw_i:.1f},{gy + 11:.1f}" fill="none" stroke="{pos}" stroke-width="2.4" stroke-linecap="round"/>'
                f'<circle cx="{gx1 + gw_i:.1f}" cy="{gy + 11:.1f}" r="3.5" fill="{pos}"/>'
            )
            pill_y = inner_y + hdr_h + (inner_h - hdr_h) * 0.62
        else:
            pill_y = inner_y + hdr_h + (inner_h - hdr_h) * 0.46

        parts.append(_pill_label(lx + col_w / 2, pill_y, _label(labels, 0, "Conventional"), fs, font_stack, "#FFFFFF", neg, txt_dark, col_w - 8, f"{gid}_l0", provenance, text_boxes, bold=True))
        parts.append(_pill_label(rx_pos + col_w / 2, pill_y, _label(labels, 1, "This Work"), fs, font_stack, "#FFFFFF", pos, txt_dark, col_w - 8, f"{gid}_l1", provenance, text_boxes, bold=True))
        if len(labels) >= 3 and inner_h >= 96:
            parts.append(_plain_text(lx + col_w / 2, inner_y + inner_h - 12, _label(labels, 2, ""), max(13.0, fs - 0.5), font_stack, neg, "#FEF2F2", "middle", f"{gid}_l2", "motif_sub", provenance, text_boxes, bold=True, max_w=col_w - 8))
        if len(labels) >= 4 and inner_h >= 96:
            parts.append(_plain_text(rx_pos + col_w / 2, inner_y + inner_h - 12, _label(labels, 3, ""), max(13.0, fs - 0.5), font_stack, pos, pos_bg, "middle", f"{gid}_l3", "motif_sub", provenance, text_boxes, bold=True, max_w=col_w - 8))

    elif mtype == "catalyst_surface":
        # Crystalline support slab with oxygen vacancy (Ov) + single-atom active site + clean reaction arc
        slab_y = y + vh * 0.58
        slab_h = vh * 0.36
        parts.append(
            f'<rect x="{x + 14:.1f}" y="{slab_y:.1f}" width="{w - 28:.1f}" height="{slab_h:.1f}" rx="6" fill="{soft}" stroke="{primary}" stroke-width="1.3"/>'
        )
        cols = max(5, min(9, int((w - 48) / 36)))
        step_x = (w - 64) / max(1, cols - 1)
        atom_r = min(7.2, slab_h * 0.17)
        mid_col = cols // 2
        for ci in range(cols):
            ax = x + 32 + ci * step_x
            if ci == mid_col + 1:
                parts.append(f'<circle cx="{ax:.1f}" cy="{slab_y + slab_h * 0.27:.1f}" r="{atom_r:.1f}" fill="#FFFFFF" stroke="{sec}" stroke-width="1.6" stroke-dasharray="3,2"/>')
            else:
                parts.append(f'<circle cx="{ax:.1f}" cy="{slab_y + slab_h * 0.27:.1f}" r="{atom_r:.1f}" fill="{primary}" fill-opacity="0.76" stroke="#FFFFFF" stroke-width="1"/>')
            parts.append(f'<circle cx="{ax:.1f}" cy="{slab_y + slab_h * 0.56:.1f}" r="{atom_r * 0.80:.1f}" fill="{primary}" fill-opacity="0.38"/>')

        # Active single atom sitting on surface
        act_x = x + 32 + mid_col * step_x
        act_y = slab_y - atom_r * 1.15
        parts.append(f'<circle cx="{act_x:.1f}" cy="{act_y:.1f}" r="{atom_r * 1.5:.1f}" fill="{sec}" stroke="#FFFFFF" stroke-width="1.8"/>')

        # Incoming substrate -> active site -> outgoing product smooth arcs arching clear of center badge
        left_x = x + w * 0.20
        right_x = x + w * 0.80
        top_y = y + vh * 0.20
        parts.append(
            f'<path d="M{left_x + 24:.1f},{top_y + 15:.1f} Q{left_x + 48:.1f},{act_y - 4:.1f} {act_x - 14:.1f},{act_y:.1f}" fill="none" stroke="{primary}" stroke-width="2.1" marker-end="url(#arrow-primary)"/>'
            f'<path d="M{act_x + 14:.1f},{act_y:.1f} Q{right_x - 48:.1f},{act_y - 4:.1f} {right_x - 24:.1f},{top_y + 15:.1f}" fill="none" stroke="{ter}" stroke-width="2.1" marker-end="url(#arrow-result)"/>'
        )
        parts.append(_pill_label(left_x, top_y, _label(labels, 0, "Reactant"), fs, font_stack, "#FFFFFF", primary, txt_dark, w * 0.34, f"{gid}_l0", provenance, text_boxes, bold=True))
        parts.append(_pill_label(act_x, y + vh * 0.20, _label(labels, 1, "Active Site"), max(13.0, fs - 0.5), font_stack, "#FEF3C7", sec, txt_dark, w * 0.30, f"{gid}_l1", provenance, text_boxes, bold=True))
        parts.append(f'<line x1="{act_x:.1f}" y1="{y + vh * 0.20 + 13:.1f}" x2="{act_x:.1f}" y2="{act_y - atom_r * 1.65:.1f}" stroke="{sec}" stroke-width="1.3" stroke-dasharray="3,2"/>')
        parts.append(_pill_label(right_x, top_y, _label(labels, 3, "Product"), fs, font_stack, "#CCFBF1", ter, txt_dark, w * 0.34, f"{gid}_l3", provenance, text_boxes, bold=True))
        # Clean bottom label strip inside slab (clear of atoms)
        parts.append(_plain_text(cx, slab_y + slab_h - 6.0, _label(labels, 2, "Support Interface"), max(13.0, fs - 0.5), font_stack, txt_dark, soft, "middle", f"{gid}_l2", "motif_sub", provenance, text_boxes, bold=True, max_w=w - 36))

    elif mtype == "bio_signaling_cascade":
        # BioRender-grade biological signaling diagram: full-width bilayer + receptor dimer -> kinase (P) -> causal arrow/T-bar -> framed nucleus
        five_tier = (vh >= 230.0 and len(labels) >= 5)
        mem_y = y + vh * (0.23 if five_tier else 0.28)
        bilayer_h = min(22.0, max(13.0, vh * 0.085))
        nuc_top = y + vh * (0.76 if five_tier else 0.72)

        # Compartment tints: cytoplasm + cleanly framed sculpted nuclear dome (zero bottom clipping!)
        parts.append(
            f'<rect x="{x + 2:.1f}" y="{mem_y:.1f}" width="{w - 4:.1f}" height="{max(10.0, y + vh - mem_y - 2):.1f}" rx="6" fill="#F8FAFC"/>'
            f'<path d="M{x + 8:.1f},{y + vh - 6:.1f} Q{cx:.1f},{nuc_top - 16:.1f} {x + w - 8:.1f},{y + vh - 6:.1f} Z" fill="#EDE9FE" fill-opacity="0.76" stroke="#6D28D9" stroke-width="1.6" stroke-dasharray="6,3"/>'
            f'<path d="M{x + 14:.1f},{y + vh - 6:.1f} Q{cx:.1f},{nuc_top - 10:.1f} {x + w - 14:.1f},{y + vh - 6:.1f}" fill="none" stroke="#6D28D9" stroke-opacity="0.45" stroke-width="1.1"/>'
        )
        # Subtle compartment zone micro-tags for biological clarity
        if w >= 240.0 and vh >= 210.0:
            parts.append(
                f'<text x="{x + 10:.1f}" y="{mem_y + bilayer_h * 0.9 + 15:.1f}" font-family="{xml_escape(font_stack)}" font-size="11.5" font-weight="600" fill="#64748B" data-role="conditions">Cytoplasm</text>'
                f'<text x="{x + 14:.1f}" y="{y + vh - 12:.1f}" font-family="{xml_escape(font_stack)}" font-size="11.5" font-weight="700" fill="#6D28D9" data-role="conditions">Nucleus</text>'
            )
        # Well-proportioned double-membrane mitochondrion with cristae in lower-left cytoplasm
        if w >= 250.0 and vh >= 180.0:
            mrx = min(32.0, w * 0.11)
            mry = min(17.0, vh * 0.048)
            mx, my = x + mrx + 14.0, mem_y + (nuc_top - mem_y) * 0.56
            parts.append(
                f'<ellipse cx="{mx:.1f}" cy="{my:.1f}" rx="{mrx:.1f}" ry="{mry:.1f}" transform="rotate(-14 {mx:.1f} {my:.1f})" fill="#FFEDD5" stroke="#EA580C" stroke-width="1.5"/>'
                f'<ellipse cx="{mx:.1f}" cy="{my:.1f}" rx="{mrx * 0.82:.1f}" ry="{mry * 0.70:.1f}" transform="rotate(-14 {mx:.1f} {my:.1f})" fill="#FED7AA" fill-opacity="0.5" stroke="#C2410C" stroke-width="1.0"/>'
                f'<path d="M{mx - mrx * 0.60:.1f},{my + 2:.1f} Q{mx - mrx * 0.28:.1f},{my - mry * 0.50:.1f} {mx:.1f},{my + 1:.1f} T{mx + mrx * 0.60:.1f},{my - 2:.1f}" fill="none" stroke="#C2410C" stroke-width="1.35"/>'
            )

        # Full-width phospholipid bilayer spanning edge-to-edge inside card
        parts.append(f'<rect x="{x + 4:.1f}" y="{mem_y - bilayer_h / 2:.1f}" width="{w - 8:.1f}" height="{bilayer_h:.1f}" rx="3" fill="{soft}" fill-opacity="0.82"/>')
        n_lip = max(12, int((w - 14) / 12.5))
        dx_l = (w - 16) / max(1, n_lip - 1)
        for i in range(n_lip):
            lx = x + 8 + i * dx_l
            if abs(lx - cx) < 22:
                continue
            parts.append(
                f'<circle cx="{lx:.1f}" cy="{mem_y - bilayer_h / 2:.1f}" r="3.7" fill="{primary}" fill-opacity="0.85"/>'
                f'<circle cx="{lx:.1f}" cy="{mem_y + bilayer_h / 2:.1f}" r="3.7" fill="{primary}" fill-opacity="0.85"/>'
                f'<line x1="{lx - 1.3:.1f}" y1="{mem_y - bilayer_h / 2 + 3.5:.1f}" x2="{lx - 1.3:.1f}" y2="{mem_y + bilayer_h / 2 - 3.5:.1f}" stroke="{primary}" stroke-width="1.0" stroke-opacity="0.55"/>'
                f'<line x1="{lx + 1.3:.1f}" y1="{mem_y - bilayer_h / 2 + 3.5:.1f}" x2="{lx + 1.3:.1f}" y2="{mem_y + bilayer_h / 2 - 3.5:.1f}" stroke="{primary}" stroke-width="1.0" stroke-opacity="0.55"/>'
            )

        # Sculpted transmembrane receptor dimer + docked extracellular ligand sphere
        parts.append(
            f'<rect x="{cx - 17:.1f}" y="{mem_y - bilayer_h * 0.95:.1f}" width="13" height="{bilayer_h * 1.9:.1f}" rx="6.5" fill="{sec}" stroke="#FFFFFF" stroke-width="1.2"/>'
            f'<rect x="{cx + 4:.1f}" y="{mem_y - bilayer_h * 0.95:.1f}" width="13" height="{bilayer_h * 1.9:.1f}" rx="6.5" fill="{sec}" stroke="#FFFFFF" stroke-width="1.2"/>'
            f'<circle cx="{cx:.1f}" cy="{mem_y - bilayer_h * 1.05:.1f}" r="5.8" fill="{primary}" stroke="#FFFFFF" stroke-width="1.3"/>'
        )

        pill_fs = max(12.5, min(14.5, fs * 0.92))
        lig_y = y + max(16.0, (mem_y - bilayer_h - y) * 0.44)
        parts.append(
            f'<line x1="{cx:.1f}" y1="{lig_y + 15.0:.1f}" x2="{cx:.1f}" y2="{mem_y - bilayer_h * 1.45:.1f}" stroke="{primary}" stroke-width="1.8" marker-end="url(#arrow-primary)"/>'
        )
        parts.append(_pill_label(cx, lig_y, _label(labels, 0, "Extracellular Ligand"), pill_fs, font_stack, "#FFFFFF", primary, txt_dark, w * 0.66, f"{gid}_lig", provenance, text_boxes, bold=True))
        if w >= 220.0:
            parts.append(_pill_label(x + w * 0.80, mem_y, _label(labels, 1, "Receptor"), max(12.0, pill_fs - 0.5), font_stack, "#FEF3C7", sec, txt_dark, w * 0.34, f"{gid}_rec", provenance, text_boxes, bold=True))

        def _edge_spec(e_idx: int, default_rel: str) -> Tuple[str, str, str]:
            rel = default_rel
            if e_idx < len(edges) and isinstance(edges[e_idx], dict):
                rel = str(edges[e_idx].get("relation") or default_rel).lower()
            if rel == "inhibit":
                return (palette.get("alert_negative", "#B91C1C"), "", "url(#inhibit-tbar)")
            if rel in ("indirect", "translocate"):
                return ("#6D28D9", ' stroke-dasharray="4,2"', "url(#arrow-primary)")
            if rel == "convert":
                return (ter, "", "url(#arrow-result)")
            return (palette["arrow_color"], "", "url(#arrow-primary)")

        def _phospho_badge(bx: float, by: float) -> str:
            return (
                f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="9.5" fill="#F59E0B" stroke="#FFFFFF" stroke-width="1.4"/>'
                f'<text x="{bx:.1f}" y="{by + 4.2:.1f}" text-anchor="middle" font-family="{xml_escape(font_stack)}" '
                f'font-size="12.5" font-weight="800" fill="#FFFFFF" data-role="chart_val">P</text>'
            )

        if five_tier:
            y1 = y + vh * 0.45
            y2 = y + vh * 0.64
            y3 = y + vh * 0.90
            c0, d0, m0 = _edge_spec(0, "activate")
            c1, d1, m1 = _edge_spec(1, "inhibit")
            c2, d2, m2 = _edge_spec(2, "indirect")
            parts.append(
                f'<line x1="{cx:.1f}" y1="{mem_y + bilayer_h * 0.98:.1f}" x2="{cx:.1f}" y2="{y1 - 16:.1f}" stroke="{c0}" stroke-width="2.2"{d0} marker-end="{m0}"/>'
                f'<line x1="{cx:.1f}" y1="{y1 + 16:.1f}" x2="{cx:.1f}" y2="{y2 - 16:.1f}" stroke="{c1}" stroke-width="2.2"{d1} marker-end="{m1}"/>'
                f'<line x1="{cx:.1f}" y1="{y2 + 16:.1f}" x2="{cx:.1f}" y2="{y3 - 17:.1f}" stroke="{c2}" stroke-width="2.1"{d2} marker-end="{m2}"/>'
            )
            lbl1 = _label(labels, 2, "Kinase Cascade")
            parts.append(_pill_label(cx, y1, lbl1, pill_fs, font_stack, "#FFFFFF", primary, txt_dark, w * 0.60, f"{gid}_k1", provenance, text_boxes, bold=True))
            # Golden (P) phosphorylation badge perched at top-right of kinase pill
            p1_w = min(w * 0.60, estimate_text_width(lbl1, pill_fs, True) + 14.0)
            parts.append(_phospho_badge(cx + p1_w / 2.0 + 2.0, y1 - 11.0))
            parts.append(_pill_label(cx, y2, _label(labels, 3, "Effector / TF"), pill_fs, font_stack, "#CCFBF1", ter, txt_dark, w * 0.60, f"{gid}_k2", provenance, text_boxes, bold=True))
            parts.append(_pill_label(cx, y3, _label(labels, 4, "Nuclear Target Gene"), pill_fs, font_stack, "#FFFFFF", "#6D28D9", txt_dark, w * 0.66, f"{gid}_nuc", provenance, text_boxes, bold=True))
        else:
            y1 = y + vh * 0.54
            y2 = y + vh * 0.85
            c0, d0, m0 = _edge_spec(0, "activate")
            c1, d1, m1 = _edge_spec(1 if len(edges) > 1 else 0, "indirect" if len(edges) == 0 else "inhibit")
            if len(edges) == 1:
                # Single explicit edge applies to kinase -> nuclear readout
                c0, d0, m0 = (palette["arrow_color"], "", "url(#arrow-primary)")
                c1, d1, m1 = _edge_spec(0, "inhibit")
            parts.append(
                f'<line x1="{cx:.1f}" y1="{mem_y + bilayer_h * 0.98:.1f}" x2="{cx:.1f}" y2="{y1 - 16:.1f}" stroke="{c0}" stroke-width="2.2"{d0} marker-end="{m0}"/>'
                f'<line x1="{cx:.1f}" y1="{y1 + 16:.1f}" x2="{cx:.1f}" y2="{y2 - 16:.1f}" stroke="{c1}" stroke-width="2.2"{d1} marker-end="{m1}"/>'
            )
            lbl1 = _label(labels, 2, "Phospho-Kinase")
            parts.append(_pill_label(cx, y1, lbl1, pill_fs, font_stack, "#FFFFFF", primary, txt_dark, w * 0.62, f"{gid}_k1", provenance, text_boxes, bold=True))
            p1_w = min(w * 0.62, estimate_text_width(lbl1, pill_fs, True) + 14.0)
            parts.append(_phospho_badge(cx + p1_w / 2.0 + 2.0, y1 - 11.0))
            parts.append(_pill_label(cx, y2, _label(labels, 3, "Nuclear Transcription"), pill_fs, font_stack, "#FFFFFF", "#6D28D9", txt_dark, w * 0.68, f"{gid}_nuc", provenance, text_boxes, bold=True))

    elif mtype == "cell_membrane":
        # Lipid bilayer band + embedded transmembrane receptor channel + signaling flow
        band_y = y + vh * 0.48
        bilayer_h = min(28.0, vh * 0.22)
        parts.append(
            f'<rect x="{x + 2:.1f}" y="{band_y:.1f}" width="{w - 4:.1f}" height="{max(8.0, y + vh - band_y - 2):.1f}" rx="5" fill="#F8FAFC"/>'
            f'<rect x="{x + 12:.1f}" y="{band_y - bilayer_h / 2:.1f}" width="{w - 24:.1f}" height="{bilayer_h:.1f}" rx="4" fill="{soft}" fill-opacity="0.75"/>'
        )
        n_lip = max(10, int((w - 36) / 14))
        dx = (w - 36) / max(1, n_lip - 1)
        for i in range(n_lip):
            lx = x + 18 + i * dx
            if abs(lx - cx) < 22:
                continue
            parts.append(
                f'<circle cx="{lx:.1f}" cy="{band_y - bilayer_h / 2:.1f}" r="4.2" fill="{primary}" fill-opacity="0.8"/>'
                f'<circle cx="{lx:.1f}" cy="{band_y + bilayer_h / 2:.1f}" r="4.2" fill="{primary}" fill-opacity="0.8"/>'
                f'<line x1="{lx - 1.5:.1f}" y1="{band_y - bilayer_h / 2 + 4:.1f}" x2="{lx - 1.5:.1f}" y2="{band_y + bilayer_h / 2 - 4:.1f}" stroke="{primary}" stroke-width="1" stroke-opacity="0.55"/>'
                f'<line x1="{lx + 1.5:.1f}" y1="{band_y - bilayer_h / 2 + 4:.1f}" x2="{lx + 1.5:.1f}" y2="{band_y + bilayer_h / 2 - 4:.1f}" stroke="{primary}" stroke-width="1" stroke-opacity="0.55"/>'
            )
        # Transmembrane receptor channel (2 lobes)
        parts.append(
            f'<rect x="{cx - 18:.1f}" y="{band_y - bilayer_h * 0.85:.1f}" width="14" height="{bilayer_h * 1.7:.1f}" rx="7" fill="{sec}" stroke="#FFFFFF" stroke-width="1.3"/>'
            f'<rect x="{cx + 4:.1f}" y="{band_y - bilayer_h * 0.85:.1f}" width="14" height="{bilayer_h * 1.7:.1f}" rx="7" fill="{sec}" stroke="#FFFFFF" stroke-width="1.3"/>'
        )
        # Flow arrows extracellular -> receptor -> intracellular
        parts.append(
            f'<line x1="{cx:.1f}" y1="{y + vh * 0.24:.1f}" x2="{cx:.1f}" y2="{band_y - bilayer_h * 0.9:.1f}" stroke="{primary}" stroke-width="2.2" marker-end="url(#arrow-primary)"/>'
            f'<line x1="{cx:.1f}" y1="{band_y + bilayer_h * 0.9:.1f}" x2="{cx:.1f}" y2="{y + vh * 0.74:.1f}" stroke="{ter}" stroke-width="2.2" marker-end="url(#arrow-result)"/>'
        )
        parts.append(_pill_label(cx, y + vh * 0.16, _label(labels, 0, "Extracellular Ligand"), fs, font_stack, "#FFFFFF", primary, txt_dark, w * 0.72, f"{gid}_l0", provenance, text_boxes, bold=True))
        parts.append(_pill_label(x + w * 0.79, band_y, _label(labels, 1, "Receptor"), max(12.0, fs - 0.5), font_stack, "#FEF3C7", sec, txt_dark, w * 0.34, f"{gid}_l1", provenance, text_boxes, bold=True))
        parts.append(_pill_label(cx, y + vh * 0.84, _label(labels, 2, "Intracellular Cascade"), fs, font_stack, "#CCFBF1", ter, txt_dark, w * 0.78, f"{gid}_l2", provenance, text_boxes, bold=True))

    elif mtype in ("cell_organelle", "vesicle_liposome", "nanoparticle_core_shell"):
        tall_narrow = (vh > w * 1.15)
        if tall_narrow:
            rad = min(w * 0.36, vh * 0.21, 76.0)
            scx = cx
            scy = y + vh * 0.33
        else:
            rad = min(w * 0.28, vh * 0.36, 62.0)
            scx = x + w * 0.34
            scy = cy
        # Outer shell / membrane
        parts.append(
            f'<circle cx="{scx:.1f}" cy="{scy:.1f}" r="{rad:.1f}" fill="{soft}" stroke="{primary}" stroke-width="2.4"/>'
            f'<circle cx="{scx:.1f}" cy="{scy:.1f}" r="{rad * 0.72:.1f}" fill="{primary}" fill-opacity="0.16" stroke="{primary}" stroke-width="1.3" stroke-dasharray="4,2"/>'
        )
        if mtype == "cell_organelle":
            # Sculpted nucleus (with nucleolus + chromatin wave) + mitochondrion (with cristae)
            parts.append(
                f'<circle cx="{scx - rad * 0.14:.1f}" cy="{scy - rad * 0.08:.1f}" r="{rad * 0.38:.1f}" fill="{primary}" fill-opacity="0.68" stroke="#FFFFFF" stroke-width="1.6"/>'
                f'<circle cx="{scx - rad * 0.22:.1f}" cy="{scy - rad * 0.12:.1f}" r="{rad * 0.12:.1f}" fill="#FFFFFF" fill-opacity="0.58"/>'
                f'<ellipse cx="{scx + rad * 0.32:.1f}" cy="{scy + rad * 0.28:.1f}" rx="{rad * 0.27:.1f}" ry="{rad * 0.15:.1f}" fill="{sec}" stroke="#FFFFFF" stroke-width="1.3"/>'
                f'<path d="M{scx + rad * 0.14:.1f},{scy + rad * 0.28:.1f} Q{scx + rad * 0.23:.1f},{scy + rad * 0.18:.1f} {scx + rad * 0.32:.1f},{scy + rad * 0.28:.1f} T{scx + rad * 0.49:.1f},{scy + rad * 0.28:.1f}" fill="none" stroke="#FFFFFF" stroke-width="1.2"/>'
            )
        else:
            for ang in range(0, 360, 45):
                ar = math.radians(ang)
                x1 = scx + math.cos(ar) * rad
                y1 = scy + math.sin(ar) * rad
                x2 = scx + math.cos(ar) * (rad + 10)
                y2 = scy + math.sin(ar) * (rad + 10)
                parts.append(
                    f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{sec}" stroke-width="1.6"/>'
                    f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="3.4" fill="{sec}"/>'
                )
            for dx_c, dy_c in [(-0.22, -0.18), (0.20, -0.15), (0.0, 0.22), (-0.18, 0.16), (0.22, 0.18)]:
                parts.append(f'<circle cx="{scx + dx_c * rad:.1f}" cy="{scy + dy_c * rad:.1f}" r="{max(3.8, rad * 0.11):.1f}" fill="{ter}"/>')

        defaults = ["Surface Shell", "Core Payload", "Target Response"] if mtype != "cell_organelle" else ["Membrane", "Nucleus", "Organelle"]
        colors_c = [sec, primary, ter]
        n_lbl = min(3, max(2, len(labels)))
        if tall_narrow:
            # Stacked crisp feature pills below centered cell (zero floating empty void!)
            stack_top = scy + rad + 26.0
            stack_step = min(44.0, (y + vh - stack_top - 12.0) / max(1, n_lbl))
            for idx_c in range(n_lbl):
                py_i = stack_top + idx_c * stack_step + stack_step * 0.42
                parts.append(_pill_label(cx, py_i, _label(labels, idx_c, defaults[idx_c]), max(13.0, fs - 0.5), font_stack, "#FFFFFF", colors_c[idx_c], txt_dark, w - 24.0, f"{gid}_l{idx_c}", provenance, text_boxes, bold=(idx_c == 0)))
        else:
            rx_lbl = x + w * 0.74
            callout_ys = [y + vh * 0.24, y + vh * 0.52, y + vh * 0.80]
            anchor_y_offsets = [-rad * 0.62, 0.0, rad * 0.62]
            for idx_c in range(n_lbl):
                cy_i = callout_ys[idx_c]
                ay_start = scy + anchor_y_offsets[idx_c]
                ax_start = scx + math.sqrt(max(1.0, rad * rad - anchor_y_offsets[idx_c] ** 2))
                parts.append(
                    f'<line x1="{ax_start:.1f}" y1="{ay_start:.1f}" x2="{rx_lbl - w * 0.20:.1f}" y2="{cy_i:.1f}" stroke="{colors_c[idx_c]}" stroke-width="1.4" stroke-dasharray="3,2"/>'
                )
                parts.append(_pill_label(rx_lbl, cy_i, _label(labels, idx_c, defaults[idx_c]), max(12.5, fs - 0.5), font_stack, "#FFFFFF", colors_c[idx_c], txt_dark, w * 0.44, f"{gid}_l{idx_c}", provenance, text_boxes, bold=(idx_c == 0)))

    elif mtype in ("neural_layers", "encoder_decoder"):
        # Clean layered computational/AI architecture
        col_xs = [x + w * 0.16, x + w * 0.42, x + w * 0.65, x + w * 0.86]
        counts = [4, 5, 3, 2] if mtype == "neural_layers" else [5, 3, 2, 4]
        col_colors = [primary, sec, ter, primary]
        node_pos: List[List[Tuple[float, float]]] = []
        top_pad = y + 18.0
        bot_pad = y + vh - 34.0
        span_y = max(36.0, bot_pad - top_pad)
        r_n = min(7.5, span_y / 11.0)
        for ci, (nx, cnt) in enumerate(zip(col_xs, counts)):
            pts = []
            for ni in range(cnt):
                ny = top_pad + (ni + 0.5) * span_y / cnt
                pts.append((nx, ny))
            node_pos.append(pts)
        # Edges first
        for ci in range(len(node_pos) - 1):
            for x1, y1 in node_pos[ci]:
                for x2, y2 in node_pos[ci + 1]:
                    parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{border}" stroke-width="1.0" stroke-opacity="0.85"/>')
        # Nodes on top
        for ci, pts in enumerate(node_pos):
            for nx, ny in pts:
                parts.append(f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="{r_n:.1f}" fill="{col_colors[ci]}" stroke="#FFFFFF" stroke-width="1.3"/>')
        defaults = ["Input", "Encoder", "Latent", "Output"]
        lbl_y = y + vh - 12.0
        for ci, nx in enumerate(col_xs):
            parts.append(_plain_text(nx, lbl_y, _label(labels, ci, defaults[ci]), max(12.0, fs - 0.5), font_stack, txt_dark, card_bg, "middle", f"{gid}_l{ci}", "motif_label", provenance, text_boxes, bold=True, max_w=w * 0.23))

    elif mtype == "electrode_cell":
        # Anode | Separator/Electrolyte | Cathode stack
        ew = (w - 36.0) / 3.0
        ey = y + 14.0
        eh = vh - 38.0
        ex1 = x + 12.0
        ex2 = ex1 + ew + 6.0
        ex3 = ex2 + ew + 6.0
        parts.append(
            f'<rect x="{ex1:.1f}" y="{ey:.1f}" width="{ew:.1f}" height="{eh:.1f}" rx="5" fill="{soft}" stroke="{primary}" stroke-width="1.5"/>'
            f'<rect x="{ex2:.1f}" y="{ey:.1f}" width="{ew:.1f}" height="{eh:.1f}" rx="5" fill="#F8FAFC" stroke="{border}" stroke-width="1.2" stroke-dasharray="4,3"/>'
            f'<rect x="{ex3:.1f}" y="{ey:.1f}" width="{ew:.1f}" height="{eh:.1f}" rx="5" fill="#FEF3C7" stroke="{sec}" stroke-width="1.5"/>'
        )
        # Ion migration arrows
        for frac in (0.35, 0.65):
            ay = ey + eh * frac
            parts.append(
                f'<line x1="{ex1 + ew * 0.65:.1f}" y1="{ay:.1f}" x2="{ex3 + ew * 0.35:.1f}" y2="{ay:.1f}" stroke="{ter}" stroke-width="2" marker-end="url(#arrow-result)"/>'
                f'<circle cx="{ex2 + ew / 2:.1f}" cy="{ay:.1f}" r="5.5" fill="{ter}" stroke="#FFFFFF" stroke-width="1.2"/>'
            )
        defaults = ["Anode", "Electrolyte", "Cathode"]
        for idx_e, ex_c in enumerate([ex1 + ew / 2, ex2 + ew / 2, ex3 + ew / 2]):
            parts.append(_plain_text(ex_c, y + vh - 8, _label(labels, idx_e, defaults[idx_e]), max(12.0, fs - 0.5), font_stack, txt_dark, card_bg, "middle", f"{gid}_l{idx_e}", "motif_label", provenance, text_boxes, bold=True, max_w=ew + 4))

    elif mtype in ("dna_rna_helix", "protein_complex", "antibody_y", "benzene_molecule", "crystal_lattice", "microfluidic_chip", "sensor_probe", "spectrometer_beam", "database_cohort"):
        # Clean schematic graphic on left/top + crisp labeled entity nodes
        gx = x + w * 0.28
        if mtype == "dna_rna_helix":
            n_pts = 14
            left_p, right_p = [], []
            amp = min(24.0, w * 0.12)
            hy0, hy1 = y + 14.0, y + vh - 14.0
            for i in range(n_pts + 1):
                t = i / n_pts
                py_i = hy0 + t * (hy1 - hy0)
                ang = t * math.pi * 2.2
                x1 = gx + math.sin(ang) * amp
                x2 = gx - math.sin(ang) * amp
                left_p.append(f"{x1:.1f},{py_i:.1f}")
                right_p.append(f"{x2:.1f},{py_i:.1f}")
                if i % 2 == 1 and i < n_pts:
                    parts.append(f'<line x1="{x1:.1f}" y1="{py_i:.1f}" x2="{x2:.1f}" y2="{py_i:.1f}" stroke="{border}" stroke-width="2"/>')
            parts.append(f'<polyline points="{" ".join(left_p)}" fill="none" stroke="{primary}" stroke-width="2.8" stroke-linecap="round"/>')
            parts.append(f'<polyline points="{" ".join(right_p)}" fill="none" stroke="{sec}" stroke-width="2.8" stroke-linecap="round"/>')
        elif mtype == "antibody_y":
            parts.append(
                f'<path d="M{gx:.1f},{cy + 28:.1f} L{gx:.1f},{cy:.1f} L{gx - 22:.1f},{cy - 24:.1f} M{gx:.1f},{cy:.1f} L{gx + 22:.1f},{cy - 24:.1f}" fill="none" stroke="{primary}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<circle cx="{gx - 26:.1f}" cy="{cy - 28:.1f}" r="8" fill="{sec}" stroke="#FFFFFF" stroke-width="1.5"/>'
                f'<circle cx="{gx + 26:.1f}" cy="{cy - 28:.1f}" r="8" fill="{sec}" stroke="#FFFFFF" stroke-width="1.5"/>'
            )
        elif mtype == "benzene_molecule":
            rad = min(28.0, vh * 0.30)
            pts = [f"{gx + rad * math.cos(math.radians(60 * k - 30)):.1f},{cy + rad * math.sin(math.radians(60 * k - 30)):.1f}" for k in range(6)]
            parts.append(
                f'<polygon points="{" ".join(pts)}" fill="{soft}" stroke="{primary}" stroke-width="2.4"/>'
                f'<circle cx="{gx:.1f}" cy="{cy:.1f}" r="{rad * 0.52:.1f}" fill="none" stroke="{primary}" stroke-width="1.6" stroke-dasharray="4,2"/>'
                f'<line x1="{gx + rad * 0.86:.1f}" y1="{cy - rad * 0.5:.1f}" x2="{gx + rad * 1.45:.1f}" y2="{cy - rad * 0.85:.1f}" stroke="{sec}" stroke-width="2.2"/>'
                f'<circle cx="{gx + rad * 1.52:.1f}" cy="{cy - rad * 0.90:.1f}" r="6.5" fill="{sec}"/>'
            )
        elif mtype == "crystal_lattice":
            step = min(22.0, (vh - 30) / 3.0)
            for ri in range(3):
                for ci in range(3):
                    nx = gx - step + ci * step
                    ny = cy - step + ri * step
                    if ci < 2:
                        parts.append(f'<line x1="{nx:.1f}" y1="{ny:.1f}" x2="{nx + step:.1f}" y2="{ny:.1f}" stroke="{border}" stroke-width="1.6"/>')
                    if ri < 2:
                        parts.append(f'<line x1="{nx:.1f}" y1="{ny:.1f}" x2="{nx:.1f}" y2="{ny + step:.1f}" stroke="{border}" stroke-width="1.6"/>')
            for ri in range(3):
                for ci in range(3):
                    nx = gx - step + ci * step
                    ny = cy - step + ri * step
                    col_n = sec if (ri == 1 and ci == 1) else primary
                    parts.append(f'<circle cx="{nx:.1f}" cy="{ny:.1f}" r="{7.5 if (ri == 1 and ci == 1) else 5.5:.1f}" fill="{col_n}" stroke="#FFFFFF" stroke-width="1.2"/>')
        elif mtype == "protein_complex":
            parts.append(
                f'<ellipse cx="{gx - 12:.1f}" cy="{cy - 8:.1f}" rx="22" ry="18" fill="{primary}" fill-opacity="0.78" stroke="#FFFFFF" stroke-width="1.5"/>'
                f'<ellipse cx="{gx + 14:.1f}" cy="{cy + 10:.1f}" rx="20" ry="16" fill="{ter}" fill-opacity="0.78" stroke="#FFFFFF" stroke-width="1.5"/>'
                f'<circle cx="{gx + 4:.1f}" cy="{cy - 8:.1f}" r="8" fill="{sec}" stroke="#FFFFFF" stroke-width="1.6"/>'
            )
        elif mtype == "microfluidic_chip":
            cw, ch = min(84.0, w * 0.36), min(56.0, vh * 0.62)
            parts.append(
                f'<rect x="{gx - cw / 2:.1f}" y="{cy - ch / 2:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="6" fill="{soft}" stroke="{primary}" stroke-width="1.8"/>'
                f'<path d="M{gx - cw * 0.38:.1f},{cy - ch * 0.25:.1f} L{gx - cw * 0.08:.1f},{cy:.1f} L{gx + cw * 0.36:.1f},{cy:.1f} '
                f'M{gx - cw * 0.38:.1f},{cy + ch * 0.25:.1f} L{gx - cw * 0.08:.1f},{cy:.1f}" fill="none" stroke="{primary}" stroke-width="3.2" stroke-linecap="round"/>'
                f'<circle cx="{gx + cw * 0.14:.1f}" cy="{cy:.1f}" r="6.5" fill="{sec}"/>'
            )
        elif mtype in ("sensor_probe", "spectrometer_beam"):
            parts.append(
                f'<rect x="{gx - 34:.1f}" y="{cy + 10:.1f}" width="68" height="16" rx="4" fill="{primary}"/>'
                f'<rect x="{gx - 28:.1f}" y="{cy + 2:.1f}" width="56" height="8" rx="2" fill="{sec}"/>'
                f'<path d="M{gx - 24:.1f},{cy - 20:.1f} Q{gx - 12:.1f},{cy - 34:.1f} {gx:.1f},{cy - 20:.1f} T{gx + 24:.1f},{cy - 20:.1f}" fill="none" stroke="{ter}" stroke-width="2.4"/>'
                f'<line x1="{gx:.1f}" y1="{cy - 14:.1f}" x2="{gx:.1f}" y2="{cy - 1:.1f}" stroke="{ter}" stroke-width="2" marker-end="url(#arrow-result)"/>'
            )
        else:  # database_cohort
            for di in range(3):
                dy = cy - 20 + di * 16
                parts.append(
                    f'<ellipse cx="{gx:.1f}" cy="{dy:.1f}" rx="28" ry="8" fill="{soft if di > 0 else primary}" fill-opacity="{0.9 if di == 0 else 0.75}" stroke="{primary}" stroke-width="1.4"/>'
                )

        # Callout badges on right half
        rx_lbl = x + w * 0.72
        n_lbls = max(2, min(3, len(labels) if labels else 2))
        defaults = ["Entity", "Mechanism", "Output"]
        colors_c = [primary, sec, ter]
        for idx_c in range(n_lbls):
            cy_i = y + vh * ((idx_c + 0.5) / n_lbls)
            parts.append(_pill_label(rx_lbl, cy_i, _label(labels, idx_c, defaults[idx_c]), max(12.0, fs - 0.5), font_stack, "#FFFFFF", colors_c[idx_c % 3], txt_dark, w * 0.46, f"{gid}_l{idx_c}", provenance, text_boxes, bold=(idx_c == 0)))

    else:
        # Default crisp horizontal/vertical causal pathway_chain (supports activate -> and inhibit -|)
        node_labels = labels[:4] if labels else ["Input", "Process", "Target"]
        n_nodes = len(node_labels)
        if w >= h * 1.35 and n_nodes <= 4:
            # Horizontal chain
            gap_arrow = 22.0
            nw = (w - 24.0 - gap_arrow * (n_nodes - 1)) / n_nodes
            for ni, nlbl in enumerate(node_labels):
                nx = x + 12.0 + ni * (nw + gap_arrow) + nw / 2.0
                col = [primary, sec, ter, primary][ni % 4]
                bg_c = soft if ni == 1 else "#FFFFFF"
                parts.append(_pill_label(nx, cy, nlbl, fs, font_stack, bg_c, col, txt_dark, nw, f"{gid}_n{ni}", provenance, text_boxes, bold=(ni == 1 or ni == n_nodes - 1)))
                if ni < n_nodes - 1:
                    rel = "activate"
                    if ni < len(edges) and isinstance(edges[ni], dict):
                        rel = str(edges[ni].get("relation") or "activate").lower()
                    ax1 = nx + nw / 2.0 + 2.0
                    ax2 = ax1 + gap_arrow - 4.0
                    dash = ' stroke-dasharray="4,2"' if rel == "indirect" else ""
                    marker = "url(#inhibit-tbar)" if rel == "inhibit" else "url(#arrow-primary)"
                    parts.append(f'<line x1="{ax1:.1f}" y1="{cy:.1f}" x2="{ax2:.1f}" y2="{cy:.1f}" stroke="{palette["arrow_color"]}" stroke-width="2"{dash} marker-end="{marker}"/>')
        else:
            # Vertical stacked pathway
            gap_arrow = 16.0
            nh = (vh - 20.0 - gap_arrow * (n_nodes - 1)) / n_nodes
            for ni, nlbl in enumerate(node_labels):
                ny = y + 10.0 + ni * (nh + gap_arrow) + nh / 2.0
                col = [primary, sec, ter, primary][ni % 4]
                bg_c = soft if ni == 1 else "#FFFFFF"
                parts.append(_pill_label(cx, ny, nlbl, fs, font_stack, bg_c, col, txt_dark, w - 24.0, f"{gid}_n{ni}", provenance, text_boxes, bold=(ni == 1)))
                if ni < n_nodes - 1:
                    rel = "activate"
                    if ni < len(edges) and isinstance(edges[ni], dict):
                        rel = str(edges[ni].get("relation") or "activate").lower()
                    ay1 = ny + min(18.0, nh / 2.0) + 1.0
                    ay2 = ay1 + gap_arrow - 2.0
                    marker = "url(#inhibit-tbar)" if rel == "inhibit" else "url(#arrow-primary)"
                    parts.append(f'<line x1="{cx:.1f}" y1="{ay1:.1f}" x2="{cx:.1f}" y2="{ay2:.1f}" stroke="{palette["arrow_color"]}" stroke-width="2" marker-end="{marker}"/>')

    if caption:
        parts.append(_plain_text(cx, y + h - 3.0, caption, max(13.0, fs - 0.5), font_stack, txt_muted, palette["panel_bg"], "middle", f"{gid}_cap", "motif_caption", provenance, text_boxes, max_w=w - 8))

    parts.append("</g>")
    prov_entries.append({
        "element_id": gid,
        "kind": "motif",
        "motif_type": mtype,
        "labels": labels,
        "provenance": provenance or "panel_source",
    })
    return {"svg": "\n".join(parts), "text_boxes": text_boxes, "provenance": prov_entries}


def _draw_marker(shape: str, cx: float, cy: float, r: float, color: str) -> str:
    if shape == "square":
        return f'<rect x="{cx - r:.1f}" y="{cy - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" fill="{color}" stroke="#FFFFFF" stroke-width="1"/>'
    if shape == "triangle":
        return f'<polygon points="{cx:.1f},{cy - r * 1.15:.1f} {cx - r * 1.1:.1f},{cy + r:.1f} {cx + r * 1.1:.1f},{cy + r:.1f}" fill="{color}" stroke="#FFFFFF" stroke-width="1"/>'
    if shape == "diamond":
        return f'<polygon points="{cx:.1f},{cy - r * 1.15:.1f} {cx + r * 1.1:.1f},{cy:.1f} {cx:.1f},{cy + r * 1.15:.1f} {cx - r * 1.1:.1f},{cy:.1f}" fill="{color}" stroke="#FFFFFF" stroke-width="1"/>'
    return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{color}" stroke="#FFFFFF" stroke-width="1"/>'


def render_mini_chart(
    chart: Dict[str, Any],
    box: Tuple[float, float, float, float],
    palette: Dict[str, Any],
    font_stack: str,
    base_font: float,
    panel_id: str,
) -> Dict[str, Any]:
    """Render a crisp, strictly source-bound vector mini-chart (bar, grouped_bar, line_series, scatter, heatmap_grid)."""
    x, y, w, h = box
    ctype = str(chart.get("type") or "bar").lower()
    title = str(chart.get("title") or "").strip()
    unit = str(chart.get("unit") or "").strip()
    categories = list(chart.get("categories") or [])
    series = list(chart.get("series") or [])
    significance = str(chart.get("significance") or "").strip()
    provenance = str(chart.get("provenance") or "").strip()

    gid = f"chart_{slugify(panel_id)}_{slugify(ctype)}"
    text_boxes: List[Dict[str, Any]] = []
    prov_entries: List[Dict[str, Any]] = []
    series_palette = palette.get("series", [])
    txt_dark = palette["text_primary"]
    txt_muted = palette["text_secondary"]
    border = palette["panel_border"]

    fs_title = max(14.0, min(17.5, base_font * 0.96))
    fs_tick = max(13.5, min(15.5, base_font * 0.88))

    parts: List[str] = [
        f'<g id="{gid}" data-chart-type="{xml_escape(ctype)}" data-provenance="{xml_escape(provenance)}">',
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="#FFFFFF" stroke="{border}" stroke-width="1"/>',
    ]

    title_str = title
    if unit and not re.search(rf"\({re.escape(unit)}\)|\b{re.escape(unit)}\b", title_str):
        title_str = f"{title_str} ({unit})" if title_str else f"({unit})"
    top_offset = 12.0
    if title_str:
        parts.append(_plain_text(x + 12.0, y + 18.0, title_str, fs_title, font_stack, txt_dark, "#FFFFFF", "start", f"{gid}_title", "chart_title", provenance, text_boxes, bold=True, max_w=w - 24))
        top_offset = 28.0
    if significance:
        parts.append(_plain_text(x + w - 10.0, y + 18.0, significance, max(11.5, fs_tick), font_stack, palette.get("alert_positive", "#0F766E"), "#FFFFFF", "end", f"{gid}_sig", "chart_sig", provenance, text_boxes, bold=True, max_w=w * 0.4))

    px = x + 44.0
    py = y + top_offset + 8.0
    pw = max(60.0, w - 58.0)
    ph = max(44.0, h - top_offset - 38.0)

    used_series_colors: List[str] = []
    used_series_styles: List[str] = []

    if ctype == "heatmap_grid" and chart.get("matrix"):
        mat = chart["matrix"]
        n_rows = len(mat)
        n_cols = max((len(r) for r in mat), default=1)
        seq = palette.get("sequential", ["#F1F5F9", "#BAE6FD", "#38BDF8", "#0284C7", "#0F4C81"])
        flat = [float(v) for row in mat for v in row]
        vmin, vmax = (min(flat), max(flat)) if flat else (0.0, 1.0)
        span = (vmax - vmin) or 1.0
        cw = pw / max(1, n_cols)
        ch = ph / max(1, n_rows)
        for ri, row in enumerate(mat):
            for ci, val in enumerate(row):
                t = (float(val) - vmin) / span
                sidx = min(len(seq) - 1, max(0, int(round(t * (len(seq) - 1)))))
                c_hex = seq[sidx]
                rx_c = px + ci * cw
                ry_c = py + ri * ch
                parts.append(f'<rect x="{rx_c:.1f}" y="{ry_c:.1f}" width="{cw - 2:.1f}" height="{ch - 2:.1f}" rx="3" fill="{c_hex}" stroke="#FFFFFF" stroke-width="1"/>')
                parts.append(_plain_text(rx_c + (cw - 2) / 2, ry_c + (ch - 2) / 2 + fs_tick * 0.35, f"{float(val):.1f}", fs_tick, font_stack, _pick_fg(c_hex), c_hex, "middle", f"{gid}_c_{ri}_{ci}", "chart_val", provenance, text_boxes, bold=True))
        for ci, clbl in enumerate(chart.get("col_labels", [])[:n_cols]):
            parts.append(_plain_text(px + (ci + 0.5) * cw, py + ph + 14, clbl, fs_tick, font_stack, txt_muted, "#FFFFFF", "middle", f"{gid}_cl_{ci}", "chart_axis", provenance, text_boxes, max_w=cw))
        for ri, rlbl in enumerate(chart.get("row_labels", [])[:n_rows]):
            parts.append(_plain_text(px - 5, py + (ri + 0.5) * ch + 4, rlbl, fs_tick, font_stack, txt_muted, "#FFFFFF", "end", f"{gid}_rl_{ri}", "chart_axis", provenance, text_boxes, max_w=34))

    elif ctype in ("line_series", "scatter") and series:
        all_y: List[float] = []
        all_x: List[float] = []
        for s in series:
            if s.get("points"):
                all_x.extend(p[0] for p in s["points"])
                all_y.extend(p[1] for p in s["points"])
            else:
                vals = s.get("values") or []
                errs = s.get("errors") or []
                all_x.extend(range(len(vals)))
                for vi, v in enumerate(vals):
                    e = errs[vi] if vi < len(errs) else 0.0
                    all_y.extend([v - e, v + e])
        xmin, xmax = (min(all_x), max(all_x)) if all_x else (0.0, 1.0)
        raw_ymin = min(0.0, min(all_y)) if all_y else 0.0
        raw_ymax = (max(all_y) * 1.15) if all_y else 1.0
        ymin, ymax, yticks = nice_ticks(raw_ymin, raw_ymax, max_ticks=5)
        if xmax == xmin:
            xmax = xmin + 1.0

        # Axes + clean rounded horizontal gridlines via nice_ticks
        for gi, gval in enumerate(yticks):
            gy = py + ph - ((gval - ymin) / max(1e-6, ymax - ymin)) * ph
            parts.append(f'<line x1="{px:.1f}" y1="{gy:.1f}" x2="{px + pw:.1f}" y2="{gy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
            parts.append(_plain_text(px - 5, gy + 4, format_nice_tick(gval), fs_tick, font_stack, txt_muted, "#FFFFFF", "end", f"{gid}_yt_{gi}", "chart_axis", provenance, text_boxes))
        parts.append(
            f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py + ph:.1f}" stroke="{txt_muted}" stroke-width="1.3"/>'
            f'<line x1="{px:.1f}" y1="{py + ph:.1f}" x2="{px + pw:.1f}" y2="{py + ph:.1f}" stroke="{txt_muted}" stroke-width="1.3"/>'
        )

        x_pad = min(24.0, pw * 0.09)
        plot_inner_w = max(24.0, pw - 2.0 * x_pad)

        for si, s in enumerate(series):
            sp = series_palette[si % len(series_palette)]
            color = s.get("color") or sp["hex"]
            dash = sp.get("dash", "none")
            marker = sp.get("marker", "circle")
            used_series_colors.append(color)
            used_series_styles.append(f"{dash}:{marker}")

            pts_xy: List[Tuple[float, float]] = []
            if s.get("points"):
                for vx, vy in s["points"]:
                    sx = px + x_pad + ((vx - xmin) / (xmax - xmin)) * plot_inner_w
                    sy = py + ph - ((vy - ymin) / (ymax - ymin)) * ph
                    pts_xy.append((sx, sy))
            else:
                vals = s.get("values") or []
                errs = s.get("errors") or []
                for vi, vy in enumerate(vals):
                    vx = float(vi)
                    sx = px + x_pad + ((vx - xmin) / (xmax - xmin)) * plot_inner_w if len(vals) > 1 else px + pw / 2.0
                    sy = py + ph - ((vy - ymin) / (ymax - ymin)) * ph
                    pts_xy.append((sx, sy))
                    if vi < len(errs) and errs[vi] > 0:
                        ey_top = py + ph - ((vy + errs[vi] - ymin) / (ymax - ymin)) * ph
                        ey_bot = py + ph - ((vy - errs[vi] - ymin) / (ymax - ymin)) * ph
                        parts.append(f'<line x1="{sx:.1f}" y1="{ey_top:.1f}" x2="{sx:.1f}" y2="{ey_bot:.1f}" stroke="{color}" stroke-width="1.2"/>')

            if ctype == "line_series" and len(pts_xy) >= 2:
                pts_str = " ".join(f"{sx:.1f},{sy:.1f}" for sx, sy in pts_xy)
                dash_attr = f' stroke-dasharray="{dash}"' if dash and dash != "none" else ""
                parts.append(f'<polyline points="{pts_str}" fill="none" stroke="{color}" stroke-width="2.4"{dash_attr}/>')
            for sx, sy in pts_xy:
                parts.append(_draw_marker(marker, sx, sy, 4.2, color))

        # X categories
        if categories:
            for ci, cat in enumerate(categories):
                cx_t = px + x_pad + (ci / max(1, len(categories) - 1)) * plot_inner_w if len(categories) > 1 else px + pw / 2.0
                parts.append(_plain_text(cx_t, py + ph + 16, cat, fs_tick, font_stack, txt_muted, "#FFFFFF", "middle", f"{gid}_xt_{ci}", "chart_axis", provenance, text_boxes, max_w=pw / max(1, len(categories))))

    elif series:
        # Bar or grouped bar chart with nice rounded scientific ticks and balanced vertical aspect
        n_cats = max(len(categories), max((len(s.get("values", [])) for s in series), default=0))
        if not categories:
            categories = [f"G{i + 1}" for i in range(n_cats)]
        max_v = 0.0
        for s in series:
            vals = s.get("values") or []
            errs = s.get("errors") or []
            for vi, v in enumerate(vals):
                e = errs[vi] if vi < len(errs) else 0.0
                max_v = max(max_v, v + e)
        _, ymax, yticks = nice_ticks(0.0, max_v * 1.24 if max_v > 0 else 1.0, max_ticks=5)
        # Keep bar plot aspect balanced inside tall/narrow 4-panel cards
        if ph > pw * 1.15:
            capped_ph = max(190.0, pw * 1.08)
            py = py + (ph - capped_ph) * 0.45
            ph = capped_ph

        # Gridlines & axes via nice_ticks
        for gi, gval in enumerate(yticks):
            gy = py + ph - (gval / max(1e-6, ymax)) * ph
            parts.append(f'<line x1="{px:.1f}" y1="{gy:.1f}" x2="{px + pw:.1f}" y2="{gy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
            parts.append(_plain_text(px - 5, gy + 4, format_nice_tick(gval), fs_tick, font_stack, txt_muted, "#FFFFFF", "end", f"{gid}_yt_{gi}", "chart_axis", provenance, text_boxes))
        parts.append(
            f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py + ph:.1f}" stroke="{txt_muted}" stroke-width="1.3"/>'
            f'<line x1="{px:.1f}" y1="{py + ph:.1f}" x2="{px + pw:.1f}" y2="{py + ph:.1f}" stroke="{txt_muted}" stroke-width="1.3"/>'
        )

        n_ser = len(series)
        group_w = pw / max(1, n_cats)
        bar_gap = 4.0
        usable_gw = group_w * 0.72
        bar_w = max(10.0, (usable_gw - bar_gap * (n_ser - 1)) / max(1, n_ser))

        for si, s in enumerate(series):
            sp = series_palette[si % len(series_palette)]
            color = s.get("color") or sp["hex"]
            pat = sp.get("pattern", "solid")
            used_series_colors.append(color)
            used_series_styles.append(pat)

        for ci in range(n_cats):
            gx_start = px + ci * group_w + (group_w - (bar_w * n_ser + bar_gap * (n_ser - 1))) / 2.0
            for si, s in enumerate(series):
                vals = s.get("values") or []
                errs = s.get("errors") or []
                if ci >= len(vals):
                    continue
                val = vals[ci]
                err = errs[ci] if ci < len(errs) else 0.0
                # For single-series bar chart, highlight last or best bar cleanly with primary color vs neutral slate
                if n_ser == 1:
                    col = series_palette[0]["hex"] if ci == n_cats - 1 else series_palette[min(4, len(series_palette) - 1)]["hex"]
                    if ci == 0 and n_cats > 2:
                        col = series_palette[1]["hex"]
                else:
                    col = used_series_colors[si]

                bh = max(2.0, (val / ymax) * ph)
                bx = gx_start + si * (bar_w + bar_gap)
                by = py + ph - bh
                parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" fill="{col}"/>')
                # Subtle hatch overlay for multi-series grayscale print safety
                if n_ser > 1 and si == 1:
                    parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" fill="url(#pat-hatch)" fill-opacity="0.35"/>')
                elif n_ser > 1 and si == 2:
                    parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" fill="url(#pat-dots)" fill-opacity="0.35"/>')

                top_y = by
                if err > 0:
                    eh = (err / ymax) * ph
                    et = max(py + 14.0, by - eh)
                    eb = min(py + ph, by + eh)
                    cap_half = min(4.5, max(3.0, bar_w * 0.22))
                    parts.append(
                        f'<line x1="{bx + bar_w / 2:.1f}" y1="{et:.1f}" x2="{bx + bar_w / 2:.1f}" y2="{eb:.1f}" stroke="{txt_dark}" stroke-width="1.35"/>'
                        f'<line x1="{bx + bar_w / 2 - cap_half:.1f}" y1="{et:.1f}" x2="{bx + bar_w / 2 + cap_half:.1f}" y2="{et:.1f}" stroke="{txt_dark}" stroke-width="1.35"/>'
                        f'<line x1="{bx + bar_w / 2 - cap_half:.1f}" y1="{eb:.1f}" x2="{bx + bar_w / 2 + cap_half:.1f}" y2="{eb:.1f}" stroke="{txt_dark}" stroke-width="1.2"/>'
                    )
                    top_y = et

                v_lbl = f"{val:.1f}" if val < 100 and val % 1 != 0 else f"{val:.0f}"
                lbl_gap = 9.0 if err > 0 else 7.0
                lbl_y = max(py + 11.0, top_y - lbl_gap)
                parts.append(_plain_text(bx + bar_w / 2, lbl_y, v_lbl, fs_tick, font_stack, txt_dark, "#FFFFFF", "middle", f"{gid}_v_{ci}_{si}", "chart_val", s.get("provenance") or provenance, text_boxes, bold=True))

            cat_txt = categories[ci] if ci < len(categories) else ""
            parts.append(_plain_text(px + (ci + 0.5) * group_w, py + ph + 15, cat_txt, fs_tick, font_stack, txt_muted, "#FFFFFF", "middle", f"{gid}_cat_{ci}", "chart_axis", provenance, text_boxes, max_w=group_w - 2))

    parts.append("</g>")
    prov_entry: Dict[str, Any] = {
        "element_id": gid,
        "kind": "mini_chart",
        "chart_type": ctype,
        "title": title_str,
        "unit": unit,
        "series_summary": [
            {
                "name": s.get("name"),
                "values": s.get("values"),
                "errors": s.get("errors"),
                "n_per_point": s.get("n_per_point"),
                "points": s.get("points"),
                "provenance": s.get("provenance") or provenance,
            }
            for s in series
        ],
        "provenance": provenance or "source_data",
    }
    if chart.get("csv_provenance"):
        prov_entry["csv_provenance"] = chart["csv_provenance"]
    prov_entries.append(prov_entry)
    return {
        "svg": "\n".join(parts),
        "text_boxes": text_boxes,
        "provenance": prov_entries,
        "series_colors": used_series_colors,
        "series_styles": used_series_styles,
    }
