#!/usr/bin/env python3
"""Pure-Python layered editable SVG generator for Experimental Setups, Process Flows, and Technical Roadmaps."""

from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (
    FLOW_MODALITIES,
    PALETTES,
    discover_font_stack,
    estimate_text_width,
    load_tabular_source,
    normalize_diagram_spec,
    read_json,
    wrap_text,
    write_json,
    write_text,
    xml_escape,
)
from symbols import default_symbol_size, render_entity_svg, resolve_symbol


# ---------------------------------------------------------------------------
# Geometry Helpers (Arrowheads, Collision, Obstacle-Aware Orthogonal Routing)
# ---------------------------------------------------------------------------

def _rects_intersect(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float], pad: float = 0.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw + pad <= bx
        or bx + bw + pad <= ax
        or ay + ah + pad <= by
        or by + bh + pad <= ay
    )


def _segment_hits_rect(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    rect: Tuple[float, float, float, float],
    pad: float = 4.0,
) -> bool:
    rx, ry, rw, rh = rect
    x1, y1 = p1
    x2, y2 = p2
    min_x, max_x = min(x1, x2), max(x1, x2)
    min_y, max_y = min(y1, y2), max(y1, y2)
    if max_x < rx - pad or min_x > rx + rw + pad or max_y < ry - pad or min_y > ry + rh + pad:
        return False
    # Axis-aligned segment check (exact for orthogonal paths)
    if abs(x1 - x2) < 1e-3:
        return (rx - pad <= x1 <= rx + rw + pad) and not (max_y < ry - pad or min_y > ry + rh + pad)
    if abs(y1 - y2) < 1e-3:
        return (ry - pad <= y1 <= ry + rh + pad) and not (max_x < rx - pad or min_x > rx + rw + pad)
    # Sample diagonal segment
    for i in range(1, 10):
        t = i / 10.0
        px = x1 + (x2 - x1) * t
        py = y1 + (y2 - y1) * t
        if rx - pad <= px <= rx + rw + pad and ry - pad <= py <= ry + rh + pad:
            return True
    return False


def _arrow_polygon(tip: Tuple[float, float], prev: Tuple[float, float], length: float = 9.5, half_w: float = 4.6) -> str:
    dx = tip[0] - prev[0]
    dy = tip[1] - prev[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = dx / dist, dy / dist
    bx = tip[0] - ux * length
    by = tip[1] - uy * length
    px, py = -uy * half_w, ux * half_w
    p1 = (tip[0], tip[1])
    p2 = (bx + px, by + py)
    p3 = (bx - px, by - py)
    return f"{p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}"


def _tbar_endpoints(tip: Tuple[float, float], prev: Tuple[float, float], half_w: float = 6.5) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Compute perpendicular T-bar (-|) endpoints for biological inhibition arrows."""
    dx = tip[0] - prev[0]
    dy = tip[1] - prev[1]
    dist = math.hypot(dx, dy) or 1.0
    ux, uy = dx / dist, dy / dist
    cx = tip[0] - ux * 2.0
    cy = tip[1] - uy * 2.0
    px, py = -uy * half_w, ux * half_w
    return (cx + px, cy + py), (cx - px, cy - py)


def _nice_axis_max(val: float) -> float:
    if val <= 0:
        return 10.0
    exp = math.floor(math.log10(val))
    base = 10.0 ** exp
    frac = val / base
    if frac <= 1.0:
        nice = 1.0
    elif frac <= 1.2:
        nice = 1.2
    elif frac <= 1.6:
        nice = 1.6
    elif frac <= 2.0:
        nice = 2.0
    elif frac <= 2.4:
        nice = 2.4
    elif frac <= 3.2:
        nice = 3.2
    elif frac <= 4.0:
        nice = 4.0
    elif frac <= 4.8:
        nice = 4.8
    elif frac <= 6.0:
        nice = 6.0
    elif frac <= 8.0:
        nice = 8.0
    else:
        nice = 10.0
    return nice * base


def _render_data_panel_svg(
    dp: Dict[str, Any],
    box: Tuple[float, float, float, float],
    palette: Dict[str, Any],
) -> Tuple[str, Dict[str, Any]]:
    """Render a publication-grade pure-Python vector bar/line/scatter subpanel bound to CSV/TSV/JSON data."""
    x, y, w, h = box
    rows: List[Dict[str, Any]] = []
    src_file = dp.get("source_file", "")
    if src_file and Path(src_file).exists():
        rows = load_tabular_source(src_file)
    elif dp.get("data"):
        rows = dp["data"]

    meta: Dict[str, Any] = {
        "source_file": src_file,
        "chart_type": dp.get("chart_type", "bar"),
        "row_count": len(rows),
        "x_col": dp.get("x_col", ""),
        "y_cols": dp.get("y_cols", []),
    }

    lines: List[str] = [
        f'  <g id="layer-data-panel" class="diagram-data-panel" data-source-file="{xml_escape(src_file)}" data-chart-type="{xml_escape(dp.get("chart_type", "bar"))}">',
        f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="#FFFFFF" stroke="{palette["canvas_border"]}" stroke-width="1.4"/>',
    ]

    # Panel badge + Title header (deduplicate if title already starts with panel_label)
    plbl = (dp.get("panel_label") or "(b)").strip()
    raw_title = str(dp.get("title", "Measured Source Data") or "Measured Source Data").strip()
    if plbl and raw_title.lower().startswith(plbl.lower()):
        raw_title = raw_title[len(plbl):].lstrip(" :-—")
    lines.append(f'    <text x="{x + 14:.1f}" y="{y + 24:.1f}" font-size="13.5" font-weight="700" fill="{palette["title"]}">{xml_escape(plbl)}</text>')
    title_x = x + 14.0 + estimate_text_width(plbl, 13.5, bold=True) + 8.0
    title_fit = wrap_text(raw_title, w - (title_x - x) - 16.0, 12.2, bold=True, max_lines=1)
    lines.append(f'    <text x="{title_x:.1f}" y="{y + 24:.1f}" font-size="12.2" font-weight="700" fill="{palette["title"]}">{xml_escape(title_fit[0] if title_fit else "Measured Data")}</text>')

    src_name = Path(src_file).name if src_file else (dp.get("source_ref", {}).get("file") or "inline")
    lines.append(f'    <text x="{x + 14:.1f}" y="{y + 40:.1f}" font-size="9.2" fill="{palette["text_muted"]}">Source data: {xml_escape(src_name)} ({len(rows)} rows)</text>')

    if not rows:
        lines.append(f'    <text x="{x + w / 2:.1f}" y="{y + h / 2:.1f}" text-anchor="middle" font-size="11" fill="{palette["text_muted"]}">No tabular rows loaded</text>')
        lines.append("  </g>")
        return "\n".join(lines), meta

    cols = list(rows[0].keys())
    x_col = dp.get("x_col") if dp.get("x_col") in cols else cols[0]
    y_cols = [c for c in (dp.get("y_cols") or []) if c in cols]
    if not y_cols:
        y_cols = [c for c in cols if c != x_col][:2]
    err_cols = [c for c in (dp.get("err_cols") or []) if c in cols]
    series_labels = dp.get("series_labels") or y_cols
    meta["x_col"] = x_col
    meta["y_cols"] = y_cols

    def _to_float(v: Any) -> Optional[float]:
        try:
            return float(str(v).strip())
        except Exception:
            return None

    x_vals = [str(r.get(x_col, "")).strip() for r in rows]
    series_data: List[List[float]] = []
    err_data: List[List[float]] = []
    for si, yc in enumerate(y_cols):
        ys = [(_to_float(r.get(yc)) or 0.0) for r in rows]
        series_data.append(ys)
        if si < len(err_cols):
            es = [abs(_to_float(r.get(err_cols[si])) or 0.0) for r in rows]
        else:
            es = [0.0 for _ in rows]
        err_data.append(es)

    # Plot bounding box
    has_series_legend = len(y_cols) > 1
    plot_x = x + 60.0
    plot_y = y + (72.0 if has_series_legend else 54.0)
    plot_w = max(140.0, w - 82.0)
    plot_h = max(120.0, h - (plot_y - y) - 52.0)

    series_colors = ["#0072B2", "#D55E00", "#009E73", "#7B4B94", "#B86B00"]

    # Inline series legend if multi-series
    if has_series_legend:
        lx = plot_x
        ly = y + 57.0
        for si, yc in enumerate(y_cols):
            slbl = series_labels[si] if si < len(series_labels) else yc
            sc = series_colors[si % len(series_colors)]
            lines.append(f'    <rect x="{lx:.1f}" y="{ly - 8:.1f}" width="10" height="10" rx="2" fill="{sc}"/>')
            lines.append(f'    <text x="{lx + 14:.1f}" y="{ly + 1:.1f}" font-size="9.4" font-weight="600" fill="{palette["text_secondary"]}">{xml_escape(slbl)}</text>')
            lx += estimate_text_width(slbl, 9.4, bold=True) + 28.0

    # Y-axis range
    all_hi = [
        series_data[si][ri] + err_data[si][ri]
        for si in range(len(series_data))
        for ri in range(len(rows))
    ]
    all_lo = [
        series_data[si][ri] - err_data[si][ri]
        for si in range(len(series_data))
        for ri in range(len(rows))
    ]
    y_min = min(0.0, min(all_lo, default=0.0))
    y_max_raw = max(all_hi, default=1.0)
    # Generous headroom so data labels never collide with error-bar caps or top border
    y_max = _nice_axis_max(y_max_raw * 1.16)
    y_span = max(1e-6, y_max - y_min)

    def _y_px(val: float) -> float:
        return plot_y + plot_h - ((val - y_min) / y_span) * plot_h

    # Gridlines & Y ticks
    n_ticks = 4
    for ti in range(n_ticks + 1):
        tv = y_min + y_span * (ti / n_ticks)
        ty = _y_px(tv)
        lines.append(f'    <line x1="{plot_x:.1f}" y1="{ty:.1f}" x2="{plot_x + plot_w:.1f}" y2="{ty:.1f}" stroke="#E2E8F0" stroke-width="1.0" stroke-dasharray="3,2"/>')
        lbl_v = f"{tv:.0f}" if abs(tv - round(tv)) < 1e-3 else f"{tv:.1f}"
        lines.append(f'    <text x="{plot_x - 8:.1f}" y="{ty + 3.4:.1f}" text-anchor="end" font-size="9.2" fill="{palette["text_secondary"]}">{lbl_v}</text>')

    # Axes spines
    zero_y = _y_px(0.0)
    lines.append(f'    <line x1="{plot_x:.1f}" y1="{plot_y:.1f}" x2="{plot_x:.1f}" y2="{plot_y + plot_h:.1f}" stroke="#334155" stroke-width="1.4"/>')
    lines.append(f'    <line x1="{plot_x:.1f}" y1="{zero_y:.1f}" x2="{plot_x + plot_w:.1f}" y2="{zero_y:.1f}" stroke="#334155" stroke-width="1.4"/>')

    chart_type = dp.get("chart_type", "bar")
    n_cats = max(1, len(rows))
    slot_w = plot_w / n_cats
    n_ser = max(1, len(series_data))

    if chart_type == "bar":
        group_w = min(slot_w * 0.72, 62.0 * n_ser)
        bar_w = max(8.0, (group_w - max(0, n_ser - 1) * 4.0) / n_ser)
        for ri in range(len(rows)):
            cx = plot_x + (ri + 0.5) * slot_w
            start_bx = cx - (bar_w * n_ser + max(0, n_ser - 1) * 4.0) / 2.0
            for si in range(n_ser):
                val = series_data[si][ri]
                err = err_data[si][ri]
                bx = start_bx + si * (bar_w + 4.0)
                by_top = _y_px(max(val, 0.0))
                by_bot = _y_px(min(val, 0.0))
                bh = max(1.0, by_bot - by_top)
                sc = series_colors[si % len(series_colors)]
                lines.append(f'    <rect x="{bx:.1f}" y="{by_top:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="2.5" fill="{sc}" fill-opacity="0.88" stroke="{sc}" stroke-width="1.0"/>')
                if err > 0:
                    e_top = _y_px(val + err)
                    e_bot = _y_px(val - err)
                    ecx = bx + bar_w / 2.0
                    lines.append(f'    <line x1="{ecx:.1f}" y1="{e_top:.1f}" x2="{ecx:.1f}" y2="{e_bot:.1f}" stroke="#0F172A" stroke-width="1.3"/>')
                    lines.append(f'    <line x1="{ecx - 3.5:.1f}" y1="{e_top:.1f}" x2="{ecx + 3.5:.1f}" y2="{e_top:.1f}" stroke="#0F172A" stroke-width="1.3"/>')
                    lines.append(f'    <line x1="{ecx - 3.5:.1f}" y1="{e_bot:.1f}" x2="{ecx + 3.5:.1f}" y2="{e_bot:.1f}" stroke="#0F172A" stroke-width="1.3"/>')
                if dp.get("show_values", True) and n_cats * n_ser <= 12:
                    vtxt = f"{val:.1f}" if abs(val - round(val)) >= 0.05 else f"{val:.0f}"
                    vy = max(plot_y + 10.0, _y_px(val + err) - (8.5 if err > 0 else 6.0))
                    lines.append(f'    <text x="{bx + bar_w / 2:.1f}" y="{vy:.1f}" text-anchor="middle" font-size="8.6" font-weight="600" fill="{palette["text_primary"]}">{vtxt}</text>')
    else:
        # Line or Scatter chart
        x_nums = [_to_float(xv) for xv in x_vals]
        all_x_numeric = all(v is not None for v in x_nums) and len(set(x_nums)) > 1
        if all_x_numeric:
            xmin_n, xmax_n = min(x_nums), max(x_nums)  # type: ignore
            xspan_n = max(1e-6, xmax_n - xmin_n)  # type: ignore
            xs_px = [plot_x + 14.0 + ((v - xmin_n) / xspan_n) * (plot_w - 28.0) for v in x_nums]  # type: ignore
        else:
            xs_px = [plot_x + (ri + 0.5) * slot_w for ri in range(len(rows))]

        for si in range(n_ser):
            sc = series_colors[si % len(series_colors)]
            pts_str = []
            for ri in range(len(rows)):
                px, py = xs_px[ri], _y_px(series_data[si][ri])
                pts_str.append(f"{px:.1f},{py:.1f}")
            if chart_type == "line" and len(pts_str) >= 2:
                lines.append(f'    <polyline points="{" ".join(pts_str)}" fill="none" stroke="{sc}" stroke-width="2.2" stroke-linejoin="round"/>')
            for ri in range(len(rows)):
                px, py = xs_px[ri], _y_px(series_data[si][ri])
                err = err_data[si][ri]
                if err > 0:
                    et, eb = _y_px(series_data[si][ri] + err), _y_px(series_data[si][ri] - err)
                    lines.append(f'    <line x1="{px:.1f}" y1="{et:.1f}" x2="{px:.1f}" y2="{eb:.1f}" stroke="{sc}" stroke-width="1.3"/>')
                    lines.append(f'    <line x1="{px - 3:.1f}" y1="{et:.1f}" x2="{px + 3:.1f}" y2="{et:.1f}" stroke="{sc}" stroke-width="1.3"/>')
                    lines.append(f'    <line x1="{px - 3:.1f}" y1="{eb:.1f}" x2="{px + 3:.1f}" y2="{eb:.1f}" stroke="{sc}" stroke-width="1.3"/>')
                lines.append(f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="4.0" fill="{sc}" stroke="#FFFFFF" stroke-width="1.3"/>')
                if dp.get("show_values", True) and n_cats * n_ser <= 8:
                    vtxt = f"{series_data[si][ri]:.1f}" if abs(series_data[si][ri] - round(series_data[si][ri])) >= 0.05 else f"{series_data[si][ri]:.0f}"
                    vy = max(plot_y + 10.0, _y_px(series_data[si][ri] + err) - (9.5 if err > 0 else 7.5))
                    lines.append(f'    <text x="{px:.1f}" y="{vy:.1f}" text-anchor="middle" font-size="8.4" font-weight="600" fill="{sc}">{vtxt}</text>')

    # X tick labels
    for ri, xtxt in enumerate(x_vals):
        if chart_type != "bar":
            tx = xs_px[ri]
        else:
            tx = plot_x + (ri + 0.5) * slot_w
        fit_x = wrap_text(xtxt, max(36.0, slot_w - 6.0), 9.0, max_lines=1)[0]
        lines.append(f'    <text x="{tx:.1f}" y="{plot_y + plot_h + 15.0:.1f}" text-anchor="middle" font-size="9.0" fill="{palette["text_secondary"]}">{xml_escape(fit_x)}</text>')

    # Axis titles
    xlbl = dp.get("x_label") or x_col
    ylbl = dp.get("y_label") or (y_cols[0] if y_cols else "Value")
    if dp.get("y_unit") and dp["y_unit"] not in ylbl:
        ylbl = f"{ylbl} ({dp['y_unit']})"
    lines.append(f'    <text x="{plot_x + plot_w / 2:.1f}" y="{plot_y + plot_h + 36.0:.1f}" text-anchor="middle" font-size="10.2" font-weight="700" fill="{palette["text_primary"]}">{xml_escape(xlbl)}</text>')
    yc_rot = plot_y + plot_h / 2.0
    lines.append(f'    <text x="{x + 17.0:.1f}" y="{yc_rot:.1f}" text-anchor="middle" font-size="10.2" font-weight="700" fill="{palette["text_primary"]}" transform="rotate(-90 {x + 17.0:.1f} {yc_rot:.1f})">{xml_escape(ylbl)}</text>')

    lines.append("  </g>")
    return "\n".join(lines), meta


def _render_parameter_table_svg(
    pt: Dict[str, Any],
    box: Tuple[float, float, float, float],
    palette: Dict[str, Any],
) -> str:
    """Render a crisp publication-grade quantitative operating parameter summary table inset."""
    x, y, w, h = box
    headers: List[str] = pt.get("headers", [])
    rows: List[List[str]] = pt.get("rows", [])
    title: str = pt.get("title", "Key Operating Parameters")
    n_cols = max(1, len(headers))

    # Proportional column widths based on max text width in each column
    col_weights: List[float] = []
    for ci in range(n_cols):
        mw = estimate_text_width(headers[ci], 10.0, bold=True) + 22.0
        for row in rows:
            cell = row[ci] if ci < len(row) else ""
            mw = max(mw, estimate_text_width(cell, 9.6, bold=False) + 20.0)
        col_weights.append(max(72.0, mw))
    tot_w = sum(col_weights) or 1.0
    inner_w = w - 16.0
    col_widths = [inner_w * (cw / tot_w) for cw in col_weights]

    lines: List[str] = [
        f'  <g id="layer-parameter-table" class="diagram-parameter-table" data-rows="{len(rows)}">',
        f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="#FFFFFF" stroke="{palette["canvas_border"]}" stroke-width="1.3"/>',
        f'    <text x="{x + 14:.1f}" y="{y + 19.5:.1f}" font-size="10.8" font-weight="700" fill="{palette["title"]}">{xml_escape(title)}</text>',
    ]

    # Table top academic rule + header band
    ty = y + 28.0
    hdr_h = 24.0
    lines.append(f'    <line x1="{x + 8:.1f}" y1="{ty:.1f}" x2="{x + w - 8:.1f}" y2="{ty:.1f}" stroke="{palette["title"]}" stroke-width="1.6"/>')
    lines.append(f'    <rect x="{x + 8:.1f}" y="{ty + 0.8:.1f}" width="{inner_w:.1f}" height="{hdr_h:.1f}" fill="{palette["badge_bg"]}"/>')

    cx = x + 8.0
    for ci, hdr in enumerate(headers):
        cw = col_widths[ci]
        h_fit = wrap_text(hdr, cw - 12.0, 9.8, bold=True, max_lines=1)[0]
        lines.append(f'    <text x="{cx + 8:.1f}" y="{ty + 16.0:.1f}" font-size="9.8" font-weight="700" fill="{palette["text_primary"]}">{xml_escape(h_fit)}</text>')
        cx += cw
    ty += hdr_h
    lines.append(f'    <line x1="{x + 8:.1f}" y1="{ty:.1f}" x2="{x + w - 8:.1f}" y2="{ty:.1f}" stroke="#94A3B8" stroke-width="1.0"/>')

    # Data rows with subtle zebra tinting
    row_h = 22.0
    for ri, row in enumerate(rows):
        if ri % 2 == 1:
            lines.append(f'    <rect x="{x + 8:.1f}" y="{ty:.1f}" width="{inner_w:.1f}" height="{row_h:.1f}" fill="#F8FAFC"/>')
        cx = x + 8.0
        for ci in range(n_cols):
            cw = col_widths[ci]
            cell = row[ci] if ci < len(row) else ""
            c_fit = wrap_text(cell, cw - 12.0, 9.5, max_lines=1)[0] if cell else "—"
            fweight = ' font-weight="600"' if ci == 0 else ""
            fill_c = palette["text_primary"] if ci in (0, 1) else palette["text_secondary"]
            lines.append(f'    <text x="{cx + 8:.1f}" y="{ty + 14.8:.1f}" font-size="9.5"{fweight} fill="{fill_c}">{xml_escape(c_fit)}</text>')
            cx += cw
        ty += row_h

    # Bottom academic closing rule
    lines.append(f'    <line x1="{x + 8:.1f}" y1="{ty:.1f}" x2="{x + w - 8:.1f}" y2="{ty:.1f}" stroke="{palette["title"]}" stroke-width="1.4"/>')
    lines.append("  </g>")
    return "\n".join(lines)


def _shorten_segment_end(p1: Tuple[float, float], p2: Tuple[float, float], trim: float) -> Tuple[float, float]:
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    dist = math.hypot(dx, dy)
    if dist <= trim + 2.0:
        return p2
    scale = (dist - trim) / dist
    return (p1[0] + dx * scale, p1[1] + dy * scale)


def _polyline_to_svg_path(points: List[Tuple[float, float]], corner_r: float = 6.0) -> str:
    """Convert polyline into clean SVG path with subtle rounded orthogonal elbows."""
    if len(points) < 2:
        return ""
    if len(points) == 2 or corner_r <= 0.1:
        cmds = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
        for pt in points[1:]:
            cmds.append(f"L {pt[0]:.1f} {pt[1]:.1f}")
        return " ".join(cmds)

    cmds = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for i in range(1, len(points) - 1):
        p_prev = points[i - 1]
        p_cur = points[i]
        p_next = points[i + 1]
        d1 = math.hypot(p_cur[0] - p_prev[0], p_cur[1] - p_prev[1])
        d2 = math.hypot(p_next[0] - p_cur[0], p_next[1] - p_cur[1])
        r = min(corner_r, d1 * 0.38, d2 * 0.38)
        if r < 1.5:
            cmds.append(f"L {p_cur[0]:.1f} {p_cur[1]:.1f}")
            continue
        u1x, u1y = (p_prev[0] - p_cur[0]) / d1, (p_prev[1] - p_cur[1]) / d1
        u2x, u2y = (p_next[0] - p_cur[0]) / d2, (p_next[1] - p_cur[1]) / d2
        a = (p_cur[0] + u1x * r, p_cur[1] + u1y * r)
        b = (p_cur[0] + u2x * r, p_cur[1] + u2y * r)
        cmds.append(f"L {a[0]:.1f} {a[1]:.1f} Q {p_cur[0]:.1f} {p_cur[1]:.1f} {b[0]:.1f} {b[1]:.1f}")
    cmds.append(f"L {points[-1][0]:.1f} {points[-1][1]:.1f}")
    return " ".join(cmds)


# ---------------------------------------------------------------------------
# Topological & Phased Layout Engine
# ---------------------------------------------------------------------------

def _topological_depths(entities: List[Dict[str, Any]], flows: List[Dict[str, Any]]) -> Dict[str, int]:
    ids = [e["id"] for e in entities]
    id_set = set(ids)
    adj: Dict[str, List[str]] = defaultdict(list)
    indeg: Dict[str, int] = {eid: 0 for eid in ids}

    for fl in flows:
        if fl.get("modality") == "feedback_loop":
            continue
        s, t = fl["source"], fl["target"]
        if s in id_set and t in id_set and s != t:
            adj[s].append(t)
            indeg[t] += 1

    depth: Dict[str, int] = {eid: 0 for eid in ids}
    q = deque([eid for eid in ids if indeg[eid] == 0])
    visited = set()
    while q:
        u = q.popleft()
        visited.add(u)
        for v in adj[u]:
            depth[v] = max(depth[v], depth[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)

    # Handle cycles gracefully
    for eid in ids:
        if eid not in visited:
            depth[eid] = max(depth.values(), default=0) + 1
    return depth


def _compute_layout(ir: Dict[str, Any]) -> Dict[str, Any]:
    """Compute clean non-overlapping coordinates for zones, entities, insets, legend, and canvas."""
    diagram_type = ir["diagram_type"]
    direction = ir["direction"]
    zones = ir["zones"]
    entities = ir["entities"]
    flows = ir["flows"]
    insets = ir["insets"]
    margin = max(28.0, float(ir["canvas"].get("margin", 36)))

    header_h = 66.0 if ir["subtitle"] else 46.0
    content_top = margin + header_h + (36.0 if ir.get("data_panel") else 14.0)

    # Pre-size every entity cleanly
    sizes: Dict[str, Tuple[float, float]] = {}
    for e in entities:
        dw, dh = default_symbol_size(e["symbol"], e)
        w = float(e["width"]) if e.get("width") else dw
        h = float(e["height"]) if e.get("height") else dh
        sizes[e["id"]] = (w, h)

    entity_boxes: Dict[str, Tuple[float, float, float, float]] = {}
    zone_boxes: Dict[str, Tuple[float, float, float, float]] = {}

    is_roadmap_layout = diagram_type in ("technical_roadmap", "process_flow") and bool(zones)

    if is_roadmap_layout and direction == "horizontal":
        # Phased Vertical Columns (Left -> Right Swimlanes with Phase Banners)
        zone_order = sorted(zones, key=lambda z: z.get("order", 0))
        zone_ids = [z["id"] for z in zone_order]
        by_zone: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        unassigned: List[Dict[str, Any]] = []
        for e in entities:
            zid = e.get("zone_id", "")
            if zid in zone_ids:
                by_zone[zid].append(e)
            elif zone_ids:
                by_zone[zone_ids[0]].append(e)
                e["zone_id"] = zone_ids[0]
            else:
                unassigned.append(e)

        lane_gap = 44.0
        lane_pad_x = 18.0
        lane_header_h = 56.0
        card_gap_y = 26.0
        cur_x = margin

        # Compute lane widths & heights first so all phase columns align cleanly in height
        lane_dims: List[Tuple[str, float, float, List[Dict[str, Any]]]] = []
        max_lane_h = 260.0
        for z in zone_order:
            zid = z["id"]
            members = by_zone.get(zid, [])
            # Sort members by explicit row if provided, else preserve declaration order
            members.sort(key=lambda m: (m["row"] if m["row"] is not None else 9999))
            max_card_w = max([sizes[m["id"]][0] for m in members], default=216.0)
            hdr_min_w = max(236.0, estimate_text_width(z["label"], 12.5, bold=True) + 46.0)
            lane_w = max(max_card_w + lane_pad_x * 2, min(320.0, hdr_min_w))
            # Standardize card width inside the swimlane for clean vertical alignment
            for m in members:
                if resolve_symbol(m["symbol"]) != "decision_gate":
                    sizes[m["id"]] = (lane_w - lane_pad_x * 2, sizes[m["id"]][1])
            deliv_h = (32.0 + len(z.get("deliverables", [])) * 18.0) if z.get("deliverables") else 0.0
            cards_total_h = sum(sizes[m["id"]][1] for m in members) + max(0, len(members) - 1) * card_gap_y
            lane_h = lane_header_h + 20.0 + cards_total_h + 22.0 + deliv_h
            max_lane_h = max(max_lane_h, lane_h)
            lane_dims.append((zid, lane_w, lane_h, members))

        for zid, lane_w, _lh, members in lane_dims:
            zone_boxes[zid] = (cur_x, content_top, lane_w, max_lane_h)
            z_obj = next((zz for zz in zone_order if zz["id"] == zid), {})
            deliv_h = (32.0 + len(z_obj.get("deliverables", [])) * 18.0) if z_obj.get("deliverables") else 0.0
            avail_h = max(80.0, max_lane_h - lane_header_h - deliv_h - 32.0)
            cards_h = sum(sizes[m["id"]][1] for m in members) + max(0, len(members) - 1) * card_gap_y
            slack = max(0.0, avail_h - cards_h)
            if len(members) == 1 and slack > 24.0:
                # Center single-card phase gracefully vertically (eliminating bottom void!)
                cy = content_top + lane_header_h + 16.0 + slack * 0.42
                eff_gap = card_gap_y
            elif len(members) >= 2 and slack > 24.0:
                extra = min(22.0, slack / (len(members) + 1))
                cy = content_top + lane_header_h + 18.0 + extra
                eff_gap = card_gap_y + extra
            else:
                cy = content_top + lane_header_h + 20.0
                eff_gap = card_gap_y
            for m in members:
                mw, mh = sizes[m["id"]]
                mx = cur_x + (lane_w - mw) / 2.0
                entity_boxes[m["id"]] = (mx, cy, mw, mh)
                cy += mh + eff_gap
            cur_x += lane_w + lane_gap

    elif is_roadmap_layout and direction == "vertical":
        # Phased Horizontal Swimlanes (Top -> Bottom)
        zone_order = sorted(zones, key=lambda z: z.get("order", 0))
        zone_ids = [z["id"] for z in zone_order]
        by_zone = defaultdict(list)
        for e in entities:
            zid = e.get("zone_id", "")
            if zid in zone_ids:
                by_zone[zid].append(e)
            elif zone_ids:
                by_zone[zone_ids[0]].append(e)
                e["zone_id"] = zone_ids[0]

        lane_gap_y = 34.0
        header_col_w = 186.0
        card_gap_x = 34.0
        pad_y = 18.0
        cur_y = content_top

        max_lane_w = 720.0
        lane_rows: List[Tuple[str, float, float, List[Dict[str, Any]]]] = []
        for z in zone_order:
            members = by_zone.get(z["id"], [])
            members.sort(key=lambda m: (m["col"] if m["col"] is not None else 9999))
            total_w = header_col_w + 24.0 + sum(sizes[m["id"]][0] for m in members) + max(0, len(members) - 1) * card_gap_x + 24.0
            max_h = max([sizes[m["id"]][1] for m in members], default=88.0) + pad_y * 2
            max_lane_w = max(max_lane_w, total_w)
            lane_rows.append((z["id"], total_w, max(124.0, max_h), members))

        for zid, _tw, lane_h, members in lane_rows:
            zone_boxes[zid] = (margin, cur_y, max_lane_w, lane_h)
            cx = margin + header_col_w + 24.0
            for m in members:
                mw, mh = sizes[m["id"]]
                my = cur_y + (lane_h - mh) / 2.0
                entity_boxes[m["id"]] = (cx, my, mw, mh)
                cx += mw + card_gap_x
            cur_y += lane_h + lane_gap_y

    else:
        # Experimental Apparatus / Process Flow / Hybrid Smart Grid Layout
        all_explicit_xy = bool(entities) and all(e["x"] is not None and e["y"] is not None for e in entities)
        if all_explicit_xy:
            for e in entities:
                w, h = sizes[e["id"]]
                entity_boxes[e["id"]] = (float(e["x"]), float(e["y"]), w, h)
        else:
            depths = _topological_depths(entities, flows)
            occupied: Dict[Tuple[int, int], str] = {}
            grid_pos: Dict[str, Tuple[int, int]] = {}

            # Group by zone when zones exist and no explicit row/col provided
            has_explicit_grid = any(e["row"] is not None or e["col"] is not None for e in entities)
            if zones and not has_explicit_grid:
                zone_order = sorted(zones, key=lambda z: z.get("order", 0))
                z_idx_map = {z["id"]: idx for idx, z in enumerate(zone_order)}
                by_z: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
                for e in entities:
                    zi = z_idx_map.get(e.get("zone_id", ""), len(zone_order))
                    by_z[zi].append(e)
                col_cursor = 0
                for zi in sorted(by_z.keys()):
                    members = by_z[zi]
                    # Sub-sort by topological depth inside zone
                    sub_cols: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
                    min_d = min(depths[m["id"]] for m in members)
                    for m in members:
                        rel_c = depths[m["id"]] - min_d
                        sub_cols[rel_c].append(m)
                    for rel_c in sorted(sub_cols.keys()):
                        for r_idx, m in enumerate(sub_cols[rel_c]):
                            grid_pos[m["id"]] = (r_idx, col_cursor + rel_c)
                            occupied[(r_idx, col_cursor + rel_c)] = m["id"]
                    col_cursor += (max(sub_cols.keys()) + 1)
            else:
                # Honor explicit row/col first, then place remaining cleanly by depth
                col_rows: Dict[int, int] = defaultdict(int)
                for e in entities:
                    if e["row"] is not None and e["col"] is not None:
                        rc = (int(e["row"]), int(e["col"]))
                        while rc in occupied:
                            rc = (rc[0] + 1, rc[1])
                        grid_pos[e["id"]] = rc
                        occupied[rc] = e["id"]
                        col_rows[rc[1]] = max(col_rows[rc[1]], rc[0] + 1)
                for e in entities:
                    if e["id"] in grid_pos:
                        continue
                    c = int(e["col"]) if e["col"] is not None else depths[e["id"]]
                    r = int(e["row"]) if e["row"] is not None else col_rows[c]
                    while (r, c) in occupied:
                        r += 1
                    grid_pos[e["id"]] = (r, c)
                    occupied[(r, c)] = e["id"]
                    col_rows[c] = max(col_rows[c], r + 1)

            # Convert grid (row, col) to generous pixel coordinates
            col_widths: Dict[int, float] = defaultdict(lambda: 150.0)
            row_heights: Dict[int, float] = defaultdict(lambda: 108.0)
            for eid, (r, c) in grid_pos.items():
                w, h = sizes[eid]
                col_widths[c] = max(col_widths[c], w)
                row_heights[r] = max(row_heights[r], h)

            cols_sorted = sorted(col_widths.keys())
            rows_sorted = sorted(row_heights.keys())
            col_gap = 82.0
            row_gap = 74.0

            # Extra horizontal spacing whenever adjacent columns belong to different zones
            col_zones: Dict[int, set] = defaultdict(set)
            for e in entities:
                if e["id"] in grid_pos and e.get("zone_id"):
                    col_zones[grid_pos[e["id"]][1]].add(e["zone_id"])
            row_zones: Dict[int, set] = defaultdict(set)
            for e in entities:
                if e["id"] in grid_pos and e.get("zone_id"):
                    row_zones[grid_pos[e["id"]][0]].add(e["zone_id"])

            col_x: Dict[int, float] = {}
            cur_x = margin + (22.0 if zones else 0.0)
            prev_c = None
            for c in cols_sorted:
                if prev_c is not None:
                    extra = 28.0 if (col_zones[c] and col_zones[prev_c] and col_zones[c] != col_zones[prev_c]) else 0.0
                    cur_x += col_widths[prev_c] + col_gap + extra
                col_x[c] = cur_x
                prev_c = c

            row_y: Dict[int, float] = {}
            cur_y = content_top + (34.0 if zones else 6.0)
            prev_r = None
            for r in rows_sorted:
                if prev_r is not None:
                    extra = 30.0 if (row_zones[r] and row_zones[prev_r] and row_zones[r] != row_zones[prev_r]) else 0.0
                    cur_y += row_heights[prev_r] + row_gap + extra
                row_y[r] = cur_y
                prev_r = r

            for eid, (r, c) in grid_pos.items():
                w, h = sizes[eid]
                ex = col_x[c] + (col_widths[c] - w) / 2.0
                ey = row_y[r] + (row_heights[r] - h) / 2.0
                entity_boxes[eid] = (ex, ey, w, h)

        # Compute clean padded bounding boxes for apparatus zones
        if zones:
            z_pad_x, z_pad_top, z_pad_bot = 20.0, 34.0, 20.0
            for z in zones:
                zid = z["id"]
                member_boxes = [entity_boxes[e["id"]] for e in entities if e.get("zone_id") == zid and e["id"] in entity_boxes]
                if not member_boxes:
                    continue
                min_x = min(b[0] for b in member_boxes) - z_pad_x
                min_y = min(b[1] for b in member_boxes) - z_pad_top
                max_x = max(b[0] + b[2] for b in member_boxes) + z_pad_x
                max_y = max(b[1] + b[3] for b in member_boxes) + z_pad_bot
                zone_boxes[zid] = (min_x, min_y, max_x - min_x, max_y - min_y)

    # Compute content bounding box
    all_boxes = list(entity_boxes.values()) + list(zone_boxes.values())
    if all_boxes:
        content_right = max(b[0] + b[2] for b in all_boxes)
        content_bottom = max(b[1] + b[3] for b in all_boxes)
    else:
        content_right = margin + 680.0
        content_bottom = content_top + 260.0

    # Reserve extra bottom corridor when flows exist (for bottom obstacle bypasses or feedback loops)
    has_feedback_bus = any(
        fl["modality"] == "feedback_loop"
        or (
            fl["source"] in entity_boxes
            and fl["target"] in entity_boxes
            and entity_boxes[fl["target"]][0] + 10.0 < entity_boxes[fl["source"]][0]
            and diagram_type in ("technical_roadmap", "process_flow")
        )
        for fl in flows
    )
    feedback_corridor_y = content_bottom + 34.0
    after_content_y = content_bottom + (76.0 if has_feedback_bus else 46.0)

    # Optional zoomed detail insets placed cleanly on right side
    inset_boxes: Dict[str, Tuple[float, float, float, float]] = {}
    if insets:
        ins_w = 248.0
        ins_x = content_right + 44.0
        ins_y = content_top
        for ins in insets:
            items = ins.get("items", [])
            ins_h = 44.0 + max(1, len(items)) * 18.0
            inset_boxes[ins["id"]] = (ins_x, ins_y, ins_w, ins_h)
            ins_y += ins_h + 20.0
        content_right = max(content_right, ins_x + ins_w)
        after_content_y = max(after_content_y, ins_y + 10.0)

    # Optional CSV/TSV/JSON-bound Data Chart Subpanel (panel (b))
    data_panel_box: Optional[Tuple[float, float, float, float]] = None
    dp = ir.get("data_panel")
    if isinstance(dp, dict):
        dp_pos = dp.get("position", "right")
        if dp_pos == "bottom":
            dp_w = max(560.0, content_right - margin)
            dp_h = max(260.0, float(dp.get("height") or 290.0))
            data_panel_box = (margin, after_content_y, dp_w, dp_h)
            after_content_y += dp_h + 22.0
        else:
            dp_w = max(360.0, float(dp.get("width") or 430.0))
            dp_h = max(290.0, float(dp.get("height") or (content_bottom - content_top)))
            dp_x = content_right + 36.0
            dp_y = content_top
            data_panel_box = (dp_x, dp_y, dp_w, dp_h)
            content_right = max(content_right, dp_x + dp_w)
            after_content_y = max(after_content_y, dp_y + dp_h + 24.0)

    # Optional Quantitative Parameter Summary Table Inset
    param_table_box: Optional[Tuple[float, float, float, float]] = None
    pt = ir.get("parameter_table")
    if isinstance(pt, dict) and pt.get("rows"):
        pt_rows = len(pt["rows"])
        pt_h = 28.0 + 24.0 + pt_rows * 22.0 + 12.0
        if pt.get("position") == "right" and data_panel_box is None:
            pt_w = max(340.0, float(pt.get("width") or 380.0))
            pt_x = content_right + 36.0
            pt_y = content_top
            param_table_box = (pt_x, pt_y, pt_w, pt_h)
            content_right = max(content_right, pt_x + pt_w)
            after_content_y = max(after_content_y, pt_y + pt_h + 22.0)
        else:
            pt_w = max(560.0, content_right - margin)
            param_table_box = (margin, after_content_y, pt_w, pt_h)
            after_content_y += pt_h + 16.0

    # Legend box height & width
    active_modalities = []
    for fl in flows:
        m = fl["modality"]
        if m not in active_modalities:
            active_modalities.append(m)
    legend_h = 0.0
    legend_box = None
    if ir.get("show_legend", True) and active_modalities:
        est_leg_w = max(560.0, content_right - margin)
        max_cols_fit = max(2, min(4, int((est_leg_w - 28.0) // 255.0)))
        cols_per_row = min(max_cols_fit, len(active_modalities))
        n_rows = math.ceil(len(active_modalities) / max(1, cols_per_row))
        legend_h = 34.0 + n_rows * 24.0 + 10.0
        legend_box = (margin, after_content_y, est_leg_w, legend_h)
        after_content_y += legend_h + 14.0

    # Footer (notes + explicit uncertainties disclosure)
    footer_lines: List[Tuple[str, str]] = []
    if ir.get("notes"):
        footer_lines.append(("note", ir["notes"]))
    if ir.get("uncertainties"):
        u_txt = "; ".join(f"{u['item']} ({u['reason']})" for u in ir["uncertainties"][:4])
        prefix = "未在原材说明 / Unspecified in source: " if ir.get("language") != "en" else "Unspecified in source: "
        footer_lines.append(("uncertainty", prefix + u_txt))

    footer_h = 0.0
    if footer_lines:
        footer_h = 14.0 + len(footer_lines) * 24.0

    final_w = max(float(ir["canvas"].get("width") or 0), content_right + margin, 860.0)
    final_h = max(float(ir["canvas"].get("height") or 0), after_content_y + footer_h + margin, 460.0)

    # Stretch bottom-placed parameter table and legend cleanly to match canvas width
    if param_table_box is not None and isinstance(ir.get("parameter_table"), dict) and ir["parameter_table"].get("position", "bottom") != "right":
        param_table_box = (margin, param_table_box[1], final_w - margin * 2, param_table_box[3])
    if legend_box is not None:
        legend_box = (margin, legend_box[1], final_w - margin * 2, legend_box[3])

    return {
        "width": round(final_w, 1),
        "height": round(final_h, 1),
        "margin": margin,
        "header_h": header_h,
        "content_top": content_top,
        "entity_boxes": entity_boxes,
        "zone_boxes": zone_boxes,
        "inset_boxes": inset_boxes,
        "data_panel_box": data_panel_box,
        "param_table_box": param_table_box,
        "legend_box": legend_box,
        "active_modalities": active_modalities,
        "feedback_corridor_y": feedback_corridor_y,
        "footer_y": after_content_y,
        "footer_lines": footer_lines,
        "is_roadmap_layout": is_roadmap_layout,
    }


# ---------------------------------------------------------------------------
# Smart Port Selection & Obstacle-Avoiding Connector Router
# ---------------------------------------------------------------------------

def _choose_ports(
    flow: Dict[str, Any],
    src_box: Tuple[float, float, float, float],
    tgt_box: Tuple[float, float, float, float],
    src_ports: Dict[str, Tuple[float, float]],
    tgt_ports: Dict[str, Tuple[float, float]],
    is_feedback: bool,
) -> Tuple[str, str]:
    sp = flow.get("source_port", "")
    tp = flow.get("target_port", "")
    if sp in src_ports and tp in tgt_ports:
        return sp, tp

    if is_feedback:
        return (sp if sp in src_ports else "bottom"), (tp if tp in tgt_ports else "bottom")

    scx, scy = src_box[0] + src_box[2] / 2.0, src_box[1] + src_box[3] / 2.0
    tcx, tcy = tgt_box[0] + tgt_box[2] / 2.0, tgt_box[1] + tgt_box[3] / 2.0
    dx, dy = tcx - scx, tcy - scy

    if abs(dx) >= abs(dy) * 0.85:
        auto_sp = "right" if dx >= 0 else "left"
        auto_tp = "left" if dx >= 0 else "right"
    else:
        auto_sp = "bottom" if dy >= 0 else "top"
        auto_tp = "top" if dy >= 0 else "bottom"

    return (sp if sp in src_ports else auto_sp), (tp if tp in tgt_ports else auto_tp)


def _route_flow(
    flow: Dict[str, Any],
    p_start: Tuple[float, float],
    p_end: Tuple[float, float],
    sp_name: str,
    tp_name: str,
    entity_boxes: Dict[str, Tuple[float, float, float, float]],
    channel_offset: float,
    feedback_y: float,
    is_feedback: bool,
    zone_boxes: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
    src_zone_id: str = "",
    tgt_zone_id: str = "",
    is_roadmap_horiz: bool = False,
) -> List[Tuple[float, float]]:
    # Honor explicit custom waypoints if supplied
    if flow.get("waypoints"):
        pts = [p_start]
        for wp in flow["waypoints"]:
            if isinstance(wp, (list, tuple)) and len(wp) >= 2:
                pts.append((float(wp[0]), float(wp[1])))
            elif isinstance(wp, dict) and "x" in wp and "y" in wp:
                pts.append((float(wp["x"]), float(wp["y"])))
        pts.append(p_end)
        return pts

    src_id, tgt_id = flow["source"], flow["target"]
    obstacles = [box for eid, box in entity_boxes.items() if eid not in (src_id, tgt_id)]
    modality_cfg = FLOW_MODALITIES.get(flow["modality"], FLOW_MODALITIES["workflow_sequence"])

    # Dedicated clean outer bus for feedback/recycle loops (routes through clean gutters outside cards & deliverables!)
    if is_feedback:
        bus_y = feedback_y + channel_offset
        if is_roadmap_horiz and zone_boxes:
            sz = zone_boxes.get(src_zone_id)
            tz = zone_boxes.get(tgt_zone_id)
            sbox = entity_boxes[src_id]
            tbox = entity_boxes[tgt_id]
            # Exit source from left or right into clean inter-lane gutter, drop outside deliverables to bus_y, rise on left outer gutter into target left!
            drop_x = (sz[0] - 18.0 - abs(channel_offset) * 0.4) if sz else (sbox[0] - 18.0)
            rise_x = (tz[0] - 18.0 - abs(channel_offset) * 0.4) if tz else (tbox[0] - 18.0)
            p_src_exit = (sbox[0], sbox[1] + sbox[3] / 2.0)
            p_tgt_enter = (tbox[0], tbox[1] + tbox[3] / 2.0)
            return [
                p_src_exit,
                (drop_x, p_src_exit[1]),
                (drop_x, bus_y),
                (rise_x, bus_y),
                (rise_x, p_tgt_enter[1]),
                p_tgt_enter,
            ]
        return [p_start, (p_start[0], bus_y), (p_end[0], bus_y), p_end]

    # Optical beam: straight shot when cleanly aligned and unobstructed
    if modality_cfg.get("routing") == "optical":
        if abs(p_start[1] - p_end[1]) <= 12.0 or abs(p_start[0] - p_end[0]) <= 12.0:
            if not any(_segment_hits_rect(p_start, p_end, ob, pad=3.0) for ob in obstacles):
                return [p_start, p_end]

    # Straight aligned orthogonal segment if completely unobstructed
    if abs(p_start[1] - p_end[1]) < 2.0 and sp_name in ("right", "left", "inlet", "outlet") and tp_name in ("right", "left", "inlet", "outlet"):
        if not any(_segment_hits_rect(p_start, p_end, ob, pad=3.0) for ob in obstacles):
            return [p_start, p_end]
    if abs(p_start[0] - p_end[0]) < 2.0 and sp_name in ("top", "bottom", "signal", "power", "exhaust") and tp_name in ("top", "bottom", "signal", "power", "exhaust"):
        if not any(_segment_hits_rect(p_start, p_end, ob, pad=3.0) for ob in obstacles):
            return [p_start, p_end]

    # Candidate orthogonal routes: pick obstacle-free shortest corridor (including clean inter-row gutters!)
    candidates: List[List[Tuple[float, float]]] = []
    horiz_start = sp_name in ("right", "left", "inlet", "outlet")
    horiz_end = tp_name in ("right", "left", "inlet", "outlet")
    sbox = entity_boxes[src_id]
    tbox = entity_boxes[tgt_id]

    if horiz_start and horiz_end:
        mid_x = (p_start[0] + p_end[0]) / 2.0 + channel_offset
        if (sp_name in ("right", "outlet") and p_end[0] > p_start[0] + 16) or (sp_name in ("left", "inlet") and p_end[0] < p_start[0] - 16):
            candidates.append([p_start, (mid_x, p_start[1]), (mid_x, p_end[1]), p_end])
        stub = 22.0 + abs(channel_offset)
        sx = p_start[0] + (stub if sp_name in ("right", "outlet") else -stub)
        ex = p_end[0] + (-stub if tp_name in ("left", "inlet") else stub)
        # Try clean horizontal corridors immediately above/below source & target rows before global top/bottom!
        corridor_ys = [
            (p_start[1] + p_end[1]) / 2.0 + channel_offset,
            min(sbox[1], tbox[1]) - 34.0 - abs(channel_offset),
            max(sbox[1] + sbox[3], tbox[1] + tbox[3]) + 34.0 + abs(channel_offset),
            min([ob[1] for ob in obstacles], default=min(p_start[1], p_end[1])) - 46.0 - abs(channel_offset),
            max([ob[1] + ob[3] for ob in obstacles], default=max(p_start[1], p_end[1])) + 28.0 + abs(channel_offset),
        ]
        for cy in corridor_ys:
            candidates.append([p_start, (sx, p_start[1]), (sx, cy), (ex, cy), (ex, p_end[1]), p_end])
    elif not horiz_start and not horiz_end:
        mid_y = (p_start[1] + p_end[1]) / 2.0 + channel_offset
        candidates.append([p_start, (p_start[0], mid_y), (p_end[0], mid_y), p_end])
        stub = 20.0 + abs(channel_offset)
        sy = p_start[1] + (stub if sp_name in ("bottom", "signal", "exhaust") else -stub)
        ey = p_end[1] + (-stub if tp_name in ("top", "power") else stub)
        mid_x = (p_start[0] + p_end[0]) / 2.0 + channel_offset
        candidates.append([p_start, (p_start[0], sy), (mid_x, sy), (mid_x, ey), (p_end[0], ey), p_end])
    elif horiz_start and not horiz_end:
        candidates.append([p_start, (p_end[0], p_start[1]), p_end])
        stub = 22.0 + abs(channel_offset)
        sx = p_start[0] + (stub if sp_name in ("right", "outlet") else -stub)
        ey = p_end[1] + (-stub if tp_name in ("top", "power") else stub)
        candidates.append([p_start, (sx, p_start[1]), (sx, ey), (p_end[0], ey), p_end])
    else:
        candidates.append([p_start, (p_start[0], p_end[1]), p_end])
        stub = 22.0 + abs(channel_offset)
        sy = p_start[1] + (stub if sp_name in ("bottom", "signal", "exhaust") else -stub)
        ex = p_end[0] + (-stub if tp_name in ("left", "inlet") else stub)
        candidates.append([p_start, (p_start[0], sy), (ex, sy), (ex, p_end[1]), p_end])

    # Penalize crossing zone header pills too!
    zone_header_obs = []
    if zone_boxes:
        for _zid, zb in zone_boxes.items():
            zone_header_obs.append((zb[0], zb[1] - 14.0, zb[2], 28.0))

    def _path_hits(pts: List[Tuple[float, float]]) -> Tuple[int, int]:
        ent_hits = 0
        zh_hits = 0
        for i in range(len(pts) - 1):
            for ob in obstacles:
                if _segment_hits_rect(pts[i], pts[i + 1], ob, pad=4.0):
                    ent_hits += 1
            for zh in zone_header_obs:
                if _segment_hits_rect(pts[i], pts[i + 1], zh, pad=2.0):
                    zh_hits += 1
        return ent_hits, zh_hits

    def _path_len(pts: List[Tuple[float, float]]) -> float:
        return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))

    best = min(candidates, key=lambda pts: (_path_hits(pts)[0], _path_hits(pts)[1], round(_path_len(pts), 1), len(pts)))
    return best


def _pick_label_position(
    pts: List[Tuple[float, float]],
    label: str,
    occupied_rects: List[Tuple[float, float, float, float]],
    canvas_bounds: Tuple[float, float, float] = (1200.0, 800.0, 20.0),
) -> Tuple[float, float, float, float]:
    """Place a haloed flow label along the longest clear segment, avoiding all entities, zone headers, and labels."""
    lbl_w = estimate_text_width(label, 9.6, bold=True) + 12.0
    lbl_h = 18.0
    cw, ch, pad = canvas_bounds

    # Rank segments by length descending
    segs: List[Tuple[float, Tuple[float, float], Tuple[float, float]]] = []
    for i in range(len(pts) - 1):
        d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if d >= 14.0:
            segs.append((d, pts[i], pts[i + 1]))
    segs.sort(key=lambda x: x[0], reverse=True)

    best_rect = None
    best_score = 10**9

    for _d, a, b in segs[:4]:
        is_horiz = abs(a[1] - b[1]) <= abs(a[0] - b[0])
        for frac in (0.5, 0.35, 0.65, 0.22, 0.78):
            mx = a[0] + (b[0] - a[0]) * frac
            my = a[1] + (b[1] - a[1]) * frac
            offsets = (
                [(0, -13), (0, 13), (0, -25), (0, 25), (28, -13), (-28, -13), (28, 13), (-28, 13)]
                if is_horiz
                else [(0, 0), (lbl_w / 2 + 10, 0), (-lbl_w / 2 - 10, 0), (0, -16), (0, 16)]
            )
            for ox, oy in offsets:
                rx = max(pad, min(cw - pad - lbl_w, mx + ox - lbl_w / 2.0))
                ry = max(pad, min(ch - pad - lbl_h, my + oy - lbl_h / 2.0))
                cand = (rx, ry, lbl_w, lbl_h)
                overlaps = sum(1 for r in occupied_rects if _rects_intersect(cand, r, pad=3.0))
                dist_pen = math.hypot(ox, oy) * 0.01
                score = overlaps * 100.0 + dist_pen
                if overlaps == 0:
                    return cand
                if score < best_score:
                    best_score = score
                    best_rect = cand

    return best_rect or (max(pad, pts[0][0]), max(pad, pts[0][1] - 18.0), lbl_w, lbl_h)


# ---------------------------------------------------------------------------
# Main SVG Assembler
# ---------------------------------------------------------------------------

def build_diagram(spec: Dict[str, Any], out_svg: Path, out_ir: Optional[Path] = None, out_trace: Optional[Path] = None) -> Dict[str, Any]:
    ir = normalize_diagram_spec(spec)
    palette = PALETTES[ir["palette"]]
    fonts = discover_font_stack()
    layout = _compute_layout(ir)

    W = layout["width"]
    H = layout["height"]
    margin = layout["margin"]

    svg: List[str] = [
        f'<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" '
        f'data-schema-version="{ir["schema_version"]}" data-diagram-type="{xml_escape(ir["diagram_type"])}" '
        f'data-palette="{xml_escape(ir["palette"])}">',
        "  <defs>",
        "    <style><![CDATA[",
        f'      text {{ font-family: {fonts["font_family"]}; }}',
        "    ]]></style>",
        "  </defs>",
    ]

    # Layer 1: Background
    svg.append('  <g id="layer-background">')
    svg.append(f'    <rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="{palette["bg"]}"/>')
    svg.append(f'    <rect x="6" y="6" width="{W - 12:.1f}" height="{H - 12:.1f}" rx="10" fill="none" stroke="{palette["canvas_border"]}" stroke-width="1.2"/>')
    svg.append("  </g>")

    # Layer 2: Header (Title + Subtitle)
    svg.append('  <g id="layer-header">')
    svg.append(
        f'    <text id="diagram-title" x="{margin:.1f}" y="{margin + 22:.1f}" text-anchor="start" '
        f'font-size="18.5" font-weight="700" fill="{palette["title"]}">{xml_escape(ir["title"])}</text>'
    )
    if ir["subtitle"]:
        svg.append(
            f'    <text id="diagram-subtitle" x="{margin:.1f}" y="{margin + 42:.1f}" text-anchor="start" '
            f'font-size="11.5" fill="{palette["subtitle"]}">{xml_escape(ir["subtitle"])}</text>'
        )
    svg.append(f'    <line x1="{margin:.1f}" y1="{margin + layout["header_h"] - 4:.1f}" x2="{W - margin:.1f}" y2="{margin + layout["header_h"] - 4:.1f}" stroke="{palette["canvas_border"]}" stroke-width="1.2"/>')
    svg.append("  </g>")

    # Layer 3: Zones / Phase Swimlanes
    zone_accent_map: Dict[str, str] = {}
    zone_text_rects: List[Tuple[float, float, float, float]] = [(margin, margin, W - margin * 2, layout["header_h"])]
    if layout["legend_box"] is not None:
        zone_text_rects.append(layout["legend_box"])
    if layout.get("param_table_box") is not None:
        zone_text_rects.append(layout["param_table_box"])
    if layout.get("data_panel_box") is not None:
        zone_text_rects.append(layout["data_panel_box"])
    svg.append('  <g id="layer-zones">')
    for idx, z in enumerate(ir["zones"]):
        zid = z["id"]
        if zid not in layout["zone_boxes"]:
            continue
        zx, zy, zw, zh = layout["zone_boxes"][zid]
        z_fill = palette["zone_fills"][idx % len(palette["zone_fills"])]
        z_stroke = z.get("color") or palette["zone_strokes"][idx % len(palette["zone_strokes"])]
        hdr_bg = z.get("color") or palette["phase_headers"][idx % len(palette["phase_headers"])]
        zone_accent_map[zid] = hdr_bg

        svg.append(f'    <g id="zone-{xml_escape(zid)}" class="diagram-zone" data-zone-id="{xml_escape(zid)}">')
        if layout["is_roadmap_layout"] and ir["direction"] == "horizontal":
            zone_text_rects.append((zx, zy, zw, 56.0))
            svg.append(f'      <rect x="{zx:.1f}" y="{zy:.1f}" width="{zw:.1f}" height="{zh:.1f}" rx="10" fill="{z_fill}" stroke="{z_stroke}" stroke-width="1.4" stroke-opacity="0.65"/>')
            # Phase Banner Header
            svg.append(f'      <path d="M {zx:.1f} {zy + 10:.1f} Q {zx:.1f} {zy:.1f} {zx + 10:.1f} {zy:.1f} L {zx + zw - 10:.1f} {zy:.1f} Q {zx + zw:.1f} {zy:.1f} {zx + zw:.1f} {zy + 10:.1f} L {zx + zw:.1f} {zy + 54:.1f} L {zx:.1f} {zy + 54:.1f} Z" fill="{hdr_bg}"/>')
            phase_tag = f"Phase {z['phase_number']}" if z.get("phase_number") else f"Stage {idx + 1}"
            svg.append(
                f'      <text x="{zx + 14:.1f}" y="{zy + 19:.1f}" font-size="9.8" font-weight="700" '
                f'fill="#E2E8F0">{xml_escape(phase_tag)}</text>'
            )
            hdr_lines = wrap_text(z["label"], zw - 26.0, 12.2, bold=True, max_lines=1)
            svg.append(
                f'      <text x="{zx + 14:.1f}" y="{zy + 38:.1f}" font-size="12.2" font-weight="700" '
                f'fill="#FFFFFF">{xml_escape(hdr_lines[0] if hdr_lines else z["label"])}</text>'
            )
            if z.get("objective"):
                obj_line = wrap_text(z["objective"], zw - 24.0, 9.2, max_lines=1)[0]
                svg.append(
                    f'      <text x="{zx + 14:.1f}" y="{zy + 50:.1f}" font-size="8.8" fill="#F1F5F9">{xml_escape(obj_line)}</text>'
                )
            # Optional Phase Deliverable Strip at bottom of column
            if z.get("deliverables"):
                d_h = 24.0 + len(z["deliverables"]) * 16.0
                d_y = zy + zh - d_h - 10.0
                zone_text_rects.append((zx + 10.0, d_y, zw - 20.0, d_h))
                svg.append(f'      <rect x="{zx + 12:.1f}" y="{d_y:.1f}" width="{zw - 24:.1f}" height="{d_h:.1f}" rx="6" fill="#FFFFFF" stroke="{z_stroke}" stroke-width="1.0" stroke-dasharray="4,2"/>')
                d_hdr = "阶段产出 / Deliverables" if ir.get("language") == "bilingual" else ("阶段产出" if ir.get("language", "").startswith("zh") else "Deliverables")
                svg.append(f'      <text x="{zx + 20:.1f}" y="{d_y + 15:.1f}" font-size="9.4" font-weight="700" fill="{hdr_bg}">{xml_escape(d_hdr)}</text>')
                for di, dtxt in enumerate(z["deliverables"]):
                    dl = wrap_text("• " + dtxt, zw - 38.0, 9.2, max_lines=1)[0]
                    svg.append(f'      <text x="{zx + 20:.1f}" y="{d_y + 30 + di * 15.5:.1f}" font-size="9.2" fill="{palette["text_secondary"]}">{xml_escape(dl)}</text>')

        elif layout["is_roadmap_layout"] and ir["direction"] == "vertical":
            zone_text_rects.append((zx, zy, 188.0, zh))
            svg.append(f'      <rect x="{zx:.1f}" y="{zy:.1f}" width="{zw:.1f}" height="{zh:.1f}" rx="10" fill="{z_fill}" stroke="{z_stroke}" stroke-width="1.4" stroke-opacity="0.65"/>')
            svg.append(f'      <path d="M {zx + 10:.1f} {zy:.1f} L {zx + 186:.1f} {zy:.1f} L {zx + 186:.1f} {zy + zh:.1f} L {zx + 10:.1f} {zy + zh:.1f} Q {zx:.1f} {zy + zh:.1f} {zx:.1f} {zy + zh - 10:.1f} L {zx:.1f} {zy + 10:.1f} Q {zx:.1f} {zy:.1f} {zx + 10:.1f} {zy:.1f} Z" fill="{hdr_bg}"/>')
            phase_tag = f"Phase {z['phase_number']}" if z.get("phase_number") else f"Stage {idx + 1}"
            svg.append(f'      <text x="{zx + 14:.1f}" y="{zy + 28:.1f}" font-size="10" font-weight="700" fill="#E2E8F0">{xml_escape(phase_tag)}</text>')
            for li, ltxt in enumerate(wrap_text(z["label"], 160.0, 12.2, bold=True, max_lines=3)):
                svg.append(f'      <text x="{zx + 14:.1f}" y="{zy + 48 + li * 16:.1f}" font-size="12.2" font-weight="700" fill="#FFFFFF">{xml_escape(ltxt)}</text>')
        else:
            # Apparatus subsystem dashed enclosure with adaptive auto-fitting pill badge (never truncates title!)
            svg.append(f'      <rect x="{zx:.1f}" y="{zy:.1f}" width="{zw:.1f}" height="{zh:.1f}" rx="10" fill="{z_fill}" stroke="{z_stroke}" stroke-width="1.4" stroke-dasharray="6,3"/>')
            pill_fsize = 10.2
            need_w = estimate_text_width(z["label"], pill_fsize, bold=True) + 20.0
            max_pill_w = zw - 12.0
            if need_w > max_pill_w:
                pill_fsize = max(8.2, round(pill_fsize * (max_pill_w - 16.0) / max(1.0, need_w - 20.0), 1))
                need_w = estimate_text_width(z["label"], pill_fsize, bold=True) + 18.0
            pill_w = min(max_pill_w, need_w)
            lbl_lines = wrap_text(z["label"], pill_w - 12.0, pill_fsize, bold=True, max_lines=2)
            pill_h = 22.0 if len(lbl_lines) == 1 else 32.0
            pill_y = zy - pill_h / 2.0
            zone_text_rects.append((zx + 6.0, pill_y - 2.0, pill_w + 4.0, pill_h + 4.0))
            svg.append(f'      <rect x="{zx + 6:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="{pill_h:.1f}" rx="{pill_h / 2:.1f}" fill="{hdr_bg}"/>')
            if len(lbl_lines) == 1:
                svg.append(f'      <text x="{zx + 6 + pill_w / 2:.1f}" y="{pill_y + 14.5:.1f}" text-anchor="middle" font-size="{pill_fsize:.1f}" font-weight="700" fill="#FFFFFF">{xml_escape(lbl_lines[0])}</text>')
            else:
                svg.append(f'      <text x="{zx + 6 + pill_w / 2:.1f}" y="{pill_y + 12.8:.1f}" text-anchor="middle" font-size="{pill_fsize:.1f}" font-weight="700" fill="#FFFFFF">{xml_escape(lbl_lines[0])}</text>')
                svg.append(f'      <text x="{zx + 6 + pill_w / 2:.1f}" y="{pill_y + 24.8:.1f}" text-anchor="middle" font-size="{pill_fsize:.1f}" font-weight="700" fill="#FFFFFF">{xml_escape(lbl_lines[1])}</text>')
        svg.append("    </g>")
    svg.append("  </g>")

    # Render entities first into memory so we have exact port coordinates for flows!
    entity_svgs: List[str] = []
    entity_ports: Dict[str, Dict[str, Tuple[float, float]]] = {}
    for e in ir["entities"]:
        eid = e["id"]
        if eid not in layout["entity_boxes"]:
            continue
        ex, ey, ew, eh = layout["entity_boxes"][eid]
        z_accent = zone_accent_map.get(e.get("zone_id", ""), "")
        e_markup, ports = render_entity_svg(e, ex, ey, ew, eh, palette, accent_color=z_accent)
        entity_svgs.append(e_markup)
        entity_ports[eid] = ports
        e["_computed_bbox"] = {"x": round(ex, 1), "y": round(ey, 1), "width": round(ew, 1), "height": round(eh, 1)}

    # Layer 4: Flows / Connectors + Explicit Arrowheads + Junction Dots
    flow_svgs: List[str] = []
    flow_label_svgs: List[str] = []
    occupied_for_labels: List[Tuple[float, float, float, float]] = list(layout["entity_boxes"].values()) + zone_text_rects
    port_usage_counts: Dict[Tuple[str, str], int] = defaultdict(int)
    pair_counts: Dict[Tuple[str, str], int] = defaultdict(int)
    feedback_idx = 0

    entity_zone_map = {e["id"]: e.get("zone_id", "") for e in ir["entities"]}
    for fl in ir["flows"]:
        src, tgt = fl["source"], fl["target"]
        if src not in layout["entity_boxes"] or tgt not in layout["entity_boxes"]:
            continue
        sbox = layout["entity_boxes"][src]
        tbox = layout["entity_boxes"][tgt]
        is_backward_roadmap = (
            layout["is_roadmap_layout"]
            and ir["direction"] == "horizontal"
            and tbox[0] + 10.0 < sbox[0]
        )
        is_fb = fl["modality"] == "feedback_loop" or is_backward_roadmap
        sp_name, tp_name = _choose_ports(fl, sbox, tbox, entity_ports[src], entity_ports[tgt], is_fb)
        p_start = entity_ports[src][sp_name]
        p_end = entity_ports[tgt][tp_name]

        port_usage_counts[(src, sp_name)] += 1
        port_usage_counts[(tgt, tp_name)] += 1

        pair_key = tuple(sorted([src, tgt]))
        p_idx = pair_counts[pair_key]
        pair_counts[pair_key] += 1
        if is_fb:
            offset = feedback_idx * 22.0
            feedback_idx += 1
        else:
            offset = 0.0 if p_idx == 0 else ((1 if p_idx % 2 == 1 else -1) * ((p_idx + 1) // 2) * 14.0)

        pts = _route_flow(
            fl, p_start, p_end, sp_name, tp_name,
            layout["entity_boxes"], offset, layout["feedback_corridor_y"], is_fb,
            zone_boxes=layout["zone_boxes"],
            src_zone_id=entity_zone_map.get(src, ""),
            tgt_zone_id=entity_zone_map.get(tgt, ""),
            is_roadmap_horiz=(layout["is_roadmap_layout"] and ir["direction"] == "horizontal"),
        )

        # Trim endpoint slightly back so stroke never protrudes past arrowhead tip
        draw_pts = list(pts)
        draw_pts[-1] = _shorten_segment_end(draw_pts[-2], draw_pts[-1], trim=7.5)
        if fl.get("bidirectional") and len(draw_pts) >= 2:
            draw_pts[0] = _shorten_segment_end(draw_pts[1], draw_pts[0], trim=7.5)

        mcfg = FLOW_MODALITIES.get(fl["modality"], FLOW_MODALITIES["workflow_sequence"])
        stroke_c = mcfg["color"]
        stroke_w = mcfg["width"]
        dash_attr = f' stroke-dasharray="{mcfg["dasharray"]}"' if mcfg.get("dasharray") else ""
        path_d = _polyline_to_svg_path(draw_pts, corner_r=0.0 if mcfg.get("routing") == "optical" else 6.0)

        fg: List[str] = [
            f'    <g id="flow-{xml_escape(fl["id"])}" class="diagram-flow" '
            f'data-flow-id="{xml_escape(fl["id"])}" data-source="{xml_escape(src)}" '
            f'data-target="{xml_escape(tgt)}" data-modality="{xml_escape(fl["modality"])}">'
        ]
        if mcfg.get("halo"):
            fg.append(f'      <path d="{path_d}" fill="none" stroke="{mcfg["halo"]}" stroke-width="{stroke_w + 4.4:.1f}" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.65"/>')
        fg.append(f'      <path d="{path_d}" fill="none" stroke="{stroke_c}" stroke-width="{stroke_w:.1f}"{dash_attr} stroke-linecap="round" stroke-linejoin="round"/>')
        # Forward end-cap: triangle arrowhead OR biological T-bar (-|) for inhibition
        end_cap = mcfg.get("end_cap", "arrow")
        if end_cap == "t_bar":
            tb1, tb2 = _tbar_endpoints(pts[-1], pts[-2], half_w=6.8)
            fg.append(f'      <line x1="{tb1[0]:.1f}" y1="{tb1[1]:.1f}" x2="{tb2[0]:.1f}" y2="{tb2[1]:.1f}" stroke="{stroke_c}" stroke-width="2.6" stroke-linecap="round"/>')
        else:
            arrow_pts = _arrow_polygon(pts[-1], pts[-2], length=9.5, half_w=4.5)
            fg.append(f'      <polygon points="{arrow_pts}" fill="{stroke_c}"/>')
        if fl.get("bidirectional"):
            rev_pts = _arrow_polygon(pts[0], pts[1], length=9.5, half_w=4.5)
            fg.append(f'      <polygon points="{rev_pts}" fill="{stroke_c}"/>')
        if mcfg.get("edge_badge"):
            # Render crisp circular biochemical modification badge (+P) near end of flow
            b_x = (pts[-2][0] + pts[-1][0] * 2.0) / 3.0
            b_y = (pts[-2][1] + pts[-1][1] * 2.0) / 3.0 - 12.0
            fg.append(f'      <circle cx="{b_x:.1f}" cy="{b_y:.1f}" r="9.5" fill="#FEF3C7" stroke="{stroke_c}" stroke-width="1.3"/>')
            fg.append(f'      <text x="{b_x:.1f}" y="{b_y + 3.3:.1f}" text-anchor="middle" font-size="8.6" font-weight="700" fill="{stroke_c}">{xml_escape(mcfg["edge_badge"])}</text>')
        fg.append("    </g>")
        flow_svgs.append("\n".join(fg))

        # Haloed flow label in dedicated top layer (with semantic emerald/rose pill styling for decision_gate branches!)
        branch_tag = fl.get("branch", "")
        disp_label = fl.get("label", "")
        if branch_tag and disp_label and branch_tag.lower() not in disp_label.lower():
            disp_label = f"{branch_tag}: {disp_label}"
        elif branch_tag and not disp_label:
            disp_label = branch_tag

        if disp_label:
            lrx, lry, lrw, lrh = _pick_label_position(pts, disp_label, occupied_for_labels, canvas_bounds=(W, H, 16.0))
            occupied_for_labels.append((lrx, lry, lrw, lrh))
            src_ent = next((e for e in ir["entities"] if e["id"] == src), None)
            is_gate_branch = bool(branch_tag) or (src_ent is not None and resolve_symbol(src_ent.get("symbol", "")) == "decision_gate")
            pill_fill = "#FFFFFF"
            pill_stroke = stroke_c
            pill_text_c = palette["text_primary"]
            if is_gate_branch:
                low_lbl = disp_label.lower()
                if any(k in low_lbl for k in ("no", "fail", "iterate", "reject", "未达标", "反馈", "否")):
                    pill_fill, pill_stroke, pill_text_c = "#FFF1F2", "#BE123C", "#9F1239"
                elif any(k in low_lbl for k in ("yes", "pass", "ok", "accept", "达标", "通过", "是")):
                    pill_fill, pill_stroke, pill_text_c = "#ECFDF5", "#047857", "#065F46"
            flow_label_svgs.append(
                f'    <g id="flow-label-{xml_escape(fl["id"])}" class="flow-label" data-flow-id="{xml_escape(fl["id"])}">\n'
                f'      <rect x="{lrx:.1f}" y="{lry:.1f}" width="{lrw:.1f}" height="{lrh:.1f}" rx="4" fill="{pill_fill}" fill-opacity="0.96" stroke="{pill_stroke}" stroke-width="1.0" stroke-opacity="0.75"/>\n'
                f'      <text x="{lrx + lrw / 2:.1f}" y="{lry + 12.4:.1f}" text-anchor="middle" font-size="9.6" font-weight="700" fill="{pill_text_c}">{xml_escape(disp_label)}</text>\n'
                f'    </g>'
            )

    # Junction dots for split/merge ports (>= 2 flows sharing a port)
    junction_svgs: List[str] = []
    for (eid, pname), cnt in port_usage_counts.items():
        if cnt >= 2 and eid in entity_ports and pname in entity_ports[eid]:
            jx, jy = entity_ports[eid][pname]
            junction_svgs.append(f'    <circle cx="{jx:.1f}" cy="{jy:.1f}" r="3.8" fill="#0F172A" stroke="#FFFFFF" stroke-width="1.2"/>')

    svg.append('  <g id="layer-flows">')
    svg.extend(flow_svgs)
    svg.extend(junction_svgs)
    svg.append("  </g>")

    # Layer 5: Entities
    svg.append('  <g id="layer-entities">')
    svg.extend(entity_svgs)
    svg.append("  </g>")

    # Layer 6: Flow Labels (above flows & entities for crisp readability)
    svg.append('  <g id="layer-flow-labels">')
    svg.extend(flow_label_svgs)
    svg.append("  </g>")

    # Layer 7: Optional Local Zoom Insets
    if ir["insets"]:
        svg.append('  <g id="layer-insets">')
        for ins in ir["insets"]:
            iid = ins["id"]
            if iid not in layout["inset_boxes"]:
                continue
            ix, iy, iw, ih = layout["inset_boxes"][iid]
            # Clean orthogonal callout leader routing above zones (never slashes diagonally across cards!)
            tgt = ins.get("target_entity", "")
            if tgt in layout["entity_boxes"]:
                tb = layout["entity_boxes"][tgt]
                start_x = tb[0] + tb[2] - 10.0
                start_y = tb[1]
                gutter_x = tb[0] + tb[2] + 24.0
                top_corridor_y = layout["content_top"] - 13.0
                leader_d = (
                    f"M {start_x:.1f} {start_y:.1f} L {start_x:.1f} {start_y - 14.0:.1f} "
                    f"L {gutter_x:.1f} {start_y - 14.0:.1f} L {gutter_x:.1f} {top_corridor_y:.1f} "
                    f"L {ix - 14.0:.1f} {top_corridor_y:.1f} L {ix - 14.0:.1f} {iy + 16.0:.1f} L {ix:.1f} {iy + 16.0:.1f}"
                )
                svg.append(
                    f'    <path d="{leader_d}" fill="none" stroke="{palette["accent"]}" stroke-width="1.3" stroke-dasharray="4,3"/>'
                )
                svg.append(f'    <circle cx="{start_x:.1f}" cy="{start_y:.1f}" r="3.0" fill="{palette["accent"]}"/>')
            svg.append(f'    <g id="inset-{xml_escape(iid)}" class="diagram-inset">')
            svg.append(f'      <rect x="{ix:.1f}" y="{iy:.1f}" width="{iw:.1f}" height="{ih:.1f}" rx="8" fill="#F8FAFC" stroke="{palette["accent"]}" stroke-width="1.4"/>')
            svg.append(f'      <rect x="{ix:.1f}" y="{iy:.1f}" width="{iw:.1f}" height="26" rx="8" fill="{palette["accent"]}"/>')
            svg.append(f'      <text x="{ix + 12:.1f}" y="{iy + 17:.1f}" font-size="10.8" font-weight="700" fill="#FFFFFF">{xml_escape(ins["title"])}</text>')
            for li, item in enumerate(ins.get("items", [])):
                line_t = wrap_text("• " + item, iw - 22.0, 9.8, max_lines=1)[0]
                svg.append(f'      <text x="{ix + 12:.1f}" y="{iy + 42 + li * 17:.1f}" font-size="9.8" fill="{palette["text_secondary"]}">{xml_escape(line_t)}</text>')
            svg.append("    </g>")
        svg.append("  </g>")

    # Layer 7b: Optional Source-Data-Bound Subpanel Chart (panel (b)) + Main Panel (a) tag
    data_panel_meta: Dict[str, Any] = {}
    if ir.get("data_panel") and layout.get("data_panel_box") is not None:
        main_plbl = ir["data_panel"].get("main_panel_label") or "(a)"
        svg.append('  <g id="layer-panel-tags">')
        svg.append(f'    <text x="{margin:.1f}" y="{layout["content_top"] - 18.0:.1f}" font-size="13.5" font-weight="700" fill="{palette["title"]}">{xml_escape(main_plbl)}</text>')
        svg.append("  </g>")
        dp_svg, data_panel_meta = _render_data_panel_svg(ir["data_panel"], layout["data_panel_box"], palette)
        svg.append(dp_svg)

    # Layer 7c: Optional Quantitative Parameter Summary Table Inset
    if ir.get("parameter_table") and layout.get("param_table_box") is not None:
        svg.append(_render_parameter_table_svg(ir["parameter_table"], layout["param_table_box"], palette))

    # Layer 8: Standardized Modality Legend
    legend_entries: List[Dict[str, Any]] = []
    if layout["legend_box"] is not None:
        lx, ly, lw, lh = layout["legend_box"]
        active_mods = layout["active_modalities"]
        svg.append('  <g id="layer-legend" data-legend="true">')
        svg.append(f'    <rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="8" fill="#F8FAFC" stroke="{palette["canvas_border"]}" stroke-width="1.2"/>')
        svg.append(
            f'    <text x="{lx + 14:.1f}" y="{ly + 20:.1f}" font-size="10.8" font-weight="700" '
            f'fill="{palette["text_primary"]}">{xml_escape(ir["legend_title"])}</text>'
        )
        max_cols_fit = max(2, min(4, int((lw - 28.0) // 255.0)))
        cols_per_row = min(max_cols_fit, max(1, len(active_mods)))
        col_w = (lw - 28.0) / max(1, cols_per_row)
        for idx, mod in enumerate(active_mods):
            mcfg = FLOW_MODALITIES.get(mod, FLOW_MODALITIES["workflow_sequence"])
            r_i = idx // cols_per_row
            c_i = idx % cols_per_row
            item_x = lx + 14.0 + c_i * col_w
            item_y = ly + 40.0 + r_i * 24.0
            dash_attr = f' stroke-dasharray="{mcfg["dasharray"]}"' if mcfg.get("dasharray") else ""
            if ir.get("language") == "en":
                lbl = mcfg["label_en"]
            elif ir.get("language", "").startswith("zh"):
                lbl = mcfg["label_zh"]
            else:
                lbl = f'{mcfg["label_zh"]} ({mcfg["label_en"]})'
            lbl_fit = wrap_text(lbl, col_w - 52.0, 9.8, max_lines=1)[0]
            svg.append(f'    <g class="legend-item" data-modality="{xml_escape(mod)}">')
            if mcfg.get("halo"):
                svg.append(f'      <line x1="{item_x:.1f}" y1="{item_y - 3:.1f}" x2="{item_x + 28:.1f}" y2="{item_y - 3:.1f}" stroke="{mcfg["halo"]}" stroke-width="6.5" stroke-opacity="0.65"/>')
            svg.append(f'      <line x1="{item_x:.1f}" y1="{item_y - 3:.1f}" x2="{item_x + 26:.1f}" y2="{item_y - 3:.1f}" stroke="{mcfg["color"]}" stroke-width="{mcfg["width"]:.1f}"{dash_attr}/>')
            if mcfg.get("end_cap") == "t_bar":
                svg.append(f'      <line x1="{item_x + 29:.1f}" y1="{item_y - 8.5:.1f}" x2="{item_x + 29:.1f}" y2="{item_y + 2.5:.1f}" stroke="{mcfg["color"]}" stroke-width="2.4" stroke-linecap="round"/>')
            else:
                svg.append(f'      <polygon points="{item_x + 33:.1f},{item_y - 3:.1f} {item_x + 25:.1f},{item_y - 6.8:.1f} {item_x + 25:.1f},{item_y + 0.8:.1f}" fill="{mcfg["color"]}"/>')
            svg.append(f'      <text x="{item_x + 40:.1f}" y="{item_y + 0.8:.1f}" font-size="9.8" fill="{palette["text_secondary"]}">{xml_escape(lbl_fit)}</text>')
            svg.append("    </g>")
            legend_entries.append({"modality": mod, "label": lbl, "color": mcfg["color"], "dasharray": mcfg.get("dasharray", "")})
        svg.append("  </g>")

    # Layer 9: Footer (Notes + Uncertainties)
    if layout["footer_lines"]:
        svg.append('  <g id="layer-footer">')
        fy = layout["footer_y"]
        for kind, ftext in layout["footer_lines"]:
            fit_t = wrap_text(ftext, W - margin * 2 - 16.0, 9.5, max_lines=1)[0]
            if kind == "uncertainty":
                svg.append(f'    <rect x="{margin:.1f}" y="{fy:.1f}" width="{W - margin * 2:.1f}" height="21" rx="4" fill="#FFFBEB" stroke="#F59E0B" stroke-width="0.9"/>')
                svg.append(f'    <text x="{margin + 8:.1f}" y="{fy + 14.0:.1f}" font-size="9.4" font-weight="600" fill="#92400E">{xml_escape(fit_t)}</text>')
            else:
                svg.append(f'    <text x="{margin + 2:.1f}" y="{fy + 14.0:.1f}" font-size="9.5" fill="{palette["text_muted"]}">{xml_escape(fit_t)}</text>')
            fy += 24.0
        svg.append("  </g>")

    svg.append("</svg>\n")
    svg_text = "\n".join(svg)
    write_text(out_svg, svg_text)

    # Build traceability map linking every SVG element to source evidence
    traceability = {
        "schema_version": "1.0.0",
        "diagram_type": ir["diagram_type"],
        "svg_file": str(out_svg),
        "font_stack": fonts,
        "entities": [
            {
                "id": e["id"],
                "svg_id": f"entity-{e['id']}",
                "label": e["label"],
                "symbol": resolve_symbol(e["symbol"]),
                "step_number": e["step_number"],
                "count": e["count"],
                "parameters": e["parameters"],
                "source_ref": e["source_ref"],
            }
            for e in ir["entities"]
        ],
        "flows": [
            {
                "id": fl["id"],
                "svg_id": f"flow-{fl['id']}",
                "source": fl["source"],
                "target": fl["target"],
                "modality": fl["modality"],
                "label": fl["label"],
                "bidirectional": fl["bidirectional"],
                "source_ref": fl["source_ref"],
            }
            for fl in ir["flows"]
        ],
        "zones": [
            {"id": z["id"], "svg_id": f"zone-{z['id']}", "label": z["label"], "source_ref": z["source_ref"]}
            for z in ir["zones"]
        ],
        "legend_entries": legend_entries,
        "data_panel": data_panel_meta,
        "parameter_table": ir.get("parameter_table") or {},
        "uncertainties": ir["uncertainties"],
    }

    if out_ir:
        write_json(out_ir, ir)
    if out_trace:
        write_json(out_trace, traceability)

    return {
        "svg_path": str(out_svg),
        "width": W,
        "height": H,
        "entity_count": len(ir["entities"]),
        "flow_count": len(ir["flows"]),
        "zone_count": len(ir["zones"]),
        "legend_entries": legend_entries,
        "font_stack": fonts,
        "ir": ir,
        "traceability": traceability,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build layered editable scientific apparatus or roadmap SVG from IR JSON.")
    parser.add_argument("--spec", required=True, help="Input diagram_spec.json path.")
    parser.add_argument("--out-svg", required=True, help="Output editable .svg path.")
    parser.add_argument("--out-ir", default="", help="Optional normalized diagram_ir.json output path.")
    parser.add_argument("--out-trace", default="", help="Optional traceability_map.json output path.")
    args = parser.parse_args()

    spec = read_json(args.spec)
    res = build_diagram(
        spec,
        out_svg=Path(args.out_svg),
        out_ir=Path(args.out_ir) if args.out_ir else None,
        out_trace=Path(args.out_trace) if args.out_trace else None,
    )
    print(
        f"[BUILD_OK] {res['svg_path']} ({res['width']:.0f}x{res['height']:.0f}, "
        f"entities={res['entity_count']}, flows={res['flow_count']}, legend={len(res['legend_entries'])})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
