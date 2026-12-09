#!/usr/bin/env python3
"""Deterministic, layered, editable SVG Graphical Abstract builder from ga_spec.json."""

from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ga_common import (  # noqa: E402
    count_editorial_words,
    estimate_text_width,
    get_font_stack,
    normalize_spec,
    read_json,
    resolve_palette,
    slugify,
    wcag_contrast_ratio,
    wrap_text,
    write_json,
    write_text_lf,
    xml_escape,
)
from motif_library import render_mini_chart, render_motif  # noqa: E402


def _role_colors(role: str, pal: Dict[str, Any]) -> Tuple[str, str]:
    r = (role or "method").lower()
    if r in ("problem", "challenge", "background", "comparison"):
        return pal["accent_problem"], pal["accent_problem_soft"]
    if r in ("result", "outcome", "data", "performance"):
        return pal["accent_result"], pal["accent_result_soft"]
    if r in ("conclusion", "impact", "takeaway"):
        return pal["accent_conclusion"], pal["accent_conclusion_soft"]
    return pal["accent_method"], pal["accent_method_soft"]


def _choose_layout(spec: Dict[str, Any], w: int, h: int, n_panels: int) -> str:
    req = str(spec.get("layout") or "auto").strip().lower()
    if req == "four_panel_horizontal":
        req = "four_stage_horizontal"
    if req and req != "auto":
        return req
    ar = w / float(h)
    if ar < 0.75:
        return "vertical_flow"
    if 0.85 <= ar <= 1.25:
        return "quadrant_square"
    if n_panels == 2:
        return "two_panel_comparison"
    if n_panels == 4:
        return "four_stage_horizontal"
    return "three_panel_horizontal"


def _compute_panel_rects(
    layout: str,
    panels: List[Dict[str, Any]],
    area: Tuple[float, float, float, float],
    gutter: float,
) -> Tuple[List[Tuple[float, float, float, float]], List[Tuple[int, int, str]]]:
    """Return panel bounding rects and default connector pairs (from_idx, to_idx, direction)."""
    ax, ay, aw, ah = area
    n = len(panels)
    if n == 0:
        return [], []

    if layout == "vertical_flow":
        vg = max(24.0, gutter)
        weights = [p["width_weight"] if p["width_weight"] > 0 else 1.0 for p in panels]
        tot = sum(weights)
        usable_h = ah - vg * (n - 1)
        rects = []
        cur_y = ay
        for wt in weights:
            ph = usable_h * (wt / tot)
            rects.append((ax, cur_y, aw, ph))
            cur_y += ph + vg
        conns = [(i, i + 1, "down") for i in range(n - 1)]
        return rects, conns

    if layout == "quadrant_square":
        hg = max(26.0, gutter)
        vg = max(26.0, gutter)
        if n == 3:
            top_h = (ah - vg) * 0.50
            bot_h = (ah - vg) * 0.50
            w1 = (aw - hg) * 0.45
            w2 = (aw - hg) * 0.55
            rects = [
                (ax, ay, w1, top_h),
                (ax + w1 + hg, ay, w2, top_h),
                (ax, ay + top_h + vg, aw, bot_h),
            ]
            conns = [(0, 1, "right"), (1, 2, "down")]
            return rects, conns
        if n == 4:
            cw = (aw - hg) / 2.0
            ch = (ah - vg) / 2.0
            rects = [
                (ax, ay, cw, ch),
                (ax + cw + hg, ay, cw, ch),
                (ax, ay + ch + vg, cw, ch),
                (ax + cw + hg, ay + ch + vg, cw, ch),
            ]
            conns = [(0, 1, "right"), (1, 3, "down"), (2, 3, "right")]
            return rects, conns
        # Fallback 2 panels stacked
        ch = (ah - vg) / n
        return [(ax, ay + i * (ch + vg), aw, ch) for i in range(n)], [(i, i + 1, "down") for i in range(n - 1)]

    # Horizontal ribbon (2, 3, or 4 panels)
    hg = 22.0 if n >= 4 else max(24.0, gutter)
    default_w = {
        2: [0.48, 0.52],
        3: [0.27, 0.41, 0.32],
        4: [0.22, 0.29, 0.28, 0.21],
    }.get(n, [1.0 / n] * n)
    weights = [p["width_weight"] if p["width_weight"] > 0 else default_w[min(i, len(default_w) - 1)] for i, p in enumerate(panels)]
    tot = sum(weights)
    usable_w = aw - hg * (n - 1)
    rects = []
    cur_x = ax
    for wt in weights:
        pw = usable_w * (wt / tot)
        rects.append((cur_x, ay, pw, ah))
        cur_x += pw + hg
    conns = [(i, i + 1, "right") for i in range(n - 1)]
    return rects, conns


def _svg_defs(pal: Dict[str, Any]) -> str:
    return f"""  <defs>
    <marker id="arrow-primary" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{pal['arrow_color']}"/>
    </marker>
    <marker id="arrow-result" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{pal['accent_result']}"/>
    </marker>
    <marker id="inhibit-tbar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <line x1="8" y1="1.2" x2="8" y2="8.8" stroke="{pal['alert_negative']}" stroke-width="2.2" stroke-linecap="round"/>
    </marker>
    <pattern id="pat-hatch" width="6" height="6" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">
      <line x1="0" y1="0" x2="0" y2="6" stroke="#FFFFFF" stroke-width="2"/>
    </pattern>
    <pattern id="pat-dots" width="6" height="6" patternUnits="userSpaceOnUse">
      <circle cx="3" cy="3" r="1.2" fill="#FFFFFF"/>
    </pattern>
    <linearGradient id="bg-subtle" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{pal['canvas_bg']}"/>
      <stop offset="100%" stop-color="#F8FAFC"/>
    </linearGradient>
  </defs>"""


def _resolve_data_file(data_file: str, search_dirs: Optional[List[Path]] = None) -> Optional[Path]:
    raw = Path(data_file)
    if raw.is_file():
        return raw
    for d in (search_dirs or []):
        cand = Path(d) / data_file
        if cand.is_file():
            return cand
    inp = Path("/input") / data_file
    return inp if inp.is_file() else None


def resolve_csv_mini_chart(chart: Dict[str, Any], search_dirs: Optional[List[Path]] = None) -> Dict[str, Any]:
    """Bind a mini_chart directly to a real CSV/TSV file with optional mean_sd/mean_sem/none replicate aggregation."""
    data_file = str(chart.get("data_file") or "").strip()
    if not data_file:
        return chart
    path = _resolve_data_file(data_file, search_dirs)
    if path is None:
        return chart

    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = [ln for ln in raw_text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return chart

    reader = csv.DictReader(lines, delimiter=delim)
    headers = [h.strip() for h in (reader.fieldnames or []) if h]
    x_col = str(chart.get("x_col") or (headers[0] if headers else "")).strip()
    y_col = str(chart.get("y_col") or (headers[1] if len(headers) > 1 else "")).strip()
    group_col = str(chart.get("group_col") or "").strip()
    agg = str(chart.get("aggregate") or "mean_sd").strip().lower()
    if not x_col or not y_col or x_col not in headers or y_col not in headers:
        return chart

    # Preserve encounter order for x categories and series groups
    x_order: List[str] = []
    group_order: List[str] = []
    buckets: Dict[Tuple[str, str], List[Tuple[int, float]]] = {}
    scatter_pts: Dict[str, List[Tuple[int, float, float]]] = {}

    for row_idx, row in enumerate(reader, start=2):
        xv = str(row.get(x_col, "")).strip()
        yv_raw = str(row.get(y_col, "")).strip()
        if not xv or not yv_raw:
            continue
        try:
            yv = float(yv_raw)
        except ValueError:
            continue
        gv = str(row.get(group_col, "")).strip() if (group_col and group_col in headers) else y_col
        if xv not in x_order:
            x_order.append(xv)
        if gv not in group_order:
            group_order.append(gv)
        buckets.setdefault((gv, xv), []).append((row_idx, yv))
        if chart.get("type") == "scatter":
            try:
                scatter_pts.setdefault(gv, []).append((row_idx, float(xv), yv))
            except ValueError:
                pass

    if not x_order or not group_order:
        return chart

    resolved = dict(chart)
    if chart.get("type") == "scatter" and agg == "none" and scatter_pts:
        series_list = []
        row_map = {}
        for gv in group_order:
            pts_rec = scatter_pts.get(gv, [])
            series_list.append({
                "name": gv,
                "values": [],
                "errors": [],
                "points": [[x, y] for _, x, y in pts_rec],
                "n_per_point": [1] * len(pts_rec),
                "color": "",
                "provenance": f"{path.name} ({x_col}, {y_col})",
            })
            row_map[gv] = [r for r, _, _ in pts_rec]
        resolved["series"] = series_list
        resolved["csv_provenance"] = {
            "file": path.name,
            "x_col": x_col,
            "y_col": y_col,
            "group_col": group_col or None,
            "aggregate": agg,
            "rows_by_group": row_map,
        }
        return resolved

    series_list: List[Dict[str, Any]] = []
    row_provenance: List[Dict[str, Any]] = []
    for gv in group_order:
        vals: List[float] = []
        errs: List[float] = []
        ns: List[int] = []
        for xv in x_order:
            items = buckets.get((gv, xv), [])
            if not items:
                vals.append(0.0)
                errs.append(0.0)
                ns.append(0)
                continue
            row_nums = [r for r, _ in items]
            ys = [v for _, v in items]
            n = len(ys)
            if agg == "none" or n == 1:
                mean_v = ys[0] if agg == "none" else sum(ys) / n
                err_v = 0.0
            else:
                mean_v = sum(ys) / n
                var = sum((v - mean_v) ** 2 for v in ys) / (n - 1) if n > 1 else 0.0
                sd = math.sqrt(var)
                err_v = sd / math.sqrt(n) if agg == "mean_sem" else sd
            vals.append(round(mean_v, 3))
            errs.append(round(err_v, 3))
            ns.append(n)
            row_provenance.append({
                "group": gv,
                "category": xv,
                "n": n,
                "mean": round(mean_v, 3),
                "error": round(err_v, 3),
                "error_type": agg,
                "csv_rows": row_nums,
            })
        series_list.append({
            "name": gv,
            "values": vals,
            "errors": errs if any(e > 0 for e in errs) else [],
            "n_per_point": ns,
            "points": [],
            "color": "",
            "provenance": f"{path.name} ({y_col}, {agg})",
        })

    resolved["categories"] = x_order
    resolved["series"] = series_list
    if len(series_list) > 1 and resolved.get("type") == "bar":
        resolved["type"] = "grouped_bar"
    if not resolved.get("provenance"):
        resolved["provenance"] = f"{path.name} ({x_col} vs {y_col}, {agg})"
    resolved["csv_provenance"] = {
        "file": path.name,
        "x_col": x_col,
        "y_col": y_col,
        "group_col": group_col or None,
        "aggregate": agg,
        "points": row_provenance,
    }
    return resolved


def build_graphical_abstract(spec_raw: Dict[str, Any], search_dirs: Optional[List[Path]] = None) -> Dict[str, Any]:
    """Generate layered editable SVG, provenance_map, and layout_manifest from normalized ga_spec."""
    spec = normalize_spec(spec_raw)
    # Resolve any CSV/TSV-bound mini_charts directly from source data files before layout
    for panel in spec.get("panels", []):
        mc = panel.get("mini_chart")
        if isinstance(mc, dict) and mc.get("data_file"):
            panel["mini_chart"] = resolve_csv_mini_chart(mc, search_dirs=search_dirs)
    journal = spec["resolved_journal"]
    pal = resolve_palette(spec["palette"])

    w = int(journal["width_px"])
    h = int(journal["height_px"])
    margin = float(journal.get("safe_margin_px", 18))
    font_stack = get_font_stack(spec["language"], spec.get("contains_cjk", False))

    # Scale typography for TOC-thumbnail survivability (large, crisp editorial hierarchy)
    toc_w = float(journal.get("toc_preview_width_px", 400))
    toc_min_px = max(14.0, round(4.6 * (w / max(200.0, toc_w)), 1))
    min_floor = max(float(journal.get("min_canvas_font_px", 13.0)), min(18.0, toc_min_px))
    scale = min(w / 1328.0, h / 531.0)
    scale = max(0.92, min(1.38, scale))
    base_font = max(min_floor + 1.0, round(15.5 * scale, 1))
    title_font = max(base_font + 6.5, round(23.0 * scale, 1))
    panel_title_font = max(base_font + 3.0, round(18.5 * scale, 1))
    badge_font = max(min_floor, round(13.5 * scale, 1))
    footer_font = max(min_floor, round(14.0 * scale, 1))

    panels = spec["panels"]
    layout = _choose_layout(spec, w, h, len(panels))

    show_header = spec["show_header"] and bool(spec["title"] or spec["takeaway_conclusion"])
    has_footer_content = bool(spec["legend"] or spec["conditions"] or spec["scale_bar"] or spec["takeaway_conclusion"])
    show_footer = spec["show_footer_legend"] and has_footer_content

    header_h = (56.0 if h < 620 else 76.0) if show_header else 0.0
    footer_h = (36.0 if h < 620 else 48.0) if show_footer else 0.0

    # Tracking structures for QA & provenance
    text_boxes: List[Dict[str, Any]] = []
    provenance_items: List[Dict[str, Any]] = []
    series_colors: List[str] = []
    series_styles: List[str] = []

    layer_bg: List[str] = [
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="url(#bg-subtle)"/>',
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="6" fill="none" stroke="{pal["panel_border"]}" stroke-width="1"/>',
    ]
    layer_header: List[str] = []
    layer_panels: List[str] = []
    layer_motifs: List[str] = []
    layer_charts: List[str] = []
    layer_kpis: List[str] = []
    layer_connectors: List[str] = []
    layer_footer: List[str] = []
    layer_labels: List[str] = []

    # 1. Header Banner
    if show_header:
        hx, hy, hw = margin, margin * 0.7, w - 2 * margin
        layer_header.append(
            f'<rect x="{hx:.1f}" y="{hy:.1f}" width="{hw:.1f}" height="{header_h:.1f}" rx="8" fill="{pal["header_bg"]}"/>'
        )
        # Optional right-side condition/subtitle pill if wide enough
        right_pill_w = 0.0
        sub_txt = spec.get("subtitle", "").strip()
        if sub_txt and w >= 1100:
            sub_fs = max(min_floor, footer_font)
            sub_lines = wrap_text(sub_txt, hw * 0.34, sub_fs, max_lines=1)
            if sub_lines:
                sub_s = sub_lines[0]
                right_pill_w = min(hw * 0.36, estimate_text_width(sub_s, sub_fs) + 20.0)
                px_s = hx + hw - right_pill_w - 12.0
                py_s = hy + (header_h - 26.0) / 2.0
                layer_header.append(
                    f'<rect x="{px_s:.1f}" y="{py_s:.1f}" width="{right_pill_w:.1f}" height="26" rx="13" fill="#FFFFFF" fill-opacity="0.14" stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="1"/>'
                )
                ty_s = py_s + 17.5
                layer_labels.append(
                    f'<text id="header_subtitle" x="{px_s + right_pill_w / 2:.1f}" y="{ty_s:.1f}" text-anchor="middle" '
                    f'font-family="{xml_escape(font_stack)}" font-size="{sub_fs:.1f}" font-weight="500" fill="{pal["header_text"]}" '
                    f'data-role="subtitle">{xml_escape(sub_s)}</text>'
                )
                text_boxes.append({
                    "id": "header_subtitle", "text": sub_s,
                    "x": round(px_s + 6, 1), "y": round(py_s + 4, 1), "w": round(right_pill_w - 12, 1), "h": 18.0,
                    "font_size": sub_fs, "fg": pal["header_text"], "bg": pal["header_bg"], "role": "subtitle", "provenance": "case_header",
                })

        title_max_w = hw - 28.0 - (right_pill_w + 16.0 if right_pill_w > 0 else 0.0)
        t_fs = title_font
        t_lines = wrap_text(spec["title"] or "Graphical Abstract", title_max_w, t_fs, max_lines=1, bold=True)
        if estimate_text_width(spec["title"] or "", t_fs, bold=True) > title_max_w:
            t_fs = max(panel_title_font, round(title_font * 0.88, 1))
            t_lines = wrap_text(spec["title"] or "Graphical Abstract", title_max_w, t_fs, max_lines=1, bold=True)
        t_text = t_lines[0] if t_lines else "Graphical Abstract"
        ty = hy + header_h / 2.0 + t_fs * 0.34
        layer_labels.append(
            f'<text id="header_title" x="{hx + 16.0:.1f}" y="{ty:.1f}" text-anchor="start" '
            f'font-family="{xml_escape(font_stack)}" font-size="{t_fs:.1f}" font-weight="700" fill="{pal["header_text"]}" '
            f'data-role="title">{xml_escape(t_text)}</text>'
        )
        tw_est = estimate_text_width(t_text, t_fs, bold=True)
        text_boxes.append({
            "id": "header_title", "text": t_text,
            "x": round(hx + 16.0, 1), "y": round(ty - t_fs * 0.85, 1), "w": round(tw_est, 1), "h": round(t_fs * 1.15, 1),
            "font_size": t_fs, "fg": pal["header_text"], "bg": pal["header_bg"], "role": "title", "provenance": "case_header",
        })

    # 2. Main Panels Region
    top_y = (margin * 0.7 + header_h + 10.0) if show_header else margin
    bot_margin = (footer_h + margin * 0.7 + 10.0) if show_footer else margin
    main_h = max(180.0, h - top_y - bot_margin)
    main_area = (margin, top_y, w - 2 * margin, main_h)
    gutter = 28.0 if w >= 1100 else 22.0

    panel_rects, default_conns = _compute_panel_rects(layout, panels, main_area, gutter)
    panel_id_to_idx = {p["id"]: i for i, p in enumerate(panels)}

    for idx, (panel, rect) in enumerate(zip(panels, panel_rects)):
        px, py, pw, ph = rect
        pid = panel["id"]
        accent, soft = _role_colors(panel["role"], pal)
        p_prov = panel.get("provenance") or f"panel_{idx + 1}"

        # Card container + top accent strip
        layer_panels.append(
            f'<g id="{xml_escape(pid)}" data-role="{xml_escape(panel["role"])}" data-provenance="{xml_escape(p_prov)}">'
            f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="9" fill="{pal["panel_bg"]}" stroke="{pal["panel_border"]}" stroke-width="1.2"/>'
            f'<rect x="{px + 1:.1f}" y="{py + 1:.1f}" width="{pw - 2:.1f}" height="5" rx="3" fill="{accent}"/>'
            f'</g>'
        )

        inner_pad = 12.0 if pw >= 260 else 9.0
        ix = px + inner_pad
        iw = pw - 2 * inner_pad
        cur_y = py + 14.0

        # Step badge pill
        badge_txt = panel.get("step_badge", f"{idx + 1}").strip()
        if badge_txt:
            bw = min(iw * 0.78, estimate_text_width(badge_txt, badge_font, bold=True) + 16.0)
            bh = badge_font + 8.0
            layer_panels.append(
                f'<rect x="{ix:.1f}" y="{cur_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="4" fill="{soft}" stroke="{accent}" stroke-opacity="0.45" stroke-width="1"/>'
            )
            by_t = cur_y + bh * 0.72
            layer_labels.append(
                f'<text id="{pid}_badge" x="{ix + 8.0:.1f}" y="{by_t:.1f}" text-anchor="start" '
                f'font-family="{xml_escape(font_stack)}" font-size="{badge_font:.1f}" font-weight="700" fill="{accent}" '
                f'data-role="step_badge" data-provenance="{xml_escape(p_prov)}">{xml_escape(badge_txt)}</text>'
            )
            text_boxes.append({
                "id": f"{pid}_badge", "text": badge_txt,
                "x": round(ix + 6, 1), "y": round(cur_y + 2, 1), "w": round(bw - 12, 1), "h": round(bh - 4, 1),
                "font_size": badge_font, "fg": accent, "bg": soft, "role": "step_badge", "provenance": p_prov,
            })
            cur_y += bh + 6.0

        # Panel Title
        pt_lines = wrap_text(panel["title"], iw, panel_title_font, max_lines=2, bold=True)
        pt_lh = panel_title_font * 1.18
        if pt_lines:
            ty_p = cur_y + panel_title_font * 0.85
            tspans = "".join(
                f'<tspan x="{ix:.1f}" dy="{"0" if li == 0 else f"{pt_lh:.1f}"}">{xml_escape(ln)}</tspan>'
                for li, ln in enumerate(pt_lines)
            )
            layer_labels.append(
                f'<text id="{pid}_title" x="{ix:.1f}" y="{ty_p:.1f}" text-anchor="start" '
                f'font-family="{xml_escape(font_stack)}" font-size="{panel_title_font:.1f}" font-weight="700" fill="{pal["text_primary"]}" '
                f'data-role="panel_title" data-provenance="{xml_escape(p_prov)}">{tspans}</text>'
            )
            tw_p = max(estimate_text_width(ln, panel_title_font, bold=True) for ln in pt_lines)
            text_boxes.append({
                "id": f"{pid}_title", "text": " ".join(pt_lines),
                "x": round(ix, 1), "y": round(cur_y, 1), "w": round(min(iw, tw_p), 1), "h": round(len(pt_lines) * pt_lh, 1),
                "font_size": panel_title_font, "fg": pal["text_primary"], "bg": pal["panel_bg"], "role": "panel_title", "provenance": p_prov,
            })
            cur_y += len(pt_lines) * pt_lh + 8.0

        # Compute bottom-reserved heights for KPIs and Bullets so visual block never collides
        bottom_y = py + ph - 10.0
        kpis = panel.get("kpis") or []
        bullets = panel.get("bullets") or []
        has_motif = bool(panel.get("motif") and panel["motif"].get("type") not in (None, "", "none"))
        has_chart = bool(panel.get("mini_chart") and (panel["mini_chart"].get("series") or panel["mini_chart"].get("matrix")))

        kpi_h = (72.0 if ph >= 420 else (60.0 if ph >= 320 else 52.0)) if kpis else 0.0
        b_fs = max(min_floor, base_font * 0.94)
        b_lh = b_fs * 1.24

        # Pre-wrap bullets to know exact height
        wrapped_bullets: List[Tuple[Dict[str, Any], List[str]]] = []
        avail_for_bullets = max(0.0, bottom_y - cur_y - kpi_h - (125.0 if (has_motif or has_chart) else 0.0))
        used_bh = 0.0
        max_b_lines = 2 if ph >= 360 else 1
        for b in bullets[:3]:
            blines = wrap_text(b["text"], iw - 14.0, b_fs, max_lines=max_b_lines)
            bh_item = len(blines) * b_lh + 4.0
            if used_bh + bh_item <= avail_for_bullets or not (has_motif or has_chart):
                wrapped_bullets.append((b, blines))
                used_bh += bh_item

        visual_bottom = bottom_y - (kpi_h + (8.0 if kpi_h else 0.0)) - (used_bh + (6.0 if used_bh else 0.0))
        visual_h = max(84.0, visual_bottom - cur_y)

        # Render Motif and/or Mini-Chart cleanly
        if has_motif and has_chart:
            # Side-by-side if wide panel, else stacked
            if iw >= 460:
                mw = iw * 0.48
                cw = iw - mw - 10.0
                m_res = render_motif(panel["motif"], (ix, cur_y, mw, visual_h), pal, font_stack, base_font, pid, accent, soft)
                c_res = render_mini_chart(panel["mini_chart"], (ix + mw + 10.0, cur_y, cw, visual_h), pal, font_stack, base_font, pid)
            else:
                mh = visual_h * 0.47
                ch = visual_h - mh - 8.0
                m_res = render_motif(panel["motif"], (ix, cur_y, iw, mh), pal, font_stack, base_font, pid, accent, soft)
                c_res = render_mini_chart(panel["mini_chart"], (ix, cur_y + mh + 8.0, iw, ch), pal, font_stack, base_font, pid)
            layer_motifs.append(m_res["svg"])
            layer_charts.append(c_res["svg"])
            text_boxes.extend(m_res["text_boxes"] + c_res["text_boxes"])
            provenance_items.extend(m_res["provenance"] + c_res["provenance"])
            series_colors.extend(c_res.get("series_colors", []))
            series_styles.extend(c_res.get("series_styles", []))
            cur_y = visual_bottom + 6.0
        elif has_motif:
            m_res = render_motif(panel["motif"], (ix, cur_y, iw, visual_h), pal, font_stack, base_font, pid, accent, soft)
            layer_motifs.append(m_res["svg"])
            text_boxes.extend(m_res["text_boxes"])
            provenance_items.extend(m_res["provenance"])
            cur_y = visual_bottom + 6.0
        elif has_chart:
            c_res = render_mini_chart(panel["mini_chart"], (ix, cur_y, iw, visual_h), pal, font_stack, base_font, pid)
            layer_charts.append(c_res["svg"])
            text_boxes.extend(c_res["text_boxes"])
            provenance_items.extend(c_res["provenance"])
            series_colors.extend(c_res.get("series_colors", []))
            series_styles.extend(c_res.get("series_styles", []))
            cur_y = visual_bottom + 6.0

        # Render concise Bullets
        for bi, (b, blines) in enumerate(wrapped_bullets):
            b_prov = b.get("provenance") or p_prov
            cy_dot = cur_y + b_fs * 0.52
            layer_panels.append(f'<circle cx="{ix + 4.0:.1f}" cy="{cy_dot:.1f}" r="3.0" fill="{accent}"/>')
            ty_b = cur_y + b_fs * 0.86
            tspans = "".join(
                f'<tspan x="{ix + 13.0:.1f}" dy="{"0" if li == 0 else f"{b_lh:.1f}"}">{xml_escape(ln)}</tspan>'
                for li, ln in enumerate(blines)
            )
            layer_labels.append(
                f'<text id="{pid}_b{bi}" x="{ix + 13.0:.1f}" y="{ty_b:.1f}" text-anchor="start" '
                f'font-family="{xml_escape(font_stack)}" font-size="{b_fs:.1f}" font-weight="{"600" if b.get("emphasis") else "400"}" '
                f'fill="{pal["text_secondary"]}" data-role="bullet" data-provenance="{xml_escape(b_prov)}">{tspans}</text>'
            )
            bw_max = max(estimate_text_width(ln, b_fs) for ln in blines)
            text_boxes.append({
                "id": f"{pid}_b{bi}", "text": " ".join(blines),
                "x": round(ix + 13.0, 1), "y": round(cur_y, 1), "w": round(min(iw - 14.0, bw_max), 1), "h": round(len(blines) * b_lh, 1),
                "font_size": b_fs, "fg": pal["text_secondary"], "bg": pal["panel_bg"], "role": "bullet", "provenance": b_prov,
            })
            provenance_items.append({"element_id": f"{pid}_b{bi}", "kind": "bullet", "text": b["text"], "provenance": b_prov})
            cur_y += len(blines) * b_lh + 4.0

        # Render Headline KPI Badges at bottom of panel
        if kpis:
            ky = bottom_y - kpi_h
            n_k = min(3, len(kpis))
            kgap = 8.0
            kw = (iw - kgap * (n_k - 1)) / n_k
            for ki, kpi in enumerate(kpis[:n_k]):
                kx = ix + ki * (kw + kgap)
                tone = kpi.get("tone", "accent")
                if tone == "positive":
                    k_col, k_bg = pal["alert_positive"], pal["accent_result_soft"]
                elif tone == "negative":
                    k_col, k_bg = pal["alert_negative"], "#FEE2E2"
                else:
                    k_col, k_bg = accent, soft
                k_prov = kpi.get("provenance") or p_prov
                kid = f"{pid}_kpi_{ki}"

                layer_kpis.append(
                    f'<g id="{kid}" data-role="kpi_badge" data-provenance="{xml_escape(k_prov)}">'
                    f'<rect x="{kx:.1f}" y="{ky:.1f}" width="{kw:.1f}" height="{kpi_h:.1f}" rx="7" fill="{k_bg}" stroke="{k_col}" stroke-width="1.3"/>'
                    f'</g>'
                )
                val_str = f"{kpi['value']} {kpi['unit']}".strip() if kpi.get("unit") and kpi["unit"] not in kpi["value"] else kpi["value"]
                v_fs = max(base_font + 5.0, min(28.0, panel_title_font + 6.0))
                while v_fs > base_font and estimate_text_width(val_str, v_fs, bold=True) > kw - 12.0:
                    v_fs -= 1.0
                val_y = ky + kpi_h * 0.44
                layer_labels.append(
                    f'<text id="{kid}_val" x="{kx + kw / 2:.1f}" y="{val_y:.1f}" text-anchor="middle" '
                    f'font-family="{xml_escape(font_stack)}" font-size="{v_fs:.1f}" font-weight="800" fill="{k_col}" '
                    f'data-role="kpi_value" data-provenance="{xml_escape(k_prov)}">{xml_escape(val_str)}</text>'
                )
                text_boxes.append({
                    "id": f"{kid}_val", "text": val_str,
                    "x": round(kx + 4, 1), "y": round(val_y - v_fs * 0.85, 1), "w": round(kw - 8, 1), "h": round(v_fs * 1.1, 1),
                    "font_size": v_fs, "fg": k_col, "bg": k_bg, "role": "kpi_value", "provenance": k_prov,
                })

                sub_line = kpi["label"]
                if kpi.get("delta"):
                    cand = f"{sub_line} ({kpi['delta']})" if sub_line else kpi["delta"]
                    sub_line = cand if estimate_text_width(cand, min_floor * 0.85, bold=True) <= kw - 8.0 else f"{sub_line} · {kpi['delta']}"
                l_fs = max(min_floor - 0.5, base_font * 0.84)
                while l_fs > max(11.5, min_floor - 2.0) and estimate_text_width(sub_line, l_fs, bold=True) > kw - 10.0:
                    l_fs -= 0.5
                lbl_wrapped = wrap_text(sub_line, kw - 10.0, l_fs, max_lines=1, bold=True)
                lbl_s = lbl_wrapped[0] if lbl_wrapped else sub_line
                lbl_y = ky + kpi_h * 0.80
                layer_labels.append(
                    f'<text id="{kid}_lbl" x="{kx + kw / 2:.1f}" y="{lbl_y:.1f}" text-anchor="middle" '
                    f'font-family="{xml_escape(font_stack)}" font-size="{l_fs:.1f}" font-weight="600" fill="{pal["text_primary"]}" '
                    f'data-role="kpi_label" data-provenance="{xml_escape(k_prov)}">{xml_escape(lbl_s)}</text>'
                )
                text_boxes.append({
                    "id": f"{kid}_lbl", "text": lbl_s,
                    "x": round(kx + 4, 1), "y": round(lbl_y - l_fs * 0.85, 1), "w": round(kw - 8, 1), "h": round(l_fs * 1.1, 1),
                    "font_size": l_fs, "fg": pal["text_primary"], "bg": k_bg, "role": "kpi_label", "provenance": k_prov,
                })
                provenance_items.append({
                    "element_id": kid, "kind": "kpi", "value": kpi["value"], "unit": kpi["unit"],
                    "label": kpi["label"], "delta": kpi.get("delta", ""), "provenance": k_prov,
                })

    # 3. Inter-Panel Flow Connectors
    spec_conn_map = {}
    for c in spec.get("connectors", []):
        fi = panel_id_to_idx.get(c["from_panel"])
        ti = panel_id_to_idx.get(c["to_panel"])
        if fi is not None and ti is not None:
            spec_conn_map[(fi, ti)] = c

    for ci, (fi, ti, direction) in enumerate(default_conns):
        r1 = panel_rects[fi]
        r2 = panel_rects[ti]
        cmeta = spec_conn_map.get((fi, ti), {})
        rel = cmeta.get("relation", "flow")
        marker = "url(#inhibit-tbar)" if rel == "inhibit" else ("url(#arrow-result)" if rel == "convert" else "url(#arrow-primary)")
        dash = ' stroke-dasharray="5,3"' if rel == "indirect" else ""
        stroke_c = pal["accent_result"] if rel == "convert" else pal["arrow_color"]

        if direction == "right":
            x1 = r1[0] + r1[2] + 3.0
            x2 = r2[0] - 4.0
            cy_c = min(r1[1] + r1[3], r2[1] + r2[3]) - min(r1[3], r2[3]) / 2.0
            layer_connectors.append(
                f'<line id="conn_{ci}" x1="{x1:.1f}" y1="{cy_c:.1f}" x2="{x2:.1f}" y2="{cy_c:.1f}" '
                f'stroke="{stroke_c}" stroke-width="3.2"{dash} marker-end="{marker}"/>'
            )
        else:
            cx_c = r1[0] + r1[2] / 2.0
            if r2[0] + r2[2] < cx_c or r2[0] > cx_c:
                cx_c = (max(r1[0], r2[0]) + min(r1[0] + r1[2], r2[0] + r2[2])) / 2.0
            y1 = r1[1] + r1[3] + 3.0
            y2 = r2[1] - 4.0
            layer_connectors.append(
                f'<line id="conn_{ci}" x1="{cx_c:.1f}" y1="{y1:.1f}" x2="{cx_c:.1f}" y2="{y2:.1f}" '
                f'stroke="{stroke_c}" stroke-width="3.2"{dash} marker-end="{marker}"/>'
            )

    # 4. Footer Strip: Legend, Scale Bar, Experimental Conditions, and Takeaway
    if show_footer:
        fx, fy, fw = margin, h - footer_h - margin * 0.6, w - 2 * margin
        layer_footer.append(
            f'<rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{footer_h:.1f}" rx="7" fill="#F1F5F9" stroke="{pal["panel_border"]}" stroke-width="1"/>'
        )
        cur_fx = fx + 12.0
        f_mid_y = fy + footer_h / 2.0
        ser_pal = pal.get("series", [])

        # Legend items on left
        for li, item in enumerate(spec.get("legend", [])[:4]):
            s_idx = int(item.get("series_index", li)) % len(ser_pal)
            col = item.get("color") or ser_pal[s_idx]["hex"]
            shape = item.get("shape", "swatch")
            lbl = item["label"]
            if item.get("unit"):
                lbl = f"{lbl} ({item['unit']})"
            lbl_w = estimate_text_width(lbl, footer_font)
            if cur_fx + 22.0 + lbl_w > fx + fw * 0.62 and (spec.get("conditions") or spec.get("takeaway_conclusion")):
                break
            icon_pad = 22.0 if shape in ("arrow", "inhibit", "dashed", "line") else 17.0
            if shape == "arrow":
                layer_footer.append(f'<line x1="{cur_fx:.1f}" y1="{f_mid_y:.1f}" x2="{cur_fx + 16:.1f}" y2="{f_mid_y:.1f}" stroke="{pal["arrow_color"]}" stroke-width="2" marker-end="url(#arrow-primary)"/>')
            elif shape == "inhibit":
                layer_footer.append(f'<line x1="{cur_fx:.1f}" y1="{f_mid_y:.1f}" x2="{cur_fx + 16:.1f}" y2="{f_mid_y:.1f}" stroke="{pal["alert_negative"]}" stroke-width="2" marker-end="url(#inhibit-tbar)"/>')
            elif shape == "dashed":
                layer_footer.append(f'<line x1="{cur_fx:.1f}" y1="{f_mid_y:.1f}" x2="{cur_fx + 16:.1f}" y2="{f_mid_y:.1f}" stroke="{col}" stroke-width="2.4" stroke-dasharray="4,2"/>')
            elif shape == "line":
                layer_footer.append(f'<line x1="{cur_fx:.1f}" y1="{f_mid_y:.1f}" x2="{cur_fx + 16:.1f}" y2="{f_mid_y:.1f}" stroke="{col}" stroke-width="2.6"/>')
            else:
                layer_footer.append(f'<rect x="{cur_fx:.1f}" y="{f_mid_y - 5.5:.1f}" width="12" height="11" rx="2.5" fill="{col}"/>')
            layer_labels.append(
                f'<text id="legend_{li}" x="{cur_fx + icon_pad:.1f}" y="{f_mid_y + footer_font * 0.35:.1f}" text-anchor="start" '
                f'font-family="{xml_escape(font_stack)}" font-size="{footer_font:.1f}" font-weight="500" fill="{pal["text_primary"]}" '
                f'data-role="legend" data-provenance="{xml_escape(item.get("provenance") or "legend")}">{xml_escape(lbl)}</text>'
            )
            text_boxes.append({
                "id": f"legend_{li}", "text": lbl,
                "x": round(cur_fx + icon_pad, 1), "y": round(f_mid_y - footer_font * 0.55, 1), "w": round(lbl_w, 1), "h": round(footer_font * 1.1, 1),
                "font_size": footer_font, "fg": pal["text_primary"], "bg": "#F1F5F9", "role": "legend", "provenance": item.get("provenance") or "legend",
            })
            cur_fx += (icon_pad + 12.0) + lbl_w

        # Scale bar if present
        if spec.get("scale_bar") and cur_fx + 120.0 < fx + fw:
            sb_lbl = spec["scale_bar"]["label"]
            sb_w = estimate_text_width(sb_lbl, footer_font)
            layer_footer.append(
                f'<line x1="{cur_fx:.1f}" y1="{f_mid_y + 2:.1f}" x2="{cur_fx + 28:.1f}" y2="{f_mid_y + 2:.1f}" stroke="{pal["text_primary"]}" stroke-width="2.4"/>'
                f'<line x1="{cur_fx:.1f}" y1="{f_mid_y - 3:.1f}" x2="{cur_fx:.1f}" y2="{f_mid_y + 6:.1f}" stroke="{pal["text_primary"]}" stroke-width="1.6"/>'
                f'<line x1="{cur_fx + 28:.1f}" y1="{f_mid_y - 3:.1f}" x2="{cur_fx + 28:.1f}" y2="{f_mid_y + 6:.1f}" stroke="{pal["text_primary"]}" stroke-width="1.6"/>'
            )
            layer_labels.append(
                f'<text id="scale_bar_lbl" x="{cur_fx + 34.0:.1f}" y="{f_mid_y + footer_font * 0.35:.1f}" text-anchor="start" '
                f'font-family="{xml_escape(font_stack)}" font-size="{footer_font:.1f}" font-weight="600" fill="{pal["text_primary"]}" '
                f'data-role="scale_bar" data-provenance="{xml_escape(spec["scale_bar"].get("provenance") or "scale_bar")}">{xml_escape(sb_lbl)}</text>'
            )
            text_boxes.append({
                "id": "scale_bar_lbl", "text": sb_lbl,
                "x": round(cur_fx + 34.0, 1), "y": round(f_mid_y - footer_font * 0.55, 1), "w": round(sb_w, 1), "h": round(footer_font * 1.1, 1),
                "font_size": footer_font, "fg": pal["text_primary"], "bg": "#F1F5F9", "role": "scale_bar", "provenance": spec["scale_bar"].get("provenance") or "scale_bar",
            })
            cur_fx += 44.0 + sb_w

        # Right side of footer: Conditions or concise Takeaway pill
        right_parts: List[str] = []
        if spec.get("conditions"):
            right_parts.append(" | ".join(spec["conditions"][:4]))
        elif spec.get("takeaway_conclusion"):
            right_parts.append(spec["takeaway_conclusion"])

        if right_parts:
            avail_right = (fx + fw - 12.0) - (cur_fx + 10.0)
            if avail_right >= 120.0:
                r_txt = wrap_text(right_parts[0], avail_right, footer_font, max_lines=1, bold=True)[0]
                rw = estimate_text_width(r_txt, footer_font, bold=True)
                layer_labels.append(
                    f'<text id="footer_conditions" x="{fx + fw - 12.0:.1f}" y="{f_mid_y + footer_font * 0.35:.1f}" text-anchor="end" '
                    f'font-family="{xml_escape(font_stack)}" font-size="{footer_font:.1f}" font-weight="600" fill="{pal["accent_method"]}" '
                    f'data-role="conditions" data-provenance="experimental_conditions">{xml_escape(r_txt)}</text>'
                )
                text_boxes.append({
                    "id": "footer_conditions", "text": r_txt,
                    "x": round(fx + fw - 12.0 - rw, 1), "y": round(f_mid_y - footer_font * 0.55, 1), "w": round(rw, 1), "h": round(footer_font * 1.1, 1),
                    "font_size": footer_font, "fg": pal["accent_method"], "bg": "#F1F5F9", "role": "conditions", "provenance": "experimental_conditions",
                })

    svg_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'data-case-id="{xml_escape(spec["case_id"])}" data-journal-preset="{xml_escape(journal["preset_key"])}" '
        f'data-palette="{xml_escape(pal["palette_key"])}" data-layout="{xml_escape(layout)}">',
        f'  <title>{xml_escape(spec["title"] or "Scientific Graphical Abstract")}</title>',
        _svg_defs(pal),
        '  <g id="layer-background">',
        *[f"    {ln}" for ln in layer_bg],
        "  </g>",
        '  <g id="layer-header">',
        *[f"    {ln}" for ln in layer_header],
        "  </g>",
        '  <g id="layer-panels">',
        *[f"    {ln}" for ln in layer_panels],
        "  </g>",
        '  <g id="layer-motifs">',
        *[f"    {ln}" for ln in layer_motifs],
        "  </g>",
        '  <g id="layer-data-charts">',
        *[f"    {ln}" for ln in layer_charts],
        "  </g>",
        '  <g id="layer-kpis">',
        *[f"    {ln}" for ln in layer_kpis],
        "  </g>",
        '  <g id="layer-connectors">',
        *[f"    {ln}" for ln in layer_connectors],
        "  </g>",
        '  <g id="layer-legend-footer">',
        *[f"    {ln}" for ln in layer_footer],
        "  </g>",
        '  <g id="layer-labels">',
        *[f"    {ln}" for ln in layer_labels],
        "  </g>",
        "</svg>",
        "",
    ]
    svg_text = "\n".join(svg_lines)

    total_words = sum(count_editorial_words(tb["text"]) for tb in text_boxes)
    min_fs = min((tb["font_size"] for tb in text_boxes), default=base_font)

    manifest = {
        "case_id": spec["case_id"],
        "mode": "create",
        "layout": layout,
        "journal_preset": journal["preset_key"],
        "palette": pal["palette_key"],
        "width_px": w,
        "height_px": h,
        "print_width_mm": journal["print_width_mm"],
        "print_height_mm": journal["print_height_mm"],
        "target_dpi": journal["target_dpi"],
        "toc_preview_width_px": journal["toc_preview_width_px"],
        "contains_cjk": spec.get("contains_cjk", False),
        "total_editorial_words": total_words,
        "min_font_px": round(min_fs, 2),
        "series_colors": series_colors,
        "series_styles": series_styles,
        "text_boxes": text_boxes,
        "panel_count": len(panels),
        "has_legend": bool(spec.get("legend")),
        "has_conditions": bool(spec.get("conditions")),
        "has_scale_bar": bool(spec.get("scale_bar")),
    }

    provenance_map = {
        "case_id": spec["case_id"],
        "sources": spec.get("sources", []),
        "uncertainty": spec.get("uncertainty", []),
        "elements": provenance_items,
        "text_provenance_coverage": round(
            sum(1 for tb in text_boxes if tb.get("provenance")) / max(1, len(text_boxes)), 3
        ),
    }

    return {"svg": svg_text, "manifest": manifest, "provenance_map": provenance_map}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a layered editable SVG Graphical Abstract from ga_spec.json.")
    parser.add_argument("--spec", required=True, help="Path to ga_spec.json.")
    parser.add_argument("--out-svg", required=True, help="Output SVG path.")
    parser.add_argument("--out-manifest", default=None, help="Output layout_manifest.json path.")
    parser.add_argument("--out-provenance", default=None, help="Output provenance_map.json path.")
    parser.add_argument("--source-dir", default=None, help="Optional input source directory for CSV-bound mini_charts.")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    spec_raw = read_json(spec_path)
    sdirs = [spec_path.parent]
    if args.source_dir:
        sdirs.insert(0, Path(args.source_dir))
    res = build_graphical_abstract(spec_raw, search_dirs=sdirs)

    out_svg = Path(args.out_svg)
    write_text_lf(out_svg, res["svg"])
    if args.out_manifest:
        write_json(Path(args.out_manifest), res["manifest"])
    if args.out_provenance:
        write_json(Path(args.out_provenance), res["provenance_map"])

    m = res["manifest"]
    print(
        f"[BUILD] svg={out_svg} size={m['width_px']}x{m['height_px']} "
        f"layout={m['layout']} words={m['total_editorial_words']} min_font={m['min_font_px']}px"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
