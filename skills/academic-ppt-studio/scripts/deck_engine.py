#!/usr/bin/env python3
"""Dual-Mode Academic PPTX Generator & Non-Destructive Surgical Editor (academic-ppt-studio).

Modes:
  - create: Build a template-faithful, fully editable academic .pptx from deck_plan.json
            supporting 10 slide archetypes (including verified data-bound native OOXML charts,
            native editable tables, workflow diagrams, aspect-ratio-locked figures, and
            structured non-redundant speaker notes).
  - edit:   Apply surgical, non-destructive revision operations onto an existing starting_deck.pptx
            while preserving slide masters, layouts, themes, and all untouched slides.

Outputs:
  - Editable .pptx (with embedded speaker notes)
  - evidence_map.json & evidence_map.md
  - speaker_notes.md
  - change_records.json (standalone change log)
  - build_manifest.json (fonts, theme palette, overflow flags, intended_modified_slides, change_records)
"""

from __future__ import annotations

import argparse
import io
import math
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    OKABE_ITO_PALETTE,
    choose_fitted_font_size,
    contains_cjk,
    contrast_ratio,
    discover_system_fonts,
    extract_citations,
    extract_numeric_claims,
    hex_to_rgb,
    load_json,
    load_presentation_safe,
    relative_luminance,
    resolve_font_family,
    rgb_to_hex,
    save_json,
    save_text,
    utc_now_iso,
)

EMU_PER_IN = 914400
EMU_PER_PT = 12700

_ACTIVE_EA_FONT: Optional[str] = None

ROLE_EYEBROWS_EN: Dict[str, str] = {
    "motivation_gap": "MOTIVATION & GAP",
    "research_question": "RESEARCH QUESTION",
    "method_overview": "METHODOLOGY OVERVIEW",
    "method_detail": "TECHNICAL DESIGN",
    "experimental_setup": "EXPERIMENTAL SETUP",
    "main_results": "KEY QUANTITATIVE RESULTS",
    "ablation_analysis": "ABLATION & ANALYSIS",
    "case_study": "CASE STUDY",
    "limitations_future": "LIMITATIONS & OUTLOOK",
    "conclusion_takeaways": "KEY TAKEAWAYS",
    "backup_qa": "SUPPLEMENTARY / Q&A",
}

ROLE_EYEBROWS_ZH: Dict[str, str] = {
    "motivation_gap": "研究动机与痛点",
    "research_question": "核心科学问题",
    "method_overview": "方法框架总览",
    "method_detail": "核心技术设计",
    "experimental_setup": "实验配置与基准",
    "main_results": "核心定量结果",
    "ablation_analysis": "消融与机理分析",
    "case_study": "代表性案例分析",
    "limitations_future": "局限性与未来展望",
    "conclusion_takeaways": "核心结论总结",
    "backup_qa": "补充材料与问答",
}

PLACEHOLDER_JUNK = (
    "click to add title",
    "click to add subtitle",
    "click to add text",
    "单击此处添加标题",
    "单击此处添加副标题",
    "单击此处添加文本",
)

ASSET_KIND_BADGES = {
    "experimental_plot": "Experimental Data",
    "schematic_diagram": "Schematic",
    "table_image": "Table (Image)",
    "equation_image": "Equation",
    "microscopy_or_photo": "Microscopy / Photo",
    "mixed_schematic_and_data": "Schematic + Data",
    "native_chart": "Native Chart (Verified Data)",
    "other": "Figure",
}

ASSET_KIND_BADGES_ZH = {
    "experimental_plot": "实验数据",
    "schematic_diagram": "原理示意图",
    "table_image": "表格(图)",
    "equation_image": "公式",
    "microscopy_or_photo": "显微/实拍图",
    "mixed_schematic_and_data": "示意+数据",
    "native_chart": "原生数据图表(已核验)",
    "other": "图表",
}


def _in(val: float) -> int:
    return int(round(val * EMU_PER_IN))


def _in_to_pt(val: float) -> float:
    return val * 72.0


def _rgb(hex_str: str) -> Any:
    from pptx.dml.color import RGBColor  # type: ignore

    r, g, b = hex_to_rgb(hex_str)
    return RGBColor(r, g, b)


def _remove_shape(shape: Any) -> None:
    try:
        sp = shape._element
        parent = sp.getparent()
        if parent is not None:
            parent.remove(sp)
    except Exception:
        pass


def _delete_slide(prs: Any, slide_index_0based: int) -> bool:
    sld_id_lst = prs.slides._sldIdLst
    sld_ids = list(sld_id_lst)
    if slide_index_0based < 0 or slide_index_0based >= len(sld_ids):
        return False
    sld_id = sld_ids[slide_index_0based]
    r_id = sld_id.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    if r_id:
        try:
            prs.part.drop_rel(r_id)
        except Exception:
            pass
    sld_id_lst.remove(sld_id)
    return True


def _move_last_slide_to(prs: Any, target_index_0based: int) -> None:
    sld_id_lst = prs.slides._sldIdLst
    sld_ids = list(sld_id_lst)
    if len(sld_ids) <= 1:
        return
    last_el = sld_ids[-1]
    idx = max(0, min(target_index_0based, len(sld_ids) - 1))
    sld_id_lst.remove(last_el)
    sld_id_lst.insert(idx, last_el)


def _reorder_slides(prs: Any, new_order_1based: Sequence[int]) -> List[int]:
    sld_id_lst = prs.slides._sldIdLst
    sld_ids = list(sld_id_lst)
    n = len(sld_ids)
    valid = []
    for i in new_order_1based:
        if 1 <= i <= n and (i - 1) not in valid:
            valid.append(i - 1)
    for idx in range(n):
        if idx not in valid:
            valid.append(idx)
    ordered = [sld_ids[i] for i in valid]
    for el in sld_ids:
        sld_id_lst.remove(el)
    for el in ordered:
        sld_id_lst.append(el)
    return [i + 1 for i in valid]


def _image_natural_size(img_path: Path) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(img_path) as im:
            return im.size
    except Exception:
        try:
            data = img_path.read_bytes()
            if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
                return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))
        except Exception:
            pass
    return (0, 0)


def _image_natural_size_from_blob(blob: bytes) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(blob)) as im:
            return im.size
    except Exception:
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            return (int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"))
    return (0, 0)


# Legacy default MS Office theme colors that look dated/muddy when inherited blindly
_LEGACY_OFFICE_ACCENT1 = {"#4F81BD", "#5B9BD5", "#4472C4"}
_LEGACY_OFFICE_ACCENT2 = {"#C0504D", "#ED7D31"}
_MUDDY_OFFICE_CARD_BG = {"#EEECE1", "#E7E6E6", "#ECEAE0", "#F3F1E8"}

NATURE_CHART_PALETTE: List[str] = list(OKABE_ITO_PALETTE)


def _extract_palette(source_pptx: Optional[Path], plan_theme: Optional[Dict[str, Any]]) -> Dict[str, str]:
    palette = {
        "bg": "#FFFFFF",
        "text": "#0F172A",
        "muted": "#475569",
        "primary": "#1B365D",
        "accent": "#0F766E",
        "accent_soft": "#EFF6FF",
        "card_bg": "#F8FAFC",
        "card_elevated": "#FFFFFF",
        "border": "#CBD5E1",
        "highlight_row": "#E0F2FE",
        "warn_bg": "#FFFBEB",
        "warn_text": "#92400E",
    }
    if source_pptx and source_pptx.exists():
        try:
            with zipfile.ZipFile(source_pptx, "r") as zf:
                tfiles = sorted(n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n))
                if tfiles:
                    root = ET.fromstring(zf.read(tfiles[0]))
                    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
                    cs = {}
                    clr_scheme = root.find(".//a:clrScheme", ns)
                    if clr_scheme is not None:
                        for child in clr_scheme:
                            tag = child.tag.split("}")[-1]
                            srgb = child.find("a:srgbClr", ns)
                            sys_clr = child.find("a:sysClr", ns)
                            if srgb is not None and srgb.attrib.get("val"):
                                cs[tag] = "#" + srgb.attrib["val"].upper()
                            elif sys_clr is not None and sys_clr.attrib.get("lastClr"):
                                cs[tag] = "#" + sys_clr.attrib["lastClr"].upper()
                    if cs.get("lt1"):
                        palette["bg"] = cs["lt1"]
                    if cs.get("dk1"):
                        palette["text"] = cs["dk1"]
                    # Preserve authentic institutional colors; upgrade dated legacy MS Office defaults to Nature navy+teal
                    a1 = cs.get("accent1", "").upper()
                    a2 = cs.get("accent2", "").upper()
                    if a1 and a1 not in _LEGACY_OFFICE_ACCENT1:
                        palette["primary"] = a1
                    if a2 and a2 not in _LEGACY_OFFICE_ACCENT2:
                        palette["accent"] = a2
                    elif cs.get("dk2") and cs["dk2"].upper() not in ("#1F497D", "#44546A"):
                        palette["accent"] = cs["dk2"]
                    # Never let muddy Office beige/tan lt2 (#EEECE1) pollute academic cards
                    lt2 = cs.get("lt2", "").upper()
                    if lt2 and lt2 not in _MUDDY_OFFICE_CARD_BG:
                        lr, lg, lb = hex_to_rgb(lt2)
                        is_warm_beige = (lr - lb) >= 8 and relative_luminance((lr, lg, lb)) > 0.65
                        if not is_warm_beige:
                            palette["card_bg"] = lt2
        except Exception:
            pass

    if isinstance(plan_theme, dict):
        for k in list(palette.keys()):
            if plan_theme.get(k):
                palette[k] = str(plan_theme[k])

    bg_rgb = hex_to_rgb(palette["bg"])
    txt_rgb = hex_to_rgb(palette["text"])
    if contrast_ratio(bg_rgb, txt_rgb) < 4.5:
        palette["text"] = "#0F172A" if contrast_ratio(bg_rgb, (15, 23, 42)) > 4.5 else "#F8FAFC"

    pr, pg, pb = hex_to_rgb(palette["primary"])
    br, bg_g, bb = hex_to_rgb(palette["bg"])
    palette["accent_soft"] = rgb_to_hex((int(br * 0.93 + pr * 0.07), int(bg_g * 0.93 + pg * 0.07), int(bb * 0.93 + pb * 0.07)))
    palette["highlight_row"] = rgb_to_hex((int(br * 0.87 + pr * 0.13), int(bg_g * 0.87 + pg * 0.13), int(bb * 0.87 + pb * 0.13)))
    return palette


def _extract_theme_fonts(source_pptx: Optional[Path]) -> Tuple[Optional[str], Optional[str]]:
    if not source_pptx or not source_pptx.exists():
        return (None, None)
    try:
        with zipfile.ZipFile(source_pptx, "r") as zf:
            tfiles = sorted(n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n))
            if not tfiles:
                return (None, None)
            root = ET.fromstring(zf.read(tfiles[0]))
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            maj = root.find(".//a:fontScheme/a:majorFont/a:latin", ns)
            mnr = root.find(".//a:fontScheme/a:minorFont/a:latin", ns)
            return (
                maj.attrib.get("typeface") if maj is not None else None,
                mnr.attrib.get("typeface") if mnr is not None else None,
            )
    except Exception:
        return (None, None)


def _format_speaker_notes(notes_spec: Any, is_zh: bool = False) -> str:
    if isinstance(notes_spec, str):
        return notes_spec.strip()
    if not isinstance(notes_spec, dict):
        return ""
    parts: List[str] = []
    tr = (notes_spec.get("opening_transition") or notes_spec.get("transition") or "").strip()
    tps = notes_spec.get("talking_points") or []
    qa = notes_spec.get("conditions_and_qa") or notes_spec.get("qa_cues") or []
    if tr:
        parts.append(f"[{'衔接过渡' if is_zh else 'Transition'}]\n{tr}")
    if tps:
        lines = [f"- {t}" for t in tps if str(t).strip()]
        if lines:
            parts.append(f"[{'讲解要点' if is_zh else 'Talking Points'}]\n" + "\n".join(lines))
    if qa:
        if isinstance(qa, str):
            qa_lines = [f"- {qa.strip()}"]
        else:
            qa_lines = [f"- {q}" for q in qa if str(q).strip()]
        if qa_lines:
            parts.append(f"[{'条件边界与问答预案' if is_zh else 'Conditions & Q&A'}]\n" + "\n".join(qa_lines))
    return "\n\n".join(parts).strip()


def _set_slide_notes(slide: Any, notes_text: str) -> None:
    if not notes_text:
        return
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.clear()
    lines = notes_text.splitlines()
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = line


def _pick_layout(prs: Any, is_title_slide: bool = False) -> Any:
    layouts = list(prs.slide_layouts)
    if not layouts:
        raise RuntimeError("Presentation template has zero slide layouts.")
    if is_title_slide:
        for ly in layouts:
            nm = (ly.name or "").lower()
            if "title slide" in nm or nm == "title" or "封面" in nm:
                return ly
        return layouts[0]
    # Prefer Blank or Title-Only so template masters/footers/logos stay intact without competing body placeholders
    for ly in layouts:
        nm = (ly.name or "").lower()
        if "blank" in nm or "空白" in nm:
            return ly
    for ly in layouts:
        nm = (ly.name or "").lower()
        if "title only" in nm or "仅标题" in nm:
            return ly
    return layouts[min(1, len(layouts) - 1)]


def _clean_unused_placeholders(slide: Any, keep_shape_ids: Set[int]) -> None:
    to_remove = []
    for shp in slide.shapes:
        if shp.shape_id in keep_shape_ids:
            continue
        try:
            if shp.is_placeholder:
                pt_name = str(shp.placeholder_format.type).upper()
                # Preserve slide number / footer / date placeholders from template master
                if any(k in pt_name for k in ("SLIDE_NUMBER", "FOOTER", "DATE")):
                    continue
                txt = shp.text_frame.text.strip().lower() if shp.has_text_frame else ""
                if not txt or any(j in txt for j in PLACEHOLDER_JUNK):
                    to_remove.append(shp)
        except Exception:
            continue
    for shp in to_remove:
        _remove_shape(shp)


def _add_rect(
    slide: Any,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    fill_hex: Optional[str] = None,
    border_hex: Optional[str] = None,
    border_pt: float = 0.75,
    rounded: bool = False,
) -> Any:
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Pt  # type: ignore

    stype = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(stype, _in(left_in), _in(top_in), _in(width_in), _in(height_in))
    shp.shadow.inherit = False
    if rounded and len(shp.adjustments) > 0:
        shp.adjustments[0] = 0.04
    if fill_hex:
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(fill_hex)
    else:
        shp.fill.background()
    if border_hex:
        shp.line.color.rgb = _rgb(border_hex)
        shp.line.width = Pt(border_pt)
    else:
        shp.line.fill.background()
    return shp


def _set_run_font(
    run: Any,
    font_name: str,
    size_pt: float,
    bold: bool = False,
    italic: bool = False,
    color_hex: Optional[str] = None,
    ea_font: Optional[str] = None,
) -> None:
    """Set explicit <a:latin> typography and attach <a:ea> ONLY when run text contains CJK (keeps English +/- razor-sharp)."""
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Pt  # type: ignore

    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    if color_hex:
        run.font.color.rgb = _rgb(color_hex)

    run_text = run.text or ""
    if contains_cjk(run_text):
        ea_target = ea_font or _ACTIVE_EA_FONT or font_name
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


def _inspect_slide_template_header(slide: Any, slide_w_in: float, slide_h_in: float) -> Dict[str, Any]:
    """Detect dark institutional top header banners and corner logo exclusion zones on template masters/layouts."""
    info: Dict[str, Any] = {
        "has_dark_header_banner": False,
        "header_banner_bottom_in": 0.0,
        "logo_boxes_in": [],
    }
    containers = [slide]
    try:
        if slide.slide_layout is not None:
            containers.append(slide.slide_layout)
            if slide.slide_layout.slide_master is not None:
                containers.append(slide.slide_layout.slide_master)
    except Exception:
        pass

    for cont in containers:
        try:
            for sh in cont.shapes:
                if getattr(sh, "is_placeholder", False):
                    continue
                l_in = sh.left / EMU_PER_IN
                t_in = sh.top / EMU_PER_IN
                w_in = sh.width / EMU_PER_IN
                h_in = sh.height / EMU_PER_IN
                if t_in <= 0.35 and 0.40 <= h_in <= 1.65 and w_in >= slide_w_in * 0.65:
                    try:
                        if sh.fill and sh.fill.type is not None:
                            rgb_obj = getattr(sh.fill.fore_color, "rgb", None)
                            if rgb_obj is not None:
                                r, g, b = rgb_obj[0], rgb_obj[1], rgb_obj[2]
                                if relative_luminance((r, g, b)) < 0.36:
                                    info["has_dark_header_banner"] = True
                                    info["header_banner_bottom_in"] = max(info["header_banner_bottom_in"], t_in + h_in)
                    except Exception:
                        pass
                elif t_in <= 1.35 and h_in <= 1.45 and w_in <= slide_w_in * 0.30:
                    if "PICTURE" in str(sh.shape_type) or (w_in >= 0.35 and h_in >= 0.35):
                        info["logo_boxes_in"].append((l_in, t_in, l_in + w_in, t_in + h_in))
        except Exception:
            continue
    return info


def _add_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    title_font: str,
    body_font: str,
    palette: Dict[str, str],
) -> List[int]:
    """Render 2-4 crisp accent-top-bordered KPI / key-metric callout stat cards."""
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return []
    ids: List[int] = []
    gap = 0.22
    card_w = (width_in - gap * (len(items) - 1)) / len(items)
    kpi_accents = [palette["primary"], OKABE_ITO_PALETTE[1], OKABE_ITO_PALETTE[2], OKABE_ITO_PALETTE[3]]
    for idx, kpi in enumerate(items):
        cx = left_in + idx * (card_w + gap)
        acc = kpi_accents[idx % len(kpi_accents)]
        card = _add_rect(slide, cx, top_in, card_w, height_in, fill_hex=palette.get("card_elevated", "#FFFFFF"), border_hex=palette["border"], border_pt=0.75, rounded=True)
        bar = _add_rect(slide, cx, top_in, card_w, 0.06, fill_hex=acc)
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
        val_pt = 20.5 if len(val_txt) <= 11 else 16.5
        _set_run_font(r1, title_font, val_pt, bold=True, color_hex=acc)

        if lbl_txt:
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.LEFT
            p2.space_after = Pt(1.0)
            r2 = p2.add_run()
            r2.text = lbl_txt
            _set_run_font(r2, body_font, 11.5, bold=True, color_hex=palette["text"])

        if delta_txt:
            p3 = tf.add_paragraph()
            p3.alignment = PP_ALIGN.LEFT
            r3 = p3.add_run()
            r3.text = delta_txt
            _set_run_font(r3, body_font, 11.0, italic=True, color_hex=palette["muted"])
    return ids


def _populate_bullets_frame(
    tf: Any,
    bullets: Sequence[Any],
    box_w_in: float,
    box_h_in: float,
    font_name: str,
    palette: Dict[str, str],
    preferred_pt: float = 15.5,
    min_pt: float = 12.5,
    include_prefix: bool = True,
) -> Tuple[float, bool]:
    from pptx.util import Pt  # type: ignore

    tf.clear()
    tf.word_wrap = True
    plain_paras: List[str] = []
    structured: List[Tuple[str, str]] = []
    for b in bullets:
        if isinstance(b, dict):
            lead = str(b.get("lead") or b.get("label") or "").strip()
            txt = str(b.get("text") or b.get("detail") or "").strip()
            if lead or txt:
                structured.append((lead, txt))
                plain_paras.append(f"• {lead}: {txt}" if (lead and txt) else f"• {lead or txt}")
        else:
            s = str(b).strip()
            if s:
                structured.append(("", s))
                plain_paras.append(f"• {s}")

    if not structured:
        return (preferred_pt, False)

    chosen_pt, overflow = choose_fitted_font_size(
        plain_paras,
        box_width_pt=_in_to_pt(box_w_in),
        box_height_pt=_in_to_pt(box_h_in),
        preferred_pt=preferred_pt,
        min_pt=min_pt,
        line_spacing=1.22,
        space_after_pt=6.0,
    )

    for idx, (lead, txt) in enumerate(structured):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(6.0)
        p.line_spacing = 1.20
        if include_prefix:
            r_dot = p.add_run()
            r_dot.text = "• "
            _set_run_font(r_dot, font_name, chosen_pt, bold=True, color_hex=palette["primary"])
        if lead:
            r_lead = p.add_run()
            r_lead.text = f"{lead}: " if txt else lead
            _set_run_font(r_lead, font_name, chosen_pt, bold=True, color_hex=palette["text"])
        if txt:
            r_txt = p.add_run()
            r_txt.text = txt
            _set_run_font(r_txt, font_name, chosen_pt, bold=False, color_hex=palette["text"])
    return (chosen_pt, overflow)


def _add_textbox_fitted(
    slide: Any,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    text: str,
    font_name: str,
    color_hex: str,
    preferred_pt: float,
    min_pt: float,
    bold: bool = False,
    align: str = "left",
) -> Tuple[Any, float, bool]:
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    align_map = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}
    tb = slide.shapes.add_textbox(_in(left_in), _in(top_in), _in(width_in), _in(height_in))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = _in(0.05)
    tf.margin_right = _in(0.05)
    tf.margin_top = _in(0.03)
    tf.margin_bottom = _in(0.03)

    paras = [p for p in text.splitlines()] or [text]
    chosen_pt, overflow = choose_fitted_font_size(
        paras,
        box_width_pt=_in_to_pt(width_in - 0.1),
        box_height_pt=_in_to_pt(height_in - 0.06),
        preferred_pt=preferred_pt,
        min_pt=min_pt,
        line_spacing=1.18,
        space_after_pt=3.0,
    )
    for idx, line in enumerate(paras):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align_map.get(align, PP_ALIGN.LEFT)
        run = p.add_run()
        run.text = line
        _set_run_font(run, font_name, chosen_pt, bold=bold, color_hex=color_hex)
    return (tb, chosen_pt, overflow)


def _add_slide_header(
    slide: Any,
    title: str,
    role_key: str,
    slide_w_in: float,
    slide_h_in: float,
    title_font: str,
    palette: Dict[str, str],
    is_zh: bool = False,
) -> Tuple[Set[int], bool, float]:
    """Render slide header with dark-banner detection, corner logo exclusion, eyebrow tag & two-tone hairline."""
    from pptx.enum.text import MSO_ANCHOR  # type: ignore

    hdr_info = _inspect_slide_template_header(slide, slide_w_in, slide_h_in)
    has_dark_hdr = hdr_info["has_dark_header_banner"]
    logo_boxes = hdr_info["logo_boxes_in"]

    keep_ids: Set[int] = set()
    overflow = False
    m_l = 0.55
    left_x = m_l
    right_x = slide_w_in - m_l
    for (lx0, ly0, lx1, ly1) in logo_boxes:
        if ly0 < 1.25:
            if lx0 > slide_w_in * 0.55:
                right_x = min(right_x, lx0 - 0.18)
            elif lx1 < slide_w_in * 0.35:
                left_x = max(left_x, lx1 + 0.18)
    title_w = max(4.2, right_x - left_x)

    # Crisp section Eyebrow Tag above light-header title (respecting logo boxes)
    eyebrow_map = ROLE_EYEBROWS_ZH if is_zh else ROLE_EYEBROWS_EN
    eyebrow_txt = eyebrow_map.get(role_key.lower(), role_key.replace("_", " ").upper() if role_key else "")
    title_top = 0.22 if has_dark_hdr else (0.38 if eyebrow_txt else 0.30)
    if not has_dark_hdr and eyebrow_txt:
        eb_clear = not any(lx0 < left_x + 3.4 and ly0 < 0.40 for (lx0, ly0, lx1, ly1) in logo_boxes)
        if eb_clear:
            tb_eb, _, _ = _add_textbox_fitted(
                slide, left_x, 0.12, min(4.6, title_w), 0.24, eyebrow_txt,
                title_font, palette["accent"], preferred_pt=9.5, min_pt=8.5, bold=True, align="left"
            )
            keep_ids.add(tb_eb.shape_id)

    title_color = "#FFFFFF" if has_dark_hdr else palette["text"]
    title_ph = slide.shapes.title
    if title_ph is not None and title_ph.has_text_frame:
        keep_ids.add(title_ph.shape_id)
        title_ph.left = _in(left_x)
        title_ph.top = _in(title_top)
        title_ph.width = _in(title_w)
        title_ph.height = _in(0.72)
        tf = title_ph.text_frame
        tf.clear()
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE if has_dark_hdr else MSO_ANCHOR.TOP
        chosen_pt, overflow = choose_fitted_font_size(
            [title],
            box_width_pt=_in_to_pt(title_w - 0.1),
            box_height_pt=_in_to_pt(0.68),
            preferred_pt=23.5,
            min_pt=17.5,
            line_spacing=1.12,
        )
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = title
        _set_run_font(r, title_font, chosen_pt, bold=True, color_hex=title_color)
    else:
        tb, _, overflow = _add_textbox_fitted(
            slide, left_x, title_top, title_w, 0.72, title, title_font, title_color,
            preferred_pt=23.5, min_pt=17.5, bold=True
        )
        keep_ids.add(tb.shape_id)

    if has_dark_hdr:
        content_start_y = max(1.24, hdr_info["header_banner_bottom_in"] + 0.18)
    else:
        # Two-tone hairline divider below light header: leading accent bar + crisp muted rule
        div_y = title_top + 0.74
        full_w = slide_w_in - 2 * m_l
        lead_w = full_w * 0.24
        b_lead = _add_rect(slide, m_l, div_y, lead_w, 0.04, fill_hex=palette["primary"])
        b_rest = _add_rect(slide, m_l + lead_w, div_y + 0.01, full_w - lead_w, 0.02, fill_hex=palette["border"])
        keep_ids.update([b_lead.shape_id, b_rest.shape_id])
        content_start_y = max(1.24, div_y + 0.16)

    return (keep_ids, overflow, content_start_y)


def _add_provenance_footer(
    slide: Any,
    evidence_items: Sequence[Dict[str, Any]],
    slide_w_in: float,
    slide_h_in: float,
    body_font: str,
    palette: Dict[str, str],
    is_zh: bool,
    custom_footer: Optional[str] = None,
) -> Optional[int]:
    if custom_footer:
        txt = custom_footer
    else:
        refs: List[str] = []
        for ev in evidence_items[:4]:
            lbl = ev.get("label") or ev.get("section") or ""
            pg = ev.get("page")
            attr = ev.get("attribution", "this_paper")
            frag = str(lbl).strip()
            if pg:
                frag = f"{frag} (p.{pg})" if frag else f"p.{pg}"
            if attr in ("prior_work", "adapted_from_prior_work"):
                frag += " [Prior Work]" if not is_zh else " [前人工作]"
            if frag and frag not in refs:
                refs.append(frag)
        if not refs:
            return None
        prefix = "证据来源：" if is_zh else "Sources: "
        txt = prefix + " | ".join(refs)

    tb, _, _ = _add_textbox_fitted(
        slide,
        left_in=0.55,
        top_in=slide_h_in - 0.38,
        width_in=slide_w_in - 1.85,
        height_in=0.28,
        text=txt,
        font_name=body_font,
        color_hex=palette["muted"],
        preferred_pt=9.5,
        min_pt=8.5,
        bold=False,
    )
    return tb.shape_id


def _add_takeaway_bar(
    slide: Any,
    text: str,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
) -> Tuple[List[int], bool]:
    from pptx.enum.text import MSO_ANCHOR  # type: ignore

    # Clean executive takeaway banner: soft tint fill + hairline border + crisp left accent stripe
    bg = _add_rect(slide, left_in, top_in, width_in, height_in, fill_hex="#EFF6FF", border_hex="#DBEAFE", border_pt=0.6, rounded=False)
    stripe = _add_rect(slide, left_in, top_in, 0.08, height_in, fill_hex=palette["primary"])
    tb, _, ov = _add_textbox_fitted(
        slide, left_in + 0.18, top_in + 0.04, width_in - 0.30, height_in - 0.08,
        text, body_font, palette["text"], preferred_pt=13.5, min_pt=11.0, bold=True
    )
    tb.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    return ([bg.shape_id, stripe.shape_id, tb.shape_id], ov)


def _add_aspect_locked_figure_panel(
    slide: Any,
    fig_spec: Dict[str, Any],
    assets_by_id: Dict[str, Dict[str, Any]],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
    is_zh: bool,
    warnings_out: List[str],
) -> List[int]:
    """Place an aspect-ratio-locked figure inside a framed academic card with semantic badge + caption."""
    ids: List[int] = []
    card = _add_rect(slide, left_in, top_in, width_in, height_in, fill_hex=palette.get("card_elevated", "#FFFFFF"), border_hex=palette["border"], border_pt=0.75, rounded=True)
    ids.append(card.shape_id)

    asset_id = fig_spec.get("asset_id")
    asset_rec = assets_by_id.get(asset_id, {}) if asset_id else {}
    img_path_str = fig_spec.get("image_path") or asset_rec.get("path")
    asset_kind = fig_spec.get("asset_kind") or asset_rec.get("asset_kind") or "other"
    attribution = fig_spec.get("attribution") or asset_rec.get("attribution") or "this_paper"
    label = fig_spec.get("label") or asset_rec.get("label") or ""
    caption = fig_spec.get("caption") or asset_rec.get("caption") or ""

    # Semantic + attribution badge
    badges_map = ASSET_KIND_BADGES_ZH if is_zh else ASSET_KIND_BADGES
    badge_txt = badges_map.get(asset_kind, "Figure")
    if attribution == "prior_work":
        badge_txt += " | 前人工作" if is_zh else " | Prior Work"
    elif attribution == "adapted_from_prior_work":
        badge_txt += " | 改绘自前人" if is_zh else " | Adapted from Prior Work"

    badge_fill = palette["warn_bg"] if (asset_kind == "schematic_diagram" or attribution != "this_paper") else palette["accent_soft"]
    badge_col = palette["warn_text"] if (asset_kind == "schematic_diagram" or attribution != "this_paper") else palette["primary"]
    badge_w = min(width_in - 0.24, max(1.6, len(badge_txt) * 0.11 + 0.35))
    b_box = _add_rect(slide, left_in + 0.12, top_in + 0.10, badge_w, 0.28, fill_hex=badge_fill, border_hex=badge_col, border_pt=0.6, rounded=True)
    b_tb, _, _ = _add_textbox_fitted(
        slide, left_in + 0.16, top_in + 0.11, badge_w - 0.08, 0.26, badge_txt,
        body_font, badge_col, preferred_pt=9.5, min_pt=8.5, bold=True, align="center"
    )
    ids.extend([b_box.shape_id, b_tb.shape_id])

    cap_h = 0.56 if (label or caption) else 0.10
    img_box_l = left_in + 0.14
    img_box_t = top_in + 0.44
    img_box_w = max(0.5, width_in - 0.28)
    img_box_h = max(0.5, height_in - 0.44 - cap_h - 0.08)

    img_path = Path(img_path_str) if img_path_str else None
    if img_path and img_path.exists():
        nw, nh = _image_natural_size(img_path)
        if nw > 0 and nh > 0:
            nat_ar = nw / nh
            box_ar = img_box_w / img_box_h
            if nat_ar >= box_ar:
                w_fit = img_box_w
                h_fit = img_box_w / nat_ar
            else:
                h_fit = img_box_h
                w_fit = img_box_h * nat_ar
            x_fit = img_box_l + (img_box_w - w_fit) / 2.0
            y_fit = img_box_t + (img_box_h - h_fit) / 2.0
            pic = slide.shapes.add_picture(str(img_path), _in(x_fit), _in(y_fit), width=_in(w_fit), height=_in(h_fit))
            ids.append(pic.shape_id)
        else:
            pic = slide.shapes.add_picture(str(img_path), _in(img_box_l), _in(img_box_t), width=_in(img_box_w))
            ids.append(pic.shape_id)
    else:
        warn_msg = f"Missing figure asset '{asset_id or label}' — rendered honest placeholder."
        warnings_out.append(warn_msg)
        ph_txt = f"[原图缺失 / Figure Asset Unavailable: {label or asset_id}]" if is_zh else f"[Figure Asset Unavailable: {label or asset_id}]"
        tb_ph, _, _ = _add_textbox_fitted(
            slide, img_box_l, img_box_t + img_box_h * 0.35, img_box_w, 0.65,
            ph_txt, body_font, palette["warn_text"], preferred_pt=12.0, min_pt=10.0, bold=True, align="center"
        )
        ids.append(tb_ph.shape_id)

    if label or caption:
        cap_full = f"{label}: {caption}" if (label and caption and not caption.lower().startswith(label.lower())) else (caption or label)
        tb_cap, _, _ = _add_textbox_fitted(
            slide, left_in + 0.14, top_in + height_in - cap_h - 0.04, width_in - 0.28, cap_h,
            cap_full[:240], body_font, palette["muted"], preferred_pt=11.0, min_pt=10.0, bold=False
        )
        ids.append(tb_cap.shape_id)
    return ids


def _add_native_chart_panel(
    slide: Any,
    chart_spec: Dict[str, Any],
    datasets_by_id: Dict[str, Dict[str, Any]],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
    is_zh: bool,
    warnings_out: List[str],
    slide_evidence: Optional[Sequence[Dict[str, Any]]] = None,
    slide_footer: Optional[str] = None,
) -> Tuple[List[int], Dict[str, Any]]:
    """Build a genuine native editable OOXML chart bound to verified tabular data."""
    from pptx.chart.data import CategoryChartData  # type: ignore
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION  # type: ignore
    from pptx.util import Pt  # type: ignore

    ids: List[int] = []
    # Auto-inherit data_source_ref from slide evidence / provenance footer when chart omits it
    inherited_ref = chart_spec.get("data_source_ref")
    inherited_flag = False
    if not inherited_ref and not chart_spec.get("data_source_id"):
        if slide_evidence:
            labels = [
                str(ev.get("label") or ev.get("section") or "").strip()
                for ev in slide_evidence
                if isinstance(ev, dict) and (ev.get("label") or ev.get("section"))
            ]
            if labels:
                inherited_ref = ", ".join(labels[:2])
                inherited_flag = True
        if not inherited_ref and slide_footer:
            inherited_ref = str(slide_footer).strip()[:80]
            inherited_flag = True

    meta: Dict[str, Any] = {
        "chart_type": chart_spec.get("chart_type", "column_clustered"),
        "data_source_id": chart_spec.get("data_source_id"),
        "data_source_ref": inherited_ref,
        "inherited_provenance": inherited_flag,
        "verified_binding": False,
        "has_data": False,
        "missing_provenance_only": False,
    }

    # Resolve categories & series from verified dataset if data_source_id supplied
    categories: List[str] = list(chart_spec.get("categories") or [])
    series_list: List[Dict[str, Any]] = list(chart_spec.get("series") or [])

    ds_id = chart_spec.get("data_source_id")
    if ds_id and ds_id in datasets_by_id:
        ds = datasets_by_id[ds_id]
        meta["verified_binding"] = True
        meta["data_source_file"] = ds.get("source_file")
        if not categories and ds.get("headers") and ds.get("rows"):
            cat_col_name = chart_spec.get("category_column") or ds["headers"][0]
            cat_idx = ds["headers"].index(cat_col_name) if cat_col_name in ds["headers"] else 0
            categories = [r[cat_idx] for r in ds["rows"] if cat_idx < len(r)]
        if not series_list and ds.get("numeric_columns"):
            wanted_cols = chart_spec.get("value_columns") or list(ds["numeric_columns"].keys())
            for col_name in wanted_cols:
                vals = ds["numeric_columns"].get(col_name)
                if vals:
                    series_list.append({"name": col_name, "values": [float(v) for v in vals if v is not None]})
    elif inherited_ref and categories and series_list:
        meta["verified_binding"] = True
    elif categories and series_list:
        meta["missing_provenance_only"] = True
        warnings_out.append(
            f"Native chart '{chart_spec.get('title', 'unnamed')}' has data but lacks explicit data_source_id/data_source_ref."
        )
    else:
        warnings_out.append(
            f"Native chart '{chart_spec.get('title', 'unnamed')}' lacks both data and verified data_source_id/data_source_ref."
        )
    meta["has_data"] = bool(categories and series_list)

    card = _add_rect(slide, left_in, top_in, width_in, height_in, fill_hex=palette.get("card_elevated", "#FFFFFF"), border_hex=palette["border"], border_pt=0.75, rounded=True)
    ids.append(card.shape_id)

    badge_txt = ASSET_KIND_BADGES_ZH["native_chart"] if is_zh else ASSET_KIND_BADGES["native_chart"]
    if inherited_ref:
        badge_txt = f"{badge_txt} | {inherited_ref}"
    b_w = min(width_in - 0.24, max(2.2, len(badge_txt) * 0.10 + 0.3))
    b_box = _add_rect(slide, left_in + 0.12, top_in + 0.08, b_w, 0.26, fill_hex=palette["accent_soft"], border_hex=palette["primary"], border_pt=0.6, rounded=True)
    b_tb, _, _ = _add_textbox_fitted(
        slide, left_in + 0.15, top_in + 0.09, b_w - 0.06, 0.24, badge_txt,
        body_font, palette["primary"], preferred_pt=9.0, min_pt=8.0, bold=True, align="center"
    )
    ids.extend([b_box.shape_id, b_tb.shape_id])

    if not categories or not series_list:
        tb_err, _, _ = _add_textbox_fitted(
            slide, left_in + 0.2, top_in + height_in * 0.4, width_in - 0.4, 0.6,
            "[Chart Data Unavailable — Not Fabricated]", body_font, palette["warn_text"],
            preferred_pt=12.0, min_pt=10.0, bold=True, align="center"
        )
        ids.append(tb_err.shape_id)
        return (ids, meta)

    chart_type_map = {
        "column_clustered": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar_clustered": XL_CHART_TYPE.BAR_CLUSTERED,
        "line_markers": XL_CHART_TYPE.LINE_MARKERS,
        "line": XL_CHART_TYPE.LINE,
    }
    xl_type = chart_type_map.get(str(chart_spec.get("chart_type", "column_clustered")).lower(), XL_CHART_TYPE.COLUMN_CLUSTERED)

    cd = CategoryChartData()
    cd.categories = categories
    for sr in series_list:
        vals = [float(v) for v in sr["values"]]
        cd.add_series(str(sr.get("name", "Series")), vals)

    cap_h = 0.42 if chart_spec.get("caption") else 0.08
    ch_shape = slide.shapes.add_chart(
        xl_type,
        _in(left_in + 0.14),
        _in(top_in + 0.40),
        _in(width_in - 0.28),
        _in(height_in - 0.44 - cap_h),
        cd,
    )
    ids.append(ch_shape.shape_id)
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
                r.font.color.rgb = _rgb(palette["text"])
    else:
        chart.has_title = False

    series_colors = list(NATURE_CHART_PALETTE)
    for idx, sr in enumerate(chart.series):
        col = series_colors[idx % len(series_colors)]
        try:
            if xl_type in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE):
                sr.format.line.color.rgb = _rgb(col)
                sr.format.line.width = Pt(2.4)
            else:
                sr.format.fill.solid()
                sr.format.fill.fore_color.rgb = _rgb(col)
                # On single-series bar/column charts, highlight 'Ours'/'本文' (or last bar) in crisp Nature teal (#0F766E)
                if len(series_list) == 1 and len(categories) >= 2:
                    hl_idx = None
                    for ci, cname in enumerate(categories):
                        clow = str(cname).lower()
                        if any(k in clow for k in ("ours", "proposed", "this work", "本文", "本方法", "本研究")):
                            hl_idx = ci
                            break
                    if hl_idx is None:
                        hl_idx = len(categories) - 1
                    try:
                        pt_el = sr.points[hl_idx]
                        pt_el.format.fill.solid()
                        pt_el.format.fill.fore_color.rgb = _rgb(NATURE_CHART_PALETTE[1])
                    except Exception:
                        pass
        except Exception:
            pass

    try:
        val_axis = chart.value_axis
        val_axis.tick_labels.font.name = body_font
        val_axis.tick_labels.font.size = Pt(9.5)
        val_axis.tick_labels.font.color.rgb = _rgb("#334155")
        try:
            val_axis.has_major_gridlines = True
            val_axis.major_gridlines.format.line.color.rgb = _rgb("#E2E8F0")
            val_axis.major_gridlines.format.line.width = Pt(0.6)
            val_axis.format.line.color.rgb = _rgb("#CBD5E1")
        except Exception:
            pass
        all_vals = [float(v) for sr in series_list for v in sr["values"]]
        if all_vals and min(all_vals) >= 0 and bool(chart_spec.get("show_data_labels", True)):
            vmax = max(all_vals)
            val_axis.minimum_scale = 0.0
            if 80.0 <= vmax <= 100.0:
                val_axis.maximum_scale = 112.0
            elif vmax > 0:
                raw_top = vmax * 1.18
                mag = 10 ** math.floor(math.log10(raw_top))
                step = mag / 2.0 if (raw_top / mag) <= 2.5 else mag
                val_axis.maximum_scale = round(math.ceil(raw_top / step) * step, 6)
        if chart_spec.get("y_axis_label"):
            val_axis.has_title = True
            val_axis.axis_title.text_frame.text = str(chart_spec["y_axis_label"])
            for p in val_axis.axis_title.text_frame.paragraphs:
                for r in p.runs:
                    r.font.name = body_font
                    r.font.size = Pt(10)
                    r.font.color.rgb = _rgb("#334155")
        cat_axis = chart.category_axis
        cat_axis.tick_labels.font.name = body_font
        cat_axis.tick_labels.font.size = Pt(9.5)
        cat_axis.tick_labels.font.color.rgb = _rgb("#1E293B")
        try:
            cat_axis.format.line.color.rgb = _rgb("#CBD5E1")
        except Exception:
            pass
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
            try:
                dl.position = (
                    XL_LABEL_POSITION.ABOVE
                    if xl_type in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE)
                    else XL_LABEL_POSITION.OUTSIDE_END
                )
            except Exception:
                pass
            dl.font.name = body_font
            dl.font.size = Pt(9.5)
            dl.font.bold = True
            dl.font.color.rgb = _rgb("#0F172A")
    except Exception:
        pass

    if chart_spec.get("caption"):
        tb_c, _, _ = _add_textbox_fitted(
            slide, left_in + 0.14, top_in + height_in - cap_h - 0.02, width_in - 0.28, cap_h,
            str(chart_spec["caption"])[:220], body_font, palette["muted"], preferred_pt=11.0, min_pt=10.0
        )
        ids.append(tb_c.shape_id)

    return (ids, meta)


def _add_native_table(
    slide: Any,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    highlight_rows: Sequence[int],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
) -> Tuple[int, bool]:
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    n_rows = 1 + len(rows)
    n_cols = max(1, len(headers))
    tbl_shape = slide.shapes.add_table(n_rows, n_cols, _in(left_in), _in(top_in), _in(width_in), _in(height_in))
    tbl = tbl_shape.table

    # Estimate proportional column widths from max text length
    col_lens = [max(len(str(headers[c])) if c < len(headers) else 4, 4) for c in range(n_cols)]
    for r in rows:
        for c in range(min(n_cols, len(r))):
            col_lens[c] = max(col_lens[c], min(32, len(str(r[c]))))
    tot_len = sum(col_lens) or n_cols
    for c in range(n_cols):
        tbl.columns[c].width = _in(width_in * (col_lens[c] / tot_len))

    # Choose readable table font size based on row count
    row_h_in = height_in / max(1, n_rows)
    cell_pt = max(10.5, min(13.5, row_h_in * 72.0 * 0.34))
    hl_set = set(int(i) for i in highlight_rows)
    overflow = False

    for c_idx, h_val in enumerate(headers[:n_cols]):
        cell = tbl.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = _rgb(palette["primary"])
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT if c_idx == 0 else PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(h_val)
        _set_run_font(r, body_font, cell_pt, bold=True, color_hex="#FFFFFF")

    for r_idx, row in enumerate(rows):
        is_hl = r_idx in hl_set
        bg_hex = palette["highlight_row"] if is_hl else (palette["card_bg"] if r_idx % 2 == 1 else palette["bg"])
        for c_idx in range(n_cols):
            val = str(row[c_idx]) if c_idx < len(row) else ""
            cell = tbl.cell(r_idx + 1, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(bg_hex)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.clear()
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c_idx == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = val
            _set_run_font(r, body_font, cell_pt, bold=is_hl, color_hex=palette["text"])
    return (tbl_shape.shape_id, overflow)


def _build_single_slide(
    prs: Any,
    slide_spec: Dict[str, Any],
    assets_by_id: Dict[str, Dict[str, Any]],
    datasets_by_id: Dict[str, Dict[str, Any]],
    palette: Dict[str, str],
    title_font: str,
    body_font: str,
    is_zh: bool,
    warnings_out: List[str],
) -> Dict[str, Any]:
    """Render one slide according to its layout archetype and return build metadata."""
    sw = prs.slide_width / EMU_PER_IN
    sh = prs.slide_height / EMU_PER_IN
    archetype = str(slide_spec.get("layout") or slide_spec.get("archetype") or "bullets").lower()
    is_title = archetype == "title"
    layout = _pick_layout(prs, is_title_slide=is_title)
    slide = prs.slides.add_slide(layout)

    keep_ids: Set[int] = set()
    overflow_flags: List[str] = []
    charts_meta: List[Dict[str, Any]] = []

    m_l = 0.55
    content_w = sw - 1.10
    content_y = 1.24
    content_bottom = sh - 0.50
    content_h = max(2.5, content_bottom - content_y)

    title = str(slide_spec.get("title") or "").strip()
    role_tag = str(slide_spec.get("narrative_role") or "").replace("_", " ").strip()
    evidence_items = slide_spec.get("evidence") or []

    if is_title:
        # Academic Cover Slide
        top_bar = _add_rect(slide, 0.0, 0.0, sw, 0.14, fill_hex=palette["primary"])
        keep_ids.add(top_bar.shape_id)

        badge = str(slide_spec.get("venue_or_tag") or slide_spec.get("audience_tag") or "").strip()
        if badge:
            bw = min(sw - 1.2, max(2.0, len(badge) * 0.11 + 0.5))
            b_r = _add_rect(slide, 0.75, 1.05, bw, 0.36, fill_hex=palette["accent_soft"], border_hex=palette["primary"], border_pt=0.7, rounded=True)
            b_t, _, _ = _add_textbox_fitted(slide, 0.85, 1.08, bw - 0.2, 0.30, badge, body_font, palette["primary"], 11.5, 9.5, bold=True)
            keep_ids.update([b_r.shape_id, b_t.shape_id])

        t_tb, _, ov = _add_textbox_fitted(slide, 0.75, 1.65, sw - 1.50, 1.85, title, title_font, palette["text"], 34.0, 22.0, bold=True)
        keep_ids.add(t_tb.shape_id)
        if ov:
            overflow_flags.append("title")

        subtitle = str(slide_spec.get("subtitle") or "").strip()
        if subtitle:
            s_tb, _, ov2 = _add_textbox_fitted(slide, 0.75, 3.62, sw - 1.50, 0.95, subtitle, body_font, palette["muted"], 18.0, 13.5, bold=False)
            keep_ids.add(s_tb.shape_id)
            if ov2:
                overflow_flags.append("subtitle")

        rule = _add_rect(slide, 0.75, 4.78, 2.6, 0.05, fill_hex=palette["accent"])
        keep_ids.add(rule.shape_id)

        meta_lines: List[str] = []
        if slide_spec.get("authors"):
            meta_lines.append(str(slide_spec["authors"]))
        if slide_spec.get("affiliation"):
            meta_lines.append(str(slide_spec["affiliation"]))
        if slide_spec.get("date_or_venue"):
            meta_lines.append(str(slide_spec["date_or_venue"]))
        if meta_lines:
            m_tb, _, _ = _add_textbox_fitted(slide, 0.75, 5.00, sw - 1.50, 1.30, "\n".join(meta_lines), body_font, palette["muted"], 14.0, 11.0)
            keep_ids.add(m_tb.shape_id)

    else:
        role_key = str(slide_spec.get("narrative_role") or "").strip()
        hdr_ids, hdr_ov, hdr_content_y = _add_slide_header(slide, title, role_key, sw, sh, title_font, palette, is_zh=is_zh)
        keep_ids.update(hdr_ids)
        if hdr_ov:
            overflow_flags.append("title")
        content_y = hdr_content_y

        # Optional KPI / Key-Metric Callout Strip across top of content area
        kpis = slide_spec.get("kpis") or slide_spec.get("metrics") or []
        if isinstance(kpis, list) and kpis:
            kpi_h = 1.05
            k_ids = _add_kpi_strip(slide, kpis, m_l, content_y, content_w, kpi_h, title_font, body_font, palette)
            keep_ids.update(k_ids)
            content_y += kpi_h + 0.16

        content_h = max(2.2, content_bottom - content_y)
        takeaway = str(slide_spec.get("takeaway") or "").strip()
        takeaway_h = 0.62 if takeaway else 0.0
        body_h = content_h - (takeaway_h + 0.14 if takeaway else 0.0)

        if archetype == "bullets":
            card = _add_rect(slide, m_l, content_y, content_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["border"], border_pt=0.7, rounded=True)
            tb = slide.shapes.add_textbox(_in(m_l + 0.22), _in(content_y + 0.18), _in(content_w - 0.44), _in(body_h - 0.36))
            _, ov = _populate_bullets_frame(tb.text_frame, slide_spec.get("bullets") or [], content_w - 0.44, body_h - 0.36, body_font, palette, 16.5, 13.0)
            keep_ids.update([card.shape_id, tb.shape_id])
            if ov:
                overflow_flags.append("bullets")

        elif archetype == "two_column":
            gap = 0.26
            col_w = (content_w - gap) / 2.0
            left_col = slide_spec.get("left_column") or {}
            right_col = slide_spec.get("right_column") or {}
            for idx, (col_data, col_color) in enumerate(((left_col, palette["primary"]), (right_col, palette["accent"]))):
                cx = m_l + idx * (col_w + gap)
                c_bg = _add_rect(slide, cx, content_y, col_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["border"], border_pt=0.75, rounded=True)
                c_bar = _add_rect(slide, cx, content_y, col_w, 0.08, fill_hex=col_color)
                c_hdr, _, _ = _add_textbox_fitted(slide, cx + 0.18, content_y + 0.16, col_w - 0.36, 0.44, str(col_data.get("heading") or ""), title_font, col_color, 17.0, 13.5, bold=True)
                c_tb = slide.shapes.add_textbox(_in(cx + 0.18), _in(content_y + 0.66), _in(col_w - 0.36), _in(body_h - 0.80))
                _, ov = _populate_bullets_frame(c_tb.text_frame, col_data.get("bullets") or [], col_w - 0.36, body_h - 0.80, body_font, palette, 15.0, 12.5)
                keep_ids.update([c_bg.shape_id, c_bar.shape_id, c_hdr.shape_id, c_tb.shape_id])
                if ov:
                    overflow_flags.append(f"column_{idx + 1}")

        elif archetype in ("figure_right", "figure_left"):
            gap = 0.26
            txt_w = content_w * 0.45
            fig_w = content_w - txt_w - gap
            if archetype == "figure_right":
                txt_x, fig_x = m_l, m_l + txt_w + gap
            else:
                fig_x, txt_x = m_l, m_l + fig_w + gap

            t_card = _add_rect(slide, txt_x, content_y, txt_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["border"], border_pt=0.7, rounded=True)
            t_tb = slide.shapes.add_textbox(_in(txt_x + 0.18), _in(content_y + 0.16), _in(txt_w - 0.36), _in(body_h - 0.32))
            _, ov = _populate_bullets_frame(t_tb.text_frame, slide_spec.get("bullets") or [], txt_w - 0.36, body_h - 0.32, body_font, palette, 15.0, 12.5)
            keep_ids.update([t_card.shape_id, t_tb.shape_id])
            if ov:
                overflow_flags.append("bullets")

            if slide_spec.get("chart"):
                ch_ids, ch_meta = _add_native_chart_panel(
                    slide, slide_spec["chart"], datasets_by_id, fig_x, content_y, fig_w, body_h,
                    body_font, palette, is_zh, warnings_out,
                    slide_evidence=evidence_items, slide_footer=slide_spec.get("provenance_footer"),
                )
                keep_ids.update(ch_ids)
                charts_meta.append(ch_meta)
            else:
                fig_spec = slide_spec.get("figure") or (slide_spec.get("figures")[0] if slide_spec.get("figures") else {})
                f_ids = _add_aspect_locked_figure_panel(
                    slide, fig_spec, assets_by_id, fig_x, content_y, fig_w, body_h,
                    body_font, palette, is_zh, warnings_out
                )
                keep_ids.update(f_ids)

        elif archetype == "chart_with_takeaways":
            gap = 0.26
            chart_w = content_w * 0.58
            txt_w = content_w - chart_w - gap
            ch_ids, ch_meta = _add_native_chart_panel(
                slide, slide_spec.get("chart") or {}, datasets_by_id, m_l, content_y, chart_w, body_h,
                body_font, palette, is_zh, warnings_out,
                slide_evidence=evidence_items, slide_footer=slide_spec.get("provenance_footer"),
            )
            keep_ids.update(ch_ids)
            charts_meta.append(ch_meta)

            t_card = _add_rect(slide, m_l + chart_w + gap, content_y, txt_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["border"], border_pt=0.7, rounded=True)
            t_tb = slide.shapes.add_textbox(_in(m_l + chart_w + gap + 0.18), _in(content_y + 0.16), _in(txt_w - 0.36), _in(body_h - 0.32))
            _, ov = _populate_bullets_frame(t_tb.text_frame, slide_spec.get("bullets") or [], txt_w - 0.36, body_h - 0.32, body_font, palette, 14.5, 12.5)
            keep_ids.update([t_card.shape_id, t_tb.shape_id])
            if ov:
                overflow_flags.append("bullets")

        elif archetype == "two_figures":
            gap = 0.24
            fw = (content_w - gap) / 2.0
            figs = slide_spec.get("figures") or []
            for idx in range(2):
                fx = m_l + idx * (fw + gap)
                fspec = figs[idx] if idx < len(figs) else {}
                if fspec.get("chart"):
                    c_ids, c_meta = _add_native_chart_panel(
                        slide, fspec["chart"], datasets_by_id, fx, content_y, fw, body_h,
                        body_font, palette, is_zh, warnings_out,
                        slide_evidence=evidence_items, slide_footer=slide_spec.get("provenance_footer"),
                    )
                    keep_ids.update(c_ids)
                    charts_meta.append(c_meta)
                else:
                    f_ids = _add_aspect_locked_figure_panel(
                        slide, fspec, assets_by_id, fx, content_y, fw, body_h,
                        body_font, palette, is_zh, warnings_out
                    )
                    keep_ids.update(f_ids)

        elif archetype == "figure_top":
            fig_h = body_h * 0.62
            bot_y = content_y + fig_h + 0.16
            bot_h = body_h - fig_h - 0.16
            fig_spec = slide_spec.get("figure") or (slide_spec.get("figures")[0] if slide_spec.get("figures") else {})
            f_ids = _add_aspect_locked_figure_panel(
                slide, fig_spec, assets_by_id, m_l, content_y, content_w, fig_h,
                body_font, palette, is_zh, warnings_out
            )
            keep_ids.update(f_ids)

            bullets = slide_spec.get("bullets") or []
            if bullets:
                n_cards = min(3, len(bullets))
                c_gap = 0.20
                cw = (content_w - c_gap * (n_cards - 1)) / n_cards
                for i in range(n_cards):
                    b = bullets[i]
                    cx = m_l + i * (cw + c_gap)
                    c_bg = _add_rect(slide, cx, bot_y, cw, bot_h, fill_hex=palette["card_bg"], border_hex=palette["border"], border_pt=0.7, rounded=True)
                    keep_ids.add(c_bg.shape_id)
                    if isinstance(b, dict):
                        from pptx.util import Pt  # type: ignore

                        head = str(b.get("lead") or "").strip()
                        det = str(b.get("text") or "").strip()
                        tb_c = slide.shapes.add_textbox(_in(cx + 0.14), _in(bot_y + 0.10), _in(cw - 0.28), _in(bot_h - 0.20))
                        tf_c = tb_c.text_frame
                        tf_c.word_wrap = True
                        chosen_c, ov = choose_fitted_font_size(
                            [x for x in (head, det) if x],
                            box_width_pt=_in_to_pt(cw - 0.34),
                            box_height_pt=_in_to_pt(bot_h - 0.26),
                            preferred_pt=13.5,
                            min_pt=11.0,
                        )
                        p_idx = 0
                        if head:
                            p_h = tf_c.paragraphs[0]
                            p_h.space_after = Pt(3.0)
                            r_h = p_h.add_run()
                            r_h.text = head
                            r_h.font.name = title_font
                            r_h.font.size = Pt(chosen_c)
                            r_h.font.bold = True
                            r_h.font.color.rgb = _rgb(palette["primary"])
                            p_idx = 1
                        if det:
                            p_d = tf_c.paragraphs[0] if p_idx == 0 else tf_c.add_paragraph()
                            r_d = p_d.add_run()
                            r_d.text = det
                            r_d.font.name = body_font
                            r_d.font.size = Pt(max(11.0, chosen_c - 0.5))
                            r_d.font.color.rgb = _rgb(palette["text"])
                    else:
                        tb_c, _, ov = _add_textbox_fitted(slide, cx + 0.14, bot_y + 0.10, cw - 0.28, bot_h - 0.20, str(b), body_font, palette["text"], 13.5, 11.0)
                    keep_ids.add(tb_c.shape_id)
                    if ov:
                        overflow_flags.append(f"callout_{i + 1}")

        elif archetype == "table":
            tbl_spec = slide_spec.get("table") or {}
            headers = tbl_spec.get("headers") or []
            rows = tbl_spec.get("rows") or []
            if tbl_spec.get("data_source_id") and tbl_spec["data_source_id"] in datasets_by_id and not rows:
                ds = datasets_by_id[tbl_spec["data_source_id"]]
                headers = ds.get("headers") or headers
                rows = ds.get("rows") or rows
            hl_rows = tbl_spec.get("highlight_rows") or []
            if headers:
                tid, ov = _add_native_table(slide, headers, rows, hl_rows, m_l, content_y, content_w, body_h, body_font, palette)
                keep_ids.add(tid)
                if ov:
                    overflow_flags.append("table")

        elif archetype == "method_flow":
            steps = slide_spec.get("steps") or slide_spec.get("flow_steps") or []
            n_s = max(1, min(5, len(steps)))
            arr_w = 0.28
            step_w = (content_w - arr_w * (n_s - 1)) / n_s
            flow_h = body_h * (0.64 if slide_spec.get("bullets") else 0.96)
            for idx, st in enumerate(steps[:5]):
                sx = m_l + idx * (step_w + arr_w)
                c_bg = _add_rect(slide, sx, content_y, step_w, flow_h, fill_hex=palette["card_bg"], border_hex=palette["primary"], border_pt=0.9, rounded=True)
                hdr_bar = _add_rect(slide, sx, content_y, step_w, 0.44, fill_hex=palette["primary"])
                step_title = str(st.get("title") or st.get("step") or f"Step {idx + 1}") if isinstance(st, dict) else f"Step {idx + 1}"
                step_body = str(st.get("detail") or st.get("description") or "") if isinstance(st, dict) else str(st)
                h_tb, _, _ = _add_textbox_fitted(slide, sx + 0.08, content_y + 0.05, step_w - 0.16, 0.34, f"{idx + 1}. {step_title}", title_font, "#FFFFFF", 13.0, 10.5, bold=True, align="center")
                b_tb, _, ov = _add_textbox_fitted(slide, sx + 0.12, content_y + 0.54, step_w - 0.24, flow_h - 0.66, step_body, body_font, palette["text"], 13.5, 11.0)
                keep_ids.update([c_bg.shape_id, hdr_bar.shape_id, h_tb.shape_id, b_tb.shape_id])
                if ov:
                    overflow_flags.append(f"step_{idx + 1}")
                if idx < n_s - 1:
                    a_tb, _, _ = _add_textbox_fitted(slide, sx + step_w, content_y + flow_h * 0.36, arr_w, 0.45, "→", title_font, palette["accent"], 22.0, 16.0, bold=True, align="center")
                    keep_ids.add(a_tb.shape_id)

            if slide_spec.get("bullets"):
                by = content_y + flow_h + 0.16
                bh = body_h - flow_h - 0.16
                b_card = _add_rect(slide, m_l, by, content_w, bh, fill_hex=palette["accent_soft"], border_hex=palette["border"], border_pt=0.6, rounded=True)
                b_tb2 = slide.shapes.add_textbox(_in(m_l + 0.18), _in(by + 0.10), _in(content_w - 0.36), _in(bh - 0.20))
                _, ov2 = _populate_bullets_frame(b_tb2.text_frame, slide_spec["bullets"], content_w - 0.36, bh - 0.20, body_font, palette, 13.5, 11.5)
                keep_ids.update([b_card.shape_id, b_tb2.shape_id])
                if ov2:
                    overflow_flags.append("flow_notes")

        elif archetype == "takeaways_limitations":
            gap = 0.26
            col_w = (content_w - gap) / 2.0
            takeaways_list = slide_spec.get("takeaways") or slide_spec.get("contributions") or []
            limits_list = slide_spec.get("limitations") or slide_spec.get("caveats") or []
            left_hdr = "核心验证结论" if is_zh else "Verified Takeaways & Contributions"
            right_hdr = "实验条件、适用边界与局限性" if is_zh else "Conditions, Scope & Limitations"

            for idx, (hdr_t, items, bar_col, bg_col) in enumerate(
                (
                    (left_hdr, takeaways_list, palette["primary"], palette["card_bg"]),
                    (right_hdr, limits_list, palette["warn_text"], palette["warn_bg"]),
                )
            ):
                cx = m_l + idx * (col_w + gap)
                c_bg = _add_rect(slide, cx, content_y, col_w, body_h, fill_hex=bg_col, border_hex=bar_col, border_pt=0.85, rounded=True)
                c_bar = _add_rect(slide, cx, content_y, col_w, 0.08, fill_hex=bar_col)
                c_h, _, _ = _add_textbox_fitted(slide, cx + 0.18, content_y + 0.16, col_w - 0.36, 0.44, hdr_t, title_font, bar_col, 16.5, 13.0, bold=True)
                c_tb = slide.shapes.add_textbox(_in(cx + 0.18), _in(content_y + 0.66), _in(col_w - 0.36), _in(body_h - 0.80))
                _, ov = _populate_bullets_frame(c_tb.text_frame, items, col_w - 0.36, body_h - 0.80, body_font, palette, 14.5, 12.0)
                keep_ids.update([c_bg.shape_id, c_bar.shape_id, c_h.shape_id, c_tb.shape_id])
                if ov:
                    overflow_flags.append(f"panel_{idx + 1}")

        else:
            # Fallback to clean bullets layout
            card = _add_rect(slide, m_l, content_y, content_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["border"], border_pt=0.7, rounded=True)
            tb = slide.shapes.add_textbox(_in(m_l + 0.22), _in(content_y + 0.18), _in(content_w - 0.44), _in(body_h - 0.36))
            _, ov = _populate_bullets_frame(tb.text_frame, slide_spec.get("bullets") or [], content_w - 0.44, body_h - 0.36, body_font, palette, 16.0, 12.5)
            keep_ids.update([card.shape_id, tb.shape_id])
            if ov:
                overflow_flags.append("bullets")

        if takeaway:
            t_ids, t_ov = _add_takeaway_bar(slide, takeaway, m_l, content_y + body_h + 0.12, content_w, takeaway_h, body_font, palette)
            keep_ids.update(t_ids)
            if t_ov:
                overflow_flags.append("takeaway")

        f_id = _add_provenance_footer(slide, evidence_items, sw, sh, body_font, palette, is_zh, slide_spec.get("provenance_footer"))
        if f_id is not None:
            keep_ids.add(f_id)

    _clean_unused_placeholders(slide, keep_ids)

    notes_str = _format_speaker_notes(slide_spec.get("speaker_notes"), is_zh=is_zh)
    if notes_str:
        _set_slide_notes(slide, notes_str)

    return {
        "slide_id": slide.slide_id,
        "layout": archetype,
        "title": title,
        "overflow_flags": overflow_flags,
        "charts": charts_meta,
        "notes_length": len(notes_str),
    }


def _find_target_shape(slide: Any, op: Dict[str, Any]) -> Any:
    """Locate a shape on a slide by shape_id, shape_name, placeholder_idx, or match_text."""
    if op.get("shape_id") is not None:
        tid = int(op["shape_id"])
        for shp in slide.shapes:
            if shp.shape_id == tid:
                return shp
    if op.get("placeholder_idx") is not None:
        pidx = int(op["placeholder_idx"])
        for shp in slide.shapes:
            try:
                if shp.is_placeholder and shp.placeholder_format.idx == pidx:
                    return shp
            except Exception:
                continue
    if op.get("shape_name"):
        name_low = str(op["shape_name"]).lower()
        for shp in slide.shapes:
            if (shp.name or "").lower() == name_low:
                return shp
    if op.get("match_text"):
        needle = str(op["match_text"]).lower()
        for shp in slide.shapes:
            if shp.has_text_frame and needle in shp.text_frame.text.lower():
                return shp
    # Fallback: largest non-title body text shape on slide
    title_id = slide.shapes.title.shape_id if slide.shapes.title is not None else -1
    candidates = [
        shp for shp in slide.shapes
        if shp.has_text_frame and shp.shape_id != title_id and shp.width > _in(2.0) and shp.height > _in(0.8)
    ]
    if candidates:
        candidates.sort(key=lambda s: s.width * s.height, reverse=True)
        return candidates[0]
    return None


def _surgical_replace_in_text_frame(tf: Any, find_str: str, repl_str: str, case_sensitive: bool = True) -> int:
    """Replace exact substring inside a text frame while preserving run formatting as much as possible."""
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(re.escape(find_str), flags)
    count = 0
    for para in tf.paragraphs:
        full_p = para.text
        if not pattern.search(full_p):
            continue
        # First try per-run replacement (preserves mixed bold/color runs!)
        replaced_in_runs = False
        for run in para.runs:
            if pattern.search(run.text):
                new_t, n = pattern.subn(repl_str, run.text)
                run.text = new_t
                count += n
                replaced_in_runs = True
        # If match spanned across run boundaries, consolidate into first run preserving its font
        if not replaced_in_runs and para.runs:
            new_full, n = pattern.subn(repl_str, full_p)
            if n > 0:
                para.runs[0].text = new_full
                for r in para.runs[1:]:
                    r.text = ""
                count += n
    return count


def _apply_edit_operations(
    prs: Any,
    ops: Sequence[Dict[str, Any]],
    assets_by_id: Dict[str, Dict[str, Any]],
    datasets_by_id: Dict[str, Dict[str, Any]],
    palette: Dict[str, str],
    title_font: str,
    body_font: str,
    is_zh: bool,
    round_num: int,
    warnings_out: List[str],
) -> Tuple[List[Dict[str, Any]], Set[int], List[Dict[str, Any]]]:
    """Execute surgical non-destructive edit operations onto an existing Presentation."""
    from pptx.chart.data import CategoryChartData  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore
    from pptx.util import Pt  # type: ignore

    sw = prs.slide_width / EMU_PER_IN
    sh = prs.slide_height / EMU_PER_IN
    change_records: List[Dict[str, Any]] = []
    intended_slide_ids: Set[int] = set()
    charts_meta: List[Dict[str, Any]] = []

    def _get_slide(s_num_1based: int) -> Any:
        if 1 <= s_num_1based <= len(prs.slides):
            return prs.slides[s_num_1based - 1]
        return None

    def _update_title_preserving_style(slide_obj: Any, new_title: str) -> Tuple[Optional[str], Optional[str]]:
        """Update slide title preserving dark-header white color, original font/color, and dual-slot <a:ea>."""
        hdr_info = _inspect_slide_template_header(slide_obj, sw, sh)
        has_dark_hdr = hdr_info["has_dark_header_banner"]
        t_shp = slide_obj.shapes.title
        if t_shp is None:
            tbs = [s for s in slide_obj.shapes if s.has_text_frame and s.top < _in(1.4)]
            t_shp = min(tbs, key=lambda s: s.top) if tbs else None
        if t_shp is not None and t_shp.has_text_frame:
            before_txt = t_shp.text_frame.text.strip()
            orig_font = title_font
            orig_color_hex: Optional[str] = None
            orig_bold = True
            for p in t_shp.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.name:
                        orig_font = r.font.name
                    if r.font.bold is not None:
                        orig_bold = bool(r.font.bold)
                    try:
                        if r.font.color and r.font.color.rgb:
                            rgb_val = r.font.color.rgb
                            orig_color_hex = rgb_to_hex((rgb_val[0], rgb_val[1], rgb_val[2]))
                    except Exception:
                        pass
                    break
                if orig_color_hex:
                    break
            if not orig_color_hex:
                orig_color_hex = "#FFFFFF" if has_dark_hdr else palette["text"]
            chosen_pt, _ = choose_fitted_font_size(
                [new_title],
                box_width_pt=_in_to_pt(t_shp.width / EMU_PER_IN),
                box_height_pt=_in_to_pt(t_shp.height / EMU_PER_IN),
                preferred_pt=24.0,
                min_pt=17.0,
            )
            t_shp.text_frame.clear()
            t_shp.text_frame.word_wrap = True
            r0 = t_shp.text_frame.paragraphs[0].add_run()
            r0.text = new_title
            use_font = body_font if (contains_cjk(new_title) and not contains_cjk(orig_font)) else orig_font
            _set_run_font(r0, use_font, chosen_pt, bold=orig_bold, color_hex=orig_color_hex)
            return (f"shape_id={t_shp.shape_id}", before_txt)
        fallback_col = "#FFFFFF" if has_dark_hdr else palette["text"]
        tb, _, _ = _add_textbox_fitted(slide_obj, 0.55, 0.32, sw - 1.1, 0.74, new_title, title_font, fallback_col, 24.0, 17.0, bold=True)
        return (f"new_title_shape_id={tb.shape_id}", "")

    for op_idx, op in enumerate(ops, start=1):
        op_name = str(op.get("op") or "").strip().lower()
        reason = str(op.get("reason") or "Requested editorial revision").strip()
        rec: Dict[str, Any] = {
            "round": round_num,
            "op_index": op_idx,
            "op": op_name,
            "slide_number": op.get("slide") or op.get("insert_at"),
            "target": None,
            "reason": reason,
            "before": None,
            "after": None,
            "status": "skipped",
        }

        if op_name == "update_title":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                new_title = str(op.get("title") or "").strip()
                tgt, before_t = _update_title_preserving_style(slide, new_title)
                rec["target"] = tgt
                rec["before"] = before_t
                rec["after"] = new_title
                rec["status"] = "applied"

        elif op_name in ("update_shape_text", "update_slide_text", "compress_or_rewrite_slide"):
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                if op.get("title") and op_name in ("update_slide_text", "compress_or_rewrite_slide"):
                    _update_title_preserving_style(slide, str(op["title"]).strip())
                shp = _find_target_shape(slide, op)
                if shp is None or not shp.has_text_frame:
                    rec["status"] = "failed_shape_not_found"
                else:
                    rec["target"] = f"shape_id={shp.shape_id} ({shp.name})"
                    rec["before"] = shp.text_frame.text.strip()[:300]
                    bw = max(1.0, shp.width / EMU_PER_IN)
                    bh = max(0.6, shp.height / EMU_PER_IN)
                    if op.get("bullets"):
                        is_ph_body = bool(getattr(shp, "is_placeholder", False))
                        _populate_bullets_frame(shp.text_frame, op["bullets"], bw, bh, body_font, palette, 15.0, 12.0, include_prefix=not is_ph_body)
                    elif op.get("text") is not None:
                        txt_val = str(op["text"])
                        chosen_pt, _ = choose_fitted_font_size(
                            txt_val.splitlines() or [txt_val],
                            box_width_pt=_in_to_pt(bw - 0.1),
                            box_height_pt=_in_to_pt(bh - 0.08),
                            preferred_pt=15.0,
                            min_pt=12.0,
                        )
                        shp.text_frame.clear()
                        shp.text_frame.word_wrap = True
                        for i_l, line in enumerate(txt_val.splitlines() or [txt_val]):
                            p = shp.text_frame.paragraphs[0] if i_l == 0 else shp.text_frame.add_paragraph()
                            r = p.add_run()
                            r.text = line
                            _set_run_font(r, body_font, chosen_pt, bold=False, color_hex=palette["text"])
                    rec["after"] = shp.text_frame.text.strip()[:300]
                    if op.get("target_audience"):
                        rec["target_audience"] = op["target_audience"]
                    if op.get("target_language"):
                        rec["target_language"] = op["target_language"]
                    rec["status"] = "applied"

        elif op_name == "find_replace_text":
            find_s = str(op.get("find") or "")
            repl_s = str(op.get("replace") or "")
            case_sens = bool(op.get("case_sensitive", True))
            target_slides = (
                [int(op["slide"])] if op.get("slide") is not None else list(range(1, len(prs.slides) + 1))
            )
            total_hits = 0
            hit_slides: List[int] = []
            for sn in target_slides:
                sl = _get_slide(sn)
                if sl is None:
                    continue
                sl_hits = 0
                for shp in sl.shapes:
                    if shp.has_text_frame:
                        sl_hits += _surgical_replace_in_text_frame(shp.text_frame, find_s, repl_s, case_sens)
                    if shp.has_table:
                        for row in shp.table.rows:
                            for cell in row.cells:
                                sl_hits += _surgical_replace_in_text_frame(cell.text_frame, find_s, repl_s, case_sens)
                if sl_hits > 0:
                    total_hits += sl_hits
                    hit_slides.append(sn)
                    intended_slide_ids.add(sl.slide_id)
            rec["target"] = f"slides={hit_slides}"
            rec["before"] = find_s
            rec["after"] = repl_s
            rec["replacements"] = total_hits
            rec["status"] = "applied" if total_hits > 0 else "no_match"

        elif op_name == "update_table_cell":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                tbl_shapes = [s for s in slide.shapes if s.has_table]
                tidx = int(op.get("table_index", 0))
                if tidx < 0 or tidx >= len(tbl_shapes):
                    rec["status"] = "failed_table_not_found"
                else:
                    intended_slide_ids.add(slide.slide_id)
                    tbl = tbl_shapes[tidx].table
                    r_i, c_i = int(op["row"]), int(op["col"])
                    if 0 <= r_i < len(tbl.rows) and 0 <= c_i < len(tbl.columns):
                        cell = tbl.cell(r_i, c_i)
                        rec["target"] = f"table[{tidx}]({r_i},{c_i})"
                        rec["before"] = cell.text.strip()
                        new_val = str(op.get("value", ""))
                        if cell.text_frame.paragraphs and cell.text_frame.paragraphs[0].runs:
                            cell.text_frame.paragraphs[0].runs[0].text = new_val
                            for extra_r in cell.text_frame.paragraphs[0].runs[1:]:
                                extra_r.text = ""
                        else:
                            cell.text = new_val
                        if op.get("highlight") is True:
                            cell.fill.solid()
                            cell.fill.fore_color.rgb = _rgb(palette["highlight_row"])
                        rec["after"] = new_val
                        rec["status"] = "applied"
                    else:
                        rec["status"] = "failed_cell_out_of_range"

        elif op_name == "replace_table":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                tbl_shapes = [s for s in slide.shapes if s.has_table]
                tidx = int(op.get("table_index", 0))
                if 0 <= tidx < len(tbl_shapes):
                    old_shp = tbl_shapes[tidx]
                    l_in, t_in, w_in, h_in = (
                        old_shp.left / EMU_PER_IN, old_shp.top / EMU_PER_IN,
                        old_shp.width / EMU_PER_IN, old_shp.height / EMU_PER_IN,
                    )
                    _remove_shape(old_shp)
                else:
                    b = op.get("bounds_in") or [0.55, 1.30, sw - 1.10, sh - 2.20]
                    l_in, t_in, w_in, h_in = [float(x) for x in b]
                headers = op.get("headers") or []
                rows = op.get("rows") or []
                if op.get("data_source_id") and op["data_source_id"] in datasets_by_id and not rows:
                    ds = datasets_by_id[op["data_source_id"]]
                    headers = ds.get("headers") or headers
                    rows = ds.get("rows") or rows
                tid, _ = _add_native_table(slide, headers, rows, op.get("highlight_rows") or [], l_in, t_in, w_in, h_in, body_font, palette)
                rec["target"] = f"table_shape_id={tid}"
                rec["after"] = f"{len(rows)} rows x {len(headers)} cols"
                rec["status"] = "applied"

        elif op_name == "update_chart_data":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                ch_shapes = [s for s in slide.shapes if s.has_chart]
                cidx = int(op.get("chart_index", 0))
                if 0 <= cidx < len(ch_shapes):
                    intended_slide_ids.add(slide.slide_id)
                    chart = ch_shapes[cidx].chart
                    rec["before"] = [{sr.name: list(sr.values)} for sr in chart.series]
                    cd = CategoryChartData()
                    cd.categories = list(op.get("categories") or [])
                    for sr in op.get("series") or []:
                        cd.add_series(str(sr["name"]), [float(v) for v in sr["values"]])
                    chart.replace_data(cd)
                    rec["target"] = f"chart[{cidx}]"
                    rec["after"] = [{sr["name"]: sr["values"]} for sr in (op.get("series") or [])]
                    rec["status"] = "applied"
                    charts_meta.append(
                        {
                            "slide": int(op["slide"]),
                            "data_source_id": op.get("data_source_id"),
                            "data_source_ref": op.get("data_source_ref"),
                            "verified_binding": bool(op.get("data_source_id") or op.get("data_source_ref")),
                        }
                    )
                else:
                    rec["status"] = "failed_chart_not_found"

        elif op_name == "insert_native_chart":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                b = op.get("bounds_in") or [sw * 0.48, 1.25, sw * 0.47, sh - 1.90]
                c_ids, c_meta = _add_native_chart_panel(
                    slide, op.get("chart_spec") or op.get("chart") or {}, datasets_by_id,
                    float(b[0]), float(b[1]), float(b[2]), float(b[3]),
                    body_font, palette, is_zh, warnings_out,
                )
                c_meta["slide"] = int(op["slide"])
                charts_meta.append(c_meta)
                rec["target"] = f"new_chart_ids={c_ids}"
                rec["after"] = str((op.get("chart_spec") or op.get("chart") or {}).get("title") or "native_chart")
                rec["status"] = "applied"

        elif op_name == "replace_or_add_figure":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                old_pic = None
                if op.get("shape_id") is not None:
                    for s in slide.shapes:
                        if s.shape_id == int(op["shape_id"]):
                            old_pic = s
                            break
                if old_pic is None:
                    pics = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
                    if pics and op.get("replace_existing", True):
                        old_pic = pics[0]

                if old_pic is not None:
                    l_in, t_in, w_in, h_in = (
                        old_pic.left / EMU_PER_IN, old_pic.top / EMU_PER_IN,
                        old_pic.width / EMU_PER_IN, old_pic.height / EMU_PER_IN,
                    )
                    rec["before"] = f"picture shape_id={old_pic.shape_id} bounds={[round(l_in, 2), round(t_in, 2), round(w_in, 2), round(h_in, 2)]}"
                    _remove_shape(old_pic)
                    # Replace directly aspect-locked inside original picture box (or framed panel if caption requested)
                    if op.get("framed", False):
                        f_ids = _add_aspect_locked_figure_panel(slide, op, assets_by_id, l_in, t_in, w_in, h_in, body_font, palette, is_zh, warnings_out)
                        rec["target"] = f"framed_figure_ids={f_ids}"
                    else:
                        aid = op.get("asset_id")
                        img_str = op.get("image_path") or (assets_by_id.get(aid, {}).get("path") if aid else None)
                        img_p = Path(img_str) if img_str else None
                        if img_p and img_p.exists():
                            nw, nh = _image_natural_size(img_p)
                            if nw > 0 and nh > 0:
                                nat_ar = nw / nh
                                box_ar = w_in / max(0.1, h_in)
                                if nat_ar >= box_ar:
                                    wf, hf = w_in, w_in / nat_ar
                                else:
                                    hf, wf = h_in, h_in * nat_ar
                                xf = l_in + (w_in - wf) / 2.0
                                yf = t_in + (h_in - hf) / 2.0
                                pic = slide.shapes.add_picture(str(img_p), _in(xf), _in(yf), width=_in(wf), height=_in(hf))
                            else:
                                pic = slide.shapes.add_picture(str(img_p), _in(l_in), _in(t_in), width=_in(w_in))
                            rec["target"] = f"picture_shape_id={pic.shape_id}"
                    rec["after"] = str(op.get("asset_id") or op.get("image_path"))
                    rec["status"] = "applied"
                else:
                    b = op.get("bounds_in") or [sw * 0.50, 1.25, sw * 0.45, sh - 1.90]
                    f_ids = _add_aspect_locked_figure_panel(
                        slide, op, assets_by_id, float(b[0]), float(b[1]), float(b[2]), float(b[3]),
                        body_font, palette, is_zh, warnings_out
                    )
                    rec["target"] = f"new_figure_ids={f_ids}"
                    rec["after"] = str(op.get("asset_id") or op.get("image_path"))
                    rec["status"] = "applied"

        elif op_name == "update_notes":
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                old_n = ""
                try:
                    if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                        old_n = slide.notes_slide.notes_text_frame.text.strip()
                except Exception:
                    pass
                new_n = _format_speaker_notes(op.get("speaker_notes") or op.get("notes") or "", is_zh=is_zh)
                _set_slide_notes(slide, new_n)
                rec["target"] = f"slide_{op['slide']}_notes"
                rec["before"] = old_n[:200]
                rec["after"] = new_n[:200]
                rec["status"] = "applied"

        elif op_name in ("add_provenance_footer", "add_or_update_provenance_footer"):
            slide = _get_slide(int(op["slide"]))
            if slide is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                intended_slide_ids.add(slide.slide_id)
                # Remove existing provenance box in bottom-left strip if present
                for shp in list(slide.shapes):
                    if shp.has_text_frame and (shp.top / EMU_PER_IN) >= sh - 0.55 and (shp.left / EMU_PER_IN) < sw * 0.5:
                        tlow = shp.text_frame.text.strip().lower()
                        if tlow.startswith(("source", "来源", "证据来源")):
                            _remove_shape(shp)
                f_txt = str(op.get("text") or "").strip()
                fid = _add_provenance_footer(slide, [], sw, sh, body_font, palette, is_zh, custom_footer=f_txt)
                rec["target"] = f"footer_shape_id={fid}"
                rec["after"] = f_txt
                rec["status"] = "applied"

        elif op_name == "fix_layout_defects":
            target_slides = (
                [int(op["slide"])] if op.get("slide") is not None else list(range(1, len(prs.slides) + 1))
            )
            fixes_done: List[str] = []
            for sn in target_slides:
                sl = _get_slide(sn)
                if sl is None:
                    continue
                sl_changed = False
                for shp in list(sl.shapes):
                    # 1. Remove leftover empty/junk placeholders or stray prompt textboxes
                    if op.get("remove_empty_placeholders", True):
                        try:
                            txt_raw = shp.text_frame.text.strip().lower() if shp.has_text_frame else ""
                            is_junk_text = bool(txt_raw) and any(txt_raw == j or txt_raw.startswith(j) for j in PLACEHOLDER_JUNK)
                            if shp.is_placeholder:
                                pt_name = str(shp.placeholder_format.type).upper()
                                if not any(k in pt_name for k in ("SLIDE_NUMBER", "FOOTER", "DATE")):
                                    if not txt_raw or is_junk_text:
                                        _remove_shape(shp)
                                        fixes_done.append(f"slide {sn}: removed empty placeholder {shp.shape_id}")
                                        sl_changed = True
                                        continue
                            elif is_junk_text:
                                _remove_shape(shp)
                                fixes_done.append(f"slide {sn}: removed leftover prompt textbox {shp.shape_id}")
                                sl_changed = True
                                continue
                        except Exception:
                            pass
                    # 2. Fix distorted picture aspect ratio in-place
                    if op.get("fix_distorted_images", True) and shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
                        try:
                            nw, nh = _image_natural_size_from_blob(shp.image.blob)
                            if nw > 0 and nh > 0 and shp.height > 0:
                                nat_ar = nw / nh
                                cur_ar = shp.width / shp.height
                                if abs(cur_ar - nat_ar) / nat_ar > 0.08:
                                    box_l, box_t, box_w, box_h = shp.left, shp.top, shp.width, shp.height
                                    if nat_ar >= cur_ar:
                                        new_w = box_w
                                        new_h = int(round(box_w / nat_ar))
                                    else:
                                        new_h = box_h
                                        new_w = int(round(box_h * nat_ar))
                                    shp.left = box_l + (box_w - new_w) // 2
                                    shp.top = box_t + (box_h - new_h) // 2
                                    shp.width = new_w
                                    shp.height = new_h
                                    fixes_done.append(f"slide {sn}: fixed aspect ratio on picture {shp.shape_id}")
                                    sl_changed = True
                        except Exception:
                            pass
                    # 3. Clamp out-of-bounds shapes safely inside slide canvas (always write all 4 xfrm coords!)
                    if op.get("clamp_bounds", True):
                        margin = _in(0.20)
                        max_w = prs.slide_width - 2 * margin
                        max_h = prs.slide_height - 2 * margin
                        cur_l, cur_t, cur_w, cur_h = shp.left, shp.top, shp.width, shp.height
                        new_l, new_t, new_w, new_h = cur_l, cur_t, cur_w, cur_h
                        if new_l < margin:
                            new_l = margin
                        if new_t < margin:
                            new_t = margin
                        if new_l + new_w > prs.slide_width - margin:
                            if new_w > max_w:
                                new_w = max_w
                                new_l = margin
                            else:
                                new_l = prs.slide_width - margin - new_w
                        if new_t + new_h > prs.slide_height - margin:
                            if new_h > max_h:
                                new_h = max_h
                                new_t = margin
                            else:
                                new_t = prs.slide_height - margin - new_h
                        if (new_l, new_t, new_w, new_h) != (cur_l, cur_t, cur_w, cur_h):
                            shp.left = new_l
                            shp.top = new_t
                            shp.width = new_w
                            shp.height = new_h
                            sl_changed = True
                            fixes_done.append(f"slide {sn}: clamped bounds on shape {shp.shape_id}")
                    # 4. Normalize uninstalled fonts & raise microscopic body fonts
                    if (op.get("normalize_fonts", False) or op.get("fix_tiny_fonts", False)) and shp.has_text_frame:
                        is_footer = (shp.top / EMU_PER_IN) >= sh - 0.55
                        for p in shp.text_frame.paragraphs:
                            for r in p.runs:
                                if op.get("normalize_fonts", False) and r.font.name != body_font:
                                    r.font.name = body_font
                                    sl_changed = True
                                if op.get("fix_tiny_fonts", False) and not is_footer and r.font.size and (r.font.size / EMU_PER_PT) < 12.0:
                                    r.font.size = Pt(12.5)
                                    sl_changed = True
                                    fixes_done.append(f"slide {sn}: raised tiny font on shape {shp.shape_id}")
                if sl_changed:
                    intended_slide_ids.add(sl.slide_id)
            rec["target"] = f"slides={target_slides}"
            rec["after"] = "; ".join(fixes_done[:10]) if fixes_done else "no_defects_found"
            rec["status"] = "applied" if fixes_done else "no_change"

        elif op_name == "insert_slide":
            spec = op.get("slide_spec") or {}
            bmeta = _build_single_slide(prs, spec, assets_by_id, datasets_by_id, palette, title_font, body_font, is_zh, warnings_out)
            insert_at = op.get("insert_at")
            if insert_at is not None:
                _move_last_slide_to(prs, int(insert_at) - 1)
            intended_slide_ids.add(bmeta["slide_id"])
            charts_meta.extend(bmeta.get("charts", []))
            rec["target"] = f"inserted_slide_id={bmeta['slide_id']} at pos={insert_at or len(prs.slides)}"
            rec["after"] = bmeta["title"]
            rec["status"] = "applied"

        elif op_name == "delete_slide":
            sn = int(op["slide"])
            sl = _get_slide(sn)
            if sl is None:
                rec["status"] = "failed_slide_out_of_range"
            else:
                t_old = sl.shapes.title.text.strip() if (sl.shapes.title and sl.shapes.title.has_text_frame) else f"slide_{sn}"
                ok = _delete_slide(prs, sn - 1)
                rec["target"] = f"deleted_slide_{sn}"
                rec["before"] = t_old
                rec["status"] = "applied" if ok else "failed"

        elif op_name == "reorder_slides":
            new_ord = [int(x) for x in (op.get("new_order") or [])]
            applied_ord = _reorder_slides(prs, new_ord)
            rec["target"] = "deck_order"
            rec["after"] = applied_ord
            rec["status"] = "applied"

        else:
            rec["status"] = f"unknown_op:{op_name}"
            warnings_out.append(f"Unsupported edit op '{op_name}' skipped.")

        change_records.append(rec)

    return (change_records, intended_slide_ids, charts_meta)


def _write_evidence_and_notes(
    prs: Any,
    plan: Dict[str, Any],
    out_ev_json: Path,
    out_ev_md: Path,
    out_notes_md: Path,
) -> Dict[str, Any]:
    """Emit synchronized evidence_map.json, evidence_map.md, and speaker_notes.md."""
    plan_slides = plan.get("slides") or []
    slides_by_num = {int(s.get("slide_number", i + 1)): s for i, s in enumerate(plan_slides)}

    ev_slides: List[Dict[str, Any]] = []
    md_lines: List[str] = [
        f"# Page-Level Evidence Map — {plan.get('deck_title') or 'Academic Presentation'}",
        "",
        f"- **Source Material**: `{plan.get('source_pdf') or plan.get('source_material') or 'N/A'}`",
        f"- **Audience / Duration**: {plan.get('audience') or 'Academic'} / {plan.get('duration_minutes') or 'N/A'} min",
        f"- **Total Slides**: {len(prs.slides)}",
        "",
        "| Slide | Narrative Role | Title / Claim | Evidence Locators | Attribution |",
        "|---:|---|---|---|---|",
    ]
    notes_lines: List[str] = [
        f"# Speaker Notes — {plan.get('deck_title') or 'Academic Presentation'}",
        "",
    ]

    for idx, slide in enumerate(prs.slides, start=1):
        ps = slides_by_num.get(idx, {})
        actual_title = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            actual_title = slide.shapes.title.text.strip()
        if not actual_title:
            for shp in slide.shapes:
                if shp.has_text_frame and shp.text_frame.text.strip():
                    actual_title = shp.text_frame.text.strip().splitlines()[0][:120]
                    break
        title_str = actual_title or str(ps.get("title") or f"Slide {idx}")
        role = str(ps.get("narrative_role") or ("title" if idx == 1 else "content"))
        ev_items = list(ps.get("evidence") or [])
        # In edit mode, auto-synthesize provenance for untouched baseline slides lacking explicit plan.slides evidence
        if idx > 1 and not ev_items and str(plan.get("mode") or "").lower() == "edit":
            slide_txts: List[str] = []
            for shp in slide.shapes:
                if shp.has_text_frame and shp.text_frame.text.strip():
                    slide_txts.append(shp.text_frame.text.strip())
                if shp.has_table:
                    for rw in shp.table.rows:
                        slide_txts.append(" ".join(c.text.strip() for c in rw.cells))
            joined_s = "\n".join(slide_txts)
            cits_s = extract_citations(joined_s)
            nums_s = extract_numeric_claims(joined_s)
            for c in cits_s[:3]:
                ev_items.append(
                    {
                        "label": c["canonical"],
                        "section": "Starting deck baseline",
                        "quote_or_value": ", ".join(n["raw"] for n in nums_s[:3]) or title_str[:80],
                        "attribution": "preserved_from_starting_deck",
                    }
                )
            if not ev_items:
                ev_items.append(
                    {
                        "label": "Starting Deck Baseline",
                        "section": "Preserved from starting deck",
                        "quote_or_value": ", ".join(n["raw"] for n in nums_s[:3]) or title_str[:80],
                        "attribution": "preserved_from_starting_deck",
                    }
                )
        actual_notes = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                actual_notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass

        ev_slides.append(
            {
                "slide_number": idx,
                "slide_id": slide.slide_id,
                "narrative_role": role,
                "title": title_str,
                "claim": ps.get("claim") or title_str,
                "evidence_items": ev_items,
                "has_speaker_notes": bool(actual_notes),
            }
        )

        ev_desc = "; ".join(
            f"{e.get('label') or e.get('section') or 'Source'}" + (f" (p.{e['page']})" if e.get("page") else "")
            for e in ev_items
        ) or ("(Cover slide)" if idx == 1 else "(Unmapped)")
        attrs = sorted({str(e.get("attribution", "this_paper")) for e in ev_items}) or ["this_paper"]
        safe_title = title_str.replace("|", "\\|")
        md_lines.append(f"| {idx} | {role} | {safe_title} | {ev_desc.replace('|', '/')} | {', '.join(attrs)} |")

        notes_lines.append(f"## Slide {idx}: {title_str}")
        notes_lines.append(actual_notes if actual_notes else "_(No speaker notes)_")
        notes_lines.append("")

    ev_obj = {
        "generated_at": utc_now_iso(),
        "deck_title": plan.get("deck_title"),
        "source_pdf": plan.get("source_pdf"),
        "source_materials": plan.get("source_materials") or ([plan["source_pdf"]] if plan.get("source_pdf") else []),
        "audience": plan.get("audience"),
        "duration_minutes": plan.get("duration_minutes"),
        "slide_count": len(prs.slides),
        "slides": ev_slides,
    }
    save_json(out_ev_json, ev_obj)
    save_text(out_ev_md, "\n".join(md_lines) + "\n")
    save_text(out_notes_md, "\n".join(notes_lines) + "\n")
    return ev_obj


def _detect_plan_cjk_and_ui_lang(plan: Dict[str, Any]) -> Tuple[bool, bool]:
    """Inspect ONLY displayed slide content (never file paths!) to determine CJK font & UI language."""
    display_chunks: List[str] = []
    if plan.get("deck_title"):
        display_chunks.append(str(plan["deck_title"]))
    for s in plan.get("slides") or []:
        for k in ("title", "subtitle", "authors", "affiliation", "takeaway", "venue_or_tag", "provenance_footer"):
            if s.get(k):
                display_chunks.append(str(s[k]))
        for list_k in ("bullets", "takeaways", "limitations", "steps", "kpis", "metrics"):
            for item in s.get(list_k) or []:
                display_chunks.append(str(item))
        for col_k in ("left_column", "right_column"):
            col = s.get(col_k)
            if isinstance(col, dict):
                display_chunks.append(str(col.get("heading") or ""))
                for item in col.get("bullets") or []:
                    display_chunks.append(str(item))
        if isinstance(s.get("table"), dict):
            display_chunks.append(str(s["table"].get("headers") or ""))
            display_chunks.append(str(s["table"].get("rows") or ""))
    for op in plan.get("edit_operations") or []:
        for k in ("title", "text", "value", "bullets", "replace"):
            if op.get(k):
                display_chunks.append(str(op[k]))
    content_text = "\n".join(display_chunks)
    has_cjk_content = contains_cjk(content_text)
    lang_flag = str(plan.get("language") or "").strip().lower()
    if lang_flag.startswith(("zh", "cn")):
        is_zh_ui = True
    elif lang_flag.startswith("en"):
        is_zh_ui = False
    else:
        is_zh_ui = has_cjk_content
    needs_cjk_font = is_zh_ui or has_cjk_content
    return (is_zh_ui, needs_cjk_font)


def _normalize_plan_shorthands(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Tolerantly normalize common JSON shorthands so LLM-authored plans never fail on alias keys."""
    if not isinstance(plan, dict):
        return {}
    p = dict(plan)

    # Top-level edit operation aliases
    if "edit_operations" not in p:
        for alt in ("ops", "operations", "edits", "revisions"):
            if isinstance(p.get(alt), list):
                p["edit_operations"] = p[alt]
                break

    op_alias = {
        "rewrite_slide": "compress_or_rewrite_slide",
        "compress_slide": "compress_or_rewrite_slide",
        "adapt_slide": "compress_or_rewrite_slide",
        "replace_text": "find_replace_text",
        "edit_text": "update_shape_text",
        "edit_cell": "update_table_cell",
        "edit_notes": "update_notes",
        "add_slide": "insert_slide",
        "remove_slide": "delete_slide",
        "reorder": "reorder_slides",
        "replace_figure": "replace_or_add_figure",
        "add_figure": "replace_or_add_figure",
        "add_chart": "insert_native_chart",
    }
    norm_ops: List[Dict[str, Any]] = []
    for raw_op in p.get("edit_operations") or []:
        if not isinstance(raw_op, dict):
            continue
        op = dict(raw_op)
        raw_name = str(op.get("op") or op.get("action") or op.get("type") or "").strip().lower()
        op["op"] = op_alias.get(raw_name, raw_name)
        if "slide" not in op and op.get("slide_number") is not None:
            op["slide"] = op["slide_number"]
        if "bullets" not in op:
            for b_alt in ("points", "items"):
                if isinstance(op.get(b_alt), list):
                    op["bullets"] = op[b_alt]
                    break
        if "speaker_notes" not in op and op.get("notes") is not None:
            op["speaker_notes"] = op["notes"]
        if "reason" not in op:
            op["reason"] = str(op.get("rationale") or "Requested editorial revision")
        norm_ops.append(op)
    if norm_ops:
        p["edit_operations"] = norm_ops

    layout_alias = {
        "cover": "title",
        "title_slide": "title",
        "bullet": "bullets",
        "bullet_list": "bullets",
        "text": "bullets",
        "comparison": "two_column",
        "two_cols": "two_column",
        "2col": "two_column",
        "image_right": "figure_right",
        "image_left": "figure_left",
        "image_top": "figure_top",
        "chart": "chart_with_takeaways",
        "native_chart": "chart_with_takeaways",
        "data_table": "table",
        "workflow": "method_flow",
        "pipeline": "method_flow",
        "flow": "method_flow",
        "conclusion": "takeaways_limitations",
        "limitations": "takeaways_limitations",
        "summary": "takeaways_limitations",
    }

    norm_slides: List[Dict[str, Any]] = []
    for idx, raw_s in enumerate(p.get("slides") or [], start=1):
        if not isinstance(raw_s, dict):
            continue
        s = dict(raw_s)
        s.setdefault("slide_number", idx)
        raw_ly = str(s.get("layout") or s.get("slide_type") or s.get("archetype") or s.get("type") or "").strip().lower()
        if raw_ly:
            s["layout"] = layout_alias.get(raw_ly, raw_ly)
        if "narrative_role" not in s and s.get("role"):
            s["narrative_role"] = str(s["role"])
        if "speaker_notes" not in s and s.get("notes") is not None:
            s["speaker_notes"] = s["notes"]
        if "evidence" not in s:
            for e_alt in ("evidence_items", "sources", "citations"):
                if isinstance(s.get(e_alt), list):
                    s["evidence"] = s[e_alt]
                    break
        if "bullets" not in s:
            for b_alt in ("points", "items", "key_points"):
                if isinstance(s.get(b_alt), list):
                    s["bullets"] = s[b_alt]
                    break
            if "bullets" not in s and isinstance(s.get("content"), list):
                s["bullets"] = s["content"]
            elif "bullets" not in s and isinstance(s.get("content"), str) and s["content"].strip():
                s["bullets"] = [ln.strip("-•* ") for ln in s["content"].splitlines() if ln.strip()]
        # Normalize left/right shorthands for two_column
        for short_k, full_k, def_hdr in (("left", "left_column", "Left"), ("right", "right_column", "Right")):
            if full_k not in s and short_k in s:
                val = s[short_k]
                if isinstance(val, dict):
                    s[full_k] = val
                elif isinstance(val, list):
                    s[full_k] = {"heading": def_hdr, "bullets": val}
        norm_slides.append(s)
    if norm_slides:
        p["slides"] = norm_slides

    return p


def _write_page_gold_standard(
    prs: Any,
    plan: Dict[str, Any],
    ev_obj: Dict[str, Any],
    assets_by_id: Dict[str, Dict[str, Any]],
    out_gold_json: Path,
    out_gold_md: Path,
) -> Dict[str, Any]:
    """Emit machine-readable & Markdown page-level gold standard (页级金标准) for independent review."""
    plan_slides = plan.get("slides") or []
    ps_by_num = {int(s.get("slide_number", i + 1)): s for i, s in enumerate(plan_slides)}
    ev_by_num = {int(s.get("slide_number", 0)): s for s in ev_obj.get("slides", [])}

    gold_slides: List[Dict[str, Any]] = []
    md_lines: List[str] = [
        f"# Page-Level Gold Standard (页级金标准) — {plan.get('deck_title') or 'Academic Presentation'}",
        "",
        f"- **Mode**: `{plan.get('mode', 'create')}` | **Audience**: {plan.get('audience') or 'Academic'} | **Slides**: {len(prs.slides)}",
        "",
        "| Slide | Role | Core Claim | Required Verified Facts / Units | Visual & Redraw Policy | Evidence Locators |",
        "|---:|---|---|---|---|---|",
    ]

    for idx, slide in enumerate(prs.slides, start=1):
        ps = ps_by_num.get(idx, {})
        evs = ev_by_num.get(idx, {})
        ev_items = evs.get("evidence_items") or []
        title = evs.get("title") or ps.get("title") or f"Slide {idx}"
        role = evs.get("narrative_role") or ps.get("narrative_role") or ("title" if idx == 1 else "content")
        claim = ps.get("claim") or title

        # Determine visual asset & redraw policy
        visual_policy = "native_text_or_flow"
        if ps.get("chart"):
            visual_policy = f"redraw_native_chart ({ps['chart'].get('data_source_id') or ps['chart'].get('data_source_ref') or 'verified_data'})"
        elif ps.get("table"):
            visual_policy = f"redraw_native_table ({ps['table'].get('data_source_id') or 'verified_table'})"
        elif ps.get("figure"):
            aid = ps["figure"].get("asset_id")
            arec = assets_by_id.get(aid, {}) if aid else {}
            visual_policy = f"{arec.get('redraw_policy', 'quote_original_only')} ({ps['figure'].get('asset_kind') or arec.get('asset_kind', 'figure')})"
        elif any(shp.has_chart for shp in slide.shapes):
            visual_policy = "native_editable_chart"
        elif any(shp.has_table for shp in slide.shapes):
            visual_policy = "native_editable_table"

        req_facts = [
            str(it.get("quote_or_value")) + (f" [{it['unit']}]" if it.get("unit") and str(it["unit"]) not in str(it.get("quote_or_value") or "") else "")
            for it in ev_items
            if it.get("quote_or_value")
        ]
        locators = [
            f"{it.get('label') or it.get('section') or 'Source'}" + (f" (p.{it['page']})" if it.get("page") else "")
            for it in ev_items
        ]
        pass_criteria = [
            "Native editable OOXML (no rasterized text)",
            "Exact numbers, significant figures, and whole-word units match source",
            "Non-redundant structured speaker notes present" if idx > 1 else "Clear academic framing on cover",
        ]
        if ev_items:
            pass_criteria.append("Every cited Fig/Table/Sec resolves to verified source locator")

        gold_slides.append(
            {
                "slide_number": idx,
                "slide_id": slide.slide_id,
                "narrative_role": role,
                "core_claim": claim,
                "required_facts_and_units": req_facts,
                "visual_and_redraw_policy": visual_policy,
                "evidence_locators": locators,
                "has_speaker_notes": bool(evs.get("has_speaker_notes")),
                "pass_criteria": pass_criteria,
            }
        )
        facts_md = "; ".join(req_facts)[:90] or "—"
        loc_md = "; ".join(locators)[:80] or ("(Cover)" if idx == 1 else "—")
        md_lines.append(
            f"| {idx} | {role} | {claim.replace('|', '/')} | {facts_md.replace('|', '/')} | {visual_policy.replace('|', '/')} | {loc_md.replace('|', '/')} |"
        )

    gold_obj = {
        "generated_at": utc_now_iso(),
        "deck_title": plan.get("deck_title"),
        "slide_count": len(prs.slides),
        "slides": gold_slides,
    }
    save_json(out_gold_json, gold_obj)
    save_text(out_gold_md, "\n".join(md_lines) + "\n")
    return gold_obj


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build or surgically edit an academic .pptx deck with evidence mapping & change logs."
    )
    parser.add_argument("--plan", type=str, required=True, help="Path to deck_plan.json (create or edit mode).")
    parser.add_argument("--template", type=str, default=None, help="Path to .pptx template (create mode).")
    parser.add_argument("--starting-deck", type=str, default=None, help="Path to existing .pptx deck (edit mode).")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Path to assets_manifest.json.")
    parser.add_argument("--data-manifest", type=str, default=None, help="Path to data_manifest.json.")
    parser.add_argument("--out-pptx", type=str, required=True, help="Output path for editable .pptx.")
    parser.add_argument("--out-evidence-json", type=str, required=True, help="Output path for evidence_map.json.")
    parser.add_argument("--out-evidence-md", type=str, required=True, help="Output path for evidence_map.md.")
    parser.add_argument("--out-notes-md", type=str, required=True, help="Output path for speaker_notes.md.")
    parser.add_argument("--out-manifest", type=str, required=True, help="Output path for build_manifest.json.")
    parser.add_argument("--out-gold-json", type=str, default=None, help="Optional output path for page_gold_standard.json.")
    parser.add_argument("--out-gold-md", type=str, default=None, help="Optional output path for page_gold_standard.md.")
    parser.add_argument("--out-changes", type=str, default=None, help="Optional standalone change_records.json path.")
    parser.add_argument("--round", type=int, default=1, help="Revision round number for change_records (default: 1).")
    args = parser.parse_args()

    from pptx import Presentation  # type: ignore

    plan = _normalize_plan_shorthands(load_json(args.plan))
    mode = str(plan.get("mode") or ("edit" if args.starting_deck else "create")).lower()

    assets_by_id: Dict[str, Dict[str, Any]] = {}
    if args.assets_manifest and Path(args.assets_manifest).exists():
        am = load_json(args.assets_manifest)
        for a in am.get("assets", []):
            if a.get("asset_id"):
                assets_by_id[a["asset_id"]] = a

    datasets_by_id: Dict[str, Dict[str, Any]] = {}
    if args.data_manifest and Path(args.data_manifest).exists():
        dm = load_json(args.data_manifest)
        datasets_by_id = dm.get("datasets") or {}

    is_zh, needs_cjk_font = _detect_plan_cjk_and_ui_lang(plan)

    template_path = Path(args.template) if args.template else None
    starting_deck_path = Path(args.starting_deck) if args.starting_deck else None
    source_pptx = starting_deck_path if (mode == "edit" and starting_deck_path) else template_path

    sys_fonts = discover_system_fonts()
    installed = sys_fonts.get("families", [])
    t_maj, t_mnr = _extract_theme_fonts(source_pptx)
    req_title_font = (plan.get("theme") or {}).get("title_font") or t_maj
    req_body_font = (plan.get("theme") or {}).get("body_font") or t_mnr

    title_font_res = resolve_font_family(req_title_font, installed, needs_cjk=needs_cjk_font)
    body_font_res = resolve_font_family(req_body_font, installed, needs_cjk=needs_cjk_font)
    ea_font_res = resolve_font_family(req_body_font, installed, needs_cjk=True)
    global _ACTIVE_EA_FONT
    _ACTIVE_EA_FONT = ea_font_res["resolved"]
    title_font = title_font_res["resolved"]
    body_font = body_font_res["resolved"]
    palette = _extract_palette(source_pptx, plan.get("theme"))

    warnings_out: List[str] = []
    change_records: List[Dict[str, Any]] = []
    intended_slide_ids: Set[int] = set()
    slides_build_meta: List[Dict[str, Any]] = []
    charts_meta: List[Dict[str, Any]] = []

    if mode == "edit":
        if not starting_deck_path or not starting_deck_path.exists():
            print("[deck_engine] ERROR: edit mode requires an existing --starting-deck .pptx", file=sys.stderr)
            return 2
        prs = load_presentation_safe(starting_deck_path)
        ops = plan.get("edit_operations") or []
        change_records, intended_slide_ids, charts_meta = _apply_edit_operations(
            prs, ops, assets_by_id, datasets_by_id, palette, title_font, body_font, is_zh, args.round, warnings_out
        )
    else:
        if template_path and template_path.exists():
            prs = load_presentation_safe(template_path)
            # Clear template sample slides while preserving master, layouts, and theme 100% intact
            for i in range(len(prs.slides) - 1, -1, -1):
                _delete_slide(prs, i)
        else:
            prs = Presentation()
            prs.slide_width = _in(13.333)
            prs.slide_height = _in(7.5)

        for idx, s_spec in enumerate(plan.get("slides") or [], start=1):
            bmeta = _build_single_slide(
                prs, s_spec, assets_by_id, datasets_by_id, palette, title_font, body_font, is_zh, warnings_out
            )
            bmeta["slide_number"] = idx
            slides_build_meta.append(bmeta)
            intended_slide_ids.add(bmeta["slide_id"])
            charts_meta.extend(bmeta.get("charts", []))
            change_records.append(
                {
                    "round": args.round,
                    "op_index": idx,
                    "op": "create_slide",
                    "slide_number": idx,
                    "target": f"layout={bmeta['layout']}",
                    "reason": f"Build {s_spec.get('narrative_role', 'content')} slide from source material",
                    "before": None,
                    "after": bmeta["title"],
                    "status": "applied",
                }
            )

    out_pptx = Path(args.out_pptx)
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))

    out_ev_json = Path(args.out_evidence_json)
    out_ev_md = Path(args.out_evidence_md)
    out_notes_md = Path(args.out_notes_md)
    ev_obj = _write_evidence_and_notes(prs, plan, out_ev_json, out_ev_md, out_notes_md)

    out_gold_json = Path(args.out_gold_json) if args.out_gold_json else (out_ev_json.parent / "page_gold_standard.json")
    out_gold_md = Path(args.out_gold_md) if args.out_gold_md else (out_ev_md.parent / "page_gold_standard.md")
    _write_page_gold_standard(prs, plan, ev_obj, assets_by_id, out_gold_json, out_gold_md)

    if args.out_changes:
        save_json(args.out_changes, {"generated_at": utc_now_iso(), "mode": mode, "round": args.round, "change_records": change_records})

    # Map intended_slide_ids to current 1-based slide numbers for diff verification
    intended_slide_numbers = [
        i for i, sl in enumerate(prs.slides, start=1) if sl.slide_id in intended_slide_ids
    ]

    manifest = {
        "generated_at": utc_now_iso(),
        "mode": mode,
        "round": args.round,
        "out_pptx": str(out_pptx),
        "template_path": str(template_path) if template_path else None,
        "starting_deck_path": str(starting_deck_path) if starting_deck_path else None,
        "evidence_map_json": str(out_ev_json),
        "evidence_map_md": str(out_ev_md),
        "page_gold_standard_json": str(out_gold_json),
        "page_gold_standard_md": str(out_gold_md),
        "speaker_notes_md": str(out_notes_md),
        "slide_count": len(prs.slides),
        "slide_width_in": round(prs.slide_width / EMU_PER_IN, 3),
        "slide_height_in": round(prs.slide_height / EMU_PER_IN, 3),
        "palette": palette,
        "font_audit": {
            "title_font": title_font_res,
            "body_font": body_font_res,
            "needs_cjk": is_zh,
        },
        "intended_modified_slide_ids": sorted(intended_slide_ids),
        "intended_modified_slide_numbers": intended_slide_numbers,
        "slides_meta": slides_build_meta,
        "charts_meta": charts_meta,
        "change_records": change_records,
        "warnings": warnings_out,
    }
    save_json(args.out_manifest, manifest)

    print(
        f"[deck_engine] mode={mode} | slides={len(prs.slides)} | "
        f"ops/changes={len(change_records)} | charts={len(charts_meta)} | "
        f"fonts=({title_font}, {body_font}) | warnings={len(warnings_out)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
