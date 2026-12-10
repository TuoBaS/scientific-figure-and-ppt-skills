#!/usr/bin/env python3
"""Lean Composable Academic Slide Kit (Mode B/C Escape Hatch for academic-ppt-studio).

Provides executive-grade building blocks for exotic .potx/custom-master templates or
complex surgical revisions on existing .pptx decks, integrating directly with
`run_pipeline.py --audit-existing` via DeckProvenanceRecorder:
  - load_presentation_safe (seamless .pptx / .potx / .ppsx loading)
  - clear_sample_slides (master/theme/layout-preserving template reset)
  - add_kpi_strip, add_native_vector_chart (Okabe-Ito), add_takeaway_banner, add_source_footer
  - set_speaker_notes, surgical_update_slide_text (preserves run styling & dark-header titles)
  - DeckProvenanceRecorder -> auto-loaded by run_pipeline.py --audit-existing
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    OKABE_ITO_PALETTE,
    choose_fitted_font_size,
    contains_cjk,
    discover_system_fonts,
    hex_to_rgb,
    load_presentation_safe,
    resolve_font_family,
    rgb_to_hex,
    save_json,
    utc_now_iso,
)

EMU_PER_IN = 914400


def _in(val: float) -> int:
    return int(round(val * EMU_PER_IN))


def _rgb(hex_str: str) -> Any:
    from pptx.dml.color import RGBColor  # type: ignore

    r, g, b = hex_to_rgb(hex_str)
    return RGBColor(r, g, b)


def resolve_deck_fonts(
    title_pref: str = "Calibri",
    body_pref: str = "Calibri",
    is_cjk: bool = False,
) -> Tuple[str, str, str]:
    """Resolve installed Latin + conditional CJK fonts via fc-list."""
    installed = discover_system_fonts().get("families", [])
    t_font = resolve_font_family(title_pref, installed, needs_cjk=is_cjk)["resolved"]
    b_font = resolve_font_family(body_pref, installed, needs_cjk=is_cjk)["resolved"]
    ea_font = resolve_font_family(body_pref, installed, needs_cjk=True)["resolved"]
    return (t_font, b_font, ea_font)


def clear_sample_slides(prs: Any) -> int:
    """Delete sample slides from a loaded template while keeping slide masters/layouts/themes 100% C14N intact."""
    sld_id_lst = prs.slides._sldIdLst
    removed = 0
    for sld_id in list(sld_id_lst):
        r_id = sld_id.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        if r_id:
            try:
                prs.part.drop_rel(r_id)
            except Exception:
                pass
        sld_id_lst.remove(sld_id)
        removed += 1
    return removed


def set_run_typography(
    run: Any,
    font_name: str,
    size_pt: float,
    bold: bool = False,
    italic: bool = False,
    color_hex: Optional[str] = None,
    ea_font: Optional[str] = None,
) -> None:
    """Apply crisp Latin typography and attach <a:ea> ONLY when run text contains CJK characters."""
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Pt  # type: ignore

    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    if color_hex:
        run.font.color.rgb = _rgb(color_hex)
    if contains_cjk(run.text or ""):
        ea_target = ea_font or font_name
        try:
            rPr = run._r.get_or_add_rPr()
            ea_tag = "{http://schemas.openxmlformats.org/drawingml/2006/main}ea"
            ea_el = rPr.find(ea_tag)
            if ea_el is None:
                ea_el = OxmlElement("a:ea")
                rPr.append(ea_el)
            ea_el.set("typeface", ea_target)
        except Exception:
            pass


def _add_card(
    slide: Any,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    fill_hex: str = "#FFFFFF",
    border_hex: Optional[str] = "#CBD5E1",
    border_pt: float = 0.75,
    rounded: bool = True,
) -> Any:
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Pt  # type: ignore

    st = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(st, _in(left_in), _in(top_in), _in(width_in), _in(height_in))
    if rounded:
        try:
            shp.adjustments[0] = 0.04
        except Exception:
            pass
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(fill_hex)
    if border_hex:
        shp.line.color.rgb = _rgb(border_hex)
        shp.line.width = Pt(border_pt)
    else:
        shp.line.fill.background()
    return shp


def add_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    left_in: float = 0.55,
    top_in: float = 1.28,
    width_in: float = 12.23,
    height_in: float = 1.18,
    title_font: str = "Calibri",
    body_font: str = "Calibri",
    ea_font: Optional[str] = None,
    primary_hex: str = "#1B365D",
) -> List[int]:
    """Add 2-4 executive white KPI stat cards with Okabe-Ito top accent bars."""
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return []
    ids: List[int] = []
    gap = 0.22
    card_w = (width_in - gap * (len(items) - 1)) / len(items)
    accents = [primary_hex, OKABE_ITO_PALETTE[1], OKABE_ITO_PALETTE[2], OKABE_ITO_PALETTE[3]]
    for idx, kpi in enumerate(items):
        cx = left_in + idx * (card_w + gap)
        acc = accents[idx % len(accents)]
        card = _add_card(slide, cx, top_in, card_w, height_in, fill_hex="#FFFFFF", border_hex="#CBD5E1", border_pt=0.75, rounded=True)
        bar = _add_card(slide, cx, top_in, card_w, 0.06, fill_hex=acc, border_hex=None, rounded=False)
        tb = slide.shapes.add_textbox(_in(cx + 0.12), _in(top_in + 0.09), _in(card_w - 0.24), _in(height_in - 0.14))
        tf = tb.text_frame
        tf.clear()
        tf.word_wrap = True
        ids.extend([card.shape_id, bar.shape_id, tb.shape_id])

        val_txt = str(kpi.get("value") or "").strip()
        lbl_txt = str(kpi.get("label") or "").strip()
        delta_txt = str(kpi.get("delta") or kpi.get("sub") or "").strip()

        p1 = tf.paragraphs[0]
        p1.alignment = PP_ALIGN.LEFT
        p1.space_after = Pt(1.0)
        r1 = p1.add_run()
        r1.text = val_txt
        set_run_typography(r1, title_font, 20.5 if len(val_txt) <= 11 else 16.5, bold=True, color_hex=acc, ea_font=ea_font)
        if lbl_txt:
            p2 = tf.add_paragraph()
            p2.space_after = Pt(1.0)
            r2 = p2.add_run()
            r2.text = lbl_txt
            set_run_typography(r2, body_font, 11.5, bold=True, color_hex="#0F172A", ea_font=ea_font)
        if delta_txt:
            p3 = tf.add_paragraph()
            r3 = p3.add_run()
            r3.text = delta_txt
            set_run_typography(r3, body_font, 11.0, italic=True, color_hex="#475569", ea_font=ea_font)
    return ids


def add_native_vector_chart(
    slide: Any,
    chart_spec: Dict[str, Any],
    left_in: float = 0.55,
    top_in: float = 2.62,
    width_in: float = 6.80,
    height_in: float = 3.62,
    body_font: str = "Calibri",
    palette_colors: Optional[Sequence[str]] = None,
) -> Any:
    """Add an editable Okabe-Ito OOXML vector chart with bold bar-top values, crisp ticks, and subtle gridlines."""
    from pptx.chart.data import CategoryChartData  # type: ignore
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION  # type: ignore
    from pptx.util import Pt  # type: ignore

    _add_card(slide, left_in, top_in, width_in, height_in, fill_hex="#FFFFFF", border_hex="#CBD5E1", border_pt=0.75, rounded=True)
    categories = [str(c) for c in (chart_spec.get("categories") or [])]
    series_list = list(chart_spec.get("series") or [])
    if not categories or not series_list:
        return None

    type_map = {
        "column_clustered": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar_clustered": XL_CHART_TYPE.BAR_CLUSTERED,
        "line_markers": XL_CHART_TYPE.LINE_MARKERS,
        "line": XL_CHART_TYPE.LINE,
    }
    xl_type = type_map.get(str(chart_spec.get("chart_type", "column_clustered")).lower(), XL_CHART_TYPE.COLUMN_CLUSTERED)
    cd = CategoryChartData()
    cd.categories = categories
    for sr in series_list:
        cd.add_series(str(sr.get("name", "Series")), [float(v) for v in sr["values"]])

    ch_shape = slide.shapes.add_chart(xl_type, _in(left_in + 0.14), _in(top_in + 0.14), _in(width_in - 0.28), _in(height_in - 0.24), cd)
    chart = ch_shape.chart
    chart.has_legend = (len(series_list) > 1) if chart_spec.get("show_legend") is None else bool(chart_spec.get("show_legend"))
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.name = body_font
        chart.legend.font.size = Pt(10)

    if chart_spec.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(chart_spec["title"])
        for p in chart.chart_title.text_frame.paragraphs:
            for r in p.runs:
                r.font.name = body_font
                r.font.size = Pt(12)
                r.font.bold = True
                r.font.color.rgb = _rgb("#0F172A")
    else:
        chart.has_title = False

    colors = list(palette_colors or OKABE_ITO_PALETTE)
    for idx, sr in enumerate(chart.series):
        col = colors[idx % len(colors)]
        if xl_type in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE):
            sr.format.line.color.rgb = _rgb(col)
            sr.format.line.width = Pt(2.4)
        else:
            sr.format.fill.solid()
            sr.format.fill.fore_color.rgb = _rgb(col)
            if len(series_list) == 1 and len(categories) >= 2:
                hl_idx = next((i for i, c in enumerate(categories) if any(k in c.lower() for k in ("ours", "proposed", "this work", "本文"))), len(categories) - 1)
                try:
                    pt = sr.points[hl_idx]
                    pt.format.fill.solid()
                    pt.format.fill.fore_color.rgb = _rgb(colors[1 % len(colors)])
                except Exception:
                    pass

    try:
        va = chart.value_axis
        va.tick_labels.font.name = body_font
        va.tick_labels.font.size = Pt(9.5)
        va.tick_labels.font.color.rgb = _rgb("#334155")
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = _rgb("#E2E8F0")
        va.major_gridlines.format.line.width = Pt(0.6)
        va.format.line.color.rgb = _rgb("#CBD5E1")
        vals = [float(v) for sr in series_list for v in sr["values"]]
        if vals and min(vals) >= 0:
            vmax = max(vals)
            va.minimum_scale = 0.0
            if 80.0 <= vmax <= 100.0:
                va.maximum_scale = 112.0
            elif vmax > 0:
                raw_top = vmax * 1.18
                mag = 10 ** math.floor(math.log10(raw_top))
                step = mag / 2.0 if (raw_top / mag) <= 2.5 else mag
                va.maximum_scale = round(math.ceil(raw_top / step) * step, 6)
        if chart_spec.get("y_axis_label"):
            va.has_title = True
            va.axis_title.text_frame.text = str(chart_spec["y_axis_label"])
            for p in va.axis_title.text_frame.paragraphs:
                for r in p.runs:
                    r.font.name = body_font
                    r.font.size = Pt(10)
                    r.font.color.rgb = _rgb("#334155")
        ca = chart.category_axis
        ca.tick_labels.font.name = body_font
        ca.tick_labels.font.size = Pt(9.5)
        ca.tick_labels.font.color.rgb = _rgb("#1E293B")
        ca.format.line.color.rgb = _rgb("#CBD5E1")
    except Exception:
        pass

    try:
        plot = chart.plots[0]
        plot.has_data_labels = bool(chart_spec.get("show_data_labels", True))
        if plot.has_data_labels:
            dl = plot.data_labels
            dl.show_value = True
            dl.show_category_name = False
            dl.show_series_name = False
            dl.position = XL_LABEL_POSITION.ABOVE if xl_type in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE) else XL_LABEL_POSITION.OUTSIDE_END
            dl.font.name = body_font
            dl.font.size = Pt(9.5)
            dl.font.bold = True
            dl.font.color.rgb = _rgb("#0F172A")
    except Exception:
        pass
    return ch_shape


def add_takeaway_banner(
    slide: Any,
    text: str,
    left_in: float = 0.55,
    top_in: float = 6.38,
    width_in: float = 12.23,
    height_in: float = 0.56,
    body_font: str = "Calibri",
    ea_font: Optional[str] = None,
    primary_hex: str = "#1B365D",
) -> List[int]:
    """Add a soft-tinted executive takeaway banner with solid left stripe and vertically centered bold text."""
    from pptx.enum.text import MSO_ANCHOR  # type: ignore

    bg = _add_card(slide, left_in, top_in, width_in, height_in, fill_hex="#EFF6FF", border_hex="#DBEAFE", border_pt=0.6, rounded=False)
    stripe = _add_card(slide, left_in, top_in, 0.08, height_in, fill_hex=primary_hex, border_hex=None, rounded=False)
    tb = slide.shapes.add_textbox(_in(left_in + 0.18), _in(top_in + 0.04), _in(width_in - 0.30), _in(height_in - 0.08))
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    pt, _ = choose_fitted_font_size([text], (width_in - 0.35) * 72.0, (height_in - 0.08) * 72.0, preferred_pt=13.5, min_pt=11.0)
    r = tf.paragraphs[0].add_run()
    r.text = text
    set_run_typography(r, body_font, pt, bold=True, color_hex="#0F172A", ea_font=ea_font)
    return [bg.shape_id, stripe.shape_id, tb.shape_id]


def add_source_footer(
    slide: Any,
    text: str,
    slide_w_in: float = 13.333,
    slide_h_in: float = 7.5,
    body_font: str = "Calibri",
    ea_font: Optional[str] = None,
) -> int:
    """Add a subtle provenance footer along the bottom safe strip."""
    tb = slide.shapes.add_textbox(_in(0.55), _in(slide_h_in - 0.38), _in(slide_w_in - 1.85), _in(0.28))
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    r = tf.paragraphs[0].add_run()
    r.text = text
    set_run_typography(r, body_font, 9.5, color_hex="#475569", ea_font=ea_font)
    return tb.shape_id


def set_speaker_notes(slide: Any, notes: Any, is_zh: bool = False) -> None:
    """Write structured dict or plain string speaker notes onto a slide."""
    if isinstance(notes, dict):
        parts: List[str] = []
        tr = str(notes.get("opening_transition") or notes.get("transition") or "").strip()
        if tr:
            parts.append(f"[{'衔接过渡' if is_zh else 'Transition'}]\n{tr}")
        tps = [f"- {t}" for t in (notes.get("talking_points") or []) if str(t).strip()]
        if tps:
            parts.append(f"[{'讲解要点' if is_zh else 'Talking Points'}]\n" + "\n".join(tps))
        qas = [f"- {q}" for q in (notes.get("conditions_and_qa") or notes.get("qa_cues") or []) if str(q).strip()]
        if qas:
            parts.append(f"[{'条件边界与问答预案' if is_zh else 'Conditions & Q&A'}]\n" + "\n".join(qas))
        txt = "\n\n".join(parts).strip()
    else:
        txt = str(notes or "").strip()
    if txt:
        slide.notes_slide.notes_text_frame.text = txt


def surgical_update_slide_text(
    slide: Any,
    title: Optional[str] = None,
    bullets: Optional[Sequence[Any]] = None,
    replacements: Optional[Dict[str, str]] = None,
    shape_id: Optional[int] = None,
    body_font: str = "Calibri",
    ea_font: Optional[str] = None,
) -> List[str]:
    """Surgically update title/body/replacements in-place, preserving existing run colors (incl. white dark-header titles)."""
    from pptx.util import Pt  # type: ignore

    changes: List[str] = []
    if title is not None:
        t_shp = slide.shapes.title
        if t_shp is None:
            cands = [s for s in slide.shapes if s.has_text_frame and (s.top / EMU_PER_IN) < 1.8]
            t_shp = sorted(cands, key=lambda s: s.top)[0] if cands else None
        if t_shp is not None and t_shp.has_text_frame:
            orig_font, orig_pt, orig_bold, orig_col = body_font, 22.0, True, None
            for p in t_shp.text_frame.paragraphs:
                for r in p.runs:
                    if r.text.strip():
                        orig_font = r.font.name or orig_font
                        if r.font.size:
                            orig_pt = r.font.size / 12700.0
                        if r.font.bold is not None:
                            orig_bold = bool(r.font.bold)
                        try:
                            rgb_obj = getattr(r.font.color, "rgb", None)
                            if rgb_obj is not None:
                                orig_col = rgb_to_hex((rgb_obj[0], rgb_obj[1], rgb_obj[2]))
                        except Exception:
                            pass
                        break
                if orig_col:
                    break
            tf = t_shp.text_frame
            tf.clear()
            tf.word_wrap = True
            r0 = tf.paragraphs[0].add_run()
            r0.text = title
            set_run_typography(r0, orig_font, orig_pt, bold=orig_bold, color_hex=orig_col, ea_font=ea_font)
            changes.append("updated_title")

    if replacements:
        for shp in slide.shapes:
            if shape_id is not None and shp.shape_id != shape_id:
                continue
            if shp.has_text_frame:
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        for old_s, new_s in replacements.items():
                            if old_s in r.text:
                                r.text = r.text.replace(old_s, new_s)
                                changes.append(f"replaced:{old_s[:24]}")
            if shp.has_table:
                for row in shp.table.rows:
                    for cell in row.cells:
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                for old_s, new_s in replacements.items():
                                    if old_s in r.text:
                                        r.text = r.text.replace(old_s, new_s)
                                        changes.append(f"table_replaced:{old_s[:24]}")

    if bullets is not None:
        target = None
        if shape_id is not None:
            target = next((s for s in slide.shapes if s.shape_id == shape_id and s.has_text_frame), None)
        if target is None:
            t_id = slide.shapes.title.shape_id if slide.shapes.title else None
            cands = [s for s in slide.shapes if s.has_text_frame and s.shape_id != t_id and (s.top / EMU_PER_IN) >= 1.1]
            target = sorted(cands, key=lambda s: s.width * s.height, reverse=True)[0] if cands else None
        if target is not None:
            is_ph = False
            try:
                is_ph = bool(target.is_placeholder)
            except Exception:
                pass
            tf = target.text_frame
            tf.clear()
            tf.word_wrap = True
            bw = max(2.0, target.width / EMU_PER_IN)
            bh = max(1.2, target.height / EMU_PER_IN)
            lines = [f"{b.get('lead', '')}: {b.get('text', '')}".strip(": ") if isinstance(b, dict) else str(b) for b in bullets]
            pt, _ = choose_fitted_font_size(lines, bw * 72.0 - 12.0, bh * 72.0 - 12.0, preferred_pt=15.0, min_pt=12.0)
            for idx, b in enumerate(bullets):
                p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
                p.space_after = Pt(5.5)
                if not is_ph:
                    rd = p.add_run()
                    rd.text = "• "
                    set_run_typography(rd, body_font, pt, bold=True, color_hex="#1B365D", ea_font=ea_font)
                if isinstance(b, dict) and b.get("lead"):
                    rl = p.add_run()
                    rl.text = f"{b['lead']}: "
                    set_run_typography(rl, body_font, pt, bold=True, color_hex="#0F172A", ea_font=ea_font)
                    rt = p.add_run()
                    rt.text = str(b.get("text") or "")
                    set_run_typography(rt, body_font, pt, bold=False, color_hex="#0F172A", ea_font=ea_font)
                else:
                    rt = p.add_run()
                    rt.text = str(b.get("text") if isinstance(b, dict) else b)
                    set_run_typography(rt, body_font, pt, bold=False, color_hex="#0F172A", ea_font=ea_font)
            changes.append("updated_bullets")
    return changes


class DeckProvenanceRecorder:
    """Record slide evidence, chart bindings, and surgical edits so `run_pipeline.py --audit-existing` auto-loads them."""

    def __init__(
        self,
        work_dir: str | Path = "/app/work",
        mode: str = "create",
        source_pdf: Optional[str] = None,
        template_path: Optional[str] = None,
        starting_deck_path: Optional[str] = None,
    ) -> None:
        self.work_dir = Path(work_dir)
        self.mode = mode
        self.source_pdf = source_pdf
        self.template_path = template_path
        self.starting_deck_path = starting_deck_path
        self.slides: Dict[int, Dict[str, Any]] = {}
        self.charts_meta: List[Dict[str, Any]] = []
        self.change_records: List[Dict[str, Any]] = []
        self.intended_slide_ids: List[int] = []

    def record_slide(
        self,
        slide_number: int,
        title: str,
        narrative_role: str = "content",
        evidence: Optional[Sequence[Dict[str, Any]]] = None,
        slide_id: Optional[int] = None,
        claim: Optional[str] = None,
    ) -> None:
        self.slides[int(slide_number)] = {
            "slide_number": int(slide_number),
            "slide_id": slide_id,
            "narrative_role": narrative_role,
            "title": title,
            "claim": claim or title,
            "evidence_items": list(evidence or []),
        }
        if slide_id is not None and int(slide_id) not in self.intended_slide_ids:
            self.intended_slide_ids.append(int(slide_id))

    def record_chart(
        self,
        slide_number: int,
        title: str,
        data_source_ref: Optional[str] = None,
        data_source_id: Optional[str] = None,
        verified_binding: bool = True,
    ) -> None:
        self.charts_meta.append(
            {
                "slide": int(slide_number),
                "title": title,
                "data_source_ref": data_source_ref,
                "data_source_id": data_source_id,
                "verified_binding": bool(verified_binding),
                "has_data": True,
            }
        )

    def record_edit(
        self,
        slide_number: int,
        op: str,
        detail: str,
        slide_id: Optional[int] = None,
        before: Any = None,
        after: Any = None,
        round_num: int = 1,
    ) -> None:
        self.change_records.append(
            {
                "round": round_num,
                "op_index": len(self.change_records) + 1,
                "op": op,
                "slide_number": int(slide_number),
                "target": f"slide_id={slide_id}" if slide_id is not None else f"slide={slide_number}",
                "reason": detail,
                "before": before,
                "after": after,
                "status": "applied",
            }
        )
        if slide_id is not None and int(slide_id) not in self.intended_slide_ids:
            self.intended_slide_ids.append(int(slide_id))

    def save(self, prs: Optional[Any] = None, out_path: Optional[str | Path] = None) -> Path:
        if prs is not None:
            for idx, sl in enumerate(prs.slides, start=1):
                if idx in self.slides and self.slides[idx].get("slide_id") is None:
                    self.slides[idx]["slide_id"] = sl.slide_id
                if self.mode == "create" and sl.slide_id not in self.intended_slide_ids:
                    self.intended_slide_ids.append(sl.slide_id)
        payload = {
            "generated_at": utc_now_iso(),
            "mode": self.mode,
            "source_pdf": self.source_pdf,
            "template_path": self.template_path,
            "starting_deck_path": self.starting_deck_path,
            "slides": [self.slides[k] for k in sorted(self.slides.keys())],
            "charts_meta": self.charts_meta,
            "intended_modified_slide_ids": sorted(set(self.intended_slide_ids)),
            "change_records": self.change_records,
        }
        target = Path(out_path) if out_path else (self.work_dir / "deck_kit_provenance.json")
        return save_json(target, payload)


__all__ = [
    "OKABE_ITO_PALETTE",
    "DeckProvenanceRecorder",
    "add_kpi_strip",
    "add_native_vector_chart",
    "add_source_footer",
    "add_takeaway_banner",
    "clear_sample_slides",
    "load_presentation_safe",
    "resolve_deck_fonts",
    "set_run_typography",
    "set_speaker_notes",
    "surgical_update_slide_text",
]
