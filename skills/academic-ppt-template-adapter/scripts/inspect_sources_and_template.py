#!/usr/bin/env python3
"""Deep Forensics Inspector for Academic PPT Template & Format Adaptation.

Inspects:
  1. Target .pptx template: slide masters, layouts, placeholders (with master geometry
     inheritance), OOXML theme colors/fonts (a:clrScheme & a:fontScheme), branding/logo/
     header/footer exclusion zones, computed safe content box, canvas/header light-dark
     tone, and system font portability via fc-list.
  2. Optional source/starting .pptx deck: dimensions, aspect-ratio delta vs template,
     per-slide content inventory (text, tables + cell counts, pictures + aspect ratios,
     native charts, grouped shapes, speaker notes), non-theme font/color drift,
     overflows, whole-deck batch consistency issues, and preservation baselines
     (citations & numeric+unit claims).
  3. Optional source research paper PDF(s) and text/Markdown/CSV materials: multi-tier
     extraction (pymupdf -> pdfplumber -> pypdf -> pdftotext), encrypted/corrupted/
     scanned detection, optional OCR & page rendering, section structure, figure/table/
     equation catalog with caption bounding boxes, and numeric+unit ground truth.

Outputs:
  - <out-dir>/inspection_report.json
  - <out-dir>/<paper_stem>_indexed_text.txt (for each readable PDF)
  - <out-dir>/pdf_pages/page_XXX.png (when --render-pages is specified)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    EMU_PER_IN,
    EMU_PER_PT,
    compute_pptx_master_theme_c14n,
    contains_cjk,
    count_words_mixed,
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    extract_solid_fill_hex,
    extract_theme_from_master,
    get_run_fonts,
    import_pymupdf,
    is_dark_color,
    is_placeholder_junk,
    load_json,
    load_presentation_safe,
    parse_hex_color,
    rect_area,
    rect_intersection_area,
    resolve_font,
    resolve_shape_box_in,
    save_json,
    save_text,
    text_overlap_metrics,
)


def _aspect_label(w_in: float, h_in: float) -> str:
    if h_in <= 0:
        return "unknown"
    r = w_in / h_in
    if abs(r - 16.0 / 9.0) < 0.04:
        return "16:9"
    if abs(r - 4.0 / 3.0) < 0.04:
        return "4:3"
    if abs(r - 16.0 / 10.0) < 0.04:
        return "16:10"
    return f"{r:.2f}:1"


def _classify_layout_role(layout_name: str, ph_types: Sequence[str]) -> str:
    low = (layout_name or "").strip().lower()
    types_set = set(ph_types)
    has_title = any(t in types_set for t in ("TITLE", "CENTER_TITLE"))
    has_sub = "SUBTITLE" in types_set
    body_count = sum(1 for t in ph_types if t in ("BODY", "OBJECT", "TABLE", "CHART", "MEDIA_CLIP"))
    pic_count = sum(1 for t in ph_types if t == "PICTURE")

    if "blank" in low or "空白" in low or (not has_title and body_count == 0 and pic_count == 0):
        return "blank"
    if "section" in low or "节标题" in low or "章节" in low or "过渡" in low:
        return "section"
    if "title slide" in low or "封面" in low or "标题幻灯片" in low or ("CENTER_TITLE" in types_set and has_sub):
        return "title"
    if "comparison" in low or "比较" in low or "对比" in low:
        return "comparison"
    if "two content" in low or "两栏" in low or "双栏" in low or body_count >= 2:
        return "two_content"
    if "picture" in low or "图片" in low or pic_count >= 1:
        return "picture_caption"
    if "title only" in low or "仅标题" in low or (has_title and body_count == 0 and not has_sub):
        return "title_only"
    if has_title and has_sub and body_count == 0:
        return "title"
    if has_title and body_count >= 1:
        return "title_and_content"
    return "other"


def _classify_non_placeholder_zone(
    box: Tuple[float, float, float, float],
    slide_w: float,
    slide_h: float,
    is_picture: bool,
    fill_hex: Optional[str],
    shape_name: str,
) -> Dict[str, Any]:
    """Classify a master/layout decorative or branding shape into backdrop vs exclusion zone."""
    l, t, w, h = box
    r = l + w
    b = t + h
    area_ratio = (max(0.0, w) * max(0.0, h)) / max(slide_w * slide_h, 1e-6)
    kind = "decorative_obstacle"

    # Full-bleed background wallpaper or fill panel
    if area_ratio >= 0.72:
        kind = "background_backdrop"
    # Very thin hairline divider (keep note, but minimal obstacle)
    elif min(w, h) <= 0.04 and max(w, h) >= slide_w * 0.25:
        if t <= slide_h * 0.24:
            kind = "header_divider"
        elif t >= slide_h * 0.82:
            kind = "footer_divider"
        else:
            kind = "decorative_line"
    # Wide top banner (supports taller institutional dark headers up to 34% slide height)
    elif t <= slide_h * 0.14 and b <= slide_h * 0.34 and w >= slide_w * 0.45:
        kind = "header_banner"
    # Wide bottom footer bar
    elif t >= slide_h * 0.82 and w >= slide_w * 0.38:
        kind = "footer_bar"
    # Left or right vertical sidebar
    elif h >= slide_h * 0.45 and w <= slide_w * 0.20 and (l <= slide_w * 0.05 or r >= slide_w * 0.95):
        kind = "left_sidebar" if l <= slide_w * 0.10 else "right_sidebar"
    # Logo / emblem / corner badge (especially pictures or small corner shapes)
    elif is_picture or (w <= slide_w * 0.36 and h <= slide_h * 0.26):
        if t <= slide_h * 0.25 and (l <= slide_w * 0.28 or r >= slide_w * 0.72):
            kind = "corner_logo_top"
        elif b >= slide_h * 0.75 and (l <= slide_w * 0.28 or r >= slide_w * 0.72):
            kind = "corner_logo_bottom"
        elif is_picture:
            kind = "branding_picture"
        else:
            kind = "branding_badge"

    return {
        "name": shape_name,
        "kind": kind,
        "is_picture": is_picture,
        "fill_hex": fill_hex,
        "box_in": [round(l, 3), round(t, 3), round(w, 3), round(h, 3)],
        "rect_in": [round(l, 3), round(t, 3), round(r, 3), round(b, 3)],
        "area_ratio": round(area_ratio, 4),
    }


def _compute_safe_zones(
    slide_w: float,
    slide_h: float,
    title_box: Optional[Tuple[float, float, float, float]],
    footer_boxes: Sequence[Tuple[float, float, float, float]],
    zones: Sequence[Dict[str, Any]],
    is_cover_or_section: bool = False,
) -> Dict[str, Any]:
    """Compute safe title box, safe content box, and discrete obstacle rects."""
    pad_x = max(0.35, round(slide_w * 0.038, 3))
    pad_y = max(0.14, round(slide_h * 0.022, 3))

    safe_l = pad_x
    safe_r = slide_w - pad_x
    safe_t = 0.28
    safe_b = slide_h - 0.36

    canvas_bg_hex: Optional[str] = None
    header_bg_hex: Optional[str] = None
    obstacles: List[Dict[str, Any]] = []

    for z in zones:
        kind = z["kind"]
        zl, zt, zr, zb = z["rect_in"]
        if kind == "background_backdrop":
            if z.get("fill_hex"):
                canvas_bg_hex = z["fill_hex"]
            continue
        if kind in ("header_banner", "header_divider"):
            if kind == "header_banner" and z.get("fill_hex"):
                header_bg_hex = z["fill_hex"]
            if not is_cover_or_section:
                safe_t = max(safe_t, zb + pad_y)
            continue
        if kind in ("footer_bar", "footer_divider"):
            safe_b = min(safe_b, zt - pad_y)
            continue
        if kind == "left_sidebar":
            safe_l = max(safe_l, zr + 0.18)
            continue
        if kind == "right_sidebar":
            safe_r = min(safe_r, zl - 0.18)
            continue
        # Discrete branding / corner logos: add to obstacles AND tighten top/bottom if wide
        if kind in ("corner_logo_top", "corner_logo_bottom", "branding_picture", "branding_badge", "decorative_obstacle"):
            obstacles.append(z)
            if kind == "corner_logo_bottom" and zt >= slide_h * 0.78:
                safe_b = min(safe_b, zt - 0.10)
            if kind == "corner_logo_top" and zb <= slide_h * 0.24 and not is_cover_or_section:
                # If logo extends below header, ensure content top clears it when logo sits on top band
                safe_t = max(safe_t, zb + 0.12)

    # Respect footer / date / slide-number placeholders
    for fb in footer_boxes:
        fl, ft, fw, fh = fb
        if ft >= slide_h * 0.78:
            safe_b = min(safe_b, ft - 0.10)

    # Determine usable title box (clamped away from top corner logos)
    if title_box is not None:
        tl, tt, tw, th = title_box
        tr = tl + tw
        tb = tt + th
    else:
        tl = safe_l
        tt = 0.24
        tr = safe_r
        tb = min(1.22, slide_h * 0.17)

    if not is_cover_or_section:
        # Clamp title box horizontally if a top corner logo overlaps its y-range
        for obs in obstacles:
            ol, ot, or_, ob = obs["rect_in"]
            if min(tb, ob) - max(tt, ot) > 0.05:
                if ol > slide_w * 0.55 and tr > ol - 0.12:
                    tr = max(tl + 2.0, ol - 0.14)
                elif or_ < slide_w * 0.45 and tl < or_ + 0.12:
                    tl = min(tr - 2.0, or_ + 0.14)
        # Ensure body content starts strictly below title
        safe_t = max(safe_t, tb + 0.14)

    # Safety clamp so safe box never degenerates
    if safe_r - safe_l < 3.0:
        safe_l = 0.35
        safe_r = slide_w - 0.35
    if safe_b - safe_t < 2.0:
        safe_t = min(1.35, slide_h * 0.20)
        safe_b = max(safe_t + 2.2, slide_h - 0.45)

    return {
        "title_box_in": [round(tl, 3), round(tt, 3), round(max(1.5, tr - tl), 3), round(max(0.45, tb - tt), 3)],
        "safe_content_box_in": [round(safe_l, 3), round(safe_t, 3), round(safe_r - safe_l, 3), round(safe_b - safe_t, 3)],
        "obstacle_rects": obstacles,
        "detected_canvas_bg_hex": canvas_bg_hex,
        "detected_header_bg_hex": header_bg_hex,
    }


def analyze_template_pptx(template_path: Path, installed_fonts: Dict[str, Any]) -> Dict[str, Any]:
    """Perform deep OOXML forensics on the target .pptx template."""
    result: Dict[str, Any] = {
        "path": str(template_path),
        "status": "ok",
        "error": None,
        "width_in": None,
        "height_in": None,
        "aspect_ratio": None,
        "aspect_label": None,
        "existing_demo_slide_count": 0,
        "master_count": 0,
        "layout_count": 0,
        "theme": {},
        "canvas_bg_hex": "#FFFFFF",
        "canvas_tone": "light",
        "header_bg_hex": None,
        "header_tone": "light",
        "master_branding_zones": [],
        "layouts": [],
        "role_to_best_layout": {},
        "insufficient_placeholders": False,
        "font_compatibility": [],
        "recommended_fonts": {},
    }
    try:
        from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore
    except Exception as exc:
        result["status"] = "error"
        result["error"] = f"python-pptx unavailable: {exc}"
        return result

    try:
        prs = load_presentation_safe(template_path)
    except Exception as exc:
        result["status"] = "corrupted"
        result["error"] = f"Failed to open template .pptx/.potx: {exc}"
        return result

    w_in = float(prs.slide_width) / EMU_PER_IN
    h_in = float(prs.slide_height) / EMU_PER_IN
    result["width_in"] = round(w_in, 3)
    result["height_in"] = round(h_in, 3)
    result["aspect_ratio"] = round(w_in / max(h_in, 1e-6), 4)
    result["aspect_label"] = _aspect_label(w_in, h_in)
    result["existing_demo_slide_count"] = len(prs.slides)
    result["master_count"] = len(prs.slide_masters)

    primary_master = prs.slide_masters[0]
    theme = extract_theme_from_master(primary_master)
    result["theme"] = theme
    theme_colors = theme.get("colors", {})

    # Check master slide background fill
    master_bg_hex = extract_solid_fill_hex(primary_master.background, theme_colors)
    if not master_bg_hex:
        master_bg_hex = theme_colors.get("lt1", "#FFFFFF")

    # Inspect non-placeholder shapes on primary master
    master_zones: List[Dict[str, Any]] = []
    master_footer_boxes: List[Tuple[float, float, float, float]] = []
    for sh in primary_master.shapes:
        box = resolve_shape_box_in(sh, primary_master)
        if box is None:
            continue
        if getattr(sh, "is_placeholder", False):
            try:
                ptype = sh.placeholder_format.type.name
            except Exception:
                ptype = "UNKNOWN"
            if ptype in ("FOOTER", "DATE", "SLIDE_NUMBER"):
                master_footer_boxes.append(box)
            continue
        is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
        fill_hex = extract_solid_fill_hex(sh, theme_colors)
        master_zones.append(_classify_non_placeholder_zone(box, w_in, h_in, is_pic, fill_hex, sh.name or "master_shape"))

    result["master_branding_zones"] = master_zones

    # Inspect every slide layout across masters (indexed against prs.slide_layouts for primary master)
    layouts_info: List[Dict[str, Any]] = []
    role_candidates: Dict[str, List[Tuple[int, int]]] = {}
    has_title_layout = False
    has_content_layout = False
    detected_header_bg: Optional[str] = None
    detected_canvas_bg: Optional[str] = master_bg_hex

    for l_idx, layout in enumerate(prs.slide_layouts):
        layout_master = getattr(layout, "slide_master", primary_master)
        phs: List[Dict[str, Any]] = []
        ph_types: List[str] = []
        title_box: Optional[Tuple[float, float, float, float]] = None
        footer_boxes: List[Tuple[float, float, float, float]] = list(master_footer_boxes)
        layout_zones: List[Dict[str, Any]] = list(master_zones)

        layout_bg_hex = extract_solid_fill_hex(layout.background, theme_colors)

        for sh in layout.shapes:
            box = resolve_shape_box_in(sh, layout_master)
            if getattr(sh, "is_placeholder", False):
                try:
                    ptype = sh.placeholder_format.type.name
                    pidx = int(sh.placeholder_format.idx)
                except Exception:
                    ptype = "UNKNOWN"
                    pidx = -1
                ph_types.append(ptype)
                phs.append(
                    {
                        "idx": pidx,
                        "type": ptype,
                        "name": sh.name,
                        "box_in": [round(v, 3) for v in box] if box else None,
                    }
                )
                if box and ptype in ("TITLE", "CENTER_TITLE") and title_box is None:
                    title_box = box
                elif box and ptype in ("FOOTER", "DATE", "SLIDE_NUMBER"):
                    footer_boxes.append(box)
            else:
                if box is not None:
                    is_pic = sh.shape_type == MSO_SHAPE_TYPE.PICTURE
                    fill_hex = extract_solid_fill_hex(sh, theme_colors)
                    layout_zones.append(_classify_non_placeholder_zone(box, w_in, h_in, is_pic, fill_hex, sh.name or "layout_shape"))

        role = _classify_layout_role(layout.name or "", ph_types)
        if role in ("title", "title_and_content", "title_only", "two_content", "comparison", "picture_caption"):
            if "TITLE" in ph_types or "CENTER_TITLE" in ph_types:
                has_title_layout = True
        if role in ("title_and_content", "two_content", "comparison", "picture_caption"):
            has_content_layout = True

        safe = _compute_safe_zones(
            slide_w=w_in,
            slide_h=h_in,
            title_box=title_box,
            footer_boxes=footer_boxes,
            zones=layout_zones,
            is_cover_or_section=(role in ("title", "section")),
        )
        eff_canvas = layout_bg_hex or safe["detected_canvas_bg_hex"] or master_bg_hex or "#FFFFFF"
        eff_header = safe["detected_header_bg_hex"]
        if eff_header and not detected_header_bg and role not in ("title", "section", "blank"):
            detected_header_bg = eff_header
        if eff_canvas and role not in ("title", "section", "blank"):
            detected_canvas_bg = eff_canvas

        layout_entry = {
            "index": l_idx,
            "name": layout.name or f"Layout_{l_idx}",
            "role": role,
            "placeholder_count": len(phs),
            "placeholders": phs,
            "has_footer_placeholder": any(p["type"] == "FOOTER" for p in phs),
            "has_slide_number_placeholder": any(p["type"] == "SLIDE_NUMBER" for p in phs),
            "title_box_in": safe["title_box_in"],
            "safe_content_box_in": safe["safe_content_box_in"],
            "obstacle_rects": safe["obstacle_rects"],
            "canvas_bg_hex": eff_canvas,
            "canvas_tone": "dark" if is_dark_color(parse_hex_color(eff_canvas)) else "light",
            "header_bg_hex": eff_header,
            "header_tone": "dark" if (eff_header and is_dark_color(parse_hex_color(eff_header))) else ("dark" if is_dark_color(parse_hex_color(eff_canvas)) else "light"),
        }
        layouts_info.append(layout_entry)

        # Score candidate layout for its role
        score = len(phs)
        if layout_entry["has_slide_number_placeholder"]:
            score += 2
        if layout_entry["has_footer_placeholder"]:
            score += 2
        role_candidates.setdefault(role, []).append((score, l_idx))

    result["layout_count"] = len(layouts_info)
    result["layouts"] = layouts_info
    result["canvas_bg_hex"] = detected_canvas_bg or "#FFFFFF"
    result["canvas_tone"] = "dark" if is_dark_color(parse_hex_color(result["canvas_bg_hex"])) else "light"
    result["header_bg_hex"] = detected_header_bg
    result["header_tone"] = (
        "dark"
        if (detected_header_bg and is_dark_color(parse_hex_color(detected_header_bg)))
        else result["canvas_tone"]
    )

    for role, cands in role_candidates.items():
        cands.sort(key=lambda x: (-x[0], x[1]))
        result["role_to_best_layout"][role] = cands[0][1]

    result["insufficient_placeholders"] = not (has_title_layout and has_content_layout)

    # Check template theme fonts against installed system fonts
    tf = theme.get("fonts", {})
    checked_fonts: List[Dict[str, Any]] = []
    for slot_key, need_cjk in (
        ("major_latin", False),
        ("minor_latin", False),
        ("major_ea", True),
        ("minor_ea", True),
    ):
        req = tf.get(slot_key)
        res_f = resolve_font(req, installed_fonts, need_cjk=need_cjk)
        res_f["slot"] = slot_key
        checked_fonts.append(res_f)

    result["font_compatibility"] = checked_fonts
    result["recommended_fonts"] = {
        "major_latin": checked_fonts[0]["resolved"],
        "minor_latin": checked_fonts[1]["resolved"],
        "major_ea": checked_fonts[2]["resolved"],
        "minor_ea": checked_fonts[3]["resolved"],
    }
    return result


def _image_natural_size(blob: bytes) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(blob)) as im:
            return im.size
    except Exception:
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            return (int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"))
    return (0, 0)


def _iter_leaf_shapes(shapes: Any) -> List[Any]:
    """Recursively yield non-group shapes, unpacking GROUP shapes cleanly."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    out: List[Any] = []
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            try:
                out.extend(_iter_leaf_shapes(sh.shapes))
            except Exception:
                out.append(sh)
        else:
            out.append(sh)
    return out


def analyze_source_deck(
    deck_path: Path,
    template_info: Optional[Dict[str, Any]],
    installed_fonts: Dict[str, Any],
) -> Dict[str, Any]:
    """Audit a source/starting .pptx deck and compute adaptation gaps against target template."""
    report: Dict[str, Any] = {
        "path": str(deck_path),
        "status": "ok",
        "error": None,
        "width_in": None,
        "height_in": None,
        "aspect_ratio": None,
        "aspect_label": None,
        "slide_count": 0,
        "theme": {},
        "ratio_delta": None,
        "contains_cjk": False,
        "fonts_used": [],
        "non_theme_colors": [],
        "total_images": 0,
        "total_tables": 0,
        "total_table_cells": 0,
        "total_charts": 0,
        "slides_with_notes": 0,
        "citations_catalog": [],
        "numeric_claims_catalog": [],
        "slides": [],
        "consistency_audit": {},
        "adaptation_gaps": [],
    }
    try:
        from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore
    except Exception as exc:
        report["status"] = "error"
        report["error"] = f"python-pptx unavailable: {exc}"
        return report

    try:
        prs = load_presentation_safe(deck_path)
    except Exception as exc:
        report["status"] = "corrupted"
        report["error"] = f"Failed to open source deck .pptx/.potx: {exc}"
        return report

    w_in = float(prs.slide_width) / EMU_PER_IN
    h_in = float(prs.slide_height) / EMU_PER_IN
    report["width_in"] = round(w_in, 3)
    report["height_in"] = round(h_in, 3)
    report["aspect_ratio"] = round(w_in / max(h_in, 1e-6), 4)
    report["aspect_label"] = _aspect_label(w_in, h_in)
    report["slide_count"] = len(prs.slides)

    src_theme = extract_theme_from_master(prs.slide_masters[0]) if prs.slide_masters else {}
    report["theme"] = src_theme

    # Compute aspect-ratio delta vs target template
    if template_info and template_info.get("status") == "ok" and template_info.get("width_in"):
        tw = float(template_info["width_in"])
        th = float(template_info["height_in"])
        src_r = w_in / max(h_in, 1e-6)
        tgt_r = tw / max(th, 1e-6)
        if abs(src_r - tgt_r) < 0.04:
            strategy = "same_aspect_normalize"
        elif tgt_r > src_r:
            strategy = "widescreen_expand_reflow"
        else:
            strategy = "compact_narrow_reflow"
        report["ratio_delta"] = {
            "source_size_in": [round(w_in, 3), round(h_in, 3)],
            "target_size_in": [round(tw, 3), round(th, 3)],
            "source_aspect": report["aspect_label"],
            "target_aspect": template_info.get("aspect_label"),
            "width_scale": round(tw / max(w_in, 1e-6), 4),
            "height_scale": round(th / max(h_in, 1e-6), 4),
            "aspect_change_pct": round((tgt_r - src_r) / max(src_r, 1e-6) * 100.0, 2),
            "reflow_strategy": strategy,
        }

    tgt_theme_palette = set(
        v.upper() for v in (template_info.get("theme", {}).get("colors", {}) if template_info else {}).values() if v
    )

    fonts_counter: Counter = Counter()
    hardcoded_colors: Counter = Counter()
    all_citations: Dict[str, Dict[str, str]] = {}
    all_numbers: Dict[Tuple[str, str], Dict[str, str]] = {}
    any_cjk = False

    title_tops: List[float] = []
    title_lefts: List[float] = []
    body_font_sizes: List[float] = []
    slide_layout_names: List[str] = []
    gaps: List[Dict[str, Any]] = []

    for s_idx, slide in enumerate(prs.slides, start=1):
        layout_name = getattr(slide.slide_layout, "name", "unknown")
        slide_layout_names.append(layout_name)
        master = getattr(slide.slide_layout, "slide_master", None)
        leaf_shapes = _iter_leaf_shapes(slide.shapes)

        title_text = ""
        title_box: Optional[Tuple[float, float, float, float]] = None
        slide_texts: List[str] = []
        slide_fonts: set = set()
        slide_font_sizes: List[float] = []
        img_count = 0
        tbl_count = 0
        tbl_cells = 0
        chart_count = 0
        distorted_imgs = 0
        overflow_shapes = 0
        oob_shapes = 0
        junk_phs = 0
        text_boxes = 0

        # Detect title placeholder first
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title_text = slide.shapes.title.text.strip()
            title_box = resolve_shape_box_in(slide.shapes.title, master)

        # Check OOB strictly on top-level slide shapes (group children use group-local coordinates)
        for top_sh in slide.shapes:
            tbox = resolve_shape_box_in(top_sh, master)
            if tbox:
                l, t, w, h = tbox
                if l < -0.05 or t < -0.05 or (l + w) > w_in + 0.08 or (t + h) > h_in + 0.08:
                    oob_shapes += 1

        for sh in leaf_shapes:
            box = resolve_shape_box_in(sh, master)

            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                img_count += 1
                try:
                    nat_w, nat_h = _image_natural_size(sh.image.blob)
                    if nat_w > 0 and nat_h > 0 and box and box[2] > 0 and box[3] > 0:
                        # Account for crop
                        crop_l = float(getattr(sh, "crop_left", 0.0) or 0.0)
                        crop_r = float(getattr(sh, "crop_right", 0.0) or 0.0)
                        crop_t = float(getattr(sh, "crop_top", 0.0) or 0.0)
                        crop_b = float(getattr(sh, "crop_bottom", 0.0) or 0.0)
                        eff_nw = nat_w * max(0.05, 1.0 - crop_l - crop_r)
                        eff_nh = nat_h * max(0.05, 1.0 - crop_t - crop_b)
                        nat_r = eff_nw / max(eff_nh, 1e-6)
                        ren_r = box[2] / max(box[3], 1e-6)
                        distortion = abs(ren_r - nat_r) / max(nat_r, 1e-6)
                        if distortion > 0.08:
                            distorted_imgs += 1
                except Exception:
                    pass
                continue

            if getattr(sh, "has_table", False):
                tbl_count += 1
                tbl = sh.table
                for row in tbl.rows:
                    for cell in row.cells:
                        tbl_cells += 1
                        ct = cell.text.strip()
                        if ct:
                            slide_texts.append(ct)
                            if contains_cjk(ct):
                                any_cjk = True
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                rf = get_run_fonts(r)
                                for fn in (rf["latin"], rf["ea"]):
                                    if fn:
                                        fonts_counter[fn] += 1
                                        slide_fonts.add(fn)
                                if r.font.size:
                                    slide_font_sizes.append(round(r.font.size.pt, 1))
                continue

            if getattr(sh, "has_chart", False):
                chart_count += 1
                try:
                    if sh.chart.has_title and sh.chart.chart_title.has_text_frame:
                        slide_texts.append(sh.chart.chart_title.text_frame.text.strip())
                except Exception:
                    pass
                continue

            if getattr(sh, "has_text_frame", False):
                txt = sh.text_frame.text.strip()
                if not txt:
                    continue
                if is_placeholder_junk(txt):
                    junk_phs += 1
                    continue
                text_boxes += 1
                slide_texts.append(txt)
                if contains_cjk(txt):
                    any_cjk = True
                # Fallback title detection if no title placeholder
                if not title_text and box and box[1] < h_in * 0.25 and len(txt) <= 140:
                    title_text = txt.splitlines()[0].strip()
                    title_box = box

                paras_str: List[str] = []
                shape_max_pt = 0.0
                for p in sh.text_frame.paragraphs:
                    ptxt = p.text.strip()
                    if ptxt:
                        paras_str.append(ptxt)
                    for r in p.runs:
                        rf = get_run_fonts(r)
                        for fn in (rf["latin"], rf["ea"]):
                            if fn:
                                fonts_counter[fn] += 1
                                slide_fonts.add(fn)
                        if r.font.size:
                            pt_v = round(r.font.size.pt, 1)
                            slide_font_sizes.append(pt_v)
                            shape_max_pt = max(shape_max_pt, pt_v)
                            if title_box is None or (box and box != title_box):
                                body_font_sizes.append(pt_v)
                        try:
                            if r.font.color and r.font.color.rgb is not None:
                                hx = f"#{str(r.font.color.rgb).upper()}"
                                if tgt_theme_palette and hx not in tgt_theme_palette:
                                    hardcoded_colors[hx] += 1
                        except Exception:
                            pass

                if box and paras_str and shape_max_pt > 0:
                    est_h = estimate_text_height_pt(paras_str, box[2], shape_max_pt, line_spacing=1.18, space_after_pt=3.0)
                    if est_h > box[3] * 72.0 * 1.12:
                        overflow_shapes += 1

        if title_box and s_idx > 1:
            title_tops.append(round(title_box[1], 3))
            title_lefts.append(round(title_box[0], 3))

        # Speaker notes
        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass
        if notes_text:
            report["slides_with_notes"] += 1
            if contains_cjk(notes_text):
                any_cjk = True

        full_slide_text = "\n".join(slide_texts)
        cits = extract_citations(full_slide_text)
        nums = extract_numeric_claims(full_slide_text)
        for c in cits:
            all_citations[c["base"]] = c
        for n in nums:
            all_numbers[(n["value"], n["unit"])] = n

        ov_notes = text_overlap_metrics(full_slide_text, notes_text) if notes_text else {"jaccard": 0.0, "a_in_b": 0.0, "b_in_a": 0.0}

        # Infer slide archetype
        if s_idx == 1 and img_count == 0 and tbl_count == 0 and count_words_mixed(full_slide_text) <= 45:
            archetype = "title"
        elif tbl_count >= 1:
            archetype = "table"
        elif chart_count >= 1:
            archetype = "chart"
        elif img_count >= 2:
            archetype = "multi_figure"
        elif img_count == 1:
            archetype = "figure_content"
        elif text_boxes >= 3 and count_words_mixed(full_slide_text) > 15:
            archetype = "two_column_or_multi_box"
        elif count_words_mixed(full_slide_text) <= 18 and s_idx > 1:
            archetype = "section"
        else:
            archetype = "bullets"

        report["total_images"] += img_count
        report["total_tables"] += tbl_count
        report["total_table_cells"] += tbl_cells
        report["total_charts"] += chart_count

        slide_entry = {
            "slide_number": s_idx,
            "source_layout": layout_name,
            "inferred_archetype": archetype,
            "title": title_text,
            "word_count": count_words_mixed(full_slide_text),
            "text_box_count": text_boxes,
            "image_count": img_count,
            "table_count": tbl_count,
            "table_cell_count": tbl_cells,
            "chart_count": chart_count,
            "fonts": sorted(slide_fonts),
            "min_font_pt": min(slide_font_sizes) if slide_font_sizes else None,
            "max_font_pt": max(slide_font_sizes) if slide_font_sizes else None,
            "distorted_images": distorted_imgs,
            "overflow_shapes": overflow_shapes,
            "out_of_bounds_shapes": oob_shapes,
            "leftover_placeholder_prompts": junk_phs,
            "has_notes": bool(notes_text),
            "notes_word_count": count_words_mixed(notes_text),
            "notes_copy_paste_risk": bool(notes_text and (ov_notes["jaccard"] > 0.65 or ov_notes["a_in_b"] > 0.85)),
            "citations": [c["raw"] for c in cits],
            "numeric_claims": [n["raw"] for n in nums],
        }
        report["slides"].append(slide_entry)

        if distorted_imgs:
            gaps.append({"slide": s_idx, "issue": "stretched_image_in_source", "detail": f"{distorted_imgs} image(s) have >8% aspect distortion in source deck."})
        if overflow_shapes:
            gaps.append({"slide": s_idx, "issue": "text_overflow_in_source", "detail": f"{overflow_shapes} text box(es) exceed height budget in source deck."})
        if oob_shapes:
            gaps.append({"slide": s_idx, "issue": "out_of_bounds_in_source", "detail": f"{oob_shapes} shape(s) extend outside source canvas."})
        if junk_phs:
            gaps.append({"slide": s_idx, "issue": "leftover_placeholder_in_source", "detail": f"{junk_phs} empty placeholder prompt(s) found."})

    report["contains_cjk"] = any_cjk
    report["fonts_used"] = [{"font": k, "run_count": v} for k, v in fonts_counter.most_common()]
    report["non_theme_colors"] = [{"hex": k, "run_count": v} for k, v in hardcoded_colors.most_common(20)]
    report["citations_catalog"] = list(all_citations.values())
    report["numeric_claims_catalog"] = list(all_numbers.values())

    # Whole-deck consistency audit
    title_top_spread = round(max(title_tops) - min(title_tops), 3) if len(title_tops) >= 2 else 0.0
    title_left_spread = round(max(title_lefts) - min(title_lefts), 3) if len(title_lefts) >= 2 else 0.0
    distinct_fonts = len(fonts_counter)
    uninstalled_fonts = []
    if installed_fonts.get("available"):
        inst_low = {f.lower() for f in installed_fonts.get("families", [])}
        uninstalled_fonts = [f for f in fonts_counter if f.lower() not in inst_low]

    report["consistency_audit"] = {
        "distinct_font_families": distinct_fonts,
        "uninstalled_source_fonts": uninstalled_fonts,
        "title_top_spread_in": title_top_spread,
        "title_left_spread_in": title_left_spread,
        "body_font_min_pt": min(body_font_sizes) if body_font_sizes else None,
        "body_font_max_pt": max(body_font_sizes) if body_font_sizes else None,
        "distinct_layouts_used": len(set(slide_layout_names)),
    }

    if report["ratio_delta"] and report["ratio_delta"]["reflow_strategy"] != "same_aspect_normalize":
        gaps.insert(
            0,
            {
                "slide": 0,
                "issue": "aspect_ratio_mismatch",
                "detail": (
                    f"Source is {report['ratio_delta']['source_aspect']} ({report['ratio_delta']['source_size_in']}), "
                    f"target template is {report['ratio_delta']['target_aspect']} ({report['ratio_delta']['target_size_in']}); "
                    f"requires {report['ratio_delta']['reflow_strategy']}."
                ),
            },
        )
    if distinct_fonts > 3:
        gaps.append({"slide": 0, "issue": "font_fragmentation", "detail": f"Source deck mixes {distinct_fonts} font families; normalize to target template hierarchy."})
    if uninstalled_fonts:
        gaps.append({"slide": 0, "issue": "uninstalled_source_fonts", "detail": f"Uninstalled source fonts: {', '.join(uninstalled_fonts[:8])}."})
    if title_top_spread > 0.25 or title_left_spread > 0.30:
        gaps.append({"slide": 0, "issue": "inconsistent_title_alignment", "detail": f"Title position jitters across slides (top spread={title_top_spread} in, left spread={title_left_spread} in)."})
    if len(hardcoded_colors) >= 4:
        gaps.append({"slide": 0, "issue": "hardcoded_color_drift", "detail": f"{len(hardcoded_colors)} non-theme hardcoded colors detected; map to target theme while preserving semantic accents."})

    report["adaptation_gaps"] = gaps
    return report


# ---------------------------------------------------------------------------
# Source Research Paper PDF & Text Materials Inspection
# ---------------------------------------------------------------------------

CAPTION_RE = re.compile(
    r"^\s*((?:Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*(S?\d+[a-zA-Z]?))\s*[:.：\-–]?\s*(.+)$",
    flags=re.IGNORECASE,
)

SECTION_RE = re.compile(
    r"^\s*(?:(\d+(?:\.\d+)*|[IVX]+)\s*[.)]?\s+)?([A-Z][A-Za-z0-9 ,\-:/()]{2,80}|[\u4e00-\u9fff0-9、.（）()]{2,36})\s*$"
)


def _extract_pdf_pages_fallback(pdf_path: Path, cli_tools: Dict[str, Optional[str]], py_pkgs: Dict[str, bool]) -> Tuple[str, List[str], List[Dict[str, Any]], bool, Optional[str]]:
    """Return (method, page_texts, caption_boxes, encrypted, error)."""
    # Tier 1: PyMuPDF (full extraction up to 100 pages)
    if py_pkgs.get("pymupdf"):
        try:
            fitz = import_pymupdf()
            doc = fitz.open(str(pdf_path))
            if doc.is_encrypted:
                doc.close()
                return ("pymupdf", [], [], True, "PDF is password-protected/encrypted.")
            pages: List[str] = []
            cap_boxes: List[Dict[str, Any]] = []
            n_pages = min(len(doc), 100)
            for p_idx in range(n_pages):
                page = doc[p_idx]
                txt = page.get_text("text") or ""
                pages.append(txt)
                pw, ph = float(page.rect.width) or 1.0, float(page.rect.height) or 1.0
                for blk in page.get_text("blocks"):
                    btxt = (blk[4] or "").strip()
                    first_line = btxt.splitlines()[0].strip() if btxt else ""
                    m = CAPTION_RE.match(first_line)
                    if m:
                        cap_boxes.append(
                            {
                                "page": p_idx + 1,
                                "label": m.group(1).strip(),
                                "caption": re.sub(r"\s+", " ", btxt)[:320],
                                "bbox_norm": [
                                    round(max(0.0, blk[0] / pw), 4),
                                    round(max(0.0, blk[1] / ph), 4),
                                    round(min(1.0, blk[2] / pw), 4),
                                    round(min(1.0, blk[3] / ph), 4),
                                ],
                            }
                        )
            doc.close()
            return ("pymupdf", pages, cap_boxes, False, None)
        except Exception as exc:
            err_msg = str(exc).lower()
            if "encrypt" in err_msg or "password" in err_msg:
                return ("pymupdf", [], [], True, str(exc))
            # Continue to fallback

    # Tier 2: pypdf
    if py_pkgs.get("pypdf"):
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                return ("pypdf", [], [], True, "PDF is encrypted.")
            pages = [(p.extract_text() or "") for p in reader.pages]
            return ("pypdf", pages, [], False, None)
        except Exception as exc:
            if "encrypt" in str(exc).lower():
                return ("pypdf", [], [], True, str(exc))

    # Tier 3: pdftotext
    if cli_tools.get("pdftotext"):
        try:
            proc = subprocess.run(
                [cli_tools["pdftotext"], str(pdf_path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            if proc.returncode == 0:
                pages = proc.stdout.split("\x0c")
                if pages and not pages[-1].strip():
                    pages = pages[:-1]
                return ("pdftotext", pages, [], False, None)
            if "password" in (proc.stderr or "").lower() or "encrypt" in (proc.stderr or "").lower():
                return ("pdftotext", [], [], True, proc.stderr.strip()[:200])
        except Exception as exc:
            return ("pdftotext", [], [], False, str(exc))

    return ("none", [], [], False, "Unable to parse PDF with pymupdf, pypdf, or pdftotext.")


def inspect_paper_pdf(
    pdf_path: Path,
    out_dir: Path,
    cli_tools: Dict[str, Optional[str]],
    py_pkgs: Dict[str, bool],
    render_pages: bool = False,
    ocr_if_scanned: bool = False,
    dpi: int = 160,
) -> Dict[str, Any]:
    """Inspect a source paper PDF: text index, sections, figure/table catalog, numbers, OCR."""
    info: Dict[str, Any] = {
        "path": str(pdf_path),
        "status": "ok",
        "method": None,
        "encrypted": False,
        "is_likely_scanned": False,
        "ocr_applied": False,
        "page_count": 0,
        "total_chars": 0,
        "contains_cjk": False,
        "indexed_text_path": None,
        "rendered_pages": [],
        "sections": [],
        "figure_table_catalog": [],
        "limitations_snippets": [],
        "numeric_claims": [],
        "error": None,
    }
    method, pages, cap_boxes, encrypted, err = _extract_pdf_pages_fallback(pdf_path, cli_tools, py_pkgs)
    info["method"] = method
    info["encrypted"] = encrypted
    if encrypted:
        info["status"] = "encrypted"
        info["error"] = err or "Encrypted PDF."
        return info
    if err and not pages:
        info["status"] = "corrupted_or_unreadable"
        info["error"] = err
        return info

    info["page_count"] = len(pages)
    total_chars = sum(len(p.strip()) for p in pages)
    info["total_chars"] = total_chars
    avg_chars = total_chars / max(len(pages), 1)
    is_scanned = len(pages) > 0 and avg_chars < 65
    info["is_likely_scanned"] = is_scanned

    # Render pages if requested or needed for OCR
    page_pngs: List[Path] = []
    if (render_pages or (is_scanned and ocr_if_scanned)) and py_pkgs.get("pymupdf"):
        try:
            fitz = import_pymupdf()
            png_dir = out_dir / "pdf_pages" / pdf_path.stem
            png_dir.mkdir(parents=True, exist_ok=True)
            with fitz.open(str(pdf_path)) as doc:
                for p_idx in range(min(len(doc), 40)):
                    out_p = png_dir / f"page_{p_idx + 1:03d}.png"
                    doc[p_idx].get_pixmap(dpi=dpi, alpha=False).save(str(out_p))
                    page_pngs.append(out_p)
            info["rendered_pages"] = [str(p) for p in page_pngs]
        except Exception:
            pass

    if is_scanned and ocr_if_scanned and cli_tools.get("tesseract") and page_pngs:
        ocr_pages: List[str] = []
        for png in page_pngs:
            try:
                proc = subprocess.run(
                    [cli_tools["tesseract"], str(png), "stdout", "-l", "eng+chi_sim"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                    check=False,
                )
                if proc.returncode != 0:
                    proc = subprocess.run(
                        [cli_tools["tesseract"], str(png), "stdout"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=60,
                        check=False,
                    )
                ocr_pages.append(proc.stdout or "")
            except Exception:
                ocr_pages.append("")
        if sum(len(p.strip()) for p in ocr_pages) > total_chars:
            pages = ocr_pages
            info["ocr_applied"] = True
            info["total_chars"] = sum(len(p.strip()) for p in pages)

    # Save indexed text dump
    chunks = []
    for i, ptxt in enumerate(pages, start=1):
        chunks.append(f"===== PAGE {i} =====\n{ptxt.strip()}\n")
    indexed_text = "\n".join(chunks)
    idx_path = out_dir / f"{pdf_path.stem}_indexed_text.txt"
    save_text(idx_path, indexed_text)
    info["indexed_text_path"] = str(idx_path)
    info["contains_cjk"] = contains_cjk(indexed_text)

    # Build figure/table catalog (preferring bbox-aware PyMuPDF captures, plus regex scan)
    catalog_by_key: Dict[str, Dict[str, Any]] = {}
    for cb in cap_boxes:
        cits = extract_citations(cb["label"])
        key = cits[0]["base"] if cits else cb["label"].lower()
        catalog_by_key[key] = {
            "base": key,
            "kind": cits[0]["kind"] if cits else ("table" if "tab" in cb["label"].lower() or "表" in cb["label"] else "figure"),
            "label": cb["label"],
            "page": cb["page"],
            "caption": cb["caption"],
            "caption_bbox_norm": cb["bbox_norm"],
        }

    sections: List[Dict[str, Any]] = []
    limitations: List[Dict[str, Any]] = []
    lim_kws = ("limitation", "limitations", "future work", "caveat", "threat to validity", "局限", "不足", "未来工作")

    for p_idx, ptxt in enumerate(pages, start=1):
        for line in ptxt.splitlines():
            s = line.strip()
            if not s:
                continue
            mc = CAPTION_RE.match(s)
            if mc:
                cits = extract_citations(mc.group(1))
                key = cits[0]["base"] if cits else mc.group(1).lower()
                if key not in catalog_by_key:
                    catalog_by_key[key] = {
                        "base": key,
                        "kind": cits[0]["kind"] if cits else "figure",
                        "label": mc.group(1).strip(),
                        "page": p_idx,
                        "caption": s[:320],
                        "caption_bbox_norm": None,
                    }
            if 4 <= len(s) <= 85 and SECTION_RE.match(s):
                if any(
                    kw in s.lower()
                    for kw in (
                        "abstract",
                        "introduction",
                        "related work",
                        "background",
                        "method",
                        "approach",
                        "experiment",
                        "result",
                        "evaluation",
                        "ablation",
                        "discussion",
                        "limitation",
                        "conclusion",
                        "摘要",
                        "引言",
                        "相关工作",
                        "方法",
                        "实验",
                        "结果",
                        "讨论",
                        "局限",
                        "结论",
                    )
                ):
                    sections.append({"page": p_idx, "heading": s})
            if any(kw in s.lower() for kw in lim_kws):
                limitations.append({"page": p_idx, "snippet": s[:240]})

    info["figure_table_catalog"] = list(catalog_by_key.values())
    info["sections"] = sections[:40]
    info["limitations_snippets"] = limitations[:20]
    info["numeric_claims"] = extract_numeric_claims(indexed_text)[:400]
    return info


def _discover_inputs(
    case_json_path: Optional[Path],
    input_dir: Optional[Path],
    explicit_template: Optional[str],
    explicit_source_deck: Optional[str],
    explicit_pdfs: Sequence[str],
) -> Dict[str, Any]:
    """Resolve template, source deck, PDFs, and text materials cleanly."""
    case_data: Dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = load_json(case_json_path)
        except Exception:
            case_data = {}

    base_dir: Optional[Path] = input_dir or (case_json_path.parent if case_json_path else None)

    def _resolve_candidate(raw: Any) -> Optional[Path]:
        if not raw or not isinstance(raw, str):
            return None
        p = Path(raw)
        if p.exists():
            return p
        if base_dir is not None:
            p2 = base_dir / raw
            if p2.exists():
                return p2
        return None

    template_path = Path(explicit_template) if explicit_template else None
    source_deck_path = Path(explicit_source_deck) if explicit_source_deck else None
    pdf_paths: List[Path] = [Path(p) for p in explicit_pdfs]
    text_material_paths: List[Path] = []
    image_asset_paths: List[Path] = []

    # Check case.json explicit fields
    def _scan_dict(obj: Any) -> None:
        nonlocal template_path, source_deck_path
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = k.lower()
                if isinstance(v, str):
                    p = _resolve_candidate(v)
                    if p and p.is_file():
                        suf = p.suffix.lower()
                        if suf in (".pptx", ".potx"):
                            if any(w in kl for w in ("template", "tpl", "target", "master")):
                                template_path = template_path or p
                            elif any(w in kl for w in ("source", "start", "draft", "deck", "input", "old", "orig")):
                                source_deck_path = source_deck_path or p
                        elif suf == ".pdf":
                            if p not in pdf_paths:
                                pdf_paths.append(p)
                elif isinstance(v, (dict, list)):
                    _scan_dict(v)
        elif isinstance(obj, list):
            for item in obj:
                _scan_dict(item)

    _scan_dict(case_data)

    tabular_paths: List[Path] = []
    # Scan input_dir ONLY when explicitly provided via --input-dir or --case-json
    if base_dir is not None and base_dir.exists() and base_dir.is_dir():
        all_pptx: List[Path] = []
        for p in sorted(base_dir.rglob("*")):
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in (".pptx", ".potx", ".ppsx"):
                all_pptx.append(p)
            elif suf == ".pdf" and p not in pdf_paths:
                pdf_paths.append(p)
            elif suf in (".csv", ".tsv", ".xlsx"):
                tabular_paths.append(p)
                if suf in (".csv", ".tsv"):
                    text_material_paths.append(p)
            elif suf == ".json" and p.name.lower() not in ("case.json", "config.json", "challenge.json"):
                tabular_paths.append(p)
            elif suf in (".md", ".txt") and p.name.lower() not in ("task.md",):
                text_material_paths.append(p)
            elif suf in (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"):
                image_asset_paths.append(p)

        # Disambiguate pptx files into template vs source_deck
        remaining = [p for p in all_pptx if p != template_path and p != source_deck_path]
        for p in list(remaining):
            nl = p.name.lower()
            if template_path is None and (p.suffix.lower() == ".potx" or any(w in nl for w in ("template", "tpl", "master", "theme", "target", "模板"))):
                template_path = p
                remaining.remove(p)
            elif source_deck_path is None and any(w in nl for w in ("source", "start", "draft", "old", "orig", "input", "deck", "slides", "原稿", "初稿")):
                source_deck_path = p
                remaining.remove(p)

        # If still unresolved, inspect slide count (fewer slides -> likely template, more -> likely source deck)
        if remaining and (template_path is None or source_deck_path is None):
            try:
                scored = []
                for p in remaining:
                    try:
                        n_sl = len(load_presentation_safe(p).slides)
                    except Exception:
                        n_sl = 999
                    scored.append((n_sl, p))
                scored.sort(key=lambda x: x[0])
                for _, p in scored:
                    if template_path is None:
                        template_path = p
                    elif source_deck_path is None:
                        source_deck_path = p
            except Exception:
                for p in remaining:
                    if template_path is None:
                        template_path = p
                    elif source_deck_path is None:
                        source_deck_path = p

    return {
        "case_data": case_data,
        "template_path": template_path,
        "source_deck_path": source_deck_path,
        "pdf_paths": pdf_paths,
        "text_material_paths": text_material_paths,
        "tabular_paths": tabular_paths,
        "image_asset_paths": image_asset_paths,
    }


def _summarize_numeric_columns(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> Dict[str, Dict[str, float]]:
    stats: Dict[str, Dict[str, float]] = {}
    for c_idx, col_name in enumerate(headers):
        vals: List[float] = []
        for r in rows:
            if c_idx >= len(r):
                continue
            raw = str(r[c_idx]).strip().replace(",", "").rstrip("%")
            if not raw:
                continue
            try:
                vals.append(float(raw))
            except ValueError:
                continue
        if vals:
            stats[str(col_name)] = {
                "count": len(vals),
                "min": round(min(vals), 4),
                "mean": round(sum(vals) / len(vals), 4),
                "max": round(max(vals), 4),
            }
    return stats


def inspect_tabular_files(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    """Summarize CSV/TSV/JSON/XLSX tabular research files (zero NumPy)."""
    summaries: List[Dict[str, Any]] = []
    for p in paths:
        if not p.exists():
            continue
        suf = p.suffix.lower()
        try:
            if suf in (".csv", ".tsv"):
                delim = "\t" if suf == ".tsv" else ","
                with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
                    all_rows = list(csv.reader(f, delimiter=delim))
                if not all_rows:
                    summaries.append({"path": str(p), "format": suf.lstrip("."), "rows": 0, "columns": []})
                    continue
                headers = [h.strip() for h in all_rows[0]]
                data_rows = all_rows[1:]
                summaries.append(
                    {
                        "path": str(p),
                        "format": suf.lstrip("."),
                        "rows": len(data_rows),
                        "columns": headers,
                        "numeric_stats": _summarize_numeric_columns(headers, data_rows),
                    }
                )
            elif suf == ".json":
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                    headers = list(obj[0].keys())
                    data_rows = [[row.get(h, "") for h in headers] for row in obj if isinstance(row, dict)]
                    summaries.append(
                        {
                            "path": str(p),
                            "format": "json_records",
                            "rows": len(data_rows),
                            "columns": headers,
                            "numeric_stats": _summarize_numeric_columns(headers, data_rows),
                        }
                    )
                elif isinstance(obj, dict):
                    summaries.append({"path": str(p), "format": "json_object", "top_keys": list(obj.keys())[:30]})
            elif suf == ".xlsx":
                try:
                    import openpyxl  # type: ignore

                    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
                    sheets_info = []
                    for sname in wb.sheetnames[:10]:
                        ws = wb[sname]
                        rows_list = [list(r) for r in ws.iter_rows(values_only=True, max_row=500)]
                        if rows_list:
                            hdrs = [str(x or "").strip() for x in rows_list[0]]
                            drows = rows_list[1:]
                            sheets_info.append(
                                {
                                    "sheet": sname,
                                    "rows": len(drows),
                                    "columns": hdrs,
                                    "numeric_stats": _summarize_numeric_columns(hdrs, drows),
                                }
                            )
                    wb.close()
                    summaries.append({"path": str(p), "format": "xlsx", "sheets": sheets_info})
                except Exception as exc:
                    summaries.append({"path": str(p), "format": "xlsx", "note": f"openpyxl unavailable or unreadable: {exc}"})
        except Exception as exc:
            summaries.append({"path": str(p), "format": suf.lstrip("."), "error": str(exc)})
    return summaries


def build_pptx_inventory(
    template_path: Optional[Path],
    template_info: Optional[Dict[str, Any]],
    source_deck_path: Optional[Path],
) -> Dict[str, Any]:
    """Emit complete OOXML inventory of target template masters/layouts & source deck shapes."""
    inv: Dict[str, Any] = {
        "template_masters": [],
        "template_layouts": [],
        "template_c14n_hashes": {},
        "source_slides": [],
    }
    if template_path and template_path.exists() and template_info and template_info.get("status") == "ok":
        inv["template_c14n_hashes"] = compute_pptx_master_theme_c14n(template_path)
        try:
            tprs = load_presentation_safe(template_path)
            for m_idx, master in enumerate(tprs.slide_masters):
                th = extract_theme_from_master(master)
                inv["template_masters"].append(
                    {
                        "master_index": m_idx,
                        "name": getattr(master, "name", f"SlideMaster_{m_idx}") or f"SlideMaster_{m_idx}",
                        "layout_count": len(master.slide_layouts),
                        "theme_name": th.get("name"),
                        "clrScheme": th.get("colors", {}),
                        "fontScheme": th.get("fonts", {}),
                    }
                )
        except Exception:
            pass
        for lay in template_info.get("layouts", []):
            inv["template_layouts"].append(
                {
                    "index": lay["index"],
                    "name": lay["name"],
                    "role": lay["role"],
                    "placeholders": lay["placeholders"],
                    "branding_exclusion_zones": lay["obstacle_rects"],
                    "title_box_in": lay["title_box_in"],
                    "safe_content_box_in": lay["safe_content_box_in"],
                }
            )

    if source_deck_path and source_deck_path.exists():
        try:
            sprs = load_presentation_safe(source_deck_path)
            for s_idx, slide in enumerate(sprs.slides, start=1):
                master = getattr(slide.slide_layout, "slide_master", None)
                shapes_inv: List[Dict[str, Any]] = []
                for sh in slide.shapes:
                    box = resolve_shape_box_in(sh, master)
                    entry: Dict[str, Any] = {
                        "shape_id": int(getattr(sh, "shape_id", -1)),
                        "name": sh.name or "",
                        "shape_type": str(getattr(sh, "shape_type", "")),
                        "is_placeholder": bool(getattr(sh, "is_placeholder", False)),
                        "box_in": [round(v, 3) for v in box] if box else None,
                    }
                    if getattr(sh, "has_table", False):
                        tbl = sh.table
                        hdrs = [c.text.strip()[:40] for c in tbl.rows[0].cells] if len(tbl.rows) > 0 else []
                        entry["table"] = {"rows": len(tbl.rows), "cols": len(tbl.columns), "header_preview": hdrs}
                    elif getattr(sh, "has_chart", False):
                        ch = sh.chart
                        ct_title = ""
                        try:
                            if ch.has_title and ch.chart_title.has_text_frame:
                                ct_title = ch.chart_title.text_frame.text.strip()[:80]
                        except Exception:
                            pass
                        s_names = []
                        try:
                            if ch.plots:
                                s_names = [str(s.name or "") for s in ch.plots[0].series]
                        except Exception:
                            pass
                        entry["chart"] = {"type": str(getattr(ch, "chart_type", "")), "title": ct_title, "series": s_names}
                    elif getattr(sh, "has_text_frame", False):
                        txt = re.sub(r"\s+", " ", sh.text_frame.text.strip())
                        entry["text_preview"] = txt[:140]
                    shapes_inv.append(entry)
                notes_prev = ""
                try:
                    if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                        notes_prev = re.sub(r"\s+", " ", slide.notes_slide.notes_text_frame.text.strip())[:180]
                except Exception:
                    pass
                inv["source_slides"].append(
                    {
                        "slide_number": s_idx,
                        "layout_name": getattr(slide.slide_layout, "name", "unknown"),
                        "shape_count": len(shapes_inv),
                        "shapes": shapes_inv,
                        "notes_preview": notes_prev,
                    }
                )
        except Exception:
            pass
    return inv


def build_skeleton_plan(report: Dict[str, Any]) -> Dict[str, Any]:
    """Generate a ready-to-run draft_adaptation_plan.json from inspection_report."""
    mode = report.get("recommended_mode", "build")
    tpl = report.get("template") or {}
    src = report.get("source_deck") or {}
    papers = [p for p in report.get("papers", []) if p.get("status") == "ok"]
    first_pdf = papers[0]["path"] if papers else None
    case_id = report.get("case_id") or "academic_presentation"

    footer_default = f"{case_id} | Academic Presentation"
    if src.get("slides") and src["slides"][0].get("title"):
        t0 = str(src["slides"][0]["title"]).strip()
        if t0:
            footer_default = t0[:60]

    plan: Dict[str, Any] = {
        "schema_version": "1.0",
        "mode": mode,
        "source_deck": src.get("path") if src.get("status") == "ok" else None,
        "source_pdf": first_pdf,
        "global_options": {
            "footer_text": footer_default,
            "show_slide_number": True,
            "preserve_semantic_colors": True,
        },
    }

    if mode == "migrate" and src.get("status") == "ok":
        overrides: List[Dict[str, Any]] = []
        for sl in src.get("slides", []):
            snum = int(sl["slide_number"])
            if snum == 1:
                continue
            ov: Dict[str, Any] = {
                "source_slide_number": snum,
                "evidence": [
                    {
                        "label": f"Source Slide {snum}",
                        "section": f"Original Slide {snum} ({sl.get('source_layout', 'unknown')})",
                        "page": snum,
                        "attribution": "source_deck",
                    }
                ],
            }
            # Preserve recommended archetype mapping when slide had layout gaps
            if sl.get("overflow_shapes", 0) > 0 and sl.get("inferred_archetype") == "bullets":
                ov["archetype"] = "two_column"
            overrides.append(ov)
        plan["slide_overrides"] = overrides
    else:
        # Build-mode scaffold derived from paper sections & figure catalog (zero literal TODO markers!)
        slides_skel: List[Dict[str, Any]] = [
            {
                "archetype": "title",
                "title": "[Replace with concise paper title]",
                "subtitle": "[Authors | Venue / Affiliation]",
                "speaker_notes": {
                    "opening_transition": "[1-sentence talk framing and core takeaway]",
                },
            },
            {
                "archetype": "bullets",
                "title": "[Research problem and concrete gap]",
                "bullets": [
                    {"lead": "Problem", "text": "[Verified problem statement from Section 1]"},
                    {"lead": "Gap", "text": "[Concrete bottleneck and baseline numbers from paper]"},
                ],
                "speaker_notes": {
                    "opening_transition": "[Transition from cover to core motivation]",
                    "talking_points": ["[Spoken intuition without copying slide bullets verbatim]"],
                    "conditions_and_qa": "[Source section/page and scope conditions]",
                },
                "evidence": [{"label": "Section 1", "section": "Introduction", "page": 1, "attribution": "this_paper"}],
            },
        ]
        if papers:
            p0 = papers[0]
            for cat in p0.get("figure_table_catalog", [])[:4]:
                lbl = cat.get("label", "Fig. 1")
                pg = int(cat.get("page", 1))
                kind = cat.get("kind", "figure")
                aid = re.sub(r"[^a-zA-Z0-9]+", "_", lbl.strip().lower()).strip("_")
                if kind == "table":
                    slides_skel.append(
                        {
                            "archetype": "table",
                            "title": f"[Key quantitative findings in {lbl}]",
                            "table": {"headers": ["Method", "Metric 1", "Metric 2"], "rows": [["Baseline", "-", "-"], ["Ours", "-", "-"]], "highlight_rows": [1]},
                            "speaker_notes": {"opening_transition": f"[Introduce {lbl}]", "talking_points": ["[Highlight verified gain and experimental conditions]"]},
                            "evidence": [{"label": lbl, "section": "Experiments", "page": pg, "attribution": "this_paper"}],
                        }
                    )
                else:
                    slides_skel.append(
                        {
                            "archetype": "figure_right",
                            "title": f"[Main takeaway from {lbl}]",
                            "bullets": [
                                {"lead": "Observation", "text": f"[Verified result shown in {lbl}]"},
                                {"lead": "Condition", "text": "[Exact dataset, sample size, and units]"},
                            ],
                            "figure": {"asset_id": aid, "caption": cat.get("caption", lbl)[:140]},
                            "speaker_notes": {"opening_transition": f"[Walk through {lbl}]", "talking_points": ["[Explain axes and primary trend]"]},
                            "evidence": [{"label": lbl, "section": "Results", "page": pg, "attribution": "this_paper"}],
                        }
                    )
        slides_skel.append(
            {
                "archetype": "takeaways_limitations",
                "title": "[Verified contributions and explicit limitations]",
                "columns": [
                    {"heading": "Verified Contributions", "bullets": ["[Verified takeaway with exact numbers and units]"]},
                    {"heading": "Limitations & Scope", "bullets": ["[Explicit scope limits from source paper]"]},
                ],
                "speaker_notes": {
                    "opening_transition": "[Summarize takeaway and honest scope boundaries]",
                    "talking_points": ["[Prepare Q&A defense for key limitations]"],
                },
                "evidence": [{"label": "Limitations", "section": "Discussion / Conclusion", "page": (papers[0].get("page_count", 1) if papers else 1), "attribution": "this_paper"}],
            }
        )
        plan["slides"] = slides_skel

    return plan


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect target .pptx template, optional source .pptx deck, and source paper PDF/materials."
    )
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json.")
    parser.add_argument("--input-dir", type=str, default=None, help="Directory containing input files (e.g. /input).")
    parser.add_argument("--template", type=str, default=None, help="Explicit path to target .pptx template.")
    parser.add_argument("--source-deck", type=str, default=None, help="Explicit path to source/starting .pptx deck.")
    parser.add_argument("--pdf", action="append", default=[], help="Explicit path to source paper PDF (repeatable).")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for inspection_report.json and artifacts.")
    parser.add_argument("--emit-skeleton", type=str, default=None, help="Optional path (or 'auto' -> <out-dir>/draft_adaptation_plan.json) to emit a ready-to-edit draft adaptation plan.")
    parser.add_argument("--render-pages", action="store_true", help="Render PDF pages to PNGs for visual bbox inspection.")
    parser.add_argument("--ocr-if-scanned", action="store_true", help="Run tesseract OCR if a PDF appears scanned/image-only.")
    parser.add_argument("--dpi", type=int, default=160, help="PDF page render DPI (default: 160).")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cli_tools = detect_cli_tools()
    py_pkgs = detect_python_packages()
    installed_fonts = discover_system_fonts()

    discovered = _discover_inputs(
        case_json_path=Path(args.case_json) if args.case_json else None,
        input_dir=Path(args.input_dir) if args.input_dir else None,
        explicit_template=args.template,
        explicit_source_deck=args.source_deck,
        explicit_pdfs=args.pdf,
    )

    template_info: Optional[Dict[str, Any]] = None
    if discovered["template_path"] and discovered["template_path"].exists():
        template_info = analyze_template_pptx(discovered["template_path"], installed_fonts)

    source_deck_info: Optional[Dict[str, Any]] = None
    if discovered["source_deck_path"] and discovered["source_deck_path"].exists():
        source_deck_info = analyze_source_deck(discovered["source_deck_path"], template_info, installed_fonts)

    papers_info: List[Dict[str, Any]] = []
    for pdf_p in discovered["pdf_paths"]:
        if pdf_p.exists():
            papers_info.append(
                inspect_paper_pdf(
                    pdf_path=pdf_p,
                    out_dir=out_dir,
                    cli_tools=cli_tools,
                    py_pkgs=py_pkgs,
                    render_pages=args.render_pages,
                    ocr_if_scanned=args.ocr_if_scanned,
                    dpi=args.dpi,
                )
            )

    text_materials: List[Dict[str, Any]] = []
    for mp in discovered["text_material_paths"]:
        try:
            raw = mp.read_text(encoding="utf-8", errors="replace")
            text_materials.append(
                {
                    "path": str(mp),
                    "chars": len(raw),
                    "contains_cjk": contains_cjk(raw),
                    "citations": [c["raw"] for c in extract_citations(raw)[:40]],
                    "numeric_claims": [n["raw"] for n in extract_numeric_claims(raw)[:60]],
                    "preview": raw[:500],
                }
            )
        except Exception as exc:
            text_materials.append({"path": str(mp), "error": str(exc)})

    tabular_summary = inspect_tabular_files(discovered.get("tabular_paths", []))
    pptx_inventory = build_pptx_inventory(discovered["template_path"], template_info, discovered["source_deck_path"])

    recommended_mode = "migrate" if source_deck_info is not None else "build"

    report = {
        "schema_version": "2.0",
        "recommended_mode": recommended_mode,
        "case_id": discovered["case_data"].get("case_id") or discovered["case_data"].get("id"),
        "environment": {
            "cli_tools": cli_tools,
            "python_packages": py_pkgs,
            "system_fonts_available": installed_fonts.get("available", False),
            "system_font_count": installed_fonts.get("total_families", 0),
            "cjk_fonts_installed": installed_fonts.get("cjk_families", [])[:15],
        },
        "template": template_info,
        "source_deck": source_deck_info,
        "pptx_inventory": pptx_inventory,
        "papers": papers_info,
        "text_materials": text_materials,
        "tabular_data_summary": tabular_summary,
        "standalone_images": [str(p) for p in discovered["image_asset_paths"]],
    }

    out_path = out_dir / "inspection_report.json"
    save_json(out_path, report)

    skel_path_str = None
    if args.emit_skeleton:
        skel_path = (out_dir / "draft_adaptation_plan.json") if args.emit_skeleton.lower() == "auto" else Path(args.emit_skeleton)
        skel = build_skeleton_plan(report)
        save_json(skel_path, skel)
        skel_path_str = str(skel_path)

    t_desc = (
        f"{template_info['aspect_label']} ({template_info['layout_count']} layouts, "
        f"{len(template_info['master_branding_zones'])} master zones)"
        if template_info and template_info.get("status") == "ok"
        else str(template_info.get("status") if template_info else "none")
    )
    s_desc = (
        f"{source_deck_info['slide_count']} slides ({source_deck_info['aspect_label']}, "
        f"{len(source_deck_info['adaptation_gaps'])} gaps)"
        if source_deck_info and source_deck_info.get("status") == "ok"
        else str(source_deck_info.get("status") if source_deck_info else "none")
    )
    extra_msg = f" | skeleton={skel_path_str}" if skel_path_str else ""
    print(
        f"[inspect] mode={recommended_mode} | template={t_desc} | source_deck={s_desc} | "
        f"papers={len(papers_info)} | report={out_path}{extra_msg}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
