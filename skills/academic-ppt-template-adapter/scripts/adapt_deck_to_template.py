#!/usr/bin/env python3
"""Template Migration & Format Adaptation Engine for Academic Presentations.

Supports two unified workflows onto a real institutional/conference .pptx template:
  1. `migrate` mode: Migrates an existing source .pptx deck onto target template.pptx
     with TRUE slide-master / layout / placeholder inheritance, aspect-ratio reflow
     (e.g., 4:3 <-> 16:9), branding/logo/header/footer exclusion-zone avoidance,
     theme color & WCAG contrast normalization, CJK + Latin paired font slots
     (a:latin + a:ea) via fc-list resolution, 100% preservation of factual text,
     numeric precision, tables, aspect-ratio-locked images, native charts, and
     speaker notes, whole-deck batch consistency, leftover placeholder cleanup,
     and optional slide-level overrides/enrichments from adaptation_plan.json.
  2. `build` mode: Builds a fresh template-native academic deck directly from
     adaptation_plan.json (and optional extracted PDF assets_manifest.json) obeying
     the exact same master inheritance, exclusion-zone, typographic-ladder, contrast,
     aspect-lock, and batch-consistency guarantees.

Outputs:
  - Editable .pptx presentation
  - migration_map.json (slide-by-slide mapping & transforms)
  - evidence_map.json + evidence_map.md (page-level source/paper provenance)
  - speaker_notes.md (standalone structured presenter script)
  - adaptation_manifest.json (font_audit, theme applied, change_records, warnings)
"""

from __future__ import annotations

import argparse
import io
import math
import re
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
    contains_cjk,
    contrast_ratio,
    count_words_mixed,
    discover_system_fonts,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    fit_font_size_to_box,
    fit_rect_preserve_aspect,
    is_dark_color,
    is_placeholder_junk,
    is_semantic_highlight_color,
    load_json,
    load_presentation_safe,
    parse_hex_color,
    rect_intersection_area,
    resolve_font,
    resolve_shape_box_in,
    rgb_to_hex,
    save_json,
    save_text,
    set_run_fonts,
)
from inspect_sources_and_template import analyze_template_pptx


# ---------------------------------------------------------------------------
# Color Palette & Font Policy Derived from Target Template
# ---------------------------------------------------------------------------


def _build_theme_policy(
    template_info: Dict[str, Any],
    installed_fonts: Dict[str, Any],
    deck_has_cjk: bool,
    global_opts: Dict[str, Any],
) -> Dict[str, Any]:
    """Derive concrete accessible palette and Latin/CJK font hierarchy from target template."""
    t_colors = template_info.get("theme", {}).get("colors", {})
    t_fonts = template_info.get("theme", {}).get("fonts", {})

    canvas_hex = template_info.get("canvas_bg_hex") or t_colors.get("lt1", "#FFFFFF")
    canvas_rgb = parse_hex_color(canvas_hex, (255, 255, 255))
    canvas_dark = is_dark_color(canvas_rgb)

    header_hex = template_info.get("header_bg_hex") or canvas_hex
    header_rgb = parse_hex_color(header_hex, canvas_rgb)

    primary_hex = t_colors.get("dk2") or t_colors.get("accent1") or "#1E3A5F"
    accent1_hex = t_colors.get("accent1") or "#1D4ED8"
    accent2_hex = t_colors.get("accent2") or "#0F766E"
    accent3_hex = t_colors.get("accent3") or "#B45309"

    primary_rgb = parse_hex_color(primary_hex, (30, 58, 95))
    accent1_rgb = parse_hex_color(accent1_hex, (29, 78, 216))
    accent2_rgb = parse_hex_color(accent2_hex, (15, 118, 110))
    accent3_rgb = parse_hex_color(accent3_hex, (180, 83, 9))

    dk1_rgb = parse_hex_color(t_colors.get("dk1"), (24, 34, 48))
    lt1_rgb = parse_hex_color(t_colors.get("lt1"), (250, 252, 255))

    # Guarantee WCAG >= 4.5:1 for body text and >= 3.5:1 for titles
    body_rgb = choose_accessible_text_color(canvas_rgb, preferred_dark=dk1_rgb, preferred_light=lt1_rgb, min_ratio=4.5)
    muted_rgb = blend_rgb(body_rgb, canvas_rgb, 0.68)
    if contrast_ratio(muted_rgb, canvas_rgb) < 4.2:
        muted_rgb = body_rgb

    # Title color on header backdrop (if header_bg is dark banner, pick crisp white/light!)
    if contrast_ratio(primary_rgb, header_rgb) >= 4.2 and not is_dark_color(header_rgb):
        title_rgb = primary_rgb
    else:
        title_rgb = choose_accessible_text_color(header_rgb, preferred_dark=primary_rgb, preferred_light=(255, 255, 255), min_ratio=4.2)

    # Accent ink safe on canvas
    accent_ink_rgb = accent1_rgb if contrast_ratio(accent1_rgb, canvas_rgb) >= 3.6 else title_rgb

    # Card/panel fill and table zebra shading
    card_bg_rgb = blend_rgb(primary_rgb if not canvas_dark else lt1_rgb, canvas_rgb, 0.08 if not canvas_dark else 0.12)
    card_border_rgb = blend_rgb(primary_rgb if not canvas_dark else lt1_rgb, canvas_rgb, 0.28)
    tbl_header_bg_rgb = primary_rgb if contrast_ratio(primary_rgb, canvas_rgb) >= 2.2 else accent1_rgb
    tbl_header_fg_rgb = choose_accessible_text_color(tbl_header_bg_rgb, preferred_dark=(18, 24, 36), preferred_light=(255, 255, 255), min_ratio=4.5)
    tbl_zebra_rgb = blend_rgb(primary_rgb if not canvas_dark else lt1_rgb, canvas_rgb, 0.07 if not canvas_dark else 0.10)
    tbl_hi_rgb = blend_rgb(accent2_rgb, canvas_rgb, 0.16 if not canvas_dark else 0.26)

    # Resolve Latin + East Asian fonts via fc-list
    req_major_lat = global_opts.get("font_override_latin") or t_fonts.get("major_latin") or "Calibri"
    req_minor_lat = global_opts.get("font_override_latin") or t_fonts.get("minor_latin") or req_major_lat
    req_major_ea = global_opts.get("font_override_ea") or t_fonts.get("major_ea") or ("Microsoft YaHei" if deck_has_cjk else None)
    req_minor_ea = global_opts.get("font_override_ea") or t_fonts.get("minor_ea") or req_major_ea

    res_major_lat = resolve_font(req_major_lat, installed_fonts, need_cjk=False)
    res_minor_lat = resolve_font(req_minor_lat, installed_fonts, need_cjk=False)
    res_major_ea = resolve_font(req_major_ea, installed_fonts, need_cjk=True) if (deck_has_cjk or req_major_ea) else {"requested": None, "resolved": None, "substituted": False, "reason": "cjk_not_needed"}
    res_minor_ea = resolve_font(req_minor_ea, installed_fonts, need_cjk=True) if (deck_has_cjk or req_minor_ea) else {"requested": None, "resolved": None, "substituted": False, "reason": "cjk_not_needed"}

    # Typographic ladder scaled gently to slide height (standard 7.5 in)
    h_in = float(template_info.get("height_in") or 7.5)
    h_scale = max(0.85, min(1.12, h_in / 7.5))

    return {
        "colors": {
            "canvas": canvas_rgb,
            "header_bg": header_rgb,
            "title": title_rgb,
            "body": body_rgb,
            "muted": muted_rgb,
            "primary": primary_rgb,
            "accent1": accent1_rgb,
            "accent2": accent2_rgb,
            "accent3": accent3_rgb,
            "accent_ink": accent_ink_rgb,
            "card_bg": card_bg_rgb,
            "card_border": card_border_rgb,
            "table_header_bg": tbl_header_bg_rgb,
            "table_header_fg": tbl_header_fg_rgb,
            "table_zebra": tbl_zebra_rgb,
            "table_highlight": tbl_hi_rgb,
            "semantic_alert_red": (190, 24, 48) if not canvas_dark else (252, 165, 165),
            "semantic_positive_green": (15, 118, 72) if not canvas_dark else (134, 239, 172),
            "semantic_caution_amber": (180, 83, 9) if not canvas_dark else (253, 224, 71),
        },
        "colors_hex": {
            "canvas": rgb_to_hex(canvas_rgb),
            "header_bg": rgb_to_hex(header_rgb),
            "title": rgb_to_hex(title_rgb),
            "body": rgb_to_hex(body_rgb),
            "primary": rgb_to_hex(primary_rgb),
            "accent1": rgb_to_hex(accent1_rgb),
            "accent2": rgb_to_hex(accent2_rgb),
        },
        "fonts": {
            "title_latin": res_major_lat["resolved"],
            "body_latin": res_minor_lat["resolved"],
            "title_ea": res_major_ea["resolved"],
            "body_ea": res_minor_ea["resolved"],
        },
        "font_audit": [
            {"slot": "major_latin", **res_major_lat},
            {"slot": "minor_latin", **res_minor_lat},
            {"slot": "major_ea", **res_major_ea},
            {"slot": "minor_ea", **res_minor_ea},
        ],
        "sizes_pt": {
            "cover_title": round(float(global_opts.get("cover_title_pt", 34.0 * h_scale)), 1),
            "cover_subtitle": round(float(global_opts.get("cover_subtitle_pt", 18.0 * h_scale)), 1),
            "title": round(float(global_opts.get("title_font_pt", 24.0 * h_scale)), 1),
            "title_min": 17.0,
            "section_title": round(float(global_opts.get("section_title_pt", 30.0 * h_scale)), 1),
            "heading": round(float(global_opts.get("heading_font_pt", 17.0 * h_scale)), 1),
            "body": round(float(global_opts.get("body_font_pt", 15.5 * h_scale)), 1),
            "body_min": 12.5,
            "caption": 11.5,
            "table_header": round(float(global_opts.get("table_font_pt", 12.0)), 1),
            "table_body": round(float(global_opts.get("table_font_pt", 11.5)), 1),
            "table_min": 9.5,
            "footer": 10.0,
        },
    }


# ---------------------------------------------------------------------------
# Source Deck Intermediate Representation (IR) Extraction
# ---------------------------------------------------------------------------


def _crop_image_blob_if_needed(
    blob: bytes,
    crop_l: float,
    crop_r: float,
    crop_t: float,
    crop_b: float,
) -> Tuple[bytes, int, int, bool]:
    """Apply OOXML fractional crop cleanly via Pillow so rendered aspect is exact 1:1."""
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(blob)) as im:
            w, h = im.size
            has_crop = any(abs(v) > 0.005 for v in (crop_l, crop_r, crop_t, crop_b))
            if not has_crop:
                return (blob, w, h, False)
            x0 = max(0, min(w - 2, int(round(w * max(0.0, crop_l)))))
            y0 = max(0, min(h - 2, int(round(h * max(0.0, crop_t)))))
            x1 = max(x0 + 2, min(w, int(round(w * (1.0 - max(0.0, crop_r))))))
            y1 = max(y0 + 2, min(h, int(round(h * (1.0 - max(0.0, crop_b))))))
            cropped = im.crop((x0, y0, x1, y1))
            buf = io.BytesIO()
            cropped.save(buf, format="PNG")
            return (buf.getvalue(), cropped.size[0], cropped.size[1], True)
    except Exception:
        # Pure PNG header fallback
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            return (blob, int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"), False)
        return (blob, 800, 600, False)


def _extract_runs_ir(paragraph: Any) -> List[Dict[str, Any]]:
    runs_ir: List[Dict[str, Any]] = []
    for r in paragraph.runs:
        txt = r.text
        if not txt:
            continue
        sem_color: Optional[str] = None
        try:
            if r.font.color and r.font.color.rgb is not None:
                hx = f"#{str(r.font.color.rgb).upper()}"
                sem_color = is_semantic_highlight_color(parse_hex_color(hx))
        except Exception:
            pass
        runs_ir.append(
            {
                "text": txt,
                "bold": bool(r.font.bold) if r.font.bold is not None else False,
                "italic": bool(r.font.italic) if r.font.italic is not None else False,
                "underline": bool(r.font.underline) if r.font.underline is not None else False,
                "semantic_color": sem_color,
            }
        )
    if not runs_ir and paragraph.text:
        runs_ir.append({"text": paragraph.text, "bold": False, "italic": False, "underline": False, "semantic_color": None})
    return runs_ir


def _extract_chart_ir(shape: Any) -> Dict[str, Any]:
    """Extract editable categories/series from a native PPTX chart."""
    chart = shape.chart
    chart_title = ""
    try:
        if chart.has_title and chart.chart_title.has_text_frame:
            chart_title = chart.chart_title.text_frame.text.strip()
    except Exception:
        pass
    chart_type_name = str(getattr(chart, "chart_type", "UNKNOWN"))
    categories: List[str] = []
    series_list: List[Dict[str, Any]] = []
    try:
        plots = list(chart.plots)
        if plots:
            p0 = plots[0]
            try:
                categories = [str(c) for c in p0.categories]
            except Exception:
                categories = []
            for s in p0.series:
                vals = []
                for v in s.values:
                    try:
                        vals.append(float(v) if v is not None else 0.0)
                    except Exception:
                        vals.append(0.0)
                series_list.append({"name": str(s.name or ""), "values": vals})
    except Exception:
        pass
    return {
        "title": chart_title,
        "chart_type": chart_type_name,
        "categories": categories,
        "series": series_list,
    }


def _iter_leaf_with_boxes(shapes: Any, slide_master: Any) -> List[Tuple[Any, Optional[Tuple[float, float, float, float]]]]:
    """Recursively unpack GROUP shapes into leaf shapes with slide-relative inch boxes."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    out: List[Tuple[Any, Optional[Tuple[float, float, float, float]]]] = []
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            try:
                for child in sh.shapes:
                    out.extend(_iter_leaf_with_boxes([child], slide_master))
            except Exception:
                out.append((sh, resolve_shape_box_in(sh, slide_master)))
        else:
            out.append((sh, resolve_shape_box_in(sh, slide_master)))
    return out


def extract_source_deck_ir(source_deck_path: Path) -> Dict[str, Any]:
    """Parse every slide of source_deck.pptx/.potx into a lossless structured IR."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    prs = load_presentation_safe(source_deck_path)
    sw = float(prs.slide_width) / EMU_PER_IN
    sh_in = float(prs.slide_height) / EMU_PER_IN

    slides_ir: List[Dict[str, Any]] = []
    any_cjk = False

    for s_idx, slide in enumerate(prs.slides, start=1):
        master = getattr(slide.slide_layout, "slide_master", None)
        leaves = _iter_leaf_with_boxes(slide.shapes, master)

        title_text = ""
        title_shape_id: Optional[int] = None
        subtitle_text = ""
        subtitle_shape_id: Optional[int] = None

        # 1. Identify explicit TITLE and SUBTITLE placeholders first
        for shape, box in leaves:
            if getattr(shape, "is_placeholder", False) and getattr(shape, "has_text_frame", False):
                try:
                    ptype = shape.placeholder_format.type.name
                except Exception:
                    ptype = ""
                txt = shape.text_frame.text.strip()
                if not txt or is_placeholder_junk(txt):
                    continue
                if ptype in ("TITLE", "CENTER_TITLE") and not title_text:
                    title_text = re.sub(r"\s+", " ", txt)
                    title_shape_id = shape.shape_id
                elif ptype == "SUBTITLE" and not subtitle_text:
                    subtitle_text = txt
                    subtitle_shape_id = shape.shape_id

        # Fallback: pick top-most short text box as title if none found
        if not title_text:
            candidates = []
            for shape, box in leaves:
                if getattr(shape, "has_text_frame", False) and not getattr(shape, "has_table", False):
                    if getattr(shape, "is_placeholder", False):
                        try:
                            if shape.placeholder_format.type.name in ("FOOTER", "DATE", "SLIDE_NUMBER"):
                                continue
                        except Exception:
                            pass
                    txt = shape.text_frame.text.strip()
                    if not txt or is_placeholder_junk(txt) or len(txt) > 160:
                        continue
                    top_v = box[1] if box else 99.0
                    max_pt = 0.0
                    for p in shape.text_frame.paragraphs:
                        for r in p.runs:
                            if r.font.size:
                                max_pt = max(max_pt, r.font.size.pt)
                    if top_v < sh_in * 0.35 or max_pt >= 20.0:
                        candidates.append((top_v, -max_pt, shape, txt))
            if candidates:
                candidates.sort(key=lambda x: (x[0], x[1]))
                _, _, chosen_sh, chosen_txt = candidates[0]
                lines = [ln.strip() for ln in chosen_txt.splitlines() if ln.strip()]
                title_text = lines[0] if lines else chosen_txt
                if s_idx == 1 and len(lines) > 1 and not subtitle_text:
                    subtitle_text = "\n".join(lines[1:])
                title_shape_id = chosen_sh.shape_id

        text_blocks: List[Dict[str, Any]] = []
        images: List[Dict[str, Any]] = []
        tables: List[Dict[str, Any]] = []
        charts: List[Dict[str, Any]] = []

        for shape, box in leaves:
            if shape.shape_id in (title_shape_id, subtitle_shape_id):
                continue
            # Skip source footer/date/slide-number placeholders (target template standardizes these!)
            if getattr(shape, "is_placeholder", False):
                try:
                    if shape.placeholder_format.type.name in ("FOOTER", "DATE", "SLIDE_NUMBER"):
                        continue
                except Exception:
                    pass
            # Also skip tiny standalone page numbers sitting in the extreme bottom corner
            if box and box[1] >= sh_in * 0.88 and box[3] <= 0.55 and getattr(shape, "has_text_frame", False):
                raw_t = shape.text_frame.text.strip()
                if re.fullmatch(r"(?:slide\s*)?\d+(?:\s*/\s*\d+)?", raw_t, flags=re.IGNORECASE):
                    continue

            norm_box = (
                [round(box[0] / sw, 4), round(box[1] / sh_in, 4), round(box[2] / sw, 4), round(box[3] / sh_in, 4)]
                if box
                else [0.05, 0.20, 0.90, 0.70]
            )

            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    raw_blob = shape.image.blob
                    crop_l = float(getattr(shape, "crop_left", 0.0) or 0.0)
                    crop_r = float(getattr(shape, "crop_right", 0.0) or 0.0)
                    crop_t = float(getattr(shape, "crop_top", 0.0) or 0.0)
                    crop_b = float(getattr(shape, "crop_bottom", 0.0) or 0.0)
                    clean_blob, nw, nh, was_cropped = _crop_image_blob_if_needed(raw_blob, crop_l, crop_r, crop_t, crop_b)
                    images.append(
                        {
                            "blob": clean_blob,
                            "ext": getattr(shape.image, "ext", "png") or "png",
                            "natural_w": nw,
                            "natural_h": nh,
                            "aspect_ratio": round(nw / max(nh, 1), 4),
                            "cropped_baked": was_cropped,
                            "norm_box": norm_box,
                            "caption": "",
                            "asset_kind": None,
                            "attribution": None,
                        }
                    )
                except Exception:
                    pass
                continue

            if getattr(shape, "has_table", False):
                tbl = shape.table
                col_ws = [float(col.width) / EMU_PER_IN for col in tbl.columns]
                sum_cw = sum(col_ws) or 1.0
                col_weights = [round(w / sum_cw, 4) for w in col_ws]
                rows_ir: List[List[Dict[str, Any]]] = []
                for row in tbl.rows:
                    row_cells: List[Dict[str, Any]] = []
                    for cell in row.cells:
                        ct = cell.text.strip()
                        if contains_cjk(ct):
                            any_cjk = True
                        is_bold = False
                        sem_col = None
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                if r.font.bold:
                                    is_bold = True
                                try:
                                    if r.font.color and r.font.color.rgb is not None:
                                        sc = is_semantic_highlight_color(parse_hex_color(f"#{str(r.font.color.rgb).upper()}"))
                                        if sc:
                                            sem_col = sc
                                except Exception:
                                    pass
                        row_cells.append({"text": ct, "bold": is_bold, "semantic_color": sem_col})
                    rows_ir.append(row_cells)
                tables.append({"col_weights": col_weights, "rows": rows_ir, "norm_box": norm_box})
                continue

            if getattr(shape, "has_chart", False):
                charts.append({**_extract_chart_ir(shape), "norm_box": norm_box})
                continue

            if getattr(shape, "has_text_frame", False):
                raw_txt = shape.text_frame.text.strip()
                if not raw_txt or is_placeholder_junk(raw_txt):
                    continue
                if contains_cjk(raw_txt):
                    any_cjk = True
                paras_ir = []
                for p in shape.text_frame.paragraphs:
                    pt = p.text.strip()
                    if not pt:
                        continue
                    paras_ir.append(
                        {
                            "text": pt,
                            "level": int(getattr(p, "level", 0) or 0),
                            "runs": _extract_runs_ir(p),
                        }
                    )
                if paras_ir:
                    text_blocks.append(
                        {
                            "norm_box": norm_box,
                            "paragraphs": paras_ir,
                            "full_text": "\n".join(p["text"] for p in paras_ir),
                        }
                    )

        # Pair small caption text boxes directly beneath/above images
        if images and text_blocks:
            remaining_blocks: List[Dict[str, Any]] = []
            for tb in text_blocks:
                ft = tb["full_text"].strip()
                bx = tb["norm_box"]
                paired = False
                if len(ft) <= 220 and len(tb["paragraphs"]) <= 2 and (
                    re.match(r"^(?:fig(?:ure)?\.?|table|tab\.?|source|图|表)\s*", ft, flags=re.IGNORECASE)
                    or bx[3] <= 0.12
                ):
                    for im in images:
                        ix = im["norm_box"]
                        # Horizontally aligned and just below image
                        x_overlap = min(bx[0] + bx[2], ix[0] + ix[2]) - max(bx[0], ix[0])
                        if x_overlap > min(bx[2], ix[2]) * 0.45 and -0.04 <= (bx[1] - (ix[1] + ix[3])) <= 0.14:
                            im["caption"] = (im["caption"] + " " + ft).strip()
                            paired = True
                            break
                if not paired:
                    remaining_blocks.append(tb)
            text_blocks = remaining_blocks

        # Sort text blocks top-to-bottom, left-to-right
        text_blocks.sort(key=lambda b: (round(b["norm_box"][1], 2), round(b["norm_box"][0], 2)))
        images.sort(key=lambda im: (round(im["norm_box"][1], 2), round(im["norm_box"][0], 2)))

        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass

        if contains_cjk(title_text) or contains_cjk(subtitle_text) or contains_cjk(notes_text):
            any_cjk = True

        # Detect if slide is a cover slide, section slide, two-column, figure+text, table, etc.
        if s_idx == 1 and not images and not tables and not charts:
            if not subtitle_text and text_blocks:
                subtitle_text = "\n".join(tb["full_text"] for tb in text_blocks)
                text_blocks = []
            archetype = "title"
        elif tables:
            archetype = "table"
        elif charts:
            archetype = "chart"
        elif len(images) >= 2:
            archetype = "multi_figure"
        elif len(images) == 1:
            archetype = "figure_content"
        elif len(text_blocks) == 2 and abs(text_blocks[0]["norm_box"][0] - text_blocks[1]["norm_box"][0]) >= 0.28:
            archetype = "two_column"
        elif not text_blocks and not images and not tables and not charts and s_idx > 1:
            archetype = "section"
        else:
            archetype = "bullets"

        slides_ir.append(
            {
                "source_slide_number": s_idx,
                "source_layout": getattr(slide.slide_layout, "name", "unknown"),
                "archetype": archetype,
                "title": title_text,
                "subtitle": subtitle_text,
                "text_blocks": text_blocks,
                "images": images,
                "tables": tables,
                "charts": charts,
                "speaker_notes": notes_text,
            }
        )

    return {
        "source_path": str(source_deck_path),
        "width_in": round(sw, 3),
        "height_in": round(sh_in, 3),
        "contains_cjk": any_cjk,
        "slides": slides_ir,
    }


# ---------------------------------------------------------------------------
# Template-Native Slide Rendering Helpers
# ---------------------------------------------------------------------------


def _clear_existing_slides(prs: Any) -> int:
    """Remove pre-populated example slides from template while preserving masters & layouts."""
    sldIdLst = prs.slides._sldIdLst
    removed = 0
    for sldId in list(sldIdLst):
        rId = sldId.rId
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)
        removed += 1
    return removed


def _pick_layout_for_archetype(template_info: Dict[str, Any], archetype: str) -> Dict[str, Any]:
    """Choose the best real slide layout from target template for an archetype."""
    role_map = template_info.get("role_to_best_layout", {})
    layouts = template_info.get("layouts", [])
    if not layouts:
        raise RuntimeError("Target template contains zero slide layouts.")

    prefs_by_arch: Dict[str, List[str]] = {
        "title": ["title", "title_only", "title_and_content", "blank"],
        "section": ["section", "title", "title_only", "blank"],
        "bullets": ["title_and_content", "title_only", "two_content", "blank"],
        "two_column": ["two_content", "comparison", "title_and_content", "title_only", "blank"],
        "takeaways_limitations": ["two_content", "comparison", "title_only", "title_and_content", "blank"],
        "figure_content": ["title_only", "title_and_content", "picture_caption", "two_content", "blank"],
        "figure_right": ["title_only", "title_and_content", "picture_caption", "two_content", "blank"],
        "figure_left": ["title_only", "title_and_content", "picture_caption", "two_content", "blank"],
        "figure_top": ["title_only", "title_and_content", "picture_caption", "blank"],
        "multi_figure": ["title_only", "title_and_content", "blank"],
        "table": ["title_only", "title_and_content", "blank"],
        "chart": ["title_only", "title_and_content", "blank"],
        "method_flow": ["title_only", "title_and_content", "blank"],
    }
    for role in prefs_by_arch.get(archetype, ["title_and_content", "title_only", "blank"]):
        if role in role_map:
            return layouts[role_map[role]]
    return layouts[0]


def _clamp_box_avoiding_obstacles(
    box: Tuple[float, float, float, float],
    obstacles: Sequence[Dict[str, Any]],
    slide_w: float,
    slide_h: float,
    pad: float = 0.10,
) -> Tuple[float, float, float, float]:
    """Shrink box cleanly away from any discrete branding/logo obstacle rects."""
    l, t, w, h = box
    r = l + w
    b = t + h
    for obs in obstacles:
        ol, ot, or_, ob = obs["rect_in"]
        if rect_intersection_area((l, t, r, b), (ol - pad, ot - pad, or_ + pad, ob + pad)) <= 0.002:
            continue
        # Try minimal-loss trim direction (top, bottom, left, right)
        cands: List[Tuple[float, Tuple[float, float, float, float]]] = []
        if ob + pad < b - 1.2:
            nl, nt, nr, nb = l, ob + pad, r, b
            cands.append(((nr - nl) * (nb - nt), (nl, nt, nr, nb)))
        if ot - pad > t + 1.2:
            nl, nt, nr, nb = l, t, r, ot - pad
            cands.append(((nr - nl) * (nb - nt), (nl, nt, nr, nb)))
        if or_ + pad < r - 1.5:
            nl, nt, nr, nb = or_ + pad, t, r, b
            cands.append(((nr - nl) * (nb - nt), (nl, nt, nr, nb)))
        if ol - pad > l + 1.5:
            nl, nt, nr, nb = l, t, ol - pad, b
            cands.append(((nr - nl) * (nb - nt), (nl, nt, nr, nb)))
        if cands:
            cands.sort(key=lambda x: -x[0])
            l, t, r, b = cands[0][1]
    l = max(0.20, min(slide_w - 1.2, l))
    t = max(0.20, min(slide_h - 1.0, t))
    r = max(l + 1.0, min(slide_w - 0.20, r))
    b = max(t + 0.8, min(slide_h - 0.20, b))
    return (round(l, 3), round(t, 3), round(r - l, 3), round(b - t, 3))


def _remove_shape(shape: Any) -> None:
    try:
        el = shape._element
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)
    except Exception:
        pass


def _style_run(
    run: Any,
    policy: Dict[str, Any],
    size_pt: float,
    rgb: Tuple[int, int, int],
    bold: bool = False,
    italic: bool = False,
    is_title: bool = False,
) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.util import Pt  # type: ignore

    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor(int(rgb[0]), int(rgb[1]), int(rgb[2]))
    latin = policy["fonts"]["title_latin"] if is_title else policy["fonts"]["body_latin"]
    ea = policy["fonts"]["title_ea"] if is_title else policy["fonts"]["body_ea"]
    set_run_fonts(run, latin_font=latin, ea_font=ea)


def _write_paragraphs_to_tf(
    tf: Any,
    paragraphs: Sequence[Dict[str, Any]],
    box_w: float,
    box_h: float,
    policy: Dict[str, Any],
    preferred_pt: float,
    min_pt: float,
    default_rgb: Tuple[int, int, int],
    bullet_prefix: bool = False,
    preserve_semantic_colors: bool = True,
    line_spacing: float = 1.18,
    space_after_pt: float = 5.0,
) -> Tuple[float, bool]:
    """Write structured paragraphs into a text frame with auto-fit readable floor."""
    from pptx.util import Pt  # type: ignore

    tf.clear()
    tf.word_wrap = True
    try:
        tf.margin_left = int(0.06 * EMU_PER_IN)
        tf.margin_right = int(0.06 * EMU_PER_IN)
        tf.margin_top = int(0.04 * EMU_PER_IN)
        tf.margin_bottom = int(0.04 * EMU_PER_IN)
    except Exception:
        pass

    plain_lines: List[str] = []
    for p in paragraphs:
        pref = ("  " * int(p.get("level", 0))) + ("• " if bullet_prefix and not p.get("no_bullet") else "")
        plain_lines.append(pref + str(p.get("text", "")))

    chosen_pt, overflows = fit_font_size_to_box(
        plain_lines,
        width_in=max(0.5, box_w - 0.12),
        height_in=max(0.4, box_h - 0.08),
        preferred_pt=preferred_pt,
        min_pt=min_pt,
        line_spacing=line_spacing,
        space_after_pt=space_after_pt,
    )

    colors = policy["colors"]
    for idx, p_data in enumerate(paragraphs):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        lvl = max(0, min(3, int(p_data.get("level", 0))))
        p.level = lvl
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after_pt if idx < len(paragraphs) - 1 else 0.0)

        # Strip redundant leading bullet glyphs so neither native placeholders nor custom boxes double-bullet
        def _strip_leading_bullet(s: str) -> str:
            return re.sub(r"^\s*[•▸▪●◦–—-]\s+", "", s)

        # Prefix bullet cleanly ONLY when textbox is non-placeholder (native BODY placeholders render their own bullets).
        # Use universal U+2022 bullet ('• ') & U+2013 ('– ') so no Linux LibreOffice font ever shows '?' tofu glyphs.
        if bullet_prefix and not p_data.get("no_bullet"):
            lead_sym = "• " if lvl == 0 else "– "
            r_bul = p.add_run()
            r_bul.text = ("  " * lvl) + lead_sym
            _style_run(r_bul, policy, size_pt=chosen_pt, rgb=colors["accent_ink"], bold=True)

        runs = p_data.get("runs")
        if runs:
            for r_idx, r_data in enumerate(runs):
                r = p.add_run()
                r_txt = str(r_data.get("text", ""))
                if r_idx == 0 and not p_data.get("no_bullet"):
                    r_txt = _strip_leading_bullet(r_txt)
                r.text = r_txt
                run_rgb = default_rgb
                if preserve_semantic_colors and r_data.get("semantic_color"):
                    sem_key = f"semantic_{r_data['semantic_color']}"
                    if sem_key in colors:
                        run_rgb = colors[sem_key]
                elif r_data.get("is_lead"):
                    run_rgb = colors["accent_ink"]
                _style_run(
                    r,
                    policy,
                    size_pt=max(min_pt, chosen_pt - (1.0 if lvl > 0 else 0.0)),
                    rgb=run_rgb,
                    bold=bool(r_data.get("bold")),
                    italic=bool(r_data.get("italic")),
                )
        else:
            lead = p_data.get("lead")
            txt = str(p_data.get("text", ""))
            if not p_data.get("no_bullet"):
                txt = _strip_leading_bullet(txt)
            if lead:
                lead_clean = _strip_leading_bullet(str(lead))
                r_ld = p.add_run()
                r_ld.text = f"{lead_clean}: " if not lead_clean.endswith((":", "：")) else f"{lead_clean} "
                _style_run(r_ld, policy, size_pt=chosen_pt, rgb=colors["accent_ink"], bold=True)
            r_tx = p.add_run()
            r_tx.text = txt
            _style_run(
                r_tx,
                policy,
                size_pt=max(min_pt, chosen_pt - (1.0 if lvl > 0 else 0.0)),
                rgb=default_rgb,
                bold=bool(p_data.get("bold")),
            )

    return (chosen_pt, overflows)


def _populate_title_and_chrome(
    slide: Any,
    layout_info: Dict[str, Any],
    slide_num: int,
    total_slides: int,
    title_text: str,
    subtitle_text: str,
    archetype: str,
    policy: Dict[str, Any],
    footer_text: Optional[str],
    show_slide_number: bool,
    slide_w: float,
    slide_h: float,
) -> Dict[str, Any]:
    """Populate real template TITLE/SUBTITLE/FOOTER/SLIDE_NUMBER slots and clean unused ones."""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    used_ph_ids = set()
    placeholders_cleaned = 0
    reused_title_ph = False
    reused_body_phs: List[Any] = []
    footer_applied = False
    slide_num_applied = False

    title_ph = None
    sub_ph = None
    footer_ph = None
    sldnum_ph = None

    for sh in list(slide.placeholders):
        try:
            ptype = sh.placeholder_format.type.name
        except Exception:
            ptype = "UNKNOWN"
        if ptype in ("TITLE", "CENTER_TITLE") and title_ph is None:
            title_ph = sh
        elif ptype == "SUBTITLE" and sub_ph is None:
            sub_ph = sh
        elif ptype == "FOOTER" and footer_ph is None:
            footer_ph = sh
        elif ptype == "SLIDE_NUMBER" and sldnum_ph is None:
            sldnum_ph = sh
        elif ptype in ("BODY", "OBJECT", "PICTURE", "TABLE", "CHART"):
            reused_body_phs.append(sh)
        elif ptype == "DATE":
            # Clear unused date slot so empty date text doesn't clutter
            _remove_shape(sh)
            placeholders_cleaned += 1

    colors = policy["colors"]
    sizes = policy["sizes_pt"]
    tbox = tuple(layout_info["title_box_in"])

    # Determine title typography & color (cover/section uses canvas bg, content uses header bg)
    if archetype in ("title", "section"):
        bg_for_title = parse_hex_color(layout_info.get("canvas_bg_hex"), colors["canvas"])
        t_rgb = colors["primary"] if (contrast_ratio(colors["primary"], bg_for_title) >= 4.2 and not is_dark_color(bg_for_title)) else choose_accessible_text_color(bg_for_title, preferred_dark=colors["primary"], preferred_light=(255, 255, 255), min_ratio=4.2)
        pref_t_pt = sizes["cover_title"] if archetype == "title" else sizes["section_title"]
        min_t_pt = 22.0
    else:
        bg_for_title = parse_hex_color(layout_info.get("header_bg_hex") or layout_info.get("canvas_bg_hex"), colors["header_bg"])
        if is_dark_color(bg_for_title):
            t_rgb = (255, 255, 255)
        elif contrast_ratio(colors["primary"], bg_for_title) >= 4.2:
            t_rgb = colors["primary"]
        else:
            t_rgb = choose_accessible_text_color(bg_for_title, preferred_dark=colors["primary"], preferred_light=(255, 255, 255), min_ratio=4.2)
        pref_t_pt = sizes["title"]
        min_t_pt = sizes["title_min"]

    if title_text:
        if title_ph is not None:
            reused_title_ph = True
            used_ph_ids.add(title_ph.shape_id)
            if archetype not in ("title", "section"):
                # Apply clamped title box so title NEVER collides with top corner logos
                title_ph.left = Inches(tbox[0])
                title_ph.top = Inches(tbox[1])
                title_ph.width = Inches(tbox[2])
                title_ph.height = Inches(tbox[3])
            else:
                # Ensure cover title fits cleanly
                box_cur = resolve_shape_box_in(title_ph, slide.slide_layout.slide_master)
                if box_cur:
                    tbox = box_cur
            t_pt, _ = fit_font_size_to_box([title_text], tbox[2] - 0.10, tbox[3] - 0.04, pref_t_pt, min_t_pt, line_spacing=1.12, space_after_pt=0.0)
            tf = title_ph.text_frame
            tf.clear()
            tf.word_wrap = True
            if archetype not in ("title", "section"):
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            if archetype not in ("title", "section"):
                p.alignment = PP_ALIGN.LEFT
            r = p.add_run()
            r.text = title_text
            _style_run(r, policy, size_pt=t_pt, rgb=t_rgb, bold=True, is_title=True)
        else:
            # Blank-layout fallback: add clean title textbox inside computed title_box_in
            tb_use = tbox if archetype not in ("title", "section") else (0.70, slide_h * 0.28, slide_w - 1.40, 1.50)
            tb_sh = slide.shapes.add_textbox(Inches(tb_use[0]), Inches(tb_use[1]), Inches(tb_use[2]), Inches(tb_use[3]))
            t_pt, _ = fit_font_size_to_box([title_text], tb_use[2] - 0.10, tb_use[3] - 0.04, pref_t_pt, min_t_pt, line_spacing=1.12, space_after_pt=0.0)
            tf = tb_sh.text_frame
            tf.word_wrap = True
            if archetype not in ("title", "section"):
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if archetype in ("title", "section") else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = title_text
            _style_run(r, policy, size_pt=t_pt, rgb=t_rgb, bold=True, is_title=True)
    elif title_ph is not None:
        _remove_shape(title_ph)
        placeholders_cleaned += 1

    # Subtitle on title/section slides
    if subtitle_text and archetype in ("title", "section"):
        sub_bg = parse_hex_color(layout_info.get("canvas_bg_hex"), colors["canvas"])
        sub_rgb = choose_accessible_text_color(sub_bg, preferred_dark=colors["muted"], preferred_light=(226, 232, 240), min_ratio=4.2)
        sub_paras = [{"text": ln.strip(), "level": 0, "no_bullet": True} for ln in subtitle_text.splitlines() if ln.strip()]
        if sub_ph is not None:
            used_ph_ids.add(sub_ph.shape_id)
            sbox = resolve_shape_box_in(sub_ph, slide.slide_layout.slide_master) or (0.75, slide_h * 0.52, slide_w - 1.50, 1.80)
            _write_paragraphs_to_tf(sub_ph.text_frame, sub_paras, sbox[2], sbox[3], policy, sizes["cover_subtitle"], 12.5, sub_rgb, bullet_prefix=False)
        else:
            sbox = (0.75, slide_h * 0.52, slide_w - 1.50, 1.85)
            s_sh = slide.shapes.add_textbox(Inches(sbox[0]), Inches(sbox[1]), Inches(sbox[2]), Inches(sbox[3]))
            _write_paragraphs_to_tf(s_sh.text_frame, sub_paras, sbox[2], sbox[3], policy, sizes["cover_subtitle"], 12.5, sub_rgb, bullet_prefix=False)
    elif sub_ph is not None:
        _remove_shape(sub_ph)
        placeholders_cleaned += 1

    # Standardized Footer & Slide Number (batch consistency across all content slides)
    obstacles = layout_info.get("obstacle_rects", [])
    if footer_text and archetype != "title":
        if footer_ph is not None:
            used_ph_ids.add(footer_ph.shape_id)
            tf = footer_ph.text_frame
            tf.clear()
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = footer_text
            _style_run(r, policy, size_pt=sizes["footer"], rgb=colors["muted"], bold=False)
            footer_applied = True
        else:
            # Place subtle footer bottom-left only if clear of bottom-left logo
            f_rect = (0.40, slide_h - 0.34, min(slide_w * 0.65, slide_w - 1.40), 0.26)
            if not any(rect_intersection_area((f_rect[0], f_rect[1], f_rect[0] + f_rect[2], f_rect[1] + f_rect[3]), tuple(o["rect_in"])) > 0.01 for o in obstacles):
                f_sh = slide.shapes.add_textbox(Inches(f_rect[0]), Inches(f_rect[1]), Inches(f_rect[2]), Inches(f_rect[3]))
                tf = f_sh.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                r = p.add_run()
                r.text = footer_text
                _style_run(r, policy, size_pt=sizes["footer"], rgb=colors["muted"], bold=False)
                footer_applied = True
    elif footer_ph is not None:
        _remove_shape(footer_ph)
        placeholders_cleaned += 1

    if show_slide_number and archetype != "title":
        num_str = f"{slide_num} / {total_slides}"
        if sldnum_ph is not None:
            used_ph_ids.add(sldnum_ph.shape_id)
            tf = sldnum_ph.text_frame
            tf.clear()
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = num_str
            _style_run(r, policy, size_pt=sizes["footer"], rgb=colors["muted"], bold=False)
            slide_num_applied = True
        else:
            from pptx.enum.text import PP_ALIGN  # type: ignore

            n_rect = (slide_w - 1.10, slide_h - 0.34, 0.72, 0.26)
            if not any(rect_intersection_area((n_rect[0], n_rect[1], n_rect[0] + n_rect[2], n_rect[1] + n_rect[3]), tuple(o["rect_in"])) > 0.01 for o in obstacles):
                n_sh = slide.shapes.add_textbox(Inches(n_rect[0]), Inches(n_rect[1]), Inches(n_rect[2]), Inches(n_rect[3]))
                tf = n_sh.text_frame
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.RIGHT
                r = p.add_run()
                r.text = num_str
                _style_run(r, policy, size_pt=sizes["footer"], rgb=colors["muted"], bold=False)
                slide_num_applied = True
    elif sldnum_ph is not None:
        _remove_shape(sldnum_ph)
        placeholders_cleaned += 1

    return {
        "reused_title_ph": reused_title_ph,
        "reused_body_phs": reused_body_phs,
        "placeholders_cleaned": placeholders_cleaned,
        "footer_applied": footer_applied,
        "slide_num_applied": slide_num_applied,
    }


def _place_picture_with_caption(
    slide: Any,
    img_item: Dict[str, Any],
    box: Tuple[float, float, float, float],
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    """Place an image inside box with exact natural aspect ratio locked + optional caption."""
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.util import Inches  # type: ignore

    bx, by, bw, bh = box
    cap_text = (img_item.get("caption") or "").strip()
    badge_parts = []
    ak = img_item.get("asset_kind")
    if ak == "schematic_diagram":
        badge_parts.append("[Schematic]")
    elif ak == "experimental_plot":
        badge_parts.append("[Experimental Data]")
    elif ak == "equation_image":
        badge_parts.append("[Equation]")
    elif ak == "microscopy_or_photo":
        badge_parts.append("[Microscopy/Photo]")
    attr = img_item.get("attribution")
    if attr == "prior_work":
        badge_parts.append("[Prior Work]")
    elif attr == "adapted_from_prior_work":
        badge_parts.append("[Adapted from Prior Work]")
    full_cap = (" ".join(badge_parts) + (" " + cap_text if cap_text else "")).strip()

    cap_h = 0.0
    if full_cap:
        est_lines = max(1, min(3, int(math.ceil(len(full_cap) / max(bw * 11.0, 20.0)))))
        cap_h = min(0.68, 0.22 * est_lines + 0.08)

    img_box_h = max(0.8, bh - cap_h - (0.06 if cap_h > 0 else 0.0))

    # Load bytes from either in-memory blob or file path
    blob = img_item.get("blob")
    nw = int(img_item.get("natural_w") or 0)
    nh = int(img_item.get("natural_h") or 0)
    if blob is None and img_item.get("path"):
        p = Path(img_item["path"])
        if p.exists():
            blob = p.read_bytes()
            if nw <= 0 or nh <= 0:
                _, nw, nh, _ = _crop_image_blob_if_needed(blob, 0, 0, 0, 0)

    if blob is None:
        return {"placed": False, "error": f"Image source missing: {img_item.get('path') or img_item.get('id')}"}

    if nw <= 0 or nh <= 0:
        _, nw, nh, _ = _crop_image_blob_if_needed(blob, 0, 0, 0, 0)

    il, it, iw, ih = fit_rect_preserve_aspect(bx, by, bw, img_box_h, nw, nh, align="center")
    slide.shapes.add_picture(io.BytesIO(blob), Inches(il), Inches(it), width=Inches(iw), height=Inches(ih))

    if full_cap:
        cy = it + ih + 0.05
        ch = max(0.24, (by + bh) - cy)
        cap_sh = slide.shapes.add_textbox(Inches(bx), Inches(cy), Inches(bw), Inches(ch))
        tf = cap_sh.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        cap_pt, _ = fit_font_size_to_box([full_cap], bw - 0.08, ch, policy["sizes_pt"]["caption"], 9.5, line_spacing=1.12, space_after_pt=0.0)
        r = p.add_run()
        r.text = full_cap
        _style_run(r, policy, size_pt=cap_pt, rgb=policy["colors"]["muted"], italic=False)

    return {"placed": True, "box_in": [round(il, 3), round(it, 3), round(iw, 3), round(ih, 3)], "natural_px": [nw, nh]}


def _place_native_table(
    slide: Any,
    table_data: Dict[str, Any],
    box: Tuple[float, float, float, float],
    policy: Dict[str, Any],
    preserve_semantic_colors: bool = True,
) -> Dict[str, Any]:
    """Build a theme-styled, proportionally column-reflowed native editable OOXML table."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.text import MSO_ANCHOR  # type: ignore
    from pptx.util import Inches  # type: ignore

    bx, by, bw, bh = box
    # Normalize table input (either {rows: [[{text, bold}]]} or {headers: [...], rows: [[...]]})
    norm_rows: List[List[Dict[str, Any]]] = []
    if "headers" in table_data and table_data["headers"]:
        norm_rows.append([{"text": str(h), "bold": True, "semantic_color": None} for h in table_data["headers"]])
        for r in table_data.get("rows", []):
            norm_rows.append(
                [
                    (c if isinstance(c, dict) else {"text": str(c), "bold": False, "semantic_color": None})
                    for c in r
                ]
            )
    else:
        for r in table_data.get("rows", []):
            norm_rows.append(
                [
                    (c if isinstance(c, dict) else {"text": str(c), "bold": False, "semantic_color": None})
                    for c in r
                ]
            )

    if not norm_rows or not norm_rows[0]:
        return {"placed": False, "rows": 0, "cols": 0}

    n_rows = len(norm_rows)
    n_cols = max(len(r) for r in norm_rows)
    for r in norm_rows:
        while len(r) < n_cols:
            r.append({"text": "", "bold": False, "semantic_color": None})

    # Proportional column weights (blend source col_weights with content length so narrow 4:3->16:9 stays crisp)
    content_w = [1.0] * n_cols
    for c_idx in range(n_cols):
        max_len = max((len(norm_rows[r_idx][c_idx]["text"]) for r_idx in range(n_rows)), default=4)
        content_w[c_idx] = max(4.0, min(36.0, float(max_len)))
    sum_cw = sum(content_w)
    content_weights = [w / sum_cw for w in content_w]

    src_weights = table_data.get("col_weights")
    if isinstance(src_weights, list) and len(src_weights) == n_cols and sum(src_weights) > 0:
        s_sum = sum(float(x) for x in src_weights)
        weights = [0.55 * (float(src_weights[i]) / s_sum) + 0.45 * content_weights[i] for i in range(n_cols)]
    else:
        weights = content_weights
    w_sum = sum(weights)
    col_widths_in = [max(0.65, bw * (w / w_sum)) for w in weights]
    # Re-normalize strictly to bw
    scale_back = bw / sum(col_widths_in)
    col_widths_in = [w * scale_back for w in col_widths_in]

    # Choose readable table font size based on row count and box height
    sizes = policy["sizes_pt"]
    colors = policy["colors"]
    row_budget_pt = (bh * 72.0) / max(n_rows, 1)
    tbl_pt = sizes["table_body"]
    if row_budget_pt < 22.0:
        tbl_pt = max(sizes["table_min"], min(tbl_pt, 10.5))
    elif n_rows >= 8 or n_cols >= 7:
        tbl_pt = max(sizes["table_min"], min(tbl_pt, 10.5))
    hdr_pt = max(tbl_pt, min(sizes["table_header"], tbl_pt + 0.5))

    tbl_h = min(bh, max(1.0, n_rows * max(0.32, (tbl_pt * 2.15) / 72.0)))
    gf = slide.shapes.add_table(n_rows, n_cols, Inches(bx), Inches(by), Inches(bw), Inches(tbl_h))
    tbl = gf.table

    for c_idx, cw in enumerate(col_widths_in):
        tbl.columns[c_idx].width = Inches(cw)

    highlight_rows = set(int(x) for x in table_data.get("highlight_rows", []) if isinstance(x, int))

    for r_idx, row in enumerate(norm_rows):
        is_hdr = r_idx == 0
        # highlight_rows is 0-indexed over data rows if headers supplied, else over all rows
        is_hi = ((r_idx - 1) in highlight_rows) if ("headers" in table_data) else (r_idx in highlight_rows)
        for c_idx, cell_d in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            try:
                cell.margin_left = int(0.06 * EMU_PER_IN)
                cell.margin_right = int(0.06 * EMU_PER_IN)
                cell.margin_top = int(0.03 * EMU_PER_IN)
                cell.margin_bottom = int(0.03 * EMU_PER_IN)
            except Exception:
                pass
            cell.fill.solid()
            if is_hdr:
                bg = colors["table_header_bg"]
                fg = colors["table_header_fg"]
            elif is_hi:
                bg = colors["table_highlight"]
                fg = choose_accessible_text_color(bg, preferred_dark=colors["body"], preferred_light=(255, 255, 255), min_ratio=4.5)
            elif r_idx % 2 == 0:
                bg = colors["table_zebra"]
                fg = colors["body"]
            else:
                bg = colors["canvas"]
                fg = colors["body"]

            if not is_hdr and preserve_semantic_colors and cell_d.get("semantic_color"):
                sk = f"semantic_{cell_d['semantic_color']}"
                if sk in colors and contrast_ratio(colors[sk], bg) >= 3.5:
                    fg = colors[sk]

            cell.fill.fore_color.rgb = RGBColor(int(bg[0]), int(bg[1]), int(bg[2]))
            tf = cell.text_frame
            tf.clear()
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = str(cell_d.get("text", ""))
            _style_run(
                r,
                policy,
                size_pt=hdr_pt if is_hdr else tbl_pt,
                rgb=fg,
                bold=bool(is_hdr or is_hi or cell_d.get("bold")),
            )

    return {"placed": True, "rows": n_rows, "cols": n_cols, "cells": n_rows * n_cols, "font_pt": tbl_pt}


def _place_native_chart_or_fallback(
    slide: Any,
    chart_ir: Dict[str, Any],
    box: Tuple[float, float, float, float],
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    """Create a publication-grade editable native OOXML vector chart (Okabe-Ito palette + bold data labels)."""
    from pptx.chart.data import CategoryChartData  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    bx, by, bw, bh = box
    cats = chart_ir.get("categories") or []
    series_list = chart_ir.get("series") or []
    if not cats or not series_list:
        return {"placed": False, "mode": "empty_chart"}

    ct_raw = str(chart_ir.get("chart_type", "COLUMN")).upper()
    is_bar = "BAR" in ct_raw and "COLUMN" not in ct_raw
    is_line = "LINE" in ct_raw
    is_pie = "PIE" in ct_raw
    xl_type = (
        XL_CHART_TYPE.BAR_CLUSTERED if is_bar
        else XL_CHART_TYPE.LINE_MARKERS if is_line
        else XL_CHART_TYPE.PIE if is_pie
        else XL_CHART_TYPE.COLUMN_CLUSTERED
    )

    try:
        data = CategoryChartData()
        data.categories = [str(c) for c in cats]
        all_numeric_vals: List[float] = []
        for s in series_list:
            raw_vals = s.get("values", [])
            vals = []
            for v in raw_vals[: len(cats)]:
                try:
                    fv = float(v)
                except Exception:
                    fv = 0.0
                vals.append(fv)
                all_numeric_vals.append(fv)
            if len(vals) < len(cats):
                vals.extend([0.0] * (len(cats) - len(vals)))
            data.add_series(str(s.get("name") or "Series"), vals)

        gf = slide.shapes.add_chart(xl_type, Inches(bx), Inches(by), Inches(bw), Inches(bh), data)
        chart = gf.chart
        colors = policy["colors"]
        canvas_dark = is_dark_color(colors["canvas"])

        if chart_ir.get("title"):
            chart.has_title = True
            chart.chart_title.text_frame.text = str(chart_ir["title"])
            for p in chart.chart_title.text_frame.paragraphs:
                for r in p.runs:
                    _style_run(r, policy, size_pt=13.5, rgb=colors["body"], bold=True)
        else:
            chart.has_title = False

        # Theme-harmonized Okabe-Ito colorblind-safe palette
        use_okabe = bool(chart_ir.get("use_okabe_ito", True))
        palette = list(OKABE_ITO_PALETTE) if use_okabe else [colors["accent1"], colors["accent2"], colors["accent3"], colors["primary"]]
        plot0 = chart.plots[0]
        try:
            for idx, s in enumerate(plot0.series):
                col = palette[idx % len(palette)]
                if is_line:
                    s.format.line.color.rgb = RGBColor(*col)
                    s.format.line.width = Pt(2.25)
                else:
                    s.format.fill.solid()
                    s.format.fill.fore_color.rgb = RGBColor(*col)
                    s.format.line.fill.background()
        except Exception:
            pass

        # Explicit bold bar-top / line-above data labels
        show_labels = bool(chart_ir.get("show_data_labels", True))
        if show_labels:
            try:
                plot0.has_data_labels = True
                dl = plot0.data_labels
                dl.show_value = True
                dl.font.bold = True
                dl.font.size = Pt(10.5)
                dl.font.color.rgb = RGBColor(*colors["body"])
                if chart_ir.get("value_format"):
                    dl.number_format = str(chart_ir["value_format"])
                if is_line:
                    dl.position = XL_LABEL_POSITION.ABOVE
                elif not is_pie:
                    dl.position = XL_LABEL_POSITION.OUTSIDE_END
            except Exception:
                pass

        # Crisp numeric value axis ticks, headroom for bar-top labels, and subtle gridlines
        if not is_pie:
            try:
                va = chart.value_axis
                va.visible = True
                va.has_major_gridlines = True
                grid_rgb = (58, 74, 96) if canvas_dark else (214, 222, 234)
                va.major_gridlines.format.line.color.rgb = RGBColor(*grid_rgb)
                va.major_gridlines.format.line.width = Pt(0.75)
                va.format.line.color.rgb = RGBColor(*colors["muted"])
                va.tick_labels.font.size = Pt(10.5)
                va.tick_labels.font.color.rgb = RGBColor(*colors["muted"])
                if chart_ir.get("y_min") is not None:
                    va.minimum_scale = float(chart_ir["y_min"])
                elif all_numeric_vals and min(all_numeric_vals) >= 0.0 and not is_line:
                    va.minimum_scale = 0.0
                if chart_ir.get("y_max") is not None:
                    va.maximum_scale = float(chart_ir["y_max"])
                elif all_numeric_vals and max(all_numeric_vals) > 0.0:
                    # Reserve 18% headroom so bold OUTSIDE_END labels never touch top axis border
                    va.maximum_scale = round(max(all_numeric_vals) * 1.18, 2)
                if chart_ir.get("y_label"):
                    va.has_title = True
                    va.axis_title.text_frame.text = str(chart_ir["y_label"])
                    for p in va.axis_title.text_frame.paragraphs:
                        for r in p.runs:
                            _style_run(r, policy, size_pt=10.5, rgb=colors["muted"], bold=True)
            except Exception:
                pass
            try:
                ca = chart.category_axis
                ca.has_major_gridlines = False
                ca.format.line.color.rgb = RGBColor(*colors["muted"])
                ca.tick_labels.font.size = Pt(11.0)
                ca.tick_labels.font.color.rgb = RGBColor(*colors["body"])
            except Exception:
                pass

        try:
            chart.font.size = Pt(11)
        except Exception:
            pass
        if len(series_list) >= 2 or chart_ir.get("show_legend"):
            try:
                chart.has_legend = True
                chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                chart.legend.include_in_layout = False
                chart.legend.font.size = Pt(11)
                chart.legend.font.color.rgb = RGBColor(*colors["body"])
            except Exception:
                pass
        else:
            try:
                chart.has_legend = False
            except Exception:
                pass
        return {"placed": True, "mode": "native_chart", "series_count": len(series_list)}
    except Exception:
        headers = ["Category"] + [str(s.get("name") or f"S{i+1}") for i, s in enumerate(series_list)]
        rows = []
        for idx, cat in enumerate(cats):
            row = [str(cat)] + [str(s["values"][idx]) if idx < len(s["values"]) else "" for s in series_list]
            rows.append(row)
        t_res = _place_native_table(slide, {"headers": headers, "rows": rows}, box, policy)
        return {"placed": t_res["placed"], "mode": "table_fallback_from_chart", "series_count": len(series_list)}


def _place_method_flow(
    slide: Any,
    steps: Sequence[Dict[str, Any]],
    box: Tuple[float, float, float, float],
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    """Render 3-5 native editable workflow step cards styled in target theme."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    bx, by, bw, bh = box
    n = max(1, min(6, len(steps)))
    gap = 0.24
    card_w = (bw - gap * (n - 1)) / n
    card_h = min(bh, 3.25)
    cy = by + (bh - card_h) / 2.0
    colors = policy["colors"]
    accents = [colors["primary"], colors["accent1"], colors["accent2"], colors["accent3"]]

    for idx, step in enumerate(steps[:n]):
        cx = bx + idx * (card_w + gap)
        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(cy), Inches(card_w), Inches(card_h))
        try:
            card.adjustments[0] = 0.055
        except Exception:
            pass
        card.fill.solid()
        card.fill.fore_color.rgb = RGBColor(*colors["card_bg"])
        card.line.color.rgb = RGBColor(*accents[idx % len(accents)])
        card.line.width = Pt(1.5)
        card.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        paras = [
            {"text": f"{idx + 1}. {step.get('title', 'Step')}", "bold": True, "no_bullet": True, "runs": [{"text": f"{idx + 1}. {step.get('title', 'Step')}", "bold": True, "is_lead": True}]},
            {"text": str(step.get("detail", "")), "no_bullet": True},
        ]
        _write_paragraphs_to_tf(card.text_frame, paras, card_w - 0.16, card_h - 0.24, policy, preferred_pt=14.5, min_pt=11.0, default_rgb=colors["body"], bullet_prefix=False, space_after_pt=8.0)
        try:
            card.text_frame.margin_left = int(0.16 * EMU_PER_IN)
            card.text_frame.margin_right = int(0.16 * EMU_PER_IN)
            card.text_frame.margin_top = int(0.22 * EMU_PER_IN)
            card.text_frame.margin_bottom = int(0.14 * EMU_PER_IN)
            for p in card.text_frame.paragraphs:
                p.alignment = PP_ALIGN.LEFT
        except Exception:
            pass
        if idx < n - 1:
            arr = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(cx + card_w + 0.04), Inches(cy + card_h / 2.0 - 0.14), Inches(gap - 0.08), Inches(0.28))
            arr.fill.solid()
            arr.fill.fore_color.rgb = RGBColor(*colors["accent1"])
            arr.line.fill.background()
    return {"placed": True, "step_count": n}


def _place_kpi_callout_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    box: Tuple[float, float, float, float],
    policy: Dict[str, Any],
) -> int:
    """Render 2-4 template-themed KPI callout cards along the top of safe_content_box."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return 0
    bx, by, bw, bh = box
    n = len(items)
    gap = 0.20
    cw = (bw - gap * (n - 1)) / n
    colors = policy["colors"]
    accents = [colors["primary"], colors["accent1"], colors["accent2"], colors["accent3"]]

    for idx, kpi in enumerate(items):
        cx = bx + idx * (cw + gap)
        accent = accents[idx % len(accents)]
        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(by), Inches(cw), Inches(bh))
        try:
            card.adjustments[0] = 0.06
        except Exception:
            pass
        card.fill.solid()
        card.fill.fore_color.rgb = RGBColor(*colors["card_bg"])
        card.line.color.rgb = RGBColor(*colors["card_border"])
        card.line.width = Pt(1.0)

        # Sleek 0.06 in top accent bar matching target template clrScheme
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(cx + 0.06), Inches(by + 0.02), Inches(max(0.4, cw - 0.12)), Inches(0.06))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(*accent)
        bar.line.fill.background()

        tf = card.text_frame
        tf.clear()
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        try:
            tf.margin_left = int(0.14 * EMU_PER_IN)
            tf.margin_right = int(0.12 * EMU_PER_IN)
            tf.margin_top = int(0.12 * EMU_PER_IN)
            tf.margin_bottom = int(0.06 * EMU_PER_IN)
        except Exception:
            pass

        val_txt = str(kpi.get("value", "")).strip()
        lbl_txt = str(kpi.get("label", "")).strip()
        delta_txt = str(kpi.get("delta", "")).strip()

        val_rgb = accent if contrast_ratio(accent, colors["card_bg"]) >= 3.5 else colors["body"]
        val_pt = 21.0 if len(val_txt) <= 10 else (18.0 if len(val_txt) <= 16 else 15.5)

        p0 = tf.paragraphs[0]
        p0.alignment = PP_ALIGN.LEFT
        p0.space_after = Pt(2.0)
        r0 = p0.add_run()
        r0.text = val_txt or lbl_txt
        _style_run(r0, policy, size_pt=val_pt, rgb=val_rgb, bold=True, is_title=True)

        if lbl_txt and val_txt:
            p1 = tf.add_paragraph()
            p1.alignment = PP_ALIGN.LEFT
            p1.space_after = Pt(1.0)
            r1 = p1.add_run()
            r1.text = lbl_txt
            _style_run(r1, policy, size_pt=11.0, rgb=colors["muted"], bold=False)

        if delta_txt:
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.LEFT
            r2 = p2.add_run()
            r2.text = delta_txt
            d_rgb = colors["semantic_positive_green"] if delta_txt.startswith(("+", "↑")) else colors["accent_ink"]
            if contrast_ratio(d_rgb, colors["card_bg"]) < 3.5:
                d_rgb = colors["body"]
            _style_run(r2, policy, size_pt=10.5, rgb=d_rgb, bold=True)

    return n


def _place_takeaway_strip(
    slide: Any,
    takeaway: str,
    box: Tuple[float, float, float, float],
    policy: Dict[str, Any],
) -> None:
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    bx, by, bw, bh = box
    colors = policy["colors"]
    strip = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(bx), Inches(by), Inches(bw), Inches(bh))
    try:
        strip.adjustments[0] = 0.08
    except Exception:
        pass
    strip.fill.solid()
    strip.fill.fore_color.rgb = RGBColor(*colors["card_bg"])
    strip.line.color.rgb = RGBColor(*colors["card_border"])
    strip.line.width = Pt(1.0)

    # Crisp 0.07 in left accent stripe matching target template theme
    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(bx + 0.02), Inches(by + 0.06), Inches(0.07), Inches(max(0.24, bh - 0.12)))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = RGBColor(*colors["accent1"])
    stripe.line.fill.background()

    tf = strip.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    _write_paragraphs_to_tf(
        tf,
        [{"text": takeaway, "bold": True, "no_bullet": True}],
        bw - 0.24,
        bh,
        policy,
        preferred_pt=13.5,
        min_pt=11.0,
        default_rgb=choose_accessible_text_color(colors["card_bg"], preferred_dark=colors["body"], preferred_light=(255, 255, 255), min_ratio=4.5),
        bullet_prefix=False,
        line_spacing=1.12,
        space_after_pt=0.0,
    )
    try:
        tf.margin_left = int(0.20 * EMU_PER_IN)
        tf.margin_right = int(0.14 * EMU_PER_IN)
        for p in tf.paragraphs:
            p.alignment = PP_ALIGN.LEFT
    except Exception:
        pass


def _format_speaker_notes(notes_obj: Any) -> str:
    if isinstance(notes_obj, str):
        return notes_obj.strip()
    if isinstance(notes_obj, list):
        return "\n".join(str(x).strip() for x in notes_obj if str(x).strip()).strip()
    if isinstance(notes_obj, dict):
        parts: List[str] = []
        tr = notes_obj.get("opening_transition") or notes_obj.get("transition")
        if tr:
            parts.append(f"[Transition]\n{str(tr).strip()}")
        tps = notes_obj.get("talking_points") or notes_obj.get("points") or notes_obj.get("body")
        if isinstance(tps, list) and tps:
            parts.append("[Talking Points]\n" + "\n".join(f"- {str(t).strip()}" for t in tps if str(t).strip()))
        elif isinstance(tps, str) and tps.strip():
            parts.append(f"[Talking Points]\n{tps.strip()}")
        qa = notes_obj.get("conditions_and_qa") or notes_obj.get("qa") or notes_obj.get("conditions")
        if qa:
            if isinstance(qa, list):
                qa = "\n".join(f"- {str(x).strip()}" for x in qa if str(x).strip())
            parts.append(f"[Conditions & Q&A]\n{str(qa).strip()}")
        return "\n\n".join(parts).strip()
    return ""


ARCHETYPE_ALIASES: Dict[str, str] = {
    "cover": "title",
    "title_slide": "title",
    "section_header": "section",
    "divider": "section",
    "content": "bullets",
    "text": "bullets",
    "bullet": "bullets",
    "list": "bullets",
    "title_and_content": "bullets",
    "two_content": "two_column",
    "comparison": "two_column",
    "split": "two_column",
    "figure": "figure_right",
    "image_right": "figure_right",
    "image_left": "figure_left",
    "image_top": "figure_top",
    "two_figures": "multi_figure",
    "multi_image": "multi_figure",
    "workflow": "method_flow",
    "pipeline": "method_flow",
    "flow": "method_flow",
    "process": "method_flow",
    "limitations": "takeaways_limitations",
    "conclusion": "takeaways_limitations",
    "summary_limitations": "takeaways_limitations",
}


def _norm_archetype(raw: Any, default: Optional[str] = None) -> Optional[str]:
    if not raw or not isinstance(raw, str):
        return default
    k = raw.strip().lower().replace("-", "_").replace(" ", "_")
    return ARCHETYPE_ALIASES.get(k, k)


def _norm_bullets_input(raw: Any) -> List[Any]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [ln.strip().lstrip("•-*▸ ") for ln in raw.splitlines() if ln.strip()]
    if isinstance(raw, list):
        return raw
    return [str(raw)]


def _norm_evidence_input(raw: Any) -> List[Dict[str, Any]]:
    if not raw:
        return []
    items = raw if isinstance(raw, list) else [raw]
    out: List[Dict[str, Any]] = []
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append({"label": it.strip(), "attribution": "this_paper"})
        elif isinstance(it, dict):
            d = dict(it)
            if "label" not in d:
                d["label"] = str(d.get("source") or d.get("ref") or d.get("figure") or d.get("section") or "Reference")
            out.append(d)
    return out


def _norm_figure_item(raw: Any) -> Optional[Dict[str, Any]]:
    if isinstance(raw, str) and raw.strip():
        s = raw.strip()
        if Path(s).exists() or "/" in s or "\\" in s or s.lower().endswith((".png", ".jpg", ".jpeg")):
            return {"path": s}
        return {"asset_id": s}
    if isinstance(raw, dict):
        d = dict(raw)
        if "id" in d and "asset_id" not in d:
            d["asset_id"] = d.pop("id")
        if "file" in d and "path" not in d:
            d["path"] = d.pop("file")
        return d
    return None


def _norm_slide_dict(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Tolerantly normalize flexible LLM shorthand slide fields into canonical spec keys."""
    d = dict(raw)
    # Source slide number aliases
    for k in ("slide_number", "source_slide", "slide"):
        if k in d and "source_slide_number" not in d:
            try:
                d["source_slide_number"] = int(d[k])
            except Exception:
                pass
    # Archetype / layout aliases
    raw_arch = d.get("archetype") or d.get("layout") or d.get("layout_type") or d.get("slide_type") or d.get("type")
    if raw_arch:
        d["archetype"] = _norm_archetype(raw_arch)
    # Bullets aliases
    for k in ("points", "items", "body", "content", "key_points"):
        if k in d and "bullets" not in d:
            d["bullets"] = _norm_bullets_input(d[k])
    if "bullets" in d:
        d["bullets"] = _norm_bullets_input(d["bullets"])
    # Speaker notes aliases
    for k in ("notes", "presenter_notes", "script"):
        if k in d and "speaker_notes" not in d:
            d["speaker_notes"] = d[k]
    # Evidence aliases
    for k in ("evidence_items", "sources", "citations", "provenance"):
        if k in d and "evidence" not in d:
            d["evidence"] = d[k]
    if "evidence" in d:
        d["evidence"] = _norm_evidence_input(d["evidence"])
    # Figures aliases
    figs_raw = d.get("figures") or d.get("images")
    if figs_raw is not None:
        flist = figs_raw if isinstance(figs_raw, list) else [figs_raw]
        d["figures"] = [x for x in (_norm_figure_item(it) for it in flist) if x is not None]
    else:
        single_fig = d.get("figure") or d.get("image") or d.get("asset")
        if single_fig is not None:
            nf = _norm_figure_item(single_fig)
            if nf is not None:
                d["figures"] = [nf]
    # Flow steps aliases
    if "steps" in d and "flow_steps" not in d:
        d["flow_steps"] = d["steps"]
    if isinstance(d.get("flow_steps"), list):
        norm_steps = []
        for idx, st in enumerate(d["flow_steps"], start=1):
            if isinstance(st, str):
                parts = re.split(r"[:：]\s*", st.strip(), maxsplit=1)
                norm_steps.append({"title": parts[0], "detail": parts[1] if len(parts) > 1 else ""})
            elif isinstance(st, dict):
                norm_steps.append({"title": str(st.get("title") or st.get("name") or f"Step {idx}"), "detail": str(st.get("detail") or st.get("text") or st.get("description") or "")})
        d["flow_steps"] = norm_steps
    # Two-column shorthand {left: ..., right: ...}
    if "columns" not in d and ("left" in d or "right" in d):
        cols = []
        for side in ("left", "right"):
            sv = d.get(side)
            if isinstance(sv, dict):
                cols.append({"heading": sv.get("heading") or sv.get("title"), "bullets": _norm_bullets_input(sv.get("bullets") or sv.get("points") or sv.get("items") or sv.get("text"))})
            elif sv is not None:
                cols.append({"bullets": _norm_bullets_input(sv)})
        if len(cols) == 2:
            d["columns"] = cols
    elif isinstance(d.get("columns"), list):
        norm_cols = []
        for col in d["columns"]:
            if isinstance(col, dict):
                norm_cols.append({"heading": col.get("heading") or col.get("title"), "bullets": _norm_bullets_input(col.get("bullets") or col.get("points") or col.get("items") or col.get("text"))})
            else:
                norm_cols.append({"bullets": _norm_bullets_input(col)})
        d["columns"] = norm_cols
    # KPI / Metrics callout shorthand normalization
    raw_kpis = d.get("kpis") or d.get("metrics") or d.get("highlights")
    if isinstance(raw_kpis, list) and raw_kpis:
        norm_kpis = []
        for item in raw_kpis:
            if isinstance(item, str) and item.strip():
                parts = [p.strip() for p in re.split(r"\s*[|｜]\s*", item.strip())]
                norm_kpis.append({"value": parts[0], "label": parts[1] if len(parts) > 1 else "", "delta": parts[2] if len(parts) > 2 else ""})
            elif isinstance(item, dict):
                norm_kpis.append(
                    {
                        "value": str(item.get("value") or item.get("metric") or item.get("number") or ""),
                        "label": str(item.get("label") or item.get("name") or item.get("title") or ""),
                        "delta": str(item.get("delta") or item.get("change") or item.get("note") or ""),
                    }
                )
        d["kpis"] = [k for k in norm_kpis if k["value"] or k["label"]]
    return d


def _normalize_plan_shorthand(plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Tolerantly accept shorthand keys in adaptation_plan.json without failing."""
    if not isinstance(plan, dict):
        return plan
    p = dict(plan)
    if "options" in p and "global_options" not in p and isinstance(p["options"], dict):
        p["global_options"] = p["options"]
    if "overrides" in p and "slide_overrides" not in p and isinstance(p["overrides"], list):
        p["slide_overrides"] = p["overrides"]
    if isinstance(p.get("slide_overrides"), list):
        p["slide_overrides"] = [_norm_slide_dict(x) for x in p["slide_overrides"] if isinstance(x, dict)]
    if isinstance(p.get("extra_slides"), list):
        p["extra_slides"] = [_norm_slide_dict(x) for x in p["extra_slides"] if isinstance(x, dict)]
    if isinstance(p.get("slides"), list):
        p["slides"] = [_norm_slide_dict(x) for x in p["slides"] if isinstance(x, dict)]
    return p


def _normalize_plan_bullets(items: Sequence[Any]) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    for it in items:
        if isinstance(it, str):
            paras.append({"text": it.strip(), "level": 0})
        elif isinstance(it, dict):
            paras.append(
                {
                    "lead": it.get("lead"),
                    "text": str(it.get("text", "")).strip(),
                    "level": int(it.get("level", 0) or 0),
                    "bold": bool(it.get("bold", False)),
                }
            )
    return [p for p in paras if p.get("text") or p.get("lead")]


def _render_one_slide(
    prs: Any,
    slide_spec: Dict[str, Any],
    slide_num: int,
    total_slides: int,
    template_info: Dict[str, Any],
    policy: Dict[str, Any],
    global_opts: Dict[str, Any],
    assets_by_id: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Render a unified slide specification onto the target template's real master/layout."""
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    archetype = slide_spec.get("archetype") or "bullets"
    layout_info = _pick_layout_for_archetype(template_info, archetype)
    slide_layout = prs.slide_layouts[layout_info["index"]]
    slide = prs.slides.add_slide(slide_layout)

    slide_w = float(template_info["width_in"])
    slide_h = float(template_info["height_in"])
    colors = policy["colors"]
    sizes = policy["sizes_pt"]
    preserve_sem = bool(global_opts.get("preserve_semantic_colors", True))
    footer_text = slide_spec.get("footer_text") if slide_spec.get("footer_text") is not None else global_opts.get("footer_text")
    show_sldnum = bool(global_opts.get("show_slide_number", True))

    chrome = _populate_title_and_chrome(
        slide=slide,
        layout_info=layout_info,
        slide_num=slide_num,
        total_slides=total_slides,
        title_text=slide_spec.get("title", ""),
        subtitle_text=slide_spec.get("subtitle", ""),
        archetype=archetype,
        policy=policy,
        footer_text=footer_text,
        show_slide_number=show_sldnum,
        slide_w=slide_w,
        slide_h=slide_h,
    )

    body_phs: List[Any] = chrome["reused_body_phs"]
    used_body_phs = set()
    warnings: List[str] = []
    stats = {"images_placed": 0, "tables_placed": 0, "table_cells": 0, "charts_placed": 0, "overflow_warning": False}

    # Compute obstacle-free safe content box
    safe_box = _clamp_box_avoiding_obstacles(
        tuple(layout_info["safe_content_box_in"]),
        layout_info.get("obstacle_rects", []),
        slide_w,
        slide_h,
        pad=0.10,
    )
    sl, st, sw, sh = safe_box

    # Reserve optional top KPI callout strip (strictly inside obstacle-free safe box)
    kpis_list = slide_spec.get("kpis") or []
    if kpis_list and archetype not in ("title", "section") and sh >= 2.6:
        kpi_h = 1.04
        _place_kpi_callout_strip(slide, kpis_list, (sl, st, sw, kpi_h), policy)
        st = round(st + kpi_h + 0.16, 3)
        sh = round(max(1.4, sh - kpi_h - 0.16), 3)

    # Reserve optional bottom takeaway strip
    takeaway_txt = (slide_spec.get("takeaway") or "").strip()
    if takeaway_txt and archetype not in ("title", "section"):
        strip_h = 0.56
        _place_takeaway_strip(slide, takeaway_txt, (sl, st + sh - strip_h, sw, strip_h), policy)
        sh = max(1.4, sh - strip_h - 0.14)

    # Resolve any asset_id references in images
    resolved_images: List[Dict[str, Any]] = []
    for im in slide_spec.get("images", []):
        im_copy = dict(im)
        aid = im_copy.get("asset_id")
        if aid and aid in assets_by_id:
            a = assets_by_id[aid]
            im_copy.setdefault("path", a.get("path"))
            im_copy.setdefault("natural_w", a.get("width_px"))
            im_copy.setdefault("natural_h", a.get("height_px"))
            im_copy.setdefault("caption", a.get("caption", ""))
            im_copy.setdefault("asset_kind", a.get("asset_kind"))
            im_copy.setdefault("attribution", a.get("attribution"))
        resolved_images.append(im_copy)

    # Helper to allocate either a real body placeholder (resized strictly into target box!) or a safe textbox
    def _place_text_box(
        paras: Sequence[Dict[str, Any]],
        box: Tuple[float, float, float, float],
        bullet: bool = True,
        pref_pt: Optional[float] = None,
        card_frame: bool = False,
        heading: Optional[str] = None,
    ) -> None:
        nonlocal stats
        bx, by, bw, bh = box
        all_p = list(paras)
        if heading:
            all_p = [{"text": heading, "no_bullet": True, "runs": [{"text": heading, "bold": True, "is_lead": True}]}] + all_p

        using_native_ph = False
        if card_frame:
            from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore

            card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(bx), Inches(by), Inches(bw), Inches(bh))
            try:
                card.adjustments[0] = 0.04
            except Exception:
                pass
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor(*colors["card_bg"])
            card.line.color.rgb = RGBColor(*colors["card_border"])
            card.line.width = Pt(1.0)
            tf = card.text_frame
            tf.vertical_anchor = MSO_ANCHOR.TOP
        else:
            avail_ph = None
            for ph in body_phs:
                if ph.shape_id not in used_body_phs:
                    try:
                        if ph.placeholder_format.type.name in ("BODY", "OBJECT"):
                            avail_ph = ph
                            break
                    except Exception:
                        pass
            if avail_ph is not None:
                used_body_phs.add(avail_ph.shape_id)
                avail_ph.left = Inches(bx)
                avail_ph.top = Inches(by)
                avail_ph.width = Inches(bw)
                avail_ph.height = Inches(bh)
                tf = avail_ph.text_frame
                using_native_ph = True
            else:
                sh_tb = slide.shapes.add_textbox(Inches(bx), Inches(by), Inches(bw), Inches(bh))
                tf = sh_tb.text_frame

        _, ov = _write_paragraphs_to_tf(
            tf,
            all_p,
            box_w=bw - (0.28 if card_frame else 0.0),
            box_h=bh - (0.28 if card_frame else 0.0),
            policy=policy,
            preferred_pt=pref_pt or sizes["body"],
            min_pt=sizes["body_min"],
            default_rgb=colors["body"],
            bullet_prefix=(bullet and not using_native_ph),
            preserve_semantic_colors=preserve_sem,
        )
        if card_frame:
            from pptx.enum.text import PP_ALIGN  # type: ignore

            try:
                tf.margin_left = int(0.22 * EMU_PER_IN)
                tf.margin_right = int(0.20 * EMU_PER_IN)
                tf.margin_top = int(0.22 * EMU_PER_IN)
                tf.margin_bottom = int(0.16 * EMU_PER_IN)
                for p in tf.paragraphs:
                    p.alignment = PP_ALIGN.LEFT
            except Exception:
                pass
        if ov:
            stats["overflow_warning"] = True
            warnings.append(f"Slide {slide_num}: text reached readable floor ({sizes['body_min']} pt) and may still be dense; consider tightening or splitting.")

    # Flatten text_blocks into paragraphs
    text_blocks = slide_spec.get("text_blocks", [])
    flat_paras: List[Dict[str, Any]] = []
    for tb in text_blocks:
        flat_paras.extend(tb.get("paragraphs", []))

    # --- Dispatch by archetype ---
    if archetype in ("title", "section"):
        pass

    elif archetype == "method_flow" and slide_spec.get("flow_steps"):
        _place_method_flow(slide, slide_spec["flow_steps"], (sl, st, sw, sh), policy)

    elif archetype in ("two_column", "takeaways_limitations"):
        cols_spec = slide_spec.get("columns")
        gutter = 0.28
        col_w = (sw - gutter) / 2.0
        if cols_spec and len(cols_spec) >= 2:
            for c_i in range(2):
                cd = cols_spec[c_i]
                c_paras = _normalize_plan_bullets(cd.get("bullets", []))
                _place_text_box(
                    c_paras,
                    (sl + c_i * (col_w + gutter), st, col_w, sh),
                    bullet=True,
                    card_frame=(archetype == "takeaways_limitations"),
                    heading=cd.get("heading"),
                )
        elif len(text_blocks) >= 2:
            left_p = text_blocks[0].get("paragraphs", [])
            right_p = []
            for tb in text_blocks[1:]:
                right_p.extend(tb.get("paragraphs", []))
            _place_text_box(left_p, (sl, st, col_w, sh), bullet=True)
            _place_text_box(right_p, (sl + col_w + gutter, st, col_w, sh), bullet=True)
        elif flat_paras:
            mid = max(1, (len(flat_paras) + 1) // 2)
            _place_text_box(flat_paras[:mid], (sl, st, col_w, sh), bullet=True)
            _place_text_box(flat_paras[mid:], (sl + col_w + gutter, st, col_w, sh), bullet=True)

    elif archetype == "table" and slide_spec.get("tables"):
        tables_list = slide_spec["tables"]
        cur_y = st
        rem_h = sh
        if flat_paras:
            txt_h = min(sh * 0.28, 1.30)
            _place_text_box(flat_paras, (sl, cur_y, sw, txt_h), bullet=True, pref_pt=min(sizes["body"], 14.0))
            cur_y += txt_h + 0.14
            rem_h = max(1.4, (st + sh) - cur_y)

        if resolved_images:
            gutter = 0.24
            tbl_w = (sw - gutter) * 0.56
            img_w = (sw - gutter) - tbl_w
            t_res = _place_native_table(slide, tables_list[0], (sl, cur_y, tbl_w, rem_h), policy, preserve_sem)
            if t_res["placed"]:
                stats["tables_placed"] += 1
                stats["table_cells"] += t_res.get("cells", 0)
            p_res = _place_picture_with_caption(slide, resolved_images[0], (sl + tbl_w + gutter, cur_y, img_w, rem_h), policy)
            if p_res.get("placed"):
                stats["images_placed"] += 1
        elif len(tables_list) == 1:
            t_res = _place_native_table(slide, tables_list[0], (sl, cur_y, sw, rem_h), policy, preserve_sem)
            if t_res["placed"]:
                stats["tables_placed"] += 1
                stats["table_cells"] += t_res.get("cells", 0)
        else:
            gutter = 0.20
            each_h = (rem_h - gutter * (len(tables_list) - 1)) / len(tables_list)
            for t_i, t_item in enumerate(tables_list):
                t_res = _place_native_table(slide, t_item, (sl, cur_y + t_i * (each_h + gutter), sw, each_h), policy, preserve_sem)
                if t_res["placed"]:
                    stats["tables_placed"] += 1
                    stats["table_cells"] += t_res.get("cells", 0)

    elif archetype == "chart" and slide_spec.get("charts"):
        ch_spec = slide_spec["charts"][0]
        if resolved_images:
            gutter = 0.24
            cw = (sw - gutter) / 2.0
            c_res = _place_native_chart_or_fallback(slide, ch_spec, (sl, st, cw, sh), policy)
            p_res = _place_picture_with_caption(slide, resolved_images[0], (sl + cw + gutter, st, cw, sh), policy)
            if p_res.get("placed"):
                stats["images_placed"] += 1
        elif flat_paras and (slide_w / max(slide_h, 1e-6)) >= 1.45:
            gutter = 0.28
            txt_w = sw * 0.40
            ch_w = sw - txt_w - gutter
            _place_text_box(flat_paras, (sl, st, txt_w, sh), bullet=True)
            c_res = _place_native_chart_or_fallback(slide, ch_spec, (sl + txt_w + gutter, st, ch_w, sh), policy)
        elif flat_paras:
            ch_h = sh * 0.60
            c_res = _place_native_chart_or_fallback(slide, ch_spec, (sl, st, sw, ch_h), policy)
            _place_text_box(flat_paras, (sl, st + ch_h + 0.14, sw, sh - ch_h - 0.14), bullet=True)
        else:
            c_res = _place_native_chart_or_fallback(slide, ch_spec, (sl, st, sw, sh), policy)
        if c_res["placed"]:
            stats["charts_placed"] += 1

    elif archetype in ("figure_content", "figure_right", "figure_left", "figure_top") and resolved_images:
        im0 = resolved_images[0]
        img_ar = float(im0.get("aspect_ratio") or (float(im0.get("natural_w") or 4) / max(float(im0.get("natural_h") or 3), 1.0)))
        if not flat_paras:
            # Image fills full safe box cleanly
            p_res = _place_picture_with_caption(slide, im0, (sl, st, sw, sh), policy)
            if p_res.get("placed"):
                stats["images_placed"] += 1
        elif archetype == "figure_top" or img_ar > 2.25:
            img_h = sh * 0.58
            p_res = _place_picture_with_caption(slide, im0, (sl, st, sw, img_h), policy)
            if p_res.get("placed"):
                stats["images_placed"] += 1
            _place_text_box(flat_paras, (sl, st + img_h + 0.14, sw, sh - img_h - 0.14), bullet=True)
        else:
            gutter = 0.28
            # In 16:9 widescreen, generous horizontal split; in 4:3, keep text readable
            txt_frac = 0.45 if (slide_w / max(slide_h, 1e-6)) >= 1.50 else 0.47
            txt_w = (sw - gutter) * txt_frac
            img_w = (sw - gutter) - txt_w
            if archetype == "figure_left":
                p_res = _place_picture_with_caption(slide, im0, (sl, st, img_w, sh), policy)
                _place_text_box(flat_paras, (sl + img_w + gutter, st, txt_w, sh), bullet=True)
            else:
                _place_text_box(flat_paras, (sl, st, txt_w, sh), bullet=True)
                p_res = _place_picture_with_caption(slide, im0, (sl + txt_w + gutter, st, img_w, sh), policy)
            if p_res.get("placed"):
                stats["images_placed"] += 1

    elif archetype == "multi_figure" and resolved_images:
        n_img = len(resolved_images)
        gutter = 0.24
        # Optional brief text band at bottom if source slide had notes/bullets alongside multiple images
        avail_h = sh
        if flat_paras:
            txt_h = min(1.15, sh * 0.24)
            _place_text_box(flat_paras, (sl, st + sh - txt_h, sw, txt_h), bullet=True, pref_pt=min(sizes["body"], 13.5))
            avail_h = max(1.6, sh - txt_h - 0.14)

        if n_img == 2:
            cw = (sw - gutter) / 2.0
            for idx, im in enumerate(resolved_images[:2]):
                p_res = _place_picture_with_caption(slide, im, (sl + idx * (cw + gutter), st, cw, avail_h), policy)
                if p_res.get("placed"):
                    stats["images_placed"] += 1
        elif n_img == 3 and (slide_w / max(slide_h, 1e-6)) >= 1.50:
            cw = (sw - 2 * gutter) / 3.0
            for idx, im in enumerate(resolved_images[:3]):
                p_res = _place_picture_with_caption(slide, im, (sl + idx * (cw + gutter), st, cw, avail_h), policy)
                if p_res.get("placed"):
                    stats["images_placed"] += 1
        else:
            # 2x2 grid (supports 3 or 4+ images cleanly)
            cols = 2
            rows = int(math.ceil(n_img / cols))
            cw = (sw - gutter) / cols
            ch = (avail_h - gutter * (rows - 1)) / rows
            for idx, im in enumerate(resolved_images):
                r_i, c_i = divmod(idx, cols)
                p_res = _place_picture_with_caption(slide, im, (sl + c_i * (cw + gutter), st + r_i * (ch + gutter), cw, ch), policy)
                if p_res.get("placed"):
                    stats["images_placed"] += 1

    else:
        # Default bullets / content slide (also render any extra tables/images cleanly if present!)
        cur_y = st
        rem_h = sh
        if flat_paras:
            t_h = rem_h if (not resolved_images and not slide_spec.get("tables")) else rem_h * 0.48
            _place_text_box(flat_paras, (sl, cur_y, sw, t_h), bullet=True)
            cur_y += t_h + 0.14
            rem_h = max(1.0, (st + sh) - cur_y)
        if slide_spec.get("tables"):
            t_res = _place_native_table(slide, slide_spec["tables"][0], (sl, cur_y, sw, rem_h), policy, preserve_sem)
            if t_res["placed"]:
                stats["tables_placed"] += 1
                stats["table_cells"] += t_res.get("cells", 0)
        elif resolved_images:
            p_res = _place_picture_with_caption(slide, resolved_images[0], (sl, cur_y, sw, rem_h), policy)
            if p_res.get("placed"):
                stats["images_placed"] += 1

    # Remove every unused body placeholder so "Click to add text" NEVER survives
    cleaned = chrome["placeholders_cleaned"]
    for ph in body_phs:
        if ph.shape_id not in used_body_phs:
            _remove_shape(ph)
            cleaned += 1

    # Write speaker notes cleanly
    notes_str = _format_speaker_notes(slide_spec.get("speaker_notes"))
    if notes_str:
        try:
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = notes_str
        except Exception:
            warnings.append(f"Slide {slide_num}: failed to write speaker notes.")

    return {
        "slide_number": slide_num,
        "source_slide_number": slide_spec.get("source_slide_number"),
        "title": slide_spec.get("title", ""),
        "archetype": archetype,
        "target_layout_index": layout_info["index"],
        "target_layout_name": layout_info["name"],
        "reused_title_placeholder": chrome["reused_title_ph"],
        "reused_body_placeholders": len(used_body_phs),
        "unused_placeholders_cleaned": cleaned,
        "footer_applied": chrome["footer_applied"],
        "slide_number_applied": chrome["slide_num_applied"],
        "safe_content_box_in": list(safe_box),
        "obstacles_avoided": len(layout_info.get("obstacle_rects", [])),
        "has_speaker_notes": bool(notes_str),
        "speaker_notes_text": notes_str,
        "evidence": slide_spec.get("evidence", []),
        **stats,
        "warnings": warnings,
    }


def _merge_ir_with_plan(
    source_ir: Optional[Dict[str, Any]],
    plan: Optional[Dict[str, Any]],
    mode: str,
) -> List[Dict[str, Any]]:
    """Build ordered list of unified slide specs from source IR and/or adaptation_plan.json."""
    specs: List[Dict[str, Any]] = []

    if mode == "migrate":
        if source_ir is None:
            raise ValueError("migrate mode requires --source-deck.")
        overrides_by_src: Dict[int, Dict[str, Any]] = {}
        if plan and isinstance(plan.get("slide_overrides"), list):
            for ov in plan["slide_overrides"]:
                if "source_slide_number" in ov:
                    overrides_by_src[int(ov["source_slide_number"])] = ov

        for s_ir in source_ir["slides"]:
            src_num = int(s_ir["source_slide_number"])
            ov = overrides_by_src.get(src_num, {})
            if ov.get("skip"):
                continue
            spec = dict(s_ir)
            if "title" in ov:
                spec["title"] = ov["title"]
            if "subtitle" in ov:
                spec["subtitle"] = ov["subtitle"]
            if "archetype" in ov or "layout" in ov:
                spec["archetype"] = ov.get("archetype") or ov.get("layout")
            if "bullets" in ov:
                spec["text_blocks"] = [{"paragraphs": _normalize_plan_bullets(ov["bullets"])}]
            if "columns" in ov:
                spec["columns"] = ov["columns"]
            if "table" in ov:
                spec["tables"] = [ov["table"]]
            if "chart" in ov and isinstance(ov["chart"], dict):
                spec["charts"] = [ov["chart"]]
            elif "charts" in ov and isinstance(ov["charts"], list):
                spec["charts"] = ov["charts"]
            if "figures" in ov:
                spec["images"] = ov["figures"]
            if "flow_steps" in ov:
                spec["flow_steps"] = ov["flow_steps"]
            if "kpis" in ov:
                spec["kpis"] = ov["kpis"]
            if "takeaway" in ov:
                spec["takeaway"] = ov["takeaway"]
            if "speaker_notes" in ov:
                spec["speaker_notes"] = ov["speaker_notes"]
            if "footer_text" in ov:
                spec["footer_text"] = ov["footer_text"]
            spec["evidence"] = ov.get("evidence") or [
                {
                    "label": f"Source Slide {src_num}",
                    "section": f"Original Deck Slide {src_num} ({s_ir.get('source_layout', 'unknown')})",
                    "page": src_num,
                    "attribution": "source_deck",
                }
            ]
            specs.append(spec)

        # Optional extra slides (e.g. split overflow or appended limitations slide)
        if plan and isinstance(plan.get("extra_slides"), list):
            for es in plan["extra_slides"]:
                specs.append(_plan_slide_to_spec(es))
    else:
        # build mode from adaptation_plan.json
        if not plan or not isinstance(plan.get("slides"), list):
            raise ValueError("build mode requires --plan with a non-empty 'slides' array.")
        for ps in plan["slides"]:
            specs.append(_plan_slide_to_spec(ps))

    return specs


def _plan_slide_to_spec(ps: Dict[str, Any]) -> Dict[str, Any]:
    explicit_arch = ps.get("archetype") or ps.get("layout")
    arch = explicit_arch or ("chart" if (ps.get("chart") or ps.get("charts")) else "bullets")
    if arch == "two_figures":
        arch = "multi_figure"
    text_blocks = []
    if ps.get("bullets"):
        text_blocks.append({"paragraphs": _normalize_plan_bullets(ps["bullets"])})
    elif ps.get("paragraphs"):
        text_blocks.append({"paragraphs": _normalize_plan_bullets(ps["paragraphs"])})

    tables = []
    if ps.get("table"):
        tables.append(ps["table"])

    images = []
    if ps.get("figures"):
        images.extend(ps["figures"])
    elif ps.get("figure"):
        images.append(ps["figure"])

    charts = []
    if isinstance(ps.get("charts"), list) and ps["charts"]:
        charts.extend(ps["charts"])
    elif isinstance(ps.get("chart"), dict):
        charts.append(ps["chart"])

    return {
        "source_slide_number": ps.get("source_slide_number"),
        "archetype": arch,
        "title": ps.get("title", ""),
        "subtitle": ps.get("subtitle", ""),
        "text_blocks": text_blocks,
        "columns": ps.get("columns"),
        "tables": tables,
        "images": images,
        "charts": charts,
        "flow_steps": ps.get("flow_steps"),
        "kpis": ps.get("kpis"),
        "takeaway": ps.get("takeaway"),
        "speaker_notes": ps.get("speaker_notes"),
        "footer_text": ps.get("footer_text"),
        "evidence": ps.get("evidence", []),
    }


def _render_evidence_md(ev_map: Dict[str, Any]) -> str:
    lines = [
        "# Page-Level Evidence & Template Adaptation Map",
        "",
        f"- **Mode**: `{ev_map.get('mode')}`",
        f"- **Target Template**: `{ev_map.get('template_path')}`",
    ]
    if ev_map.get("source_deck_path"):
        lines.append(f"- **Source Deck**: `{ev_map.get('source_deck_path')}`")
    if ev_map.get("source_pdf"):
        lines.append(f"- **Source Paper PDF**: `{ev_map.get('source_pdf')}`")
    lines.extend(["", "| Slide | Title | Target Layout | Evidence / Provenance |", "|---:|---|---|---|"])
    for sl in ev_map.get("slides", []):
        ev_str = "; ".join(
            f"{it.get('label', 'ref')} (p.{it.get('page', '?')}, {it.get('section', '')})"
            for it in sl.get("evidence_items", [])
        ) or "(cover/divider)"
        t_clean = str(sl.get("title", "")).replace("|", "/")
        lines.append(f"| {sl['slide_number']} | {t_clean} | {sl.get('target_layout_name', '')} | {ev_str.replace('|', '/')} |")
    lines.append("")
    return "\n".join(lines)


def _render_notes_md(slide_records: Sequence[Dict[str, Any]]) -> str:
    lines = ["# Presenter Speaker Notes", ""]
    for sr in slide_records:
        lines.append(f"## Slide {sr['slide_number']}: {sr['title'] or '(Untitled)'}")
        lines.append("")
        lines.append(sr.get("speaker_notes_text") or "*(No speaker notes on this slide.)*")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate a source .pptx deck or build a structured plan onto a real target .pptx template."
    )
    parser.add_argument("--mode", choices=["auto", "migrate", "build"], default="auto", help="Execution mode (default: auto).")
    parser.add_argument("--template", type=str, required=True, help="Path to target .pptx template.")
    parser.add_argument("--source-deck", type=str, default=None, help="Path to source/starting .pptx deck (for migrate mode).")
    parser.add_argument("--plan", type=str, default=None, help="Path to adaptation_plan.json (required for build mode; optional overrides for migrate mode).")
    parser.add_argument("--assets-manifest", type=str, default=None, help="Optional assets_manifest.json from extract_figures.py.")
    parser.add_argument("--footer-text", type=str, default=None, help="Optional uniform footer text across content slides.")
    parser.add_argument("--no-slide-numbers", action="store_true", help="Disable automatic slide numbering.")
    parser.add_argument("--out-pptx", type=str, required=True, help="Output path for adapted editable .pptx.")
    parser.add_argument("--out-migration-map", type=str, default=None, help="Output path for migration_map.json.")
    parser.add_argument("--out-evidence-json", type=str, default=None, help="Output path for evidence_map.json.")
    parser.add_argument("--out-evidence-md", type=str, default=None, help="Output path for evidence_map.md.")
    parser.add_argument("--out-notes-md", type=str, default=None, help="Output path for speaker_notes.md.")
    parser.add_argument("--out-manifest", type=str, default=None, help="Output path for adaptation_manifest.json.")
    args = parser.parse_args()

    from pptx import Presentation  # type: ignore

    template_path = Path(args.template)
    if not template_path.exists():
        print(f"[adapt] ERROR: template not found: {template_path}", file=sys.stderr)
        return 2

    plan = _normalize_plan_shorthand(load_json(args.plan)) if (args.plan and Path(args.plan).exists()) else None
    source_deck_path = Path(args.source_deck) if args.source_deck else None
    if source_deck_path is None and plan and plan.get("source_deck"):
        cand = Path(plan["source_deck"])
        if cand.exists():
            source_deck_path = cand

    mode = args.mode
    if mode == "auto":
        if plan and plan.get("mode") in ("migrate", "build"):
            mode = plan["mode"]
        elif source_deck_path is not None:
            mode = "migrate"
        else:
            mode = "build"

    installed_fonts = discover_system_fonts()
    template_info = analyze_template_pptx(template_path, installed_fonts)
    if template_info.get("status") != "ok":
        print(f"[adapt] ERROR: target template invalid: {template_info.get('error')}", file=sys.stderr)
        return 2

    source_ir: Optional[Dict[str, Any]] = None
    if mode == "migrate":
        if source_deck_path is None or not source_deck_path.exists():
            print(f"[adapt] ERROR: migrate mode requires existing --source-deck.", file=sys.stderr)
            return 2
        try:
            source_ir = extract_source_deck_ir(source_deck_path)
        except Exception as exc:
            print(f"[adapt] ERROR: failed to read source deck: {exc}", file=sys.stderr)
            return 2

    assets_by_id: Dict[str, Dict[str, Any]] = {}
    if args.assets_manifest and Path(args.assets_manifest).exists():
        am = load_json(args.assets_manifest)
        for a in am.get("assets", []):
            if a.get("status") == "ok" and a.get("id"):
                assets_by_id[a["id"]] = a

    global_opts: Dict[str, Any] = dict((plan or {}).get("global_options", {}))
    if args.footer_text is not None:
        global_opts["footer_text"] = args.footer_text
    if args.no_slide_numbers:
        global_opts["show_slide_number"] = False
    elif "show_slide_number" not in global_opts:
        global_opts["show_slide_number"] = True

    slide_specs = _merge_ir_with_plan(source_ir, plan, mode)
    if not slide_specs:
        print("[adapt] ERROR: zero slides to render.", file=sys.stderr)
        return 2

    # Detect if CJK typography slot (a:ea) is required
    deck_has_cjk = bool(source_ir and source_ir.get("contains_cjk"))
    if not deck_has_cjk:
        for sp in slide_specs:
            if contains_cjk(sp.get("title", "")) or contains_cjk(sp.get("subtitle", "")) or contains_cjk(_format_speaker_notes(sp.get("speaker_notes"))):
                deck_has_cjk = True
                break
            for tb in sp.get("text_blocks", []):
                if contains_cjk(tb.get("full_text", "")) or any(contains_cjk(p.get("text", "")) for p in tb.get("paragraphs", [])):
                    deck_has_cjk = True
                    break
            if deck_has_cjk:
                break

    policy = _build_theme_policy(template_info, installed_fonts, deck_has_cjk, global_opts)

    # Open target template (.pptx or .potx) as the real base presentation & strip demo slides
    prs = load_presentation_safe(template_path)
    demo_removed = _clear_existing_slides(prs)

    change_records: List[Dict[str, Any]] = []
    if demo_removed > 0:
        change_records.append(
            {
                "slide": 0,
                "action": "template_demo_slides_cleared",
                "detail": f"Removed {demo_removed} pre-populated demo slide(s) from template while preserving all slide masters, layouts, theme, and logos.",
            }
        )
    if source_ir is not None:
        change_records.append(
            {
                "slide": 0,
                "action": "aspect_ratio_reflow_configured",
                "detail": (
                    f"Migrated from {source_ir['width_in']}x{source_ir['height_in']} in to "
                    f"{template_info['width_in']}x{template_info['height_in']} in ({template_info['aspect_label']}) "
                    f"with real target master/layout inheritance."
                ),
            }
        )
    change_records.append(
        {
            "slide": 0,
            "action": "typography_and_theme_normalized",
            "detail": (
                f"Normalized fonts to Latin=({policy['fonts']['title_latin']} / {policy['fonts']['body_latin']}), "
                f"EA=({policy['fonts']['title_ea']} / {policy['fonts']['body_ea']}) and WCAG-checked target theme palette."
            ),
        }
    )

    slide_records: List[Dict[str, Any]] = []
    all_warnings: List[str] = []
    total_slides = len(slide_specs)

    for idx, spec in enumerate(slide_specs, start=1):
        rec = _render_one_slide(
            prs=prs,
            slide_spec=spec,
            slide_num=idx,
            total_slides=total_slides,
            template_info=template_info,
            policy=policy,
            global_opts=global_opts,
            assets_by_id=assets_by_id,
        )
        slide_records.append(rec)
        all_warnings.extend(rec.get("warnings", []))
        change_records.append(
            {
                "slide": idx,
                "action": "slide_adapted_to_template",
                "source_slide": rec.get("source_slide_number"),
                "target_layout": rec["target_layout_name"],
                "archetype": rec["archetype"],
                "detail": (
                    f"Mapped to layout '{rec['target_layout_name']}' (title_ph={rec['reused_title_placeholder']}, "
                    f"body_phs={rec['reused_body_placeholders']}, cleaned_unused={rec['unused_placeholders_cleaned']}, "
                    f"obstacles_avoided={rec['obstacles_avoided']}, imgs={rec['images_placed']}, "
                    f"tables={rec['tables_placed']}, charts={rec['charts_placed']})."
                ),
            }
        )

    out_pptx = Path(args.out_pptx)
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))

    # Build evidence_map.json
    ev_slides = []
    for sr in slide_records:
        ev_slides.append(
            {
                "slide_number": sr["slide_number"],
                "source_slide_number": sr.get("source_slide_number"),
                "title": sr["title"],
                "archetype": sr["archetype"],
                "target_layout_name": sr["target_layout_name"],
                "evidence_items": sr.get("evidence", []),
            }
        )
    evidence_map = {
        "schema_version": "1.0",
        "mode": mode,
        "template_path": str(template_path),
        "source_deck_path": str(source_deck_path) if source_deck_path else None,
        "source_pdf": (plan or {}).get("source_pdf"),
        "slides": ev_slides,
    }

    out_ev_json = Path(args.out_evidence_json) if args.out_evidence_json else out_pptx.with_name("evidence_map.json")
    out_ev_md = Path(args.out_evidence_md) if args.out_evidence_md else out_pptx.with_name("evidence_map.md")
    out_notes_md = Path(args.out_notes_md) if args.out_notes_md else out_pptx.with_name("speaker_notes.md")
    out_mig_map = Path(args.out_migration_map) if args.out_migration_map else out_pptx.with_name("migration_map.json")
    out_manifest = Path(args.out_manifest) if args.out_manifest else out_pptx.with_name("adaptation_manifest.json")

    save_json(out_ev_json, evidence_map)
    save_text(out_ev_md, _render_evidence_md(evidence_map))
    save_text(out_notes_md, _render_notes_md(slide_records))

    migration_map = {
        "schema_version": "1.0",
        "mode": mode,
        "source_deck_path": str(source_deck_path) if source_deck_path else None,
        "template_path": str(template_path),
        "source_dimensions_in": [source_ir["width_in"], source_ir["height_in"]] if source_ir else None,
        "target_dimensions_in": [template_info["width_in"], template_info["height_in"]],
        "target_aspect_label": template_info["aspect_label"],
        "slides": [
            {k: v for k, v in sr.items() if k != "speaker_notes_text"}
            for sr in slide_records
        ],
    }
    save_json(out_mig_map, migration_map)

    manifest = {
        "schema_version": "1.0",
        "mode": mode,
        "output_pptx": str(out_pptx),
        "template_path": str(template_path),
        "source_deck_path": str(source_deck_path) if source_deck_path else None,
        "source_pdf": (plan or {}).get("source_pdf"),
        "slide_count": total_slides,
        "deck_has_cjk": deck_has_cjk,
        "theme_palette_applied": policy["colors_hex"],
        "fonts_applied": policy["fonts"],
        "font_audit": policy["font_audit"],
        "typographic_ladder_pt": policy["sizes_pt"],
        "migration_map_json": str(out_mig_map),
        "evidence_map_json": str(out_ev_json),
        "evidence_map_md": str(out_ev_md),
        "speaker_notes_md": str(out_notes_md),
        "warnings": all_warnings,
        "change_records": change_records,
    }
    save_json(out_manifest, manifest)

    print(
        f"[adapt] mode={mode} | slides={total_slides} | target={template_info['aspect_label']} "
        f"({template_info['width_in']}x{template_info['height_in']} in) | "
        f"fonts={policy['fonts']['body_latin']}/{policy['fonts']['body_ea']} | "
        f"warnings={len(all_warnings)} | out={out_pptx}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
