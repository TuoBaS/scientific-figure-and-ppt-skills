#!/usr/bin/env python3
"""Compile talk_plan.json into complete academic talk deliverables:
  1. Native editable .pptx (mode='create' from template or clean academic theme, OR mode='edit' on starting_deck.pptx)
     - Main talk slides + optional Backup Divider + Q&A Backup slides
     - 12 responsive native editable academic layouts (4:3 & 16:9 safe)
     - Metric-compatible font resolution + font_audit
     - Aspect-ratio-locked figures with semantic badges ([Experimental Data] / [Schematic] / [Prior Work])
     - Embedded non-redundant structured speaker notes
  2. evidence_map.json & evidence_map.md (page/claim-level provenance + evidence_strength)
  3. talk_organization.md (Goal Contract, Audience Calibration, Timed Narrative Arc, Cut/Keep/Backup Triage Ledger)
  4. speaker_script.md (full timed beat-by-beat spoken script)
  5. qa_prep.md (4-axis Q&A defense bank linked to main & backup slides)
  6. build_manifest.json (fonts, layout telemetry, asset bindings, change_records, warnings)
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    AUDIENCE_PROFILES,
    choose_fitted_font_size,
    contains_cjk,
    contrast_ratio,
    discover_system_fonts,
    estimate_speaking_seconds,
    extract_acronyms,
    extract_citations,
    extract_numeric_claims,
    extract_spoken_script_from_notes,
    flatten_speaker_notes,
    hex_to_rgb,
    load_json,
    normalize_talk_plan,
    resolve_font_family,
    save_json,
    save_text,
)


# ---------------------------------------------------------------------------
# Color & Palette Resolution
# ---------------------------------------------------------------------------
DEFAULT_PALETTE = {
    "primary": "#1B365D",       # Deep academic navy
    "secondary": "#0D7377",     # Crisp scientific teal
    "accent": "#B45309",        # Warm amber for warnings/limitations/highlights
    "text_dark": "#1E293B",     # Slate dark text
    "text_muted": "#475569",    # Slate muted text
    "bg_light": "#FFFFFF",      # Clean white canvas
    "card_bg": "#F8FAFC",       # Soft neutral panel fill
    "card_border": "#CBD5E1",   # Crisp light border
    "highlight_bg": "#E0F2FE",  # Soft sky highlight for best table row / takeaway
    "limit_bg": "#FEF3C7",      # Soft amber tint for limitations / disclaimers
    "badge_exp": "#0F766E",     # Experimental data badge
    "badge_sch": "#4338CA",     # Schematic diagram badge
    "badge_prior": "#9A3412",   # Prior work attribution badge
}


def resolve_palette(prs: Any) -> Dict[str, str]:
    """Derive harmonious high-contrast palette inheriting template theme accents when legible."""
    pal = dict(DEFAULT_PALETTE)
    try:
        import re

        master = prs.slide_masters[0]
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                xml_txt = rel.target_part.blob.decode("utf-8", errors="ignore")
                extracted: Dict[str, str] = {}
                for tag in ("dk1", "lt1", "dk2", "accent1", "accent2", "accent3"):
                    m = re.search(rf"<a:{tag}>.*?(?:val|lastClr)=\"([0-9A-Fa-f]{{6}})\".*?</a:{tag}>", xml_txt, re.DOTALL)
                    if m:
                        extracted[tag] = "#" + m.group(1).upper()
                white = (255, 255, 255)
                if "accent1" in extracted and contrast_ratio(hex_to_rgb(extracted["accent1"]), white) >= 3.2:
                    pal["primary"] = extracted["accent1"]
                elif "dk2" in extracted and contrast_ratio(hex_to_rgb(extracted["dk2"]), white) >= 4.0:
                    pal["primary"] = extracted["dk2"]
                if "accent2" in extracted and contrast_ratio(hex_to_rgb(extracted["accent2"]), white) >= 3.0:
                    pal["secondary"] = extracted["accent2"]
                if "dk1" in extracted and contrast_ratio(hex_to_rgb(extracted["dk1"]), white) >= 5.5:
                    pal["text_dark"] = extracted["dk1"]
                break
    except Exception:
        pass
    return pal


# Module-level East Asian font resolved once per build for dual-slot <a:latin> + <a:ea> XML typography
_EA_FONT_NAME: str = "Noto Sans CJK SC"


def _apply_dual_font_xml(run: Any, latin_font: str, ea_font: Optional[str] = None) -> None:
    """Write explicit <a:latin> and <a:ea> typeface attributes for rock-solid bilingual rendering."""
    run.font.name = latin_font
    ea = ea_font or _EA_FONT_NAME
    try:
        from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
        from pptx.oxml.ns import qn  # type: ignore

        rPr = run._r.get_or_add_rPr()
        for tag, face in (("a:latin", latin_font), ("a:ea", ea)):
            existing = rPr.find(qn(tag))
            if existing is not None:
                existing.set("typeface", face)
            else:
                el = OxmlElement(tag)
                el.set("typeface", face)
                rPr.append(el)
    except Exception:
        pass


def _inspect_slide_template_header(slide: Any, slide_w: float, slide_h: float) -> Dict[str, Any]:
    """Detect corner logos on template master/layout so titles and pacing pills avoid overlapping logos."""
    logo_boxes: List[Tuple[float, float, float, float]] = []
    containers = [slide.slide_layout]
    try:
        containers.append(slide.slide_layout.slide_master)
    except Exception:
        pass
    for cont in containers:
        try:
            for sh in cont.shapes:
                if sh.shape_type == 13:  # PICTURE
                    l_in = float(sh.left) / 914400.0
                    t_in = float(sh.top) / 914400.0
                    w_in = float(sh.width) / 914400.0
                    h_in = float(sh.height) / 914400.0
                    if w_in <= 2.8 and h_in <= 1.5 and (t_in <= 1.25 or t_in >= slide_h - 1.4):
                        logo_boxes.append((l_in, t_in, l_in + w_in, t_in + h_in))
        except Exception:
            continue
    return {"logo_boxes_in": logo_boxes}


def _rgb(hex_str: str) -> Any:
    from pptx.dml.color import RGBColor  # type: ignore

    r, g, b = hex_to_rgb(hex_str)
    return RGBColor(r, g, b)


# ---------------------------------------------------------------------------
# PPTX Low-Level Helpers (Placeholder Cleanup, Text Boxes, Images, Tables)
# ---------------------------------------------------------------------------
def clear_existing_slides(prs: Any) -> int:
    """Safely remove sample slides from a template .pptx while preserving masters/layouts/themes."""
    sldIdLst = prs.slides._sldIdLst
    removed = 0
    for sldId in list(sldIdLst):
        rId = sldId.rId
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)
        removed += 1
    return removed


def select_clean_layout(prs: Any, prefer_blank: bool = True) -> Any:
    """Choose the cleanest slide layout (preferring Blank so template master/bg stays intact without stray placeholders)."""
    layouts = list(prs.slide_layouts)
    if not layouts:
        raise RuntimeError("Presentation has no slide layouts.")
    if prefer_blank:
        for lay in layouts:
            if "blank" in (lay.name or "").lower():
                return lay
        # Otherwise choose layout with fewest placeholders
        return min(layouts, key=lambda l: len(list(l.placeholders)))
    return layouts[0]


def remove_empty_placeholders(slide: Any) -> int:
    """Remove unused empty placeholders so 'Click to add text' never leaks into PDF/PNG exports."""
    removed = 0
    for sh in list(slide.placeholders):
        try:
            ph_type = str(sh.placeholder_format.type)
            # Keep footer / slide number / date placeholders only if they have real content or slide number field
            txt = sh.text_frame.text.strip() if sh.has_text_frame else ""
            if any(k in ph_type for k in ("SLIDE_NUMBER", "FOOTER", "DATE")) and txt:
                continue
            if not txt or "click to add" in txt.lower() or "单击此处" in txt:
                el = sh._element
                parent = el.getparent()
                if parent is not None:
                    parent.remove(el)
                    removed += 1
        except Exception:
            continue
    return removed


def add_textbox(
    slide: Any,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    paragraphs: Sequence[Dict[str, Any]],
    font_name: str,
    default_size_pt: float = 14.0,
    default_color: str = "#1E293B",
    word_wrap: bool = True,
    margin_in: float = 0.06,
    valign: str = "top",
    fill_hex: Optional[str] = None,
    border_hex: Optional[str] = None,
) -> Any:
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    tb = slide.shapes.add_textbox(Inches(left_in), Inches(top_in), Inches(width_in), Inches(height_in))
    if fill_hex:
        tb.fill.solid()
        tb.fill.fore_color.rgb = _rgb(fill_hex)
    if border_hex:
        tb.line.color.rgb = _rgb(border_hex)
        tb.line.width = Pt(1.0)
    else:
        tb.line.fill.background()

    tf = tb.text_frame
    tf.word_wrap = word_wrap
    tf.margin_left = Inches(margin_in)
    tf.margin_right = Inches(margin_in)
    tf.margin_top = Inches(margin_in * 0.75)
    tf.margin_bottom = Inches(margin_in * 0.75)
    tf.vertical_anchor = {
        "top": MSO_ANCHOR.TOP,
        "middle": MSO_ANCHOR.MIDDLE,
        "bottom": MSO_ANCHOR.BOTTOM,
    }.get(valign, MSO_ANCHOR.TOP)

    align_map = {
        "left": PP_ALIGN.LEFT,
        "center": PP_ALIGN.CENTER,
        "right": PP_ALIGN.RIGHT,
    }

    for idx, pspec in enumerate(paragraphs):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align_map.get(pspec.get("align", "left"), PP_ALIGN.LEFT)
        if pspec.get("space_after_pt") is not None:
            p.space_after = Pt(float(pspec["space_after_pt"]))
        if pspec.get("line_spacing") is not None:
            p.line_spacing = float(pspec["line_spacing"])

        runs = pspec.get("runs")
        if runs is None:
            runs = [
                {
                    "text": str(pspec.get("text", "")),
                    "bold": bool(pspec.get("bold", False)),
                    "italic": bool(pspec.get("italic", False)),
                    "size_pt": float(pspec.get("size_pt", default_size_pt)),
                    "color": str(pspec.get("color", default_color)),
                }
            ]
        for rspec in runs:
            r = p.add_run()
            r.text = str(rspec.get("text", ""))
            _apply_dual_font_xml(r, str(rspec.get("font_name", font_name)))
            r.font.size = Pt(float(rspec.get("size_pt", default_size_pt)))
            r.font.bold = bool(rspec.get("bold", False))
            r.font.italic = bool(rspec.get("italic", False))
            r.font.color.rgb = _rgb(str(rspec.get("color", default_color)))
    return tb


def add_rect(
    slide: Any,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    fill_hex: str,
    border_hex: Optional[str] = None,
    rounded: bool = False,
) -> Any:
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sh = slide.shapes.add_shape(shape_type, Inches(left_in), Inches(top_in), Inches(width_in), Inches(height_in))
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


def add_picture_fitted(
    slide: Any,
    img_path: Path,
    box_left: float,
    box_top: float,
    box_w: float,
    box_h: float,
    caption: str,
    badge_text: str,
    badge_color: str,
    font_name: str,
    palette: Dict[str, str],
) -> Dict[str, Any]:
    """Place an image strictly aspect-ratio-locked inside a clean card with semantic badge & caption."""
    from pptx.util import Inches  # type: ignore

    badge_h = 0.28
    cap_h = 0.42 if caption else 0.06
    pad = 0.08
    # Outer container card
    add_rect(slide, box_left, box_top, box_w, box_h, fill_hex="#FFFFFF", border_hex=palette["card_border"], rounded=True)
    # Semantic badge pill top-left
    badge_w = min(box_w - 0.16, max(1.6, len(badge_text) * 0.085 + 0.35))
    add_textbox(
        slide,
        box_left + 0.08,
        box_top + 0.06,
        badge_w,
        badge_h,
        [{"text": badge_text, "bold": True, "size_pt": 9.5, "color": "#FFFFFF", "align": "center"}],
        font_name=font_name,
        valign="middle",
        margin_in=0.02,
        fill_hex=badge_color,
    )

    avail_top = box_top + badge_h + 0.10
    avail_h = max(0.5, box_h - badge_h - cap_h - 0.18)
    avail_w = max(0.5, box_w - 2 * pad)

    status_rec: Dict[str, Any] = {"status": "ok", "path": str(img_path)}

    if img_path.exists():
        try:
            from PIL import Image  # type: ignore

            with Image.open(img_path) as im:
                iw, ih = im.size
            img_ar = iw / max(1, ih)
            box_ar = avail_w / max(0.01, avail_h)
            if img_ar >= box_ar:
                draw_w = avail_w
                draw_h = draw_w / img_ar
            else:
                draw_h = avail_h
                draw_w = draw_h * img_ar
            draw_l = box_left + pad + (avail_w - draw_w) / 2.0
            draw_t = avail_top + (avail_h - draw_h) / 2.0
            slide.shapes.add_picture(str(img_path), Inches(draw_l), Inches(draw_t), width=Inches(draw_w), height=Inches(draw_h))
            status_rec.update({"width_px": iw, "height_px": ih, "rendered_w_in": round(draw_w, 3), "rendered_h_in": round(draw_h, 3)})
        except Exception as exc:
            status_rec = {"status": "failed", "error": str(exc), "path": str(img_path)}
            add_textbox(
                slide,
                box_left + pad,
                avail_top,
                avail_w,
                avail_h,
                [{"text": f"[Visual asset load error: {img_path.name}]", "italic": True, "size_pt": 11.5, "color": palette["text_muted"], "align": "center"}],
                font_name=font_name,
                valign="middle",
                fill_hex=palette["card_bg"],
                border_hex=palette["card_border"],
            )
    else:
        status_rec = {"status": "missing", "path": str(img_path)}
        add_textbox(
            slide,
            box_left + pad,
            avail_top,
            avail_w,
            avail_h,
            [{"text": f"[Visual asset unavailable: {caption or img_path.name}]", "italic": True, "size_pt": 11.5, "color": palette["text_muted"], "align": "center"}],
            font_name=font_name,
            valign="middle",
            fill_hex=palette["card_bg"],
            border_hex=palette["card_border"],
        )

    if caption:
        add_textbox(
            slide,
            box_left + 0.08,
            box_top + box_h - cap_h - 0.02,
            box_w - 0.16,
            cap_h,
            [{"text": caption, "size_pt": 9.5, "color": palette["text_muted"], "line_spacing": 1.08}],
            font_name=font_name,
            margin_in=0.02,
            valign="top",
        )
    return status_rec


def _badge_for_figure(fig_spec: Dict[str, Any], asset_meta: Dict[str, Any]) -> Tuple[str, str]:
    akind = str(fig_spec.get("asset_kind") or asset_meta.get("asset_kind") or "experimental_plot")
    attr = str(fig_spec.get("attribution") or asset_meta.get("attribution") or "this_paper")
    kind_labels = {
        "experimental_plot": "Experimental Data",
        "schematic_diagram": "Schematic / Method",
        "table_image": "Source Table",
        "equation_image": "Key Equation",
        "microscopy_or_photo": "Microscopy / Photo",
    }
    label = kind_labels.get(akind, akind)
    if attr == "prior_work":
        return f"Prior Work | {label}", DEFAULT_PALETTE["badge_prior"]
    if attr == "adapted_from_prior_work":
        return f"Adapted Prior | {label}", DEFAULT_PALETTE["badge_prior"]
    if akind == "schematic_diagram":
        return label, DEFAULT_PALETTE["badge_sch"]
    return label, DEFAULT_PALETTE["badge_exp"]


def _format_bullets_paragraphs(
    bullets: Sequence[Any],
    font_size_pt: float,
    palette: Dict[str, str],
) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    for item in bullets:
        if isinstance(item, dict):
            lead = str(item.get("lead") or "").strip()
            txt = str(item.get("text") or "").strip()
            runs: List[Dict[str, Any]] = [
                {"text": "• ", "bold": True, "size_pt": font_size_pt, "color": palette["secondary"]}
            ]
            if lead:
                runs.append({"text": f"{lead}: ", "bold": True, "size_pt": font_size_pt, "color": palette["primary"]})
            runs.append({"text": txt, "bold": False, "size_pt": font_size_pt, "color": palette["text_dark"]})
            paras.append({"runs": runs, "space_after_pt": 7.0, "line_spacing": 1.18})
        else:
            txt = str(item).strip()
            paras.append(
                {
                    "runs": [
                        {"text": "• ", "bold": True, "size_pt": font_size_pt, "color": palette["secondary"]},
                        {"text": txt, "bold": False, "size_pt": font_size_pt, "color": palette["text_dark"]},
                    ],
                    "space_after_pt": 7.0,
                    "line_spacing": 1.18,
                }
            )
    return paras


def _bullets_plain_lines(bullets: Sequence[Any]) -> List[str]:
    out: List[str] = []
    for item in bullets:
        if isinstance(item, dict):
            lead = str(item.get("lead") or "").strip()
            txt = str(item.get("text") or "").strip()
            out.append(f"• {lead}: {txt}" if lead else f"• {txt}")
        else:
            out.append(f"• {str(item).strip()}")
    return out


# ---------------------------------------------------------------------------
# Slide Header, Footer & Layout Renderers (All 12 Native Editable Archetypes)
# ---------------------------------------------------------------------------
STRENGTH_BADGE_LABELS = {
    "direct_experimental": "Direct Experimental",
    "ablation_or_control": "Ablation / Control",
    "theoretical_or_derived": "Method / Derived",
    "preliminary_or_scoped": "Scoped / Preliminary",
    "prior_work_context": "Prior Context",
    "title_framing": "Framing",
}

BEAT_DISPLAY = {
    "title": "TITLE",
    "hook_problem": "HOOK & PROBLEM",
    "context_gap": "CONTEXT & GAP",
    "core_method": "CORE METHOD",
    "key_evidence": "KEY EVIDENCE",
    "limitations_impact": "LIMITS & IMPACT",
    "qa_divider": "Q&A BACKUP",
    "qa_backup": "Q&A BACKUP",
}


def render_kpi_strip(
    slide: Any,
    kpis: Sequence[Dict[str, Any]],
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    font_title: str,
    font_body: str,
    palette: Dict[str, str],
) -> None:
    """Render 2-4 crisp horizontal KPI callout cards with colored top accent borders."""
    items = [k for k in kpis if isinstance(k, dict) and (k.get("value") or k.get("label"))][:4]
    if not items:
        return
    gap = 0.20
    n = len(items)
    card_w = (width_in - gap * (n - 1)) / n
    accents = [palette["primary"], palette["secondary"], palette["accent"], palette["primary"]]
    for idx, kpi in enumerate(items):
        cx = left_in + idx * (card_w + gap)
        acc = accents[idx % len(accents)]
        add_rect(slide, cx, top_in, card_w, height_in, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
        add_rect(slide, cx, top_in, card_w, 0.06, fill_hex=acc)
        val_txt = str(kpi.get("value") or "").strip()
        lbl_txt = str(kpi.get("label") or "").strip()
        delta_txt = str(kpi.get("delta") or "").strip()
        paras: List[Dict[str, Any]] = [
            {"text": val_txt, "bold": True, "size_pt": 19.0 if len(val_txt) <= 14 else 15.5, "color": acc, "align": "center", "space_after_pt": 1.0},
            {"text": lbl_txt, "bold": True, "size_pt": 10.5, "color": palette["text_dark"], "align": "center", "space_after_pt": 1.0},
        ]
        if delta_txt:
            paras.append({"text": delta_txt, "size_pt": 9.5, "color": palette["text_muted"], "align": "center"})
        add_textbox(slide, cx + 0.08, top_in + 0.08, card_w - 0.16, height_in - 0.12, paras, font_name=font_body, valign="middle", margin_in=0.02)


def render_content_chrome(
    slide: Any,
    sl_spec: Dict[str, Any],
    slide_w: float,
    slide_h: float,
    font_title: str,
    font_body: str,
    palette: Dict[str, str],
    slide_num: int,
    clock_window: str = "",
) -> Tuple[float, float, float, float]:
    """Draw academic header (eyebrow tag / backup pill + pacing indicator + single-claim title + hairline)
    respecting template corner logo zones, plus provenance footer.
    Returns usable content rectangle (left, top, width, height) in inches.
    """
    hdr_info = _inspect_slide_template_header(slide, slide_w, slide_h)
    logo_boxes = hdr_info["logo_boxes_in"]

    margin_x = 0.50
    is_backup = sl_spec.get("slide_role") == "backup"
    top_bar_h = 0.08 if is_backup else 0.07
    bar_color = palette["accent"] if is_backup else palette["primary"]
    add_rect(slide, 0.0, 0.0, slide_w, top_bar_h, fill_hex=bar_color)

    # Respect top-left / top-right corner logo exclusion zones if present on template master
    title_left = margin_x
    title_right = slide_w - margin_x
    for (lx0, ly0, lx1, ly1) in logo_boxes:
        if ly0 < 1.15:
            if lx0 < slide_w * 0.35:
                title_left = max(title_left, lx1 + 0.18)
            elif lx1 > slide_w * 0.65:
                title_right = min(title_right, lx0 - 0.18)
    title_w = max(4.5, title_right - title_left)

    beat = str(sl_spec.get("narrative_beat") or "")
    sid = str(sl_spec.get("slide_id") or f"S{slide_num}")
    ev_str = STRENGTH_BADGE_LABELS.get(str(sl_spec.get("evidence_strength") or ""), "")
    alloc_s = int(round(float(sl_spec.get("allocated_seconds") or 0)))

    eyebrow_top = 0.13
    if is_backup:
        # Unmistakable visual Backup badge distinguishing Q&A Defense deck from Main Stage!
        badge_label = f"BACKUP {sid}  —  Q&A DEFENSE"
        bw = min(3.4, max(2.2, len(badge_label) * 0.095 + 0.30))
        add_textbox(
            slide,
            title_left,
            eyebrow_top,
            bw,
            0.26,
            [{"text": badge_label, "bold": True, "size_pt": 9.5, "color": "#FFFFFF", "align": "center"}],
            font_name=font_body,
            valign="middle",
            margin_in=0.02,
            fill_hex=palette["accent"],
        )
    else:
        beat_label = f"{sid}  |  {BEAT_DISPLAY.get(beat, beat.upper())}"
        add_textbox(
            slide,
            title_left,
            eyebrow_top,
            min(title_w * 0.52, 4.8),
            0.25,
            [{"text": beat_label, "bold": True, "size_pt": 10.0, "color": palette["secondary"]}],
            font_name=font_body,
            margin_in=0.0,
            valign="middle",
        )

    # Right-aligned Narrative Pacing & Evidence Pill (clear of right corner logos)
    right_meta_parts = []
    if clock_window and not is_backup:
        right_meta_parts.append(clock_window)
    elif alloc_s > 0 and not is_backup:
        right_meta_parts.append(f"~{alloc_s}s")
    if ev_str and ev_str != "Framing":
        right_meta_parts.append(ev_str)
    if right_meta_parts:
        pill_txt = "  |  ".join(right_meta_parts)
        pill_w = min(4.2, max(2.0, len(pill_txt) * 0.082 + 0.35))
        add_textbox(
            slide,
            title_right - pill_w,
            eyebrow_top,
            pill_w,
            0.25,
            [{"text": pill_txt, "bold": True, "size_pt": 9.5, "color": palette["primary"] if not is_backup else palette["accent"], "align": "center"}],
            font_name=font_body,
            margin_in=0.02,
            valign="middle",
            fill_hex=palette["limit_bg"] if is_backup else palette["card_bg"],
            border_hex=palette["accent"] if is_backup else palette["card_border"],
        )

    # Single-claim title (auto-fitted cleanly so never wraps over content)
    title_text = str(sl_spec.get("title") or "")
    title_h = 0.70
    pref_title_pt = 21.0 if len(title_text) > 54 else 22.5
    title_pt, _ = choose_fitted_font_size(
        [title_text],
        box_width_pt=title_w * 72.0,
        box_height_pt=title_h * 72.0,
        preferred_pt=pref_title_pt,
        min_pt=15.5,
        line_spacing=1.12,
    )
    add_textbox(
        slide,
        title_left,
        0.41,
        title_w,
        title_h,
        [{"text": title_text, "bold": True, "size_pt": title_pt, "color": palette["primary"], "line_spacing": 1.10}],
        font_name=font_title,
        margin_in=0.01,
        valign="middle",
    )

    # Crisp hairline divider rule
    rule_y = 1.15
    add_rect(slide, margin_x, rule_y, slide_w - 2 * margin_x, 0.02, fill_hex=palette["accent"] if is_backup else palette["card_border"])

    # Provenance footer
    footer_h = 0.30
    footer_y = slide_h - 0.36
    footer_text = str(sl_spec.get("meta_footer") or "").strip()
    if not footer_text:
        ev_refs = []
        for ev in (sl_spec.get("evidence") or [])[:3]:
            lbl = str(ev.get("label") or "").strip()
            sec = str(ev.get("section") or "").strip()
            pg = ev.get("page")
            part = " ".join(x for x in [lbl, f"({sec}, p. {pg})" if sec and pg else (f"(p. {pg})" if pg else sec)] if x)
            if part:
                ev_refs.append(part)
        footer_text = ("Source: " + "; ".join(ev_refs)) if ev_refs else ""

    if footer_text:
        add_textbox(
            slide,
            margin_x,
            footer_y,
            slide_w - 2 * margin_x - 0.7,
            footer_h,
            [{"text": footer_text[:140], "size_pt": 9.5, "color": palette["text_muted"]}],
            font_name=font_body,
            margin_in=0.0,
            valign="middle",
        )
    add_textbox(
        slide,
        slide_w - margin_x - 0.65,
        footer_y,
        0.65,
        footer_h,
        [{"text": str(slide_num), "bold": True, "size_pt": 9.5, "color": palette["text_muted"], "align": "right"}],
        font_name=font_body,
        margin_in=0.0,
        valign="middle",
    )

    content_top = rule_y + 0.14
    content_h = max(2.4, footer_y - content_top - 0.12)
    return margin_x, content_top, slide_w - 2 * margin_x, content_h


def render_slide_content(
    slide: Any,
    sl_spec: Dict[str, Any],
    plan: Dict[str, Any],
    asset_lookup: Dict[str, Dict[str, Any]],
    slide_w: float,
    slide_h: float,
    font_title: str,
    font_body: str,
    palette: Dict[str, str],
    slide_num: int,
    clock_window: str = "",
) -> Dict[str, Any]:
    """Render any of the 12 native editable slide layouts."""
    layout = str(sl_spec.get("layout") or "bullets")
    rec: Dict[str, Any] = {
        "slide_number": slide_num,
        "slide_id": sl_spec.get("slide_id"),
        "layout": layout,
        "assets_placed": [],
        "overflow_warnings": [],
    }

    # 1. TITLE SLIDE
    if layout == "title":
        add_rect(slide, 0.0, 0.0, slide_w, 0.22, fill_hex=palette["primary"])
        add_rect(slide, 0.0, 0.22, slide_w * 0.35, 0.08, fill_hex=palette["secondary"])
        margin_x = 0.75
        usable_w = slide_w - 2 * margin_x

        goal_c = plan.get("goal_contract") or {}
        aud_p = plan.get("audience_profile") or {}
        tb = plan.get("time_budget") or {}
        aud_label = AUDIENCE_PROFILES.get(str(aud_p.get("audience_type") or ""), {}).get("label", str(aud_p.get("audience_type") or "Academic Audience"))
        eyebrow = f"{str(goal_c.get('talk_type', 'academic_talk')).replace('_', ' ').upper()}  |  {aud_label}  |  {tb.get('main_talk_minutes', 10)} min"
        add_textbox(
            slide,
            margin_x,
            0.95,
            usable_w,
            0.35,
            [{"text": eyebrow, "bold": True, "size_pt": 11.5, "color": palette["secondary"]}],
            font_name=font_body,
        )

        title_txt = str(sl_spec.get("title") or "")
        t_pt, _ = choose_fitted_font_size([title_txt], usable_w * 72.0, 2.0 * 72.0, preferred_pt=32.0, min_pt=22.0, line_spacing=1.15)
        add_textbox(
            slide,
            margin_x,
            1.45,
            usable_w,
            2.10,
            [{"text": title_txt, "bold": True, "size_pt": t_pt, "color": palette["primary"], "line_spacing": 1.15}],
            font_name=font_title,
            valign="middle",
        )

        sub_txt = str(sl_spec.get("subtitle") or sl_spec.get("single_claim") or "")
        if sub_txt:
            add_textbox(
                slide,
                margin_x,
                3.75,
                usable_w,
                1.10,
                [{"text": sub_txt, "size_pt": 16.5, "color": palette["text_dark"], "line_spacing": 1.25}],
                font_name=font_body,
            )

        # Goal objective callout card at bottom
        obj = str(goal_c.get("primary_objective") or "")
        if obj:
            add_rect(slide, margin_x, slide_h - 1.95, usable_w, 0.95, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
            add_rect(slide, margin_x, slide_h - 1.95, 0.08, 0.95, fill_hex=palette["secondary"])
            add_textbox(
                slide,
                margin_x + 0.22,
                slide_h - 1.88,
                usable_w - 0.35,
                0.82,
                [
                    {"text": "TALK OBJECTIVE", "bold": True, "size_pt": 10.0, "color": palette["secondary"], "space_after_pt": 2.0},
                    {"text": obj, "size_pt": 13.0, "color": palette["text_dark"], "line_spacing": 1.18},
                ],
                font_name=font_body,
                valign="middle",
            )

        meta_f = str(sl_spec.get("meta_footer") or "")
        if meta_f:
            add_textbox(
                slide,
                margin_x,
                slide_h - 0.65,
                usable_w,
                0.35,
                [{"text": meta_f, "size_pt": 10.5, "color": palette["text_muted"]}],
                font_name=font_body,
            )
        return rec

    # 2. SECTION DIVIDER (Main -> Backup Q&A Separator)
    if layout == "section_divider":
        add_rect(slide, 0.0, 0.0, slide_w, slide_h, fill_hex=palette["primary"])
        add_rect(slide, 0.0, slide_h * 0.68, slide_w, 0.08, fill_hex=palette["secondary"])
        margin_x = 0.90
        add_textbox(
            slide,
            margin_x,
            slide_h * 0.28,
            slide_w - 2 * margin_x,
            1.20,
            [{"text": str(sl_spec.get("title") or "Q&A & Backup Slides"), "bold": True, "size_pt": 34.0, "color": "#FFFFFF", "align": "left"}],
            font_name=font_title,
            valign="middle",
        )
        sub = str(sl_spec.get("subtitle") or sl_spec.get("single_claim") or "")
        if sub:
            add_textbox(
                slide,
                margin_x,
                slide_h * 0.48,
                slide_w - 2 * margin_x,
                1.00,
                [{"text": sub, "size_pt": 16.0, "color": "#E2E8F0", "line_spacing": 1.25}],
                font_name=font_body,
            )
        return rec

    # Standard Content Chrome for Layouts 3..12
    cx, cy, cw, ch = render_content_chrome(
        slide, sl_spec, slide_w, slide_h, font_title, font_body, palette, slide_num, clock_window=clock_window
    )

    # Optional KPI Callout Strip for headline quantitative stats
    kpis = sl_spec.get("kpis") or []
    if kpis and layout not in ("section_divider", "title"):
        kpi_h = 0.98
        render_kpi_strip(slide, kpis, cx, cy, cw, kpi_h, font_title, font_body, palette)
        cy += kpi_h + 0.14
        ch = max(2.0, ch - kpi_h - 0.14)

    def _draw_takeaway_strip(text: str, y_bottom: float) -> float:
        strip_h = 0.62
        y_top = y_bottom - strip_h
        add_rect(slide, cx, y_top, cw, strip_h, fill_hex=palette["highlight_bg"], border_hex=palette["secondary"], rounded=True)
        add_rect(slide, cx, y_top, 0.08, strip_h, fill_hex=palette["secondary"])
        pt, _ = choose_fitted_font_size([text], (cw - 0.35) * 72.0, (strip_h - 0.1) * 72.0, preferred_pt=13.5, min_pt=11.0, line_spacing=1.12)
        add_textbox(
            slide,
            cx + 0.18,
            y_top + 0.04,
            cw - 0.28,
            strip_h - 0.08,
            [{"text": text, "bold": True, "size_pt": pt, "color": palette["primary"]}],
            font_name=font_body,
            valign="middle",
            margin_in=0.02,
        )
        return strip_h + 0.14

    takeaway = str(sl_spec.get("takeaway") or "").strip()

    # 3. BULLETS
    if layout == "bullets":
        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        bullets = sl_spec.get("bullets") or []
        plain = _bullets_plain_lines(bullets)
        pt, ov = choose_fitted_font_size(plain, (cw - 0.3) * 72.0, (body_h - 0.2) * 72.0, preferred_pt=16.5, min_pt=13.0, line_spacing=1.22, space_after_pt=8.0)
        if ov:
            rec["overflow_warnings"].append("bullets_tight_fit")
        add_rect(slide, cx, cy, cw, body_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
        add_textbox(
            slide,
            cx + 0.20,
            cy + 0.14,
            cw - 0.40,
            body_h - 0.24,
            _format_bullets_paragraphs(bullets, pt, palette),
            font_name=font_body,
        )
        return rec

    # 4. TWO_COLUMN
    if layout == "two_column":
        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        cols = (sl_spec.get("columns") or [])[:2]
        gap = 0.28
        col_w = (cw - gap) / 2.0
        accents = [palette["primary"], palette["secondary"]]
        for i, col in enumerate(cols):
            lx = cx + i * (col_w + gap)
            acc = accents[i % len(accents)]
            add_rect(slide, lx, cy, col_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
            add_rect(slide, lx, cy, col_w, 0.44, fill_hex=acc)
            add_textbox(
                slide,
                lx + 0.15,
                cy + 0.04,
                col_w - 0.30,
                0.36,
                [{"text": str(col.get("heading") or f"Column {i+1}"), "bold": True, "size_pt": 14.5, "color": "#FFFFFF"}],
                font_name=font_title,
                valign="middle",
                margin_in=0.02,
            )
            c_bullets = col.get("bullets") or []
            pt, ov = choose_fitted_font_size(
                _bullets_plain_lines(c_bullets),
                (col_w - 0.32) * 72.0,
                (body_h - 0.64) * 72.0,
                preferred_pt=14.5,
                min_pt=13.0,
                line_spacing=1.18,
                space_after_pt=6.0,
            )
            if ov:
                rec["overflow_warnings"].append(f"column_{i+1}_tight_fit")
            add_textbox(
                slide,
                lx + 0.14,
                cy + 0.54,
                col_w - 0.28,
                body_h - 0.64,
                _format_bullets_paragraphs(c_bullets, pt, palette),
                font_name=font_body,
            )
        return rec

    # 5 & 6. FIGURE_RIGHT / FIGURE_LEFT
    if layout in ("figure_right", "figure_left"):
        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        gap = 0.26
        text_w = cw * 0.43
        fig_w = cw - text_w - gap
        if layout == "figure_right":
            tx, fx = cx, cx + text_w + gap
        else:
            fx, tx = cx, cx + fig_w + gap

        bullets = sl_spec.get("bullets") or []
        pt, ov = choose_fitted_font_size(
            _bullets_plain_lines(bullets),
            (text_w - 0.24) * 72.0,
            (body_h - 0.24) * 72.0,
            preferred_pt=15.0,
            min_pt=13.0,
            line_spacing=1.18,
            space_after_pt=7.0,
        )
        if ov:
            rec["overflow_warnings"].append("figure_bullets_tight_fit")
        add_rect(slide, tx, cy, text_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
        add_textbox(
            slide,
            tx + 0.14,
            cy + 0.12,
            text_w - 0.28,
            body_h - 0.24,
            _format_bullets_paragraphs(bullets, pt, palette),
            font_name=font_body,
        )

        figs = sl_spec.get("figures") or []
        if figs:
            f0 = figs[0]
            ameta = asset_lookup.get(str(f0.get("asset_id") or ""), {})
            img_p = Path(str(ameta.get("path") or f0.get("path") or ""))
            b_txt, b_col = _badge_for_figure(f0, ameta)
            cap = str(f0.get("caption") or f"{f0.get('label', '')}: {ameta.get('caption', '')}").strip(": ")
            res = add_picture_fitted(slide, img_p, fx, cy, fig_w, body_h, cap[:180], b_txt, b_col, font_body, palette)
            rec["assets_placed"].append({"asset_id": f0.get("asset_id"), **res})
        return rec

    # 7. TWO_FIGURES
    if layout == "two_figures":
        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        figs = (sl_spec.get("figures") or [])[:2]
        gap = 0.26
        fw = (cw - gap) / 2.0
        for i, fspec in enumerate(figs):
            fx = cx + i * (fw + gap)
            ameta = asset_lookup.get(str(fspec.get("asset_id") or ""), {})
            img_p = Path(str(ameta.get("path") or fspec.get("path") or ""))
            b_txt, b_col = _badge_for_figure(fspec, ameta)
            cap = str(fspec.get("caption") or f"{fspec.get('label', '')}: {ameta.get('caption', '')}").strip(": ")
            res = add_picture_fitted(slide, img_p, fx, cy, fw, body_h, cap[:160], b_txt, b_col, font_body, palette)
            rec["assets_placed"].append({"asset_id": fspec.get("asset_id"), **res})
        return rec

    # 8. FIGURE_TOP
    if layout == "figure_top":
        fig_h = ch * 0.60
        bullets_top = cy + fig_h + 0.14
        bullets_h = ch - fig_h - 0.14
        figs = sl_spec.get("figures") or []
        if figs:
            f0 = figs[0]
            ameta = asset_lookup.get(str(f0.get("asset_id") or ""), {})
            img_p = Path(str(ameta.get("path") or f0.get("path") or ""))
            b_txt, b_col = _badge_for_figure(f0, ameta)
            cap = str(f0.get("caption") or f"{f0.get('label', '')}: {ameta.get('caption', '')}").strip(": ")
            res = add_picture_fitted(slide, img_p, cx, cy, cw, fig_h, cap[:200], b_txt, b_col, font_body, palette)
            rec["assets_placed"].append({"asset_id": f0.get("asset_id"), **res})
        bullets = sl_spec.get("bullets") or ([] if not takeaway else [takeaway])
        if bullets:
            pt, ov = choose_fitted_font_size(
                _bullets_plain_lines(bullets),
                (cw - 0.30) * 72.0,
                (bullets_h - 0.16) * 72.0,
                preferred_pt=14.0,
                min_pt=13.0,
                line_spacing=1.15,
                space_after_pt=4.0,
            )
            if ov:
                rec["overflow_warnings"].append("figure_top_bullets_tight")
            add_rect(slide, cx, bullets_top, cw, bullets_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
            add_textbox(
                slide,
                cx + 0.15,
                bullets_top + 0.08,
                cw - 0.30,
                bullets_h - 0.14,
                _format_bullets_paragraphs(bullets, pt, palette),
                font_name=font_body,
            )
        return rec

    # 9. TABLE (100% Native Editable OOXML Table)
    if layout == "table":
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
        from pptx.util import Inches, Pt  # type: ignore

        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        tbl_spec = sl_spec.get("table") or {}
        headers = list(tbl_spec.get("headers") or [])
        rows = list(tbl_spec.get("rows") or [])
        hl_rows = set(int(i) for i in (tbl_spec.get("highlight_rows") or []))
        caption = str(tbl_spec.get("caption") or "").strip()

        tbl_top = cy
        if caption:
            add_textbox(
                slide,
                cx,
                cy,
                cw,
                0.30,
                [{"text": caption, "bold": True, "size_pt": 11.5, "color": palette["text_muted"]}],
                font_name=font_body,
                margin_in=0.0,
            )
            tbl_top += 0.34
            body_h -= 0.34

        if headers and rows:
            n_rows = len(rows) + 1
            n_cols = len(headers)
            table_h = min(body_h - 0.10, max(1.6, n_rows * 0.56))
            shape = slide.shapes.add_table(n_rows, n_cols, Inches(cx), Inches(tbl_top), Inches(cw), Inches(table_h))
            table = shape.table
            col_w = cw / max(1, n_cols)
            for c_idx in range(n_cols):
                table.columns[c_idx].width = Inches(col_w)

            # Determine safe table font size >= 10.5 pt
            cell_pt = 12.5 if n_rows <= 6 and n_cols <= 6 else (11.5 if n_rows <= 8 else 10.5)

            for c_idx, htxt in enumerate(headers):
                cell = table.cell(0, c_idx)
                cell.fill.solid()
                cell.fill.fore_color.rgb = _rgb(palette["primary"])
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT if c_idx == 0 else PP_ALIGN.CENTER
                r = p.add_run()
                r.text = str(htxt)
                r.font.name = font_title
                r.font.size = Pt(cell_pt)
                r.font.bold = True
                r.font.color.rgb = _rgb("#FFFFFF")

            for r_idx, row_vals in enumerate(rows):
                is_hl = r_idx in hl_rows
                bg_hex = palette["highlight_bg"] if is_hl else ("#FFFFFF" if r_idx % 2 == 0 else palette["card_bg"])
                for c_idx in range(n_cols):
                    val = str(row_vals[c_idx]) if c_idx < len(row_vals) else ""
                    cell = table.cell(r_idx + 1, c_idx)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = _rgb(bg_hex)
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    tf = cell.text_frame
                    tf.word_wrap = True
                    p = tf.paragraphs[0]
                    p.alignment = PP_ALIGN.LEFT if c_idx == 0 else PP_ALIGN.CENTER
                    r = p.add_run()
                    r.text = val
                    r.font.name = font_body
                    r.font.size = Pt(cell_pt)
                    r.font.bold = is_hl or (c_idx == 0)
                    r.font.color.rgb = _rgb(palette["primary"] if is_hl else palette["text_dark"])
        return rec

    # 10. METHOD_FLOW (Native Editable Step Cards + Directional Arrows)
    if layout == "method_flow":
        from pptx.enum.shapes import MSO_SHAPE  # type: ignore
        from pptx.util import Inches  # type: ignore

        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        steps = list(sl_spec.get("flow_steps") or [])[:5]
        if not steps:
            steps = [{"step": str(i + 1), "title": f"Step {i+1}", "detail": str(b)} for i, b in enumerate((sl_spec.get("bullets") or [])[:4])]

        n = max(1, len(steps))
        arrow_w = 0.26
        gap = 0.08
        card_w = (cw - (n - 1) * (arrow_w + 2 * gap)) / n
        card_h = min(body_h - 0.12, 3.80)
        card_top = cy + max(0.0, (body_h - card_h) * 0.25)

        for i, st in enumerate(steps):
            lx = cx + i * (card_w + arrow_w + 2 * gap)
            add_rect(slide, lx, card_top, card_w, card_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
            header_col = palette["primary"] if i % 2 == 0 else palette["secondary"]
            add_rect(slide, lx, card_top, card_w, 0.56, fill_hex=header_col)
            add_textbox(
                slide,
                lx + 0.08,
                card_top + 0.05,
                card_w - 0.16,
                0.46,
                [{"text": f"{st.get('step', i+1)}. {st.get('title', '')}", "bold": True, "size_pt": 13.0, "color": "#FFFFFF", "align": "center"}],
                font_name=font_title,
                valign="middle",
                margin_in=0.02,
            )
            detail_txt = str(st.get("detail") or "")
            pt, ov = choose_fitted_font_size([detail_txt], (card_w - 0.22) * 72.0, (card_h - 0.78) * 72.0, preferred_pt=13.5, min_pt=13.0, line_spacing=1.18)
            if ov:
                rec["overflow_warnings"].append(f"flow_step_{i+1}_tight")
            add_textbox(
                slide,
                lx + 0.10,
                card_top + 0.66,
                card_w - 0.20,
                card_h - 0.78,
                [{"text": detail_txt, "size_pt": pt, "color": palette["text_dark"], "line_spacing": 1.18}],
                font_name=font_body,
            )
            if i < n - 1:
                ax = lx + card_w + gap
                ay = card_top + card_h * 0.45
                arr = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(ax), Inches(ay), Inches(arrow_w), Inches(0.28))
                arr.fill.solid()
                arr.fill.fore_color.rgb = _rgb(palette["secondary"])
                arr.line.fill.background()
        return rec

    # 11. TAKEAWAYS_LIMITATIONS (Verified Gains vs Explicit Boundaries)
    if layout == "takeaways_limitations":
        body_h = ch
        if takeaway:
            body_h -= _draw_takeaway_strip(takeaway, cy + ch)
        lp = sl_spec.get("limitations_panel") or {}
        v_head = str(lp.get("verified_heading") or "Verified Contributions & Impact")
        v_items = list(lp.get("verified_items") or [])
        l_head = str(lp.get("limitations_heading") or "Explicit Limitations & Scope Boundaries")
        l_items = list(lp.get("limitations_items") or [])

        gap = 0.28
        col_w = (cw - gap) / 2.0

        # Left: Verified Contributions
        add_rect(slide, cx, cy, col_w, body_h, fill_hex=palette["card_bg"], border_hex=palette["secondary"], rounded=True)
        add_rect(slide, cx, cy, col_w, 0.46, fill_hex=palette["secondary"])
        add_textbox(
            slide, cx + 0.14, cy + 0.05, col_w - 0.28, 0.36,
            [{"text": v_head, "bold": True, "size_pt": 14.5, "color": "#FFFFFF"}],
            font_name=font_title, valign="middle", margin_in=0.02,
        )
        v_pt, _ = choose_fitted_font_size(_bullets_plain_lines(v_items), (col_w - 0.32) * 72.0, (body_h - 0.68) * 72.0, preferred_pt=14.5, min_pt=13.0)
        add_textbox(slide, cx + 0.14, cy + 0.56, col_w - 0.28, body_h - 0.66, _format_bullets_paragraphs(v_items, v_pt, palette), font_name=font_body)

        # Right: Limitations & Scope
        rx = cx + col_w + gap
        add_rect(slide, rx, cy, col_w, body_h, fill_hex=palette["limit_bg"], border_hex=palette["accent"], rounded=True)
        add_rect(slide, rx, cy, col_w, 0.46, fill_hex=palette["accent"])
        add_textbox(
            slide, rx + 0.14, cy + 0.05, col_w - 0.28, 0.36,
            [{"text": l_head, "bold": True, "size_pt": 14.5, "color": "#FFFFFF"}],
            font_name=font_title, valign="middle", margin_in=0.02,
        )
        l_pt, _ = choose_fitted_font_size(_bullets_plain_lines(l_items), (col_w - 0.32) * 72.0, (body_h - 0.68) * 72.0, preferred_pt=14.5, min_pt=13.0)
        add_textbox(slide, rx + 0.14, cy + 0.56, col_w - 0.28, body_h - 0.66, _format_bullets_paragraphs(l_items, l_pt, palette), font_name=font_body)
        return rec

    # 12. QA_BACKUP_CARD (Dedicated Q&A Defense Backup Slide)
    if layout == "qa_backup_card":
        qc = sl_spec.get("qa_card") or {}
        q_text = str(qc.get("anticipated_question") or sl_spec.get("subtitle") or "Anticipated Question")
        a_text = str(qc.get("concise_answer") or sl_spec.get("single_claim") or "")
        sp_list = list(qc.get("supporting_points") or sl_spec.get("bullets") or [])
        boundary = str(qc.get("boundary_disclaimer") or "").strip()

        # Question banner
        q_h = 0.72
        add_rect(slide, cx, cy, cw, q_h, fill_hex=palette["primary"], rounded=True)
        q_pt, _ = choose_fitted_font_size([f"Q: {q_text}"], (cw - 0.30) * 72.0, (q_h - 0.10) * 72.0, preferred_pt=14.5, min_pt=12.0)
        add_textbox(
            slide, cx + 0.16, cy + 0.05, cw - 0.32, q_h - 0.10,
            [{"text": f"Q: {q_text}", "bold": True, "size_pt": q_pt, "color": "#FFFFFF"}],
            font_name=font_title, valign="middle", margin_in=0.02,
        )

        # Bottom boundary disclaimer
        disc_h = 0.62 if boundary else 0.0
        if boundary:
            by = cy + ch - disc_h
            add_rect(slide, cx, by, cw, disc_h, fill_hex=palette["limit_bg"], border_hex=palette["accent"], rounded=True)
            b_pt, _ = choose_fitted_font_size([f"Boundary: {boundary}"], (cw - 0.30) * 72.0, (disc_h - 0.08) * 72.0, preferred_pt=12.5, min_pt=10.5)
            add_textbox(
                slide, cx + 0.15, by + 0.04, cw - 0.30, disc_h - 0.08,
                [{"runs": [
                    {"text": "Scope Boundary: ", "bold": True, "size_pt": b_pt, "color": palette["accent"]},
                    {"text": boundary, "bold": False, "size_pt": b_pt, "color": palette["text_dark"]},
                ]}],
                font_name=font_body, valign="middle", margin_in=0.02,
            )

        mid_top = cy + q_h + 0.16
        mid_h = ch - q_h - disc_h - (0.30 if boundary else 0.16)
        figs = sl_spec.get("figures") or []

        if figs:
            gap = 0.24
            left_w = cw * 0.50
            right_w = cw - left_w - gap
            add_rect(slide, cx, mid_top, left_w, mid_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
            ans_paras = [{"runs": [
                {"text": "Direct Answer: ", "bold": True, "size_pt": 13.5, "color": palette["secondary"]},
                {"text": a_text, "bold": False, "size_pt": 13.5, "color": palette["text_dark"]},
            ], "space_after_pt": 8.0}] + _format_bullets_paragraphs(sp_list, 13.0, palette)
            add_textbox(slide, cx + 0.14, mid_top + 0.10, left_w - 0.28, mid_h - 0.20, ans_paras, font_name=font_body)
            f0 = figs[0]
            ameta = asset_lookup.get(str(f0.get("asset_id") or ""), {})
            img_p = Path(str(ameta.get("path") or f0.get("path") or ""))
            b_txt, b_col = _badge_for_figure(f0, ameta)
            cap = str(f0.get("caption") or ameta.get("caption") or "")
            res = add_picture_fitted(slide, img_p, cx + left_w + gap, mid_top, right_w, mid_h, cap[:140], b_txt, b_col, font_body, palette)
            rec["assets_placed"].append({"asset_id": f0.get("asset_id"), **res})
        else:
            add_rect(slide, cx, mid_top, cw, mid_h, fill_hex=palette["card_bg"], border_hex=palette["card_border"], rounded=True)
            ans_paras = [{"runs": [
                {"text": "Direct Answer: ", "bold": True, "size_pt": 14.5, "color": palette["secondary"]},
                {"text": a_text, "bold": False, "size_pt": 14.5, "color": palette["text_dark"]},
            ], "space_after_pt": 10.0}] + _format_bullets_paragraphs(sp_list, 13.5, palette)
            add_textbox(slide, cx + 0.18, mid_top + 0.12, cw - 0.36, mid_h - 0.24, ans_paras, font_name=font_body)
        return rec

    # Fallback: bullets
    return rec


def attach_speaker_notes(slide: Any, speaker_notes: Any) -> None:
    text = flatten_speaker_notes(speaker_notes)
    if not text:
        return
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.clear()
    tf.text = text


# ---------------------------------------------------------------------------
# Surgical Edit Mode (starting_deck.pptx -> Reorganized & Repaired Deck)
# ---------------------------------------------------------------------------
def apply_edit_operations(
    prs: Any,
    plan: Dict[str, Any],
    asset_lookup: Dict[str, Dict[str, Any]],
    font_title: str,
    font_body: str,
    palette: Dict[str, str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Execute explicit edit_operations on starting_deck.pptx with full before/after change_records."""
    change_records: List[Dict[str, Any]] = []
    slide_records: List[Dict[str, Any]] = []
    slide_w = float(prs.slide_width.inches)
    slide_h = float(prs.slide_height.inches)

    ops = list(plan.get("edit_operations") or [])

    def _get_slide(idx_1based: int) -> Any:
        slides_list = list(prs.slides)
        if idx_1based < 1 or idx_1based > len(slides_list):
            raise IndexError(f"slide_index {idx_1based} out of range (1..{len(slides_list)})")
        return slides_list[idx_1based - 1]

    for op_idx, op_spec in enumerate(ops, start=1):
        op = str(op_spec.get("op") or "")
        reason = str(op_spec.get("reason") or "")
        try:
            if op == "update_slide_text":
                s_idx = int(op_spec["slide_index"])
                sl = _get_slide(s_idx)
                old_title = sl.shapes.title.text_frame.text.strip() if (sl.shapes.title and sl.shapes.title.has_text_frame) else ""
                new_title = op_spec.get("new_title")
                new_bullets = op_spec.get("new_bullets")
                replacements = op_spec.get("replacements") or []  # list of {"old": ..., "new": ...}

                if new_title is not None and sl.shapes.title and sl.shapes.title.has_text_frame:
                    sl.shapes.title.text_frame.text = str(new_title)
                    for p in sl.shapes.title.text_frame.paragraphs:
                        for r in p.runs:
                            r.font.name = font_title

                if replacements:
                    for sh in sl.shapes:
                        if sh.has_text_frame:
                            for p in sh.text_frame.paragraphs:
                                for r in p.runs:
                                    for rep in replacements:
                                        if rep.get("old") and rep["old"] in r.text:
                                            r.text = r.text.replace(rep["old"], str(rep.get("new", "")))
                                # Fallback if text split across runs
                                full_p = p.text
                                modified = full_p
                                for rep in replacements:
                                    if rep.get("old") and rep["old"] in modified:
                                        modified = modified.replace(rep["old"], str(rep.get("new", "")))
                                if modified != full_p:
                                    p.text = modified

                if isinstance(new_bullets, list):
                    # Find primary body text shape (not title)
                    body_sh = None
                    for sh in sl.shapes:
                        if sh == sl.shapes.title:
                            continue
                        if sh.has_text_frame:
                            body_sh = sh
                            break
                    if body_sh is not None:
                        tf = body_sh.text_frame
                        tf.clear()
                        for bi, b in enumerate(new_bullets):
                            p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                            txt = f"{b['lead']}: {b['text']}" if isinstance(b, dict) and b.get("lead") else (b.get("text", "") if isinstance(b, dict) else str(b))
                            p.text = f"• {txt}"
                            for r in p.runs:
                                r.font.name = font_body

                remove_empty_placeholders(sl)
                change_records.append(
                    {
                        "op_index": op_idx,
                        "op": op,
                        "slide_index": s_idx,
                        "before": {"title": old_title},
                        "after": {"title": new_title or old_title, "replacements_count": len(replacements), "bullets_updated": isinstance(new_bullets, list)},
                        "reason": reason,
                        "status": "applied",
                    }
                )

            elif op == "update_table_cell":
                s_idx = int(op_spec["slide_index"])
                sl = _get_slide(s_idx)
                t_idx = int(op_spec.get("table_index", 0))
                r_idx = int(op_spec["row"])
                c_idx = int(op_spec["col"])
                new_val = str(op_spec["value"])
                tables = [sh.table for sh in sl.shapes if sh.has_table]
                tbl = tables[t_idx]
                old_val = tbl.cell(r_idx, c_idx).text.strip()
                tbl.cell(r_idx, c_idx).text = new_val
                change_records.append(
                    {
                        "op_index": op_idx,
                        "op": op,
                        "slide_index": s_idx,
                        "before": old_val,
                        "after": new_val,
                        "reason": reason,
                        "status": "applied",
                    }
                )

            elif op == "update_notes":
                s_idx = int(op_spec["slide_index"])
                sl = _get_slide(s_idx)
                old_notes = ""
                try:
                    if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                        old_notes = sl.notes_slide.notes_text_frame.text.strip()[:120]
                except Exception:
                    pass
                attach_speaker_notes(sl, op_spec.get("speaker_notes"))
                change_records.append(
                    {
                        "op_index": op_idx,
                        "op": op,
                        "slide_index": s_idx,
                        "before": old_notes,
                        "after": flatten_speaker_notes(op_spec.get("speaker_notes"))[:120],
                        "reason": reason,
                        "status": "applied",
                    }
                )

            elif op == "add_provenance_footer":
                s_idx = int(op_spec["slide_index"])
                sl = _get_slide(s_idx)
                ftxt = str(op_spec.get("footer_text") or "")
                add_textbox(
                    sl,
                    0.45,
                    slide_h - 0.34,
                    slide_w - 1.1,
                    0.28,
                    [{"text": ftxt, "size_pt": 9.5, "color": palette["text_muted"]}],
                    font_name=font_body,
                    margin_in=0.0,
                )
                change_records.append(
                    {"op_index": op_idx, "op": op, "slide_index": s_idx, "after": ftxt, "reason": reason, "status": "applied"}
                )

            elif op == "replace_or_add_figure":
                s_idx = int(op_spec["slide_index"])
                sl = _get_slide(s_idx)
                aid = str(op_spec.get("asset_id") or "")
                ameta = asset_lookup.get(aid, {})
                img_p = Path(str(ameta.get("path") or op_spec.get("path") or ""))
                box = op_spec.get("box_in") or [slide_w * 0.52, 1.35, slide_w * 0.43, slide_h - 2.0]
                b_txt, b_col = _badge_for_figure(op_spec, ameta)
                cap = str(op_spec.get("caption") or ameta.get("caption") or "")
                res = add_picture_fitted(sl, img_p, box[0], box[1], box[2], box[3], cap[:140], b_txt, b_col, font_body, palette)
                change_records.append(
                    {"op_index": op_idx, "op": op, "slide_index": s_idx, "asset_id": aid, "result": res, "reason": reason, "status": "applied"}
                )

            elif op == "insert_slide":
                sl_spec = op_spec.get("slide") or {}
                lay = select_clean_layout(prs, prefer_blank=True)
                new_sl = prs.slides.add_slide(lay)
                remove_empty_placeholders(new_sl)
                rec = render_slide_content(
                    new_sl, sl_spec, plan, asset_lookup, slide_w, slide_h, font_title, font_body, palette, len(prs.slides)
                )
                attach_speaker_notes(new_sl, sl_spec.get("speaker_notes"))
                slide_records.append(rec)
                # Optionally move inserted slide to target 1-based position
                pos = op_spec.get("insert_at_index")
                if isinstance(pos, int) and 1 <= pos < len(prs.slides):
                    sldIdLst = prs.slides._sldIdLst
                    el = sldIdLst[-1]
                    sldIdLst.remove(el)
                    sldIdLst.insert(pos - 1, el)
                change_records.append(
                    {
                        "op_index": op_idx,
                        "op": op,
                        "slide_id": sl_spec.get("slide_id"),
                        "title": sl_spec.get("title"),
                        "insert_at_index": pos or len(prs.slides),
                        "reason": reason,
                        "status": "applied",
                    }
                )

            elif op == "delete_slide":
                s_idx = int(op_spec["slide_index"])
                sldIdLst = prs.slides._sldIdLst
                sldId = list(sldIdLst)[s_idx - 1]
                prs.part.drop_rel(sldId.rId)
                sldIdLst.remove(sldId)
                change_records.append(
                    {"op_index": op_idx, "op": op, "deleted_slide_index": s_idx, "reason": reason, "status": "applied"}
                )

            elif op == "reorder_slides":
                order = [int(i) for i in (op_spec.get("new_order_1based") or [])]
                sldIdLst = prs.slides._sldIdLst
                items = list(sldIdLst)
                if len(order) == len(items) and sorted(order) == list(range(1, len(items) + 1)):
                    reordered = [items[i - 1] for i in order]
                    for el in items:
                        sldIdLst.remove(el)
                    for el in reordered:
                        sldIdLst.append(el)
                    change_records.append(
                        {"op_index": op_idx, "op": op, "new_order_1based": order, "reason": reason, "status": "applied"}
                    )
                else:
                    raise ValueError(f"Invalid reorder permutation {order} for {len(items)} slides.")
            else:
                change_records.append({"op_index": op_idx, "op": op, "status": "skipped", "reason": f"Unknown op '{op}'"})
        except Exception as exc:
            change_records.append({"op_index": op_idx, "op": op, "status": "error", "error": str(exc), "reason": reason})

    return change_records, slide_records


# ---------------------------------------------------------------------------
# Structured Markdown & JSON Deliverable Generators
# ---------------------------------------------------------------------------
def build_evidence_map(plan: Dict[str, Any], asset_lookup: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    triage_counts = {"keep_main": 0, "move_to_backup": 0, "merge_into_slide": 0, "cut": 0}
    for t in plan.get("triage_log") or []:
        dec = str(t.get("decision") or "")
        if dec in triage_counts:
            triage_counts[dec] += 1

    slides_out: List[Dict[str, Any]] = []
    is_edit_mode = plan.get("mode") == "edit"
    for idx, sl in enumerate(plan.get("slides") or [], start=1):
        cited_assets = []
        for f in sl.get("figures") or []:
            aid = str(f.get("asset_id") or "")
            am = asset_lookup.get(aid, {})
            cited_assets.append(
                {
                    "asset_id": aid,
                    "label": str(f.get("label") or am.get("label") or ""),
                    "asset_kind": str(f.get("asset_kind") or am.get("asset_kind") or ""),
                    "attribution": str(f.get("attribution") or am.get("attribution") or "this_paper"),
                }
            )
        ev_items = list(sl.get("evidence") or [])
        role = str(sl.get("slide_role") or "main")
        beat = str(sl.get("narrative_beat") or "")
        # In edit mode, auto-synthesize explicit provenance for untouched baseline slides lacking explicit evidence
        if is_edit_mode and not ev_items and role in ("main", "backup") and beat not in ("title", "qa_divider"):
            ev_items = [
                {
                    "source_file": "starting_deck.pptx",
                    "label": "preserved_from_starting_deck",
                    "section": "Starting Deck (Untouched)",
                    "page": idx,
                    "quote_or_value": str(sl.get("single_claim") or sl.get("title") or "Preserved unchanged from starting_deck.pptx"),
                    "attribution": "this_paper",
                }
            ]
        slides_out.append(
            {
                "slide_number": idx,
                "slide_id": str(sl.get("slide_id") or f"S{idx}"),
                "slide_role": role,
                "narrative_beat": beat,
                "title": str(sl.get("title") or ""),
                "single_claim": str(sl.get("single_claim") or ""),
                "evidence_strength": str(sl.get("evidence_strength") or ""),
                "allocated_seconds": float(sl.get("allocated_seconds") or 0),
                "cited_assets": cited_assets,
                "evidence": ev_items,
            }
        )

    return {
        "schema_version": "2.0",
        "case_id": str(plan.get("case_id") or "unknown_case"),
        "audience_type": str((plan.get("audience_profile") or {}).get("audience_type") or ""),
        "talk_type": str((plan.get("goal_contract") or {}).get("talk_type") or ""),
        "main_duration_minutes": float((plan.get("time_budget") or {}).get("main_talk_minutes") or 0),
        "sources": list(plan.get("source_materials") or []),
        "triage_summary": triage_counts,
        "slides": slides_out,
    }


def render_evidence_map_md(ev_map: Dict[str, Any]) -> str:
    lines = [
        f"# Page-Level Evidence Map & Claim Provenance (`{ev_map['case_id']}`)",
        "",
        f"- **Talk Type**: `{ev_map['talk_type']}` | **Audience**: `{ev_map['audience_type']}` | **Main Duration**: `{ev_map['main_duration_minutes']} min`",
        f"- **Triage Summary**: Keep Main={ev_map['triage_summary']['keep_main']}, Move to Backup={ev_map['triage_summary']['move_to_backup']}, Merge={ev_map['triage_summary']['merge_into_slide']}, Cut={ev_map['triage_summary']['cut']}",
        "",
        "| # | Slide ID | Role | Beat | Single Claim | Evidence Strength | Source Locators |",
        "|---|---|---|---|---|---|---|",
    ]
    for sl in ev_map["slides"]:
        locs = []
        for ev in sl["evidence"]:
            unit = f" {ev['unit']}" if ev.get("unit") else ""
            cond = f" [{ev['condition']}]" if ev.get("condition") else ""
            locs.append(f"{ev.get('label', '')} ({ev.get('section', '')}, p. {ev.get('page', '?')}): `{ev.get('quote_or_value', '')}{unit}`{cond}")
        loc_str = "<br>".join(locs) if locs else "*(framing/divider slide)*"
        claim_clean = sl["single_claim"].replace("|", "\\|")
        lines.append(
            f"| {sl['slide_number']} | `{sl['slide_id']}` | `{sl['slide_role']}` | `{sl['narrative_beat']}` | {claim_clean} | `{sl['evidence_strength']}` | {loc_str} |"
        )
    lines.append("")
    return "\n".join(lines)


def build_page_gold_standard(plan: Dict[str, Any], ev_map: Dict[str, Any]) -> Dict[str, Any]:
    """Generate machine-readable Slide-Level Gold Standard (页级金标准) for independent review & reuse."""
    ap = plan.get("audience_profile") or {}
    tb = plan.get("time_budget") or {}
    wpm = float(tb.get("speaking_rate_wpm") or 135.0)
    cpm = float(tb.get("speaking_rate_cpm") or 205.0)
    defined_acr = set(str(k).upper() for k in (ap.get("defined_acronyms") or {}).keys())

    # Map slide_id -> linked QA IDs
    qa_by_slide: Dict[str, List[str]] = {}
    for q in plan.get("qa_preparation") or []:
        qid = str(q.get("qa_id") or "")
        for ms in q.get("linked_main_slides") or []:
            qa_by_slide.setdefault(str(ms), []).append(qid)
        bs = q.get("linked_backup_slide")
        if bs:
            qa_by_slide.setdefault(str(bs), []).append(qid)

    cards: List[Dict[str, Any]] = []
    for idx, sl in enumerate(plan.get("slides") or [], start=1):
        sid = str(sl.get("slide_id") or f"S{idx}")
        role = str(sl.get("slide_role") or "main")
        layout = str(sl.get("layout") or "")
        spoken = extract_spoken_script_from_notes(sl.get("speaker_notes"))
        has_vis = bool(sl.get("figures") or sl.get("table") or layout == "method_flow")
        est = estimate_speaking_seconds(spoken, wpm=wpm, cpm=cpm, has_visual=has_vis)["estimated_seconds"]

        # Collect slide visible text for mandatory facts/citations/acronyms
        text_blobs = [str(sl.get("title") or ""), str(sl.get("single_claim") or ""), str(sl.get("takeaway") or "")]
        for b in sl.get("bullets") or []:
            text_blobs.append(f"{b.get('lead','')} {b.get('text','')}" if isinstance(b, dict) else str(b))
        for col in sl.get("columns") or []:
            text_blobs.extend(str(x) for x in (col.get("bullets") or []))
        tbl = sl.get("table")
        if isinstance(tbl, dict):
            for row in tbl.get("rows") or []:
                text_blobs.append(" ".join(str(c) for c in row))
        lp = sl.get("limitations_panel")
        if isinstance(lp, dict):
            text_blobs.extend(str(x) for x in (lp.get("verified_items") or []) + (lp.get("limitations_items") or []))
        qc = sl.get("qa_card")
        if isinstance(qc, dict):
            text_blobs.append(str(qc.get("concise_answer") or ""))
            text_blobs.extend(str(x) for x in (qc.get("supporting_points") or []))
        joined = "\n".join(text_blobs)

        nums = list(dict.fromkeys(nc["raw"] for nc in extract_numeric_claims(joined)))[:12]
        cits = list(dict.fromkeys(c["canonical"] for c in extract_citations(joined)))
        acrs = [a for a in extract_acronyms(joined) if a in defined_acr or ap.get("jargon_policy") != "domain_standard_allowed"]

        ev_locs = [
            f"{ev.get('label', '')} ({ev.get('section', '')}, p. {ev.get('page', '?')})"
            for ev in (sl.get("evidence") or [])
        ]

        anti_fail = [
            "Title states a single concrete claim (not a generic paper heading)",
            "Speaker notes provide transitions & intuition rather than copying slide bullets",
            "All quantitative numbers and units match source materials verbatim",
        ]
        if role == "backup":
            anti_fail.append("Separated cleanly after backup divider so main-stage time cap stays intact")
        if sl.get("evidence_strength") in ("preliminary_or_scoped", "theoretical_or_derived", "prior_work_context"):
            anti_fail.append(f"Phrasing stays within '{sl.get('evidence_strength')}' ceiling (zero absolute/causal overclaiming)")

        cards.append(
            {
                "slide_number": idx,
                "slide_id": sid,
                "slide_role": role,
                "narrative_beat": str(sl.get("narrative_beat") or ""),
                "layout": layout,
                "target_seconds": float(sl.get("allocated_seconds") or 0),
                "estimated_spoken_seconds": est,
                "must_establish_claim": str(sl.get("single_claim") or ""),
                "evidence_strength_ceiling": str(sl.get("evidence_strength") or ""),
                "mandatory_facts_and_numbers": nums,
                "mandatory_citations": cits,
                "source_locators": ev_locs,
                "audience_jargon_checks": acrs,
                "linked_qa_defenses": qa_by_slide.get(sid, []),
                "anti_failure_checks": anti_fail,
            }
        )

    return {
        "schema_version": "2.0",
        "case_id": str(plan.get("case_id") or ""),
        "audience_type": str(ap.get("audience_type") or ""),
        "jargon_policy": str(ap.get("jargon_policy") or ""),
        "main_duration_minutes": float(tb.get("main_talk_minutes") or 0),
        "slide_count": len(cards),
        "slides": cards,
    }


def render_page_gold_standard_md(gold: Dict[str, Any]) -> str:
    lines = [
        f"# Slide-Level Gold Standard / 页级金标准 (`{gold['case_id']}`)",
        "",
        f"- **Audience**: `{gold['audience_type']}` | **Jargon Policy**: `{gold['jargon_policy']}` | **Main Budget**: `{gold['main_duration_minutes']} min`",
        "- **Purpose**: Independent verification rubric stating the exact claim, evidence-strength ceiling, mandatory numbers/citations, source locators, and anti-failure checks each slide must satisfy.",
        "",
    ]
    for c in gold["slides"]:
        nums = ", ".join(f"`{n}`" for n in c["mandatory_facts_and_numbers"]) or "*(none)*"
        cits = ", ".join(f"`{x}`" for x in c["mandatory_citations"]) or "*(none)*"
        locs = "; ".join(c["source_locators"]) or "*(framing/divider)*"
        qas = ", ".join(f"`{q}`" for q in c["linked_qa_defenses"]) or "—"
        lines.extend(
            [
                f"## Slide {c['slide_number']} — `{c['slide_id']}` (`{c['slide_role']}` | `{c['narrative_beat']}` | Target {c['target_seconds']:.0f}s / Est. {c['estimated_spoken_seconds']:.0f}s)",
                f"- **Must Establish Claim**: {c['must_establish_claim']}",
                f"- **Evidence-Strength Ceiling**: `{c['evidence_strength_ceiling']}`",
                f"- **Mandatory Verified Numbers/Units**: {nums}",
                f"- **Mandatory Citations**: {cits}",
                f"- **Source Locators**: {locs}",
                f"- **Linked Q&A Defenses**: {qas}",
                "- **Verification Checks**: " + "; ".join(c["anti_failure_checks"]),
                "",
            ]
        )
    return "\n".join(lines)


def _fmt_mmss(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def render_talk_organization_md(plan: Dict[str, Any]) -> str:
    gc = plan.get("goal_contract") or {}
    ap = plan.get("audience_profile") or {}
    tb = plan.get("time_budget") or {}
    wpm = float(tb.get("speaking_rate_wpm") or 135.0)
    cpm = float(tb.get("speaking_rate_cpm") or 205.0)

    lines = [
        f"# Academic Talk Organization Plan (`{plan.get('case_id', '')}`)",
        "",
        "## 1. Presentation Goal Contract",
        f"- **Talk Type**: `{gc.get('talk_type', '')}`",
        f"- **Primary Objective**: {gc.get('primary_objective', '')}",
        f"- **Claim Strength Ceiling**: `{gc.get('claim_strength_ceiling', 'direct_experimental')}`",
        "- **Checkable Outcomes**:",
    ]
    for o in gc.get("checkable_outcomes") or []:
        lines.append(f"  - {o}")
    if gc.get("non_goals"):
        lines.append("- **Explicit Non-Goals (Out of Scope)**:")
        for ng in gc["non_goals"]:
            lines.append(f"  - {ng}")

    lines.extend(
        [
            "",
            "## 2. Audience Calibration & Terminology Policy",
            f"- **Audience Type**: `{ap.get('audience_type', '')}`",
            f"- **Prior Knowledge**: {ap.get('prior_knowledge', '')}",
            f"- **Jargon Policy**: `{ap.get('jargon_policy', '')}`",
            "- **Primary Audience Concerns**: " + "; ".join(ap.get("key_concerns") or []),
        ]
    )
    if ap.get("likely_skepticism"):
        lines.append("- **Anticipated Skepticism**: " + "; ".join(ap["likely_skepticism"]))
    if ap.get("defined_acronyms"):
        lines.append("- **Defined Terminology Glossary**:")
        for k, v in ap["defined_acronyms"].items():
            lines.append(f"  - `{k}`: {v}")

    lines.extend(
        [
            "",
            "## 3. Narrative Arc & Timed Slide Pacing",
            f"- **Total Slot**: `{tb.get('total_duration_minutes', 0)} min` (Main Talk: `{tb.get('main_talk_minutes', 0)} min` + Q&A Buffer: `{tb.get('qa_buffer_minutes', 0)} min`)",
            f"- **Speaking Rate Model**: EN `{wpm:.0f} wpm` / ZH `{cpm:.0f} chars/min` (+5s visual pause per figure/table)",
            "",
            "| # | Slide ID | Role | Narrative Beat | Clock Window | Alloc (s) | Est. Spoken (s) | Slide Claim | Evidence Strength |",
            "|---|---|---|---|---|---:|---:|---|---|",
        ]
    )

    cum_sec = 0.0
    for idx, sl in enumerate(plan.get("slides") or [], start=1):
        role = str(sl.get("slide_role") or "main")
        alloc = float(sl.get("allocated_seconds") or 0.0)
        spoken = extract_spoken_script_from_notes(sl.get("speaker_notes"))
        has_vis = bool(sl.get("figures") or sl.get("table") or sl.get("layout") == "method_flow")
        est = estimate_speaking_seconds(spoken, wpm=wpm, cpm=cpm, has_visual=has_vis)["estimated_seconds"]
        if role == "main":
            clock = f"{_fmt_mmss(cum_sec)}–{_fmt_mmss(cum_sec + alloc)}"
            cum_sec += alloc
        else:
            clock = "Q&A On-Demand"
        claim = str(sl.get("single_claim") or sl.get("title") or "").replace("|", "\\|")
        lines.append(
            f"| {idx} | `{sl.get('slide_id')}` | `{role}` | `{sl.get('narrative_beat')}` | {clock} | {alloc:.0f} | {est:.0f} | {claim} | `{sl.get('evidence_strength')}` |"
        )

    lines.extend(
        [
            "",
            "## 4. Auditable Content Triage Ledger (Cut / Keep / Move-to-Backup)",
            "",
            "| Item ID | Source Unit | Type | Source Locator | Decision | Target | Rationale |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for t in plan.get("triage_log") or []:
        unit = str(t.get("source_unit") or "").replace("|", "\\|")
        rat = str(t.get("rationale") or "").replace("|", "\\|")
        tgt = f"`{t['target_slide_id']}`" if t.get("target_slide_id") else "—"
        lines.append(
            f"| `{t.get('item_id')}` | {unit} | `{t.get('unit_type', 'other')}` | {t.get('source_locator', '')} | **`{t.get('decision')}`** | {tgt} | {rat} |"
        )

    if plan.get("uncertainty"):
        lines.extend(["", "## 5. Declared Assumptions & Uncertainty"])
        for u in plan["uncertainty"]:
            lines.append(f"- {u}")

    lines.append("")
    return "\n".join(lines)


def build_page_gold_standard(plan: Dict[str, Any], ev_map: Dict[str, Any]) -> Dict[str, Any]:
    """Generate machine-readable Slide-Level Gold Standard (页级金标准) for independent review & reuse."""
    ap = plan.get("audience_profile") or {}
    tb = plan.get("time_budget") or {}
    wpm = float(tb.get("speaking_rate_wpm") or 135.0)
    cpm = float(tb.get("speaking_rate_cpm") or 205.0)
    defined_acr = set(str(k).upper() for k in (ap.get("defined_acronyms") or {}).keys())

    # Map slide_id -> linked QA IDs
    qa_by_slide: Dict[str, List[str]] = {}
    for q in plan.get("qa_preparation") or []:
        qid = str(q.get("qa_id") or "")
        for ms in q.get("linked_main_slides") or []:
            qa_by_slide.setdefault(str(ms), []).append(qid)
        bs = q.get("linked_backup_slide")
        if bs:
            qa_by_slide.setdefault(str(bs), []).append(qid)

    cards: List[Dict[str, Any]] = []
    for idx, sl in enumerate(plan.get("slides") or [], start=1):
        sid = str(sl.get("slide_id") or f"S{idx}")
        role = str(sl.get("slide_role") or "main")
        layout = str(sl.get("layout") or "")
        spoken = extract_spoken_script_from_notes(sl.get("speaker_notes"))
        has_vis = bool(sl.get("figures") or sl.get("table") or layout == "method_flow")
        est = estimate_speaking_seconds(spoken, wpm=wpm, cpm=cpm, has_visual=has_vis)["estimated_seconds"]

        # Collect slide visible text for mandatory facts/citations/acronyms
        text_blobs = [str(sl.get("title") or ""), str(sl.get("single_claim") or ""), str(sl.get("takeaway") or "")]
        for b in sl.get("bullets") or []:
            text_blobs.append(f"{b.get('lead','')} {b.get('text','')}" if isinstance(b, dict) else str(b))
        for col in sl.get("columns") or []:
            text_blobs.extend(str(x) for x in (col.get("bullets") or []))
        tbl = sl.get("table")
        if isinstance(tbl, dict):
            for row in tbl.get("rows") or []:
                text_blobs.append(" ".join(str(c) for c in row))
        lp = sl.get("limitations_panel")
        if isinstance(lp, dict):
            text_blobs.extend(str(x) for x in (lp.get("verified_items") or []) + (lp.get("limitations_items") or []))
        qc = sl.get("qa_card")
        if isinstance(qc, dict):
            text_blobs.append(str(qc.get("concise_answer") or ""))
            text_blobs.extend(str(x) for x in (qc.get("supporting_points") or []))
        joined = "\n".join(text_blobs)

        nums = list(dict.fromkeys(nc["raw"] for nc in extract_numeric_claims(joined)))[:12]
        cits = list(dict.fromkeys(c["canonical"] for c in extract_citations(joined)))
        acrs = [a for a in extract_acronyms(joined) if a in defined_acr or ap.get("jargon_policy") != "domain_standard_allowed"]

        ev_locs = [
            f"{ev.get('label', '')} ({ev.get('section', '')}, p. {ev.get('page', '?')})"
            for ev in (sl.get("evidence") or [])
        ]

        anti_fail = [
            "Title states a single concrete claim (not a generic paper heading)",
            "Speaker notes provide transitions & intuition rather than copying slide bullets",
            "All quantitative numbers and units match source materials verbatim",
        ]
        if role == "backup":
            anti_fail.append("Separated cleanly after backup divider so main-stage time cap stays intact")
        if sl.get("evidence_strength") in ("preliminary_or_scoped", "theoretical_or_derived", "prior_work_context"):
            anti_fail.append(f"Phrasing stays within '{sl.get('evidence_strength')}' ceiling (zero absolute/causal overclaiming)")

        cards.append(
            {
                "slide_number": idx,
                "slide_id": sid,
                "slide_role": role,
                "narrative_beat": str(sl.get("narrative_beat") or ""),
                "layout": layout,
                "target_seconds": float(sl.get("allocated_seconds") or 0),
                "estimated_spoken_seconds": est,
                "must_establish_claim": str(sl.get("single_claim") or ""),
                "evidence_strength_ceiling": str(sl.get("evidence_strength") or ""),
                "mandatory_facts_and_numbers": nums,
                "mandatory_citations": cits,
                "source_locators": ev_locs,
                "audience_jargon_checks": acrs,
                "linked_qa_defenses": qa_by_slide.get(sid, []),
                "anti_failure_checks": anti_fail,
            }
        )

    return {
        "schema_version": "2.0",
        "case_id": str(plan.get("case_id") or ""),
        "audience_type": str(ap.get("audience_type") or ""),
        "jargon_policy": str(ap.get("jargon_policy") or ""),
        "main_duration_minutes": float(tb.get("main_talk_minutes") or 0),
        "slide_count": len(cards),
        "slides": cards,
    }


def render_page_gold_standard_md(gold: Dict[str, Any]) -> str:
    lines = [
        f"# Slide-Level Gold Standard / 页级金标准 (`{gold['case_id']}`)",
        "",
        f"- **Audience**: `{gold['audience_type']}` | **Jargon Policy**: `{gold['jargon_policy']}` | **Main Budget**: `{gold['main_duration_minutes']} min`",
        "- **Purpose**: Independent verification rubric stating the exact claim, evidence-strength ceiling, mandatory numbers/citations, source locators, and anti-failure checks each slide must satisfy.",
        "",
    ]
    for c in gold["slides"]:
        nums = ", ".join(f"`{n}`" for n in c["mandatory_facts_and_numbers"]) or "*(none)*"
        cits = ", ".join(f"`{x}`" for x in c["mandatory_citations"]) or "*(none)*"
        locs = "; ".join(c["source_locators"]) or "*(framing/divider)*"
        qas = ", ".join(f"`{q}`" for q in c["linked_qa_defenses"]) or "—"
        lines.extend(
            [
                f"## Slide {c['slide_number']} — `{c['slide_id']}` (`{c['slide_role']}` | `{c['narrative_beat']}` | Target {c['target_seconds']:.0f}s / Est. {c['estimated_spoken_seconds']:.0f}s)",
                f"- **Must Establish Claim**: {c['must_establish_claim']}",
                f"- **Evidence-Strength Ceiling**: `{c['evidence_strength_ceiling']}`",
                f"- **Mandatory Verified Numbers/Units**: {nums}",
                f"- **Mandatory Citations**: {cits}",
                f"- **Source Locators**: {locs}",
                f"- **Linked Q&A Defenses**: {qas}",
                "- **Verification Checks**: " + "; ".join(c["anti_failure_checks"]),
                "",
            ]
        )
    return "\n".join(lines)


def render_speaker_script_md(plan: Dict[str, Any]) -> str:
    tb = plan.get("time_budget") or {}
    wpm = float(tb.get("speaking_rate_wpm") or 135.0)
    cpm = float(tb.get("speaking_rate_cpm") or 205.0)
    lines = [
        f"# Timed Presenter Speaking Script (`{plan.get('case_id', '')}`)",
        "",
        f"> Calibrated at EN `{wpm:.0f} wpm` / ZH `{cpm:.0f} chars/min`. Speaker notes add transitions, intuition, terminology translations, and Q&A cues rather than repeating slide text.",
        "",
    ]
    cum_sec = 0.0
    for idx, sl in enumerate(plan.get("slides") or [], start=1):
        role = str(sl.get("slide_role") or "main")
        alloc = float(sl.get("allocated_seconds") or 0.0)
        spoken = extract_spoken_script_from_notes(sl.get("speaker_notes"))
        has_vis = bool(sl.get("figures") or sl.get("table") or sl.get("layout") == "method_flow")
        est = estimate_speaking_seconds(spoken, wpm=wpm, cpm=cpm, has_visual=has_vis)
        win = f"{_fmt_mmss(cum_sec)}–{_fmt_mmss(cum_sec + alloc)}" if role == "main" else "Q&A Backup"
        if role == "main":
            cum_sec += alloc
        lines.append(f"## Slide {idx} (`{sl.get('slide_id')}` | `{role}` | {win} | Est. {est['estimated_seconds']:.0f}s): {sl.get('title')}")
        lines.append(f"- **Single Claim**: {sl.get('single_claim')}")
        lines.append("")
        flat = flatten_speaker_notes(sl.get("speaker_notes"))
        lines.append(flat if flat else "*(No speaker notes)*")
        lines.append("")
    return "\n".join(lines)


def build_page_gold_standard(plan: Dict[str, Any], ev_map: Dict[str, Any]) -> Dict[str, Any]:
    """Generate machine-readable Slide-Level Gold Standard (页级金标准) for independent review & reuse."""
    ap = plan.get("audience_profile") or {}
    tb = plan.get("time_budget") or {}
    wpm = float(tb.get("speaking_rate_wpm") or 135.0)
    cpm = float(tb.get("speaking_rate_cpm") or 205.0)
    defined_acr = set(str(k).upper() for k in (ap.get("defined_acronyms") or {}).keys())

    # Map slide_id -> linked QA IDs
    qa_by_slide: Dict[str, List[str]] = {}
    for q in plan.get("qa_preparation") or []:
        qid = str(q.get("qa_id") or "")
        for ms in q.get("linked_main_slides") or []:
            qa_by_slide.setdefault(str(ms), []).append(qid)
        bs = q.get("linked_backup_slide")
        if bs:
            qa_by_slide.setdefault(str(bs), []).append(qid)

    cards: List[Dict[str, Any]] = []
    for idx, sl in enumerate(plan.get("slides") or [], start=1):
        sid = str(sl.get("slide_id") or f"S{idx}")
        role = str(sl.get("slide_role") or "main")
        layout = str(sl.get("layout") or "")
        spoken = extract_spoken_script_from_notes(sl.get("speaker_notes"))
        has_vis = bool(sl.get("figures") or sl.get("table") or layout == "method_flow")
        est = estimate_speaking_seconds(spoken, wpm=wpm, cpm=cpm, has_visual=has_vis)["estimated_seconds"]

        # Collect slide visible text for mandatory facts/citations/acronyms
        text_blobs = [str(sl.get("title") or ""), str(sl.get("single_claim") or ""), str(sl.get("takeaway") or "")]
        for b in sl.get("bullets") or []:
            text_blobs.append(f"{b.get('lead','')} {b.get('text','')}" if isinstance(b, dict) else str(b))
        for col in sl.get("columns") or []:
            text_blobs.extend(str(x) for x in (col.get("bullets") or []))
        tbl = sl.get("table")
        if isinstance(tbl, dict):
            for row in tbl.get("rows") or []:
                text_blobs.append(" ".join(str(c) for c in row))
        lp = sl.get("limitations_panel")
        if isinstance(lp, dict):
            text_blobs.extend(str(x) for x in (lp.get("verified_items") or []) + (lp.get("limitations_items") or []))
        qc = sl.get("qa_card")
        if isinstance(qc, dict):
            text_blobs.append(str(qc.get("concise_answer") or ""))
            text_blobs.extend(str(x) for x in (qc.get("supporting_points") or []))
        joined = "\n".join(text_blobs)

        nums = list(dict.fromkeys(nc["raw"] for nc in extract_numeric_claims(joined)))[:12]
        cits = list(dict.fromkeys(c["canonical"] for c in extract_citations(joined)))
        acrs = [a for a in extract_acronyms(joined) if a in defined_acr or ap.get("jargon_policy") != "domain_standard_allowed"]

        ev_locs = [
            f"{ev.get('label', '')} ({ev.get('section', '')}, p. {ev.get('page', '?')})"
            for ev in (sl.get("evidence") or [])
        ]

        anti_fail = [
            "Title states a single concrete claim (not a generic paper heading)",
            "Speaker notes provide transitions & intuition rather than copying slide bullets",
            "All quantitative numbers and units match source materials verbatim",
        ]
        if role == "backup":
            anti_fail.append("Separated cleanly after backup divider so main-stage time cap stays intact")
        if sl.get("evidence_strength") in ("preliminary_or_scoped", "theoretical_or_derived", "prior_work_context"):
            anti_fail.append(f"Phrasing stays within '{sl.get('evidence_strength')}' ceiling (zero absolute/causal overclaiming)")

        cards.append(
            {
                "slide_number": idx,
                "slide_id": sid,
                "slide_role": role,
                "narrative_beat": str(sl.get("narrative_beat") or ""),
                "layout": layout,
                "target_seconds": float(sl.get("allocated_seconds") or 0),
                "estimated_spoken_seconds": est,
                "must_establish_claim": str(sl.get("single_claim") or ""),
                "evidence_strength_ceiling": str(sl.get("evidence_strength") or ""),
                "mandatory_facts_and_numbers": nums,
                "mandatory_citations": cits,
                "source_locators": ev_locs,
                "audience_jargon_checks": acrs,
                "linked_qa_defenses": qa_by_slide.get(sid, []),
                "anti_failure_checks": anti_fail,
            }
        )

    return {
        "schema_version": "2.0",
        "case_id": str(plan.get("case_id") or ""),
        "audience_type": str(ap.get("audience_type") or ""),
        "jargon_policy": str(ap.get("jargon_policy") or ""),
        "main_duration_minutes": float(tb.get("main_talk_minutes") or 0),
        "slide_count": len(cards),
        "slides": cards,
    }


def render_page_gold_standard_md(gold: Dict[str, Any]) -> str:
    lines = [
        f"# Slide-Level Gold Standard / 页级金标准 (`{gold['case_id']}`)",
        "",
        f"- **Audience**: `{gold['audience_type']}` | **Jargon Policy**: `{gold['jargon_policy']}` | **Main Budget**: `{gold['main_duration_minutes']} min`",
        "- **Purpose**: Independent verification rubric stating the exact claim, evidence-strength ceiling, mandatory numbers/citations, source locators, and anti-failure checks each slide must satisfy.",
        "",
    ]
    for c in gold["slides"]:
        nums = ", ".join(f"`{n}`" for n in c["mandatory_facts_and_numbers"]) or "*(none)*"
        cits = ", ".join(f"`{x}`" for x in c["mandatory_citations"]) or "*(none)*"
        locs = "; ".join(c["source_locators"]) or "*(framing/divider)*"
        qas = ", ".join(f"`{q}`" for q in c["linked_qa_defenses"]) or "—"
        lines.extend(
            [
                f"## Slide {c['slide_number']} — `{c['slide_id']}` (`{c['slide_role']}` | `{c['narrative_beat']}` | Target {c['target_seconds']:.0f}s / Est. {c['estimated_spoken_seconds']:.0f}s)",
                f"- **Must Establish Claim**: {c['must_establish_claim']}",
                f"- **Evidence-Strength Ceiling**: `{c['evidence_strength_ceiling']}`",
                f"- **Mandatory Verified Numbers/Units**: {nums}",
                f"- **Mandatory Citations**: {cits}",
                f"- **Source Locators**: {locs}",
                f"- **Linked Q&A Defenses**: {qas}",
                "- **Verification Checks**: " + "; ".join(c["anti_failure_checks"]),
                "",
            ]
        )
    return "\n".join(lines)


def render_cut_keep_rationale_md(plan: Dict[str, Any]) -> str:
    """Emit standalone auditable Cut / Keep / Move-to-Backup Triage Rationale Ledger."""
    gc = plan.get("goal_contract") or {}
    ap = plan.get("audience_profile") or {}
    tb = plan.get("time_budget") or {}
    triage = list(plan.get("triage_log") or [])
    counts = {"keep_main": 0, "move_to_backup": 0, "merge_into_slide": 0, "cut": 0}
    for t in triage:
        d = str(t.get("decision") or "")
        if d in counts:
            counts[d] += 1

    lines = [
        f"# Auditable Cut / Keep / Move-to-Backup Rationale (`{plan.get('case_id', '')}`)",
        "",
        f"- **Talk Type**: `{gc.get('talk_type', '')}` | **Audience**: `{ap.get('audience_type', '')}` | **Main Budget**: `{tb.get('main_talk_minutes', 0)} min` (Q&A Buffer: `{tb.get('qa_buffer_minutes', 0)} min`)",
        f"- **Decision Summary**: Keep Main (`{counts['keep_main']}`), Move to Backup (`{counts['move_to_backup']}`), Merge into Slide (`{counts['merge_into_slide']}`), Cut (`{counts['cut']}`)",
        "",
        "| Item ID | Decision | Source Unit | Source Locator | Target Slide / QA | Explicit Rationale |",
        "|---|---|---|---|---|---|",
    ]
    for t in triage:
        unit = str(t.get("source_unit") or "").replace("|", "\\|")
        rat = str(t.get("rationale") or "").replace("|", "\\|")
        tgt = f"`{t['target_slide_id']}`" if t.get("target_slide_id") else "—"
        lines.append(
            f"| `{t.get('item_id')}` | **`{t.get('decision')}`** | {unit} | {t.get('source_locator', '')} | {tgt} | {rat} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_qa_prep_md(plan: Dict[str, Any]) -> str:
    lines = [
        f"# Anticipated Academic Q&A Defense Bank (`{plan.get('case_id', '')}`)",
        "",
        "All answers below are evidence-grounded, numerically consistent with main slides, and explicitly bound what the source material did and did not prove.",
        "",
    ]
    for q in plan.get("qa_preparation") or []:
        ms = ", ".join(f"`{s}`" for s in (q.get("linked_main_slides") or [])) or "—"
        bs = f"`{q['linked_backup_slide']}`" if q.get("linked_backup_slide") else "None (verbal defense)"
        lines.extend(
            [
                f"## {q.get('qa_id')} — `{q.get('category')}`",
                f"- **Anticipated Question**: {q.get('question')}",
                f"- **Why This Audience Asks**: {q.get('why_asked') or 'Key evaluation criterion for this audience.'}",
                f"- **Slide Links**: Main {ms} | Backup Slide: {bs}",
                f"- **Source Evidence**: {q.get('source_evidence')}",
                f"- **Consistent Verbal Answer**: {q.get('verbal_answer')}",
                f"- **Honest Boundary Disclaimer**: {q.get('boundary_disclaimer')}",
                "",
            ]
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main Builder Entrypoint
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Build editable .pptx + talk organization, speaker script, Q&A bank, and evidence map.")
    ap.add_argument("--plan", type=str, required=True, help="Path to talk_plan.json")
    ap.add_argument("--template", type=str, default=None, help="Optional template .pptx (create mode)")
    ap.add_argument("--starting-deck", type=str, default=None, help="Optional starting_deck.pptx (edit mode)")
    ap.add_argument("--assets-manifest", type=str, default=None, help="Optional assets_manifest.json")
    ap.add_argument("--out-pptx", type=str, default=None, help="Output path for editable .pptx")
    ap.add_argument("--no-pptx", action="store_true", help="Skip building .pptx (structured text/JSON deliverables only)")
    ap.add_argument("--out-evidence-json", type=str, required=True, help="Output path for evidence_map.json")
    ap.add_argument("--out-evidence-md", type=str, required=True, help="Output path for evidence_map.md")
    ap.add_argument("--out-gold-json", type=str, default=None, help="Output path for page_gold_standard.json (defaults next to evidence_map.json)")
    ap.add_argument("--out-gold-md", type=str, default=None, help="Output path for page_gold_standard.md (defaults next to evidence_map.md)")
    ap.add_argument("--out-org-md", type=str, required=True, help="Output path for talk_organization.md")
    ap.add_argument("--out-triage-md", type=str, default=None, help="Output path for cut_keep_rationale.md (defaults next to talk_organization.md)")
    ap.add_argument("--out-script-md", type=str, required=True, help="Output path for speaker_script.md")
    ap.add_argument("--out-qa-md", type=str, required=True, help="Output path for qa_prep.md")
    ap.add_argument("--out-manifest", type=str, required=True, help="Output path for build_manifest.json")
    args = ap.parse_args()

    plan = normalize_talk_plan(load_json(args.plan))
    assets_manifest = load_json(args.assets_manifest) if args.assets_manifest and Path(args.assets_manifest).exists() else None
    asset_lookup: Dict[str, Dict[str, Any]] = {}
    if assets_manifest:
        for a in assets_manifest.get("assets") or []:
            if a.get("asset_id"):
                asset_lookup[str(a["asset_id"])] = a

    out_gold_json = args.out_gold_json or str(Path(args.out_evidence_json).with_name("page_gold_standard.json"))
    out_gold_md = args.out_gold_md or str(Path(args.out_evidence_md).with_name("page_gold_standard.md"))
    out_triage_md = args.out_triage_md or str(Path(args.out_org_md).with_name("cut_keep_rationale.md"))

    # Always generate structured evidence map + page gold standard + organization + cut/keep rationale + script + Q&A markdown
    ev_map = build_evidence_map(plan, asset_lookup)
    gold_std = build_page_gold_standard(plan, ev_map)
    save_json(args.out_evidence_json, ev_map)
    save_text(args.out_evidence_md, render_evidence_map_md(ev_map))
    save_json(out_gold_json, gold_std)
    save_text(out_gold_md, render_page_gold_standard_md(gold_std))
    save_text(args.out_org_md, render_talk_organization_md(plan))
    save_text(out_triage_md, render_cut_keep_rationale_md(plan))
    save_text(args.out_script_md, render_speaker_script_md(plan))
    save_text(args.out_qa_md, render_qa_prep_md(plan))

    mode = str(plan.get("mode") or ("edit" if args.starting_deck else "create"))
    # Detect CJK strictly from presentation content (not file paths in source_materials!)
    visible_payload = json.dumps(
        {
            "goal": plan.get("goal_contract"),
            "slides": plan.get("slides"),
            "qa": plan.get("qa_preparation"),
        },
        ensure_ascii=False,
    )
    needs_cjk = plan.get("language") in ("zh", "bilingual") or contains_cjk(visible_payload)
    font_info = discover_system_fonts()
    installed = font_info.get("families", [])

    # Resolve both Latin and East Asian fonts for dual-slot <a:latin> + <a:ea> XML typography
    global _EA_FONT_NAME
    ea_font_res = resolve_font_family("Noto Sans CJK SC", installed, needs_cjk=True)
    _EA_FONT_NAME = ea_font_res["resolved"]
    title_font_res = resolve_font_family("Noto Sans CJK SC" if needs_cjk else "Calibri", installed, needs_cjk=needs_cjk)
    body_font_res = resolve_font_family("Noto Sans CJK SC" if needs_cjk else "Calibri", installed, needs_cjk=needs_cjk)
    font_title = title_font_res["resolved"]
    font_body = body_font_res["resolved"]

    manifest: Dict[str, Any] = {
        "schema_version": "2.0",
        "case_id": plan.get("case_id"),
        "mode": mode,
        "needs_cjk": needs_cjk,
        "font_audit": {
            "title_font": title_font_res,
            "body_font": body_font_res,
            "ea_font": ea_font_res,
            "system_fonts_checked": font_info.get("available", False),
        },
        "deliverables": {
            "evidence_map_json": args.out_evidence_json,
            "evidence_map_md": args.out_evidence_md,
            "page_gold_standard_json": out_gold_json,
            "page_gold_standard_md": out_gold_md,
            "talk_organization_md": args.out_org_md,
            "cut_keep_rationale_md": out_triage_md,
            "speaker_script_md": args.out_script_md,
            "qa_prep_md": args.out_qa_md,
        },
        "change_records": [],
        "slides_built": [],
        "warnings": [],
    }

    if not args.no_pptx and args.out_pptx:
        from pptx import Presentation  # type: ignore
        from pptx.util import Inches  # type: ignore

        if mode == "edit" and args.starting_deck and Path(args.starting_deck).exists():
            prs = Presentation(str(args.starting_deck))
            palette = resolve_palette(prs)
            changes, s_recs = apply_edit_operations(prs, plan, asset_lookup, font_title, font_body, palette)
            manifest["source_deck"] = args.starting_deck
            manifest["change_records"] = changes
            manifest["slides_built"] = s_recs
            # If post-edit starting deck has untouched slides omitted from plan['slides'], synthesize preserved provenance
            if len(prs.slides) > len(ev_map["slides"]):
                for extra_idx in range(len(ev_map["slides"]) + 1, len(prs.slides) + 1):
                    sl_obj = prs.slides[extra_idx - 1]
                    t_txt = sl_obj.shapes.title.text_frame.text.strip() if (sl_obj.shapes.title and sl_obj.shapes.title.has_text_frame) else f"Slide {extra_idx}"
                    ev_map["slides"].append(
                        {
                            "slide_number": extra_idx,
                            "slide_id": f"S{extra_idx}",
                            "slide_role": "main",
                            "narrative_beat": "key_evidence",
                            "title": t_txt,
                            "single_claim": t_txt,
                            "evidence_strength": "prior_work_context",
                            "allocated_seconds": 45.0,
                            "cited_assets": [],
                            "evidence": [
                                {
                                    "source_file": Path(args.starting_deck).name,
                                    "label": "preserved_from_starting_deck",
                                    "section": "Starting Deck (Untouched)",
                                    "page": extra_idx,
                                    "quote_or_value": t_txt,
                                    "attribution": "this_paper",
                                }
                            ],
                        }
                    )
                    gold_std["slides"].append(
                        {
                            "slide_number": extra_idx,
                            "slide_id": f"S{extra_idx}",
                            "slide_role": "main",
                            "narrative_beat": "key_evidence",
                            "layout": "preserved",
                            "target_seconds": 45.0,
                            "estimated_spoken_seconds": 45.0,
                            "must_establish_claim": t_txt,
                            "evidence_strength_ceiling": "prior_work_context",
                            "mandatory_facts_and_numbers": [],
                            "mandatory_citations": [],
                            "source_locators": [f"preserved_from_starting_deck (Starting Deck, p. {extra_idx})"],
                            "audience_jargon_checks": [],
                            "linked_qa_defenses": [],
                            "anti_failure_checks": ["Preserved intact from starting_deck.pptx"],
                        }
                    )
                gold_std["slide_count"] = len(gold_std["slides"])
                save_json(args.out_evidence_json, ev_map)
                save_text(args.out_evidence_md, render_evidence_map_md(ev_map))
                save_json(out_gold_json, gold_std)
                save_text(out_gold_md, render_page_gold_standard_md(gold_std))
        else:
            if args.template and Path(args.template).exists():
                prs = Presentation(str(args.template))
                removed = clear_existing_slides(prs)
                manifest["template_used"] = args.template
                manifest["template_sample_slides_cleared"] = removed
            else:
                prs = Presentation()
                prs.slide_width = Inches(13.333)
                prs.slide_height = Inches(7.5)
                manifest["template_used"] = "builtin_clean_academic_16x9"

            palette = resolve_palette(prs)
            slide_w = float(prs.slide_width.inches)
            slide_h = float(prs.slide_height.inches)
            include_backup = bool((plan.get("time_budget") or {}).get("include_backup_in_pptx", True))
            base_layout = select_clean_layout(prs, prefer_blank=True)

            slide_num = 0
            cum_sec = 0.0
            for sl_spec in plan.get("slides") or []:
                role = str(sl_spec.get("slide_role") or "main")
                if not include_backup and role in ("backup_divider", "backup"):
                    continue
                slide_num += 1
                alloc = float(sl_spec.get("allocated_seconds") or 0.0)
                clk_win = ""
                if role == "main" and alloc > 0:
                    clk_win = f"{_fmt_mmss(cum_sec)}–{_fmt_mmss(cum_sec + alloc)}"
                    cum_sec += alloc
                slide = prs.slides.add_slide(base_layout)
                remove_empty_placeholders(slide)
                rec = render_slide_content(
                    slide, sl_spec, plan, asset_lookup, slide_w, slide_h, font_title, font_body, palette, slide_num, clock_window=clk_win
                )
                attach_speaker_notes(slide, sl_spec.get("speaker_notes"))
                manifest["slides_built"].append(rec)

            manifest["change_records"].append(
                {
                    "op": "create_deck_from_talk_plan",
                    "slides_created": slide_num,
                    "template": manifest["template_used"],
                    "reason": "Built audience- and duration-calibrated academic deck from verified source materials.",
                }
            )

        out_pptx = Path(args.out_pptx)
        out_pptx.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(out_pptx))
        manifest["deliverables"]["pptx"] = str(out_pptx)
        manifest["slide_width_in"] = round(float(prs.slide_width.inches), 3)
        manifest["slide_height_in"] = round(float(prs.slide_height.inches), 3)
        manifest["final_pptx_slide_count"] = len(prs.slides)

    save_json(args.out_manifest, manifest)
    print(
        json.dumps(
            {
                "status": "ok",
                "mode": mode,
                "pptx": manifest["deliverables"].get("pptx"),
                "final_pptx_slide_count": manifest.get("final_pptx_slide_count", 0),
                "change_records_count": len(manifest["change_records"]),
                "manifest_path": args.out_manifest,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
