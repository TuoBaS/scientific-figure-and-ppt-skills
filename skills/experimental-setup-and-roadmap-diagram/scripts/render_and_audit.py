#!/usr/bin/env python3
"""Multi-tier SVG->PDF/PNG renderer and comprehensive DOM, scientific-fidelity, and Pillow visual QA auditor."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (
    HARD_BLOCKER_CODES,
    PLACEHOLDER_REGEX,
    UNIT_DIMENSION_MAP,
    canonical_unit,
    discover_font_stack,
    estimate_text_width,
    extract_parameters_from_text,
    has_cjk,
    is_derived_from_source_numbers,
    read_json,
    wcag_contrast_ratio,
    write_json,
)


def _local_tag(el: ET.Element) -> str:
    return el.tag.split("}")[-1] if "}" in el.tag else el.tag


def _parse_svg_dims(svg_path: Path) -> Tuple[float, float]:
    try:
        root = ET.parse(str(svg_path)).getroot()
        vb = root.attrib.get("viewBox", "")
        parts = [p for p in re.split(r"[\s,]+", vb.strip()) if p]
        if len(parts) == 4:
            return float(parts[2]), float(parts[3])
        w = float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "1000") or "1000") or 1000)
        h = float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "600") or "600") or 600)
        return w, h
    except Exception:
        return 1000.0, 600.0


def _find_browser_binary() -> Optional[str]:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    if os.name == "nt":
        for cand in (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ):
            if os.path.exists(cand):
                return cand
    return None


def _render_via_rsvg(svg_path: Path, pdf_path: Optional[Path], png_path: Optional[Path], dpi: int) -> Tuple[bool, str]:
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        return False, "rsvg-convert not installed"
    try:
        if pdf_path:
            r1 = subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)], capture_output=True, text=True, timeout=30)
            if r1.returncode != 0 or not pdf_path.exists() or pdf_path.stat().st_size < 300:
                return False, f"rsvg-convert PDF failed: {r1.stderr.strip()}"
        if png_path:
            r2 = subprocess.run([rsvg, "-f", "png", "-d", str(dpi), "-p", str(dpi), "-o", str(png_path), str(svg_path)], capture_output=True, text=True, timeout=30)
            if r2.returncode != 0 or not png_path.exists() or png_path.stat().st_size < 300:
                return False, f"rsvg-convert PNG failed: {r2.stderr.strip()}"
        return True, "rsvg-convert"
    except Exception as exc:
        return False, f"rsvg-convert error: {exc}"


def _render_via_inkscape(svg_path: Path, pdf_path: Optional[Path], png_path: Optional[Path], dpi: int) -> Tuple[bool, str]:
    ink = shutil.which("inkscape")
    if not ink:
        return False, "inkscape not installed"
    try:
        if pdf_path:
            r1 = subprocess.run([ink, str(svg_path), "--export-type=pdf", f"--export-filename={pdf_path}"], capture_output=True, text=True, timeout=45)
            if r1.returncode != 0 or not pdf_path.exists() or pdf_path.stat().st_size < 300:
                return False, f"inkscape PDF failed: {r1.stderr.strip()}"
        if png_path:
            r2 = subprocess.run([ink, str(svg_path), "--export-type=png", f"--export-dpi={dpi}", f"--export-filename={png_path}"], capture_output=True, text=True, timeout=45)
            if r2.returncode != 0 or not png_path.exists() or png_path.stat().st_size < 300:
                return False, f"inkscape PNG failed: {r2.stderr.strip()}"
        return True, "inkscape"
    except Exception as exc:
        return False, f"inkscape error: {exc}"


def _render_via_cairosvg(svg_path: Path, pdf_path: Optional[Path], png_path: Optional[Path], dpi: int) -> Tuple[bool, str]:
    try:
        import cairosvg  # type: ignore
    except Exception:
        return False, "cairosvg not installed"
    try:
        if pdf_path:
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
        if png_path:
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=max(1.0, dpi / 96.0))
        ok_pdf = (not pdf_path) or (pdf_path.exists() and pdf_path.stat().st_size >= 300)
        ok_png = (not png_path) or (png_path.exists() and png_path.stat().st_size >= 300)
        return (ok_pdf and ok_png), "cairosvg"
    except Exception as exc:
        return False, f"cairosvg error: {exc}"


def _render_via_browser(svg_path: Path, pdf_path: Optional[Path], png_path: Optional[Path], dpi: int) -> Tuple[bool, str]:
    browser = _find_browser_binary()
    if not browser:
        return False, "headless browser not found"

    w, h = _parse_svg_dims(svg_path)
    wi, hi = max(100, int(round(w))), max(100, int(round(h)))
    scale = max(2, min(3, int(round(dpi / 96.0))))
    svg_text = svg_path.read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="svg_render_") as tmpd:
        html_file = Path(tmpd) / "render.html"
        html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            f"<style>@page {{ size: {wi}px {hi}px; margin: 0; }} "
            "html, body { margin: 0; padding: 0; background: #ffffff; overflow: hidden; } "
            "svg { display: block; }</style></head><body>"
            f"{svg_text}</body></html>"
        )
        html_file.write_text(html, encoding="utf-8")
        file_url = html_file.resolve().as_uri()

        base_flags = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--disable-extensions",
        ]
        if os.name != "nt":
            base_flags.extend(["--no-sandbox", "--disable-dev-shm-usage"])

        png_ok = True
        pdf_ok = True
        try:
            if png_path:
                cmd_png = base_flags + [
                    f"--force-device-scale-factor={scale}",
                    f"--window-size={wi},{hi}",
                    f"--screenshot={png_path.resolve()}",
                    file_url,
                ]
                r_png = subprocess.run(cmd_png, capture_output=True, text=True, timeout=35)
                png_ok = r_png.returncode == 0 and png_path.exists() and png_path.stat().st_size >= 400
            if pdf_path:
                cmd_pdf = base_flags + [
                    "--print-to-pdf-no-header",
                    f"--print-to-pdf={pdf_path.resolve()}",
                    file_url,
                ]
                r_pdf = subprocess.run(cmd_pdf, capture_output=True, text=True, timeout=35)
                pdf_ok = r_pdf.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size >= 400
                if not pdf_ok:
                    # Try PyMuPDF vector PDF fallback while keeping crisp browser PNG
                    try:
                        import pymupdf  # type: ignore

                        doc = pymupdf.open(str(svg_path))
                        pdf_bytes = doc.convert_to_pdf()
                        pdf_path.write_bytes(pdf_bytes)
                        doc.close()
                        pdf_ok = pdf_path.exists() and pdf_path.stat().st_size >= 400
                    except Exception:
                        pass
            if png_ok and pdf_ok:
                return True, f"browser:{Path(browser).name}"
            return False, f"browser render incomplete (png_ok={png_ok}, pdf_ok={pdf_ok})"
        except Exception as exc:
            return False, f"browser error: {exc}"


def _render_via_pymupdf(svg_path: Path, pdf_path: Optional[Path], png_path: Optional[Path], dpi: int) -> Tuple[bool, str]:
    try:
        import pymupdf  # type: ignore
    except Exception:
        return False, "pymupdf not installed"
    try:
        doc = pymupdf.open(str(svg_path))
        if pdf_path:
            pdf_bytes = doc.convert_to_pdf()
            pdf_path.write_bytes(pdf_bytes)
        if png_path:
            pix = doc[0].get_pixmap(dpi=dpi)
            pix.save(str(png_path))
        doc.close()
        ok_pdf = (not pdf_path) or (pdf_path.exists() and pdf_path.stat().st_size >= 300)
        ok_png = (not png_path) or (png_path.exists() and png_path.stat().st_size >= 300)
        return (ok_pdf and ok_png), "pymupdf"
    except Exception as exc:
        return False, f"pymupdf error: {exc}"


def render_svg_outputs(
    svg_path: Path,
    pdf_path: Optional[Path],
    png_path: Optional[Path],
    dpi: int = 220,
    force_renderer: str = "auto",
) -> Dict[str, Any]:
    """Render SVG to PDF and high-DPI PNG through a deterministic multi-tier fallback chain."""
    if pdf_path:
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if png_path:
        png_path.parent.mkdir(parents=True, exist_ok=True)

    if force_renderer == "none":
        return {
            "ok": False,
            "renderer": "renderer_unavailable",
            "attempts": [{"tier": "forced_none", "ok": False, "detail": "Forced renderer_unavailable for testing"}],
            "pdf_exists": False,
            "png_exists": False,
        }

    tiers = [
        ("rsvg-convert", _render_via_rsvg),
        ("inkscape", _render_via_inkscape),
        ("cairosvg", _render_via_cairosvg),
        ("browser", _render_via_browser),
        ("pymupdf", _render_via_pymupdf),
    ]
    if force_renderer != "auto":
        tiers = [t for t in tiers if t[0] == force_renderer]

    attempts: List[Dict[str, Any]] = []
    for name, fn in tiers:
        ok, detail = fn(svg_path, pdf_path, png_path, dpi)
        attempts.append({"tier": name, "ok": ok, "detail": detail})
        if ok:
            return {
                "ok": True,
                "renderer": detail,
                "tier": name,
                "attempts": attempts,
                "pdf_exists": bool(pdf_path and pdf_path.exists()),
                "png_exists": bool(png_path and png_path.exists()),
                "pdf_bytes": pdf_path.stat().st_size if (pdf_path and pdf_path.exists()) else 0,
                "png_bytes": png_path.stat().st_size if (png_path and png_path.exists()) else 0,
            }

    return {
        "ok": False,
        "renderer": "renderer_unavailable",
        "tier": "none",
        "attempts": attempts,
        "pdf_exists": bool(pdf_path and pdf_path.exists()),
        "png_exists": bool(png_path and png_path.exists()),
        "pdf_bytes": 0,
        "png_bytes": 0,
    }


# ---------------------------------------------------------------------------
# Pure-Pillow Visual Audit
# ---------------------------------------------------------------------------

def _pillow_visual_audit(png_path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {"available": False, "ok": False}
    if not png_path.exists():
        info["error"] = "PNG file missing"
        return info
    try:
        from PIL import Image  # type: ignore
    except Exception:
        info["error"] = "Pillow not installed"
        return info

    try:
        raw_img = Image.open(str(png_path))
        dpi_meta = raw_img.info.get("dpi")
        img = raw_img.convert("RGB")
        w, h = img.size
        # High-pixel-width PNGs (>= 1000 px) without pHYs DPI metadata pass cleanly
        dpi_val = float(dpi_meta[0]) if isinstance(dpi_meta, (tuple, list)) and dpi_meta else 0.0
        resolution_ok = (dpi_val >= 144.0) or (w >= 1000) or (h >= 1000)
        # Downsample cleanly for fast O(1) pixel analysis
        thumb = img.resize((min(w, 600), max(1, int(h * min(w, 600) / max(1, w)))))
        pixels = list(thumb.getdata())
        total = max(1, len(pixels))
        non_white = sum(1 for r, g, b in pixels if r < 246 or g < 246 or b < 246)
        dark_ink = sum(1 for r, g, b in pixels if (r + g + b) / 3.0 < 180)
        ink_ratio = non_white / total
        dark_ratio = dark_ink / total
        unique_colors = len(set((r // 16, g // 16, b // 16) for r, g, b in pixels[::3]))

        # Check outer 2px border on full image for unexpected dark ink clipping
        border_dark = 0
        border_total = 0
        for x in range(0, w, max(1, w // 200)):
            for y in (0, 1, h - 2, h - 1):
                if 0 <= y < h:
                    r, g, b = img.getpixel((x, y))
                    border_total += 1
                    if (r + g + b) / 3.0 < 110:
                        border_dark += 1

        info = {
            "available": True,
            "ok": non_white > 100 and unique_colors >= 3,
            "width_px": w,
            "height_px": h,
            "dpi_metadata": round(dpi_val, 1) if dpi_val > 0 else None,
            "resolution_ok": resolution_ok,
            "aspect_ratio": round(w / max(1, h), 3),
            "non_white_ratio": round(ink_ratio, 4),
            "dark_ink_ratio": round(dark_ratio, 4),
            "quantized_color_bins": unique_colors,
            "border_clip_ratio": round(border_dark / max(1, border_total), 4),
        }
        return info
    except Exception as exc:
        info["error"] = f"Pillow inspect error: {exc}"
        return info


# ---------------------------------------------------------------------------
# SVG DOM + Engineering + Physics + Parameter Fidelity Audit
# ---------------------------------------------------------------------------

def _parse_translate(transform: str) -> Tuple[float, float]:
    """Sum all translate(dx[,dy]) and matrix(..., e, f) offsets on a transform attribute."""
    if not transform:
        return 0.0, 0.0
    tx, ty = 0.0, 0.0
    for m in re.finditer(r"translate\(\s*([-+]?\d+(?:\.\d+)?)\s*(?:[,\s]\s*([-+]?\d+(?:\.\d+)?))?\s*\)", transform):
        tx += float(m.group(1))
        ty += float(m.group(2) or 0.0)
    for m in re.finditer(
        r"matrix\(\s*[-+]?\d+(?:\.\d+)?[\s,]+[-+]?\d+(?:\.\d+)?[\s,]+[-+]?\d+(?:\.\d+)?[\s,]+[-+]?\d+(?:\.\d+)?[\s,]+([-+]?\d+(?:\.\d+)?)[\s,]+([-+]?\d+(?:\.\d+)?)\s*\)",
        transform,
    ):
        tx += float(m.group(1))
        ty += float(m.group(2))
    return tx, ty


def _has_rotation(transform: str) -> bool:
    return bool(re.search(r"rotate\(", transform or ""))


def _overlap_ratio(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax1 + aw, bx1 + bw), min(ay1 + ah, by1 + bh)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    min_area = max(1.0, min(aw * ah, bw * bh))
    return inter / min_area


def audit_diagram(
    svg_path: Path,
    render_info: Dict[str, Any],
    png_path: Optional[Path] = None,
    ir_data: Optional[Dict[str, Any]] = None,
    source_facts: Optional[List[Dict[str, Any]]] = None,
    svg_diff: Optional[Dict[str, Any]] = None,
    require_exports: bool = True,
    audit_mode: str = "build",
) -> Dict[str, Any]:
    hard_blockers: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def add_blocker(code: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        hard_blockers.append({"code": code, "severity": "hard_blocker", "message": message, "details": details or {}})

    def add_warning(code: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        warnings.append({"code": code, "severity": "warning", "message": message, "details": details or {}})

    # 1. XML Validity
    if not svg_path.exists():
        add_blocker("SVG_MISSING_OR_INVALID_XML", f"SVG file does not exist: {svg_path}")
        return _finalize_audit(hard_blockers, warnings, render_info, {}, {})

    raw_svg = svg_path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.parse(str(svg_path)).getroot()
    except Exception as exc:
        add_blocker("SVG_MISSING_OR_INVALID_XML", f"Malformed SVG XML: {exc}")
        return _finalize_audit(hard_blockers, warnings, render_info, {}, {})

    vb_w, vb_h = _parse_svg_dims(svg_path)

    # Walk SVG DOM tracking accumulated translate transforms
    text_boxes: List[Dict[str, Any]] = []
    entity_ids_in_svg: set = set()
    flows_in_svg: List[Dict[str, Any]] = []
    legend_modalities: set = set()
    has_legend_group = False
    top_g_count = 0
    total_g_count = 0
    vector_shape_count = 0
    raster_image_count = 0
    uses_dasharray = "stroke-dasharray" in raw_svg
    all_text_joined: List[str] = []

    for child in root:
        if _local_tag(child) == "g":
            top_g_count += 1

    def _walk(el: ET.Element, ox: float, oy: float, in_legend: bool) -> None:
        nonlocal has_legend_group, vector_shape_count, raster_image_count, total_g_count
        tr_str = el.attrib.get("transform", "")
        dx, dy = _parse_translate(tr_str)
        cx, cy = ox + dx, oy + dy
        t = _local_tag(el)

        if t == "g":
            total_g_count += 1
            gid = el.attrib.get("id", "")
            gcls = el.attrib.get("class", "")
            if gid == "layer-legend" or el.attrib.get("data-legend") == "true" or "legend" in gid.lower():
                has_legend_group = True
                in_legend = True
            if el.attrib.get("data-entity-id"):
                entity_ids_in_svg.add(el.attrib["data-entity-id"])
            if el.attrib.get("data-flow-id") and "diagram-flow" in gcls:
                path_el = next((c for c in el if _local_tag(c) in ("path", "line", "polyline")), None)
                d_val = path_el.attrib.get("d", "") if path_el is not None else ""
                flows_in_svg.append({
                    "id": el.attrib.get("data-flow-id", ""),
                    "source": el.attrib.get("data-source", ""),
                    "target": el.attrib.get("data-target", ""),
                    "modality": el.attrib.get("data-modality", ""),
                    "has_geometry": bool(d_val or (path_el is not None and _local_tag(path_el) == "line")),
                })
            if in_legend and el.attrib.get("data-modality"):
                legend_modalities.add(el.attrib["data-modality"])

        elif t in ("rect", "circle", "ellipse", "path", "line", "polygon", "polyline"):
            vector_shape_count += 1
        elif t == "image":
            raster_image_count += 1
        elif t == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                all_text_joined.append(txt)
                try:
                    tx = float(el.attrib.get("x", "0")) + cx
                    ty = float(el.attrib.get("y", "0")) + cy
                    fsize = float(re.sub(r"[^0-9.]", "", el.attrib.get("font-size", "11") or "11") or 11)
                except Exception:
                    tx, ty, fsize = cx, cy, 11.0
                bold = str(el.attrib.get("font-weight", "")).lower() in ("bold", "700", "600")
                tw = estimate_text_width(txt, fsize, bold=bold)
                th = fsize * 1.15
                anchor = el.attrib.get("text-anchor", "start")
                rotated = _has_rotation(tr_str)
                if rotated:
                    # Rotated text (e.g., vertical Y-axis title) swaps width/height around (tx, ty)
                    bx = tx - th / 2.0
                    by = ty - tw / 2.0
                    bw_eff, bh_eff = th, tw
                else:
                    if anchor == "middle":
                        bx = tx - tw / 2.0
                    elif anchor == "end":
                        bx = tx - tw
                    else:
                        bx = tx
                    by = ty - fsize * 0.85
                    bw_eff, bh_eff = tw, th
                text_boxes.append({
                    "text": txt,
                    "bbox": (bx, by, bw_eff, bh_eff),
                    "fill": el.attrib.get("fill", "#0F172A"),
                    "font_size": fsize,
                    "rotated": rotated,
                })
                if len(txt) > 105:
                    add_warning("LONG_LABEL_TEXT", f"Long single-line text ({len(txt)} chars): {txt[:50]}...")

        for ch in el:
            _walk(ch, cx, cy, in_legend)

    _walk(root, 0.0, 0.0, False)

    # 2. Editability Check
    if len(text_boxes) == 0:
        add_blocker("NON_EDITABLE_OUTPUT", "SVG contains zero editable <text> elements (text may be missing or flattened to paths).")
    if raster_image_count > 0 and vector_shape_count < 3:
        add_blocker("NON_EDITABLE_OUTPUT", "SVG appears to wrap a raster <image> without editable vector elements.")
    if total_g_count == 0:
        add_blocker("NON_EDITABLE_OUTPUT", "SVG lacks semantic <g> layer groups for clean editing.")

    # 3. Connectivity & Dangling Flow Check (both SVG DOM and IR)
    ir_entity_ids = {e["id"] for e in (ir_data or {}).get("entities", []) if isinstance(e, dict) and e.get("id")}
    known_entities = entity_ids_in_svg | ir_entity_ids

    for fl in flows_in_svg:
        if not fl["has_geometry"]:
            add_blocker("DISCONNECTED_OR_DANGLING_FLOW", f"Flow '{fl['id']}' has empty or missing path geometry.", fl)
        if known_entities:
            if fl["source"] and fl["source"] not in known_entities:
                add_blocker("DISCONNECTED_OR_DANGLING_FLOW", f"Flow '{fl['id']}' source '{fl['source']}' not found in entities.", fl)
            if fl["target"] and fl["target"] not in known_entities:
                add_blocker("DISCONNECTED_OR_DANGLING_FLOW", f"Flow '{fl['id']}' target '{fl['target']}' not found in entities.", fl)

    if ir_data and isinstance(ir_data.get("flows"), list):
        for fl in ir_data["flows"]:
            s, t = fl.get("source", ""), fl.get("target", "")
            if not s or not t or s not in ir_entity_ids or t not in ir_entity_ids:
                add_blocker(
                    "DISCONNECTED_OR_DANGLING_FLOW",
                    f"IR flow '{fl.get('id', '?')}' references missing entity (source='{s}', target='{t}').",
                    {"flow_id": fl.get("id", ""), "source": s, "target": t},
                )

    # 4. Modality-Legend Parity Check (advisory in edit / Path B audit-existing for custom SVG legends)
    is_existing_mode = audit_mode in ("edit", "audit-existing")
    rendered_modalities = {fl["modality"] for fl in flows_in_svg if fl.get("modality")}
    if len(rendered_modalities) >= 2:
        if not has_legend_group:
            msg = f"Diagram renders {len(rendered_modalities)} distinct flow modalities ({sorted(rendered_modalities)}) without a tagged legend layer."
            if is_existing_mode:
                add_warning("MISSING_MODALITY_LEGEND_ADVISORY", msg)
            else:
                add_blocker("MISSING_MODALITY_LEGEND", msg)
        else:
            missing_in_legend = sorted(rendered_modalities - legend_modalities)
            if missing_in_legend:
                msg = f"Legend omits rendered flow modalities: {missing_in_legend}."
                det = {"missing": missing_in_legend, "rendered": sorted(rendered_modalities)}
                if is_existing_mode:
                    add_warning("MISSING_MODALITY_LEGEND_ADVISORY", msg, det)
                else:
                    add_blocker("MISSING_MODALITY_LEGEND", msg, det)
    elif len(rendered_modalities) == 1 and (ir_data or {}).get("show_legend", True) and not has_legend_group:
        if is_existing_mode:
            add_warning("MISSING_MODALITY_LEGEND_ADVISORY", "Legend layer <g id='layer-legend'> not tagged in existing/bespoke SVG.")
        else:
            add_blocker("MISSING_MODALITY_LEGEND", "Legend requested (show_legend=true) but <g id='layer-legend'> is missing.")

    # 5. Calibrated Physical Dimension Contradiction Check vs Unverified Parameter Advisory
    PHYSICAL_DIMS = {
        "length", "power", "voltage", "current", "freq", "pressure",
        "temp", "flow", "volume", "conc", "mass", "speed", "rcf",
    }
    facts = list(source_facts or [])
    if ir_data and isinstance(ir_data.get("source_facts"), list):
        facts.extend(ir_data["source_facts"])
    if facts:
        fact_dims_by_val: Dict[str, set] = {}
        fact_units_by_val: Dict[str, set] = {}
        fact_by_val_dim: Dict[Tuple[str, str], set] = {}
        source_nums: List[float] = []
        for f in facts:
            if isinstance(f, dict):
                val = str(f.get("value", "")).strip()
                unit = canonical_unit(str(f.get("unit", "")).strip())
            elif isinstance(f, str):
                parsed = extract_parameters_from_text(f)
                if not parsed:
                    continue
                val, unit = parsed[0]["value"], parsed[0]["unit"]
            else:
                continue
            try:
                source_nums.append(float(val))
            except Exception:
                pass
            dim = UNIT_DIMENSION_MAP.get(unit, "")
            if val and unit and dim:
                fact_dims_by_val.setdefault(val, set()).add(dim)
                fact_units_by_val.setdefault(val, set()).add(unit)
                fact_by_val_dim.setdefault((val, dim), set()).add(unit)

        svg_params = extract_parameters_from_text("\n".join(all_text_joined), source_file=str(svg_path.name))
        unverified_advisories: List[str] = []
        for sp in svg_params:
            val, unit, dim = sp["value"], sp["unit"], sp["dimension"]
            if dim not in PHYSICAL_DIMS:
                continue
            src_dims = fact_dims_by_val.get(val, set()) & PHYSICAL_DIMS
            if src_dims and dim not in src_dims:
                # Genuine physical dimension contradiction (e.g., 50 mV vs source 50 mA, or 37 nm vs source 37 °C)
                add_blocker(
                    "PHYSICAL_UNIT_CONTRADICTION",
                    f"Physical unit dimension contradiction vs source: SVG shows '{val} {unit}' ({dim}), while source specifies {val} {sorted(fact_units_by_val.get(val, set()))} ({sorted(src_dims)}).",
                    {"svg_param": sp["raw"], "svg_dimension": dim, "source_units": sorted(fact_units_by_val.get(val, set())), "source_dimensions": sorted(src_dims)},
                )
            elif (val, dim) in fact_by_val_dim and unit not in fact_by_val_dim[(val, dim)]:
                unverified_advisories.append(
                    f"'{val} {unit}' scale differs from source {val} {sorted(fact_by_val_dim[(val, dim)])}"
                )
            elif val not in fact_dims_by_val:
                try:
                    if not is_derived_from_source_numbers(float(val), source_nums):
                        unverified_advisories.append(f"'{val} {unit}' not directly listed in source_facts")
                except Exception:
                    pass
        if unverified_advisories:
            add_warning(
                "UNVERIFIED_PARAMETER_ADVISORY",
                f"{len(unverified_advisories)} parameter(s) differ in formatting/scale or were not explicitly listed in source_facts (advisory only).",
                {"items": unverified_advisories[:8]},
            )

    # 6. Calibrated Text Clipping & Severe Text-to-Text Overlap Check (skip rotated text!)
    non_rotated_boxes = [tb for tb in text_boxes if not tb.get("rotated")]
    extreme_clipped: List[str] = []
    margin_tight: List[str] = []
    for tb in non_rotated_boxes:
        bx, by, bw, bh = tb["bbox"]
        over_l = -bx
        over_t = -by
        over_r = (bx + bw) - vb_w
        over_b = (by + bh) - vb_h
        max_over = max(over_l, over_t, over_r, over_b)
        if max_over > 80.0:
            extreme_clipped.append(f"'{tb['text'][:35]}' at ({bx:.0f},{by:.0f},{bw:.0f}x{bh:.0f}) outside {vb_w:.0f}x{vb_h:.0f} by {max_over:.0f}px")
        elif max_over > 18.0:
            margin_tight.append(f"'{tb['text'][:35]}' near border ({max_over:.0f}px)")

    if extreme_clipped:
        add_blocker("SEVERE_TEXT_OVERLAP_OR_CLIPPING", f"{len(extreme_clipped)} text element(s) clipped >80px outside SVG viewBox.", {"clipped": extreme_clipped[:8]})
    if margin_tight:
        add_warning("BORDER_MARGIN_ADVISORY", f"{len(margin_tight)} text element(s) sit close to or slightly beyond viewBox margin (<=80px; advisory only).", {"items": margin_tight[:8]})

    catastrophic_overlaps: List[str] = []
    tight_overlaps: List[str] = []
    for i in range(len(non_rotated_boxes)):
        for j in range(i + 1, len(non_rotated_boxes)):
            ratio = _overlap_ratio(non_rotated_boxes[i]["bbox"], non_rotated_boxes[j]["bbox"])
            if ratio > 0.48:
                catastrophic_overlaps.append(f"'{non_rotated_boxes[i]['text'][:25]}' overlaps '{non_rotated_boxes[j]['text'][:25]}' ({ratio:.2f})")
            elif ratio > 0.32:
                tight_overlaps.append(f"'{non_rotated_boxes[i]['text'][:25]}' near '{non_rotated_boxes[j]['text'][:25]}' ({ratio:.2f})")

    if catastrophic_overlaps:
        if is_existing_mode:
            add_warning("MINOR_TEXT_TIGHTNESS", f"{len(catastrophic_overlaps)} overlapping text pair(s) in existing/bespoke SVG (advisory in {audit_mode} mode).", {"overlaps": catastrophic_overlaps[:8]})
        else:
            add_blocker("SEVERE_TEXT_OVERLAP_OR_CLIPPING", f"{len(catastrophic_overlaps)} catastrophic text-to-text overlap(s) (>48%) detected.", {"overlaps": catastrophic_overlaps[:8]})
    elif tight_overlaps:
        add_warning("MINOR_TEXT_TIGHTNESS", f"{len(tight_overlaps)} tight text pair(s) detected (advisory only).", {"tight": tight_overlaps[:5]})

    # Word-boundary literal placeholder check (hard blocker for TODO/TBD/FIXME/XXX/PLACEHOLDER; never triggers on ectodomain/methodological)
    placeholder_hits = PLACEHOLDER_REGEX.findall("\n".join(all_text_joined))
    if placeholder_hits:
        add_blocker("PLACEHOLDER_TOKEN_DETECTED", f"Unresolved literal placeholder token(s) found in SVG text: {sorted(set(placeholder_hits))}.")

    # 7. Edit-mode Untouched Layer Integrity Check
    if svg_diff is not None and not svg_diff.get("untouched_integrity_ok", True):
        add_blocker(
            "UNTOUCHED_LAYER_CORRUPTED",
            f"Untouched SVG layers were unexpectedly modified: {svg_diff.get('untouched_layers_corrupted', [])}.",
            {"corrupted_layers": svg_diff.get("untouched_layers_corrupted", [])},
        )

    # 8. Export & Pillow Visual Audit
    pillow_info = _pillow_visual_audit(png_path) if png_path else {}
    if require_exports:
        if not render_info.get("ok"):
            add_blocker(
                "RENDERER_UNAVAILABLE_OR_EXPORT_FAILED",
                f"Export rendering failed (renderer={render_info.get('renderer', 'unknown')}).",
                {"attempts": render_info.get("attempts", [])},
            )
        elif pillow_info.get("available") and not pillow_info.get("ok"):
            add_blocker(
                "RENDERER_UNAVAILABLE_OR_EXPORT_FAILED",
                "Rendered PNG appears blank or severely corrupted on Pillow visual check.",
                pillow_info,
            )

    # 9. Advisory Warnings (never downgrade status to partial)
    if render_info.get("tier") == "pymupdf" and uses_dasharray:
        add_warning("FALLBACK_RENDERER_DASH_LIMITATION", "Rendered with pymupdf fallback; dashed SVG strokes may appear solid in raster preview (vector SVG preserves exact stroke-dasharray).")

    if has_cjk("\n".join(all_text_joined)):
        fonts = discover_font_stack()
        if not fonts.get("has_verified_cjk"):
            add_warning("CJK_FONT_FALLBACK_USED", "SVG contains CJK text and no verified CJK system font was reported by font discovery.")

    low_contrast_cnt = 0
    for tb in text_boxes:
        fill_c = tb["fill"]
        if fill_c.startswith("#") and fill_c.lower() not in ("#ffffff", "#fff", "#f1f5f9", "#e2e8f0"):
            if wcag_contrast_ratio(fill_c, "#FFFFFF") < 4.5:
                low_contrast_cnt += 1
    if low_contrast_cnt > 0:
        add_warning("LOW_CONTRAST_SECONDARY_TEXT", f"{low_contrast_cnt} text element(s) have WCAG contrast < 4.5 against white background.")

    if ir_data and ir_data.get("uncertainties"):
        add_warning("UNCERTAINTY_ITEMS_PRESENT", f"{len(ir_data['uncertainties'])} source uncertainty item(s) explicitly disclosed in diagram footer & metadata.")

    if pillow_info.get("available") and pillow_info.get("ok"):
        ink = pillow_info.get("non_white_ratio", 0.2)
        if ink < 0.015 or ink > 0.72:
            add_warning("DENSE_WHITESPACE_IMBALANCE", f"Visual ink coverage ratio is {ink:.3f} (recommended 0.03–0.65).")

    # Non-blocking visual craft metrics (pill clipping, nice chart ticks, overlap count, C14N layer preservation)
    pill_clip_warnings = 0
    for parent in root.iter():
        children = list(parent)
        for idx_c in range(len(children) - 1):
            c1, c2 = children[idx_c], children[idx_c + 1]
            if _local_tag(c1) == "rect" and _local_tag(c2) == "text":
                try:
                    rw = float(c1.attrib.get("width", "0"))
                    rh = float(c1.attrib.get("height", "0"))
                    if 12.0 <= rh <= 28.0 and rw > 0:
                        txt_c = "".join(c2.itertext()).strip()
                        fs_c = float(re.sub(r"[^0-9.]", "", c2.attrib.get("font-size", "9.5") or "9.5") or 9.5)
                        is_b = str(c2.attrib.get("font-weight", "")).lower() in ("bold", "700", "600")
                        if txt_c and estimate_text_width(txt_c, fs_c, bold=is_b) > (rw - 4.0):
                            pill_clip_warnings += 1
                except Exception:
                    pass

    nice_ticks_ok = True
    for el_c in root.iter():
        if _local_tag(el_c) == "g" and el_c.attrib.get("id") in ("layer-data-panel", "layer-charts"):
            tick_nums: List[float] = []
            for t_el in el_c.iter():
                if _local_tag(t_el) == "text" and t_el.attrib.get("text-anchor") == "end":
                    raw_t = "".join(t_el.itertext()).strip()
                    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", raw_t):
                        tick_nums.append(float(raw_t))
            if len(tick_nums) >= 3:
                diffs = [round(tick_nums[i + 1] - tick_nums[i], 3) for i in range(len(tick_nums) - 1)]
                if diffs and (max(diffs) - min(diffs)) > 0.25:
                    nice_ticks_ok = False

    pres_pct = svg_diff.get("untouched_xml_preservation_pct") if isinstance(svg_diff, dict) else None
    collat_cnt = int(svg_diff.get("collateral_damage_count", 0)) if isinstance(svg_diff, dict) else 0
    if pres_pct is None and isinstance(svg_diff, dict) and "untouched_layers_preserved" in svg_diff:
        n_p = len(svg_diff.get("untouched_layers_preserved", []))
        n_c = len(svg_diff.get("untouched_layers_corrupted", []))
        pres_pct = round(100.0 * n_p / max(1, n_p + n_c), 2)
        collat_cnt = n_c

    visual_craft_metrics = {
        "nice_axis_ticks_ok": nice_ticks_ok,
        "text_overlap_pairs": len(catastrophic_overlaps) + len(tight_overlaps),
        "pill_clipping_warnings": pill_clip_warnings,
        "untouched_xml_preservation_pct": pres_pct,
        "collateral_damage_count": collat_cnt,
        "self_check_pass": len(hard_blockers) == 0,
    }

    dom_stats = {
        "viewBox": [vb_w, vb_h],
        "top_level_groups": top_g_count,
        "text_element_count": len(text_boxes),
        "vector_shape_count": vector_shape_count,
        "entity_count_in_svg": len(entity_ids_in_svg),
        "flow_count_in_svg": len(flows_in_svg),
        "rendered_modalities": sorted(rendered_modalities),
        "legend_modalities": sorted(legend_modalities),
        "has_legend": has_legend_group,
        "contains_cjk": has_cjk("\n".join(all_text_joined)),
    }
    return _finalize_audit(hard_blockers, warnings, render_info, dom_stats, pillow_info, visual_craft_metrics)


def _finalize_audit(
    hard_blockers: List[Dict[str, Any]],
    warnings: List[Dict[str, Any]],
    render_info: Dict[str, Any],
    dom_stats: Dict[str, Any],
    pillow_info: Dict[str, Any],
    visual_craft_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "passed": len(hard_blockers) == 0,
        "self_check_pass": len(hard_blockers) == 0,
        "status": "completed" if len(hard_blockers) == 0 else "partial",
        "hard_blocker_count": len(hard_blockers),
        "warning_count": len(warnings),
        "hard_blockers": hard_blockers,
        "warnings": warnings,
        "render": render_info,
        "dom_stats": dom_stats,
        "visual_audit": pillow_info,
        "visual_craft_metrics": visual_craft_metrics or {},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Render SVG to PDF/PNG and run comprehensive scientific & visual QA.")
    parser.add_argument("--svg", required=True, help="Input editable .svg path.")
    parser.add_argument("--out-pdf", default="", help="Output vector .pdf path.")
    parser.add_argument("--out-png", default="", help="Output high-DPI .png path.")
    parser.add_argument("--out-audit", default="", help="Optional audit_report.json path.")
    parser.add_argument("--ir", default="", help="Optional diagram_ir.json path.")
    parser.add_argument("--source-facts", default="", help="Optional JSON file of verified source parameters.")
    parser.add_argument("--svg-diff", default="", help="Optional svg_diff.json path (for edit mode).")
    parser.add_argument("--dpi", type=int, default=220, help="PNG rendering DPI (default 220).")
    parser.add_argument("--force-renderer", default="auto", help="Force renderer tier or 'none' for testing.")
    parser.add_argument("--audit-mode", choices=["build", "edit", "audit-existing"], default="build", help="Audit mode calibration.")
    parser.add_argument("--skip-render", action="store_true", help="Skip PDF/PNG export and run DOM QA only.")
    args = parser.parse_args()

    svg_path = Path(args.svg)
    pdf_path = Path(args.out_pdf) if args.out_pdf else None
    png_path = Path(args.out_png) if args.out_png else None

    if args.skip_render:
        render_info = {"ok": True, "renderer": "skipped", "tier": "skipped", "attempts": []}
    else:
        render_info = render_svg_outputs(svg_path, pdf_path, png_path, dpi=args.dpi, force_renderer=args.force_renderer)

    ir_data = read_json(args.ir) if args.ir and Path(args.ir).exists() else None
    sf_data = read_json(args.source_facts) if args.source_facts and Path(args.source_facts).exists() else None
    diff_data = read_json(args.svg_diff) if args.svg_diff and Path(args.svg_diff).exists() else None

    audit = audit_diagram(
        svg_path=svg_path,
        render_info=render_info,
        png_path=png_path,
        ir_data=ir_data,
        source_facts=sf_data,
        svg_diff=diff_data,
        require_exports=(not args.skip_render and bool(pdf_path or png_path)),
        audit_mode=args.audit_mode,
    )
    if args.out_audit:
        write_json(args.out_audit, audit)

    print(
        f"[AUDIT] status={audit['status']} hard_blockers={audit['hard_blocker_count']} "
        f"warnings={audit['warning_count']} renderer={render_info.get('renderer')}"
    )
    for hb in audit["hard_blockers"]:
        print(f"  [HARD_BLOCKER] {hb['code']}: {hb['message']}")
    for w in audit["warnings"]:
        print(f"  [WARN] {w['code']}: {w['message']}")
    return 0 if audit["hard_blocker_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
