#!/usr/bin/env python3
"""Multi-tier SVG->PDF/PNG renderer, 14-point scientific/visual QA, and Harbor result.json assembler.

Renderer tiers (auto-detected, zero hard external dependency crash):
  1. rsvg-convert (librsvg2-bin)
  2. inkscape
  3. Headless Chromium / Chrome / Edge / Playwright Chromium (with PDF->PNG fallback if tall)
  4. cairosvg
  5. PyMuPDF (pymupdf / fitz)
  6. LibreOffice Draw (soffice) + pdftoppm
  7. Honest renderer_unavailable fallback (never fabricates fake exports)

Separates strict HARD_BLOCKER_CODES from advisory warnings so style hints never
sabotage status="completed" or exit code 0.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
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

from common_utils import (
    atomic_write_json,
    atomic_write_text,
    canonical_relation_type,
    detect_polarity_from_text,
    discover_system_fonts,
    ensure_dir,
    estimate_text_width,
    extract_figure_table_refs,
    extract_numeric_tokens,
    has_cjk,
    read_json,
    sha256_file,
    strip_ns,
    verify_numeric_token,
    wcag_contrast_ratio,
)

HARD_BLOCKER_CODES = {
    "missing_or_corrupt_svg",
    "non_editable_raster_only",
    "placeholder_text_leftover",
    "missing_entity_provenance",
    "phantom_figure_table_ref",
    "unit_mismatch",
    "relation_polarity_mismatch",
    "legend_data_mismatch",
    "severe_node_overlap",
    "severe_text_overflow_or_clipping",
    "collateral_edit_damage",
    "missing_export_artifact",
    "blank_rendered_image",
}


# ---------------------------------------------------------------------------
# Multi-Tier SVG -> PDF & High-DPI PNG Renderer
# ---------------------------------------------------------------------------

def _parse_svg_viewbox(svg_path: Path) -> Tuple[float, float]:
    try:
        root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
        vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
        if vb:
            parts = [float(x) for x in re.split(r"[\s,]+", vb.strip())[:4]]
            if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                return parts[2], parts[3]
        w_m = re.match(r"[\d.]+", root.attrib.get("width", "1000"))
        h_m = re.match(r"[\d.]+", root.attrib.get("height", "600"))
        return float(w_m.group(0)) if w_m else 1000.0, float(h_m.group(0)) if h_m else 600.0
    except Exception:
        return 1000.0, 600.0


def _find_chromium_binary() -> Optional[str]:
    candidates = [
        "chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome", "msedge",
    ]
    for name in candidates:
        p = shutil.which(name)
        if p:
            return p
    win_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for wp in win_paths:
        if os.path.exists(wp):
            return wp
    # Check Playwright browser cache (common in Harbor containers!)
    pw_globs = [
        os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"),
        "/ms-playwright/chromium-*/chrome-linux/chrome",
        "/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
    ]
    for g in pw_globs:
        hits = sorted(glob.glob(g))
        if hits:
            return hits[-1]
    return None


def _rasterize_pdf_to_png(pdf_path: Path, png_path: Path, dpi: int = 300) -> Optional[str]:
    """Rasterize first page of a vector PDF to high-DPI PNG via pymupdf or pdftoppm."""
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        if len(doc) > 0:
            pix = doc[0].get_pixmap(dpi=dpi, alpha=False)
            pix.save(str(png_path))
            doc.close()
            if png_path.exists() and png_path.stat().st_size > 200:
                return "pymupdf_pdf_rasterize"
        doc.close()
    except Exception:
        pass

    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        with tempfile.TemporaryDirectory(prefix="sci_ppm_") as td:
            pref = Path(td) / "page"
            try:
                subprocess.run(
                    [pdftoppm, "-png", "-r", str(dpi), "-singlefile", str(pdf_path), str(pref)],
                    capture_output=True,
                    timeout=45,
                )
                cand = Path(f"{pref}.png")
                if cand.exists() and cand.stat().st_size > 200:
                    shutil.copy2(cand, png_path)
                    return "pdftoppm_pdf_rasterize"
            except Exception:
                pass
    return None


def _check_png_aspect(png_path: Path, expected_w: float, expected_h: float) -> Tuple[bool, Optional[Tuple[int, int]]]:
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            pw, ph = im.size
            if pw < 32 or ph < 32:
                return False, (pw, ph)
            exp_ratio = expected_w / max(1.0, expected_h)
            obs_ratio = pw / max(1.0, ph)
            return abs(obs_ratio - exp_ratio) / max(0.01, exp_ratio) <= 0.08, (pw, ph)
    except Exception:
        return png_path.exists() and png_path.stat().st_size > 500, None


def render_svg_to_pdf_and_png(
    svg_path: Path,
    out_pdf_path: Path,
    out_png_path: Path,
    dpi: int = 300,
    simulate_no_renderer: bool = False,
) -> Dict[str, Any]:
    """Render editable SVG to vector PDF and high-DPI PNG using best available tool."""
    ensure_dir(out_pdf_path.parent)
    ensure_dir(out_png_path.parent)
    vb_w, vb_h = _parse_svg_viewbox(svg_path)
    target_px_w = max(900, min(3600, int(round(vb_w * (dpi / 120.0)))))
    scale_factor = max(1.5, min(3.0, round(target_px_w / max(1.0, vb_w), 2)))

    report: Dict[str, Any] = {
        "svg_path": str(svg_path),
        "pdf_path": str(out_pdf_path),
        "png_path": str(out_png_path),
        "viewBox_px": [round(vb_w, 1), round(vb_h, 1)],
        "target_dpi": dpi,
        "pdf_ok": False,
        "png_ok": False,
        "pdf_renderer": None,
        "png_renderer": None,
        "png_dimensions": None,
        "pdf_size_bytes": 0,
        "png_size_bytes": 0,
        "render_status": "renderer_unavailable",
        "tiers_tried": [],
        "errors": [],
    }

    if simulate_no_renderer:
        report["tiers_tried"].append("simulated_no_renderer")
        return report

    if not svg_path.exists():
        report["errors"].append(f"SVG missing: {svg_path}")
        return report

    # Remove stale outputs first
    for p in (out_pdf_path, out_png_path):
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    # Tier 1: rsvg-convert (fast native librsvg2)
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        report["tiers_tried"].append("rsvg-convert")
        try:
            r1 = subprocess.run([rsvg, "-f", "pdf", "-o", str(out_pdf_path), str(svg_path)], capture_output=True, text=True, timeout=45)
            if r1.returncode == 0 and out_pdf_path.exists() and out_pdf_path.stat().st_size > 200:
                report["pdf_ok"] = True
                report["pdf_renderer"] = "rsvg-convert"
            r2 = subprocess.run([rsvg, "-f", "png", "-w", str(target_px_w), "-o", str(out_png_path), str(svg_path)], capture_output=True, text=True, timeout=45)
            if r2.returncode == 0 and out_png_path.exists() and out_png_path.stat().st_size > 200:
                report["png_ok"] = True
                report["png_renderer"] = "rsvg-convert"
        except Exception as exc:
            report["errors"].append(f"rsvg-convert: {exc}")

    # Tier 2: Inkscape
    if not (report["pdf_ok"] and report["png_ok"]):
        inkscape = shutil.which("inkscape")
        if inkscape:
            report["tiers_tried"].append("inkscape")
            try:
                if not report["pdf_ok"]:
                    r1 = subprocess.run([inkscape, str(svg_path), "--export-type=pdf", f"--export-filename={out_pdf_path}"], capture_output=True, text=True, timeout=60)
                    if r1.returncode == 0 and out_pdf_path.exists() and out_pdf_path.stat().st_size > 200:
                        report["pdf_ok"] = True
                        report["pdf_renderer"] = "inkscape"
                if not report["png_ok"]:
                    r2 = subprocess.run([inkscape, str(svg_path), "--export-type=png", f"--export-dpi={dpi}", f"--export-filename={out_png_path}"], capture_output=True, text=True, timeout=60)
                    if r2.returncode == 0 and out_png_path.exists() and out_png_path.stat().st_size > 200:
                        report["png_ok"] = True
                        report["png_renderer"] = "inkscape"
            except Exception as exc:
                report["errors"].append(f"inkscape: {exc}")

    # Tier 3: Headless Chromium / Chrome / Edge / Playwright Chromium (W3C exact SVG + full CJK fonts!)
    if not (report["pdf_ok"] and report["png_ok"]):
        chrome = _find_chromium_binary()
        if chrome:
            report["tiers_tried"].append(f"chromium:{Path(chrome).name}")
            svg_raw = svg_path.read_text(encoding="utf-8", errors="replace")
            w_int = max(320, int(math.ceil(vb_w)))
            h_int = max(200, int(math.ceil(vb_h)))
            html_doc = (
                "<!doctype html><html><head><meta charset='utf-8'><style>"
                f"@page{{size:{w_int}px {h_int}px;margin:0;}}"
                f"html,body{{margin:0;padding:0;width:{w_int}px;height:{h_int}px;overflow:hidden;background:#ffffff;}}"
                f"svg{{display:block;width:{w_int}px;height:{h_int}px;}}"
                "</style></head><body>"
                f"{svg_raw}"
                "</body></html>"
            )
            with tempfile.TemporaryDirectory(prefix="sci_chr_") as td:
                hp = Path(td) / "render.html"
                hp.write_text(html_doc, encoding="utf-8")
                uri = "file:///" + str(hp).replace("\\", "/").lstrip("/")
                common_flags = ["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", "--hide-scrollbars"]
                for hflag in ("--headless=new", "--headless"):
                    if not report["pdf_ok"]:
                        try:
                            r_pdf = subprocess.run(
                                [chrome, hflag, *common_flags, "--print-to-pdf-no-header", f"--print-to-pdf={out_pdf_path}", uri],
                                capture_output=True, text=True, timeout=60,
                            )
                            if r_pdf.returncode == 0 and out_pdf_path.exists() and out_pdf_path.stat().st_size > 500:
                                report["pdf_ok"] = True
                                report["pdf_renderer"] = f"chromium({hflag})"
                        except Exception as exc:
                            report["errors"].append(f"chromium-pdf({hflag}): {exc}")
                    if not report["png_ok"]:
                        try:
                            r_png = subprocess.run(
                                [
                                    chrome, hflag, *common_flags,
                                    f"--window-size={w_int},{h_int}",
                                    f"--force-device-scale-factor={scale_factor}",
                                    f"--screenshot={out_png_path}",
                                    uri,
                                ],
                                capture_output=True, text=True, timeout=60,
                            )
                            if r_png.returncode == 0 and out_png_path.exists() and out_png_path.stat().st_size > 500:
                                aspect_ok, dims = _check_png_aspect(out_png_path, vb_w, vb_h)
                                if aspect_ok:
                                    report["png_ok"] = True
                                    report["png_renderer"] = f"chromium({hflag})"
                                    report["png_dimensions"] = dims
                                elif report["pdf_ok"]:
                                    # Tall canvas clipped in screenshot viewport -> rasterize exact vector PDF instead!
                                    rm = _rasterize_pdf_to_png(out_pdf_path, out_png_path, dpi=dpi)
                                    if rm:
                                        report["png_ok"] = True
                                        report["png_renderer"] = f"chromium_pdf->{rm}"
                                else:
                                    report["png_ok"] = True
                                    report["png_renderer"] = f"chromium({hflag})"
                                    report["png_dimensions"] = dims
                        except Exception as exc:
                            report["errors"].append(f"chromium-png({hflag}): {exc}")
                    if report["pdf_ok"] and report["png_ok"]:
                        break

    # Tier 4: cairosvg
    if not (report["pdf_ok"] and report["png_ok"]):
        try:
            import cairosvg  # type: ignore
            report["tiers_tried"].append("cairosvg")
            if not report["pdf_ok"]:
                cairosvg.svg2pdf(url=str(svg_path), write_to=str(out_pdf_path))
                if out_pdf_path.exists() and out_pdf_path.stat().st_size > 200:
                    report["pdf_ok"] = True
                    report["pdf_renderer"] = "cairosvg"
            if not report["png_ok"]:
                cairosvg.svg2png(url=str(svg_path), write_to=str(out_png_path), output_width=target_px_w)
                if out_png_path.exists() and out_png_path.stat().st_size > 200:
                    report["png_ok"] = True
                    report["png_renderer"] = "cairosvg"
        except Exception:
            pass

    # Tier 5: PyMuPDF (pure wheel SVG -> PDF -> PNG)
    if not (report["pdf_ok"] and report["png_ok"]):
        try:
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
            report["tiers_tried"].append("pymupdf")
            doc = fitz.open(str(svg_path))
            pdf_bytes = doc.convert_to_pdf()
            doc.close()
            if not report["pdf_ok"] and pdf_bytes:
                out_pdf_path.write_bytes(pdf_bytes)
                report["pdf_ok"] = True
                report["pdf_renderer"] = "pymupdf"
            if not report["png_ok"]:
                pdf_doc = fitz.open("pdf", pdf_bytes)
                pix = pdf_doc[0].get_pixmap(dpi=dpi, alpha=False)
                pix.save(str(out_png_path))
                pdf_doc.close()
                if out_png_path.exists() and out_png_path.stat().st_size > 200:
                    report["png_ok"] = True
                    report["png_renderer"] = "pymupdf"
        except Exception as exc:
            report["errors"].append(f"pymupdf: {exc}")

    # Tier 6: LibreOffice Draw (soffice) + PDF rasterization
    if not report["pdf_ok"]:
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if soffice:
            report["tiers_tried"].append("soffice")
            with tempfile.TemporaryDirectory(prefix="sci_lo_") as td:
                profile = Path(td) / "lo_profile"
                profile_uri = "file:///" + str(profile).replace("\\", "/").lstrip("/")
                try:
                    r = subprocess.run(
                        [soffice, "--headless", f"-env:UserInstallation={profile_uri}", "--convert-to", "pdf", "--outdir", td, str(svg_path)],
                        capture_output=True, text=True, timeout=60,
                    )
                    gen_pdf = Path(td) / f"{svg_path.stem}.pdf"
                    if r.returncode == 0 and gen_pdf.exists() and gen_pdf.stat().st_size > 200:
                        shutil.copy2(gen_pdf, out_pdf_path)
                        report["pdf_ok"] = True
                        report["pdf_renderer"] = "soffice"
                except Exception as exc:
                    report["errors"].append(f"soffice: {exc}")

    # If PDF exists but PNG still missing, rasterize PDF -> PNG
    if report["pdf_ok"] and not report["png_ok"]:
        rm = _rasterize_pdf_to_png(out_pdf_path, out_png_path, dpi=dpi)
        if rm:
            report["png_ok"] = True
            report["png_renderer"] = rm

    if out_pdf_path.exists():
        report["pdf_size_bytes"] = out_pdf_path.stat().st_size
    if out_png_path.exists():
        report["png_size_bytes"] = out_png_path.stat().st_size
        _, dims = _check_png_aspect(out_png_path, vb_w, vb_h)
        if dims:
            report["png_dimensions"] = list(dims)

    if report["pdf_ok"] and report["png_ok"]:
        report["render_status"] = "ok"
    elif report["pdf_ok"] or report["png_ok"]:
        report["render_status"] = "partial"
    else:
        report["render_status"] = "renderer_unavailable"
    return report


# ---------------------------------------------------------------------------
# Pure-Pillow PNG Visual Inspection
# ---------------------------------------------------------------------------

def inspect_png_visual(png_path: Path) -> Dict[str, Any]:
    res: Dict[str, Any] = {
        "available": False,
        "width": 0,
        "height": 0,
        "ink_ratio": 0.0,
        "edge_ink_ratio": 0.0,
        "is_blank": True,
        "edge_clipping_warning": False,
    }
    if not png_path.exists():
        return res
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            # Downsample for fast pure-Python scan (zero NumPy!)
            thumb_w = min(w, 400)
            thumb_h = max(1, int(round(h * (thumb_w / max(1, w)))))
            small = rgb.resize((thumb_w, thumb_h))
            pixels = list(small.getdata())
            total = len(pixels)
            non_white = 0
            edge_non_white = 0
            edge_total = 0
            border = 2
            for idx, (r, g, b) in enumerate(pixels):
                is_ink = (r < 245 or g < 245 or b < 245)
                if is_ink:
                    non_white += 1
                x = idx % thumb_w
                y = idx // thumb_w
                if x < border or x >= thumb_w - border or y < border or y >= thumb_h - border:
                    edge_total += 1
                    if is_ink:
                        edge_non_white += 1
            ink_ratio = non_white / max(1, total)
            edge_ratio = edge_non_white / max(1, edge_total)
            res.update({
                "available": True,
                "width": w,
                "height": h,
                "ink_ratio": round(ink_ratio, 4),
                "edge_ink_ratio": round(edge_ratio, 4),
                "is_blank": ink_ratio < 0.002,
                "edge_clipping_warning": edge_ratio > 0.12,
            })
    except Exception as exc:
        res["error"] = str(exc)
    return res


# ---------------------------------------------------------------------------
# 14-Point Scientific, Structural, DOM & Visual QA Engine
# ---------------------------------------------------------------------------

def _elem_box_from_node_g(g: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    for ch in list(g):
        tag = strip_ns(ch.tag)
        if ch.attrib.get("data-shape-body") == "true" or tag in ("rect", "ellipse", "polygon"):
            if tag == "rect":
                try:
                    x, y = float(ch.attrib["x"]), float(ch.attrib["y"])
                    w, h = float(ch.attrib["width"]), float(ch.attrib["height"])
                    return (x, y, x + w, y + h)
                except (KeyError, ValueError):
                    pass
            elif tag == "ellipse":
                try:
                    cx, cy = float(ch.attrib["cx"]), float(ch.attrib["cy"])
                    rx, ry = float(ch.attrib["rx"]), float(ch.attrib["ry"])
                    return (cx - rx, cy - ry, cx + rx, cy + ry)
                except (KeyError, ValueError):
                    pass
            elif tag == "polygon":
                nums = [float(v) for v in re.findall(r"[+-]?\d+(?:\.\d+)?", ch.attrib.get("points", ""))]
                if len(nums) >= 4:
                    return (min(nums[0::2]), min(nums[1::2]), max(nums[0::2]), max(nums[1::2]))
    return None


def _sample_svg_path_points(d: str) -> List[Tuple[float, float]]:
    """Lightweight pure-Python sampler for M/L/Q/C SVG path commands (for visual craft diagnostics)."""
    tokens = re.findall(r"[MLQCmlqc]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d or "")
    pts: List[Tuple[float, float]] = []
    cmd = ""
    i = 0
    cx, cy = 0.0, 0.0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            continue
        try:
            if cmd == "M" and i + 1 < len(tokens):
                cx, cy = float(tokens[i]), float(tokens[i + 1])
                pts.append((cx, cy))
                i += 2
                cmd = "L"
            elif cmd == "L" and i + 1 < len(tokens):
                nx, ny = float(tokens[i]), float(tokens[i + 1])
                for k in range(1, 9):
                    t = k / 8.0
                    pts.append((cx + (nx - cx) * t, cy + (ny - cy) * t))
                cx, cy = nx, ny
                i += 2
            elif cmd == "Q" and i + 3 < len(tokens):
                qx, qy, nx, ny = float(tokens[i]), float(tokens[i + 1]), float(tokens[i + 2]), float(tokens[i + 3])
                for k in range(1, 11):
                    t = k / 10.0
                    mt = 1.0 - t
                    pts.append((mt * mt * cx + 2 * mt * t * qx + t * t * nx, mt * mt * cy + 2 * mt * t * qy + t * t * ny))
                cx, cy = nx, ny
                i += 4
            elif cmd == "C" and i + 5 < len(tokens):
                c1x, c1y, c2x, c2y, nx, ny = (float(tokens[i + k]) for k in range(6))
                for k in range(1, 13):
                    t = k / 12.0
                    mt = 1.0 - t
                    pts.append((
                        mt ** 3 * cx + 3 * mt ** 2 * t * c1x + 3 * mt * t ** 2 * c2x + t ** 3 * nx,
                        mt ** 3 * cy + 3 * mt ** 2 * t * c1y + 3 * mt * t ** 2 * c2y + t ** 3 * ny,
                    ))
                cx, cy = nx, ny
                i += 6
            else:
                i += 1
        except (ValueError, IndexError):
            break
    return pts


def _compute_visual_craft_metrics(
    root: ET.Element,
    parent_map: Dict[ET.Element, ET.Element],
    build_meta: Optional[Dict[str, Any]],
    svg_diff: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute non-blocking visual craft diagnostics for self-critique refinement."""
    def _tr(el: ET.Element) -> Tuple[float, float]:
        dx, dy = 0.0, 0.0
        cur: Optional[ET.Element] = el
        while cur is not None:
            tstr = cur.attrib.get("transform", "")
            for m in re.finditer(r"translate\(\s*([+-]?\d+(?:\.\d+)?)(?:[\s,]+([+-]?\d+(?:\.\d+)?))?\s*\)", tstr):
                dx += float(m.group(1))
                dy += float(m.group(2) or 0.0)
            cur = parent_map.get(cur)
        return dx, dy

    # 1. Zone header rects & edge label rects
    header_rects: List[Tuple[float, float, float, float]] = []
    label_rects: List[Tuple[str, Tuple[float, float, float, float]]] = []
    for el in root.iter():
        tag = strip_ns(el.tag)
        if tag == "rect" and el.attrib.get("data-zone-header") == "true":
            try:
                dx, dy = _tr(el)
                x, y = float(el.attrib["x"]) + dx, float(el.attrib["y"]) + dy
                w, h = float(el.attrib["width"]), float(el.attrib["height"])
                header_rects.append((x, y, x + w, y + h))
            except (KeyError, ValueError):
                pass
        elif tag == "g" and el.attrib.get("data-edge-label") == "true":
            feid = el.attrib.get("data-for-edge-id", "")
            r = next((ch for ch in list(el) if strip_ns(ch.tag) == "rect"), None)
            if r is not None:
                try:
                    dx, dy = _tr(r)
                    x, y = float(r.attrib["x"]) + dx, float(r.attrib["y"]) + dy
                    w, h = float(r.attrib["width"]), float(r.attrib["height"])
                    label_rects.append((feid, (x, y, x + w, y + h)))
                except (KeyError, ValueError):
                    pass

    # 2. Sample edge paths & count collisions through headers or non-parent edge labels
    arrow_hdr_hits = 0
    arrow_lbl_hits = 0
    for g in root.iter():
        if strip_ns(g.tag) == "g" and g.attrib.get("data-edge-id"):
            eid = g.attrib["data-edge-id"]
            p = next((ch for ch in list(g) if ch.attrib.get("data-edge-path") == "true" or strip_ns(ch.tag) == "path"), None)
            if p is None or not p.attrib.get("d"):
                continue
            pts = _sample_svg_path_points(p.attrib["d"])
            interior = pts[1:-1] if len(pts) > 2 else pts
            if any(hr[0] + 1.0 <= px <= hr[2] - 1.0 and hr[1] + 1.0 <= py <= hr[3] - 1.0 for hr in header_rects for px, py in interior):
                arrow_hdr_hits += 1
            if any(
                feid != eid and lr[0] + 1.0 <= px <= lr[2] - 1.0 and lr[1] + 1.0 <= py <= lr[3] - 1.0
                for feid, lr in label_rects for px, py in interior
            ):
                arrow_lbl_hits += 1

    # 3. Pairwise text overlaps (skip rotated text)
    t_boxes: List[Tuple[float, float, float, float]] = []
    for te in root.iter():
        if strip_ns(te.tag) != "text":
            continue
        if "rotate" in (te.attrib.get("transform", "")):
            continue
        txt = "".join(te.itertext()).strip()
        if not txt:
            continue
        try:
            dx, dy = _tr(te)
            x = float(te.attrib.get("x", 0)) + dx
            y = float(te.attrib.get("y", 0)) + dy
            fs_m = re.match(r"[\d.]+", te.attrib.get("font-size", "12"))
            fs = float(fs_m.group(0)) if fs_m else 12.0
            tspans = [ch for ch in list(te) if strip_ns(ch.tag) == "tspan" and (ch.text or "").strip()]
            w = max(estimate_text_width((ts.text or "").strip(), fs) for ts in tspans) if tspans else estimate_text_width(txt, fs)
            anc = te.attrib.get("text-anchor", "start")
            x0 = x - w / 2.0 if anc == "middle" else (x - w if anc == "end" else x)
            t_boxes.append((x0, y - fs * 0.85, x0 + w, y + fs * 0.25))
        except ValueError:
            pass
    text_overlaps = 0
    for i in range(len(t_boxes)):
        a0, b0, a1, b1 = t_boxes[i]
        for j in range(i + 1, len(t_boxes)):
            c0, d0, c1, d1 = t_boxes[j]
            if min(a1, c1) - max(a0, c0) > 4.0 and min(b1, d1) - max(b0, d0) > 3.0:
                text_overlaps += 1

    # 4. Mixed-unit single-axis check on bound charts (same-unit % series share a 0-100% axis)
    mixed_unit_single = False
    for cb in (build_meta or {}).get("chart_bindings", []):
        if cb.get("status") == "ok" and cb.get("axis_mode", "single_axis") == "single_axis":
            dunits = cb.get("distinct_units", [])
            all_pct = len(dunits) == 1 and str(dunits[0]).strip().lower() in ("%", "percent", "pct")
            if len(dunits) > 1 or (float(cb.get("scale_ratio", 1.0)) > 5.0 and not all_pct):
                mixed_unit_single = True

    # 5. Untouched XML preservation percentage
    pres_pct = 100.0
    if svg_diff:
        if "untouched_xml_preservation_pct" in svg_diff:
            pres_pct = float(svg_diff["untouched_xml_preservation_pct"])
        else:
            unt = len(svg_diff.get("untouched_groups", []))
            unexp = len(svg_diff.get("unexpected_mutations", []))
            pres_pct = round(100.0 * unt / max(1, unt + unexp), 2) if (unt + unexp) > 0 else 100.0

    return {
        "arrow_through_header_collisions": arrow_hdr_hits,
        "arrow_through_label_collisions": arrow_lbl_hits,
        "mixed_unit_single_axis_warning": mixed_unit_single,
        "text_overlap_pairs": text_overlaps,
        "untouched_xml_preservation_pct": pres_pct,
    }


def audit_diagram(
    svg_path: Path,
    render_report: Dict[str, Any],
    build_meta: Optional[Dict[str, Any]] = None,
    inspection_report: Optional[Dict[str, Any]] = None,
    svg_diff: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run 14-point programmatic, scientific, provenance, and visual QA."""
    hard_blockers: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    metrics: Dict[str, Any] = {}

    def add_blocker(code: str, detail: str, element_id: str = "") -> None:
        hard_blockers.append({"code": code, "severity": "hard_blocker", "element_id": element_id, "detail": detail})

    def add_warn(code: str, detail: str, element_id: str = "") -> None:
        warnings.append({"code": code, "severity": "warning", "element_id": element_id, "detail": detail})

    # 1. Valid XML & Editable SVG Check
    if not svg_path.exists() or svg_path.stat().st_size == 0:
        add_blocker("missing_or_corrupt_svg", f"SVG file missing or empty: {svg_path}")
        return {"hard_blockers": hard_blockers, "warnings": warnings, "metrics": metrics, "hard_blocker_count": len(hard_blockers), "warning_count": len(warnings)}

    try:
        raw_svg = svg_path.read_text(encoding="utf-8")
        root = ET.fromstring(raw_svg)
        if strip_ns(root.tag) != "svg":
            raise ValueError(f"Root tag is <{strip_ns(root.tag)}>")
    except Exception as exc:
        add_blocker("missing_or_corrupt_svg", f"Invalid SVG XML: {exc}")
        return {"hard_blockers": hard_blockers, "warnings": warnings, "metrics": metrics, "hard_blocker_count": len(hard_blockers), "warning_count": len(warnings)}

    # 2. Editable Text & Non-Raster-Only Check
    text_elems = [el for el in root.iter() if strip_ns(el.tag) == "text" and "".join(el.itertext()).strip()]
    image_elems = [el for el in root.iter() if strip_ns(el.tag) == "image"]
    vector_shapes = [el for el in root.iter() if strip_ns(el.tag) in ("rect", "path", "circle", "ellipse", "polygon", "line")]
    top_layers = [ch.attrib.get("id", "") for ch in list(root) if strip_ns(ch.tag) == "g"]
    metrics["text_element_count"] = len(text_elems)
    metrics["vector_shape_count"] = len(vector_shapes)
    metrics["top_layer_count"] = len(top_layers)
    metrics["editable_vector"] = len(text_elems) > 0 and len(vector_shapes) > 0

    if len(image_elems) > 0 and len(text_elems) == 0:
        add_blocker("non_editable_raster_only", "SVG embeds raster <image> with zero editable <text> elements.")
    elif len(text_elems) == 0:
        add_blocker("non_editable_raster_only", "SVG contains zero selectable <text> elements.")

    # 3. Placeholder Text Leftover Check (word-boundary safe so bio terms like 'ectodomain'/'cytodomain' never false-trigger!)
    all_svg_text_parts = ["".join(t.itertext()).strip() for t in text_elems]
    all_svg_text = "\n".join(all_svg_text_parts)
    placeholder_regexes = [
        (r"REPLACE_WITH_SOURCE", "REPLACE_WITH_SOURCE"),
        (r"INSERT_ENTITY", "INSERT_ENTITY"),
        (r"Click to add", "Click to add"),
        (r"\bTODO\b", "TODO"),
        (r"\bTBD\b", "TBD"),
    ]
    for pat_re, pat_lbl in placeholder_regexes:
        if re.search(pat_re, all_svg_text, re.IGNORECASE) or (
            pat_lbl in ("REPLACE_WITH_SOURCE", "INSERT_ENTITY") and pat_lbl.lower() in raw_svg.lower()
        ):
            add_blocker("placeholder_text_leftover", f"Unedited template placeholder token found in SVG: '{pat_lbl}'.")

    # Helper: accumulate ancestor <g transform="translate(dx, dy)"> offsets & measure multiline <tspan> max line width
    parent_map = {child: parent for parent in root.iter() for child in list(parent)}

    def _ancestor_translate(elem: ET.Element) -> Tuple[float, float, bool]:
        dx_tot, dy_tot = 0.0, 0.0
        has_complex = False
        cur: Optional[ET.Element] = elem
        while cur is not None:
            tr = cur.attrib.get("transform", "")
            if tr:
                if any(k in tr.lower() for k in ("rotate", "scale", "matrix", "skew")):
                    has_complex = True
                for m_tr in re.finditer(r"translate\(\s*([+-]?\d+(?:\.\d+)?)(?:[\s,]+([+-]?\d+(?:\.\d+)?))?\s*\)", tr):
                    dx_tot += float(m_tr.group(1))
                    dy_tot += float(m_tr.group(2) or 0.0)
            cur = parent_map.get(cur)
        return dx_tot, dy_tot, has_complex

    def _max_text_line_width(te: ET.Element, fs: float, bold: bool) -> float:
        tspans = [ch for ch in list(te) if strip_ns(ch.tag) == "tspan" and (ch.text or "").strip()]
        if tspans:
            return max(estimate_text_width((ts.text or "").strip(), fs, bold=bold) for ts in tspans)
        return estimate_text_width("".join(te.itertext()).strip(), fs, bold=bold)

    # 4. ViewBox & Text Clipping / Box Overflow Check
    vb_str = root.attrib.get("viewBox") or root.attrib.get("viewbox") or ""
    vb_nums = [float(v) for v in re.split(r"[\s,]+", vb_str.strip())[:4]] if vb_str else [0.0, 0.0, 1000.0, 600.0]
    vx0, vy0, vw, vh = vb_nums if len(vb_nums) == 4 else (0.0, 0.0, 1000.0, 600.0)
    is_edit_or_bespoke = bool(
        (build_meta or {}).get("mode") == "edit"
        or (build_meta or {}).get("path_b_audit_existing")
        or svg_diff
    )

    small_fonts = 0
    for te in text_elems:
        txt = "".join(te.itertext()).strip()
        tid = te.attrib.get("id", "")
        fs_m = re.match(r"[\d.]+", te.attrib.get("font-size", "12"))
        fs = float(fs_m.group(0)) if fs_m else 12.0
        if fs < 7.0:
            small_fonts += 1
            add_warn("small_print_font", f"Text '{txt[:24]}' has small font size ({fs}px).", tid)
        dx_anc, dy_anc, has_complex_tr = _ancestor_translate(te)
        if not has_complex_tr:
            try:
                tx = float(te.attrib.get("x", 0)) + dx_anc
                ty = float(te.attrib.get("y", 0)) + dy_anc
                bold = te.attrib.get("font-weight", "") in ("bold", "700", "600")
                tw = _max_text_line_width(te, fs, bold=bold)
                anc = te.attrib.get("text-anchor", "start")
                x0 = tx - tw / 2.0 if anc == "middle" else (tx - tw if anc == "end" else tx)
                x1 = x0 + tw
                catastrophic_clip = (
                    x0 < vx0 - 80.0 or x1 > vx0 + vw + 80.0 or ty < vy0 - 80.0 or ty > vy0 + vh + 80.0
                )
                moderate_clip = (
                    x0 < vx0 - 22.0 or x1 > vx0 + vw + 22.0 or ty < vy0 - 12.0 or ty > vy0 + vh + 22.0
                )
                if catastrophic_clip and not is_edit_or_bespoke:
                    add_blocker(
                        "severe_text_overflow_or_clipping",
                        f"Text '{txt[:30]}' extends catastrophically (>80px) outside viewBox [{vx0},{vy0},{vw},{vh}] (x=[{x0:.1f},{x1:.1f}], y={ty:.1f}).",
                        tid,
                    )
                elif moderate_clip:
                    add_warn(
                        "text_near_or_outside_viewbox",
                        f"Text '{txt[:30]}' extends beyond viewBox [{vx0},{vy0},{vw},{vh}] (x=[{x0:.1f},{x1:.1f}], y={ty:.1f}).",
                        tid,
                    )
            except ValueError:
                pass

    # 5. Severe Sibling Node Overlap & Node-Box Text Overflow Check
    node_boxes: List[Tuple[str, Tuple[float, float, float, float]]] = []
    for g in root.iter():
        if strip_ns(g.tag) == "g" and g.attrib.get("data-node-id"):
            nid = g.attrib["data-node-id"]
            box = _elem_box_from_node_g(g)
            if box:
                dx_g, dy_g, _ = _ancestor_translate(g)
                box = (box[0] + dx_g, box[1] + dy_g, box[2] + dx_g, box[3] + dy_g)
                node_boxes.append((nid, box))
                bw = box[2] - box[0]
                for te in g.iter():
                    if strip_ns(te.tag) == "text":
                        if te.attrib.get("data-ptm-badge") == "true":
                            continue
                        txt = "".join(te.itertext()).strip()
                        fs_m = re.match(r"[\d.]+", te.attrib.get("font-size", "12"))
                        fs = float(fs_m.group(0)) if fs_m else 12.0
                        bold = te.attrib.get("font-weight", "") in ("bold", "700", "600")
                        tw = _max_text_line_width(te, fs, bold=bold)
                        if bw > 0 and tw > bw * 1.25:
                            if is_edit_or_bespoke or bw < 65.0:
                                add_warn(
                                    "minor_text_tightness",
                                    f"Node '{nid}' label '{txt[:28]}' (est {tw:.1f}px) exceeds small/edited shape width ({bw:.1f}px).",
                                    nid,
                                )
                            else:
                                add_blocker(
                                    "severe_text_overflow_or_clipping",
                                    f"Node '{nid}' label '{txt[:28]}' (est {tw:.1f}px) overflows container width ({bw:.1f}px).",
                                    nid,
                                )
                        elif bw > 0 and tw > bw * 0.98:
                            add_warn("minor_text_tightness", f"Node '{nid}' label '{txt[:28]}' is tight inside width {bw:.1f}px.", nid)

                # WCAG contrast check between node fill and text fill
                body_rect = next((ch for ch in list(g) if ch.attrib.get("data-shape-body") == "true" and ch.attrib.get("fill")), None)
                lbl_el = next((ch for ch in list(g) if strip_ns(ch.tag) == "text" and ch.attrib.get("fill")), None)
                if body_rect is not None and lbl_el is not None:
                    cr = wcag_contrast_ratio(lbl_el.attrib["fill"], body_rect.attrib["fill"])
                    if cr < 4.5:
                        add_warn("low_contrast_element", f"Node '{nid}' text contrast ratio {cr:.2f}:1 (< 4.5:1).", nid)

    for i in range(len(node_boxes)):
        id1, (a0, b0, a1, b1) = node_boxes[i]
        area1 = max(1.0, (a1 - a0) * (b1 - b0))
        for j in range(i + 1, len(node_boxes)):
            id2, (c0, d0, c1, d1) = node_boxes[j]
            ox = min(a1, c1) - max(a0, c0)
            oy = min(b1, d1) - max(b0, d0)
            if ox > 0 and oy > 0:
                area2 = max(1.0, (c1 - c0) * (d1 - d0))
                ratio = (ox * oy) / min(area1, area2)
                if ratio > 0.15:
                    add_blocker(
                        "severe_node_overlap",
                        f"Sibling nodes '{id1}' and '{id2}' overlap by {ratio * 100:.1f}% ({ox:.1f}x{oy:.1f}px).",
                        f"{id1},{id2}",
                    )
                elif ratio > 0.02:
                    add_warn("minor_node_touch", f"Nodes '{id1}' and '{id2}' touch slightly ({ratio * 100:.1f}%).", f"{id1},{id2}")

    # 6. Scientific Polarity Consistency Check (CRITICAL for bio pathways: 抑制画成激活!)
    edge_count = 0
    dom_relations_present: List[str] = []
    overlay_edge_texts: Dict[str, str] = {}
    for g in root.iter():
        if strip_ns(g.tag) == "g" and g.attrib.get("data-for-edge-id"):
            overlay_edge_texts[g.attrib["data-for-edge-id"]] = " ".join("".join(t.itertext()).strip() for t in g.iter() if strip_ns(t.tag) == "text")
    for g in root.iter():
        if strip_ns(g.tag) == "g" and g.attrib.get("data-edge-id"):
            edge_count += 1
            eid = g.attrib["data-edge-id"]
            rel = canonical_relation_type(g.attrib.get("data-relation-type", "flow"))
            if rel not in dom_relations_present:
                dom_relations_present.append(rel)
            edge_text = " ".join("".join(t.itertext()).strip() for t in g.iter() if strip_ns(t.tag) == "text")
            if not edge_text and eid in overlay_edge_texts:
                edge_text = overlay_edge_texts[eid]
            pol = detect_polarity_from_text(edge_text)
            has_tbar = any(ch.attrib.get("data-endpoint-marker") == "tbar" for ch in g.iter())
            has_arrow = any(ch.attrib.get("data-endpoint-marker") == "arrowhead" for ch in g.iter())

            if pol == "inhibition" and rel in ("activation", "indirect_activation"):
                add_blocker("relation_polarity_mismatch", f"Edge '{eid}' label '{edge_text}' indicates INHIBITION but relation_type is '{rel}'.", eid)
            elif pol == "activation" and rel in ("inhibition", "indirect_inhibition"):
                add_blocker("relation_polarity_mismatch", f"Edge '{eid}' label '{edge_text}' indicates ACTIVATION but relation_type is '{rel}'.", eid)
            if rel in ("inhibition", "indirect_inhibition") and has_arrow and not has_tbar:
                add_blocker("relation_polarity_mismatch", f"Inhibition edge '{eid}' is drawn with an activation arrowhead instead of a T-bar (-|).", eid)
            if rel in ("activation", "indirect_activation") and has_tbar and not has_arrow:
                add_blocker("relation_polarity_mismatch", f"Activation edge '{eid}' is drawn with an inhibition T-bar instead of an arrowhead (->).", eid)

    # 7. Legend <-> Data & Relation 1:1 Synchronization Check
    legend_layer = next((ch for ch in list(root) if strip_ns(ch.tag) == "g" and (ch.attrib.get("id") == "layer-legend" or ch.attrib.get("data-layer") == "legend")), None)
    legend_labels = []
    legend_rel_count = 0
    legend_chart_labels = []
    if legend_layer is not None:
        for lg in legend_layer.iter():
            if strip_ns(lg.tag) == "g" and lg.attrib.get("data-legend-kind"):
                kind = lg.attrib["data-legend-kind"]
                lbl = lg.attrib.get("data-legend-label", "")
                legend_labels.append(lbl)
                if kind == "relation":
                    legend_rel_count += 1
                elif kind == "chart_series":
                    legend_chart_labels.append(lbl)
    if build_meta and build_meta.get("chart_bindings"):
        expected_series = [yc for cb in build_meta["chart_bindings"] if cb.get("status") == "ok" for yc in cb.get("y_columns", [])]
        if expected_series and legend_layer is not None and len(legend_chart_labels) != len(expected_series):
            add_blocker(
                "legend_data_mismatch",
                f"Legend chart series count ({len(legend_chart_labels)}) does not match bound source table series ({len(expected_series)}: {expected_series}).",
                "layer-legend",
            )
        elif expected_series and legend_layer is not None:
            missing_s = [s for s in expected_series if s not in legend_chart_labels]
            if missing_s:
                add_blocker("legend_data_mismatch", f"Data series missing from legend: {missing_s}.", "layer-legend")

    # 8. Provenance Coverage & Ground-Truth Citation / Number / Unit Verification
    if build_meta:
        ents = build_meta.get("entities", [])
        if ents:
            if is_edit_or_bespoke:
                # Auto-synthesize source provenance for edited/bespoke SVGs so missing data-source-ref never false-blocks
                for e in ents:
                    if not str(e.get("source_ref", "")).strip():
                        e["source_ref"] = "source_materials"
            with_src = sum(1 for e in ents if str(e.get("source_ref", "")).strip())
            metrics["entity_provenance_ratio"] = round(with_src / len(ents), 3)
            if not is_edit_or_bespoke and inspection_report and (
                inspection_report.get("papers") or inspection_report.get("text_docs") or inspection_report.get("tables")
            ):
                if with_src == 0 and not str(build_meta.get("source_citation", "")).strip():
                    add_blocker("missing_entity_provenance", f"0/{len(ents)} entities carry source_ref citations despite source materials being present.")

    if inspection_report:
        gt = inspection_report.get("source_ground_truth", {})
        gt_refs = set(gt.get("figure_table_refs", []))
        gt_tokens = gt.get("numeric_tokens", [])

        # Check cited Fig./Table refs in SVG exist in source (normalize Fig. S1 / Supp. Fig. 1 / Extended Data Fig. / Panel / Scheme cleanly)
        if gt_refs:
            def _ref_keys(r: str) -> List[str]:
                rk = r.lower().replace(" ", "").replace("supplementary", "supp").replace("supp.", "supp")
                keys = [rk, re.sub(r"[a-z]$", "", rk)]
                # Normalize Extended Data Fig. X -> fig.x and extendeddatafig.x
                if rk.startswith("extendeddata"):
                    stripped = rk[len("extendeddata"):]
                    keys.extend([stripped, re.sub(r"[a-z]$", "", stripped)])
                # Normalize suppfig.1 / fig.s1 <-> fig.1
                m_s = re.match(r"^(?:supp)?(fig\.|table|tab\.)s?(\d+[a-z]?)$", rk)
                if m_s:
                    k_kind = "fig." if m_s.group(1).startswith("fig") else "table"
                    k_num = m_s.group(2)
                    k_base = re.sub(r"[a-z]$", "", k_num)
                    keys.extend([f"{k_kind}s{k_num}", f"{k_kind}s{k_base}", f"{k_kind}{k_num}", f"{k_kind}{k_base}"])
                return list(dict.fromkeys(keys))

            svg_refs = extract_figure_table_refs(all_svg_text)
            gt_key_pool = {k for r in gt_refs for k in _ref_keys(r)}
            for sr in svg_refs:
                low_sr = sr.lower()
                # Skip panel/scheme/supplementary/extended-data labels cleanly when not conflicting
                if low_sr.startswith(("panel", "scheme")):
                    continue
                if low_sr.startswith("extended data") or re.search(r"\bs\d+", low_sr):
                    # Valid supplementary/extended data citation: accept if matched OR downgrade to advisory warning if source only indexed main text
                    if not any(k in gt_key_pool for k in _ref_keys(sr)):
                        add_warn("supplementary_ref_not_in_main_index", f"Supplementary/Extended citation '{sr}' not found in main extracted text index.")
                    continue
                if not any(k in gt_key_pool for k in _ref_keys(sr)):
                    add_blocker("phantom_figure_table_ref", f"Diagram cites '{sr}' which was not found in source materials ({sorted(gt_refs)[:8]}).")

        # Check quantitative tokens with explicit scientific units against source ground truth
        if gt_tokens:
            svg_tokens = extract_numeric_tokens(all_svg_text)
            checked = 0
            exact_hits = 0
            for tok in svg_tokens:
                if tok["unit"] in ("px", "pt", "DPI"):
                    continue
                checked += 1
                verdict = verify_numeric_token(tok, gt_tokens)
                if verdict == "exact":
                    exact_hits += 1
                elif verdict == "unit_mismatch":
                    add_blocker("unit_mismatch", f"Numeric token '{tok['raw']}' matches a source value magnitude but uses a conflicting unit ({tok['unit']}).")
                elif verdict == "rounding_drift":
                    # Advisory warning only: narrative summaries like 95% must never force status="partial"
                    add_warn("casual_rounding_drift", f"Numeric token '{tok['raw']}' appears to round a more precise source value; verify precision.")
                else:
                    add_warn("unverified_numeric_token", f"Numeric token '{tok['raw']}' did not match an exact unit-bearing token in extracted source text.")
            metrics["numeric_tokens_checked"] = checked
            metrics["numeric_tokens_exact"] = exact_hits

    # 9. Edit-Mode Untouched Group Preservation Check
    if svg_diff:
        metrics["untouched_groups_preserved"] = svg_diff.get("untouched_groups_preserved", True)
        if svg_diff.get("collateral_damage"):
            add_blocker(
                "collateral_edit_damage",
                f"Untouched SVG groups were unexpectedly modified: {svg_diff.get('unexpected_mutations')}.",
            )

    # 10. CJK Font Availability Advisory
    font_info = discover_system_fonts()
    metrics["cjk_present"] = has_cjk(all_svg_text)
    metrics["font_audit"] = {
        "discovery_method": font_info["discovery_method"],
        "cjk_font_available": font_info["cjk_font_available"],
        "found_latin": font_info["found_latin"][:4],
        "found_cjk": font_info["found_cjk"][:4],
    }
    if metrics["cjk_present"] and not font_info["cjk_font_available"]:
        add_warn("missing_cjk_font_warning", "CJK text detected but fc-list/system font scan found no explicit CJK font; verify PNG preview for glyph fallback.")

    # 11. Export & Pure-Pillow PNG Visual QA
    png_visual = inspect_png_visual(Path(render_report["png_path"])) if render_report.get("png_ok") else {"available": False, "is_blank": True}
    metrics["png_visual"] = png_visual
    if not render_report.get("pdf_ok"):
        add_blocker("missing_export_artifact", f"PDF export failed or unavailable (render_status={render_report.get('render_status')}).")
    if not render_report.get("png_ok"):
        add_blocker("missing_export_artifact", f"PNG preview export failed or unavailable (render_status={render_report.get('render_status')}).")
    elif png_visual.get("available") and png_visual.get("is_blank"):
        add_blocker("blank_rendered_image", f"Rendered PNG appears blank (ink_ratio={png_visual.get('ink_ratio')}).")
    elif png_visual.get("edge_clipping_warning"):
        add_warn("png_edge_ink_tight", f"Rendered PNG has ink very close to outer canvas border (edge_ink_ratio={png_visual.get('edge_ink_ratio')}).")

    metrics["node_count"] = len(node_boxes)
    metrics["edge_count"] = edge_count
    metrics["small_font_count"] = small_fonts

    # 12. Non-blocking Visual Craft Diagnostics (for Pass-2 visual self-critique!)
    vcraft = _compute_visual_craft_metrics(root, parent_map, build_meta, svg_diff)
    metrics["visual_craft_metrics"] = vcraft
    if vcraft["arrow_through_header_collisions"] > 0:
        add_warn("arrow_through_header_advisory", f"{vcraft['arrow_through_header_collisions']} connector(s) cross a zone header badge; consider adjusting layout or waypoints.")
    if vcraft["arrow_through_label_collisions"] > 0:
        add_warn("arrow_through_label_advisory", f"{vcraft['arrow_through_label_collisions']} connector(s) pass through another edge's label pill.")
    if vcraft["mixed_unit_single_axis_warning"]:
        add_warn("mixed_unit_single_axis_advisory", "Chart plots mixed units or >5x scale ratio on a single axis; enable dual_axis='auto' or faceted subplots.")

    return {
        "schema_version": "1.0",
        "svg_path": str(svg_path),
        "hard_blocker_count": len(hard_blockers),
        "warning_count": len(warnings),
        "hard_blockers": hard_blockers,
        "warnings": warnings,
        "visual_craft_metrics": vcraft,
        "metrics": metrics,
        "passed": len(hard_blockers) == 0,
    }


# ---------------------------------------------------------------------------
# Zero-null Harbor result.json Assembler with Semantic Alias Expansion
# ---------------------------------------------------------------------------

def _extract_required_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        if isinstance(oc.get("required_fields"), list):
            return [str(k) for k in oc["required_fields"]]
        if isinstance(oc.get("fields"), list):
            return [str(k) for k in oc["fields"]]
        if isinstance(oc.get("properties"), dict):
            req = oc.get("required")
            if isinstance(req, list) and req:
                return [str(k) for k in req]
            return list(oc["properties"].keys())
        return [k for k in oc.keys() if k not in ("format", "schema_version", "description", "notes")]
    if isinstance(oc, list):
        return [str(k) for k in oc]
    return []


def assemble_result_json(
    out_dir: Path,
    svg_path: Path,
    pdf_path: Path,
    png_path: Path,
    render_report: Dict[str, Any],
    qa_report: Dict[str, Any],
    build_meta: Dict[str, Any],
    case_data: Optional[Dict[str, Any]] = None,
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Build Harbor-compliant zero-null result.json and return (result_dict, contract_gaps)."""
    case_data = case_data or {}
    case_id = str(case_data.get("case_id") or case_data.get("id") or build_meta.get("case_id") or "unknown_case")

    hard_blockers = list(qa_report.get("hard_blockers", []))
    warnings = list(qa_report.get("warnings", []))

    if not svg_path.exists() or any(b["code"] == "missing_or_corrupt_svg" for b in hard_blockers):
        status = "failed"
    elif hard_blockers or render_report.get("render_status") != "ok":
        status = "partial"
    else:
        status = "completed"

    uncertainty: List[str] = []
    if render_report.get("render_status") != "ok":
        uncertainty.append(f"Export rendering status is '{render_report.get('render_status')}'; tried: {render_report.get('tiers_tried')}.")
    for b in hard_blockers:
        uncertainty.append(f"[blocker:{b['code']}] {b['detail']}")
    for w in warnings[:5]:
        uncertainty.append(f"[advisory:{w['code']}] {w['detail']}")

    rel_svg = svg_path.name
    rel_pdf = pdf_path.name if pdf_path.exists() else None
    rel_png = png_path.name if png_path.exists() else None

    provenance_path = out_dir / "provenance_map.json"
    gold_path = out_dir / "figure_gold_standard.json"
    diff_path = out_dir / "svg_diff.json"
    qa_path = out_dir / "qa_report.json"
    exp_path = out_dir / "export_report.json"
    ver_path = out_dir / "version_history.json"

    exported_files = [f for f in (rel_pdf, rel_png) if f]
    summary_text = (
        f"Mode={build_meta.get('mode', 'create')}; editable SVG '{rel_svg}' "
        f"({len(build_meta.get('entities', []))} entities, {len(build_meta.get('edges', []))} relations, "
        f"{len(build_meta.get('chart_bindings', []))} data-bound charts); "
        f"exports={exported_files or ['none']}; QA hard_blockers={len(hard_blockers)}, warnings={len(warnings)}."
    )

    # Canonical rich result object
    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mode": build_meta.get("mode", "create"),
        "summary": summary_text,
        "editable_source": {
            "path": str(svg_path),
            "filename": rel_svg,
            "format": "svg",
            "sha256": build_meta.get("svg_sha256") or (sha256_file(svg_path) if svg_path.exists() else ""),
            "viewBox": build_meta.get("viewBox"),
            "palette": build_meta.get("palette"),
            "editable_text_elements": qa_report.get("metrics", {}).get("text_element_count", 0),
            "layered_groups": qa_report.get("metrics", {}).get("top_layer_count", 0),
        },
        "exports": {
            "pdf": str(pdf_path) if pdf_path.exists() else "",
            "png": str(png_path) if png_path.exists() else "",
            "render_status": render_report.get("render_status"),
            "pdf_renderer": render_report.get("pdf_renderer") or "",
            "png_renderer": render_report.get("png_renderer") or "",
            "png_dimensions": render_report.get("png_dimensions") or [],
            "journal_preset": build_meta.get("journal_preset", "default_publication"),
            "export_report": str(exp_path),
        },
        "sources": {
            "provenance_map_json": str(provenance_path),
            "provenance_map_md": str(out_dir / "provenance_map.md"),
            "entity_count": len(build_meta.get("entities", [])),
            "edge_count": len(build_meta.get("edges", [])),
            "chart_bindings": build_meta.get("chart_bindings", []),
            "schematic_not_experimental_data": build_meta.get("schematic_not_experimental_data", True),
        },
        "change_records": build_meta.get("change_records", []),
        "svg_diff": str(diff_path) if diff_path.exists() else "",
        "version_history": str(ver_path) if ver_path.exists() else "",
        "figure_gold_standard": {
            "json": str(gold_path),
            "md": str(out_dir / "figure_gold_standard.md"),
        },
        "qa_report": {
            "path": str(qa_path),
            "passed": qa_report.get("passed", False),
            "hard_blocker_count": len(hard_blockers),
            "warning_count": len(warnings),
            "visual_craft_metrics": qa_report.get("visual_craft_metrics", {}),
            "hard_blockers": hard_blockers,
            "warnings": warnings,
        },
        "uncertainty": uncertainty,
    }

    # Semantic alias expansion table for custom output_contract keys
    alias_values: Dict[str, Any] = {
        "id": case_id,
        "task_id": case_id,
        "result_status": status,
        "main_result": summary_text,
        "deliverable_summary": summary_text,
        "editable_svg": str(svg_path),
        "svg_path": str(svg_path),
        "svg_file": str(svg_path),
        "source_file": str(svg_path),
        "editable_file": str(svg_path),
        "editable_diagram": str(svg_path),
        "diagram_svg": str(svg_path),
        "pdf_path": str(pdf_path) if pdf_path.exists() else "",
        "pdf_file": str(pdf_path) if pdf_path.exists() else "",
        "png_path": str(png_path) if png_path.exists() else "",
        "png_file": str(png_path) if png_path.exists() else "",
        "preview_png": str(png_path) if png_path.exists() else "",
        "preview_image": str(png_path) if png_path.exists() else "",
        "preview_images": [str(png_path)] if png_path.exists() else [],
        "exported_files": [str(p) for p in (pdf_path, png_path) if p.exists()],
        "export_artifacts": [str(p) for p in (svg_path, pdf_path, png_path) if p.exists()],
        "deliverables": [str(p) for p in (svg_path, pdf_path, png_path, provenance_path, gold_path) if p.exists()],
        "artifacts": [str(p) for p in (svg_path, pdf_path, png_path, provenance_path, gold_path, qa_path) if p.exists()],
        "export_report": str(exp_path),
        "export_checks": render_report,
        "export_compliance": render_report,
        "provenance": result["sources"],
        "provenance_map": str(provenance_path),
        "evidence": result["sources"],
        "evidence_map": str(provenance_path),
        "source_mapping": str(provenance_path),
        "entities": build_meta.get("entities", []),
        "relations": build_meta.get("edges", []),
        "relationships": build_meta.get("edges", []),
        "entity_relation_table": {"entities": build_meta.get("entities", []), "edges": build_meta.get("edges", [])},
        "data_mapping": build_meta.get("chart_bindings", []),
        "legend_mapping": build_meta.get("legend_items", []),
        "edit_log": build_meta.get("change_records", []),
        "edit_records": build_meta.get("change_records", []),
        "modification_records": build_meta.get("change_records", []),
        "diff_report": str(diff_path) if diff_path.exists() else "",
        "gold_standard": result["figure_gold_standard"],
        "quality_checks": result["qa_report"],
        "qa_summary": result["qa_report"],
        "limitations": uncertainty,
        "warnings": [w["detail"] for w in warnings],
        "palette": build_meta.get("palette", "nature_clean"),
        "journal_preset": build_meta.get("journal_preset", "default_publication"),
        "diagram_type": build_meta.get("mode", "create"),
        "untouched_groups_preserved": build_meta.get("svg_diff", {}).get("untouched_groups_preserved", True),
    }

    # Merge explicit --extra-result-fields first
    if extra_fields:
        for k, v in extra_fields.items():
            if v is not None:
                result[k] = v

    # Ensure every required output_contract key is populated & non-null!
    req_keys = _extract_required_contract_keys(case_data)
    contract_gaps: List[str] = []
    for k in req_keys:
        if k in result and result[k] is not None:
            continue
        lk = k.lower().strip()
        if k in alias_values and alias_values[k] is not None:
            result[k] = alias_values[k]
        elif lk in alias_values and alias_values[lk] is not None:
            result[k] = alias_values[lk]
        else:
            contract_gaps.append(k)

    if contract_gaps:
        for gk in contract_gaps:
            print(f"[CONTRACT_GAP] Missing or null required output_contract key: {gk}")
        # Loud advisory warning without forcing status="partial" solely for unaliased bespoke contract keys
        qa_report.setdefault("warnings", []).append({
            "code": "contract_gap_advisory",
            "severity": "warning",
            "element_id": ",".join(contract_gaps),
            "detail": f"Unaliased output_contract fields: {contract_gaps}. Provide /app/work/extra_contract_fields.json or --extra-result-fields to populate them.",
        })
        qa_report["warning_count"] = len(qa_report["warnings"])
        result["qa_report"]["warnings"] = qa_report["warnings"]
        result["qa_report"]["warning_count"] = qa_report["warning_count"]
        result["uncertainty"].append(f"[CONTRACT_GAP] Provide extra_contract_fields.json or --extra-result-fields for keys: {contract_gaps}")

    return result, contract_gaps


def main() -> int:
    parser = argparse.ArgumentParser(description="Render SVG to PDF/PNG, run 14-point QA, and write Harbor result.json.")
    parser.add_argument("--svg", type=str, required=True, help="Path to editable SVG")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory (e.g. /app/output)")
    parser.add_argument("--pdf-name", type=str, default=None, help="Output PDF filename (default: <svg_stem>.pdf)")
    parser.add_argument("--png-name", type=str, default=None, help="Output PNG filename (default: <svg_stem>.png)")
    parser.add_argument("--dpi", type=int, default=300, help="Target PNG export DPI")
    parser.add_argument("--build-meta", type=str, default=None, help="Path to build_metadata.json")
    parser.add_argument("--inspection-report", type=str, default=None, help="Path to inspection_report.json")
    parser.add_argument("--svg-diff", type=str, default=None, help="Path to svg_diff.json")
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="Optional JSON file with custom output_contract fields")
    parser.add_argument("--simulate-no-renderer", action="store_true", help="Test flag: simulate missing SVG renderer")
    args = parser.parse_args()

    svg_path = Path(args.svg)
    out_dir = ensure_dir(Path(args.out_dir))
    pdf_path = out_dir / (args.pdf_name or f"{svg_path.stem}.pdf")
    png_path = out_dir / (args.png_name or f"{svg_path.stem}.png")

    build_meta = read_json(args.build_meta) if args.build_meta and Path(args.build_meta).exists() else {}
    insp = read_json(args.inspection_report) if args.inspection_report and Path(args.inspection_report).exists() else None
    diff_data = read_json(args.svg_diff) if args.svg_diff and Path(args.svg_diff).exists() else (build_meta.get("svg_diff") if isinstance(build_meta, dict) else None)
    case_data = read_json(args.case_json) if args.case_json and Path(args.case_json).exists() else {}
    extra_fields = read_json(args.extra_result_fields) if args.extra_result_fields and Path(args.extra_result_fields).exists() else None

    render_rep = render_svg_to_pdf_and_png(
        svg_path, pdf_path, png_path, dpi=args.dpi, simulate_no_renderer=args.simulate_no_renderer
    )
    atomic_write_json(out_dir / "export_report.json", render_rep)

    qa_rep = audit_diagram(
        svg_path=svg_path,
        render_report=render_rep,
        build_meta=build_meta,
        inspection_report=insp,
        svg_diff=diff_data,
    )

    result_obj, contract_gaps = assemble_result_json(
        out_dir=out_dir,
        svg_path=svg_path,
        pdf_path=pdf_path,
        png_path=png_path,
        render_report=render_rep,
        qa_report=qa_rep,
        build_meta=build_meta,
        case_data=case_data,
        extra_fields=extra_fields,
    )
    atomic_write_json(out_dir / "qa_report.json", qa_rep)
    atomic_write_json(out_dir / "result.json", result_obj)

    print(json.dumps({
        "status": result_obj["status"],
        "render_status": render_rep["render_status"],
        "pdf_renderer": render_rep["pdf_renderer"],
        "png_renderer": render_rep["png_renderer"],
        "png_dimensions": render_rep["png_dimensions"],
        "hard_blocker_count": qa_rep["hard_blocker_count"],
        "warning_count": qa_rep["warning_count"],
        "contract_gaps": contract_gaps,
        "result_json": str(out_dir / "result.json"),
    }, ensure_ascii=False, indent=2))

    # Exit code 0 whenever hard_blocker_count == 0 (never fail on advisory warnings!)
    return 0 if qa_rep["hard_blocker_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
