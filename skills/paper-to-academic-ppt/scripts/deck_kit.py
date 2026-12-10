#!/usr/bin/env python3
"""Lean Python helper kit for Mode B/C direct python-pptx authoring & surgical edits.

Exports:
  - load_presentation_safe(path): opens .pptx/.potx/.pptm/.potm seamlessly
  - add_kpi_strip(slide, kpis, ...): crisp executive KPI stat cards
  - add_native_vector_chart(slide, chart_spec, ...): Okabe-Ito vector chart with bold bar-top labels
  - add_takeaway_banner(slide, text, ...): left-accented synthesis banner
  - set_speaker_notes(slide, notes_spec): structured non-redundant speaker notes
  - surgical_update_slide_text(slide, slide_number, ...): XML-safe in-place text edits preserving styles
  - DeckProvenanceRecorder: tracks change_records & evidence_map for seamless --audit-existing handoff
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    choose_fitted_font_size,
    contains_cjk,
    hex_to_rgb,
    load_presentation_safe,
    save_json,
    save_text,
)

EMU_PER_IN = 914400
OKABE_ITO_PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
DEFAULT_PALETTE = {
    "bg": "#FFFFFF",
    "text": "#1E293B",
    "muted": "#475569",
    "primary": "#1B365D",
    "accent": "#0F766E",
    "accent_soft": "#EFF6FF",
    "card_bg": "#F8FAFC",
    "border": "#CBD5E1",
}


def _in(val: float) -> int:
    return int(round(val * EMU_PER_IN))


def _rgb(color_hex: str) -> Any:
    from pptx.dml.color import RGBColor  # type: ignore

    r, g, b = hex_to_rgb(color_hex)
    return RGBColor(r, g, b)


def _set_run_font_cond(
    run: Any,
    font_name: str,
    size_pt: float,
    bold: bool = False,
    italic: bool = False,
    color_hex: Optional[str] = None,
    ea_font: Optional[str] = None,
) -> None:
    """Set run font and conditionally attach <a:ea> ONLY when text contains CJK glyphs."""
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Pt  # type: ignore

    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    if color_hex:
        run.font.color.rgb = _rgb(color_hex)
    if contains_cjk(run.text or ""):
        try:
            rPr = run._r.get_or_add_rPr()
            ea_tag = "{http://schemas.openxmlformats.org/drawingml/2006/main}ea"
            ea_el = rPr.find(ea_tag)
            if ea_el is None:
                ea_el = OxmlElement("a:ea")
                rPr.append(ea_el)
            ea_el.set("typeface", ea_font or font_name)
        except Exception:
            pass


def add_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    left_in: float = 0.6,
    top_in: float = 1.25,
    width_in: float = 12.13,
    height_in: float = 1.04,
    font_name: str = "Liberation Sans",
    palette: Optional[Dict[str, str]] = None,
) -> List[Any]:
    """Render 2-4 crisp horizontal KPI callout cards with accent top border."""
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    pal = {**DEFAULT_PALETTE, **(palette or {})}
    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return []
    gap = 0.22
    card_w = (width_in - gap * (len(items) - 1)) / len(items)
    created: List[Any] = []
    for idx, kpi in enumerate(items):
        cx = left_in + idx * (card_w + gap)
        acc = pal["primary"] if idx % 2 == 0 else pal["accent"]
        card = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(cx), _in(top_in), _in(card_w), _in(height_in))
        card.shadow.inherit = False
        card.fill.solid()
        card.fill.fore_color.rgb = _rgb(pal["card_bg"])
        card.line.color.rgb = _rgb(pal["border"])

        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(cx), _in(top_in), _in(card_w), _in(0.06))
        bar.shadow.inherit = False
        bar.fill.solid()
        bar.fill.fore_color.rgb = _rgb(acc)
        bar.line.fill.background()

        tb = slide.shapes.add_textbox(_in(cx + 0.10), _in(top_in + 0.08), _in(card_w - 0.20), _in(height_in - 0.12))
        tf = tb.text_frame
        tf.clear()
        tf.word_wrap = True
        val_txt = str(kpi.get("value") or "").strip()
        lbl_txt = str(kpi.get("label") or "").strip()
        delta_txt = str(kpi.get("delta") or kpi.get("sub") or "").strip()

        p1 = tf.paragraphs[0]
        p1.alignment = PP_ALIGN.LEFT
        p1.space_after = Pt(1)
        r1 = p1.add_run()
        r1.text = val_txt
        _set_run_font_cond(r1, font_name, 20.5 if len(val_txt) <= 10 else 17.0, bold=True, color_hex=acc)
        if lbl_txt:
            p2 = tf.add_paragraph()
            p2.space_after = Pt(1)
            r2 = p2.add_run()
            r2.text = lbl_txt
            _set_run_font_cond(r2, font_name, 11.0, bold=True, color_hex=pal["text"])
        if delta_txt:
            p3 = tf.add_paragraph()
            r3 = p3.add_run()
            r3.text = delta_txt
            _set_run_font_cond(r3, font_name, 9.8, italic=True, color_hex=pal["muted"])
        created.extend([card, bar, tb])
    return created


def add_native_vector_chart(
    slide: Any,
    chart_spec: Dict[str, Any],
    left_in: float = 0.6,
    top_in: float = 1.4,
    width_in: float = 7.2,
    height_in: float = 4.6,
    font_name: str = "Liberation Sans",
    palette: Optional[Dict[str, str]] = None,
) -> Any:
    """Insert an editable Okabe-Ito OOXML bar/column/line chart with bold data labels & clean gridlines."""
    from pptx.chart.data import CategoryChartData  # type: ignore
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION  # type: ignore
    from pptx.util import Pt  # type: ignore

    pal = {**DEFAULT_PALETTE, **(palette or {})}
    categories = [str(c) for c in (chart_spec.get("categories") or [])]
    series_list = chart_spec.get("series") or []
    if not categories or not series_list:
        return None

    kind = str(chart_spec.get("chart_type") or "column").lower()
    ctype_map = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE_MARKERS,
    }
    ctype = ctype_map.get(kind, XL_CHART_TYPE.COLUMN_CLUSTERED)

    cdata = CategoryChartData()
    cdata.categories = categories
    for ser in series_list:
        vals = [float(v) for v in (ser.get("values") or [])]
        if vals:
            cdata.add_series(str(ser.get("name") or "Series"), vals)

    chart_shape = slide.shapes.add_chart(ctype, _in(left_in), _in(top_in), _in(width_in), _in(height_in), cdata)
    chart = chart_shape.chart
    chart.has_legend = len(series_list) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.name = font_name
        chart.legend.font.size = Pt(10.5)

    if chart_spec.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(chart_spec["title"])
        for p in chart.chart_title.text_frame.paragraphs:
            for r in p.runs:
                _set_run_font_cond(r, font_name, 12.5, bold=True, color_hex=pal["text"])

    try:
        va = chart.value_axis
        va.has_major_gridlines = True
        va.has_minor_gridlines = False
        va.major_gridlines.format.line.color.rgb = _rgb("#E2E8F0")
        va.major_gridlines.format.line.width = Pt(0.75)
        va.tick_labels.font.name = font_name
        va.tick_labels.font.size = Pt(10.0)
        va.tick_labels.font.color.rgb = _rgb("#475569")
        if chart_spec.get("y_min") is not None:
            va.minimum_scale = float(chart_spec["y_min"])
        if chart_spec.get("y_max") is not None:
            va.maximum_scale = float(chart_spec["y_max"])
    except Exception:
        pass

    try:
        ca = chart.category_axis
        ca.has_major_gridlines = False
        ca.tick_labels.font.name = font_name
        ca.tick_labels.font.size = Pt(10.5)
        ca.tick_labels.font.color.rgb = _rgb("#1E293B")
    except Exception:
        pass

    for idx, ser in enumerate(chart.series):
        col_hex = OKABE_ITO_PALETTE[idx % len(OKABE_ITO_PALETTE)]
        try:
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = _rgb(col_hex)
        except Exception:
            pass
        try:
            ser.format.line.color.rgb = _rgb(col_hex)
            if kind == "line":
                ser.format.line.width = Pt(2.25)
        except Exception:
            pass
        try:
            ser.has_data_labels = True
            dl = ser.data_labels
            dl.show_value = True
            dl.position = XL_LABEL_POSITION.ABOVE if kind == "line" else XL_LABEL_POSITION.OUTSIDE_END
            dl.font.name = font_name
            dl.font.size = Pt(10.5)
            dl.font.bold = True
            dl.font.color.rgb = _rgb("#1E293B")
        except Exception:
            pass
    return chart_shape


def add_takeaway_banner(
    slide: Any,
    text: str,
    left_in: float = 0.6,
    top_in: float = 6.22,
    width_in: float = 12.13,
    height_in: float = 0.60,
    font_name: str = "Liberation Sans",
    palette: Optional[Dict[str, str]] = None,
) -> List[Any]:
    """Add a clean left-accented synthesis takeaway banner."""
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore

    pal = {**DEFAULT_PALETTE, **(palette or {})}
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(left_in), _in(top_in), _in(width_in), _in(height_in))
    bar.shadow.inherit = False
    bar.fill.solid()
    bar.fill.fore_color.rgb = _rgb(pal["accent_soft"])
    bar.line.color.rgb = _rgb(pal["border"])

    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(left_in), _in(top_in), _in(0.08), _in(height_in))
    stripe.shadow.inherit = False
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = _rgb(pal["primary"])
    stripe.line.fill.background()

    tb = slide.shapes.add_textbox(_in(left_in + 0.18), _in(top_in + 0.08), _in(width_in - 0.28), _in(height_in - 0.12))
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    r = tf.paragraphs[0].add_run()
    r.text = text.strip()
    _set_run_font_cond(r, font_name, 13.0, bold=True, color_hex=pal["text"])
    return [bar, stripe, tb]


def set_speaker_notes(slide: Any, notes_spec: Any) -> str:
    """Write structured dict or string speaker notes to a slide's notes_slide."""
    if isinstance(notes_spec, dict):
        parts: List[str] = []
        if notes_spec.get("opening_transition"):
            parts.append(f"[Transition] {notes_spec['opening_transition']}")
        tps = notes_spec.get("talking_points") or []
        if isinstance(tps, str):
            tps = [tps]
        if tps:
            parts.append("[Talking Points]\n" + "\n".join(f"- {t}" for t in tps if str(t).strip()))
        if notes_spec.get("conditions_and_qa"):
            parts.append(f"[Conditions & Q&A] {notes_spec['conditions_and_qa']}")
        text = "\n\n".join(parts).strip()
    else:
        text = str(notes_spec or "").strip()
    if text:
        tf = slide.notes_slide.notes_text_frame
        tf.clear()
        tf.text = text
    return text


def surgical_update_slide_text(
    slide: Any,
    slide_number: int,
    replace_pairs: Sequence[Tuple[str, str]] = (),
    new_title: Optional[str] = None,
    recorder: Optional["DeckProvenanceRecorder"] = None,
    reason: str = "",
) -> int:
    """Surgically update text in-place preserving existing XML run styles and untouched shapes."""
    updated = 0
    if new_title is not None and slide.shapes.title is not None:
        from pptx.util import Pt  # type: ignore

        title_shape = slide.shapes.title
        tf = title_shape.text_frame
        tf.word_wrap = True
        before = tf.text.strip()
        target_run = None
        if tf.paragraphs and tf.paragraphs[0].runs:
            target_run = tf.paragraphs[0].runs[0]
            target_run.text = new_title
            for extra in tf.paragraphs[0].runs[1:]:
                extra.text = ""
        else:
            tf.text = new_title
            if tf.paragraphs and tf.paragraphs[0].runs:
                target_run = tf.paragraphs[0].runs[0]
        if target_run is not None and title_shape.width and title_shape.height:
            box_w_pt = max(120.0, (float(title_shape.width) / EMU_PER_IN) * 72.0 - 12.0)
            box_h_pt = max(28.0, (float(title_shape.height) / EMU_PER_IN) * 72.0 - 6.0)
            cur_pt = target_run.font.size.pt if target_run.font.size is not None else None
            # Layout-inherited default titles are often 36-44pt; auto-fit assertion titles cleanly inside placeholder
            if len(new_title) > 28 or (cur_pt is not None and cur_pt > 28.0):
                pref_pt = min(float(cur_pt), 26.0) if cur_pt is not None else 24.0
                fitted_pt, _ = choose_fitted_font_size(
                    [new_title], box_w_pt, box_h_pt, preferred_pt=pref_pt, min_pt=16.0, line_spacing=1.15, space_after_pt=2.0
                )
                target_run.font.size = Pt(fitted_pt)
        updated += 1
        if recorder:
            recorder.record_change(slide_number, "update_title", before, new_title, reason)

    for old_s, new_s in replace_pairs:
        if not old_s:
            continue
        hits = 0
        for sh in slide.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    if old_s in p.text:
                        replaced = p.text.replace(old_s, new_s)
                        if p.runs:
                            p.runs[0].text = replaced
                            for extra in p.runs[1:]:
                                extra.text = ""
                        else:
                            p.text = replaced
                        hits += 1
            if sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        if old_s in cell.text:
                            replaced = cell.text.replace(old_s, new_s)
                            if cell.text_frame.paragraphs and cell.text_frame.paragraphs[0].runs:
                                cell.text_frame.paragraphs[0].runs[0].text = replaced
                                for extra in cell.text_frame.paragraphs[0].runs[1:]:
                                    extra.text = ""
                            else:
                                cell.text = replaced
                            hits += 1
        updated += hits
        if recorder and hits > 0:
            recorder.record_change(slide_number, "replace_text", old_s, new_s, reason)
    return updated


class DeckProvenanceRecorder:
    """Tracks surgical change_records and page-level evidence for seamless --audit-existing handoff."""

    def __init__(
        self,
        paper_title: str = "",
        source_pdf: str = "",
        template_path: Optional[str] = None,
        starting_deck_path: Optional[str] = None,
        mode: str = "edit",
    ) -> None:
        self.paper_title = paper_title
        self.source_pdf = source_pdf
        self.template_path = template_path
        self.starting_deck_path = starting_deck_path
        self.mode = mode
        self.change_records: List[Dict[str, Any]] = []
        self.evidence_slides: List[Dict[str, Any]] = []

    def record_change(
        self, slide_number: Optional[int], action: str, before: str, after: str, reason: str = ""
    ) -> None:
        self.change_records.append(
            {
                "slide_number": slide_number,
                "action": action,
                "before": before,
                "after": after,
                "reason": reason,
            }
        )

    def add_slide_evidence(
        self,
        slide_number: int,
        claim: str,
        evidence_items: List[Dict[str, Any]],
        narrative_role: str = "content",
        layout: str = "custom",
    ) -> None:
        self.evidence_slides.append(
            {
                "slide_number": slide_number,
                "slide_id": f"S{slide_number:02d}",
                "narrative_role": narrative_role,
                "claim": claim,
                "layout": layout,
                "evidence_items": evidence_items,
                "uncertainty_or_conditions": "",
            }
        )

    def save_artifacts(self, out_pptx: Path, work_dir: Path, out_dir: Path) -> Tuple[Path, Path]:
        """Persist build_manifest.json and evidence_map.json/.md for run_pipeline.py --audit-existing."""
        manifest_p = work_dir / "build_manifest.json"
        ev_json_p = out_dir / "evidence_map.json"
        ev_md_p = out_dir / "evidence_map.md"

        save_json(
            manifest_p,
            {
                "mode": self.mode,
                "output_pptx": str(out_pptx),
                "evidence_map_json": str(ev_json_p),
                "evidence_map_md": str(ev_md_p),
                "template_path": self.template_path,
                "starting_deck_path": self.starting_deck_path,
                "change_records": self.change_records,
                "warnings": [],
            },
        )
        if self.evidence_slides:
            sorted_ev = sorted(self.evidence_slides, key=lambda x: x["slide_number"])
            save_json(
                ev_json_p,
                {
                    "paper_title": self.paper_title,
                    "source_pdf": self.source_pdf,
                    "total_slides": len(sorted_ev),
                    "slides": sorted_ev,
                },
            )
            lines = [f"# Page-Level Evidence Map: {self.paper_title}", "", "| Slide | Role | Claim | Sources |", "|---:|---|---|---|"]
            for s in sorted_ev:
                locs = "; ".join(
                    ", ".join(str(p) for p in [it.get("label"), it.get("section"), f"p. {it['page']}" if it.get("page") else None] if p)
                    for it in s["evidence_items"]
                ) or "(cover)"
                lines.append(f"| {s['slide_number']} | {s['narrative_role']} | {s['claim'].replace('|','/')} | {locs.replace('|','/')} |")
            save_text(ev_md_p, "\n".join(lines) + "\n")
        return manifest_p, ev_json_p
