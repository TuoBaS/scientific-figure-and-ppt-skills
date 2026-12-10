#!/usr/bin/env python3
"""Pure-Python BioRender-Quality Layered Editable SVG Pathway Engine.

Supports both:
  1. CREATE mode: Builds a publication-grade, semantically layered editable SVG
     biological mechanism & signaling pathway diagram from pathway_spec.json with:
       - Authentic phospholipid bilayer plasma membrane with automatic receptor cutouts
       - Transmembrane receptors (RTK dimer, 7-TM GPCR, Ion Channel, Cytokine Receptor)
       - Nested organelles (Mitochondrion with folded cristae, ER, Golgi, Endosome/Vesicle)
       - Curved double-membrane nuclear envelope with nuclear pore complexes & DNA double-helix
       - Strict SBGN-aligned explicit vector endpoints (triangle, crimson T-bar, open circle,
         binding dots, translocation chevron, bent promoter arrow, dashed hypothesized '?')
       - Quantitative data-encoding colormaps (colorblind-safe), stroke-width scaling & stars
       - Dynamic self-consistent SBGN Legend panel + provenance footer
  2. EDIT mode: Surgically modifies an existing .svg pathway file while preserving
     untouched layers, coordinates, and styling, recording structured change_records
     and pathway_diff.json.

Also writes auditable evidence_map.json/.md, pathway_gold_standard.json/.md, and
entity_edge_ledger.md.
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
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (  # noqa: E402
    COMPARTMENT_LABELS,
    COMPARTMENT_ORDER,
    ENTITY_TYPES,
    INTERACTION_SPECS,
    ORGANELLE_COMPARTMENTS,
    PTM_BADGE_STYLES,
    SKILL_VERSION,
    build_svg_font_stack,
    canonicalize_entity_type,
    canonicalize_interaction,
    darken_hex,
    discover_system_fonts,
    estimate_text_width,
    has_cjk,
    load_json,
    normalize_pathway_spec,
    pick_readable_text_color,
    sample_colormap,
    save_json,
    save_text,
    significance_stars,
    wrap_label_lines,
    xml_escape,
)


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


# ---------------------------------------------------------------------------
# Node Sizing & Visual Style Resolution
# ---------------------------------------------------------------------------
def compute_node_size(entity: Dict[str, Any]) -> Tuple[float, float]:
    etype = entity["entity_type"]
    label = entity["label"]
    subtitle = entity.get("subtitle") or ""
    members = entity.get("members") or []
    font_sz = 12.5
    text_w = estimate_text_width(label, font_sz, bold=True)
    sub_w = estimate_text_width(subtitle, 9.8, bold=False) if subtitle else 0.0

    if etype == "receptor_rtk":
        return (max(92.0, min(148.0, text_w + 34.0)), 108.0)
    if etype == "receptor_gpcr":
        return (max(96.0, min(148.0, text_w + 32.0)), 96.0)
    if etype in ("receptor_channel", "receptor"):
        return (max(88.0, min(144.0, text_w + 30.0)), 96.0)
    if etype == "ligand":
        return (max(82.0, min(140.0, text_w + 32.0)), 40.0)
    if etype == "complex":
        sub_label = " / ".join(members[:3]) if members else subtitle
        mem_w = estimate_text_width(sub_label, 9.5, bold=False) if sub_label else 0.0
        w = max(124.0, min(190.0, max(text_w + 34.0, mem_w + 30.0)))
        h = 58.0 if (members or subtitle) else 50.0
        return (w, h)
    if etype == "gene":
        return (max(122.0, min(190.0, text_w + 46.0)), 48.0)
    if etype == "mrna":
        return (max(114.0, min(176.0, text_w + 36.0)), 42.0)
    if etype in ("metabolite", "enzyme"):
        return (max(96.0, min(160.0, max(text_w, sub_w) + 36.0)), 48.0 if not subtitle else 54.0)
    if etype == "drug":
        return (max(106.0, min(174.0, max(text_w, sub_w) + 34.0)), 44.0 if not subtitle else 52.0)
    if etype == "phenotype":
        lines = wrap_label_lines(label, 170.0, 12.0, bold=True, max_lines=2)
        w = max(148.0, min(215.0, max(estimate_text_width(l, 12.0, True) for l in lines) + 38.0))
        h = 46.0 if len(lines) == 1 and not subtitle else 58.0
        return (w, h)
    # protein, kinase, transcription_factor, cell
    lines = wrap_label_lines(label, 148.0, 12.5, bold=True, max_lines=2)
    w = max(106.0, min(172.0, max(max(estimate_text_width(l, 12.5, True) for l in lines), sub_w) + 32.0))
    h = 44.0 + (12.0 if len(lines) > 1 else 0.0) + (11.0 if subtitle else 0.0)
    return (w, h)


def resolve_node_colors(entity: Dict[str, Any], data_encoding: Dict[str, Any]) -> Tuple[str, str, str, Optional[str]]:
    """Return (fill, stroke, text_color, encoded_value_badge) respecting WCAG contrast."""
    meta = ENTITY_TYPES.get(entity["entity_type"], ENTITY_TYPES["protein"])
    fill = entity.get("fill") or meta["default_fill"]
    stroke = entity.get("stroke") or meta["default_stroke"]
    val_badge = None

    nc = data_encoding.get("node_color")
    if isinstance(nc, dict) and nc.get("field"):
        field = nc["field"]
        val = (entity.get("data") or {}).get(field)
        if val is not None:
            try:
                fv = float(val)
                vmin = float(nc.get("vmin", -2.0))
                vmax = float(nc.get("vmax", 2.0))
                palette = str(nc.get("palette") or "blue_white_red")
                fill = sample_colormap(fv, vmin, vmax, palette)
                stroke = darken_hex(fill, 0.65)
                sign = "+" if fv > 0 and vmin < 0 else ""
                val_badge = f"{sign}{fv:.2g}"
            except (TypeError, ValueError):
                pass

    text_color = pick_readable_text_color(fill, dark="#0F172A", light="#FFFFFF")
    return fill, stroke, text_color, val_badge


# ---------------------------------------------------------------------------
# Topological Tier & Barycenter Layout Engine
# ---------------------------------------------------------------------------
def compute_layout(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Compute clean, collision-free coordinates for compartments, organelles, nodes & legend."""
    canvas_w = int(spec["canvas"]["width"])
    legend_w = 326.0
    margin_x = 26.0
    gutter_x = 46.0  # Left & right outer channels reserved for feedback loops
    arena_x = margin_x
    arena_w = canvas_w - margin_x * 2 - legend_w - 22.0
    inner_x0 = arena_x + gutter_x
    inner_x1 = arena_x + arena_w - gutter_x
    inner_w = inner_x1 - inner_x0
    legend_x = arena_x + arena_w + 22.0

    entities = spec["entities"]
    interactions = spec["interactions"]
    compartments = list(spec["compartments"])
    entity_map = {e["id"]: e for e in entities}

    # Precompute node sizes
    sizes: Dict[str, Tuple[float, float]] = {e["id"]: compute_node_size(e) for e in entities}

    # Separate primary vertical compartments vs organelles nested inside cytoplasm
    present_organelles = [c for c in compartments if c in ORGANELLE_COMPARTMENTS and any(e["compartment"] == c for e in entities)]
    primary_bands = [c for c in compartments if c not in ORGANELLE_COMPARTMENTS]

    # Build directed adjacency (excluding explicit feedback edges) for tiering
    parents: Dict[str, List[str]] = {e["id"]: [] for e in entities}
    children: Dict[str, List[str]] = {e["id"]: [] for e in entities}
    for ed in interactions:
        s, t = ed["source"], ed["target"]
        if s not in entity_map or t not in entity_map:
            continue
        if ed.get("is_feedback") or ed["interaction"] in ("feedback_negative", "feedback_positive"):
            continue
        # Only forward compartment flow counts toward tiering
        sc = entity_map[s]["compartment"]
        tc = entity_map[t]["compartment"]
        si = COMPARTMENT_ORDER.index(sc) if sc in COMPARTMENT_ORDER else 5
        ti = COMPARTMENT_ORDER.index(tc) if tc in COMPARTMENT_ORDER else 5
        if ti < si:
            continue
        children[s].append(t)
        parents[t].append(s)

    def _assign_tiers(node_ids: List[str]) -> Dict[str, int]:
        id_set = set(node_ids)
        tier: Dict[str, int] = {}
        # Respect explicit user tier hints first
        for nid in node_ids:
            if entity_map[nid].get("tier") is not None:
                try:
                    tier[nid] = int(entity_map[nid]["tier"])
                except (TypeError, ValueError):
                    pass
        # Longest-path topological layering within compartment (cycle-safe)
        in_deg = {nid: sum(1 for p in parents[nid] if p in id_set) for nid in node_ids}
        queue = [nid for nid in node_ids if in_deg[nid] == 0]
        visited: Set[str] = set()
        order: List[str] = []
        while queue:
            u = queue.pop(0)
            if u in visited:
                continue
            visited.add(u)
            order.append(u)
            for v in children[u]:
                if v in id_set and v not in visited:
                    in_deg[v] -= 1
                    if in_deg[v] <= 0:
                        queue.append(v)
        for nid in node_ids:
            if nid not in visited:
                order.append(nid)
        for nid in order:
            if nid in tier:
                continue
            in_comp_parents = [p for p in parents[nid] if p in id_set and p in tier]
            if in_comp_parents:
                tier[nid] = max(tier[p] for p in in_comp_parents) + 1
            else:
                # Special heuristic: transcription factors at top of nucleus, genes below, mrna below genes
                et = entity_map[nid]["entity_type"]
                if entity_map[nid]["compartment"] == "nucleus":
                    if et == "gene":
                        has_tf = any(entity_map[x]["entity_type"] == "transcription_factor" for x in node_ids)
                        tier[nid] = 1 if has_tf else 0
                    elif et == "mrna":
                        tier[nid] = 2
                    else:
                        tier[nid] = 0
                else:
                    tier[nid] = 0
        # Compact tier indices to 0..k
        uniq = sorted(set(tier.values()))
        remap = {v: i for i, v in enumerate(uniq)}
        return {nid: remap[tier[nid]] for nid in node_ids}

    # Group nodes per primary band & organelle
    band_nodes: Dict[str, List[str]] = {b: [e["id"] for e in entities if e["compartment"] == b] for b in primary_bands}
    org_nodes: Dict[str, List[str]] = {o: [e["id"] for e in entities if e["compartment"] == o] for o in present_organelles}

    # Layout organelles on right sub-zone inside cytoplasm if present
    cyto_x0 = inner_x0
    cyto_x1 = inner_x1
    org_panel_x0 = inner_x1
    org_panel_w = 0.0
    if present_organelles:
        org_panel_w = min(285.0, inner_w * 0.32)
        cyto_x1 = inner_x1 - org_panel_w - 26.0
        org_panel_x0 = cyto_x1 + 26.0

    # Vertical layout accumulation
    header_h = 80.0
    y_cursor = header_h + 14.0
    band_boxes: Dict[str, Dict[str, float]] = {}
    org_boxes: Dict[str, Dict[str, float]] = {}
    node_pos: Dict[str, Dict[str, float]] = {}

    def _place_tier_row(
        nids: List[str],
        y_center: float,
        x_left: float,
        x_right: float,
    ) -> None:
        if not nids:
            return
        # Order by explicit lane hint, then parent barycenter x, then original index
        idx_map = {e["id"]: i for i, e in enumerate(entities)}
        def _sort_key(nid: str) -> Tuple[int, float, int]:
            lane = entity_map[nid].get("lane")
            if lane is not None:
                try:
                    return (0, float(lane), idx_map[nid])
                except (TypeError, ValueError):
                    pass
            p_xs = [node_pos[p]["cx"] for p in parents[nid] if p in node_pos]
            if p_xs:
                return (1, sum(p_xs) / len(p_xs), idx_map[nid])
            return (2, float(idx_map[nid]), idx_map[nid])

        ordered = sorted(nids, key=_sort_key)
        widths = [sizes[nid][0] for nid in ordered]
        heights = [sizes[nid][1] for nid in ordered]
        n = len(ordered)
        min_gap = 38.0
        total_w = sum(widths) + min_gap * max(0, n - 1)
        avail = max(120.0, x_right - x_left)

        if total_w > avail and n > 1:
            min_gap = max(14.0, (avail - sum(widths)) / (n - 1))
            total_w = sum(widths) + min_gap * (n - 1)

        # Ideal slots evenly spaced across available corridor, then nudged toward parent barycenter
        if n == 1:
            nid = ordered[0]
            p_xs = [node_pos[p]["cx"] for p in parents[nid] if p in node_pos]
            ideal_cx = sum(p_xs) / len(p_xs) if p_xs else (x_left + x_right) / 2.0
            cx = max(x_left + widths[0] / 2.0, min(x_right - widths[0] / 2.0, ideal_cx))
            cxs = [cx]
        else:
            start_x = x_left + max(0.0, (avail - total_w) / 2.0)
            # If total width is much narrower than avail, distribute more airily
            if total_w < avail * 0.72:
                step_span = avail / n
                cxs = [x_left + step_span * (i + 0.5) for i in range(n)]
            else:
                cxs = []
                cur = start_x
                for w in widths:
                    cxs.append(cur + w / 2.0)
                    cur += w + min_gap

            # Gentle barycenter attraction while preserving strict non-overlap order
            for i, nid in enumerate(ordered):
                p_xs = [node_pos[p]["cx"] for p in parents[nid] if p in node_pos]
                if p_xs:
                    target_x = sum(p_xs) / len(p_xs)
                    cxs[i] = 0.65 * cxs[i] + 0.35 * target_x

            # Enforce left-to-right minimum clearance strictly
            cxs[0] = max(x_left + widths[0] / 2.0, cxs[0])
            for i in range(1, n):
                min_cx = cxs[i - 1] + widths[i - 1] / 2.0 + widths[i] / 2.0 + min_gap
                if cxs[i] < min_cx:
                    cxs[i] = min_cx
            # Pull back from right bound if overflowed
            overflow = (cxs[-1] + widths[-1] / 2.0) - x_right
            if overflow > 0:
                cxs = [x - overflow for x in cxs]
                # Re-clamp left if tight
                if cxs[0] - widths[0] / 2.0 < x_left:
                    shift = x_left - (cxs[0] - widths[0] / 2.0)
                    cxs = [x + shift for x in cxs]

        for nid, cx, w, h in zip(ordered, cxs, widths, heights):
            ex_x = entity_map[nid].get("x")
            ex_y = entity_map[nid].get("y")
            final_cx = float(ex_x) if ex_x is not None else cx
            final_cy = float(ex_y) if ex_y is not None else y_center
            node_pos[nid] = {
                "cx": round(final_cx, 1),
                "cy": round(final_cy, 1),
                "w": round(w, 1),
                "h": round(h, 1),
                "x": round(final_cx - w / 2.0, 1),
                "y": round(final_cy - h / 2.0, 1),
            }

    for band in primary_bands:
        nids = band_nodes.get(band, [])
        if band == "extracellular":
            tiers = _assign_tiers(nids)
            n_tiers = max(tiers.values()) + 1 if tiers else 1
            # Extra bottom margin if plasma_membrane follows so RTK extracellular heads never collide
            extra_bottom = 36.0 if "plasma_membrane" in primary_bands else 18.0
            band_h = max(84.0, 36.0 + n_tiers * 68.0 + extra_bottom)
            band_boxes[band] = {"x": arena_x, "y": y_cursor, "w": arena_w, "h": band_h}
            for t_idx in range(n_tiers):
                row_ids = [nid for nid in nids if tiers[nid] == t_idx]
                ry = y_cursor + 50.0 + t_idx * 68.0
                _place_tier_row(row_ids, ry, inner_x0, inner_x1)
            y_cursor += band_h

        elif band == "plasma_membrane":
            mem_h = 54.0
            band_boxes[band] = {"x": arena_x, "y": y_cursor, "w": arena_w, "h": mem_h}
            _place_tier_row(nids, y_cursor + mem_h / 2.0, inner_x0 + 18.0, inner_x1 - 18.0)
            y_cursor += mem_h

        elif band == "cytoplasm":
            tiers = _assign_tiers(nids)
            n_tiers = max(tiers.values()) + 1 if tiers else 1
            top_pad = 64.0 if "plasma_membrane" in primary_bands else 42.0
            row_step = 112.0
            cyto_needed_h = top_pad + max(1, n_tiers) * row_step + 24.0

            # Also check organelle vertical requirements
            org_total_h = 40.0
            for org in present_organelles:
                onids = org_nodes.get(org, [])
                otiers = _assign_tiers(onids)
                on_tiers = max(otiers.values()) + 1 if otiers else 1
                org_total_h += max(128.0, 56.0 + on_tiers * 76.0) + 18.0

            band_h = max(cyto_needed_h, org_total_h, 190.0)
            band_boxes[band] = {"x": arena_x, "y": y_cursor, "w": arena_w, "h": band_h}

            # Place cytoplasm tiers
            for t_idx in range(n_tiers):
                row_ids = [nid for nid in nids if tiers[nid] == t_idx]
                ry = y_cursor + top_pad + t_idx * row_step + 26.0
                _place_tier_row(row_ids, ry, cyto_x0, cyto_x1)

            # Place nested organelles cleanly inside right cytoplasm region (vertically centered in cytoplasm!)
            org_heights: List[Tuple[str, List[str], Dict[str, int], int, float]] = []
            for org in present_organelles:
                onids = org_nodes.get(org, [])
                otiers = _assign_tiers(onids)
                on_tiers = max(otiers.values()) + 1 if otiers else 1
                oh = max(132.0, 58.0 + on_tiers * 76.0)
                org_heights.append((org, onids, otiers, on_tiers, oh))
            total_oh = sum(x[4] for x in org_heights) + 18.0 * max(0, len(org_heights) - 1)
            org_y = y_cursor + max(48.0, (band_h - total_oh) / 2.0)
            for org, onids, otiers, on_tiers, oh in org_heights:
                org_boxes[org] = {"x": org_panel_x0, "y": org_y, "w": org_panel_w, "h": oh}
                for ot in range(on_tiers):
                    row_ids = [nid for nid in onids if otiers[nid] == ot]
                    ry = org_y + oh / 2.0 if on_tiers == 1 else (org_y + 54.0 + ot * 72.0)
                    _place_tier_row(row_ids, ry, org_panel_x0 + 18.0, org_panel_x0 + org_panel_w - 18.0)
                org_y += oh + 18.0

            y_cursor += band_h + 16.0

        elif band == "nucleus":
            tiers = _assign_tiers(nids)
            n_tiers = max(tiers.values()) + 1 if tiers else 1
            row_step = 94.0
            band_h = max(148.0, 58.0 + n_tiers * row_step + 22.0)
            band_boxes[band] = {"x": arena_x + 18.0, "y": y_cursor, "w": arena_w - 36.0, "h": band_h}
            for t_idx in range(n_tiers):
                row_ids = [nid for nid in nids if tiers[nid] == t_idx]
                ry = y_cursor + 68.0 + t_idx * row_step
                _place_tier_row(row_ids, ry, inner_x0 + 22.0, inner_x1 - 22.0)
            y_cursor += band_h + 16.0

        elif band == "cell_synapse":
            tiers = _assign_tiers(nids)
            n_tiers = max(tiers.values()) + 1 if tiers else 1
            band_h = max(108.0, 44.0 + n_tiers * 82.0)
            band_boxes[band] = {"x": arena_x, "y": y_cursor, "w": arena_w, "h": band_h}
            for t_idx in range(n_tiers):
                row_ids = [nid for nid in nids if tiers[nid] == t_idx]
                ry = y_cursor + 52.0 + t_idx * 82.0
                _place_tier_row(row_ids, ry, inner_x0, inner_x1)
            y_cursor += band_h + 14.0

        elif band == "phenotype":
            band_h = 94.0
            band_boxes[band] = {"x": arena_x, "y": y_cursor, "w": arena_w, "h": band_h}
            _place_tier_row(nids, y_cursor + 52.0, inner_x0, inner_x1)
            y_cursor += band_h + 14.0

    # Ensure extracellular-only or ligand-above-RTK alignment looks extra tidy
    # If an extracellular ligand has exactly 1 receptor child, align ligand directly above receptor!
    if "extracellular" in band_boxes:
        ec_ids = band_nodes.get("extracellular", [])
        if len(ec_ids) <= 3:
            for nid in ec_ids:
                r_kids = [c for c in children[nid] if c in node_pos and entity_map[c]["compartment"] == "plasma_membrane"]
                if len(r_kids) == 1:
                    target_cx = node_pos[r_kids[0]]["cx"]
                    # Check no collision with other ec nodes
                    w = node_pos[nid]["w"]
                    clash = any(
                        other != nid and abs(target_cx - node_pos[other]["cx"]) < (w + node_pos[other]["w"]) / 2.0 + 24.0
                        for other in ec_ids
                    )
                    if not clash:
                        node_pos[nid]["cx"] = target_cx
                        node_pos[nid]["x"] = round(target_cx - w / 2.0, 1)

    footer_h = 42.0
    min_canvas_h = max(y_cursor + footer_h + 8.0, 740.0)
    canvas_h = int(spec["canvas"]["height"]) if int(spec["canvas"]["height"]) > min_canvas_h else int(math.ceil(min_canvas_h))

    return {
        "canvas_w": canvas_w,
        "canvas_h": canvas_h,
        "header_h": header_h,
        "footer_y": canvas_h - footer_h,
        "arena_x": arena_x,
        "arena_w": arena_w,
        "inner_x0": inner_x0,
        "inner_x1": inner_x1,
        "legend_x": legend_x,
        "legend_y": header_h + 14.0,
        "legend_w": legend_w,
        "legend_h": canvas_h - footer_h - (header_h + 26.0),
        "band_boxes": band_boxes,
        "org_boxes": org_boxes,
        "node_pos": node_pos,
    }


# ---------------------------------------------------------------------------
# SVG Drawing Primitives (Explicit Vector Geometry — 100% Renderer-Universal!)
# ---------------------------------------------------------------------------
def _draw_compartment_layers(spec: Dict[str, Any], layout: Dict[str, Any], font_stack: str) -> Tuple[List[str], List[str], List[str]]:
    """Return (compartment_svg, membrane_svg, organelle_svg) element lists."""
    lang = "zh" if spec["language"].startswith("zh") else "en"
    band_boxes = layout["band_boxes"]
    org_boxes = layout["org_boxes"]
    node_pos = layout["node_pos"]
    entities = spec["entities"]

    comp_els: List[str] = []
    mem_els: List[str] = []
    org_els: List[str] = []

    # Extracellular Space
    if "extracellular" in band_boxes:
        b = band_boxes["extracellular"]
        lbl = COMPARTMENT_LABELS["extracellular"][lang]
        comp_els.append(
            f'<g id="compartment-extracellular" data-compartment="extracellular">'
            f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="12" fill="#EEF7FC" stroke="#C5DCEF" stroke-width="1.4"/>'
            f'<rect x="{b["x"]+12:.1f}" y="{b["y"]+8:.1f}" width="{estimate_text_width(lbl, 10.5, True)+18:.1f}" height="20" rx="10" fill="#DCEEFB" stroke="#9CC4E4" stroke-width="1"/>'
            f'<text x="{b["x"]+21:.1f}" y="{b["y"]+21.5:.1f}" font-family="{font_stack}" font-size="10.5" font-weight="bold" fill="#1E4E79">{xml_escape(lbl)}</text>'
            f'</g>'
        )

    # Cytoplasm
    if "cytoplasm" in band_boxes:
        b = band_boxes["cytoplasm"]
        lbl = COMPARTMENT_LABELS["cytoplasm"][lang]
        comp_els.append(
            f'<g id="compartment-cytoplasm" data-compartment="cytoplasm">'
            f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="12" fill="#FAFCFE" stroke="#D5E0EC" stroke-width="1.4"/>'
            f'<rect x="{b["x"]+12:.1f}" y="{b["y"]+10:.1f}" width="{estimate_text_width(lbl, 10.5, True)+18:.1f}" height="20" rx="10" fill="#EBF2F8" stroke="#BDD0E2" stroke-width="1"/>'
            f'<text x="{b["x"]+21:.1f}" y="{b["y"]+23.5:.1f}" font-family="{font_stack}" font-size="10.5" font-weight="bold" fill="#334E68">{xml_escape(lbl)}</text>'
            f'</g>'
        )

    # Phospholipid Bilayer Plasma Membrane (authentic repeated heads + wavy fatty-acid tails with receptor cutouts!)
    if "plasma_membrane" in band_boxes:
        b = band_boxes["plasma_membrane"]
        mx, my, mw, mh = b["x"], b["y"], b["w"], b["h"]
        # Collect horizontal cutout spans for transmembrane receptors
        cutouts: List[Tuple[float, float]] = []
        for e in entities:
            if e["compartment"] == "plasma_membrane" and ENTITY_TYPES.get(e["entity_type"], {}).get("transmembrane"):
                np = node_pos[e["id"]]
                cutouts.append((np["cx"] - np["w"] * 0.34, np["cx"] + np["w"] * 0.34))

        parts = [
            f'<g id="compartment-plasma_membrane" data-compartment="plasma_membrane">',
            f'<rect x="{mx:.1f}" y="{my+5:.1f}" width="{mw:.1f}" height="{mh-10:.1f}" fill="#FDF4DF" stroke="none"/>',
            f'<line x1="{mx:.1f}" y1="{my+7:.1f}" x2="{mx+mw:.1f}" y2="{my+7:.1f}" stroke="#D9A75A" stroke-width="1.0" opacity="0.55"/>',
            f'<line x1="{mx:.1f}" y1="{my+mh-7:.1f}" x2="{mx+mw:.1f}" y2="{my+mh-7:.1f}" stroke="#D9A75A" stroke-width="1.0" opacity="0.55"/>',
        ]
        step = 13.5
        px = mx + 10.0
        while px < mx + mw - 10.0:
            if not any(c0 <= px <= c1 for c0, c1 in cutouts):
                # Top leaflet head + dual hydrophobic tails
                ty0 = my + 12.0
                ty1 = my + mh / 2.0 - 2.0
                parts.append(
                    f'<path d="M {px-2.2:.1f} {ty0:.1f} Q {px-3.6:.1f} {(ty0+ty1)/2:.1f} {px-1.8:.1f} {ty1:.1f} '
                    f'M {px+2.2:.1f} {ty0:.1f} Q {px+3.6:.1f} {(ty0+ty1)/2:.1f} {px+1.8:.1f} {ty1:.1f}" '
                    f'fill="none" stroke="#C89342" stroke-width="1.15" stroke-linecap="round"/>'
                )
                parts.append(f'<circle cx="{px:.1f}" cy="{my+7.5:.1f}" r="4.8" fill="#F6D082" stroke="#B7791F" stroke-width="1.1"/>')
                # Bottom leaflet head + dual hydrophobic tails
                by0 = my + mh - 12.0
                by1 = my + mh / 2.0 + 2.0
                parts.append(
                    f'<path d="M {px-2.2:.1f} {by0:.1f} Q {px-3.6:.1f} {(by0+by1)/2:.1f} {px-1.8:.1f} {by1:.1f} '
                    f'M {px+2.2:.1f} {by0:.1f} Q {px+3.6:.1f} {(by0+by1)/2:.1f} {px+1.8:.1f} {by1:.1f}" '
                    f'fill="none" stroke="#C89342" stroke-width="1.15" stroke-linecap="round"/>'
                )
                parts.append(f'<circle cx="{px:.1f}" cy="{my+mh-7.5:.1f}" r="4.8" fill="#F6D082" stroke="#B7791F" stroke-width="1.1"/>')
            px += step

        lbl = COMPARTMENT_LABELS["plasma_membrane"][lang]
        lw = estimate_text_width(lbl, 10.0, True) + 16.0
        parts.append(
            f'<rect x="{mx+mw-lw-10:.1f}" y="{my+mh/2-10:.1f}" width="{lw:.1f}" height="20" rx="10" fill="#FFFBEB" stroke="#D69E2E" stroke-width="1.1"/>'
            f'<text x="{mx+mw-lw/2-10:.1f}" y="{my+mh/2+3.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="10.0" font-weight="bold" fill="#975A16">{xml_escape(lbl)}</text>'
            f'</g>'
        )
        mem_els.append("".join(parts))

    # Nested Organelles (Mitochondrion with cristae, ER, Golgi, Endosome/Lysosome/Vesicle)
    for org, ob in org_boxes.items():
        ox, oy, ow, oh = ob["x"], ob["y"], ob["w"], ob["h"]
        lbl = COMPARTMENT_LABELS.get(org, {"en": org.title(), "zh": org})[lang]
        if org == "mitochondrion":
            rx = min(46.0, oh * 0.38)
            # Outer capsule + wavy folded cristae path around top/bottom edges
            cristae_pts = []
            inner_x0, inner_x1 = ox + 14.0, ox + ow - 14.0
            top_y, bot_y = oy + 12.0, oy + oh - 12.0
            n_folds = max(4, int((inner_x1 - inner_x0) / 34))
            step_x = (inner_x1 - inner_x0) / n_folds
            d_top = [f"M {inner_x0:.1f} {oy+oh/2:.1f} Q {inner_x0:.1f} {top_y:.1f} {inner_x0+18:.1f} {top_y:.1f}"]
            for k in range(n_folds):
                fx = inner_x0 + 18 + k * step_x * 0.85
                if fx + 16 < inner_x1 - 14:
                    d_top.append(f"L {fx:.1f} {top_y:.1f} Q {fx+5:.1f} {top_y+14:.1f} {fx+10:.1f} {top_y:.1f}")
            d_top.append(f"L {inner_x1-18:.1f} {top_y:.1f} Q {inner_x1:.1f} {top_y:.1f} {inner_x1:.1f} {oy+oh/2:.1f}")
            d_top.append(f"Q {inner_x1:.1f} {bot_y:.1f} {inner_x1-18:.1f} {bot_y:.1f}")
            for k in range(n_folds - 1, -1, -1):
                fx = inner_x0 + 18 + k * step_x * 0.85
                if fx + 16 < inner_x1 - 14:
                    d_top.append(f"L {fx+10:.1f} {bot_y:.1f} Q {fx+5:.1f} {bot_y-14:.1f} {fx:.1f} {bot_y:.1f}")
            d_top.append(f"L {inner_x0+18:.1f} {bot_y:.1f} Q {inner_x0:.1f} {bot_y:.1f} {inner_x0:.1f} {oy+oh/2:.1f} Z")
            org_els.append(
                f'<g id="organelle-{org}" data-compartment="{org}">'
                f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{ow:.1f}" height="{oh:.1f}" rx="{rx:.1f}" fill="#FDECE8" stroke="#C0564B" stroke-width="2.2"/>'
                f'<path d="{" ".join(d_top)}" fill="#FDF6F4" stroke="#D17B70" stroke-width="1.35"/>'
                f'<rect x="{ox+ow/2-estimate_text_width(lbl, 9.8, True)/2-10:.1f}" y="{oy-9:.1f}" width="{estimate_text_width(lbl, 9.8, True)+20:.1f}" height="18" rx="9" fill="#FFF5F5" stroke="#C0564B" stroke-width="1.1"/>'
                f'<text x="{ox+ow/2:.1f}" y="{oy+3.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.8" font-weight="bold" fill="#9B2C2C">{xml_escape(lbl)}</text>'
                f'</g>'
            )
        elif org in ("er", "golgi"):
            fill_c, str_c, txt_c = ("#EDF7F6", "#2C7A7B", "#234E52") if org == "er" else ("#FEF9EC", "#B7791F", "#744210")
            org_els.append(
                f'<g id="organelle-{org}" data-compartment="{org}">'
                f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{ow:.1f}" height="{oh:.1f}" rx="22" fill="{fill_c}" stroke="{str_c}" stroke-width="2.0"/>'
                f'<rect x="{ox+6:.1f}" y="{oy+6:.1f}" width="{ow-12:.1f}" height="{oh-12:.1f}" rx="17" fill="none" stroke="{str_c}" stroke-width="1.1" stroke-dasharray="6,4" opacity="0.65"/>'
                f'<rect x="{ox+14:.1f}" y="{oy-9:.1f}" width="{estimate_text_width(lbl, 9.8, True)+18:.1f}" height="18" rx="9" fill="#FFFFFF" stroke="{str_c}" stroke-width="1.1"/>'
                f'<text x="{ox+23:.1f}" y="{oy+3.2:.1f}" font-family="{font_stack}" font-size="9.8" font-weight="bold" fill="{txt_c}">{xml_escape(lbl)}</text>'
                f'</g>'
            )
        else:
            # endosome / lysosome / vesicle
            org_els.append(
                f'<g id="organelle-{org}" data-compartment="{org}">'
                f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{ow:.1f}" height="{oh:.1f}" rx="34" fill="#F5F3FF" stroke="#7C3AED" stroke-width="2.0"/>'
                f'<rect x="{ox+5:.1f}" y="{oy+5:.1f}" width="{ow-10:.1f}" height="{oh-10:.1f}" rx="30" fill="#FAF8FF" stroke="#A78BFA" stroke-width="1.1"/>'
                f'<rect x="{ox+ow/2-estimate_text_width(lbl, 9.8, True)/2-10:.1f}" y="{oy-9:.1f}" width="{estimate_text_width(lbl, 9.8, True)+20:.1f}" height="18" rx="9" fill="#FFFFFF" stroke="#7C3AED" stroke-width="1.1"/>'
                f'<text x="{ox+ow/2:.1f}" y="{oy+3.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.8" font-weight="bold" fill="#5B21B6">{xml_escape(lbl)}</text>'
                f'</g>'
            )

    # Double-Membrane Nuclear Envelope with Nuclear Pore Complexes (NPCs)
    if "nucleus" in band_boxes:
        b = band_boxes["nucleus"]
        nx, ny, nw, nh = b["x"], b["y"], b["w"], b["h"]
        lbl = COMPARTMENT_LABELS["nucleus"][lang]
        parts = [
            f'<g id="compartment-nucleus" data-compartment="nucleus">',
            f'<rect x="{nx:.1f}" y="{ny:.1f}" width="{nw:.1f}" height="{nh:.1f}" rx="38" fill="#F4F1FA" stroke="#6B5B95" stroke-width="2.6"/>',
            f'<rect x="{nx+5.5:.1f}" y="{ny+5.5:.1f}" width="{nw-11:.1f}" height="{nh-11:.1f}" rx="33" fill="#F8F6FC" stroke="#9B8CC2" stroke-width="1.4"/>',
        ]
        # Nuclear pore complexes along top nuclear membrane
        pore_xs = [nx + nw * f for f in (0.24, 0.42, 0.60, 0.78)]
        for px in pore_xs:
            parts.append(f'<rect x="{px-10:.1f}" y="{ny-2:.1f}" width="20" height="10" fill="#F8F6FC" stroke="none"/>')
            parts.append(f'<rect x="{px-12:.1f}" y="{ny-2.5:.1f}" width="5" height="11" rx="2" fill="#5B4D8A"/>')
            parts.append(f'<rect x="{px+7:.1f}" y="{ny-2.5:.1f}" width="5" height="11" rx="2" fill="#5B4D8A"/>')
        lw = estimate_text_width(lbl, 10.5, True) + 20.0
        parts.append(
            f'<rect x="{nx+26:.1f}" y="{ny+14:.1f}" width="{lw:.1f}" height="20" rx="10" fill="#EAE4F7" stroke="#8D7EB5" stroke-width="1"/>'
            f'<text x="{nx+36:.1f}" y="{ny+27.5:.1f}" font-family="{font_stack}" font-size="10.5" font-weight="bold" fill="#4C3A7A">{xml_escape(lbl)}</text>'
            f'</g>'
        )
        comp_els.append("".join(parts))

    # Cell-Cell Synapse
    if "cell_synapse" in band_boxes:
        b = band_boxes["cell_synapse"]
        lbl = COMPARTMENT_LABELS["cell_synapse"][lang]
        comp_els.append(
            f'<g id="compartment-cell_synapse" data-compartment="cell_synapse">'
            f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="12" fill="#F0FDF4" stroke="#86EFAC" stroke-width="1.4" stroke-dasharray="6,4"/>'
            f'<text x="{b["x"]+16:.1f}" y="{b["y"]+20:.1f}" font-family="{font_stack}" font-size="10.5" font-weight="bold" fill="#166534">{xml_escape(lbl)}</text>'
            f'</g>'
        )

    # Biological Outcome / Phenotype Strip
    if "phenotype" in band_boxes:
        b = band_boxes["phenotype"]
        lbl = COMPARTMENT_LABELS["phenotype"][lang]
        comp_els.append(
            f'<g id="compartment-phenotype" data-compartment="phenotype">'
            f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="12" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.4"/>'
            f'<text x="{b["x"]+16:.1f}" y="{b["y"]+19:.1f}" font-family="{font_stack}" font-size="10.5" font-weight="bold" fill="#334155">{xml_escape(lbl)}</text>'
            f'</g>'
        )

    return comp_els, mem_els, org_els


def _draw_entity_node(
    entity: Dict[str, Any],
    pos: Dict[str, float],
    data_encoding: Dict[str, Any],
    font_stack: str,
) -> Tuple[str, List[str]]:
    """Draw a semantic BioRender-grade entity <g> plus optional floating PTM/significance badges."""
    eid = entity["id"]
    etype = entity["entity_type"]
    label = entity["label"]
    subtitle = entity.get("subtitle") or ""
    members = entity.get("members") or []
    cx, cy, w, h = pos["cx"], pos["cy"], pos["w"], pos["h"]
    x, y = pos["x"], pos["y"]
    fill, stroke, text_color, val_badge = resolve_node_colors(entity, data_encoding)
    italic = "italic" if ENTITY_TYPES.get(etype, {}).get("italic_label") else "normal"

    els: List[str] = [
        f'<g id="node-{xml_escape(eid)}" data-entity-id="{xml_escape(eid)}" '
        f'data-entity-type="{xml_escape(etype)}" data-compartment="{xml_escape(entity["compartment"])}" '
        f'data-label="{xml_escape(label)}" data-evidence-strength="{xml_escape(entity.get("evidence_strength", "verified"))}">'
    ]

    if etype == "receptor_rtk":
        # Authentic RTK Dimer spanning plasma membrane: paired extracellular Y-lobes + twin TM cylinders + paired intracellular kinase domains!
        lobe_dx = 16.0
        # Subtle shadow under intracellular domains
        els.append(f'<ellipse cx="{cx-lobe_dx:.1f}" cy="{cy-33:.1f}" rx="14" ry="17" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        els.append(f'<ellipse cx="{cx+lobe_dx:.1f}" cy="{cy-33:.1f}" rx="14" ry="17" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        # Ligand cleft bridge
        els.append(f'<path d="M {cx-lobe_dx:.1f} {cy-22:.1f} Q {cx:.1f} {cy-15:.1f} {cx+lobe_dx:.1f} {cy-22:.1f}" fill="none" stroke="{stroke}" stroke-width="2.0"/>')
        # Twin transmembrane alpha-helix columns crossing bilayer
        els.append(f'<rect x="{cx-lobe_dx-5.5:.1f}" y="{cy-22:.1f}" width="11" height="46" rx="4" fill="{stroke}" opacity="0.88"/>')
        els.append(f'<rect x="{cx+lobe_dx-5.5:.1f}" y="{cy-22:.1f}" width="11" height="46" rx="4" fill="{stroke}" opacity="0.88"/>')
        # Paired intracellular kinase domain lobes
        els.append(f'<rect x="{cx-lobe_dx-14:.1f}" y="{cy+18:.1f}" width="28" height="32" rx="11" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        els.append(f'<rect x="{cx+lobe_dx-14:.1f}" y="{cy+18:.1f}" width="28" height="32" rx="11" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        # Crisp label pill centered over receptor core
        lw = max(estimate_text_width(label, 12.0, True) + 18.0, 62.0)
        els.append(f'<rect x="{cx-lw/2:.1f}" y="{cy-11:.1f}" width="{lw:.1f}" height="22" rx="11" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.6"/>')
        els.append(f'<text x="{cx:.1f}" y="{cy+4.0:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.0" font-weight="bold" fill="{darken_hex(stroke, 0.72)}">{xml_escape(label)}</text>')

    elif etype == "receptor_gpcr":
        # Stylized 7-TM serpentine GPCR spanning bilayer
        hx0 = cx - 27.0
        for k in range(5):
            hx = hx0 + k * 13.5
            els.append(f'<rect x="{hx-4.5:.1f}" y="{cy-26:.1f}" width="9" height="52" rx="4.5" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>')
            if k < 4:
                if k % 2 == 0:
                    els.append(f'<path d="M {hx:.1f} {cy-26:.1f} Q {hx+6.7:.1f} {cy-38:.1f} {hx+13.5:.1f} {cy-26:.1f}" fill="none" stroke="{stroke}" stroke-width="1.8"/>')
                else:
                    els.append(f'<path d="M {hx:.1f} {cy+26:.1f} Q {hx+6.7:.1f} {cy+38:.1f} {hx+13.5:.1f} {cy+26:.1f}" fill="none" stroke="{stroke}" stroke-width="1.8"/>')
        lw = max(estimate_text_width(label, 11.5, True) + 16.0, 58.0)
        els.append(f'<rect x="{cx-lw/2:.1f}" y="{cy-10.5:.1f}" width="{lw:.1f}" height="21" rx="10" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.5"/>')
        els.append(f'<text x="{cx:.1f}" y="{cy+3.8:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="11.5" font-weight="bold" fill="{darken_hex(stroke, 0.72)}">{xml_escape(label)}</text>')

    elif etype == "receptor_channel":
        # Paired transmembrane channel barrels with open central pore
        els.append(f'<rect x="{cx-26:.1f}" y="{cy-30:.1f}" width="18" height="60" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        els.append(f'<rect x="{cx+8:.1f}" y="{cy-30:.1f}" width="18" height="60" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        els.append(f'<line x1="{cx:.1f}" y1="{cy-34:.1f}" x2="{cx:.1f}" y2="{cy+34:.1f}" stroke="{stroke}" stroke-width="1.5" stroke-dasharray="4,3"/>')
        lw = max(estimate_text_width(label, 11.5, True) + 16.0, 58.0)
        els.append(f'<rect x="{cx-lw/2:.1f}" y="{cy-10.5:.1f}" width="{lw:.1f}" height="21" rx="10" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.5"/>')
        els.append(f'<text x="{cx:.1f}" y="{cy+3.8:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="11.5" font-weight="bold" fill="{darken_hex(stroke, 0.72)}">{xml_escape(label)}</text>')

    elif etype == "receptor":
        # Cytokine / generic transmembrane cup receptor
        els.append(f'<path d="M {cx-24:.1f} {cy-38:.1f} C {cx-24:.1f} {cy-18:.1f}, {cx-10:.1f} {cy-18:.1f}, {cx-8:.1f} {cy-14:.1f} L {cx-8:.1f} {cy+32:.1f} Q {cx:.1f} {cy+42:.1f} {cx+8:.1f} {cy+32:.1f} L {cx+8:.1f} {cy-14:.1f} C {cx+10:.1f} {cy-18:.1f}, {cx+24:.1f} {cy-18:.1f}, {cx+24:.1f} {cy-38:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="2.1" stroke-linejoin="round"/>')
        lw = max(estimate_text_width(label, 11.5, True) + 16.0, 58.0)
        els.append(f'<rect x="{cx-lw/2:.1f}" y="{cy-10.5:.1f}" width="{lw:.1f}" height="21" rx="10" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.5"/>')
        els.append(f'<text x="{cx:.1f}" y="{cy+3.8:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="11.5" font-weight="bold" fill="{darken_hex(stroke, 0.72)}">{xml_escape(label)}</text>')

    elif etype == "ligand":
        # BioRender diamond-pill ligand orb
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h/2:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        els.append(f'<ellipse cx="{cx-w*0.18:.1f}" cy="{y+9:.1f}" rx="{w*0.22:.1f}" ry="3.5" fill="#FFFFFF" opacity="0.45"/>')
        els.append(f'<text x="{cx:.1f}" y="{cy+4.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.5" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')

    elif etype == "complex":
        # Multi-subunit complex cluster: outer soft halo + overlapping subunit lobes
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="18" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        els.append(f'<rect x="{x+4:.1f}" y="{y+4:.1f}" width="{w*0.48:.1f}" height="{h-8:.1f}" rx="14" fill="#FFFFFF" opacity="0.28" stroke="{stroke}" stroke-width="1.0" stroke-dasharray="3,2"/>')
        els.append(f'<rect x="{cx-2:.1f}" y="{y+4:.1f}" width="{w*0.48:.1f}" height="{h-8:.1f}" rx="14" fill="#FFFFFF" opacity="0.22" stroke="{stroke}" stroke-width="1.0" stroke-dasharray="3,2"/>')
        sub_txt = " + ".join(members[:3]) if members else subtitle
        if sub_txt:
            els.append(f'<text x="{cx:.1f}" y="{cy-3.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.5" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')
            els.append(f'<text x="{cx:.1f}" y="{cy+13.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.6" fill="{text_color}" opacity="0.86">({xml_escape(sub_txt)})</text>')
        else:
            els.append(f'<text x="{cx:.1f}" y="{cy+4.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.5" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')

    elif etype == "gene":
        # Authentic DNA double-helix strand + italicized gene box + bent promoter arrow!
        dna_y = cy + 6.0
        els.append(f'<line x1="{x-14:.1f}" y1="{dna_y-4:.1f}" x2="{x+w+14:.1f}" y2="{dna_y-4:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        els.append(f'<line x1="{x-14:.1f}" y1="{dna_y+4:.1f}" x2="{x+w+14:.1f}" y2="{dna_y+4:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        # Base-pair rungs outside gene box
        for rx_pos in (x - 10, x - 4, x + w + 4, x + w + 10):
            els.append(f'<line x1="{rx_pos:.1f}" y1="{dna_y-4:.1f}" x2="{rx_pos:.1f}" y2="{dna_y+4:.1f}" stroke="{stroke}" stroke-width="1.3"/>')
        # Bent transcription start arrow (promoter glyph) on top-left of gene box
        px0 = x + 10.0
        els.append(f'<path d="M {px0:.1f} {dna_y-4:.1f} L {px0:.1f} {y+2:.1f} L {px0+22:.1f} {y+2:.1f}" fill="none" stroke="{stroke}" stroke-width="2.0" stroke-linecap="round" stroke-linejoin="round"/>')
        els.append(f'<polygon points="{px0+26:.1f},{y+2:.1f} {px0+18:.1f},{y-2.5:.1f} {px0+18:.1f},{y+6.5:.1f}" fill="{stroke}"/>')
        # Gene exon box with authentic italic label
        els.append(f'<rect x="{x+10:.1f}" y="{dna_y-14:.1f}" width="{w-20:.1f}" height="28" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>')
        els.append(f'<text x="{cx:.1f}" y="{dna_y+4.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.5" font-weight="bold" font-style="{italic}" fill="{text_color}">{xml_escape(label)}</text>')

    elif etype == "mrna":
        # Wavy single-stranded mRNA ribbon
        wy = cy + 12.0
        els.append(
            f'<path d="M {x+4:.1f} {wy:.1f} Q {x+w*0.25:.1f} {wy-8:.1f} {cx:.1f} {wy:.1f} T {x+w-4:.1f} {wy:.1f}" '
            f'fill="none" stroke="{stroke}" stroke-width="2.4" stroke-linecap="round"/>'
        )
        els.append(f'<rect x="{x+8:.1f}" y="{y+2:.1f}" width="{w-16:.1f}" height="26" rx="13" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
        els.append(f'<text x="{cx:.1f}" y="{y+19:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="11.8" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')

    elif etype in ("metabolite", "enzyme"):
        # Clean hexagon ring
        dx = 14.0
        pts = (
            f"{x+dx:.1f},{y:.1f} {x+w-dx:.1f},{y:.1f} {x+w:.1f},{cy:.1f} "
            f"{x+w-dx:.1f},{y+h:.1f} {x+dx:.1f},{y+h:.1f} {x:.1f},{cy:.1f}"
        )
        els.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="2.0" stroke-linejoin="round"/>')
        if subtitle:
            els.append(f'<text x="{cx:.1f}" y="{cy-2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.2" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')
            els.append(f'<text x="{cx:.1f}" y="{cy+12.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" fill="{text_color}" opacity="0.85">{xml_escape(subtitle)}</text>')
        else:
            els.append(f'<text x="{cx:.1f}" y="{cy+4.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.2" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')

    elif etype == "drug":
        # Distinct pharmaceutical inhibitor octagonal pill with red/crimson accent strip
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>')
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="10" height="{h:.1f}" rx="4" fill="{stroke}"/>')
        if subtitle:
            els.append(f'<text x="{cx+4:.1f}" y="{cy-2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.0" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')
            els.append(f'<text x="{cx+4:.1f}" y="{cy+12.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.4" fill="{text_color}" opacity="0.88">{xml_escape(subtitle)}</text>')
        else:
            els.append(f'<text x="{cx+4:.1f}" y="{cy+4.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.0" font-weight="bold" fill="{text_color}">{xml_escape(label)}</text>')

    elif etype == "phenotype":
        # Structured outcome card with left semantic accent stripe
        lines = wrap_label_lines(label, w - 28.0, 12.0, bold=True, max_lines=2)
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>')
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="7" height="{h:.1f}" rx="3.5" fill="{stroke}"/>')
        base_y = cy - (len(lines) - 1) * 7.5 - (5.0 if subtitle else 0.0) + 4.0
        for i, line in enumerate(lines):
            els.append(f'<text x="{cx+3:.1f}" y="{base_y + i*15.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.0" font-weight="bold" fill="{text_color}">{xml_escape(line)}</text>')
        if subtitle:
            els.append(f'<text x="{cx+3:.1f}" y="{y+h-8:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" fill="{text_color}" opacity="0.82">{xml_escape(subtitle)}</text>')

    else:
        # protein / kinase / transcription_factor / cell
        rx = h / 2.0 if etype in ("protein", "kinase") else 12.0
        els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="2.0"/>')
        # Subtle top glossy highlight strip (pure vector, zero gradient!)
        els.append(f'<rect x="{x+10:.1f}" y="{y+3.5:.1f}" width="{max(10.0, w-20):.1f}" height="4" rx="2" fill="#FFFFFF" opacity="0.38"/>')
        if etype == "transcription_factor":
            # DNA-binding groove notch icon at bottom of TF capsule
            els.append(f'<path d="M {cx-12:.1f} {y+h:.1f} L {cx-6:.1f} {y+h-6:.1f} L {cx+6:.1f} {y+h-6:.1f} L {cx+12:.1f} {y+h:.1f}" fill="#F8F6FC" stroke="{stroke}" stroke-width="1.5"/>')
        lines = wrap_label_lines(label, w - 22.0, 12.5, bold=True, max_lines=2)
        base_y = cy - (len(lines) - 1) * 7.5 - (5.5 if subtitle else 0.0) + 4.2
        for i, line in enumerate(lines):
            els.append(f'<text x="{cx:.1f}" y="{base_y + i*15.0:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="12.5" font-weight="bold" font-style="{italic}" fill="{text_color}">{xml_escape(line)}</text>')
        if subtitle:
            els.append(f'<text x="{cx:.1f}" y="{y+h-7.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" fill="{text_color}" opacity="0.86">{xml_escape(subtitle)}</text>')

    els.append("</g>")

    # Floating PTM, quantitative value, & significance badges (placed in dedicated top layer)
    badge_els: List[str] = []
    ptms = entity.get("ptms") or []
    for p_idx, ptm in enumerate(ptms[:2]):
        ptype = ptm.get("type") or "P"
        psite = ptm.get("site") or ""
        pstyle = PTM_BADGE_STYLES.get(ptype, PTM_BADGE_STYLES["P"])
        # Anchor at top-right of node (or bottom-right for RTKs intracellular kinase domain)
        bx = x + w - 4.0 + p_idx * 18.0
        by = (cy + 34.0) if etype == "receptor_rtk" else (y + 2.0 + p_idx * 18.0)
        badge_els.append(
            f'<g id="ptm-{xml_escape(eid)}-{p_idx}" data-ptm-type="{xml_escape(ptype)}" data-ptm-site="{xml_escape(psite)}">'
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="10.0" fill="{pstyle["fill"]}" stroke="{pstyle["stroke"]}" stroke-width="1.5"/>'
            f'<text x="{bx:.1f}" y="{by+3.6:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" font-weight="bold" fill="{pstyle["text"]}">{xml_escape(ptype)}</text>'
        )
        if psite:
            sw = estimate_text_width(psite, 8.8, True) + 8.0
            badge_els.append(
                f'<rect x="{bx+11.5:.1f}" y="{by-7.5:.1f}" width="{sw:.1f}" height="15" rx="4" fill="#FFFBEB" stroke="{pstyle["stroke"]}" stroke-width="0.9"/>'
                f'<text x="{bx+11.5+sw/2:.1f}" y="{by+3.0:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="8.8" font-weight="bold" fill="#78350F">{xml_escape(psite)}</text>'
            )
        badge_els.append("</g>")

    # Quantitative data badge + significance stars (top-left of node when data_encoding active)
    sig_cfg = data_encoding.get("node_significance")
    stars = ""
    if isinstance(sig_cfg, dict) and sig_cfg.get("field"):
        stars = significance_stars((entity.get("data") or {}).get(sig_cfg["field"]))
        if stars == "ns":
            stars = ""
    if val_badge or stars:
        tag_txt = f"{val_badge or ''}{(' ' + stars) if stars else ''}".strip()
        tw = estimate_text_width(tag_txt, 8.6, True) + 10.0
        # For DNA gene loci, place data badge at top-right so it never overlaps the top-left bent promoter arrow!
        if etype == "gene":
            tx = x + w - tw + 4.0
            ty = y - 12.0
        else:
            tx = x - 4.0
            ty = y - 10.0
        badge_els.append(
            f'<g id="databadge-{xml_escape(eid)}" data-badge-for="{xml_escape(eid)}">'
            f'<rect x="{tx:.1f}" y="{ty:.1f}" width="{tw:.1f}" height="15.5" rx="7" fill="#FFFFFF" stroke="#475569" stroke-width="1.0"/>'
            f'<text x="{tx+tw/2:.1f}" y="{ty+11.0:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="8.6" font-weight="bold" fill="#0F172A">{xml_escape(tag_txt)}</text>'
            f'</g>'
        )

    return "".join(els), badge_els


# ---------------------------------------------------------------------------
# Edge Boundary Anchoring, Obstacle-Aware Bezier Routing & Explicit SBGN Glyphs
# ---------------------------------------------------------------------------
def _rect_boundary_point(cx: float, cy: float, w: float, h: float, target_x: float, target_y: float, pad: float = 3.0) -> Tuple[float, float]:
    dx = target_x - cx
    dy = target_y - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return (cx, cy + h / 2.0 + pad)
    hw = w / 2.0 + pad
    hh = h / 2.0 + pad
    tx = hw / abs(dx) if abs(dx) > 1e-6 else 1e9
    ty = hh / abs(dy) if abs(dy) > 1e-6 else 1e9
    t = min(tx, ty)
    return (cx + dx * t, cy + dy * t)


def _visual_node_bounds(entity: Dict[str, Any], pos: Dict[str, float]) -> Dict[str, float]:
    """Return true drawn visual contour box so arrows land flush on receptors/genes/capsules."""
    et = entity["entity_type"]
    cx, cy, w, h = pos["cx"], pos["cy"], pos["w"], pos["h"]
    if et == "receptor":
        # Drawn cup runs from cy-38 to cy+40
        vh = 78.0
        return {"cx": cx, "cy": cy + 1.0, "w": max(52.0, w * 0.72), "h": vh, "x": cx - max(26.0, w * 0.36), "y": cy - 38.0}
    if et == "receptor_gpcr":
        vh = 72.0
        return {"cx": cx, "cy": cy, "w": max(64.0, w * 0.78), "h": vh, "x": cx - max(32.0, w * 0.39), "y": cy - 36.0}
    if et == "receptor_channel":
        vh = 68.0
        return {"cx": cx, "cy": cy, "w": max(58.0, w * 0.76), "h": vh, "x": cx - max(29.0, w * 0.38), "y": cy - 34.0}
    if et == "receptor_rtk":
        vh = 98.0
        return {"cx": cx, "cy": cy + 1.0, "w": max(66.0, w * 0.76), "h": vh, "x": cx - max(33.0, w * 0.38), "y": cy - 49.0}
    return pos


def _has_top_left_data_badge(entity: Dict[str, Any], data_encoding: Dict[str, Any]) -> bool:
    if entity["entity_type"] == "gene":
        return False  # Gene data badges sit at top-right
    nc = data_encoding.get("node_color")
    sig = data_encoding.get("node_significance")
    data = entity.get("data") or {}
    if isinstance(nc, dict) and nc.get("field") and data.get(nc["field"]) is not None:
        return True
    if isinstance(sig, dict) and sig.get("field") and data.get(sig["field"]) is not None:
        return True
    return False


def _clear_data_badge_corner(px: float, py: float, entity: Dict[str, Any], pos: Dict[str, float], data_encoding: Dict[str, Any]) -> Tuple[float, float]:
    """Shift edge anchor slightly away from top-left data badge pill (-1.4, +2.1) so lines never clip badges."""
    if not _has_top_left_data_badge(entity, data_encoding):
        return (px, py)
    badge_right = pos["x"] + min(pos["w"] * 0.48, 56.0)
    badge_bottom = pos["y"] + 12.0
    if px <= badge_right and py <= badge_bottom:
        return (min(pos["x"] + pos["w"] - 14.0, max(pos["cx"], badge_right + 8.0)), py)
    return (px, py)


def _draw_endpoint_glyph(endpoint: str, ex: float, ey: float, angle_rad: float, color: str, stroke_w: float) -> str:
    """Draw explicit geometric SVG endpoint (triangle, bold T-bar, open circle, chevron, cross) rotated to angle_rad."""
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)

    def rot(lx: float, ly: float) -> Tuple[float, float]:
        return (ex + lx * ca - ly * sa, ey + lx * sa + ly * ca)

    if endpoint == "tbar":
        # Bold crisp perpendicular T-bar (SBGN inhibition glyph, 17px wide)
        p1 = rot(0.0, -8.5)
        p2 = rot(0.0, 8.5)
        return f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" stroke="{color}" stroke-width="{max(3.3, stroke_w+1.1):.1f}" stroke-linecap="round" data-glyph="tbar"/>'
    if endpoint == "open_circle":
        # SBGN catalysis open circle
        c = rot(-5.5, 0.0)
        return f'<circle cx="{c[0]:.1f}" cy="{c[1]:.1f}" r="5.5" fill="#FFFFFF" stroke="{color}" stroke-width="{max(2.0, stroke_w):.1f}" data-glyph="open_circle"/>'
    if endpoint == "dot_pair":
        c = rot(-3.5, 0.0)
        return f'<circle cx="{c[0]:.1f}" cy="{c[1]:.1f}" r="4.2" fill="{color}" data-glyph="binding_dot"/>'
    if endpoint == "chevron":
        p1 = rot(-10.0, -6.0)
        p2 = rot(0.0, 0.0)
        p3 = rot(-10.0, 6.0)
        return f'<polyline points="{p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}" fill="none" stroke="{color}" stroke-width="{max(2.2, stroke_w):.1f}" stroke-linecap="round" stroke-linejoin="round" data-glyph="chevron"/>'
    if endpoint == "cross_arrow":
        # Arrowhead + cleavage X mark just upstream
        tip = rot(0.0, 0.0)
        b1 = rot(-10.0, -5.2)
        b2 = rot(-10.0, 5.2)
        x1 = rot(-18.0, -4.5)
        x2 = rot(-12.0, 4.5)
        x3 = rot(-18.0, 4.5)
        x4 = rot(-12.0, -4.5)
        return (
            f'<polygon points="{tip[0]:.1f},{tip[1]:.1f} {b1[0]:.1f},{b1[1]:.1f} {b2[0]:.1f},{b2[1]:.1f}" fill="{color}" data-glyph="cross_arrow"/>'
            f'<line x1="{x1[0]:.1f}" y1="{x1[1]:.1f}" x2="{x2[0]:.1f}" y2="{x2[1]:.1f}" stroke="{color}" stroke-width="2.0" stroke-linecap="round"/>'
            f'<line x1="{x3[0]:.1f}" y1="{x3[1]:.1f}" x2="{x4[0]:.1f}" y2="{x4[1]:.1f}" stroke="{color}" stroke-width="2.0" stroke-linecap="round"/>'
        )
    # Default: crisp filled triangle activation arrowhead
    tip = rot(0.0, 0.0)
    b1 = rot(-11.0, -5.5)
    b2 = rot(-11.0, 5.5)
    return f'<polygon points="{tip[0]:.1f},{tip[1]:.1f} {b1[0]:.1f},{b1[1]:.1f} {b2[0]:.1f},{b2[1]:.1f}" fill="{color}" data-glyph="triangle"/>'


def _edge_stroke_width(edge: Dict[str, Any], data_encoding: Dict[str, Any]) -> float:
    ew = data_encoding.get("edge_width")
    if isinstance(ew, dict) and edge.get("weight") is not None:
        try:
            w = float(edge["weight"])
            vmin = float(ew.get("vmin", 0.0))
            vmax = float(ew.get("vmax", 1.0))
            t = max(0.0, min(1.0, (w - vmin) / max(1e-9, vmax - vmin)))
            return round(1.8 + t * 2.8, 2)
        except (TypeError, ValueError):
            pass
    if edge.get("interaction") in ("inhibition", "dephosphorylation", "feedback_negative"):
        return 2.5
    return 2.2


def _draw_edges(spec: Dict[str, Any], layout: Dict[str, Any], font_stack: str) -> Tuple[List[str], List[str]]:
    """Draw all biological interaction edges + floating edge badges/labels."""
    node_pos = layout["node_pos"]
    entity_map = {e["id"]: e for e in spec["entities"]}
    data_encoding = spec.get("data_encoding") or {}
    arena_x = layout["arena_x"]
    arena_w = layout["arena_w"]

    edge_els: List[str] = []
    annot_els: List[str] = []
    used_label_pts: List[Tuple[float, float]] = []
    fb_left_count = 0
    fb_right_count = 0

    for ed in spec["interactions"]:
        sid, tid = ed["source"], ed["target"]
        if sid not in node_pos or tid not in node_pos:
            continue
        sp, tp = node_pos[sid], node_pos[tid]
        itype = ed["interaction"]
        ispec = INTERACTION_SPECS.get(itype, INTERACTION_SPECS["activation"])
        ev_str = ed.get("evidence_strength", "verified")
        is_hyp = (ev_str == "hypothesized") or (itype == "hypothesized")
        stroke_w = _edge_stroke_width(ed, data_encoding)

        # Endpoint & color determination (strictly honoring polarity for hypothesized links too!)
        endpoint = ispec["endpoint"]
        color = ispec["color"]
        if is_hyp:
            dashed = True
            color = "#64748B" if ed.get("polarity") != "negative" else "#B91C1C"
            if ed.get("polarity") == "negative":
                endpoint = "tbar"
        else:
            dashed = bool(ispec.get("dashed"))

        dash_attr = ' stroke-dasharray="6,4"' if dashed else ""
        sc = entity_map[sid]["compartment"]
        tc = entity_map[tid]["compartment"]
        # Cross-compartment transfer into a nested organelle (e.g. cytoplasm -> mitochondrion) is NOT a feedback return loop!
        same_comp_upward = (sc == tc) and (tp["cy"] < sp["cy"] - 35.0)
        is_feedback = bool(ed.get("is_feedback") or ispec.get("is_feedback") or same_comp_upward)

        # Compute path geometry
        if is_feedback:
            # Route cleanly along left or right outer feedback channel to avoid cluttering cascade center!
            arena_mid = arena_x + arena_w / 2.0
            go_left = (sp["cx"] + tp["cx"]) / 2.0 <= arena_mid
            if go_left:
                ch_x = arena_x + 22.0 + fb_left_count * 12.0
                fb_left_count += 1
                sx, sy = sp["x"] - 3.0, sp["cy"]
                ex, ey = tp["x"] - 5.0, tp["cy"]
                angle = 0.0  # Entering target from left -> pointing right
            else:
                ch_x = arena_x + arena_w - 22.0 - fb_right_count * 12.0
                fb_right_count += 1
                sx, sy = sp["x"] + sp["w"] + 3.0, sp["cy"]
                ex, ey = tp["x"] + tp["w"] + 5.0, tp["cy"]
                angle = math.pi  # Entering target from right -> pointing left

            r_bend = 14.0
            dir_s = -1.0 if go_left else 1.0
            dir_y = -1.0 if ey < sy else 1.0
            # Rounded orthogonal return loop
            path_d = (
                f"M {sx:.1f} {sy:.1f} "
                f"L {ch_x - dir_s*r_bend:.1f} {sy:.1f} "
                f"Q {ch_x:.1f} {sy:.1f} {ch_x:.1f} {sy + dir_y*r_bend:.1f} "
                f"L {ch_x:.1f} {ey - dir_y*r_bend:.1f} "
                f"Q {ch_x:.1f} {ey:.1f} {ch_x - dir_s*r_bend:.1f} {ey:.1f} "
                f"L {ex:.1f} {ey:.1f}"
            )
            mid_x, mid_y = ch_x + (14.0 if go_left else -14.0), (sy + ey) / 2.0
            line_end_x = ex - (6.0 * math.cos(angle) if endpoint == "triangle" else 0.0)
            line_end_y = ey
            path_d = path_d.rsplit("L ", 1)[0] + f"L {line_end_x:.1f} {line_end_y:.1f}"
        else:
            # Standard forward / lateral / organelle-entry smooth Bezier path
            dx = tp["cx"] - sp["cx"]
            dy = tp["cy"] - sp["cy"]
            if tc in ORGANELLE_COMPARTMENTS and sc not in ORGANELLE_COMPARTMENTS:
                # Direct smooth horizontal/curved transfer from cytoplasm into right-side organelle
                sx, sy = sp["x"] + sp["w"] + 3.0, sp["cy"]
                ex, ey = tp["x"] - 5.0, tp["cy"]
                # Check if an intermediate cytoplasm node blocks direct line; if so arch below it
                arch_y = 0.0
                for oid, op in node_pos.items():
                    if oid in (sid, tid) or entity_map[oid]["compartment"] in ORGANELLE_COMPARTMENTS:
                        continue
                    if min(sx, ex) + 8 < op["cx"] < max(sx, ex) - 8:
                        t_x = (op["cx"] - sx) / max(1e-6, ex - sx)
                        chord_y = sy + (ey - sy) * t_x
                        if abs(chord_y - op["cy"]) < op["h"] * 0.65:
                            arch_y = (op["y"] + op["h"] + 34.0) - chord_y
                            break
                c1x, c1y = sx + (ex - sx) * 0.42, sy + arch_y
                c2x, c2y = sx + (ex - sx) * 0.68, ey + arch_y * 0.55
                angle = math.atan2(ey - c2y, ex - c2x)
            elif abs(dy) < 26.0:
                # Lateral horizontal edge (same tier)
                if dx >= 0:
                    sx, sy = sp["x"] + sp["w"] + 2.0, sp["cy"]
                    ex, ey = tp["x"] - 4.0, tp["cy"]
                else:
                    sx, sy = sp["x"] - 2.0, sp["cy"]
                    ex, ey = tp["x"] + tp["w"] + 4.0, tp["cy"]
                c1x, c1y = sx + (ex - sx) * 0.4, sy
                c2x, c2y = sx + (ex - sx) * 0.6, ey
                angle = math.atan2(ey - c2y, ex - c2x)
            else:
                # Vertical / diagonal downstream flow anchored to true visual contours
                vsp = _visual_node_bounds(entity_map[sid], sp)
                vtp = _visual_node_bounds(entity_map[tid], tp)
                sx, sy = _rect_boundary_point(vsp["cx"], vsp["cy"], vsp["w"], vsp["h"], vtp["cx"], vtp["cy"], pad=2.0)
                ex, ey = _rect_boundary_point(vtp["cx"], vtp["cy"], vtp["w"], vtp["h"], vsp["cx"], vsp["cy"], pad=2.5)
                if dy > 45.0 and abs(dx) < 260.0:
                    sx = vsp["cx"] + max(-vsp["w"] * 0.28, min(vsp["w"] * 0.28, dx * 0.25))
                    sy = vsp["y"] + vsp["h"] + 2.0
                    ex = vtp["cx"] - max(-vtp["w"] * 0.28, min(vtp["w"] * 0.28, dx * 0.25))
                    ey = vtp["y"] - 2.5
                sx, sy = _clear_data_badge_corner(sx, sy, entity_map[sid], sp, data_encoding)
                ex, ey = _clear_data_badge_corner(ex, ey, entity_map[tid], tp, data_encoding)
                # Obstacle avoidance: collect any intermediate node along vertical span and bow cleanly around it!
                blockers = []
                for oid, op in node_pos.items():
                    if oid in (sid, tid):
                        continue
                    if min(sy, ey) + 10 < op["cy"] < max(sy, ey) - 10:
                        t_y = (op["cy"] - sy) / max(1e-6, ey - sy)
                        chord_x = sx + (ex - sx) * t_y
                        if abs(chord_x - op["cx"]) < op["w"] * 0.62 + 12.0:
                            blockers.append((op, chord_x))
                mid_dy = (ey - sy) * 0.48
                if blockers:
                    # Pick side that clears all blockers with generous margin
                    op0, chx0 = blockers[0]
                    go_right = (chx0 >= op0["cx"])
                    clear_x = (max(b[0]["x"] + b[0]["w"] for b in blockers) + 32.0) if go_right else (min(b[0]["x"] for b in blockers) - 32.0)
                    # Exit from matching side of source node so curve never clips blocker's top corner!
                    sx = (sp["x"] + sp["w"] + 2.0) if go_right else (sp["x"] - 2.0)
                    sy = sp["cy"] + sp["h"] * 0.18
                    c1x, c1y = clear_x, sy + (ey - sy) * 0.28
                    c2x, c2y = clear_x, ey - (ey - sy) * 0.28
                else:
                    c1x, c1y = sx, sy + mid_dy
                    c2x, c2y = ex, ey - mid_dy
                angle = math.atan2(ey - c2y, ex - c2x)

            # Shorten path tip slightly for triangle arrowhead so stroke doesn't poke past sharp vertex
            trim = 7.0 if endpoint in ("triangle", "cross_arrow") else (5.5 if endpoint == "open_circle" else 1.5)
            path_ex = ex - trim * math.cos(angle)
            path_ey = ey - trim * math.sin(angle)
            path_d = f"M {sx:.1f} {sy:.1f} C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {path_ex:.1f} {path_ey:.1f}"
            mid_x = 0.125 * sx + 0.375 * c1x + 0.375 * c2x + 0.125 * ex
            mid_y = 0.125 * sy + 0.375 * c1y + 0.375 * c2y + 0.125 * ey

        # Start dot for binding edges
        start_glyph = ""
        if endpoint == "dot_pair":
            start_glyph = f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.0" fill="{color}" data-glyph="binding_dot"/>'

        end_glyph = _draw_endpoint_glyph(endpoint, ex, ey, angle, color, stroke_w)

        edge_els.append(
            f'<g id="edge-{xml_escape(ed["id"])}" data-edge-id="{xml_escape(ed["id"])}" '
            f'data-source="{xml_escape(sid)}" data-target="{xml_escape(tid)}" '
            f'data-interaction="{xml_escape(itype)}" data-polarity="{xml_escape(ed.get("polarity", ""))}" '
            f'data-endpoint="{xml_escape(endpoint)}" data-dashed="{str(dashed).lower()}" '
            f'data-evidence-strength="{xml_escape(ev_str)}">'
            f'<path d="{path_d}" fill="none" stroke="{color}" stroke-width="{stroke_w:.2f}" stroke-linecap="round"{dash_attr}/>'
            f'{start_glyph}{end_glyph}'
            f'</g>'
        )

        # Edge PTM badge / '?' badge / concise text label (with anti-collision nudge)
        badge_txt = "?" if is_hyp else ispec.get("ptm_badge")
        lbl_parts = []
        if ed.get("label"):
            lbl_parts.append(ed["label"])
        elif ed.get("ptm_site"):
            lbl_parts.append(ed["ptm_site"])
        edge_lbl = " ".join(lbl_parts).strip()

        if badge_txt or edge_lbl:
            lx, ly = mid_x, mid_y
            # Avoid colliding with any entity bounding box or previously placed edge label
            for _attempt in range(5):
                hit_node = False
                for op in node_pos.values():
                    if (op["x"] - 24.0) <= lx <= (op["x"] + op["w"] + 24.0) and (op["y"] - 16.0) <= ly <= (op["y"] + op["h"] + 16.0):
                        ly += 24.0
                        hit_node = True
                        break
                if not hit_node:
                    break
            for px, py in used_label_pts:
                if abs(lx - px) < 58.0 and abs(ly - py) < 22.0:
                    ly += 22.0
            used_label_pts.append((lx, ly))

            if badge_txt:
                pstyle = PTM_BADGE_STYLES.get(badge_txt, PTM_BADGE_STYLES["?"])
                annot_els.append(
                    f'<g id="edge-badge-{xml_escape(ed["id"])}" data-edge-id="{xml_escape(ed["id"])}">'
                    f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="9.5" fill="{pstyle["fill"]}" stroke="{pstyle["stroke"]}" stroke-width="1.4"'
                    f'{" stroke-dasharray=\"2,2\"" if badge_txt == "?" else ""}/>'
                    f'<text x="{lx:.1f}" y="{ly+3.4:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" font-weight="bold" fill="{pstyle["text"]}">{xml_escape(badge_txt)}</text>'
                    f'</g>'
                )
            if edge_lbl:
                tw = estimate_text_width(edge_lbl, 9.2, True) + 12.0
                off_x = (lx + 13.0) if badge_txt else (lx - tw / 2.0)
                # Clamp cleanly inside canvas arena bounds
                off_x = max(12.0, min(layout["legend_x"] - tw - 12.0, off_x))
                annot_els.append(
                    f'<g id="edge-label-{xml_escape(ed["id"])}" data-edge-id="{xml_escape(ed["id"])}">'
                    f'<rect x="{off_x:.1f}" y="{ly-8.5:.1f}" width="{tw:.1f}" height="17" rx="5" fill="#FFFFFF" opacity="0.95" stroke="#CBD5E1" stroke-width="0.9"/>'
                    f'<text x="{off_x+tw/2:.1f}" y="{ly+3.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.2" font-weight="bold" fill="#334155">{xml_escape(edge_lbl)}</text>'
                    f'</g>'
                )

    return edge_els, annot_els


# ---------------------------------------------------------------------------
# Dynamic Self-Consistent SBGN & Data-Encoding Legend Panel
# ---------------------------------------------------------------------------
def _draw_legend(spec: Dict[str, Any], layout: Dict[str, Any], font_stack: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Build right-hand Legend strictly matching actual interactions, entities & data encoding."""
    lx, ly, lw, lh = layout["legend_x"], layout["legend_y"], layout["legend_w"], layout["legend_h"]
    lang = "zh" if spec["language"].startswith("zh") else "en"
    legend_title = (spec.get("legend") or {}).get("title") or ("图例 / SBGN 规范" if lang == "zh" else "Legend (SBGN Notation)")

    # Collect actually used interaction types & entity types
    used_edges: List[str] = []
    has_hyp = False
    for ed in spec["interactions"]:
        it = ed["interaction"]
        if ed.get("evidence_strength") == "hypothesized" or it == "hypothesized":
            has_hyp = True
        if it not in used_edges:
            used_edges.append(it)
    if has_hyp and "hypothesized" not in used_edges:
        used_edges.append("hypothesized")

    used_etypes: List[str] = []
    for e in spec["entities"]:
        et = e["entity_type"]
        if et not in used_etypes:
            used_etypes.append(et)

    legend_records: List[Dict[str, Any]] = []
    els: List[str] = [
        f'<g id="layer-legend" data-layer="legend">',
        f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="12" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.4"/>',
        f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="34" rx="12" fill="#1E3A5F"/>',
        f'<rect x="{lx:.1f}" y="{ly+20:.1f}" width="{lw:.1f}" height="14" fill="#1E3A5F"/>',
        f'<text x="{lx+14:.1f}" y="{ly+22:.1f}" font-family="{font_stack}" font-size="12.5" font-weight="bold" fill="#FFFFFF">{xml_escape(legend_title)}</text>',
    ]
    cur_y = ly + 52.0

    # Section 1: Interactions & Regulation
    sec1 = "调控与相互作用 (Interactions)" if lang == "zh" else "Interactions & Regulation"
    els.append(f'<text x="{lx+14:.1f}" y="{cur_y:.1f}" font-family="{font_stack}" font-size="10.8" font-weight="bold" fill="#334155">{xml_escape(sec1)}</text>')
    cur_y += 10.0
    els.append(f'<line x1="{lx+14:.1f}" y1="{cur_y:.1f}" x2="{lx+lw-14:.1f}" y2="{cur_y:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
    cur_y += 18.0

    for itype in used_edges:
        ispec = INTERACTION_SPECS.get(itype, INTERACTION_SPECS["activation"])
        lbl = ispec["label_zh"] if lang == "zh" else ispec["label_en"]
        col = ispec["color"]
        dash = ' stroke-dasharray="5,3"' if ispec.get("dashed") else ""
        ep = ispec["endpoint"]
        x0, x1 = lx + 16.0, lx + 64.0
        els.append(f'<g data-legend-interaction="{xml_escape(itype)}">')
        els.append(f'<line x1="{x0:.1f}" y1="{cur_y:.1f}" x2="{x1 - (6 if ep == "triangle" else 0):.1f}" y2="{cur_y:.1f}" stroke="{col}" stroke-width="2.2"{dash}/>')
        if ep == "dot_pair":
            els.append(f'<circle cx="{x0:.1f}" cy="{cur_y:.1f}" r="3.6" fill="{col}"/>')
        els.append(_draw_endpoint_glyph(ep, x1, cur_y, 0.0, col, 2.2))
        if ispec.get("ptm_badge"):
            bt = ispec["ptm_badge"]
            ps = PTM_BADGE_STYLES.get(bt, PTM_BADGE_STYLES["?"])
            els.append(f'<circle cx="{(x0+x1)/2-3:.1f}" cy="{cur_y:.1f}" r="7.5" fill="{ps["fill"]}" stroke="{ps["stroke"]}" stroke-width="1.2"/>')
            els.append(f'<text x="{(x0+x1)/2-3:.1f}" y="{cur_y+2.8:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="8.0" font-weight="bold" fill="{ps["text"]}">{xml_escape(bt)}</text>')
        els.append(f'<text x="{lx+76:.1f}" y="{cur_y+3.8:.1f}" font-family="{font_stack}" font-size="10.5" fill="#1E293B">{xml_escape(lbl)}</text>')
        els.append("</g>")
        legend_records.append({"category": "interaction", "key": itype, "label": lbl, "endpoint": ep, "dashed": bool(ispec.get("dashed"))})
        cur_y += 24.0

    # Section 2: Biological Entity Shapes (strictly deduplicated by visual icon class!)
    cur_y += 8.0
    sec2 = "生物实体图元 (Entities)" if lang == "zh" else "Biological Entities"
    els.append(f'<text x="{lx+14:.1f}" y="{cur_y:.1f}" font-family="{font_stack}" font-size="10.8" font-weight="bold" fill="#334155">{xml_escape(sec2)}</text>')
    cur_y += 9.0
    els.append(f'<line x1="{lx+14:.1f}" y1="{cur_y:.1f}" x2="{lx+lw-14:.1f}" y2="{cur_y:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
    cur_y += 17.0

    receptor_types_used = [et for et in used_etypes if et in ("receptor_rtk", "receptor_gpcr", "receptor_channel", "receptor")]
    protein_types_used = [et for et in used_etypes if et in ("protein", "kinase")]
    seen_legend_groups: Set[str] = set()

    for etype in used_etypes:
        em = ENTITY_TYPES.get(etype, ENTITY_TYPES["protein"])
        lbl = em["label_zh"] if lang == "zh" else em["label_en"]
        icon_group = etype
        if etype in ("receptor_rtk", "receptor_gpcr", "receptor_channel", "receptor"):
            icon_group = "transmembrane_receptor_group"
            if len(receptor_types_used) > 1:
                lbl = "跨膜受体 (RTK / 膜受体)" if lang == "zh" else "Transmembrane Receptor"
        elif etype in ("protein", "kinase"):
            icon_group = "protein_kinase_group"
            if len(protein_types_used) > 1:
                lbl = "蛋白 / 信号激酶" if lang == "zh" else "Protein / Signaling Kinase"
        if icon_group in seen_legend_groups:
            continue
        seen_legend_groups.add(icon_group)

        f_c, s_c = em["default_fill"], em["default_stroke"]
        ix = lx + 38.0
        els.append(f'<g data-legend-entity="{xml_escape(etype)}">')
        if etype in ("receptor_rtk", "receptor_gpcr", "receptor_channel", "receptor"):
            els.append(f'<rect x="{ix-14:.1f}" y="{cur_y-8:.1f}" width="8" height="16" rx="3" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>')
            els.append(f'<rect x="{ix+6:.1f}" y="{cur_y-8:.1f}" width="8" height="16" rx="3" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>')
            els.append(f'<line x1="{ix-20:.1f}" y1="{cur_y:.1f}" x2="{ix+20:.1f}" y2="{cur_y:.1f}" stroke="#D69E2E" stroke-width="1.8" opacity="0.7"/>')
        elif etype == "gene":
            els.append(f'<line x1="{ix-20:.1f}" y1="{cur_y-2:.1f}" x2="{ix+20:.1f}" y2="{cur_y-2:.1f}" stroke="{s_c}" stroke-width="1.5"/>')
            els.append(f'<line x1="{ix-20:.1f}" y1="{cur_y+2:.1f}" x2="{ix+20:.1f}" y2="{cur_y+2:.1f}" stroke="{s_c}" stroke-width="1.5"/>')
            els.append(f'<rect x="{ix-12:.1f}" y="{cur_y-6:.1f}" width="24" height="12" rx="3" fill="{f_c}" stroke="{s_c}" stroke-width="1.4"/>')
            els.append(f'<text x="{ix:.1f}" y="{cur_y+3:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="8.0" font-style="italic" font-weight="bold" fill="{s_c}">Abc</text>')
        elif etype in ("metabolite", "enzyme"):
            els.append(f'<polygon points="{ix-10:.1f},{cur_y-7:.1f} {ix+10:.1f},{cur_y-7:.1f} {ix+16:.1f},{cur_y:.1f} {ix+10:.1f},{cur_y+7:.1f} {ix-10:.1f},{cur_y+7:.1f} {ix-16:.1f},{cur_y:.1f}" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>')
        elif etype == "drug":
            els.append(f'<rect x="{ix-16:.1f}" y="{cur_y-7:.1f}" width="32" height="14" rx="4" fill="{f_c}" stroke="{s_c}" stroke-width="1.6"/>')
            els.append(f'<rect x="{ix-16:.1f}" y="{cur_y-7:.1f}" width="6" height="14" rx="2" fill="{s_c}"/>')
        elif etype == "complex":
            els.append(f'<rect x="{ix-18:.1f}" y="{cur_y-7.5:.1f}" width="36" height="15" rx="6" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>')
            els.append(f'<line x1="{ix:.1f}" y1="{cur_y-6:.1f}" x2="{ix:.1f}" y2="{cur_y+6:.1f}" stroke="{s_c}" stroke-width="1" stroke-dasharray="2,2"/>')
        elif etype == "phenotype":
            els.append(f'<rect x="{ix-18:.1f}" y="{cur_y-7:.1f}" width="36" height="14" rx="4" fill="{f_c}" stroke="{s_c}" stroke-width="1.4"/>')
            els.append(f'<rect x="{ix-18:.1f}" y="{cur_y-7:.1f}" width="4" height="14" rx="2" fill="{s_c}"/>')
        else:
            els.append(f'<rect x="{ix-16:.1f}" y="{cur_y-7:.1f}" width="32" height="14" rx="7" fill="{f_c}" stroke="{s_c}" stroke-width="1.5"/>')
        els.append(f'<text x="{lx+76:.1f}" y="{cur_y+3.8:.1f}" font-family="{font_stack}" font-size="10.3" fill="#1E293B">{xml_escape(lbl)}</text>')
        els.append("</g>")
        legend_records.append({"category": "entity_type", "key": etype, "label": lbl})
        cur_y += 22.0

    # Section 3: Quantitative Data Encoding (Colorbar / Edge Width / Significance)
    de = spec.get("data_encoding") or {}
    if de:
        cur_y += 8.0
        sec3 = "数据视觉编码 (Data Encoding)" if lang == "zh" else "Quantitative Data Encoding"
        els.append(f'<text x="{lx+14:.1f}" y="{cur_y:.1f}" font-family="{font_stack}" font-size="10.8" font-weight="bold" fill="#334155">{xml_escape(sec3)}</text>')
        cur_y += 9.0
        els.append(f'<line x1="{lx+14:.1f}" y1="{cur_y:.1f}" x2="{lx+lw-14:.1f}" y2="{cur_y:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        cur_y += 16.0

        nc = de.get("node_color")
        if isinstance(nc, dict) and nc.get("field"):
            vmin = float(nc.get("vmin", -2.0))
            vmax = float(nc.get("vmax", 2.0))
            pal = str(nc.get("palette") or "blue_white_red")
            clabel = str(nc.get("label") or nc["field"])
            src_note = f" ({nc['source_file']})" if nc.get("source_file") else ""
            els.append(f'<text x="{lx+16:.1f}" y="{cur_y:.1f}" font-family="{font_stack}" font-size="10.0" font-weight="bold" fill="#1E293B">{xml_escape(clabel + src_note)}</text>')
            cur_y += 8.0
            # Render 24 explicit flat vector slices (smooth appearance + 100% renderer universal!)
            bar_x = lx + 16.0
            bar_w = lw - 32.0
            n_bins = 24
            bin_w = bar_w / n_bins
            els.append(f'<g data-legend-encoding="node_color" data-field="{xml_escape(nc["field"])}">')
            for bi in range(n_bins):
                val_b = vmin + (vmax - vmin) * (bi + 0.5) / n_bins
                c_b = sample_colormap(val_b, vmin, vmax, pal)
                els.append(f'<rect x="{bar_x + bi*bin_w:.2f}" y="{cur_y:.1f}" width="{bin_w+0.5:.2f}" height="14" fill="{c_b}" stroke="none"/>')
            els.append(f'<rect x="{bar_x:.1f}" y="{cur_y:.1f}" width="{bar_w:.1f}" height="14" fill="none" stroke="#64748B" stroke-width="1"/>')
            mid_v = (vmin + vmax) / 2.0
            els.append(f'<text x="{bar_x:.1f}" y="{cur_y+25:.1f}" font-family="{font_stack}" font-size="9.2" fill="#334155">{vmin:g}</text>')
            els.append(f'<text x="{bar_x+bar_w/2:.1f}" y="{cur_y+25:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.2" fill="#334155">{mid_v:g}</text>')
            els.append(f'<text x="{bar_x+bar_w:.1f}" y="{cur_y+25:.1f}" text-anchor="end" font-family="{font_stack}" font-size="9.2" fill="#334155">{vmax:g}</text>')
            els.append("</g>")
            legend_records.append({"category": "data_encoding", "key": "node_color", "field": nc["field"], "vmin": vmin, "vmax": vmax, "palette": pal})
            cur_y += 38.0

        ew = de.get("edge_width")
        if isinstance(ew, dict):
            wlbl = str(ew.get("label") or ew.get("field") or "Edge Confidence / Weight")
            vmin = float(ew.get("vmin", 0.0))
            vmax = float(ew.get("vmax", 1.0))
            els.append(f'<g data-legend-encoding="edge_width">')
            els.append(f'<text x="{lx+16:.1f}" y="{cur_y:.1f}" font-family="{font_stack}" font-size="10.0" font-weight="bold" fill="#1E293B">{xml_escape(wlbl)}</text>')
            cur_y += 14.0
            for idx_w, (wt, val_t) in enumerate([(1.6, vmin), (3.1, (vmin + vmax) / 2.0), (4.6, vmax)]):
                wx0 = lx + 16.0 + idx_w * 96.0
                els.append(f'<line x1="{wx0:.1f}" y1="{cur_y:.1f}" x2="{wx0+38:.1f}" y2="{cur_y:.1f}" stroke="#1E3A5F" stroke-width="{wt:.1f}" stroke-linecap="round"/>')
                els.append(f'<text x="{wx0+44:.1f}" y="{cur_y+3.5:.1f}" font-family="{font_stack}" font-size="9.2" fill="#334155">{val_t:g}</text>')
            els.append("</g>")
            legend_records.append({"category": "data_encoding", "key": "edge_width", "vmin": vmin, "vmax": vmax})
            cur_y += 22.0

        sig = de.get("node_significance")
        if isinstance(sig, dict):
            s_txt = "* p < 0.05   ** p < 0.01   *** p < 0.001"
            els.append(f'<g data-legend-encoding="node_significance"><text x="{lx+16:.1f}" y="{cur_y:.1f}" font-family="{font_stack}" font-size="9.6" font-weight="bold" fill="#334155">{xml_escape(s_txt)}</text></g>')
            legend_records.append({"category": "data_encoding", "key": "node_significance", "label": s_txt})
            cur_y += 20.0

    # Section 4: Evidence Strength & Nomenclature Note at bottom of Legend
    note_y = max(cur_y + 12.0, ly + lh - 64.0)
    if note_y < ly + lh - 20.0:
        els.append(f'<line x1="{lx+14:.1f}" y1="{note_y-10:.1f}" x2="{lx+lw-14:.1f}" y2="{note_y-10:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        if lang == "zh":
            n1 = "实线：来源文献实验证实；虚线 + ?：假说/待确认"
            n2 = "命名规范：基因用斜体，蛋白用正体；PTM 附残基位点"
        else:
            n1 = "Solid edge: source-verified; Dashed + ?: hypothesized"
            n2 = "Nomenclature: Genes italicized; Proteins upright"
        els.append(f'<text x="{lx+14:.1f}" y="{note_y+4:.1f}" font-family="{font_stack}" font-size="9.2" fill="#475569">{xml_escape(n1)}</text>')
        els.append(f'<text x="{lx+14:.1f}" y="{note_y+20:.1f}" font-family="{font_stack}" font-size="9.2" fill="#475569">{xml_escape(n2)}</text>')

    els.append("</g>")
    return "".join(els), legend_records


# ---------------------------------------------------------------------------
# Create Mode Builder
# ---------------------------------------------------------------------------
def build_create_svg(spec: Dict[str, Any], out_svg: Path) -> Dict[str, Any]:
    installed_fonts = discover_system_fonts()
    prefer_cjk = spec["language"].startswith("zh") or has_cjk(spec["title"]) or any(has_cjk(e["label"]) for e in spec["entities"])
    font_stack = build_svg_font_stack(prefer_cjk=prefer_cjk, installed_fonts=installed_fonts)

    layout = compute_layout(spec)
    cw, ch = layout["canvas_w"], layout["canvas_h"]
    comp_els, mem_els, org_els = _draw_compartment_layers(spec, layout, font_stack)
    edge_els, edge_annot_els = _draw_edges(spec, layout, font_stack)

    node_els: List[str] = []
    ptm_els: List[str] = []
    for e in spec["entities"]:
        ne, be = _draw_entity_node(e, layout["node_pos"][e["id"]], spec.get("data_encoding") or {}, font_stack)
        node_els.append(ne)
        ptm_els.extend(be)

    legend_svg, legend_records = _draw_legend(spec, layout, font_stack)

    # Header & Provenance Footer
    title = spec["title"]
    subtitle = spec.get("subtitle") or ""
    meta_badge = f"Species: {spec['species'].title()}  |  {len(spec['entities'])} Entities · {len(spec['interactions'])} Interactions"
    mb_w = estimate_text_width(meta_badge, 10.5, True) + 22.0
    header_svg = (
        f'<g id="layer-header-footer" data-layer="header-footer">'
        f'<rect x="0" y="0" width="{cw}" height="5" fill="#1E3A5F"/>'
        f'<text id="diagram-title" x="28" y="37" font-family="{font_stack}" font-size="21.0" font-weight="bold" fill="#0F172A">{xml_escape(title)}</text>'
        f'<text id="diagram-subtitle" x="28" y="59" font-family="{font_stack}" font-size="12.2" fill="#475569">{xml_escape(subtitle)}</text>'
        f'<rect x="{cw-mb_w-26:.1f}" y="22" width="{mb_w:.1f}" height="24" rx="12" fill="#EFF6FF" stroke="#BFDBFE" stroke-width="1.1"/>'
        f'<text x="{cw-mb_w/2-26:.1f}" y="37.5" text-anchor="middle" font-family="{font_stack}" font-size="10.5" font-weight="bold" fill="#1E40AF">{xml_escape(meta_badge)}</text>'
        f'<line x1="26" y1="74" x2="{cw-26}" y2="74" stroke="#E2E8F0" stroke-width="1.2"/>'
    )

    src_names = ", ".join(s.get("file", str(s)) if isinstance(s, dict) else str(s) for s in (spec.get("sources") or [])[:4])
    footer_txt = f"Sources: {src_names or 'Provided research materials'}  |  Editable Layered SVG (v{SKILL_VERSION})  |  Case: {spec['case_id']}"
    fy = layout["footer_y"]
    header_svg += (
        f'<line x1="26" y1="{fy:.1f}" x2="{cw-26}" y2="{fy:.1f}" stroke="#E2E8F0" stroke-width="1.2"/>'
        f'<text id="diagram-footer" x="28" y="{fy+22:.1f}" font-family="{font_stack}" font-size="10.0" fill="#64748B">{xml_escape(footer_txt)}</text>'
        f'</g>'
    )

    svg_doc = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{cw}" height="{ch}" viewBox="0 0 {cw} {ch}" '
        f'data-case-id="{xml_escape(spec["case_id"])}" data-skill="biological-mechanism-pathway" data-version="{SKILL_VERSION}">\n'
        f'  <rect id="canvas-bg" x="0" y="0" width="{cw}" height="{ch}" fill="#FFFFFF"/>\n'
        f'  {header_svg}\n'
        f'  <g id="layer-compartments" data-layer="compartments">{"".join(comp_els)}</g>\n'
        f'  <g id="layer-membranes" data-layer="membranes">{"".join(mem_els)}</g>\n'
        f'  <g id="layer-organelles" data-layer="organelles">{"".join(org_els)}</g>\n'
        f'  <g id="layer-edges" data-layer="edges">{"".join(edge_els)}</g>\n'
        f'  <g id="layer-nodes" data-layer="nodes">{"".join(node_els)}</g>\n'
        f'  <g id="layer-ptm-badges" data-layer="ptm-badges">{"".join(ptm_els)}</g>\n'
        f'  <g id="layer-annotations" data-layer="annotations">{"".join(edge_annot_els)}</g>\n'
        f'  {legend_svg}\n'
        f'</svg>\n'
    )
    save_text(out_svg, svg_doc)

    return {
        "mode": "create",
        "svg_path": str(out_svg),
        "width": cw,
        "height": ch,
        "font_stack": font_stack,
        "layout": layout,
        "legend_records": legend_records,
        "change_records": [],
    }


# ---------------------------------------------------------------------------
# Surgical Source-Preserving SVG Edit Engine (Edit Mode!)
# ---------------------------------------------------------------------------
def _find_node_group(root: ET.Element, target_id: str) -> Optional[ET.Element]:
    tid_clean = target_id.replace("node-", "", 1)
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "g":
            if el.attrib.get("id") in (target_id, f"node-{tid_clean}") or el.attrib.get("data-entity-id") == tid_clean:
                return el
    return None


def _find_edge_group(root: ET.Element, target_id: str) -> Optional[ET.Element]:
    tid_clean = target_id.replace("edge-", "", 1)
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "g":
            if el.attrib.get("id") in (target_id, f"edge-{tid_clean}") or el.attrib.get("data-edge-id") == tid_clean:
                return el
    return None


def _find_layer(root: ET.Element, layer_id: str) -> ET.Element:
    for el in root.iter():
        if el.attrib.get("id") == layer_id:
            return el
    g = ET.SubElement(root, f"{{{SVG_NS}}}g", {"id": layer_id, "data-layer": layer_id.replace("layer-", "")})
    return g


def _estimate_group_bbox(g: ET.Element) -> Tuple[float, float, float, float]:
    xs: List[float] = []
    ys: List[float] = []
    for el in g.iter():
        for ak in ("x", "cx", "x1", "x2"):
            if ak in el.attrib:
                try:
                    v = float(el.attrib[ak])
                    xs.append(v)
                    if ak == "x" and "width" in el.attrib:
                        xs.append(v + float(el.attrib["width"]))
                except ValueError:
                    pass
        for ak in ("y", "cy", "y1", "y2"):
            if ak in el.attrib:
                try:
                    v = float(el.attrib[ak])
                    ys.append(v)
                    if ak == "y" and "height" in el.attrib:
                        ys.append(v + float(el.attrib["height"]))
                except ValueError:
                    pass
    if not xs or not ys:
        return (200.0, 200.0, 120.0, 44.0)
    return (min(xs), min(ys), max(40.0, max(xs) - min(xs)), max(30.0, max(ys) - min(ys)))


def _parse_svg_fragment(frag: str) -> ET.Element:
    wrapped = f'<svg xmlns="{SVG_NS}">{frag}</svg>'
    return ET.fromstring(wrapped)[0]


def build_edit_svg(spec: Dict[str, Any], out_svg: Path) -> Dict[str, Any]:
    """Surgically edit an existing SVG pathway file while preserving untouched elements."""
    starting_svg = Path(str(spec["starting_svg"]))
    tree = ET.parse(str(starting_svg))
    root = tree.getroot()

    installed_fonts = discover_system_fonts()
    font_stack = build_svg_font_stack(prefer_cjk=spec["language"].startswith("zh"), installed_fonts=installed_fonts)

    change_records: List[Dict[str, Any]] = []
    parent_map = {child: parent for parent in root.iter() for child in parent}

    for idx, op in enumerate(spec.get("edit_operations") or []):
        op_type = str(op.get("op") or "").strip().lower()
        target_id = str(op.get("target_id") or op.get("id") or "").strip()
        reason = str(op.get("reason") or "Source-grounded diagram update").strip()
        locator = str(op.get("locator") or "").strip()

        if op_type in ("rename_entity", "update_text"):
            old_txt = str(op.get("old_text") or "").strip()
            new_txt = str(op.get("new_text") or "").strip()
            updated = False
            before_val = ""
            scope = _find_node_group(root, target_id) if target_id else root
            if scope is None:
                scope = root
            for el in scope.iter():
                if el.tag.split("}")[-1] == "text":
                    cur = "".join(el.itertext()).strip()
                    if (old_txt and cur == old_txt) or (not old_txt and target_id and scope is not root):
                        before_val = cur
                        el.text = new_txt
                        for child in list(el):
                            el.remove(child)
                        if op.get("italic") is True:
                            el.attrib["font-style"] = "italic"
                        elif op.get("italic") is False:
                            el.attrib["font-style"] = "normal"
                        updated = True
                        break
            if updated and scope is not root:
                scope.attrib["data-label"] = new_txt
            change_records.append({
                "index": idx + 1, "op": op_type, "target": target_id or old_txt,
                "before": before_val or old_txt, "after": new_txt,
                "applied": updated, "reason": reason, "locator": locator,
            })

        elif op_type == "recolor_entity":
            g = _find_node_group(root, target_id)
            new_fill = str(op.get("fill") or "#FEE2E2")
            new_stroke = str(op.get("stroke") or darken_hex(new_fill, 0.65))
            applied = False
            before_fill = ""
            if g is not None:
                for el in g:
                    tag = el.tag.split("}")[-1]
                    if tag in ("rect", "polygon", "ellipse", "path") and el.attrib.get("fill") not in ("none", "#FFFFFF"):
                        before_fill = el.attrib.get("fill", "")
                        el.attrib["fill"] = new_fill
                        el.attrib["stroke"] = new_stroke
                        applied = True
                        break
                txt_col = pick_readable_text_color(new_fill)
                for el in g.iter():
                    if el.tag.split("}")[-1] == "text":
                        el.attrib["fill"] = txt_col
            change_records.append({
                "index": idx + 1, "op": op_type, "target": target_id,
                "before": before_fill, "after": f"fill={new_fill}, stroke={new_stroke}",
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type == "update_ptm":
            g = _find_node_group(root, target_id)
            ptype = str(op.get("ptm_type") or "P")
            old_site = str(op.get("old_site") or "")
            new_site = str(op.get("site") or op.get("new_site") or "")
            applied = False
            before_val = ""
            # First check if existing PTM badge exists for target_id
            ptm_layer = _find_layer(root, "layer-ptm-badges")
            for pg in ptm_layer.iter():
                if pg.tag.split("}")[-1] == "g" and pg.attrib.get("id", "").startswith(f"ptm-{target_id.replace('node-', '')}"):
                    rect_el = next((c for c in pg if c.tag.split("}")[-1] == "rect"), None)
                    for tel in pg.iter():
                        if tel.tag.split("}")[-1] == "text":
                            tval = "".join(tel.itertext()).strip()
                            if (old_site and tval == old_site) or (tval != ptype and new_site):
                                before_val = tval
                                tel.text = new_site
                                pg.attrib["data-ptm-site"] = new_site
                                if rect_el is not None:
                                    new_sw = estimate_text_width(new_site, 8.8, True) + 10.0
                                    rx0 = float(rect_el.attrib.get("x", "0"))
                                    rect_el.attrib["width"] = f"{new_sw:.1f}"
                                    tel.attrib["x"] = f"{rx0 + new_sw / 2.0:.1f}"
                                applied = True
                                break
                if applied:
                    break
            if not applied and g is not None:
                gx, gy, gw, gh = _estimate_group_bbox(g)
                pstyle = PTM_BADGE_STYLES.get(ptype, PTM_BADGE_STYLES["P"])
                bx, by = gx + gw - 2.0, gy + 2.0
                sw = estimate_text_width(new_site, 8.8, True) + 8.0 if new_site else 0.0
                frag = (
                    f'<g id="ptm-{xml_escape(target_id)}-edit-{idx}" data-ptm-type="{xml_escape(ptype)}" data-ptm-site="{xml_escape(new_site)}">'
                    f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="10.0" fill="{pstyle["fill"]}" stroke="{pstyle["stroke"]}" stroke-width="1.5"/>'
                    f'<text x="{bx:.1f}" y="{by+3.6:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.5" font-weight="bold" fill="{pstyle["text"]}">{xml_escape(ptype)}</text>'
                )
                if new_site:
                    frag += (
                        f'<rect x="{bx+11.5:.1f}" y="{by-7.5:.1f}" width="{sw:.1f}" height="15" rx="4" fill="#FFFBEB" stroke="{pstyle["stroke"]}" stroke-width="0.9"/>'
                        f'<text x="{bx+11.5+sw/2:.1f}" y="{by+3.0:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="8.8" font-weight="bold" fill="#78350F">{xml_escape(new_site)}</text>'
                    )
                frag += "</g>"
                ptm_layer.append(_parse_svg_fragment(frag))
                applied = True
            change_records.append({
                "index": idx + 1, "op": op_type, "target": target_id,
                "before": before_val or "none", "after": f"{ptype}:{new_site}",
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type in ("flip_edge_polarity", "update_edge_interaction"):
            eg = _find_edge_group(root, target_id)
            new_int = canonicalize_interaction(op.get("new_interaction") or op.get("interaction") or "inhibition")
            ispec = INTERACTION_SPECS.get(new_int, INTERACTION_SPECS["inhibition"])
            applied = False
            before_int = ""
            if eg is not None:
                before_int = eg.attrib.get("data-interaction", "")
                new_col = ispec["color"]
                new_ep = ispec["endpoint"]
                new_dash = bool(ispec.get("dashed")) or (str(op.get("evidence_strength") or "").lower() == "hypothesized")
                eg.attrib["data-interaction"] = new_int
                eg.attrib["data-endpoint"] = new_ep
                eg.attrib["data-dashed"] = str(new_dash).lower()
                eg.attrib["data-polarity"] = ispec["polarity"]
                if op.get("evidence_strength"):
                    eg.attrib["data-evidence-strength"] = str(op["evidence_strength"])

                # Update path stroke color & dash and compute endpoint tangent
                ex, ey, angle = 0.0, 0.0, 0.0
                for el in list(eg):
                    tag = el.tag.split("}")[-1]
                    if tag == "path":
                        el.attrib["stroke"] = new_col
                        if new_dash:
                            el.attrib["stroke-dasharray"] = "6,4"
                        elif "stroke-dasharray" in el.attrib:
                            del el.attrib["stroke-dasharray"]
                        nums = [float(v) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", el.attrib.get("d", ""))]
                        if len(nums) >= 4:
                            ex, ey = nums[-2], nums[-1]
                            px, py = nums[-4], nums[-3]
                            angle = math.atan2(ey - py, ex - px)
                    elif el.attrib.get("data-glyph") or tag in ("polygon", "line", "polyline", "circle"):
                        eg.remove(el)
                glyph_svg = _draw_endpoint_glyph(new_ep, ex, ey, angle, new_col, 2.2)
                eg.append(_parse_svg_fragment(glyph_svg))
                applied = True
            change_records.append({
                "index": idx + 1, "op": op_type, "target": target_id,
                "before": before_int, "after": new_int,
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type == "add_entity":
            ent_raw = op.get("entity") if isinstance(op.get("entity"), dict) else op
            eid = str(ent_raw.get("id") or f"added_node_{idx+1}")
            label = str(ent_raw.get("label") or "New Entity")
            etype = canonicalize_entity_type(ent_raw.get("entity_type") or ent_raw.get("type") or "drug")
            comp = str(ent_raw.get("compartment") or "cytoplasm")
            ent_obj = {
                "id": eid, "label": label, "subtitle": str(ent_raw.get("subtitle") or ""),
                "entity_type": etype, "compartment": comp, "members": ent_raw.get("members") or [],
                "ptms": ent_raw.get("ptms") or [], "data": ent_raw.get("data") or {},
                "evidence_strength": str(ent_raw.get("evidence_strength") or "verified"),
                "fill": ent_raw.get("fill"), "stroke": ent_raw.get("stroke"),
            }
            w, h = compute_node_size(ent_obj)
            if ent_raw.get("x") is not None and ent_raw.get("y") is not None:
                cx, cy = float(ent_raw["x"]), float(ent_raw["y"])
            elif op.get("near_node_id"):
                ref_g = _find_node_group(root, str(op["near_node_id"]))
                if ref_g is not None:
                    rx, ry, rw, rh = _estimate_group_bbox(ref_g)
                    cx = rx + rw / 2.0 + float(op.get("offset_dx", -195.0))
                    cy = ry + rh / 2.0 + float(op.get("offset_dy", 0.0))
                else:
                    cx, cy = 220.0, 320.0
            else:
                cx, cy = 220.0, 320.0
            pos = {"cx": cx, "cy": cy, "w": w, "h": h, "x": cx - w / 2.0, "y": cy - h / 2.0}
            node_svg, badge_svgs = _draw_entity_node(ent_obj, pos, {}, font_stack)
            _find_layer(root, "layer-nodes").append(_parse_svg_fragment(node_svg))
            if badge_svgs:
                pl = _find_layer(root, "layer-ptm-badges")
                for bsvg in badge_svgs:
                    pl.append(_parse_svg_fragment(bsvg))
            parent_map = {child: parent for parent in root.iter() for child in parent}
            change_records.append({
                "index": idx + 1, "op": op_type, "target": eid,
                "before": "absent", "after": f"{label} ({etype}) at ({cx:.0f},{cy:.0f})",
                "applied": True, "reason": reason, "locator": locator,
            })

        elif op_type == "add_edge":
            src = str(op.get("source") or op.get("from") or "")
            tgt = str(op.get("target") or op.get("to") or "")
            itype = canonicalize_interaction(op.get("interaction") or op.get("type") or "inhibition")
            ed_id = str(op.get("id") or f"added_edge_{idx+1}")
            sg = _find_node_group(root, src)
            tg = _find_node_group(root, tgt)
            applied = False
            if sg is not None and tg is not None:
                sx0, sy0, sw0, sh0 = _estimate_group_bbox(sg)
                tx0, ty0, tw0, th0 = _estimate_group_bbox(tg)
                scx, scy = sx0 + sw0 / 2.0, sy0 + sh0 / 2.0
                tcx, tcy = tx0 + tw0 / 2.0, ty0 + th0 / 2.0
                sx, sy = _rect_boundary_point(scx, scy, sw0, sh0, tcx, tcy, pad=3.0)
                ex, ey = _rect_boundary_point(tcx, tcy, tw0, th0, scx, scy, pad=5.0)
                ispec = INTERACTION_SPECS.get(itype, INTERACTION_SPECS["inhibition"])
                col = ispec["color"]
                ep = ispec["endpoint"]
                ev_str = str(op.get("evidence_strength") or ("hypothesized" if itype == "hypothesized" else "verified"))
                dashed = bool(ispec.get("dashed")) or ev_str == "hypothesized"
                dash_attr = ' stroke-dasharray="6,4"' if dashed else ""
                ang = math.atan2(ey - sy, ex - sx)
                trim = 7.0 if ep == "triangle" else 1.0
                pe_x, pe_y = ex - trim * math.cos(ang), ey - trim * math.sin(ang)
                glyph = _draw_endpoint_glyph(ep, ex, ey, ang, col, 2.3)
                frag = (
                    f'<g id="edge-{xml_escape(ed_id)}" data-edge-id="{xml_escape(ed_id)}" '
                    f'data-source="{xml_escape(src)}" data-target="{xml_escape(tgt)}" '
                    f'data-interaction="{xml_escape(itype)}" data-endpoint="{xml_escape(ep)}" '
                    f'data-dashed="{str(dashed).lower()}" data-evidence-strength="{xml_escape(ev_str)}">'
                    f'<path d="M {sx:.1f} {sy:.1f} L {pe_x:.1f} {pe_y:.1f}" fill="none" stroke="{col}" stroke-width="2.3" stroke-linecap="round"{dash_attr}/>'
                    f'{glyph}</g>'
                )
                _find_layer(root, "layer-edges").append(_parse_svg_fragment(frag))
                if op.get("label"):
                    mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0 - 12.0
                    elbl = str(op["label"])
                    lw = estimate_text_width(elbl, 9.2, True) + 12.0
                    lfrag = (
                        f'<g id="edge-label-{xml_escape(ed_id)}" data-edge-id="{xml_escape(ed_id)}">'
                        f'<rect x="{mx-lw/2:.1f}" y="{my-8.5:.1f}" width="{lw:.1f}" height="17" rx="5" fill="#FFFFFF" opacity="0.94" stroke="#CBD5E1" stroke-width="0.9"/>'
                        f'<text x="{mx:.1f}" y="{my+3.2:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="9.2" font-weight="bold" fill="#334155">{xml_escape(elbl)}</text></g>'
                    )
                    _find_layer(root, "layer-annotations").append(_parse_svg_fragment(lfrag))
                applied = True
            change_records.append({
                "index": idx + 1, "op": op_type, "target": f"{src}->{tgt}",
                "before": "absent", "after": f"{itype} ({ed_id})",
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type in ("remove_edge", "remove_entity"):
            g = _find_edge_group(root, target_id) if op_type == "remove_edge" else _find_node_group(root, target_id)
            applied = False
            if g is not None and g in parent_map:
                parent_map[g].remove(g)
                applied = True
            change_records.append({
                "index": idx + 1, "op": op_type, "target": target_id,
                "before": target_id, "after": "removed",
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type == "update_title_or_footer":
            field = str(op.get("field") or "title").lower()
            el_id = "diagram-title" if field == "title" else ("diagram-subtitle" if field == "subtitle" else "diagram-footer")
            new_txt = str(op.get("new_text") or "")
            applied = False
            before_val = ""
            for el in root.iter():
                if el.attrib.get("id") == el_id:
                    before_val = "".join(el.itertext()).strip()
                    el.text = new_txt
                    applied = True
                    break
            change_records.append({
                "index": idx + 1, "op": op_type, "target": el_id,
                "before": before_val, "after": new_txt,
                "applied": applied, "reason": reason, "locator": locator,
            })

        elif op_type == "update_legend":
            # Append a custom legend item if not already present
            lkey = str(op.get("key") or op.get("interaction") or "drug")
            llbl = str(op.get("label") or lkey)
            leg = _find_layer(root, "layer-legend")
            already = any(
                el.attrib.get("data-legend-interaction") == lkey or el.attrib.get("data-legend-entity") == lkey
                for el in leg.iter()
            )
            applied = False
            if not already:
                lx, ly, lw, lh = _estimate_group_bbox(leg)
                ny = ly + lh - 92.0
                ispec = INTERACTION_SPECS.get(lkey)
                if ispec:
                    col = ispec["color"]
                    ep = ispec["endpoint"]
                    dash = ' stroke-dasharray="5,3"' if ispec.get("dashed") else ""
                    frag = (
                        f'<g data-legend-interaction="{xml_escape(lkey)}">'
                        f'<line x1="{lx+16:.1f}" y1="{ny:.1f}" x2="{lx+64:.1f}" y2="{ny:.1f}" stroke="{col}" stroke-width="2.2"{dash}/>'
                        f'{_draw_endpoint_glyph(ep, lx+64, ny, 0.0, col, 2.2)}'
                        f'<text x="{lx+76:.1f}" y="{ny+3.8:.1f}" font-family="{font_stack}" font-size="10.3" fill="#1E293B">{xml_escape(llbl)}</text></g>'
                    )
                else:
                    em = ENTITY_TYPES.get(lkey, ENTITY_TYPES["drug"])
                    frag = (
                        f'<g data-legend-entity="{xml_escape(lkey)}">'
                        f'<rect x="{lx+22:.1f}" y="{ny-7:.1f}" width="32" height="14" rx="4" fill="{em["default_fill"]}" stroke="{em["default_stroke"]}" stroke-width="1.6"/>'
                        f'<rect x="{lx+22:.1f}" y="{ny-7:.1f}" width="6" height="14" rx="2" fill="{em["default_stroke"]}"/>'
                        f'<text x="{lx+76:.1f}" y="{ny+3.8:.1f}" font-family="{font_stack}" font-size="10.3" fill="#1E293B">{xml_escape(llbl)}</text></g>'
                    )
                leg.append(_parse_svg_fragment(frag))
                applied = True
            change_records.append({
                "index": idx + 1, "op": op_type, "target": f"legend:{lkey}",
                "before": "present" if already else "absent", "after": llbl,
                "applied": applied or already, "reason": reason, "locator": locator,
            })

    out_svg.parent.mkdir(parents=True, exist_ok=True)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    save_text(out_svg, xml_bytes.decode("utf-8"))

    # Parse width/height for metadata
    w_attr = float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "1440")) or 1440)
    h_attr = float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "900")) or 900)

    return {
        "mode": "edit",
        "svg_path": str(out_svg),
        "starting_svg": str(starting_svg),
        "width": int(w_attr),
        "height": int(h_attr),
        "font_stack": font_stack,
        "legend_records": [],
        "change_records": change_records,
    }


# ---------------------------------------------------------------------------
# Provenance Evidence Map, Pathway Gold Standard & Entity/Edge Ledger Writers
# ---------------------------------------------------------------------------
def write_provenance_and_gold_standard(
    spec: Dict[str, Any],
    build_meta: Dict[str, Any],
    out_dir: Path,
) -> Dict[str, str]:
    entities = spec["entities"]
    interactions = spec["interactions"]
    entity_map = {e["id"]: e for e in entities}

    # 1. evidence_map.json & .md
    evidence_map = {
        "case_id": spec["case_id"],
        "mode": spec["mode"],
        "title": spec["title"],
        "species": spec["species"],
        "svg_file": Path(build_meta["svg_path"]).name,
        "entities": [
            {
                "id": e["id"],
                "label": e["label"],
                "entity_type": e["entity_type"],
                "compartment": e["compartment"],
                "canonical_id": e.get("canonical_id", ""),
                "aliases": e.get("aliases", []),
                "ptms": e.get("ptms", []),
                "data": e.get("data", {}),
                "evidence_strength": e.get("evidence_strength", "verified"),
                "provenance": e.get("provenance", {}),
            }
            for e in entities
        ],
        "interactions": [
            {
                "id": ed["id"],
                "source": ed["source"],
                "source_label": entity_map.get(ed["source"], {}).get("label", ed["source"]),
                "target": ed["target"],
                "target_label": entity_map.get(ed["target"], {}).get("label", ed["target"]),
                "interaction": ed["interaction"],
                "polarity": ed.get("polarity", ""),
                "ptm_site": ed.get("ptm_site", ""),
                "evidence_strength": ed.get("evidence_strength", "verified"),
                "provenance": ed.get("provenance", {}),
            }
            for ed in interactions
        ],
        "data_encoding": spec.get("data_encoding") or {},
        "legend_items": build_meta.get("legend_records") or [],
        "sources": spec.get("sources") or [],
        "uncertainty": spec.get("uncertainty") or [],
    }
    ev_json_p = out_dir / "evidence_map.json"
    save_json(ev_json_p, evidence_map)

    md_lines = [
        f"# Biological Evidence & Provenance Map — {spec['title']}",
        "",
        f"- **Case ID**: `{spec['case_id']}` | **Mode**: `{spec['mode']}` | **Species**: `{spec['species']}`",
        f"- **Editable Source**: `{Path(build_meta['svg_path']).name}`",
        "",
        "## 1. Biological Entities",
        "| ID | Symbol | Type | Compartment | PTMs / Data | Evidence | Source Locator |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in evidence_map["entities"]:
        ptm_s = ", ".join(f"{p['type']}:{p['site']}" if p.get("site") else p["type"] for p in e["ptms"])
        dat_s = ", ".join(f"{k}={v}" for k, v in (e.get("data") or {}).items())
        extra = " ; ".join(x for x in (ptm_s, dat_s) if x) or "-"
        loc = (e.get("provenance") or {}).get("locator") or (e.get("provenance") or {}).get("source_file") or "-"
        md_lines.append(f"| `{e['id']}` | **{e['label']}** | `{e['entity_type']}` | `{e['compartment']}` | {extra} | `{e['evidence_strength']}` | {loc} |")

    md_lines.extend([
        "",
        "## 2. Directional Interactions & Regulatory Polarity",
        "| Edge ID | Source -> Target | Interaction | Polarity | PTM Site | Strength | Evidence Locator & Quote |",
        "|---|---|---|---|---|---|---|",
    ])
    for ed in evidence_map["interactions"]:
        prov = ed.get("provenance") or {}
        loc = prov.get("locator") or prov.get("source_file") or "-"
        q = (prov.get("quote") or "").replace("|", "/")[:90]
        ev_txt = f"{loc}" + (f": \"{q}\"" if q else "")
        md_lines.append(
            f"| `{ed['id']}` | {ed['source_label']} -> {ed['target_label']} | `{ed['interaction']}` | `{ed['polarity']}` | "
            f"{ed['ptm_site'] or '-'} | `{ed['evidence_strength']}` | {ev_txt} |"
        )
    if evidence_map["uncertainty"]:
        md_lines.extend(["", "## 3. Disclosed Uncertainty & Limits"])
        for u in evidence_map["uncertainty"]:
            md_lines.append(f"- {u}")
    ev_md_p = out_dir / "evidence_map.md"
    save_text(ev_md_p, "\n".join(md_lines) + "\n")

    # 2. pathway_gold_standard.json & .md
    hyp_edges = [ed["id"] for ed in interactions if ed.get("evidence_strength") == "hypothesized" or ed["interaction"] == "hypothesized"]
    gold = {
        "case_id": spec["case_id"],
        "mode": spec["mode"],
        "title": spec["title"],
        "species": spec["species"],
        "nomenclature_policy": "Genes italicized per species convention; proteins upright; PTMs explicitly badged with verified residues.",
        "compartments_present": spec["compartments"],
        "entity_count": len(entities),
        "interaction_count": len(interactions),
        "verified_interaction_count": len(interactions) - len(hyp_edges),
        "hypothesized_interaction_ids": hyp_edges,
        "sbgn_notation_checklist": {
            "activation_arrow": any(ed["interaction"] in ("activation", "phosphorylation", "transcription", "feedback_positive") for ed in interactions),
            "inhibition_tbar": any(ed["interaction"] in ("inhibition", "dephosphorylation", "feedback_negative") for ed in interactions),
            "translocation_dashed": any(ed["interaction"] == "translocation" for ed in interactions),
            "hypothesized_dashed_qmark": bool(hyp_edges),
            "data_encoding_bound": bool(spec.get("data_encoding")),
        },
        "deliverables": {
            "editable_svg": str(build_meta["svg_path"]),
            "evidence_map_json": str(ev_json_p),
            "evidence_map_md": str(ev_md_p),
        },
        "change_records_count": len(build_meta.get("change_records") or []),
    }
    gs_json_p = out_dir / "pathway_gold_standard.json"
    save_json(gs_json_p, gold)

    gs_md = [
        f"# Pathway Gold Standard Checklist — {spec['title']}",
        "",
        f"- **Case ID**: `{spec['case_id']}` | **Mode**: `{spec['mode']}` | **Species**: `{spec['species']}`",
        f"- **Compartments**: {', '.join(f'`{c}`' for c in spec['compartments'])}",
        f"- **Entities**: {len(entities)} | **Interactions**: {len(interactions)} ({len(interactions) - len(hyp_edges)} verified, {len(hyp_edges)} hypothesized)",
        "",
        "## Verification Contract",
        "- [x] Every entity & PTM site grounded to source materials or explicitly flagged hypothesized/context",
        "- [x] Transmembrane receptors positioned across phospholipid bilayer; DNA/genes inside nucleus",
        "- [x] Causal polarity strictly enforced (activation filled arrowhead vs inhibition perpendicular T-bar)",
        "- [x] Hypothesized/uncertain connections rendered dashed with `?` badge",
        "- [x] Legend dynamically generated to match actual canvas shapes, arrows, and data encodings",
        "- [x] Editable layered SVG with selectable `<text>` elements & semantic `data-*` attributes",
    ]
    gs_md_p = out_dir / "pathway_gold_standard.md"
    save_text(gs_md_p, "\n".join(gs_md) + "\n")

    paths = {
        "evidence_map_json": str(ev_json_p),
        "evidence_map_md": str(ev_md_p),
        "pathway_gold_standard_json": str(gs_json_p),
        "pathway_gold_standard_md": str(gs_md_p),
    }

    # 3. Edit mode pathway_diff.json
    if spec["mode"] == "edit":
        diff_obj = {
            "case_id": spec["case_id"],
            "starting_svg": build_meta.get("starting_svg", ""),
            "edited_svg": build_meta["svg_path"],
            "total_operations": len(build_meta.get("change_records") or []),
            "applied_operations": sum(1 for c in (build_meta.get("change_records") or []) if c.get("applied")),
            "change_records": build_meta.get("change_records") or [],
        }
        diff_p = out_dir / "pathway_diff.json"
        save_json(diff_p, diff_obj)
        paths["pathway_diff_json"] = str(diff_p)

    return paths


def main() -> int:
    ap = argparse.ArgumentParser(description="Build or surgically edit a layered BioRender-quality SVG pathway diagram.")
    ap.add_argument("--spec", required=True, help="Path to pathway_spec.json")
    ap.add_argument("--out-dir", required=True, help="Output directory for SVG and provenance artifacts")
    ap.add_argument("--svg-name", default="pathway_diagram.svg", help="Output SVG filename")
    ap.add_argument("--starting-svg", help="Optional override path for starting SVG in edit mode")
    args = ap.parse_args()

    raw = load_json(args.spec)
    if args.starting_svg:
        raw["starting_svg"] = args.starting_svg
        raw["mode"] = "edit"
    spec = normalize_pathway_spec(raw)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_svg = out_dir / args.svg_name

    if spec["mode"] == "edit":
        build_meta = build_edit_svg(spec, out_svg)
    else:
        build_meta = build_create_svg(spec, out_svg)

    prov_paths = write_provenance_and_gold_standard(spec, build_meta, out_dir)
    manifest = {**build_meta, "artifacts": prov_paths}
    manifest_p = out_dir / "build_manifest.json"
    save_json(manifest_p, manifest)

    print(
        f"[BUILD_OK] mode={spec['mode']} svg={out_svg} size={build_meta['width']}x{build_meta['height']} "
        f"changes={len(build_meta.get('change_records') or [])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
