#!/usr/bin/env python3
"""Composable Publication Slide, Chart & Forensic Surgical-Edit Kit (Mode B & Mode C).

Import directly from Agent Python scripts to:
  - Mode B: Populate a custom organizer master/layout .pptx/.potx template while preserving
    100% of Slide Masters, Layouts, Theme XML, and branding.
  - Mode C: Surgically revise/reorganize an existing starting .pptx deck while preserving
    untouched slides, run formatting, and Master/Theme XML, logging every change_record.
  - Shared Chart Engine: Render 100% native editable python-pptx vector charts OR 300-DPI
    collision-free Matplotlib charts (with automatic zero-NumPy native chart fallback).
  - TalkPlanRecorder: Emit talk_plan.json, page_evidence_map.json, content_triage.json,
    qa_defense_pack.json, and change_records.json seamlessly consumed by run_pipeline.py --audit-existing.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    choose_fitted_font_size,
    contains_cjk,
    contrast_ratio,
    flatten_speaker_notes,
    hex_to_rgb,
    save_json,
)

# Colorblind-safe Okabe-Ito publication chart palette
OKABE_ITO_PALETTE: List[str] = [
    "#0072B2",  # Blue (primary series)
    "#D55E00",  # Vermilion (highlight / ours)
    "#009E73",  # Bluish green
    "#CC79A7",  # Reddish purple
    "#E69F00",  # Orange
    "#56B4E9",  # Sky blue
    "#475569",  # Slate baseline
]

DEFAULT_KIT_PALETTE: Dict[str, str] = {
    "primary": "#1B365D",
    "secondary": "#0D7377",
    "accent": "#B45309",
    "text_dark": "#1E293B",
    "text_muted": "#475569",
    "card_bg": "#F8FAFC",
    "card_border": "#CBD5E1",
    "highlight_bg": "#E0F2FE",
    "limit_bg": "#FEF3C7",
}


def _rgb(hex_color: str) -> Any:
    from pptx.dml.color import RGBColor  # type: ignore

    r, g, b = hex_to_rgb(hex_color)
    return RGBColor(r, g, b)


def _apply_dual_font(run: Any, latin_font: str, ea_font: str = "Noto Sans CJK SC") -> None:
    run.font.name = latin_font
    try:
        from pptx.oxml.ns import qn  # type: ignore
        from pptx.oxml.xmlchemy import OxmlElement  # type: ignore

        rPr = run._r.get_or_add_rPr()
        slots = [("a:latin", latin_font)]
        if contains_cjk(run.text or ""):
            slots.append(("a:ea", ea_font))
        for tag, face in slots:
            el = rPr.find(qn(tag))
            if el is not None:
                el.set("typeface", face)
            else:
                new_el = OxmlElement(tag)
                new_el.set("typeface", face)
                rPr.append(new_el)
    except Exception:
        pass


def _resolve_palette_from_prs(prs: Any) -> Dict[str, str]:
    pal = dict(DEFAULT_KIT_PALETTE)
    try:
        master = prs.slide_masters[0]
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                xml_txt = rel.target_part.blob.decode("utf-8", errors="ignore")
                found: Dict[str, str] = {}
                for tag in ("dk1", "dk2", "accent1", "accent2"):
                    m = re.search(rf"<a:{tag}>.*?(?:val|lastClr)=\"([0-9A-Fa-f]{{6}})\".*?</a:{tag}>", xml_txt, re.DOTALL)
                    if m:
                        found[tag] = "#" + m.group(1).upper()
                white = (255, 255, 255)
                if "accent1" in found and contrast_ratio(hex_to_rgb(found["accent1"]), white) >= 3.2:
                    pal["primary"] = found["accent1"]
                elif "dk2" in found and contrast_ratio(hex_to_rgb(found["dk2"]), white) >= 4.0:
                    pal["primary"] = found["dk2"]
                if "accent2" in found and contrast_ratio(hex_to_rgb(found["accent2"]), white) >= 3.0:
                    pal["secondary"] = found["accent2"]
                break
    except Exception:
        pass
    return pal


# ---------------------------------------------------------------------------
# 1. Template / Starting-Deck Loading & Layout Discovery
# ---------------------------------------------------------------------------
def _open_pptx_or_potx(path: Union[str, Path]) -> Any:
    """Open .pptx or .potx cleanly (converts .potx template content-type in memory when needed)."""
    import io
    import zipfile
    from pptx import Presentation  # type: ignore

    p = Path(path)
    try:
        return Presentation(str(p))
    except Exception:
        if p.suffix.lower() != ".potx":
            raise
        buf = io.BytesIO()
        with zipfile.ZipFile(str(p), "r") as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    txt = data.decode("utf-8", errors="ignore").replace(
                        "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
                        "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
                    )
                    data = txt.encode("utf-8")
                zout.writestr(item, data)
        buf.seek(0)
        return Presentation(buf)


def load_template_or_deck(path: Union[str, Path], clear_slides: bool = False) -> Any:
    """Load an organizer .pptx/.potx template or starting deck while preserving Master/Theme XML."""
    prs = _open_pptx_or_potx(path)
    if clear_slides:
        sldIdLst = prs.slides._sldIdLst
        for sldId in list(sldIdLst):
            prs.part.drop_rel(sldId.rId)
            sldIdLst.remove(sldId)
    return prs


def inspect_slide_layouts(prs: Any) -> List[Dict[str, Any]]:
    """Return index, name, master_name, and placeholder bounding boxes for every layout."""
    out: List[Dict[str, Any]] = []
    for idx, lay in enumerate(prs.slide_layouts):
        phs = []
        for ph in lay.placeholders:
            phs.append(
                {
                    "idx": ph.placeholder_format.idx,
                    "name": ph.name,
                    "type": str(ph.placeholder_format.type),
                    "bbox_in": [
                        round(float(ph.left) / 914400.0, 2),
                        round(float(ph.top) / 914400.0, 2),
                        round(float(ph.width) / 914400.0, 2),
                        round(float(ph.height) / 914400.0, 2),
                    ],
                }
            )
        out.append({"index": idx, "name": lay.name, "placeholders": phs})
    return out


def clean_empty_placeholders(slide: Any) -> int:
    """Remove unused empty placeholders so 'Click to add text' never appears in exports."""
    removed = 0
    for sh in list(slide.placeholders):
        try:
            ph_type = str(sh.placeholder_format.type)
            txt = sh.text_frame.text.strip() if sh.has_text_frame else ""
            if any(k in ph_type for k in ("SLIDE_NUMBER", "FOOTER", "DATE")) and txt:
                continue
            if not txt or "click to add" in txt.lower() or "单击此处" in txt:
                el = sh._element
                if el.getparent() is not None:
                    el.getparent().remove(el)
                    removed += 1
        except Exception:
            continue
    return removed


# ---------------------------------------------------------------------------
# 2. Composable Visual Primitives (KPI Strip, Badges, Takeaway, Footer)
# ---------------------------------------------------------------------------
def _add_flat_rect(slide: Any, l: float, t: float, w: float, h: float, fill_hex: str, border_hex: Optional[str] = None, rounded: bool = False) -> Any:
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, Inches(l), Inches(t), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = _rgb(fill_hex)
    if border_hex:
        sh.line.color.rgb = _rgb(border_hex)
        sh.line.width = Pt(1.0)
    else:
        sh.line.fill.background()
    if rounded and len(sh.adjustments) > 0:
        sh.adjustments[0] = 0.05
    try:
        sh.shadow.inherit = False
    except Exception:
        pass
    return sh


def add_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    left_in: float = 0.50,
    top_in: float = 1.28,
    width_in: Optional[float] = None,
    height_in: float = 0.96,
    palette: Optional[Dict[str, str]] = None,
    font_name: str = "Calibri",
) -> None:
    """Render 2-4 crisp Nature-executive white KPI cards with colored top accent bars."""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return
    pal = palette or _resolve_palette_from_prs(slide.part.package.presentation_part.presentation)
    slide_w = float(slide.part.package.presentation_part.presentation.slide_width.inches)
    w_tot = float(width_in) if width_in is not None else (slide_w - 2 * left_in)
    gap = 0.20
    card_w = (w_tot - gap * (len(items) - 1)) / len(items)
    accents = [pal["primary"], pal["secondary"], pal["accent"], pal["primary"]]

    for idx, kpi in enumerate(items):
        cx = left_in + idx * (card_w + gap)
        acc = accents[idx % len(accents)]
        _add_flat_rect(slide, cx, top_in, card_w, height_in, fill_hex="#FFFFFF", border_hex=pal["card_border"], rounded=True)
        _add_flat_rect(slide, cx, top_in, card_w, 0.06, fill_hex=acc)
        tb = slide.shapes.add_textbox(Inches(cx + 0.08), Inches(top_in + 0.08), Inches(card_w - 0.16), Inches(height_in - 0.12))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        val = str(kpi.get("value") or "").strip()
        lbl = str(kpi.get("label") or "").strip()
        delta = str(kpi.get("delta") or "").strip()

        p0 = tf.paragraphs[0]
        p0.alignment = PP_ALIGN.CENTER
        r0 = p0.add_run()
        r0.text = val
        _apply_dual_font(r0, font_name)
        r0.font.size = Pt(18.5 if len(val) <= 14 else 15.0)
        r0.font.bold = True
        r0.font.color.rgb = _rgb(acc)

        p1 = tf.add_paragraph()
        p1.alignment = PP_ALIGN.CENTER
        r1 = p1.add_run()
        r1.text = lbl
        _apply_dual_font(r1, font_name)
        r1.font.size = Pt(10.5)
        r1.font.bold = True
        r1.font.color.rgb = _rgb(pal["text_dark"])

        if delta:
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.CENTER
            r2 = p2.add_run()
            r2.text = delta
            _apply_dual_font(r2, font_name)
            r2.font.size = Pt(9.5)
            r2.font.color.rgb = _rgb(pal["text_muted"])


def add_evidence_badge_and_timing(
    slide: Any,
    slide_id: str,
    section_label: str,
    timing_str: str,
    evidence_strength: str,
    is_backup: bool = False,
    left_in: float = 0.50,
    top_in: float = 0.13,
    palette: Optional[Dict[str, str]] = None,
    font_name: str = "Calibri",
) -> None:
    """Add left eyebrow/backup badge and right-aligned timing + evidence-strength pill."""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    pal = palette or _resolve_palette_from_prs(slide.part.package.presentation_part.presentation)
    slide_w = float(slide.part.package.presentation_part.presentation.slide_width.inches)

    if is_backup:
        lbl = f"BACKUP {slide_id}  —  Q&A DEFENSE"
        bw = min(3.4, max(2.2, len(lbl) * 0.095 + 0.30))
        tb = slide.shapes.add_textbox(Inches(left_in), Inches(top_in), Inches(bw), Inches(0.26))
        tb.fill.solid()
        tb.fill.fore_color.rgb = _rgb(pal["accent"])
        tf = tb.text_frame
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = lbl
        _apply_dual_font(r, font_name)
        r.font.size = Pt(9.5)
        r.font.bold = True
        r.font.color.rgb = _rgb("#FFFFFF")
    else:
        tb = slide.shapes.add_textbox(Inches(left_in), Inches(top_in), Inches(4.5), Inches(0.25))
        tf = tb.text_frame
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = f"{slide_id}  |  {section_label.upper()}"
        _apply_dual_font(r, font_name)
        r.font.size = Pt(10.0)
        r.font.bold = True
        r.font.color.rgb = _rgb(pal["secondary"])

    parts = [x for x in (timing_str.strip(), evidence_strength.strip()) if x]
    if parts:
        pill_txt = "  |  ".join(parts)
        pw = min(4.3, max(2.0, len(pill_txt) * 0.082 + 0.35))
        tb2 = slide.shapes.add_textbox(Inches(slide_w - left_in - pw), Inches(top_in), Inches(pw), Inches(0.25))
        tb2.fill.solid()
        tb2.fill.fore_color.rgb = _rgb(pal["limit_bg"] if is_backup else pal["card_bg"])
        tb2.line.color.rgb = _rgb(pal["accent"] if is_backup else pal["card_border"])
        tb2.line.width = Pt(1.0)
        tf2 = tb2.text_frame
        tf2.vertical_anchor = MSO_ANCHOR.MIDDLE
        p2 = tf2.paragraphs[0]
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = pill_txt
        _apply_dual_font(r2, font_name)
        r2.font.size = Pt(9.5)
        r2.font.bold = True
        r2.font.color.rgb = _rgb(pal["accent"] if is_backup else pal["primary"])


def add_takeaway_banner(
    slide: Any,
    text: str,
    left_in: float = 0.50,
    bottom_in: Optional[float] = None,
    width_in: Optional[float] = None,
    height_in: float = 0.58,
    palette: Optional[Dict[str, str]] = None,
    font_name: str = "Calibri",
) -> None:
    """Render crisp bottom synthesis takeaway banner with colored left stripe."""
    from pptx.enum.text import MSO_ANCHOR  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    pal = palette or _resolve_palette_from_prs(slide.part.package.presentation_part.presentation)
    prs = slide.part.package.presentation_part.presentation
    slide_w, slide_h = float(prs.slide_width.inches), float(prs.slide_height.inches)
    w = float(width_in) if width_in is not None else (slide_w - 2 * left_in)
    y_bot = float(bottom_in) if bottom_in is not None else (slide_h - 0.44)
    y_top = y_bot - height_in
    _add_flat_rect(slide, left_in, y_top, w, height_in, fill_hex=pal["highlight_bg"], border_hex=pal["secondary"], rounded=True)
    _add_flat_rect(slide, left_in, y_top, 0.08, height_in, fill_hex=pal["secondary"])
    pt, _ = choose_fitted_font_size([text], (w - 0.35) * 72.0, (height_in - 0.08) * 72.0, preferred_pt=13.5, min_pt=11.0)
    tb = slide.shapes.add_textbox(Inches(left_in + 0.18), Inches(y_top + 0.04), Inches(w - 0.26), Inches(height_in - 0.08))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    r = tf.paragraphs[0].add_run()
    r.text = text
    _apply_dual_font(r, font_name)
    r.font.size = Pt(pt)
    r.font.bold = True
    r.font.color.rgb = _rgb(pal["primary"])


def add_source_footer(
    slide: Any,
    source_ref: str,
    slide_num: int,
    left_in: float = 0.50,
    palette: Optional[Dict[str, str]] = None,
    font_name: str = "Calibri",
) -> None:
    """Add compact source provenance footer + right-aligned slide number."""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    pal = palette or _resolve_palette_from_prs(slide.part.package.presentation_part.presentation)
    prs = slide.part.package.presentation_part.presentation
    slide_w, slide_h = float(prs.slide_width.inches), float(prs.slide_height.inches)
    fy = slide_h - 0.35
    if source_ref:
        tb = slide.shapes.add_textbox(Inches(left_in), Inches(fy), Inches(slide_w - 2 * left_in - 0.7), Inches(0.28))
        tf = tb.text_frame
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        r = tf.paragraphs[0].add_run()
        r.text = source_ref if source_ref.lower().startswith("source:") else f"Source: {source_ref}"
        _apply_dual_font(r, font_name)
        r.font.size = Pt(9.5)
        r.font.color.rgb = _rgb(pal["text_muted"])
    tb_n = slide.shapes.add_textbox(Inches(slide_w - left_in - 0.65), Inches(fy), Inches(0.65), Inches(0.28))
    tf_n = tb_n.text_frame
    tf_n.vertical_anchor = MSO_ANCHOR.MIDDLE
    p_n = tf_n.paragraphs[0]
    p_n.alignment = PP_ALIGN.RIGHT
    r_n = p_n.add_run()
    r_n.text = str(slide_num)
    _apply_dual_font(r_n, font_name)
    r_n.font.size = Pt(9.5)
    r_n.font.bold = True
    r_n.font.color.rgb = _rgb(pal["text_muted"])


# ---------------------------------------------------------------------------
# 3. Publication Chart Engine (Native Editable python-pptx OR 300-DPI Matplotlib)
# ---------------------------------------------------------------------------
def _render_matplotlib_chart_300dpi(chart_spec: Dict[str, Any], out_png: Path, width_in: float, height_in: float) -> bool:
    """Render a crisp 300-DPI Okabe-Ito Matplotlib chart with nice ticks & non-overlapping labels.
    Returns False cleanly if matplotlib is unavailable (e.g. NumPy ABI mismatch), triggering native PPTX fallback.
    """
    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        from matplotlib.ticker import MaxNLocator  # type: ignore
    except Exception:
        return False

    try:
        ctype = str(chart_spec.get("chart_type") or "bar").lower()
        categories = list(chart_spec.get("categories") or [])
        series = list(chart_spec.get("series") or [])
        if not series:
            return False

        fig, ax = plt.subplots(figsize=(max(3.8, width_in), max(2.4, height_in)), dpi=300)
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        if ctype in ("line", "scatter"):
            end_labels: List[Tuple[float, float, str, str]] = []
            for idx, ser in enumerate(series):
                col = str(ser.get("color") or OKABE_ITO_PALETTE[idx % len(OKABE_ITO_PALETTE)])
                ys = [float(v) for v in (ser.get("values") or [])]
                xs = [float(v) for v in ser["x_values"]] if ser.get("x_values") else list(range(len(ys)))
                yerr = ser.get("yerr")
                if yerr is not None:
                    ax.errorbar(xs, ys, yerr=yerr, marker="o", linewidth=2.4, markersize=6, capsize=3.5, color=col, label=str(ser.get("name", f"Series {idx+1}")))
                else:
                    ax.plot(xs, ys, marker="o", linewidth=2.4, markersize=6.5, color=col, label=str(ser.get("name", f"Series {idx+1}")))
                if xs and ys:
                    end_labels.append((xs[-1], ys[-1], str(ser.get("direct_label") or ser.get("name") or ""), col))
            if categories and not series[0].get("x_values"):
                ax.set_xticks(range(len(categories)))
                ax.set_xticklabels(categories, fontsize=9.5)
            # Collision-free direct end-of-line label placement (vertical repulsion)
            if chart_spec.get("direct_labels") and end_labels:
                end_labels.sort(key=lambda t: t[1])
                ymin, ymax = ax.get_ylim()
                span = max(1e-6, ymax - ymin)
                min_gap = span * 0.11
                placed_y: List[float] = []
                for x_last, y_last, txt, col in end_labels:
                    y_pos = y_last
                    for py in placed_y:
                        if abs(y_pos - py) < min_gap:
                            y_pos = py + min_gap
                    placed_y.append(y_pos)
                    ax.annotate(
                        txt,
                        xy=(x_last, y_last),
                        xytext=(8, (y_pos - y_last) / span * 120.0),
                        textcoords="offset points",
                        fontsize=9.0,
                        fontweight="bold",
                        color=col,
                        va="center",
                    )
                ax.margins(x=0.22, y=0.14)
            else:
                ax.legend(frameon=False, fontsize=9.0, loc="best")
        else:
            # Column / vertical bar chart with crisp value labels above bars
            n_ser = len(series)
            n_cat = len(categories) if categories else len(series[0].get("values") or [])
            bar_w = 0.72 / max(1, n_ser)
            for idx, ser in enumerate(series):
                col = str(ser.get("color") or OKABE_ITO_PALETTE[idx % len(OKABE_ITO_PALETTE)])
                ys = [float(v) for v in (ser.get("values") or [])]
                yerr = ser.get("yerr")
                xs = [c + (idx - (n_ser - 1) / 2.0) * bar_w for c in range(len(ys))]
                bars = ax.bar(xs, ys, width=bar_w * 0.92, color=col, yerr=yerr, capsize=3.5, label=str(ser.get("name", f"Series {idx+1}")))
                for b, v in zip(bars, ys):
                    y_top = b.get_height() + (float(yerr[0]) if isinstance(yerr, list) and yerr else 0.0)
                    ax.text(b.get_x() + b.get_width() / 2.0, y_top, f"{v:g}", ha="center", va="bottom", fontsize=8.8, fontweight="bold", color="#1E293B")
            if categories:
                ax.set_xticks(range(n_cat))
                ax.set_xticklabels(categories, fontsize=9.5)
            if n_ser > 1:
                ax.legend(frameon=False, fontsize=9.0, loc="best")
            ax.margins(y=0.16)

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#94A3B8")
        ax.spines["bottom"].set_color("#94A3B8")
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
        ax.set_axisbelow(True)
        if chart_spec.get("y_min") is not None or chart_spec.get("y_max") is not None:
            ax.set_ylim(bottom=chart_spec.get("y_min"), top=chart_spec.get("y_max"))
        if chart_spec.get("title"):
            ax.set_title(str(chart_spec["title"]), fontsize=11.0, fontweight="bold", color="#1E293B", pad=8)
        if chart_spec.get("x_label"):
            ax.set_xlabel(str(chart_spec["x_label"]), fontsize=9.8, color="#334155")
        if chart_spec.get("y_label"):
            ax.set_ylabel(str(chart_spec["y_label"]), fontsize=9.8, color="#334155")

        out_png.parent.mkdir(parents=True, exist_ok=True)
        fig.tight_layout(pad=0.6)
        fig.savefig(str(out_png), dpi=300, facecolor="white")
        plt.close(fig)
        return out_png.exists() and out_png.stat().st_size > 1000
    except Exception:
        return False


def add_native_or_hq_chart(
    slide: Any,
    box: Tuple[float, float, float, float],
    chart_spec: Dict[str, Any],
    work_dir: Optional[Union[str, Path]] = None,
    palette: Optional[Dict[str, str]] = None,
    font_name: str = "Calibri",
) -> Dict[str, Any]:
    """Place a crisp native editable python-pptx vector chart (default, zero-NumPy!) OR 300-DPI Matplotlib chart.
    box = (left_in, top_in, width_in, height_in).
    """
    from pptx.chart.data import CategoryChartData, XyChartData  # type: ignore
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    l_in, t_in, w_in, h_in = [float(v) for v in box]
    render_mode = str(chart_spec.get("render_mode") or "native").lower()
    ctype = str(chart_spec.get("chart_type") or "column").lower()

    # Optional 300-DPI Matplotlib route when explicitly requested & available
    if render_mode == "matplotlib" and work_dir:
        png_path = Path(work_dir) / f"chart_{abs(hash(json.dumps(chart_spec, sort_keys=True))) % 100000:05d}.png"
        if _render_matplotlib_chart_300dpi(chart_spec, png_path, w_in, h_in):
            slide.shapes.add_picture(str(png_path), Inches(l_in), Inches(t_in), width=Inches(w_in), height=Inches(h_in))
            return {"mode": "matplotlib_300dpi", "path": str(png_path)}

    # Native editable python-pptx vector chart (zero NumPy, 100% crisp ticks & editable!)
    series = list(chart_spec.get("series") or [])
    categories = [str(c) for c in (chart_spec.get("categories") or [])]

    if ctype == "scatter" or (ctype == "line" and series and series[0].get("x_values")):
        cdata = XyChartData()
        for idx, ser in enumerate(series):
            s = cdata.add_series(str(ser.get("name") or f"Series {idx+1}"))
            xs = ser.get("x_values") or list(range(1, len(ser.get("values") or []) + 1))
            ys = ser.get("values") or []
            for xv, yv in zip(xs, ys):
                s.add_data_point(float(xv), float(yv))
        xl_type = XL_CHART_TYPE.XY_SCATTER_LINES
    else:
        cdata = CategoryChartData()
        cdata.categories = categories if categories else [str(i + 1) for i in range(len(series[0].get("values") or []))]
        for idx, ser in enumerate(series):
            cdata.add_series(str(ser.get("name") or f"Series {idx+1}"), [float(v) for v in (ser.get("values") or [])])
        xl_type = {
            "bar": XL_CHART_TYPE.BAR_CLUSTERED,
            "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "line": XL_CHART_TYPE.LINE_MARKERS,
        }.get(ctype, XL_CHART_TYPE.COLUMN_CLUSTERED)

    chart_shape = slide.shapes.add_chart(xl_type, Inches(l_in), Inches(t_in), Inches(w_in), Inches(h_in), cdata)
    chart = chart_shape.chart
    chart.has_legend = len(series) > 1 or bool(chart_spec.get("show_legend"))
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
        chart.legend.font.name = font_name
        chart.legend.font.size = Pt(10.0)

    if chart_spec.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(chart_spec["title"])
        for p in chart.chart_title.text_frame.paragraphs:
            p.font.name = font_name
            p.font.size = Pt(12.0)
            p.font.bold = True
            p.font.color.rgb = _rgb("#1E293B")
    else:
        chart.has_title = False

    # Style series with colorblind-safe Okabe-Ito colors + optional per-bar colors + explicit show_value data labels
    show_dl = bool(chart_spec.get("show_data_labels", ctype in ("bar", "column")))
    if show_dl and len(chart.plots) > 0:
        try:
            plot0 = chart.plots[0]
            plot0.has_data_labels = True
            plot0.data_labels.show_value = True
            plot0.data_labels.font.name = font_name
            plot0.data_labels.font.size = Pt(9.5)
            plot0.data_labels.font.bold = True
            plot0.data_labels.font.color.rgb = _rgb("#1E293B")
            if xl_type in (XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED):
                from pptx.enum.chart import XL_LABEL_POSITION  # type: ignore

                plot0.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        except Exception:
            pass

    for idx, s in enumerate(chart.series):
        col_hex = str(series[idx].get("color") or OKABE_ITO_PALETTE[idx % len(OKABE_ITO_PALETTE)])
        bar_colors = series[idx].get("bar_colors")
        if xl_type in (XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.COLUMN_CLUSTERED):
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = _rgb(col_hex)
            s.format.line.fill.background()
            if isinstance(bar_colors, list) and bar_colors:
                for p_idx, pt_obj in enumerate(s.points):
                    if p_idx < len(bar_colors) and bar_colors[p_idx]:
                        pt_obj.format.fill.solid()
                        pt_obj.format.fill.fore_color.rgb = _rgb(str(bar_colors[p_idx]))
                        pt_obj.format.line.fill.background()
        else:
            s.format.line.color.rgb = _rgb(col_hex)
            s.format.line.width = Pt(2.4)
            try:
                from pptx.enum.chart import XL_MARKER_STYLE  # type: ignore

                s.marker.style = XL_MARKER_STYLE.CIRCLE
                s.marker.size = 7
                s.marker.format.fill.solid()
                s.marker.format.fill.fore_color.rgb = _rgb(col_hex)
                s.marker.format.line.color.rgb = _rgb("#FFFFFF")
            except Exception:
                pass
        if show_dl:
            s.has_data_labels = True
            s.data_labels.show_value = True
            s.data_labels.font.name = font_name
            s.data_labels.font.size = Pt(9.5)
            s.data_labels.font.bold = True
            s.data_labels.font.color.rgb = _rgb("#1E293B")
            if xl_type in (XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED):
                try:
                    from pptx.enum.chart import XL_LABEL_POSITION  # type: ignore

                    s.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
                except Exception:
                    pass
            elif xl_type in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.XY_SCATTER_LINES):
                try:
                    from pptx.enum.chart import XL_LABEL_POSITION  # type: ignore

                    s.data_labels.position = XL_LABEL_POSITION.ABOVE if idx % 2 == 0 else XL_LABEL_POSITION.BELOW
                except Exception:
                    pass

    # Crisp numeric axes, ticks & subtle gridlines
    try:
        val_ax = chart.value_axis
        val_ax.has_major_gridlines = True
        val_ax.major_gridlines.format.line.color.rgb = _rgb("#E2E8F0")
        val_ax.tick_labels.font.name = font_name
        val_ax.tick_labels.font.size = Pt(9.5)
        val_ax.tick_labels.font.color.rgb = _rgb("#475569")
        if chart_spec.get("y_min") is not None:
            val_ax.minimum_scale = float(chart_spec["y_min"])
        if chart_spec.get("y_max") is not None:
            val_ax.maximum_scale = float(chart_spec["y_max"])
        if chart_spec.get("y_label"):
            val_ax.has_title = True
            val_ax.axis_title.text_frame.text = str(chart_spec["y_label"])
            val_ax.axis_title.text_frame.paragraphs[0].font.name = font_name
            val_ax.axis_title.text_frame.paragraphs[0].font.size = Pt(10.0)
            val_ax.axis_title.text_frame.paragraphs[0].font.color.rgb = _rgb("#334155")
    except Exception:
        pass
    try:
        cat_ax = chart.category_axis
        cat_ax.tick_labels.font.name = font_name
        cat_ax.tick_labels.font.size = Pt(9.5)
        cat_ax.tick_labels.font.color.rgb = _rgb("#334155")
        if chart_spec.get("x_label"):
            cat_ax.has_title = True
            cat_ax.axis_title.text_frame.text = str(chart_spec["x_label"])
            cat_ax.axis_title.text_frame.paragraphs[0].font.name = font_name
            cat_ax.axis_title.text_frame.paragraphs[0].font.size = Pt(10.0)
            cat_ax.axis_title.text_frame.paragraphs[0].font.color.rgb = _rgb("#334155")
    except Exception:
        pass

    return {"mode": "native_pptx_chart", "chart_type": str(xl_type)}


# ---------------------------------------------------------------------------
# 4. Speaker Notes & Format-Preserving Surgical Text Editing (Mode C)
# ---------------------------------------------------------------------------
def set_speaker_notes(
    slide: Any,
    spoken_script: Union[str, Sequence[str]],
    timing_cue: str = "",
    transition_cue: str = "",
    qa_cue: str = "",
    jargon_translations: Optional[Sequence[str]] = None,
) -> str:
    """Write structured non-redundant speaker notes into slide.notes_slide."""
    tps = [spoken_script] if isinstance(spoken_script, str) else [str(x) for x in spoken_script]
    notes_obj = {
        "opening_transition": transition_cue,
        "talking_points": [t.strip() for t in tps if t.strip()],
        "jargon_translations": list(jargon_translations or []),
        "timing_and_emphasis_cue": timing_cue,
        "conditions_and_qa": qa_cue or "Stay within verified source conditions if questioned.",
    }
    flat = flatten_speaker_notes(notes_obj)
    tf = slide.notes_slide.notes_text_frame
    tf.clear()
    tf.text = flat
    return flat


def surgical_update_slide_text(
    slide: Any,
    shape_name_or_idx: Union[str, int],
    new_text: Optional[str] = None,
    replacements: Optional[Sequence[Tuple[str, str]]] = None,
    recorder: Optional["TalkPlanRecorder"] = None,
    slide_index: Optional[int] = None,
    reason: str = "",
) -> Dict[str, Any]:
    """Surgically update a shape's text while preserving existing paragraph/run XML formatting."""
    target = None
    text_shapes = [sh for sh in slide.shapes if sh.has_text_frame]
    if isinstance(shape_name_or_idx, str):
        for sh in text_shapes:
            if sh.name == shape_name_or_idx:
                target = sh
                break
        if target is None and shape_name_or_idx.lower() == "title" and slide.shapes.title:
            target = slide.shapes.title
    elif isinstance(shape_name_or_idx, int):
        # Match shape_id first, then 0-based text_shapes index
        for sh in text_shapes:
            if getattr(sh, "shape_id", None) == shape_name_or_idx:
                target = sh
                break
        if target is None and 0 <= shape_name_or_idx < len(text_shapes):
            target = text_shapes[shape_name_or_idx]

    if target is None or not target.has_text_frame:
        raise KeyError(f"Text shape '{shape_name_or_idx}' not found on slide.")

    before_text = target.text_frame.text.strip()
    if replacements:
        for p in target.text_frame.paragraphs:
            matched_in_run = False
            for r in p.runs:
                for old, new in replacements:
                    if old in r.text:
                        r.text = r.text.replace(old, new)
                        matched_in_run = True
            if not matched_in_run:
                full_p = p.text
                mod = full_p
                for old, new in replacements:
                    if old in mod:
                        mod = mod.replace(old, new)
                if mod != full_p and p.runs:
                    p.runs[0].text = mod
                    for extra_r in p.runs[1:]:
                        extra_r.text = ""
    elif new_text is not None:
        lines = new_text.splitlines() or [""]
        paras = list(target.text_frame.paragraphs)
        # Preserve first run formatting on existing paragraphs
        for i, line in enumerate(lines):
            if i < len(paras):
                p = paras[i]
                if p.runs:
                    p.runs[0].text = line
                    for extra_r in p.runs[1:]:
                        extra_r.text = ""
                else:
                    p.text = line
            else:
                p = target.text_frame.add_paragraph()
                r = p.add_run()
                r.text = line
                if paras and paras[0].runs:
                    src_f = paras[0].runs[0].font
                    if src_f.name:
                        r.font.name = src_f.name
                    if src_f.size:
                        r.font.size = src_f.size
        # Clear any surplus trailing paragraphs
        for extra_p in paras[len(lines):]:
            for r in extra_p.runs:
                r.text = ""

    after_text = target.text_frame.text.strip()
    rec = {
        "op": "surgical_update_slide_text",
        "slide_index": slide_index,
        "shape": target.name,
        "before": before_text[:180],
        "after": after_text[:180],
        "reason": reason,
        "status": "applied",
    }
    if recorder is not None:
        recorder.change_records.append(rec)
    return rec


# ---------------------------------------------------------------------------
# 5. TalkPlanRecorder (Auto-Bridges Mode B/C -> run_pipeline.py --audit-existing)
# ---------------------------------------------------------------------------
class TalkPlanRecorder:
    """Collects talk goal, audience, per-slide provenance, triage, Q&A & change_records in Mode B/C."""

    def __init__(self, case_id: str, mode: str = "create", language: str = "en") -> None:
        self.case_id = case_id
        self.mode = mode
        self.language = language
        self.source_materials: List[Dict[str, Any]] = []
        self.goal_contract: Dict[str, Any] = {}
        self.audience_profile: Dict[str, Any] = {}
        self.time_budget: Dict[str, Any] = {}
        self.triage_log: List[Dict[str, Any]] = []
        self.slides: List[Dict[str, Any]] = []
        self.qa_preparation: List[Dict[str, Any]] = []
        self.change_records: List[Dict[str, Any]] = []
        self.uncertainty: List[str] = []

    def set_goal_and_audience(
        self,
        talk_type: str,
        primary_objective: str,
        audience_type: str,
        main_talk_minutes: float,
        qa_buffer_minutes: float = 0.0,
        max_main_slides: Optional[int] = None,
        prior_knowledge: str = "",
        key_concerns: Optional[Sequence[str]] = None,
        jargon_policy: str = "define_on_first_use",
        defined_acronyms: Optional[Dict[str, str]] = None,
        checkable_outcomes: Optional[Sequence[str]] = None,
    ) -> None:
        self.goal_contract = {
            "talk_type": talk_type,
            "primary_objective": primary_objective,
            "checkable_outcomes": list(checkable_outcomes or [primary_objective]),
            "claim_strength_ceiling": "direct_experimental",
        }
        self.audience_profile = {
            "audience_type": audience_type,
            "prior_knowledge": prior_knowledge or audience_type,
            "key_concerns": list(key_concerns or ["Scientific rigor", "Evidence grounding", "Scope limits"]),
            "jargon_policy": jargon_policy,
            "defined_acronyms": dict(defined_acronyms or {}),
        }
        self.time_budget = {
            "total_duration_minutes": round(float(main_talk_minutes) + float(qa_buffer_minutes), 1),
            "main_talk_minutes": float(main_talk_minutes),
            "qa_buffer_minutes": float(qa_buffer_minutes),
            "include_backup_in_pptx": True,
            "speaking_rate_wpm": 135,
            "speaking_rate_cpm": 205,
        }
        if max_main_slides is not None:
            self.time_budget["max_main_slides"] = int(max_main_slides)

    def add_source(self, path: str, role: str = "primary_paper", title: str = "") -> None:
        self.source_materials.append({"path": str(path), "role": role, "title": title or Path(path).name})

    def record_slide(
        self,
        slide_id: str,
        slide_role: str,
        narrative_beat: str,
        title: str,
        single_claim: str,
        evidence_strength: str,
        allocated_seconds: float,
        evidence: List[Dict[str, Any]],
        speaker_notes: Any,
        layout: str = "bullets",
        bullets: Optional[List[Any]] = None,
        kpis: Optional[List[Dict[str, Any]]] = None,
        takeaway: str = "",
    ) -> None:
        entry: Dict[str, Any] = {
            "slide_id": slide_id,
            "slide_role": slide_role,
            "narrative_beat": narrative_beat,
            "layout": layout,
            "title": title,
            "single_claim": single_claim,
            "evidence_strength": evidence_strength,
            "allocated_seconds": float(allocated_seconds),
            "speaker_notes": speaker_notes,
            "evidence": evidence,
        }
        if bullets:
            entry["bullets"] = bullets
        if kpis:
            entry["kpis"] = kpis
        if takeaway:
            entry["takeaway"] = takeaway
        self.slides.append(entry)

    def record_triage(
        self,
        item_id: str,
        source_unit: str,
        source_locator: str,
        decision: str,
        target_slide_id: Optional[str],
        rationale: str,
        unit_type: str = "other",
    ) -> None:
        self.triage_log.append(
            {
                "item_id": item_id,
                "source_unit": source_unit,
                "unit_type": unit_type,
                "source_locator": source_locator,
                "decision": decision,
                "target_slide_id": target_slide_id,
                "rationale": rationale,
            }
        )

    def record_qa(
        self,
        qa_id: str,
        category: str,
        question: str,
        linked_main_slides: Sequence[str],
        linked_backup_slide: Optional[str],
        source_evidence: str,
        verbal_answer: str,
        boundary_disclaimer: str,
        why_asked: str = "",
    ) -> None:
        self.qa_preparation.append(
            {
                "qa_id": qa_id,
                "category": category,
                "question": question,
                "why_asked": why_asked,
                "linked_main_slides": list(linked_main_slides),
                "linked_backup_slide": linked_backup_slide,
                "source_evidence": source_evidence,
                "verbal_answer": verbal_answer,
                "boundary_disclaimer": boundary_disclaimer,
            }
        )

    def record_change(self, op: str, slide_index: Optional[int], before: Any, after: Any, reason: str) -> None:
        self.change_records.append(
            {"op": op, "slide_index": slide_index, "before": before, "after": after, "reason": reason, "status": "applied"}
        )

    def to_talk_plan(self) -> Dict[str, Any]:
        return {
            "schema_version": "2.0",
            "case_id": self.case_id,
            "mode": self.mode,
            "language": self.language,
            "source_materials": self.source_materials,
            "goal_contract": self.goal_contract,
            "audience_profile": self.audience_profile,
            "time_budget": self.time_budget,
            "triage_log": self.triage_log,
            "slides": self.slides,
            "qa_preparation": self.qa_preparation,
            "uncertainty": self.uncertainty,
        }

    def export(self, work_dir: Union[str, Path], out_dir: Optional[Union[str, Path]] = None) -> Dict[str, str]:
        """Export talk_plan.json + canonical Mode B/C artifacts auto-loaded by run_pipeline.py --audit-existing."""
        wdir = Path(work_dir)
        wdir.mkdir(parents=True, exist_ok=True)
        plan = self.to_talk_plan()
        paths = {
            "talk_plan": str(save_json(wdir / "talk_plan.json", plan)),
            "page_evidence_map": str(save_json(wdir / "page_evidence_map.json", {"case_id": self.case_id, "slides": self.slides})),
            "content_triage": str(save_json(wdir / "content_triage.json", {"case_id": self.case_id, "triage_log": self.triage_log})),
            "qa_defense_pack": str(save_json(wdir / "qa_defense_pack.json", {"case_id": self.case_id, "qa_preparation": self.qa_preparation})),
            "change_records": str(save_json(wdir / "change_records.json", self.change_records)),
        }
        if out_dir is not None:
            odir = Path(out_dir)
            odir.mkdir(parents=True, exist_ok=True)
            save_json(odir / "page_evidence_map.json", {"case_id": self.case_id, "slides": self.slides})
            save_json(odir / "content_triage.json", {"case_id": self.case_id, "triage_log": self.triage_log})
            save_json(odir / "qa_defense_pack.json", {"case_id": self.case_id, "qa_preparation": self.qa_preparation})
        return paths
