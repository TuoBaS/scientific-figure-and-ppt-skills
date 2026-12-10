#!/usr/bin/env python3
"""Lean Reusable OOXML Adapter Kit for Exotic .potx / Multi-Master Templates (Mode B).

Provides high-craft, zero-NumPy building blocks that preserve Slide Master & Theme XML
bit-for-bit (C14N SHA-256 identical) while adding publication-grade academic visuals:
  - load_presentation_safe(path): opens .pptx / .potx / .ppsx cleanly
  - clear_demo_slides(prs): strips template example slides without touching masters/themes
  - clean_empty_placeholders(slide): removes unused empty placeholders ("Click to add text")
  - add_kpi_strip(slide, kpis, box_in, ...): theme-harmonized 2-4 KPI callout cards
  - add_native_vector_chart(slide, chart_spec, box_in, ...): Okabe-Ito editable OOXML chart
  - add_takeaway_banner(slide, text, box_in, ...): left-stripe WCAG-checked takeaway strip
  - AdapterProvenanceRecorder: records evidence_map.json, migration_map.json, change_records
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    EMU_PER_IN,
    OKABE_ITO_PALETTE,
    blend_rgb,
    choose_accessible_text_color,
    contrast_ratio,
    extract_theme_from_master,
    is_dark_color,
    load_presentation_safe,
    parse_hex_color,
    save_json,
    save_text,
    set_run_fonts,
)


def clear_demo_slides(prs: Any) -> int:
    """Remove pre-populated template demo slides while keeping all masters, layouts, and themes intact."""
    sldIdLst = prs.slides._sldIdLst
    removed = 0
    for sldId in list(sldIdLst):
        prs.part.drop_rel(sldId.rId)
        sldIdLst.remove(sldId)
        removed += 1
    return removed


def clean_empty_placeholders(slide: Any) -> int:
    """Remove unused empty placeholders so 'Click to add text' never survives in exports."""
    removed = 0
    for ph in list(slide.placeholders):
        try:
            ptype = ph.placeholder_format.type.name
        except Exception:
            ptype = ""
        if ptype in ("FOOTER", "SLIDE_NUMBER", "DATE"):
            continue
        has_txt = bool(getattr(ph, "has_text_frame", False) and ph.text_frame.text.strip())
        has_media = bool(getattr(ph, "has_table", False) or getattr(ph, "has_chart", False))
        if not has_txt and not has_media:
            el = ph._element
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)
                removed += 1
    return removed


def _derive_palette_from_slide(slide: Any, theme_colors: Optional[Dict[str, str]] = None) -> Dict[str, Tuple[int, int, int]]:
    tc = dict(theme_colors or {})
    if not tc:
        try:
            tc = extract_theme_from_master(slide.slide_layout.slide_master).get("colors", {})
        except Exception:
            tc = {}
    canvas = parse_hex_color(tc.get("lt1"), (255, 255, 255))
    dark = is_dark_color(canvas)
    primary = parse_hex_color(tc.get("dk2") or tc.get("accent1"), (22, 50, 92))
    accent1 = parse_hex_color(tc.get("accent1"), (0, 114, 178))
    accent2 = parse_hex_color(tc.get("accent2"), (0, 158, 115))
    accent3 = parse_hex_color(tc.get("accent3"), (230, 159, 0))
    body = choose_accessible_text_color(canvas, preferred_dark=parse_hex_color(tc.get("dk1"), (24, 34, 48)), preferred_light=(248, 250, 252), min_ratio=4.5)
    muted = blend_rgb(body, canvas, 0.68)
    card_bg = blend_rgb(primary if not dark else (255, 255, 255), canvas, 0.08 if not dark else 0.12)
    card_border = blend_rgb(primary if not dark else (255, 255, 255), canvas, 0.28)
    return {
        "canvas": canvas,
        "primary": primary,
        "accent1": accent1,
        "accent2": accent2,
        "accent3": accent3,
        "body": body,
        "muted": muted,
        "card_bg": card_bg,
        "card_border": card_border,
        "positive": (15, 118, 72) if not dark else (134, 239, 172),
    }


def add_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    box_in: Tuple[float, float, float, float],
    theme_colors: Optional[Dict[str, str]] = None,
    latin_font: str = "Calibri",
    ea_font: Optional[str] = "Microsoft YaHei",
) -> int:
    """Add 1-4 template-themed KPI callout cards with sleek top accent bars."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return 0
    pal = _derive_palette_from_slide(slide, theme_colors)
    accents = [pal["primary"], pal["accent1"], pal["accent2"], pal["accent3"]]
    bx, by, bw, bh = box_in
    gap = 0.20
    cw = (bw - gap * (len(items) - 1)) / len(items)

    for idx, kpi in enumerate(items):
        cx = bx + idx * (cw + gap)
        acc = accents[idx % len(accents)]
        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(by), Inches(cw), Inches(bh))
        try:
            card.adjustments[0] = 0.06
        except Exception:
            pass
        card.fill.solid()
        card.fill.fore_color.rgb = RGBColor(*pal["card_bg"])
        card.line.color.rgb = RGBColor(*pal["card_border"])
        card.line.width = Pt(1.0)

        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(cx + 0.06), Inches(by + 0.02), Inches(max(0.4, cw - 0.12)), Inches(0.06))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(*acc)
        bar.line.fill.background()

        tf = card.text_frame
        tf.clear()
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = int(0.14 * EMU_PER_IN)
        tf.margin_right = int(0.12 * EMU_PER_IN)
        tf.margin_top = int(0.12 * EMU_PER_IN)

        val_txt = str(kpi.get("value", "")).strip()
        lbl_txt = str(kpi.get("label", "")).strip()
        delta_txt = str(kpi.get("delta", "")).strip()
        val_rgb = acc if contrast_ratio(acc, pal["card_bg"]) >= 3.5 else pal["body"]

        p0 = tf.paragraphs[0]
        p0.alignment = PP_ALIGN.LEFT
        r0 = p0.add_run()
        r0.text = val_txt or lbl_txt
        r0.font.size = Pt(21 if len(val_txt) <= 10 else 17.5)
        r0.font.bold = True
        r0.font.color.rgb = RGBColor(*val_rgb)
        set_run_fonts(r0, latin_font, ea_font, conditional_ea=True)

        if lbl_txt and val_txt:
            p1 = tf.add_paragraph()
            p1.alignment = PP_ALIGN.LEFT
            r1 = p1.add_run()
            r1.text = lbl_txt
            r1.font.size = Pt(11)
            r1.font.color.rgb = RGBColor(*pal["muted"])
            set_run_fonts(r1, latin_font, ea_font, conditional_ea=True)

        if delta_txt:
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.LEFT
            r2 = p2.add_run()
            r2.text = delta_txt
            d_rgb = pal["positive"] if delta_txt.startswith(("+", "↑")) else pal["accent1"]
            if contrast_ratio(d_rgb, pal["card_bg"]) < 3.5:
                d_rgb = pal["body"]
            r2.font.size = Pt(10.5)
            r2.font.bold = True
            r2.font.color.rgb = RGBColor(*d_rgb)
            set_run_fonts(r2, latin_font, ea_font, conditional_ea=True)
    return len(items)


def add_native_vector_chart(
    slide: Any,
    chart_spec: Dict[str, Any],
    box_in: Tuple[float, float, float, float],
    theme_colors: Optional[Dict[str, str]] = None,
    latin_font: str = "Calibri",
) -> Any:
    """Add an editable native OOXML Okabe-Ito vector chart with bold bar-top values and crisp ticks."""
    from pptx.chart.data import CategoryChartData  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    pal = _derive_palette_from_slide(slide, theme_colors)
    canvas_dark = is_dark_color(pal["canvas"])
    cats = [str(c) for c in (chart_spec.get("categories") or [])]
    series_list = chart_spec.get("series") or []
    ct_raw = str(chart_spec.get("chart_type", "COLUMN")).upper()
    is_bar = "BAR" in ct_raw and "COLUMN" not in ct_raw
    is_line = "LINE" in ct_raw
    is_pie = "PIE" in ct_raw
    xl_type = (
        XL_CHART_TYPE.BAR_CLUSTERED if is_bar
        else XL_CHART_TYPE.LINE_MARKERS if is_line
        else XL_CHART_TYPE.PIE if is_pie
        else XL_CHART_TYPE.COLUMN_CLUSTERED
    )

    data = CategoryChartData()
    data.categories = cats
    all_vals: List[float] = []
    for s in series_list:
        vals = [float(v) for v in (s.get("values") or [])[: len(cats)]]
        all_vals.extend(vals)
        data.add_series(str(s.get("name") or "Series"), vals)

    bx, by, bw, bh = box_in
    gf = slide.shapes.add_chart(xl_type, Inches(bx), Inches(by), Inches(bw), Inches(bh), data)
    chart = gf.chart

    if chart_spec.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(chart_spec["title"])
        for p in chart.chart_title.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(13.5)
                r.font.bold = True
                r.font.color.rgb = RGBColor(*pal["body"])
                set_run_fonts(r, latin_font, conditional_ea=True)
    else:
        chart.has_title = False

    plot0 = chart.plots[0]
    for idx, s in enumerate(plot0.series):
        col = OKABE_ITO_PALETTE[idx % len(OKABE_ITO_PALETTE)]
        if is_line:
            s.format.line.color.rgb = RGBColor(*col)
            s.format.line.width = Pt(2.25)
        else:
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = RGBColor(*col)
            s.format.line.fill.background()

    if chart_spec.get("show_data_labels", True):
        plot0.has_data_labels = True
        dl = plot0.data_labels
        dl.show_value = True
        dl.font.bold = True
        dl.font.size = Pt(10.5)
        dl.font.color.rgb = RGBColor(*pal["body"])
        if chart_spec.get("value_format"):
            dl.number_format = str(chart_spec["value_format"])
        if is_line:
            dl.position = XL_LABEL_POSITION.ABOVE
        elif not is_pie:
            dl.position = XL_LABEL_POSITION.OUTSIDE_END

    if not is_pie:
        va = chart.value_axis
        va.visible = True
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = RGBColor(*(58, 74, 96) if canvas_dark else (214, 222, 234))
        va.major_gridlines.format.line.width = Pt(0.75)
        va.tick_labels.font.size = Pt(10.5)
        va.tick_labels.font.color.rgb = RGBColor(*pal["muted"])
        if all_vals and min(all_vals) >= 0.0 and not is_line:
            va.minimum_scale = 0.0
        if all_vals and max(all_vals) > 0.0:
            va.maximum_scale = round(max(all_vals) * 1.18, 2)
        if chart_spec.get("y_label"):
            va.has_title = True
            va.axis_title.text_frame.text = str(chart_spec["y_label"])
            for p in va.axis_title.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(10.5)
                    r.font.bold = True
                    r.font.color.rgb = RGBColor(*pal["muted"])
        ca = chart.category_axis
        ca.has_major_gridlines = False
        ca.tick_labels.font.size = Pt(11)
        ca.tick_labels.font.color.rgb = RGBColor(*pal["body"])

    if len(series_list) >= 2:
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(11)
    else:
        chart.has_legend = False
    return gf


def add_takeaway_banner(
    slide: Any,
    text: str,
    box_in: Tuple[float, float, float, float],
    theme_colors: Optional[Dict[str, str]] = None,
    latin_font: str = "Calibri",
    ea_font: Optional[str] = "Microsoft YaHei",
) -> Any:
    """Add a left-accented WCAG-checked bottom takeaway strip matching the template palette."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    pal = _derive_palette_from_slide(slide, theme_colors)
    bx, by, bw, bh = box_in
    strip = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(bx), Inches(by), Inches(bw), Inches(bh))
    try:
        strip.adjustments[0] = 0.08
    except Exception:
        pass
    strip.fill.solid()
    strip.fill.fore_color.rgb = RGBColor(*pal["card_bg"])
    strip.line.color.rgb = RGBColor(*pal["card_border"])
    strip.line.width = Pt(1.0)

    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(bx + 0.02), Inches(by + 0.06), Inches(0.07), Inches(max(0.24, bh - 0.12)))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = RGBColor(*pal["accent1"])
    stripe.line.fill.background()

    tf = strip.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = int(0.20 * EMU_PER_IN)
    tf.margin_right = int(0.14 * EMU_PER_IN)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    r = p.add_run()
    r.text = str(text).strip()
    r.font.size = Pt(13)
    r.font.bold = True
    r.font.color.rgb = RGBColor(*choose_accessible_text_color(pal["card_bg"], preferred_dark=pal["body"], preferred_light=(255, 255, 255)))
    set_run_fonts(r, latin_font, ea_font, conditional_ea=True)
    return strip


class AdapterProvenanceRecorder:
    """Record slide-level evidence, migration mapping, and change logs for Mode B scripts."""

    def __init__(self, template_path: str, source_deck_path: Optional[str] = None, source_pdf: Optional[str] = None) -> None:
        self.template_path = str(template_path)
        self.source_deck_path = str(source_deck_path) if source_deck_path else None
        self.source_pdf = str(source_pdf) if source_pdf else None
        self.slides: List[Dict[str, Any]] = []
        self.change_records: List[Dict[str, Any]] = []

    def record_slide(
        self,
        slide_number: int,
        title: str,
        target_layout_name: str,
        evidence_items: Optional[List[Dict[str, Any]]] = None,
        source_slide_number: Optional[int] = None,
        action_detail: str = "Adapted slide onto target template layout via adapter_kit.",
    ) -> None:
        self.slides.append(
            {
                "slide_number": int(slide_number),
                "source_slide_number": source_slide_number,
                "title": str(title),
                "archetype": "adapter_kit",
                "target_layout_name": str(target_layout_name),
                "evidence_items": evidence_items or [],
            }
        )
        self.change_records.append(
            {
                "slide": int(slide_number),
                "action": "adapter_kit_slide_built",
                "target_layout": str(target_layout_name),
                "detail": action_detail,
            }
        )

    def write_all(self, out_dir: str | Path, work_dir: str | Path, pptx_path: str | Path) -> Dict[str, str]:
        od, wd = Path(out_dir), Path(work_dir)
        ev_json = od / "evidence_map.json"
        ev_md = od / "evidence_map.md"
        mig_json = od / "migration_map.json"
        manifest_json = wd / "adaptation_manifest.json"
        mode = "migrate" if self.source_deck_path else "build"

        save_json(
            ev_json,
            {
                "schema_version": "1.0",
                "mode": mode,
                "template_path": self.template_path,
                "source_deck_path": self.source_deck_path,
                "source_pdf": self.source_pdf,
                "slides": self.slides,
            },
        )
        md_lines = ["# Page-Level Evidence Map", "", "| Slide | Title | Layout | Evidence |", "|---:|---|---|---|"]
        for s in self.slides:
            ev_s = "; ".join(it.get("label", "ref") for it in s["evidence_items"]) or "(cover)"
            md_lines.append(f"| {s['slide_number']} | {s['title'].replace('|', '/')} | {s['target_layout_name']} | {ev_s.replace('|', '/')} |")
        save_text(ev_md, "\n".join(md_lines) + "\n")
        save_json(
            mig_json,
            {
                "schema_version": "1.0",
                "mode": "adapter_kit",
                "template_path": self.template_path,
                "source_deck_path": self.source_deck_path,
                "slides": self.slides,
            },
        )
        save_json(
            manifest_json,
            {
                "schema_version": "1.0",
                "mode": "adapter_kit",
                "output_pptx": str(pptx_path),
                "template_path": self.template_path,
                "source_deck_path": self.source_deck_path,
                "source_pdf": self.source_pdf,
                "slide_count": len(self.slides),
                "migration_map_json": str(mig_json),
                "evidence_map_json": str(ev_json),
                "evidence_map_md": str(ev_md),
                "warnings": [],
                "change_records": self.change_records,
            },
        )
        return {
            "evidence_map_json": str(ev_json),
            "evidence_map_md": str(ev_md),
            "migration_map_json": str(mig_json),
            "adaptation_manifest_json": str(manifest_json),
        }
