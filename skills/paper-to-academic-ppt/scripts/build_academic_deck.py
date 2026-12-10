#!/usr/bin/env python3
"""Template-faithful, evidence-linked Academic PPTX Builder (create & edit modes).

Consumes a structured deck_plan.json (+ optional .pptx template or starting deck
+ optional assets_manifest.json) and produces:
  - Fully editable native .pptx with speaker notes
  - evidence_map.json & evidence_map.md (page-level provenance)
  - speaker_notes.md (standalone presenter script)
  - build_manifest.json (fonts, layout decisions, overflow flags, change_records)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    choose_fitted_font_size,
    contains_cjk,
    contrast_ratio,
    discover_system_fonts,
    estimate_wrapped_lines,
    extract_citations,
    hex_to_rgb,
    load_json,
    load_presentation_safe,
    relative_luminance,
    resolve_font_family,
    rgb_to_hex,
    save_json,
    save_text,
)

# Module-level resolved East Asian font for dual-slot <a:latin> + <a:ea> XML
_ACTIVE_EA_FONT: Optional[str] = None

ROLE_EYEBROWS_EN = {
    "motivation": "PROBLEM & MOTIVATION",
    "gap": "RESEARCH GAP",
    "agenda": "PRESENTATION OUTLINE",
    "method_overview": "METHODOLOGY OVERVIEW",
    "method_detail": "TECHNICAL MECHANISM",
    "setup": "EXPERIMENTAL PROTOCOL",
    "main_result": "QUANTITATIVE RESULTS",
    "ablation_or_analysis": "ABLATION & ANALYSIS",
    "comparison": "COMPARATIVE BENCHMARK",
    "limitations": "TAKEAWAYS & LIMITATIONS",
    "conclusion": "CONCLUSIONS & BOUNDARIES",
}

ROLE_EYEBROWS_ZH = {
    "motivation": "研究背景与动机",
    "gap": "研究缺口",
    "agenda": "汇报提纲",
    "method_overview": "核心方法框架",
    "method_detail": "关键技术机制",
    "setup": "实验设置与条件",
    "main_result": "核心定量结果",
    "ablation_or_analysis": "消融与机制分析",
    "comparison": "基线横向对比",
    "limitations": "核心结论与局限",
    "conclusion": "总结与适用边界",
}

EMU_PER_IN = 914400
EMU_PER_PT = 12700

ASSET_KIND_BADGES = {
    "experimental_plot": "Experimental Data",
    "schematic_diagram": "Schematic",
    "table_image": "Table (Image)",
    "equation_image": "Equation",
    "microscopy_or_photo": "Microscopy / Photo",
    "mixed_schematic_and_data": "Schematic + Data",
    "other": "Figure",
}

ASSET_KIND_BADGES_ZH = {
    "experimental_plot": "实验数据",
    "schematic_diagram": "原理示意图",
    "table_image": "表格(图)",
    "equation_image": "公式",
    "microscopy_or_photo": "显微/实拍图",
    "mixed_schematic_and_data": "示意+数据",
    "other": "图表",
}


def _in(val: float) -> int:
    return int(round(val * EMU_PER_IN))


def _pt_to_in(pt_val: float) -> float:
    return pt_val / 72.0


def _in_to_pt(in_val: float) -> float:
    return in_val * 72.0


def _rgb(color_hex: str) -> Any:
    from pptx.dml.color import RGBColor  # type: ignore

    r, g, b = hex_to_rgb(color_hex)
    return RGBColor(r, g, b)


def _delete_slide(prs: Any, slide_index: int) -> None:
    """Safely remove a slide from a Presentation including its XML relationship."""
    sld_id_lst = prs.slides._sldIdLst
    sld_ids = list(sld_id_lst)
    if slide_index < 0 or slide_index >= len(sld_ids):
        return
    sld_id = sld_ids[slide_index]
    r_id = sld_id.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    if r_id:
        try:
            prs.part.drop_rel(r_id)
        except Exception:
            pass
    sld_id_lst.remove(sld_id)


def _reorder_slides(prs: Any, new_order_1based: Sequence[int]) -> None:
    """Reorder slides using 1-based indices of existing slides."""
    sld_id_lst = prs.slides._sldIdLst
    sld_ids = list(sld_id_lst)
    n = len(sld_ids)
    valid = [i - 1 for i in new_order_1based if 1 <= i <= n]
    # Append any omitted indices in original order to prevent accidental data loss
    for idx in range(n):
        if idx not in valid:
            valid.append(idx)
    ordered_elems = [sld_ids[i] for i in valid]
    for el in sld_ids:
        sld_id_lst.remove(el)
    for el in ordered_elems:
        sld_id_lst.append(el)


def _remove_shape(shape: Any) -> None:
    """Remove a shape (e.g., unused placeholder) cleanly from a slide XML tree."""
    try:
        sp = shape._element
        parent = sp.getparent()
        if parent is not None:
            parent.remove(sp)
    except Exception:
        pass


def _extract_palette(template_path: Optional[Path], plan_theme: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Derive a harmonious, high-contrast academic color palette from template theme or defaults."""
    palette = {
        "bg": "#FFFFFF",
        "text": "#1E293B",
        "muted": "#475569",
        "primary": "#1D4ED8",
        "accent": "#0F766E",
        "accent_soft": "#EFF6FF",
        "card_bg": "#F8FAFC",
        "border": "#CBD5E1",
        "highlight_row": "#DBEAFE",
        "warn_bg": "#FEF3C7",
        "warn_text": "#92400E",
    }

    if template_path and template_path.exists():
        # Reuse theme parser from inspect script logic via zipfile
        import xml.etree.ElementTree as ET
        import zipfile

        try:
            with zipfile.ZipFile(template_path, "r") as zf:
                tfiles = [n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n)]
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
                    if cs.get("accent1"):
                        palette["primary"] = cs["accent1"]
                    if cs.get("accent2"):
                        palette["accent"] = cs["accent2"]
                    elif cs.get("dk2"):
                        palette["accent"] = cs["dk2"]
                    if cs.get("lt2"):
                        palette["card_bg"] = cs["lt2"]
        except Exception:
            pass

    if isinstance(plan_theme, dict):
        for k in list(palette.keys()):
            if plan_theme.get(k):
                palette[k] = str(plan_theme[k])

    # Ensure primary text has >= 4.5 contrast against bg
    bg_rgb = hex_to_rgb(palette["bg"])
    txt_rgb = hex_to_rgb(palette["text"])
    if contrast_ratio(bg_rgb, txt_rgb) < 4.5:
        palette["text"] = "#0F172A" if contrast_ratio(bg_rgb, (15, 23, 42)) > 4.5 else "#F8FAFC"

    # Compute subtle soft accent & highlight row blended toward bg
    pr, pg, pb = hex_to_rgb(palette["primary"])
    br, bg_g, bb = hex_to_rgb(palette["bg"])
    palette["accent_soft"] = rgb_to_hex(
        (int(br * 0.90 + pr * 0.10), int(bg_g * 0.90 + pg * 0.10), int(bb * 0.90 + pb * 0.10))
    )
    palette["highlight_row"] = rgb_to_hex(
        (int(br * 0.84 + pr * 0.16), int(bg_g * 0.84 + pg * 0.16), int(bb * 0.84 + pb * 0.16))
    )
    return palette


def _text_color_on_fill(fill_hex: str) -> str:
    rgb = hex_to_rgb(fill_hex)
    # Prefer crisp white on bold medium/dark accent headers when WCAG AA large-text contrast (>= 3.5) is met
    c_white = contrast_ratio(rgb, (255, 255, 255))
    c_dark = contrast_ratio(rgb, (15, 23, 42))
    if c_white >= 3.5 or c_white >= c_dark:
        return "#FFFFFF"
    return "#0F172A"


def _style_flat_shape(shape: Any, corner_radius: Optional[float] = None) -> None:
    """Disable dated PowerPoint default drop-shadows and set crisp subtle corner radius."""
    try:
        shape.shadow.inherit = False
    except Exception:
        pass
    if corner_radius is not None:
        try:
            if len(shape.adjustments) > 0:
                shape.adjustments[0] = corner_radius
        except Exception:
            pass


def _pick_layout(prs: Any, role: str, explicit_name: Optional[str] = None, explicit_idx: Optional[int] = None) -> Any:
    """Select the best matching SlideLayout from the presentation."""
    layouts = list(prs.slide_layouts)
    if not layouts:
        raise RuntimeError("Presentation has zero slide layouts.")

    if explicit_idx is not None and 0 <= explicit_idx < len(layouts):
        return layouts[explicit_idx]

    if explicit_name:
        low = explicit_name.strip().lower()
        for lay in layouts:
            if lay.name.strip().lower() == low:
                return lay
        for lay in layouts:
            if low in lay.name.strip().lower():
                return lay

    slide_w = float(prs.slide_width)
    slide_h = float(prs.slide_height)

    def ph_types(lay: Any) -> List[str]:
        return [str(ph.placeholder_format.type) for ph in lay.placeholders]

    def has_top_header_title(lay: Any) -> bool:
        """True if layout has a standard horizontal top-bar TITLE (not CENTER_TITLE or bottom/vertical title)."""
        name_low = lay.name.lower()
        if any(bad in name_low for bad in ("title slide", "section", "vertical", "picture with caption", "content with caption")):
            return False
        for ph in lay.placeholders:
            pt = str(ph.placeholder_format.type)
            if "CENTER_TITLE" in pt or "SUBTITLE" in pt:
                continue
            if "TITLE" in pt:
                if (ph.top / slide_h) <= 0.25 and (ph.width / slide_w) >= 0.45 and (ph.height / slide_h) <= 0.30:
                    return True
        return False

    def content_ph_count(lay: Any) -> int:
        return sum(
            1
            for t in ph_types(lay)
            if any(k in t for k in ("BODY", "OBJECT", "SUBTITLE", "PICTURE", "TABLE", "CHART"))
        )

    if role == "title":
        for lay in layouts:
            name_low = lay.name.lower()
            types = ph_types(lay)
            if "title slide" in name_low or any("CENTER_TITLE" in t for t in types):
                return lay
        return layouts[0]

    if role == "title_and_content":
        for lay in layouts:
            if has_top_header_title(lay) and content_ph_count(lay) == 1:
                return lay
        for lay in layouts:
            if has_top_header_title(lay) and content_ph_count(lay) >= 1:
                return lay

    if role == "title_only":
        # Pass 1: explicit "Title Only" layout with top title bar
        for lay in layouts:
            if "title only" in lay.name.lower() and has_top_header_title(lay):
                return lay
        # Pass 2: any content layout with top header title and zero extra content placeholders
        for lay in layouts:
            if has_top_header_title(lay) and content_ph_count(lay) == 0:
                return lay
        # Pass 3: any standard content layout with top header title (unused body placeholders removed per slide)
        for lay in layouts:
            if has_top_header_title(lay):
                return lay
        # Pass 4: Blank layout (builder creates clean top title frame)
        for lay in layouts:
            if "blank" in lay.name.lower():
                return lay

    if role == "blank":
        for lay in layouts:
            if "blank" in lay.name.lower():
                return lay
        return min(layouts, key=lambda l: len(l.placeholders))

    # Fallback: prefer any top-header layout, else blank, else index 0
    for lay in layouts:
        if has_top_header_title(lay):
            return lay
    return layouts[min(1, len(layouts) - 1)]


def _set_run_font(
    run: Any,
    font_name: str,
    size_pt: float,
    bold: bool = False,
    italic: bool = False,
    color_hex: Optional[str] = None,
    ea_font: Optional[str] = None,
) -> None:
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Pt  # type: ignore

    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    if color_hex:
        run.font.color.rgb = _rgb(color_hex)

    # Conditionally attach <a:ea> ONLY when run text contains CJK glyphs (prevents Latin symbol '±' widening!)
    if contains_cjk(run.text or ""):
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


def _normalize_evidence_list(raw_ev: Any) -> List[Dict[str, Any]]:
    """Accept list of evidence dicts OR shorthand strings like 'Fig. 2, Sec. 3, p. 4'."""
    if not raw_ev:
        return []
    if isinstance(raw_ev, dict):
        raw_ev = [raw_ev]
    if isinstance(raw_ev, str):
        raw_ev = [raw_ev]
    out: List[Dict[str, Any]] = []
    for item in raw_ev:
        if isinstance(item, dict):
            ev = dict(item)
            if "page" not in ev and "source_page" in ev:
                ev["page"] = ev["source_page"]
            if "label" not in ev and "figure_or_table" in ev:
                ev["label"] = ev["figure_or_table"]
            if "quote_or_value" not in ev and "quote" in ev:
                ev["quote_or_value"] = ev["quote"]
            out.append(ev)
        elif isinstance(item, str) and item.strip():
            s = item.strip()
            pg_m = re.search(r"(?:pp?\.?|page|第)\s*(\d+)", s, re.IGNORECASE)
            cits = extract_citations(s)
            ev_dict: Dict[str, Any] = {"source_type": "claim", "quote_or_value": s}
            if pg_m:
                ev_dict["page"] = int(pg_m.group(1))
            if cits:
                ev_dict["label"] = cits[0]["canonical"]
                ev_dict["source_type"] = "table" if "Table" in cits[0]["kind"] else "figure"
            out.append(ev_dict)
    return out


def _normalize_figure_ref(fig: Any) -> Dict[str, Any]:
    if isinstance(fig, dict):
        out = dict(fig)
        if not out.get("asset_id") and out.get("id"):
            out["asset_id"] = out["id"]
        if not out.get("source_page") and out.get("page"):
            out["source_page"] = out["page"]
        return out
    if isinstance(fig, str) and fig.strip():
        val = fig.strip()
        if Path(val).suffix.lower() in (".png", ".jpg", ".jpeg"):
            return {"path": val}
        return {"asset_id": val}
    return {}


def _normalize_bullets(raw: Any) -> List[Any]:
    if not raw:
        return []
    if isinstance(raw, str):
        return [ln.strip().lstrip("•-* ") for ln in raw.splitlines() if ln.strip()]
    if isinstance(raw, list):
        return [x for x in raw if x is not None and str(x).strip()]
    return [str(raw)]


def _normalize_slide_spec(raw_spec: Any, idx: int) -> Dict[str, Any]:
    """Forgiving normalizer accepting common LLM JSON shorthands without failing."""
    if not isinstance(raw_spec, dict):
        return {"title": str(raw_spec), "layout": "bullets", "bullets": []}
    spec = dict(raw_spec)
    # Layout / archetype aliases
    layout = (
        spec.get("layout")
        or spec.get("slide_type")
        or spec.get("archetype")
        or spec.get("type")
        or ("title" if idx == 1 else "bullets")
    )
    spec["layout"] = str(layout).strip().lower()
    # Title aliases
    if not spec.get("title"):
        for k in ("title_text", "slide_title", "heading", "claim"):
            if spec.get(k):
                spec["title"] = str(spec[k]).strip()
                break
    # Role alias
    if not spec.get("narrative_role") and spec.get("role"):
        spec["narrative_role"] = spec["role"]
    # Bullets aliases
    raw_b = (
        spec.get("bullets")
        or spec.get("points")
        or spec.get("key_points")
        or spec.get("items")
        or spec.get("content")
    )
    if raw_b is not None:
        spec["bullets"] = _normalize_bullets(raw_b)
    # Figures aliases
    if spec.get("figure") is not None:
        spec["figure"] = _normalize_figure_ref(spec["figure"])
    elif spec.get("asset_id") and not spec.get("figures"):
        spec["figure"] = {"asset_id": str(spec["asset_id"])}
    if spec.get("figures") is not None:
        raw_fs = spec["figures"] if isinstance(spec["figures"], list) else [spec["figures"]]
        spec["figures"] = [_normalize_figure_ref(f) for f in raw_fs if f]
    # Notes aliases
    if not spec.get("speaker_notes"):
        for nk in ("notes", "script", "narration", "presenter_notes"):
            if spec.get(nk):
                spec["speaker_notes"] = spec[nk]
                break
    # Evidence aliases
    raw_ev = (
        spec.get("evidence")
        or spec.get("evidence_items")
        or spec.get("sources")
        or spec.get("citations")
    )
    if raw_ev is not None:
        spec["evidence"] = _normalize_evidence_list(raw_ev)
    # KPIs aliases
    raw_kpi = spec.get("kpis") or spec.get("metrics") or spec.get("stats")
    if isinstance(raw_kpi, list):
        spec["kpis"] = raw_kpi
    # Columns bullets normalization
    if isinstance(spec.get("columns"), list):
        norm_cols = []
        for col in spec["columns"]:
            if isinstance(col, dict):
                c2 = dict(col)
                c2["bullets"] = _normalize_bullets(c2.get("bullets") or c2.get("points") or c2.get("items"))
                norm_cols.append(c2)
        spec["columns"] = norm_cols
    return spec


def _normalize_plan(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize top-level deck_plan fields and every slide entry forgivingly."""
    out = dict(plan) if isinstance(plan, dict) else {}
    if isinstance(out.get("slides"), list):
        out["slides"] = [_normalize_slide_spec(s, i) for i, s in enumerate(out["slides"], start=1)]
    return out


def _inspect_slide_template_header(slide: Any, slide_w_in: float, slide_h_in: float) -> Dict[str, Any]:
    """Detect whether template master/layout has a dark top header banner or corner logo exclusion zones."""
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
                # Detect wide top banner (e.g. university/conference dark header bar)
                if t_in <= 0.35 and h_in <= 1.65 and h_in >= 0.40 and w_in >= slide_w_in * 0.65:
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
                # Detect top-corner logo images / badges
                elif t_in <= 1.35 and h_in <= 1.45 and w_in <= slide_w_in * 0.30:
                    if "PICTURE" in str(sh.shape_type) or (w_in >= 0.35 and h_in >= 0.35):
                        info["logo_boxes_in"].append((l_in, t_in, l_in + w_in, t_in + h_in))
        except Exception:
            continue
    return info


def _format_bullet_paragraphs(
    text_frame: Any,
    items: Sequence[Any],
    font_name: str,
    font_size_pt: float,
    text_color: str,
    accent_color: str,
    bullet_prefix: str = "• ",
    space_after_pt: float = 6.0,
    line_spacing: float = 1.18,
) -> None:
    """Populate a text_frame with concise bullets supporting plain strings or {lead, text} dicts."""
    from pptx.util import Pt  # type: ignore

    text_frame.clear()
    text_frame.word_wrap = True

    for idx, item in enumerate(items):
        p = text_frame.paragraphs[0] if idx == 0 else text_frame.add_paragraph()
        p.space_after = Pt(space_after_pt)
        p.line_spacing = line_spacing
        level = 0
        lead = ""
        body = ""
        if isinstance(item, dict):
            lead = str(item.get("lead") or item.get("heading") or "").strip()
            body = str(item.get("text") or item.get("detail") or "").strip()
            level = int(item.get("level") or 0)
        else:
            raw = str(item).strip()
            # Optional inline "Lead: detail" bold lead-in if short prefix
            m = re.match(r"^([^:：]{2,28})[:：]\s+(.+)$", raw)
            if m and len(m.group(1)) <= 28:
                lead = m.group(1).strip()
                body = m.group(2).strip()
            else:
                body = raw

        p.level = max(0, min(2, level))
        prefix = "  – " if level > 0 else bullet_prefix
        r_pref = p.add_run()
        r_pref.text = prefix
        _set_run_font(r_pref, font_name, font_size_pt, bold=True, color_hex=accent_color)

        if lead:
            r_lead = p.add_run()
            r_lead.text = lead + (": " if body else "")
            _set_run_font(r_lead, font_name, font_size_pt, bold=True, color_hex=text_color)

        if body:
            r_body = p.add_run()
            r_body.text = body
            _set_run_font(r_body, font_name, font_size_pt, bold=False, color_hex=text_color)


def _flatten_bullet_strings(items: Sequence[Any]) -> List[str]:
    out: List[str] = []
    for item in items:
        if isinstance(item, dict):
            lead = str(item.get("lead") or item.get("heading") or "").strip()
            body = str(item.get("text") or item.get("detail") or "").strip()
            out.append(f"• {lead}: {body}" if lead and body else f"• {lead or body}")
        else:
            out.append(f"• {str(item).strip()}")
    return out


def _get_image_size(path: Path) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            return im.size
    except Exception:
        try:
            with path.open("rb") as f:
                hdr = f.read(24)
            if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n":
                return (int.from_bytes(hdr[16:20], "big"), int.from_bytes(hdr[20:24], "big"))
        except Exception:
            pass
    return (0, 0)


def _add_picture_fit(
    slide: Any,
    img_path: Path,
    box_left_in: float,
    box_top_in: float,
    box_w_in: float,
    box_h_in: float,
) -> Optional[Dict[str, Any]]:
    """Insert an image centered inside a bounding box with 100% locked aspect ratio."""
    if not img_path.exists():
        return None
    px_w, px_h = _get_image_size(img_path)
    if px_w <= 0 or px_h <= 0:
        pic = slide.shapes.add_picture(str(img_path), _in(box_left_in), _in(box_top_in), width=_in(box_w_in))
        return {
            "left_in": round(pic.left / EMU_PER_IN, 3),
            "top_in": round(pic.top / EMU_PER_IN, 3),
            "width_in": round(pic.width / EMU_PER_IN, 3),
            "height_in": round(pic.height / EMU_PER_IN, 3),
            "natural_px": [px_w, px_h],
        }

    img_ratio = px_w / px_h
    box_ratio = box_w_in / max(box_h_in, 0.05)
    if img_ratio >= box_ratio:
        draw_w = box_w_in
        draw_h = draw_w / img_ratio
    else:
        draw_h = box_h_in
        draw_w = draw_h * img_ratio

    draw_left = box_left_in + (box_w_in - draw_w) * 0.5
    draw_top = box_top_in + (box_h_in - draw_h) * 0.5
    slide.shapes.add_picture(str(img_path), _in(draw_left), _in(draw_top), width=_in(draw_w), height=_in(draw_h))
    return {
        "left_in": round(draw_left, 3),
        "top_in": round(draw_top, 3),
        "width_in": round(draw_w, 3),
        "height_in": round(draw_h, 3),
        "natural_px": [px_w, px_h],
        "aspect_ratio": round(img_ratio, 4),
    }


def _format_speaker_notes(notes_spec: Any) -> str:
    """Convert structured or string speaker_notes into clean presenter-ready script."""
    if not notes_spec:
        return ""
    if isinstance(notes_spec, str):
        return notes_spec.strip()
    if isinstance(notes_spec, dict):
        parts: List[str] = []
        trans = str(notes_spec.get("opening_transition") or notes_spec.get("transition") or "").strip()
        if trans:
            parts.append(f"[Transition] {trans}")
        tps = notes_spec.get("talking_points") or notes_spec.get("points") or []
        if isinstance(tps, str):
            tps = [tps]
        if tps:
            parts.append("[Talking Points]\n" + "\n".join(f"- {str(t).strip()}" for t in tps if str(t).strip()))
        emph = str(notes_spec.get("emphasis") or "").strip()
        if emph:
            parts.append(f"[Emphasis] {emph}")
        qa = str(notes_spec.get("conditions_and_qa") or notes_spec.get("qa_evidence") or "").strip()
        if qa:
            parts.append(f"[Conditions & Q&A] {qa}")
        pacing = str(notes_spec.get("pacing_hint") or "").strip()
        if pacing:
            parts.append(f"[Pacing] {pacing}")
        return "\n\n".join(parts).strip()
    return str(notes_spec).strip()


def _write_slide_notes(slide: Any, notes_text: str) -> None:
    if not notes_text:
        return
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.clear()
    tf.text = notes_text


def _clean_unused_placeholders(slide: Any, keep_shapes: Sequence[Any]) -> None:
    """Remove unused content/body/object/picture placeholders while keeping title/footer/date/slide-num."""
    keep_ids = {id(s._element) for s in keep_shapes if s is not None}
    to_remove = []
    for sh in slide.shapes:
        if not sh.is_placeholder:
            continue
        if id(sh._element) in keep_ids:
            continue
        ptype = str(sh.placeholder_format.type)
        # Preserve master metadata placeholders (footer, date, slide number)
        if any(k in ptype for k in ("FOOTER", "DATE", "SLIDE_NUMBER")):
            continue
        # Remove empty leftover body/object/subtitle/picture placeholders
        txt = sh.text_frame.text.strip() if sh.has_text_frame else ""
        if not txt:
            to_remove.append(sh)
    for sh in to_remove:
        _remove_shape(sh)


def _compute_safe_content_box(
    slide: Any,
    slide_w_in: float,
    slide_h_in: float,
    title_shape: Any,
    sub_shape: Any = None,
) -> Dict[str, float]:
    """Compute non-overlapping safe content bounds below title/subtitle and above footer/slide number."""
    margin_x = max(0.45, slide_w_in * 0.045)
    top_y = 1.25
    if title_shape is not None:
        t_bottom = (title_shape.top + title_shape.height) / EMU_PER_IN
        top_y = max(1.05, min(t_bottom + 0.14, slide_h_in * 0.28))
    if sub_shape is not None:
        s_bottom = (sub_shape.top + sub_shape.height) / EMU_PER_IN
        top_y = max(top_y, s_bottom + 0.10)

    # Check bottom-area placeholders AND layout/master footers to keep clear
    bottom_limit = slide_h_in - 0.50
    for sh in slide.shapes:
        if not sh.is_placeholder:
            continue
        ptype = str(sh.placeholder_format.type)
        if any(k in ptype for k in ("FOOTER", "DATE", "SLIDE_NUMBER")):
            sh_top = sh.top / EMU_PER_IN
            if sh_top > slide_h_in * 0.78:
                bottom_limit = min(bottom_limit, sh_top - 0.12)
    try:
        for cont in (slide.slide_layout, slide.slide_layout.slide_master):
            for sh in cont.shapes:
                if getattr(sh, "is_placeholder", False):
                    continue
                sh_top = sh.top / EMU_PER_IN
                sh_h = sh.height / EMU_PER_IN
                if sh_top > slide_h_in * 0.86 and sh_h <= 0.65:
                    bottom_limit = min(bottom_limit, sh_top - 0.28)
    except Exception:
        pass

    # Reserve subtle provenance footer line right above bottom_limit
    prov_h = 0.24
    prov_top = min(slide_h_in - 0.36, bottom_limit)
    content_bottom = prov_top - 0.08

    return {
        "left": round(margin_x, 3),
        "top": round(top_y, 3),
        "width": round(slide_w_in - 2 * margin_x, 3),
        "height": round(max(1.8, content_bottom - top_y), 3),
        "prov_top": round(prov_top, 3),
        "prov_height": round(prov_h, 3),
    }


def _place_title(
    slide: Any,
    title_text: str,
    subtitle_text: str,
    slide_w_in: float,
    slide_h_in: float,
    title_font: str,
    body_font: str,
    palette: Dict[str, str],
    warnings: List[str],
    slide_num: int,
    narrative_role: str = "",
    use_zh: bool = False,
) -> Tuple[Any, Optional[Any], Dict[str, Any]]:
    """Populate slide title cleanly, respecting template dark header banners & corner logo exclusion zones."""
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    hdr_info = _inspect_slide_template_header(slide, slide_w_in, slide_h_in)
    has_dark_hdr = hdr_info["has_dark_header_banner"]
    logo_boxes = hdr_info["logo_boxes_in"]

    title_shape = None
    try:
        title_shape = slide.shapes.title
    except Exception:
        title_shape = None

    if title_shape is None:
        for sh in slide.shapes:
            if sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type):
                title_shape = sh
                break

    margin_x = max(0.45, slide_w_in * 0.045)
    if title_shape is None:
        left_x = margin_x
        right_x = slide_w_in - margin_x
        for (lx0, ly0, lx1, ly1) in logo_boxes:
            if ly0 < 1.25:
                if lx0 > slide_w_in * 0.55:
                    right_x = min(right_x, lx0 - 0.18)
                elif lx1 < slide_w_in * 0.35:
                    left_x = max(left_x, lx1 + 0.18)
        top_t = 0.20 if has_dark_hdr else 0.42
        title_shape = slide.shapes.add_textbox(
            _in(left_x), _in(top_t), _in(max(4.0, right_x - left_x)), _in(0.74)
        )
    else:
        # Read inherited geometry FIRST, then write ALL 4 coords explicitly so OOXML xfrm never resets x=0!
        cur_l = title_shape.left / EMU_PER_IN
        cur_t = title_shape.top / EMU_PER_IN
        cur_w = title_shape.width / EMU_PER_IN
        cur_h = title_shape.height / EMU_PER_IN
        new_l = cur_l if cur_l >= 0.25 else margin_x
        new_t = cur_t
        new_w = cur_w
        new_h = cur_h
        right_clear = not any(lx0 > slide_w_in * 0.55 and ly0 < 1.4 for (lx0, ly0, lx1, ly1) in logo_boxes)
        if not has_dark_hdr:
            new_l = max(margin_x, cur_l)
            if right_clear and cur_w < slide_w_in * 0.78:
                new_w = slide_w_in - 2 * new_l
            if narrative_role and cur_t < 0.40:
                new_t = 0.42
        title_shape.left = _in(new_l)
        title_shape.top = _in(new_t)
        title_shape.width = _in(new_w)
        title_shape.height = _in(new_h)

    # Optional crisp Section Eyebrow Tag strictly above light-header title
    if not has_dark_hdr and narrative_role:
        eyebrow_map = ROLE_EYEBROWS_ZH if use_zh else ROLE_EYEBROWS_EN
        eyebrow_txt = eyebrow_map.get(narrative_role.lower(), "")
        t_left_in = title_shape.left / EMU_PER_IN
        if eyebrow_txt:
            eb_clear = not any(lx0 < t_left_in + 3.2 and ly0 < 0.42 for (lx0, ly0, lx1, ly1) in logo_boxes)
            if eb_clear:
                eb = slide.shapes.add_textbox(_in(t_left_in), _in(0.14), _in(4.5), _in(0.24))
                etf = eb.text_frame
                etf.clear()
                etf.word_wrap = False
                etf.margin_left = 0
                etf.margin_top = 0
                ep = etf.paragraphs[0]
                er = ep.add_run()
                er.text = eyebrow_txt
                _set_run_font(er, title_font, 9.5, bold=True, color_hex=palette["accent"])

    box_w_pt = _in_to_pt(title_shape.width / EMU_PER_IN)
    box_h_pt = _in_to_pt(title_shape.height / EMU_PER_IN)
    chosen_pt, overflow = choose_fitted_font_size(
        [title_text],
        box_width_pt=box_w_pt,
        box_height_pt=max(box_h_pt, 34.0),
        preferred_pt=23.0,
        min_pt=17.5,
        line_spacing=1.14,
    )
    if overflow:
        warnings.append(f"Slide {slide_num}: title may be slightly long for placeholder ({len(title_text)} chars).")

    tf = title_shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE if has_dark_hdr else MSO_ANCHOR.TOP
    if not has_dark_hdr:
        tf.margin_left = 0
        tf.margin_top = 0
        tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    r = p.add_run()
    r.text = title_text
    title_color = "#FFFFFF" if has_dark_hdr else palette["primary"]
    _set_run_font(r, title_font, chosen_pt, bold=True, color_hex=title_color)

    # Crisp hairline accent divider strictly BELOW title lines on light-header slides
    t_top_now = title_shape.top / EMU_PER_IN
    t_left_now = title_shape.left / EMU_PER_IN
    t_w_now = title_shape.width / EMU_PER_IN
    if not has_dark_hdr:
        est_lines = max(1, estimate_wrapped_lines(title_text, box_w_pt, chosen_pt))
        tight_h = max(0.46, est_lines * _pt_to_in(chosen_pt * 1.26) + 0.08)
        # Re-write all 4 coords cleanly so height wraps tightly around actual title lines
        title_shape.left = _in(t_left_now)
        title_shape.top = _in(t_top_now)
        title_shape.width = _in(t_w_now)
        title_shape.height = _in(min(1.15, tight_h))
        rule_y = t_top_now + (title_shape.height / EMU_PER_IN) + 0.06
        rule = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, _in(margin_x), _in(rule_y), _in(slide_w_in - 2 * margin_x), _in(0.025)
        )
        _style_flat_shape(rule)
        rule.fill.solid()
        rule.fill.fore_color.rgb = _rgb(palette["border"])
        rule.line.fill.background()
        acc_rule = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, _in(margin_x), _in(rule_y), _in((slide_w_in - 2 * margin_x) * 0.16), _in(0.030)
        )
        _style_flat_shape(acc_rule)
        acc_rule.fill.solid()
        acc_rule.fill.fore_color.rgb = _rgb(palette["primary"])
        acc_rule.line.fill.background()
        hdr_info["visual_header_bottom_in"] = rule_y + 0.06
    else:
        t_bottom_in = t_top_now + (title_shape.height / EMU_PER_IN)
        hdr_info["visual_header_bottom_in"] = max(t_bottom_in, hdr_info["header_banner_bottom_in"]) + 0.06

    sub_shape = None
    if subtitle_text:
        margin_x = title_shape.left / EMU_PER_IN
        sub_w = title_shape.width / EMU_PER_IN
        sub_top = hdr_info["visual_header_bottom_in"] + 0.02
        sub_shape = slide.shapes.add_textbox(_in(margin_x), _in(sub_top), _in(sub_w), _in(0.30))
        stf = sub_shape.text_frame
        stf.clear()
        stf.word_wrap = True
        sp = stf.paragraphs[0]
        sr = sp.add_run()
        sr.text = subtitle_text
        _set_run_font(sr, body_font, 12.5, italic=True, color_hex=palette["muted"])

    return title_shape, sub_shape, hdr_info


def _add_provenance_strip(
    slide: Any,
    evidence_items: Sequence[Dict[str, Any]],
    explicit_footer: str,
    box: Dict[str, float],
    body_font: str,
    palette: Dict[str, str],
) -> None:
    """Render a subtle, single-line provenance citation at the bottom-left safe area."""
    if explicit_footer:
        prov_text = explicit_footer
    else:
        chunks: List[str] = []
        seen = set()
        for ev in evidence_items:
            parts = []
            if ev.get("label"):
                parts.append(str(ev["label"]))
            if ev.get("section"):
                parts.append(str(ev["section"]))
            if ev.get("page") is not None:
                parts.append(f"p. {ev['page']}")
            s = ", ".join(parts).strip()
            if s and s.lower() not in seen:
                seen.add(s.lower())
                chunks.append(s)
        prov_text = ("Source: " + " | ".join(chunks[:4])) if chunks else ""

    if not prov_text:
        return

    # Keep left 78% of width so bottom-right slide number is never touched
    tb = slide.shapes.add_textbox(
        _in(box["left"]),
        _in(box["prov_top"]),
        _in(box["width"] * 0.78),
        _in(box["prov_height"]),
    )
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = prov_text[:140]
    _set_run_font(r, body_font, 9.5, italic=True, color_hex=palette["muted"])


def _render_figure_block(
    slide: Any,
    fig_spec: Dict[str, Any],
    assets_by_id: Dict[str, Dict[str, Any]],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
    use_zh: bool,
    warnings: List[str],
    slide_num: int,
) -> Optional[Dict[str, Any]]:
    """Render a figure with locked aspect ratio + semantic type badge + verified caption."""
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Pt  # type: ignore

    aid = fig_spec.get("asset_id")
    asset = assets_by_id.get(aid, {}) if aid else {}
    img_path_str = fig_spec.get("path") or asset.get("path")
    label = str(fig_spec.get("label") or asset.get("canonical_label") or asset.get("figure_or_table_label") or "").strip()
    asset_kind = str(fig_spec.get("asset_kind") or asset.get("asset_kind") or "other").strip()
    attribution = str(fig_spec.get("attribution") or asset.get("attribution") or "this_paper").strip()
    page_no = fig_spec.get("source_page") or asset.get("source_page")
    caption = str(fig_spec.get("caption") or asset.get("caption") or "").strip()
    conditions = str(fig_spec.get("conditions") or asset.get("conditions") or "").strip()

    badge_map = ASSET_KIND_BADGES_ZH if use_zh else ASSET_KIND_BADGES
    kind_label = badge_map.get(asset_kind, asset_kind)
    attr_tag = ""
    if attribution != "this_paper":
        attr_tag = " | 他人/改编" if use_zh else " | Prior Work / Adapted"

    badge_parts = [p for p in [kind_label, label, (f"p. {page_no}" if page_no else "")] if p]
    badge_text = "[" + " | ".join(badge_parts) + attr_tag + "]"

    # Reserve bottom strip for badge + concise caption/conditions
    cap_lines = 1
    cap_display = caption
    if len(cap_display) > 135:
        cap_display = cap_display[:132].rstrip() + "..."
    if conditions and conditions.lower() not in cap_display.lower():
        cap_display = (f"{cap_display} ({conditions})" if cap_display else conditions)
    if cap_display:
        cap_lines += min(2, max(1, estimate_wrapped_lines(cap_display, _in_to_pt(width_in), 10.0)))
    footer_h = min(0.88, 0.24 + cap_lines * 0.19)
    img_area_h = max(1.0, height_in - footer_h - 0.08)

    placement = None
    if img_path_str and Path(img_path_str).exists():
        placement = _add_picture_fit(slide, Path(img_path_str), left_in, top_in, width_in, img_area_h)
    else:
        # Honest visual placeholder box if image extraction failed (never blank crash)
        box = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, _in(left_in), _in(top_in), _in(width_in), _in(img_area_h)
        )
        box.fill.solid()
        box.fill.fore_color.rgb = _rgb(palette["card_bg"])
        box.line.color.rgb = _rgb(palette["border"])
        tf = box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = f"[Visual Asset Unavailable: {label or aid or 'unassigned'}]\nRefer to source PDF p. {page_no or '?'}"
        _set_run_font(r, body_font, 11.5, italic=True, color_hex=palette["muted"])
        warnings.append(f"Slide {slide_num}: figure asset '{aid or img_path_str}' missing on disk; inserted honest placeholder.")

    # Badge + Caption textbox directly underneath image box
    cap_top = top_in + img_area_h + 0.05
    tb = slide.shapes.add_textbox(_in(left_in), _in(cap_top), _in(width_in), _in(footer_h))
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    p1 = tf.paragraphs[0]
    p1.space_after = Pt(2)
    r_badge = p1.add_run()
    r_badge.text = badge_text
    badge_color = palette["accent"] if asset_kind == "experimental_plot" else palette["primary"]
    if attribution != "this_paper":
        badge_color = palette["warn_text"]
    _set_run_font(r_badge, body_font, 10.0, bold=True, color_hex=badge_color)

    if cap_display:
        p2 = tf.add_paragraph()
        r_cap = p2.add_run()
        r_cap.text = cap_display
        _set_run_font(r_cap, body_font, 9.8, color_hex=palette["muted"])

    return {
        "asset_id": aid,
        "label": label,
        "asset_kind": asset_kind,
        "attribution": attribution,
        "source_page": page_no,
        "placement": placement,
    }


def _render_native_table(
    slide: Any,
    table_spec: Dict[str, Any],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
    warnings: List[str],
    slide_num: int,
) -> None:
    """Insert a clean, native editable PowerPoint table with smart column widths & readability guards."""
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    headers = [str(h) for h in table_spec.get("headers", [])]
    rows = [[str(c) for c in row] for row in table_spec.get("rows", [])]
    if not headers and not rows:
        return
    ncols = max(len(headers), max((len(r) for r in rows), default=0))
    if ncols == 0:
        return

    all_rows: List[List[str]] = []
    has_header = bool(headers)
    if has_header:
        all_rows.append(headers + [""] * (ncols - len(headers)))
    for r in rows:
        all_rows.append(r + [""] * (ncols - len(r)))

    nrows = len(all_rows)
    if nrows > 9 or ncols > 7:
        warnings.append(
            f"Slide {slide_num}: dense table ({nrows}x{ncols}); consider summarizing top rows for audience readability."
        )

    # Smart column width allocation based on max cell visual weight
    col_weights = []
    for c_idx in range(ncols):
        max_len = max(
            (sum(1.8 if ord(ch) > 127 else 1.0 for ch in row[c_idx]) for row in all_rows),
            default=4.0,
        )
        col_weights.append(max(4.5, min(max_len, 28.0)))
    total_w = sum(col_weights)
    col_widths_in = [width_in * (w / total_w) for w in col_weights]

    # Pick table font size safely >= 10.5pt
    row_h_pt = _in_to_pt(height_in / max(nrows, 1))
    font_pt = 13.0
    if nrows >= 7 or ncols >= 6 or row_h_pt < 28:
        font_pt = 11.5
    if nrows >= 9 or ncols >= 7 or row_h_pt < 22:
        font_pt = 10.5

    tbl_shape = slide.shapes.add_table(nrows, ncols, _in(left_in), _in(top_in), _in(width_in), _in(height_in))
    tbl = tbl_shape.table
    for c_idx, cw in enumerate(col_widths_in):
        tbl.columns[c_idx].width = _in(cw)

    highlight_rows = set(int(x) for x in table_spec.get("highlight_rows", []))
    hdr_text_color = _text_color_on_fill(palette["primary"])

    for r_idx, row_vals in enumerate(all_rows):
        is_hdr = has_header and r_idx == 0
        data_row_idx = r_idx - (1 if has_header else 0)
        is_hi = (not is_hdr) and (data_row_idx in highlight_rows)
        for c_idx, val in enumerate(row_vals):
            cell = tbl.cell(r_idx, c_idx)
            cell.fill.solid()
            if is_hdr:
                cell.fill.fore_color.rgb = _rgb(palette["primary"])
            elif is_hi:
                cell.fill.fore_color.rgb = _rgb(palette["highlight_row"])
            elif r_idx % 2 == 0:
                cell.fill.fore_color.rgb = _rgb(palette["card_bg"])
            else:
                cell.fill.fore_color.rgb = _rgb(palette["bg"])

            tf = cell.text_frame
            tf.clear()
            tf.word_wrap = True
            p = tf.paragraphs[0]
            # Left-align first column; center numeric/short columns
            if c_idx == 0:
                p.alignment = PP_ALIGN.LEFT
            else:
                p.alignment = PP_ALIGN.CENTER if len(val) <= 18 else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = val
            c_color = hdr_text_color if is_hdr else palette["text"]
            _set_run_font(r, body_font, font_pt, bold=(is_hdr or is_hi), color_hex=c_color)


def _render_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    title_font: str,
    body_font: str,
    palette: Dict[str, str],
) -> None:
    """Render 2-4 crisp horizontal KPI stat cards with accent top border."""
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return
    gap = 0.22
    card_w = (width_in - gap * (len(items) - 1)) / len(items)
    for idx, kpi in enumerate(items):
        cx = left_in + idx * (card_w + gap)
        acc = palette["primary"] if idx % 2 == 0 else palette["accent"]
        card = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(cx), _in(top_in), _in(card_w), _in(height_in))
        _style_flat_shape(card)
        card.fill.solid()
        card.fill.fore_color.rgb = _rgb(palette["card_bg"])
        card.line.color.rgb = _rgb(palette["border"])

        top_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(cx), _in(top_in), _in(card_w), _in(0.06))
        _style_flat_shape(top_bar)
        top_bar.fill.solid()
        top_bar.fill.fore_color.rgb = _rgb(acc)
        top_bar.line.fill.background()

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
        val_pt = 21.0 if len(val_txt) <= 10 else 17.5
        _set_run_font(r1, title_font, val_pt, bold=True, color_hex=acc)

        if lbl_txt:
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.LEFT
            p2.space_after = Pt(1)
            r2 = p2.add_run()
            r2.text = lbl_txt
            _set_run_font(r2, body_font, 11.0, bold=True, color_hex=palette["text"])

        if delta_txt:
            p3 = tf.add_paragraph()
            p3.alignment = PP_ALIGN.LEFT
            r3 = p3.add_run()
            r3.text = delta_txt
            _set_run_font(r3, body_font, 9.8, italic=True, color_hex=palette["muted"])


def _render_native_chart(
    slide: Any,
    chart_spec: Dict[str, Any],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
    warnings: List[str],
    slide_num: int,
) -> None:
    """Render a native data-bound OOXML chart (column, bar, or line) using python-pptx."""
    try:
        from pptx.chart.data import CategoryChartData  # type: ignore
        from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION  # type: ignore
        from pptx.util import Pt  # type: ignore
    except Exception as exc:
        warnings.append(f"Slide {slide_num}: native chart skipped ({exc}).")
        return

    categories = [str(c) for c in (chart_spec.get("categories") or [])]
    series_list = chart_spec.get("series") or []
    if not categories or not series_list:
        return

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
        name = str(ser.get("name") or "Series")
        vals = [float(v) for v in (ser.get("values") or [])]
        if vals:
            cdata.add_series(name, vals)

    chart_shape = slide.shapes.add_chart(ctype, _in(left_in), _in(top_in), _in(width_in), _in(height_in), cdata)
    chart = chart_shape.chart
    chart.has_legend = len(series_list) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.name = body_font
        chart.legend.font.size = Pt(10.5)

    if chart_spec.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(chart_spec["title"])
        for p in chart.chart_title.text_frame.paragraphs:
            for r in p.runs:
                _set_run_font(r, body_font, 12.5, bold=True, color_hex=palette["text"])

    # Clean numeric Y-axis ticks & subtle horizontal gridlines
    try:
        va = chart.value_axis
        va.has_major_gridlines = True
        va.has_minor_gridlines = False
        va.major_gridlines.format.line.color.rgb = _rgb("#E2E8F0")
        va.major_gridlines.format.line.width = Pt(0.75)
        va.tick_labels.font.name = body_font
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
        ca.tick_labels.font.name = body_font
        ca.tick_labels.font.size = Pt(10.5)
        ca.tick_labels.font.color.rgb = _rgb("#1E293B")
    except Exception:
        pass

    # Okabe-Ito colorblind-safe publication palette + explicit bold bar-top value labels
    series_colors = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
    for idx, ser in enumerate(chart.series):
        col_hex = series_colors[idx % len(series_colors)]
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
            dl.font.name = body_font
            dl.font.size = Pt(10.5)
            dl.font.bold = True
            dl.font.color.rgb = _rgb("#1E293B")
        except Exception:
            pass


def _render_takeaway_bar(
    slide: Any,
    text: str,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    body_font: str,
    palette: Dict[str, str],
) -> None:
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore

    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(left_in), _in(top_in), _in(width_in), _in(height_in))
    _style_flat_shape(bar)
    bar.fill.solid()
    bar.fill.fore_color.rgb = _rgb(palette["accent_soft"])
    bar.line.color.rgb = _rgb(palette["border"])

    # Left vertical accent stripe for crisp editorial finish
    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _in(left_in), _in(top_in), _in(0.08), _in(height_in))
    _style_flat_shape(stripe)
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = _rgb(palette["primary"])
    stripe.line.fill.background()

    tb = slide.shapes.add_textbox(_in(left_in + 0.18), _in(top_in + 0.06), _in(width_in - 0.28), _in(height_in - 0.10))
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    chosen_pt, _ = choose_fitted_font_size(
        [text],
        box_width_pt=_in_to_pt(width_in - 0.30),
        box_height_pt=_in_to_pt(height_in - 0.10),
        preferred_pt=13.5,
        min_pt=11.0,
        line_spacing=1.15,
    )
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = text
    _set_run_font(r, body_font, chosen_pt, bold=True, color_hex=palette["text"])


def _build_slide_from_spec(
    prs: Any,
    spec: Dict[str, Any],
    slide_num: int,
    assets_by_id: Dict[str, Dict[str, Any]],
    title_font: str,
    body_font: str,
    palette: Dict[str, str],
    use_zh: bool,
    warnings: List[str],
) -> Dict[str, Any]:
    """Instantiate and populate one slide according to its layout archetype."""
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Pt  # type: ignore

    slide_w_in = prs.slide_width / EMU_PER_IN
    slide_h_in = prs.slide_height / EMU_PER_IN
    archetype = str(spec.get("layout") or spec.get("archetype") or "bullets").strip().lower()
    title_text = str(spec.get("title") or spec.get("claim") or f"Slide {slide_num}").strip()
    subtitle_text = str(spec.get("subtitle") or "").strip()
    evidence_items = spec.get("evidence") or []
    explicit_footer = str(spec.get("provenance_footer") or "").strip()
    explicit_layout_name = spec.get("template_layout_name")
    explicit_layout_idx = spec.get("template_layout_index")

    placed_figures: List[Dict[str, Any]] = []

    # --- Archetype 1: Title Slide ---
    if archetype == "title":
        lay = _pick_layout(prs, "title", explicit_layout_name, explicit_layout_idx)
        slide = prs.slides.add_slide(lay)
        used = []
        title_ph = slide.shapes.title
        if title_ph is None:
            for sh in slide.shapes:
                if sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type):
                    title_ph = sh
                    break
        if title_ph is None:
            title_ph = slide.shapes.add_textbox(_in(0.8), _in(1.4), _in(slide_w_in - 1.6), _in(1.8))
        used.append(title_ph)
        t_pt, _ = choose_fitted_font_size(
            [title_text],
            box_width_pt=_in_to_pt(title_ph.width / EMU_PER_IN),
            box_height_pt=max(_in_to_pt(title_ph.height / EMU_PER_IN), 72.0),
            preferred_pt=34.0,
            min_pt=24.0,
            line_spacing=1.15,
        )
        tf = title_ph.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = title_text
        _set_run_font(r, title_font, t_pt, bold=True, color_hex=palette["primary"])

        sub_lines = []
        if subtitle_text:
            sub_lines.append(subtitle_text)
        if spec.get("authors"):
            sub_lines.append(str(spec["authors"]))
        meta_parts = [str(spec[k]) for k in ("venue", "affiliation", "presenter", "date") if spec.get(k)]
        if meta_parts:
            sub_lines.append(" | ".join(meta_parts))

        sub_ph = None
        for sh in slide.shapes:
            if sh.is_placeholder and sh is not title_ph:
                pt_str = str(sh.placeholder_format.type)
                if "SUBTITLE" in pt_str or "BODY" in pt_str:
                    sub_ph = sh
                    break
        if sub_lines:
            if sub_ph is None:
                sub_top = (title_ph.top + title_ph.height) / EMU_PER_IN + 0.35
                sub_ph = slide.shapes.add_textbox(
                    _in(title_ph.left / EMU_PER_IN),
                    _in(min(sub_top, slide_h_in - 2.2)),
                    _in(title_ph.width / EMU_PER_IN),
                    _in(1.6),
                )
            used.append(sub_ph)
            stf = sub_ph.text_frame
            stf.clear()
            stf.word_wrap = True
            for i, ln in enumerate(sub_lines):
                sp = stf.paragraphs[0] if i == 0 else stf.add_paragraph()
                sp.space_after = Pt(6)
                sr = sp.add_run()
                sr.text = ln
                _set_run_font(
                    sr,
                    body_font,
                    16.5 if i == 0 else 13.5,
                    bold=(i == 0),
                    color_hex=palette["text"] if i == 0 else palette["muted"],
                )

        _clean_unused_placeholders(slide, used)
        _write_slide_notes(slide, _format_speaker_notes(spec.get("speaker_notes")))
        return {
            "slide_number": slide_num,
            "archetype": archetype,
            "layout_used": lay.name,
            "title": title_text,
            "figures": placed_figures,
        }

    # --- Content Slides ---
    kpis = spec.get("kpis") or []
    prefer_role = (
        "title_and_content"
        if archetype in ("bullets", "claim_points", "agenda") and not spec.get("takeaway") and not kpis
        else "title_only"
    )
    lay = _pick_layout(prs, prefer_role, explicit_layout_name, explicit_layout_idx)
    slide = prs.slides.add_slide(lay)
    title_ph, sub_sh, hdr_info = _place_title(
        slide,
        title_text,
        subtitle_text,
        slide_w_in,
        slide_h_in,
        title_font,
        body_font,
        palette,
        warnings,
        slide_num,
        narrative_role=str(spec.get("narrative_role") or ""),
        use_zh=use_zh,
    )
    used_shapes = [title_ph]
    if sub_sh is not None:
        used_shapes.append(sub_sh)

    box = _compute_safe_content_box(slide, slide_w_in, slide_h_in, title_ph, sub_shape=sub_sh)
    if hdr_info.get("visual_header_bottom_in"):
        vis_bot = float(hdr_info["visual_header_bottom_in"])
        if sub_sh is None:
            # Start cleanly beneath visual header rule (avoids dead gap from tall empty title placeholder)
            old_bottom = box["top"] + box["height"]
            new_top = max(vis_bot + 0.14, min(box["top"], vis_bot + 0.22))
            box["top"] = round(new_top, 3)
            box["height"] = round(max(1.8, old_bottom - new_top), 3)

    # Optional KPI Callout Strip at top of content zone
    if kpis:
        kpi_h = 1.04
        _render_kpi_strip(
            slide, kpis, box["left"], box["top"], box["width"], kpi_h, title_font, body_font, palette
        )
        old_bottom = box["top"] + box["height"]
        box["top"] = round(box["top"] + kpi_h + 0.18, 3)
        box["height"] = round(max(1.5, old_bottom - box["top"]), 3)

    takeaway = str(spec.get("takeaway") or "").strip()
    takeaway_h = 0.62 if takeaway else 0.0
    main_h = max(1.5, box["height"] - (takeaway_h + 0.14 if takeaway else 0.0))

    # --- Archetype 2: Bullets / Claim Points / Agenda ---
    if archetype in ("bullets", "claim_points", "agenda"):
        bullets = spec.get("bullets") or spec.get("points") or []
        body_ph = None
        if not takeaway and sub_sh is None:
            for sh in slide.shapes:
                if sh.is_placeholder and sh is not title_ph:
                    pt_s = str(sh.placeholder_format.type)
                    if "BODY" in pt_s or "OBJECT" in pt_s:
                        # Only adopt placeholder if it has reasonable size and stays above provenance strip
                        ph_bottom = (sh.top + sh.height) / EMU_PER_IN
                        if (
                            (sh.width / EMU_PER_IN) >= slide_w_in * 0.55
                            and (sh.height / EMU_PER_IN) >= 2.2
                            and (sh.top / EMU_PER_IN) >= box["top"] - 0.10
                        ):
                            if ph_bottom > box["prov_top"] - 0.06:
                                sh.height = _in(max(2.0, (box["prov_top"] - 0.08) - (sh.top / EMU_PER_IN)))
                            body_ph = sh
                            break
        if body_ph is not None:
            used_shapes.append(body_ph)
            bw_pt = _in_to_pt(body_ph.width / EMU_PER_IN)
            bh_pt = _in_to_pt(min(body_ph.height / EMU_PER_IN, main_h))
            target_tf = body_ph.text_frame
        else:
            tb = slide.shapes.add_textbox(_in(box["left"]), _in(box["top"]), _in(box["width"]), _in(main_h))
            bw_pt = _in_to_pt(box["width"])
            bh_pt = _in_to_pt(main_h)
            target_tf = tb.text_frame

        flat_lines = _flatten_bullet_strings(bullets)
        font_pt, overflow = choose_fitted_font_size(
            flat_lines,
            box_width_pt=bw_pt,
            box_height_pt=bh_pt,
            preferred_pt=18.0,
            min_pt=13.0,
            line_spacing=1.22,
            space_after_pt=8.0,
        )
        total_bullet_chars = sum(len(s) for s in flat_lines)
        if overflow or total_bullet_chars > 750:
            warnings.append(
                f"Slide {slide_num}: bullet list dense for available area ({len(bullets)} bullets, {total_bullet_chars} chars, overflow={overflow}); tighten text."
            )
        _format_bullet_paragraphs(
            target_tf, bullets, body_font, font_pt, palette["text"], palette["primary"], space_after_pt=8.0
        )

    # --- Archetype 3: Two-Column / Takeaways & Limitations ---
    elif archetype in ("two_column", "takeaways_limitations"):
        cols = spec.get("columns") or []
        if not cols and archetype == "takeaways_limitations":
            cols = [
                {
                    "heading": "核心结论与验证增益" if use_zh else "Core Findings & Verified Gains",
                    "bullets": spec.get("takeaways") or spec.get("bullets") or [],
                    "accent": palette["primary"],
                },
                {
                    "heading": "适用条件与局限性" if use_zh else "Conditions, Scope & Limitations",
                    "bullets": spec.get("limitations") or [],
                    "accent": palette["accent"],
                },
            ]
        if len(cols) < 2:
            cols = list(cols) + [{"heading": "", "bullets": []}] * (2 - len(cols))

        gap = 0.30
        col_w = (box["width"] - gap) * 0.5
        for c_i in range(2):
            col = cols[c_i]
            cx = box["left"] + c_i * (col_w + gap)
            col_accent = str(col.get("accent") or (palette["primary"] if c_i == 0 else palette["accent"]))

            # Clean flat card container with crisp rectangle borders
            card = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, _in(cx), _in(box["top"]), _in(col_w), _in(main_h)
            )
            _style_flat_shape(card)
            card.fill.solid()
            card.fill.fore_color.rgb = _rgb(palette["card_bg"])
            card.line.color.rgb = _rgb(palette["border"])

            # Header strip inside card
            hdr_h = 0.44
            hdr_txt = str(col.get("heading") or "").strip()
            body_top = box["top"] + 0.14
            if hdr_txt:
                hdr_bar = slide.shapes.add_shape(
                    MSO_SHAPE.RECTANGLE, _in(cx), _in(box["top"]), _in(col_w), _in(hdr_h)
                )
                _style_flat_shape(hdr_bar)
                hdr_bar.fill.solid()
                hdr_bar.fill.fore_color.rgb = _rgb(col_accent)
                hdr_bar.line.fill.background()
                htf = hdr_bar.text_frame
                htf.clear()
                htf.word_wrap = True
                hp = htf.paragraphs[0]
                hr = hp.add_run()
                hr.text = hdr_txt
                _set_run_font(hr, title_font, 14.5, bold=True, color_hex=_text_color_on_fill(col_accent))
                body_top = box["top"] + hdr_h + 0.12

            col_bullets = col.get("bullets") or col.get("points") or []
            cb_h = max(0.9, box["top"] + main_h - body_top - 0.10)
            tb = slide.shapes.add_textbox(_in(cx + 0.14), _in(body_top), _in(col_w - 0.28), _in(cb_h))
            font_pt, overflow = choose_fitted_font_size(
                _flatten_bullet_strings(col_bullets),
                box_width_pt=_in_to_pt(col_w - 0.28),
                box_height_pt=_in_to_pt(cb_h),
                preferred_pt=15.5,
                min_pt=13.0,
                line_spacing=1.20,
                space_after_pt=6.0,
            )
            if overflow:
                warnings.append(f"Slide {slide_num}: column {c_i + 1} text dense; consider shortening.")
            _format_bullet_paragraphs(
                tb.text_frame, col_bullets, body_font, font_pt, palette["text"], col_accent, space_after_pt=6.0
            )

    # --- Archetype 4: Figure Left / Figure Right ---
    elif archetype in ("figure_right", "figure_left"):
        fig_ratio = float(spec.get("figure_ratio") or 0.54)
        fig_ratio = max(0.38, min(0.66, fig_ratio))
        gap = 0.28
        fig_w = (box["width"] - gap) * fig_ratio
        txt_w = (box["width"] - gap) - fig_w

        if archetype == "figure_right":
            txt_left = box["left"]
            fig_left = box["left"] + txt_w + gap
        else:
            fig_left = box["left"]
            txt_left = box["left"] + fig_w + gap

        bullets = spec.get("bullets") or spec.get("points") or []
        # Subtle card backdrop + left accent stripe anchors bullets cleanly beside figure
        bg_card = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, _in(txt_left), _in(box["top"]), _in(txt_w), _in(main_h)
        )
        _style_flat_shape(bg_card)
        bg_card.fill.solid()
        bg_card.fill.fore_color.rgb = _rgb(palette["card_bg"])
        bg_card.line.color.rgb = _rgb(palette["border"])

        acc_strip = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, _in(txt_left), _in(box["top"]), _in(0.06), _in(main_h)
        )
        _style_flat_shape(acc_strip)
        acc_strip.fill.solid()
        acc_strip.fill.fore_color.rgb = _rgb(palette["primary"])
        acc_strip.line.fill.background()

        tb = slide.shapes.add_textbox(
            _in(txt_left + 0.18), _in(box["top"] + 0.14), _in(txt_w - 0.30), _in(max(1.2, main_h - 0.24))
        )
        font_pt, overflow = choose_fitted_font_size(
            _flatten_bullet_strings(bullets),
            box_width_pt=_in_to_pt(txt_w - 0.30),
            box_height_pt=_in_to_pt(max(1.2, main_h - 0.24)),
            preferred_pt=15.5,
            min_pt=13.0,
            line_spacing=1.22,
            space_after_pt=8.0,
        )
        if overflow:
            warnings.append(f"Slide {slide_num}: side bullets dense next to figure; tighten bullets.")
        _format_bullet_paragraphs(
            tb.text_frame, bullets, body_font, font_pt, palette["text"], palette["primary"], space_after_pt=8.0
        )

        figs = spec.get("figures") or ([spec["figure"]] if spec.get("figure") else [])
        if figs:
            placed = _render_figure_block(
                slide, figs[0], assets_by_id, fig_left, box["top"], fig_w, main_h,
                body_font, palette, use_zh, warnings, slide_num,
            )
            if placed:
                placed_figures.append(placed)

    # --- Archetype 5: Two Figures Side-by-Side ---
    elif archetype == "two_figures":
        figs = spec.get("figures") or []
        gap = 0.28
        fw = (box["width"] - gap) * 0.5
        bullets = spec.get("bullets") or spec.get("points") or []
        fig_h = main_h * (0.72 if bullets else 1.0)
        for f_i in range(min(2, len(figs))):
            fx = box["left"] + f_i * (fw + gap)
            placed = _render_figure_block(
                slide, figs[f_i], assets_by_id, fx, box["top"], fw, fig_h,
                body_font, palette, use_zh, warnings, slide_num,
            )
            if placed:
                placed_figures.append(placed)
        if bullets:
            bt_top = box["top"] + fig_h + 0.12
            bt_h = max(0.75, main_h - fig_h - 0.12)
            tb = slide.shapes.add_textbox(_in(box["left"]), _in(bt_top), _in(box["width"]), _in(bt_h))
            font_pt, overflow = choose_fitted_font_size(
                _flatten_bullet_strings(bullets),
                box_width_pt=_in_to_pt(box["width"]),
                box_height_pt=_in_to_pt(bt_h),
                preferred_pt=14.5,
                min_pt=12.5,
                line_spacing=1.16,
                space_after_pt=4.0,
            )
            if overflow:
                warnings.append(f"Slide {slide_num}: synthesis bullets below dual figures may be tight.")
            _format_bullet_paragraphs(
                tb.text_frame, bullets, body_font, font_pt, palette["text"], palette["primary"], space_after_pt=4.0
            )

    # --- Archetype 6: Wide Figure Top + Bottom Points ---
    elif archetype == "figure_top":
        figs = spec.get("figures") or ([spec["figure"]] if spec.get("figure") else [])
        bullets = spec.get("bullets") or spec.get("points") or []
        fig_h = main_h * (0.62 if bullets else 1.0)
        if figs:
            placed = _render_figure_block(
                slide, figs[0], assets_by_id, box["left"], box["top"], box["width"], fig_h,
                body_font, palette, use_zh, warnings, slide_num,
            )
            if placed:
                placed_figures.append(placed)
        if bullets:
            bt_top = box["top"] + fig_h + 0.12
            bt_h = max(0.85, main_h - fig_h - 0.12)
            tb = slide.shapes.add_textbox(_in(box["left"]), _in(bt_top), _in(box["width"]), _in(bt_h))
            font_pt, overflow = choose_fitted_font_size(
                _flatten_bullet_strings(bullets),
                box_width_pt=_in_to_pt(box["width"]),
                box_height_pt=_in_to_pt(bt_h),
                preferred_pt=15.0,
                min_pt=13.0,
                line_spacing=1.18,
                space_after_pt=5.0,
            )
            if overflow:
                warnings.append(f"Slide {slide_num}: bullets below top figure dense; shorten text.")
            _format_bullet_paragraphs(
                tb.text_frame, bullets, body_font, font_pt, palette["text"], palette["primary"], space_after_pt=5.0
            )

    # --- Archetype 7: Native Editable Table (+ optional bullets) ---
    elif archetype in ("table", "table_with_takeaways"):
        table_spec = spec.get("table") or {}
        bullets = spec.get("bullets") or spec.get("points") or []
        n_data_rows = len(table_spec.get("rows") or []) + (1 if table_spec.get("headers") else 0)
        ideal_tbl_h = max(1.85, n_data_rows * 0.56)
        max_tbl_h = main_h * (0.68 if bullets else 0.96)
        tbl_h = min(max_tbl_h, ideal_tbl_h)
        _render_native_table(
            slide, table_spec, box["left"], box["top"], box["width"], tbl_h, body_font, palette, warnings, slide_num
        )
        if bullets:
            bt_top = box["top"] + tbl_h + 0.16
            bt_h = max(0.75, box["top"] + main_h - bt_top)
            tb = slide.shapes.add_textbox(_in(box["left"]), _in(bt_top), _in(box["width"]), _in(bt_h))
            font_pt, overflow = choose_fitted_font_size(
                _flatten_bullet_strings(bullets),
                box_width_pt=_in_to_pt(box["width"]),
                box_height_pt=_in_to_pt(bt_h),
                preferred_pt=14.5,
                min_pt=12.5,
                line_spacing=1.18,
                space_after_pt=5.0,
            )
            if overflow:
                warnings.append(f"Slide {slide_num}: notes under table dense; shorten.")
            _format_bullet_paragraphs(
                tb.text_frame, bullets, body_font, font_pt, palette["text"], palette["primary"], space_after_pt=5.0
            )

    # --- Archetype 7b: Native Data-Bound OOXML Chart ---
    elif archetype in ("chart", "chart_right", "chart_left"):
        chart_spec = spec.get("chart") or {}
        bullets = spec.get("bullets") or spec.get("points") or []
        if archetype == "chart" or not bullets:
            ch_h = main_h * (0.72 if bullets else 0.96)
            _render_native_chart(
                slide, chart_spec, box["left"], box["top"], box["width"], ch_h, body_font, palette, warnings, slide_num
            )
            if bullets:
                bt_top = box["top"] + ch_h + 0.14
                bt_h = max(0.75, main_h - ch_h - 0.14)
                tb = slide.shapes.add_textbox(_in(box["left"]), _in(bt_top), _in(box["width"]), _in(bt_h))
                f_pt, _ = choose_fitted_font_size(_flatten_bullet_strings(bullets), _in_to_pt(box["width"]), _in_to_pt(bt_h), 14.5, 12.5)
                _format_bullet_paragraphs(tb.text_frame, bullets, body_font, f_pt, palette["text"], palette["primary"])
        else:
            gap = 0.28
            ch_w = (box["width"] - gap) * 0.56
            txt_w = (box["width"] - gap) - ch_w
            if archetype == "chart_right":
                txt_l, ch_l = box["left"], box["left"] + txt_w + gap
            else:
                ch_l, txt_l = box["left"], box["left"] + ch_w + gap
            _render_native_chart(slide, chart_spec, ch_l, box["top"], ch_w, main_h, body_font, palette, warnings, slide_num)
            tb = slide.shapes.add_textbox(_in(txt_l), _in(box["top"] + 0.08), _in(txt_w), _in(max(1.2, main_h - 0.16)))
            f_pt, _ = choose_fitted_font_size(_flatten_bullet_strings(bullets), _in_to_pt(txt_w), _in_to_pt(main_h - 0.16), 15.5, 13.0)
            _format_bullet_paragraphs(tb.text_frame, bullets, body_font, f_pt, palette["text"], palette["primary"], space_after_pt=7.0)

    # --- Archetype 8: Native Editable Method Flow Diagram ---
    elif archetype == "method_flow":
        steps = spec.get("steps") or []
        bullets = spec.get("bullets") or spec.get("points") or []
        n_steps = max(1, min(5, len(steps)))
        flow_h = main_h * 0.58 if bullets else min(main_h * 0.85, 3.1)
        flow_top = box["top"] if bullets else (box["top"] + max(0.0, (main_h - flow_h) * 0.35))
        arrow_w = 0.28
        card_w = (box["width"] - arrow_w * (n_steps - 1)) / n_steps

        for idx, st in enumerate(steps[:n_steps]):
            cx = box["left"] + idx * (card_w + arrow_w)
            st_title = str(st.get("title") or f"Step {idx + 1}").strip() if isinstance(st, dict) else str(st)
            st_detail = str(st.get("detail") or "").strip() if isinstance(st, dict) else ""

            card = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, _in(cx), _in(flow_top), _in(card_w), _in(flow_h)
            )
            _style_flat_shape(card)
            card.fill.solid()
            card.fill.fore_color.rgb = _rgb(palette["card_bg"])
            card.line.color.rgb = _rgb(palette["primary"])

            # Step number badge
            badge_col = palette["primary"] if idx % 2 == 0 else palette["accent"]
            badge = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, _in(cx), _in(flow_top), _in(card_w), _in(0.46)
            )
            _style_flat_shape(badge)
            badge.fill.solid()
            badge.fill.fore_color.rgb = _rgb(badge_col)
            badge.line.fill.background()
            btf = badge.text_frame
            btf.clear()
            bp = btf.paragraphs[0]
            bp.alignment = PP_ALIGN.CENTER
            br = bp.add_run()
            br.text = f"{idx + 1}. {st_title}"
            _set_run_font(br, title_font, 13.5, bold=True, color_hex=_text_color_on_fill(badge_col))

            if st_detail:
                dt_tb = slide.shapes.add_textbox(
                    _in(cx + 0.12), _in(flow_top + 0.56), _in(card_w - 0.24), _in(max(0.6, flow_h - 0.66))
                )
                dt_pt, overflow = choose_fitted_font_size(
                    [st_detail],
                    box_width_pt=_in_to_pt(card_w - 0.24),
                    box_height_pt=_in_to_pt(max(0.6, flow_h - 0.66)),
                    preferred_pt=14.0,
                    min_pt=11.5,
                    line_spacing=1.20,
                )
                if overflow:
                    warnings.append(f"Slide {slide_num}: method_flow step {idx + 1} text tight.")
                dtf = dt_tb.text_frame
                dtf.clear()
                dtf.word_wrap = True
                dp = dtf.paragraphs[0]
                dr = dp.add_run()
                dr.text = st_detail
                _set_run_font(dr, body_font, dt_pt, color_hex=palette["text"])

            if idx < n_steps - 1:
                arr_x = cx + card_w + 0.04
                arr_y = flow_top + flow_h * 0.44
                arr = slide.shapes.add_shape(
                    MSO_SHAPE.RIGHT_ARROW, _in(arr_x), _in(arr_y), _in(arrow_w - 0.08), _in(0.28)
                )
                _style_flat_shape(arr)
                arr.fill.solid()
                arr.fill.fore_color.rgb = _rgb(palette["accent"])
                arr.line.fill.background()

        if bullets:
            bt_top = flow_top + flow_h + 0.14
            bt_h = max(0.75, box["top"] + main_h - bt_top)
            tb = slide.shapes.add_textbox(_in(box["left"]), _in(bt_top), _in(box["width"]), _in(bt_h))
            font_pt, _ = choose_fitted_font_size(
                _flatten_bullet_strings(bullets),
                box_width_pt=_in_to_pt(box["width"]),
                box_height_pt=_in_to_pt(bt_h),
                preferred_pt=14.5,
                min_pt=12.5,
                line_spacing=1.16,
                space_after_pt=4.0,
            )
            _format_bullet_paragraphs(
                tb.text_frame, bullets, body_font, font_pt, palette["text"], palette["primary"], space_after_pt=4.0
            )
    else:
        warnings.append(f"Slide {slide_num}: unknown layout '{archetype}'; fell back to bullets.")
        bullets = spec.get("bullets") or spec.get("points") or []
        tb = slide.shapes.add_textbox(_in(box["left"]), _in(box["top"]), _in(box["width"]), _in(main_h))
        _format_bullet_paragraphs(tb.text_frame, bullets, body_font, 15.0, palette["text"], palette["primary"])

    # Bottom takeaway highlight strip (if requested)
    if takeaway:
        bar_top = box["top"] + main_h + 0.10
        _render_takeaway_bar(slide, takeaway, box["left"], bar_top, box["width"], takeaway_h, body_font, palette)

    # Subtle page-level provenance footer
    _add_provenance_strip(slide, evidence_items, explicit_footer, box, body_font, palette)

    # Remove unused empty template placeholders so "Click to add text" never renders
    _clean_unused_placeholders(slide, used_shapes)

    # Speaker notes
    _write_slide_notes(slide, _format_speaker_notes(spec.get("speaker_notes")))

    return {
        "slide_number": slide_num,
        "archetype": archetype,
        "layout_used": lay.name,
        "title": title_text,
        "figures": placed_figures,
    }


def _apply_edit_operations(
    prs: Any,
    ops: Sequence[Dict[str, Any]],
    assets_by_id: Dict[str, Dict[str, Any]],
    title_font: str,
    body_font: str,
    palette: Dict[str, str],
    use_zh: bool,
    warnings: List[str],
) -> List[Dict[str, Any]]:
    """Apply surgical edits to an existing starting deck and return structured change_records."""
    change_records: List[Dict[str, Any]] = []

    for op in ops:
        action = str(op.get("action") or "").strip().lower()
        reason = str(op.get("reason") or "").strip()

        if action == "update_slide_text":
            s_idx = int(op["slide_number"]) - 1
            if not (0 <= s_idx < len(prs.slides)):
                warnings.append(f"Edit op update_slide_text: slide {s_idx + 1} out of range.")
                continue
            slide = prs.slides[s_idx]
            before_title = slide.shapes.title.text.strip() if slide.shapes.title else ""

            if op.get("new_title") is not None:
                if slide.shapes.title is not None:
                    tf = slide.shapes.title.text_frame
                    tf.clear()
                    r = tf.paragraphs[0].add_run()
                    r.text = str(op["new_title"])
                    _set_run_font(r, title_font, 22.0, bold=True, color_hex=palette["primary"])
                change_records.append(
                    {
                        "slide_number": s_idx + 1,
                        "action": "update_title",
                        "before": before_title,
                        "after": str(op["new_title"]),
                        "reason": reason,
                    }
                )

            if op.get("replace_text_pairs"):
                for pair in op["replace_text_pairs"]:
                    old_s = str(pair.get("old") or "")
                    new_s = str(pair.get("new") or "")
                    if not old_s:
                        continue
                    replaced_count = 0
                    for sh in slide.shapes:
                        if sh.has_text_frame:
                            for para in sh.text_frame.paragraphs:
                                full_p = para.text
                                if old_s in full_p:
                                    # Preserve paragraph first-run style cleanly
                                    replaced = full_p.replace(old_s, new_s)
                                    if para.runs:
                                        para.runs[0].text = replaced
                                        for extra in para.runs[1:]:
                                            extra.text = ""
                                    else:
                                        para.text = replaced
                                    replaced_count += 1
                        if sh.has_table:
                            for row in sh.table.rows:
                                for cell in row.cells:
                                    if old_s in cell.text:
                                        cell.text = cell.text.replace(old_s, new_s)
                                        replaced_count += 1
                    change_records.append(
                        {
                            "slide_number": s_idx + 1,
                            "action": "replace_text",
                            "before": old_s,
                            "after": new_s,
                            "occurrences_updated": replaced_count,
                            "reason": reason,
                        }
                    )

            if op.get("new_bullets") is not None:
                target_sh = None
                if op.get("shape_index") is not None and 0 <= int(op["shape_index"]) < len(slide.shapes):
                    target_sh = slide.shapes[int(op["shape_index"])]
                else:
                    for sh in slide.shapes:
                        if sh.has_text_frame and sh is not slide.shapes.title:
                            if not (sh.is_placeholder and any(k in str(sh.placeholder_format.type) for k in ("FOOTER", "DATE", "SLIDE_NUMBER"))):
                                target_sh = sh
                                break
                if target_sh is not None and target_sh.has_text_frame:
                    before_txt = target_sh.text_frame.text.strip()[:200]
                    bw_pt = _in_to_pt(target_sh.width / EMU_PER_IN)
                    bh_pt = _in_to_pt(target_sh.height / EMU_PER_IN)
                    f_pt, _ = choose_fitted_font_size(
                        _flatten_bullet_strings(op["new_bullets"]), bw_pt, bh_pt, 16.0, 13.0
                    )
                    _format_bullet_paragraphs(
                        target_sh.text_frame, op["new_bullets"], body_font, f_pt, palette["text"], palette["primary"]
                    )
                    change_records.append(
                        {
                            "slide_number": s_idx + 1,
                            "action": "replace_bullets",
                            "before": before_txt,
                            "after": f"{len(op['new_bullets'])} condensed bullets",
                            "reason": reason,
                        }
                    )

        elif action == "update_notes":
            s_idx = int(op["slide_number"]) - 1
            if not (0 <= s_idx < len(prs.slides)):
                continue
            slide = prs.slides[s_idx]
            before_n = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                before_n = slide.notes_slide.notes_text_frame.text.strip()[:120]
            new_n = _format_speaker_notes(op.get("speaker_notes"))
            _write_slide_notes(slide, new_n)
            change_records.append(
                {
                    "slide_number": s_idx + 1,
                    "action": "update_notes",
                    "before": before_n or "(empty)",
                    "after": new_n[:140],
                    "reason": reason,
                }
            )

        elif action == "add_provenance_footer":
            s_idx = int(op["slide_number"]) - 1
            if not (0 <= s_idx < len(prs.slides)):
                continue
            slide = prs.slides[s_idx]
            slide_w_in = prs.slide_width / EMU_PER_IN
            slide_h_in = prs.slide_height / EMU_PER_IN
            box = _compute_safe_content_box(slide, slide_w_in, slide_h_in, slide.shapes.title)
            _add_provenance_strip(
                slide, op.get("evidence") or [], str(op.get("text") or ""), box, body_font, palette
            )
            change_records.append(
                {
                    "slide_number": s_idx + 1,
                    "action": "add_provenance_footer",
                    "before": "(none)",
                    "after": str(op.get("text") or "auto evidence footer"),
                    "reason": reason,
                }
            )

        elif action == "insert_slide":
            slide_spec = op.get("slide_spec") or {}
            built = _build_slide_from_spec(
                prs,
                slide_spec,
                len(prs.slides) + 1,
                assets_by_id,
                title_font,
                body_font,
                palette,
                use_zh,
                warnings,
            )
            insert_pos = op.get("insert_at")
            if insert_pos is not None:
                n = len(prs.slides)
                target = max(1, min(n, int(insert_pos)))
                order = list(range(1, n))
                order.insert(target - 1, n)
                _reorder_slides(prs, order)
            change_records.append(
                {
                    "slide_number": insert_pos or len(prs.slides),
                    "action": "insert_slide",
                    "before": "(none)",
                    "after": built["title"],
                    "reason": reason,
                }
            )

        elif action == "delete_slide":
            s_idx = int(op["slide_number"]) - 1
            if 0 <= s_idx < len(prs.slides):
                t_before = prs.slides[s_idx].shapes.title.text.strip() if prs.slides[s_idx].shapes.title else f"Slide {s_idx + 1}"
                _delete_slide(prs, s_idx)
                change_records.append(
                    {
                        "slide_number": s_idx + 1,
                        "action": "delete_slide",
                        "before": t_before,
                        "after": "(deleted)",
                        "reason": reason,
                    }
                )

        elif action == "update_table_cell":
            s_idx = int(op["slide_number"]) - 1
            if not (0 <= s_idx < len(prs.slides)):
                continue
            slide = prs.slides[s_idx]
            tables = [sh.table for sh in slide.shapes if sh.has_table]
            t_idx = int(op.get("table_index") or 0)
            if not (0 <= t_idx < len(tables)):
                warnings.append(f"Edit op update_table_cell: table_index {t_idx} not found on slide {s_idx + 1}.")
                continue
            tbl = tables[t_idx]
            r_i = int(op["row"])
            c_i = int(op["col"])
            if 0 <= r_i < len(tbl.rows) and 0 <= c_i < len(tbl.columns):
                cell = tbl.cell(r_i, c_i)
                before_val = cell.text.strip()
                new_val = str(op.get("new_value") or "")
                # Preserve existing run formatting if present
                if cell.text_frame.paragraphs and cell.text_frame.paragraphs[0].runs:
                    cell.text_frame.paragraphs[0].runs[0].text = new_val
                    for extra in cell.text_frame.paragraphs[0].runs[1:]:
                        extra.text = ""
                else:
                    cell.text = new_val
                change_records.append(
                    {
                        "slide_number": s_idx + 1,
                        "action": "update_table_cell",
                        "before": f"R{r_i}C{c_i}='{before_val}'",
                        "after": f"R{r_i}C{c_i}='{new_val}'",
                        "reason": reason,
                    }
                )

        elif action == "replace_or_add_figure":
            s_idx = int(op["slide_number"]) - 1
            if not (0 <= s_idx < len(prs.slides)):
                continue
            slide = prs.slides[s_idx]
            fig_spec = op.get("figure") or {}
            # Optionally remove an existing picture shape and reuse its bounding box
            target_box = op.get("box_in")  # [left, top, width, height]
            replaced_pic = False
            if op.get("replace_picture_index") is not None:
                pics = [sh for sh in slide.shapes if "PICTURE" in str(sh.shape_type)]
                p_idx = int(op["replace_picture_index"])
                if 0 <= p_idx < len(pics):
                    old_pic = pics[p_idx]
                    if not target_box:
                        target_box = [
                            old_pic.left / EMU_PER_IN,
                            old_pic.top / EMU_PER_IN,
                            old_pic.width / EMU_PER_IN,
                            old_pic.height / EMU_PER_IN,
                        ]
                    _remove_shape(old_pic)
                    replaced_pic = True
            if not target_box:
                sw = prs.slide_width / EMU_PER_IN
                sh = prs.slide_height / EMU_PER_IN
                target_box = [sw * 0.48, 1.35, sw * 0.46, sh - 2.1]
            _render_figure_block(
                slide,
                fig_spec,
                assets_by_id,
                float(target_box[0]),
                float(target_box[1]),
                float(target_box[2]),
                float(target_box[3]),
                body_font,
                palette,
                use_zh,
                warnings,
                s_idx + 1,
            )
            change_records.append(
                {
                    "slide_number": s_idx + 1,
                    "action": "replace_figure" if replaced_pic else "add_figure",
                    "before": "previous picture" if replaced_pic else "(none)",
                    "after": str(fig_spec.get("label") or fig_spec.get("asset_id") or fig_spec.get("path")),
                    "reason": reason,
                }
            )

        elif action == "reorder_slides":
            order = [int(x) for x in op.get("new_order", [])]
            if order:
                _reorder_slides(prs, order)
                change_records.append(
                    {
                        "slide_number": None,
                        "action": "reorder_slides",
                        "before": "original order",
                        "after": str(order),
                        "reason": reason,
                    }
                )

        else:
            warnings.append(f"Unknown edit operation action: '{action}'.")

    return change_records


def _write_evidence_outputs(
    deck_plan: Dict[str, Any],
    out_dir: Path,
    evidence_json_path: Path,
    evidence_md_path: Path,
) -> Dict[str, Any]:
    """Emit structured evidence_map.json and readable evidence_map.md."""
    slides_ev: List[Dict[str, Any]] = []
    for idx, sl in enumerate(deck_plan.get("slides", []), start=1):
        ev_list = sl.get("evidence") or []
        slides_ev.append(
            {
                "slide_number": idx,
                "slide_id": sl.get("slide_id") or f"S{idx:02d}",
                "narrative_role": sl.get("narrative_role") or sl.get("role") or "content",
                "claim": str(sl.get("claim") or sl.get("title") or "").strip(),
                "layout": str(sl.get("layout") or sl.get("archetype") or "bullets"),
                "evidence_items": ev_list,
                "uncertainty_or_conditions": sl.get("conditions") or sl.get("uncertainty") or "",
            }
        )

    ev_doc = {
        "paper_title": deck_plan.get("paper_title") or "",
        "source_pdf": deck_plan.get("source_pdf") or "",
        "audience": deck_plan.get("audience") or "",
        "duration_minutes": deck_plan.get("duration_minutes"),
        "total_slides": len(slides_ev),
        "slides": slides_ev,
    }
    save_json(evidence_json_path, ev_doc)

    md_lines = [
        f"# Page-Level Evidence Map: {ev_doc['paper_title'] or 'Academic Presentation'}",
        "",
        f"- **Source PDF**: `{ev_doc['source_pdf']}`",
        f"- **Audience / Duration**: {ev_doc['audience'] or 'General academic'} / {ev_doc['duration_minutes'] or 'N/A'} min",
        f"- **Total Slides**: {ev_doc['total_slides']}",
        "",
        "| Slide | Role | Main Claim | Source Locators (Page / Section / Fig / Table) | Verified Anchor / Conditions |",
        "|---:|---|---|---|---|",
    ]
    for s in slides_ev:
        locators = []
        anchors = []
        for it in s["evidence_items"]:
            loc_p = [str(it[k]) for k in ("label", "section") if it.get(k)]
            if it.get("page") is not None:
                loc_p.append(f"p. {it['page']}")
            if loc_p:
                locators.append(", ".join(loc_p))
            anc = str(it.get("quote_or_value") or it.get("condition") or "").strip()
            if it.get("attribution") and it["attribution"] != "this_paper":
                anc = f"[{it['attribution']}] {anc}".strip()
            if anc:
                anchors.append(anc)
        loc_str = "; ".join(locators) if locators else "(title / framing)"
        anc_str = "; ".join(anchors)[:160].replace("|", "/") if anchors else str(s["uncertainty_or_conditions"]).replace("|", "/")
        claim_clean = s["claim"].replace("|", "/")
        md_lines.append(f"| {s['slide_number']} | {s['narrative_role']} | {claim_clean} | {loc_str} | {anc_str} |")

    save_text(evidence_md_path, "\n".join(md_lines) + "\n")
    return ev_doc


def _write_speaker_notes_md(deck_plan: Dict[str, Any], prs: Any, out_path: Path) -> None:
    lines = [f"# Speaker Notes: {deck_plan.get('paper_title') or 'Academic Presentation'}", ""]
    for idx, slide in enumerate(prs.slides, start=1):
        title = slide.shapes.title.text.strip() if slide.shapes.title else f"Slide {idx}"
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        lines.append(f"## Slide {idx}: {title}")
        lines.append("")
        lines.append(notes if notes else "_(No speaker notes)_")
        lines.append("")
    save_text(out_path, "\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build or surgically edit a template-faithful, evidence-mapped academic .pptx deck."
    )
    parser.add_argument("--plan", type=str, required=True, help="Path to deck_plan.json.")
    parser.add_argument("--template", type=str, default=None, help="Path to target .pptx template (create mode).")
    parser.add_argument("--starting-deck", type=str, default=None, help="Path to starting .pptx deck (edit mode).")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Path to assets_manifest.json from extract_figures.py.")
    parser.add_argument("--out-pptx", type=str, required=True, help="Output path for editable .pptx.")
    parser.add_argument("--out-evidence-json", type=str, default=None, help="Output path for evidence_map.json.")
    parser.add_argument("--out-evidence-md", type=str, default=None, help="Output path for evidence_map.md.")
    parser.add_argument("--out-notes-md", type=str, default=None, help="Output path for standalone speaker_notes.md.")
    parser.add_argument("--out-manifest", type=str, default=None, help="Output path for build_manifest.json.")
    parser.add_argument("--strict-slide-cap", action="store_true", help="Fail if slide count exceeds deck_plan.constraints.max_slides.")
    args = parser.parse_args()

    try:
        from pptx import Presentation  # type: ignore
        from pptx.util import Inches  # type: ignore
    except Exception as exc:
        print(f"[build_academic_deck] ERROR: python-pptx is required ({exc}).", file=sys.stderr)
        return 2

    plan = _normalize_plan(load_json(args.plan))
    mode = str(plan.get("mode") or ("edit" if args.starting_deck else "create")).strip().lower()

    out_pptx = Path(args.out_pptx)
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    out_ev_json = Path(args.out_evidence_json) if args.out_evidence_json else out_pptx.with_name("evidence_map.json")
    out_ev_md = Path(args.out_evidence_md) if args.out_evidence_md else out_pptx.with_name("evidence_map.md")
    out_notes_md = Path(args.out_notes_md) if args.out_notes_md else out_pptx.with_name("speaker_notes.md")
    out_manifest = Path(args.out_manifest) if args.out_manifest else out_pptx.with_name("build_manifest.json")

    assets_by_id: Dict[str, Dict[str, Any]] = {}
    if args.assets_manifest and Path(args.assets_manifest).exists():
        am = load_json(args.assets_manifest)
        for a in am.get("assets", []):
            if a.get("asset_id"):
                assets_by_id[a["asset_id"]] = a

    # Detect language / CJK requirement from visible slide content only (ignore file paths)
    lang_declared = str(plan.get("language") or "").strip().lower()
    if lang_declared.startswith("zh"):
        use_zh = True
    elif lang_declared.startswith("en"):
        # Check if actual slide titles/bullets still contain CJK (bilingual deck)
        visible_blob = str(plan.get("paper_title") or "") + " " + str(plan.get("slides") or "")
        use_zh = contains_cjk(visible_blob)
    else:
        visible_blob = str(plan.get("paper_title") or "") + " " + str(plan.get("slides") or "")
        use_zh = contains_cjk(visible_blob)

    fonts_info = discover_system_fonts()
    installed_fonts = fonts_info.get("families", [])

    template_path = Path(args.template) if args.template else (Path(plan["template_path"]) if plan.get("template_path") else None)
    starting_path = Path(args.starting_deck) if args.starting_deck else (Path(plan["starting_deck_path"]) if plan.get("starting_deck_path") else None)

    base_path = starting_path if (mode == "edit" and starting_path and starting_path.exists()) else (template_path if (template_path and template_path.exists()) else None)
    palette = _extract_palette(base_path, plan.get("theme"))

    # Resolve fonts (respect explicit plan font request, else safe metric-compatible font)
    req_title_font = (plan.get("fonts") or {}).get("title") or ("Microsoft YaHei" if use_zh else "Calibri")
    req_body_font = (plan.get("fonts") or {}).get("body") or req_title_font
    title_font_res = resolve_font_family(req_title_font, installed_fonts, needs_cjk=use_zh)
    body_font_res = resolve_font_family(req_body_font, installed_fonts, needs_cjk=use_zh)
    cjk_font_res = resolve_font_family("Microsoft YaHei", installed_fonts, needs_cjk=True)
    title_font = title_font_res["resolved"]
    body_font = body_font_res["resolved"]
    global _ACTIVE_EA_FONT
    _ACTIVE_EA_FONT = cjk_font_res["resolved"] if use_zh else body_font

    warnings: List[str] = []
    change_records: List[Dict[str, Any]] = []
    built_slides: List[Dict[str, Any]] = []

    if mode == "edit" and starting_path and starting_path.exists():
        prs = load_presentation_safe(starting_path)
        ops = plan.get("edit_operations") or []
        change_records = _apply_edit_operations(
            prs, ops, assets_by_id, title_font, body_font, palette, use_zh, warnings
        )
    else:
        if template_path and template_path.exists():
            prs = load_presentation_safe(template_path)
            if plan.get("clear_template_sample_slides", True):
                removed = len(prs.slides)
                for i in range(removed - 1, -1, -1):
                    _delete_slide(prs, i)
                if removed > 0:
                    change_records.append(
                        {
                            "slide_number": None,
                            "action": "clear_template_sample_slides",
                            "before": f"{removed} template placeholder/sample slides",
                            "after": "0 sample slides (masters/layouts/theme preserved)",
                            "reason": "Build fresh deck on top of template masters and layouts.",
                        }
                    )
        else:
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            if template_path:
                warnings.append(f"Requested template not found ({template_path}); built with clean 16:9 academic default.")

        slide_specs = plan.get("slides") or []
        max_slides = (plan.get("constraints") or {}).get("max_slides")
        if max_slides is not None and len(slide_specs) > int(max_slides):
            msg = f"Deck plan has {len(slide_specs)} slides, exceeding constraints.max_slides={max_slides}."
            if args.strict_slide_cap:
                print(f"[build_academic_deck] ERROR: {msg}", file=sys.stderr)
                return 3
            warnings.append(msg)

        for idx, spec in enumerate(slide_specs, start=1):
            rec = _build_slide_from_spec(
                prs, spec, idx, assets_by_id, title_font, body_font, palette, use_zh, warnings
            )
            built_slides.append(rec)

        change_records.append(
            {
                "slide_number": None,
                "action": "build_from_deck_plan",
                "before": str(template_path) if template_path else "blank 16:9 canvas",
                "after": f"{len(prs.slides)} editable slides built from structured deck_plan.json",
                "reason": "Restructured paper narrative into claim-driven academic presentation.",
            }
        )

    prs.save(str(out_pptx))
    _write_evidence_outputs(plan, out_pptx.parent, out_ev_json, out_ev_md)
    _write_speaker_notes_md(plan, prs, out_notes_md)

    manifest = {
        "mode": mode,
        "output_pptx": str(out_pptx),
        "evidence_map_json": str(out_ev_json),
        "evidence_map_md": str(out_ev_md),
        "speaker_notes_md": str(out_notes_md),
        "template_path": str(template_path) if template_path else None,
        "starting_deck_path": str(starting_path) if starting_path else None,
        "slide_count": len(prs.slides),
        "slide_width_in": round(prs.slide_width / EMU_PER_IN, 3),
        "slide_height_in": round(prs.slide_height / EMU_PER_IN, 3),
        "palette": palette,
        "font_audit": {
            "title": title_font_res,
            "body": body_font_res,
            "cjk_detected": use_zh,
        },
        "built_slides": built_slides,
        "change_records": change_records,
        "warnings": warnings,
    }
    save_json(out_manifest, manifest)

    print(
        f"[build_academic_deck] Built {len(prs.slides)} slides ({mode}) -> {out_pptx} | "
        f"fonts=({title_font}/{body_font}) | warnings={len(warnings)}"
    )
    for w in warnings:
        print(f"  WARN: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
